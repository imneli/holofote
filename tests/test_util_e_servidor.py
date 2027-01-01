from holofote.servidor import mcp
from holofote.util import cnpj_valido, formatar_reais, normalizar


def test_cnpj_valido():
    assert cnpj_valido("11.222.333/0001-81")
    assert not cnpj_valido("11.222.333/0001-82")
    assert not cnpj_valido("00000000000000")
    assert not cnpj_valido("123")


def test_normalizar():
    assert normalizar("  São   PAULO ") == "sao paulo"


def test_formatar_reais():
    assert formatar_reais(1234567.891) == "R$ 1.234.567,89"


async def test_servidor_expoe_ferramentas():
    nomes = {t.name for t in await mcp.list_tools()}
    assert nomes == {
        "buscar_contratos",
        "consultar_empresa",
        "consultar_sancoes",
        "buscar_municipio",
        "listar_orgaos_do_municipio",
        "analisar_orgao_publico",
        "analisar_rede_de_orgaos",
        "listar_cidades_vizinhas",
        "analisar_cidade_e_vizinhas",
        "explicar_alerta",
        "montar_dossie",
    }


def test_formatos_curtos_do_relatorio():
    from holofote.relatorio_html import _nome_orgao, _reais_curto

    assert _reais_curto(149_035_620.31) == "R$ 149,0 mi"
    assert _reais_curto(643_431.29) == "R$ 643.431,29"
    assert _nome_orgao("MUNICIPIO DE MONTE CARMELO") == "Monte Carmelo"
    assert _nome_orgao("CONSORCIO PUBLICO DE SAUDE") == "Consorcio Publico de Saude"
