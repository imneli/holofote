"""Extratos de contrato do diário oficial (Querido Diário) e a busca deles no PNCP."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Callable
from datetime import date

from holofote.fontes import IBGE
from holofote.fontes.extratos import extratos_de_contrato
from holofote.fontes.pncp_busca import BuscaPNCP
from holofote.fontes.querido_diario import Diario, QueridoDiario
from holofote.http import ErroFonte
from holofote.modelos import Contrato
from holofote.radar.coleta.fila import Fila, na_fila
from holofote.radar.coleta.modelo import Coleta, DiarioOficial
from holofote.radar.diario_oficial import elegivel, pode_so_no_diario

MAXIMO_DIARIOS = 100
"""Diários oficiais lidos por análise (1 download cada, guardado em cache): um trimestre de
diário diário. Acima disso, ficam os mais recentes."""
MAXIMO_FORNECEDORES_DIARIO = 100
"""Fornecedores dos extratos procurados na busca do PNCP (1 chamada cada)."""
DOWNLOADS_SIMULTANEOS = 3
"""Textos de diário baixados ao mesmo tempo (arquivos estáticos do Querido Diário)."""


def cidade_do_orgao(contratos: list[Contrato]) -> tuple[str, str] | None:
    """(código IBGE, "Cidade (UF)") do órgão, pela unidade dos contratos dele."""
    contagem: dict[tuple[str, str], int] = defaultdict(int)
    for c in contratos:
        if c.codigo_ibge and c.orgao_esfera == "M":
            contagem[(c.codigo_ibge, f"{c.municipio} ({c.uf})")] += 1
    return max(contagem, key=lambda k: contagem[k], default=None)


async def _textos(diarios: QueridoDiario, edicoes: list[Diario]) -> list[str | None]:
    """Texto de cada edição, na ordem; None para a que não pôde ser baixada."""
    sem = asyncio.Semaphore(DOWNLOADS_SIMULTANEOS)

    async def um(d: Diario) -> str | None:
        async with sem:
            try:
                return await diarios.texto(d)
            except ErroFonte:
                return None

    return await asyncio.gather(*(um(d) for d in edicoes))


async def diario_oficial(
    coleta: Coleta,
    data_inicial: date,
    data_final: date,
    diarios: QueridoDiario,
    busca: BuscaPNCP,
    avisar: Callable[[str], None] = lambda _msg: None,
    *,
    ibge: IBGE | None = None,
    fila: Fila | None = None,
) -> DiarioOficial | None:
    """Lê os extratos de contrato do diário oficial da cidade do órgão (só órgãos municipais)
    e procura cada fornecedor no PNCP. Falha de fonte vira aviso: a análise segue sem a regra."""
    if not (cidade := cidade_do_orgao(coleta.contratos)):
        return None
    codigo, nome = cidade
    resultado = DiarioOficial(cidade=nome, codigo_ibge=codigo)
    try:
        populacao = (await (ibge or IBGE()).populacao([codigo])).get(codigo)
    except ErroFonte:
        populacao = None
    if populacao is None or pode_so_no_diario(populacao, data_final):
        resultado.aviso = (
            f"diário oficial de {nome}: não conferido (população desconhecida)"
            if populacao is None
            else f"diário oficial de {nome}: não conferido, cidade com até 20 mil habitantes "
            "(até 01/04/2027 a Lei 14.133, art. 176, permite publicar só no diário oficial)"
        )
        return resultado
    avisar(f"Lendo os extratos de contrato do diário oficial de {nome} (Querido Diário)...")
    try:
        cobertura = await diarios.cobertura(codigo)
        if not cobertura or not cobertura.coberta:
            resultado.aviso = f"diário oficial de {nome}: cidade sem cobertura no Querido Diário"
            return resultado
        edicoes = await diarios.diarios(
            codigo, data_inicial, data_final, busca="extrato | extratos"
        )
    except ErroFonte as e:
        avisar(f"⚠️  Querido Diário indisponível ({e}); seguindo sem o diário oficial.")
        resultado.aviso = f"diário oficial de {nome}: Querido Diário indisponível"
        return resultado
    if not edicoes:
        resultado.aviso = f"diário oficial de {nome}: nenhuma edição no período no Querido Diário"
        return resultado
    edicoes = edicoes[-MAXIMO_DIARIOS:]
    textos = await _textos(diarios, edicoes)
    if all(t is None for t in textos):
        avisar("⚠️  Querido Diário indisponível (nenhum texto baixado); seguindo sem o diário.")
        resultado.aviso = f"diário oficial de {nome}: Querido Diário indisponível"
        return resultado
    for d, texto in zip(edicoes, textos, strict=True):
        if texto is not None:
            resultado.extratos += extratos_de_contrato(
                texto, d.data, d.url, ignorar={coleta.cnpj_orgao}
            )
    resultado.nao_baixados = sum(t is None for t in textos)
    resultado.diarios = len(edicoes) - resultado.nao_baixados
    if resultado.nao_baixados:
        avisar(f"⚠️  {resultado.nao_baixados} edição(ões) do diário sem texto; ficaram de fora.")
    hoje = date.today()
    elegiveis = {e.fornecedor_documento for e in resultado.extratos if elegivel(e, hoje)}
    fornecedores = sorted(d for d in elegiveis if d)[:MAXIMO_FORNECEDORES_DIARIO]
    sem = asyncio.Semaphore(2)

    async def um(doc: str) -> tuple[str, list[Contrato] | None]:
        async with sem:
            try:
                return doc, await busca.contratos_do_fornecedor(doc, codigo)
            except ErroFonte:
                return doc, None

    if fornecedores:
        async with na_fila(fila):
            avisar(
                f"Procurando no PNCP os contratos de {len(fornecedores)} fornecedor(es) do "
                "diário..."
            )
            for doc, achados in await asyncio.gather(*(um(d) for d in fornecedores)):
                if achados is not None:
                    resultado.no_pncp[doc] = achados
    if falhas := len(fornecedores) - len(resultado.no_pncp):
        avisar(f"⚠️  {falhas} fornecedor(es) do diário não puderam ser procurados no PNCP.")
    return resultado
