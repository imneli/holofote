from holofote.modelos import Alerta, Severidade
from holofote.radar.analise import ranquear

A, B = "11222333000181", "44555666000181"


def _alerta(regra, sev, *docs):
    return Alerta(regra=regra, severidade=sev, titulo="t", descricao="d", fornecedores=list(docs))


def test_varios_indicios_diferentes_superam_um_unico_alto(contrato):
    alertas = [
        _alerta("empresa_recente", Severidade.MEDIA, A),
        _alerta("contato_em_comum", Severidade.MEDIA, A),
        _alerta("fracionamento", Severidade.MEDIA, A),
        _alerta("valor_atipico", Severidade.ALTA, B),
    ]
    cs = [contrato(fornecedor_documento=A), contrato(fornecedor_documento=B)]
    ranking = ranquear(alertas, cs, {})
    assert [r.documento for r in ranking] == [A, B]
    assert ranking[0].pontos == 3 * 3 + 2 * 3  # três médios + bônus por 2 regras extras
    assert ranking[0].regras == ["contato_em_comum", "empresa_recente", "fracionamento"]


def test_alerta_compartilhado_pontua_todos_os_envolvidos(contrato):
    alertas = [_alerta("socios_em_comum", Severidade.ALTA, A, B)]
    ranking = ranquear(alertas, [contrato(fornecedor_documento=A)], {})
    assert {r.documento: r.pontos for r in ranking} == {A: 5, B: 5}
