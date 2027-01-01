"""Dossiê de um alerta (dossie.py, dossie_html.py, dossie_saida.py).

Tudo com os dados fictícios da demonstração ou com fontes falsas: nenhum teste acessa a rede.
"""

import asyncio
import csv
import io
import sys
import zipfile
from datetime import date, datetime

import pytest

from holofote.demo import relatorio_demo
from holofote.dossie import (
    Documento,
    Evento,
    FontesDemo,
    documento_de_pncp,
    montar,
    precisao,
    relatorio_de_um_alerta,
)
from holofote.dossie_html import _intervalo, gerar_html
from holofote.dossie_saida import ARQUIVOS, contratos_csv, escrever, linha_do_tempo_csv, markdown
from holofote.lai import alertas_numerados
from holofote.modelos import Alerta, Contrato, Empresa, Severidade, Socio

AGORA = datetime(2024, 7, 10, 9, 30)


def _numero(rel, regra: str) -> int:
    return next(n for n, _, a in alertas_numerados(rel) if a.regra == regra)


def _montar(regra: str, fontes=None, **kw):
    rel = relatorio_demo()
    fontes = FontesDemo() if fontes is None else fontes
    return asyncio.run(
        montar(rel, _numero(rel, regra), fontes or None, arquivo="demo.json", agora=AGORA, **kw)
    )


@pytest.fixture(scope="module")
def recente():
    return _montar("empresa_recente")


class TestLinhaDoTempo:
    def test_empresa_recente_destaca_a_abertura_e_mede_o_intervalo(self, recente):
        tipos = [(e.tipo, e.destaque) for e in recente.linha_do_tempo]
        assert ("empresa", True) in tipos and ("contrato", False) in tipos
        datas = [e.data for e in recente.linha_do_tempo]
        assert datas == sorted(datas)
        html = gerar_html(recente)
        assert "40 dias depois, o contrato" in html

    def test_socio_recente_destaca_so_o_socio_citado(self):
        d = _montar("socio_recente")
        socios = [e for e in d.linha_do_tempo if e.tipo == "socio"]
        citado = d.alerta.evidencias["socio"]
        assert socios and all(e.destaque == (citado in e.titulo) for e in socios)
        assert any(e.destaque for e in socios)

    def test_punicao_citada_em_destaque_com_o_fim(self):
        d = _montar("empresa_punida")
        sancoes = [e for e in d.linha_do_tempo if e.tipo == "sancao"]
        assert any(e.destaque and e.titulo.startswith("Punição no CEIS") for e in sancoes)
        assert any(e.titulo.startswith("Fim da punição") for e in sancoes)

    def test_aditivos_destacam_so_o_que_conta_como_acrescimo(self):
        d = _montar("aditivo_acima_do_limite")
        termos = [e for e in d.linha_do_tempo if e.tipo == "termo"]
        assert len(termos) == 3
        destacados = [e.titulo for e in termos if e.destaque]
        assert len(destacados) == 2 and not any("Apostilamento" in t for t in destacados)
        assert any("reajuste" in e.detalhe for e in termos if not e.destaque)

    def test_intervalo_usa_o_ultimo_destaque_antes_do_contrato(self):
        ev = [
            Evento(
                data=date(2024, 1, 1), tipo="empresa", titulo="a", fonte="receita", destaque=True
            ),
            Evento(data=date(2024, 2, 1), tipo="socio", titulo="b", fonte="receita", destaque=True),
            Evento(data=date(2024, 2, 11), tipo="contrato", titulo="c", fonte="pncp"),
        ]
        assert _intervalo(ev) == (1, 10)
        assert _intervalo(ev[2:]) is None  # sem destaque antes do contrato


class TestFornecedor:
    def test_ranking_outros_alertas_e_idade_no_contrato(self, recente):
        [f] = recente.fornecedores
        assert f.posicao == 1 and f.pontos and f.total_ranking >= f.posicao
        assert {o.regra for o in f.outros_alertas} >= {"capital_incompativel"}
        assert recente.numero not in {o.numero for o in f.outros_alertas}
        assert f.dias_de_empresa_no_primeiro_contrato == 40

    def test_precisao_da_regra(self, recente):
        assert recente.precisao and "8 de 8" in recente.precisao.texto
        assert precisao("mei_acima_do_limite") is None  # mudou depois da medição
        assert "único alerta" in precisao("situacao_irregular").texto


class TestFontes:
    def test_sem_consulta_usa_so_a_analise(self):
        rel = relatorio_demo()
        d = asyncio.run(montar(rel, 1, None, agora=AGORA))
        assert not d.consultado and d.linha_do_tempo == []
        assert all(
            c.contrato is None and c.link.startswith("https://pncp.gov.br/") for c in d.contratos
        )
        assert "consulta às fontes" in gerar_html(d)
        assert d.pedido_lai.startswith("Ao Serviço de Informação ao Cidadão")

    def test_fonte_que_falha_fica_registrada_e_o_dossie_sai(self):
        class Quebrada(FontesDemo):
            async def empresa(self, cnpj):
                raise RuntimeError("BrasilAPI fora do ar")

            async def documentos(self, id_pncp):
                raise RuntimeError("tempo esgotado")

        d = _montar("empresa_recente", fontes=Quebrada())
        assert any("BrasilAPI fora do ar" in f for f in d.falhas)
        assert any("tempo esgotado" in f for f in d.falhas)
        assert d.contratos[0].contrato is not None  # o contrato veio
        assert "O que não foi possível consultar" in gerar_html(d)

    def test_contrato_que_o_pncp_nao_encontra(self):
        class Sumida(FontesDemo):
            async def contrato(self, id_pncp):
                return None

        d = _montar("empresa_recente", fontes=Sumida())
        assert any("não encontrou" in f for f in d.falhas)

    def test_documentos_so_do_pncp(self):
        ok = documento_de_pncp(
            {
                "url": "https://pncp.gov.br/pncp-api/v1/orgaos/00000000000191/contratos/2024/1/arquivos/1",
                "titulo": "Contrato assinado",
                "tipoDocumentoNome": "Contrato",
                "dataPublicacaoPncp": "2024-03-02T10:00:00",
            }
        )
        assert ok == Documento(
            titulo="Contrato assinado",
            tipo="Contrato",
            url="https://pncp.gov.br/pncp-api/v1/orgaos/00000000000191/contratos/2024/1/arquivos/1",
            publicado_em=date(2024, 3, 2),
        )
        assert documento_de_pncp({"url": "https://exemplo.com/x.pdf", "titulo": "x"}) is None
        assert documento_de_pncp({"url": "javascript:alert(1)"}) is None


class TestPagina:
    def test_escapa_nomes_e_so_linka_sites_oficiais(self):
        class Maliciosa(FontesDemo):
            async def empresa(self, cnpj):
                e = await super().empresa(cnpj)
                return e.model_copy(
                    update={
                        "razao_social": "<script>alert(1)</script> LTDA",
                        "socios": [Socio(nome="<img src=x onerror=alert(1)>")],
                        "email": "x@exemplo.com",
                    }
                )

        html = gerar_html(_montar("empresa_recente", fontes=Maliciosa()))
        assert "<script>alert(1)</script>" not in html
        assert "<img src=x" not in html
        assert "&lt;script&gt;" in html
        hrefs = [h.split('"')[0] for h in html.split('href="')[1:]]
        assert hrefs and all(h.startswith("https://") and ".gov.br" in h for h in hrefs)

    def test_aviso_e_pedido(self, recente):
        html = gerar_html(recente)
        assert "Indício não é prova." in html
        assert "Copiar pedido" in html and "Lei nº 12.527/2011" in html
        assert '<meta name="robots" content="noindex">' in html
        assert "@media print" in html


class TestArquivos:
    def test_pasta_com_todos_os_arquivos(self, recente, tmp_path):
        pasta = escrever(recente, tmp_path / "d")
        assert sorted(p.name for p in pasta.iterdir()) == sorted(ARQUIVOS)
        assert (pasta / "pedido-lai.txt").read_text(encoding="utf-8") == recente.pedido_lai
        assert "nomes reais" in (pasta / "LEIA-ME.txt").read_text(encoding="utf-8")

    def test_zip(self, recente, tmp_path):
        arq = escrever(recente, tmp_path / "dossie-alerta-1", zip_=True)
        assert arq.suffix == ".zip"
        nomes = zipfile.ZipFile(arq).namelist()
        assert sorted(nomes) == sorted(f"dossie-alerta-1/{n}" for n in ARQUIVOS)

    def test_csv_para_o_excel(self, recente):
        texto = linha_do_tempo_csv(recente)
        assert texto.startswith("\ufeff")
        linhas = list(csv.DictReader(io.StringIO(texto[1:]), delimiter=";"))
        assert linhas and linhas[0]["data"] <= linhas[-1]["data"]
        assert {"sim"} <= {linha["destaque"] for linha in linhas}
        [c] = list(csv.DictReader(io.StringIO(contratos_csv(recente)[1:]), delimiter=";"))
        assert c["valor_global"] == "1480000,00" and c["link"].startswith("https://pncp.gov.br/")

    def test_markdown(self, recente):
        md = markdown(recente)
        assert md.startswith(f"# Dossiê do alerta {recente.numero}:")
        assert "| Data | Fato | Fonte |" in md and "**Empresa aberta**" in md
        assert "```text\nAo Serviço de Informação ao Cidadão" in md


def test_relatorio_de_um_alerta_vira_o_alerta_1():
    alerta = Alerta(
        regra="empresa_recente",
        severidade=Severidade.ALTA,
        titulo="Empresa com 10 dias de existência ao ser contratada",
        descricao="Fictício.",
        contratos=["00000000000191-2-000001/2024"],
        fornecedores=["11222333000181"],
    )
    rel = relatorio_de_um_alerta(alerta, orgao_nome="PREFEITURA DE TESTE")
    assert rel.orgao_cnpj == "00000000000191" and rel.data_inicial == date(2024, 1, 1)

    class Uma:
        nomes = ["teste"]

        async def contrato(self, id_pncp):
            c = Contrato(
                id=id_pncp,
                orgao_cnpj="00000000000191",
                orgao_nome="PREFEITURA DE TESTE",
                fornecedor_documento="11222333000181",
                fornecedor_nome="FORNECEDOR A LTDA",
                objeto="Material",
                valor_global=50_000.0,
                data_assinatura=date(2024, 5, 11),
            )
            return c, {}

        async def documentos(self, id_pncp):
            return []

        async def termos(self, id_pncp):
            return []

        async def empresa(self, cnpj):
            return Empresa(
                cnpj=cnpj, razao_social="FORNECEDOR A LTDA", data_inicio_atividade=date(2024, 5, 1)
            )

        async def sancoes(self, documentos):
            return {}

    d = asyncio.run(montar(rel, 1, Uma(), agora=AGORA))
    assert d.numero == 1 and d.fornecedores[0].dias_de_empresa_no_primeiro_contrato == 10
    assert d.fornecedores[0].posicao is None  # sem ranking numa análise de um alerta só


def test_cli_dossie_demo(tmp_path, monkeypatch, capsys):
    from holofote import cli

    monkeypatch.setattr(sys, "argv", ["holofote", "dossie", "--demo"])
    cli.main()
    assert "--demo --alerta 1" in capsys.readouterr().out

    saida = tmp_path / "dossie"
    monkeypatch.setattr(
        sys, "argv", ["holofote", "dossie", "--demo", "--alerta", "1", "--saida", str(saida)]
    )
    cli.main()
    out = capsys.readouterr().out
    assert out.startswith("Dossiê do alerta 1 (Empresa recém-aberta)")
    assert "Dados fictícios" in out
    assert (saida / "index.html").exists()


def test_cli_dossie_sem_consulta(tmp_path, monkeypatch, capsys):
    from holofote import cli

    arq = tmp_path / "a.json"
    arq.write_text(relatorio_demo().model_dump_json(), encoding="utf-8")
    saida = tmp_path / "d"
    monkeypatch.setattr(
        sys,
        "argv",
        ["holofote", "dossie", str(arq), "--alerta", "2", "--sem-consulta", "--saida", str(saida)],
    )
    cli.main()
    assert "nomes reais" in capsys.readouterr().out
    assert "Fontes consultadas: nenhuma" in (saida / "index.html").read_text(encoding="utf-8")


def test_cli_dossie_alerta_que_nao_existe(tmp_path, monkeypatch):
    from holofote import cli

    monkeypatch.setattr(sys, "argv", ["holofote", "dossie", "--demo", "--alerta", "999"])
    with pytest.raises(SystemExit, match="não há alerta 999"):
        cli.main()


def test_ferramenta_mcp(monkeypatch, tmp_path):
    from holofote import dossie, servidor

    monkeypatch.setattr(dossie, "FontesPublicas", lambda *a, **kw: FontesDemo())
    alerta = relatorio_demo().alertas[0]
    r = asyncio.run(servidor.montar_dossie(alerta=alerta, salvar_em=str(tmp_path / "d")))
    assert r["numero"] == 1 and r["linha_do_tempo"] and r["pedido_lai"]
    assert r["como_conferir"]["o_que_conferir"]
    assert (tmp_path / "d" / "index.html").exists() and r["pasta"].endswith("d")
    with pytest.raises(ValueError):
        asyncio.run(servidor.montar_dossie())


def test_fontes_embutidas_nas_paginas():
    from holofote.estilo import css_fontes
    from holofote.relatorio_html import gerar_html as relatorio

    css = css_fontes()
    assert css.count("@font-face") == 2 and "data:font/woff2;base64," in css
    assert css in relatorio(relatorio_demo())
    assert css in gerar_html(_montar("empresa_recente"))
