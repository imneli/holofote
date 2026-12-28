from datetime import date

import httpx
import pytest
import respx

from holofote.fontes import IBGE, PNCP, ConsultaCNPJ
from holofote.fontes.cnpj import empresa_de_brasilapi
from holofote.fontes.pncp import contrato_de_pncp, janelas
from holofote.http import ClienteHTTP, ErroFonte

# Recorte real (anonimizado) de um item de /v1/contratos do PNCP
PNCP_ITEM = {
    "anoContrato": 2024,
    "categoriaProcesso": {"id": 8, "nome": "Serviços"},
    "dataAssinatura": "2024-10-31",
    "niFornecedor": "11222333000181",
    "nomeRazaoSocialFornecedor": "FORNECEDOR A LTDA",
    "numeroControlePNCP": "44705055000172-2-000010/2024",
    "objetoContrato": " CONTRATAÇÃO DE ARTISTAS ",
    "orgaoEntidade": {"cnpj": "44705055000172", "razaoSocial": "FUNDO MUNICIPAL DE CULTURA"},
    "sequencialContrato": 10,
    "tipoPessoa": "PJ",
    "unidadeOrgao": {
        "codigoIbge": "4203006",
        "codigoUnidade": "0042",
        "municipioNome": "Caçador",
        "nomeUnidade": "FUNDO MUNICIPAL DE CULTURA",
        "ufSigla": "SC",
    },
    "valorGlobal": 15000.0,
    "valorInicial": 15000.0,
}


def test_converte_contrato_pncp():
    c = contrato_de_pncp(PNCP_ITEM)
    assert c.id == "44705055000172-2-000010/2024"
    assert c.objeto == "CONTRATAÇÃO DE ARTISTAS"
    assert c.data_assinatura == date(2024, 10, 31)
    assert c.uf == "SC" and c.municipio == "Caçador"
    assert c.url == "https://pncp.gov.br/app/contratos/44705055000172/2024/10"
    assert c.fornecedor_e_empresa
    assert c.unidade_codigo == "0042" and c.unidade_nome == "FUNDO MUNICIPAL DE CULTURA"


def test_contrato_sem_unidade():
    c = contrato_de_pncp(PNCP_ITEM | {"unidadeOrgao": {"codigoUnidade": " ", "nomeUnidade": ""}})
    assert c.unidade_codigo is None and c.unidade_nome is None


def test_valor_global_zero_cai_para_valor_inicial():
    c = contrato_de_pncp(PNCP_ITEM | {"valorGlobal": 0.0, "valorInicial": 500.0})
    assert c.valor_global == 500.0


def test_janelas_quebra_periodo_longo():
    js = janelas(date(2024, 1, 1), date(2024, 3, 15), dias=31)
    assert js[0] == (date(2024, 1, 1), date(2024, 1, 31))
    assert js[-1][1] == date(2024, 3, 15)
    assert len(js) == 3


def test_janelas_rejeita_periodo_invertido():
    with pytest.raises(ValueError):
        janelas(date(2024, 2, 1), date(2024, 1, 1))


@respx.mock
async def test_pncp_percorre_todas_as_paginas():
    rota = respx.get("https://pncp.gov.br/api/consulta/v1/contratos")
    rota.side_effect = [
        httpx.Response(200, json={"data": [PNCP_ITEM], "totalPaginas": 2}),
        httpx.Response(200, json={"data": [PNCP_ITEM], "totalPaginas": 2}),
    ]
    contratos = [c async for c in PNCP().contratos(date(2024, 10, 1), date(2024, 10, 31))]
    assert len(contratos) == 2
    assert rota.calls[1].request.url.params["pagina"] == "2"


@respx.mock
async def test_pncp_sem_resultados_204():
    respx.get("https://pncp.gov.br/api/consulta/v1/contratos").respond(204)
    assert [c async for c in PNCP().contratos(date(2024, 1, 1), date(2024, 1, 2))] == []


def test_converte_empresa_brasilapi():
    e = empresa_de_brasilapi(
        {
            "cnpj": "11222333000181",
            "razao_social": "EMPRESA X LTDA",
            "data_inicio_atividade": "2024-05-01",
            "capital_social": 10000,
            "cnae_fiscal": 4644301,
            "descricao_situacao_cadastral": "ATIVA",
            "data_exclusao_do_mei": "2023-12-31",
            "complemento": " SALA 101 ",
            "qsa": [
                {
                    "nome_socio": "JOAO",
                    "cnpj_cpf_do_socio": "***123456**",
                    "qualificacao_socio": "Administrador",
                    "codigo_qualificacao_socio": 5,
                    "data_entrada_sociedade": "2023-03-15",
                }
            ],
            "cnaes_secundarios": [{"codigo": 4771701, "descricao": "Farmácia"}],
        }
    )
    sem_secundario = empresa_de_brasilapi(
        {"cnpj": "1", "razao_social": "Y", "cnaes_secundarios": [{"codigo": 0, "descricao": ""}]}
    )
    assert e.cnaes_secundarios == ["4771701 - Farmácia"]
    assert sem_secundario.cnaes_secundarios == []
    assert e.data_inicio_atividade == date(2024, 5, 1)
    assert e.socios[0].chave == "JOAO|***123456**"
    assert e.socios[0].codigo_qualificacao == 5
    assert e.socios[0].data_entrada == date(2023, 3, 15)
    assert e.cnae_codigo == "4644301"
    assert e.data_exclusao_mei == date(2023, 12, 31)
    assert sem_secundario.data_exclusao_mei is None
    assert e.complemento == "SALA 101"
    assert sem_secundario.complemento is None


async def test_cnpj_invalido_nem_chama_a_api():
    with pytest.raises(ValueError, match="inválido"):
        await ConsultaCNPJ().empresa("11.111.111/1111-11")


@respx.mock
async def test_varias_ignora_falhas_individuais():
    respx.get("https://brasilapi.com.br/api/cnpj/v1/11222333000181").respond(
        200, json={"cnpj": "11222333000181", "razao_social": "OK"}
    )
    respx.get("https://brasilapi.com.br/api/cnpj/v1/44555666000181").respond(400)
    emps, falhas = await ConsultaCNPJ().varias(["11.222.333/0001-81", "44555666000181", "lixo"])
    assert list(emps) == ["11222333000181"]
    assert falhas == ["44555666000181"]


@respx.mock
async def test_busca_municipio_ignora_acentos():
    def mun(id_, nome):
        uf = {"sigla": "SP", "regiao": {"nome": "Sudeste"}}
        return {"id": id_, "nome": nome, "microrregiao": {"mesorregiao": {"UF": uf}}}

    respx.get("https://servicodados.ibge.gov.br/api/v1/localidades/estados/SP/municipios").respond(
        200, json=[mun(1, "São Paulo"), mun(2, "São Paulo do Potengi"), mun(3, "Santos")]
    )
    res = await IBGE().buscar_municipio("sao paulo", uf="sp")
    assert [m.nome for m in res] == ["São Paulo", "São Paulo do Potengi"]
    assert res[0].uf == "SP"


@respx.mock
async def test_http_tenta_de_novo_em_erro_temporario(monkeypatch):
    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    rota = respx.get("https://x.test/a")
    rota.side_effect = [httpx.Response(503), httpx.Response(200, json={"ok": True})]
    assert await ClienteHTTP("https://x.test").get_json("/a") == {"ok": True}


@respx.mock
async def test_http_desiste_apos_tentativas(monkeypatch):
    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    respx.get("https://x.test/a").respond(503)
    with pytest.raises(ErroFonte, match="indisponível"):
        await ClienteHTTP("https://x.test", tentativas=2).get_json("/a")


@respx.mock
async def test_http_tenta_de_novo_quando_200_vem_com_json_quebrado(monkeypatch):
    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    rota = respx.get("https://x.test/a")
    rota.side_effect = [
        httpx.Response(200, text="<html>gateway</html>"),
        httpx.Response(200, json={"ok": True}),
    ]
    assert await ClienteHTTP("https://x.test").get_json("/a") == {"ok": True}


@respx.mock
async def test_http_json_quebrado_sempre_vira_erro_de_fonte(monkeypatch):
    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    respx.get("https://x.test/a").respond(200, text='{"cortado": ')
    with pytest.raises(ErroFonte, match="JSON inválido"):
        await ClienteHTTP("https://x.test", tentativas=2).get_json("/a")


@respx.mock
async def test_http_200_sem_corpo_e_sem_dados():
    respx.get("https://x.test/a").respond(200, content=b"")
    assert await ClienteHTTP("https://x.test").get_json("/a") is None


@respx.mock
async def test_http_usa_cache():
    rota = respx.get("https://x.test/a").respond(200, json=[1])
    cli = ClienteHTTP("https://x.test")
    await cli.get_json("/a")
    await cli.get_json("/a")
    assert rota.call_count == 1


@respx.mock
async def test_http_respeita_retry_after(monkeypatch):
    esperas = []

    async def registrar(s):
        esperas.append(s)

    monkeypatch.setattr("holofote.http.asyncio.sleep", registrar)
    rota = respx.get("https://x.test/a")
    rota.side_effect = [
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(200, json=[]),
    ]
    assert await ClienteHTTP("https://x.test").get_json("/a") == []
    # nunca menos que o pedido; um pouco mais (jitter) para vários vigias não voltarem juntos
    assert len(esperas) == 1 and 7.0 <= esperas[0] <= 7.0 * 1.25


@respx.mock
async def test_http_429_tem_paciencia_propria(monkeypatch):
    esperas = []

    async def registrar(s):
        esperas.append(s)

    monkeypatch.setattr("holofote.http.asyncio.sleep", registrar)
    rota = respx.get("https://x.test/a")
    rota.side_effect = [httpx.Response(429)] * 4 + [httpx.Response(200, json=[1])]
    # 4 respostas 429 seguidas não gastam as 2 tentativas normais
    cli = ClienteHTTP("https://x.test", tentativas=2, espera_base=1.0)
    assert await cli.get_json("/a") == [1]
    assert len(esperas) == 4 and esperas == sorted(esperas) and esperas[0] >= 4.0


@respx.mock
async def test_http_429_desiste_depois_do_limite(monkeypatch):
    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    respx.get("https://x.test/a").respond(429)
    with pytest.raises(ErroFonte, match="429"):
        await ClienteHTTP("https://x.test", tentativas=2, tentativas_429=3).get_json("/a")


async def _sem_espera(_):
    return None


@respx.mock
async def test_modalidade_da_compra_preenche_contratos(contrato):
    respx.get("https://pncp.gov.br/api/consulta/v1/orgaos/18431312000115/compras/2023/415").respond(
        200, json={"modalidadeId": 6, "modalidadeNome": "Pregão - Eletrônico"}
    )
    c = contrato(compra_id="18431312000115-1-000415/2023")
    outro = contrato(compra_id="outra")
    [com, sem] = await PNCP().com_modalidades([c, outro], {"18431312000115-1-000415/2023"})
    assert (com.modalidade_id, com.modalidade) == (6, "Pregão - Eletrônico")
    assert sem.modalidade_id is None


@respx.mock
async def test_cache_em_disco_sobrevive_entre_execucoes(tmp_path):
    rota = respx.get("https://x.test/a").respond(200, json={"ok": 1})
    assert await ClienteHTTP("https://x.test", cache_disco=tmp_path).get_json("/a") == {"ok": 1}
    # um cliente novo (nova execução) lê do disco sem chamar a API
    assert await ClienteHTTP("https://x.test", cache_disco=tmp_path).get_json("/a") == {"ok": 1}
    assert rota.call_count == 1


# --- validação no cliente e limites por endpoint (feedback do 429/filtros) ---


def test_limite_de_pagina_por_endpoint():
    from holofote.fontes.pncp import TAMANHO_MAXIMO_PAGINA, limite_pagina

    assert limite_pagina("/v1/contratos") == TAMANHO_MAXIMO_PAGINA["/v1/contratos"] == 500
    assert limite_pagina("/v1/contratacoes/publicacao", 500) == 50  # pedido acima do máximo
    assert limite_pagina("/v1/contratos", 20) == 20


def test_conferir_descarta_outro_orgao_e_fora_do_periodo(caplog):
    from holofote.fontes.pncp import conferir

    item = PNCP_ITEM | {"dataPublicacaoPncp": "2024-10-15T10:00:00"}
    certo = contrato_de_pncp(item)
    outro_orgao = contrato_de_pncp(
        item | {"orgaoEntidade": item["orgaoEntidade"] | {"cnpj": "11222333000181"}}
    )
    fora = contrato_de_pncp(item | {"dataPublicacaoPncp": "2023-01-10T10:00:00"})
    ini, fim = date(2024, 10, 1), date(2024, 10, 31)
    with caplog.at_level("WARNING", logger="holofote.pncp"):
        r = conferir(
            [certo, outro_orgao, fora],
            ini,
            fim,
            cnpj_orgao=certo.orgao_cnpj,
            pela_atualizacao=False,
        )
    assert r == [certo]
    assert "2 contrato(s) fora do filtro" in caplog.text


@respx.mock
async def test_pela_atualizacao_usa_o_endpoint_de_atualizacao():
    rota = respx.get("https://pncp.gov.br/api/consulta/v1/contratos/atualizacao").respond(
        200, json={"data": [], "totalPaginas": 1}
    )
    _, total = await PNCP().pagina_contratos(
        date(2024, 10, 1), date(2024, 10, 31), pela_atualizacao=True
    )
    assert total == 1 and rota.called
    assert rota.calls[0].request.url.params["tamanhoPagina"] == "500"


@respx.mock
async def test_http_repete_status_extra_so_quando_pedido(monkeypatch):
    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    rota = respx.get("https://x.test/a")
    rota.side_effect = [httpx.Response(403), httpx.Response(200, json={"ok": True})]
    cliente = ClienteHTTP("https://x.test", repetir_tambem=frozenset({403}))
    assert await cliente.get_json("/a") == {"ok": True}

    respx.get("https://x.test/b").respond(403)
    with pytest.raises(ErroFonte):
        await ClienteHTTP("https://x.test").get_json("/b")


def test_ibge_trata_403_como_passageiro():
    from holofote.fontes.ibge import IBGE

    assert 403 in IBGE().http._retentaveis


@respx.mock
async def test_http_usa_copia_vencida_quando_a_fonte_cai(monkeypatch, tmp_path):
    import os

    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    rota = respx.get("https://x.test/a").respond(200, json={"v": 1})
    c = ClienteHTTP(
        "https://x.test", cache_disco=tmp_path, cache_ttl=1, usar_vencido_se_falhar=True
    )
    assert await c.get_json("/a") == {"v": 1}
    for arq in tmp_path.iterdir():  # envelhece a cópia em disco
        os.utime(arq, (0, 0))
    rota.respond(403)
    c2 = ClienteHTTP(
        "https://x.test", cache_disco=tmp_path, cache_ttl=1, usar_vencido_se_falhar=True
    )
    assert await c2.get_json("/a") == {"v": 1}
    c3 = ClienteHTTP("https://x.test", cache_disco=tmp_path, cache_ttl=1)
    with pytest.raises(ErroFonte):
        await c3.get_json("/a")


@respx.mock
async def test_ibge_cai_para_a_lista_do_pacote(monkeypatch):
    from holofote.fontes.ibge import IBGE, municipios_embutidos

    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    respx.get(url__regex=r".*/estados/SP/municipios").respond(403)
    sp = await IBGE().municipios("sp")
    assert len(sp) > 600 and all(m.uf == "SP" for m in sp)
    assert any(m.nome == "São Paulo" and m.codigo_ibge == "3550308" for m in sp)
    assert len(municipios_embutidos()) > 5500


@respx.mock
async def test_pedido_igual_em_andamento_vai_a_rede_uma_vez():
    import asyncio

    rota = respx.get("https://brasilapi.com.br/api/cnpj/v1/11222333000181").respond(
        200, json={"cnpj": "11222333000181", "razao_social": "EMPRESA A LTDA"}
    )
    consulta = ConsultaCNPJ()
    a, b = await asyncio.gather(
        consulta.empresa("11222333000181"), consulta.empresa("11222333000181")
    )
    assert a == b and a.razao_social == "EMPRESA A LTDA"
    assert rota.call_count == 1


@respx.mock
async def test_timeout_diz_endereco_e_tipo_do_erro(monkeypatch):
    import httpx

    monkeypatch.setattr("holofote.http.asyncio.sleep", _sem_espera)
    respx.get("https://x.test/lento").mock(side_effect=httpx.ReadTimeout(""))
    with pytest.raises(ErroFonte) as e:
        await ClienteHTTP("https://x.test").get_json("/lento")
    assert "https://x.test/lento" in str(e.value) and "ReadTimeout" in str(e.value)


async def test_falha_de_rede_espera_mais_que_erro_http(monkeypatch):
    import asyncio as aio

    import httpx
    import respx

    from holofote.http import ClienteHTTP

    esperas: list[float] = []

    async def dorme(s):
        esperas.append(s)

    monkeypatch.setattr(aio, "sleep", dorme)
    with respx.mock(base_url="https://x.test") as m:
        m.get("/lento").mock(side_effect=[httpx.ReadTimeout("t"), httpx.Response(200, json={})])
        m.get("/erro").mock(side_effect=[httpx.Response(503), httpx.Response(200, json={})])
        cli = ClienteHTTP("https://x.test", espera_base=0.5)
        assert await cli.get_json("/lento") == {}
        rede = esperas.pop()
        assert await cli.get_json("/erro") == {}
        http = esperas.pop()
    assert http == 0.5 and 5.0 <= rede <= 6.25
