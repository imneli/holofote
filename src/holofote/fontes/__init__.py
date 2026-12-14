"""Conectores de fontes de dados públicos. Cada fonte converte para `holofote.modelos`."""

from holofote.fontes.cnpj import ConsultaCNPJ
from holofote.fontes.ibge import IBGE
from holofote.fontes.pncp import PNCP

__all__ = ["PNCP", "IBGE", "ConsultaCNPJ"]
