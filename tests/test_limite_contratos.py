"""A análise que para no limite de contratos tem de dizer isso (antes, parava calada)."""

from datetime import date

import pytest

from holofote.demo import _contratos, _empresas, relatorio_demo, relatorio_regional_demo
from holofote.modelos import aviso_limite_contratos
from holofote.radar import analise
from holofote.relatorio_html import gerar_html
from holofote.relatorio_md import gerar_markdown


@pytest.mark.parametrize("limite,cortou", [(3, True), (10_000, False)])
async def test_coleta_marca_quando_parou_no_limite(monkeypatch, limite, cortou):
    contratos = _contratos(_empresas())

    async def falsos(_pncp, _cnpj, _ini, _fim, *, limite, **_kw):
        return contratos[:limite]

    monkeypatch.setattr(analise, "contratos_do_orgao", falsos)
    coleta = await analise.coletar(
        "00000000000100",
        date(2024, 3, 1),
        date(2024, 6, 30),
        pncp=object(),
        cnpj=object(),
        limite_contratos=limite,
        verificar_fracionamento=False,
        verificar_aditivos=False,
        verificar_credenciamentos=False,
        consultar_cadastro=False,
    )
    assert coleta.contratos_no_limite == (limite if cortou else None)


def test_aviso_aparece_em_todas_as_saidas():
    rel = relatorio_demo()
    assert aviso_limite_contratos(rel) is None
    assert "contratos: o período tem mais" not in gerar_markdown(rel)
    rel.contratos_no_limite = 2000
    aviso = aviso_limite_contratos(rel)
    assert "limite de 2000 contratos" in aviso and "--max-contratos" in aviso
    assert aviso in gerar_markdown(rel)
    assert "limite de 2000 contratos" in gerar_html(rel)


def test_aviso_regional_conta_os_orgaos_cortados():
    reg = relatorio_regional_demo()
    assert aviso_limite_contratos(reg) is None
    reg.relatorios[0].contratos_no_limite = 2000
    assert aviso_limite_contratos(reg).startswith(f"1 de {len(reg.relatorios)} órgãos")
