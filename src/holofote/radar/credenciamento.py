"""Credenciamentos e contratos de vários anos: quando o valor publicado não é o da empresa.

Num **credenciamento** (Lei 14.133/2021, art. 79; contratação por inexigibilidade, art. 74,
IV), a prefeitura habilita todos os interessados que cumprem o edital e divide a demanda
entre eles. Alguns órgãos registram no PNCP, em cada contrato, o valor do credenciamento
inteiro, e uma cláusula do contrato diz que esse valor é repartido entre os credenciados.
Comparar esse valor com o capital social ou com o limite do MEI de uma só empresa gera
alerta falso (foi a maior fonte de falsos positivos na primeira medição de precisão,
docs/precisao.md).

Nem todo credenciamento é assim: há órgãos que publicam o teto de cada credenciado (uma
tabela por empresa), e aí o valor é dela. Por isso o radar só trata como **valor do
credenciamento inteiro** o que os dados estruturados do PNCP mostram, sem ler texto:

- a compra de origem é um credenciamento (modalidade 12 do PNCP, amparo no art. 79 ou no
  art. 74, IV); e
- o contrato tem exatamente o valor total da compra (estimado ou homologado); e
- há sinal de que outros credenciados receberam o mesmo valor: outro fornecedor com o mesmo
  valor na mesma compra, ou valor homologado de pelo menos duas vezes o do contrato.

O que não passa nesse filtro continua na conta, e o alerta avisa que é credenciamento, para
quem confere olhar a cláusula de valor.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date

from holofote.modelos import Contrato
from holofote.util import normalizar

REGRAS_DE_VALOR = (
    "capital_incompativel",
    "mei_acima_do_limite",
    "concentracao_fornecedor",
    "valor_atipico",
)
"""Regras que somam ou comparam o valor dos contratos e por isso descontam o valor do
credenciamento inteiro. Só para os contratos que elas apontariam a análise consulta a compra
de origem no PNCP (uma requisição por compra)."""

MODALIDADE_CREDENCIAMENTO = 12
"""Código da modalidade "Credenciamento" no PNCP."""

_AMPARO_CREDENCIAMENTO = re.compile(r"\bart\.?\s*(79\b|74\s*,\s*iv\b)")
"""Art. 79 (credenciamento) e art. 74, IV (inexigibilidade para objetos credenciados)."""

_TOLERANCIA = 0.01  # um centavo: o valor tem que ser o mesmo, não parecido

DIAS_NO_ANO = 365.25
_UM_ANO_COM_FOLGA = 366
"""Contratos de até um ano (com um dia de folga) contam inteiros."""


def e_credenciamento(c: Contrato) -> bool:
    """O contrato saiu de um credenciamento, pela modalidade ou pelo amparo legal da compra."""
    if c.modalidade_id == MODALIDADE_CREDENCIAMENTO:
        return True
    return bool(c.amparo_legal and _AMPARO_CREDENCIAMENTO.search(normalizar(c.amparo_legal)))


def _igual(a: float | None, b: float | None) -> bool:
    return a is not None and b is not None and abs(a - b) <= _TOLERANCIA


def valores_compartilhados(contratos: list[Contrato]) -> set[str]:
    """Ids dos contratos cujo valor publicado é o do credenciamento inteiro (ver o módulo)."""
    mesmo_valor: dict[tuple[str, float], set[str]] = defaultdict(set)
    for c in contratos:
        if c.compra_id:
            mesmo_valor[(c.compra_id, round(c.valor_global, 2))].add(c.fornecedor_documento)

    ids = set()
    for c in contratos:
        if not c.compra_id or c.valor_global <= 0 or not e_credenciamento(c):
            continue
        total = c.compra_valor_estimado, c.compra_valor_homologado
        if not any(_igual(c.valor_global, t) for t in total):
            continue
        outros = len(mesmo_valor[(c.compra_id, round(c.valor_global, 2))]) >= 2
        homologado = c.compra_valor_homologado or 0.0
        if outros or homologado >= 2 * c.valor_global - _TOLERANCIA:
            ids.add(c.id)
    return ids


def anos_de_vigencia(c: Contrato) -> float | None:
    """Duração da vigência em anos, se o PNCP der o fim (o início cai na assinatura)."""
    inicio: date | None = c.vigencia_inicio or c.data_assinatura
    if not inicio or not c.vigencia_fim or c.vigencia_fim <= inicio:
        return None
    return (c.vigencia_fim - inicio).days / DIAS_NO_ANO


def valor_por_ano(c: Contrato) -> float:
    """Valor de um ano do contrato: inteiro até 12 meses; acima disso, proporcional.

    Um contrato de 5 anos e R$ 345 mil fatura, em média, R$ 69 mil por ano. Contratos de até
    um ano contam inteiros mesmo se atravessarem a virada do ano: é o faturamento de 12 meses
    com o mesmo órgão. Sem a data de fim, conta inteiro.
    """
    anos = anos_de_vigencia(c)
    if anos is None or anos * DIAS_NO_ANO <= _UM_ANO_COM_FOLGA:
        return c.valor_global
    return c.valor_global / anos
