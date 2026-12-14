"""Orquestra a análise: busca dados nas fontes, roda as regras e pontua os fornecedores."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from datetime import date

from holofote.fontes import PNCP, ConsultaCNPJ
from holofote.modelos import Alerta, Contrato, Empresa, Relatorio, RiscoFornecedor
from holofote.radar.grafo import montar_grafo
from holofote.radar.regras import REGRAS, candidatos_fracionamento
from holofote.util import so_digitos

_ORDEM = {"alta": 0, "media": 1, "baixa": 2}
PESOS = {"alta": 5, "media": 3, "baixa": 1}
# Indícios de naturezas diferentes se reforçam: cada regra distinta além da primeira soma isto.
BONUS_REGRA_DISTINTA = 3


def aplicar_regras(
    contratos: list[Contrato],
    empresas: dict[str, Empresa],
    regras: list[str] | None = None,
) -> list[Alerta]:
    """Roda as regras escolhidas (ou todas) e ordena por severidade."""
    nomes = regras or list(REGRAS)
    desconhecidas = set(nomes) - set(REGRAS)
    if desconhecidas:
        raise ValueError(f"Regras desconhecidas: {sorted(desconhecidas)}")
    alertas = [a for nome in nomes for a in REGRAS[nome](contratos, empresas)]
    return sorted(alertas, key=lambda a: _ORDEM[a.severidade])


def ranquear(
    alertas: list[Alerta], contratos: list[Contrato], empresas: dict[str, Empresa]
) -> list[RiscoFornecedor]:
    """Pontua cada fornecedor pelos alertas em que aparece.

    pontos = soma dos pesos das severidades + bônus por regra distinta.
    Um fornecedor com 3 indícios médios de naturezas diferentes fica acima de um com
    um único indício alto — é o acúmulo que diferencia acaso de padrão.
    """
    pontos: dict[str, int] = defaultdict(int)
    regras: dict[str, set[str]] = defaultdict(set)
    qtd: dict[str, int] = defaultdict(int)
    for a in alertas:
        for doc in a.fornecedores:
            pontos[doc] += PESOS[a.severidade]
            regras[doc].add(a.regra)
            qtd[doc] += 1

    valor: dict[str, float] = defaultdict(float)
    nomes: dict[str, str] = {}
    for c in contratos:
        valor[c.fornecedor_documento] += c.valor_global
        nomes.setdefault(c.fornecedor_documento, c.fornecedor_nome)

    ranking = [
        RiscoFornecedor(
            documento=doc,
            nome=empresas[doc].razao_social if doc in empresas else nomes.get(doc, doc),
            pontos=p + BONUS_REGRA_DISTINTA * (len(regras[doc]) - 1),
            regras=sorted(regras[doc]),
            alertas=qtd[doc],
            valor_contratado=valor[doc],
        )
        for doc, p in pontos.items()
    ]
    return sorted(ranking, key=lambda r: (-r.pontos, -r.valor_contratado))


async def analisar_orgao(
    cnpj_orgao: str,
    data_inicial: date,
    data_final: date,
    *,
    pncp: PNCP | None = None,
    cnpj: ConsultaCNPJ | None = None,
    limite_contratos: int = 2000,
    regras: list[str] | None = None,
    progresso: Callable[[str], None] | None = None,
) -> Relatorio:
    avisar = progresso or (lambda _msg: None)
    pncp = pncp or PNCP()
    cnpj = cnpj or ConsultaCNPJ()
    cnpj_orgao = so_digitos(cnpj_orgao)

    avisar("Baixando contratos do PNCP...")
    contratos: list[Contrato] = []
    async for c in pncp.contratos(
        data_inicial, data_final, cnpj_orgao=cnpj_orgao, limite=limite_contratos
    ):
        contratos.append(c)
        if len(contratos) % 500 == 0:
            avisar(f"  {len(contratos)} contratos...")
    fornecedores_pj = [c.fornecedor_documento for c in contratos if c.fornecedor_e_empresa]
    avisar(
        f"{len(contratos)} contratos. Consultando o cadastro de "
        f"{len(set(fornecedores_pj))} empresas na Receita..."
    )
    empresas, falhas = await cnpj.varias(fornecedores_pj)
    if not regras or "fracionamento" in regras:
        suspeitas = candidatos_fracionamento(contratos)
        if suspeitas:
            avisar(f"Verificando a modalidade de {len(suspeitas)} compras suspeitas...")
            contratos = await pncp.com_modalidades(contratos, suspeitas)
    avisar("Aplicando as regras do radar...")
    alertas = aplicar_regras(contratos, empresas, regras)
    ranking = ranquear(alertas, contratos, empresas)

    return Relatorio(
        orgao_cnpj=cnpj_orgao,
        orgao_nome=contratos[0].orgao_nome if contratos else None,
        data_inicial=data_inicial,
        data_final=data_final,
        total_contratos=len(contratos),
        valor_total=sum(c.valor_global for c in contratos),
        alertas=alertas,
        ranking=ranking,
        grafo=montar_grafo(fornecedores_pj, empresas, ranking),
        fornecedores_pj=len(set(fornecedores_pj)),
        cnpjs_nao_verificados=falhas,
    )
