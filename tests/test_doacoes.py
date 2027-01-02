"""Regra socio_doou_a_eleito e a fonte de doações do TSE (dados fictícios)."""

from __future__ import annotations

import gzip
import io
import json
import zipfile
from datetime import date

import httpx
import pytest
import respx

from holofote.fontes.tse import (
    ZIP_CANDIDATOS,
    ZIP_RECEITAS,
    Doacao,
    DoacoesTSE,
    chave_pessoa,
    eleicao_do_mandato,
    ler_doacoes,
    ler_eleitos,
)
from holofote.http import ErroFonte
from holofote.modelos import Severidade
from holofote.radar.coleta.doacoes import coletar_doacoes
from holofote.radar.coleta.modelo import Coleta
from holofote.radar.doacoes import socio_doou_a_eleito

CAND = (
    '"SQ_CANDIDATO";"NM_UE";"DS_CARGO";"NM_CANDIDATO";"SG_PARTIDO";"DS_SIT_TOT_TURNO"\n'
    '"1";"VILA TESTE";"PREFEITO";"PREFEITA FICTICIA";"PFA";"ELEITO"\n'
    '"2";"VILA TESTE";"VEREADOR";"VEREADOR FICTICIO";"PFB";"ELEITO POR QP"\n'
    '"3";"VILA TESTE";"VEREADOR";"PERDEDOR FICTICIO";"PFC";"NÃO ELEITO"\n'
    '"4";"OUTRA CIDADE";"PREFEITO";"PREFEITO DE LA";"PFA";"ELEITO"\n'
)
REC = (
    '"SQ_CANDIDATO";"NM_UE";"DS_ORIGEM_RECEITA";"NR_CPF_CNPJ_DOADOR";"NM_DOADOR";'
    '"NM_DOADOR_RFB";"VR_RECEITA";"DT_RECEITA"\n'
    '"1";"VILA TESTE";"Recursos de pessoas físicas";"00012345600";"Maria";"MARIA SOCIA FICTICIA";'
    '"5000,00";"15/09/2024"\n'
    '"2";"VILA TESTE";"Recursos de pessoas físicas";"00099999900";"JOAO";"JOAO FICTICIO";'
    '"300,50";"20/09/2024"\n'
    '"3";"VILA TESTE";"Recursos de pessoas físicas";"00012345600";"MARIA";"MARIA SOCIA FICTICIA";'
    '"900,00";"20/09/2024"\n'
    '"1";"VILA TESTE";"Recursos de partido político";"00000000000100";"PARTIDO";"PARTIDO";'
    '"10000,00";"01/09/2024"\n'
    '"4";"OUTRA CIDADE";"Recursos de pessoas físicas";"00012345600";"MARIA";"MARIA SOCIA FICTICIA";'
    '"100,00";"01/09/2024"\n'
)


def _doacao(cargo="Prefeito", meio="123456", valor=5000.0, **kw) -> Doacao:
    base = dict(
        doador="MARIA SOCIA FICTICIA",
        doador_meio_cpf=meio,
        candidato="PREFEITA FICTICIA",
        cargo=cargo,
        partido="PFA",
        valor=valor,
        data=date(2024, 9, 15),
        municipio="VILA TESTE",
        uf="ZZ",
        eleicao=2024,
    )
    return Doacao(**(base | kw))


def test_eleicao_do_mandato():
    assert eleicao_do_mandato(date(2025, 1, 1)) == 2024
    assert eleicao_do_mandato(date(2028, 12, 31)) == 2024
    assert eleicao_do_mandato(date(2024, 12, 31)) == 2020
    assert eleicao_do_mandato(date(2021, 3, 1)) == 2020


def test_chave_pessoa_casa_cpf_inteiro_e_mascarado():
    assert chave_pessoa("Maria Sócia", "000.123.456-00") == ("maria socia", "123456")
    assert chave_pessoa("MARIA SOCIA", "***123456**") == ("maria socia", "123456")
    assert chave_pessoa("MARIA", None) is None
    assert chave_pessoa("", "00012345600") is None


def test_le_so_doacoes_de_pessoa_fisica_a_eleitos():
    eleitos = ler_eleitos(io.StringIO(CAND))
    assert set(eleitos) == {"1", "2", "4"}
    por_cidade = ler_doacoes(io.StringIO(REC), eleitos, "ZZ", 2024)
    vila = por_cidade["vila teste"]
    assert [(d.candidato, d.valor) for d in vila] == [
        ("PREFEITA FICTICIA", 5000.0),
        ("VEREADOR FICTICIO", 300.5),
    ]
    assert vila[0].doador == "MARIA SOCIA FICTICIA"
    assert vila[0].doador_meio_cpf == "123456"  # o CPF inteiro não é guardado
    assert "00012345600" not in json.dumps([d.para_json() for d in vila])
    assert len(por_cidade["outra cidade"]) == 1


def _caso(contrato, empresa, orgao="PREFEITURA DE VILA TESTE", esfera="M"):
    emp = empresa(socios=[("MARIA SOCIA FICTICIA", "***123456**"), ("OUTRO SOCIO", "***000000**")])
    cs = [
        contrato(orgao_nome=orgao, orgao_esfera=esfera, valor_global=80_000.0),
        contrato(orgao_nome=orgao, orgao_esfera=esfera, valor_global=20_000.0),
    ]
    return cs, {emp.cnpj: emp}


def test_doacao_ao_prefeito_e_contrato_com_a_prefeitura_e_media(contrato, empresa):
    cs, emps = _caso(contrato, empresa)
    [a] = socio_doou_a_eleito(cs, emps, [_doacao()])
    assert a.severidade == Severidade.MEDIA
    assert a.fornecedores == ["11222333000181"]
    assert len(a.contratos) == 2
    assert a.evidencias["total_doado"] == 5000.0
    assert a.evidencias["valor_contratado"] == 100_000.0
    assert "R$ 5.000,00" in a.descricao and "Doar é legal" in a.descricao


def test_so_vereador_na_prefeitura_e_baixa(contrato, empresa):
    cs, emps = _caso(contrato, empresa)
    d = _doacao(cargo="Vereador", candidato="VEREADOR FICTICIO")
    [a] = socio_doou_a_eleito(cs, emps, [d])
    assert a.severidade == Severidade.BAIXA


def test_vereador_e_contrato_com_a_camara_e_media(contrato, empresa):
    cs, emps = _caso(contrato, empresa, orgao="CÂMARA MUNICIPAL DE VILA TESTE")
    d = _doacao(cargo="Vereador", candidato="VEREADOR FICTICIO")
    [a] = socio_doou_a_eleito(cs, emps, [d])
    assert a.severidade == Severidade.MEDIA
    assert a.evidencias["contrato_com_a_camara"] is True


def test_homonimo_com_outro_cpf_nao_alerta(contrato, empresa):
    cs, emps = _caso(contrato, empresa)
    assert socio_doou_a_eleito(cs, emps, [_doacao(meio="654321")]) == []


def test_orgao_estadual_nao_entra(contrato, empresa):
    cs, emps = _caso(contrato, empresa, esfera="E")
    assert socio_doou_a_eleito(cs, emps, [_doacao()]) == []


def test_varias_doacoes_somam_num_alerta(contrato, empresa):
    cs, emps = _caso(contrato, empresa)
    ds = [_doacao(valor=1000.0), _doacao(cargo="Vereador", candidato="V", valor=500.0)]
    [a] = socio_doou_a_eleito(cs, emps, ds)
    assert a.evidencias["total_doado"] == 1500.0
    assert [d["valor"] for d in a.evidencias["doacoes"]] == [1000.0, 500.0]
    assert a.severidade == Severidade.MEDIA  # uma delas foi ao prefeito


# ---------------------------------------------------------------- fonte, com zip fictício


def _zip(nome: str, texto: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(nome, texto.encode("latin-1"))
    return buf.getvalue()


def _servir(url: str, dados: bytes) -> None:
    def parte(req: httpx.Request) -> httpx.Response:
        ini, fim = req.headers["Range"].removeprefix("bytes=").split("-")
        return httpx.Response(206, content=dados[int(ini) : int(fim) + 1])

    respx.head(url).respond(200, headers={"content-length": str(len(dados))})
    respx.get(url).mock(side_effect=parte)


@respx.mock
async def test_fonte_le_o_estado_por_partes_e_guarda_no_cache(tmp_path):
    _servir(ZIP_CANDIDATOS.format(ano=2024), _zip("consulta_cand_2024_ZZ.csv", CAND))
    _servir(ZIP_RECEITAS.format(ano=2024), _zip("receitas_candidatos_2024_ZZ.csv", REC))
    tse = DoacoesTSE(pasta=tmp_path)
    ds = await tse.do_municipio("Vila Teste", "zz", 2024)
    assert {d.candidato for d in ds} == {"PREFEITA FICTICIA", "VEREADOR FICTICIO"}
    arquivo = tmp_path / "doacoes-eleitos-2024-ZZ.json.gz"
    assert "00012345600" not in gzip.decompress(arquivo.read_bytes()).decode()

    respx.reset()  # sem rede: tem de vir do cache em disco
    outra = DoacoesTSE(pasta=tmp_path)
    assert len(await outra.do_municipio("VILA TESTE", "ZZ", 2024)) == 2


@respx.mock
async def test_estado_que_nao_esta_no_arquivo_vira_erro_de_fonte(tmp_path):
    _servir(ZIP_CANDIDATOS.format(ano=2024), _zip("consulta_cand_2024_AA.csv", CAND))
    with pytest.raises(ErroFonte):
        await DoacoesTSE(pasta=tmp_path).do_municipio("VILA TESTE", "ZZ", 2024)


# ---------------------------------------------------------------- coleta


class _TSEFalso:
    def __init__(self, doacoes=None, erro=None):
        self.doacoes, self.erro, self.pedidos = doacoes or [], erro, []

    async def do_municipio(self, municipio, uf, ano):
        self.pedidos.append((municipio, uf, ano))
        if self.erro:
            raise self.erro
        return self.doacoes


async def test_coleta_pede_a_eleicao_de_cada_mandato(contrato):
    cs = [
        contrato(
            orgao_esfera="M", municipio="Vila Teste", uf="ZZ", data_assinatura=date(2024, 6, 1)
        ),
        contrato(
            orgao_esfera="M", municipio="Vila Teste", uf="ZZ", data_assinatura=date(2025, 2, 1)
        ),
    ]
    coleta = Coleta("00000000000191", cs, {}, [])
    tse = _TSEFalso([_doacao()])
    await coletar_doacoes(coleta, tse)
    assert tse.pedidos == [("Vila Teste", "ZZ", 2020), ("Vila Teste", "ZZ", 2024)]
    assert len(coleta.doacoes) == 2
    assert "2020 e 2024" in coleta.doacoes_resumo


async def test_coleta_de_orgao_estadual_nao_consulta(contrato):
    coleta = Coleta("00000000000191", [contrato(orgao_esfera="E", uf="ZZ")], {}, [])
    tse = _TSEFalso()
    await coletar_doacoes(coleta, tse)
    assert tse.pedidos == [] and coleta.doacoes is None
    assert "não é municipal" in coleta.doacoes_resumo


async def test_falha_do_tse_nao_derruba_a_analise(contrato):
    cs = [contrato(orgao_esfera="M", municipio="Vila Teste", uf="ZZ")]
    coleta = Coleta("00000000000191", cs, {}, [])
    avisos = []
    await coletar_doacoes(coleta, _TSEFalso(erro=ErroFonte("fora do ar")), avisos.append)
    assert coleta.doacoes is None
    assert "não consultadas" in coleta.doacoes_resumo
    assert any("indisponíveis" in a for a in avisos)
