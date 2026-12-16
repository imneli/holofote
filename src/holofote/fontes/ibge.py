"""Conector da API de localidades do IBGE.

Documentação: https://servicodados.ibge.gov.br/api/docs/localidades
"""

from __future__ import annotations

from typing import Any

from holofote.http import ClienteHTTP
from holofote.modelos import Municipio, RegiaoGeografica
from holofote.util import normalizar

BASE_URL = "https://servicodados.ibge.gov.br/api/v1/localidades"

# População residente estimada (tabela 6579 do SIDRA), no ano mais recente disponível.
POPULACAO_URL = "https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos/-1/variaveis/9324"

# Regiões geográficas do IBGE (divisão de 2017), da menor para a maior. A imediata é a área
# de influência de uma cidade-polo: onde as pessoas vão trabalhar, estudar, comprar e se tratar.
NIVEIS_REGIAO = {"imediata": "regioes-imediatas", "intermediaria": "regioes-intermediarias"}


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
        self.http = http or ClienteHTTP(
            BASE_URL,
            cache_ttl=7 * 24 * 3600,
            # o IBGE às vezes barra os runners do GitHub com 403 por alguns segundos
            repetir_tambem=frozenset({403}),
            tentativas=5,
            espera_base=2.0,
        )

    async def municipios(self, uf: str | None = None) -> list[Municipio]:
        caminho = f"/estados/{uf.upper()}/municipios" if uf else "/municipios"
        dados = await self.http.get_json(caminho) or []
        return [municipio_de_ibge(m) for m in dados]

    async def buscar_municipio(self, nome: str, uf: str | None = None) -> list[Municipio]:
        """Busca por nome, ignorando acentos e maiúsculas. Matches exatos vêm primeiro."""
        alvo = normalizar(nome)
        encontrados = [m for m in await self.municipios(uf) if alvo in normalizar(m.nome)]
        return sorted(encontrados, key=lambda m: (normalizar(m.nome) != alvo, m.nome))

    async def regiao_do_municipio(
        self, codigo_ibge: str, nivel: str = "imediata"
    ) -> RegiaoGeografica:
        """Região geográfica imediata (ou intermediária) a que o município pertence."""
        if nivel not in NIVEIS_REGIAO:
            raise ValueError(f"Nível de região inválido: {nivel}. Use: {', '.join(NIVEIS_REGIAO)}.")
        bruto = await self.http.get_json(f"/municipios/{codigo_ibge}")
        imediata = (bruto or {}).get("regiao-imediata") if isinstance(bruto, dict) else None
        regiao = imediata if nivel == "imediata" else (imediata or {}).get("regiao-intermediaria")
        if not regiao:
            raise ValueError(f"O IBGE não informou a região do município {codigo_ibge}.")
        return RegiaoGeografica(codigo=str(regiao["id"]), nome=regiao["nome"], nivel=nivel)

    async def municipios_da_regiao(self, regiao: RegiaoGeografica) -> list[Municipio]:
        dados = await self.http.get_json(
            f"/{NIVEIS_REGIAO[regiao.nivel]}/{regiao.codigo}/municipios"
        )
        return [municipio_de_ibge(m) for m in dados or []]

    async def populacao(self, codigos_ibge: list[str]) -> dict[str, int]:
        """População estimada de cada município (código IBGE -> pessoas), numa chamada só."""
        if not codigos_ibge:
            return {}
        dados = await self.http.get_json(
            POPULACAO_URL, {"localidades": f"N6[{','.join(sorted(codigos_ibge))}]"}
        )
        populacao: dict[str, int] = {}
        for variavel in dados or []:
            for resultado in variavel.get("resultados") or []:
                for serie in resultado.get("series") or []:
                    valores = [v for v in (serie.get("serie") or {}).values() if v.isdigit()]
                    if valores:
                        populacao[str(serie["localidade"]["id"])] = int(valores[-1])
        return populacao
