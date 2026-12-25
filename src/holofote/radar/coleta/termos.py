"""Termos aditivos dos contratos (API de integração do PNCP)."""

from __future__ import annotations

from collections.abc import Callable

from holofote.fontes import PNCP
from holofote.radar.aditivos import elegiveis_aditivos
from holofote.radar.coleta.fila import Fila, na_fila
from holofote.radar.coleta.modelo import Coleta


async def conferir_termos(
    pncp: PNCP,
    coletas: list[Coleta],
    orcamento: int,
    avisar: Callable[[str], None] = lambda _msg: None,
    *,
    fila: Fila | None = None,
) -> None:
    """Busca os termos aditivos dos contratos de maior valor, até `orcamento` contratos no
    total (somando todos os órgãos), e guarda em cada coleta o que achou e o que faltou."""
    elegiveis = sorted(
        ((c, col) for col in coletas for c in elegiveis_aditivos(col.contratos)),
        key=lambda par: (-(par[0].valor_inicial or par[0].valor_global), par[0].id),
    )
    escolhidos = elegiveis[:orcamento]
    if not escolhidos:
        return
    async with na_fila(fila):
        avisar(f"Conferindo os termos aditivos de {len(escolhidos)} contratos...")
        termos, sem_termos = await pncp.termos_dos_contratos({c.id for c, _ in escolhidos})
    if sem_termos:
        avisar(f"⚠️  Termos de {len(sem_termos)} contrato(s) indisponíveis; seguindo sem eles.")
    if fora := len(elegiveis) - len(escolhidos):
        avisar(f"⚠️  {fora} contrato(s) de menor valor ficaram sem os termos conferidos (limite).")
    falhou = set(sem_termos)
    for col in coletas:
        ids = {c.id for c in col.contratos}
        col.termos = {k: v for k, v in termos.items() if k in ids}
        col.termos_nao_verificados = sorted(ids & falhou)
        col.termos_fora_do_limite = sum(1 for _, dona in elegiveis[orcamento:] if dona is col)
