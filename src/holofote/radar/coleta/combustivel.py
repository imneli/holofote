"""Preços de combustível: itens das compras no PNCP e o levantamento de preços da ANP."""

from __future__ import annotations

from collections.abc import Callable

from holofote.fontes import ItensPNCP, PrecosANP
from holofote.http import ErroFonte
from holofote.radar.coleta.fila import Fila, na_fila
from holofote.radar.coleta.modelo import Coleta
from holofote.radar.combustivel import (
    anos_da_janela,
    compras_de_combustivel,
    itens_de_combustivel,
)


async def coletar_combustivel(
    coleta: Coleta,
    itens: ItensPNCP,
    anp: PrecosANP,
    avisar: Callable[[str], None] = lambda _msg: None,
    *,
    fila: Fila | None = None,
) -> None:
    """Itens de combustível (com preço homologado) e os preços da ANP da época.

    Poucas requisições: só as compras cujo contrato fala de combustível (uma chamada por
    compra) e só os itens de combustível em litro (uma chamada por item)."""
    compras = compras_de_combustivel(coleta.contratos)
    if not compras:
        return
    async with na_fila(fila):
        avisar(f"Conferindo o preço do litro em {len(compras)} compras de combustível...")
        achados, falhas = await itens_de_combustivel(itens, compras)
    if falhas:
        avisar(f"⚠️  {falhas} compra(s) de combustível sem itens no PNCP agora; ficaram de fora.")
    if not achados:
        return
    try:
        coleta.precos_anp = await anp.carregar(anos_da_janela(achados, coleta.contratos))
    except ErroFonte as e:
        avisar(f"⚠️  Preços da ANP indisponíveis ({e}); seguindo sem a regra de combustível.")
        return
    coleta.itens_combustivel = achados
