"""Preços de combustíveis nos postos: o Levantamento de Preços de Combustíveis (LPC) da ANP.

A ANP pesquisa toda semana o preço de bomba em cerca de 400 a 460 municípios (capitais e
cidades médias; a maioria das cidades pequenas fica de fora) e publica, na página da série
histórica, resumos **mensais** por município e por estado em XLSX, sem chave:

- `shlp/mensal/mensal-municipios-<período>.xlsx`: um arquivo por faixa de anos
  (ex.: `mensal-municipios-jan2022-2025.xlsx`, `mensal-municipios-desde-jan2026.xlsx`);
- `shlp/mensal/mensal-estados-desde-jan2013.xlsx`: todos os estados, desde 2013.

Os nomes mudam quando a ANP fecha uma faixa de anos, por isso os links são lidos da própria
página, não montados. Cada linha traz mês, produto, estado, município, número de postos
pesquisados e os preços de revenda médio, mínimo e máximo. O mês sai no começo do mês
seguinte. Detalhes e números em docs/investigacao-precos.md.

Os arquivos ficam no cache em disco: os de faixa fechada valem por 90 dias; o do ano
corrente, por 7. O XLSX é lido só com a biblioteca padrão (é um zip de XML).
"""

from __future__ import annotations

import io
import json
import re
import time
import zipfile
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path
from xml.etree.ElementTree import iterparse

import httpx
from pydantic import BaseModel, Field

from holofote.http import USER_AGENT, ErroFonte, pasta_cache
from holofote.util import normalizar

PAGINA = (
    "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/"
    "precos-revenda-e-de-distribuicao-combustiveis/serie-historica-do-levantamento-de-precos"
)
PRODUTOS = (
    "GASOLINA COMUM",
    "GASOLINA ADITIVADA",
    "ETANOL HIDRATADO",
    "OLEO DIESEL",  # pela ANP, hoje é o diesel B S500 comum
    "OLEO DIESEL S10",
)
"""Produtos vendidos por litro que interessam ao radar (GLP e GNV ficam de fora)."""

UFS = {
    "ACRE": "AC", "ALAGOAS": "AL", "AMAPA": "AP", "AMAZONAS": "AM", "BAHIA": "BA",
    "CEARA": "CE", "DISTRITO FEDERAL": "DF", "ESPIRITO SANTO": "ES", "GOIAS": "GO",
    "MARANHAO": "MA", "MATO GROSSO": "MT", "MATO GROSSO DO SUL": "MS", "MINAS GERAIS": "MG",
    "PARA": "PA", "PARAIBA": "PB", "PARANA": "PR", "PERNAMBUCO": "PE", "PIAUI": "PI",
    "RIO DE JANEIRO": "RJ", "RIO GRANDE DO NORTE": "RN", "RIO GRANDE DO SUL": "RS",
    "RONDONIA": "RO", "RORAIMA": "RR", "SANTA CATARINA": "SC", "SAO PAULO": "SP",
    "SERGIPE": "SE", "TOCANTINS": "TO",
}  # fmt: skip

VALIDADE_FECHADO = 90 * 24 * 3600
VALIDADE_ABERTO = 7 * 24 * 3600
_EPOCA_EXCEL = date(1899, 12, 30)
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


class PrecoANP(BaseModel):
    """Preço de revenda de um combustível num lugar e mês, segundo o LPC da ANP."""

    produto: str = Field(description="Nome da ANP, ex.: GASOLINA COMUM, OLEO DIESEL S10")
    mes: date = Field(description="Primeiro dia do mês pesquisado")
    uf: str
    municipio: str | None = Field(default=None, description="None = média do estado")
    postos: int = 0
    medio: float
    minimo: float
    maximo: float


# ------------------------------------------------------------------ leitura do XLSX


def _coluna(ref: str) -> int:
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + ord(ch.upper()) - 64
    return n - 1


def linhas_xlsx(dados: bytes) -> Iterator[list[str | None]]:
    """Linhas da primeira planilha de um XLSX, como texto. Só biblioteca padrão."""
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        textos: list[str] = []
        if "xl/sharedStrings.xml" in z.namelist():
            for _, el in iterparse(z.open("xl/sharedStrings.xml")):
                if el.tag == f"{_NS}si":
                    textos.append("".join(t.text or "" for t in el.iter(f"{_NS}t")))
                    el.clear()
        alvo = _primeira_planilha(z)
        for _, el in iterparse(z.open(alvo)):
            if el.tag != f"{_NS}row":
                continue
            valores: dict[int, str | None] = {}
            for c in el.iter(f"{_NS}c"):
                v = c.find(f"{_NS}v")
                tipo = c.get("t")
                if tipo == "s" and v is not None and v.text is not None:
                    valor: str | None = textos[int(v.text)]
                elif tipo == "inlineStr":
                    valor = "".join(t.text or "" for t in c.iter(f"{_NS}t"))
                else:
                    valor = v.text if v is not None else None
                valores[_coluna(c.get("r") or "A")] = valor
            el.clear()
            if valores:
                yield [valores.get(i) for i in range(max(valores) + 1)]


def _primeira_planilha(z: zipfile.ZipFile) -> str:
    try:
        livro = z.read("xl/workbook.xml").decode()
        rels = z.read("xl/_rels/workbook.xml.rels").decode()
        rid = re.search(r'<sheet\b[^>]*\br:id="([^"]+)"', livro)
        alvo = re.search(rf'<Relationship\b[^>]*Id="{rid.group(1)}"[^>]*Target="([^"]+)"', rels)
        if not alvo:  # atributos em outra ordem
            alvo = re.search(rf'<Relationship\b[^>]*Target="([^"]+)"[^>]*Id="{rid.group(1)}"', rels)
        caminho = alvo.group(1).lstrip("/")
    except (KeyError, AttributeError):
        return "xl/worksheets/sheet1.xml"
    return caminho if caminho.startswith("xl/") else f"xl/{caminho}"


def _numero(texto: str | None) -> float | None:
    try:
        return float((texto or "").replace(",", "."))
    except ValueError:
        return None


def _mes(texto: str | None) -> date | None:
    """O mês vem como número de série do Excel (ex.: 46023 = 01/01/2026)."""
    if (n := _numero(texto)) is None:
        return None
    dia = _EPOCA_EXCEL + timedelta(days=int(n))
    return dia.replace(day=1)


def ler_planilha(dados: bytes) -> list[PrecoANP]:
    """Converte uma planilha mensal da ANP (municípios ou estados) em preços por litro.

    O cabeçalho é achado pelo nome das colunas, não pela posição: as planilhas de
    municípios e de estados têm colunas e linhas de aviso diferentes."""
    colunas: dict[str, int] | None = None
    precos = []
    for linha in linhas_xlsx(dados):
        if colunas is None:
            nomes = [normalizar(c or "").upper() for c in linha]
            if nomes and nomes[0] == "MES" and "PRODUTO" in nomes:
                colunas = {n: i for i, n in enumerate(nomes)}
            continue

        def campo(nome: str, linha=linha, colunas=colunas) -> str | None:
            i = colunas.get(nome)
            return linha[i] if i is not None and i < len(linha) else None

        produto = normalizar(campo("PRODUTO") or "").upper()
        if produto not in PRODUTOS or (campo("UNIDADE DE MEDIDA") or "") != "R$/l":
            continue
        mes = _mes(campo("MES"))
        uf = UFS.get(normalizar(campo("ESTADO") or "").upper())
        medio = _numero(campo("PRECO MEDIO REVENDA"))
        minimo = _numero(campo("PRECO MINIMO REVENDA"))
        maximo = _numero(campo("PRECO MAXIMO REVENDA"))
        if not (mes and uf and medio and minimo and maximo):
            continue
        municipio = campo("MUNICIPIO")
        precos.append(
            PrecoANP(
                produto=produto,
                mes=mes,
                uf=uf,
                municipio=normalizar(municipio).upper() if municipio else None,
                postos=int(_numero(campo("NUMERO DE POSTOS PESQUISADOS")) or 0),
                medio=medio,
                minimo=minimo,
                maximo=maximo,
            )
        )
    return precos


# ------------------------------------------------------------------ links da página


def links_mensais(html: str) -> dict[str, list[str]]:
    """Links das planilhas mensais de municípios e de estados na página da série histórica."""
    achados: dict[str, list[str]] = {"municipios": [], "estados": []}
    for url in dict.fromkeys(re.findall(r'href="([^"]+/shlp/mensal/[^"]+\.xlsx)"', html)):
        nome = url.rsplit("/", 1)[-1].lower()
        if nome.startswith("mensal-municipios"):
            achados["municipios"].append(url)
        elif nome.startswith("mensal-estados"):
            achados["estados"].append(url)
    return achados


def anos_do_arquivo(url: str) -> tuple[int, int | None]:
    """Faixa de anos coberta, pelo nome: 'jan2022-2025' -> (2022, 2025); 'desde-jan2026' ->
    (2026, None), ou seja, até hoje."""
    nome = url.rsplit("/", 1)[-1].lower()
    anos = [int(a) for a in re.findall(r"(?<!\d)(20\d\d)(?!\d)", nome)]
    if not anos:
        return (0, None)
    if "desde" in nome or len(anos) == 1:
        return (min(anos), None)
    return (min(anos), max(anos))


def _cobre(url: str, anos: set[int]) -> bool:
    inicio, fim = anos_do_arquivo(url)
    return any(a >= inicio and (fim is None or a <= fim) for a in anos)


# ------------------------------------------------------------------ conector


class TabelaANP:
    """Preços da ANP indexados para consulta: município, e o estado como reserva."""

    def __init__(self, precos: list[PrecoANP] = (), fontes: list[str] = ()) -> None:
        self._municipal: dict[tuple[str, str, str, date], PrecoANP] = {}
        self._estadual: dict[tuple[str, str, date], PrecoANP] = {}
        self.fontes: list[str] = list(fontes)
        """URLs das planilhas usadas (para citar no alerta)."""
        self.adicionar(precos)

    def adicionar(self, precos: list[PrecoANP]) -> None:
        for p in precos:
            if p.municipio:
                self._municipal[(p.produto, p.uf, p.municipio, p.mes)] = p
            else:
                self._estadual[(p.produto, p.uf, p.mes)] = p

    def __bool__(self) -> bool:
        return bool(self._municipal or self._estadual)

    def preco(self, produto: str, uf: str, municipio: str | None, mes: date) -> PrecoANP | None:
        """Preço do município no mês; se o município não foi pesquisado, o do estado."""
        mes = mes.replace(day=1)
        if municipio:
            achado = self._municipal.get((produto, uf, normalizar(municipio).upper(), mes))
            if achado:
                return achado
        return self._estadual.get((produto, uf, mes))


class PrecosANP:
    """Baixa as planilhas mensais da ANP só para os anos pedidos (uma vez por execução)."""

    def __init__(
        self,
        *,
        pasta: Path | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._pasta = pasta or (pasta_cache() / "anp")
        self._client = client
        self._lidos: set[str] = set()
        self.tabela = TabelaANP()

    def _cache(self, url: str, validade: float) -> list[PrecoANP] | None:
        arquivo = self._pasta / (url.rsplit("/", 1)[-1] + ".json")
        if not arquivo.exists() or time.time() - arquivo.stat().st_mtime > validade:
            return None
        try:
            return [PrecoANP.model_validate(p) for p in json.loads(arquivo.read_text())]
        except (OSError, ValueError):
            return None

    def _gravar(self, url: str, precos: list[PrecoANP]) -> None:
        try:
            self._pasta.mkdir(parents=True, exist_ok=True)
            arquivo = self._pasta / (url.rsplit("/", 1)[-1] + ".json")
            arquivo.write_text(json.dumps([p.model_dump(mode="json") for p in precos]))
        except OSError:
            pass  # cache é otimização

    async def _get(self, client: httpx.AsyncClient, url: str) -> httpx.Response:
        try:
            resp = await client.get(url)
        except httpx.TransportError as e:
            raise ErroFonte(f"ANP indisponível: {e}") from e
        if resp.is_error:
            raise ErroFonte(f"ANP: {url} -> HTTP {resp.status_code}")
        return resp

    async def _planilha(self, client: httpx.AsyncClient, url: str) -> list[PrecoANP]:
        validade = VALIDADE_ABERTO if anos_do_arquivo(url)[1] is None else VALIDADE_FECHADO
        if (precos := self._cache(url, validade)) is not None:
            return precos
        resp = await self._get(client, url)
        if not resp.content.startswith(b"PK"):
            raise ErroFonte(f"ANP: {url} não é uma planilha XLSX")
        try:
            precos = ler_planilha(resp.content)
        except (zipfile.BadZipFile, KeyError, ValueError) as e:
            raise ErroFonte(f"ANP: não deu para ler {url}: {e}") from e
        self._gravar(url, precos)
        return precos

    async def carregar(self, anos: set[int]) -> TabelaANP:
        """Baixa (ou lê do cache) as planilhas que cobrem os anos pedidos."""
        client = self._client or httpx.AsyncClient(
            timeout=120.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        try:
            pagina = await self._get(client, PAGINA)
            links = links_mensais(pagina.text)
            if not links["estados"]:
                raise ErroFonte("ANP: não achei as planilhas mensais na página da série histórica")
            for url in links["municipios"] + links["estados"]:
                if url in self._lidos or not _cobre(url, anos):
                    continue
                self.tabela.adicionar(await self._planilha(client, url))
                self._lidos.add(url)
                self.tabela.fontes.append(url)
        finally:
            if self._client is None:
                await client.aclose()
        return self.tabela
