"""Credenciamentos, empenhos com o total da compra e contratos de vários anos: quando o
valor publicado não é o da empresa.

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

Também conta como valor do credenciamento, e não da empresa, o contrato de um credenciamento
cuja compra tem dois ou mais credenciados com contratos que, **somados, passam do valor
estimado da compra inteira**: se cada contrato fosse a parte de uma empresa, a soma caberia
no estimado. Foi o padrão de 9 dos 10 alertas de MEI conferidos na medição dirigida
(docs/precisao.md): cada credenciado recebe, no PNCP, o total dos lotes em que se credenciou,
com as quantidades máximas de toda a demanda, e vários têm o mesmo valor.

O que não passa nesses filtros continua na conta, e o alerta avisa que é credenciamento, para
quem confere olhar a cláusula de valor.

**Empenhos que repetem o total da compra.** Alguns órgãos publicam cada nota de empenho como
um "contrato" no PNCP e repetem, no valor global (`valorGlobal`) e na parcela de cada
empenho, o total da compra; o valor de cada empenho só aparece no valor inicial
(`valorInicial`). Foi um falso positivo de `valor_atipico` na segunda medição de precisão:
dois empenhos da mesma compra e do mesmo fornecedor, cada um com o total da compra, que
juntos valiam esse total uma vez. O radar trata o padrão só pelos dados estruturados, de
forma conservadora: dois ou mais contratos da mesma compra, do mesmo fornecedor e com o
mesmo valor global, e então

- se os valores iniciais deles **somam exatamente esse valor global**, cada um passa a valer
  o seu valor inicial (o valor global é o total repetido; os valores iniciais o repartem);
- se não somam, mas o valor global é o **total da compra** (estimado ou homologado), o total
  entra **uma vez** nas somas do fornecedor e as repetições ficam fora da conta. É o que o
  fornecedor pode ter recebido daquela compra. Fica na conta o contrato que não é empenho,
  se houver (órgãos que publicam o contrato e também a nota de empenho dele, com o mesmo
  valor); se só houver empenhos, o valor de cada um não é conhecido e nenhum vira
  `valor_atipico`.

**Contrato publicado junto com a sua nota de empenho.** Há órgãos que publicam o contrato e
também a nota de empenho dele, os dois com o mesmo valor, que não é o total da compra (a
compra tem outros lotes ou outros fornecedores). Numa varredura de ~75 mil contratos foram 92
grupos assim, contados duas vezes nas somas do fornecedor. No grupo da mesma compra, do mesmo
fornecedor e com o mesmo valor global que tem contratos e empenhos, cada contrato absorve um
empenho: saem da conta tantos empenhos quantos contratos houver, e os que sobram continuam
(podem ser outro pagamento do mesmo valor).

Fora desses casos, valores iguais (parcelas mensais do mesmo valor, dois empenhos sem
contrato, dois contratos sem empenho) continuam na conta como estão.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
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

SOBRA_DA_SOMA = 0.01
"""Os contratos dos credenciados de uma compra precisam somar mais que o estimado da compra
com esta folga (1%) para contar como tetos repetidos sobre a mesma demanda."""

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

    # Soma dos contratos e fornecedores de cada compra de credenciamento: se os credenciados,
    # juntos, passam do valor estimado da compra inteira, os valores publicados não são a
    # parte de cada um (são tetos sobre a mesma demanda, repetidos entre eles).
    soma: dict[str, float] = defaultdict(float)
    fornecedores: dict[str, set[str]] = defaultdict(set)
    for c in contratos:
        if c.compra_id and c.valor_global > 0 and e_credenciamento(c):
            soma[c.compra_id] += c.valor_global
            fornecedores[c.compra_id].add(c.fornecedor_documento)

    ids = set()
    for c in contratos:
        if not c.compra_id or c.valor_global <= 0 or not e_credenciamento(c):
            continue
        estimado = c.compra_valor_estimado or 0.0
        if (
            estimado > 0
            and len(fornecedores[c.compra_id]) >= 2
            and soma[c.compra_id] > (1 + SOBRA_DA_SOMA) * estimado
        ):
            ids.add(c.id)
            continue
        total = c.compra_valor_estimado, c.compra_valor_homologado
        if not any(_igual(c.valor_global, t) for t in total):
            continue
        outros = len(mesmo_valor[(c.compra_id, round(c.valor_global, 2))]) >= 2
        homologado = c.compra_valor_homologado or 0.0
        if outros or homologado >= 2 * c.valor_global - _TOLERANCIA:
            ids.add(c.id)
    return ids


def _mesma_compra_e_valor(contratos: list[Contrato]) -> list[list[Contrato]]:
    """Grupos de dois ou mais contratos da mesma compra, do mesmo fornecedor e com o mesmo
    valor global."""
    grupos: dict[tuple[str, str, float], list[Contrato]] = defaultdict(list)
    for c in contratos:
        if c.compra_id and c.valor_global > 0:
            grupos[(c.compra_id, c.fornecedor_documento, round(c.valor_global, 2))].append(c)
    return [cs for cs in grupos.values() if len(cs) >= 2]


@dataclass
class TotalRepetido:
    """O que `total_repetido` encontrou (ids de contratos)."""

    corrigidos: dict[str, float] = field(default_factory=dict)
    """Valor inicial de cada contrato do grupo, quando os valores iniciais repartem o total."""
    repetidos: set[str] = field(default_factory=set)
    """Repetem o valor de outro contrato do grupo e ficam fora da conta."""
    so_o_total: set[str] = field(default_factory=set)
    """Os que ficam na conta, uma vez por grupo, com o total da compra, quando o grupo só tem
    empenhos: o total é do fornecedor, mas não é o valor de um empenho."""
    do_contrato: set[str] = field(default_factory=set)
    """Empenhos publicados junto com o seu contrato, com o mesmo valor que não é o total da
    compra: ficam fora da conta, o contrato fica."""


def _empenho(c: Contrato) -> bool:
    return normalizar(c.tipo or "").startswith("empenho")


def total_repetido(contratos: list[Contrato]) -> TotalRepetido:
    """Contratos (empenhos, quase sempre) que repetem o total da compra no valor global.

    Ver o módulo. Quando os valores iniciais não repartem o total, o grupo entra uma vez: fica
    um contrato (o que não é empenho, se houver: é o contrato publicado junto com o seu
    empenho) e os outros saem da conta.
    """
    achado = TotalRepetido()
    for cs in _mesma_compra_e_valor(contratos):
        total = cs[0].valor_global
        iniciais = [c.valor_inicial or 0.0 for c in cs]
        repartem = all(0 < v < total - _TOLERANCIA for v in iniciais)
        if repartem and abs(sum(iniciais) - total) <= _TOLERANCIA * len(cs):
            achado.corrigidos.update((c.id, v) for c, v in zip(cs, iniciais, strict=True))
            continue
        compra = {t for c in cs for t in (c.compra_valor_estimado, c.compra_valor_homologado)}
        if not any(_igual(total, t) for t in compra):
            # Não é o total da compra: só sai o empenho publicado junto com o seu contrato.
            contratos = sorted((c for c in cs if not _empenho(c)), key=lambda c: c.id)
            empenhos = sorted((c for c in cs if _empenho(c)), key=lambda c: c.id)
            achado.do_contrato.update(c.id for c in empenhos[: len(contratos)])
            continue
        fica = min(cs, key=lambda c: (_empenho(c), c.id))
        achado.repetidos.update(c.id for c in cs if c.id != fica.id)
        if _empenho(fica):
            achado.so_o_total.add(fica.id)
    return achado


@dataclass
class Valores:
    """Os contratos com o valor que é de cada empresa, para as regras de valor e o ranking."""

    contados: list[Contrato]
    """Contratos que entram na conta, com `valor_global` já corrigido (valor inicial no lugar
    do total da compra repetido)."""
    credenciamentos: list[Contrato] = field(default_factory=list)
    """Fora da conta: o valor publicado é o do credenciamento inteiro."""
    repetidos: list[Contrato] = field(default_factory=list)
    """Fora da conta: repetem o total da compra de outro contrato do mesmo fornecedor, que
    entra uma vez."""
    do_contrato: list[Contrato] = field(default_factory=list)
    """Fora da conta: empenhos publicados junto com o seu contrato, com o mesmo valor."""
    publicados: dict[str, float] = field(default_factory=dict)
    """Valor publicado no PNCP dos contratos que entram com o valor inicial."""
    so_o_total: set[str] = field(default_factory=set)
    """Empenhos que entram uma vez com o total da compra, sem o valor de cada empenho: contam
    nas somas do fornecedor, mas não viram `valor_atipico`."""

    def fora(self, doc: str) -> list[Contrato]:
        """Contratos do fornecedor que ficaram fora da conta."""
        fora = self.credenciamentos + self.repetidos + self.do_contrato
        return [c for c in fora if c.fornecedor_documento == doc]

    def credenciamentos_no_total(self) -> float:
        """O que os credenciamentos inteiros valem no total do órgão: cada um entra uma vez."""
        return sum(
            v for _, v in {(c.compra_id, round(c.valor_global, 2)) for c in self.credenciamentos}
        )


def valores_para_regras(contratos: list[Contrato]) -> Valores:
    """Separa e corrige o valor dos contratos cujo valor publicado não é o da empresa:
    credenciamento inteiro (fora), total da compra repetido com valores iniciais que o
    repartem (corrigido) ou sem eles (entra uma vez). Ver o módulo."""
    credenciados = valores_compartilhados(contratos)
    achado = total_repetido([c for c in contratos if c.id not in credenciados])
    valores = Valores(contados=[], so_o_total=achado.so_o_total)
    for c in contratos:
        if c.id in credenciados:
            valores.credenciamentos.append(c)
        elif c.id in achado.repetidos:
            valores.repetidos.append(c)
        elif c.id in achado.do_contrato:
            valores.do_contrato.append(c)
        elif (inicial := achado.corrigidos.get(c.id)) is not None:
            valores.publicados[c.id] = c.valor_global
            valores.contados.append(c.model_copy(update={"valor_global": inicial}))
        else:
            valores.contados.append(c)
    return valores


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
