from datetime import date

import pytest

from holofote.modelos import Alerta, RiscoFornecedor, Severidade
from holofote.radar.regional import analisar_regiao, ranquear_regiao
from holofote.radar.regras import rede_entre_orgaos
from holofote.relatorio_html import gerar_html_regional

A, B, C = "11222333000181", "44555666000181", "77888999000181"
P1, P2, P3 = "01000000000101", "02000000000102", "03000000000103"


def _contrato(contrato, doc, orgao):
    return contrato(
        fornecedor_documento=doc, orgao_cnpj=orgao, orgao_nome=f"PREFEITURA {orgao[:2]}"
    )


class TestRedeEntreOrgaos:
    def test_grupo_ligado_em_dois_orgaos_e_media(self, contrato, empresa):
        socio = [("JOAO", "***1**")]
        cs = [_contrato(contrato, A, P1), _contrato(contrato, B, P2)]
        emps = {A: empresa(A, socios=socio), B: empresa(B, socios=socio)}
        [alerta] = rede_entre_orgaos(cs, emps)
        assert alerta.severidade == Severidade.MEDIA
        assert alerta.evidencias["orgaos"] == {P1: [A], P2: [B]}
        assert alerta.evidencias["ligacoes"] == ["sócio JOAO"]

    def test_pessoa_que_entrou_depois_dos_contratos_nao_liga(self, contrato, empresa):
        socio = [("JOAO", "***1**")]
        cs = [_contrato(contrato, A, P1), _contrato(contrato, B, P2)]  # assinados em 06/2024
        emps = {A: empresa(A, socios=socio), B: empresa(B, socios=socio)}
        emps[B].socios[0].data_entrada = date(2024, 9, 8)
        assert rede_entre_orgaos(cs, emps) == []

    def test_ligacao_diz_o_papel_de_quem_nao_e_socio(self, contrato, empresa):
        socio = [("JOAO", "***1**")]
        cs = [_contrato(contrato, A, P1), _contrato(contrato, B, P2)]
        emps = {A: empresa(A, socios=socio), B: empresa(B, socios=socio)}
        emps[A].socios[0].qualificacao = "Administrador"
        [alerta] = rede_entre_orgaos(cs, emps)
        assert alerta.evidencias["ligacoes"] == ["administrador JOAO"]

    def test_concorrencia_simulada_repetida_e_alta(self, contrato, empresa):
        socio = [("JOAO", "***1**")]
        cs = [_contrato(contrato, d, o) for d in (A, B) for o in (P1, P2)]
        emps = {A: empresa(A, socios=socio), B: empresa(B, socios=socio)}
        [alerta] = rede_entre_orgaos(cs, emps)
        assert alerta.severidade == Severidade.ALTA
        assert alerta.evidencias["orgaos_com_concorrencia_interna"] == [P1, P2]

    def test_ligacao_transitiva_forma_um_grupo_so(self, contrato, empresa):
        # A-B pelo sócio, B-C pelo telefone: um único grupo de 3 empresas
        cs = [_contrato(contrato, A, P1), _contrato(contrato, B, P2), _contrato(contrato, C, P3)]
        emps = {
            A: empresa(A, socios=[("JOAO", "1")]),
            B: empresa(B, socios=[("JOAO", "1")], telefones=["6233334444"]),
            C: empresa(C, telefones=["6233334444"]),
        }
        [alerta] = rede_entre_orgaos(cs, emps)
        assert alerta.fornecedores == [A, B, C]
        assert alerta.severidade == Severidade.ALTA  # 3 órgãos

    def test_um_orgao_so_nao_dispara(self, contrato, empresa):
        socio = [("JOAO", "1")]
        cs = [_contrato(contrato, A, P1), _contrato(contrato, B, P1)]
        assert (
            rede_entre_orgaos(cs, {A: empresa(A, socios=socio), B: empresa(B, socios=socio)}) == []
        )

    def test_mesma_empresa_em_varios_orgaos_nao_e_grupo(self, contrato, empresa):
        filial = "11222333000262"
        socio = [("JOAO", "1")]
        cs = [_contrato(contrato, A, P1), _contrato(contrato, filial, P2)]
        emps = {A: empresa(A, socios=socio), filial: empresa(filial, socios=socio)}
        assert rede_entre_orgaos(cs, emps) == []


def test_ranking_regional_prioriza_quem_tem_indicios_em_mais_orgaos(contrato):
    from holofote.modelos import Relatorio

    def rel(orgao, *riscos):
        return Relatorio(
            orgao_cnpj=orgao,
            orgao_nome=f"ORGAO {orgao[:2]}",
            data_inicial=date(2024, 1, 1),
            data_final=date(2024, 1, 31),
            total_contratos=1,
            valor_total=1,
            alertas=[],
            ranking=[
                RiscoFornecedor(
                    documento=d, nome=d, pontos=p, regras=["x"], alertas=1, valor_contratado=1
                )
                for d, p in riscos
            ],
        )

    rels = [rel(P1, (A, 3), (B, 20)), rel(P2, (A, 3))]
    rede = [
        Alerta(
            regra="rede_entre_orgaos",
            severidade=Severidade.MEDIA,
            titulo="t",
            descricao="d",
            fornecedores=[A],
        )
    ]
    ranking = ranquear_regiao(rels, rede, {A: "EMPRESA A"}, {})
    assert [r.documento for r in ranking] == [A, B]  # 2 órgãos vence 20 pontos em 1
    assert ranking[0].pontos == 3 + 3 + 3
    assert ranking[0].orgaos == ["ORGAO 01", "ORGAO 02"]
    assert "rede_entre_orgaos" in ranking[0].regras


async def test_regiao_exige_entre_2_e_15_orgaos():
    with pytest.raises(ValueError, match="pelo menos 2"):
        await analisar_regiao([P1, P1], date(2024, 1, 1), date(2024, 1, 31))
    with pytest.raises(ValueError, match="Máximo"):
        await analisar_regiao([f"{i:014d}" for i in range(16)], date(2024, 1, 1), date(2024, 1, 31))


def test_html_regional_mostra_orgaos_e_grupos(contrato, empresa):
    from holofote.modelos import OrgaoResumo, RelatorioRegional
    from holofote.radar.grafo import montar_grafo

    socio = [("JOAO", "***1**")]
    emps = {A: empresa(A, socios=socio), B: empresa(B, socios=socio)}
    cs = [_contrato(contrato, A, P1), _contrato(contrato, B, P2)]
    rede = rede_entre_orgaos(cs, emps)
    grafo = montar_grafo(
        [A, B], emps, orgaos={A: {P1: "PREFEITURA UM"}, B: {P2: "PREFEITURA DOIS"}}
    )
    rel = RelatorioRegional(
        data_inicial=date(2024, 1, 1),
        data_final=date(2024, 1, 31),
        orgaos=[
            OrgaoResumo(cnpj=P1, nome="PREFEITURA UM", total_contratos=1, valor_total=1, alertas=0)
        ],
        ranking=[],
        alertas_rede=rede,
        grafo=grafo,
        relatorios=[],
    )
    html = gerar_html_regional(rel)
    assert "Grupos atuando em vários órgãos" in html
    assert "PREFEITURA UM" in html and "órgão público" in html  # nó e legenda de órgão
    assert sum(n.tipo == "orgao" for n in grafo.nos) == 2
