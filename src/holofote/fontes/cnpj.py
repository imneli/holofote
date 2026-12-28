"""Conector de dados cadastrais de empresas (CNPJ) via BrasilAPI.

A BrasilAPI espelha os dados abertos da Receita Federal, incluindo o quadro de
sócios (QSA). Documentação: https://brasilapi.com.br/docs#tag/CNPJ
"""

from __future__ import annotations

import asyncio
import re
from datetime import date
from typing import Any

from holofote.http import ClienteHTTP, pasta_cache
from holofote.modelos import Empresa, Socio
from holofote.util import cnpj_valido, so_digitos

BASE_URL = "https://brasilapi.com.br/api"


def _data(valor: str | None) -> date | None:
    try:
        return date.fromisoformat(valor) if valor else None
    except ValueError:
        return None


def empresa_de_brasilapi(bruto: dict[str, Any]) -> Empresa:
    socios = [
        Socio(
            nome=s.get("nome_socio") or "",
            documento_mascarado=s.get("cnpj_cpf_do_socio") or None,
            qualificacao=s.get("qualificacao_socio"),
            codigo_qualificacao=s.get("codigo_qualificacao_socio") or None,
            data_entrada=_data(s.get("data_entrada_sociedade")),
        )
        for s in bruto.get("qsa") or []
        if s.get("nome_socio")
    ]
    capital = bruto.get("capital_social")
    cnae = bruto.get("cnae_fiscal_descricao")
    telefones = [
        so_digitos(t)
        for t in (bruto.get("ddd_telefone_1"), bruto.get("ddd_telefone_2"))
        if t and len(so_digitos(t)) >= 10
    ]
    natureza = bruto.get("natureza_juridica")
    # A BrasilAPI às vezes traz opcao_pelo_mei nulo; a razão social de MEI começa com
    # o próprio CNPJ ("57.189.076 FULANO"), o que serve de reforço.
    mei = bool(bruto.get("opcao_pelo_mei")) or bool(
        re.match(r"^\d{2}\.\d{3}\.\d{3} ", bruto.get("razao_social") or "")
    )
    return Empresa(
        cnpj=so_digitos(str(bruto.get("cnpj", ""))),
        razao_social=bruto.get("razao_social") or "",
        nome_fantasia=bruto.get("nome_fantasia") or None,
        data_inicio_atividade=_data(bruto.get("data_inicio_atividade")),
        capital_social=float(capital) if capital is not None else None,
        situacao_cadastral=bruto.get("descricao_situacao_cadastral"),
        data_situacao_cadastral=_data(bruto.get("data_situacao_cadastral")),
        porte=bruto.get("porte"),
        natureza_juridica=natureza,
        mei=mei,
        data_exclusao_mei=_data(bruto.get("data_exclusao_do_mei")),
        cnae_principal=cnae,
        cnae_codigo=f"{int(bruto['cnae_fiscal']):07d}" if bruto.get("cnae_fiscal") else None,
        cnaes_secundarios=[
            f"{int(c['codigo']):07d} - {c.get('descricao', '')}"
            for c in bruto.get("cnaes_secundarios") or []
            if c.get("codigo")  # a BrasilAPI manda {"codigo": 0} quando não há nenhuma
        ],
        logradouro=bruto.get("logradouro") or None,
        numero=bruto.get("numero") or None,
        complemento=(bruto.get("complemento") or "").strip() or None,
        cep=so_digitos(bruto.get("cep") or "") or None,
        municipio=bruto.get("municipio"),
        uf=bruto.get("uf"),
        telefones=telefones,
        email=(bruto.get("email") or "").strip().lower() or None,
        socios=socios,
    )


class ConsultaCNPJ:
    def __init__(self, http: ClienteHTTP | None = None, concorrencia: int = 3) -> None:
        self.http = http or ClienteHTTP(
            BASE_URL,
            cache_ttl=10 * 24 * 3600,  # cadastro muda devagar; acima de 7 dias para o vigia semanal
            # não encontrar o cache recém-vencido toda segunda e consultar a Receita de novo
            tentativas=5,
            espera_base=2.0,  # a BrasilAPI limita requisições: esperar mais entre tentativas
            cache_disco=pasta_cache() / "cnpj",
        )
        # A BrasilAPI tem limite de requisições: não martelar.
        self._sem = asyncio.Semaphore(concorrencia)

    async def empresa(self, cnpj: str) -> Empresa | None:
        cnpj = so_digitos(cnpj)
        if not cnpj_valido(cnpj):
            raise ValueError(f"CNPJ inválido: {cnpj!r}")
        async with self._sem:
            dados = await self.http.get_json(f"/cnpj/v1/{cnpj}")
        return empresa_de_brasilapi(dados) if dados else None

    async def varias(self, cnpjs: list[str]) -> tuple[dict[str, Empresa], list[str]]:
        """Consulta vários CNPJs em paralelo (limitado).

        Retorna (empresas encontradas, CNPJs que falharam). Uma falha não derruba a
        análise, mas precisa ser informada: quem lê o relatório tem que saber o que
        o radar NÃO conseguiu verificar.
        """
        unicos = sorted({so_digitos(c) for c in cnpjs if cnpj_valido(c)})

        async def uma(c: str) -> tuple[str, Empresa | None, bool]:
            try:
                return c, await self.empresa(c), True
            except Exception:
                return c, None, False

        resultados = await asyncio.gather(*(uma(c) for c in unicos))
        empresas = {c: e for c, e, _ in resultados if e is not None}
        falhas = [c for c, _, ok in resultados if not ok]
        return empresas, falhas
