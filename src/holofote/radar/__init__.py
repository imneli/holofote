"""Radar de indícios em contratações públicas."""

from holofote.radar.analise import analisar_orgao, aplicar_regras
from holofote.radar.regras import REGRAS

__all__ = ["REGRAS", "analisar_orgao", "aplicar_regras"]
