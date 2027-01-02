"""Conectores de fontes de dados públicos. Cada fonte converte para `holofote.modelos`."""

from holofote.fontes.anp import PrecosANP
from holofote.fontes.cmed import ListaCMED
from holofote.fontes.cnpj import ConsultaCNPJ
from holofote.fontes.ibge import IBGE
from holofote.fontes.pncp import PNCP
from holofote.fontes.pncp_itens import ItensPNCP
from holofote.fontes.sancoes import CadastroSancoes
from holofote.fontes.tse import DoacoesTSE

__all__ = [
    "PNCP",
    "IBGE",
    "ConsultaCNPJ",
    "CadastroSancoes",
    "ItensPNCP",
    "ListaCMED",
    "PrecosANP",
    "DoacoesTSE",
]
