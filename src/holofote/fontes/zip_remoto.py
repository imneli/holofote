"""Ler um arquivo de dentro de um zip remoto sem baixar o zip inteiro.

Órgãos como o TSE e o TCE-SP publicam zips de gigabytes com vários CSVs (um por estado) ou um
CSV só, muito grande. O servidor aceita pedir pedaços do arquivo (HTTP Range), então o zipfile
lê o índice no fim do zip e depois só os bytes do membro pedido, à medida que são consumidos.
"""

from __future__ import annotations

import io
import zipfile

import httpx

from holofote.http import ErroFonte


class ArquivoRemoto(io.RawIOBase):
    """Arquivo remoto lido por partes (HTTP Range): o zipfile só pede o índice e o membro."""

    def __init__(self, client: httpx.Client, url: str, fonte: str = "fonte") -> None:
        self._client, self._url, self._pos, self._fonte = client, url, 0, fonte
        resp = client.head(url)
        if resp.is_error:
            raise ErroFonte(f"{self._fonte} -> HTTP {resp.status_code} ({url})")
        self._tamanho = int(resp.headers.get("content-length") or 0)

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, deslocamento: int, de_onde: int = 0) -> int:
        base = {0: 0, 1: self._pos, 2: self._tamanho}[de_onde]
        self._pos = base + deslocamento
        return self._pos

    def readinto(self, buffer) -> int:  # type: ignore[no-untyped-def]
        if self._pos >= self._tamanho:
            return 0
        fim = min(self._pos + len(buffer), self._tamanho) - 1
        resp = self._client.get(self._url, headers={"Range": f"bytes={self._pos}-{fim}"})
        if resp.status_code != 206:
            raise ErroFonte(
                f"{self._fonte} não aceitou leitura por partes (HTTP {resp.status_code})"
            )
        dados = resp.content
        buffer[: len(dados)] = dados
        self._pos += len(dados)
        return len(dados)


def membro_de_zip(
    client: httpx.Client,
    url: str,
    nome: str | None = None,
    fonte: str = "fonte",
    *,
    bloco: int = 1 << 20,
) -> io.TextIOWrapper:
    """O CSV `nome` (ou o único membro) do zip em `url`, aberto como texto latin-1."""
    arquivo = io.BufferedReader(ArquivoRemoto(client, url, fonte), buffer_size=bloco)
    try:
        z = zipfile.ZipFile(arquivo)
        return io.TextIOWrapper(z.open(nome or z.namelist()[0]), encoding="latin-1", newline="")
    except KeyError as e:
        raise ErroFonte(f"{fonte}: {nome} não está no arquivo") from e
    except zipfile.BadZipFile as e:
        raise ErroFonte(f"{fonte}: arquivo ilegível ({e})") from e
