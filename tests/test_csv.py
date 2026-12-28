import codecs
import csv

import pytest

from holofote import cli
from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.modelos import Alerta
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
        [(r.orgao_nome, a) for r in rel.relatorios for a in r.alertas]
        + [("rede", a) for a in rel.alertas_rede]
        if regional
        else [(rel.orgao_nome, a) for a in rel.alertas]
    )
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        linhas = list(csv.DictReader(arquivo, delimiter=";"))
    assert linhas == [
        {
            "orgao": orgao,
            "severidade": a.severidade,
            "regra": nome_regra(a.regra),
            "titulo": a.titulo,
            "descricao": a.descricao,
            "fornecedores": ", ".join(a.fornecedores),
            "contratos": ", ".join(a.contratos),
        }
        for orgao, a in alertas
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
    rel.alertas = [
        Alerta(
            regra="empresa_recente",
            severidade="alta",
            titulo='Indício; "exemplo"\nsegunda linha',
            descricao="Fictício",
        )
    ]
    cli._salvar_csv(str(caminho), rel)
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        assert list(csv.DictReader(arquivo, delimiter=";"))[0]["titulo"] == rel.alertas[0].titulo


@pytest.mark.parametrize("inicio", ["=", "+", "-", "@"])
def test_csv_nao_deixa_texto_externo_virar_formula(tmp_path, inicio):
    rel = relatorio_demo()
    perigoso = f"{inicio}1+1"
    rel.orgao_nome = perigoso
    rel.alertas = [
        Alerta(
            regra="empresa_recente",
            severidade="alta",
            titulo=perigoso,
            descricao=perigoso,
        ),
        Alerta(
            regra="empresa_recente",
            severidade="alta",
            titulo="Valor = 10",
            descricao="Fictício - exemplo",
        ),
    ]
    caminho = tmp_path / "alertas.csv"
    cli._salvar_csv(str(caminho), rel)
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        suspeita, comum = csv.DictReader(arquivo, delimiter=";")
    assert suspeita["orgao"] == suspeita["titulo"] == suspeita["descricao"] == f"'{perigoso}"
    assert comum["titulo"] == "Valor = 10"
    assert comum["descricao"] == "Fictício - exemplo"


def test_csv_sem_nome_do_orgao_usa_o_cnpj(tmp_path):
    rel = relatorio_demo()
    rel.orgao_nome = None
    caminho = tmp_path / "alertas.csv"
    cli._salvar_csv(str(caminho), rel)
    with caminho.open(encoding="utf-8-sig", newline="") as arquivo:
        assert {a["orgao"] for a in csv.DictReader(arquivo, delimiter=";")} == {rel.orgao_cnpj}
