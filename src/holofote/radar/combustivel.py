"""Regra `combustivel_acima_da_anp`: litro de combustível homologado bem acima do preço de bomba.

Diferente da comparação entre cidades (que não deu certo, ver docs/investigacao-precos.md),
aqui a referência é externa e pública: o Levantamento de Preços de Combustíveis da ANP, que
diz quanto custava o litro nos postos do município (ou do estado) naquele mês.

Cuidados, todos a favor de quem comprou:

- compara com o preço **máximo** encontrado pela ANP, não com a média: governo compra a
  prazo, às vezes com entrega, e pode pagar um pouco mais que o posto mais barato;
- o preço homologado vale por meses, e o da bomba muda toda semana. A referência é o maior
  máximo entre dois meses antes e um mês depois do resultado;
- produto incerto (ex.: "diesel" sem dizer S10 ou S500, "gasolina" sem dizer se é comum ou
  aditivada) é comparado com o mais caro dos possíveis;
- só entra item medido em litro, e preço muito fora da escala (mais que 2,5× a referência)
  é tratado como erro de unidade e ignorado;
- compras de **gerenciamento de frota / cartão combustível** são ignoradas: nelas o preço
  por litro é o da bomba no dia, e o que se disputa é a taxa de administração;
- município que a ANP não pesquisa (a maioria das cidades pequenas) usa o preço do estado.
  O máximo estadual é mais alto (inclui postos remotos), mas o alerta cai um nível.
"""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from holofote.fontes.anp import PrecoANP, TabelaANP
from holofote.fontes.pncp_itens import ItemCompra, ItensPNCP, ResultadoItem
from holofote.http import ErroFonte
from holofote.modelos import Alerta, Contrato, Severidade
from holofote.util import formatar_reais, normalizar

MARGEM = 0.10
"""Acima do preço máximo da ANP em mais que isto: alerta médio."""
MARGEM_ALTA = 0.25
"""Acima do preço máximo da ANP em mais que isto: alerta alto."""
FORA_DE_ESCALA = 2.5
"""Mais que 2,5× o máximo da ANP quase sempre é erro de unidade (preço do tambor, do
milheiro de litros ou do total), não sobrepreço."""
EXCESSO_MINIMO = 1_000.0
"""Diferença total (litros × excesso sobre o máximo da ANP) abaixo disto não vira alerta."""
MESES_ANTES = 2
MESES_DEPOIS = 1
MAXIMO_COMPRAS = 40
"""Compras de combustível consultadas por órgão (as de maior valor). Uma chamada ao PNCP
por compra, mais uma por item de combustível: o PNCP limita com HTTP 429."""
MAXIMO_ITENS = 150

_PALAVRAS_OBJETO = re.compile(r"combust|gasolin|\bdiesel|etanol|alcool hidratado", re.I)
"""No objeto do contrato. Sem "abastecimento" (de água) nem "álcool" (70%, em gel)."""
_GERENCIAMENTO = re.compile(
    r"gerenciament|cartao|cartoes|administrac|taxa|intermedia|rede credenciada|"
    r"sistema informatizado|tecnologia de pagamento|magnetico|chip",
)
_NAO_E_COMBUSTIVEL = re.compile(
    r"\barla\b|lubrific|\boleo (?:2|dois) ?t|2 tempos|dois tempos|aviacao|querosene|"
    r"\bgel\b|70 ?%|46 ?%|70 ?inpm|46 ?inpm|antissep|limpeza|aditivo para|filtro|graxa|"
    r"\bgas\b|glp|gnv|botij|vasilhame|marit|nautic|aditivo\b(?! *ada)|"
    r"veicul|locac|onibus|caminhonete|trator|rebocador|motosserra|rocadeira|gerador|"
    r"\boleo (?:para|de|do|p/) ?motor|oleo de cambio|hidraulic|freio|\bsae\b|\d+ ?w ?\d+"
)
"""Itens que falam de combustível sem ser combustível de bomba (ou que são veículos e
máquinas movidos a ele). Na dúvida, fica de fora."""
_LITRO = re.compile(r"^(l|lt|lts|ltr|litro|litros|lit|1 litro|1 l)\.?$")


@dataclass(frozen=True)
class Combustivel:
    """O que a descrição do item diz que é, nos nomes de produto da ANP."""

    produtos: tuple[str, ...]
    """Um só quando a descrição é clara; vários quando não é (compara com o mais caro)."""
    rotulo: str


def identificar(descricao: str) -> Combustivel | None:
    """Tipo de combustível pela descrição do item, ou None se não for combustível de bomba.

    >>> identificar("GASOLINA COMUM").produtos
    ('GASOLINA COMUM',)
    >>> identificar("ÁLCOOL ETÍLICO 70% 1 LITRO") is None
    True
    """
    d = normalizar(descricao)
    if _NAO_E_COMBUSTIVEL.search(d):
        return None
    if "gasolina" in d:
        if re.search(r"adi?tivad", d):  # "aditivada", e o erro comum "adtivada"
            return Combustivel(("GASOLINA ADITIVADA",), "gasolina aditivada")
        if re.search(r"\bcomum\b|tipo c\b|\bc comum", d) and "premium" not in d:
            return Combustivel(("GASOLINA COMUM",), "gasolina comum")
        if "premium" in d or "podium" in d or "octan" in d:
            return None  # gasolina premium não tem referência na ANP
        return Combustivel(("GASOLINA COMUM", "GASOLINA ADITIVADA"), "gasolina")
    if re.search(r"dies?e?l\b", d):  # inclui o erro comum "diesl"
        s10 = re.search(r"(?<![a-z0-9])s[ -]?10(?!\d)", d)
        s500 = re.search(r"(?<![a-z0-9])s[ -]?500(?!\d)", d)
        if s10 and not s500:
            return Combustivel(("OLEO DIESEL S10",), "diesel S10")
        if s500 and not s10:
            return Combustivel(("OLEO DIESEL",), "diesel S500")
        return Combustivel(("OLEO DIESEL", "OLEO DIESEL S10"), "diesel")
    if "etanol" in d or (
        "alcool" in d and ("combust" in d or "hidratado" in d) and "anidro" not in d
    ):
        if "anidro" in d:
            return None
        return Combustivel(("ETANOL HIDRATADO",), "etanol")
    return None


def em_litros(unidade: str) -> bool:
    return bool(_LITRO.match(normalizar(unidade)))


def compra_de_combustivel(contrato: Contrato) -> bool:
    """O objeto do contrato fala de combustível (filtro barato antes de buscar os itens)."""
    return bool(_PALAVRAS_OBJETO.search(normalizar(contrato.objeto)))


def gerenciamento_de_frota(texto: str) -> bool:
    """Cartão combustível / gerenciamento de abastecimento: o litro segue a bomba e o que se
    contrata é a taxa de administração. Não dá para comparar."""
    return bool(_GERENCIAMENTO.search(normalizar(texto)))


def compras_de_combustivel(contratos: list[Contrato]) -> list[str]:
    """Compras de origem dos contratos de combustível, das de maior valor para as menores,
    sem as de gerenciamento de frota."""
    valor: dict[str, float] = defaultdict(float)
    for c in contratos:
        if c.compra_id and compra_de_combustivel(c) and not gerenciamento_de_frota(c.objeto):
            valor[c.compra_id] += c.valor_global
    return sorted(valor, key=lambda k: -valor[k])[:MAXIMO_COMPRAS]


async def itens_de_combustivel(
    fonte: ItensPNCP, compras: list[str], concorrencia: int = 2
) -> tuple[list[ItemCompra], int]:
    """Itens de combustível em litro das compras, já com o preço homologado, e quantas
    compras falharam no PNCP."""
    sem = asyncio.Semaphore(concorrencia)

    async def uma(compra: str) -> list[ItemCompra] | None:
        async with sem:
            try:
                return await fonte.itens(compra)
            except (ErroFonte, ValueError):
                return None

    listas = await asyncio.gather(*(uma(c) for c in compras))
    todos = [i for lista in listas if lista for i in lista]
    escolhidos = [i for lista in _comparaveis(todos).values() for i, _ in lista]
    escolhidos = escolhidos[:MAXIMO_ITENS]
    try:
        com = await fonte.com_resultados(escolhidos, concorrencia=concorrencia)
    except ErroFonte:
        com = []
    return com, sum(1 for lista in listas if lista is None)


def anos_da_janela(itens: list[ItemCompra], contratos: list[Contrato]) -> set[int]:
    """Anos das planilhas da ANP necessárias (datas dos resultados, ou dos contratos quando o
    resultado não tem data, com a janela de meses)."""
    compras = {i.compra_id for i in itens}
    datas = [r.data for i in itens for r in i.resultados if r.data]
    datas += [c.data_assinatura for c in contratos if c.compra_id in compras and c.data_assinatura]
    return {_somar_meses(d, n).year for d in datas for n in range(-MESES_ANTES, MESES_DEPOIS + 1)}


# ------------------------------------------------------------------ referência


@dataclass(frozen=True)
class Referencia:
    preco: PrecoANP
    municipal: bool

    @property
    def lugar(self) -> str:
        if self.municipal:
            return f"{self.preco.municipio.title()} ({self.preco.uf})"
        return f"estado {self.preco.uf}"


def _somar_meses(d: date, n: int) -> date:
    total = d.year * 12 + d.month - 1 + n
    return date(total // 12, total % 12 + 1, 1)


def referencia(
    tabela: TabelaANP, produtos: tuple[str, ...], uf: str, municipio: str | None, dia: date
) -> Referencia | None:
    """O maior preço máximo da ANP para o(s) produto(s) na janela de meses em torno do dia.
    Usa o município se a ANP o pesquisou em algum mês da janela; senão, o estado."""
    meses = [_somar_meses(dia, n) for n in range(-MESES_ANTES, MESES_DEPOIS + 1)]
    municipais, estaduais = [], []
    for produto in produtos:
        for mes in meses:
            p = tabela.preco(produto, uf, municipio, mes)
            if p is None:
                continue
            (municipais if p.municipio else estaduais).append(p)
    if municipais:
        return Referencia(max(municipais, key=lambda p: p.maximo), True)
    if estaduais:
        return Referencia(max(estaduais, key=lambda p: p.maximo), False)
    return None


# ------------------------------------------------------------------ regra


@dataclass
class _Achado:
    item: ItemCompra
    combustivel: Combustivel
    resultado: ResultadoItem
    ref: Referencia
    acima: float
    excesso: float
    dia: date


def _comparaveis(itens: list[ItemCompra]) -> dict[str, list[tuple[ItemCompra, Combustivel]]]:
    """Itens de combustível em litro, por compra, deixando de fora as compras de
    gerenciamento de frota (algum item com taxa, cartão, administração...)."""
    por_compra: dict[str, list[ItemCompra]] = defaultdict(list)
    for item in itens:
        por_compra[item.compra_id].append(item)
    comparaveis = {}
    for compra, lista in por_compra.items():
        if any(gerenciamento_de_frota(i.descricao) for i in lista):
            continue
        achados = [
            (i, comb)
            for i in lista
            if i.material and em_litros(i.unidade) and (comb := identificar(i.descricao))
        ]
        if achados:
            comparaveis[compra] = achados
    return comparaveis


def combustivel_acima_da_anp(
    contratos: list[Contrato], itens: list[ItemCompra], tabela: TabelaANP
) -> list[Alerta]:
    """Combustível comprado por litro bem acima do preço máximo de bomba que a ANP encontrou
    no município (ou no estado) na época do resultado. Um alerta por compra e fornecedor."""
    por_compra_fornecedor: dict[tuple[str, str], list[Contrato]] = defaultdict(list)
    for c in contratos:
        if c.compra_id and not gerenciamento_de_frota(c.objeto):
            por_compra_fornecedor[(c.compra_id, c.fornecedor_documento)].append(c)

    achados: dict[tuple[str, str], list[_Achado]] = defaultdict(list)
    for compra, lista in _comparaveis(itens).items():
        for item, comb in lista:
            for res in item.resultados:
                cs = por_compra_fornecedor.get((compra, res.fornecedor_documento))
                if res.cancelado or res.valor_unitario <= 0 or not cs:
                    continue
                c = cs[0]
                dia = res.data or c.data_assinatura
                if not dia or not c.uf:
                    continue
                ref = referencia(tabela, comb.produtos, c.uf, c.municipio, dia)
                if ref is None:
                    continue
                acima = res.valor_unitario / ref.preco.maximo - 1
                litros = res.quantidade or item.quantidade
                excesso = (res.valor_unitario - ref.preco.maximo) * litros
                if (
                    acima <= MARGEM
                    or res.valor_unitario > FORA_DE_ESCALA * ref.preco.maximo
                    or excesso < EXCESSO_MINIMO
                ):
                    continue
                achados[(compra, res.fornecedor_documento)].append(
                    _Achado(item, comb, res, ref, acima, excesso, dia)
                )

    alertas = []
    for (compra, doc), lista in achados.items():
        lista.sort(key=lambda a: -a.acima)
        alertas.append(_alerta(por_compra_fornecedor[(compra, doc)], compra, doc, lista))
    return alertas


def _severidade(a: _Achado) -> Severidade:
    sev = Severidade.ALTA if a.acima > MARGEM_ALTA else Severidade.MEDIA
    if not a.ref.municipal:  # referência estadual é menos precisa: cai um nível
        sev = Severidade.MEDIA if sev == Severidade.ALTA else Severidade.BAIXA
    return sev


def _reais_litro(valor: float) -> str:
    return formatar_reais(valor) + "/L"


def _alerta(cs: list[Contrato], compra: str, doc: str, lista: list[_Achado]) -> Alerta:
    _ordem = [Severidade.BAIXA, Severidade.MEDIA, Severidade.ALTA]
    sev = max((_severidade(a) for a in lista), key=_ordem.index)
    pior = lista[0]
    ref = pior.ref.preco
    c = cs[0]
    excesso = sum(a.excesso for a in lista)
    descricao = (
        f'{c.fornecedor_nome} venceu "{pior.item.descricao}" a '
        f"{_reais_litro(pior.resultado.valor_unitario)} em {pior.dia:%d/%m/%Y}. "
        f"O posto mais caro que a ANP pesquisou em {pior.ref.lugar} em {ref.mes:%m/%Y} "
        f"cobrava {_reais_litro(ref.maximo)} na {_rotulo_anp(ref.produto)} "
        f"(média {_reais_litro(ref.medio)}, {ref.postos} postos pesquisados): "
        f"{pior.acima:.0%} acima do máximo."
    )
    if len(lista) > 1:
        descricao += f" Mais {len(lista) - 1} item(ns) da mesma compra também acima."
    descricao += (
        f" Diferença sobre o máximo da ANP: {formatar_reais(excesso)} nas quantidades homologadas."
    )
    if not pior.ref.municipal:
        descricao += " A ANP não pesquisa esta cidade: a referência é o posto mais caro do estado."
    descricao += (
        " Pode haver explicação (entrega em tanque na zona rural, pagamento a prazo longo): "
        "confira o edital e as notas."
    )
    return Alerta(
        regra="combustivel_acima_da_anp",
        severidade=sev,
        titulo=f"{pior.combustivel.rotulo.capitalize()} {pior.acima:.0%} acima do preço "
        "máximo da ANP",
        descricao=descricao,
        contratos=[x.id for x in cs],
        fornecedores=[doc],
        evidencias={
            "compra": compra,
            "links": [x.url for x in cs if x.url],
            "itens": [
                {
                    "numero": a.item.numero,
                    "descricao": a.item.descricao,
                    "unidade": a.item.unidade,
                    "combustivel": a.combustivel.rotulo,
                    "preco_unitario": a.resultado.valor_unitario,
                    "quantidade": a.resultado.quantidade or a.item.quantidade,
                    "data_resultado": a.dia.isoformat(),
                    "referencia_anp": {
                        "produto": a.ref.preco.produto,
                        "lugar": a.ref.lugar,
                        "nivel": "municipio" if a.ref.municipal else "estado",
                        "mes": a.ref.preco.mes.strftime("%Y-%m"),
                        "postos": a.ref.preco.postos,
                        "medio": a.ref.preco.medio,
                        "maximo": a.ref.preco.maximo,
                    },
                    "acima_do_maximo": round(a.acima, 4),
                    "acima_da_media": round(a.resultado.valor_unitario / a.ref.preco.medio - 1, 4),
                    "excesso": round(a.excesso, 2),
                }
                for a in lista
            ],
            "fonte": "ANP, Levantamento de Preços de Combustíveis, série histórica mensal",
        },
    )


def _rotulo_anp(produto: str) -> str:
    return {
        "GASOLINA COMUM": "gasolina comum",
        "GASOLINA ADITIVADA": "gasolina aditivada",
        "ETANOL HIDRATADO": "etanol hidratado",
        "OLEO DIESEL": "diesel S500",
        "OLEO DIESEL S10": "diesel S10",
    }.get(produto, produto.lower())
