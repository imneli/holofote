"""O bloco "Como conferir" do resumo em Markdown (corpo das issues do vigia)."""

import re

from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.lai import alertas_numerados
from holofote.relatorio_md import gerar_markdown


def test_cada_indicio_tem_numero_do_lai_e_como_conferir():
    rel = relatorio_demo()
    md = gerar_markdown(rel)
    total = len(alertas_numerados(rel))
    assert md.count("<summary>Como conferir</summary>") == total
    assert md.count("</details>") == total
    # o número do indício é o mesmo do holofote lai / explicar / âncora do HTML
    for n in range(1, total + 1):
        assert f"`#{n}` " in md and f"lai ANALISE.json --alerta {n}`" in md


def test_numeracao_bate_com_o_lai_no_regional():
    reg = relatorio_regional_demo()
    md = gerar_markdown(reg, arquivo="dados/ultima-analise.json")
    numerados = alertas_numerados(reg)
    for n, _, a in numerados:
        bloco = md.split(f"`#{n}` ", 1)[1].split("</details>", 1)[0]
        assert a.titulo.split(" ")[0] in bloco
        assert f"holofote lai dados/ultima-analise.json --alerta {n}" in bloco


def test_links_do_bloco_sao_oficiais():
    md = gerar_markdown(relatorio_demo())
    for url in re.findall(r"\]\((https?://[^)]+)\)", md):
        host = url.split("/")[2]
        assert host.endswith((".gov.br", ".jus.br")) or host == "github.com", url


def test_sem_espaco_tira_o_bloco_antes_de_tirar_o_indicio():
    rel = relatorio_demo()
    completo = gerar_markdown(rel)
    total = len(alertas_numerados(rel))
    # Apertando o limite, algum indício perde o bloco "Como conferir" e continua listado: o
    # bloco sai antes do indício. O tamanho exato depende da demo, então procura o ponto.
    viu_bloco_sair_antes = False
    for pct in range(95, 25, -5):
        limite = len(completo) * pct // 100
        apertado = gerar_markdown(rel, limite=limite)
        assert len(apertado) <= limite
        if apertado.count("`#") > apertado.count("Como conferir"):
            viu_bloco_sair_antes = True
            assert apertado.count("Como conferir") < total
            break
    assert viu_bloco_sair_antes
