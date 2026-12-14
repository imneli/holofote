import json

import pytest

from holofote import cli
from holofote.demo import relatorio_demo, relatorio_regional_demo
from holofote.modelos import Alerta, Relatorio, Severidade
from holofote.radar.novidades import alertas_novos, carregar_relatorio, marcar_novos
from holofote.relatorio_md import gerar_markdown


def test_mesma_analise_nao_tem_novidade():
    assert alertas_novos(relatorio_demo(), relatorio_demo()) == []
    assert alertas_novos(relatorio_regional_demo(), relatorio_regional_demo()) == []


def test_alerta_que_nao_existia_e_novo():
    anterior, atual = relatorio_demo(), relatorio_demo()
    sumiu = anterior.alertas.pop(0)
    assert alertas_novos(atual, anterior) == [sumiu]


def test_mais_grave_e_novo_mas_mais_contratos_nao():
    anterior, atual = relatorio_demo(), relatorio_demo()
    com_contrato = next(a for a in atual.alertas if a.contratos)
    com_contrato.contratos.append("00000000000100-2-000999/2024")  # mesmo indício, + contrato
    mais_grave = next(a for a in atual.alertas if a.severidade != Severidade.ALTA)
    mais_grave.severidade = Severidade.ALTA
    assert alertas_novos(atual, anterior) == [mais_grave]


def test_menos_contratos_nao_e_novo():
    anterior, atual = relatorio_demo(), relatorio_demo()
    alerta = next(a for a in atual.alertas if len(a.contratos) > 1)
    alerta.contratos = alerta.contratos[:1]  # contratos antigos saíram da janela
    assert alertas_novos(atual, anterior) == []


def test_regional_compara_por_orgao_e_rede():
    anterior, atual = relatorio_regional_demo(), relatorio_regional_demo()
    sumiu = anterior.alertas_rede.pop()
    assert alertas_novos(atual, anterior) == [sumiu]


def test_recusa_comparar_orgaos_ou_tipos_diferentes():
    outro = relatorio_demo()
    outro.orgao_cnpj = "00000000000999"
    with pytest.raises(ValueError, match="outro órgão"):
        alertas_novos(relatorio_demo(), outro)
    with pytest.raises(ValueError, match="mesmo tipo"):
        alertas_novos(relatorio_demo(), relatorio_regional_demo())


def test_carregar_relatorio(tmp_path):
    caminho = tmp_path / "a.json"
    caminho.write_text(relatorio_demo().model_dump_json(), encoding="utf-8")
    assert isinstance(carregar_relatorio(caminho), Relatorio)
    caminho.write_text(relatorio_regional_demo().model_dump_json(), encoding="utf-8")
    assert carregar_relatorio(caminho).relatorios
    with pytest.raises(ValueError, match="não encontrada"):
        carregar_relatorio(tmp_path / "nada.json")
    caminho.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON válido"):
        carregar_relatorio(caminho)
    caminho.write_text('{"x": 1}', encoding="utf-8")
    with pytest.raises(ValueError, match="não parece"):
        carregar_relatorio(caminho)


def test_markdown_so_com_os_novos_e_texto_seguro():
    anterior, atual = relatorio_demo(), relatorio_demo()
    anterior.alertas = anterior.alertas[1:]
    atual.alertas[0].descricao = "Contato fulano@exemplo.com, ver #12 <script>x</script>"
    marcar_novos(atual, anterior)
    md = gerar_markdown(atual)
    assert md.startswith("## 🔦 1 indício novo · ")
    assert atual.alertas[0].titulo in md and atual.alertas[1].titulo not in md
    assert "fulano&#64;exemplo.com" in md and "&#35;12" in md and "<script>" not in md
    assert "https://pncp.gov.br/app/contratos/" in md


def test_markdown_sem_comparacao_lista_tudo_e_regional_diz_o_orgao():
    rel = relatorio_demo()
    md = gerar_markdown(rel)
    assert f"{len(rel.alertas)} indícios ·" in md and "novo" not in md.splitlines()[0]
    reg = relatorio_regional_demo()
    assert "Órgão: vários órgãos" in gerar_markdown(reg)


def test_markdown_sem_novidades():
    rel = relatorio_demo()
    marcar_novos(rel, relatorio_demo())
    assert "Nenhum indício novo" in gerar_markdown(rel)


def test_cli_json_continua_valido_com_outras_saidas(tmp_path, monkeypatch, capsys):
    anterior = tmp_path / "anterior.json"
    anterior.write_text(relatorio_demo().model_dump_json(), encoding="utf-8")
    md = tmp_path / "novos.md"
    argv = ["holofote", "demo", "--novos-desde", str(anterior), "--json", "--markdown", str(md)]
    monkeypatch.setattr("sys.argv", argv)
    cli.main()
    dados = json.loads(capsys.readouterr().out)  # stdout só com o JSON
    assert dados["novos"] == [] and dados["alertas"]
    assert "Nenhum indício novo" in md.read_text(encoding="utf-8")


def test_cli_erro_claro_sem_arquivo_anterior(tmp_path, monkeypatch, capsys):
    argv = ["holofote", "demo", "--novos-desde", str(tmp_path / "x.json")]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as e:
        cli.main()
    assert e.value.code == 2 and "não encontrada" in capsys.readouterr().err


def test_alerta_sem_fornecedor_usa_o_titulo():
    anterior, atual = relatorio_demo(), relatorio_demo()
    extra = Alerta(regra="x", severidade="baixa", titulo="Sem fornecedor", descricao="-")
    atual.alertas.append(extra)
    assert alertas_novos(atual, anterior) == [extra]


def test_markdown_respeita_o_limite_do_github():
    rel = relatorio_regional_demo()
    for r in rel.relatorios:  # infla a análise com muitos indícios
        r.alertas = r.alertas * 60
    md = gerar_markdown(rel, limite=8_000)
    assert len(md) <= 8_000
    assert "que não couberam aqui" in md and "veja todos no relatório completo" in md
    assert md.rstrip().endswith("</sub>")
    curto = gerar_markdown(relatorio_demo())
    assert "couber" not in curto
