import re
import sys
from dataclasses import astuple
from html.parser import HTMLParser

import pytest

from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.explicacao import (
    FONTES,
    GUIAS,
    detalhes,
    explicar,
    explicar_alerta,
    links,
    oficial,
    texto,
)
from holofote.lai import alertas_numerados
from holofote.modelos import Alerta, Severidade
from holofote.radar.regras import NOMES
from holofote.relatorio_html import gerar_html, gerar_html_regional
from holofote.servidor import explicar_alerta as ferramenta

PALAVRAS_PROIBIDAS = ("suspeit", "fraude", "irregular", "ilegal", "crime", "desvio", "culpa")


def test_toda_regra_tem_explicacao():
    assert set(NOMES) == set(GUIAS)
    for regra, g in GUIAS.items():
        assert g.verifica and g.por_que and g.conferir and g.caminho, regra
        assert all(f in FONTES for _, f in g.caminho), regra


def test_texto_e_neutro():
    for regra, g in GUIAS.items():
        partes = [g.verifica, g.por_que, *g.conferir, *g.alternativas]
        partes += [d for d, _ in g.caminho]
        junto = " ".join(partes).lower()
        for palavra in PALAVRAS_PROIBIDAS:
            assert palavra not in junto, (regra, palavra)


def test_links_so_para_dominios_oficiais():
    assert oficial("https://pncp.gov.br/app/contratos/1/2024/1")
    assert oficial("https://www.gov.br/anp/x")
    assert oficial("https://data.queridodiario.ok.org.br/x.pdf")
    assert not oficial("http://pncp.gov.br/")  # sem https
    assert not oficial("https://pncp.gov.br.exemplo.com/")
    assert not oficial("https://exemplo.invalid/diario.pdf")
    assert not oficial("https://brasilapi.com.br/api/cnpj/v1/1")
    for f in FONTES.values():
        assert oficial(f.url), f
    for rel in (relatorio_demo(), relatorio_regional_demo()):
        for _, _, a in alertas_numerados(rel):
            for x in links(a):
                assert oficial(x.url), (a.regra, x)


def _links_do_html(html: str) -> list[str]:
    class P(HTMLParser):
        hrefs: list[str] = []

        def handle_starttag(self, tag, attrs):
            if tag == "a":
                self.hrefs.append(dict(attrs).get("href", ""))

    p = P()
    p.hrefs = []
    p.feed(html)
    return p.hrefs


def test_links_externos_do_relatorio_sao_oficiais():
    for html in (gerar_html(relatorio_demo()), gerar_html_regional(relatorio_regional_demo())):
        externos = [h for h in _links_do_html(html) if not h.startswith("#")]
        assert externos
        assert all(oficial(h) for h in externos), [h for h in externos if not oficial(h)]


def test_ancoras_batem_com_a_numeracao_do_lai():
    for rel, gerar in (
        (relatorio_demo(), gerar_html),
        (relatorio_regional_demo(), gerar_html_regional),
    ):
        html = gerar(rel)
        for n, _, a in alertas_numerados(rel):
            m = re.search(rf'<article id="alerta-{n}" [^>]*data-regra="([^"]+)"', html)
            assert m and m.group(1) == a.regra, n
            inicio = m.start()
            fim = html.index("</article>", inicio)
            cartao = html[inicio:fim]
            assert f"holofote lai ANALISE.json --alerta {n}" in cartao
            assert "Como conferir" in cartao
        assert html.count('<article id="alerta-') == len(alertas_numerados(rel))


def test_explicar_usa_a_numeracao_do_lai():
    rel = relatorio_demo()
    for n, _, a in alertas_numerados(rel):
        exp = explicar(rel, n, arquivo="vila.json")
        assert exp.alerta is a
        assert exp.comando == f"holofote lai vila.json --alerta {n}"
    with pytest.raises(ValueError, match="não há alerta 999"):
        explicar(rel, 999)


def test_links_por_regra_na_demo():
    rel = relatorio_demo()
    por_regra = {a.regra: explicar_alerta(a) for _, _, a in alertas_numerados(rel)}
    urls = {r: " ".join(x.url for x in e.links) for r, e in por_regra.items()}
    assert "pncp.gov.br/app/contratos/" in urls["aditivo_acima_do_limite"]
    assert "cnpjreva" in urls["empresa_recente"]
    assert "portaldatransparencia.gov.br/sancoes/ceis/000001" in urls["empresa_punida"]
    assert "anvisa" in urls["remedio_acima_do_teto_cmed"]
    assert "/anp/" in urls["combustivel_acima_da_anp"]
    # o diário da demo é fictício (exemplo.invalid): não vira link
    assert "exemplo.invalid" not in urls["contrato_fora_do_pncp"]
    assert por_regra["empresa_punida"].detalhes  # código, período e alcance da sanção
    assert por_regra["remedio_acima_do_teto_cmed"].detalhes


def test_diario_do_querido_diario_vira_link():
    a = Alerta(
        regra="contrato_fora_do_pncp",
        severidade=Severidade.MEDIA,
        titulo="t",
        descricao="d",
        fornecedores=["00000001000100"],
        evidencias={"diario": "https://data.queridodiario.ok.org.br/9999999/2024-01-01/x.pdf"},
    )
    assert any("queridodiario" in x.url for x in links(a))


def test_detalhe_do_fracionamento_mostra_a_unidade():
    base = {"soma": 80_000.0, "processos": 2, "limite_dispensa": 62_725.59}

    def alerta(**ev) -> Alerta:
        return Alerta(
            regra="fracionamento",
            severidade=Severidade.MEDIA,
            titulo="t",
            descricao="d",
            evidencias=base | ev,
        )

    [linha] = detalhes(alerta(unidade_codigo="10", unidade_nome="FUNDO DE TESTE"))
    assert linha.endswith("Unidade: FUNDO DE TESTE.")
    [linha] = detalhes(alerta(unidade_codigo=None, unidade_nome=None))
    assert linha.endswith("soma pelo órgão.")
    [linha] = detalhes(alerta())  # análise salva antes da unidade gestora
    assert "nidade" not in linha


def test_texto_do_terminal_tem_todas_as_partes():
    rel = relatorio_demo()
    n = next(n for n, _, a in alertas_numerados(rel) if a.regra == "aditivo_acima_do_limite")
    saida = texto(explicar(rel, n))
    for parte in (
        "O QUE A REGRA VERIFICA",
        "DE ONDE VIERAM OS DADOS",
        "LINKS OFICIAIS",
        "O QUE CONFERIR",
        "EXPLICAÇÕES ALTERNATIVAS",
        f"holofote lai ANALISE.json --alerta {n}",
        "reequilíbrio",
    ):
        assert parte in saida, parte


def test_regra_desconhecida_nao_quebra():
    a = Alerta(regra="nova", severidade=Severidade.BAIXA, titulo="t", descricao="d")
    assert "O QUE CONFERIR" in texto(explicar_alerta(a))
    assert astuple(explicar_alerta(a).guia)


def test_ferramenta_mcp():
    a = relatorio_demo().alertas[0]
    r = ferramenta(a, 1)
    assert r["proximo_passo"].endswith("--alerta 1")
    assert r["o_que_conferir"] and r["caminho_dos_dados"]
    assert all(oficial(x["url"]) for x in r["links_oficiais"])


def test_cli_explicar(tmp_path, monkeypatch, capsys):
    from holofote import cli

    arq = tmp_path / "a.json"
    arq.write_text(relatorio_demo().model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["holofote", "explicar", str(arq)])
    cli.main()
    lista = capsys.readouterr().out
    assert "  1. [" in lista
    monkeypatch.setattr(sys, "argv", ["holofote", "explicar", str(arq), "--alerta", "2"])
    cli.main()
    out = capsys.readouterr().out
    assert out.startswith("Alerta 2 ·") and f"holofote lai {arq} --alerta 2" in out
