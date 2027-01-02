"""Pedido de acesso à informação (Lei 12.527/2011) a partir de um alerta do radar.

Um indício só vira fato (ou cai) com os documentos do próprio órgão: edital, propostas,
termos, notas fiscais. Este módulo escreve o pedido que qualquer pessoa pode protocolar no
serviço de informação ao cidadão (e-SIC) da prefeitura, pedindo exatamente os documentos que
confirmam ou derrubam aquele indício.

O texto é neutro de propósito: pede documentos, não acusa ninguém, e não diz por que a
pessoa quer a informação (a LAI proíbe exigir o motivo, art. 10, § 3º). Não é orientação
jurídica.
"""

from __future__ import annotations

from datetime import date

from holofote.modelos import Alerta, Relatorio, RelatorioRegional
from holofote.radar.novidades import alertas_por_orgao
from holofote.radar.regras import nome_regra
from holofote.util import formatar_cnpj

PRAZO = (
    "Peço a resposta no prazo de 20 (vinte) dias, prorrogável por mais 10 (dez) mediante "
    "justificativa expressa (art. 11, §§ 1º e 2º), de preferência em formato eletrônico "
    "(art. 11, § 5º). Se alguma informação for negada, total ou parcialmente, "
    "peço que a negativa seja fundamentada e indique a autoridade a quem cabe recurso "
    "(art. 11, § 4º, e art. 15)."
)

# O que pedir em cada regra: os documentos que confirmam ou derrubam o indício.
_DOCUMENTOS: dict[str, list[str]] = {
    "empresa_recente": [
        "o processo de contratação completo, incluindo os documentos de habilitação "
        "apresentados pela contratada (atestados de capacidade técnica, comprovação de "
        "qualificação econômico-financeira);",
        "as notas fiscais e os comprovantes de entrega ou de execução do objeto.",
    ],
    "capital_incompativel": [
        "os documentos de qualificação econômico-financeira apresentados pela contratada e o "
        "parecer que os aceitou;",
        "as garantias contratuais prestadas, se houver.",
    ],
    "mei_acima_do_limite": [
        "os documentos de habilitação apresentados pela contratada;",
        "as notas fiscais emitidas pela contratada para o órgão no ano.",
    ],
    "situacao_irregular": [
        "a certidão de regularidade e o comprovante de inscrição no CNPJ da contratada "
        "juntados ao processo, com as datas de emissão;",
        "os pagamentos feitos à contratada, com data e valor.",
    ],
    "socio_recente": [
        "os documentos de habilitação jurídica da contratada juntados ao processo (contrato "
        "social e alterações vigentes na data da proposta), incluindo, se houver, o ato de "
        "transformação do tipo societário da empresa.",
    ],
    "socios_em_comum": [
        "a ata da sessão pública, as propostas de todos os participantes e o mapa de lances de "
        "cada processo envolvido;",
        "os documentos de habilitação jurídica (contrato social) das empresas participantes.",
    ],
    "contato_em_comum": [
        "a ata da sessão pública, as propostas de todos os participantes e o mapa de lances de "
        "cada processo envolvido;",
        "os documentos de habilitação jurídica (contrato social) das empresas participantes.",
    ],
    "fracionamento": [
        "o processo de cada contratação direta envolvida, com o termo de referência, as "
        "pesquisas de preço e a justificativa da escolha do fornecedor;",
        "o plano de contratações anual do órgão para o exercício, se houver;",
        "a justificativa para não reunir as contratações de mesmo objeto num único processo.",
    ],
    "concentracao_fornecedor": [
        "a lista de processos de contratação com esse fornecedor no período, com a modalidade e "
        "o número de participantes de cada um;",
        "as atas das sessões públicas desses processos.",
    ],
    "valor_atipico": [
        "o termo de referência ou projeto básico;",
        "a pesquisa de preços que embasou o valor estimado (art. 23 da Lei 14.133/2021);",
        "as propostas recebidas e a ata da sessão.",
    ],
    "rede_entre_orgaos": [
        "a ata da sessão pública, as propostas de todos os participantes e o mapa de lances de "
        "cada processo envolvido.",
    ],
    "empresa_punida": [
        "as consultas a cadastros de empresas punidas (CEIS, CNEP, cadastros estaduais) feitas "
        "na habilitação, com a data de cada consulta;",
        "a justificativa para a contratação, caso a sanção fosse conhecida.",
    ],
    "aditivo_acima_do_limite": [
        "o contrato e todos os termos aditivos e apostilamentos, com os pareceres jurídicos e "
        "técnicos de cada um;",
        "a justificativa para os acréscimos e o cálculo do percentual sobre o valor inicial "
        "atualizado (art. 125 da Lei 14.133/2021).",
    ],
    "remedio_acima_do_teto_cmed": [
        "a pesquisa de preços do processo e a consulta à tabela da CMED feita antes da "
        "contratação;",
        "a proposta da contratada, com a marca e a apresentação ofertadas;",
        "as notas fiscais de entrega dos itens.",
    ],
    "combustivel_acima_da_anp": [
        "a pesquisa de preços do processo, incluindo a consulta ao levantamento de preços da ANP;",
        "a proposta da contratada e as notas fiscais de abastecimento, com o preço por litro.",
    ],
    "publicacao_atrasada": [
        "a data de assinatura e a data de divulgação no Portal Nacional de Contratações Públicas "
        "(PNCP) de cada contrato listado, com a justificativa do prazo (art. 94 da Lei "
        "14.133/2021);",
        "a indicação da modalidade de cada contratação (licitação, dispensa ou inexigibilidade).",
    ],
    "contratacao_direta_sem_pncp": [
        "o processo de contratação direta completo (art. 72 da Lei 14.133/2021): documento de "
        "formalização da demanda, estimativa de despesa, parecer jurídico, razão da escolha do "
        "contratado e justificativa de preço;",
        "o ato que autorizou a contratação direta e o contrato, com a data e o número de "
        "controle da divulgação no Portal Nacional de Contratações Públicas (PNCP) ou, se não "
        "foram divulgados, a justificativa;",
        "as notas de empenho listadas e os comprovantes de liquidação e pagamento.",
    ],
    "socio_doou_a_eleito": [
        "o processo de contratação completo de cada contrato listado (termo de referência, "
        "pesquisa de preços, propostas de todos os participantes e parecer jurídico);",
        "a indicação de quem autorizou e de quem assinou cada contratação;",
        "as declarações de inexistência de conflito de interesses e de parentesco apresentadas "
        "pela contratada (art. 14 da Lei 14.133/2021).",
    ],
    "contrato_fora_do_pncp": [
        "a íntegra do contrato publicado no diário oficial;",
        "o número de controle do contrato no Portal Nacional de Contratações Públicas (PNCP) ou, "
        "se ele não foi divulgado lá, a justificativa (art. 94 da Lei 14.133/2021).",
    ],
    "cnae_incompativel": [
        "os documentos de habilitação jurídica e técnica da contratada (contrato social e "
        "atestados de capacidade técnica).",
    ],
}
_PADRAO = [
    "o processo de contratação completo (termo de referência, pesquisa de preços, propostas, "
    "ata e documentos de habilitação);",
    "as notas fiscais e os comprovantes de execução do objeto.",
]


def documentos(regra: str) -> list[str]:
    """Documentos a pedir para conferir um alerta da regra."""
    return _DOCUMENTOS.get(regra, _PADRAO)


def link_contrato(id_pncp: str) -> str:
    """'CNPJ-2-SEQUENCIAL/ANO' -> URL pública do contrato no PNCP."""
    try:
        cnpj, _, resto = id_pncp.split("-", 2)
        seq, ano = resto.split("/")
        return f"https://pncp.gov.br/app/contratos/{cnpj}/{ano}/{int(seq)}"
    except ValueError:
        return id_pncp


def alertas_numerados(rel: Relatorio | RelatorioRegional) -> list[tuple[int, str, Alerta]]:
    """(número, CNPJ do órgão ou 'rede', alerta), na ordem do relatório, a partir de 1."""
    return [(i, orgao, a) for i, (orgao, a) in enumerate(alertas_por_orgao(rel), start=1)]


def _nomes_orgaos(rel: Relatorio | RelatorioRegional) -> dict[str, str | None]:
    if isinstance(rel, Relatorio):
        return {rel.orgao_cnpj: rel.orgao_nome}
    return {r.orgao_cnpj: r.orgao_nome for r in rel.relatorios}


def _orgao_do_contrato(id_pncp: str) -> str | None:
    cnpj = id_pncp.split("-", 1)[0]
    return cnpj if len(cnpj) == 14 and cnpj.isdigit() else None


def pedido(
    rel: Relatorio | RelatorioRegional,
    numero: int,
    *,
    hoje: date | None = None,
) -> str:
    """Texto do pedido de acesso à informação para o alerta `numero` (de alertas_numerados).

    Num alerta de rede (vários órgãos), o pedido vai para o órgão do primeiro contrato: os
    outros órgãos recebem pedidos separados, um por órgão."""
    alertas = alertas_numerados(rel)
    if not 1 <= numero <= len(alertas):
        raise ValueError(f"não há alerta {numero}: o relatório tem {len(alertas)}")
    _, orgao, alerta = alertas[numero - 1]
    nomes = _nomes_orgaos(rel)
    if orgao == "rede":
        orgao = next((o for c in alerta.contratos if (o := _orgao_do_contrato(c))), rel_orgao(rel))
    nome = nomes.get(orgao) or "[nome do órgão]"
    hoje = hoje or date.today()
    contratos = [c for c in alerta.contratos if _orgao_do_contrato(c) in (orgao, None)]
    contratos = contratos or alerta.contratos

    linhas = [
        f"Ao Serviço de Informação ao Cidadão (SIC) de {nome}",
        *([f"CNPJ {formatar_cnpj(orgao)}"] if orgao and orgao.isdigit() else []),
        "",
        "Assunto: pedido de acesso à informação (Lei nº 12.527/2011)",
        "",
        "Com base no art. 5º, XXXIII, da Constituição Federal e nos arts. 10 e 11 da Lei nº "
        "12.527/2011 (Lei de Acesso à Informação), solicito cópia dos seguintes documentos "
        "referentes "
        + (
            "aos contratos abaixo, publicados no Portal Nacional de Contratações Públicas (PNCP):"
            if len(contratos) > 1
            else "ao contrato abaixo, publicado no Portal Nacional de Contratações Públicas (PNCP):"
            if contratos
            else "à contratação descrita abaixo:"
        ),
        "",
    ]
    linhas += [f"- {c}: {link_contrato(c)}" for c in contratos[:20]]
    if len(contratos) > 20:
        linhas.append(f"- e mais {len(contratos) - 20} contratos do mesmo fornecedor no período")
    if not contratos:
        # O título do alerta pode trazer a conclusão do radar; o pedido só descreve o contrato.
        linhas.append(f"- {alerta.titulo.split(', não encontrado')[0]}")
    linhas += ["", "Documentos solicitados:", ""]
    linhas += [f"{i}. {d}" for i, d in enumerate(documentos(alerta.regra), start=1)]
    linhas += [
        "",
        PRAZO,
        "",
        "Informo que, nos termos do art. 10, § 3º, da Lei nº 12.527/2011, não é exigível a "
        "apresentação dos motivos do pedido.",
        "",
        f"[cidade], {hoje.strftime('%d/%m/%Y')}.",
        "",
        "[seu nome]",
        "[seu CPF ou documento de identificação]",
        "[e-mail ou endereço para resposta]",
    ]
    return "\n".join(linhas).strip() + "\n"


def rel_orgao(rel: Relatorio | RelatorioRegional) -> str:
    if isinstance(rel, Relatorio):
        return rel.orgao_cnpj
    return rel.relatorios[0].orgao_cnpj if rel.relatorios else ""


def resumo_para_quem_pede(alerta: Alerta) -> str:
    """O que está sendo conferido, para a pessoa (não vai no pedido, que é neutro)."""
    return f"[{nome_regra(alerta.regra)}] {alerta.titulo}"
