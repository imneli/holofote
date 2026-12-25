"""Empresas punidas: CEIS e CNEP, da Controladoria-Geral da União (CGU).

- CEIS: Cadastro de Empresas Inidôneas e Suspensas.
- CNEP: Cadastro Nacional de Empresas Punidas (Lei Anticorrupção).

A CGU publica os dois cadastros inteiros, todo dia, como arquivo aberto no Portal da
Transparência: não precisa de chave. O arquivo (~4 MB zipado) é guardado no cache em disco e
reaproveitado por um dia.

Só entram aqui as sanções que impedem contratar com o poder público (impedimento,
suspensão, inidoneidade, interdição). Multa, advertência e publicação da decisão ficam de fora.
"""

from __future__ import annotations

import asyncio
import csv
import io
import time
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx

from holofote.http import USER_AGENT, ErroFonte, pasta_cache
from holofote.modelos import Sancao
from holofote.util import so_digitos

URL = "https://portaldatransparencia.gov.br/download-de-dados/{cadastro}/{dia:%Y%m%d}"
CADASTROS = ("ceis", "cnep")
DIAS_PARA_TRAS = 7
"""Se o arquivo de hoje ainda não saiu, tenta os dias anteriores."""

CATEGORIAS_QUE_IMPEDEM = (
    "impedimento",
    "suspensão",
    "inidoneidade",
    "interdição",
)


def impede_contratar(categoria: str) -> bool:
    c = categoria.lower()
    return any(p in c for p in CATEGORIAS_QUE_IMPEDEM)


def _data(texto: str) -> date | None:
    try:
        return datetime.strptime(texto.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def ler_csv(conteudo: bytes, cadastro: str) -> list[Sancao]:
    """Converte o CSV da CGU (latin-1, separado por ';') em sanções que impedem contratar."""
    texto = conteudo.decode("latin-1")
    sancoes = []
    for linha in csv.DictReader(io.StringIO(texto), delimiter=";"):
        categoria = (linha.get("CATEGORIA DA SANÇÃO") or "").strip()
        documento = so_digitos(linha.get("CPF OU CNPJ DO SANCIONADO") or "")
        if not impede_contratar(categoria) or len(documento) not in (11, 14):
            continue
        sancoes.append(
            Sancao(
                cadastro=cadastro.upper(),
                codigo=(linha.get("CÓDIGO DA SANÇÃO") or "").strip(),
                documento=documento,
                nome=(
                    linha.get("RAZÃO SOCIAL - CADASTRO RECEITA")
                    or linha.get("NOME DO SANCIONADO")
                    or ""
                ).strip(),
                categoria=categoria,
                data_inicio=_data(linha.get("DATA INÍCIO SANÇÃO") or ""),
                data_fim=_data(linha.get("DATA FINAL SANÇÃO") or ""),
                abrangencia=(linha.get("ABRAGÊNCIA DA SANÇÃO") or "").strip(),
                orgao_sancionador=(linha.get("ÓRGÃO SANCIONADOR") or "").strip(),
                uf_sancionador=(linha.get("UF ÓRGÃO SANCIONADOR") or "").strip(),
                esfera_sancionador=(linha.get("ESFERA ÓRGÃO SANCIONADOR") or "").strip().upper(),
                processo=(linha.get("NÚMERO DO PROCESSO") or "").strip(),
            )
        )
    return sancoes


def ler_zip(dados: bytes, cadastro: str) -> list[Sancao]:
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nome = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        return ler_csv(z.read(nome), cadastro)


class CadastroSancoes:
    """Baixa CEIS e CNEP uma vez e responde quais sanções cada CNPJ/CPF tem."""

    def __init__(
        self,
        *,
        pasta: Path | None = None,
        validade_horas: float = 24.0,
        client: httpx.AsyncClient | None = None,
        hoje: date | None = None,
    ) -> None:
        self._pasta = pasta or (pasta_cache() / "sancoes")
        self._validade = validade_horas * 3600
        self._client = client
        self._hoje = hoje
        self._indice: dict[str, list[Sancao]] | None = None
        self.data_lista: date | None = None
        # Vários órgãos de uma análise regional pedem a lista ao mesmo tempo: baixa uma vez.
        self._carregando = asyncio.Lock()

    async def _baixar(self, client: httpx.AsyncClient, cadastro: str) -> tuple[date, bytes]:
        hoje = self._hoje or date.today()
        for atras in range(DIAS_PARA_TRAS + 1):
            dia = hoje - timedelta(days=atras)
            arquivo = self._pasta / f"{dia:%Y%m%d}_{cadastro}.zip"
            if arquivo.exists() and time.time() - arquivo.stat().st_mtime < self._validade:
                return dia, arquivo.read_bytes()
            try:
                resp = await client.get(URL.format(cadastro=cadastro, dia=dia))
            except httpx.TransportError as e:
                raise ErroFonte(f"CGU ({cadastro.upper()}) indisponível: {e}") from e
            # Arquivo do dia ainda não publicado: a CGU responde 403/404. Tenta o dia anterior.
            if resp.status_code in (403, 404):
                continue
            if resp.is_error or not resp.content.startswith(b"PK"):
                raise ErroFonte(f"CGU ({cadastro.upper()}) -> HTTP {resp.status_code}")
            try:
                self._pasta.mkdir(parents=True, exist_ok=True)
                arquivo.write_bytes(resp.content)
            except OSError:
                pass  # cache é otimização
            return dia, resp.content
        raise ErroFonte(f"CGU: nenhum arquivo do {cadastro.upper()} nos últimos dias")

    async def carregar(self) -> dict[str, list[Sancao]]:
        """Índice documento -> sanções. Baixa só na primeira chamada."""
        async with self._carregando:
            return await self._carregar()

    async def _carregar(self) -> dict[str, list[Sancao]]:
        if self._indice is not None:
            return self._indice
        client = self._client or httpx.AsyncClient(
            timeout=120.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        try:
            indice: dict[str, list[Sancao]] = defaultdict(list)
            datas = []
            for cadastro in CADASTROS:
                dia, dados = await self._baixar(client, cadastro)
                datas.append(dia)
                for s in ler_zip(dados, cadastro):
                    indice[s.documento].append(s)
        finally:
            if self._client is None:
                await client.aclose()
        self._indice = dict(indice)
        self.data_lista = min(datas)
        return self._indice

    async def das_empresas(self, documentos: set[str]) -> dict[str, list[Sancao]]:
        """Sanções dos documentos pedidos, inclusive as de outro estabelecimento (mesmo CNPJ
        raiz) da mesma empresa."""
        indice = await self.carregar()
        por_raiz: dict[str, list[Sancao]] = defaultdict(list)
        raizes = {d[:8] for d in documentos if len(d) == 14}
        for doc, lista in indice.items():
            if len(doc) == 14 and doc[:8] in raizes:
                por_raiz[doc[:8]].extend(lista)
        resultado = {}
        for doc in documentos:
            achadas = list(indice.get(doc, []))
            if len(doc) == 14:
                achadas += [s for s in por_raiz.get(doc[:8], []) if s.documento != doc]
            if achadas:
                resultado[doc] = achadas
        return resultado
