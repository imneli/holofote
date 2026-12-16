"""Regra `remedio_acima_do_teto_cmed`: remédio comprado acima do preço máximo da CMED.

A CMED (Anvisa) fixa, por apresentação, o preço máximo que a indústria e os distribuidores
podem cobrar (Preço Fábrica, PF; para o governo, o PMVG dos produtos com CAP, que é ainda
menor). Pagar acima disso é irregular, sem estatística: é a própria tabela oficial.

O difícil é saber QUE apresentação a prefeitura comprou. O item no PNCP é texto livre
("LOSARTANA POTASSICA 50MG COMPRIMIDO", unidade "COMPRIMIDO") e a CMED dá o preço da caixa
("50 MG COM REV CT BL AL PLAS PVC/PVDC TRANS X 30"). O casamento é conservador:

1. Só remédios de dose única por unidade: comprimido, cápsula ou drágea. Soluções, frascos,
   ampolas, cremes etc. ficam de fora (a unidade de compra quase nunca diz o volume).
2. O item precisa trazer princípio ativo e concentração com unidade ("50 MG"). Descrições
   só com o nome ("Rivaroxabana") ou com dose sem unidade ("dosagem: 400") não entram.
3. Mesmas substâncias (ignorando o sal: "cloridrato de", "potássica"...) e mesmas
   concentrações. Associações só casam com associações iguais.
4. Itens de liberação modificada, orodispersíveis, mastigáveis etc. ficam de fora.
5. O preço tem de ser por unidade (comprimido/cápsula): unidade de compra "caixa", "frasco"
   ou descrição com embalagem ("C/30", "caixa") não entram.
6. O teto por unidade é o MAIOR entre todas as apresentações que casam, de qualquer
   laboratório e qualquer tamanho de caixa, de qualquer forma oral sólida (comprimido
   simples, revestido, de liberação prolongada, cápsula...): PF da caixa ÷ unidades da caixa.
   Assim não importa qual marca foi entregue: o preço pago ficou acima até da mais cara.
7. Só alerta acima de MARGEM sobre esse teto.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field

from holofote.fontes.cmed import ApresentacaoCMED, TabelaCMED
from holofote.fontes.pncp_itens import ItemCompra
from holofote.modelos import Alerta, Contrato, Severidade
from holofote.util import formatar_reais

MARGEM = 0.10
"""Só alerta quando o preço pago passa o teto em mais de 10%: o teto já é o mais folgado
possível, e a margem absorve arredondamentos e apresentações que a lista atual não tem."""
ACIMA_GRAVE = 0.5
"""A partir de 50% acima do teto, severidade alta."""
VEZES_TETO_UNIDADE = 3.0
"""Preço por comprimido 3 ou mais vezes acima do teto mais folgado é, na prática, preço de
caixa com a unidade errada no PNCP (vimos "COMPRIMIDO" a R$ 21,69, o preço de um frasco de
60). Não comparamos: preferimos perder um caso a acusar por erro de cadastro."""

_SAIS = {
    "CLORIDRATO", "DICLORIDRATO", "BROMIDRATO", "MALEATO", "BESILATO", "MESILATO",
    "SUCCINATO", "TARTARATO", "HEMITARTARATO", "BITARTARATO", "CITRATO", "FUMARATO",
    "HEMIFUMARATO", "SULFATO", "FOSFATO", "ACETATO", "NITRATO", "LACTATO", "GLUCONATO",
    "VALERATO", "PROPIONATO", "DIPROPIONATO", "BENZOATO", "ESTOLATO", "ESTEARATO", "PAMOATO",
    "TOSILATO", "OXALATO", "DECANOATO", "ENANTATO", "MALATO", "CLORIDRATADO",
    "SODICO", "SODICA", "POTASSICO", "POTASSICA", "CALCICO", "CALCICA", "MAGNESICO",
    "MAGNESICA", "MONOIDRATADO", "MONOIDRATADA", "MONO", "DI", "TRI", "HEMI", "SESQUI",
    "HIDRATADO", "HIDRATADA", "DIIDRATADO", "DIIDRATADA", "TRIIDRATADO", "TRIIDRATADA",
    "ANIDRO", "ANIDRA", "HEMIIDRATADO", "HEMIIDRATADA", "DE", "DA", "DO",
}  # fmt: skip
"""Palavras de sal, hidratação e ligação: "cloridrato de metformina" e "metformina" são
o mesmo princípio ativo para o casamento."""

_HIDRATACAO = re.compile(r"IDRATAD[OA]$|^ANIDR[OA]$")
"""MONOIDRATADO, DI-HIDRATADO, HEMIPENTAIDRATADO..."""
_FORMA_SOLIDA_ITEM = re.compile(
    r"\b(COMPRIMIDOS?|COMPR?|CPR?S?|CPDO|CAPSULAS?|CAPS?|DRAGEAS?|DRG)\b"
)
_OUTRAS_FORMAS = re.compile(
    r"\b(SOLUCAO|SOL|SUSPENSAO|SUSP|XAROPE|XPE|INJETAVEL|INJ|AMPOLA|AMP|FRASCO|FR|FA|GOTAS?"
    r"|CREME|POMADA|GEL|ELIXIR|EMULSAO|SACHE|ENVELOPE|PO|GRANULADO|AEROSSOL|SPRAY|ADESIVO"
    r"|BISNAGA|TUBO|BOLSA|SERINGA|VAGINAL|OVULO|SUPOSITORIO|COLIRIO|OFTALMICA|XAMPU|SHAMPOO"
    r"|LOCAO|PASTILHA|TABLETE|ML)\b"
)
_MODIFICADOS = re.compile(
    r"\b(LIBERACAO|LIB|PROLONGADA|CONTROLADA|MODIFICADA|ESTENDIDA|RETARD|XR|CR|SR|LP|ER|XL"
    r"|ODT|ORODISPERSIVEIS?|ORODISP|SUBLINGUAL|SUBL|MASTIGAVEIS?|MAST|EFERVESCENTES?|EFEV"
    r"|DISPERSIVEIS?|GASTRORRESISTENTES?|ENTERICOS?|VAGINAIS?|VAG|BUCAL|SOLUVEIS?)\b"
)
_EMBALAGEM_ITEM = re.compile(
    r"(\bC\s*/\s*\d+|\bCOM\s+\d+\s+(COMPRIMIDOS|CAPSULAS)|\bCAIXA|\bCX\b|\bBLISTER|\bCARTELA"
    r"|\bX\s*\d+\s*(COMPRIMIDOS|CAPSULAS|CP|CPS|COMP)\b|\bEMBALAGEM)"
)
_UNIDADES_POR_DOSE = {
    "COMPRIMIDO", "COMPRIMIDOS", "COMP", "CP", "CPR", "CPS", "CAPSULA", "CAPSULAS", "CAP",
    "CAPS", "DRAGEA", "DRAGEAS", "DRG",
}  # fmt: skip
_UNIDADES_GENERICAS = {"UNIDADE", "UNIDADES", "UN", "UND", "UNID", "UNI", "UNIT"}
_DOSE = re.compile(r"(\d+(?:[.,]\d+)*)\s*(MCG|UG|MG|G|UI)\b(?!\s*/)")
_DOSES_AGRUPADAS = re.compile(
    r"\(?\s*(\d+(?:[.,]\d+)?(?:\s*[+/]\s*\d+(?:[.,]\d+)?)+)\s*\)?\s*(MCG|UG|MG|G|UI)\b(?!\s*/)"
)
_NUMERO_SOLTO = re.compile(r"(?<![A-Z0-9.,])\d+(?:[.,]\d+)?(?![A-Z0-9.,])")
_DOSE_POR_VOLUME = re.compile(r"\d\s*(MCG|UG|MG|G|UI|%)\s*/\s*\d*\s*(ML|G|L|GOTA)\b|\d\s*%")
_FORMA_SOLIDA_CMED = re.compile(r"\b(COM|CAP|DRG)\b")
_FORMA_EXCLUIDA_CMED = re.compile(
    r"\b(VAG|SOL|SUS|PO|GRAN|XPE|PAS|INJ|ORODISP|SUBL|MAST|EFEV|DISP|BUC|KIT|GOMA)\b"
)


def normalizar(texto: str) -> str:
    """Maiúsculas sem acento, pontuação virando espaço (menos , . / % + ( ) usados em doses)."""
    sem = unicodedata.normalize("NFKD", texto)
    sem = "".join(c for c in sem if not unicodedata.combining(c)).upper()
    sem = re.sub(r"[^A-Z0-9,./%+() ]", " ", sem.replace("-", ""))
    return " ".join(sem.split())


def _numero(texto: str) -> float | None:
    """'0,5' -> 0.5; '1.000' -> 1000; '2.5' -> 2.5; '1.000,5' -> 1000.5."""
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
        texto = texto.replace(".", "")
    try:
        return float(texto)
    except ValueError:
        return None


def doses(texto: str) -> frozenset[tuple[float, str]]:
    """Concentrações por unidade de um texto normalizado, em mg (ou UI):
    '25 MG + 12,5 MG' -> {(25, 'MG'), (12.5, 'MG')}; '1 G' -> {(1000, 'MG')}."""
    # "(37,5 + 325) MG" e "400/80 MG" -> "37,5 MG + 325 MG", "400 MG + 80 MG"
    texto = _DOSES_AGRUPADAS.sub(
        lambda m: " + ".join(f"{n} {m.group(2)}" for n in re.split(r"[+/]", m.group(1))), texto
    )
    achadas = set()
    for m in _DOSE.finditer(texto):
        valor = _numero(m.group(1))
        if valor is None or valor <= 0:
            continue
        unidade = m.group(2)
        if unidade == "G":
            valor, unidade = valor * 1000, "MG"
        elif unidade in ("MCG", "UG"):
            valor, unidade = valor / 1000, "MG"
        achadas.add((round(valor, 6), unidade))
    return frozenset(achadas)


def principio_ativo(substancia: str) -> frozenset[str]:
    """'LOSARTANA POTÁSSICA' -> {'LOSARTANA'}. Se só sobrar sal ('CLORETO DE SÓDIO' não
    perde nada), fica o nome inteiro."""
    palavras = normalizar(substancia).replace(",", " ").split()
    base = frozenset(p for p in palavras if p not in _SAIS and not _HIDRATACAO.search(p))
    return base or frozenset(p for p in palavras if p not in {"DE", "DA", "DO"})


def substancias_cmed(substancia: str) -> frozenset[frozenset[str]]:
    """'AMOXICILINA TRI-HIDRATADA;CLAVULANATO DE POTÁSSIO' -> dois princípios ativos."""
    return frozenset(principio_ativo(s) for s in substancia.split(";") if s.strip())


def unidades_na_embalagem(apresentacao: str) -> int | None:
    """Quantos comprimidos/cápsulas há na embalagem da CMED, ou None se não der para saber
    com segurança. '... CT BL AL AL X 30' -> 30; '... CT 3 BL AL PLAS X 10' -> 30;
    '... CX 50 BL X 10 (EMB HOSP)' -> 500; kits ('X 20 + 10') -> None."""
    texto = normalizar(re.sub(r"\(.*?\)", " ", apresentacao))
    texto = re.sub(r"\+\s*DESSEC\w*", " ", texto)
    m = re.search(r"\b(CT|CX|EMB|FR|BL|ENV|STR|LT|BOLS|POTE)\b", texto)
    if not m:
        return None
    embalagem = texto[m.start() :]
    if "+" in embalagem:
        return None
    vezes = re.findall(r"\bX\s*(\d+(?:[.,]\d+)?)\s*(ML|L|G|MG|KG)?\b", embalagem)
    if len(vezes) != 1 or vezes[0][1]:
        return None
    try:
        por_cartela = int(vezes[0][0])
    except ValueError:
        return None
    cartelas = re.match(r"(CT|CX|EMB)\s+(\d+)\s+(BL|STR|ENV|FR|CART)\b", embalagem)
    total = por_cartela * (int(cartelas.group(2)) if cartelas else 1)
    return total if total > 0 else None


@dataclass(frozen=True)
class PrecoUnitario:
    """Teto de uma apresentação CMED por comprimido/cápsula."""

    apresentacao: ApresentacaoCMED
    unidades: int

    @property
    def teto(self) -> float:
        return self.apresentacao.pf / self.unidades


@dataclass
class IndiceCMED:
    """Apresentações orais sólidas da CMED agrupadas por (princípios ativos, doses)."""

    tabela: TabelaCMED
    grupos: dict[tuple[frozenset[str], frozenset], list[PrecoUnitario]] = field(
        default_factory=lambda: defaultdict(list)
    )
    vocabulario: set[frozenset[str]] = field(default_factory=set)

    @classmethod
    def montar(cls, tabela: TabelaCMED) -> IndiceCMED:
        indice = cls(tabela)
        for a in tabela.apresentacoes:
            subs = substancias_cmed(a.substancia)
            indice.vocabulario |= subs
            texto = normalizar(a.apresentacao)
            forma = _FORMA_SOLIDA_CMED.search(texto)
            if not forma or _FORMA_EXCLUIDA_CMED.search(texto[: forma.end() + 40]):
                continue
            ds = doses(texto[: forma.start()])
            if not ds or len(ds) > len(subs):
                continue  # sem dose, ou kit com comprimidos de doses diferentes
            unidades = unidades_na_embalagem(a.apresentacao)
            if unidades:
                indice.grupos[(frozenset().union(*subs), ds)].append(PrecoUnitario(a, unidades))
        return indice

    def substancias_do_item(self, texto: str) -> frozenset[str]:
        """Palavras dos princípios ativos da CMED citados no texto (o mais completo vence:
        'ácido acetilsalicílico' não conta também como um 'ácido' solto). Os grupos usam as
        palavras juntas, porque a CMED às vezes lista a mesma associação como uma substância
        ("SACUBITRIL VALSARTANA SÓDICA") e às vezes como duas ("VALSARTANA;SACUBITRIL")."""
        palavras = set(texto.replace(",", " ").replace("+", " ").replace("/", " ").split())
        achados = [s for s in self.vocabulario if s <= palavras]
        return frozenset().union(*(s for s in achados if not any(s < o for o in achados)))


@dataclass(frozen=True)
class Casamento:
    item: ItemCompra
    substancias: frozenset[str]
    doses: frozenset
    candidatas: tuple[PrecoUnitario, ...]

    @property
    def maior(self) -> PrecoUnitario:
        return max(self.candidatas, key=lambda p: p.teto)


def _numero_solto(texto: str) -> bool:
    """Sobra número sem unidade depois de tirar doses e embalagem? ("EMPAGLIFOZINA
    LINAGLIPTINA 25 5 MG": o 25 é a dose de um princípio que não reconhecemos.)"""
    resto = _DOSES_AGRUPADAS.sub(" ", texto)
    resto = _DOSE.sub(" ", resto)
    resto = re.sub(r"\b(C\s*/|X|COM|CAIXA COM|CX)\s*\d+", " ", resto)
    return bool(_NUMERO_SOLTO.search(resto))


def por_unidade(item: ItemCompra) -> bool:
    """O preço do item é por comprimido/cápsula?"""
    unidade = normalizar(item.unidade).replace(".", "").strip()
    if unidade in _UNIDADES_POR_DOSE:
        return True
    if unidade in _UNIDADES_GENERICAS:
        return not _EMBALAGEM_ITEM.search(normalizar(item.descricao))
    return False


def casar(item: ItemCompra, indice: IndiceCMED) -> Casamento | None:
    """A apresentação CMED (grupo de apresentações equivalentes) de um item, ou None quando
    não dá para ter certeza. Ver as condições no topo do módulo."""
    if not item.material:
        return None
    texto = normalizar(item.descricao)
    unidade = normalizar(item.unidade)
    solido = _FORMA_SOLIDA_ITEM.search(texto) or _FORMA_SOLIDA_ITEM.search(unidade)
    if not solido or _OUTRAS_FORMAS.search(texto) or _MODIFICADOS.search(texto):
        return None
    if _DOSE_POR_VOLUME.search(texto) or not por_unidade(item):
        return None
    ds = doses(texto)
    if not ds or _numero_solto(texto):
        return None
    subs = indice.substancias_do_item(texto)
    if not subs:
        return None
    candidatas = indice.grupos.get((subs, ds))
    if not candidatas:
        return None
    return Casamento(item, subs, ds, tuple(candidatas))


@dataclass(frozen=True)
class Comparacao:
    """Um preço homologado comparado com o teto CMED."""

    casamento: Casamento
    fornecedor: str
    valor_unitario: float
    quantidade: float
    contratos: tuple[Contrato, ...]

    @property
    def teto(self) -> float:
        return self.casamento.maior.teto

    @property
    def acima(self) -> float:
        return self.valor_unitario / self.teto - 1

    @property
    def parece_preco_de_caixa(self) -> bool:
        """O preço "unitário" parece ser de uma caixa inteira? Então a unidade de compra
        provavelmente era a caixa, mesmo escrita "comprimido", e não dá para comparar. Vale
        quando o preço passa de VEZES_TETO_UNIDADE vezes o teto por unidade ou fica na faixa
        do preço de alguma caixa da CMED."""
        if self.valor_unitario >= VEZES_TETO_UNIDADE * self.teto:
            return True
        return any(
            p.unidades >= 2
            and 0.5 * p.apresentacao.pf <= self.valor_unitario <= 1.5 * p.apresentacao.pf
            for p in self.casamento.candidatas
        )


def comparar(casamentos: list[Casamento], contratos: list[Contrato]) -> list[Comparacao]:
    """Cruza cada resultado (vencedor) dos itens casados com os contratos do mesmo
    fornecedor na mesma compra. Resultado sem contrato no período fica de fora."""
    por_compra: dict[tuple[str, str], list[Contrato]] = defaultdict(list)
    for c in contratos:
        if c.compra_id:
            por_compra[(c.compra_id, c.fornecedor_documento)].append(c)
    saida = []
    for cas in casamentos:
        for r in cas.item.resultados:
            if r.cancelado or r.valor_unitario <= 0:
                continue
            cs = por_compra.get((cas.item.compra_id, r.fornecedor_documento))
            if cs:
                saida.append(
                    Comparacao(
                        cas, r.fornecedor_documento, r.valor_unitario, r.quantidade, tuple(cs)
                    )
                )
    return saida


def _reais_unit(valor: float) -> str:
    """Preço unitário com centavos de centavo quando é pequeno (R$ 0,0812)."""
    if valor >= 1:
        return formatar_reais(valor)
    return "R$ " + f"{valor:.4f}".rstrip("0").replace(".", ",")


def remedio_acima_do_teto_cmed(
    contratos: list[Contrato], itens: list[ItemCompra], indice: IndiceCMED, margem: float = MARGEM
) -> list[Alerta]:
    """Remédios (comprimidos e cápsulas) homologados acima do Preço Fábrica da CMED.

    Um alerta por fornecedor e compra, com todos os itens acima do teto; a severidade é a
    do item mais acima. Recebe os itens já com resultados (ItensPNCP.com_resultados).
    """
    casamentos = [c for i in itens if (c := casar(i, indice))]
    grupos: dict[tuple[str, str], list[Comparacao]] = defaultdict(list)
    for comp in comparar(casamentos, contratos):
        if comp.acima > margem and not comp.parece_preco_de_caixa:
            grupos[(comp.casamento.item.compra_id, comp.fornecedor)].append(comp)

    referencia = indice.tabela.referencia
    alertas = []
    for (compra_id, doc), comps in grupos.items():
        comps.sort(key=lambda c: -c.acima)
        pior = comps[0]
        excesso = sum((c.valor_unitario - c.teto) * c.quantidade for c in comps)
        contratos_env = list(dict.fromkeys(c.id for comp in comps for c in comp.contratos))
        primeiro = pior.contratos[0]
        linhas = [
            f'"{c.casamento.item.descricao}" a {_reais_unit(c.valor_unitario)} por unidade; '
            f"teto {_reais_unit(c.teto)} ({c.casamento.maior.apresentacao.produto}, "
            f"{c.casamento.maior.apresentacao.apresentacao}), {c.acima:.0%} acima"
            for c in comps[:5]
        ]
        if len(comps) > 5:
            linhas.append(f"e mais {len(comps) - 5} item(ns)")
        descricao = (
            f"{primeiro.fornecedor_nome} venceu {len(comps)} item(ns) de remédio acima do "
            f"preço máximo da CMED ({referencia}, o maior teto entre todas as marcas e caixas "
            f"da mesma substância e dose): " + "; ".join(linhas) + ". "
            f"Pago a mais, estimado: {formatar_reais(excesso)}. "
            "Confira o item e a marca entregue no edital e na ata"
            + (f" ({primeiro.url})" if primeiro.url else "")
            + "."
        )
        alertas.append(
            Alerta(
                regra="remedio_acima_do_teto_cmed",
                severidade=Severidade.ALTA if pior.acima >= ACIMA_GRAVE else Severidade.MEDIA,
                titulo=(
                    f"Remédio comprado {pior.acima:.0%} acima do teto da CMED"
                    if len(comps) == 1
                    else f"{len(comps)} remédios acima do teto da CMED (até {pior.acima:.0%})"
                ),
                descricao=descricao,
                contratos=contratos_env,
                fornecedores=[doc],
                evidencias={
                    "compra": compra_id,
                    "tabela_cmed": {
                        "arquivo": indice.tabela.arquivo,
                        "publicada_em": indice.tabela.publicada_em.isoformat()
                        if indice.tabela.publicada_em
                        else None,
                        "coluna": indice.tabela.coluna,
                        "preco": "PF (Preço Fábrica), por unidade = preço da caixa / unidades",
                    },
                    "excesso_estimado": round(excesso, 2),
                    "itens": [
                        {
                            "numero_item": c.casamento.item.numero,
                            "descricao": c.casamento.item.descricao,
                            "unidade": c.casamento.item.unidade,
                            "valor_unitario_pago": c.valor_unitario,
                            "quantidade": c.quantidade,
                            "teto_unitario": round(c.teto, 4),
                            "acima": round(c.acima, 3),
                            "cmed_produto": c.casamento.maior.apresentacao.produto,
                            "cmed_laboratorio": c.casamento.maior.apresentacao.laboratorio,
                            "cmed_apresentacao": c.casamento.maior.apresentacao.apresentacao,
                            "cmed_ggrem": c.casamento.maior.apresentacao.ggrem,
                            "cmed_pf_embalagem": c.casamento.maior.apresentacao.pf,
                            "cmed_unidades_embalagem": c.casamento.maior.unidades,
                            "apresentacoes_comparadas": len(c.casamento.candidatas),
                            "contratos": [k.id for k in c.contratos],
                        }
                        for c in comps
                    ],
                },
            )
        )
    return alertas
