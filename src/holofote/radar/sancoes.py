"""Regra `empresa_punida`: contrato com quem estava proibido de contratar com o governo.

Diferente das outras regras, aqui não há estatística: a punição está registrada pela própria
administração (CEIS/CNEP, da CGU). O cuidado está no ALCANCE da punição, porque nem toda
sanção vale para todos os órgãos:

- Inidoneidade e sanções "em todas as esferas" valem em todo o país → grave.
- Impedimento "na esfera do órgão sancionador" vale só para aquele ente: um estado, um
  município ou a União. Se o órgão que contratou é do mesmo ente → grave.
- "Só no órgão sancionador" ou abrangência não informada → média, e o alerta diz por quê.
- Punição de outro ente, que não alcança quem contratou → baixa, e só quando a empresa tem
  3 ou mais punições vigentes ao mesmo tempo: não impedia o contrato, mas é um padrão.

Um alerta por fornecedor, com a punição de maior alcance; as outras vão nas evidências.

Punição aplicada a outro estabelecimento da mesma empresa (mesmo CNPJ raiz) vale para a
empresa toda, mas o alerta cai um nível e diz qual CNPJ foi punido.
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict

from holofote.modelos import Alerta, Contrato, Sancao, Severidade

ESFERAS = {"F": "FEDERAL", "E": "ESTADUAL", "M": "MUNICIPAL"}
_ORDEM = [Severidade.BAIXA, Severidade.MEDIA, Severidade.ALTA]
MINIMO_PUNICOES_EM_OUTROS_ORGAOS = 3
"""Punição de outro ente não impede o contrato. Uma só é comum (ex.: distribuidora de remédios
que atrasou uma entrega numa cidade pequena); várias ao mesmo tempo mostram um padrão."""
_ORGAO_DE_UMA_CIDADE = ("PREFEITURA", "MUNICIPIO DE", "CAMARA MUNICIPAL DE")


def _sem_acento(texto: str) -> str:
    sem = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem if not unicodedata.combining(c)).upper()


def _mesmo_ente(s: Sancao, c: Contrato) -> bool | None:
    """True/False quando dá para saber se quem puniu e quem contratou são o mesmo ente;
    None quando não dá (ex.: punição municipal sem o nome da cidade no órgão)."""
    esfera = ESFERAS.get(c.orgao_esfera or "")
    if not esfera or not s.esfera_sancionador:
        return None
    if esfera != s.esfera_sancionador:
        return False
    if esfera == "FEDERAL":
        return True
    if c.uf and s.uf_sancionador and c.uf != s.uf_sancionador:
        return False
    if esfera == "ESTADUAL":
        return True
    orgao = _sem_acento(s.orgao_sancionador)
    if c.municipio and _sem_acento(c.municipio) in orgao:
        return True
    if any(p in orgao for p in _ORGAO_DE_UMA_CIDADE):
        return False  # "Prefeitura Municipal de <outra cidade>"
    return None  # ex.: "Fundo Municipal de Saúde", sem o nome da cidade


def alcance(s: Sancao, c: Contrato) -> tuple[Severidade, str]:
    """Quão certo é que a punição valia para o órgão que contratou, e por quê."""
    abrangencia = s.abrangencia.lower()
    if "inidoneidade" in s.categoria.lower():
        return Severidade.ALTA, "declaração de inidoneidade vale para toda a administração pública"
    if "todas as esferas" in abrangencia:
        return Severidade.ALTA, "a punição vale em todas as esferas e poderes"
    mesmo = _mesmo_ente(s, c)
    if "esfera" in abrangencia:
        if mesmo:
            return (
                Severidade.ALTA,
                "a punição vale para todo o ente que puniu, que é o mesmo que contratou",
            )
        if mesmo is None:
            return Severidade.MEDIA, (
                "a punição vale só para o ente que puniu, e não deu para confirmar se é o mesmo "
                "que contratou"
            )
        return Severidade.BAIXA, (
            "a punição foi dada por outro ente e não impedia este contrato, mas é histórico"
        )
    if mesmo is False:
        return Severidade.BAIXA, (
            "a punição foi dada por outro ente e não impedia este contrato, mas é histórico"
        )
    return Severidade.MEDIA, (
        "a punição pode valer só para o órgão que puniu "
        f"(abrangência informada: {s.abrangencia or 'sem informação'}); confira"
    )


def _vigentes(
    contratos: list[Contrato], sancoes: dict[str, list[Sancao]]
) -> dict[str, list[tuple[Sancao, Severidade, str, list[Contrato]]]]:
    """Por fornecedor: cada punição vigente na data de algum contrato, com o alcance."""
    achados: dict[str, dict[str, tuple[Sancao, Severidade, str, list[Contrato]]]] = defaultdict(
        dict
    )
    for c in contratos:
        if not c.data_assinatura:
            continue
        for s in sancoes.get(c.fornecedor_documento, []):
            if not s.vigente_em(c.data_assinatura):
                continue
            chave = f"{s.cadastro}-{s.codigo}"
            if chave not in achados[c.fornecedor_documento]:
                sev, motivo = alcance(s, c)
                if s.documento != c.fornecedor_documento:
                    sev = _ORDEM[max(0, _ORDEM.index(sev) - 1)]
                    motivo += f"; a punição foi aplicada a outro estabelecimento ({s.documento})"
                achados[c.fornecedor_documento][chave] = (s, sev, motivo, [])
            achados[c.fornecedor_documento][chave][3].append(c)
    return {doc: list(v.values()) for doc, v in achados.items()}


def _periodo(s: Sancao) -> str:
    texto = f"desde {s.data_inicio:%d/%m/%Y}" if s.data_inicio else "sem data de início"
    return texto + (f" até {s.data_fim:%d/%m/%Y}" if s.data_fim else ", sem prazo para acabar")


def empresa_punida(contratos: list[Contrato], sancoes: dict[str, list[Sancao]]) -> list[Alerta]:
    """Contratos assinados enquanto o fornecedor cumpria punição que impede contratar com o
    governo (CEIS/CNEP, da CGU). Um alerta por fornecedor, com a gravidade da punição de maior
    alcance; as demais punições vigentes aparecem no texto e nas evidências."""
    alertas = []
    for doc, punicoes in _vigentes(contratos, sancoes).items():
        punicoes.sort(key=lambda p: (-_ORDEM.index(p[1]), -len(p[3])))
        s, sev, motivo, cs = punicoes[0]
        if sev == Severidade.BAIXA and len(punicoes) < MINIMO_PUNICOES_EM_OUTROS_ORGAOS:
            continue
        nome = s.nome or cs[0].fornecedor_nome
        outras = len(punicoes) - 1
        descricao = (
            f'{nome} assinou {len(cs)} contrato(s) enquanto cumpria "{s.categoria}" '
            f"aplicada por {s.orgao_sancionador or 'órgão não informado'} ({_periodo(s)}). "
            f"Por quê: {motivo}."
        )
        if outras:
            descricao += f" Tinha ainda {outras} outra(s) punição(ões) vigente(s) de outros órgãos."
        descricao += " Confira no Portal da Transparência (CEIS/CNEP)."
        todos = list(dict.fromkeys(c.id for p in punicoes for c in p[3]))
        alertas.append(
            Alerta(
                regra="empresa_punida",
                severidade=sev,
                titulo=(
                    "Contratada durante punição que vale para este órgão"
                    if sev == Severidade.ALTA
                    else f"Contratada durante punição no {s.cadastro}"
                    if sev == Severidade.MEDIA
                    else f"Contratada com {len(punicoes)} punições vigentes em outros órgãos"
                ),
                descricao=descricao,
                contratos=todos,
                fornecedores=[doc],
                evidencias={
                    "punicoes": [
                        {
                            "cadastro": p.cadastro,
                            "codigo_sancao": p.codigo,
                            "documento_punido": p.documento,
                            "categoria": p.categoria,
                            "abrangencia": p.abrangencia,
                            "orgao_sancionador": p.orgao_sancionador,
                            "inicio": p.data_inicio.isoformat() if p.data_inicio else None,
                            "fim": p.data_fim.isoformat() if p.data_fim else None,
                            "processo": p.processo,
                            "gravidade": g,
                            "motivo": m,
                            "contratos": [c.id for c in pcs],
                        }
                        for p, g, m, pcs in punicoes
                    ]
                },
            )
        )
    return alertas
