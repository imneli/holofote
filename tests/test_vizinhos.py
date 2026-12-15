"""Cidades vizinhas: região geográfica do IBGE, população e escolha para a análise regional.

Municípios e órgãos fictícios; respostas no formato real da API do IBGE.
"""

from datetime import date

import httpx
import pytest
import respx

from holofote import cli
from holofote.fontes import IBGE
from holofote.localizar import ErroMunicipio, cidades_vizinhas, escolher_vizinhas
from holofote.modelos import Municipio, RegiaoGeografica

LOCALIDADES = "https://servicodados.ibge.gov.br/api/v1/localidades"
POPULACAO = "https://servicodados.ibge.gov.br/api/v3/agregados/6579/periodos/-1/variaveis/9324"
PNCP_CONTRATACOES = "https://pncp.gov.br/api/consulta/v1/contratacoes/publicacao"

IMEDIATA = {
    "id": 319001,
    "nome": "Vila Serena",
    "regiao-intermediaria": {
        "id": 3190,
        "nome": "Vale Fictício",
        "UF": {"sigla": "MG", "regiao": {"nome": "Sudeste"}},
    },
}


def _mun(codigo: int, nome: str, imediata: dict = IMEDIATA) -> dict:
    uf = imediata["regiao-intermediaria"]["UF"]
    return {
        "id": codigo,
        "nome": nome,
        "microrregiao": {"id": 31999, "nome": "X", "mesorregiao": {"UF": uf}},
        "regiao-imediata": imediata,
    }


REGIAO = [
    _mun(3100001, "Vila Serena"),
    _mun(3100002, "Água Clara de Minas"),
    _mun(3100003, "Pedra Alta"),
    _mun(3100004, "Bom Retiro"),
]


def _populacao(valores: dict[int, str]) -> list[dict]:
    series = [
        {"localidade": {"id": str(k), "nivel": {"id": "N6"}}, "serie": {"2026": v}}
        for k, v in valores.items()
    ]
    return [{"id": "9324", "resultados": [{"classificacoes": [], "series": series}]}]


def _mockar_ibge(populacao: dict[int, str] | None = None) -> None:
    respx.get(f"{LOCALIDADES}/estados/MG/municipios").respond(200, json=REGIAO)
    respx.get(f"{LOCALIDADES}/municipios/3100001").respond(200, json=REGIAO[0])
    respx.get(f"{LOCALIDADES}/regioes-imediatas/319001/municipios").respond(200, json=REGIAO)
    respx.get(f"{LOCALIDADES}/regioes-intermediarias/3190/municipios").respond(
        200, json=[*REGIAO, _mun(3100005, "Lagoa Longe")]
    )
    if populacao is not None:
        respx.get(POPULACAO).respond(200, json=_populacao(populacao))


POP = {3100001: "500000", 3100002: "8000", 3100003: "90000", 3100004: "-"}


@respx.mock
async def test_regiao_do_municipio_nos_dois_niveis():
    _mockar_ibge()
    ibge = IBGE()
    imediata = await ibge.regiao_do_municipio("3100001")
    assert (imediata.codigo, imediata.nome, imediata.nivel) == ("319001", "Vila Serena", "imediata")
    inter = await ibge.regiao_do_municipio("3100001", "intermediaria")
    assert (inter.codigo, inter.nome) == ("3190", "Vale Fictício")
    with pytest.raises(ValueError, match="Nível"):
        await ibge.regiao_do_municipio("3100001", "microrregiao")


@respx.mock
async def test_municipio_inexistente_no_ibge():
    respx.get(f"{LOCALIDADES}/municipios/9999999").respond(200, json=[])  # a API devolve []
    with pytest.raises(ValueError, match="não informou a região"):
        await IBGE().regiao_do_municipio("9999999")


@respx.mock
async def test_populacao_numa_chamada_ignora_valor_sem_numero():
    rota = respx.get(POPULACAO).respond(200, json=_populacao(POP))
    pop = await IBGE().populacao(["3100003", "3100001", "3100002", "3100004"])
    assert pop == {"3100001": 500000, "3100002": 8000, "3100003": 90000}
    assert rota.calls.last.request.url.params["localidades"] == (
        "N6[3100001,3100002,3100003,3100004]"
    )


@respx.mock
async def test_vizinhas_sem_acento_e_com_uf_das_mais_populosas():
    _mockar_ibge(POP)
    viz = await cidades_vizinhas("vila serena/mg")
    assert viz.municipio.nome == "Vila Serena" and viz.municipio.populacao == 500000
    assert viz.regiao == RegiaoGeografica(codigo="319001", nome="Vila Serena", nivel="imediata")
    # a própria cidade não é vizinha dela; sem população vai para o fim
    assert [(m.nome, m.populacao) for m in viz.vizinhas] == [
        ("Pedra Alta", 90000),
        ("Água Clara de Minas", 8000),
        ("Bom Retiro", None),
    ]


@respx.mock
async def test_vizinhas_no_nivel_intermediario():
    _mockar_ibge(POP)
    viz = await cidades_vizinhas("Vila Serena MG", "intermediaria")
    assert viz.regiao.nivel == "intermediaria" and len(viz.vizinhas) == 4


@respx.mock
async def test_regiao_so_com_a_propria_cidade():
    df = {
        "id": 530001,
        "nome": "Distrito Federal",
        "regiao-intermediaria": {
            "id": 5301,
            "nome": "Distrito Federal",
            "UF": {"sigla": "DF", "regiao": {"nome": "Centro-Oeste"}},
        },
    }
    brasilia = _mun(5300108, "Brasília", df)
    respx.get(f"{LOCALIDADES}/estados/DF/municipios").respond(200, json=[brasilia])
    respx.get(f"{LOCALIDADES}/municipios/5300108").respond(200, json=brasilia)
    respx.get(f"{LOCALIDADES}/regioes-imediatas/530001/municipios").respond(200, json=[brasilia])
    respx.get(POPULACAO).respond(200, json=_populacao({5300108: "3000000"}))
    viz = await cidades_vizinhas("Brasilia DF")
    assert viz.municipio.nome == "Brasília" and viz.vizinhas == []


@respx.mock
async def test_sem_populacao_fica_em_ordem_alfabetica(monkeypatch):
    async def sem_espera(_s):
        return None

    monkeypatch.setattr("holofote.http.asyncio.sleep", sem_espera)
    _mockar_ibge()
    respx.get(POPULACAO).respond(500)
    viz = await cidades_vizinhas("Vila Serena MG")
    assert [m.nome for m in viz.vizinhas] == ["Água Clara de Minas", "Bom Retiro", "Pedra Alta"]
    assert all(m.populacao is None for m in viz.vizinhas)


def _contratacao(cnpj: str, nome: str, ibge: str) -> dict:
    return {
        "orgaoEntidade": {"cnpj": cnpj, "razaoSocial": nome, "esferaId": "M", "poderId": "E"},
        "unidadeOrgao": {"codigoIbge": ibge},
    }


# Pedra Alta publica pela prefeitura; Água Clara só pela câmara; Bom Retiro, prefeitura.
ORGAOS_PNCP = {
    "3100003": [_contratacao("00000000000300", "MUNICIPIO DE PEDRA ALTA", "3100003")],
    "3100002": [_contratacao("00000000000200", "CAMARA MUNICIPAL DE AGUA CLARA", "3100002")],
    "3100004": [_contratacao("00000000000400", "PREFEITURA MUNICIPAL DE BOM RETIRO", "3100004")],
}


SEDE = {"3100001": [_contratacao("00000000000100", "MUNICIPIO DE VILA SERENA", "3100001")]}


def _pncp(orgaos: dict[str, list[dict]] = ORGAOS_PNCP):
    def responder(request: httpx.Request) -> httpx.Response:
        p = request.url.params
        dados = orgaos.get(p["codigoMunicipioIbge"], [])
        if p["codigoModalidadeContratacao"] != "6" or not dados:
            return httpx.Response(204)
        return httpx.Response(200, json={"data": dados, "totalPaginas": 1})

    return responder


@respx.mock
async def test_escolha_pula_quem_nao_tem_prefeitura_e_respeita_o_limite():
    _mockar_ibge(POP)
    rota = respx.get(PNCP_CONTRATACOES).mock(side_effect=_pncp())
    sede = Municipio(codigo_ibge="3100001", nome="Vila Serena", uf="MG")
    escolha = await escolher_vizinhas([sede], "imediata", 1, date(2026, 9, 1), date(2026, 11, 30))
    assert [m.nome for m, _ in escolha.incluidas] == ["Pedra Alta"]
    assert escolha.sem_orgao_no_pncp == []
    assert [m.nome for m in escolha.fora_do_limite] == ["Água Clara de Minas", "Bom Retiro"]
    # o limite poupa o PNCP: quem ficou de fora nem é consultado
    assert {c.request.url.params["codigoMunicipioIbge"] for c in rota.calls} == {"3100003"}

    escolha = await escolher_vizinhas([sede], "imediata", 2, date(2026, 9, 1), date(2026, 11, 30))
    assert [m.nome for m, _ in escolha.incluidas] == ["Pedra Alta", "Bom Retiro"]
    assert [m.nome for m in escolha.sem_orgao_no_pncp] == ["Água Clara de Minas"]
    assert escolha.fora_do_limite == []

    # na cidade inteira, a câmara basta
    escolha = await escolher_vizinhas(
        [sede], "imediata", 2, date(2026, 9, 1), date(2026, 11, 30), so_prefeitura=False
    )
    assert [m.nome for m, _ in escolha.incluidas] == ["Pedra Alta", "Água Clara de Minas"]


@respx.mock
async def test_escolha_nao_repete_cidade_ja_listada():
    _mockar_ibge(POP)
    respx.get(f"{LOCALIDADES}/municipios/3100003").respond(200, json=REGIAO[2])
    respx.get(PNCP_CONTRATACOES).mock(side_effect=_pncp())
    listadas = [
        Municipio(codigo_ibge="3100001", nome="Vila Serena", uf="MG"),
        Municipio(codigo_ibge="3100003", nome="Pedra Alta", uf="MG"),
    ]
    escolha = await escolher_vizinhas(listadas, "imediata", 5, date(2026, 9, 1), date(2026, 11, 30))
    assert len(escolha.regioes) == 2
    assert [m.nome for m, _ in escolha.incluidas] == ["Bom Retiro"]


@respx.mock
def test_cli_vizinhos(monkeypatch, capsys):
    _mockar_ibge(POP)
    monkeypatch.setattr("sys.argv", ["holofote", "vizinhos", "Vila Serena MG"])
    cli.main()
    saida = capsys.readouterr().out
    assert "imediata de Vila Serena" in saida and "4 cidades" in saida
    assert "⭐ Vila Serena (MG), 500.000 hab." in saida
    assert saida.index("Pedra Alta") < saida.index("Água Clara")
    assert "população n/d" in saida  # Bom Retiro
    assert '--municipios "Vila Serena MG" --vizinhos' in saida


@respx.mock
def test_cli_rede_com_vizinhos_avisa_quem_entrou_e_quem_ficou_de_fora(monkeypatch, capsys):
    _mockar_ibge(POP)
    respx.get(PNCP_CONTRATACOES).mock(side_effect=_pncp(ORGAOS_PNCP | SEDE))
    cnpjs = cli.asyncio.run(
        cli._cnpjs_das_cidades(
            ["Vila Serena MG"],
            date(2026, 9, 1),
            date(2026, 11, 30),
            False,
            vizinhos="imediata",
            max_vizinhos=1,
        )
    )
    assert cnpjs == ["00000000000100", "00000000000300"]
    err = capsys.readouterr().err
    assert "região imediata de Vila Serena, com 3 cidades vizinhas" in err
    assert "entram: Pedra Alta (MG)" in err
    assert "de fora pelo limite de 1" in err and "Bom Retiro (MG)" in err


@respx.mock
async def test_cli_cidade_sem_vizinhas_explica_o_que_fazer():
    _mockar_ibge(POP)
    respx.get(f"{LOCALIDADES}/regioes-imediatas/319001/municipios").respond(200, json=REGIAO[:1])
    respx.get(PNCP_CONTRATACOES).mock(side_effect=_pncp(ORGAOS_PNCP | SEDE))
    with pytest.raises(ErroMunicipio, match="intermediaria"):
        await cli._cnpjs_das_cidades(
            ["Vila Serena MG"], date(2026, 9, 1), date(2026, 11, 30), False, "imediata"
        )


def test_cli_vizinhos_exige_municipios(monkeypatch, capsys):
    monkeypatch.setattr(
        "sys.argv", ["holofote", "rede", "1", "2", "--vizinhos", "--de", "2026-01-01", "--ate",
                     "2026-01-31"]
    )  # fmt: skip
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert e.value.code == 2 and "--vizinhos precisa de --municipios" in capsys.readouterr().err


def test_cli_nivel_dos_vizinhos():
    args = cli._parser().parse_args(
        ["rede", "--municipios", "X MG", "--vizinhos", "--de", "2026-01-01", "--ate", "2026-01-31"]
    )
    assert args.vizinhos == "imediata" and args.max_vizinhos == 5
    args = cli._parser().parse_args(
        ["rede", "--municipios", "X MG", "--vizinhos", "intermediaria", "--max-vizinhos", "3",
         "--de", "2026-01-01", "--ate", "2026-01-31"]
    )  # fmt: skip
    assert args.vizinhos == "intermediaria" and args.max_vizinhos == 3
    sem = cli._parser().parse_args(
        ["rede", "--municipios", "X MG", "--de", "2026-01-01", "--ate", "2026-01-31"]
    )
    assert sem.vizinhos is None
