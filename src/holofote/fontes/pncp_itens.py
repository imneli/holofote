"""Itens de uma compra no PNCP e o preço unitário homologado de cada um.

Base para regras de preço (ex.: remédio acima da tabela CMED, combustível acima da ANP).
A investigação que levou a este conector, e por que ele ainda não alimenta uma regra de
comparação entre cidades, está em docs/investigacao-precos.md.

Cuidados que este módulo já resolve:

- a base é `/api/pncp`, não `/api/consulta` como no resto do PNCP;
- sem `tamanhoPagina`, a lista de itens vem cortada em 10, sem aviso;
- o CNPJ da compra pode ser diferente do CNPJ do contrato (outra unidade da prefeitura):
  use sempre o `Contrato.compra_id`.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

from pydantic import BaseModel, Field

from holofote.fontes.pncp import _partes_compra
from holofote.http import ClienteHTTP, pasta_cache
from holofote.util import so_digitos

BASE_URL = "https://pncp.gov.br/api/pncp"
TAMANHO_PAGINA_ITENS = 500
"""O endpoint aceita páginas grandes (testado até 5.000); 500 cobre quase toda compra numa
página só sem respostas enormes."""


class ResultadoItem(BaseModel):
    """Um fornecedor vencedor de um item, com o preço homologado."""

    fornecedor_documento: str
    fornecedor_nome: str
    quantidade: float = 0.0
    valor_unitario: float = 0.0
    valor_total: float = 0.0
    data: date | None = None
    cancelado: bool = False


class ItemCompra(BaseModel):
    """Um item de uma licitação ou dispensa publicada no PNCP."""

    compra_id: str = Field(description="numeroControlePncpCompra")
    numero: int
    descricao: str
    material: bool = Field(description="True para material, False para serviço")
    unidade: str = ""
    quantidade: float = 0.0
    valor_unitario_estimado: float | None = None
    situacao: str | None = Field(default=None, description="Homologado, Em andamento...")
    tem_resultado: bool = False
    catalogo: str | None = Field(
        default=None, description="Nome do catálogo do código (raramente preenchido)"
    )
    codigo_catalogo: str | None = None
    ncm: str | None = None
    resultados: list[ResultadoItem] = Field(default_factory=list)


def item_de_pncp(compra_id: str, bruto: dict[str, Any]) -> ItemCompra:
    estimado = bruto.get("valorUnitarioEstimado")
    return ItemCompra(
        compra_id=compra_id,
        numero=int(bruto.get("numeroItem") or 0),
        descricao=" ".join((bruto.get("descricao") or "").split()),
        material=bruto.get("materialOuServico") == "M",
        unidade=(bruto.get("unidadeMedida") or "").strip(),
        quantidade=float(bruto.get("quantidade") or 0.0),
        valor_unitario_estimado=float(estimado) if estimado is not None else None,
        situacao=bruto.get("situacaoCompraItemNome"),
        tem_resultado=bool(bruto.get("temResultado")),
        catalogo=(bruto.get("catalogo") or {}).get("nome"),
        codigo_catalogo=str(c) if (c := bruto.get("catalogoCodigoItem")) else None,
        ncm=bruto.get("ncmNbsCodigo") or None,
    )


def resultado_de_pncp(bruto: dict[str, Any]) -> ResultadoItem:
    try:
        data = date.fromisoformat((bruto.get("dataResultado") or "")[:10])
    except ValueError:
        data = None
    return ResultadoItem(
        fornecedor_documento=so_digitos(bruto.get("niFornecedor") or ""),
        fornecedor_nome=bruto.get("nomeRazaoSocialFornecedor") or "",
        quantidade=float(bruto.get("quantidadeHomologada") or 0.0),
        valor_unitario=float(bruto.get("valorUnitarioHomologado") or 0.0),
        valor_total=float(bruto.get("valorTotalHomologado") or 0.0),
        data=data,
        cancelado=bool(bruto.get("dataCancelamento")),
    )


class ItensPNCP:
    def __init__(self, http: ClienteHTTP | None = None) -> None:
        self.http = http or ClienteHTTP(
            BASE_URL,
            cache_ttl=7 * 24 * 3600,  # item homologado quase nunca muda
            cache_disco=pasta_cache() / "pncp-itens",
        )

    @staticmethod
    def _caminho(compra_id: str) -> str:
        partes = _partes_compra(compra_id)
        if not partes:
            raise ValueError(f"Identificador de compra inválido: {compra_id!r}")
        cnpj, ano, seq = partes
        return f"/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens"

    async def itens(self, compra_id: str) -> list[ItemCompra]:
        """Todos os itens da compra (uma chamada por página de 500), sem os resultados."""
        caminho = self._caminho(compra_id)
        itens: list[ItemCompra] = []
        pagina = 1
        while True:
            dados = await self.http.get_json(
                caminho, {"pagina": pagina, "tamanhoPagina": TAMANHO_PAGINA_ITENS}
            )
            lote = dados or []
            itens += [item_de_pncp(compra_id, b) for b in lote]
            if len(lote) < TAMANHO_PAGINA_ITENS:
                return itens
            pagina += 1

    async def resultados(self, compra_id: str, numero_item: int) -> list[ResultadoItem]:
        """Fornecedores vencedores do item, com o preço unitário homologado (1 chamada)."""
        dados = await self.http.get_json(f"{self._caminho(compra_id)}/{numero_item}/resultados")
        return [resultado_de_pncp(b) for b in dados or []]

    async def com_resultados(
        self, itens: list[ItemCompra], concorrencia: int = 4
    ) -> list[ItemCompra]:
        """Preenche os resultados dos itens que têm resultado. Uma chamada por item: filtre
        antes só os itens que interessam."""
        sem = asyncio.Semaphore(concorrencia)

        async def um(item: ItemCompra) -> ItemCompra:
            if not item.tem_resultado:
                return item
            async with sem:
                res = await self.resultados(item.compra_id, item.numero)
            return item.model_copy(update={"resultados": res})

        return list(await asyncio.gather(*(um(i) for i in itens)))

    async def fechar(self) -> None:
        await self.http.fechar()
