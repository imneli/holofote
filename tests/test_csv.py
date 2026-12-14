import codecs
import csv

import pytest

from holofote import cli
from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.radar.regras import nome_regra


@pytest.mark.parametrize("regional", [False, True])
def test_demo_exporta_csv(tmp_path, monkeypatch, capsys, regional):
    caminho = tmp_path / "alertas.csv"
    argumentos = ["holofote", "demo", "--csv", str(caminho)]
    if regional:
        argumentos.append("--rede")
    monkeypatch.setattr("sys.argv", argumentos)
    cli.main()
    assert str(caminho) in capsys.readouterr().err
    assert caminho.read_bytes().startswith(codecs.BOM_UTF8)
    rel = relatorio_regional_demo() if regional else relatorio_demo()
    alertas = (
        [a for r in rel.relatorios for a in r.alertas] + rel.alertas_rede
        if regional
        else rel.alertas
    )
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        linhas = list(csv.DictReader(arquivo))
    assert linhas == [
        {
            "severidade": a.severidade,
            "regra": nome_regra(a.regra),
            "titulo": a.titulo,
            "fornecedores": ";".join(a.fornecedores),
            "contratos": ";".join(a.contratos),
        }
        for a in alertas
    ]


@pytest.mark.parametrize("comando", ["radar", "rede"])
def test_comandos_aceitam_csv(comando):
    args = cli._parser().parse_args(
        [comando, "--de", "2024-01-01", "--ate", "2024-12-31", "--csv", "alertas.csv"]
    )
    assert args.csv == "alertas.csv"


def test_csv_vazio_e_caracteres_especiais(tmp_path):
    rel = relatorio_demo()
    caminho = tmp_path / "alertas.csv"
    rel.alertas = []
    cli._salvar_csv(str(caminho), rel)
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        assert len(list(csv.reader(arquivo))) == 1
    from holofote.modelos import Alerta

    rel.alertas = [
        Alerta(
            regra="empresa_recente",
            severidade="alta",
            titulo='Indício, "exemplo"\nsegunda linha',
            descricao="Fictício",
        )
    ]
    cli._salvar_csv(str(caminho), rel)
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        assert list(csv.DictReader(arquivo))[0]["titulo"] == rel.alertas[0].titulo
