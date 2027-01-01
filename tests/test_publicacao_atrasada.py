"""Regra publicacao_atrasada (Lei 14.133/2021, art. 94). Contratos e CNPJs fictícios."""

from datetime import date

from holofote.radar.feriados import dias_uteis_entre, feriados_nacionais, pascoa
from holofote.radar.regras import (
    FOLGA_FERIADOS_LOCAIS,
    PRAZO_CONTRATACAO_DIRETA,
    PRAZO_LICITACAO,
    publicacao_atrasada,
)


def test_pascoa_e_feriados():
    assert pascoa(2024) == date(2024, 3, 31)
    assert pascoa(2026) == date(2026, 4, 5)
    f = feriados_nacionais(2026)
    assert date(2026, 4, 3) in f  # Sexta-feira Santa
    assert date(2026, 11, 20) in f  # Consciência Negra, desde 2024
    assert date(2023, 11, 20) not in feriados_nacionais(2023)
    assert date(2026, 2, 17) not in f  # Carnaval é ponto facultativo


def test_dias_uteis_pulam_fim_de_semana_e_feriado():
    assert dias_uteis_entre(date(2026, 3, 6), date(2026, 3, 9)) == 1  # sexta -> segunda
    assert dias_uteis_entre(date(2026, 4, 2), date(2026, 4, 6)) == 1  # Sexta-feira Santa
    assert dias_uteis_entre(date(2026, 3, 9), date(2026, 3, 9)) == 0


def _c(contrato, assinatura, publicacao, **kw):
    kw.setdefault("compra_id", "00000000000191-1-000001/2026")
    return contrato(data_assinatura=assinatura, data_publicacao=publicacao, **kw)


def test_no_limite_nao_alerta(contrato):
    # 23 dias úteis depois de 02/03/2026 (segunda): prazo de 20 + folga de 3.
    c = _c(contrato, date(2026, 3, 2), date(2026, 4, 2))
    assert dias_uteis_entre(date(2026, 3, 2), date(2026, 4, 2)) == (
        PRAZO_LICITACAO + FOLGA_FERIADOS_LOCAIS
    )
    assert publicacao_atrasada([c], {}) == []


def test_um_dia_depois_do_limite_alerta(contrato):
    # Um dia útil depois de 02/04: 06/04 (03/04 é Sexta-feira Santa, e vem o fim de semana).
    c = _c(contrato, date(2026, 3, 2), date(2026, 4, 6))
    [a] = publicacao_atrasada([c], {})
    assert a.severidade.value == "baixa"
    assert a.fornecedores == []  # não pesa no ranking
    assert a.contratos == [c.id]
    assert a.evidencias["maior_atraso_dias_uteis"] == 24


def test_contratacao_direta_tem_prazo_menor(contrato):
    pub = date(2026, 3, 20)  # 14 dias úteis depois de 02/03
    dispensa = _c(contrato, date(2026, 3, 2), pub, modalidade_id=8)
    pregao = _c(contrato, date(2026, 3, 2), pub, modalidade_id=6)
    amparo = _c(contrato, date(2026, 3, 2), pub, amparo_legal="Lei 14.133/2021, Art. 75, II")
    [a] = publicacao_atrasada([dispensa, pregao, amparo], {})
    assert set(a.contratos) == {dispensa.id, amparo.id}
    assert all(x["prazo"] == PRAZO_CONTRATACAO_DIRETA for x in a.evidencias["contratos_atrasados"])


def test_sem_data_ou_empenho_fica_de_fora(contrato):
    cs = [
        _c(contrato, date(2026, 3, 2), None),
        _c(contrato, None, date(2026, 6, 1)),
        _c(contrato, date(2026, 3, 2), date(2026, 6, 1), tipo="Empenho"),
        _c(contrato, date(2026, 3, 2), date(2026, 6, 1), compra_id=None),  # lei antiga?
    ]
    assert publicacao_atrasada(cs, {}) == []


def test_um_alerta_por_orgao_com_o_pior_caso(contrato):
    cs = [
        _c(contrato, date(2026, 3, 2), date(2026, 4, 30)),
        _c(contrato, date(2026, 3, 2), date(2026, 6, 30)),
        _c(contrato, date(2026, 3, 2), date(2026, 3, 10)),
    ]
    [a] = publicacao_atrasada(cs, {})
    assert a.evidencias["atrasados"] == 2 and a.evidencias["avaliados"] == 3
    assert a.contratos[0] == cs[1].id
