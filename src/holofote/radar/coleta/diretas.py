"""Contratação direta empenhada (TCE-SP) procurada no PNCP."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable
from datetime import date

from holofote.fontes.pncp_busca import BuscaPNCP
from holofote.fontes.tcesp import DespesasTCESP
from holofote.http import ErroFonte
from holofote.radar.coleta.fila import Fila, na_fila
from holofote.radar.coleta.modelo import Coleta, DiretasSemPNCP
from holofote.radar.diretas import MAXIMO_BUSCAS, credores, orgao_no_tce
from holofote.util import normalizar


async def coletar_diretas(
    coleta: Coleta,
    tcesp: DespesasTCESP,
    busca: BuscaPNCP,
    data_inicial: date,
    data_final: date,
    avisar: Callable[[str], None] = lambda _msg: None,
    fila: Fila | None = None,
) -> None:
    """Guarda na coleta os credores de dispensa e inexigibilidade do órgão no TCE-SP, cada um
    procurado no PNCP em todos os órgãos da cidade. Só prefeituras e câmaras paulistas, menos a
    capital; falha de fonte vira aviso."""
    municipais = [c for c in coleta.contratos if c.orgao_esfera == "M" and c.codigo_ibge]
    if not municipais:
        return
    codigo, uf, cidade, orgao = Counter(
        (c.codigo_ibge, c.uf, c.municipio, c.orgao_nome) for c in municipais
    ).most_common(1)[0][0]
    if (uf or "").upper() != "SP":
        return
    if normalizar(cidade or "") == "sao paulo":
        coleta.diretas = DiretasSemPNCP(
            cidade=cidade, ano=None, aviso="a capital não entra no TCE-SP (quem a fiscaliza é o "
            "TCM-SP): contratação direta sem PNCP não conferida"
        )  # fmt: skip
        return
    tipo = orgao_no_tce(orgao)
    if tipo is None:
        coleta.diretas = DiretasSemPNCP(
            cidade=cidade, ano=None, aviso="contratação direta sem PNCP conferida só para "
            "prefeitura e câmara (o nome dos outros órgãos no TCE-SP não casa com segurança)"
        )  # fmt: skip
        return
    anos = list(range(data_inicial.year, data_final.year + 1))
    try:
        ano = await tcesp.ano_disponivel(anos)
        if ano is None:
            raise ErroFonte("nenhum ano a partir de 2024 publicado")
        avisar(f"Lendo as despesas de {cidade} em {ano} no TCE-SP (a primeira vez demora)...")
        empenhos = await tcesp.empenhos(codigo, ano)
    except ErroFonte as e:
        avisar(f"⚠️  Despesas do TCE-SP indisponíveis ({e}); seguindo sem elas.")
        coleta.diretas = DiretasSemPNCP(
            cidade=cidade, ano=None, aviso=f"despesas do TCE-SP não consultadas: {e}"
        )
        return
    lista, lei_antiga = credores(empenhos, tipo)
    resultado = DiretasSemPNCP(
        cidade=cidade, ano=ano, orgao=orgao, credores=lista, lei_antiga=lei_antiga,
        fora_do_ano=ano not in anos,
    )  # fmt: skip
    ja_no_orgao = {c.fornecedor_documento[:8] for c in coleta.contratos}
    procurar = []
    for c in lista:
        if c.documento[:8] in ja_no_orgao:
            c.no_pncp = sum(
                1 for x in coleta.contratos if x.fornecedor_documento[:8] == c.documento[:8]
            )
        elif len(procurar) < MAXIMO_BUSCAS:
            procurar.append(c)
    sem = asyncio.Semaphore(2)

    async def um(c) -> None:
        async with sem:
            try:
                c.no_pncp = len(await busca.contratos_do_fornecedor(c.documento, codigo))
            except ErroFonte:
                resultado.nao_procurados += 1

    if procurar:
        async with na_fila(fila):
            avisar(f"Procurando no PNCP {len(procurar)} credor(es) de contratação direta...")
            await asyncio.gather(*(um(c) for c in procurar))
    resultado.fora_das_buscas = (
        sum(1 for c in lista if c.no_pncp is None) - resultado.nao_procurados
    )
    coleta.diretas = resultado
