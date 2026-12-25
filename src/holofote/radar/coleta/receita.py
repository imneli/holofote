"""Cadastro dos fornecedores na Receita Federal (BrasilAPI) e modalidade das compras (PNCP)."""

from __future__ import annotations

from collections.abc import Callable

from holofote.fontes import PNCP, ConsultaCNPJ
from holofote.modelos import Contrato, Empresa
from holofote.radar.coleta.fila import Fila, na_fila
from holofote.radar.regras import candidatos_fracionamento


async def cadastro_dos_fornecedores(
    contratos: list[Contrato], cnpj: ConsultaCNPJ
) -> tuple[dict[str, Empresa], list[str]]:
    """Cadastro de cada empresa fornecedora. Retorna (empresas, CNPJs que falharam)."""
    fornecedores = {c.fornecedor_documento for c in contratos if c.fornecedor_e_empresa}
    return await cnpj.varias(sorted(fornecedores))


async def com_modalidades(
    pncp: PNCP,
    contratos: list[Contrato],
    avisar: Callable[[str], None] = lambda _msg: None,
    *,
    fila: Fila | None = None,
) -> list[Contrato]:
    """Preenche a modalidade (dispensa, pregão...) só das compras candidatas a fracionamento:
    o PNCP não a traz na lista de contratos e cada compra custa uma requisição."""
    if not (suspeitas := candidatos_fracionamento(contratos)):
        return contratos
    async with na_fila(fila):
        avisar(f"Verificando a modalidade de {len(suspeitas)} compras suspeitas...")
        return await pncp.com_modalidades(contratos, suspeitas)
