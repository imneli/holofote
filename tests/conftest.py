from __future__ import annotations

from datetime import date
from itertools import count

import pytest

from holofote.modelos import Contrato, Empresa, Socio

_seq = count(1)


@pytest.fixture
def contrato():
    def fabricar(**kw) -> Contrato:
        n = next(_seq)
        base = dict(
            id=f"00000000000191-2-{n:06d}/2024",
            orgao_cnpj="00000000000191",
            orgao_nome="PREFEITURA DE TESTE",
            fornecedor_documento="11222333000181",
            fornecedor_nome="FORNECEDOR A LTDA",
            tipo_pessoa="PJ",
            objeto="Aquisição de material",
            categoria="Compras",
            valor_global=10_000.0,
            data_assinatura=date(2024, 6, 1),
        )
        return Contrato(**(base | kw))

    return fabricar


@pytest.fixture
def empresa():
    def fabricar(cnpj="11222333000181", socios=(), **kw) -> Empresa:
        base = dict(
            cnpj=cnpj,
            razao_social=f"EMPRESA {cnpj[:4]} LTDA",
            data_inicio_atividade=date(2010, 1, 1),
            capital_social=1_000_000.0,
            situacao_cadastral="ATIVA",
            cnae_codigo="4644301",  # comércio atacadista de medicamentos
            socios=[Socio(nome=n, documento_mascarado=d) for n, d in socios],
        )
        return Empresa(**(base | kw))

    return fabricar


@pytest.fixture(autouse=True)
def _cache_isolado(tmp_path, monkeypatch):
    """Nenhum teste lê ou escreve no cache real do usuário."""
    monkeypatch.setenv("HOLOFOTE_CACHE", str(tmp_path / "cache"))
