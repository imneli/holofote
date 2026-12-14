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
        "buscar_municipio",
        "analisar_orgao_publico",
        "analisar_rede_de_orgaos",
    }
