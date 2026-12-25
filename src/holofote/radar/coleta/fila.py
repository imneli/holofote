"""Fila do PNCP: as fontes de uma análise rodam ao mesmo tempo, mas só uma etapa por vez fala
com o PNCP, que limita requisições (HTTP 429). Cada etapa mantém a concorrência que já tinha;
o ganho vem de esperar o PNCP enquanto Receita, CGU, Anvisa, ANP e Querido Diário respondem."""

from __future__ import annotations

import asyncio
from contextlib import AbstractAsyncContextManager, nullcontext

Fila = asyncio.Lock


def na_fila(fila: Fila | None) -> AbstractAsyncContextManager[object]:
    """`async with na_fila(fila):` espera a vez no PNCP (sem fila, segue direto)."""
    return fila if fila is not None else nullcontext()
