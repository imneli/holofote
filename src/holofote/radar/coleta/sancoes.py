"""Empresas punidas (CEIS/CNEP, da CGU) entre os fornecedores."""

from __future__ import annotations

from collections.abc import Callable

from holofote.fontes import CadastroSancoes
from holofote.http import ErroFonte
from holofote.radar.coleta.modelo import Coleta


async def coletar_sancoes(
    coleta: Coleta, sancoes: CadastroSancoes, avisar: Callable[[str], None] = lambda _msg: None
) -> None:
    """Guarda na coleta as sanções dos fornecedores e a data da lista. Falha de fonte vira
    aviso: a análise segue sem a regra (e o relatório diz que a lista não foi consultada)."""
    avisar("Conferindo a lista de empresas punidas (CEIS/CNEP, CGU)...")
    try:
        coleta.sancoes = await sancoes.das_empresas(
            {c.fornecedor_documento for c in coleta.contratos}
        )
        coleta.lista_sancoes = sancoes.data_lista
    except ErroFonte as e:
        avisar(f"⚠️  Lista de empresas punidas indisponível ({e}); seguindo sem ela.")
