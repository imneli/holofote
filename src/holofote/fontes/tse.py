"""Doações de campanha das eleições municipais: dados abertos do TSE.

O TSE publica, por eleição, a prestação de contas de todos os candidatos (cada doação
recebida, com o CPF de quem doou) e a lista de candidatos (quem foi eleito). São arquivos zip
enormes, com um CSV por estado; o de receitas de 2024 tem 1,3 GB. Em vez de baixar tudo, o
Holofote lê só o CSV do estado pedido, por partes (HTTP Range), e guarda no cache em disco um
índice pequeno: por município, as doações de pessoas físicas a candidatos ELEITOS.

O CPF completo de quem doou não é guardado. O índice fica só com o que a Receita também
mostra no quadro de sócios (o nome e os seis dígitos do meio do CPF, ***123456**). É com
isso que dá para saber se um sócio de fornecedor doou para quem está no poder na cidade.

Empresas não podem doar para campanha desde 2015 (ADI 4650), então só entram pessoas
físicas. Doações que passaram antes pelo partido (doador originário) ainda ficam de fora.
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import io
import json
import time
import zipfile
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

import httpx

from holofote.http import USER_AGENT, ErroFonte, pasta_cache
from holofote.util import normalizar, so_digitos

BASE = "https://cdn.tse.jus.br/estatistica/sead/odsele"
ZIP_RECEITAS = BASE + "/prestacao_contas/prestacao_de_contas_eleitorais_candidatos_{ano}.zip"
ZIP_CANDIDATOS = BASE + "/consulta_cand/consulta_cand_{ano}.zip"
VALIDADE_DIAS = 30.0
"""A prestação de contas quase não muda depois da eleição; o índice vale um mês."""
ORIGEM_PESSOA_FISICA = "Recursos de pessoas físicas"
CARGOS = ("PREFEITO", "VICE-PREFEITO", "VEREADOR")


def eleicao_do_mandato(dia: date) -> int:
    """Ano da eleição municipal de quem estava no cargo nesse dia (mandato de 1º de janeiro
    do ano seguinte à eleição até 31 de dezembro, quatro anos depois)."""
    return 4 * ((dia.year - 1) // 4)


def chave_pessoa(nome: str, documento: str | None) -> tuple[str, str] | None:
    """Nome normalizado + os seis dígitos do meio do CPF, a parte que a Receita mostra no
    quadro de sócios (***123456**). Aceita o CPF inteiro (11 dígitos) ou já mascarado."""
    digitos = so_digitos(documento or "")
    if len(digitos) == 11:
        meio = digitos[3:9]
    elif len(digitos) == 6:
        meio = digitos
    else:
        return None
    nome = normalizar(nome)
    return (nome, meio) if nome else None


@dataclass(frozen=True)
class Doacao:
    """Uma doação de pessoa física à campanha de um candidato eleito."""

    doador: str
    doador_meio_cpf: str
    candidato: str
    cargo: str
    partido: str
    valor: float
    data: date | None
    municipio: str
    uf: str
    eleicao: int

    def para_json(self) -> dict:
        d = asdict(self)
        d["data"] = self.data.isoformat() if self.data else None
        return d

    @classmethod
    def de_json(cls, d: dict) -> Doacao:
        return cls(**{**d, "data": date.fromisoformat(d["data"]) if d.get("data") else None})


def _numero(texto: str) -> float:
    try:
        return float((texto or "0").replace(".", "").replace(",", "."))
    except ValueError:
        return 0.0


def _data(texto: str) -> date | None:
    try:
        return datetime.strptime((texto or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def ler_eleitos(linhas: io.TextIOBase) -> dict[str, tuple[str, str, str, str]]:
    """SQ_CANDIDATO -> (nome, cargo, partido, município normalizado) de quem foi eleito.

    O TSE não publica mais o CPF dos candidatos (vem -4); o sequencial liga as duas tabelas."""
    eleitos = {}
    for row in csv.DictReader(linhas, delimiter=";"):
        cargo = (row.get("DS_CARGO") or "").upper()
        situacao = (row.get("DS_SIT_TOT_TURNO") or "").upper()
        if cargo in CARGOS and situacao.startswith("ELEITO"):
            eleitos[row["SQ_CANDIDATO"]] = (
                (row.get("NM_CANDIDATO") or "").strip(),
                cargo.capitalize(),
                (row.get("SG_PARTIDO") or "").strip(),
                normalizar(row.get("NM_UE") or ""),
            )
    return eleitos


def ler_doacoes(
    linhas: io.TextIOBase, eleitos: dict[str, tuple[str, str, str, str]], uf: str, ano: int
) -> dict[str, list[Doacao]]:
    """Município normalizado -> doações de pessoas físicas a candidatos eleitos."""
    por_municipio: dict[str, list[Doacao]] = defaultdict(list)
    for row in csv.DictReader(linhas, delimiter=";"):
        eleito = eleitos.get(row.get("SQ_CANDIDATO") or "")
        if not eleito or (row.get("DS_ORIGEM_RECEITA") or "") != ORIGEM_PESSOA_FISICA:
            continue
        nome = (row.get("NM_DOADOR_RFB") or row.get("NM_DOADOR") or "").strip()
        chave = chave_pessoa(nome, row.get("NR_CPF_CNPJ_DOADOR"))
        if not chave:
            continue
        candidato, cargo, partido, municipio = eleito
        por_municipio[municipio].append(
            Doacao(
                doador=nome,
                doador_meio_cpf=chave[1],
                candidato=candidato,
                cargo=cargo,
                partido=partido,
                valor=_numero(row.get("VR_RECEITA") or ""),
                data=_data(row.get("DT_RECEITA") or ""),
                municipio=(row.get("NM_UE") or "").strip(),
                uf=uf,
                eleicao=ano,
            )
        )
    return dict(por_municipio)


class _Remoto(io.RawIOBase):
    """Arquivo remoto lido por partes (HTTP Range): o zipfile só pede o índice e o membro."""

    def __init__(self, client: httpx.Client, url: str) -> None:
        self._client, self._url, self._pos = client, url, 0
        resp = client.head(url)
        if resp.is_error:
            raise ErroFonte(f"TSE -> HTTP {resp.status_code} ({url})")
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
            raise ErroFonte(f"TSE não aceitou leitura por partes (HTTP {resp.status_code})")
        dados = resp.content
        buffer[: len(dados)] = dados
        self._pos += len(dados)
        return len(dados)


def _membro(client: httpx.Client, url: str, nome: str) -> io.TextIOWrapper:
    arquivo = io.BufferedReader(_Remoto(client, url), buffer_size=1 << 20)
    try:
        z = zipfile.ZipFile(arquivo)
        return io.TextIOWrapper(z.open(nome), encoding="latin-1", newline="")
    except KeyError as e:
        raise ErroFonte(f"TSE: {nome} não está no arquivo da eleição") from e
    except zipfile.BadZipFile as e:
        raise ErroFonte(f"TSE: arquivo da eleição ilegível ({e})") from e


class DoacoesTSE:
    """Doações de campanha a eleitos, por eleição e estado, com índice em cache no disco."""

    def __init__(
        self,
        *,
        pasta: Path | None = None,
        validade_dias: float = VALIDADE_DIAS,
        client: httpx.Client | None = None,
    ) -> None:
        self._pasta = pasta or (pasta_cache() / "tse")
        self._validade = validade_dias * 24 * 3600
        self._client = client
        self._indices: dict[tuple[int, str], dict[str, list[Doacao]]] = {}
        self._lock = asyncio.Lock()

    def _arquivo(self, ano: int, uf: str) -> Path:
        return self._pasta / f"doacoes-eleitos-{ano}-{uf}.json.gz"

    def _baixar(self, ano: int, uf: str) -> dict[str, list[Doacao]]:
        client = self._client or httpx.Client(
            timeout=120.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        try:
            with _membro(
                client, ZIP_CANDIDATOS.format(ano=ano), f"consulta_cand_{ano}_{uf}.csv"
            ) as f:
                eleitos = ler_eleitos(f)
            with _membro(
                client, ZIP_RECEITAS.format(ano=ano), f"receitas_candidatos_{ano}_{uf}.csv"
            ) as f:
                return ler_doacoes(f, eleitos, uf, ano)
        except httpx.HTTPError as e:
            raise ErroFonte(f"TSE indisponível: {e}") from e
        finally:
            if self._client is None:
                client.close()

    def _carregar(self, ano: int, uf: str) -> dict[str, list[Doacao]]:
        arquivo = self._arquivo(ano, uf)
        if arquivo.exists() and time.time() - arquivo.stat().st_mtime < self._validade:
            try:
                bruto = json.loads(gzip.decompress(arquivo.read_bytes()))
                return {m: [Doacao.de_json(d) for d in ds] for m, ds in bruto.items()}
            except (OSError, ValueError, TypeError):
                pass  # cache estragado: baixa de novo
        indice = self._baixar(ano, uf)
        try:
            self._pasta.mkdir(parents=True, exist_ok=True)
            dados = {m: [d.para_json() for d in ds] for m, ds in indice.items()}
            arquivo.write_bytes(gzip.compress(json.dumps(dados, ensure_ascii=False).encode()))
        except OSError:
            pass  # cache é otimização
        return indice

    async def do_municipio(self, municipio: str, uf: str, ano: int) -> list[Doacao]:
        """Doações de pessoas físicas aos eleitos de `ano` no município. Baixa o estado na
        primeira vez (alguns minutos) e depois lê do cache."""
        uf = uf.upper()
        async with self._lock:
            if (ano, uf) not in self._indices:
                self._indices[(ano, uf)] = await asyncio.to_thread(self._carregar, ano, uf)
        return list(self._indices[(ano, uf)].get(normalizar(municipio), []))
