"""Busca do portal do PNCP: contratos de um fornecedor numa cidade, em qualquer órgão.

A API de consulta do PNCP (`/api/consulta`) não filtra por fornecedor: para saber se um
contrato de uma empresa está no PNCP, seria preciso baixar todos os contratos de todos os
órgãos da cidade, mês a mês. A busca do portal (`/api/search`, a mesma da tela de busca de
pncp.gov.br) responde isso numa chamada só:

    /api/search/?q=<CNPJ do fornecedor>&tipos_documento=contrato&municipios=<código IBGE>

Ela devolve contratos e empenhos de qualquer órgão com unidade na cidade (prefeitura, fundos,
autarquias, câmara), publicados em qualquer data. Cuidados:

- não é a API documentada do PNCP: pode mudar sem aviso. Por isso conferimos o CNPJ do
  fornecedor e o município de cada resultado, em vez de confiar no filtro;
- a busca `q` é por texto: o CNPJ pode casar com outros campos. Ficamos só com os resultados
  em que o fornecedor é o CNPJ pedido (ou outro estabelecimento da mesma empresa);
- em 12/2026 ela derrubava parte das conexões ("Server disconnected"): retentativa generosa.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from holofote.http import ClienteHTTP, pasta_cache
from holofote.modelos import Contrato
from holofote.util import so_digitos

BASE_URL = "https://pncp.gov.br/api/search"
TAMANHO_PAGINA = 50
MAXIMO_PAGINAS = 6
"""300 contratos do mesmo fornecedor na mesma cidade bastam; acima disso o mais recente basta."""


def _data(valor: str | None) -> date | None:
    try:
        return date.fromisoformat((valor or "")[:10])
    except ValueError:
        return None


def contrato_da_busca(item: dict[str, Any]) -> Contrato:
    caminho = item.get("item_url") or ""
    return Contrato(
        id=item.get("numero_controle_pncp") or caminho,
        orgao_cnpj=so_digitos(item.get("orgao_cnpj") or ""),
        orgao_nome=item.get("orgao_nome") or "",
        orgao_esfera=item.get("esfera_id"),
        uf=item.get("uf"),
        municipio=item.get("municipio_nome"),
        codigo_ibge=str(item.get("codigo_ibge") or "") or None,
        fornecedor_documento=so_digitos(item.get("fornecedor_ni") or ""),
        fornecedor_nome=item.get("fornecedor_nome") or "",
        tipo_pessoa=item.get("fornecedor_tipo_pessoa"),
        objeto=(item.get("description") or "").strip(),
        valor_global=float(item.get("valor_global") or 0.0),
        data_assinatura=_data(item.get("data_assinatura")),
        data_publicacao=_data(item.get("data_publicacao_pncp")),
        compra_id=item.get("numero_contratacao"),
        url=f"https://pncp.gov.br/app{caminho}" if caminho.startswith("/") else None,
    )


class BuscaPNCP:
    def __init__(self, http: ClienteHTTP | None = None) -> None:
        self.http = http or ClienteHTTP(
            BASE_URL,
            tentativas=8,
            espera_base=0.5,
            cache_ttl=24 * 3600,
            cache_disco=pasta_cache() / "pncp_busca",
        )

    async def contratos_do_fornecedor(self, cnpj: str, codigo_ibge: str) -> list[Contrato]:
        """Contratos e empenhos do fornecedor (mesmo CNPJ raiz) com órgãos da cidade."""
        cnpj = so_digitos(cnpj)
        achados: list[Contrato] = []
        for pagina in range(1, MAXIMO_PAGINAS + 1):
            dados = await self.http.get_json(
                "/",
                {
                    "q": cnpj,
                    "tipos_documento": "contrato",
                    "ordenacao": "-data",
                    "pagina": pagina,
                    "tam_pagina": TAMANHO_PAGINA,
                    "status": "todos",
                    "municipios": codigo_ibge,
                },
            )
            itens = (dados or {}).get("items") or []
            achados += [contrato_da_busca(i) for i in itens]
            if len(itens) < TAMANHO_PAGINA or pagina * TAMANHO_PAGINA >= int(
                (dados or {}).get("total") or 0
            ):
                break
        return [
            c
            for c in achados
            if c.fornecedor_documento[:8] == cnpj[:8] and c.codigo_ibge == str(codigo_ibge)
        ]
