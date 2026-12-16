"""O demo precisa ser fictício de verdade e exercitar o máximo de regras possível."""

from holofote.demo import coleta_demo, relatorio_demo
from holofote.relatorio_html import gerar_html
from holofote.util import cnpj_valido


def test_nenhum_cnpj_do_demo_pode_ser_real():
    coleta = coleta_demo()
    cnpjs = {coleta.cnpj_orgao} | set(coleta.empresas)
    cnpjs |= {c.fornecedor_documento for c in coleta.contratos}
    cnpjs |= {e.fornecedor_documento for e in coleta.diario.extratos}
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
        "combustivel_acima_da_anp",
        "aditivo_acima_do_limite",
        "remedio_acima_do_teto_cmed",
        "contrato_fora_do_pncp",
    } <= regras
    (fora,) = [a for a in rel.alertas if a.regra == "contrato_fora_do_pncp"]
    assert "31/2024" in fora.titulo  # o contrato que também está no PNCP não dispara
    assert rel.cnpjs_nao_verificados == []
    assert not rel.grafo.vazio


def test_demo_gera_html():
    html = gerar_html(relatorio_demo())
    assert "VILA SERENA" in html
    assert "Onde olhar primeiro" in html


def test_demo_regional_mostra_o_grupo_nas_tres_prefeituras():
    from holofote.demo import relatorio_regional_demo
    from holofote.relatorio_html import gerar_html_regional

    rel = relatorio_regional_demo()
    assert len(rel.orgaos) == 3
    assert len(rel.grupos) == 1
    grupo = rel.grupos[0]
    assert grupo.severidade == "alta"
    assert len(grupo.empresas) == 3 and len(grupo.orgaos) == 3
    assert set(grupo.disputados) == set(grupo.orgaos)
    # cada empresa só aparece nos órgãos onde foi contratada
    assert all(len(v) == 2 for v in grupo.valores.values())
    assert grupo.valor_total == sum(sum(v.values()) for v in grupo.valores.values())
    html = gerar_html_regional(rel)
    assert "Grupos que circulam entre órgãos" in html
