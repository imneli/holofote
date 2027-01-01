import math
from itertools import combinations

from holofote.modelos import No, RiscoFornecedor
from holofote.radar.grafo import ALTURA_ROTULO, _meia_largura, _separar_rotulos, montar_grafo
from holofote.relatorio_html import svg_grafo

A, B, C = "11222333000181", "44555666000181", "77888999000181"
CONTATO = dict(cep="73820000", logradouro="Rua 1", numero="10")


def test_liga_empresas_pelo_socio_em_comum(empresa):
    emps = {
        A: empresa(A, socios=[("JOAO SILVA", "***1**")]),
        B: empresa(B, socios=[("JOAO SILVA", "***1**"), ("SO DA B", "***2**")]),
    }
    g = montar_grafo([A, B], emps)
    tipos = sorted(n.tipo for n in g.nos)
    assert tipos == ["fornecedor", "fornecedor", "socio"]  # sócio exclusivo não entra
    assert {(a.origem, a.destino) for a in g.arestas} == {
        (f"f:{A}", "s:JOAO SILVA|***1**"),
        (f"f:{B}", "s:JOAO SILVA|***1**"),
    }


def test_socio_que_entrou_depois_dos_contratos_nao_liga(empresa):
    from datetime import date

    socios = [("JOAO", "***1**")]
    emps = {A: empresa(A, socios=socios), B: empresa(B, socios=socios)}
    emps[B].socios[0].data_entrada = date(2024, 9, 8)
    ultimo = {A: date(2024, 6, 1), B: date(2024, 6, 1)}
    assert montar_grafo([A, B], emps, ultimo_contrato=ultimo).vazio
    assert not montar_grafo([A, B], emps).vazio  # sem datas de contrato, o quadro de hoje


def test_administrador_leva_o_papel_no_rotulo(empresa):
    socios = [("JOAO SILVA", "***1**")]
    emps = {A: empresa(A, socios=socios), B: empresa(B, socios=socios)}
    emps[B].socios[0].qualificacao = "Administrador"
    rotulos = {n.tipo: n.rotulo for n in montar_grafo([A, B], emps).nos}
    assert rotulos["socio"] == "Joao Silva (administrador)"


def test_sem_ligacoes_compartilhadas_grafo_vazio(empresa):
    emps = {A: empresa(A, socios=[("X", "1")]), B: empresa(B, socios=[("Y", "2")])}
    assert montar_grafo([A, B], emps).vazio


def test_matriz_e_filial_nao_viram_ligacao(empresa):
    filial = "11222333000262"
    socios = [("JOAO", "***1**")]
    emps = {A: empresa(A, socios=socios), filial: empresa(filial, socios=socios)}
    assert montar_grafo([A, filial], emps).vazio


def test_telefone_de_contador_fica_de_fora(empresa):
    docs = [A, B, C, "12345678000195", "11444777000161"]
    emps = {d: empresa(d, telefones=["6233334444"]) for d in docs}
    assert montar_grafo(docs, emps).vazio


def test_contatos_aparecem_mascarados(empresa):
    emps = {
        A: empresa(A, telefones=["6233334444"], email="joao@exemplo.com.br", **CONTATO),
        B: empresa(B, telefones=["6233334444"], email="joao@exemplo.com.br", **CONTATO),
    }
    rotulos = {n.tipo: n.rotulo for n in montar_grafo([A, B], emps).nos}
    assert rotulos["telefone"] == "(62) ****-4444"
    assert rotulos["e-mail"] == "j***@exemplo.com.br"
    assert "73820-000" in rotulos["endereço"]


def test_pontos_do_ranking_vao_para_o_no(empresa):
    socios = [("JOAO", "***1**")]
    emps = {A: empresa(A, socios=socios), B: empresa(B, socios=socios)}
    ranking = [
        RiscoFornecedor(
            documento=A, nome="A", pontos=11, regras=["x"], alertas=2, valor_contratado=1
        )
    ]
    pontos = {n.id: n.pontos for n in montar_grafo([A, B], emps, ranking).nos}
    assert pontos[f"f:{A}"] == 11
    assert pontos[f"f:{B}"] == 0


def test_layout_deterministico_e_sem_nos_sobrepostos(empresa):
    socios = [("JOAO", "***1**"), ("MARIA", "***2**")]
    emps = {d: empresa(d, socios=socios, telefones=["6233334444"]) for d in (A, B, C)}
    g1, g2 = montar_grafo([A, B, C], emps), montar_grafo([A, B, C], emps)
    assert [(n.x, n.y) for n in g1.nos] == [(n.x, n.y) for n in g2.nos]
    for i, a in enumerate(g1.nos):
        assert 0 <= a.x <= g1.largura and 0 <= a.y <= g1.altura
        for b in g1.nos[i + 1 :]:
            assert math.hypot(a.x - b.x, a.y - b.y) > 20


def _rotulos_sobrepostos(a: No, b: No) -> bool:
    return abs(a.x - b.x) < _meia_largura(a) + _meia_largura(b) and abs(a.y - b.y) < ALTURA_ROTULO


def test_separar_rotulos_afasta_todos_os_pares():
    nos = [
        No(id="f:a", tipo="fornecedor", rotulo="Fornecedor fictício A", x=0, y=0),
        No(id="o:b", tipo="orgao", rotulo="Órgão fictício B", x=0, y=0),
        No(id="s:c", tipo="socio", rotulo="Sócio fictício C", x=3, y=5),
    ]
    assert all(_rotulos_sobrepostos(a, b) for a, b in combinations(nos, 2))

    _separar_rotulos(nos)

    for a, b in combinations(nos, 2):
        assert not _rotulos_sobrepostos(a, b), f"Rótulos sobrepostos: {a.id} e {b.id}"


def test_separar_rotulos_preserva_nos_ja_afastados():
    nos = [
        No(id="f:a", tipo="fornecedor", rotulo="Fornecedor fictício A", x=0, y=0),
        No(id="o:b", tipo="orgao", rotulo="Órgão fictício B", x=300, y=1),
        No(id="s:c", tipo="socio", rotulo="Sócio fictício C", x=0, y=ALTURA_ROTULO + 10),
    ]
    assert not any(_rotulos_sobrepostos(a, b) for a, b in combinations(nos, 2))
    posicoes = [(no.x, no.y) for no in nos]

    _separar_rotulos(nos)

    assert [(no.x, no.y) for no in nos] == posicoes


def test_svg_escapa_nomes(empresa):
    socios = [("<script>", "1")]
    emps = {
        A: empresa(A, socios=socios, razao_social="A & B <LTDA>"),
        B: empresa(B, socios=socios),
    }
    svg = svg_grafo(montar_grafo([A, B], emps))
    assert "<script>" not in svg
    assert "A &amp; B &lt;LTDA&gt;" in svg
