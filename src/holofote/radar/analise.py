"""Orquestra a análise: busca dados nas fontes, roda as regras e pontua os fornecedores.

A coleta de cada fonte fica no seu módulo, em radar/coleta/; aqui se decide o que roda (pelas
regras pedidas), o que roda ao mesmo tempo e como os resultados viram o relatório.
"""

from __future__ import annotations

import asyncio
import logging
import zipfile
from collections import defaultdict
from collections.abc import Callable, Coroutine
from datetime import date
from typing import Any, TypeVar

from holofote.fontes import (
    PNCP,
    CadastroSancoes,
    ConsultaCNPJ,
    ItensPNCP,
    ListaCMED,
    PrecosANP,
)
from holofote.fontes.base_contratos import contratos_do_orgao
from holofote.fontes.pncp_busca import BuscaPNCP
from holofote.fontes.querido_diario import QueridoDiario
from holofote.fontes.tcesp import DespesasTCESP
from holofote.fontes.tse import DoacoesTSE
from holofote.http import ErroFonte
from holofote.modelos import (
    Alerta,
    Contrato,
    Empresa,
    Relatorio,
    ResumoIA,
    RiscoFornecedor,
)
from holofote.radar.aditivos import MAXIMO_CONTRATOS, aditivo_acima_do_limite
from holofote.radar.coleta import (
    Coleta,
    DiarioOficial,
    Fila,
    cadastro_dos_fornecedores,
    coletar_combustivel,
    coletar_remedios,
    coletar_sancoes,
    com_credenciamentos,
    com_modalidades,
    compras_de_remedio,
    conferir_termos,
    diario_oficial,
)
from holofote.radar.coleta.diario import MAXIMO_DIARIOS, MAXIMO_FORNECEDORES_DIARIO
from holofote.radar.coleta.diretas import coletar_diretas
from holofote.radar.coleta.doacoes import coletar_doacoes
from holofote.radar.coleta.remedios import MAXIMO_COMPRAS_REMEDIOS
from holofote.radar.combustivel import combustivel_acima_da_anp
from holofote.radar.credenciamento import REGRAS_DE_VALOR, valores_para_regras
from holofote.radar.diario_oficial import contrato_fora_do_pncp
from holofote.radar.diretas import contratacao_direta_sem_pncp
from holofote.radar.doacoes import socio_doou_a_eleito
from holofote.radar.grafo import montar_grafo
from holofote.radar.regras import REGRAS, precisa_cadastro, ultima_assinatura
from holofote.radar.remedios import remedio_acima_do_teto_cmed
from holofote.radar.sancoes import empresa_punida
from holofote.util import so_digitos

__all__ = [  # o que outros módulos (e quem usa o Holofote como biblioteca) importam daqui
    "MAXIMO_COMPRAS_REMEDIOS",
    "MAXIMO_DIARIOS",
    "MAXIMO_FORNECEDORES_DIARIO",
    "PESOS",
    "REGRAS_COM_FONTE_PROPRIA",
    "Coleta",
    "DiarioOficial",
    "analisar_orgao",
    "aplicar_regras",
    "coletar",
    "compras_de_remedio",
    "conferir_termos",
    "diario_oficial",
    "juntas",
    "montar_relatorio",
    "ranquear",
]

log = logging.getLogger("holofote.analise")
T = TypeVar("T")
_ORDEM = {"alta": 0, "media": 1, "baixa": 2}
REGRAS_COM_FONTE_PROPRIA = {
    "empresa_punida",
    "aditivo_acima_do_limite",
    "remedio_acima_do_teto_cmed",
    "combustivel_acima_da_anp",
    "contrato_fora_do_pncp",
    "socio_doou_a_eleito",
    "contratacao_direta_sem_pncp",
}
"""Regras que precisam de dados além de contratos + cadastro (o CEIS/CNEP da CGU, os termos
aditivos do PNCP, a lista de preços da CMED, os preços de combustível da ANP, os itens das
compras no PNCP, os diários oficiais do Querido Diário e as doações de campanha do TSE)."""
PESOS = {"alta": 5, "media": 3, "baixa": 1}
# Indícios de naturezas diferentes se reforçam: cada regra distinta além da primeira soma isto.
BONUS_REGRA_DISTINTA = 3


def aplicar_regras(
    contratos: list[Contrato],
    empresas: dict[str, Empresa],
    regras: list[str] | None = None,
) -> list[Alerta]:
    """Roda as regras escolhidas (ou todas) e ordena por severidade."""
    nomes = [n for n in (regras or list(REGRAS)) if n not in REGRAS_COM_FONTE_PROPRIA]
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

    O valor contratado não soma contratos com o valor do credenciamento inteiro
    (radar/credenciamento.py): a fatia da empresa não é publicada. Empenhos que repetem o
    total da compra entram com o valor inicial de cada um, ou uma vez só se ele não aparecer.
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
    for c in valores_para_regras(contratos).contados:  # o valor que é de cada empresa
        valor[c.fornecedor_documento] += c.valor_global
    for c in contratos:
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


async def coletar(
    cnpj_orgao: str,
    data_inicial: date,
    data_final: date,
    *,
    pncp: PNCP,
    cnpj: ConsultaCNPJ,
    sancoes: CadastroSancoes | None = None,
    cmed: ListaCMED | None = None,
    anp: PrecosANP | None = None,
    itens: ItensPNCP | None = None,
    diarios: QueridoDiario | None = None,
    busca: BuscaPNCP | None = None,
    tse: DoacoesTSE | None = None,
    tcesp: DespesasTCESP | None = None,
    limite_contratos: int = 2000,
    verificar_fracionamento: bool = True,
    verificar_aditivos: bool = True,
    verificar_credenciamentos: bool = True,
    consultar_cadastro: bool = True,
    recarregar: bool = False,
    avisar: Callable[[str], None] = lambda _msg: None,
    fila: Fila | None = None,
) -> Coleta:
    """Baixa os contratos e, com eles, o que cada fonte pedida tiver a acrescentar.

    Depois dos contratos, as fontes rodam ao mesmo tempo (cada uma no seu módulo, em
    radar/coleta/): enquanto o PNCP responde, Receita, CGU, Anvisa, ANP e Querido Diário
    também respondem. As etapas que falam com o PNCP entram numa fila (uma por vez, cada uma
    com a concorrência de sempre), para não somar requisições e levar HTTP 429. Na análise
    regional, todos os órgãos dividem a mesma `fila`.
    """
    cnpj_orgao = so_digitos(cnpj_orgao)
    fila = fila or Fila()
    async with fila:
        avisar("Baixando contratos do PNCP...")
        contratos = await contratos_do_orgao(
            pncp,
            cnpj_orgao,
            data_inicial,
            data_final,
            limite=limite_contratos,
            recarregar=recarregar,
            avisar=avisar,
        )
    coleta = Coleta(cnpj_orgao, contratos, {}, [], cadastro_consultado=consultar_cadastro)
    if limite_contratos and len(contratos) >= limite_contratos:
        # o PNCP tinha mais: os contratos que faltaram não foram analisados (antes, sem aviso)
        coleta.contratos_no_limite = limite_contratos
        avisar(f"Atenção: parou no limite de {limite_contratos} contratos; o período tem mais.")
    com_modalidade = contratos

    async def cadastro() -> None:
        fornecedores = len({c.fornecedor_documento for c in contratos if c.fornecedor_e_empresa})
        avisar(
            f"{len(contratos)} contratos. Consultando o cadastro de "
            f"{fornecedores} empresas na Receita..."
        )
        coleta.empresas, coleta.falhas = await cadastro_dos_fornecedores(contratos, cnpj)

    async def modalidades() -> None:
        nonlocal com_modalidade
        com_modalidade = await com_modalidades(pncp, contratos, avisar, fila=fila)

    async def diario() -> None:
        assert diarios is not None
        coleta.diario = await diario_oficial(
            coleta, data_inicial, data_final, diarios, busca or BuscaPNCP(), avisar, fila=fila
        )

    if not consultar_cadastro:
        avisar(
            f"{len(contratos)} contratos. Cadastro da Receita não consultado: nenhuma regra "
            "escolhida usa."
        )
    if itens is None and (cmed is not None or anp is not None):
        itens = ItensPNCP()
    etapas: list[tuple[str, Coroutine[Any, Any, None]]] = []
    if consultar_cadastro:
        etapas.append(("cadastro da Receita", cadastro()))
    if verificar_fracionamento:
        etapas.append(("modalidade das compras (PNCP)", modalidades()))
    if sancoes is not None:
        etapas.append(("lista de empresas punidas", coletar_sancoes(coleta, sancoes, avisar)))
    if cmed is not None:
        assert itens is not None
        etapas.append(
            ("preços de remédios", coletar_remedios(coleta, cmed, itens, avisar, fila=fila))
        )
    if anp is not None:
        assert itens is not None
        etapas.append(
            ("preços de combustível", coletar_combustivel(coleta, itens, anp, avisar, fila=fila))
        )
    if verificar_aditivos:
        etapas.append(
            (
                "termos aditivos",
                conferir_termos(pncp, [coleta], MAXIMO_CONTRATOS, avisar, fila=fila),
            )
        )
    if diarios is not None:
        etapas.append(("diário oficial", diario()))
    if tse is not None:
        etapas.append(("doações de campanha (TSE)", coletar_doacoes(coleta, tse, avisar)))
    if tcesp is not None:
        etapas.append(
            (
                "despesas do TCE-SP",
                coletar_diretas(
                    coleta,
                    tcesp,
                    busca or BuscaPNCP(),
                    data_inicial,
                    data_final,
                    avisar,
                    fila=fila,
                ),
            )
        )
    await _ao_mesmo_tempo(etapas, avisar)
    coleta.contratos = com_modalidade
    if verificar_credenciamentos:
        # Depois do cadastro: capital e MEI só apontam alguém sabendo quem é a empresa.
        coleta.contratos = await com_credenciamentos(
            pncp, coleta.contratos, coleta.empresas, avisar, fila=fila
        )
    return coleta


async def _ao_mesmo_tempo(
    etapas: list[tuple[str, Coroutine[Any, Any, None]]], avisar: Callable[[str], None]
) -> None:
    """Roda as etapas juntas. Cada fonte já trata a própria indisponibilidade; se uma escapar
    (ErroFonte ou arquivo corrompido), vira aviso e as outras seguem: fonte opcional não
    derruba a análise. Erro de programação continua derrubando (e cancela as outras)."""

    async def protegida(nome: str, etapa: Coroutine[Any, Any, None]) -> None:
        try:
            await etapa
        except (ErroFonte, zipfile.BadZipFile) as e:
            log.warning("etapa %s falhou: %s", nome, e)
            avisar(f"⚠️  {nome[0].upper()}{nome[1:]} indisponível ({e}); seguindo sem.")

    await juntas(*(protegida(nome, etapa) for nome, etapa in etapas))


async def juntas(*etapas: Coroutine[Any, Any, T]) -> list[T]:
    """Roda as etapas ao mesmo tempo e devolve os resultados na ordem. Se uma falhar, as
    outras são canceladas e o erro original sobe (não um ExceptionGroup), para quem chamou
    tratar ErroFonte como antes."""
    try:
        async with asyncio.TaskGroup() as grupo:
            tarefas = [grupo.create_task(e) for e in etapas]
    except BaseExceptionGroup as grupo_de_erros:
        raise grupo_de_erros.exceptions[0] from None
    return [t.result() for t in tarefas]


def montar_relatorio(
    coleta: Coleta,
    data_inicial: date,
    data_final: date,
    regras: list[str] | None = None,
    *,
    alertas_extra: list[Alerta] = (),
    ia: ResumoIA | None = None,
) -> Relatorio:
    alertas = aplicar_regras(coleta.contratos, coleta.empresas, regras)
    if not regras or "empresa_punida" in regras:
        alertas += empresa_punida(coleta.contratos, coleta.sancoes)
    if coleta.cmed is not None and (not regras or "remedio_acima_do_teto_cmed" in regras):
        alertas += remedio_acima_do_teto_cmed(coleta.contratos, coleta.itens_remedios, coleta.cmed)
    if not regras or "aditivo_acima_do_limite" in regras:
        alertas += aditivo_acima_do_limite(coleta.contratos, coleta.termos)
    if (not regras or "combustivel_acima_da_anp" in regras) and coleta.precos_anp:
        alertas += combustivel_acima_da_anp(
            coleta.contratos, coleta.itens_combustivel, coleta.precos_anp
        )
    if coleta.diario and (not regras or "contrato_fora_do_pncp" in regras):
        d = coleta.diario
        alertas += contrato_fora_do_pncp(d.extratos, d.no_pncp, cidade=d.cidade)
    if coleta.doacoes is not None and (not regras or "socio_doou_a_eleito" in regras):
        alertas += socio_doou_a_eleito(coleta.contratos, coleta.empresas, coleta.doacoes)
    d = coleta.diretas
    if d and d.ano and (not regras or "contratacao_direta_sem_pncp" in regras):
        alertas += contratacao_direta_sem_pncp(
            d.credores, cidade=d.cidade, ano=d.ano, orgao=d.orgao
        )
    alertas.sort(key=lambda a: _ORDEM[a.severidade])
    if alertas_extra:
        ordem = {"alta": 0, "media": 1, "baixa": 2}
        alertas = sorted([*alertas, *alertas_extra], key=lambda a: ordem[a.severidade])
    ranking = ranquear(alertas, coleta.contratos, coleta.empresas)
    fornecedores = coleta.fornecedores_pj
    return Relatorio(
        orgao_cnpj=coleta.cnpj_orgao,
        orgao_nome=coleta.orgao_nome,
        data_inicial=data_inicial,
        data_final=data_final,
        total_contratos=len(coleta.contratos),
        valor_total=sum(c.valor_global for c in coleta.contratos),
        alertas=alertas,
        ranking=ranking,
        grafo=montar_grafo(
            fornecedores,
            coleta.empresas,
            ranking,
            ultimo_contrato=ultima_assinatura(coleta.contratos),
        ),
        fornecedores_pj=len(set(fornecedores)),
        ia=ia,
        cnpjs_nao_verificados=coleta.falhas,
        lista_sancoes=coleta.lista_sancoes,
        lista_cmed=coleta.cmed.tabela.referencia if coleta.cmed else None,
        termos_verificados=len(coleta.termos),
        termos_nao_verificados=coleta.termos_nao_verificados,
        termos_fora_do_limite=coleta.termos_fora_do_limite,
        diario_oficial=coleta.diario.resumo() if coleta.diario else None,
        doacoes_eleitorais=coleta.doacoes_resumo,
        contratacao_direta=coleta.diretas.resumo() if coleta.diretas else None,
        cadastro_consultado=coleta.cadastro_consultado,
        contratos_no_limite=coleta.contratos_no_limite,
    )


async def analisar_orgao(
    cnpj_orgao: str,
    data_inicial: date,
    data_final: date,
    *,
    pncp: PNCP | None = None,
    cnpj: ConsultaCNPJ | None = None,
    sancoes: CadastroSancoes | None = None,
    cmed: ListaCMED | None = None,
    anp: PrecosANP | None = None,
    itens: ItensPNCP | None = None,
    diarios: QueridoDiario | None = None,
    busca: BuscaPNCP | None = None,
    tse: DoacoesTSE | None = None,
    tcesp: DespesasTCESP | None = None,
    limite_contratos: int = 2000,
    regras: list[str] | None = None,
    progresso: Callable[[str], None] | None = None,
    usar_ia: bool = False,
) -> Relatorio:
    """Coleta os contratos do órgão, consulta os fornecedores e aplica as regras.

    Com `usar_ia=True`, roda também a regra opcional CNAE x objeto (radar/ia.py), que
    chama a API da Anthropic e tem custo.
    """
    combustivel = not regras or "combustivel_acima_da_anp" in regras
    doacoes = not regras or "socio_doou_a_eleito" in regras
    coleta = await coletar(
        cnpj_orgao,
        data_inicial,
        data_final,
        pncp=pncp or PNCP(),
        cnpj=cnpj or ConsultaCNPJ(),
        sancoes=(sancoes if sancoes is not None else CadastroSancoes())
        if not regras or "empresa_punida" in regras
        else None,
        cmed=(cmed or ListaCMED())
        if not regras or "remedio_acima_do_teto_cmed" in regras
        else None,
        anp=(anp or PrecosANP()) if combustivel else None,
        itens=itens or ItensPNCP(),
        diarios=(diarios or QueridoDiario())
        if not regras or "contrato_fora_do_pncp" in regras
        else None,
        busca=busca,
        tse=(tse or DoacoesTSE()) if doacoes else None,
        tcesp=(tcesp or DespesasTCESP())
        if not regras or "contratacao_direta_sem_pncp" in regras
        else None,
        limite_contratos=limite_contratos,
        verificar_fracionamento=not regras or "fracionamento" in regras,
        verificar_aditivos=not regras or "aditivo_acima_do_limite" in regras,
        verificar_credenciamentos=not regras or bool(set(regras) & set(REGRAS_DE_VALOR)),
        consultar_cadastro=usar_ia or doacoes or precisa_cadastro(regras),
        avisar=progresso or (lambda _msg: None),
    )
    alertas_ia: list[Alerta] = []
    resumo_ia = None
    if usar_ia:
        from holofote.radar.ia import verificar_cnae_objeto

        if progresso:
            progresso("Comparando o ramo das empresas com o que venderam (IA)...")
        alertas_ia, resumo_ia = await verificar_cnae_objeto(coleta.contratos, coleta.empresas)
    if progresso:
        progresso("Aplicando as regras do radar...")
    return montar_relatorio(
        coleta, data_inicial, data_final, regras, alertas_extra=alertas_ia, ia=resumo_ia
    )
