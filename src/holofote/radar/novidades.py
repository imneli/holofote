"""O que mudou desde a última análise: só os indícios novos.

Base do "vigie minha cidade": roda toda semana, compara com o JSON da semana anterior e
avisa só do que apareceu de diferente, em vez de repetir os mesmos alertas.

Um alerta conta como novo quando a combinação (órgão, regra, fornecedores) não existia na
análise anterior, ou existia mas ficou mais grave. Um indício já conhecido que só ganhou mais
contratos (o mesmo grupo de sócios com mais um contrato, por exemplo) NÃO conta: testando em
dados reais, isso fazia quase todo alerta reaparecer toda semana.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import ValidationError

from holofote.modelos import Alerta, Relatorio, RelatorioRegional, Severidade

_PESO = {Severidade.BAIXA: 0, Severidade.MEDIA: 1, Severidade.ALTA: 2}

Chave = tuple[str, str, tuple[str, ...]]


def carregar_relatorio(caminho: str | Path) -> Relatorio | RelatorioRegional:
    """Lê um relatório salvo com --json (de um órgão ou regional)."""
    try:
        dados = json.loads(Path(caminho).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError(f"análise anterior não encontrada: {caminho}") from None
    except json.JSONDecodeError as e:
        raise ValueError(f"{caminho} não é um JSON válido ({e.msg})") from None
    try:
        if isinstance(dados, dict) and "relatorios" in dados:
            return RelatorioRegional.model_validate(dados)
        return Relatorio.model_validate(dados)
    except ValidationError:
        raise ValueError(
            f"{caminho} não parece um relatório do Holofote (gere com --json)"
        ) from None


def alertas_por_orgao(rel: Relatorio | RelatorioRegional) -> list[tuple[str, Alerta]]:
    """Todos os alertas, cada um com o órgão de onde veio ('rede' nos regionais)."""
    if isinstance(rel, Relatorio):
        return [(rel.orgao_cnpj, a) for a in rel.alertas]
    individuais = [(r.orgao_cnpj, a) for r in rel.relatorios for a in r.alertas]
    return individuais + [("rede", a) for a in rel.alertas_rede]


def _chave(orgao: str, alerta: Alerta) -> Chave:
    quem = tuple(sorted(alerta.fornecedores)) or (alerta.titulo,)
    return orgao, alerta.regra, quem


def alertas_novos(
    atual: Relatorio | RelatorioRegional, anterior: Relatorio | RelatorioRegional
) -> list[Alerta]:
    """Alertas de `atual` que não estavam em `anterior` (ou que ficaram mais graves)."""
    if type(atual) is not type(anterior):
        raise ValueError("a análise anterior precisa ser do mesmo tipo (órgão x regional)")
    if isinstance(atual, Relatorio) and atual.orgao_cnpj != anterior.orgao_cnpj:
        raise ValueError(
            f"a análise anterior é de outro órgão ({anterior.orgao_cnpj}, não {atual.orgao_cnpj})"
        )
    gravidade: dict[Chave, int] = {}
    for orgao, a in alertas_por_orgao(anterior):
        k = _chave(orgao, a)
        gravidade[k] = max(gravidade.get(k, -1), _PESO[a.severidade])
    return [
        a
        for orgao, a in alertas_por_orgao(atual)
        if _PESO[a.severidade] > gravidade.get(_chave(orgao, a), -1)
    ]


def marcar_novos(
    atual: Relatorio | RelatorioRegional, anterior: Relatorio | RelatorioRegional
) -> None:
    """Preenche `atual.novos`. O resto do relatório fica completo, para servir de base à
    próxima comparação."""
    atual.novos = alertas_novos(atual, anterior)
