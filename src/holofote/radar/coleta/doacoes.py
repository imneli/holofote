"""Doações de campanha (TSE) aos eleitos do município do órgão."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable

from holofote.fontes.tse import DoacoesTSE, eleicao_do_mandato
from holofote.http import ErroFonte
from holofote.radar.coleta.modelo import Coleta


async def coletar_doacoes(
    coleta: Coleta, tse: DoacoesTSE, avisar: Callable[[str], None] = lambda _msg: None
) -> None:
    """Guarda na coleta as doações aos eleitos da cidade, nas eleições dos mandatos em que os
    contratos foram assinados. Só órgãos municipais; falha de fonte vira aviso."""
    municipais = [c for c in coleta.contratos if c.orgao_esfera == "M" and c.municipio and c.uf]
    if not municipais:
        coleta.doacoes_resumo = "doações de campanha (TSE): o órgão não é municipal"
        return
    municipio, uf = Counter((c.municipio, c.uf) for c in municipais).most_common(1)[0][0]
    anos = sorted({eleicao_do_mandato(c.data_assinatura) for c in municipais if c.data_assinatura})
    avisar(f"Conferindo doações de campanha a eleitos de {municipio} (TSE, {uf})...")
    doacoes = []
    try:
        for ano in anos:
            doacoes += await tse.do_municipio(municipio, uf, ano)
    except ErroFonte as e:
        avisar(f"⚠️  Doações de campanha indisponíveis ({e}); seguindo sem elas.")
        coleta.doacoes_resumo = f"doações de campanha (TSE) não consultadas: {e}"
        return
    coleta.doacoes = doacoes
    doadores = len({(d.doador, d.doador_meio_cpf) for d in doacoes})
    eleicoes = " e ".join(str(a) for a in anos)
    coleta.doacoes_resumo = (
        f"doações de campanha (TSE, eleição de {eleicoes}) a eleitos de {municipio}: "
        f"{doadores} doador(es) pessoa física comparados aos sócios dos fornecedores"
    )
