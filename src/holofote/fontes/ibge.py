"""Conector da API de localidades do IBGE.

Documentação: https://servicodados.ibge.gov.br/api/docs/localidades
"""

from __future__ import annotations

from typing import Any

from holofote.http import ClienteHTTP
from holofote.modelos import Municipio
from holofote.util import normalizar

BASE_URL = "https://servicodados.ibge.gov.br/api/v1/localidades"


def municipio_de_ibge(bruto: dict[str, Any]) -> Municipio:
    uf = ((bruto.get("microrregiao") or {}).get("mesorregiao") or {}).get("UF") or {}
    if not uf:  # alguns municípios só têm a hierarquia "regiao-imediata"
        imediata = bruto.get("regiao-imediata") or {}
        uf = (imediata.get("regiao-intermediaria") or {}).get("UF") or {}
    return Municipio(
        codigo_ibge=str(bruto["id"]),
        nome=bruto["nome"],
        uf=uf.get("sigla", ""),
        regiao=(uf.get("regiao") or {}).get("nome"),
    )


class IBGE:
    def __init__(self, http: ClienteHTTP | None = None) -> None:
        self.http = http or ClienteHTTP(BASE_URL, cache_ttl=7 * 24 * 3600)

    async def municipios(self, uf: str | None = None) -> list[Municipio]:
        caminho = f"/estados/{uf.upper()}/municipios" if uf else "/municipios"
        dados = await self.http.get_json(caminho) or []
        return [municipio_de_ibge(m) for m in dados]

    async def buscar_municipio(self, nome: str, uf: str | None = None) -> list[Municipio]:
        """Busca por nome, ignorando acentos e maiúsculas. Matches exatos vêm primeiro."""
        alvo = normalizar(nome)
        encontrados = [m for m in await self.municipios(uf) if alvo in normalizar(m.nome)]
        return sorted(encontrados, key=lambda m: (normalizar(m.nome) != alvo, m.nome))
