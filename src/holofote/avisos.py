"""Avisos do vigia no Telegram, num webhook (Discord, Slack ou JSON) ou por e-mail.

Muita gente que quer acompanhar uma cidade não usa o GitHub. Este módulo transforma uma
análise salva com --json (de preferência feita com --novos-desde) num aviso curto, legível
no celular, e o envia. Sem indício novo, nada é enviado (a não ser que se peça o aviso
semanal de "nada de novo").

Segredos (token do bot, URL do webhook, senha do e-mail) só vêm de variáveis de ambiente,
nunca de argumentos da linha de comando: argumentos ficam no histórico do shell e nos logs.
Pelo mesmo motivo, nenhuma mensagem de erro repete o token ou a URL do webhook.
"""

from __future__ import annotations

import asyncio
import os
import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from email.message import EmailMessage

import httpx

from holofote.http import USER_AGENT
from holofote.modelos import Alerta, Relatorio, RelatorioRegional, Severidade
from holofote.radar.novidades import alertas_por_orgao
from holofote.relatorio_html import _nome_orgao

TELEGRAM_API = "https://api.telegram.org"
LIMITE_TELEGRAM = 4096
LIMITE_DISCORD = 2000
LIMITE_SLACK = 4000  # o Slack aceita mais, mas corta a exibição perto disso
LIMITE_EMAIL = 50_000
MAX_DESTAQUES = 5
MAX_DESCRICAO = 180
ESPERA_MAXIMA = 60.0  # 429 pedindo mais que isso: desiste e explica, em vez de travar o vigia
TENTATIVAS_429 = 3

ENV_TELEGRAM_TOKEN = "HOLOFOTE_TELEGRAM_TOKEN"
ENV_TELEGRAM_CHAT = "HOLOFOTE_TELEGRAM_CHAT"
ENV_WEBHOOK_URL = "HOLOFOTE_WEBHOOK_URL"
ENV_SMTP_HOST = "HOLOFOTE_SMTP_HOST"
ENV_SMTP_PORTA = "HOLOFOTE_SMTP_PORTA"
ENV_SMTP_USUARIO = "HOLOFOTE_SMTP_USUARIO"
ENV_SMTP_SENHA = "HOLOFOTE_SMTP_SENHA"
ENV_EMAIL_DE = "HOLOFOTE_EMAIL_DE"
ENV_EMAIL_PARA = "HOLOFOTE_EMAIL_PARA"

_ICONE = {Severidade.ALTA: "🔴", Severidade.MEDIA: "🟠", Severidade.BAIXA: "🟡"}
_NOME_SEV = {
    Severidade.ALTA: ("grave", "graves"),
    Severidade.MEDIA: ("médio", "médios"),
    Severidade.BAIXA: ("leve", "leves"),
}
_ORDEM = (Severidade.ALTA, Severidade.MEDIA, Severidade.BAIXA)
AVISO_PROVA = "⚠️ Indício não é prova: é um ponto para conferir nos documentos originais."

# Trocado nos testes, para não esperar de verdade os segundos do 429.
_dormir = asyncio.sleep


class ErroAviso(RuntimeError):
    """O aviso não pôde ser enviado. A mensagem é para o usuário e nunca traz segredos."""


def tamanho(texto: str) -> int:
    """Tamanho como o Telegram e o Discord contam (unidades UTF-16: emoji vale 2)."""
    return len(texto.encode("utf-16-le")) // 2


def _encurtar(texto: str, maximo: int) -> str:
    texto = " ".join(texto.split())
    if len(texto) <= maximo:
        return texto
    corte = texto[: maximo - 1].rsplit(" ", 1)[0].rstrip(" ,.;:")
    return corte + "…"


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


# Escapes por destino. Só o texto que vem dos dados (nomes, títulos, descrições) passa por
# eles; o modelo da mensagem e os links ficam intactos.
def sem_escape(texto: str) -> str:
    """Telegram sem parse_mode e e-mail: texto puro, nada é interpretado."""
    return texto


def escapar_slack(texto: str) -> str:
    """mrkdwn do Slack: só &, < e > são especiais (e < > formam links e menções)."""
    return texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def escapar_discord(texto: str) -> str:
    """Markdown do Discord: barra invertida antes dos caracteres de formatação. Menções
    (@everyone) são desligadas no próprio envio, com allowed_mentions."""
    for c in "\\*_~`|>#[]()-":
        texto = texto.replace(c, "\\" + c)
    return texto


@dataclass
class Aviso:
    """O que vai no aviso, antes de virar texto para um destino."""

    local: str
    data_inicial: str
    data_final: str
    comparado: bool
    total: int
    indicios: list[tuple[str | None, Alerta]] = field(default_factory=list)
    link: str | None = None

    @property
    def por_severidade(self) -> dict[Severidade, int]:
        return {s: sum(a.severidade == s for _, a in self.indicios) for s in _ORDEM}

    @property
    def titulo(self) -> str:
        n = len(self.indicios)
        if n and self.comparado:
            return f"🔦 Holofote: {_plural(n, 'indício novo', 'indícios novos')} em {self.local}"
        if n:
            return f"🔦 Holofote: {_plural(n, 'indício', 'indícios')} em {self.local}"
        if self.comparado:
            return f"🔦 Holofote: nada de novo em {self.local}"
        return f"🔦 Holofote: nenhum indício em {self.local}"


def montar_aviso(
    rel: Relatorio | RelatorioRegional, *, link: str | None = None, local: str | None = None
) -> Aviso:
    """Junta os indícios novos (ou todos, se a análise não foi comparada com --novos-desde),
    dos mais graves para os mais leves."""
    regional = isinstance(rel, RelatorioRegional)
    if regional:
        nomes = {r.orgao_cnpj: _nome_orgao(r.orgao_nome or r.orgao_cnpj) for r in rel.relatorios}
        nomes["rede"] = "vários órgãos"
        padrao = f"{len(rel.orgaos)} órgãos"
    else:
        nomes = {}
        padrao = _nome_orgao(rel.orgao_nome or rel.orgao_cnpj)
    todos = alertas_por_orgao(rel)
    comparado = rel.novos is not None
    if comparado:
        # Lida do JSON, `novos` traz cópias dos alertas: compara por valor, não por id().
        restantes = list(rel.novos)
        todos_lista = []
        for o, a in todos:
            if a in restantes:
                restantes.remove(a)
                todos_lista.append((o, a))
        todos_lista += [(None, a) for a in restantes]  # não deveria sobrar, mas não se perde
    else:
        todos_lista = todos
    lista = [(nomes.get(o) if regional else None, a) for o, a in todos_lista]
    lista.sort(key=lambda par: _ORDEM.index(par[1].severidade))  # sort estável
    return Aviso(
        local=local or padrao,
        data_inicial=f"{rel.data_inicial:%d/%m/%Y}",
        data_final=f"{rel.data_final:%d/%m/%Y}",
        comparado=comparado,
        total=len(todos),
        indicios=lista,
        link=link,
    )


def _destaque(orgao: str | None, alerta: Alerta, escapar: Callable[[str], str]) -> str:
    linhas = [f"{_ICONE[alerta.severidade]} {escapar(_encurtar(alerta.titulo, 120))}"]
    if orgao:
        linhas.append(f"Órgão: {escapar(orgao)}")
    linhas.append(escapar(_encurtar(alerta.descricao, MAX_DESCRICAO)))
    return "\n".join(linhas)


def texto_aviso(
    aviso: Aviso,
    *,
    limite: int = LIMITE_TELEGRAM,
    escapar: Callable[[str], str] = sem_escape,
    max_destaques: int = MAX_DESTAQUES,
) -> str:
    """Mensagem curta: local, período, contagem por severidade, os indícios mais graves,
    o lembrete de que indício não é prova e o link. Cabe em `limite` (unidades UTF-16):
    se não couber, mostra menos indícios e diz quantos ficaram de fora."""
    cabecalho = [escapar(aviso.titulo), f"Período: {aviso.data_inicial} a {aviso.data_final}"]
    n = len(aviso.indicios)
    if n:
        contagem = [
            f"{_ICONE[s]} {_plural(q, *_NOME_SEV[s])}" for s, q in aviso.por_severidade.items() if q
        ]
        cabecalho.append(" · ".join(contagem))
    if aviso.comparado and n:
        cabecalho.append(f"({_plural(aviso.total, 'indício', 'indícios')} no total na análise)")
    rodape = ["", AVISO_PROVA]
    if aviso.link:
        rodape.append(f"📄 Relatório completo: {aviso.link}")

    blocos = [_destaque(o, a, escapar) for o, a in aviso.indicios[:max_destaques]]
    mostrados = len(blocos)
    while True:
        partes = list(cabecalho)
        for b in blocos[:mostrados]:
            partes += ["", b]
        if n > mostrados:
            partes += ["", f"…e mais {_plural(n - mostrados, 'indício', 'indícios')}."]
        texto = "\n".join(partes + rodape)
        if tamanho(texto) <= limite or mostrados == 0:
            break
        mostrados -= 1
    while tamanho(texto) > limite:  # só se o cabeçalho sozinho já não couber
        texto = texto[: max(0, len(texto) - (tamanho(texto) - limite) - 1)] + "…"
    return texto


def payload_json(aviso: Aviso) -> dict:
    """Formato JSON genérico, para quem vai tratar o aviso num sistema próprio."""
    return {
        "titulo": aviso.titulo,
        "local": aviso.local,
        "periodo": {"de": aviso.data_inicial, "ate": aviso.data_final},
        "comparado_com_anterior": aviso.comparado,  # True: "indicios" conta só os novos
        "indicios": len(aviso.indicios),
        "total": aviso.total,
        "por_severidade": {str(s): q for s, q in aviso.por_severidade.items()},
        "lista": [
            {
                "severidade": str(a.severidade),
                "regra": a.regra,
                "titulo": a.titulo,
                "descricao": a.descricao,
                "orgao": o,
                "contratos": a.contratos,
            }
            for o, a in aviso.indicios
        ],
        "link": aviso.link,
        "aviso": AVISO_PROVA,
        "texto": texto_aviso(aviso, limite=LIMITE_TELEGRAM),
    }


def payload_webhook(aviso: Aviso, formato: str) -> dict:
    if formato == "discord":
        return {
            "content": texto_aviso(aviso, limite=LIMITE_DISCORD, escapar=escapar_discord),
            "allowed_mentions": {"parse": []},  # nada de @everyone vindo dos dados
        }
    if formato == "slack":
        return {"text": texto_aviso(aviso, limite=LIMITE_SLACK, escapar=escapar_slack)}
    if formato == "json":
        return payload_json(aviso)
    raise ValueError(f"formato de webhook desconhecido: {formato}")


# --- segredos -------------------------------------------------------------------------


def segredo(nome: str) -> str:
    valor = os.environ.get(nome, "").strip()
    if not valor:
        raise ErroAviso(f"defina a variável de ambiente {nome}")
    return valor


# --- envio ----------------------------------------------------------------------------


def _espera_pedida(resp: httpx.Response) -> float | None:
    """Segundos que a API pediu para esperar (Telegram: parameters.retry_after; Discord e
    Slack: cabeçalho Retry-After ou retry_after no JSON)."""
    try:
        dados = resp.json()
    except ValueError:
        dados = {}
    if not isinstance(dados, dict):
        dados = {}
    for valor in (
        (dados.get("parameters") or {}).get("retry_after"),
        dados.get("retry_after"),
        resp.headers.get("retry-after"),
    ):
        try:
            return float(valor)
        except (TypeError, ValueError):
            continue
    return None


async def _post(
    url: str, corpo: dict, destino: str, client: httpx.AsyncClient | None
) -> httpx.Response:
    """POST com até TENTATIVAS_429 esperas quando o destino responde 429. Erros de rede
    viram ErroAviso SEM a URL (que traz o token do bot ou do webhook)."""
    proprio = client is None
    client = client or httpx.AsyncClient(timeout=30.0, headers={"User-Agent": USER_AGENT})
    try:
        for tentativa in range(TENTATIVAS_429 + 1):
            try:
                resp = await client.post(url, json=corpo)
            except httpx.HTTPError as e:
                raise ErroAviso(
                    f"{destino}: falha de conexão ({type(e).__name__}). Tente de novo."
                ) from None
            if resp.status_code != 429:
                return resp
            espera = _espera_pedida(resp)
            if espera is None:
                espera = 2.0 * 2**tentativa
            if espera > ESPERA_MAXIMA or tentativa == TENTATIVAS_429:
                raise ErroAviso(
                    f"{destino}: muitas mensagens em pouco tempo (HTTP 429); "
                    f"pediu para esperar {espera:.0f} s. Tente de novo mais tarde."
                )
            await _dormir(espera)
        raise AssertionError("inalcançável")
    finally:
        if proprio:
            await client.aclose()


async def enviar_telegram(
    texto: str, *, token: str, chat: str, client: httpx.AsyncClient | None = None
) -> None:
    """sendMessage da Bot API em texto puro (sem parse_mode): nada nos dados pode quebrar a
    formatação ou ser recusado como entidade inválida."""
    corpo = {"chat_id": chat, "text": texto, "disable_web_page_preview": True}
    resp = await _post(f"{TELEGRAM_API}/bot{token}/sendMessage", corpo, "Telegram", client)
    try:
        dados = resp.json()
    except ValueError:
        dados = {}
    if resp.is_success and isinstance(dados, dict) and dados.get("ok"):
        return
    descricao = str(dados.get("description", "")) if isinstance(dados, dict) else ""
    baixa = descricao.lower()
    if resp.status_code in (401, 404):
        raise ErroAviso(
            f"Telegram recusou o token do bot (HTTP {resp.status_code}). Confira "
            f"{ENV_TELEGRAM_TOKEN}: é o token que o @BotFather mostrou, no formato "
            "123456789:ABC..."
        )
    if "chat not found" in baixa:
        raise ErroAviso(
            f"Telegram: chat não encontrado. Confira {ENV_TELEGRAM_CHAT} e mande uma mensagem "
            "qualquer ao bot (ou adicione o bot ao grupo) antes do primeiro aviso."
        )
    if resp.status_code == 403:
        raise ErroAviso(
            "Telegram: o bot não pode escrever nesse chat (foi bloqueado, saiu do grupo ou não "
            f"é administrador do canal). Detalhe: {descricao or 'sem descrição'}"
        )
    raise ErroAviso(
        f"Telegram recusou a mensagem (HTTP {resp.status_code}): {descricao or 'sem descrição'}"
    )


async def enviar_webhook(corpo: dict, *, url: str, client: httpx.AsyncClient | None = None) -> None:
    """POST JSON num webhook de entrada (Discord, Slack ou um sistema próprio)."""
    if not url.startswith(("https://", "http://")):
        raise ErroAviso(f"{ENV_WEBHOOK_URL} precisa ser uma URL começando com https://")
    resp = await _post(url, corpo, "Webhook", client)
    if resp.is_success:
        return
    detalhe = " ".join(resp.text.split())[:200] or "sem descrição"
    if resp.status_code in (401, 403, 404, 410):
        raise ErroAviso(
            f"Webhook recusou o envio (HTTP {resp.status_code}): a URL em {ENV_WEBHOOK_URL} "
            f"parece inválida, apagada ou sem permissão. Detalhe: {detalhe}"
        )
    raise ErroAviso(f"Webhook recusou o envio (HTTP {resp.status_code}): {detalhe}")


def enviar_email(assunto: str, texto: str) -> None:
    """E-mail em texto puro por SMTP com TLS obrigatório: porta 465 usa TLS direto; as
    outras exigem STARTTLS (servidor sem STARTTLS = erro, a senha nunca vai às claras)."""
    host = segredo(ENV_SMTP_HOST)
    usuario = segredo(ENV_SMTP_USUARIO)
    senha = segredo(ENV_SMTP_SENHA)
    para = [e.strip() for e in segredo(ENV_EMAIL_PARA).split(",") if e.strip()]
    remetente = os.environ.get(ENV_EMAIL_DE, "").strip() or usuario
    try:
        porta = int(os.environ.get(ENV_SMTP_PORTA, "").strip() or 587)
    except ValueError:
        raise ErroAviso(f"{ENV_SMTP_PORTA} precisa ser um número (ex.: 587)") from None

    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = remetente
    msg["To"] = ", ".join(para)
    msg.set_content(texto)
    contexto = ssl.create_default_context()
    try:
        if porta == 465:
            servidor = smtplib.SMTP_SSL(host, porta, timeout=30, context=contexto)
        else:
            servidor = smtplib.SMTP(host, porta, timeout=30)
        with servidor:
            if porta != 465:
                servidor.starttls(context=contexto)
            servidor.login(usuario, senha)
            servidor.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise ErroAviso(
            "E-mail: usuário ou senha recusados pelo servidor SMTP. No Gmail e no Outlook, "
            "use uma senha de app, não a senha da conta."
        ) from None
    except smtplib.SMTPNotSupportedError:
        raise ErroAviso(
            f"E-mail: {host} não oferece STARTTLS na porta {porta}; por segurança o Holofote "
            "não envia a senha sem criptografia. Tente a porta 465."
        ) from None
    except (smtplib.SMTPException, OSError) as e:
        raise ErroAviso(f"E-mail: falha ao enviar por {host}:{porta} ({e})") from None
