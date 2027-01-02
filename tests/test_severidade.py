"""Filtro --severidade: só a severidade pedida ou mais graves, usando os dados do demo."""

import csv
import json

import pytest

from holofote import cli
from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.lai import alertas_numerados

ORDEM = {"baixa": 0, "media": 1, "alta": 2}


def _rodar(monkeypatch, capsys, *argumentos):
    monkeypatch.setattr("sys.argv", ["holofote", *argumentos])
    cli.main()
    return capsys.readouterr()


def _esperados(rel, minimo):
    return [a for a in rel.alertas if ORDEM[a.severidade] >= ORDEM[minimo]]


@pytest.mark.parametrize("comando", ["radar", "rede", "demo"])
def test_comandos_aceitam_severidade(comando):
    extras = ["--de", "2024-01-01", "--ate", "2024-12-31"] if comando != "demo" else []
    cnpj = ["00000000000100"] if comando == "radar" else []
    args = cli._parser().parse_args([comando, *cnpj, *extras, "--severidade", "media"])
    assert args.severidade == "media"


@pytest.mark.parametrize("minimo", ["alta", "media", "baixa"])
def test_filtro_inclui_o_corte_e_mais_graves_sem_mexer_no_original(minimo):
    rel = relatorio_demo()
    original = list(rel.alertas)
    filtrado = cli._filtrar_por_severidade(rel, minimo)
    assert filtrado.alertas == _esperados(rel, minimo)
    assert rel.alertas == original  # o modelo original continua completo
    assert filtrado.total_contratos == rel.total_contratos
    assert filtrado.valor_total == rel.valor_total


def test_terminal_mostra_so_alertas_do_corte_ou_mais_graves(monkeypatch, capsys):
    rel = relatorio_demo()
    saida = _rodar(monkeypatch, capsys, "demo", "--severidade", "alta").out
    for alerta in rel.alertas:
        assert (alerta.titulo in saida) == (alerta.severidade == "alta")


def test_terminal_media_inclui_graves_e_medios(monkeypatch, capsys):
    rel = relatorio_demo()
    saida = _rodar(monkeypatch, capsys, "demo", "--severidade", "media").out
    for alerta in rel.alertas:
        assert (alerta.titulo in saida) == (ORDEM[alerta.severidade] >= ORDEM["media"])


def test_json_continua_completo_com_severidade(monkeypatch, capsys):
    rel = relatorio_demo()
    saida = _rodar(monkeypatch, capsys, "demo", "--severidade", "alta", "--json").out
    dados = json.loads(saida)
    assert len(dados["alertas"]) == len(rel.alertas)
    assert {a["severidade"] for a in dados["alertas"]} == {"alta", "media", "baixa"}


@pytest.mark.parametrize("regional", [False, True])
def test_csv_filtra_alertas(tmp_path, monkeypatch, capsys, regional):
    caminho = tmp_path / "alertas.csv"
    argumentos = ["demo", "--severidade", "media", "--csv", str(caminho)]
    if regional:
        argumentos.append("--rede")
    _rodar(monkeypatch, capsys, *argumentos)
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        linhas = list(csv.DictReader(arquivo, delimiter=";"))
    if regional:
        reg = relatorio_regional_demo()
        esperadas = [
            a
            for a in [*reg.alertas_rede, *(a for r in reg.relatorios for a in r.alertas)]
            if ORDEM[a.severidade] >= ORDEM["media"]
        ]
    else:
        esperadas = _esperados(relatorio_demo(), "media")
    assert len(linhas) == len(esperadas)
    assert {linha["severidade"] for linha in linhas} <= {"alta", "media"}


def test_markdown_regional_filtrado_preserva_numeracao_do_lai(tmp_path, monkeypatch, capsys):
    reg = relatorio_regional_demo()
    caminho = tmp_path / "resumo.md"
    _rodar(
        monkeypatch,
        capsys,
        "demo",
        "--rede",
        "--severidade",
        "media",
        "--markdown",
        str(caminho),
    )
    md = caminho.read_text(encoding="utf-8")
    for n, _, alerta in alertas_numerados(reg):
        if ORDEM[alerta.severidade] >= ORDEM["media"]:
            assert f"`#{n}` **{alerta.titulo}**" in md
            assert f"lai ANALISE.json --alerta {n}`" in md
    baixos = [n for n, _, a in alertas_numerados(reg) if a.severidade == "baixa"]
    assert baixos and all(f"`#{n}` " not in md for n in baixos)  # os baixos ficaram de fora
    depois = [n for n, _, a in alertas_numerados(reg) if n > baixos[0] and a.severidade != "baixa"]
    assert depois and f"`#{depois[0]}` " in md  # quem vem depois manteve o número original


def test_html_regional_filtrado_preserva_ancoras_e_numeracao(tmp_path, monkeypatch, capsys):
    reg = relatorio_regional_demo()
    caminho = tmp_path / "relatorio.html"
    _rodar(
        monkeypatch,
        capsys,
        "demo",
        "--rede",
        "--severidade",
        "media",
        "--html",
        str(caminho),
    )
    html = caminho.read_text(encoding="utf-8")
    for n, _, alerta in alertas_numerados(reg):
        if ORDEM[alerta.severidade] >= ORDEM["media"]:
            assert f'id="alerta-{n}"' in html
            assert f'href="#alerta-{n}"' in html
        else:
            assert f'id="alerta-{n}"' not in html
    assert 'data-sev="baixa"' not in html
    assert "54 contratos" in html  # totais continuam sendo os da análise inteira
