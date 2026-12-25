"""Orquestração da análise: o que é consultado, o que roda junto e o que vira aviso."""

import asyncio
import zipfile
from datetime import date

import httpx
import pytest
import respx

from holofote.http import ErroFonte
from holofote.radar import analisar_orgao
from holofote.radar.analise import coletar, juntas
from holofote.radar.regras import REGRAS, REGRAS_CADASTRAIS, precisa_cadastro
from holofote.relatorio_html import gerar_html

ORGAO = "00000000000191"
URL_CONTRATOS = "https://pncp.gov.br/api/consulta/v1/contratos"


def _item(n: int, valor: float, doc: str = "11222333000181", publicado="2026-03-11") -> dict:
    return {
        "anoContrato": 2026,
        "categoriaProcesso": {"id": 2, "nome": "Compras"},
        "dataAssinatura": "2026-03-10",
        "dataPublicacaoPncp": publicado,
        "niFornecedor": doc,
        "nomeRazaoSocialFornecedor": f"FORNECEDOR {doc[:4]} LTDA",
        "numeroControlePNCP": f"{ORGAO}-2-{n:06d}/2026",
        "objetoContrato": "Aquisição de material de escritório",
        "orgaoEntidade": {"cnpj": ORGAO, "razaoSocial": "PREFEITURA DE EXEMPLO"},
        "sequencialContrato": n,
        "tipoPessoa": "PJ",
        "unidadeOrgao": {"codigoIbge": "9999999", "municipioNome": "Exemplo", "ufSigla": "MG"},
        "valorGlobal": valor,
        "valorInicial": valor,
    }


def _contratos() -> list[dict]:
    # 9 contratos de valor parecido e um muito acima: dispara valor_atipico
    itens = [_item(n, 1_000.0 + n) for n in range(1, 10)]
    return [*itens, _item(10, 900_000.0, doc="44555666000181")]


def test_regras_cadastrais_declaradas():
    cadastrais = {
        "empresa_recente",
        "capital_incompativel",
        "mei_acima_do_limite",
        "situacao_irregular",
        "socio_recente",
        "socios_em_comum",
        "contato_em_comum",
        "rede_entre_orgaos",
    }
    assert REGRAS_CADASTRAIS & set(REGRAS) == cadastrais
    assert "cnae_incompativel" in REGRAS_CADASTRAIS  # regra de IA, lê o CNAE
    assert not precisa_cadastro(["valor_atipico", "fracionamento", "empresa_punida"])
    assert precisa_cadastro(["valor_atipico", "socios_em_comum"])
    assert precisa_cadastro(None) and precisa_cadastro([])


@respx.mock  # rota não registrada = falha: qualquer chamada à BrasilAPI derruba o teste
async def test_regras_sem_cadastro_nao_consultam_a_receita():
    respx.get(URL_CONTRATOS).respond(200, json={"data": _contratos(), "totalPaginas": 1})
    rel = await analisar_orgao(ORGAO, date(2026, 3, 1), date(2026, 3, 31), regras=["valor_atipico"])
    assert not any("brasilapi" in str(c.request.url) for c in respx.calls)
    assert [a.regra for a in rel.alertas] == ["valor_atipico"]
    assert rel.cadastro_consultado is False and rel.cnpjs_nao_verificados == []
    # ranking e grafo seguem com o que há: o nome vem do contrato
    assert rel.ranking[0].nome == "FORNECEDOR 4455 LTDA"
    assert rel.grafo.nos == []  # ligações (sócio, telefone, endereço) vêm do cadastro
    assert "cadastro da Receita não consultado" in gerar_html(rel)


@respx.mock
async def test_regra_cadastral_consulta_a_receita():
    respx.get(URL_CONTRATOS).respond(200, json={"data": _contratos(), "totalPaginas": 1})
    receita = respx.get(url__startswith="https://brasilapi.com.br/api/cnpj/v1/").respond(404)
    rel = await analisar_orgao(
        ORGAO, date(2026, 3, 1), date(2026, 3, 31), regras=["valor_atipico", "empresa_recente"]
    )
    assert receita.call_count == 2  # os dois fornecedores
    assert rel.cadastro_consultado is True


class _PNCPContando:
    """Só contratos; registra quantas etapas do PNCP estão rodando ao mesmo tempo."""

    def __init__(self, contratos):
        self._contratos = contratos
        self.ativas = self.maximo = 0

    async def contratos(self, ini, fim, *, cnpj_orgao=None, limite=None, pela_atualizacao=False):
        self.ativas += 1
        self.maximo = max(self.maximo, self.ativas)
        await asyncio.sleep(0.01)
        self.ativas -= 1
        for c in self._contratos:
            yield c

    async def _etapa(self):
        self.ativas += 1
        self.maximo = max(self.maximo, self.ativas)
        await asyncio.sleep(0.01)
        self.ativas -= 1

    async def com_modalidades(self, contratos, ids):
        await self._etapa()
        return contratos

    async def termos_dos_contratos(self, ids):
        await self._etapa()
        return {}, []


class _CNPJLento:
    def __init__(self):
        self.inicio: float | None = None

    async def varias(self, cnpjs):
        self.inicio = asyncio.get_running_loop().time()
        await asyncio.sleep(0.05)
        return {}, []


class _SancoesQueCaem:
    data_lista = None

    async def das_empresas(self, docs):
        raise zipfile.BadZipFile("arquivo truncado")


async def test_fontes_rodam_juntas_e_opcional_que_cai_vira_aviso(contrato, tmp_path):
    cs = [
        contrato(valor_global=50_000.0 + i, compra_id=f"{ORGAO}-1-{i:06d}/2024") for i in range(3)
    ]
    pncp, cnpj = _PNCPContando(cs), _CNPJLento()
    avisos: list[str] = []
    coleta = await coletar(
        ORGAO,
        date(2024, 6, 1),
        date(2024, 6, 30),
        pncp=pncp,
        cnpj=cnpj,
        sancoes=_SancoesQueCaem(),
        avisar=avisos.append,
    )
    assert pncp.maximo == 1  # uma etapa do PNCP por vez
    assert len(coleta.contratos) == 3 and coleta.lista_sancoes is None
    assert any("indisponível" in a and "punidas" in a for a in avisos)


async def test_erro_da_fonte_principal_sobe_sem_exception_group():
    async def cai():
        raise ErroFonte("PNCP fora do ar")

    async def lenta():
        await asyncio.sleep(1)

    with pytest.raises(ErroFonte, match="fora do ar"):
        await juntas(cai(), lenta())


@respx.mock
async def test_paginas_de_contratos_pedidas_juntas_e_na_ordem():
    from holofote.fontes import PNCP

    def responder(request: httpx.Request) -> httpx.Response:
        pagina = int(request.url.params["pagina"])
        ini = request.url.params["dataInicial"]
        n = int(ini[4:6]) * 10 + pagina  # mês da janela e página
        item = _item(n, 1.0, publicado=f"{ini[:4]}-{ini[4:6]}-15")
        return httpx.Response(200, json={"data": [item], "totalPaginas": 2})

    respx.get(URL_CONTRATOS).mock(side_effect=responder)
    ids = [c.id async for c in PNCP().contratos(date(2026, 1, 1), date(2026, 2, 28))]
    assert [int(i.split("-")[2].split("/")[0]) for i in ids] == [11, 12, 21, 22]
    assert len(respx.calls) == 4


class _SancoesVazias:
    data_lista = date(2024, 6, 30)

    async def das_empresas(self, docs):
        return {}


async def test_regiao_coleta_orgaos_juntos_na_ordem_pedida(contrato):
    from holofote.radar.regional import analisar_regiao

    class PNCPPorOrgao(_PNCPContando):
        async def contratos(self, ini, fim, *, cnpj_orgao=None, **kw):
            async for c in super().contratos(ini, fim):
                yield c.model_copy(update={"orgao_cnpj": cnpj_orgao, "orgao_nome": cnpj_orgao})

    orgaos = ["01000000000101", "02000000000102", "03000000000103"]
    pncp = PNCPPorOrgao([contrato()])
    avisos: list[str] = []
    reg = await analisar_regiao(
        orgaos,
        date(2024, 6, 1),
        date(2024, 6, 30),
        pncp=pncp,
        cnpj=_CNPJLento(),
        sancoes=_SancoesVazias(),
        progresso=avisos.append,
    )
    assert [o.cnpj for o in reg.orgaos] == orgaos
    assert pncp.maximo == 1  # os órgãos dividem a vez no PNCP
    assert "[2/3] Órgão 02000000000102" in avisos
