"""Coleta dos dados de um órgão, uma fonte por módulo.

- `receita`: cadastro dos fornecedores (BrasilAPI) e modalidade das compras (PNCP), também
  para saber se o valor de um contrato é o de um credenciamento inteiro;
- `sancoes`: empresas punidas (CEIS/CNEP, CGU);
- `termos`: termos aditivos dos contratos (PNCP);
- `remedios`: lista CMED (Anvisa) e itens das compras de remédio (PNCP);
- `combustivel`: itens das compras de combustível (PNCP) e preços da ANP;
- `diario`: extratos do diário oficial (Querido Diário) e a busca deles no PNCP.

Cada função recebe a `Coleta` e guarda nela o que achou; falha de fonte opcional vira aviso.
A orquestração (o que roda, em que ordem e ao mesmo tempo) fica em `radar/analise.py`.
"""

from holofote.radar.coleta.combustivel import coletar_combustivel
from holofote.radar.coleta.diario import diario_oficial
from holofote.radar.coleta.fila import Fila
from holofote.radar.coleta.modelo import Coleta, DiarioOficial, DiretasSemPNCP
from holofote.radar.coleta.receita import (
    cadastro_dos_fornecedores,
    com_credenciamentos,
    com_modalidades,
)
from holofote.radar.coleta.remedios import coletar_remedios, compras_de_remedio
from holofote.radar.coleta.sancoes import coletar_sancoes
from holofote.radar.coleta.termos import conferir_termos

__all__ = [
    "Coleta",
    "DiarioOficial",
    "DiretasSemPNCP",
    "Fila",
    "cadastro_dos_fornecedores",
    "coletar_combustivel",
    "coletar_remedios",
    "coletar_sancoes",
    "com_credenciamentos",
    "com_modalidades",
    "compras_de_remedio",
    "conferir_termos",
    "diario_oficial",
]
