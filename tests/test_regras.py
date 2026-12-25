from datetime import date

import pytest

from holofote.modelos import Severidade
from holofote.radar import aplicar_regras
from holofote.radar.regras import (
    candidatos_fracionamento,
    capital_incompativel,
    concentracao_fornecedor,
    contato_em_comum,
    empresa_recente,
    fracionamento,
    mei_acima_do_limite,
    situacao_irregular,
    socio_recente,
    socios_em_comum,
    valor_atipico,
)

A, B, C = "11222333000181", "44555666000181", "77888999000181"


class TestEmpresaRecente:
    def test_alerta_empresa_aberta_semanas_antes(self, contrato, empresa):
        cs = [contrato(data_assinatura=date(2024, 6, 1))]
        emps = {A: empresa(A, data_inicio_atividade=date(2024, 5, 1))}
        [alerta] = empresa_recente(cs, emps)
        assert alerta.severidade == Severidade.ALTA
        assert alerta.evidencias["dias_ate_contrato"] == 31

    def test_ignora_empresa_antiga(self, contrato, empresa):
        assert empresa_recente([contrato()], {A: empresa(A)}) == []

    def test_mei_recem_aberto_tem_severidade_baixa(self, contrato, empresa):
        emps = {A: empresa(A, data_inicio_atividade=date(2024, 5, 20), mei=True)}
        [alerta] = empresa_recente([contrato(data_assinatura=date(2024, 6, 1))], emps)
        assert alerta.severidade == Severidade.BAIXA

    def test_ignora_sem_dados_cadastrais(self, contrato):
        assert empresa_recente([contrato()], {}) == []

    def test_ignora_filial_nova_de_empresa_antiga(self, contrato, empresa):
        """A abertura da filial não é a idade da empresa."""
        filial = "11222333000262"
        cs = [contrato(fornecedor_documento=filial, data_assinatura=date(2024, 6, 1))]
        emps = {filial: empresa(filial, data_inicio_atividade=date(2024, 5, 1))}
        assert empresa_recente(cs, emps) == []


class TestCapitalIncompativel:
    def test_alerta_quando_contratos_superam_muito_o_capital(self, contrato, empresa):
        cs = [contrato(valor_global=500_000.0), contrato(valor_global=500_000.0)]
        [alerta] = capital_incompativel(cs, {A: empresa(A, capital_social=10_000.0)})
        assert alerta.evidencias["razao"] == 100.0
        assert alerta.severidade == Severidade.ALTA

    def test_ignora_capital_compativel(self, contrato, empresa):
        assert capital_incompativel([contrato()], {A: empresa(A)}) == []

    def test_ignora_valores_irrisorios(self, contrato, empresa):
        emps = {A: empresa(A, capital_social=1.0)}
        assert capital_incompativel([contrato(valor_global=5_000.0)], emps) == []

    def test_ignora_mei(self, contrato, empresa):
        emps = {A: empresa(A, capital_social=1.0, mei=True)}
        assert capital_incompativel([contrato()], emps) == []

    def test_ignora_capital_zero_ou_ausente(self, contrato, empresa):
        assert capital_incompativel([contrato()], {A: empresa(A, capital_social=0)}) == []


class TestSituacaoIrregular:
    def test_alerta_contrato_assinado_com_cnpj_ja_baixado(self, contrato, empresa):
        emp = empresa(A, situacao_cadastral="BAIXADA", data_situacao_cadastral=date(2024, 1, 1))
        [alerta] = situacao_irregular([contrato(data_assinatura=date(2024, 6, 1))], {A: emp})
        assert alerta.severidade == Severidade.ALTA
        assert alerta.evidencias["desde"] == "2024-01-01"

    def test_ignora_empresa_baixada_depois_do_contrato(self, contrato, empresa):
        emp = empresa(A, situacao_cadastral="BAIXADA", data_situacao_cadastral=date(2025, 3, 1))
        assert situacao_irregular([contrato(data_assinatura=date(2024, 6, 1))], {A: emp}) == []

    def test_ignora_ativa(self, contrato, empresa):
        assert situacao_irregular([contrato()], {A: empresa(A)}) == []


class TestSociosEmComum:
    def test_alerta_fornecedores_com_mesmo_socio(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        emps = {
            A: empresa(A, socios=[("JOAO DA SILVA", "***123456**")]),
            B: empresa(B, socios=[("JOAO DA SILVA", "***123456**"), ("MARIA", "***1**")]),
        }
        [alerta] = socios_em_comum(cs, emps)
        assert alerta.evidencias["cnpjs"] == [A, B]
        assert alerta.evidencias["socios"] == ["JOAO DA SILVA"]

    def test_matriz_e_filial_nao_contam(self, contrato, empresa):
        filial = "11222333000262"
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=filial)]
        socios = [("JOAO", "***1**")]
        emps = {A: empresa(A, socios=socios), filial: empresa(filial, socios=socios)}
        assert socios_em_comum(cs, emps) == []

    def test_homonimo_com_documento_diferente_nao_conta(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        emps = {
            A: empresa(A, socios=[("JOAO DA SILVA", "***123456**")]),
            B: empresa(B, socios=[("JOAO DA SILVA", "***999999**")]),
        }
        assert socios_em_comum(cs, emps) == []

    def test_um_alerta_por_grupo_mesmo_com_varios_socios(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        socios = [("JOAO", "***1**"), ("MARIA", "***2**")]
        emps = {A: empresa(A, socios=socios), B: empresa(B, socios=socios)}
        [alerta] = socios_em_comum(cs, emps)
        assert alerta.evidencias["socios"] == ["JOAO", "MARIA"]


class TestConcentracao:
    def test_alerta_fornecedor_dominante(self, contrato):
        cs = [contrato(fornecedor_documento=A, valor_global=1_000_000.0)]
        cs += [contrato(fornecedor_documento=B, valor_global=10_000.0) for _ in range(9)]
        [alerta] = concentracao_fornecedor(cs, {})
        assert alerta.evidencias["documento"] == A

    def test_ignora_poucos_contratos(self, contrato):
        assert concentracao_fornecedor([contrato(), contrato(fornecedor_documento=B)], {}) == []


class TestValorAtipico:
    def _base(self, contrato):
        valores = [9_000, 10_000, 11_000, 9_500, 10_500, 12_000, 8_000, 10_200, 9_800]
        return [contrato(valor_global=float(v)) for v in valores]

    def test_alerta_valor_fora_da_curva(self, contrato):
        cs = self._base(contrato) + [contrato(valor_global=2_000_000.0)]
        [alerta] = valor_atipico(cs, {})
        assert alerta.contratos == [cs[-1].id]

    def test_sem_alerta_quando_tudo_parecido(self, contrato):
        assert valor_atipico(self._base(contrato), {}) == []

    def test_compara_apenas_dentro_da_categoria(self, contrato):
        cs = self._base(contrato) + [contrato(valor_global=2_000_000.0, categoria="Obras")]
        assert valor_atipico(cs, {}) == []


def test_aplicar_regras_ordena_por_severidade(contrato, empresa):
    cs = [contrato(data_assinatura=date(2024, 6, 1), valor_global=5_000_000.0)]
    emps = {A: empresa(A, data_inicio_atividade=date(2024, 5, 1), capital_social=100_000.0)}
    alertas = aplicar_regras(cs, emps)
    assert [a.regra for a in alertas] == ["empresa_recente", "capital_incompativel"]
    assert [a.severidade for a in alertas] == [Severidade.ALTA, Severidade.MEDIA]


def test_aplicar_regras_rejeita_regra_desconhecida():
    with pytest.raises(ValueError, match="desconhecidas"):
        aplicar_regras([], {}, ["nao_existe"])


class TestMeiAcimaDoLimite:
    def test_alerta_mei_que_fatura_mais_que_o_permitido(self, contrato, empresa):
        cs = [contrato(valor_global=50_000.0), contrato(valor_global=50_000.0)]
        [alerta] = mei_acima_do_limite(cs, {A: empresa(A, mei=True)})
        assert alerta.evidencias == {"cnpj": A, "ano": 2024, "valor_total": 100_000.0}

    def test_soma_separada_por_ano(self, contrato, empresa):
        cs = [
            contrato(valor_global=50_000.0, data_assinatura=date(2023, 12, 1)),
            contrato(valor_global=50_000.0, data_assinatura=date(2024, 1, 5)),
        ]
        assert mei_acima_do_limite(cs, {A: empresa(A, mei=True)}) == []

    def test_ignora_empresa_que_nao_e_mei(self, contrato, empresa):
        assert mei_acima_do_limite([contrato(valor_global=500_000.0)], {A: empresa(A)}) == []


class TestSocioRecente:
    def test_alerta_socio_entrou_pouco_antes(self, contrato, empresa):
        emp = empresa(A, socios=[("NOVO DONO", "***1**")])
        emp.socios[0].data_entrada = date(2024, 5, 1)
        emp.socios[0].qualificacao = "Sócio-Administrador"
        [alerta] = socio_recente([contrato(data_assinatura=date(2024, 6, 1))], {A: emp})
        assert alerta.evidencias["socio"] == "NOVO DONO"

    def test_ignora_troca_de_diretor(self, contrato, empresa):
        emp = empresa(A, socios=[("NOVO DIRETOR", "***1**")])
        emp.socios[0].data_entrada = date(2024, 5, 1)
        emp.socios[0].qualificacao = "Diretor"
        assert socio_recente([contrato(data_assinatura=date(2024, 6, 1))], {A: emp}) == []

    def test_ignora_socio_fundador(self, contrato, empresa):
        emp = empresa(A, data_inicio_atividade=date(2024, 1, 1), socios=[("FUNDADOR", None)])
        emp.socios[0].data_entrada = date(2024, 1, 1)
        assert socio_recente([contrato(data_assinatura=date(2024, 3, 1))], {A: emp}) == []


class TestContatoEmComum:
    def _emp(self, empresa, cnpj, **kw):
        base = dict(cep="73820000", logradouro="Rua 1", numero="10", telefones=[], email=None)
        return empresa(cnpj, **(base | kw))

    def test_alerta_mesmo_endereco_e_alta(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        emps = {A: self._emp(empresa, A), B: self._emp(empresa, B, logradouro="RUA  1")}
        [alerta] = contato_em_comum(cs, emps)
        assert alerta.severidade == Severidade.ALTA
        assert alerta.fornecedores == [A, B]

    def test_so_telefone_e_media(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        emps = {
            A: self._emp(empresa, A, telefones=["6233334444"]),
            B: self._emp(empresa, B, numero="99", telefones=["6233334444"]),
        }
        [alerta] = contato_em_comum(cs, emps)
        assert alerta.severidade == Severidade.MEDIA

    def test_sem_numero_nao_conta_como_mesmo_endereco(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        emps = {A: self._emp(empresa, A, numero="S/N"), B: self._emp(empresa, B, numero="S/N")}
        assert contato_em_comum(cs, emps) == []

    def test_telefone_de_contador_e_ignorado(self, contrato, empresa):
        docs = [A, B, C, "12345678000195", "11444777000161"]
        cs = [contrato(fornecedor_documento=d) for d in docs]
        emps = {
            d: self._emp(empresa, d, numero=str(i), telefones=["6233334444"])
            for i, d in enumerate(docs, start=1)
        }
        assert contato_em_comum(cs, emps) == []


class TestFracionamento:
    def test_alerta_dispensas_separadas_que_somadas_passam_do_limite(self, contrato):
        cs = [
            contrato(valor_global=40_000.0, compra_id=f"compra-{i}", modalidade_id=8)
            for i in range(3)
        ]
        [alerta] = fracionamento(cs, {})
        assert alerta.severidade == Severidade.ALTA
        assert alerta.evidencias["limite_dispensa"] == 59_906.02
        assert alerta.evidencias["processos"] == 3

    def test_modalidade_desconhecida_gera_alerta_baixo(self, contrato):
        cs = [contrato(valor_global=40_000.0, compra_id=f"c{i}") for i in range(3)]
        [alerta] = fracionamento(cs, {})
        assert alerta.severidade == Severidade.BAIXA
        assert alerta.evidencias["modalidade_verificada"] is False

    def test_empenhos_de_pregao_nao_sao_fracionamento(self, contrato):
        cs = [contrato(valor_global=40_000.0, compra_id=f"c{i}", modalidade_id=6) for i in range(3)]
        assert fracionamento(cs, {}) == []

    def test_candidatos_sao_so_as_compras_sem_modalidade(self, contrato):
        cs = [contrato(valor_global=40_000.0, compra_id=f"c{i}") for i in range(3)]
        assert candidatos_fracionamento(cs) == {"c0", "c1", "c2"}
        assert candidatos_fracionamento(cs[:1]) == set()

    def test_lotes_da_mesma_licitacao_nao_sao_fracionamento(self, contrato):
        cs = [contrato(valor_global=40_000.0, compra_id="pregao-1") for _ in range(3)]
        assert fracionamento(cs, {}) == []

    def test_obras_usam_limite_maior(self, contrato):
        cs = [
            contrato(valor_global=50_000.0, categoria="Obras", compra_id=f"c{i}") for i in range(2)
        ]
        assert fracionamento(cs, {}) == []

    def test_abaixo_do_limite_somado_nao_alerta(self, contrato):
        cs = [contrato(valor_global=20_000.0, compra_id=f"c{i}") for i in range(2)]
        assert fracionamento(cs, {}) == []


class TestRamoDeAtividade:
    """Telefone/e-mail só ligam empresas do mesmo ramo; endereço e sócio sempre ligam."""

    def test_telefone_entre_ramos_diferentes_e_do_contador(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        emps = {
            A: empresa(A, telefones=["6233334444"], cnae_codigo="4711302"),  # supermercado
            B: empresa(B, telefones=["6233334444"], cnae_codigo="8640205"),  # diagnóstico
        }
        assert contato_em_comum(cs, emps) == []

    def test_telefone_no_mesmo_ramo_alerta(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        emps = {
            A: empresa(A, telefones=["6233334444"], cnae_codigo="4644301"),
            B: empresa(B, telefones=["6233334444"], cnae_codigo="4645101"),
        }
        assert len(contato_em_comum(cs, emps)) == 1

    def test_so_as_empresas_do_mesmo_ramo_entram_no_grupo(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=d) for d in (A, B, C)]
        emps = {
            A: empresa(A, telefones=["6233334444"], cnae_codigo="4644301"),
            B: empresa(B, telefones=["6233334444"], cnae_codigo="4644301"),
            C: empresa(C, telefones=["6233334444"], cnae_codigo="4711302"),
        }
        [alerta] = contato_em_comum(cs, emps)
        assert alerta.fornecedores == [A, B]

    def test_endereco_vale_entre_ramos_diferentes(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
        end = dict(cep="73820000", logradouro="Rua 1", numero="10")
        emps = {
            A: empresa(A, cnae_codigo="4711302", **end),
            B: empresa(B, cnae_codigo="8640205", **end),
        }
        assert len(contato_em_comum(cs, emps)) == 1


def test_toda_regra_tem_nome_legivel():
    from holofote.radar.regras import NOMES, REGRAS

    assert set(REGRAS) <= set(NOMES)


def test_telefone_de_preenchimento_nao_liga_empresas():
    from holofote.radar.regras import telefone_valido

    assert telefone_valido("(62) 3333-4444")
    assert not telefone_valido("(00) 0000-0000")
    assert not telefone_valido("0000000000")
    assert not telefone_valido("(62) 0000-0000")
    assert not telefone_valido("123")
