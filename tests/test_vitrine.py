import re
from datetime import timedelta

from holofote import cli
from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.radar.novidades import marcar_novos
from holofote.vitrine import gerar_vitrine, registrar, resumir


def test_resumo_so_tem_numeros():
    rel = relatorio_demo()
    r = resumir(rel)
    assert r.contratos == rel.total_contratos and r.indicios == len(rel.alertas)
    assert sum(r.por_regra.values()) == r.indicios == sum(r.por_severidade.values())
    assert r.novos is None and r.orgaos == 1
    texto = r.model_dump_json()
    for a in rel.alertas:  # nenhum CNPJ, contrato ou nome sai no resumo
        for dado in [*a.fornecedores, *a.contratos]:
            assert dado not in texto


def test_resumo_regional_conta_orgaos_e_rede():
    reg = relatorio_regional_demo()
    r = resumir(reg)
    assert r.orgaos == len(reg.relatorios)
    assert r.indicios == sum(len(x.alertas) for x in reg.relatorios) + len(reg.alertas_rede)


def test_historico_substitui_a_mesma_data(tmp_path):
    arq = tmp_path / "dados" / "historico.jsonl"
    rel = relatorio_demo()
    registrar(arq, resumir(rel))
    rel.data_final += timedelta(days=7)
    marcar_novos(rel, relatorio_demo())
    registrar(arq, resumir(rel))
    semanas = registrar(arq, resumir(rel))  # mesma semana de novo
    assert len(semanas) == 2 and semanas[-1].novos == 0
    assert len(arq.read_text().splitlines()) == 2


def test_pagina_sem_nomes_e_com_grafico(tmp_path):
    rel = relatorio_demo()
    hist = [resumir(rel)]
    rel.data_final += timedelta(days=7)
    marcar_novos(rel, relatorio_demo())
    hist.append(resumir(rel))
    html = gerar_vitrine("Vila Serena (FICTÍCIA)", hist)
    assert "Pontos para conferir" in html and "Novos na semana" in html and "<svg" in html
    assert "ALFA MERENDA" not in html and "JOANA PRADO" not in html
    assert not any(c in html for a in rel.alertas for c in a.contratos)
    um = gerar_vitrine("Vila Serena", hist[:1])
    assert "A evolução aparece a partir da segunda semana" in um
    assert 'class="evol"' not in um and "<polyline" not in um


def test_cli_vitrine(tmp_path, monkeypatch):
    analise = tmp_path / "a.json"
    analise.write_text(relatorio_demo().model_dump_json(), encoding="utf-8")
    saida, hist = tmp_path / "v.html", tmp_path / "h.jsonl"
    monkeypatch.setattr(
        "sys.argv",
        ["holofote", "vitrine", str(analise), "--titulo", "Vila Serena", "--historico",
         str(hist), "--html", str(saida)],
    )  # fmt: skip
    cli.main()
    assert "Vila Serena" in saida.read_text(encoding="utf-8") and hist.exists()


def test_indice_soma_os_vigias():
    from holofote.vitrine import gerar_indice

    a, b = resumir(relatorio_demo()), resumir(relatorio_regional_demo())
    html = gerar_indice([("Vila Serena", "vila/", a), ("Região", "regiao/", b)])
    assert 'href="vila/"' in html and 'href="regiao/"' in html
    assert f"<b>{a.contratos + b.contratos}</b>" in html


def test_cli_cria_pasta_da_saida(tmp_path):
    """A primeira rodada de um vigia ainda não tem a pasta vitrine/."""
    from holofote.cli import _salvar

    destino = tmp_path / "vitrine" / "index.html"
    _salvar(str(destino), "<html></html>")
    assert destino.read_text(encoding="utf-8") == "<html></html>"


def test_cli_indice_monta_a_entrada_com_as_cidades_que_tem_historico(tmp_path, capsys, monkeypatch):
    import json

    from holofote.cli import main
    from holofote.demo import relatorio_demo
    from holofote.vitrine import registrar, resumir

    registrar(tmp_path / "cidade-a" / "historico.jsonl", resumir(relatorio_demo()))
    cidades = tmp_path / "cidades.json"
    cidades.write_text(
        json.dumps(
            [
                {"slug": "cidade-a", "titulo": "Cidade A (XX)"},
                {"slug": "sem-dados", "titulo": "Sem Dados (YY)"},
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv", ["holofote", "indice", str(tmp_path), "--cidades", str(cidades)]
    )
    main()
    pagina = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Cidade A (XX)" in pagina and 'href="cidade-a/"' in pagina
    assert "Sem Dados" not in pagina
    assert (tmp_path / ".nojekyll").exists()
    assert "sem histórico para sem-dados" in capsys.readouterr().err


def _semana(dia: int, indicios: int, graves: int, novos: int | None = 0):
    from datetime import date

    from holofote.vitrine import ResumoPublico

    return ResumoPublico(
        data=date(2026, 1, 5) + timedelta(weeks=dia),
        dias=91,
        orgaos=2,
        contratos=900 + indicios,
        valor_total=1.5e7,
        fornecedores=321,
        fornecedores_com_indicio=min(indicios, 321),
        indicios=indicios,
        novos=novos,
        por_severidade={"baixa": 0, "media": indicios - graves, "alta": graves},
        por_regra={
            k: v
            for k, v in {"valor_atipico": indicios - graves, "empresa_punida": graves}.items()
            if v
        },
    )


def test_evolucao_com_duas_semanas_tem_linhas_legenda_e_tabela():
    hist = [_semana(0, 40, 6, None), _semana(1, 47, 9, 7)]
    html = gerar_vitrine("Vila Serena", hist)
    assert 'class="evol"' in html and html.count('class="linha ') == 2
    assert html.count('class="sem"') == 2  # um alvo de dica por semana
    assert "Semana até 12/01/2026: 47 pontos para conferir, 9 graves, 7 novos" in html
    assert "sem semana anterior para comparar" in html  # novos nulo na primeira
    assert "<td>12/01/2026</td>" in html and "<td>05/01/2026</td>" in html
    assert 'aria-label="Pontos para conferir por semana' in html


def test_evolucao_com_zeros_nao_quebra():
    hist = [_semana(0, 0, 0), _semana(1, 0, 0), _semana(2, 3, 0, None)]
    html = gerar_vitrine("Vila Serena", hist)
    sem_estilo = re.sub(r"<style>.*?</style>", "", html, flags=re.S)  # fontes em base64
    assert 'class="evol"' in html and "nan" not in sem_estilo.lower()
    pagina = gerar_vitrine("Vila Serena", hist[:2])
    assert 'class="linha total" points="0.00,100.00 100.00,100.00"' in pagina


def test_evolucao_mostra_so_as_ultimas_semanas():
    from holofote.vitrine import SEMANAS_NO_GRAFICO

    hist = [_semana(i, 10 + i, i % 3) for i in range(SEMANAS_NO_GRAFICO + 10)]
    html = gerar_vitrine("Vila Serena", hist)
    assert html.count('class="sem"') == SEMANAS_NO_GRAFICO
    assert f"Últimas {SEMANAS_NO_GRAFICO} de {len(hist)} semanas" in html
    assert f"{hist[0].data:%d/%m/%Y}" not in html


def test_evolucao_escapa_o_titulo_e_so_mostra_numeros():
    hist = [_semana(0, 12, 2), _semana(1, 15, 3)]
    html = gerar_vitrine('<script>alert("x")</script> & Cia', hist)
    assert "<script>" not in html and "&lt;script&gt;" in html
    # Só números agregados no gráfico e na tabela: nada de nomes de regra ou campos livres.
    inicio, fim = html.index('<div class="evolucao">'), html.index("</details>")
    trecho = html[inicio:fim]
    assert "valor_atipico" not in trecho and "empresa_punida" not in trecho
    assert "R$" not in trecho and "321" not in trecho  # nem valor, nem total de fornecedores


def test_indice_com_historico_ganha_minilinha():
    from holofote.vitrine import gerar_indice

    hist = [_semana(i, 10 + i, 1) for i in range(15)]
    html = gerar_indice([("A <b>", "a/", hist), ("B", "b/", hist[:1]), ("C", "c/", hist[-1])])
    assert html.count('class="mini"') == 1 and "últimas 12 semanas" in html
    assert "A &lt;b&gt;" in html and "de 13 para 24" in html
    assert "<b>58</b>" in html  # soma da última semana das três cidades
