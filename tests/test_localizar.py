from datetime import date

import httpx
import pytest
import respx

from holofote.fontes import PNCP
from holofote.localizar import (
    ErroMunicipio,
    fatia_da_prefeitura,
    janela_de_busca,
    maiores_orgaos_municipais,
    orgaos_da_cidade,
    prefeitura,
    resolver_municipio,
    separar_uf,
)
from holofote.modelos import OrgaoPublico

IBGE_MG = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/MG/municipios"
IBGE_TODOS = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
PNCP_CONTRATACOES = "https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao"


def _mun(codigo: int, nome: str, uf: str) -> dict:
    return {
        "id": codigo,
        "nome": nome,
        "microrregiao": {"mesorregiao": {"UF": {"sigla": uf, "regiao": {"nome": "Sudeste"}}}},
    }


def _contratacao(cnpj: str, nome: str, esfera: str = "M", ibge: str = "3100001") -> dict:
    return {
        "orgaoEntidade": {"cnpj": cnpj, "razaoSocial": nome, "esferaId": esfera, "poderId": "E"},
        "unidadeOrgao": {"codigoIbge": ibge, "municipioNome": "Vila Serena"},
    }


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Uberlândia MG", ("Uberlândia", "MG")),
        ("Uberlândia/mg", ("Uberlândia", "MG")),
        ("São João del Rei - MG", ("São João del Rei", "MG")),
        ("Rio Branco, AC", ("Rio Branco", "AC")),
        ("Uberlândia", ("Uberlândia", None)),
        ("Embu das Artes", ("Embu das Artes", None)),  # "es" não é UF
        ("Pau dos Ferros XX", ("Pau dos Ferros XX", None)),
    ],
)
def test_separar_uf(texto, esperado):
    assert separar_uf(texto) == esperado


@respx.mock
async def test_resolver_prefere_nome_exato():
    respx.get(IBGE_MG).respond(
        200, json=[_mun(1, "Monte Carmelo", "MG"), _mun(2, "Carmelópolis", "MG")]
    )
    # "carmelo" também casa com Carmelópolis por substring, mas o exato ganha
    assert (await resolver_municipio("monte carmelo mg")).codigo_ibge == "1"


@respx.mock
async def test_resolver_ambiguo_sugere_uf():
    respx.get(IBGE_TODOS).respond(
        200, json=[_mun(1, "Santa Luzia", "MG"), _mun(2, "Santa Luzia", "BA")]
    )
    with pytest.raises(ErroMunicipio, match="mais de uma cidade.*UF"):
        await resolver_municipio("Santa Luzia")


@respx.mock
async def test_resolver_nao_encontrada():
    respx.get(IBGE_MG).respond(200, json=[_mun(1, "Uberaba", "MG")])
    with pytest.raises(ErroMunicipio, match="Não achei"):
        await resolver_municipio("Cidade Inventada MG")


def test_janela_minima_de_90_dias():
    assert janela_de_busca(date(2024, 11, 1), date(2024, 11, 30)) == (
        date(2024, 9, 1),
        date(2024, 11, 30),
    )
    longa = (date(2024, 1, 1), date(2024, 11, 30))
    assert janela_de_busca(*longa) == longa


@respx.mock
async def test_orgaos_do_municipio_pagina_filtra_e_ordena():
    def responder(request: httpx.Request) -> httpx.Response:
        p = request.url.params
        assert p["codigoMunicipioIbge"] == "3100001"
        if p["codigoModalidadeContratacao"] != "6":
            return httpx.Response(204)
        if p["pagina"] == "1":
            dados = [
                _contratacao("00000000000200", "CAMARA MUNICIPAL DE VILA SERENA"),
                _contratacao("00000000000300", "ESTADO FICTICIO", esfera="E"),
            ]
        else:
            dados = [
                _contratacao("00000000000100", "MUNICIPIO DE VILA SERENA"),
                _contratacao("00000000000100", "MUNICIPIO DE VILA SERENA"),
                # a API às vezes devolveria outra cidade: tem que ser descartada
                _contratacao("00000000000900", "MUNICIPIO DE OUTRA", ibge="3199999"),
            ]
        return httpx.Response(200, json={"data": dados, "totalPaginas": 2})

    respx.get(PNCP_CONTRATACOES).mock(side_effect=responder)
    orgaos = await PNCP().orgaos_do_municipio("3100001", date(2024, 11, 1), date(2024, 11, 30))
    assert [(o.cnpj, o.contratacoes) for o in orgaos] == [
        ("00000000000100", 2),
        ("00000000000200", 1),
        ("00000000000300", 1),
    ]
    assert prefeitura(orgaos).cnpj == "00000000000100"


@respx.mock
async def test_orgaos_da_cidade_usa_janela_minima():
    respx.get(IBGE_MG).respond(200, json=[_mun(3100001, "Vila Serena", "MG")])
    rota = respx.get(PNCP_CONTRATACOES).respond(204)
    municipio, orgaos = await orgaos_da_cidade(
        "Vila Serena MG", date(2024, 11, 1), date(2024, 11, 30)
    )
    assert municipio.codigo_ibge == "3100001" and orgaos == []
    inicios = {c.request.url.params["dataInicial"] for c in rota.calls}
    assert "20240901" in inicios


def _org(cnpj, nome, n, esfera="M", poder="E"):
    return OrgaoPublico(cnpj=cnpj, nome=nome, esfera=esfera, poder=poder, contratacoes=n)


def test_prefeitura_pelo_nome_mesmo_com_menos_contratacoes():
    orgaos = [
        _org("1", "DEPARTAMENTO MUNICIPAL DE AGUA", 90),
        _org("2", "MUNICÍPIO DE VILA SERENA", 40),
    ]
    assert prefeitura(orgaos).cnpj == "2"


def test_sem_orgao_com_nome_de_prefeitura_nao_chuta():
    orgaos = [
        _org("1", "CAMARA MUNICIPAL", 99, poder="L"),
        _org("2", "FUNDO MUNICIPAL DE SAUDE", 30),
        _org("4", "GOVERNO DO ESTADO", 500, esfera="E"),
    ]
    assert prefeitura(orgaos) is None


def test_capital_com_subprefeituras():
    # recorte real de São Paulo: a "prefeitura regional" publica mais que o município
    orgaos = [
        _org("1", "FUNDO MUNICIPAL DE SAUDE - FMS", 577),
        _org("2", "PREFEITURA REGIONAL SAPOPEMBA", 40),
        _org("3", "SMSUB - SUBPREFEITURA CAPELA DO SOCORRO", 40),
        _org("4", "MUNICIPIO DE SAO PAULO", 26),
    ]
    principal = prefeitura(orgaos, "São Paulo")
    assert principal.cnpj == "4"
    assert fatia_da_prefeitura(orgaos, principal) < 0.05
    assert [o.cnpj for o in maiores_orgaos_municipais(orgaos, 2)] == ["1", "2"]


def test_prefeitura_prefere_o_nome_da_cidade():
    orgaos = [
        _org("1", "MUNICIPIO DE OUTRA CIDADE", 90),
        _org("2", "PREFEITURA MUNICIPAL DE VILA SERENA", 10),
    ]
    assert prefeitura(orgaos, "Vila Serena").cnpj == "2"
