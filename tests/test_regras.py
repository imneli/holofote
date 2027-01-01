from datetime import date

import pytest

from holofote.modelos import Severidade, Socio
from holofote.radar import aplicar_regras
from holofote.radar.regras import (
    candidatos_fracionamento,
    capital_incompativel,
    concentracao_fornecedor,
    contato_em_comum,
    empresa_recente,
    fracionamento,
    mei_acima_do_limite,
    papel_no_quadro,
    situacao_irregular,
    socio_da_nome_a_empresa,
    socio_recente,
    socios_em_comum,
    valor_atipico,
)

A, B, C = "11222333000181", "44555666000181", "77888999000181"
MAIO = date(2024, 5, 1)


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

    def test_ignora_consorcio(self, contrato, empresa):
        """O CNPJ do consórcio é aberto para assinar o contrato já ganho."""
        cs = [contrato(data_assinatura=date(2024, 6, 1))]
        pela_natureza = empresa(
            A, data_inicio_atividade=date(2024, 5, 1), natureza_juridica="Consórcio de Sociedades"
        )
        pelo_nome = empresa(
            A, data_inicio_atividade=date(2024, 5, 1), razao_social="CONSORCIO VIA NOVA"
        )
        assert empresa_recente(cs, {A: pela_natureza}) == []
        assert empresa_recente(cs, {A: pelo_nome}) == []


class TestCapitalIncompativel:
    def test_ignora_consorcio(self, contrato, empresa):
        cs = [contrato(valor_global=500_000.0)]
        emp = empresa(A, capital_social=1.0, natureza_juridica="Consórcio de Sociedades")
        assert capital_incompativel(cs, {A: emp}) == []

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


def _quadro(emp, qualificacao=None, entrada=None, codigo=None):
    """Preenche qualificação, código e entrada de todos os sócios da empresa fictícia."""
    for s in emp.socios:
        s.qualificacao, s.data_entrada, s.codigo_qualificacao = qualificacao, entrada, codigo
    return emp


class TestSociosEmComumNaEpocaEPapel:
    """Data de entrada no quadro e papel (sócio, administrador, dirigente)."""

    JOAO = [("JOAO DA SILVA", "***123456**")]

    def _cs(self, contrato, data=date(2024, 6, 1)):
        return [
            contrato(fornecedor_documento=A, data_assinatura=data),
            contrato(fornecedor_documento=B, data_assinatura=data),
        ]

    def test_socio_nas_duas_antes_dos_contratos_e_alta(self, contrato, empresa):
        emps = {
            A: _quadro(empresa(A, socios=self.JOAO), "Sócio-Administrador", date(2015, 1, 1)),
            B: _quadro(empresa(B, socios=self.JOAO), "Sócio", date(2023, 3, 1)),
        }
        [alerta] = socios_em_comum(self._cs(contrato), emps)
        assert alerta.severidade == Severidade.ALTA
        assert alerta.evidencias["vinculo"] == "sócio"
        [pessoa] = alerta.evidencias["pessoas"]
        assert pessoa["em_comum_desde"] == "2023-03-01"
        assert "em comum desde 01/03/2023" in alerta.descricao

    def test_vinculo_formado_depois_dos_contratos_cai_para_baixa(self, contrato, empresa):
        emps = {
            A: _quadro(empresa(A, socios=self.JOAO), "Sócio-Administrador", date(2015, 1, 1)),
            B: _quadro(empresa(B, socios=self.JOAO), "Sócio-Administrador", date(2024, 8, 14)),
        }
        [alerta] = socios_em_comum(self._cs(contrato), emps)
        assert alerta.severidade == Severidade.BAIXA
        assert alerta.evidencias["vinculo"] == "posterior"
        assert alerta.evidencias["pessoas"][0]["posterior_aos_contratos"] is True
        assert "depois do último contrato (01/06/2024)" in alerta.descricao

    def test_vinculo_formado_no_meio_do_periodo_conta_e_diz_quantos_antes(self, contrato, empresa):
        cs = [
            contrato(fornecedor_documento=A, data_assinatura=date(2024, 2, 1)),
            contrato(fornecedor_documento=B, data_assinatura=date(2024, 6, 1)),
        ]
        emps = {
            A: _quadro(empresa(A, socios=self.JOAO), "Sócio", date(2015, 1, 1)),
            B: _quadro(empresa(B, socios=self.JOAO), "Sócio", date(2024, 4, 1)),
        }
        [alerta] = socios_em_comum(cs, emps)
        assert alerta.severidade == Severidade.ALTA
        assert "1 dos 2 contratos foram assinados antes de 01/04/2024" in alerta.descricao

    def test_sem_data_de_entrada_conta_como_antes(self, contrato, empresa):
        emps = {A: empresa(A, socios=self.JOAO), B: empresa(B, socios=self.JOAO)}
        [alerta] = socios_em_comum(self._cs(contrato), emps)
        assert alerta.severidade == Severidade.ALTA

    def test_terceira_empresa_que_entrou_depois_nao_derruba_as_outras(self, contrato, empresa):
        cs = [*self._cs(contrato), contrato(fornecedor_documento=C)]
        emps = {
            A: _quadro(empresa(A, socios=self.JOAO), "Sócio", date(2015, 1, 1)),
            B: _quadro(empresa(B, socios=self.JOAO), "Sócio", date(2016, 1, 1)),
            C: _quadro(empresa(C, socios=self.JOAO), "Sócio", date(2025, 1, 1)),
        }
        [alerta] = socios_em_comum(cs, emps)
        assert alerta.fornecedores == [A, B]
        assert alerta.severidade == Severidade.ALTA

    def test_administrador_que_nao_e_socio_e_media(self, contrato, empresa):
        emps = {
            A: _quadro(empresa(A, socios=self.JOAO), "Sócio-Administrador", date(2015, 1, 1)),
            B: _quadro(empresa(B, socios=self.JOAO), "Administrador", date(2016, 1, 1)),
        }
        [alerta] = socios_em_comum(self._cs(contrato), emps)
        assert alerta.severidade == Severidade.MEDIA
        assert "administrador(es) em comum" in alerta.titulo
        assert "gestão em comum" in alerta.descricao

    def test_dirigente_de_associacao_e_cooperativa_e_baixa(self, contrato, empresa):
        emps = {
            A: _quadro(empresa(A, socios=self.JOAO), "Presidente", date(2017, 5, 15)),
            B: _quadro(empresa(B, socios=self.JOAO), "Diretor", date(2023, 3, 15)),
        }
        [alerta] = socios_em_comum(self._cs(contrato), emps)
        assert alerta.severidade == Severidade.BAIXA
        assert alerta.evidencias["vinculo"] == "dirigente"
        assert "associações e cooperativas não têm sócios" in alerta.descricao

    def test_diretor_de_sociedade_anonima_conta_como_administrador(self, contrato, empresa):
        """A S.A. não lista acionistas no quadro da Receita, só diretoria e conselho."""
        emps = {
            A: _quadro(empresa(A, socios=self.JOAO), "Sócio-Administrador", date(2013, 1, 16)),
            B: _quadro(
                empresa(B, socios=self.JOAO, natureza_juridica="Sociedade Anônima Fechada"),
                "Presidente",
                date(2013, 1, 16),
            ),
        }
        [alerta] = socios_em_comum(self._cs(contrato), emps)
        assert alerta.severidade == Severidade.MEDIA
        assert "não os acionistas" in alerta.descricao

    def test_codigo_da_receita_vale_sem_descricao(self, contrato, empresa):
        emps = {
            A: _quadro(empresa(A, socios=self.JOAO), codigo=49),
            B: _quadro(empresa(B, socios=self.JOAO), codigo=5),
        }
        [alerta] = socios_em_comum(self._cs(contrato), emps)
        assert alerta.evidencias["vinculo"] == "administrador"

    def test_papel_mais_forte_entre_as_pessoas_define_a_severidade(self, contrato, empresa):
        socios = [("JOAO", "***1**"), ("MARIA", "***2**")]
        emps = {A: empresa(A, socios=socios), B: empresa(B, socios=socios)}
        emps[A].socios[0].qualificacao = emps[B].socios[0].qualificacao = "Diretor"
        emps[A].socios[1].qualificacao = emps[B].socios[1].qualificacao = "Sócio"
        [alerta] = socios_em_comum(self._cs(contrato), emps)
        assert alerta.severidade == Severidade.ALTA


@pytest.mark.parametrize(
    ("qualificacao", "codigo", "esperado"),
    [
        ("Sócio-Administrador", 49, "sócio"),
        ("Sócio", 22, "sócio"),
        ("Titular Pessoa Física Residente ou Domiciliado no Brasil", 65, "sócio"),
        ("Administrador", 5, "administrador"),
        ("Diretor", 10, "dirigente"),
        ("Presidente", 16, "dirigente"),
        ("Procurador", 17, "dirigente"),
        (None, 49, "sócio"),
        (None, 5, "administrador"),
        (None, 10, "dirigente"),
        (None, None, None),
    ],
)
def test_papel_no_quadro(qualificacao, codigo, esperado):
    socio = Socio(nome="X", qualificacao=qualificacao, codigo_qualificacao=codigo)
    assert papel_no_quadro(socio) == esperado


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


class TestSocioRecenteMudancaDeTipo:
    """Empresário individual (e MEI) não tem quadro de sócios: ao virar sociedade limitada, o
    dono entra no quadro na data da mudança. Casos fictícios."""

    @pytest.fixture(autouse=True)
    def _contratos(self, contrato):
        self.cs = [contrato(data_assinatura=date(2024, 6, 1))]

    def _emp(self, empresa, razao, socios, **kw):
        emp = empresa(A, razao_social=razao, socios=[(n, "***123456**") for n, _ in socios], **kw)
        for s, (_, entrada) in zip(emp.socios, socios, strict=True):
            s.data_entrada = entrada
            s.qualificacao = "Sócio-Administrador"
        return emp

    def _um(self, emp):
        [alerta] = socio_recente(self.cs, {A: emp})
        return alerta

    def test_socio_unico_com_o_nome_da_empresa_e_provavel_mudanca_de_tipo(self, empresa):
        emp = self._emp(empresa, "JOÃO DA SILVA PEREIRA LTDA", [("JOAO DA SILVA PEREIRA", MAIO)])
        alerta = self._um(emp)
        assert alerta.severidade == Severidade.BAIXA  # continua: pode ter havido venda
        assert alerta.evidencias["provavel_mudanca_de_tipo"] is True
        assert "provável mudança de tipo societário" in alerta.descricao
        assert "Junta Comercial" in alerta.descricao

    def test_nome_com_atividade_e_sufixo_me(self, empresa):
        emp = self._emp(empresa, "Maria Souza Lima - Comercial - ME", [("MARIA SOUZA LIMA", MAIO)])
        assert self._um(emp).evidencias.get("provavel_mudanca_de_tipo") is True

    def test_troca_real_de_dono_continua_como_novo_socio(self, empresa):
        emp = self._emp(empresa, "JOAO DA SILVA PEREIRA LTDA", [("CARLOS NOVO DONO", MAIO)])
        alerta = self._um(emp)
        assert alerta.titulo == "Novo sócio pouco antes do contrato"
        assert "provavel_mudanca_de_tipo" not in alerta.evidencias
        assert "mudança de tipo" not in alerta.descricao

    def test_socio_unico_com_nome_diferente_da_empresa(self, empresa):
        emp = self._emp(empresa, "SOLUCOES ALFA LTDA", [("CARLOS NOVO DONO", MAIO)])
        assert "provavel_mudanca_de_tipo" not in self._um(emp).evidencias

    def test_varios_socios_nao_contam_como_mudanca_de_tipo(self, empresa):
        emp = self._emp(
            empresa,
            "JOAO DA SILVA PEREIRA LTDA",
            [("JOAO DA SILVA PEREIRA", MAIO), ("CARLOS NOVO DONO", MAIO)],
        )
        alertas = socio_recente(self.cs, {A: emp})
        assert len(alertas) == 2
        assert not any("provavel_mudanca_de_tipo" in a.evidencias for a in alertas)

    def test_firma_que_anuncia_outros_socios_nao_conta(self, empresa):
        emp = self._emp(empresa, "JOAO DA SILVA E CIA LTDA", [("JOAO DA SILVA", MAIO)])
        assert "provavel_mudanca_de_tipo" not in self._um(emp).evidencias

    def test_ex_mei_com_socio_que_entrou_depois_ganha_aviso(self, empresa):
        emp = self._emp(
            empresa,
            "ALFA SISTEMAS LTDA",
            [("CARLOS NOVO DONO", MAIO)],
            data_exclusao_mei=date(2023, 12, 31),
        )
        alerta = self._um(emp)
        assert alerta.titulo == "Novo sócio pouco antes do contrato"
        assert alerta.evidencias["mei_ate"] == "2023-12-31"
        assert "foi MEI até 31/12/2023" in alerta.descricao

    def test_ex_mei_com_socio_que_entrou_antes_de_sair_do_mei_nao_ganha_aviso(self, empresa):
        emp = self._emp(
            empresa,
            "ALFA SISTEMAS LTDA",
            [("CARLOS NOVO DONO", MAIO)],
            data_exclusao_mei=date(2024, 5, 31),
        )
        assert "mei_ate" not in self._um(emp).evidencias


class TestSocioDaNomeAEmpresa:
    @pytest.mark.parametrize(
        ("razao", "socio", "esperado"),
        [
            ("JOAO DA SILVA LTDA", "JOÃO DA SILVA", True),
            ("JOAO DA SILVA SLU", "JOAO DA SILVA", True),
            ("JOAO DA SILVA EIRELI", "JOAO DA SILVA", True),
            ("12.345.678 JOAO DA SILVA", "JOAO DA SILVA", True),
            ("JOAO DA SILVA TRANSPORTES EPP", "JOAO DA SILVA", True),
            ("JOAO DA SILVA & FILHOS LTDA", "JOAO DA SILVA", False),
            ("JOAO DA SILVA FILHO LTDA", "JOAO DA SILVA", False),
            ("JOAO DA SILVA FILHO LTDA", "JOAO DA SILVA FILHO", True),
            ("JOAO DA SILVA LTDA", "JOAO DA SILVA FILHO", False),
            ("JOAO LTDA", "JOAO", False),
            ("ALFA SISTEMAS LTDA", "JOAO DA SILVA", False),
        ],
    )
    def test_casos(self, razao, socio, esperado):
        assert socio_da_nome_a_empresa(razao, socio) is esperado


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

    def test_limites_por_ano(self):
        from holofote.radar.limites import limite_dispensa

        assert limite_dispensa(2025, "Compras") == (62_725.59, 2025)
        assert limite_dispensa(2026, "Compras") == (65_492.11, 2026)
        assert limite_dispensa(2026, "Obras") == (130_984.20, 2026)
        assert limite_dispensa(2027, "Compras") == (68_817.19, 2027)
        assert limite_dispensa(2027, "Obras e serviços de engenharia") == (137_634.36, 2027)

    def test_ano_sem_limite_cadastrado_avisa(self, contrato):
        from holofote.radar.limites import LIMITES_DISPENSA

        ano = max(LIMITES_DISPENSA) + 1
        cs = [
            contrato(
                valor_global=30_000.0,
                compra_id=f"c{i}",
                modalidade_id=8,
                data_assinatura=date(ano, 3, 1),
            )
            for i in range(3)
        ]
        [alerta] = fracionamento(cs, {})
        assert alerta.evidencias["limite_referencia_ano"] == ano - 1
        assert f"O limite de {ano} ainda não está no Holofote" in alerta.descricao

    def test_modalidade_desconhecida_gera_alerta_baixo(self, contrato):
        cs = [contrato(valor_global=40_000.0, compra_id=f"c{i}") for i in range(3)]
        [alerta] = fracionamento(cs, {})
        assert alerta.severidade == Severidade.BAIXA
        assert alerta.evidencias["modalidade_verificada"] is False

    def test_dispensa_emergencial_nao_e_fracionamento(self, contrato):
        cs = [
            contrato(
                valor_global=40_000.0,
                compra_id=f"c{i}",
                modalidade_id=8,
                amparo_legal="Lei 14.133/2021, Art. 75, VIII",
            )
            for i in range(3)
        ]
        assert fracionamento(cs, {}) == []
        assert candidatos_fracionamento(cs) == set()

    def test_dispensa_por_valor_continua_contando(self, contrato):
        amparos = ["Lei 14.133/2021, Art. 75, II", "Lei 14.133/2021, Art. 75, VIII", None]
        cs = [
            contrato(valor_global=40_000.0, compra_id=f"c{i}", modalidade_id=8, amparo_legal=a)
            for i, a in enumerate(amparos)
        ]
        [alerta] = fracionamento(cs, {})
        assert alerta.evidencias["processos"] == 2
        assert alerta.contratos == [cs[0].id, cs[2].id]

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

    def test_mesma_unidade_gestora_soma(self, contrato):
        cs = [
            contrato(
                valor_global=40_000.0,
                compra_id=f"c{i}",
                modalidade_id=8,
                unidade_codigo="10",
                unidade_nome="FUNDO MUNICIPAL DE SAUDE",
            )
            for i in range(2)
        ]
        [alerta] = fracionamento(cs, {})
        assert alerta.evidencias["unidade_codigo"] == "10"
        assert "pela unidade FUNDO MUNICIPAL DE SAUDE" in alerta.descricao

    def test_unidades_gestoras_diferentes_nao_se_somam(self, contrato):
        cs = [
            contrato(valor_global=40_000.0, compra_id=f"c{i}", modalidade_id=8, unidade_codigo=u)
            for i, u in enumerate(["10", "20", "30"])
        ]
        assert fracionamento(cs, {}) == []
        sem_modalidade = [c.model_copy(update={"modalidade_id": None}) for c in cs]
        assert candidatos_fracionamento(sem_modalidade) == set()

    def test_soma_so_dentro_de_cada_unidade(self, contrato):
        cs = [
            contrato(valor_global=40_000.0, compra_id=f"c{i}", modalidade_id=8, unidade_codigo=u)
            for i, u in enumerate(["10", "10", "20"])
        ]
        [alerta] = fracionamento(cs, {})
        assert alerta.contratos == [cs[0].id, cs[1].id]
        assert alerta.evidencias["processos"] == 2

    def test_sem_unidade_soma_pelo_orgao(self, contrato):
        cs = [contrato(valor_global=40_000.0, compra_id=f"c{i}", modalidade_id=8) for i in range(2)]
        [alerta] = fracionamento(cs, {})
        assert alerta.evidencias["unidade_codigo"] is None
        assert "pela unidade" not in alerta.descricao

    def test_orgaos_diferentes_nao_se_somam(self, contrato):
        cs = [
            contrato(valor_global=40_000.0, compra_id=f"c{i}", modalidade_id=8, orgao_cnpj=o)
            for i, o in enumerate(["00000000000191", "00000000000272"])
        ]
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

    def test_salas_diferentes_do_mesmo_predio_nao_sao_mesmo_endereco(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=d) for d in (A, B)]
        end = dict(cep="73820000", logradouro="Av Central", numero="100")
        emps = {
            A: empresa(A, complemento="SALA 101 TORRE 2", **end),
            B: empresa(B, complemento="SALA 202 TORRE 2", **end),
        }
        assert contato_em_comum(cs, emps) == []

    def test_mesma_sala_escrita_diferente_e_mesmo_endereco(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=d) for d in (A, B, C)]
        end = dict(cep="73820000", logradouro="Av Central", numero="100")
        emps = {
            A: empresa(A, complemento="Sala 01", **end),
            B: empresa(B, complemento="SALA 1", **end),
            C: empresa(C, complemento="SALA 2", **end),
        }
        [alerta] = contato_em_comum(cs, emps)
        assert alerta.fornecedores == [A, B]

    def test_complemento_so_de_um_lado_continua_mesmo_endereco(self, contrato, empresa):
        cs = [contrato(fornecedor_documento=d) for d in (A, B)]
        end = dict(cep="73820000", logradouro="Rua 1", numero="10")
        emps = {A: empresa(A, complemento="SALA 01", **end), B: empresa(B, **end)}
        assert len(contato_em_comum(cs, emps)) == 1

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
