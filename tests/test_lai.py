from datetime import date

import pytest

from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.lai import alertas_numerados, documentos, link_contrato, pedido
from holofote.util import formatar_cnpj

HOJE = date(2026, 12, 16)


def _numero(rel, regra):
    return next(n for n, _, a in alertas_numerados(rel) if a.regra == regra)


def test_numeracao_comeca_em_1_e_cobre_todos_os_alertas():
    rel = relatorio_demo()
    numerados = alertas_numerados(rel)
    assert [n for n, _, _ in numerados] == list(range(1, len(rel.alertas) + 1))


def test_pedido_cita_a_lai_o_prazo_e_os_contratos():
    rel = relatorio_demo()
    n = _numero(rel, "aditivo_acima_do_limite")
    texto = pedido(rel, n, hoje=HOJE)
    assert "Lei nº 12.527/2011" in texto
    assert "20 (vinte) dias" in texto
    assert "art. 10, § 3º" in texto  # não precisa dizer o motivo
    assert "https://pncp.gov.br/app/contratos/" in texto
    assert "termos aditivos" in texto
    assert "16/12/2026" in texto
    assert texto.startswith("Ao Serviço de Informação ao Cidadão (SIC) de MUNICIPIO DE VILA")


def test_pedido_e_neutro():
    rel = relatorio_demo()
    for n, _, alerta in alertas_numerados(rel):
        texto = pedido(rel, n, hoje=HOJE).lower()
        for palavra in ("suspeit", "fraude", "irregular", "indício", "não encontrado"):
            assert palavra not in texto, (alerta.regra, palavra)
        # nem o nome do fornecedor nem a conclusão do radar vão no pedido
        assert alerta.titulo.lower() not in texto or not alerta.contratos


def test_cada_regra_pede_documentos_proprios():
    assert "pesquisa de preços" in " ".join(documentos("remedio_acima_do_teto_cmed"))
    assert "ANP" in " ".join(documentos("combustivel_acima_da_anp"))
    assert "art. 94" in " ".join(documentos("contrato_fora_do_pncp"))
    assert documentos("regra_que_nao_existe")  # cai no pedido padrão


def test_alerta_de_rede_vai_para_um_orgao_dos_contratos():
    reg = relatorio_regional_demo()
    n = _numero(reg, "rede_entre_orgaos")
    texto = pedido(reg, n, hoje=HOJE)
    orgaos = {r.orgao_cnpj for r in reg.relatorios}
    assert any(formatar_cnpj(o) in texto for o in orgaos)


def test_numero_invalido():
    with pytest.raises(ValueError, match="não há alerta 999"):
        pedido(relatorio_demo(), 999)


def test_link_contrato():
    assert link_contrato("12345678000195-2-000042/2024") == (
        "https://pncp.gov.br/app/contratos/12345678000195/2024/42"
    )
    assert link_contrato("estranho") == "estranho"


def test_formatar_cnpj():
    assert formatar_cnpj("12345678000195") == "12.345.678/0001-95"
    assert formatar_cnpj("123") == "123"
