"""Lista de preços da CMED: leitura do XLSX, escolha da coluna e download (dados fictícios)."""

import io
import zipfile
from xml.sax.saxutils import escape

import httpx
import pytest
import respx

from holofote.fontes.cmed import (
    PAGINA,
    ListaCMED,
    coluna_pf_maior_icms,
    ler_planilha,
    link_da_lista,
)
from holofote.http import ErroFonte

CABECALHO = [
    "SUBSTÂNCIA",
    "CNPJ",
    "LABORATÓRIO",
    "CÓDIGO GGREM",
    "REGISTRO",
    "PRODUTO",
    "APRESENTAÇÃO",
    "PF 0%",
    "PF 18 %",
    "PF 23 %",
    "PF 23 %  ALC",
    "PMVG 18 %",
    "PMVG 23 %",
    "RESTRIÇÃO HOSPITALAR",
    "CAP",
]
LINHAS = [
    [
        "LOSARTANA POTÁSSICA",
        "00.000.000/0001-00",
        "LABORATORIO FICTICIO S.A.",
        "500000000000001",
        "1000000000001",
        "PRESSAOLIVRE",
        "50 MG COM REV CT BL AL PLAS TRANS X 30",
        "10,00",
        "12,00",
        "13,10",
        "11,50",
        "9,63",
        "10,51",
        "Não",
        "Sim",
    ],
    [
        "DIPIRONA MONOIDRATADA",
        "00.000.000/0001-00",
        "LABORATORIO FICTICIO S.A.",
        "500000000000002",
        "1000000000002",
        "DORZERO",
        "500 MG COM CT BL AL PLAS TRANS X 1.000 (EMB HOSP)",
        "90,00",
        "110,00",
        "1.234,56*",
        "100,00",
        "88,22",
        "990,00",
        "Sim",
        "Não",
    ],
    # sem preço: fica de fora
    ["ABACAXINA", "", "LAB", "5", "1", "X", "10 MG COM CT X 10", "", "", "", "", "", "", "", ""],
]


def _celula(ref: str, texto: str, compartilhadas: list[str] | None) -> str:
    if compartilhadas is not None:
        compartilhadas.append(texto)
        return f'<c r="{ref}" t="s"><v>{len(compartilhadas) - 1}</v></c>'
    return f'<c r="{ref}" t="inlineStr"><is><t>{escape(texto)}</t></is></c>'


def planilha(
    linhas: list[list[str]], *, notas: int = 3, compartilhadas: bool = False, capa: bool = False
) -> bytes:
    """Um XLSX mínimo no formato da CMED: notas antes da tabela, depois cabeçalho e linhas."""
    textos: list[str] | None = [] if compartilhadas else None
    todas = [["Publicada em 09/12/2026 17h30min."]] + [["nota"]] * notas + [CABECALHO] + linhas
    xml_linhas = []
    for n, linha in enumerate(todas, start=1):
        celulas = "".join(
            _celula(f"{chr(65 + i)}{n}", t, textos) for i, t in enumerate(linha) if t != ""
        )
        xml_linhas.append(f'<row r="{n}">{celulas}</row>')
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    folha = f'<worksheet xmlns="{ns}"><sheetData>{"".join(xml_linhas)}</sheetData></worksheet>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        nome = "sheet1.xml"
        if capa:
            z.writestr(
                "xl/worksheets/sheet1.xml", f'<worksheet xmlns="{ns}"><sheetData/></worksheet>'
            )
            nome = "sheet2.xml"
        z.writestr(f"xl/worksheets/{nome}", folha)
        if textos is not None:
            sis = "".join(f"<si><t>{escape(t)}</t></si>" for t in textos)
            z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">{sis}</sst>')
    return buf.getvalue()


@pytest.mark.parametrize("compartilhadas", [False, True])
@pytest.mark.parametrize("capa", [False, True])
def test_le_planilha_nos_dois_formatos(compartilhadas, capa):
    tabela = ler_planilha(planilha(LINHAS, compartilhadas=compartilhadas, capa=capa), "x.xlsx")
    assert tabela.publicada_em.isoformat() == "2026-12-09"
    assert tabela.coluna == "PF 23 %"
    assert len(tabela.apresentacoes) == 2
    losartana, dipirona = tabela.apresentacoes
    assert losartana.pf == 13.10  # maior ICMS, não a coluna ALC
    assert losartana.pmvg == 10.51 and losartana.cap
    assert losartana.apresentacao == "50 MG COM REV CT BL AL PLAS TRANS X 30"
    assert dipirona.pf == 1234.56  # milhar e asterisco de ICMS 0%
    assert dipirona.restricao_hospitalar and not dipirona.cap
    assert tabela.referencia == "lista CMED de 12/2026, coluna PF 23 %"


def test_coluna_da_maior_aliquota_ignora_alc():
    pf, pmvg = coluna_pf_maior_icms(["PF 12 %", "PF 22,5 %", "PF 22,5 %  ALC", "PMVG 22,5 %"])
    assert (pf, pmvg) == ("PF 22,5 %", "PMVG 22,5 %")


def test_planilha_sem_tabela_e_erro():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet/>")
    with pytest.raises(ErroFonte):
        ler_planilha(buf.getvalue())


def test_link_da_lista_na_pagina():
    html = (
        '<a href="/anvisa/x/lista_pmc_20261209_1.xlsx/@@download/file">PMC</a>'
        '<a href="/anvisa/x/lista_pmvg_20261209_1.xlsx/@@download/file">PMVG - xls</a>'
    )
    assert link_da_lista(html) == (
        "https://www.gov.br/anvisa/x/lista_pmvg_20261209_1.xlsx/@@download/file"
    )
    assert link_da_lista("<html></html>") is None


@respx.mock
async def test_baixa_uma_vez_e_usa_o_cache(tmp_path):
    url = "https://www.gov.br/anvisa/x/lista_pmvg_20261209_1.xlsx/@@download/file"
    respx.get(PAGINA).respond(200, text=f'<a href="{url}">PMVG</a>')
    rota = respx.get(url).respond(200, content=planilha(LINHAS))
    tabela = await ListaCMED(pasta=tmp_path).carregar()
    assert len(tabela.apresentacoes) == 2 and tabela.arquivo == "lista_pmvg_20261209_1.xlsx"
    de_novo = await ListaCMED(pasta=tmp_path).carregar()  # outro processo: lê do disco
    assert de_novo == tabela
    assert rota.call_count == 1


@respx.mock
async def test_pagina_sem_link_e_erro_de_fonte(tmp_path):
    respx.get(PAGINA).respond(200, text="<html>fora do ar</html>")
    with pytest.raises(ErroFonte):
        await ListaCMED(pasta=tmp_path).carregar()


@respx.mock
async def test_planilha_que_nao_e_xlsx_e_erro_de_fonte(tmp_path):
    url = "https://www.gov.br/anvisa/x/lista_pmvg_1.xlsx/@@download/file"
    respx.get(PAGINA).respond(200, text=f'<a href="{url}">PMVG</a>')
    respx.get(url).respond(200, text="<html>manutenção</html>")
    with pytest.raises(ErroFonte):
        await ListaCMED(pasta=tmp_path, client=httpx.AsyncClient()).carregar()
