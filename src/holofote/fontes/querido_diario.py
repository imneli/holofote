"""Conector do Querido Diário (Open Knowledge Brasil): diários oficiais dos municípios.

Documentação: https://api.queridodiario.org.br/docs. Não exige chave. O endereço antigo,
https://queridodiario.ok.org.br/api, só redireciona para este.

O que a API oferece (conferido em 12/2026; detalhes em docs/investigacao-querido-diario.md):

- `/cities/{ibge}`: cobertura da cidade. `level` 0 = sem diários; 1, 2 ou 3 = com diários
  (3 = busca no texto). Pouco mais de 950 das 5.570 cidades têm alguma cobertura, e mesmo nas
  cobertas há buracos de meses (ex.: uma capital sem nenhum diário em 2025).
- `/gazettes`: diários por cidade e período, com busca no texto (`querystring`). Os trechos
  (`excerpts`) são cortados e fundidos pela busca, então não servem para ler extratos de
  contrato inteiros. Cada diário traz `txt_url`, o texto completo extraído do PDF, que é o
  que usamos.

A API do Querido Diário oscila (HTTP 520 do Cloudflare de vez em quando): as consultas usam
retentativa, e o texto de cada diário, que não muda depois de publicado, fica no cache em disco.
"""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from holofote.http import USER_AGENT, ClienteHTTP, ErroFonte, pasta_cache

BASE_URL = "https://api.queridodiario.org.br"
TAMANHO_PAGINA = 100
MAXIMO_DIARIOS = 400
"""Mais que um ano de diários de uma capital: acima disso, algo está errado no pedido."""


class Cobertura(BaseModel):
    codigo_ibge: str
    nome: str
    uf: str
    nivel: int = Field(description="0 = sem diários no Querido Diário; 1 a 3 = com diários")
    disponivel_desde: date | None = None

    @property
    def coberta(self) -> bool:
        return self.nivel > 0


class Diario(BaseModel):
    """Uma edição do diário oficial de um município."""

    codigo_ibge: str
    data: date
    edicao: str | None = None
    extra: bool = False
    url: str = Field(description="PDF original, no acervo do Querido Diário")
    txt_url: str | None = Field(default=None, description="Texto extraído do PDF")


def diario_de_qd(bruto: dict[str, Any]) -> Diario:
    return Diario(
        codigo_ibge=str(bruto.get("territory_id") or ""),
        data=date.fromisoformat(bruto["date"]),
        edicao=(str(bruto["edition"]).strip() or None) if bruto.get("edition") else None,
        extra=bool(bruto.get("is_extra_edition")),
        url=bruto.get("url") or "",
        txt_url=bruto.get("txt_url") or None,
    )


class QueridoDiario:
    """Diários oficiais municipais pelo Querido Diário, com o texto completo em cache."""

    def __init__(
        self,
        http: ClienteHTTP | None = None,
        *,
        pasta: Path | None = None,
        client: httpx.AsyncClient | None = None,
        tentativas: int = 4,
        espera_base: float = 2.0,
    ) -> None:
        self.http = http or ClienteHTTP(
            BASE_URL,
            timeout=90.0,
            tentativas=tentativas,
            espera_base=espera_base,
            cache_ttl=6 * 3600,
            cache_disco=pasta_cache() / "querido_diario" / "api",
        )
        self._pasta = pasta or (pasta_cache() / "querido_diario" / "textos")
        self._client = client
        self._tentativas = tentativas
        self._espera_base = espera_base

    async def cobertura(self, codigo_ibge: str) -> Cobertura | None:
        dados = await self.http.get_json(f"/cities/{codigo_ibge}")
        cidade = (dados or {}).get("city")
        if not cidade:
            return None
        desde = cidade.get("availability_date") or ""
        return Cobertura(
            codigo_ibge=str(cidade.get("territory_id") or codigo_ibge),
            nome=cidade.get("territory_name") or "",
            uf=cidade.get("state_code") or "",
            nivel=int(cidade.get("level") or 0),
            disponivel_desde=date.fromisoformat(desde) if desde else None,
        )

    async def diarios(
        self, codigo_ibge: str, data_inicial: date, data_final: date, *, busca: str | None = None
    ) -> list[Diario]:
        """Diários publicados no período, do mais antigo para o mais novo.

        Com `busca` (sintaxe "simple query string" do OpenSearch, ex.: '"extrato do contrato"'),
        só os diários que contêm o texto: corta os downloads sem perder extratos.
        """
        diarios: list[Diario] = []
        offset = 0
        while offset < MAXIMO_DIARIOS:
            params: dict[str, Any] = {
                "territory_ids": codigo_ibge,
                "published_since": data_inicial.isoformat(),
                "published_until": data_final.isoformat(),
                "size": TAMANHO_PAGINA,
                "offset": offset,
                "sort_by": "ascending_date",
            }
            if busca:
                params |= {"querystring": busca, "excerpt_size": 50, "number_of_excerpts": 1}
            dados = await self.http.get_json("/gazettes", params) or {}
            pagina = dados.get("gazettes") or []
            diarios += [diario_de_qd(g) for g in pagina if g.get("date")]
            offset += TAMANHO_PAGINA
            if not pagina or offset >= int(dados.get("total_gazettes") or 0):
                break
        return [d for d in diarios if data_inicial <= d.data <= data_final]

    def _arquivo(self, diario: Diario) -> Path:
        nome = (diario.txt_url or "").rsplit("/", 1)[-1] or f"{diario.data}.txt"
        return self._pasta / diario.codigo_ibge / nome

    async def texto(self, diario: Diario) -> str:
        """Texto completo do diário. Fica no cache em disco: um diário publicado não muda."""
        if not diario.txt_url:
            raise ErroFonte(f"Diário de {diario.data} sem texto extraído no Querido Diário")
        arquivo = self._arquivo(diario)
        if arquivo.exists():
            return arquivo.read_text(encoding="utf-8")
        client = self._client or httpx.AsyncClient(
            timeout=120.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        try:
            texto = await self._baixar(client, diario.txt_url)
        finally:
            if self._client is None:
                await client.aclose()
        try:
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text(texto, encoding="utf-8")
        except OSError:
            pass  # cache é otimização
        return texto

    async def _baixar(self, client: httpx.AsyncClient, url: str) -> str:
        erro: str = ""
        for tentativa in range(self._tentativas):
            if tentativa:
                await asyncio.sleep(self._espera_base * 2 ** (tentativa - 1))
            try:
                resp = await client.get(url)
            except httpx.TransportError as e:
                erro = str(e)
                continue
            if resp.status_code == 200:
                return resp.text
            erro = f"HTTP {resp.status_code}"
            if resp.status_code == 404:
                break
        raise ErroFonte(f"Querido Diário: texto do diário indisponível ({erro}): {url}")
