"""Conector do PNCP — Portal Nacional de Contratações Públicas.

Documentação: https://pncp.gov.br/api/consulta/swagger-ui/index.html
Não exige chave. Desde a Lei 14.133/2021, órgãos de todas as esferas publicam aqui.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import Any

from holofote.http import ClienteHTTP
from holofote.modelos import Contrato, OrgaoPublico
from holofote.util import so_digitos

BASE_URL = "https://pncp.gov.br/api/consulta"
# Consultas com intervalos longos costumam estourar o timeout do PNCP.
JANELA_MAXIMA_DIAS = 31


def _data(valor: str | None) -> date | None:
    if not valor:
        return None
    try:
        return date.fromisoformat(valor[:10])
    except ValueError:
        return None


def contrato_de_pncp(bruto: dict[str, Any]) -> Contrato:
    orgao = bruto.get("orgaoEntidade") or {}
    unidade = bruto.get("unidadeOrgao") or {}
    cnpj_orgao = orgao.get("cnpj", "")
    ano, seq = bruto.get("anoContrato"), bruto.get("sequencialContrato")
    url = (
        f"https://pncp.gov.br/app/contratos/{cnpj_orgao}/{ano}/{seq}"
        if cnpj_orgao and ano and seq
        else None
    )
    valor = bruto.get("valorGlobal") or bruto.get("valorInicial") or 0.0
    return Contrato(
        id=bruto.get("numeroControlePNCP", ""),
        orgao_cnpj=cnpj_orgao,
        orgao_nome=orgao.get("razaoSocial", ""),
        orgao_esfera=orgao.get("esferaId"),
        uf=unidade.get("ufSigla"),
        municipio=unidade.get("municipioNome"),
        codigo_ibge=unidade.get("codigoIbge"),
        fornecedor_documento=so_digitos(bruto.get("niFornecedor") or ""),
        fornecedor_nome=bruto.get("nomeRazaoSocialFornecedor") or "",
        tipo_pessoa=bruto.get("tipoPessoa"),
        objeto=(bruto.get("objetoContrato") or "").strip(),
        categoria=(bruto.get("categoriaProcesso") or {}).get("nome"),
        valor_global=float(valor),
        data_assinatura=_data(bruto.get("dataAssinatura")),
        compra_id=bruto.get("numeroControlePncpCompra"),
        url=url,
    )


def janelas(inicio: date, fim: date, dias: int = JANELA_MAXIMA_DIAS) -> list[tuple[date, date]]:
    """Quebra [inicio, fim] em intervalos de no máximo `dias` dias."""
    if fim < inicio:
        raise ValueError("data_final deve ser igual ou posterior a data_inicial")
    resultado = []
    atual = inicio
    while atual <= fim:
        fim_janela = min(atual + timedelta(days=dias - 1), fim)
        resultado.append((atual, fim_janela))
        atual = fim_janela + timedelta(days=1)
    return resultado


# Códigos de modalidade do PNCP (Lei 14.133/2021)
DISPENSA = 8
INEXIGIBILIDADE = 9


def _partes_compra(compra_id: str) -> tuple[str, int, int] | None:
    """'18431312000115-1-000415/2023' -> ('18431312000115', 2023, 415)."""
    try:
        cnpj, _, resto = compra_id.split("-", 2)
        seq, ano = resto.split("/")
        return cnpj, int(ano), int(seq)
    except ValueError:
        return None


# Modalidades de contratação do PNCP. A busca por município exige uma por consulta.
MODALIDADES = range(1, 14)
TAMANHO_PAGINA_CONTRATACOES = 50  # o endpoint recusa páginas maiores


class PNCP:
    def __init__(self, http: ClienteHTTP | None = None) -> None:
        self.http = http or ClienteHTTP(BASE_URL)

    async def pagina_contratos(
        self,
        data_inicial: date,
        data_final: date,
        *,
        cnpj_orgao: str | None = None,
        pagina: int = 1,
        tamanho_pagina: int = 500,
    ) -> tuple[list[Contrato], int]:
        """Uma página de contratos publicados no período. Retorna (contratos, total_paginas)."""
        dados = await self.http.get_json(
            "/v1/contratos",
            {
                "dataInicial": data_inicial.strftime("%Y%m%d"),
                "dataFinal": data_final.strftime("%Y%m%d"),
                "cnpjOrgao": so_digitos(cnpj_orgao) if cnpj_orgao else None,
                "pagina": pagina,
                "tamanhoPagina": tamanho_pagina,
            },
        )
        if not dados:
            return [], 0
        contratos = [contrato_de_pncp(c) for c in dados.get("data") or []]
        return contratos, int(dados.get("totalPaginas") or 0)

    async def modalidade_da_compra(self, compra_id: str) -> tuple[int, str] | None:
        """Modalidade (id, nome) da compra que originou um contrato."""
        partes = _partes_compra(compra_id)
        if not partes:
            return None
        cnpj, ano, seq = partes
        dados = await self.http.get_json(f"/v1/orgaos/{cnpj}/compras/{ano}/{seq}")
        if not dados or dados.get("modalidadeId") is None:
            return None
        return int(dados["modalidadeId"]), dados.get("modalidadeNome") or ""

    async def com_modalidades(
        self, contratos: list[Contrato], compra_ids: set[str], concorrencia: int = 5
    ) -> list[Contrato]:
        """Preenche a modalidade dos contratos cujas compras estão em `compra_ids`."""
        sem = asyncio.Semaphore(concorrencia)

        async def uma(cid: str) -> tuple[str, tuple[int, str] | None]:
            async with sem:
                try:
                    return cid, await self.modalidade_da_compra(cid)
                except Exception:
                    return cid, None

        mods = dict(await asyncio.gather(*(uma(c) for c in sorted(compra_ids))))
        return [
            c.model_copy(update={"modalidade_id": m[0], "modalidade": m[1]})
            if c.compra_id and (m := mods.get(c.compra_id))
            else c
            for c in contratos
        ]

    async def contratos(
        self,
        data_inicial: date,
        data_final: date,
        *,
        cnpj_orgao: str | None = None,
        limite: int | None = None,
    ) -> AsyncIterator[Contrato]:
        """Itera por todos os contratos do período, cuidando de janelas e paginação."""
        vistos = 0
        for ini, fim in janelas(data_inicial, data_final):
            pagina, total = 1, 1
            while pagina <= total:
                contratos, total = await self.pagina_contratos(
                    ini, fim, cnpj_orgao=cnpj_orgao, pagina=pagina
                )
                for c in contratos:
                    yield c
                    vistos += 1
                    if limite is not None and vistos >= limite:
                        return
                pagina += 1

    async def pagina_contratacoes(
        self, codigo_ibge: str, modalidade: int, data_inicial: date, data_final: date, pagina: int
    ) -> tuple[list[dict[str, Any]], int]:
        """Contratações publicadas por órgãos de um município (filtro por código IBGE).

        Diferente da busca de órgãos por nome, que ignora o filtro sem avisar, este endpoint
        respeita o município. Retorna (registros brutos, total_paginas).
        """
        dados = await self.http.get_json(
            "/v1/contratacoes/publicacao",
            {
                "dataInicial": data_inicial.strftime("%Y%m%d"),
                "dataFinal": data_final.strftime("%Y%m%d"),
                "codigoModalidadeContratacao": modalidade,
                "codigoMunicipioIbge": codigo_ibge,
                "pagina": pagina,
                "tamanhoPagina": TAMANHO_PAGINA_CONTRATACOES,
            },
        )
        if not dados:
            return [], 0
        return dados.get("data") or [], int(dados.get("totalPaginas") or 0)

    async def orgaos_do_municipio(
        self, codigo_ibge: str, data_inicial: date, data_final: date, concorrencia: int = 3
    ) -> list[OrgaoPublico]:
        """Órgãos que publicaram contratações no município no período, os municipais primeiro.

        Percorre todas as modalidades e páginas; numa cidade grande, um mês dá umas 20 chamadas.
        """
        sem = asyncio.Semaphore(concorrencia)

        async def pagina(mod: int, ini: date, fim: date, n: int):
            async with sem:
                return await self.pagina_contratacoes(codigo_ibge, mod, ini, fim, n)

        async def modalidade(mod: int, ini: date, fim: date) -> list[dict[str, Any]]:
            registros, total = await pagina(mod, ini, fim, 1)
            resto = await asyncio.gather(*(pagina(mod, ini, fim, n) for n in range(2, total + 1)))
            return registros + [r for regs, _ in resto for r in regs]

        lotes = await asyncio.gather(
            *(
                modalidade(m, ini, fim)
                for ini, fim in janelas(data_inicial, data_final)
                for m in MODALIDADES
            )
        )
        orgaos: dict[str, OrgaoPublico] = {}
        for registro in (r for lote in lotes for r in lote):
            org = registro.get("orgaoEntidade") or {}
            unidade = registro.get("unidadeOrgao") or {}
            cnpj = so_digitos(org.get("cnpj") or "")
            if not cnpj or str(unidade.get("codigoIbge") or "") != str(codigo_ibge):
                continue  # se a API ignorar o filtro um dia, não misturamos cidades
            if cnpj not in orgaos:
                orgaos[cnpj] = OrgaoPublico(
                    cnpj=cnpj,
                    nome=(org.get("razaoSocial") or cnpj).strip(),
                    esfera=org.get("esferaId"),
                    poder=org.get("poderId"),
                    municipio=unidade.get("municipioNome"),
                    codigo_ibge=str(unidade.get("codigoIbge") or ""),
                )
            orgaos[cnpj].contratacoes += 1
        return sorted(orgaos.values(), key=lambda o: (not o.municipal, -o.contratacoes, o.nome))
