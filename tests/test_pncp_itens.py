from datetime import date

import pytest
import respx

from holofote.fontes import ItensPNCP
from holofote.fontes.pncp_itens import TAMANHO_PAGINA_ITENS, item_de_pncp
from holofote.http import ClienteHTTP

COMPRA = "00000000000191-1-000042/2025"
BASE = "https://pncp.gov.br/api/pncp/v1/orgaos/00000000000191/compras/2025/42/itens"

# Recorte fictício no formato de /v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens
ITEM = {
    "numeroItem": 1,
    "descricao": "PAPEL A4 75G \r\nRESMA COM 500 FOLHAS",
    "materialOuServico": "M",
    "unidadeMedida": "RESMA ",
    "quantidade": 100.0,
    "valorUnitarioEstimado": 30.5,
    "situacaoCompraItemNome": "Homologado",
    "temResultado": True,
    "catalogo": None,
    "catalogoCodigoItem": None,
    "ncmNbsCodigo": None,
}
RESULTADO = {
    "niFornecedor": "11.222.333/0001-81",
    "nomeRazaoSocialFornecedor": "FORNECEDOR A LTDA",
    "quantidadeHomologada": 100.0,
    "valorUnitarioHomologado": 25.0,
    "valorTotalHomologado": 2500.0,
    "dataResultado": "2025-03-10",
    "dataCancelamento": None,
}


def _cliente() -> ItensPNCP:
    return ItensPNCP(ClienteHTTP("https://pncp.gov.br/api/pncp", espera_base=0))


def test_converte_item():
    i = item_de_pncp(COMPRA, ITEM)
    assert i.descricao == "PAPEL A4 75G RESMA COM 500 FOLHAS"
    assert i.material and i.unidade == "RESMA"
    assert i.valor_unitario_estimado == 30.5
    assert i.codigo_catalogo is None


def test_converte_codigo_de_catalogo():
    i = item_de_pncp(
        COMPRA, ITEM | {"catalogo": {"id": 2, "nome": "Outros"}, "catalogoCodigoItem": 1234}
    )
    assert i.catalogo == "Outros" and i.codigo_catalogo == "1234"


@respx.mock
async def test_itens_pede_pagina_grande_e_percorre_paginas():
    rota = respx.get(BASE)
    cheia = [ITEM | {"numeroItem": n} for n in range(1, TAMANHO_PAGINA_ITENS + 1)]
    rota.side_effect = [
        respx.MockResponse(200, json=cheia),
        respx.MockResponse(200, json=[ITEM | {"numeroItem": TAMANHO_PAGINA_ITENS + 1}]),
    ]
    itens = await _cliente().itens(COMPRA)
    assert len(itens) == TAMANHO_PAGINA_ITENS + 1
    # Sem tamanhoPagina o PNCP devolve só 10 itens: o pedido tem de dizer o tamanho.
    assert rota.calls[0].request.url.params["tamanhoPagina"] == str(TAMANHO_PAGINA_ITENS)
    assert rota.calls[1].request.url.params["pagina"] == "2"


@respx.mock
async def test_compra_sem_itens():
    respx.get(BASE).respond(204)
    assert await _cliente().itens(COMPRA) == []


@respx.mock
async def test_resultados_so_dos_itens_com_resultado():
    rota = respx.get(f"{BASE}/1/resultados").respond(200, json=[RESULTADO])
    sem = item_de_pncp(COMPRA, ITEM | {"numeroItem": 2, "temResultado": False})
    com, outro = await _cliente().com_resultados([item_de_pncp(COMPRA, ITEM), sem])
    assert rota.call_count == 1
    assert outro.resultados == []
    r = com.resultados[0]
    assert r.fornecedor_documento == "11222333000181"
    assert r.valor_unitario == 25.0 and r.data == date(2025, 3, 10) and not r.cancelado


async def test_identificador_invalido():
    with pytest.raises(ValueError):
        await _cliente().itens("compra-sem-formato")
