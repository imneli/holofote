"""Regra combustivel_acima_da_anp e conector da ANP. Dados 100% fictícios."""

from __future__ import annotations

import io
import zipfile
from datetime import date

import httpx
import pytest
import respx

from holofote.fontes.anp import (
    PAGINA,
    PrecoANP,
    PrecosANP,
    TabelaANP,
    anos_do_arquivo,
    ler_planilha,
    links_mensais,
)
from holofote.fontes.pncp_itens import ItemCompra, ResultadoItem
from holofote.modelos import Severidade
from holofote.radar.combustivel import (
    anos_da_janela,
    combustivel_acima_da_anp,
    compra_de_combustivel,
    compras_de_combustivel,
    em_litros,
    gerenciamento_de_frota,
    identificar,
    itens_de_combustivel,
    referencia,
)

FORNECEDOR = "11222333000181"
COMPRA = "00000000000191-1-000007/2026"

# ------------------------------------------------------------------ identificação


@pytest.mark.parametrize(
    ("descricao", "produtos"),
    [
        ("GASOLINA COMUM", ("GASOLINA COMUM",)),
        ("Gasolina tipo C comum", ("GASOLINA COMUM",)),
        ("GASOLINA ADITIVADA", ("GASOLINA ADITIVADA",)),
        ("Gasolina", ("GASOLINA COMUM", "GASOLINA ADITIVADA")),
        ("ÓLEO DIESEL S10", ("OLEO DIESEL S10",)),
        ("Diesel S-10 comum", ("OLEO DIESEL S10",)),
        ("ÓLEO DIESEL S500", ("OLEO DIESEL",)),
        ("DIESEL COMUM", ("OLEO DIESEL", "OLEO DIESEL S10")),
        ("Lote 1 - OLEO DIESL S10", ("OLEO DIESEL S10",)),
        ("S500Oleo diesel", ("OLEO DIESEL",)),
        ("Lote 2 - GASOLINA ADTIVADA", ("GASOLINA ADITIVADA",)),
        ("Gasolina Comum Automotiva Micro Filtrada", ("GASOLINA COMUM",)),
        ("ETANOL", ("ETANOL HIDRATADO",)),
        ("Álcool etílico hidratado combustível", ("ETANOL HIDRATADO",)),
    ],
)
def test_identifica_combustivel(descricao, produtos):
    assert identificar(descricao).produtos == produtos


@pytest.mark.parametrize(
    "descricao",
    [
        "Álcool etílico 70% 1 litro",
        "ÁLCOOL EM GEL 70 INPM",
        "ARLA 32",
        "Óleo lubrificante para motor diesel 15W40",
        "Lote 1 - Óleo para motor diesel - Litro",
        "Óleo para motor a gasolina/álcool SAE 20W50",
        "Óleo 2 tempos para roçadeira a gasolina",
        "Gasolina de aviação",
        "Gasolina premium",
        "Fornecimento de combustíveis por desconto na tabela ANP",
        "Filtro de óleo diesel",
        "Gás GLP botijão 13 kg",
        "Veículo utilitário tipo van, diesel/gasolina",
        "Locação de ônibus com fornecimento de diesel",
    ],
)
def test_nao_confunde_com_combustivel(descricao):
    assert identificar(descricao) is None


@pytest.mark.parametrize(("unidade", "esperado"), [
    ("LT", True), ("Litro", True), ("L", True), ("LITROS", True),
    ("UN", False), ("Frasco 1000,00 ML", False), ("Galão 5,00 L", False), ("", False),
])  # fmt: skip
def test_so_aceita_litro(unidade, esperado):
    assert em_litros(unidade) is esperado


def test_gerenciamento_de_frota():
    assert gerenciamento_de_frota("Taxa de administração do cartão combustível")
    assert gerenciamento_de_frota("Serviço de gerenciamento do abastecimento da frota")
    assert not gerenciamento_de_frota("Aquisição de gasolina comum e diesel S10")


def test_objeto_de_combustivel(contrato):
    assert compra_de_combustivel(contrato(objeto="Aquisição de combustíveis para a frota"))
    assert compra_de_combustivel(contrato(objeto="Compra de óleo diesel S10"))
    assert not compra_de_combustivel(contrato(objeto="Manutenção do sistema de abastecimento"))
    assert not compra_de_combustivel(contrato(objeto="Álcool 70% para as unidades de saúde"))


# ------------------------------------------------------------------ referência


def preco(produto="GASOLINA COMUM", mes=date(2026, 3, 1), municipio="VILA SERENA", **kw):
    base = dict(
        produto=produto, mes=mes, uf="MG", municipio=municipio, postos=12,
        medio=6.00, minimo=5.80, maximo=6.20,
    )  # fmt: skip
    return PrecoANP(**(base | kw))


def test_referencia_pega_o_maior_maximo_da_janela():
    tabela = TabelaANP(
        [
            preco(mes=date(2026, 1, 1), maximo=6.50),  # 2 meses antes: entra
            preco(mes=date(2026, 3, 1), maximo=6.20),
            preco(mes=date(2026, 4, 1), maximo=6.30),  # 1 mês depois: entra
            preco(mes=date(2026, 5, 1), maximo=9.99),  # fora da janela
        ]
    )
    ref = referencia(tabela, ("GASOLINA COMUM",), "MG", "Vila Serena", date(2026, 3, 15))
    assert ref.municipal and ref.preco.maximo == 6.50


def test_referencia_usa_o_estado_quando_a_cidade_nao_e_pesquisada():
    tabela = TabelaANP([preco(), preco(municipio=None, maximo=6.90, postos=500)])
    ref = referencia(tabela, ("GASOLINA COMUM",), "MG", "Outra Cidade", date(2026, 3, 15))
    assert not ref.municipal and ref.preco.maximo == 6.90
    assert ref.lugar == "estado MG"


def test_produto_incerto_compara_com_o_mais_caro():
    tabela = TabelaANP([preco("OLEO DIESEL", maximo=6.40), preco("OLEO DIESEL S10", maximo=6.70)])
    ref = referencia(
        tabela, ("OLEO DIESEL", "OLEO DIESEL S10"), "MG", "Vila Serena", date(2026, 3, 2)
    )
    assert ref.preco.produto == "OLEO DIESEL S10"


# ------------------------------------------------------------------ regra


def item(descricao="GASOLINA COMUM", unidade="LT", valor=8.00, quantidade=20_000.0, **kw):
    base = dict(
        compra_id=COMPRA, numero=1, descricao=descricao, material=True, unidade=unidade,
        quantidade=quantidade, tem_resultado=True,
        resultados=[ResultadoItem(
            fornecedor_documento=FORNECEDOR, fornecedor_nome="POSTO FICTICIO LTDA",
            quantidade=quantidade, valor_unitario=valor, valor_total=valor * quantidade,
            data=date(2026, 3, 10),
        )],
    )  # fmt: skip
    return ItemCompra(**(base | kw))


@pytest.fixture
def cenario(contrato):
    def montar(*itens, objeto="Aquisição de combustíveis", tabela=None, municipio="Vila Serena"):
        c = contrato(
            objeto=objeto,
            compra_id=COMPRA,
            uf="MG",
            municipio=municipio,
            fornecedor_documento=FORNECEDOR,
            url="https://pncp.gov.br/app/contratos/exemplo",
        )
        return combustivel_acima_da_anp(
            [c], list(itens), tabela or TabelaANP([preco(), preco(municipio=None, maximo=6.80)])
        )

    return montar


def test_alerta_alto_bem_acima_do_maximo_da_cidade(cenario):
    (a,) = cenario(item(valor=8.00))  # 29% acima de R$ 6,20
    assert a.regra == "combustivel_acima_da_anp"
    assert a.severidade == Severidade.ALTA
    assert "29% acima" in a.titulo
    assert "R$ 8,00/L" in a.descricao and "R$ 6,20/L" in a.descricao
    assert "Vila Serena (MG)" in a.descricao and "03/2026" in a.descricao
    ev = a.evidencias["itens"][0]
    assert ev["referencia_anp"]["nivel"] == "municipio"
    assert ev["excesso"] == pytest.approx((8.00 - 6.20) * 20_000)
    assert a.evidencias["links"] == ["https://pncp.gov.br/app/contratos/exemplo"]
    assert a.fornecedores == [FORNECEDOR]


def test_alerta_medio_entre_10_e_25_por_cento(cenario):
    (a,) = cenario(item(valor=7.20))  # 16% acima
    assert a.severidade == Severidade.MEDIA


def test_nao_alerta_perto_do_maximo(cenario):
    assert cenario(item(valor=6.70)) == []  # 8% acima do máximo: dentro da margem


def test_referencia_estadual_cai_um_nivel(cenario):
    (a,) = cenario(item(valor=9.00), municipio="Cidade Sem Pesquisa")  # 32% acima de 6,80
    assert a.severidade == Severidade.MEDIA
    assert "não pesquisa esta cidade" in a.descricao


def test_ignora_erro_de_unidade(cenario):
    assert cenario(item(valor=6_200.0)) == []  # preço do milheiro de litros


def test_ignora_diferenca_pequena_em_reais(cenario):
    assert cenario(item(valor=8.00, quantidade=100.0)) == []  # R$ 180 de diferença


def test_ignora_item_que_nao_e_litro_nem_combustivel(cenario):
    assert cenario(item(unidade="UN")) == []
    assert cenario(item(descricao="Álcool etílico 70%", unidade="L")) == []


def test_ignora_cartao_combustivel(cenario):
    taxa = item(descricao="Taxa de administração", unidade="UN", valor=1.0, numero=2)
    assert cenario(item(valor=9.0), taxa) == []
    assert cenario(item(valor=9.0), objeto="Gerenciamento de frota com cartão") == []


def test_ignora_vencedor_sem_contrato_e_resultado_cancelado(cenario):
    outro = item(valor=9.0)
    outro.resultados[0].fornecedor_documento = "99888777000166"
    assert cenario(outro) == []
    cancelado = item(valor=9.0)
    cancelado.resultados[0].cancelado = True
    assert cenario(cancelado) == []


def test_um_alerta_por_compra_e_fornecedor(cenario):
    alertas = cenario(
        item(valor=8.00),
        item(descricao="ÓLEO DIESEL S10", valor=7.50, numero=2),
        tabela=TabelaANP([preco(), preco("OLEO DIESEL S10")]),
    )
    (a,) = alertas
    assert len(a.evidencias["itens"]) == 2
    assert "Mais 1 item" in a.descricao


def test_sem_preco_da_anp_nao_alerta(cenario):
    assert cenario(item(valor=9.0), tabela=TabelaANP([preco(produto="ETANOL HIDRATADO")])) == []


def test_anos_da_janela(contrato):
    i = item()
    i.resultados[0].data = date(2026, 1, 20)
    assert anos_da_janela([i], []) == {2025, 2026}


# ------------------------------------------------------------------ busca dos itens


class FonteFalsa:
    def __init__(self, itens):
        self._itens = itens
        self.pedidos_resultado = 0

    async def itens(self, compra):
        if compra == "quebrada":
            from holofote.http import ErroFonte

            raise ErroFonte("fora do ar")
        return [i.model_copy(update={"resultados": []}) for i in self._itens[compra]]

    async def com_resultados(self, itens, concorrencia=4):
        self.pedidos_resultado += len(itens)
        return [i.model_copy(update={"resultados": item().resultados}) for i in itens]


async def test_busca_so_resultados_dos_itens_de_combustivel():
    fonte = FonteFalsa(
        {
            COMPRA: [
                item(),
                item(descricao="Pneu aro 15", unidade="UN", numero=2),
                item(descricao="ÓLEO DIESEL S10", numero=3),
            ],
            "cartao": [
                item(compra_id="cartao"),
                item(compra_id="cartao", descricao="Taxa de administração", numero=2),
            ],
        }
    )
    achados, falhas = await itens_de_combustivel(fonte, [COMPRA, "cartao", "quebrada"])
    assert [i.numero for i in achados] == [1, 3]
    assert fonte.pedidos_resultado == 2
    assert falhas == 1


def test_compras_de_combustivel_por_valor(contrato):
    cs = [
        contrato(objeto="Aquisição de gasolina", compra_id="a", valor_global=10.0),
        contrato(objeto="Aquisição de diesel", compra_id="b", valor_global=50.0),
        contrato(objeto="Cartão combustível", compra_id="c", valor_global=99.0),
        contrato(objeto="Papel A4", compra_id="d", valor_global=99.0),
    ]
    assert compras_de_combustivel(cs) == ["b", "a"]


# ------------------------------------------------------------------ conector da ANP


def _xlsx(linhas: list[list]) -> bytes:
    """Monta um XLSX mínimo (strings inline), no formato das planilhas da ANP."""

    def celula(col: int, valor) -> str:
        ref = chr(65 + col)
        if isinstance(valor, (int, float)):
            return f'<c r="{ref}1"><v>{valor}</v></c>'
        return f'<c r="{ref}1" t="inlineStr"><is><t>{valor}</t></is></c>'

    corpo = "".join(
        "<row>" + "".join(celula(i, v) for i, v in enumerate(linha) if v is not None) + "</row>"
        for linha in linhas
    )
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(
            "xl/workbook.xml",
            f'<workbook {ns} {rel}><sheets><sheet name="M" sheetId="1" r:id="rId1"/>'
            "</sheets></workbook>",
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{corpo}</sheetData>"
                   "</worksheet>")  # fmt: skip
    return buf.getvalue()


CABECALHO_MUN = [
    "MÊS", "PRODUTO", "REGIÃO", "ESTADO", "MUNICÍPIO", "NÚMERO DE POSTOS PESQUISADOS",
    "UNIDADE DE MEDIDA", "PREÇO MÉDIO REVENDA", "DESVIO PADRÃO REVENDA",
    "PREÇO MÍNIMO REVENDA", "PREÇO MÁXIMO REVENDA",
]  # fmt: skip
CABECALHO_UF = [c for c in CABECALHO_MUN if c != "MUNICÍPIO"]
JAN_2026 = 46023  # número de série do Excel


def planilha_municipios() -> bytes:
    return _xlsx(
        [
            ["AGÊNCIA NACIONAL DO PETRÓLEO"],
            ["Atualmente, o produto 'óleo diesel' se refere ao óleo diesel B S500 comum."],
            CABECALHO_MUN,
            [JAN_2026, "GASOLINA COMUM", "SUDESTE", "MINAS GERAIS", "VILA SERENA", 12, "R$/l",
             6.1, 0.1, 5.9, 6.3],
            [JAN_2026, "GLP", "SUDESTE", "MINAS GERAIS", "VILA SERENA", 5, "R$/13kg",
             100, 1, 95, 110],
            [JAN_2026, "OLEO DIESEL S10", "SUDESTE", "SÃO PAULO", "SERRA AZUL", 3, "R$/l",
             6.5, "-", 6.4, 6.6],
        ]
    )  # fmt: skip


def planilha_estados() -> bytes:
    return _xlsx(
        [
            CABECALHO_UF,
            [JAN_2026, "GASOLINA COMUM", "SUDESTE", "MINAS GERAIS", 900, "R$/l",
             6.2, 0.2, 5.5, 7.1],
        ]
    )  # fmt: skip


def test_ler_planilha_de_municipios():
    precos = ler_planilha(planilha_municipios())
    assert [(p.produto, p.uf, p.municipio) for p in precos] == [
        ("GASOLINA COMUM", "MG", "VILA SERENA"),
        ("OLEO DIESEL S10", "SP", "SERRA AZUL"),
    ]  # GLP fica de fora
    p = precos[0]
    assert p.mes == date(2026, 1, 1) and p.maximo == 6.3 and p.postos == 12


def test_ler_planilha_de_estados():
    (p,) = ler_planilha(planilha_estados())
    assert p.municipio is None and p.uf == "MG" and p.maximo == 7.1


BASE_SHLP = "https://www.gov.br/anp/x/shlp/mensal/"
HTML = f"""
<a href="{BASE_SHLP}mensal-municipios-2019-a-2021.xlsx">2019 a 2021</a>
<a href="{BASE_SHLP}mensal-municipios-desde-jan2026.xlsx">2026</a>
<a href="{BASE_SHLP}mensal-estados-desde-jan2013.xlsx">estados</a>
<a href="{BASE_SHLP}mensal-brasil-desde-jan2013.xlsx">brasil</a>
<a href="https://www.gov.br/anp/x/shlp/semanal/semanal-municipios-2026.xlsx">semanal</a>
"""


def test_links_e_anos():
    links = links_mensais(HTML)
    assert len(links["municipios"]) == 2 and len(links["estados"]) == 1
    assert anos_do_arquivo("mensal-municipios-2019-a-2021.xlsx") == (2019, 2021)
    assert anos_do_arquivo("mensal-municipios-jan2022-2025.xlsx") == (2022, 2025)
    assert anos_do_arquivo("mensal-municipios-desde-jan2026.xlsx") == (2026, None)


@respx.mock
async def test_carregar_baixa_so_os_anos_pedidos_e_usa_cache(tmp_path):
    respx.get(PAGINA).respond(200, text=HTML)
    antigo = respx.get(f"{BASE_SHLP}mensal-municipios-2019-a-2021.xlsx")
    mun = respx.get(f"{BASE_SHLP}mensal-municipios-desde-jan2026.xlsx").respond(
        200, content=planilha_municipios()
    )
    respx.get(f"{BASE_SHLP}mensal-estados-desde-jan2013.xlsx").respond(
        200, content=planilha_estados()
    )
    async with httpx.AsyncClient() as client:
        tabela = await PrecosANP(pasta=tmp_path, client=client).carregar({2026})
        assert not antigo.called
        assert tabela.preco("GASOLINA COMUM", "MG", "Vila Serena", date(2026, 1, 20)).maximo == 6.3
        assert tabela.preco("GASOLINA COMUM", "MG", "Outra", date(2026, 1, 2)).maximo == 7.1
        assert len(tabela.fontes) == 2

        await PrecosANP(pasta=tmp_path, client=client).carregar({2026})
        assert mun.call_count == 1  # segunda vez veio do cache em disco


@respx.mock
async def test_carregar_falha_com_erro_de_fonte(tmp_path):
    from holofote.http import ErroFonte

    respx.get(PAGINA).respond(503)
    async with httpx.AsyncClient() as client:
        with pytest.raises(ErroFonte):
            await PrecosANP(pasta=tmp_path, client=client).carregar({2026})
