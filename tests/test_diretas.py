"""Regra contratacao_direta_sem_pncp e a fonte de despesas do TCE-SP (dados fictícios)."""

from __future__ import annotations

import io
from datetime import date

from holofote.fontes.tcesp import EmpenhoDireto, ler_empenhos
from holofote.http import ErroFonte
from holofote.modelos import Severidade
from holofote.radar.coleta.diretas import coletar_diretas
from holofote.radar.coleta.modelo import Coleta
from holofote.radar.diretas import contratacao_direta_sem_pncp, credores, orgao_no_tce

CAB = (
    "id_despesa_detalhe;ano_exercicio;ds_municipio;codigo_municipio_ibge;ds_orgao;tp_despesa;"
    "nr_empenho;tp_identificador_despesa;nr_identificador_despesa;ds_despesa;dt_emissao_despesa;"
    "vl_despesa;ds_modalidade_lic;ds_elemento;historico_despesa\n"
)


def _linha(
    ibge,
    fase,
    doc,
    valor,
    modalidade="DISPENSA DE LICITAÇÃO",
    hist="Serviço",
    ident="CNPJ - PESSOA JURÍDICA",
    elem="33903999 - OUTROS SERVIÇOS",
):  # noqa: E501
    return (
        f"1;2025;Cidade;{ibge};PREFEITURA MUNICIPAL DE TESTE;{fase};10-2025;{ident};{doc};"
        f"EMPRESA FICTICIA;10/03/2025;{valor};{modalidade};{elem};{hist}\n"
    )


def test_le_so_contratacao_direta_da_cidade_e_para_quando_ela_acaba():
    csv = (
        CAB
        + _linha("3500001", "Empenhado", "11222333000181", "999,00")
        + _linha("3500002", "Empenhado", "11222333000181", "1.000,00")
        + _linha("3500002", "Anulação", "11222333000181", "100,00")
        + _linha("3500002", "Valor Pago", "11222333000181", "900,00")
        + _linha("3500002", "Empenhado", "11222333000181", "50,00", modalidade="PREGÃO ELETRÔNICO")
        + _linha("3500002", "Empenhado", "12345678901", "70,00", ident="PESSOA FÍSICA")
        + _linha("3500003", "Empenhado", "11222333000181", "5,00")
        + _linha("3500002", "Empenhado", "11222333000181", "7,00")  # depois do trecho: ignorada
    )
    es = ler_empenhos(io.StringIO(csv), "3500002", 2025)
    assert [e.valor for e in es] == [1000.0, -100.0]
    assert es[0].modalidade == "dispensa" and es[0].data == date(2025, 3, 10)


def _emp(
    doc="11222333000181",
    valor=300_000.0,
    hist="Serviço de limpeza",
    orgao="PREFEITURA MUNICIPAL DE TESTE",
    elem="33903978 - LIMPEZA E CONSERVAÇÃO",
    mod="dispensa",
):  # noqa: E501
    return EmpenhoDireto(
        orgao=orgao, credor_documento=doc, credor_nome="EMPRESA FICTICIA LTDA", valor=valor,
        data=date(2025, 3, 10), modalidade=mod, elemento=elem, historico=hist, empenho="1-2025",
        ano=2025,
    )  # fmt: skip


def test_orgao_no_tce():
    assert orgao_no_tce("MUNICIPIO DE TESTE") == "prefeitura"
    assert orgao_no_tce("Câmara Municipal de Teste") == "camara"
    assert orgao_no_tce("FUNDO MUNICIPAL DE SAUDE") is None


def test_credores_tira_piso_lei_antiga_e_despesas_que_nao_sao_contratacao():
    es = [
        _emp("00000000000100", 150_000.0),  # abaixo do piso
        _emp("00000000000200", 900_000.0, hist="Contratação com fulcro na Lei 8.666/93"),
        _emp("00000000000300", 900_000.0, elem="33903981 - SERVIÇOS BANCÁRIOS"),
        _emp("00000000000400", 400_000.0),
        _emp("00000000000400", 350_000.0),
        _emp("00000000000500", 800_000.0, orgao="CÂMARA MUNICIPAL DE TESTE"),
    ]
    lista, lei_antiga = credores(es, "prefeitura")
    assert [(c.documento, c.total) for c in lista] == [("00000000000400", 750_000.0)]
    assert lei_antiga == 1


def test_alerta_so_para_quem_nao_esta_no_pncp():
    lista, _ = credores([_emp("00000000000400"), _emp("00000000000600", 6_000_000.0)], "prefeitura")
    lista[0].no_pncp, lista[1].no_pncp = 0, 3
    [a] = contratacao_direta_sem_pncp(lista, cidade="Teste", ano=2025, orgao="MUNICIPIO DE TESTE")
    assert a.severidade == Severidade.ALTA  # R$ 6 milhões sem registro
    assert a.fornecedores == []  # a falha é do órgão
    assert a.evidencias["cnpj_contratado"] == "00000000000600"


def test_processo_antigo_cai_para_baixa():
    lista, _ = credores([_emp(hist="Processo PMT.2022.000123-45 limpeza")], "prefeitura")
    lista[0].no_pncp = 0
    [a] = contratacao_direta_sem_pncp(lista, cidade="Teste", ano=2025, orgao="MUNICIPIO DE TESTE")
    assert a.severidade == Severidade.BAIXA and a.evidencias["processo_antigo"]
    lista, _ = credores([_emp(hist="Processo PMT.2025.000123-45")], "prefeitura")
    lista[0].no_pncp = 0
    [a] = contratacao_direta_sem_pncp(lista, cidade="Teste", ano=2025, orgao="MUNICIPIO DE TESTE")
    assert a.severidade == Severidade.MEDIA


def test_nao_procurado_nao_vira_alerta():
    lista, _ = credores([_emp()], "prefeitura")
    assert contratacao_direta_sem_pncp(lista, cidade="T", ano=2025, orgao="M") == []


# ---------------------------------------------------------------- coleta


class _TCEFalso:
    def __init__(self, empenhos=(), ano=2025, erro=None):
        self._e, self._ano, self._erro = list(empenhos), ano, erro

    async def ano_disponivel(self, anos):
        if self._erro:
            raise self._erro
        return self._ano

    async def empenhos(self, codigo, ano):
        return self._e


class _BuscaFalsa:
    def __init__(self, achados):
        self.achados, self.pedidos = achados, []

    async def contratos_do_fornecedor(self, cnpj, codigo):
        self.pedidos.append(cnpj)
        if cnpj not in self.achados:
            raise ErroFonte("fora do ar")
        return self.achados[cnpj]


def _coleta(contrato, uf="SP", municipio="Teste", orgao="MUNICIPIO DE TESTE", **kw):
    c = contrato(orgao_esfera="M", uf=uf, municipio=municipio, codigo_ibge="3500002",
                 orgao_nome=orgao, **kw)  # fmt: skip
    return Coleta("00000000000191", [c], {}, [])


async def test_coleta_procura_no_pncp_e_conta_falhas(contrato):
    coleta = _coleta(contrato)
    tce = _TCEFalso([_emp("00000000000400"), _emp("00000000000600"), _emp("11222333000181")])
    busca = _BuscaFalsa({"00000000000400": []})  # o 600 falha na busca
    await coletar_diretas(coleta, tce, busca, date(2025, 1, 1), date(2025, 12, 31))
    d = coleta.diretas
    assert sorted(busca.pedidos) == ["00000000000400", "00000000000600"]  # o 1122... já é do órgão
    por_doc = {c.documento: c.no_pncp for c in d.credores}
    assert por_doc == {"00000000000400": 0, "00000000000600": None, "11222333000181": 1}
    assert d.nao_procurados == 1 and "1 não puderam ser procurados" in d.resumo()


async def test_coleta_fora_de_sp_nao_roda(contrato):
    coleta = _coleta(contrato, uf="MG")
    await coletar_diretas(
        coleta, _TCEFalso(), _BuscaFalsa({}), date(2025, 1, 1), date(2025, 12, 31)
    )
    assert coleta.diretas is None


async def test_capital_e_orgao_sem_nome_casavel_avisam(contrato):
    coleta = _coleta(contrato, municipio="São Paulo")
    await coletar_diretas(
        coleta, _TCEFalso(), _BuscaFalsa({}), date(2025, 1, 1), date(2025, 12, 31)
    )
    assert "TCM-SP" in coleta.diretas.resumo()
    coleta = _coleta(contrato, orgao="FUNDO MUNICIPAL DE SAUDE DE TESTE")
    await coletar_diretas(
        coleta, _TCEFalso(), _BuscaFalsa({}), date(2025, 1, 1), date(2025, 12, 31)
    )
    assert "só para prefeitura e câmara" in coleta.diretas.resumo()


async def test_ano_nao_publicado_usa_o_mais_recente_e_avisa(contrato):
    coleta = _coleta(contrato)
    await coletar_diretas(
        coleta, _TCEFalso(ano=2025), _BuscaFalsa({}), date(2026, 1, 1), date(2026, 6, 30)
    )
    assert coleta.diretas.fora_do_ano and "o ano mais recente publicado" in coleta.diretas.resumo()


async def test_falha_do_tce_nao_derruba(contrato):
    coleta = _coleta(contrato)
    tce = _TCEFalso(erro=ErroFonte("fora do ar"))
    await coletar_diretas(coleta, tce, _BuscaFalsa({}), date(2025, 1, 1), date(2025, 12, 31))
    assert coleta.diretas.ano is None and "não consultadas" in coleta.diretas.resumo()


# ---------------------------------------------------------------- fonte, com zip fictício


async def test_fonte_le_por_partes_e_guarda_no_cache(tmp_path):
    import zipfile

    import httpx
    import respx

    from holofote.fontes.tcesp import URL, DespesasTCESP

    csv = CAB + _linha("3500002", "Empenhado", "11222333000181", "1.000,00")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("despesas-2025.csv", csv.encode("latin-1"))
    dados = buf.getvalue()

    def parte(req: httpx.Request) -> httpx.Response:
        ini, fim = req.headers["Range"].removeprefix("bytes=").split("-")
        return httpx.Response(206, content=dados[int(ini) : int(fim) + 1])

    with respx.mock:
        respx.head(URL.format(ano=2026)).respond(404)
        respx.head(URL.format(ano=2025)).respond(200, headers={"content-length": str(len(dados))})
        respx.get(URL.format(ano=2025)).mock(side_effect=parte)
        fonte = DespesasTCESP(pasta=tmp_path)
        assert await fonte.ano_disponivel([2026]) == 2025
        [e] = await fonte.empenhos("3500002", 2025)
        assert e.valor == 1000.0
    # sem rede: vem do cache
    assert len(await DespesasTCESP(pasta=tmp_path).empenhos("3500002", 2025)) == 1
