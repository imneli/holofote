"""O demo precisa ser fictício de verdade e exercitar o máximo de regras possível."""

from holofote.demo import coleta_demo, relatorio_demo
from holofote.relatorio_html import gerar_html
from holofote.util import cnpj_valido


def test_nenhum_cnpj_do_demo_pode_ser_real():
    coleta = coleta_demo()
    cnpjs = {coleta.cnpj_orgao} | set(coleta.empresas)
    cnpjs |= {c.fornecedor_documento for c in coleta.contratos}
    assert cnpjs
    assert not any(cnpj_valido(c) for c in cnpjs)


def test_demo_dispara_varias_regras_e_tem_cadastro_completo():
    rel = relatorio_demo()
    regras = {a.regra for a in rel.alertas}
    assert {
        "empresa_recente",
        "capital_incompativel",
        "situacao_irregular",
        "socios_em_comum",
        "contato_em_comum",
        "mei_acima_do_limite",
        "fracionamento",
        "socio_recente",
    } <= regras
    assert rel.cnpjs_nao_verificados == []
    assert not rel.grafo.vazio


def test_demo_gera_html():
    html = gerar_html(relatorio_demo())
    assert "VILA SERENA" in html
    assert "Onde olhar primeiro" in html
