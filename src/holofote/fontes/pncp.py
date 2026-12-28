"""Conector do PNCP — Portal Nacional de Contratações Públicas.

Documentação: https://pncp.gov.br/api/consulta/swagger-ui/index.html
Não exige chave. Desde a Lei 14.133/2021, órgãos de todas as esferas publicam aqui.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from typing import Any

from holofote.http import ClienteHTTP, pasta_cache
from holofote.modelos import Contrato, OrgaoPublico, TermoContrato
from holofote.util import so_digitos

BASE_URL = "https://pncp.gov.br/api/consulta"
BASE_URL_INTEGRACAO = "https://pncp.gov.br/api/pncp"
"""API de integração: é a única que traz os termos (aditivos, apostilamentos) de um contrato."""
TERMOS_POR_PAGINA = 100
# Consultas com intervalos longos costumam estourar o timeout do PNCP.
JANELA_MAXIMA_DIAS = 31
CONCORRENCIA_PAGINAS = 3
"""Páginas de contratos pedidas ao mesmo tempo (a mesma concorrência da busca de órgãos)."""

TAMANHO_MAXIMO_PAGINA = {
    "/v1/contratos": 500,
    "/v1/contratos/atualizacao": 500,
    "/v1/contratacoes/publicacao": 50,
}
"""Cada endpoint tem o seu limite; acima dele o PNCP responde 400 ("Tamanho de página
inválido"). Conferido na API em 12/2026."""

log = logging.getLogger("holofote.pncp")


def limite_pagina(endpoint: str, pedido: int | None = None) -> int:
    """O tamanho pedido, sem passar do limite do endpoint (o máximo, se nada for pedido)."""
    maximo = TAMANHO_MAXIMO_PAGINA[endpoint]
    return maximo if pedido is None else max(1, min(pedido, maximo))


def _data(valor: str | None) -> date | None:
    if not valor:
        return None
    try:
        return date.fromisoformat(valor[:10])
    except ValueError:
        return None


def _momento(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        return datetime.fromisoformat(valor[:19])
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
        unidade_codigo=str(unidade.get("codigoUnidade") or "").strip() or None,
        unidade_nome=(unidade.get("nomeUnidade") or "").strip() or None,
        fornecedor_documento=so_digitos(bruto.get("niFornecedor") or ""),
        fornecedor_nome=bruto.get("nomeRazaoSocialFornecedor") or "",
        tipo_pessoa=bruto.get("tipoPessoa"),
        objeto=(bruto.get("objetoContrato") or "").strip(),
        categoria=(bruto.get("categoriaProcesso") or {}).get("nome"),
        tipo=(bruto.get("tipoContrato") or {}).get("nome"),
        valor_global=float(valor),
        valor_inicial=float(v) if (v := bruto.get("valorInicial")) is not None else None,
        data_assinatura=_data(bruto.get("dataAssinatura")),
        vigencia_inicio=_data(bruto.get("dataVigenciaInicio")),
        vigencia_fim=_data(bruto.get("dataVigenciaFim")),
        data_publicacao=_data(bruto.get("dataPublicacaoPncp")),
        atualizado_em=_momento(bruto.get("dataAtualizacaoGlobal") or bruto.get("dataAtualizacao")),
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


def partes_contrato(contrato_id: str) -> tuple[str, int, int] | None:
    """'18431312000115-2-000393/2023' -> ('18431312000115', 2023, 393)."""
    return _partes_compra(contrato_id)


def _numero(valor: Any) -> float | None:
    try:
        return float(valor) if valor is not None else None
    except (TypeError, ValueError):
        return None


def termo_de_pncp(bruto: dict[str, Any]) -> TermoContrato:
    prazo = bruto.get("prazoAditadoDias")
    return TermoContrato(
        sequencial=int(bruto.get("sequencialTermoContrato") or 0),
        numero=bruto.get("numeroTermoContrato"),
        tipo=(bruto.get("tipoTermoContratoNome") or "").strip(),
        objeto=(bruto.get("objetoTermoContrato") or "").strip(),
        data_assinatura=_data(bruto.get("dataAssinatura")),
        acrescimo_supressao=bool(bruto.get("qualificacaoAcrescimoSupressao")),
        vigencia=bool(bruto.get("qualificacaoVigencia")),
        reajuste=bool(bruto.get("qualificacaoReajuste")),
        fornecedor=bool(bruto.get("qualificacaoFornecedor")),
        valor_acrescido=_numero(bruto.get("valorAcrescido")),
        valor_global=_numero(bruto.get("valorGlobal")),
        prazo_aditado_dias=int(prazo) if isinstance(prazo, int | float) else None,
        vigencia_fim=_data(bruto.get("dataVigenciaFim")),
    )


# Modalidades de contratação do PNCP. A busca por município exige uma por consulta.
MODALIDADES = range(1, 14)


def conferir(
    contratos: list[Contrato],
    ini: date,
    fim: date,
    *,
    cnpj_orgao: str | None,
    pela_atualizacao: bool,
) -> list[Contrato]:
    """Descarta (com log) o que a API devolveu fora do órgão ou do período pedidos.

    Alguns filtros do PNCP são ignorados em silêncio; se um dia isso acontecer aqui, os dados
    de outro órgão ou de outro período não entram na análise.
    """
    cnpj = so_digitos(cnpj_orgao) if cnpj_orgao else None
    certos, fora = [], 0
    for c in contratos:
        quando = c.atualizado_em.date() if pela_atualizacao and c.atualizado_em else None
        if not pela_atualizacao:
            quando = c.data_publicacao
        if (cnpj and c.orgao_cnpj != cnpj) or (quando and not ini <= quando <= fim):
            fora += 1
            continue
        certos.append(c)
    if fora:
        log.warning(
            "PNCP devolveu %d contrato(s) fora do filtro (órgão %s, %s a %s); descartados",
            fora,
            cnpj or "qualquer",
            ini,
            fim,
        )
    return certos


class PNCP:
    def __init__(
        self, http: ClienteHTTP | None = None, http_integracao: ClienteHTTP | None = None
    ) -> None:
        # O PNCP é a fonte principal (sem ele não há análise) e fica lento em picos: mais
        # paciência que as fontes opcionais, para um dia ruim não derrubar a rodada inteira.
        self.http = http or ClienteHTTP(BASE_URL, timeout=60.0, tentativas=5)
        self._http_integracao = http_integracao

    @property
    def http_integracao(self) -> ClienteHTTP:
        """Cliente da API de integração, criado só quando alguém pede termos."""
        if self._http_integracao is None:
            self._http_integracao = ClienteHTTP(
                BASE_URL_INTEGRACAO,
                cache_ttl=24 * 3600,  # termos novos saem devagar; o vigia roda 1x por semana
                cache_disco=pasta_cache() / "termos",
            )
        return self._http_integracao

    async def termos_do_contrato(self, contrato_id: str) -> list[TermoContrato]:
        """Termos (aditivos, apostilamentos...) de um contrato, pelo número de controle PNCP.

        O PNCP responde 204 quando o contrato não tem termos e 404 quando o contrato não
        existe: nos dois casos, lista vazia. Erros de rede viram `ErroFonte`.
        """
        partes = partes_contrato(contrato_id)
        if not partes:
            return []
        cnpj, ano, seq = partes
        termos: list[TermoContrato] = []
        pagina = 1
        while True:
            dados = await self.http_integracao.get_json(
                f"/v1/orgaos/{cnpj}/contratos/{ano}/{seq}/termos",
                {"pagina": pagina, "tamanhoPagina": TERMOS_POR_PAGINA},
            )
            lote = dados if isinstance(dados, list) else []
            termos += [termo_de_pncp(t) for t in lote if isinstance(t, dict)]
            if len(lote) < TERMOS_POR_PAGINA:
                break
            pagina += 1
        return sorted(termos, key=lambda t: t.sequencial)

    async def termos_dos_contratos(
        self, contrato_ids: set[str], concorrencia: int = 3
    ) -> tuple[dict[str, list[TermoContrato]], list[str]]:
        """Termos de vários contratos. Retorna (termos por contrato, contratos que falharam)."""
        sem = asyncio.Semaphore(concorrencia)

        async def um(cid: str) -> tuple[str, list[TermoContrato] | None]:
            async with sem:
                try:
                    return cid, await self.termos_do_contrato(cid)
                except Exception as e:
                    log.warning("termos do contrato %s indisponíveis: %s", cid, e)
                    return cid, None

        resultado = await asyncio.gather(*(um(c) for c in sorted(contrato_ids)))
        termos = {cid: ts for cid, ts in resultado if ts is not None}
        falhas = [cid for cid, ts in resultado if ts is None]
        return termos, falhas

    async def pagina_contratos(
        self,
        data_inicial: date,
        data_final: date,
        *,
        cnpj_orgao: str | None = None,
        pagina: int = 1,
        tamanho_pagina: int | None = None,
        pela_atualizacao: bool = False,
    ) -> tuple[list[Contrato], int]:
        """Uma página de contratos publicados no período (ou, com `pela_atualizacao`,
        atualizados no período: inclui retificações de contratos antigos).
        Retorna (contratos, total_paginas)."""
        endpoint = "/v1/contratos/atualizacao" if pela_atualizacao else "/v1/contratos"
        dados = await self.http.get_json(
            endpoint,
            {
                "dataInicial": data_inicial.strftime("%Y%m%d"),
                "dataFinal": data_final.strftime("%Y%m%d"),
                "cnpjOrgao": so_digitos(cnpj_orgao) if cnpj_orgao else None,
                "pagina": pagina,
                "tamanhoPagina": limite_pagina(endpoint, tamanho_pagina),
            },
        )
        if not dados:
            return [], 0
        contratos = conferir(
            [contrato_de_pncp(c) for c in dados.get("data") or []],
            data_inicial,
            data_final,
            cnpj_orgao=cnpj_orgao,
            pela_atualizacao=pela_atualizacao,
        )
        return contratos, int(dados.get("totalPaginas") or 0)

    async def dados_da_compra(self, compra_id: str) -> dict[str, Any] | None:
        """O que a compra de origem acrescenta ao contrato: modalidade, amparo legal e valores
        totais (campos de `Contrato`). None se a compra não existir ou não tiver modalidade."""
        partes = _partes_compra(compra_id)
        if not partes:
            return None
        cnpj, ano, seq = partes
        dados = await self.http.get_json(f"/v1/orgaos/{cnpj}/compras/{ano}/{seq}")
        if not dados or dados.get("modalidadeId") is None:
            return None
        amparo = dados.get("amparoLegal") or {}
        return {
            "modalidade_id": int(dados["modalidadeId"]),
            "modalidade": dados.get("modalidadeNome") or "",
            "amparo_legal": (amparo.get("nome") or "").strip() or None,
            "compra_valor_estimado": _numero(dados.get("valorTotalEstimado")),
            "compra_valor_homologado": _numero(dados.get("valorTotalHomologado")),
        }

    async def modalidade_da_compra(self, compra_id: str) -> tuple[int, str] | None:
        """Modalidade (id, nome) da compra que originou um contrato."""
        dados = await self.dados_da_compra(compra_id)
        return (dados["modalidade_id"], dados["modalidade"]) if dados else None

    async def com_modalidades(
        self, contratos: list[Contrato], compra_ids: set[str], concorrencia: int = 5
    ) -> list[Contrato]:
        """Preenche modalidade, amparo legal e valores da compra dos contratos cujas compras
        estão em `compra_ids`."""
        sem = asyncio.Semaphore(concorrencia)

        async def uma(cid: str) -> tuple[str, dict[str, Any] | None]:
            async with sem:
                try:
                    return cid, await self.dados_da_compra(cid)
                except Exception:
                    return cid, None

        compras = dict(await asyncio.gather(*(uma(c) for c in sorted(compra_ids))))
        return [
            c.model_copy(update=d) if c.compra_id and (d := compras.get(c.compra_id)) else c
            for c in contratos
        ]

    async def contratos(
        self,
        data_inicial: date,
        data_final: date,
        *,
        cnpj_orgao: str | None = None,
        limite: int | None = None,
        pela_atualizacao: bool = False,
        concorrencia: int = CONCORRENCIA_PAGINAS,
    ) -> AsyncIterator[Contrato]:
        """Itera por todos os contratos do período, cuidando de janelas e paginação.

        Cada página leva de 10 a 30 s no PNCP: as primeiras páginas de todas as janelas e,
        depois, as demais páginas de cada janela são pedidas juntas (até `concorrencia` por
        vez). A ordem do resultado é a mesma de pedir uma a uma."""
        sem = asyncio.Semaphore(concorrencia)

        async def pagina(ini: date, fim: date, n: int) -> tuple[list[Contrato], int]:
            async with sem:
                return await self.pagina_contratos(
                    ini, fim, cnpj_orgao=cnpj_orgao, pagina=n, pela_atualizacao=pela_atualizacao
                )

        js = janelas(data_inicial, data_final)
        pedidas = [asyncio.ensure_future(pagina(ini, fim, 1)) for ini, fim in js]
        vistos = 0
        try:
            for (ini, fim), primeira in zip(js, list(pedidas), strict=True):
                contratos, total = await primeira
                resto = [asyncio.ensure_future(pagina(ini, fim, n)) for n in range(2, total + 1)]
                pedidas += resto
                for proxima in [None, *resto]:
                    if proxima is not None:
                        contratos, _ = await proxima
                    for c in contratos:
                        yield c
                        vistos += 1
                        if limite is not None and vistos >= limite:
                            return
        finally:
            for tarefa in pedidas:
                tarefa.cancel()
            await asyncio.gather(*pedidas, return_exceptions=True)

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
                "tamanhoPagina": limite_pagina("/v1/contratacoes/publicacao"),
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
        fora = 0
        for registro in (r for lote in lotes for r in lote):
            org = registro.get("orgaoEntidade") or {}
            unidade = registro.get("unidadeOrgao") or {}
            cnpj = so_digitos(org.get("cnpj") or "")
            publicada = _data(registro.get("dataPublicacaoPncp"))
            if (
                not cnpj
                or str(unidade.get("codigoIbge") or "") != str(codigo_ibge)
                or (publicada and not data_inicial <= publicada <= data_final)
            ):
                fora += 1  # se a API ignorar um filtro um dia, não misturamos cidades
                continue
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
        if fora:
            log.warning(
                "PNCP devolveu %d contratação(ões) fora do município %s ou do período; descartadas",
                fora,
                codigo_ibge,
            )
        return sorted(orgaos.values(), key=lambda o: (not o.municipal, -o.contratacoes, o.nome))
