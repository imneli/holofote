"""Regra remedio_acima_do_teto_cmed: casamento item x CMED e comparação. Dados 100% fictícios."""

from __future__ import annotations

from datetime import date

import pytest

from holofote.fontes.cmed import ApresentacaoCMED, TabelaCMED
from holofote.fontes.pncp_itens import ItemCompra, ResultadoItem
from holofote.modelos import Contrato, Severidade
from holofote.radar.remedios import (
    IndiceCMED,
    casar,
    doses,
    normalizar,
    principio_ativo,
    remedio_acima_do_teto_cmed,
    unidades_na_embalagem,
)

FORNECEDOR = "11222333000181"
OUTRO = "44555666000177"
COMPRA = "99888777000166-1-000010/2026"


def ap(
    substancia: str, apresentacao: str, pf: float, produto: str = "GENERICO"
) -> ApresentacaoCMED:
    return ApresentacaoCMED(
        substancia=substancia,
        laboratorio="LABORATORIO FICTICIO S.A.",
        ggrem="500000000000001",
        produto=produto,
        apresentacao=apresentacao,
        pf=pf,
    )


TABELA = TabelaCMED(
    publicada_em=date(2026, 12, 9),
    arquivo="lista_pmvg_ficticia.xlsx",
    coluna="PF 23 %",
    apresentacoes=[
        # losartana 50 mg: teto por comprimido = maior entre 30/30=1,00 e 20/10=2,00
        ap("LOSARTANA POTÁSSICA", "50 MG COM REV CT BL AL PLAS TRANS X 30", 30.0),
        ap("LOSARTANA POTÁSSICA", "50 MG COM REV CT 1 BL AL PLAS TRANS X 10", 20.0, "MARCA A"),
        ap("LOSARTANA POTÁSSICA", "50 MG COM REV CX 50 BL AL PLAS X 10 (EMB HOSP)", 250.0),
        ap("LOSARTANA POTÁSSICA", "100 MG COM REV CT BL AL PLAS TRANS X 30", 60.0),
        # associação: não pode casar com a losartana sozinha
        ap(
            "LOSARTANA POTÁSSICA;HIDROCLOROTIAZIDA",
            "50 MG + 12,5 MG COM REV CT BL AL PLAS TRANS X 30",
            45.0,
        ),
        ap("CLORIDRATO DE METFORMINA", "850 MG COM CT BL AL PLAS TRANS X 30", 9.0),
        ap("CLORIDRATO DE METFORMINA", "850 MG COM REV LIB PROL CT BL AL X 30", 36.0),
        ap("DIPIRONA MONOIDRATADA", "500 MG/ML SOL OR CT FR GOT PLAS X 10 ML", 5.0),
        ap("SULFATO DE MORFINA", "30 MG COM CX BL AL AL X 50", 100.0),
        ap("SULFATO DE MORFINA PENTAIDRATADO", "30 MG CAP DURA LIB PROL CX BL X 60", 180.0),
    ],
)
INDICE = IndiceCMED.montar(TABELA)


def item(descricao: str, unidade: str = "COMPRIMIDO", **kw) -> ItemCompra:
    base = dict(
        compra_id=COMPRA,
        numero=1,
        descricao=descricao,
        material=True,
        unidade=unidade,
        quantidade=1000,
        tem_resultado=True,
    )
    return ItemCompra(**(base | kw))


def contrato(fornecedor: str = FORNECEDOR, compra: str = COMPRA) -> Contrato:
    return Contrato(
        id=f"99888777000166-2-0000{fornecedor[:2]}/2026",
        orgao_cnpj="99888777000166",
        orgao_nome="MUNICIPIO DE VILA SERENA",
        fornecedor_documento=fornecedor,
        fornecedor_nome="DISTRIBUIDORA FICTICIA LTDA",
        objeto="Aquisição de medicamentos",
        compra_id=compra,
        url="https://pncp.gov.br/app/contratos/99888777000166/2026/10",
    )


def pago(i: ItemCompra, valor: float, fornecedor: str = FORNECEDOR, **kw) -> ItemCompra:
    r = ResultadoItem(
        fornecedor_documento=fornecedor,
        fornecedor_nome="DISTRIBUIDORA FICTICIA LTDA",
        quantidade=1000,
        valor_unitario=valor,
        **kw,
    )
    return i.model_copy(update={"resultados": [*i.resultados, r]})


# ----------------------------------------------------------------- leitura das apresentações


@pytest.mark.parametrize(
    ("apresentacao", "unidades"),
    [
        ("50 MG COM REV CT BL AL PLAS TRANS X 30", 30),
        ("5 MG COM CT 3 BL AL PLAS X 10", 30),
        ("10 MG COM CX 50 BL AL PLAS X 10 (EMB HOSP)", 500),
        ("80 MG COM CT BL AL AL X 120 (EMB FRAC)", 120),
        ("125 MG CAP DURA CT FR PLAS PEAD OPC X 21 + DESSEC", 21),
        ("500 MG COM CT BL AL PLAS TRANS X 1.000", None),  # número com ponto: ambíguo
        ("150 MG COM REV + 100 MG COM REV CT BL AL AL X 20 + 10", None),  # kit
        ("10 MG/ML XPE CT FR VD AMB X 120 ML", None),
        ("250 MG CAP DURA CT 5 ENV PLAS OPC", None),
    ],
)
def test_unidades_na_embalagem(apresentacao, unidades):
    assert unidades_na_embalagem(apresentacao) == unidades


def test_doses_normaliza_unidades_e_associacoes():
    assert doses(normalizar("25 mg + 12,5 mg")) == {(25.0, "MG"), (12.5, "MG")}
    assert doses(normalizar("(37,5 + 325) MG")) == {(37.5, "MG"), (325.0, "MG")}
    assert doses(normalizar("400/80MG")) == {(400.0, "MG"), (80.0, "MG")}
    assert doses(normalizar("0,5 g")) == {(500.0, "MG")}
    assert doses(normalizar("100 mcg")) == {(0.1, "MG")}
    assert doses(normalizar("1.000 UI")) == {(1000.0, "UI")}
    assert doses(normalizar("500 mg/ml")) == frozenset()  # dose por volume não é por unidade


def test_principio_ativo_ignora_sal_e_hidratacao():
    assert principio_ativo("LOSARTANA POTÁSSICA") == {"LOSARTANA"}
    assert principio_ativo("CLORIDRATO DE METFORMINA") == {"METFORMINA"}
    assert principio_ativo("SULFATO DE MORFINA PENTAIDRATADO") == {"MORFINA"}
    assert principio_ativo("CLORETO DE SÓDIO") == {"CLORETO", "SODIO"}  # só sal: fica tudo


# ----------------------------------------------------------------------------- casamento


def test_casa_substancia_dose_e_forma():
    cas = casar(item("LOSARTANA POTASSICA 50MG COMPRIMIDO"), INDICE)
    assert cas is not None
    assert len(cas.candidatas) == 3  # as três caixas de 50 mg, de qualquer marca
    assert cas.maior.teto == pytest.approx(2.0)  # a caixa com 10, a mais cara por comprimido
    assert cas.maior.apresentacao.produto == "MARCA A"


def test_teto_junta_formas_orais_solidas_e_sais():
    cas = casar(item("MORFINA 30 MG", "COMPRIMIDO"), INDICE)
    assert cas.maior.teto == pytest.approx(3.0)  # a cápsula LP de outro sal entra no teto
    cas = casar(item("Metformina cloridrato, dosagem: 850 mg", "Comprimido"), INDICE)
    assert cas.maior.teto == pytest.approx(1.2)  # inclui a de liberação prolongada


@pytest.mark.parametrize(
    ("descricao", "unidade"),
    [
        ("LOSARTANA POTASSICA 50MG + HIDROCLOROTIAZIDA 25MG", "COMPRIMIDO"),  # outra dose
        ("LOSARTANA 75 MG", "COMPRIMIDO"),  # dose que a CMED não tem
        ("LOSARTANA", "COMPRIMIDO"),  # sem dose
        ("LOSARTANA dosagem: 50", "COMPRIMIDO"),  # dose sem unidade
        ("LOSARTANA 50 MG", "CAIXA"),  # preço da caixa
        ("LOSARTANA 50 MG C/30 COMPRIMIDOS", "UNIDADE"),  # "unidade" com embalagem
        ("LOSARTANA 50 MG", "FRASCO"),
        ("METFORMINA 850 MG XR", "COMPRIMIDO"),  # liberação modificada: fica de fora
        ("DIPIRONA 500 MG/ML SOLUCAO ORAL GOTAS", "FRASCO"),  # não é oral sólido
        ("EMPAGLIFOZINA LOSARTANA 25 50 MG", "COMPRIMIDO"),  # número solto: princípio a mais
        ("PRESSAOLIVRE 50 MG", "COMPRIMIDO"),  # só marca, sem princípio ativo
    ],
)
def test_nao_casa_quando_ha_duvida(descricao, unidade):
    assert casar(item(descricao, unidade), INDICE) is None


def test_associacao_casa_so_com_associacao():
    cas = casar(item("LOSARTANA POTASSICA 50 MG + HIDROCLOROTIAZIDA 12,5 MG CP"), INDICE)
    assert cas.maior.teto == pytest.approx(1.5)
    assert cas.substancias == {"LOSARTANA", "HIDROCLOROTIAZIDA"}


def test_unidade_generica_sem_embalagem_e_servico():
    assert casar(item("LOSARTANA - APRESENTACAO: COMPRIMIDO, DOSAGEM: 50 MG", "UNIDADE"), INDICE)
    assert casar(item("LOSARTANA 50 MG COMPRIMIDO", material=False), INDICE) is None


# --------------------------------------------------------------------------------- regra


def test_alerta_quando_paga_acima_do_maior_teto():
    i = pago(item("LOSARTANA POTASSICA 50MG COMPRIMIDO"), 2.60)
    alertas = remedio_acima_do_teto_cmed([contrato()], [i], INDICE)
    assert len(alertas) == 1
    a = alertas[0]
    assert a.regra == "remedio_acima_do_teto_cmed"
    assert a.severidade == Severidade.MEDIA  # 30% acima
    assert a.fornecedores == [FORNECEDOR]
    assert "30% acima" in a.titulo
    assert '"LOSARTANA POTASSICA 50MG COMPRIMIDO"' in a.descricao
    assert "lista CMED de 12/2026, coluna PF 23 %" in a.descricao
    assert "MARCA A" in a.descricao and "R$ 2,00" in a.descricao
    assert "https://pncp.gov.br/app/contratos/99888777000166/2026/10" in a.descricao
    ev = a.evidencias["itens"][0]
    assert ev["teto_unitario"] == 2.0 and ev["acima"] == 0.3
    assert ev["cmed_unidades_embalagem"] == 10
    assert a.evidencias["excesso_estimado"] == pytest.approx(600.0)
    assert a.evidencias["tabela_cmed"]["coluna"] == "PF 23 %"


def test_severidade_alta_a_partir_de_50_porcento():
    i = pago(item("LOSARTANA 50 MG"), 3.5)
    [a] = remedio_acima_do_teto_cmed([contrato()], [i], INDICE)
    assert a.severidade == Severidade.ALTA


@pytest.mark.parametrize(
    "valor",
    [
        2.10,  # dentro da margem de 10%
        1.00,  # abaixo do teto
        6.50,  # 3x o teto ou mais: quase sempre unidade errada (preço de caixa)
    ],
)
def test_nao_alerta(valor):
    i = pago(item("LOSARTANA 50 MG"), valor)
    assert remedio_acima_do_teto_cmed([contrato()], [i], INDICE) == []


def test_preco_parecido_com_o_de_uma_caixa_nao_alerta():
    # teto de 2,00 por comprimido; as caixas de 50 mg custam 20,00 (10 un.) e 30,00 (30 un.).
    # R$ 5,50 (175% acima) não parece preço de caixa: alerta.
    alertas = remedio_acima_do_teto_cmed([contrato()], [pago(item("LOSARTANA 50 MG"), 5.5)], INDICE)
    assert len(alertas) == 1
    # Com uma caixa de 2 comprimidos a R$ 4,00, R$ 5,90 pode ser o preço dessa caixa: não compara.
    tabela = TABELA.model_copy(
        update={
            "apresentacoes": [*TABELA.apresentacoes, ap("LOSARTANA", "50 MG COM CT BL X 2", 4.0)]
        }
    )
    i = pago(item("LOSARTANA 50 MG", "UNIDADE"), 5.9)
    assert remedio_acima_do_teto_cmed([contrato()], [i], IndiceCMED.montar(tabela)) == []


def test_sem_contrato_do_vencedor_nao_alerta():
    i = pago(item("LOSARTANA 50 MG"), 3.0, fornecedor=OUTRO)  # classificado sem contrato
    assert remedio_acima_do_teto_cmed([contrato()], [i], INDICE) == []
    i = pago(item("LOSARTANA 50 MG"), 3.0)
    outra_compra = contrato(compra="99888777000166-1-000099/2026")
    assert remedio_acima_do_teto_cmed([outra_compra], [i], INDICE) == []


def test_resultado_cancelado_nao_alerta():
    i = pago(item("LOSARTANA 50 MG"), 3.0, cancelado=True)
    assert remedio_acima_do_teto_cmed([contrato()], [i], INDICE) == []


def test_um_alerta_por_fornecedor_e_compra():
    i1 = pago(item("LOSARTANA 50 MG"), 2.5)
    i2 = pago(item("LOSARTANA 100 MG", numero=2), 2.6)
    i3 = pago(item("METFORMINA 850 MG", numero=3), 1.5, fornecedor=OUTRO)
    alertas = remedio_acima_do_teto_cmed([contrato(), contrato(OUTRO)], [i1, i2, i3], INDICE)
    assert len(alertas) == 2
    meu = next(a for a in alertas if a.fornecedores == [FORNECEDOR])
    assert len(meu.evidencias["itens"]) == 2
    assert meu.titulo.startswith("2 remédios acima do teto da CMED")


# ------------------------------------------------------------------------ ligação na análise


class _ListaFalsa:
    def __init__(self, erro: bool = False) -> None:
        self.erro = erro

    async def carregar(self) -> TabelaCMED:
        if self.erro:
            from holofote.http import ErroFonte

            raise ErroFonte("fora do ar")
        return TABELA


class _ItensFalsos:
    def __init__(self) -> None:
        self.compras: list[str] = []
        self.pedidos_resultado: list[int] = []

    async def itens(self, compra_id: str) -> list[ItemCompra]:
        self.compras.append(compra_id)
        return [
            item("LOSARTANA 50 MG", numero=1),
            item("SERINGA DESCARTAVEL 5 ML", "UNIDADE", numero=2),
            item("LOSARTANA 100 MG", numero=3, tem_resultado=False),
        ]

    async def com_resultados(self, itens: list[ItemCompra], concorrencia: int = 4):
        self.pedidos_resultado += [i.numero for i in itens]
        return [pago(i, 3.0) for i in itens]


async def test_analise_busca_so_compras_de_remedio_e_itens_casados():
    from holofote.radar.analise import Coleta, montar_relatorio
    from holofote.radar.coleta import coletar_remedios as _remedios

    obra = contrato().model_copy(
        update={"objeto": "Reforma da praça", "compra_id": "99888777000166-1-000077/2026"}
    )
    coleta = Coleta("99888777000166", [contrato(), obra], {}, [])
    fonte = _ItensFalsos()
    await _remedios(coleta, _ListaFalsa(), fonte, lambda _m: None)
    assert fonte.compras == [COMPRA]  # a obra não gasta requisição
    assert fonte.pedidos_resultado == [1]  # só o item casado e com resultado
    rel = montar_relatorio(coleta, date(2026, 1, 1), date(2026, 12, 31))
    assert [a.regra for a in rel.alertas] == ["remedio_acima_do_teto_cmed"]
    assert rel.lista_cmed == "lista CMED de 12/2026, coluna PF 23 %"
    rel = montar_relatorio(coleta, date(2026, 1, 1), date(2026, 12, 31), ["fracionamento"])
    assert rel.alertas == []


async def test_analise_segue_sem_a_cmed():
    from holofote.radar.analise import Coleta, montar_relatorio
    from holofote.radar.coleta import coletar_remedios as _remedios

    coleta = Coleta("99888777000166", [contrato()], {}, [])
    avisos: list[str] = []
    await _remedios(coleta, _ListaFalsa(erro=True), _ItensFalsos(), avisos.append)
    assert coleta.cmed is None and any("CMED indisponível" in a for a in avisos)
    rel = montar_relatorio(coleta, date(2026, 1, 1), date(2026, 12, 31))
    assert rel.alertas == [] and rel.lista_cmed is None
