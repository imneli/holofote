import json
import smtplib

import httpx
import pytest
import respx

from holofote import avisos, cli
from holofote.avisos import (
    ErroAviso,
    enviar_email,
    enviar_telegram,
    enviar_webhook,
    montar_aviso,
    payload_webhook,
    tamanho,
    texto_aviso,
)
from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.modelos import Alerta, Severidade
from holofote.radar.novidades import marcar_novos

TOKEN = "123456:TOKEN-FALSO-DE-TESTE"
CHAT = "-1000000000001"
URL_TELEGRAM = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
URL_WEBHOOK = "https://exemplo.invalid/webhook/segredo-falso"
SEGREDOS = [
    avisos.ENV_TELEGRAM_TOKEN,
    avisos.ENV_TELEGRAM_CHAT,
    avisos.ENV_WEBHOOK_URL,
    avisos.ENV_SMTP_HOST,
    avisos.ENV_SMTP_PORTA,
    avisos.ENV_SMTP_USUARIO,
    avisos.ENV_SMTP_SENHA,
    avisos.ENV_EMAIL_DE,
    avisos.ENV_EMAIL_PARA,
]


@pytest.fixture(autouse=True)
def _sem_segredos_reais(monkeypatch):
    """Nenhum teste usa segredos do ambiente de quem roda, nem espera o 429 de verdade."""
    for nome in SEGREDOS:
        monkeypatch.delenv(nome, raising=False)
    esperas: list[float] = []

    async def dormir(segundos: float) -> None:
        esperas.append(segundos)

    monkeypatch.setattr(avisos, "_dormir", dormir)
    return esperas


def _com_novos(quantos: int = 1):
    anterior, atual = relatorio_demo(), relatorio_demo()
    anterior.alertas = anterior.alertas[quantos:]
    marcar_novos(atual, anterior)
    return atual


def _alerta(sev: Severidade, n: int, descricao: str = "Explicação curta.") -> Alerta:
    return Alerta(regra="valor_atipico", severidade=sev, titulo=f"Indício {n}", descricao=descricao)


# --- mensagem -------------------------------------------------------------------------


def test_aviso_com_novos_conta_por_severidade_e_tem_link():
    rel = _com_novos(3)
    aviso = montar_aviso(rel, link="https://github.com/voce/vigia/issues/7")
    texto = texto_aviso(aviso)
    novos = rel.novos
    assert texto.startswith("🔦 Holofote: 3 indícios novos em Vila Serena")
    assert "Período: 01/03/2024 a 30/06/2024" in texto
    graves = sum(a.severidade == Severidade.ALTA for a in novos)
    assert f"🔴 {graves} grave" in texto
    assert f"({len(rel.alertas)} indícios no total na análise)" in texto
    assert all(a.titulo in texto for a in novos)
    assert "Indício não é prova" in texto
    assert texto.endswith("📄 Relatório completo: https://github.com/voce/vigia/issues/7")


def test_contagem_por_severidade_e_ordem_dos_mais_graves():
    rel = relatorio_demo()
    rel.alertas = [
        _alerta(Severidade.BAIXA, 1),
        _alerta(Severidade.ALTA, 2),
        _alerta(Severidade.MEDIA, 3),
        _alerta(Severidade.ALTA, 4),
    ]
    aviso = montar_aviso(rel)
    assert [a.titulo for _, a in aviso.indicios] == [
        "Indício 2",
        "Indício 4",
        "Indício 3",
        "Indício 1",
    ]
    texto = texto_aviso(aviso)
    assert "🔴 2 graves · 🟠 1 médio · 🟡 1 leve" in texto
    assert texto.startswith("🔦 Holofote: 4 indícios em")  # sem comparação: todos
    assert "no total" not in texto


def test_sem_novos_tem_mensagem_de_nada_de_novo():
    rel = relatorio_demo()
    marcar_novos(rel, relatorio_demo())
    aviso = montar_aviso(rel, local="Vila Serena (MG)")
    assert aviso.indicios == []
    texto = texto_aviso(aviso)
    assert texto.startswith("🔦 Holofote: nada de novo em Vila Serena (MG)")
    assert "🔴" not in texto and "Indício não é prova" in texto


def test_mostra_poucos_destaques_e_diz_quantos_faltam():
    rel = relatorio_demo()
    rel.alertas = [_alerta(Severidade.MEDIA, n) for n in range(12)]
    texto = texto_aviso(montar_aviso(rel), max_destaques=5)
    assert "Indício 4" in texto and "Indício 5" not in texto
    assert "…e mais 7 indícios." in texto


def test_trunca_para_caber_no_limite_do_telegram():
    rel = relatorio_demo()
    longa = "palavra " * 200
    rel.alertas = [_alerta(Severidade.ALTA, n, descricao=longa) for n in range(40)]
    aviso = montar_aviso(rel, link="https://exemplo.invalid/relatorio")
    texto = texto_aviso(aviso, max_destaques=40)
    assert tamanho(texto) <= avisos.LIMITE_TELEGRAM
    assert "…e mais" in texto and texto.endswith("https://exemplo.invalid/relatorio")
    # descrição longa vira uma linha curta
    assert max(len(linha) for linha in texto.splitlines()) <= avisos.MAX_DESCRICAO + 10
    curto = texto_aviso(aviso, limite=600, max_destaques=40)
    assert tamanho(curto) <= 600 and "…e mais" in curto and "Indício não é prova" in curto


def test_limite_conta_emoji_como_duas_unidades():
    assert tamanho("🔦") == 2 and tamanho("ação") == 4


def test_texto_puro_no_telegram_e_escapes_no_discord_e_slack():
    rel = relatorio_demo()
    especial = "Empresa_X *VIP* <b>&</b> @everyone [link](http://x) `cod` #1"
    rel.alertas = [_alerta(Severidade.ALTA, 1, descricao=especial)]
    aviso = montar_aviso(rel, link="https://exemplo.invalid/a_b")
    assert especial in texto_aviso(aviso)  # texto puro: nada é interpretado
    slack = payload_webhook(aviso, "slack")["text"]
    assert "&lt;b&gt;&amp;&lt;/b&gt;" in slack and "<b>" not in slack
    discord = payload_webhook(aviso, "discord")
    assert r"Empresa\_X \*VIP\*" in discord["content"]
    assert r"\[link\]\(http://x\)" in discord["content"]
    assert discord["allowed_mentions"] == {"parse": []}
    assert discord["content"].endswith("https://exemplo.invalid/a_b")  # link intacto
    assert tamanho(discord["content"]) <= avisos.LIMITE_DISCORD


def test_payload_json_tem_dados_estruturados():
    rel = _com_novos(2)
    corpo = payload_webhook(montar_aviso(rel, link="https://exemplo.invalid"), "json")
    assert corpo["comparado_com_anterior"] is True
    assert corpo["indicios"] == 2 and len(corpo["lista"]) == 2
    assert corpo["total"] == len(rel.alertas)
    assert sum(corpo["por_severidade"].values()) == 2
    assert corpo["texto"].startswith("🔦 Holofote: 2 indícios novos")
    json.dumps(corpo)  # serializável


def test_regional_mostra_o_orgao():
    anterior, atual = relatorio_regional_demo(), relatorio_regional_demo()
    anterior.alertas_rede.pop()
    marcar_novos(atual, anterior)
    aviso = montar_aviso(atual)
    assert aviso.local.endswith("órgãos")
    assert "Órgão: vários órgãos" in texto_aviso(aviso)


# --- Telegram -------------------------------------------------------------------------


@respx.mock
async def test_telegram_envia_texto_puro():
    rota = respx.post(URL_TELEGRAM).respond(200, json={"ok": True, "result": {}})
    await enviar_telegram("olá <b>", token=TOKEN, chat=CHAT)
    corpo = json.loads(rota.calls.last.request.content)
    assert corpo == {"chat_id": CHAT, "text": "olá <b>", "disable_web_page_preview": True}
    assert "parse_mode" not in corpo


@respx.mock
async def test_telegram_token_invalido():
    respx.post(URL_TELEGRAM).respond(401, json={"ok": False, "description": "Unauthorized"})
    with pytest.raises(ErroAviso, match="token do bot") as erro:
        await enviar_telegram("x", token=TOKEN, chat=CHAT)
    assert TOKEN not in str(erro.value)


@respx.mock
async def test_telegram_chat_nao_encontrado():
    respx.post(URL_TELEGRAM).respond(
        400, json={"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}
    )
    with pytest.raises(ErroAviso, match="chat não encontrado"):
        await enviar_telegram("x", token=TOKEN, chat=CHAT)


@respx.mock
async def test_telegram_429_espera_retry_after_e_tenta_de_novo(_sem_segredos_reais):
    rota = respx.post(URL_TELEGRAM).mock(
        side_effect=[
            httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 7}}),
            httpx.Response(200, json={"ok": True}),
        ]
    )
    await enviar_telegram("x", token=TOKEN, chat=CHAT)
    assert rota.call_count == 2 and _sem_segredos_reais == [7.0]


@respx.mock
async def test_telegram_429_longo_demais_desiste():
    respx.post(URL_TELEGRAM).respond(429, json={"ok": False, "parameters": {"retry_after": 3600}})
    with pytest.raises(ErroAviso, match="429.*3600 s"):
        await enviar_telegram("x", token=TOKEN, chat=CHAT)


@respx.mock
async def test_erro_de_rede_nao_vaza_o_token():
    respx.post(URL_TELEGRAM).mock(side_effect=httpx.ConnectError(f"falhou {URL_TELEGRAM}"))
    with pytest.raises(ErroAviso, match="falha de conexão") as erro:
        await enviar_telegram("x", token=TOKEN, chat=CHAT)
    assert TOKEN not in str(erro.value) and erro.value.__cause__ is None


# --- webhook --------------------------------------------------------------------------


@respx.mock
async def test_webhook_sucesso_discord_204():
    rota = respx.post(URL_WEBHOOK).respond(204)
    await enviar_webhook({"content": "oi"}, url=URL_WEBHOOK)
    assert json.loads(rota.calls.last.request.content) == {"content": "oi"}


@respx.mock
async def test_webhook_url_invalida_nao_aparece_no_erro():
    respx.post(URL_WEBHOOK).respond(404, text="Unknown Webhook")
    with pytest.raises(ErroAviso, match="HTTP 404") as erro:
        await enviar_webhook({"content": "oi"}, url=URL_WEBHOOK)
    assert "segredo-falso" not in str(erro.value)


@respx.mock
async def test_webhook_429_usa_retry_after(_sem_segredos_reais):
    rota = respx.post(URL_WEBHOOK).mock(
        side_effect=[httpx.Response(429, headers={"Retry-After": "2"}), httpx.Response(200)]
    )
    await enviar_webhook({"text": "oi"}, url=URL_WEBHOOK)
    assert rota.call_count == 2 and _sem_segredos_reais == [2.0]


async def test_webhook_recusa_url_sem_https():
    with pytest.raises(ErroAviso, match="https://"):
        await enviar_webhook({}, url="ftp://exemplo.invalid")


# --- e-mail ---------------------------------------------------------------------------


class _SMTPFalso:
    instancias: list["_SMTPFalso"] = []
    login_falha = False

    def __init__(self, host, porta, timeout=None, context=None):
        self.host, self.porta, self.eventos = host, porta, []
        _SMTPFalso.instancias.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.eventos.append("quit")

    def starttls(self, context=None):
        self.eventos.append("starttls")

    def login(self, usuario, senha):
        if self.login_falha:
            raise smtplib.SMTPAuthenticationError(535, b"recusado")
        self.eventos.append(f"login:{usuario}")

    def send_message(self, msg):
        self.eventos.append(("enviada", msg["To"], msg["Subject"], msg.get_content()))


@pytest.fixture
def smtp(monkeypatch):
    _SMTPFalso.instancias = []
    _SMTPFalso.login_falha = False
    monkeypatch.setattr(smtplib, "SMTP", _SMTPFalso)
    monkeypatch.setattr(smtplib, "SMTP_SSL", _SMTPFalso)
    monkeypatch.setenv(avisos.ENV_SMTP_HOST, "smtp.exemplo.invalid")
    monkeypatch.setenv(avisos.ENV_SMTP_USUARIO, "vigia@exemplo.invalid")
    monkeypatch.setenv(avisos.ENV_SMTP_SENHA, "senha-falsa")
    monkeypatch.setenv(avisos.ENV_EMAIL_PARA, "a@exemplo.invalid, b@exemplo.invalid")
    return _SMTPFalso


def test_email_usa_starttls_antes_do_login(smtp):
    enviar_email("Assunto", "corpo")
    (s,) = smtp.instancias
    assert s.porta == 587
    assert s.eventos[:2] == ["starttls", "login:vigia@exemplo.invalid"]
    assert s.eventos[2] == (
        "enviada",
        "a@exemplo.invalid, b@exemplo.invalid",
        "Assunto",
        "corpo\n",
    )


def test_email_porta_465_usa_tls_direto(smtp, monkeypatch):
    monkeypatch.setenv(avisos.ENV_SMTP_PORTA, "465")
    enviar_email("Assunto", "corpo")
    assert "starttls" not in smtp.instancias[0].eventos


def test_email_senha_recusada(smtp):
    smtp.login_falha = True
    with pytest.raises(ErroAviso, match="senha de app") as erro:
        enviar_email("Assunto", "corpo")
    assert "senha-falsa" not in str(erro.value)


# --- linha de comando -----------------------------------------------------------------


def _salvar(tmp_path, rel) -> str:
    caminho = tmp_path / "analise.json"
    caminho.write_text(rel.model_dump_json(), encoding="utf-8")
    return str(caminho)


def _rodar(monkeypatch, *argv):
    monkeypatch.setattr("sys.argv", ["holofote", "avisar", *argv])
    cli.main()


def test_cli_sem_novos_nao_envia_nada(tmp_path, monkeypatch, capsys):
    rel = relatorio_demo()
    marcar_novos(rel, relatorio_demo())
    monkeypatch.setenv(avisos.ENV_TELEGRAM_TOKEN, TOKEN)
    monkeypatch.setenv(avisos.ENV_TELEGRAM_CHAT, CHAT)
    with respx.mock(assert_all_called=False) as mock:
        rota = mock.post(URL_TELEGRAM).respond(200, json={"ok": True})
        _rodar(monkeypatch, _salvar(tmp_path, rel), "--telegram")
    assert not rota.called
    assert "nenhum aviso enviado" in capsys.readouterr().err


def test_cli_sempre_manda_nada_de_novo(tmp_path, monkeypatch):
    rel = relatorio_demo()
    marcar_novos(rel, relatorio_demo())
    monkeypatch.setenv(avisos.ENV_TELEGRAM_TOKEN, TOKEN)
    monkeypatch.setenv(avisos.ENV_TELEGRAM_CHAT, CHAT)
    with respx.mock as mock:
        rota = mock.post(URL_TELEGRAM).respond(200, json={"ok": True})
        _rodar(monkeypatch, _salvar(tmp_path, rel), "--telegram", "--sempre")
    assert "nada de novo" in json.loads(rota.calls.last.request.content)["text"]


def test_cli_envia_telegram_e_webhook(tmp_path, monkeypatch):
    monkeypatch.setenv(avisos.ENV_TELEGRAM_TOKEN, TOKEN)
    monkeypatch.setenv(avisos.ENV_TELEGRAM_CHAT, CHAT)
    monkeypatch.setenv(avisos.ENV_WEBHOOK_URL, URL_WEBHOOK)
    analise = _salvar(tmp_path, _com_novos(1))
    with respx.mock as mock:
        tg = mock.post(URL_TELEGRAM).respond(200, json={"ok": True})
        wh = mock.post(URL_WEBHOOK).respond(204)
        _rodar(
            monkeypatch,
            analise,
            "--telegram",
            "--webhook",
            "--formato",
            "slack",
            "--link",
            "https://exemplo.invalid/issues/1",
            "--titulo",
            "Vila Serena (MG)",
        )
    texto = json.loads(tg.calls.last.request.content)["text"]
    assert texto.startswith("🔦 Holofote: 1 indício novo em Vila Serena (MG)")
    assert "https://exemplo.invalid/issues/1" in texto
    assert json.loads(wh.calls.last.request.content)["text"].startswith("🔦 Holofote")


def test_cli_segredos_so_por_variavel_de_ambiente(tmp_path, monkeypatch, capsys):
    analise = _salvar(tmp_path, _com_novos(1))
    with pytest.raises(SystemExit) as saida:
        _rodar(monkeypatch, analise, "--telegram")
    assert saida.value.code == 4
    assert "HOLOFOTE_TELEGRAM_TOKEN" in capsys.readouterr().err
    with pytest.raises(SystemExit) as saida:  # não existe opção para passar o token
        _rodar(monkeypatch, analise, "--telegram", "--token", TOKEN)
    assert saida.value.code == 2


def test_cli_erro_do_telegram_sai_com_mensagem_clara(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(avisos.ENV_TELEGRAM_TOKEN, TOKEN)
    monkeypatch.setenv(avisos.ENV_TELEGRAM_CHAT, CHAT)
    analise = _salvar(tmp_path, _com_novos(1))
    with respx.mock as mock, pytest.raises(SystemExit) as saida:
        mock.post(URL_TELEGRAM).respond(401, json={"ok": False, "description": "Unauthorized"})
        _rodar(monkeypatch, analise, "--telegram")
    erro = capsys.readouterr().err
    assert saida.value.code == 4 and "token do bot" in erro and TOKEN not in erro


def test_cli_exige_um_canal_e_previa_nao_envia(tmp_path, monkeypatch, capsys):
    analise = _salvar(tmp_path, _com_novos(1))
    with pytest.raises(SystemExit) as saida:
        _rodar(monkeypatch, analise)
    assert saida.value.code == 2
    with respx.mock:  # qualquer requisição falharia
        _rodar(monkeypatch, analise, "--previa")
    assert capsys.readouterr().out.startswith("🔦 Holofote: 1 indício novo")


def test_cli_um_canal_com_erro_nao_impede_os_outros(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(avisos.ENV_WEBHOOK_URL, URL_WEBHOOK)  # Telegram sem token
    analise = _salvar(tmp_path, _com_novos(1))
    with respx.mock as mock, pytest.raises(SystemExit) as saida:
        wh = mock.post(URL_WEBHOOK).respond(204)
        _rodar(monkeypatch, analise, "--telegram", "--webhook")
    assert wh.called and saida.value.code == 4
    assert "HOLOFOTE_TELEGRAM_TOKEN" in capsys.readouterr().err
