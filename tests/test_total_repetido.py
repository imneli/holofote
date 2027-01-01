"""Empenhos que repetem o total da compra no valor global (radar/credenciamento.py).

Casos fictícios, inspirados no falso positivo de `valor_atipico` da segunda medição de
precisão (docs/precisao.md): dois empenhos da mesma compra e do mesmo fornecedor, cada um
publicado no PNCP com o total da compra, quando o valor de cada um estava no valor inicial.
"""

from datetime import date

from holofote.fontes.pncp import contrato_de_pncp
from holofote.modelos import Alerta, Severidade
from holofote.radar.analise import ranquear
from holofote.radar.coleta.receita import compras_de_valor
from holofote.radar.credenciamento import TotalRepetido, total_repetido, valores_para_regras
from holofote.radar.regras import (
    capital_incompativel,
    concentracao_fornecedor,
    mei_acima_do_limite,
    valor_atipico,
)

A, B = "11222333000181", "44555666000181"
COMPRA = "00000000000191-1-000086/2025"
TOTAL = 1_000_000.0


def _empenho(contrato, inicial, total=TOTAL, doc=A, compra=COMPRA, **kw):
    """Nota de empenho publicada com o total da compra no valor global."""
    base = dict(
        fornecedor_documento=doc,
        tipo="Empenho",
        valor_global=total,
        valor_inicial=inicial,
        compra_id=compra,
        categoria="Compras",
        data_assinatura=date(2026, 2, 1),
    )
    return contrato(**(base | kw))


def _tipicos(contrato):
    valores = (5_000, 8_000, 10_000, 12_000, 15_000, 20_000, 25_000, 30_000, 40_000, 50_000)
    return [contrato(fornecedor_documento=B, valor_global=float(v)) for v in valores]


class TestDeteccao:
    def test_valores_iniciais_que_repartem_o_total_corrigem_o_valor(self, contrato):
        pequeno, grande = _empenho(contrato, 50_000.0), _empenho(contrato, 950_000.0)
        achado = total_repetido([pequeno, grande])
        assert achado.corrigidos == {pequeno.id: 50_000.0, grande.id: 950_000.0}
        assert achado.repetidos == achado.so_o_total == set()

    def test_total_da_compra_sem_valores_iniciais_entra_uma_vez(self, contrato):
        cs = [
            _empenho(contrato, TOTAL, compra_valor_homologado=TOTAL),
            _empenho(contrato, TOTAL, compra_valor_homologado=TOTAL),
        ]
        achado = total_repetido(cs)
        assert achado == TotalRepetido(repetidos={cs[1].id}, so_o_total={cs[0].id})

    def test_contrato_publicado_com_o_seu_empenho_entra_uma_vez(self, contrato):
        empenho = _empenho(contrato, TOTAL, compra_valor_homologado=TOTAL)
        termo = _empenho(
            contrato, TOTAL, tipo="Contrato (termo inicial)", compra_valor_homologado=TOTAL
        )
        # Fica o contrato, que tem o valor dele; o empenho sai da conta.
        assert total_repetido([empenho, termo]) == TotalRepetido(repetidos={empenho.id})

    def test_valores_iguais_que_nao_sao_o_total_da_compra_continuam(self, contrato):
        # Parcelas mensais do mesmo valor: a compra vale 12 delas.
        cs = [
            _empenho(contrato, 15_000.0, total=15_000.0, compra_valor_homologado=180_000.0)
            for _ in range(12)
        ]
        assert total_repetido(cs) == TotalRepetido()
        assert valores_para_regras(cs).contados == cs

    def test_sem_os_dados_da_compra_nao_tira_da_conta(self, contrato):
        cs = [_empenho(contrato, TOTAL), _empenho(contrato, TOTAL)]
        assert total_repetido(cs) == TotalRepetido()

    def test_fornecedores_diferentes_nao_formam_grupo(self, contrato):
        cs = [_empenho(contrato, 50_000.0), _empenho(contrato, 950_000.0, doc=B)]
        assert total_repetido(cs) == TotalRepetido()

    def test_contrato_sozinho_com_aditivo_continua(self, contrato):
        # Valor global acima do inicial num contrato só é aditivo, não total repetido.
        c = _empenho(contrato, 600_000.0, compra_valor_homologado=TOTAL)
        assert total_repetido([c]) == TotalRepetido()

    def test_soma_que_nao_fecha_nao_corrige(self, contrato):
        cs = [_empenho(contrato, 50_000.0), _empenho(contrato, 900_000.0)]
        assert total_repetido(cs) == TotalRepetido()

    def test_centavos_iguais_nao_sao_reparticao(self, contrato):
        # Seis contratos de R$ 0,01 com valor inicial de R$ 0,01: a tolerância de um centavo
        # por contrato não pode transformar isso em repartição.
        cs = [_empenho(contrato, 0.01, total=0.01) for _ in range(6)]
        assert total_repetido(cs) == TotalRepetido()

    def test_valor_corrigido_guarda_o_publicado(self, contrato):
        pequeno, grande = _empenho(contrato, 50_000.0), _empenho(contrato, 950_000.0)
        valores = valores_para_regras([pequeno, grande])
        assert [c.valor_global for c in valores.contados] == [50_000.0, 950_000.0]
        assert valores.publicados == {pequeno.id: TOTAL, grande.id: TOTAL}


class TestValorAtipico:
    def test_empenho_pequeno_com_o_total_repetido_nao_vira_alerta(self, contrato):
        pequeno, grande = _empenho(contrato, 50_000.0), _empenho(contrato, 950_000.0)
        alertas = valor_atipico([*_tipicos(contrato), pequeno, grande], {})
        # O grande continua muito acima do típico, agora com o valor dele.
        [alerta] = alertas
        assert alerta.contratos == [grande.id]
        assert alerta.evidencias["valor_publicado"] == TOTAL
        assert "R$ 950.000,00" in alerta.descricao
        assert "valor inicial" in alerta.descricao

    def test_sem_o_valor_de_cada_um_nenhum_vira_alerta(self, contrato):
        cs = [
            _empenho(contrato, TOTAL, compra_valor_estimado=TOTAL),
            _empenho(contrato, TOTAL, compra_valor_estimado=TOTAL),
        ]
        assert valor_atipico([*_tipicos(contrato), *cs], {}) == []

    def test_contrato_publicado_com_o_seu_empenho_vira_um_alerta(self, contrato):
        termo = _empenho(
            contrato, TOTAL, tipo="Contrato (termo inicial)", compra_valor_homologado=TOTAL
        )
        empenho = _empenho(contrato, TOTAL, compra_valor_homologado=TOTAL)
        [alerta] = valor_atipico([*_tipicos(contrato), termo, empenho], {})
        assert alerta.contratos == [termo.id]


class TestContratoComOSeuEmpenho:
    """Contrato publicado junto com a sua nota de empenho, os dois com o mesmo valor, que não
    é o total da compra (a compra tem outros lotes ou outros fornecedores)."""

    def _par(self, contrato, valor=800_000.0):
        compra = 3 * valor  # a compra tem outros lotes: o valor não é o total dela
        termo = _empenho(
            contrato,
            valor,
            total=valor,
            tipo="Contrato (termo inicial)",
            compra_valor_homologado=compra,
        )
        empenho = _empenho(contrato, valor, total=valor, compra_valor_homologado=compra)
        return termo, empenho

    def test_empenho_sai_e_o_contrato_fica(self, contrato):
        termo, empenho = self._par(contrato)
        achado = total_repetido([termo, empenho])
        assert achado.do_contrato == {empenho.id}
        assert achado.repetidos == achado.so_o_total == set()
        assert achado.corrigidos == {}

    def test_soma_do_fornecedor_conta_o_valor_uma_vez(self, contrato, empresa):
        termo, empenho = self._par(contrato)
        [alerta] = capital_incompativel([termo, empenho], {A: empresa(A, capital_social=10_000.0)})
        assert alerta.evidencias["valor_total"] == 800_000.0  # e não 1,6 milhão
        assert alerta.evidencias["empenho_do_contrato_fora"] == [empenho.id]
        assert "junto com o seu contrato" in alerta.descricao

    def test_vira_um_alerta_so(self, contrato):
        termo, empenho = self._par(contrato)
        [alerta] = valor_atipico([*_tipicos(contrato), termo, empenho], {})
        assert alerta.contratos == [termo.id]

    def test_so_tantos_empenhos_quantos_contratos_saem(self, contrato):
        termo, empenho = self._par(contrato)
        outro = _empenho(contrato, 800_000.0, total=800_000.0, compra_valor_homologado=2.4e6)
        achado = total_repetido([termo, empenho, outro])
        assert len(achado.do_contrato) == 1  # o segundo empenho pode ser outro pagamento

    def test_dois_empenhos_sem_contrato_continuam_na_conta(self, contrato):
        cs = [
            _empenho(contrato, 300_000.0, total=300_000.0, compra_valor_homologado=TOTAL),
            _empenho(contrato, 300_000.0, total=300_000.0, compra_valor_homologado=TOTAL),
        ]
        assert total_repetido(cs) == TotalRepetido()  # parcelas do mesmo valor, por exemplo

    def test_dois_contratos_sem_empenho_continuam_na_conta(self, contrato):
        cs = [
            _empenho(
                contrato, 300_000.0, total=300_000.0, tipo="Contrato", compra_valor_homologado=TOTAL
            )
            for _ in range(2)
        ]
        assert total_repetido(cs) == TotalRepetido()


class TestSomas:
    def test_capital_soma_o_valor_inicial(self, contrato, empresa):
        cs = [_empenho(contrato, 50_000.0), _empenho(contrato, 950_000.0)]
        [alerta] = capital_incompativel(cs, {A: empresa(A, capital_social=10_000.0)})
        assert alerta.evidencias["valor_total"] == TOTAL  # e não 2x o total
        assert alerta.evidencias["valor_inicial_usado"] == {cs[0].id: 50_000.0, cs[1].id: 950_000.0}
        assert "valor inicial de cada um" in alerta.descricao

    def test_capital_conta_uma_vez_o_total_sem_valor_de_cada_um(self, contrato, empresa):
        cs = [
            _empenho(contrato, TOTAL, compra_valor_homologado=TOTAL),
            _empenho(contrato, TOTAL, compra_valor_homologado=TOTAL),
            _empenho(contrato, TOTAL, compra_valor_homologado=TOTAL),
        ]
        outro = contrato(fornecedor_documento=A, valor_global=300_000.0)
        [alerta] = capital_incompativel([*cs, outro], {A: empresa(A, capital_social=10_000.0)})
        assert alerta.contratos == [cs[0].id, outro.id]
        assert alerta.evidencias["valor_total"] == TOTAL + 300_000.0  # e não 3x o total
        assert alerta.evidencias["total_repetido_fora"] == [cs[1].id, cs[2].id]
        assert "2 contrato(s) ou empenho(s) repetem o total da compra" in alerta.descricao

    def test_mei_soma_o_valor_inicial(self, contrato, empresa):
        cs = [
            _empenho(contrato, 30_000.0, total=70_000.0),
            _empenho(contrato, 40_000.0, total=70_000.0),
        ]
        # Publicado, somaria R$ 140 mil; com o valor de cada um, R$ 70 mil (abaixo do limite).
        assert mei_acima_do_limite(cs, {A: empresa(A, mei=True)}) == []

    def test_concentracao_conta_o_total_sem_valor_uma_vez(self, contrato):
        cs = [
            _empenho(contrato, 5_000_000.0, total=5_000_000.0, compra_valor_homologado=5e6)
            for _ in range(2)
        ]
        cs += [contrato(fornecedor_documento=B, valor_global=600_000.0) for _ in range(9)]
        # Publicado, A teria 10 de 15,4 milhões (65%); com o total uma vez, B fica com 52%.
        [alerta] = concentracao_fornecedor(cs, {})
        assert alerta.fornecedores == [B]
        assert alerta.evidencias["fatia"] == round(5_400_000 / 10_400_000, 3)

    def test_ranking_soma_o_valor_inicial(self, contrato):
        cs = [_empenho(contrato, 50_000.0), _empenho(contrato, 950_000.0)]
        alerta = Alerta(
            regra="empresa_recente",
            severidade=Severidade.MEDIA,
            titulo="t",
            descricao="d",
            fornecedores=[A],
        )
        [r] = ranquear([alerta], cs, {})
        assert r.valor_contratado == TOTAL


def test_compra_do_total_repetido_apontado_e_consultada(contrato, empresa):
    # Sem os dados da compra o total repetido conta; o alerta que ele daria faz a análise
    # consultar a compra, e com ela o total sai da conta.
    cs = [_empenho(contrato, TOTAL), _empenho(contrato, TOTAL)]
    assert compras_de_valor(cs, {A: empresa(A, capital_social=10_000.0)}) == {COMPRA}


def test_conector_le_o_valor_inicial_do_empenho():
    c = contrato_de_pncp(
        {
            "numeroControlePNCP": "00000000000191-2-000675/2026",
            "orgaoEntidade": {"cnpj": "00000000000191", "razaoSocial": "PREFEITURA"},
            "tipoContrato": {"id": 7, "nome": "Empenho"},
            "niFornecedor": A,
            "nomeRazaoSocialFornecedor": "FORNECEDOR A LTDA",
            "valorInicial": 50_000.0,
            "valorParcela": TOTAL,
            "numeroParcelas": 1,
            "valorGlobal": TOTAL,
            "numeroControlePncpCompra": COMPRA,
        }
    )
    assert (c.tipo, c.valor_global, c.valor_inicial) == ("Empenho", TOTAL, 50_000.0)
