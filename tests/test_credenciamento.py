"""Credenciamentos (valor dividido entre credenciados) e contratos de vários anos.

Casos fictícios, inspirados nos dois padrões de falso positivo da primeira medição de precisão
(docs/precisao.md): o PNCP com o valor do credenciamento inteiro em cada contrato e o contrato
de MEI de 5 anos somado todo no ano da assinatura.
"""

from datetime import date

import respx

from holofote.fontes import PNCP
from holofote.fontes.pncp import contrato_de_pncp
from holofote.modelos import Alerta, Severidade
from holofote.radar.analise import ranquear
from holofote.radar.coleta.receita import compras_de_valor
from holofote.radar.credenciamento import (
    anos_de_vigencia,
    e_credenciamento,
    valor_por_ano,
    valores_compartilhados,
)
from holofote.radar.regras import (
    capital_incompativel,
    concentracao_fornecedor,
    mei_acima_do_limite,
    valor_atipico,
)

A, B, C = "11222333000181", "44555666000181", "77888999000181"
CHAMAMENTO = "00000000000191-1-000004/2026"
ART_79 = "Lei 14.133/2021, Art. 79, I"
ART_74_IV = "Lei 14.133/2021, Art. 74, IV"


def _credenciado(contrato, doc, valor, compra=CHAMAMENTO, **kw):
    """Contrato de um credenciado, com os dados da compra já consultados."""
    base = dict(
        fornecedor_documento=doc,
        valor_global=valor,
        compra_id=compra,
        modalidade_id=12,
        modalidade="Credenciamento",
        amparo_legal=ART_79,
        compra_valor_estimado=valor,
        data_assinatura=date(2026, 7, 1),
    )
    return contrato(**(base | kw))


class TestDeteccao:
    def test_modalidade_ou_amparo_de_credenciamento(self, contrato):
        assert e_credenciamento(contrato(modalidade_id=12))
        assert e_credenciamento(contrato(modalidade_id=9, amparo_legal=ART_74_IV))
        assert e_credenciamento(contrato(amparo_legal="Lei 14.133/2021, Art. 79, II"))

    def test_outras_inexigibilidades_nao_sao_credenciamento(self, contrato):
        assert not e_credenciamento(
            contrato(modalidade_id=9, amparo_legal="Lei 14.133/2021, Art. 74, I")
        )
        assert not e_credenciamento(
            contrato(modalidade_id=9, amparo_legal="Lei 14.133/2021, Art. 74, III, c")
        )
        assert not e_credenciamento(contrato())  # compra não consultada

    def test_mesmo_valor_total_para_dois_credenciados_e_compartilhado(self, contrato):
        cs = [_credenciado(contrato, A, 2_400_000.0), _credenciado(contrato, B, 2_400_000.0)]
        assert valores_compartilhados(cs) == {c.id for c in cs}

    def test_homologado_multiplo_do_contrato_basta_sozinho(self, contrato):
        c = _credenciado(
            contrato,
            A,
            841_000.0,
            modalidade_id=9,
            amparo_legal=ART_74_IV,
            compra_valor_homologado=4 * 841_000.0,
        )
        assert valores_compartilhados([c]) == {c.id}

    def test_credenciado_com_compra_propria_nao_e_compartilhado(self, contrato):
        # Inexigibilidade só deste credenciado: o valor da compra é o dele.
        c = _credenciado(
            contrato,
            A,
            154_000.0,
            modalidade_id=9,
            amparo_legal=ART_74_IV,
            compra_valor_homologado=154_000.0,
        )
        assert valores_compartilhados([c]) == set()

    def test_valor_menor_que_o_da_compra_e_a_fatia_do_credenciado(self, contrato):
        # Tabela por credenciado: cada um tem o seu teto, abaixo do total do credenciamento.
        cs = [
            _credenciado(contrato, doc, 28_000.0, compra_valor_estimado=2_000_000.0)
            for doc in (A, B, C)
        ]
        assert valores_compartilhados(cs) == set()

    def test_credenciados_que_juntos_passam_do_estimado_sao_compartilhados(self, contrato):
        # Medição dirigida: cada credenciado recebe o total dos lotes em que se credenciou,
        # com as quantidades de toda a demanda. Nenhum valor é o total da compra, e um
        # deles nem se repete, mas juntos passam (muito) do estimado da compra inteira.
        estimado = 564_200.0
        cs = [
            _credenciado(contrato, A, 344_250.0, compra_valor_estimado=estimado),
            _credenciado(contrato, B, 219_950.0, compra_valor_estimado=estimado),
            _credenciado(contrato, C, 205_750.0, compra_valor_estimado=estimado),
        ]
        assert valores_compartilhados(cs) == {c.id for c in cs}

    def test_tetos_que_cabem_no_estimado_continuam_na_conta(self, contrato):
        # Se a soma cabe no estimado, cada valor pode ser a parte de cada credenciado.
        cs = [
            _credenciado(contrato, A, 300_000.0, compra_valor_estimado=564_200.0),
            _credenciado(contrato, B, 260_000.0, compra_valor_estimado=564_200.0),
        ]
        assert valores_compartilhados(cs) == set()

    def test_um_credenciado_so_nao_basta_para_a_soma(self, contrato):
        # Dois contratos do mesmo credenciado não mostram demanda repartida.
        cs = [
            _credenciado(contrato, A, 400_000.0, compra_valor_estimado=500_000.0),
            _credenciado(contrato, A, 300_000.0, compra_valor_estimado=500_000.0),
        ]
        assert valores_compartilhados(cs) == set()

    def test_mei_credenciado_com_tetos_repetidos_nao_alerta(self, contrato, empresa):
        estimado = 812_097.76
        cs = [
            _credenciado(contrato, A, 763_764.76, compra_valor_estimado=estimado),
            _credenciado(contrato, B, 763_764.76, compra_valor_estimado=estimado),
            _credenciado(contrato, C, 247_382.38, compra_valor_estimado=estimado),
        ]
        assert mei_acima_do_limite(cs, {C: empresa(C, mei=True)}) == []

    def test_compra_que_nao_e_credenciamento_fica_de_fora(self, contrato):
        # Ex.: chamada da agricultura familiar (art. 74, I), dois fornecedores, mesmo valor.
        cs = [
            _credenciado(
                contrato,
                doc,
                500_000.0,
                modalidade_id=9,
                amparo_legal="Lei 14.133/2021, Art. 74, I",
            )
            for doc in (A, B)
        ]
        assert valores_compartilhados(cs) == set()


class TestCapital:
    def test_credenciamento_inteiro_nao_conta(self, contrato, empresa):
        cs = [_credenciado(contrato, A, 2_400_000.0), _credenciado(contrato, B, 2_400_000.0)]
        emps = {A: empresa(A, capital_social=10_000.0), B: empresa(B, capital_social=15_000.0)}
        assert capital_incompativel(cs, emps) == []

    def test_outros_contratos_continuam_e_o_alerta_avisa(self, contrato, empresa):
        cs = [
            _credenciado(contrato, A, 2_400_000.0),
            _credenciado(contrato, B, 2_400_000.0),
            contrato(fornecedor_documento=A, valor_global=600_000.0),
        ]
        [alerta] = capital_incompativel(cs, {A: empresa(A, capital_social=10_000.0)})
        assert alerta.evidencias["valor_total"] == 600_000.0
        assert alerta.evidencias["credenciamentos_fora"] == [cs[0].id]
        assert alerta.contratos == [cs[2].id]
        assert "ficaram fora da conta" in alerta.descricao

    def test_credenciamento_nao_detectado_continua_com_aviso(self, contrato, empresa):
        c = _credenciado(
            contrato,
            A,
            640_000.0,
            modalidade_id=9,
            amparo_legal=ART_74_IV,
            compra_valor_homologado=640_000.0,
        )
        [alerta] = capital_incompativel([c], {A: empresa(A, capital_social=29_000.0)})
        assert alerta.evidencias["valor_total"] == 640_000.0
        assert "cláusula de valor" in alerta.descricao


class TestMEIVariosAnos:
    def test_contrato_de_cinco_anos_conta_um_ano(self, contrato, empresa):
        c = contrato(
            valor_global=345_000.0,
            data_assinatura=date(2026, 7, 29),
            vigencia_inicio=date(2026, 7, 29),
            vigencia_fim=date(2031, 7, 29),
        )
        assert round(anos_de_vigencia(c), 1) == 5.0
        assert round(valor_por_ano(c)) == 69_009  # 345 mil / 4,999 anos
        assert mei_acima_do_limite([c], {A: empresa(A, mei=True)}) == []

    def test_contrato_de_doze_meses_que_vira_o_ano_conta_inteiro(self, contrato, empresa):
        c = contrato(
            valor_global=130_000.0,
            data_assinatura=date(2026, 7, 22),
            vigencia_inicio=date(2026, 7, 22),
            vigencia_fim=date(2027, 7, 22),
        )
        [alerta] = mei_acima_do_limite([c], {A: empresa(A, mei=True)})
        assert alerta.evidencias["valor_total"] == 130_000.0
        assert "valor_publicado" not in alerta.evidencias

    def test_contrato_de_tres_anos_alerta_pelo_valor_de_um_ano(self, contrato, empresa):
        c = contrato(
            valor_global=360_000.0,
            data_assinatura=date(2026, 1, 10),
            vigencia_fim=date(2029, 1, 10),  # sem início: conta da assinatura
        )
        [alerta] = mei_acima_do_limite([c], {A: empresa(A, mei=True)})
        assert round(alerta.evidencias["valor_total"]) == 119_973  # 360 mil / 3,001 anos
        assert alerta.evidencias["valor_publicado"] == 360_000.0
        assert alerta.evidencias["vigencia_anos"] == {c.id: 3.0}
        assert alerta.severidade == Severidade.MEDIA
        assert "mais de um ano" in alerta.descricao

    def test_sem_vigencia_conta_inteiro(self, contrato, empresa):
        c = contrato(valor_global=200_000.0, data_assinatura=date(2026, 3, 1))
        [alerta] = mei_acima_do_limite([c], {A: empresa(A, mei=True)})
        assert alerta.evidencias["valor_total"] == 200_000.0

    def test_credenciamento_inteiro_nao_conta_para_o_mei(self, contrato, empresa):
        cs = [_credenciado(contrato, A, 300_000.0), _credenciado(contrato, B, 300_000.0)]
        emps = {A: empresa(A, mei=True), B: empresa(B, mei=True)}
        assert mei_acima_do_limite(cs, emps) == []


def test_concentracao_conta_o_credenciamento_uma_vez_e_para_ninguem(contrato):
    cs = [_credenciado(contrato, doc, 5_000_000.0) for doc in (A, B)]
    cs += [contrato(fornecedor_documento=C, valor_global=10_000.0) for _ in range(9)]
    # Sem o desconto, A e B teriam 49,5% cada; com ele, ninguém passa de 50%.
    assert concentracao_fornecedor(cs, {}) == []


def test_valor_atipico_ignora_o_credenciamento_inteiro(contrato):
    cs = [contrato(valor_global=10_000.0 + i) for i in range(10)]
    cs += [_credenciado(contrato, doc, 9_000_000.0) for doc in (A, B)]
    assert valor_atipico(cs, {}) == []
    sem_compra = [*cs[:10], contrato(valor_global=9_000_000.0)]
    assert len(valor_atipico(sem_compra, {})) == 1


def test_ranking_nao_soma_o_credenciamento_inteiro(contrato):
    cs = [_credenciado(contrato, A, 2_000_000.0), _credenciado(contrato, B, 2_000_000.0)]
    cs.append(contrato(fornecedor_documento=A, valor_global=50_000.0))
    alerta = Alerta(
        regra="empresa_recente",
        severidade=Severidade.MEDIA,
        titulo="t",
        descricao="d",
        fornecedores=[A],
    )
    [r] = ranquear([alerta], cs, {})
    assert r.valor_contratado == 50_000.0


def test_so_as_compras_dos_contratos_apontados_sao_consultadas(contrato, empresa):
    grande = contrato(fornecedor_documento=A, valor_global=500_000.0, compra_id="compra-1")
    pequeno = contrato(fornecedor_documento=B, valor_global=20_000.0, compra_id="compra-2")
    emps = {A: empresa(A, capital_social=5_000.0), B: empresa(B, capital_social=5_000.0)}
    assert compras_de_valor([grande, pequeno], emps) == {"compra-1"}


def test_conector_le_vigencia_do_contrato():
    c = contrato_de_pncp(
        {
            "numeroControlePNCP": "00000000000191-2-000001/2026",
            "orgaoEntidade": {"cnpj": "00000000000191", "razaoSocial": "PREFEITURA"},
            "niFornecedor": A,
            "nomeRazaoSocialFornecedor": "FORNECEDOR A LTDA",
            "valorGlobal": 1.0,
            "dataVigenciaInicio": "2026-07-29",
            "dataVigenciaFim": "2031-07-29",
        }
    )
    assert (c.vigencia_inicio, c.vigencia_fim) == (date(2026, 7, 29), date(2031, 7, 29))


@respx.mock
async def test_conector_traz_amparo_e_valores_da_compra(contrato):
    respx.get("https://pncp.gov.br/api/consulta/v1/orgaos/00000000000191/compras/2026/4").respond(
        200,
        json={
            "modalidadeId": 12,
            "modalidadeNome": "Credenciamento",
            "amparoLegal": {"codigo": 140, "nome": ART_79},
            "valorTotalEstimado": 2_400_000.0,
            "valorTotalHomologado": None,
        },
    )
    [c] = await PNCP().com_modalidades([contrato(compra_id=CHAMAMENTO)], {CHAMAMENTO})
    assert (c.modalidade_id, c.amparo_legal) == (12, ART_79)
    assert (c.compra_valor_estimado, c.compra_valor_homologado) == (2_400_000.0, None)
    assert e_credenciamento(c)
