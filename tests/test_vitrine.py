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
    assert "Novos na semana" in html and "<svg" in html
    assert "ALFA MERENDA" not in html and "JOANA PRADO" not in html
    assert not any(c in html for a in rel.alertas for c in a.contratos)
    um = gerar_vitrine("Vila Serena", hist[:1])
    assert "a partir da segunda análise" in um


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
