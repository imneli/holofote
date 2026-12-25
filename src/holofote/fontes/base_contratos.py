"""Base local de contratos por órgão, atualizada de forma incremental.

Na primeira vez, baixa todos os contratos do período. Nas seguintes (o vigia roda toda
semana), pede ao PNCP só:

- o que foi **publicado** depois da última carga; e
- o que foi **atualizado** depois da maior `dataAtualizacaoGlobal` já vista (retificações,
  aditivos e correções de contratos antigos).

Isso corta a maior parte das requisições, que é justamente o que o PNCP limita com HTTP 429.
A cada `RECARGA_COMPLETA_DIAS` a base é refeita do zero, para pegar exclusões (o PNCP não
avisa quando um contrato some).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel

from holofote.fontes.pncp import PNCP
from holofote.http import pasta_cache
from holofote.modelos import Contrato
from holofote.util import so_digitos

log = logging.getLogger("holofote.base")

RECARGA_COMPLETA_DIAS = 30
VERSAO = 3
"""2: contratos guardam o valor inicial (regra aditivo_acima_do_limite); 3: e o início da
vigência (regra mei_acima_do_limite). Bases de versão antiga são refeitas."""


class Base(BaseModel):
    versao: int = VERSAO
    orgao: str
    desde: date  # início do período carregado
    ate: date  # fim do período carregado (data de publicação)
    carregado_em: date  # última carga completa
    marca: datetime | None = None  # maior dataAtualizacaoGlobal vista
    contratos: list[Contrato]


def _arquivo(pasta: Path, orgao: str) -> Path:
    return pasta / "contratos" / f"{orgao}.json"


def _ler(arquivo: Path) -> Base | None:
    try:
        base = Base.model_validate_json(arquivo.read_text())
    except (OSError, ValueError):
        return None
    return base if base.versao == VERSAO else None


def _marca(contratos: list[Contrato], atual: datetime | None = None) -> datetime | None:
    datas = [c.atualizado_em for c in contratos if c.atualizado_em] + ([atual] if atual else [])
    return max(datas, default=None)


async def contratos_do_orgao(
    pncp: PNCP,
    cnpj_orgao: str,
    data_inicial: date,
    data_final: date,
    *,
    limite: int | None = None,
    pasta: Path | None = None,
    hoje: date | None = None,
    recarregar: bool = False,
    avisar: Callable[[str], None] = lambda _msg: None,
) -> list[Contrato]:
    """Contratos publicados no período, reaproveitando a base local quando dá."""
    orgao = so_digitos(cnpj_orgao)
    hoje = hoje or date.today()
    arquivo = _arquivo(pasta or pasta_cache(), orgao)
    base = None if recarregar else _ler(arquivo)
    usar = (
        base is not None
        and base.desde <= data_inicial
        and (hoje - base.carregado_em).days < RECARGA_COMPLETA_DIAS
    )

    if usar:
        assert base is not None
        por_id = {c.id: c for c in base.contratos}
        novos = 0
        # 1) publicados depois da última carga (1 dia de folga para o que saiu no mesmo dia)
        if data_final >= base.ate:
            async for c in pncp.contratos(
                base.ate - timedelta(days=1), data_final, cnpj_orgao=orgao
            ):
                novos += c.id not in por_id
                por_id[c.id] = c
        # 2) contratos antigos alterados depois da maior atualização vista
        alterados = 0
        if base.marca is not None:
            async for c in pncp.contratos(
                base.marca.date(), hoje, cnpj_orgao=orgao, pela_atualizacao=True
            ):
                if c.id in por_id or (
                    c.data_publicacao and base.desde <= c.data_publicacao <= data_final
                ):
                    alterados += c.id in por_id
                    por_id[c.id] = c
        avisar(
            f"Base local do órgão: {len(base.contratos)} contratos; "
            f"{novos} novos e {alterados} atualizados desde a última análise."
        )
        todos = list(por_id.values())
        base = base.model_copy(
            update={
                "ate": max(base.ate, data_final),
                "marca": _marca(todos, base.marca),
                "contratos": todos,
            }
        )
    else:
        todos = [
            c
            async for c in pncp.contratos(data_inicial, data_final, cnpj_orgao=orgao, limite=limite)
        ]
        base = Base(
            orgao=orgao,
            desde=data_inicial,
            ate=data_final,
            carregado_em=hoje,
            marca=_marca(todos),
            contratos=todos,
        )

    try:
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        tmp = arquivo.with_suffix(".tmp")
        tmp.write_text(base.model_dump_json())
        tmp.replace(arquivo)
    except OSError as e:  # sem cache em disco a análise segue, só não fica incremental
        log.warning("não foi possível salvar a base de contratos: %s", e)

    no_periodo = [
        c
        for c in base.contratos
        if c.data_publicacao is None or data_inicial <= c.data_publicacao <= data_final
    ]
    no_periodo.sort(key=lambda c: (c.data_publicacao or date.min, c.id))
    return no_periodo[:limite] if limite is not None else no_periodo
