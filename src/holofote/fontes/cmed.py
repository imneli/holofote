"""Lista de preços de medicamentos da CMED (Anvisa): o teto do que o governo pode pagar.

A CMED (Câmara de Regulação do Mercado de Medicamentos) publica, todo mês, a lista
"Preços Fábrica e Máximos de Venda ao Governo" em
https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos (link "PMVG - xls").
É uma planilha XLSX de ~14 MB (~27 mil apresentações, 73 colunas) com, por apresentação:
substância, laboratório, código GGREM, registro, EAN, produto, apresentação (concentração,
forma e embalagem, ex.: "50 MG COM REV CT BL AL AL X 30"), PF (Preço Fábrica) e PMVG por
alíquota de ICMS, e as marcas CAP, restrição hospitalar, ICMS 0% etc. Preço é POR EMBALAGEM.

Que preço usamos como teto, e por quê (detalhes em docs/regras-do-radar.md):

- **PF, não PMVG.** O teto legal é o PMVG para produtos sujeitos ao CAP e o PF para os
  demais. Mas a lista de produtos com CAP muda (em 2026, ~3.400 apresentações entraram), e a
  marca CAP da lista atual não diz se o produto já tinha CAP na data da compra. O PF vale como
  teto para todos, sempre; pagar acima dele é irregular com ou sem CAP. Perdemos os casos
  entre o PMVG e o PF, mas não acusamos ninguém por uma regra que talvez não valesse.
- **A maior alíquota de ICMS** (hoje "PF 23 %", sem as colunas de área de livre comércio):
  a alíquota certa depende do estado e do produto; a maior dá o teto mais folgado.

A planilha é lida só com a biblioteca padrão (zipfile + XML), sem dependência nova. O
resultado já convertido fica no cache em disco (JSON de ~5 MB) por uma semana.
"""

from __future__ import annotations

import io
import json
import re
import time
import unicodedata
import zipfile
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree

import httpx
from pydantic import BaseModel, Field

from holofote.http import USER_AGENT, ErroFonte, pasta_cache

PAGINA = "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos"
_LINK_PMVG = re.compile(r'href="([^"]*lista_pmvg[^"]*\.xlsx[^"]*)"', re.IGNORECASE)
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_PUBLICADA = re.compile(r"Publicada em (\d{2}/\d{2}/\d{4})", re.IGNORECASE)
_COLUNA_PF = re.compile(r"^PF\s+(\d+(?:,\d+)?)\s*%$")


class ApresentacaoCMED(BaseModel):
    """Uma linha da lista CMED: uma apresentação de um medicamento, com preço por embalagem."""

    substancia: str
    laboratorio: str = ""
    ggrem: str = Field(default="", description="Código GGREM da apresentação")
    registro: str = ""
    produto: str = ""
    apresentacao: str = Field(description='Ex.: "50 MG COM REV CT BL AL AL X 30"')
    pf: float = Field(description="Preço Fábrica da embalagem na coluna de ICMS escolhida")
    pmvg: float | None = Field(default=None, description="PMVG da embalagem, mesma alíquota")
    cap: bool = False
    restricao_hospitalar: bool = False


class TabelaCMED(BaseModel):
    """A lista inteira, com o que é preciso para citar a fonte num alerta."""

    publicada_em: date | None = None
    arquivo: str = ""
    coluna: str = Field(default="", description='Coluna de ICMS usada, ex.: "PF 23 %"')
    apresentacoes: list[ApresentacaoCMED] = Field(default_factory=list)

    @property
    def referencia(self) -> str:
        quando = f"{self.publicada_em:%m/%Y}" if self.publicada_em else "data não informada"
        return f"lista CMED de {quando}, coluna {self.coluna}"


def _preco(texto: str) -> float | None:
    """'1.234,56' ou '54,23*' (o asterisco marca ICMS 0%) -> float. Vazio/traço -> None."""
    limpo = texto.replace("*", "").strip()
    if not limpo or not any(c.isdigit() for c in limpo):
        return None
    try:
        return float(limpo.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _sem_acento(texto: str) -> str:
    sem = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem if not unicodedata.combining(c)).upper()


def _coluna(ref: str) -> int:
    """'AB12' -> 27 (índice da coluna, a partir de 0)."""
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + ord(ch.upper()) - 64
    return n - 1


def _linhas_xlsx(dados: bytes):
    """Gera as linhas de cada planilha do XLSX como listas de texto (lê em fluxo: a
    planilha tem ~70 MB de XML)."""
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nomes = z.namelist()
        compartilhadas: list[str] = []
        if "xl/sharedStrings.xml" in nomes:
            for _, el in ElementTree.iterparse(z.open("xl/sharedStrings.xml")):
                if el.tag == _NS + "si":
                    compartilhadas.append("".join(t.text or "" for t in el.iter(_NS + "t")))
                    el.clear()
        planilhas = sorted(n for n in nomes if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        for planilha in planilhas:
            for _, el in ElementTree.iterparse(z.open(planilha)):
                if el.tag != _NS + "row":
                    continue
                celulas: dict[int, str] = {}
                for c in el.iter(_NS + "c"):
                    v = c.find(_NS + "v")
                    if v is None:
                        inline = c.find(_NS + "is")
                        texto = (
                            "".join(t.text or "" for t in inline.iter(_NS + "t"))
                            if inline is not None
                            else ""
                        )
                    elif c.get("t") == "s":
                        texto = compartilhadas[int(v.text or 0)]
                    else:
                        texto = v.text or ""
                    celulas[_coluna(c.get("r") or "A")] = texto
                el.clear()
                if celulas:
                    yield [celulas.get(i, "") for i in range(max(celulas) + 1)]


def coluna_pf_maior_icms(cabecalho: list[str]) -> tuple[str, str]:
    """Nomes das colunas PF e PMVG da maior alíquota de ICMS (fora as de área de livre
    comércio, "ALC", que são menores)."""
    aliquotas = []
    for nome in cabecalho:
        if m := _COLUNA_PF.match(" ".join(nome.split())):
            aliquotas.append((float(m.group(1).replace(",", ".")), nome))
    if not aliquotas:
        raise ErroFonte("CMED: a planilha não tem as colunas de Preço Fábrica esperadas")
    _, pf = max(aliquotas)
    pmvg = next(
        (n for n in cabecalho if " ".join(n.split()) == " ".join(pf.split()).replace("PF", "PMVG")),
        "",
    )
    return pf, pmvg


def ler_planilha(dados: bytes, arquivo: str = "") -> TabelaCMED:
    """Converte o XLSX da CMED (lista PMVG) numa TabelaCMED.

    Acha a linha de cabeçalho pelo nome ("SUBSTÂNCIA"): a posição muda entre edições (uma
    planilha de capa separada em algumas, 50 linhas de notas antes da tabela em outras).
    """
    publicada: date | None = None
    cabecalho: list[str] | None = None
    tabela = TabelaCMED(arquivo=arquivo)
    for linha in _linhas_xlsx(dados):
        if cabecalho is None:
            primeira = linha[0].strip() if linha else ""
            if publicada is None and (m := _PUBLICADA.search(primeira)):
                publicada = datetime.strptime(m.group(1), "%d/%m/%Y").date()
            if _sem_acento(primeira) == "SUBSTANCIA":
                cabecalho = [c.strip() for c in linha]
                indice = {_sem_acento(" ".join(n.split())): i for i, n in enumerate(cabecalho)}
                col_pf, col_pmvg = coluna_pf_maior_icms(cabecalho)
                tabela.coluna = " ".join(col_pf.split())
                i_pf = cabecalho.index(col_pf)
                i_pmvg = cabecalho.index(col_pmvg) if col_pmvg else None
            continue

        def campo(nome: str, linha: list[str] = linha, indice: dict = indice) -> str:
            i = indice.get(nome)
            return linha[i].strip() if i is not None and i < len(linha) else ""

        pf = _preco(linha[i_pf]) if i_pf < len(linha) else None
        apresentacao = " ".join(campo("APRESENTACAO").split())
        if not pf or not apresentacao:
            continue
        pmvg = _preco(linha[i_pmvg]) if i_pmvg is not None and i_pmvg < len(linha) else None
        tabela.apresentacoes.append(
            ApresentacaoCMED(
                substancia=" ".join(campo("SUBSTANCIA").split()),
                laboratorio=campo("LABORATORIO"),
                ggrem=campo("CODIGO GGREM"),
                registro=campo("REGISTRO"),
                produto=campo("PRODUTO"),
                apresentacao=apresentacao,
                pf=pf,
                pmvg=pmvg,
                cap=campo("CAP").lower() == "sim",
                restricao_hospitalar=campo("RESTRICAO HOSPITALAR").lower() == "sim",
            )
        )
    if cabecalho is None:
        raise ErroFonte("CMED: não achei a tabela de preços na planilha")
    tabela.publicada_em = publicada
    return tabela


def link_da_lista(html: str) -> str | None:
    """Endereço da planilha PMVG mais recente, a partir da página de preços da CMED."""
    if not (m := _LINK_PMVG.search(html)):
        return None
    return str(httpx.URL(PAGINA).join(m.group(1)))


class ListaCMED:
    """Baixa a lista PMVG mais recente uma vez e guarda já convertida no cache em disco."""

    def __init__(
        self,
        *,
        pasta: Path | None = None,
        validade_dias: float = 7.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._pasta = pasta or (pasta_cache() / "cmed")
        self._validade = validade_dias * 86400
        self._client = client
        self._tabela: TabelaCMED | None = None

    def _do_cache(self) -> TabelaCMED | None:
        arquivo = self._pasta / "lista.json"
        if not arquivo.exists() or time.time() - arquivo.stat().st_mtime > self._validade:
            return None
        try:
            return TabelaCMED.model_validate_json(arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _gravar(self, tabela: TabelaCMED) -> None:
        try:
            self._pasta.mkdir(parents=True, exist_ok=True)
            (self._pasta / "lista.json").write_text(
                json.dumps(tabela.model_dump(mode="json"), ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            pass  # cache é otimização

    async def carregar(self) -> TabelaCMED:
        if self._tabela is not None:
            return self._tabela
        if (tabela := self._do_cache()) is not None:
            self._tabela = tabela
            return tabela
        client = self._client or httpx.AsyncClient(
            timeout=180.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
        try:
            try:
                pagina = await client.get(PAGINA)
                if pagina.is_error:
                    raise ErroFonte(f"CMED: página de preços -> HTTP {pagina.status_code}")
                if not (url := link_da_lista(pagina.text)):
                    raise ErroFonte("CMED: não achei o link da lista PMVG na página de preços")
                resp = await client.get(url)
            except httpx.TransportError as e:
                raise ErroFonte(f"CMED indisponível: {e}") from e
            if resp.is_error or not resp.content.startswith(b"PK"):
                raise ErroFonte(f"CMED: lista PMVG -> HTTP {resp.status_code}")
        finally:
            if self._client is None:
                await client.aclose()
        nome = url.split("/@@")[0].rsplit("/", 1)[-1]
        tabela = ler_planilha(resp.content, nome)
        self._gravar(tabela)
        self._tabela = tabela
        return tabela
