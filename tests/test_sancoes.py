"""Regra empresa_punida e conector do CEIS/CNEP (CGU). Dados 100% fictícios."""

from __future__ import annotations

import io
import zipfile
from datetime import date

import httpx
import pytest
import respx

from holofote.fontes.sancoes import CadastroSancoes, ler_csv
from holofote.modelos import Sancao, Severidade
from holofote.radar.sancoes import alcance, empresa_punida

CNPJ = "11222333000181"
FILIAL = "11222333000262"

CABECALHO = (
    '"CADASTRO";"CÓDIGO DA SANÇÃO";"TIPO DE PESSOA";"CPF OU CNPJ DO SANCIONADO";'
    '"NOME DO SANCIONADO";"NOME INFORMADO PELO ÓRGÃO SANCIONADOR";'
    '"RAZÃO SOCIAL - CADASTRO RECEITA";"NOME FANTASIA - CADASTRO RECEITA";"NÚMERO DO PROCESSO";'
    '"CATEGORIA DA SANÇÃO";"DATA INÍCIO SANÇÃO";"DATA FINAL SANÇÃO";"DATA PUBLICAÇÃO";'
    '"PUBLICAÇÃO";"DETALHAMENTO DO MEIO DE PUBLICAÇÃO";"DATA DO TRÂNSITO EM JULGADO";'
    '"ABRAGÊNCIA DA SANÇÃO";"ÓRGÃO SANCIONADOR";"UF ÓRGÃO SANCIONADOR";'
    '"ESFERA ÓRGÃO SANCIONADOR";"FUNDAMENTAÇÃO LEGAL";"DATA ORIGEM INFORMAÇÃO";'
    '"ORIGEM INFORMAÇÕES";"OBSERVAÇÕES"'
)


def _linha(codigo, doc, categoria, inicio, fim, abrangencia, orgao, uf, esfera):
    campos = [
        "CEIS", codigo, "J", doc, "EMPRESA FICTICIA LTDA", "", "EMPRESA FICTICIA LTDA", "",
        "123", categoria, inicio, fim, "", "", "", "", abrangencia, orgao, uf, esfera,
        "LEI 14133", "", "", "",
    ]  # fmt: skip
    return ";".join(f'"{c}"' for c in campos)


def _csv(*linhas: str) -> bytes:
    return ("\r\n".join([CABECALHO, *linhas]) + "\r\n").encode("latin-1")


def sancao(**kw) -> Sancao:
    base = dict(
        cadastro="CEIS",
        codigo="1",
        documento=CNPJ,
        nome="EMPRESA FICTICIA LTDA",
        categoria="Impedimento/proibição de contratar com prazo determinado",
        data_inicio=date(2024, 1, 1),
        data_fim=date(2025, 1, 1),
        abrangencia="Em todos os Poderes da Esfera do órgão sancionador",
        orgao_sancionador="Prefeitura Municipal de Vila Serena",
        uf_sancionador="MG",
        esfera_sancionador="MUNICIPAL",
    )
    return Sancao(**(base | kw))


@pytest.fixture
def municipal(contrato):
    """Contrato da prefeitura (fictícia) de Vila Serena (MG)."""

    def fabricar(**kw):
        base = dict(orgao_esfera="M", uf="MG", municipio="Vila Serena")
        return contrato(**(base | kw))

    return fabricar


# ------------------------------------------------------------------ leitura do CSV


def test_ler_csv_fica_so_com_sancoes_que_impedem_contratar():
    conteudo = _csv(
        _linha("1", "11.222.333/0001-81", "Declaração de Inidoneidade com prazo determinado",
               "01/02/2024", "01/02/2026", "Todas as Esferas em todos os Poderes",
               "Tribunal Fictício", "SP", "ESTADUAL"),
        _linha("2", CNPJ, "Multa", "01/02/2024", "", "", "Órgão X", "SP", "FEDERAL"),
        _linha("3", "123", "Suspensão", "01/02/2024", "", "", "Órgão Y", "SP", "FEDERAL"),
    )  # fmt: skip
    sancoes = ler_csv(conteudo, "ceis")
    assert len(sancoes) == 1
    s = sancoes[0]
    assert s.documento == CNPJ and s.cadastro == "CEIS"
    assert s.data_inicio == date(2024, 2, 1) and s.data_fim == date(2026, 2, 1)
    assert s.esfera_sancionador == "ESTADUAL"


def test_sem_data_final_vale_sem_prazo():
    s = sancao(data_fim=None)
    assert s.vigente_em(date(2099, 1, 1))
    assert not s.vigente_em(date(2023, 12, 31))


# ------------------------------------------------------------------ alcance


def test_inidoneidade_vale_para_todos(municipal):
    s = sancao(
        categoria="Declaração de Inidoneidade com prazo determinado",
        orgao_sancionador="Tribunal de Justiça de Outro Estado",
        uf_sancionador="AM",
        esfera_sancionador="ESTADUAL",
    )
    assert alcance(s, municipal())[0] == Severidade.ALTA


def test_punicao_da_propria_prefeitura_e_grave(municipal):
    assert alcance(sancao(), municipal())[0] == Severidade.ALTA


def test_punicao_de_outra_prefeitura_nao_alcanca(municipal):
    s = sancao(orgao_sancionador="Prefeitura Municipal de Monte Alto")
    assert alcance(s, municipal())[0] == Severidade.BAIXA


def test_orgao_municipal_sem_nome_da_cidade_fica_em_duvida(municipal):
    s = sancao(orgao_sancionador="Fundo Municipal de Saúde")
    assert alcance(s, municipal())[0] == Severidade.MEDIA


def test_punicao_estadual_de_outro_estado_nao_alcanca(contrato):
    c = contrato(orgao_esfera="E", uf="MG")
    s = sancao(
        orgao_sancionador="Secretaria de Saúde", uf_sancionador="PE", esfera_sancionador="ESTADUAL"
    )
    assert alcance(s, c)[0] == Severidade.BAIXA


def test_punicao_federal_vale_para_orgao_federal(contrato):
    c = contrato(orgao_esfera="F", uf="DF")
    s = sancao(
        orgao_sancionador="Ministério Fictício", uf_sancionador="DF", esfera_sancionador="FEDERAL"
    )
    assert alcance(s, c)[0] == Severidade.ALTA


def test_so_no_orgao_sancionador_fica_em_duvida(municipal):
    s = sancao(abrangencia="No órgão sancionador", orgao_sancionador="Secretaria de Obras")
    sev, motivo = alcance(s, municipal())
    assert sev == Severidade.MEDIA and "confira" in motivo


# ------------------------------------------------------------------ a regra


def test_contrato_durante_a_punicao_gera_alerta(municipal):
    c = municipal(data_assinatura=date(2024, 6, 1))
    alertas = empresa_punida([c], {CNPJ: [sancao()]})
    assert len(alertas) == 1
    a = alertas[0]
    assert a.regra == "empresa_punida" and a.severidade == Severidade.ALTA
    assert a.contratos == [c.id] and a.fornecedores == [CNPJ]
    assert "Vila Serena" in a.descricao


def test_contrato_antes_ou_depois_da_punicao_nao_gera_alerta(municipal):
    antes = municipal(data_assinatura=date(2023, 12, 1))
    depois = municipal(data_assinatura=date(2025, 6, 1))
    assert empresa_punida([antes, depois], {CNPJ: [sancao()]}) == []


def test_um_alerta_por_fornecedor_com_a_punicao_de_maior_alcance(municipal):
    c = municipal(data_assinatura=date(2024, 6, 1))
    sancoes = [
        sancao(codigo="1", orgao_sancionador="Prefeitura Municipal de Monte Alto"),
        sancao(codigo="2"),  # da própria Vila Serena
    ]
    alertas = empresa_punida([c], {CNPJ: sancoes})
    assert len(alertas) == 1
    assert alertas[0].severidade == Severidade.ALTA
    assert len(alertas[0].evidencias["punicoes"]) == 2
    assert "1 outra(s)" in alertas[0].descricao


def test_uma_punicao_de_outra_cidade_nao_vira_alerta(municipal):
    """Não impedia o contrato e, sozinha, é comum: ficaria só ruído."""
    c = municipal(data_assinatura=date(2024, 6, 1))
    s = sancao(orgao_sancionador="Prefeitura Municipal de Monte Alto")
    assert empresa_punida([c], {CNPJ: [s]}) == []


def test_varias_punicoes_em_outras_cidades_viram_alerta_leve(municipal):
    c = municipal(data_assinatura=date(2024, 6, 1))
    sancoes = [
        sancao(codigo=str(i), orgao_sancionador=f"Prefeitura Municipal de Cidade {i}")
        for i in range(3)
    ]
    alertas = empresa_punida([c], {CNPJ: sancoes})
    assert len(alertas) == 1 and alertas[0].severidade == Severidade.BAIXA
    assert "3 punições" in alertas[0].titulo


def test_punicao_de_outro_estabelecimento_cai_um_nivel(municipal):
    c = municipal(data_assinatura=date(2024, 6, 1))
    alertas = empresa_punida([c], {CNPJ: [sancao(documento=FILIAL)]})
    assert alertas[0].severidade == Severidade.MEDIA
    assert FILIAL in alertas[0].descricao


# ------------------------------------------------------------------ conector


def _zip(conteudo: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("arquivo.csv", conteudo)
    return buf.getvalue()


@respx.mock
async def test_cadastro_baixa_tenta_o_dia_anterior_e_acha_filial(tmp_path):
    hoje = date(2026, 3, 10)
    base = "https://portaldatransparencia.gov.br/download-de-dados"
    respx.get(f"{base}/ceis/20260310").respond(403)  # arquivo de hoje ainda não saiu
    linha = _linha("9", FILIAL, "Suspensão", "01/01/2026", "", "No órgão sancionador",
                   "Órgão Fictício", "SP", "FEDERAL")  # fmt: skip
    respx.get(f"{base}/ceis/20260309").respond(200, content=_zip(_csv(linha)))
    respx.get(f"{base}/cnep/20260310").respond(200, content=_zip(_csv()))

    async with httpx.AsyncClient(follow_redirects=True) as client:
        cadastro = CadastroSancoes(pasta=tmp_path, client=client, hoje=hoje)
        achadas = await cadastro.das_empresas({CNPJ, "99888777000166"})

    assert cadastro.data_lista == date(2026, 3, 9)
    assert list(achadas) == [CNPJ]  # a punição é da filial, mesma empresa (CNPJ raiz)
    assert achadas[CNPJ][0].documento == FILIAL
    assert (tmp_path / "20260309_ceis.zip").exists()  # guardado no cache


@respx.mock
async def test_pedidos_simultaneos_baixam_a_lista_uma_vez(tmp_path):
    import asyncio

    base = "https://portaldatransparencia.gov.br/download-de-dados"
    ceis = respx.get(f"{base}/ceis/20260310").respond(200, content=_zip(_csv()))
    respx.get(f"{base}/cnep/20260310").respond(200, content=_zip(_csv()))
    async with httpx.AsyncClient(follow_redirects=True) as client:
        cadastro = CadastroSancoes(pasta=tmp_path, client=client, hoje=date(2026, 3, 10))
        await asyncio.gather(cadastro.das_empresas({CNPJ}), cadastro.das_empresas({CNPJ}))
    assert ceis.call_count == 1
