"""Servidor MCP do Holofote: expõe dados públicos brasileiros como ferramentas para IAs.

Rodar:  uv run holofote-mcp        (transporte stdio, para Claude Desktop/Code etc.)
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from holofote.fontes import IBGE, PNCP, CadastroSancoes, ConsultaCNPJ
from holofote.localizar import (
    JANELA_MINIMA_DIAS,
    MAXIMO_VIZINHAS_PADRAO,
    ErroMunicipio,
    cidades_vizinhas,
    escolher_vizinhas,
    orgaos_da_cidade,
    prefeitura,
)
from holofote.modelos import (
    Alerta,
    Empresa,
    Municipio,
    Relatorio,
    RelatorioRegional,
    Sancao,
    Vizinhanca,
)
from holofote.radar import REGRAS, analisar_orgao
from holofote.radar.regional import MAXIMO_ORGAOS, analisar_regiao
from holofote.util import so_digitos

mcp = MCPServer(
    "holofote",
    instructions=(
        "Ferramentas de dados públicos brasileiros: contratos públicos (PNCP), cadastro de "
        "empresas (Receita Federal via BrasilAPI) e municípios (IBGE), além de um radar que "
        "aponta indícios em contratações de um órgão. Alertas do radar são indícios, não "
        "provas: ao apresentá-los, deixe isso claro e cite os links dos contratos. Para "
        "explicar um alerta ao usuário (o que a regra verifica, de onde vieram os dados, o "
        "que conferir), use explicar_alerta; para aprofundar um alerta (linha do tempo, ficha da "
        "empresa, documentos do contrato e pedido pela LAI), use montar_dossie."
    ),
)

# O httpx registra cada requisição em INFO; para o usuário do MCP isso é só ruído.
logging.getLogger("httpx").setLevel(logging.WARNING)

_pncp = PNCP()
_cnpj = ConsultaCNPJ()
_ibge = IBGE()
_sancoes = CadastroSancoes()

Data = Annotated[date, Field(description="Data no formato AAAA-MM-DD")]
Nivel = Annotated[
    Literal["imediata", "intermediaria"],
    Field(
        description="Região geográfica do IBGE: imediata (padrão; a área de influência da "
        "cidade, em geral 5 a 15 cidades) ou intermediaria (junta várias imediatas, dezenas "
        "de cidades)"
    ),
]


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
async def listar_cidades_vizinhas(
    cidade: Annotated[str, Field(description='Nome da cidade com UF, ex.: "Uberlândia MG"')],
    nivel: Nivel = "imediata",
) -> Vizinhanca:
    """Lista as cidades da mesma região geográfica do IBGE que a cidade informada, das mais
    populosas para as menos, com a população estimada. Não consulta o PNCP: é rápida.

    Use para responder "quais são as cidades vizinhas/da região de X" ou para escolher
    cidades para analisar_cidade_e_vizinhas. Uma região pode ter só a própria cidade
    (ex.: Brasília); aí `vizinhas` vem vazia.
    """
    return await cidades_vizinhas(cidade, nivel, ibge=_ibge)


@mcp.tool()
async def analisar_cidade_e_vizinhas(
    cidade: Annotated[str, Field(description='Nome da cidade com UF, ex.: "Uberlândia MG"')],
    data_inicial: Data,
    data_final: Data,
    nivel: Nivel = "imediata",
    max_vizinhas: Annotated[
        int,
        Field(
            ge=1,
            le=MAXIMO_ORGAOS - 1,
            description="Quantas cidades vizinhas entram, das mais populosas para as menos. "
            "Cada uma custa dezenas de consultas ao PNCP; mantenha baixo (3 a 5).",
        ),
    ] = MAXIMO_VIZINHAS_PADRAO,
) -> dict:
    """Análise regional automática: cruza a prefeitura da cidade com as prefeituras das
    cidades vizinhas (mesma região do IBGE) atrás de grupos de empresas ligadas que atuam
    em várias delas. É o mesmo que analisar_rede_de_orgaos, sem precisar achar os CNPJs.

    Vizinhas sem prefeitura no PNCP no período são puladas e a próxima mais populosa entra.
    A resposta diz quais cidades entraram (`cidades_analisadas`) e quais ficaram de fora e
    por quê; conte isso ao usuário. Pode levar vários minutos.
    """
    municipio, orgaos = await orgaos_da_cidade(
        cidade, data_inicial, data_final, ibge=_ibge, pncp=_pncp
    )
    principal = prefeitura(orgaos, municipio.nome)
    if principal is None:
        raise ErroMunicipio(
            f"Não achei a prefeitura de {municipio.nome} ({municipio.uf}) entre os órgãos do "
            "PNCP nesse período. Veja os órgãos com listar_orgaos_do_municipio."
        )
    escolha = await escolher_vizinhas(
        [municipio], nivel, max_vizinhas, data_inicial, data_final, ibge=_ibge, pncp=_pncp
    )
    if not escolha.incluidas:
        raise ErroMunicipio(
            f"Nenhuma cidade vizinha de {municipio.nome} ({municipio.uf}) publicou no PNCP com "
            "prefeitura identificável nesse período. Tente nivel='intermediaria' ou "
            "analisar_rede_de_orgaos com outros órgãos."
        )
    analisadas = [(municipio, principal)] + [
        (m, prefeitura(orgs, m.nome)) for m, orgs in escolha.incluidas
    ]
    relatorio = await analisar_regiao(
        [o.cnpj for _, o in analisadas],
        data_inicial,
        data_final,
        pncp=_pncp,
        cnpj=_cnpj,
        sancoes=_sancoes,
    )
    return {
        "regiao": escolha.regioes[0].regiao.model_dump(),
        "cidades_analisadas": [
            {"municipio": m.model_dump(), "prefeitura": o.model_dump()} for m, o in analisadas
        ],
        "vizinhas_sem_prefeitura_no_pncp": [m.model_dump() for m in escolha.sem_orgao_no_pncp],
        "vizinhas_fora_do_limite": [m.model_dump() for m in escolha.fora_do_limite],
        "relatorio": relatorio.model_dump(mode="json"),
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
    de cada fornecedor na região. Pode levar vários minutos. Para uma cidade e suas
    vizinhas sem procurar CNPJs, use analisar_cidade_e_vizinhas.
    """
    return await analisar_regiao(
        cnpjs_orgaos, data_inicial, data_final, pncp=_pncp, cnpj=_cnpj, sancoes=_sancoes
    )


@mcp.tool()
def explicar_alerta(
    alerta: Annotated[
        Alerta,
        Field(description="Um alerta como veio de analisar_orgao_publico ou da análise regional"),
    ],
    numero: Annotated[
        int | None,
        Field(
            description="Posição do alerta na análise, se conhecida (a mesma do comando "
            "holofote lai e da âncora #alerta-N do relatório HTML)"
        ),
    ] = None,
) -> dict:
    """Explica um alerta do radar para quem vai conferir: o que a regra verifica e por que
    isso merece atenção, de que fonte pública veio cada dado, links oficiais (contrato no
    PNCP, CNPJ na Receita, sanção na CGU, tabela CMED, série da ANP, diário oficial), o que
    conferir, as explicações alternativas comuns e os documentos a pedir pela Lei de Acesso
    à Informação. Use para apresentar um alerta sem acusar ninguém.
    """
    from holofote.explicacao import explicar_alerta as explicar

    return explicar(alerta, numero).como_dict()


@mcp.tool()
async def montar_dossie(
    alerta: Annotated[
        Alerta | None,
        Field(
            description="O alerta, como veio de analisar_orgao_publico ou da análise regional. "
            "Use este OU arquivo_analise."
        ),
    ] = None,
    arquivo_analise: Annotated[
        str | None,
        Field(
            description="Caminho de uma análise salva com `holofote radar --json`; com ele, "
            "informe numero"
        ),
    ] = None,
    numero: Annotated[
        int | None,
        Field(description="Número do alerta na análise salva (o mesmo do holofote lai)"),
    ] = None,
    orgao_nome: Annotated[str | None, Field(description="Nome do órgão, se conhecido")] = None,
    salvar_em: Annotated[
        str | None,
        Field(
            description="Pasta onde gravar o dossiê (página HTML, Markdown, CSVs, pedido LAI). "
            "Só se o usuário pedir os arquivos."
        ),
    ] = None,
) -> dict:
    """Monta o dossiê de apuração de um alerta: a linha do tempo (abertura da empresa,
    entrada de sócios, punições, assinatura de contratos e aditivos, publicação), a ficha da
    empresa na Receita e na CGU, os contratos completos no PNCP com os documentos publicados
    (o contrato assinado ou a nota de empenho, quando o órgão publicou), os outros alertas do
    mesmo fornecedor, a precisão medida da regra, o que conferir e o pedido pela Lei de Acesso
    à Informação. Use quando o usuário quiser aprofundar um alerta específico. O dossiê tem
    nomes reais: apresente como material para apuração, nunca como acusação.
    """
    from holofote.dossie import FontesPublicas, montar, relatorio_de_um_alerta
    from holofote.dossie_saida import escrever, pasta_padrao
    from holofote.radar.novidades import carregar_relatorio

    if arquivo_analise:
        if numero is None:
            raise ValueError("informe numero junto com arquivo_analise")
        rel, n, arquivo = carregar_relatorio(arquivo_analise), numero, arquivo_analise
    elif alerta is not None:
        rel, n, arquivo = relatorio_de_um_alerta(alerta, orgao_nome=orgao_nome), 1, "conversa"
    else:
        raise ValueError("informe alerta ou arquivo_analise")
    d = await montar(rel, n, FontesPublicas(_pncp, _cnpj, _sancoes), arquivo=arquivo)
    resultado = d.model_dump(mode="json", exclude={"explicacao"})
    resultado["como_conferir"] = d.explicacao
    if salvar_em:
        resultado["pasta"] = str(escrever(d, salvar_em or pasta_padrao(d)).resolve())
    return resultado


@mcp.resource("holofote://regras")
def listar_regras() -> str:
    """Explicação de cada regra do radar."""
    from holofote.radar.aditivos import aditivo_acima_do_limite
    from holofote.radar.combustivel import combustivel_acima_da_anp
    from holofote.radar.diario_oficial import contrato_fora_do_pncp
    from holofote.radar.diretas import contratacao_direta_sem_pncp
    from holofote.radar.doacoes import socio_doou_a_eleito
    from holofote.radar.remedios import remedio_acima_do_teto_cmed
    from holofote.radar.sancoes import empresa_punida

    regras = {
        **REGRAS,
        "empresa_punida": empresa_punida,
        "combustivel_acima_da_anp": combustivel_acima_da_anp,
        "aditivo_acima_do_limite": aditivo_acima_do_limite,
        "remedio_acima_do_teto_cmed": remedio_acima_do_teto_cmed,
        "contrato_fora_do_pncp": contrato_fora_do_pncp,
        "socio_doou_a_eleito": socio_doou_a_eleito,
        "contratacao_direta_sem_pncp": contratacao_direta_sem_pncp,
    }
    return "\n\n".join(f"## {nome}\n{(fn.__doc__ or '').strip()}" for nome, fn in regras.items())


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
