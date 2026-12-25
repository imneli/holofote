"""Preços de remédios: lista CMED (Anvisa) e itens das compras de remédio no PNCP."""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from collections.abc import Callable

from holofote.fontes import ItensPNCP, ListaCMED
from holofote.fontes.pncp_itens import ItemCompra
from holofote.http import ErroFonte
from holofote.modelos import Contrato
from holofote.radar.coleta.fila import Fila, na_fila
from holofote.radar.coleta.modelo import Coleta
from holofote.radar.remedios import IndiceCMED, casar

MAXIMO_COMPRAS_REMEDIOS = 40
"""Compras de remédio cujos itens são baixados por análise (1 chamada ao PNCP cada, mais 1 por
item casado com a CMED): o PNCP limita requisições (HTTP 429)."""
_OBJETO_REMEDIO = re.compile(r"medicament|f[aá]rmaco|farmac[eê]utic|rem[eé]dio", re.IGNORECASE)


def compras_de_remedio(contratos: list[Contrato]) -> list[str]:
    """Compras de origem de contratos de remédio, das que têm mais contratos para as que têm
    menos (as primeiras são as atas de registro de preço com vários fornecedores)."""
    contagem: dict[str, int] = defaultdict(int)
    for c in contratos:
        if c.compra_id and _OBJETO_REMEDIO.search(c.objeto):
            contagem[c.compra_id] += 1
    return sorted(contagem, key=lambda k: (-contagem[k], k))


async def coletar_remedios(
    coleta: Coleta,
    cmed: ListaCMED,
    itens: ItensPNCP,
    avisar: Callable[[str], None] = lambda _msg: None,
    *,
    fila: Fila | None = None,
) -> None:
    """Baixa a lista CMED e os itens das compras de remédio, e o preço homologado só dos itens
    que casaram com a CMED. Falha de fonte vira aviso: a análise segue sem a regra."""
    compras = compras_de_remedio(coleta.contratos)
    if not compras:
        return
    try:
        avisar("Baixando a lista de preços de remédios da CMED (Anvisa)...")
        indice = IndiceCMED.montar(await cmed.carregar())
    except ErroFonte as e:
        avisar(f"⚠️  Lista de preços da CMED indisponível ({e}); seguindo sem ela.")
        return
    if len(compras) > MAXIMO_COMPRAS_REMEDIOS:
        avisar(
            f"⚠️  {len(compras)} compras de remédio; conferindo os itens das "
            f"{MAXIMO_COMPRAS_REMEDIOS} com mais contratos."
        )
        compras = compras[:MAXIMO_COMPRAS_REMEDIOS]
    sem = asyncio.Semaphore(3)

    async def da_compra(compra_id: str) -> list[ItemCompra]:
        async with sem:
            try:
                return await itens.itens(compra_id)
            except (ErroFonte, ValueError):
                return []

    async with na_fila(fila):
        avisar(f"Conferindo os itens de {len(compras)} compra(s) de remédio no PNCP...")
        lotes = await asyncio.gather(*(da_compra(c) for c in compras))
        casados = [i for lote in lotes for i in lote if i.tem_resultado and casar(i, indice)]
        try:
            coleta.itens_remedios = await itens.com_resultados(casados, concorrencia=3)
        except ErroFonte as e:
            avisar(f"⚠️  Preços homologados indisponíveis no PNCP ({e}); seguindo sem eles.")
            return
    coleta.cmed = indice
