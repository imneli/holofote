"""Regra `aditivo_acima_do_limite`: contrato que cresceu além do que a lei permite.

A Lei 14.133/2021 (art. 125) limita os acréscimos feitos por termo aditivo a 25% do valor
inicial atualizado do contrato, ou 50% quando o objeto é reforma de edifício ou de
equipamento. Passar disso é um indício objetivo: o certo seria uma nova licitação.

A armadilha é que o valor de um contrato também cresce, de forma legítima, por:

- **prorrogação de vigência**: um serviço contínuo renovado por mais 12 meses dobra o valor
  global, e isso não é acréscimo;
- **reajuste, repactuação ou reequilíbrio**: correção de preços, que também não conta e,
  ao contrário, atualiza a base de cálculo.

Por isso a regra não compara valor global com valor inicial (o PNCP, aliás, não atualiza o
valor global do contrato quando sai um termo). Ela lê os termos do contrato e só soma os
**termos aditivos** que o órgão qualificou como acréscimo/supressão, com valor positivo, e que
não falam também de prazo ou de preço. Termos mistos (ex.: "prorrogação e acréscimo") ficam
de fora da soma, porque não dá para separar quanto é de cada coisa: preferimos deixar de
apontar a acusar sem base. O alerta lista o que foi somado e o que foi ignorado.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

from holofote.modelos import Alerta, Contrato, Severidade, TermoContrato
from holofote.util import formatar_reais, normalizar

REGRA = "aditivo_acima_do_limite"
LIMITE_PADRAO = 25.0
LIMITE_REFORMA = 50.0
TOLERANCIA_PP = 0.5
"""Pontos percentuais de folga acima do limite: arredondamento não vira alerta."""
VALOR_MINIMO = 10_000.0
"""Contratos menores que isso não têm os termos consultados (poupa requisições ao PNCP)."""
MAXIMO_CONTRATOS = 300
"""No máximo tantos contratos (os de maior valor) têm os termos consultados por análise."""
ORCAMENTO_REDE = 400
"""Na análise regional (e no vigia/vitrine, que usam a cidade inteira), o limite vale para
todos os órgãos juntos: entram os contratos de maior valor da região, seja de qual órgão for.
Uma capital com 15 órgãos faria milhares de consultas, e o PNCP responde com HTTP 429."""
REAJUSTE_MAXIMO = 0.3
"""Reajuste acima de 30% do valor inicial num termo só é quase sempre erro de preenchimento
(ex.: o valor global no lugar do valor do reajuste): não entra na base de cálculo."""

_PRORROGACAO = re.compile(r"prorrog|renova|para o (ano|exercicio) de \d{4}|\bart(igo|\.)? ?107\b")
"""O art. 107 da Lei 14.133/2021 é o da prorrogação de serviços e fornecimentos contínuos."""
_CREDENCIAMENTO = re.compile(r"credenciament")
_PRECO = re.compile(r"reajust|repactu|reequilibr|realinhament|revisao (de|dos) preco|inpc|ipca|igp")
_SUPRESSAO = re.compile(r"supress|decresc|reduc")
_ACRESCIMO = re.compile(
    r"acresc|inclu|aument|quantitativ|\bmetas?\b|novos? (postos|itens|servicos)"
)
_RETIFICACAO = re.compile(r"retifica|erro material|corrig\w* (o )?valor|correcao (do|de) valor")
_PERCENTUAL = re.compile(r"(\d{1,3}(?:,\d+)?)\s*%")
_REFORMA = re.compile(
    r"\breforma(s|r|do|da|dos|das)?\b|\brestaur(o|os|acao|ar)\b"
    # repintura e impermeabilização de edifício recuperam a construção existente (reforma,
    # no sentido da NBR 16280); na dúvida, o limite maior
    r"|\brepintura\b|\bimpermeabiliza"
)
"""Restauro de prédio (ex.: um teatro tombado) é reforma de edifício para o art. 125."""
_REFORMA_NAO = re.compile(r"reforma (agraria|tributaria|administrativa|previdenciaria)")
PRAZO_DE_RENOVACAO = 300
"""Termo que soma 300 dias ou mais de prazo é tratado como renovação, mesmo sem a marca de
vigência: na prática (ex.: prefeituras pequenas), renovações anuais aparecem só como
"acréscimo" de ~100% do valor. Prazos curtos são comuns em aditivos de acréscimo de verdade
(o campo costuma trazer a vigência do próprio termo), então não contam."""
ACRESCIMO_MARCADO_COMO_REAJUSTE = (
    "termo aditivo de acréscimo, marcado também como reajuste, mas o texto só fala de acréscimo"
)
"""Há órgãos que marcam "reajuste" em todo aditivo. Quando o texto descreve só aumento de
quantidade (e não fala de preço, índice ou repactuação), o valor entra na soma, mas o alerta
cai um nível e diz por quê."""
_ORDEM = [Severidade.BAIXA, Severidade.MEDIA, Severidade.ALTA]


def elegiveis_aditivos(contratos: list[Contrato]) -> list[Contrato]:
    """Contratos cujos termos vale consultar no PNCP, do maior para o menor valor.

    O valor global que a consulta de contratos devolve não muda com os aditivos, então não
    dá para filtrar por ele. Ficam de fora empenhos (não recebem termo aditivo na prática) e
    contratos pequenos.
    """
    possiveis = [
        c
        for c in contratos
        if normalizar(c.tipo or "") != "empenho"
        and (c.valor_inicial or c.valor_global) >= VALOR_MINIMO
        and c.id.count("-") >= 2
        and "/" in c.id
    ]
    return sorted(possiveis, key=lambda c: (-(c.valor_inicial or c.valor_global), c.id))


def candidatos_aditivos(contratos: list[Contrato], maximo: int = MAXIMO_CONTRATOS) -> set[str]:
    """Os `maximo` contratos elegíveis de maior valor."""
    return {c.id for c in elegiveis_aditivos(contratos)[:maximo]}


def aviso_termos(nao_verificados: int, fora_do_limite: int) -> str | None:
    """Texto para o aviso de lacunas: contratos cujos termos aditivos não foram conferidos."""
    partes = []
    if nao_verificados:
        partes.append(
            f"os termos aditivos de {nao_verificados} contrato(s) não puderam ser consultados "
            "no PNCP (rode de novo para completar)"
        )
    if fora_do_limite:
        partes.append(
            f"{fora_do_limite} contrato(s) de menor valor ficaram sem os termos conferidos, "
            "pelo limite de consultas ao PNCP por análise"
        )
    if not partes:
        return None
    texto = "; ".join(partes)
    return texto[0].upper() + texto[1:] + ": a regra de aditivos não foi aplicada a eles."


def limite_do_objeto(objeto: str) -> tuple[float, str]:
    """Limite de acréscimo (em %) para o objeto do contrato, e por quê.

    Na dúvida, a regra fica com o limite maior: um objeto que fala em reforma recebe 50%.
    """
    texto = normalizar(objeto)
    if _REFORMA.search(texto) and not _REFORMA_NAO.search(texto):
        return LIMITE_REFORMA, (
            "o objeto fala em reforma, restauro, repintura ou impermeabilização (edifício ou "
            "equipamento), limite de 50%"
        )
    return LIMITE_PADRAO, "limite geral de 25% para obras, serviços e compras"


def _prorroga(t: TermoContrato, fim_contrato: date | None = None) -> bool:
    """O termo estende o prazo do contrato? Pela marca de vigência, pelo prazo somado, pelo
    texto ou por terminar bem depois do fim original do contrato."""
    if "rescis" in normalizar(t.tipo):
        return False  # rescisão vem marcada como "vigência" porque encurta o prazo
    estende = bool(
        t.vigencia_fim and fim_contrato and t.vigencia_fim > fim_contrato + timedelta(days=30)
    )
    return (
        t.vigencia
        or estende
        or (t.prazo_aditado_dias or 0) >= PRAZO_DE_RENOVACAO
        or bool(_PRORROGACAO.search(normalizar(t.objeto)))
    )


def _novo_periodo(t: TermoContrato, fim_atual: date | None) -> bool:
    """A prorrogação abre um novo período de vigência (renovação de ~1 ano)?

    Prorrogação curta, comum em obra atrasada ("mais 2 meses"), não abre período novo: os
    acréscimos de antes e de depois continuam somando. Sem datas nem prazo para saber,
    conta como período novo, que é a leitura que aponta menos.
    """
    if not _prorroga(t, fim_atual):
        return False
    if (t.prazo_aditado_dias or 0) >= PRAZO_DE_RENOVACAO:
        return True
    if t.vigencia_fim and fim_atual:
        return (t.vigencia_fim - fim_atual).days >= PRAZO_DE_RENOVACAO
    return True


def _fala_de_preco(t: TermoContrato) -> bool:
    return bool(_PRECO.search(normalizar(t.objeto)))


def _mexe_no_preco(t: TermoContrato) -> bool:
    return t.reajuste or _fala_de_preco(t)


def _parece_valor_global(t: TermoContrato, inicial: float) -> bool:
    """O órgão pôs o valor total do contrato no campo do valor acrescido?"""
    v, g = t.valor_acrescido or 0.0, t.valor_global or 0.0
    return g > 0 and abs(v - g) <= 0.01 * g and v >= 0.9 * inicial


def _valor_retificado(t: TermoContrato, inicial: float) -> float | None:
    """Novo valor do contrato, quando o termo corrige o valor informado na assinatura.

    Ex. real: contrato de 5 anos publicado com o valor de um ano, corrigido depois por
    apostilamento ("retificação de erro material para constar o valor quinquenal").
    """
    valor = max(t.valor_acrescido or 0.0, t.valor_global or 0.0)
    if valor > inicial and _RETIFICACAO.search(normalizar(t.objeto)):
        return valor
    return None


def percentual_declarado(t: TermoContrato) -> float | None:
    """Percentual de acréscimo escrito no próprio termo ("acréscimo de 20%"), se houver."""
    if m := _PERCENTUAL.search(t.objeto):
        return float(m.group(1).replace(",", "."))
    return None


def classificar(
    t: TermoContrato, inicial: float, fim_contrato: date | None = None
) -> tuple[str, str]:
    """('acrescimo' | 'reajuste' | 'retificacao' | 'ignorado', motivo) de um termo."""
    valor = t.valor_acrescido or 0.0
    aditivo = "aditivo" in normalizar(t.tipo)
    if "rescis" in normalizar(t.tipo):
        return "ignorado", "rescisão"
    if _valor_retificado(t, inicial):
        return "retificacao", "corrige o valor do contrato, que passa a ser a base de cálculo"
    if t.acrescimo_supressao and aditivo and valor > 0:
        if _prorroga(t, fim_contrato):
            return "ignorado", "acréscimo junto com prorrogação de prazo: não dá para separar"
        if _fala_de_preco(t) or (t.reajuste and not _ACRESCIMO.search(normalizar(t.objeto))):
            return "ignorado", "acréscimo junto com reajuste de preço: não dá para separar"
        if _parece_valor_global(t, inicial):
            return "ignorado", "o valor acrescido informado parece ser o valor total do contrato"
        if t.reajuste:
            return "acrescimo", ACRESCIMO_MARCADO_COMO_REAJUSTE
        return "acrescimo", "termo aditivo de acréscimo"
    if _mexe_no_preco(t) and not t.acrescimo_supressao and valor > 0:
        if valor > REAJUSTE_MAXIMO * inicial or _parece_valor_global(t, inicial):
            return "ignorado", "reajuste com valor fora do esperado"
        return "reajuste", "reajuste de preço (atualiza a base de cálculo)"
    if _prorroga(t, fim_contrato):
        return "ignorado", "prorrogação de prazo (não conta para o limite)"
    if t.acrescimo_supressao and valor < 0:
        return "ignorado", "supressão (não compensa acréscimos)"
    if t.acrescimo_supressao and valor > 0:
        return "ignorado", f"acréscimo em {t.tipo or 'termo sem tipo'}, não em termo aditivo"
    return "ignorado", "sem acréscimo de valor"


MESMO_DIA_DA_PRORROGACAO = (
    "acréscimo assinado no mesmo dia de uma prorrogação: pode ser o valor do novo prazo"
)
SE_ANULAM_NO_MESMO_DIA = (
    "acréscimos e supressões do mesmo dia que se anulam: provável correção de lançamento"
)


def termos_do_mesmo_dia(ts: list[TermoContrato], fim_contrato: date | None) -> dict[int, str]:
    """Termos de acréscimo que não entram na soma por causa de outro termo do mesmo dia
    (sequencial -> motivo). Dois padrões da medição dirigida de precisão (docs/precisao.md):

    - a prorrogação e o valor do novo prazo publicados como dois termos, assinados no mesmo
      dia (um marcado como vigência, outro como acréscimo): o "acréscimo" é o preço do
      período prorrogado, não aumento de quantidade;
    - acréscimos e supressões lançados no mesmo dia que somam zero: correção de lançamento
      no PNCP, não alteração do contrato.
    """
    por_dia: dict[date, list[TermoContrato]] = defaultdict(list)
    for t in ts:
        if t.data_assinatura:
            por_dia[t.data_assinatura].append(t)
    fora: dict[int, str] = {}
    for dia_ts in por_dia.values():
        if len(dia_ts) < 2:
            continue
        com_valor = [t for t in dia_ts if t.acrescimo_supressao and t.valor_acrescido]
        positivos = sum(t.valor_acrescido or 0.0 for t in com_valor if (t.valor_acrescido or 0) > 0)
        negativos = sum(t.valor_acrescido or 0.0 for t in com_valor if (t.valor_acrescido or 0) < 0)
        if positivos > 0 and negativos < 0 and abs(positivos + negativos) <= 0.01 * positivos:
            fora |= {t.sequencial: SE_ANULAM_NO_MESMO_DIA for t in com_valor}
            continue
        prorrogacoes = [
            t for t in dia_ts if _prorroga(t, fim_contrato) and not t.acrescimo_supressao
        ]
        if prorrogacoes:
            for t in com_valor:
                if (t.valor_acrescido or 0) > 0:
                    fora[t.sequencial] = MESMO_DIA_DA_PRORROGACAO
    return fora


def _termo(t: TermoContrato, motivo: str) -> dict:
    return {
        "sequencial": t.sequencial,
        "numero": t.numero,
        "tipo": t.tipo,
        "data": t.data_assinatura.isoformat() if t.data_assinatura else None,
        "valor_acrescido": t.valor_acrescido,
        "objeto": t.objeto[:300],
        "motivo": motivo,
    }


def _cai_um_nivel(sev: Severidade) -> Severidade:
    return _ORDEM[max(0, _ORDEM.index(sev) - 1)]


def aditivo_acima_do_limite(
    contratos: list[Contrato], termos: dict[str, list[TermoContrato]]
) -> list[Alerta]:
    """Contratos cujos termos aditivos de acréscimo somam mais que o limite da Lei 14.133/2021
    (art. 125): 25% do valor inicial atualizado, ou 50% em reforma de edifício ou equipamento.

    Só entram na soma termos aditivos qualificados como acréscimo; prorrogações de prazo e
    reajustes de preço ficam de fora (reajustes atualizam a base de cálculo). Em contrato
    renovado, cada período de vigência é contado à parte (vale o pior). Acima do limite,
    gravidade média; acima do dobro do limite, alta.
    """
    alertas = []
    for c in contratos:
        ts = sorted(
            termos.get(c.id) or [], key=lambda t: (t.data_assinatura or date.max, t.sequencial)
        )
        assinado = inicial = c.valor_inicial or c.valor_global
        if not ts or inicial <= 0:
            continue
        for t in ts:
            inicial = max(inicial, _valor_retificado(t, inicial) or 0.0)
        considerados, ignorados = [], []
        reajustes = 0.0
        periodo = 0
        fim_atual = c.vigencia_fim
        # período de vigência -> termos de acréscimo somados nele
        acrescimos: dict[int, list[tuple[TermoContrato, str]]] = defaultdict(list)
        mesmo_dia = termos_do_mesmo_dia(ts, c.vigencia_fim)
        for t in ts:
            tipo, motivo = classificar(t, inicial, fim_atual)
            if tipo == "acrescimo" and t.sequencial in mesmo_dia:
                tipo, motivo = "ignorado", mesmo_dia[t.sequencial]
            if tipo == "acrescimo":
                acrescimos[periodo].append((t, motivo))
            elif tipo == "reajuste":
                reajustes += t.valor_acrescido or 0.0
            if _novo_periodo(t, fim_atual):
                periodo += 1
            if t.vigencia_fim and fim_atual and _prorroga(t, fim_atual):
                fim_atual = max(fim_atual, t.vigencia_fim)
            if tipo == "ignorado" and not (
                t.valor_acrescido or t.vigencia or t.reajuste or t.acrescimo_supressao
            ):
                continue  # apostilamento de dotação, troca de fiscal...: nada a mostrar
            (ignorados if tipo == "ignorado" else considerados).append(_termo(t, motivo))
        if not acrescimos:
            continue
        prorrogacoes = periodo  # renovações que abriram um período novo
        base = inicial + reajustes
        pior = max(acrescimos, key=lambda p: sum(t.valor_acrescido or 0 for t, _ in acrescimos[p]))
        somados = acrescimos[pior]
        soma = sum(t.valor_acrescido or 0.0 for t, _ in somados)
        percentual = 100 * soma / base
        limite, motivo_limite = limite_do_objeto(c.objeto)
        if percentual <= limite + TOLERANCIA_PP:
            continue
        declarados = [percentual_declarado(t) for t, _ in somados]
        if all(p is not None for p in declarados) and sum(declarados) <= limite + TOLERANCIA_PP:
            # Cada termo diz o próprio percentual e a soma cabe no limite: o órgão calculou
            # sobre uma base que não aparece no PNCP. Sem base para apontar.
            continue
        sev = Severidade.ALTA if percentual > 2 * limite else Severidade.MEDIA
        marcados_como_reajuste = sum(m == ACRESCIMO_MARCADO_COMO_REAJUSTE for _, m in somados)
        if marcados_como_reajuste:
            sev = _cai_um_nivel(sev)
        credenciamento = bool(_CREDENCIAMENTO.search(normalizar(c.objeto)))
        if credenciamento:
            sev = _cai_um_nivel(sev)
        pct = f"{percentual:.1f}%".replace(".", ",")
        atualizacoes = [
            f"valor corrigido por termo para {formatar_reais(inicial)}"
            if inicial != assinado
            else "",
            f"{formatar_reais(reajustes)} de reajustes" if reajustes else "",
        ]
        atualizacoes = [a for a in atualizacoes if a]
        descricao = (
            f"O contrato com {c.fornecedor_nome} foi assinado por "
            f"{formatar_reais(assinado)} e recebeu {len(somados)} termo(s) aditivo(s) de "
            f"acréscimo que somam {formatar_reais(soma)}"
            + (" no mesmo período de vigência" if prorrogacoes else "")
            + f": {pct} do valor inicial atualizado ({formatar_reais(base)}"
            + (f", já com {' e '.join(atualizacoes)}" if atualizacoes else "")
            + f"). A Lei 14.133/2021 (art. 125) permite até {limite:.0f}%: {motivo_limite}. "
            "Prorrogações de prazo e reajustes de preço não entram na conta"
            + (f" ({len(ignorados)} termo(s) deixado(s) de fora)" if ignorados else "")
            + "."
        )
        if prorrogacoes:
            descricao += (
                f" O contrato foi renovado {prorrogacoes} vez(es); acréscimos de períodos "
                "diferentes não foram somados entre si."
            )
        if marcados_como_reajuste:
            descricao += (
                f" {marcados_como_reajuste} dos aditivos somados foi(ram) marcado(s) no PNCP "
                "também como reajuste, embora o texto fale só de acréscimo; se parte do valor "
                "for reajuste, a conta muda, por isso a gravidade foi reduzida."
            )
        if com_supressao := sum(1 for t, _ in somados if _SUPRESSAO.search(normalizar(t.objeto))):
            descricao += (
                f" {com_supressao} dos aditivos também suprimiu itens: a conta usa só o valor "
                "acrescido, porque acréscimos e supressões não se compensam (entendimento do "
                "TCU), mas o saldo líquido do contrato cresceu menos; confira."
            )
        if credenciamento:
            descricao += (
                " É um credenciamento, em que o valor do contrato costuma ser uma estimativa "
                "da demanda; por isso a gravidade foi reduzida."
            )
        descricao += f" Confira os termos no PNCP: {c.url or c.id}."
        alertas.append(
            Alerta(
                regra=REGRA,
                severidade=sev,
                titulo=f"Aditivos somam {percentual:.0f}% do contrato (limite de {limite:.0f}%)",
                descricao=descricao,
                contratos=[c.id],
                fornecedores=[c.fornecedor_documento],
                evidencias={
                    "valor_assinatura": assinado,
                    "valor_inicial": inicial,
                    "reajustes": round(reajustes, 2),
                    "valor_inicial_atualizado": round(base, 2),
                    "acrescimos": round(soma, 2),
                    "acrescimos_todos_os_periodos": round(
                        sum(t.valor_acrescido or 0.0 for v in acrescimos.values() for t, _ in v),
                        2,
                    ),
                    "percentual": round(percentual, 2),
                    "limite_percentual": limite,
                    "motivo_limite": motivo_limite,
                    "prorrogacoes": prorrogacoes,
                    "percentuais_declarados": declarados,
                    "termos_considerados": considerados,
                    "termos_ignorados": ignorados,
                    "url": c.url,
                },
            )
        )
    return alertas
