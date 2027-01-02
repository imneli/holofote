"""Análise de vários órgãos juntos (ex.: prefeituras vizinhas).

Cada órgão é analisado normalmente e, em seguida, os dados de todos são cruzados para
achar grupos de empresas que atuam em vários deles (regra `rede_entre_orgaos`).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date

from holofote.fontes import PNCP, CadastroSancoes, ConsultaCNPJ, DoacoesTSE
from holofote.fontes.tcesp import DespesasTCESP
from holofote.modelos import (
    Alerta,
    Contrato,
    Empresa,
    GrupoRegional,
    OrgaoResumo,
    RelatorioRegional,
    RiscoRegional,
)
from holofote.radar.aditivos import ORCAMENTO_REDE
from holofote.radar.analise import PESOS, coletar, juntas, montar_relatorio
from holofote.radar.coleta import Coleta, Fila, conferir_termos
from holofote.radar.grafo import montar_grafo
from holofote.radar.regras import rede_entre_orgaos, ultima_assinatura
from holofote.util import so_digitos

MAXIMO_ORGAOS = 15


def ranquear_regiao(
    relatorios, alertas_rede: list[Alerta], nomes: dict[str, str], valores: dict[str, float]
) -> list[RiscoRegional]:
    """Soma a pontuação de cada fornecedor em todos os órgãos + alertas de rede.

    Ordena primeiro por número de órgãos com indícios: o mesmo fornecedor sinalizado
    em vários lugares é o sinal mais forte que uma análise regional pode dar.
    """
    pontos: dict[str, int] = defaultdict(int)
    orgaos: dict[str, set[str]] = defaultdict(set)
    regras: dict[str, set[str]] = defaultdict(set)
    for rel in relatorios:
        for r in rel.ranking:
            pontos[r.documento] += r.pontos
            orgaos[r.documento].add(rel.orgao_nome or rel.orgao_cnpj)
            regras[r.documento].update(r.regras)
    for a in alertas_rede:
        for doc in a.fornecedores:
            pontos[doc] += PESOS[a.severidade]
            regras[doc].add(a.regra)
    ranking = [
        RiscoRegional(
            documento=doc,
            nome=nomes.get(doc, doc),
            pontos=p,
            orgaos=sorted(orgaos[doc]),
            regras=sorted(regras[doc]),
            valor_contratado=valores.get(doc, 0.0),
        )
        for doc, p in pontos.items()
    ]
    return sorted(ranking, key=lambda r: (-len(r.orgaos), -r.pontos, -r.valor_contratado))


def montar_grupos(
    alertas_rede: list[Alerta], contratos: list[Contrato], nomes: dict[str, str]
) -> list[GrupoRegional]:
    """Transforma cada alerta de rede numa matriz empresa x órgão, do maior valor ao menor."""
    nome_orgao = {c.orgao_cnpj: c.orgao_nome or c.orgao_cnpj for c in contratos}
    grupos = []
    for a in alertas_rede:
        membros = set(a.fornecedores)
        valores: dict[str, dict[str, float]] = {d: defaultdict(float) for d in membros}
        for c in contratos:
            if c.fornecedor_documento in membros:
                valores[c.fornecedor_documento][c.orgao_cnpj] += c.valor_global
        orgaos = sorted(
            {o for v in valores.values() for o in v},
            key=lambda o: -sum(v.get(o, 0.0) for v in valores.values()),
        )
        empresas = sorted(membros, key=lambda d: -sum(valores[d].values()))
        grupos.append(
            GrupoRegional(
                severidade=a.severidade,
                empresas={d: nomes.get(d, d) for d in empresas},
                orgaos={o: nome_orgao[o] for o in orgaos},
                ligacoes=a.evidencias.get("ligacoes", []),
                valores={d: dict(valores[d]) for d in empresas},
                disputados=a.evidencias.get("orgaos_com_concorrencia_interna", []),
                valor_total=sum(sum(v.values()) for v in valores.values()),
            )
        )
    ordem = {"alta": 0, "media": 1, "baixa": 2}
    return sorted(grupos, key=lambda g: (ordem[g.severidade], -len(g.orgaos), -g.valor_total))


def montar_regional(
    coletas: list[Coleta], data_inicial: date, data_final: date
) -> RelatorioRegional:
    """Aplica as regras em cada órgão e cruza todos eles. Não acessa a rede."""
    relatorios = [montar_relatorio(c, data_inicial, data_final) for c in coletas]
    contratos = [c for col in coletas for c in col.contratos]
    empresas: dict[str, Empresa] = {}
    for col in coletas:
        empresas.update(col.empresas)
    alertas_rede = rede_entre_orgaos(contratos, empresas)

    nomes = {c.fornecedor_documento: c.fornecedor_nome for c in contratos}
    nomes.update({d: e.razao_social for d, e in empresas.items()})
    valores: dict[str, float] = defaultdict(float)
    for c in contratos:
        valores[c.fornecedor_documento] += c.valor_global
    ranking = ranquear_regiao(relatorios, alertas_rede, nomes, valores)

    na_rede = sorted({d for a in alertas_rede for d in a.fornecedores})
    orgaos_por_fornecedor: dict[str, dict[str, str]] = defaultdict(dict)
    for c in contratos:
        if c.fornecedor_documento in na_rede:
            orgaos_por_fornecedor[c.fornecedor_documento][c.orgao_cnpj] = c.orgao_nome

    return RelatorioRegional(
        data_inicial=data_inicial,
        data_final=data_final,
        orgaos=[
            OrgaoResumo(
                cnpj=r.orgao_cnpj,
                nome=r.orgao_nome,
                total_contratos=r.total_contratos,
                valor_total=r.valor_total,
                alertas=len(r.alertas),
            )
            for r in relatorios
        ],
        ranking=ranking,
        alertas_rede=alertas_rede,
        grupos=montar_grupos(alertas_rede, contratos, nomes),
        grafo=montar_grafo(
            na_rede,
            empresas,
            ranking,
            orgaos=orgaos_por_fornecedor,
            ultimo_contrato=ultima_assinatura(contratos),
        ),
        relatorios=relatorios,
        cnpjs_nao_verificados=sorted({f for col in coletas for f in col.falhas}),
        termos_nao_verificados=sorted({t for col in coletas for t in col.termos_nao_verificados}),
        termos_fora_do_limite=sum(col.termos_fora_do_limite for col in coletas),
    )


async def analisar_regiao(
    cnpjs_orgaos: list[str],
    data_inicial: date,
    data_final: date,
    *,
    pncp: PNCP | None = None,
    cnpj: ConsultaCNPJ | None = None,
    sancoes: CadastroSancoes | None = None,
    tse: DoacoesTSE | None = None,
    tcesp: DespesasTCESP | None = None,
    limite_contratos: int = 2000,
    progresso: Callable[[str], None] | None = None,
) -> RelatorioRegional:
    orgaos = list(dict.fromkeys(so_digitos(c) for c in cnpjs_orgaos))
    if len(orgaos) < 2:
        raise ValueError("Informe pelo menos 2 órgãos para a análise regional.")
    if len(orgaos) > MAXIMO_ORGAOS:
        raise ValueError(f"Máximo de {MAXIMO_ORGAOS} órgãos por análise.")
    avisar = progresso or (lambda _msg: None)
    pncp, cnpj = pncp or PNCP(), cnpj or ConsultaCNPJ()
    sancoes = sancoes if sancoes is not None else CadastroSancoes()  # baixa uma vez só
    tse = tse if tse is not None else DoacoesTSE()  # um estado por eleição, lido uma vez
    tcesp = tcesp if tcesp is not None else DespesasTCESP()

    fila = Fila()  # todos os órgãos dividem a vez no PNCP; Receita e CGU seguem em paralelo

    async def um(i: int, org: str) -> Coleta:
        def avisar_orgao(msg: str) -> None:
            avisar(f"[{i}/{len(orgaos)}] {msg}")

        avisar_orgao(f"Órgão {org}")
        return await coletar(
            org,
            data_inicial,
            data_final,
            pncp=pncp,
            cnpj=cnpj,
            sancoes=sancoes,
            tse=tse,
            tcesp=tcesp,
            limite_contratos=limite_contratos,
            verificar_aditivos=False,  # depois, com um limite para a região toda
            avisar=avisar_orgao,
            fila=fila,
        )

    coletas = await juntas(*(um(i, org) for i, org in enumerate(orgaos, start=1)))
    await conferir_termos(pncp, coletas, ORCAMENTO_REDE, avisar)

    avisar("Cruzando fornecedores entre os órgãos...")
    return montar_regional(coletas, data_inicial, data_final)
