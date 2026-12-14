"""Cliente HTTP compartilhado: timeouts, retentativas e cache em memória.

APIs públicas brasileiras costumam ser lentas e instáveis. Concentrar isso aqui
evita que cada conector reinvente retentativa e cache.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pathlib import Path
from typing import Any

import httpx

USER_AGENT = "holofote/0.1 (projeto open source de dados publicos)"
_RETENTAVEIS = {429, 500, 502, 503, 504}


def pasta_cache() -> Path:
    """Pasta do cache em disco (HOLOFOTE_CACHE para trocar). Rodar de novo reaproveita
    o que já foi baixado e só busca o que faltou."""
    import os

    padrao = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "holofote"
    return Path(os.environ.get("HOLOFOTE_CACHE", padrao))


def _retry_after(resp: httpx.Response, maximo: float = 30.0) -> float | None:
    """Respeita o cabeçalho Retry-After (em segundos) quando a API pede para esperar."""
    try:
        return min(float(resp.headers["retry-after"]), maximo)
    except (KeyError, ValueError):
        return None


class ErroFonte(RuntimeError):
    """Uma fonte de dados respondeu com erro ou ficou indisponível."""


class ClienteHTTP:
    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 30.0,
        tentativas: int = 3,
        cache_ttl: float = 3600.0,
        espera_base: float = 0.5,
        cache_disco: Path | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._client = client or httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            follow_redirects=True,
        )
        self._tentativas = tentativas
        self._cache_ttl = cache_ttl
        self._cache: dict[str, tuple[float, Any]] = {}
        self._espera_base = espera_base
        self._cache_disco = cache_disco

    async def get_json(self, caminho: str, params: dict[str, Any] | None = None) -> Any:
        """GET que devolve JSON. Retorna None para 204/404 (sem dados)."""
        params = {k: v for k, v in (params or {}).items() if v is not None}
        chave = f"{caminho}?{sorted(params.items())}"
        if (hit := self._cache.get(chave)) and time.monotonic() - hit[0] < self._cache_ttl:
            return hit[1]
        if (dados := self._ler_disco(chave)) is not None:
            self._cache[chave] = (time.monotonic(), dados)
            return dados

        ultimo_erro: Exception | None = None
        for tentativa in range(self._tentativas):
            try:
                resp = await self._client.get(caminho, params=params)
            except httpx.TransportError as e:
                ultimo_erro = e
            else:
                if resp.status_code in (204, 404):
                    dados = None
                    self._cache[chave] = (time.monotonic(), dados)
                    return dados
                if resp.status_code not in _RETENTAVEIS:
                    if resp.is_error:
                        raise ErroFonte(f"{resp.request.url} -> HTTP {resp.status_code}")
                    dados = resp.json()
                    self._cache[chave] = (time.monotonic(), dados)
                    self._gravar_disco(chave, dados)
                    return dados
                ultimo_erro = ErroFonte(f"{resp.request.url} -> HTTP {resp.status_code}")
                espera = _retry_after(resp)
                if espera is not None and tentativa < self._tentativas - 1:
                    await asyncio.sleep(espera)
                    continue
            if tentativa < self._tentativas - 1:
                await asyncio.sleep(self._espera_base * 2**tentativa)
        raise ErroFonte(f"Fonte indisponível após {self._tentativas} tentativas: {ultimo_erro}")

    def _arquivo(self, chave: str) -> Path | None:
        if not self._cache_disco:
            return None
        return self._cache_disco / f"{hashlib.sha256(chave.encode()).hexdigest()[:32]}.json"

    def _ler_disco(self, chave: str) -> Any:
        arq = self._arquivo(chave)
        if not arq or not arq.exists() or time.time() - arq.stat().st_mtime > self._cache_ttl:
            return None
        try:
            return json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _gravar_disco(self, chave: str, dados: Any) -> None:
        arq = self._arquivo(chave)
        if not arq or dados is None:
            return
        try:
            arq.parent.mkdir(parents=True, exist_ok=True)
            arq.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass  # cache é otimização: falhar ao gravar não pode quebrar a consulta

    async def fechar(self) -> None:
        await self._client.aclose()
