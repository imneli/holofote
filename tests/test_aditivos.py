"""Regra aditivo_acima_do_limite e conector de termos do PNCP. Dados 100% fictícios."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
import respx

from holofote.fontes import PNCP
from holofote.fontes.pncp import contrato_de_pncp, termo_de_pncp
from holofote.http import ClienteHTTP
from holofote.modelos import Severidade, TermoContrato
from holofote.radar.aditivos import (
    aditivo_acima_do_limite,
    candidatos_aditivos,
    classificar,
    limite_do_objeto,
)

ORGAO = "00000000000191"
URL_TERMOS = f"https://pncp.gov.br/api/pncp/v1/orgaos/{ORGAO}/contratos/2024/7/termos"


def termo(seq: int = 1, **kw) -> TermoContrato:
    base = dict(
        sequencial=seq,
        numero=f"{seq:03d}/2024",
        tipo="Termo Aditivo",
        objeto="Acréscimo quantitativo de itens",
        data_assinatura=date(2024, 9, 1),
        acrescimo_supressao=True,
        valor_acrescido=30_000.0,
    )
    return TermoContrato(**(base | kw))


@pytest.fixture
def grande(contrato):
    def fabricar(**kw):
        base = dict(
            id=f"{ORGAO}-2-000007/2024",
            objeto="Fornecimento de material de limpeza",
            tipo="Contrato (termo inicial)",
            valor_inicial=100_000.0,
            valor_global=100_000.0,
            url=f"https://pncp.gov.br/app/contratos/{ORGAO}/2024/7",
        )
        return contrato(**(base | kw))

    return fabricar


# ------------------------------------------------------------------ regra


def test_acrescimo_acima_de_25_por_cento_gera_alerta_medio(grande):
    c = grande()
    alertas = aditivo_acima_do_limite([c], {c.id: [termo(valor_acrescido=30_000.0)]})
    assert len(alertas) == 1
    a = alertas[0]
    assert a.regra == "aditivo_acima_do_limite"
    assert a.severidade == Severidade.MEDIA
    assert a.contratos == [c.id] and a.fornecedores == [c.fornecedor_documento]
    assert a.evidencias["percentual"] == 30.0
    assert a.evidencias["limite_percentual"] == 25.0
    assert "30,0%" in a.descricao and "25%" in a.descricao
    assert c.url in a.descricao


def test_dentro_do_limite_nao_gera_alerta(grande):
    c = grande()
    ts = [termo(1, valor_acrescido=15_000.0), termo(2, valor_acrescido=10_000.0)]
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []


def test_varios_aditivos_somam(grande):
    c = grande()
    ts = [termo(1, valor_acrescido=15_000.0), termo(2, valor_acrescido=15_000.0)]
    [a] = aditivo_acima_do_limite([c], {c.id: ts})
    assert a.evidencias["acrescimos"] == 30_000.0
    assert len(a.evidencias["termos_considerados"]) == 2


def test_muito_acima_do_limite_e_alta(grande):
    c = grande()
    [a] = aditivo_acima_do_limite([c], {c.id: [termo(valor_acrescido=60_000.0)]})
    assert a.severidade == Severidade.ALTA


def test_prorrogacao_nao_conta(grande):
    """Serviço contínuo renovado por mais 12 meses dobra o valor, mas não é acréscimo."""
    c = grande(objeto="Serviço contínuo de vigilância")
    ts = [
        termo(
            1,
            objeto="Prorrogação da vigência por mais 12 meses",
            acrescimo_supressao=False,
            vigencia=True,
            valor_acrescido=100_000.0,
            prazo_aditado_dias=365,
        )
    ]
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []


def test_prorrogacao_marcada_como_acrescimo_fica_de_fora(grande):
    """Termo misto (prazo + valor): não dá para separar quanto é acréscimo."""
    c = grande()
    ts = [termo(1, objeto="Prorrogação do prazo e acréscimo de valor", vigencia=True)]
    ts[0] = ts[0].model_copy(update={"valor_acrescido": 100_000.0})
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []
    tipo, motivo = classificar(ts[0], 100_000.0)
    assert tipo == "ignorado" and "prorrogação" in motivo


def test_valor_do_novo_prazo_em_termo_separado_no_mesmo_dia_fica_de_fora(grande):
    """Prorrogação num termo e o valor do novo prazo noutro, assinados no mesmo dia."""
    c = grande(objeto="Serviços de contabilidade", vigencia_fim=date(2024, 9, 30))
    dia = date(2024, 9, 20)
    ts = [
        termo(
            1,
            objeto="Serviços de contabilidade",
            data_assinatura=dia,
            acrescimo_supressao=False,
            vigencia=True,
            valor_acrescido=None,
            vigencia_fim=date(2024, 12, 30),
        ),
        termo(
            2, objeto="Serviços de contabilidade", data_assinatura=dia, valor_acrescido=100_000.0
        ),
    ]
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []
    # o termo do valor costuma trazer também o fim da nova vigência
    com_fim = [ts[0], ts[1].model_copy(update={"vigencia_fim": date(2024, 12, 30)})]
    assert aditivo_acima_do_limite([c], {c.id: com_fim}) == []
    # o mesmo acréscimo em outro dia continua contando
    ts[1] = ts[1].model_copy(update={"data_assinatura": date(2024, 11, 5)})
    assert len(aditivo_acima_do_limite([c], {c.id: ts})) == 1


def test_acrescimos_e_supressoes_que_se_anulam_no_mesmo_dia_ficam_de_fora(grande):
    """Lançamentos de correção no PNCP: +720 mil, -715 mil, +55 mil, -60 mil no mesmo dia."""
    c = grande(valor_inicial=60_000.0, valor_global=60_000.0)
    dia = date(2024, 3, 31)
    valores = [720_000.0, -715_000.0, 55_000.0, -60_000.0]
    ts = [termo(i, data_assinatura=dia, valor_acrescido=v) for i, v in enumerate(valores, 1)]
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []
    # se não se anulam, os acréscimos continuam somando (supressão não compensa)
    ts[1] = ts[1].model_copy(update={"valor_acrescido": -10_000.0})
    assert len(aditivo_acima_do_limite([c], {c.id: ts})) == 1


def test_prorrogacao_so_no_texto_tambem_fica_de_fora(grande):
    c = grande()
    t = termo(objeto="PRORROGAÇÃO contratual com acréscimo", valor_acrescido=90_000.0)
    assert aditivo_acima_do_limite([c], {c.id: [t]}) == []


def test_reajuste_nao_conta_e_atualiza_a_base(grande):
    c = grande()
    ts = [
        termo(
            1,
            tipo="Termo de Apostilamento",
            objeto="Reajuste pelo índice INPC",
            acrescimo_supressao=False,
            reajuste=True,
            valor_acrescido=10_000.0,
        ),
        termo(2, valor_acrescido=27_000.0),
    ]
    # 27 mil sobre 100 mil passaria de 25%; sobre 110 mil (com o reajuste) fica em 24,5%.
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []


def test_reajuste_grande_sozinho_nao_gera_alerta(grande):
    c = grande()
    t = termo(objeto="Repactuação de preços", acrescimo_supressao=True, valor_acrescido=50_000.0)
    assert aditivo_acima_do_limite([c], {c.id: [t]}) == []


def test_reforma_tem_limite_de_50_por_cento(grande):
    c = grande(objeto="Reforma do prédio da escola municipal")
    assert aditivo_acima_do_limite([c], {c.id: [termo(valor_acrescido=40_000.0)]}) == []
    [a] = aditivo_acima_do_limite([c], {c.id: [termo(valor_acrescido=60_000.0)]})
    assert a.evidencias["limite_percentual"] == 50.0
    assert a.severidade == Severidade.MEDIA
    assert "reforma" in a.descricao


def test_renovacao_sem_marca_de_vigencia_fica_de_fora(grande):
    """Prefeituras pequenas publicam a renovação anual só como "acréscimo" de ~100%."""
    c = grande()
    por_texto = termo(objeto="RENOVAÇÃO CONTRATUAL PARA 2026", valor_acrescido=100_000.0)
    por_prazo = termo(2, objeto="TERMO ADITIVO", valor_acrescido=100_000.0, prazo_aditado_dias=365)
    assert aditivo_acima_do_limite([c], {c.id: [por_texto]}) == []
    assert aditivo_acima_do_limite([c], {c.id: [por_prazo]}) == []


def test_prazo_curto_no_aditivo_de_acrescimo_nao_e_prorrogacao(grande):
    """O campo de prazo costuma trazer a vigência do próprio termo (dias ou semanas)."""
    c = grande()
    t = termo(objeto="Aditivo financeiro: aumento de meta física", prazo_aditado_dias=16)
    [a] = aditivo_acima_do_limite([c], {c.id: [t]})
    assert a.evidencias["prorrogacoes"] == 0


def test_acrescimo_marcado_como_reajuste_conta_com_gravidade_menor(grande):
    c = grande()
    so_quantidade = termo(objeto="Inclusão de novos postos de trabalho", reajuste=True)
    [a] = aditivo_acima_do_limite([c], {c.id: [so_quantidade]})
    assert a.severidade == Severidade.BAIXA
    assert "reajuste" in a.descricao
    sem_texto = termo(objeto="1º termo aditivo do contrato", reajuste=True)
    assert aditivo_acima_do_limite([c], {c.id: [sem_texto]}) == []


def test_percentual_declarado_dentro_do_limite_nao_gera_alerta(grande):
    """Se cada termo diz "acréscimo de 20%", o órgão calculou sobre uma base que não
    aparece no PNCP (ex.: valor anual x valor do contrato inteiro)."""
    c = grande()
    t = termo(objeto="Acréscimo de valor de 20% (vinte por cento) nos serviços")
    t = t.model_copy(update={"valor_acrescido": 60_000.0})
    assert aditivo_acima_do_limite([c], {c.id: [t]}) == []
    acima = termo(objeto="Acréscimo de 40% nos serviços", valor_acrescido=40_000.0)
    assert len(aditivo_acima_do_limite([c], {c.id: [acima]})) == 1


def test_retificacao_do_valor_vira_a_nova_base(grande):
    """Contrato de 5 anos publicado com o valor de 1 ano e corrigido depois por apostila."""
    c = grande()
    ts = [
        termo(
            1,
            tipo="Termo de Apostilamento",
            objeto="Retificação de erro material para constar o valor contratual quinquenal",
            acrescimo_supressao=False,
            reajuste=True,
            valor_acrescido=500_000.0,
            valor_global=500_000.0,
        ),
        termo(2, valor_acrescido=60_000.0),
    ]
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []
    ts[1] = termo(2, valor_acrescido=200_000.0)
    [a] = aditivo_acima_do_limite([c], {c.id: ts})
    assert a.evidencias["valor_assinatura"] == 100_000.0
    assert a.evidencias["valor_inicial"] == 500_000.0
    assert "corrigido" in a.descricao


def test_limite_do_objeto():
    assert limite_do_objeto("REFORMA E AMPLIAÇÃO DA UBS")[0] == 50.0
    assert limite_do_objeto("Serviços de reformas em equipamentos")[0] == 50.0
    assert limite_do_objeto("Consultoria sobre a reforma tributária")[0] == 25.0
    assert limite_do_objeto("Aquisição de uniformes")[0] == 25.0
    assert limite_do_objeto("Obras remanescentes de restauro do teatro municipal")[0] == 50.0
    assert limite_do_objeto("Obra de repintura e impermeabilização do ginásio")[0] == 50.0
    assert limite_do_objeto("Impermeabilização da cobertura da escola")[0] == 50.0


def test_acrescimo_e_supressao_no_mesmo_termo_avisa(grande):
    c = grande()
    t = termo(objeto="Acréscimo e decréscimo de quantitativos", valor_acrescido=30_000.0)
    [a] = aditivo_acima_do_limite([c], {c.id: [t]})
    assert "não se compensam" in a.descricao


def test_supressao_nao_compensa_nem_soma(grande):
    c = grande()
    ts = [termo(1, valor_acrescido=-20_000.0), termo(2, valor_acrescido=20_000.0)]
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []


def test_apostilamento_com_acrescimo_nao_conta(grande):
    """Acréscimo de quantidade exige termo aditivo; apostilamento marcado assim é erro de
    preenchimento ou empenho de reforço."""
    c = grande()
    t = termo(tipo="Termo de Apostilamento", valor_acrescido=50_000.0)
    assert aditivo_acima_do_limite([c], {c.id: [t]}) == []


def test_valor_total_no_campo_do_acrescimo_e_ignorado(grande):
    c = grande()
    t = termo(valor_acrescido=120_000.0, valor_global=120_000.0)
    assert aditivo_acima_do_limite([c], {c.id: [t]}) == []


def test_contrato_prorrogado_conta_cada_periodo_a_parte(grande):
    """20% no primeiro ano e 20% depois da renovação: cada período cabe no limite."""
    c = grande()
    renovacao = termo(
        2,
        objeto="Prorrogação",
        acrescimo_supressao=False,
        vigencia=True,
        data_assinatura=date(2025, 5, 1),
    )
    ts = [
        termo(1, valor_acrescido=20_000.0, data_assinatura=date(2024, 9, 1)),
        renovacao,
        termo(3, valor_acrescido=20_000.0, data_assinatura=date(2025, 9, 1)),
    ]
    assert aditivo_acima_do_limite([c], {c.id: ts}) == []
    ts[0] = termo(1, valor_acrescido=30_000.0, data_assinatura=date(2024, 9, 1))
    [a] = aditivo_acima_do_limite([c], {c.id: ts})
    assert a.evidencias["prorrogacoes"] == 1
    assert a.evidencias["acrescimos"] == 30_000.0
    assert a.evidencias["acrescimos_todos_os_periodos"] == 50_000.0
    assert "renovado 1 vez" in a.descricao


def test_prorrogacao_curta_de_obra_nao_zera_a_conta(grande):
    """Obra atrasada prorrogada por 2 meses: acréscimos de antes e depois somam."""
    c = grande(objeto="Construção de quadra", vigencia_fim=date(2025, 6, 30))
    ts = [
        termo(1, valor_acrescido=15_000.0, data_assinatura=date(2025, 3, 1)),
        termo(
            2,
            objeto="Prorrogação do prazo de execução por 2 meses",
            acrescimo_supressao=False,
            vigencia=True,
            vigencia_fim=date(2025, 8, 31),
            data_assinatura=date(2025, 6, 20),
        ),
        termo(3, valor_acrescido=15_000.0, data_assinatura=date(2025, 7, 15)),
    ]
    [a] = aditivo_acima_do_limite([c], {c.id: ts})
    assert a.evidencias["acrescimos"] == 30_000.0 and a.evidencias["prorrogacoes"] == 0


def test_acrescimo_depois_da_renovacao_usa_o_novo_fim(grande):
    """Depois de renovado, o aditivo de acréscimo traz a vigência nova: não é prorrogação."""
    c = grande(vigencia_fim=date(2025, 6, 30))
    ts = [
        termo(
            1,
            objeto="Prorrogação por 12 meses",
            acrescimo_supressao=False,
            vigencia=True,
            vigencia_fim=date(2026, 6, 30),
            data_assinatura=date(2025, 6, 1),
        ),
        termo(
            2,
            valor_acrescido=30_000.0,
            vigencia_fim=date(2026, 6, 30),
            data_assinatura=date(2025, 9, 1),
        ),
    ]
    [a] = aditivo_acima_do_limite([c], {c.id: ts})
    assert a.evidencias["prorrogacoes"] == 1


def test_rescisao_nao_e_prorrogacao(grande):
    c = grande(vigencia_fim=date(2025, 6, 30))
    ts = [
        termo(1, valor_acrescido=15_000.0, data_assinatura=date(2025, 3, 1)),
        termo(2, tipo="Termo de Rescisão", objeto="Rescisão unilateral", vigencia=True,
              acrescimo_supressao=False, data_assinatura=date(2025, 4, 1)),
        termo(3, valor_acrescido=15_000.0, data_assinatura=date(2025, 5, 1)),
    ]  # fmt: skip
    [a] = aditivo_acima_do_limite([c], {c.id: ts})
    assert a.evidencias["prorrogacoes"] == 0


def test_renovacao_pelo_art_107_ou_pela_vigencia_do_termo(grande):
    """Renovação com o valor de mais um ano, marcada só como acréscimo."""
    c = grande(vigencia_fim=date(2025, 2, 15))
    pelo_artigo = termo(objeto="na forma do artigo 107 da Lei nº 14.133", valor_acrescido=1e5)
    pela_data = termo(2, objeto="Termo aditivo", vigencia_fim=date(2026, 2, 15))
    pela_data = pela_data.model_copy(update={"valor_acrescido": 100_000.0})
    assert aditivo_acima_do_limite([c], {c.id: [pelo_artigo]}) == []
    assert aditivo_acima_do_limite([c], {c.id: [pela_data]}) == []
    dentro = termo(3, valor_acrescido=30_000.0, vigencia_fim=date(2025, 2, 15))
    assert len(aditivo_acima_do_limite([c], {c.id: [dentro]})) == 1


def test_credenciamento_cai_um_nivel(grande):
    c = grande(objeto="Credenciamento de clínicas para consultas especializadas")
    [a] = aditivo_acima_do_limite([c], {c.id: [termo(valor_acrescido=60_000.0)]})
    assert a.severidade == Severidade.MEDIA
    assert "credenciamento" in a.descricao


def test_sem_termos_ou_sem_valor_inicial_nao_gera_alerta(grande):
    c = grande()
    assert aditivo_acima_do_limite([c], {}) == []
    zero = grande(valor_inicial=0.0, valor_global=0.0)
    assert aditivo_acima_do_limite([zero], {zero.id: [termo()]}) == []


def test_candidatos_ignoram_empenhos_e_contratos_pequenos(grande):
    ok = grande()
    empenho = grande(id=f"{ORGAO}-2-000008/2024", tipo="Empenho")
    pequeno = grande(id=f"{ORGAO}-2-000009/2024", valor_inicial=900.0, valor_global=900.0)
    assert candidatos_aditivos([ok, empenho, pequeno]) == {ok.id}


# ------------------------------------------------------------------ conector

TERMO_PNCP = {
    "sequencialTermoContrato": 2,
    "numeroTermoContrato": "002/2024",
    "tipoTermoContratoNome": "Termo Aditivo",
    "objetoTermoContrato": "Acréscimo de 20% nos itens",
    "dataAssinatura": "2024-09-01",
    "qualificacaoAcrescimoSupressao": True,
    "qualificacaoVigencia": False,
    "qualificacaoReajuste": False,
    "qualificacaoFornecedor": False,
    "valorAcrescido": 20000.0,
    "valorGlobal": 120000.0,
    "prazoAditadoDias": None,
}


def test_converte_termo_pncp():
    t = termo_de_pncp(TERMO_PNCP)
    assert t.sequencial == 2 and t.tipo == "Termo Aditivo"
    assert t.acrescimo_supressao and not t.vigencia
    assert t.valor_acrescido == 20000.0 and t.valor_global == 120000.0
    assert t.data_assinatura == date(2024, 9, 1)


def test_contrato_guarda_valor_inicial_e_tipo():
    c = contrato_de_pncp(
        {
            "numeroControlePNCP": f"{ORGAO}-2-000007/2024",
            "orgaoEntidade": {"cnpj": ORGAO},
            "valorInicial": 100.0,
            "valorGlobal": 100.0,
            "tipoContrato": {"id": 7, "nome": "Empenho"},
        }
    )
    assert c.valor_inicial == 100.0 and c.tipo == "Empenho"


def _pncp() -> PNCP:
    return PNCP(http_integracao=ClienteHTTP("https://pncp.gov.br/api/pncp", espera_base=0))


@respx.mock
async def test_termos_do_contrato():
    rota = respx.get(URL_TERMOS).respond(
        200, json=[TERMO_PNCP, TERMO_PNCP | {"sequencialTermoContrato": 1}]
    )
    termos = await _pncp().termos_do_contrato(f"{ORGAO}-2-000007/2024")
    assert [t.sequencial for t in termos] == [1, 2]
    assert rota.calls[0].request.url.params["pagina"] == "1"


@respx.mock
async def test_termos_vazio_e_contrato_inexistente():
    respx.get(URL_TERMOS).respond(204)
    respx.get(URL_TERMOS.replace("/7/", "/8/")).respond(
        404, json={"message": "Contrato não cadastrado"}
    )
    p = _pncp()
    assert await p.termos_do_contrato(f"{ORGAO}-2-000007/2024") == []
    assert await p.termos_do_contrato(f"{ORGAO}-2-000008/2024") == []
    assert await p.termos_do_contrato("id-invalido") == []


@respx.mock
async def test_termos_paginados(monkeypatch):
    monkeypatch.setattr("holofote.fontes.pncp.TERMOS_POR_PAGINA", 2)

    def responder(request: httpx.Request) -> httpx.Response:
        pagina = int(request.url.params["pagina"])
        lote = {1: [1, 2], 2: [3]}[pagina]
        return httpx.Response(200, json=[TERMO_PNCP | {"sequencialTermoContrato": s} for s in lote])

    respx.get(URL_TERMOS).mock(side_effect=responder)
    termos = await _pncp().termos_do_contrato(f"{ORGAO}-2-000007/2024")
    assert [t.sequencial for t in termos] == [1, 2, 3]


@respx.mock
async def test_falha_ao_buscar_termos_vai_para_a_lista_de_falhas():
    respx.get(URL_TERMOS).respond(200, json=[TERMO_PNCP])
    respx.get(URL_TERMOS.replace("/7/", "/8/")).respond(500)
    p = PNCP(
        http_integracao=ClienteHTTP("https://pncp.gov.br/api/pncp", tentativas=1, espera_base=0)
    )
    termos, falhas = await p.termos_dos_contratos(
        {f"{ORGAO}-2-000007/2024", f"{ORGAO}-2-000008/2024"}
    )
    assert list(termos) == [f"{ORGAO}-2-000007/2024"]
    assert falhas == [f"{ORGAO}-2-000008/2024"]


# ------------------------------------------------------------------ limite de consultas


class _PNCPFalso:
    """Responde termos sem rede e conta quantos contratos foram consultados."""

    def __init__(self, falham: set[str] = frozenset()):
        self.pedidos: set[str] = set()
        self.falham = falham

    async def termos_dos_contratos(self, ids, concorrencia=3):
        self.pedidos |= set(ids)
        ok = {i: [termo(valor_acrescido=1.0)] for i in ids if i not in self.falham}
        return ok, sorted(set(ids) & self.falham)


async def test_orcamento_regional_fica_com_os_maiores_contratos_da_regiao(contrato):
    from holofote.radar.analise import Coleta, conferir_termos

    def coleta(orgao: str, valores: list[float]) -> Coleta:
        cs = [
            contrato(
                id=f"{orgao}-2-{i:06d}/2024", orgao_cnpj=orgao, valor_inicial=v, valor_global=v
            )
            for i, v in enumerate(valores, start=1)
        ]
        return Coleta(cnpj_orgao=orgao, contratos=cs, empresas={}, falhas=[])

    grande = coleta("00000000000191", [900_000.0, 800_000.0, 700_000.0, 5_000.0])
    pequeno = coleta("00000000000272", [750_000.0, 20_000.0])
    falso = _PNCPFalso(falham={"00000000000272-2-000001/2024"})
    await conferir_termos(falso, [grande, pequeno], orcamento=3)
    assert len(falso.pedidos) == 3
    assert set(grande.termos) == {"00000000000191-2-000001/2024", "00000000000191-2-000002/2024"}
    assert pequeno.termos == {} and pequeno.termos_nao_verificados == [
        "00000000000272-2-000001/2024"
    ]
    # ficaram de fora: o de 700 mil (grande) e o de 20 mil (pequeno); o de 5 mil nem é elegível
    assert (grande.termos_fora_do_limite, pequeno.termos_fora_do_limite) == (1, 1)


def test_aviso_de_lacunas_dos_termos():
    from holofote.radar.aditivos import aviso_termos

    assert aviso_termos(0, 0) is None
    texto = aviso_termos(2, 40)
    assert "2 contrato(s) não puderam" in texto and "40 contrato(s) de menor valor" in texto
    assert texto[0].isupper()


def test_relatorios_mostram_o_aviso_de_limite():
    from holofote.demo import coleta_demo
    from holofote.radar.analise import montar_relatorio
    from holofote.relatorio_html import gerar_html
    from holofote.relatorio_md import gerar_markdown

    coleta = coleta_demo()
    coleta.termos_fora_do_limite = 7
    rel = montar_relatorio(coleta, date(2024, 3, 1), date(2024, 6, 30))
    assert rel.termos_fora_do_limite == 7
    assert "7 contrato(s) de menor valor" in gerar_html(rel)
    assert "7 contrato(s) de menor valor" in gerar_markdown(rel)
