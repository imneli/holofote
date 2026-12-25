import csv
import io
import json
import subprocess
import sys

import pytest

from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.modelos import Alerta, Severidade
from holofote.precisao import (
    AMOSTRA_MINIMA,
    Rotulo,
    Veredito,
    amostra_para_conferir,
    carregar_rotulos,
    id_alerta,
    identificar,
    links_oficiais,
    medir,
    planilha_para_conferir,
    tabela_markdown,
    wilson,
)


def _alerta(**kw) -> Alerta:
    base = dict(
        regra="empresa_punida",
        severidade=Severidade.ALTA,
        titulo="Contratada durante punição",
        descricao="...",
        contratos=["00000000000100-2-000001/2024", "00000000000100-2-000002/2024"],
        fornecedores=["00000001000100"],
    )
    return Alerta(**(base | kw))


# --- Wilson -----------------------------------------------------------------------------


def test_wilson_valores_conhecidos():
    lo, hi = wilson(8, 10)
    assert lo == pytest.approx(0.4902, abs=1e-4)
    assert hi == pytest.approx(0.9433, abs=1e-4)


def test_wilson_todos_certos_nao_vira_um_ponto():
    lo, hi = wilson(5, 5)
    assert hi == 1.0
    assert lo == pytest.approx(0.5655, abs=1e-4)
    lo, hi = wilson(0, 5)
    assert lo == 0.0 and hi == pytest.approx(0.4345, abs=1e-4)


def test_wilson_sem_amostra_e_entrada_invalida():
    assert wilson(0, 0) is None
    with pytest.raises(ValueError):
        wilson(3, 2)


def test_wilson_estreita_com_amostra_maior():
    pequeno = wilson(9, 10)
    grande = wilson(90, 100)
    assert grande[1] - grande[0] < pequeno[1] - pequeno[0]


# --- id estável ---------------------------------------------------------------------------


def test_id_nao_depende_da_ordem_nem_do_texto():
    a = _alerta()
    b = _alerta(
        contratos=list(reversed(a.contratos)),
        titulo="Outro título",
        descricao="Outra redação, com valores formatados de outro jeito",
    )
    assert id_alerta("00000000000100", a) == id_alerta("00000000000100", b)
    assert len(id_alerta("00000000000100", a)) == 16


def test_id_muda_com_orgao_regra_fornecedor_contratos_ou_compra():
    a = _alerta()
    ids = {
        id_alerta("00000000000100", a),
        id_alerta("00000000000200", a),
        id_alerta("00000000000100", _alerta(regra="empresa_recente")),
        id_alerta("00000000000100", _alerta(fornecedores=["00000002000100"])),
        id_alerta("00000000000100", _alerta(contratos=a.contratos[:1])),
        id_alerta("00000000000100", _alerta(evidencias={"compra": "x-1-000001/2024"})),
        id_alerta("00000000000100", _alerta(evidencias={"socio": "FULANO"})),
    }
    assert len(ids) == 7


def test_id_igual_entre_rodadas_da_mesma_analise():
    """A demo é determinística: duas rodadas, mesmos ids, inclusive após ida e volta em JSON."""
    from holofote.modelos import Relatorio

    um = [a.id for a in identificar([relatorio_demo()])]
    dois = [a.id for a in identificar([relatorio_demo()])]
    relido = Relatorio.model_validate_json(relatorio_demo().model_dump_json())
    tres = [a.id for a in identificar([relido])]
    assert um == dois == tres
    assert len(set(um)) == len(um)  # nenhum id repetido


def test_id_fixo_para_alerta_conhecido():
    """Trava o algoritmo: mudar a fórmula invalida os rótulos já feitos."""
    assert id_alerta("00000000000100", _alerta()) == "0868e1f7f3eeedbc"


def test_analises_repetidas_contam_uma_vez_e_regional_entra():
    rel = relatorio_demo()
    assert len(identificar([rel, rel])) == len(rel.alertas)
    reg = relatorio_regional_demo()
    total = sum(len(r.alertas) for r in reg.relatorios) + len(reg.alertas_rede)
    assert len(identificar([reg])) == total


def test_alertas_identicos_no_mesmo_relatorio_ganham_sufixo():
    rel = relatorio_demo()
    rel.alertas = [_alerta(), _alerta()]
    ids = [a.id for a in identificar([rel])]
    assert ids[1] == ids[0] + "-2"


# --- rótulos e cruzamento -----------------------------------------------------------------


def test_carregar_jsonl_normaliza_e_ultima_linha_vale(tmp_path):
    arq = tmp_path / "rotulos.jsonl"
    arq.write_text(
        "# comentário\n"
        '{"id": "a", "regra": "empresa_punida", "veredito": "Falso positivo"}\n'
        "\n"
        '{"id": "a", "regra": "empresa_punida", "veredito": "confirmado", "nota": "ok"}\n'
        '{"id": "b", "veredito": "inconclusivo", "extra": 1}\n',
        encoding="utf-8",
    )
    rotulos = {r.id: r for r in carregar_rotulos(arq)}
    assert rotulos["a"].veredito is Veredito.CONFIRMADO and rotulos["a"].nota == "ok"
    assert rotulos["b"].veredito is Veredito.INCONCLUSIVO


def test_carregar_rotulo_invalido_diz_a_linha(tmp_path):
    arq = tmp_path / "rotulos.jsonl"
    arq.write_text('{"id": "a", "veredito": "talvez"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="linha 1"):
        carregar_rotulos(arq)
    with pytest.raises(ValueError, match="não encontrado"):
        carregar_rotulos(tmp_path / "nao-existe.jsonl")


def test_medir_conta_por_regra_e_ignora_rotulos_de_fora():
    alertas = identificar([relatorio_demo()])
    punida = [a for a in alertas if a.alerta.regra == "empresa_punida"]
    frac = [a for a in alertas if a.alerta.regra == "fracionamento"]
    rotulos = [
        Rotulo(id=punida[0].id, veredito="confirmado"),
        Rotulo(id=frac[0].id, veredito="falso_positivo"),
        Rotulo(id=frac[1].id, veredito="confirmado"),
        Rotulo(id=frac[2].id, veredito="inconclusivo"),
        Rotulo(id="de-outra-analise", veredito="confirmado"),
    ]
    m = medir(alertas, rotulos)
    por = {r.regra: r for r in m.regras}
    assert por["empresa_punida"].precisao == 1.0
    f = por["fracionamento"]
    assert (f.alertas, f.conferidos, f.confirmados, f.falsos_positivos, f.inconclusivos) == (
        len(frac),
        3,
        1,
        1,
        1,
    )
    assert f.precisao == 0.5  # inconclusivo fica fora da conta
    assert f.amostra_pequena and AMOSTRA_MINIMA == 20
    assert m.sem_alerta == ["de-outra-analise"]
    assert m.total.conferidos == 4 and m.total.alertas == len(alertas)
    assert por["valor_atipico"].precisao is None and por["valor_atipico"].intervalo is None


def test_tabela_markdown_so_tem_numeros_e_nomes_de_regras():
    rel = relatorio_demo()
    alertas = identificar([rel])
    m = medir(alertas, [Rotulo(id=alertas[0].id, veredito="confirmado")])
    md = tabela_markdown(m)
    assert "| **Total** |" in md and "⚠️" in md
    for a in rel.alertas:
        for doc in a.fornecedores:
            assert doc not in md
    assert (rel.orgao_nome or "") not in md


# --- planilha para conferir ---------------------------------------------------------------


def _ler_csv(texto: str) -> list[dict]:
    assert texto.startswith("\ufeff")
    return list(csv.DictReader(io.StringIO(texto.lstrip("\ufeff"))))


def test_amostra_e_deterministica_e_nao_depende_da_ordem():
    alertas = identificar([relatorio_demo()])
    a = planilha_para_conferir(amostra_para_conferir(alertas, [], semente=7))
    b = planilha_para_conferir(amostra_para_conferir(list(reversed(alertas)), [], semente=7))
    assert a == b
    c = planilha_para_conferir(amostra_para_conferir(alertas, [], semente=8))
    ordem = [r["id"] for r in _ler_csv(a)]
    assert sorted(ordem) == sorted(r["id"] for r in _ler_csv(c))
    # semente diferente sorteia outra ordem dentro de alguma regra com vários alertas
    assert ordem != [r["id"] for r in _ler_csv(c)]


def test_amostra_pula_rotulados_limita_por_regra_e_filtra():
    alertas = identificar([relatorio_demo()])
    frac = [a for a in alertas if a.alerta.regra == "fracionamento"]
    feito = [Rotulo(id=frac[0].id, veredito="confirmado")]
    amostra = amostra_para_conferir(alertas, feito, por_regra=2)
    ids = [a.id for _, a in amostra]
    assert frac[0].id not in ids
    assert sum(1 for _, a in amostra if a.alerta.regra == "fracionamento") == 2
    so = amostra_para_conferir(alertas, [], regras=["fracionamento"])
    assert {a.alerta.regra for _, a in so} == {"fracionamento"}
    assert [n for n, _ in so] == list(range(1, len(frac) + 1))


def test_planilha_tem_links_oficiais_e_volta_como_rotulos(tmp_path):
    alertas = identificar([relatorio_demo()])
    linhas = _ler_csv(planilha_para_conferir(amostra_para_conferir(alertas, [])))
    punida = next(r for r in linhas if r["regra"] == "empresa_punida")
    assert "https://pncp.gov.br/app/contratos/" in punida["links"]
    assert "portaldatransparencia.gov.br/sancoes" in punida["links"]
    assert punida["veredito"] == "" and punida["o_que_conferir"]
    # preenchida, a planilha serve de arquivo de rótulos (linhas em branco ficam fora)
    punida["veredito"] = "confirmado"
    arq = tmp_path / "conferido.csv"
    with open(arq, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]))
        w.writeheader()
        w.writerows(linhas)
    rotulos = carregar_rotulos(arq)
    assert [r.id for r in rotulos] == [punida["id"]]
    assert medir(alertas, rotulos).total.confirmados == 1


def test_links_da_compra_e_da_fonte_da_regra():
    a = _alerta(
        regra="remedio_acima_do_teto_cmed", evidencias={"compra": "00000000000100-1-000003/2024"}
    )
    links = links_oficiais(a)
    assert "https://pncp.gov.br/app/editais/00000000000100/2024/3" in links
    assert any("cmed" in x for x in links)


# --- comando ----------------------------------------------------------------------------


def test_comando_precisao(tmp_path):
    analise = tmp_path / "analise.json"
    analise.write_text(relatorio_demo().model_dump_json(), encoding="utf-8")
    alertas = identificar([relatorio_demo()])
    rotulos = tmp_path / "rotulos.jsonl"
    rotulos.write_text(
        json.dumps({"id": alertas[0].id, "veredito": "confirmado"}) + "\n", encoding="utf-8"
    )
    conferir = tmp_path / "conferir.csv"
    md = tmp_path / "tabela.md"
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "holofote.cli",
            "precisao",
            str(analise),
            "--rotulos",
            str(rotulos),
            "--para-conferir",
            str(conferir),
            "--por-regra",
            "1",
            "--json",
            "--markdown",
            str(md),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    saida = json.loads(r.stdout)
    assert saida["total"]["confirmados"] == 1
    assert saida["total"]["alertas"] == len(alertas)
    planilha = _ler_csv(conferir.read_text(encoding="utf-8"))
    assert alertas[0].id not in {x["id"] for x in planilha}  # já rotulado
    assert all(x["ordem"] == "1" for x in planilha)  # --por-regra 1
    assert "| **Total** |" in md.read_text(encoding="utf-8")
