"""Cadastro dos fornecedores na Receita Federal (BrasilAPI) e modalidade das compras (PNCP)."""

from __future__ import annotations

from collections.abc import Callable

from holofote.fontes import PNCP, ConsultaCNPJ
from holofote.modelos import Contrato, Empresa
from holofote.radar.coleta.fila import Fila, na_fila
from holofote.radar.credenciamento import REGRAS_DE_VALOR
from holofote.radar.regras import REGRAS, candidatos_fracionamento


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


def compras_de_valor(contratos: list[Contrato], empresas: dict[str, Empresa]) -> set[str]:
    """Compras dos contratos que as regras de valor apontariam e cuja compra ainda não foi
    consultada: só nelas vale saber se o valor é o de um credenciamento inteiro."""
    apontados = {
        cid
        for nome in REGRAS_DE_VALOR
        for a in REGRAS[nome](contratos, empresas)
        for cid in a.contratos
    }
    return {
        c.compra_id
        for c in contratos
        if c.id in apontados and c.compra_id and c.modalidade_id is None
    }


async def com_credenciamentos(
    pncp: PNCP,
    contratos: list[Contrato],
    empresas: dict[str, Empresa],
    avisar: Callable[[str], None] = lambda _msg: None,
    *,
    fila: Fila | None = None,
) -> list[Contrato]:
    """Preenche modalidade, amparo legal e valores da compra dos contratos que as regras de
    valor apontariam, para descontar o valor de credenciamentos (radar/credenciamento.py).
    Os outros contratos da mesma compra (os outros credenciados) recebem os mesmos dados."""
    if not (compras := compras_de_valor(contratos, empresas)):
        return contratos
    async with na_fila(fila):
        avisar(f"Conferindo se {len(compras)} compras são credenciamentos...")
        return await pncp.com_modalidades(contratos, compras)
