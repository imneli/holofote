"""Cliente HTTP compartilhado: timeouts, retentativas e cache em memória.

APIs públicas brasileiras costumam ser lentas e instáveis. Concentrar isso aqui
evita que cada conector reinvente retentativa e cache.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import random
import time
from pathlib import Path
from typing import Any

import httpx

from holofote import __version__

USER_AGENT = f"holofote/{__version__} (projeto open source de dados publicos)"
log = logging.getLogger(__name__)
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
        tentativas_429: int = 6,
        cache_ttl: float = 3600.0,
        espera_base: float = 0.5,
        cache_disco: Path | None = None,
        client: httpx.AsyncClient | None = None,
        repetir_tambem: frozenset[int] = frozenset(),
        usar_vencido_se_falhar: bool = False,
    ) -> None:
        # Códigos que, NESTA fonte, costumam ser passageiros (ex.: o IBGE às vezes responde
        # 403 para os IPs compartilhados do GitHub Actions e libera logo depois).
        self._retentaveis = _RETENTAVEIS | repetir_tambem
        self._client = client or httpx.AsyncClient(
            base_url=base_url,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            follow_redirects=True,
        )
        self._tentativas = tentativas
        # "Muitas requisições" (429) não é falha da fonte: é pedido para ir mais devagar.
        # Tem orçamento próprio e pausa TODAS as requisições deste cliente, não só a que levou
        # o 429 (em runners do GitHub, que dividem IP, o PNCP limita bem mais cedo).
        self._tentativas_429 = tentativas_429
        self._pausa_ate = 0.0
        self._cache_ttl = cache_ttl
        self._cache: dict[str, tuple[float, Any]] = {}
        # Pedido igual a um que ainda está em andamento espera a mesma resposta em vez de ir
        # à rede de novo (ex.: o mesmo fornecedor em dois órgãos analisados ao mesmo tempo).
        self._em_andamento: dict[str, asyncio.Future[Any]] = {}
        self._espera_base = espera_base
        self._cache_disco = cache_disco
        # Dados que quase não mudam (lista de municípios): se a fonte cair, a cópia vencida do
        # disco vale mais que derrubar a análise inteira.
        self._usar_vencido = usar_vencido_se_falhar

    async def get_json(self, caminho: str, params: dict[str, Any] | None = None) -> Any:
        """GET que devolve JSON. Retorna None para 204/404 (sem dados)."""
        params = {k: v for k, v in (params or {}).items() if v is not None}
        chave = f"{caminho}?{sorted(params.items())}"
        if (hit := self._cache.get(chave)) and time.monotonic() - hit[0] < self._cache_ttl:
            return hit[1]
        if (dados := self._ler_disco(chave)) is not None:
            self._cache[chave] = (time.monotonic(), dados)
            return dados
        if (pendente := self._em_andamento.get(chave)) is None:
            pendente = asyncio.ensure_future(self._buscar(chave, caminho, params))
            self._em_andamento[chave] = pendente
            pendente.add_done_callback(lambda _f: self._em_andamento.pop(chave, None))
        return await asyncio.shield(pendente)

    async def _buscar(self, chave: str, caminho: str, params: dict[str, Any]) -> Any:
        ultimo_erro: Exception | None = None
        tentativa = limitadas = 0
        acabou_de_esperar = False
        falha_de_rede = False
        while True:
            if not acabou_de_esperar and (resta := self._pausa_ate - time.monotonic()) > 0:
                await asyncio.sleep(resta)
            acabou_de_esperar = False
            try:
                resp = await self._client.get(caminho, params=params)
            except httpx.TransportError as e:
                # timeouts do httpx vêm com mensagem vazia: guarda o tipo e o endereço, senão
                # o log diz só "Fonte indisponível após 3 tentativas: " e não dá para saber qual
                url = self._client.base_url.join(caminho)
                ultimo_erro = ErroFonte(f"{url} -> {type(e).__name__}{f': {e}' if str(e) else ''}")
                falha_de_rede = True
            else:
                falha_de_rede = False
                if resp.status_code in (204, 404):
                    dados = None
                    self._cache[chave] = (time.monotonic(), dados)
                    return dados
                if resp.status_code not in self._retentaveis:
                    if resp.is_error:
                        erro = ErroFonte(f"{resp.request.url} -> HTTP {resp.status_code}")
                        return self._vencido_ou_erro(chave, caminho, erro)
                    if not resp.content.strip():
                        # 200 sem corpo: o PNCP às vezes responde assim no lugar do 204
                        dados = None
                        self._cache[chave] = (time.monotonic(), dados)
                        return dados
                    try:
                        dados = resp.json()
                    except ValueError:
                        # Corpo cortado ou página de erro do gateway com status 200: é falha
                        # passageira da fonte, não "sem dados". Tenta de novo como num 503 (a
                        # vitrine perdeu SP e Curitiba por isso em 28/12/2026).
                        ultimo_erro = ErroFonte(
                            f"{resp.request.url} -> HTTP {resp.status_code} com JSON inválido"
                        )
                    else:
                        self._cache[chave] = (time.monotonic(), dados)
                        self._gravar_disco(chave, dados)
                        return dados
                else:
                    ultimo_erro = ErroFonte(f"{resp.request.url} -> HTTP {resp.status_code}")
                if resp.status_code == 429 and limitadas < self._tentativas_429:
                    espera = _retry_after(resp)
                    if espera is None:
                        espera = min(self._espera_base * 4 * 2**limitadas, 60.0)
                    # Jitter mesmo com Retry-After: vários vigias barrados juntos (mesma
                    # segunda-feira, mesmo IP de runner) não voltam todos no mesmo segundo.
                    espera *= 1 + random.random() / 4
                    limitadas += 1
                    self._pausa_ate = max(self._pausa_ate, time.monotonic() + espera)
                    await asyncio.sleep(espera)
                    acabou_de_esperar = True
                    continue
            tentativa += 1
            if tentativa >= self._tentativas:
                break
            espera = self._espera_base * 2 ** (tentativa - 1)
            if falha_de_rede:
                # Timeout ou conexão recusada: a fonte está sobrecarregada, e voltar em meio
                # segundo só piora. Espera mais, com jitter para vários vigias não voltarem
                # juntos (a vitrine perdeu 3 capitais num dia de PNCP lento, 25/12/2026).
                espera = min(espera * 10, 60.0) * (1 + random.random() / 4)
            await asyncio.sleep(espera)
        erro = ErroFonte(f"Fonte indisponível após {self._tentativas} tentativas: {ultimo_erro}")
        return self._vencido_ou_erro(chave, caminho, erro)

    def _vencido_ou_erro(self, chave: str, caminho: str, erro: ErroFonte) -> Any:
        """Com usar_vencido_se_falhar, devolve a cópia em disco mesmo vencida; senão, levanta."""
        if self._usar_vencido and (dados := self._ler_disco(chave, vencido=True)) is not None:
            log.warning("%s indisponível (%s); usando a cópia guardada em cache", caminho, erro)
            self._cache[chave] = (time.monotonic(), dados)
            return dados
        raise erro

    def _arquivo(self, chave: str) -> Path | None:
        if not self._cache_disco:
            return None
        return self._cache_disco / f"{hashlib.sha256(chave.encode()).hexdigest()[:32]}.json"

    def _ler_disco(self, chave: str, *, vencido: bool = False) -> Any:
        arq = self._arquivo(chave)
        if not arq or not arq.exists():
            return None
        if not vencido and time.time() - arq.stat().st_mtime > self._cache_ttl:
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
