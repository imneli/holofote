from datetime import date, datetime, timedelta

from holofote.fontes.base_contratos import RECARGA_COMPLETA_DIAS, contratos_do_orgao

ORGAO = "00000000000191"


class PNCPFalso:
    """Registra cada chamada e devolve o que estiver programado para ela."""

    def __init__(self):
        self.publicados: list = []
        self.atualizados: list = []
        self.chamadas: list[tuple] = []

    async def contratos(self, ini, fim, *, cnpj_orgao=None, limite=None, pela_atualizacao=False):
        self.chamadas.append((ini, fim, pela_atualizacao))
        fonte = self.atualizados if pela_atualizacao else self.publicados
        for c in fonte:
            yield c


def _c(contrato, n, pub, atualizado, valor=1000.0):
    return contrato(
        id=f"{ORGAO}-2-{n:06d}/2026",
        data_publicacao=pub,
        atualizado_em=atualizado,
        valor_global=valor,
    )


async def test_primeira_carga_completa_e_segunda_so_o_que_mudou(contrato, tmp_path):
    a = _c(contrato, 1, date(2026, 11, 2), datetime(2026, 11, 2, 9))
    b = _c(contrato, 2, date(2026, 11, 20), datetime(2026, 11, 20, 9))
    pncp = PNCPFalso()
    pncp.publicados = [a, b]
    r = await contratos_do_orgao(
        pncp, ORGAO, date(2026, 11, 1), date(2026, 11, 30), pasta=tmp_path, hoje=date(2026, 11, 30)
    )
    assert [c.id for c in r] == [a.id, b.id]
    assert pncp.chamadas == [(date(2026, 11, 1), date(2026, 11, 30), False)]

    # uma semana depois: um contrato novo e uma retificação do contrato "a"
    novo = _c(contrato, 3, date(2026, 12, 3), datetime(2026, 12, 3, 9))
    a2 = _c(contrato, 1, date(2026, 11, 2), datetime(2026, 12, 4, 9), valor=9999.0)
    pncp = PNCPFalso()
    pncp.publicados = [novo]
    pncp.atualizados = [a2]
    r = await contratos_do_orgao(
        pncp, ORGAO, date(2026, 11, 7), date(2026, 12, 7), pasta=tmp_path, hoje=date(2026, 12, 7)
    )
    # só pede o que saiu depois da última carga e o que mudou depois da maior atualização vista
    assert pncp.chamadas == [
        (date(2026, 11, 29), date(2026, 12, 7), False),
        (date(2026, 11, 20), date(2026, 12, 7), True),
    ]
    # "a" ficou fora da janela nova; "b" e "novo" entram
    assert [c.id for c in r] == [b.id, novo.id]
    r = await contratos_do_orgao(
        PNCPFalso(),
        ORGAO,
        date(2026, 11, 1),
        date(2026, 12, 7),
        pasta=tmp_path,
        hoje=date(2026, 12, 7),
    )
    assert next(c for c in r if c.id == a.id).valor_global == 9999.0


async def test_recarrega_tudo_quando_a_base_esta_velha(contrato, tmp_path):
    a = _c(contrato, 1, date(2026, 11, 2), datetime(2026, 11, 2, 9))
    pncp = PNCPFalso()
    pncp.publicados = [a]
    await contratos_do_orgao(
        pncp, ORGAO, date(2026, 11, 1), date(2026, 11, 30), pasta=tmp_path, hoje=date(2026, 11, 1)
    )
    pncp = PNCPFalso()  # o contrato sumiu do PNCP
    hoje = date(2026, 11, 1) + timedelta(days=RECARGA_COMPLETA_DIAS)
    r = await contratos_do_orgao(
        pncp, ORGAO, date(2026, 11, 1), date(2026, 11, 30), pasta=tmp_path, hoje=hoje
    )
    assert r == [] and pncp.chamadas == [(date(2026, 11, 1), date(2026, 11, 30), False)]


async def test_periodo_anterior_a_base_forca_carga_completa(contrato, tmp_path):
    pncp = PNCPFalso()
    await contratos_do_orgao(
        pncp, ORGAO, date(2026, 11, 1), date(2026, 11, 30), pasta=tmp_path, hoje=date(2026, 11, 30)
    )
    pncp = PNCPFalso()
    await contratos_do_orgao(
        pncp, ORGAO, date(2026, 10, 1), date(2026, 11, 30), pasta=tmp_path, hoje=date(2026, 11, 30)
    )
    assert pncp.chamadas == [(date(2026, 10, 1), date(2026, 11, 30), False)]


async def test_recarregar_ignora_a_base(contrato, tmp_path):
    kw = dict(pasta=tmp_path, hoje=date(2026, 11, 30))
    await contratos_do_orgao(PNCPFalso(), ORGAO, date(2026, 11, 1), date(2026, 11, 30), **kw)
    pncp = PNCPFalso()
    await contratos_do_orgao(
        pncp, ORGAO, date(2026, 11, 1), date(2026, 11, 30), recarregar=True, **kw
    )
    assert pncp.chamadas == [(date(2026, 11, 1), date(2026, 11, 30), False)]
