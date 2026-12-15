"""Servidor MCP do Holofote: expõe dados públicos brasileiros como ferramentas para IAs.

Rodar:  uv run holofote-mcp        (transporte stdio, para Claude Desktop/Code etc.)
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from holofote.fontes import IBGE, PNCP, CadastroSancoes, ConsultaCNPJ
from holofote.localizar import JANELA_MINIMA_DIAS, orgaos_da_cidade, prefeitura
from holofote.modelos import Empresa, Municipio, Relatorio, RelatorioRegional, Sancao
from holofote.radar import REGRAS, analisar_orgao
from holofote.radar.regional import analisar_regiao
from holofote.util import so_digitos

mcp = MCPServer(
    "holofote",
    instructions=(
        "Ferramentas de dados públicos brasileiros: contratos públicos (PNCP), cadastro de "
        "empresas (Receita Federal via BrasilAPI) e municípios (IBGE), além de um radar que "
        "aponta indícios em contratações de um órgão. Alertas do radar são indícios, não "
        "provas: ao apresentá-los, deixe isso claro e cite os links dos contratos."
    ),
)

# O httpx registra cada requisição em INFO; para o usuário do MCP isso é só ruído.
logging.getLogger("httpx").setLevel(logging.WARNING)

_pncp = PNCP()
_cnpj = ConsultaCNPJ()
_ibge = IBGE()
_sancoes = CadastroSancoes()

Data = Annotated[date, Field(description="Data no formato AAAA-MM-DD")]


@mcp.tool()
async def buscar_contratos(
    data_inicial: Data,
    data_final: Data,
    cnpj_orgao: Annotated[
        str | None, Field(description="CNPJ do órgão contratante (opcional)")
    ] = None,
    pagina: int = 1,
) -> dict:
    """Lista contratos públicos publicados no PNCP no período (máx. 31 dias por consulta).

    Sem cnpj_orgao, traz contratos de todo o Brasil — milhares por dia; prefira filtrar.
    """
    if (data_final - data_inicial).days > 31:
        raise ValueError("Use um período de até 31 dias, ou analisar_orgao para períodos longos.")
    contratos, total_paginas = await _pncp.pagina_contratos(
        data_inicial, data_final, cnpj_orgao=cnpj_orgao, pagina=pagina
    )
    return {
        "pagina": pagina,
        "total_paginas": total_paginas,
        "contratos": [c.model_dump(mode="json") for c in contratos],
    }


@mcp.tool()
async def consultar_empresa(
    cnpj: Annotated[str, Field(description="CNPJ, com ou sem pontuação")],
) -> Empresa | None:
    """Dados cadastrais de uma empresa na Receita Federal: abertura, capital, situação e sócios."""
    return await _cnpj.empresa(cnpj)


@mcp.tool()
async def consultar_sancoes(
    documento: Annotated[str, Field(description="CNPJ ou CPF, com ou sem pontuação")],
) -> list[Sancao]:
    """Punições que impedem contratar com o governo (CEIS e CNEP, da CGU) registradas para o
    CNPJ/CPF, inclusive as de outros estabelecimentos da mesma empresa (mesmo CNPJ raiz).

    Mostra punições vigentes e vencidas; use data_inicio/data_fim para saber se valia numa
    data. O alcance (campo abrangencia) diz se a punição vale para todos os órgãos ou só para
    o ente que puniu.
    """
    doc = so_digitos(documento)
    if len(doc) not in (11, 14):
        raise ValueError("Informe um CNPJ (14 dígitos) ou CPF (11 dígitos).")
    return (await _sancoes.das_empresas({doc})).get(doc, [])


@mcp.tool()
async def buscar_municipio(
    nome: str,
    uf: Annotated[str | None, Field(description="Sigla da UF, ex.: SP")] = None,
) -> list[Municipio]:
    """Encontra municípios pelo nome (ignora acentos) e devolve o código IBGE."""
    return (await _ibge.buscar_municipio(nome, uf))[:20]


@mcp.tool()
async def listar_orgaos_do_municipio(
    cidade: Annotated[str, Field(description='Nome da cidade com UF, ex.: "Uberlândia MG"')],
    data_inicial: Annotated[
        date | None, Field(description="Início do período (AAAA-MM-DD); padrão: 90 dias atrás")
    ] = None,
    data_final: Annotated[date | None, Field(description="Fim do período; padrão: hoje")] = None,
) -> dict:
    """Descobre os órgãos públicos de uma cidade (prefeitura, câmara, fundos, autarquias,
    consórcios) e seus CNPJs, a partir das contratações publicadas no PNCP. Use antes de
    analisar_orgao_publico quando o usuário só souber o nome da cidade. Olha no mínimo 90 dias.
    """
    fim = data_final or date.today()
    ini = data_inicial or fim - timedelta(days=JANELA_MINIMA_DIAS)
    municipio, orgaos = await orgaos_da_cidade(cidade, ini, fim, ibge=_ibge, pncp=_pncp)
    principal = prefeitura(orgaos, municipio.nome)
    return {
        "municipio": municipio.model_dump(),
        "prefeitura": principal.model_dump() if principal else None,
        "orgaos": [o.model_dump() for o in orgaos],
    }


@mcp.tool()
async def analisar_orgao_publico(
    cnpj_orgao: Annotated[str, Field(description="CNPJ do órgão (prefeitura, secretaria...)")],
    data_inicial: Data,
    data_final: Data,
    usar_ia: Annotated[
        bool,
        Field(
            description="Também compara o ramo (CNAE) das empresas com o objeto dos "
            "contratos usando o Claude. Tem custo de API; use só se o usuário pedir."
        ),
    ] = False,
) -> Relatorio:
    """Roda o radar de indícios sobre os contratos de um órgão no período.

    Cruza contratos do PNCP com o cadastro dos fornecedores e aplica regras como:
    empresa recém-aberta, sócios em comum entre fornecedores, valor atípico,
    concentração em um fornecedor, capital social incompatível, empresa punida
    (CEIS/CNEP, da CGU) contratada durante a punição e termos aditivos de acréscimo acima
    do limite da Lei 14.133/2021.
    Pode levar alguns minutos em órgãos grandes.
    """
    return await analisar_orgao(
        cnpj_orgao,
        data_inicial,
        data_final,
        pncp=_pncp,
        cnpj=_cnpj,
        sancoes=_sancoes,
        usar_ia=usar_ia,
    )


@mcp.tool()
async def analisar_rede_de_orgaos(
    cnpjs_orgaos: Annotated[
        list[str], Field(description="CNPJs de 2 a 15 órgãos, ex.: prefeituras vizinhas")
    ],
    data_inicial: Data,
    data_final: Data,
) -> RelatorioRegional:
    """Cruza os fornecedores de vários órgãos atrás de grupos de empresas ligadas (mesmos
    sócios, endereço ou contatos) que atuam em vários deles, além de somar os indícios
    de cada fornecedor na região. Pode levar vários minutos.
    """
    return await analisar_regiao(
        cnpjs_orgaos, data_inicial, data_final, pncp=_pncp, cnpj=_cnpj, sancoes=_sancoes
    )


@mcp.resource("holofote://regras")
def listar_regras() -> str:
    """Explicação de cada regra do radar."""
    from holofote.radar.aditivos import aditivo_acima_do_limite
    from holofote.radar.sancoes import empresa_punida

    regras = {
        **REGRAS,
        "empresa_punida": empresa_punida,
        "aditivo_acima_do_limite": aditivo_acima_do_limite,
    }
    return "\n\n".join(f"## {nome}\n{(fn.__doc__ or '').strip()}" for nome, fn in regras.items())


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
