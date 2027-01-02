"""Despesas das prefeituras paulistas: dados abertos do Tribunal de Contas do Estado de SP.

O TCE-SP publica, por ano, tudo o que os órgãos municipais do estado mandam ao sistema Audesp:
cada empenho, liquidação e pagamento, com o CPF ou CNPJ do credor e a modalidade da contratação.
A capital não entra (quem a fiscaliza é o TCM-SP).

O arquivo é um zip de ~2 GB com um CSV só, de ~15 GB. As linhas vêm agrupadas por município,
então o Holofote lê por partes (HTTP Range) do começo até a cidade acabar e guarda no cache só o
que a regra usa: os empenhos de contratação direta (dispensa e inexigibilidade) com CNPJ.
Dependendo de onde a cidade está no arquivo, a primeira leitura leva de segundos a ~5 minutos.

O TCE publica o ano fechado com alguns meses de atraso: no começo de 2027, o arquivo mais novo é
o de 2025.
"""

from __future__ import annotations

import asyncio
import csv
import gzip
import json
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

import httpx

from holofote.fontes.zip_remoto import membro_de_zip
from holofote.http import USER_AGENT, ErroFonte, pasta_cache
from holofote.util import so_digitos

URL = "https://transparencia.tce.sp.gov.br/sites/default/files/conjunto-dados/despesas-{ano}.zip"
VALIDADE_DIAS = 30.0
MODALIDADES_DIRETAS = {"DISPENSA DE LICITAÇÃO": "dispensa", "INEXIGÍVEL": "inexigibilidade"}
FASES = {"Empenhado": 1, "Reforço": 1, "Anulação": -1}
"""Fases que mexem no valor empenhado. Liquidação e pagamento ficam de fora: a regra olha o que
foi contratado, e o pagamento repete o empenho."""
PRIMEIRO_ANO = 2024
"""Desde 2024 toda contratação direta segue a Lei 14.133 e tem de estar no PNCP."""


@dataclass(frozen=True)
class EmpenhoDireto:
    """Movimento de um empenho de dispensa ou inexigibilidade (anulação com valor negativo)."""

    orgao: str
    credor_documento: str
    credor_nome: str
    valor: float
    data: date | None
    modalidade: str
    elemento: str
    historico: str
    empenho: str
    ano: int

    def para_json(self) -> dict:
        d = asdict(self)
        d["data"] = self.data.isoformat() if self.data else None
        return d

    @classmethod
    def de_json(cls, d: dict) -> EmpenhoDireto:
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


def ler_empenhos(linhas, codigo_ibge: str, ano: int) -> list[EmpenhoDireto]:
    """Empenhos de contratação direta com CNPJ do município, do CSV do TCE-SP. Para de ler
    quando o trecho da cidade acaba (as linhas vêm agrupadas por município)."""
    leitor = csv.DictReader(linhas, delimiter=";")
    achados: list[EmpenhoDireto] = []
    na_cidade = False
    for row in leitor:
        if (row.get("codigo_municipio_ibge") or "").strip() != codigo_ibge:
            if na_cidade:
                break
            continue
        na_cidade = True
        sinal = FASES.get((row.get("tp_despesa") or "").strip())
        modalidade = MODALIDADES_DIRETAS.get((row.get("ds_modalidade_lic") or "").strip())
        if not sinal or not modalidade:
            continue
        if not (row.get("tp_identificador_despesa") or "").startswith("CNPJ"):
            continue
        doc = so_digitos(row.get("nr_identificador_despesa") or "")
        if len(doc) != 14:
            continue
        achados.append(
            EmpenhoDireto(
                orgao=(row.get("ds_orgao") or "").strip(),
                credor_documento=doc,
                credor_nome=(row.get("ds_despesa") or "").strip(),
                valor=sinal * _numero(row.get("vl_despesa") or ""),
                data=_data(row.get("dt_emissao_despesa") or ""),
                modalidade=modalidade,
                elemento=(row.get("ds_elemento") or "").strip(),
                historico=" ".join((row.get("historico_despesa") or "").split())[:400],
                empenho=(row.get("nr_empenho") or "").strip(),
                ano=ano,
            )
        )
    return achados


class DespesasTCESP:
    """Empenhos de contratação direta das prefeituras paulistas, com cache por cidade e ano."""

    def __init__(
        self,
        *,
        pasta: Path | None = None,
        validade_dias: float = VALIDADE_DIAS,
        client: httpx.Client | None = None,
    ) -> None:
        self._pasta = pasta or (pasta_cache() / "tcesp")
        self._validade = validade_dias * 24 * 3600
        self._client = client
        self._lock = asyncio.Lock()

    def _novo_client(self) -> httpx.Client:
        return self._client or httpx.Client(
            timeout=300.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )

    def _publicado(self, ano: int) -> bool:
        client = self._novo_client()
        try:
            return client.head(URL.format(ano=ano)).status_code == 200
        except httpx.HTTPError as e:
            raise ErroFonte(f"TCE-SP indisponível: {e}") from e
        finally:
            if self._client is None:
                client.close()

    def _baixar(self, codigo_ibge: str, ano: int) -> list[EmpenhoDireto]:
        client = self._novo_client()
        try:
            with membro_de_zip(client, URL.format(ano=ano), fonte="TCE-SP", bloco=16 << 20) as f:
                return ler_empenhos(f, codigo_ibge, ano)
        except httpx.HTTPError as e:
            raise ErroFonte(f"TCE-SP indisponível: {e}") from e
        finally:
            if self._client is None:
                client.close()

    def _carregar(self, codigo_ibge: str, ano: int) -> list[EmpenhoDireto]:
        arquivo = self._pasta / f"diretas-{ano}-{codigo_ibge}.json.gz"
        if arquivo.exists() and time.time() - arquivo.stat().st_mtime < self._validade:
            try:
                bruto = json.loads(gzip.decompress(arquivo.read_bytes()))
                return [EmpenhoDireto.de_json(d) for d in bruto]
            except (OSError, ValueError, TypeError):
                pass
        empenhos = self._baixar(codigo_ibge, ano)
        try:
            self._pasta.mkdir(parents=True, exist_ok=True)
            dados = json.dumps([e.para_json() for e in empenhos], ensure_ascii=False)
            arquivo.write_bytes(gzip.compress(dados.encode()))
        except OSError:
            pass
        return empenhos

    async def ano_disponivel(self, pedidos: list[int]) -> int | None:
        """O ano mais recente pedido que o TCE já publicou; sem nenhum, o mais recente
        publicado a partir de 2024 (o TCE publica o ano fechado com atraso)."""
        candidatos = sorted({a for a in pedidos if a >= PRIMEIRO_ANO}, reverse=True)
        anterior = (max(pedidos) - 1) if pedidos else date.today().year - 1
        candidatos += [a for a in range(anterior, PRIMEIRO_ANO - 1, -1) if a not in candidatos]
        for ano in candidatos:
            if await asyncio.to_thread(self._publicado, ano):
                return ano
        return None

    async def empenhos(self, codigo_ibge: str, ano: int) -> list[EmpenhoDireto]:
        async with self._lock:
            return await asyncio.to_thread(self._carregar, str(codigo_ibge), ano)
