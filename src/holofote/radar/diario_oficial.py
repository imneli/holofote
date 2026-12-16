"""Regra `contrato_fora_do_pncp`: contrato publicado no diário oficial e ausente do PNCP.

Pela Lei 14.133/2021 (arts. 94 e 174), todo contrato tem de ser divulgado no PNCP, em até
10 dias úteis (contratação direta) ou 20 dias úteis (licitação) depois da assinatura: é
condição de eficácia do contrato. Muitas prefeituras ainda publicam só no diário oficial.

A regra lê os extratos de contrato do diário (Querido Diário) e procura cada um no PNCP, em
qualquer órgão da cidade (prefeitura, fundos, autarquias, câmara), em qualquer data de
publicação. Como o alerta diz que a prefeitura não cumpriu a lei, ela é conservadora:

- só entram extratos com CNPJ válido do contratado e valor;
- "achado" é qualquer contrato ou empenho do mesmo fornecedor (mesmo CNPJ raiz) na cidade
  com valor igual (até 1% de diferença), em qualquer data;
- se o fornecedor tem no PNCP algum contrato na cidade perto da data (até 120 dias), mesmo
  com outro valor, não há alerta: pode ser o mesmo contrato com valor ou data diferentes;
- só contratos da Lei 14.133 (extrato que cita a Lei 8.666 sem citar a 14.133, ou assinado
  antes de 2024 sem citar a 14.133, fica de fora) e assinados há mais de 30 dias, para dar
  tempo ao prazo legal de divulgação;
- extratos que não deu para conferir no PNCP (busca falhou) não viram alerta.

O alerta não entra no ranking de fornecedores: a falha é de quem contratou, não da empresa.
"""

from __future__ import annotations

from datetime import date, timedelta

from holofote.fontes.extratos import ExtratoContrato
from holofote.fontes.pncp_busca import MAXIMO_PAGINAS, TAMANHO_PAGINA
from holofote.modelos import Alerta, Contrato, Severidade
from holofote.util import formatar_reais

REGRA = "contrato_fora_do_pncp"
TOLERANCIA_VALOR = 0.01
"""Diferença relativa de valor aceita para dizer que é o mesmo contrato."""
MAXIMO_RESULTADOS_BUSCA = MAXIMO_PAGINAS * TAMANHO_PAGINA
"""Busca cortada (fornecedor com muitos contratos na cidade): a ausência não é afirmada."""
JANELA_MESMO_FORNECEDOR_DIAS = 120
"""Contrato do mesmo fornecedor no PNCP até esta distância da data: pode ser o mesmo."""
PRAZO_DIVULGACAO_DIAS = 30
"""Prazo legal (até 20 dias úteis) com folga: antes disso, não estar no PNCP ainda é normal."""
INICIO_LEI_14133 = date(2024, 1, 1)
"""A partir de 2024 a Lei 8.666 não vale mais para contratos novos."""
POPULACAO_PRAZO_MAIOR = 20_000
FIM_PRAZO_MAIOR = date(2027, 4, 1)
"""Lei 14.133, art. 176: municípios com até 20 mil habitantes têm até 6 anos da publicação da
lei (01/04/2027) para divulgar no site oficial (PNCP) e, até lá, podem publicar no diário."""


def pode_so_no_diario(populacao: int, dia: date) -> bool:
    """Cidade pequena ainda dentro do prazo do art. 176: publicar só no diário é permitido."""
    return populacao <= POPULACAO_PRAZO_MAIOR and dia < FIM_PRAZO_MAIOR


def _mesmo_valor(a: float, b: float) -> bool:
    return abs(a - b) <= max(TOLERANCIA_VALOR * max(a, b), 1.0)


def elegivel(e: ExtratoContrato, hoje: date) -> bool:
    """O extrato pode ser cobrado no PNCP? (CNPJ e valor, Lei 14.133, prazo legal vencido)."""
    if not e.completo:
        return False
    if "8.666" in e.leis and "14.133" not in e.leis:
        return False
    if e.data_referencia < INICIO_LEI_14133 and "14.133" not in e.leis:
        return False
    return (hoje - e.data_referencia).days > PRAZO_DIVULGACAO_DIAS


def situacao(e: ExtratoContrato, no_pncp: list[Contrato]) -> str:
    """'achado', 'duvida' (fornecedor tem contrato perto da data, outro valor) ou 'ausente'."""
    raiz = (e.fornecedor_documento or "")[:8]
    do_fornecedor = [c for c in no_pncp if c.fornecedor_documento[:8] == raiz]
    if any(_mesmo_valor(c.valor_global, e.valor or 0.0) for c in do_fornecedor):
        return "achado"
    if len(no_pncp) >= MAXIMO_RESULTADOS_BUSCA:
        return "duvida"  # a busca foi cortada nos mais recentes: não dá para afirmar a ausência
    janela = timedelta(days=JANELA_MESMO_FORNECEDOR_DIAS)
    perto = [
        c
        for c in do_fornecedor
        if c.data_assinatura is None or abs(c.data_assinatura - e.data_referencia) <= janela
    ]
    return "duvida" if perto else "ausente"


def _dia(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def contrato_fora_do_pncp(
    extratos: list[ExtratoContrato],
    no_pncp: dict[str, list[Contrato]],
    *,
    cidade: str,
    hoje: date | None = None,
) -> list[Alerta]:
    """Um alerta por extrato do diário que não foi encontrado no PNCP.

    `no_pncp`: CNPJ do fornecedor -> contratos dele no PNCP com órgãos da cidade. Fornecedor
    fora do dicionário = não foi possível consultar: o extrato não vira alerta.
    """
    hoje = hoje or date.today()
    alertas = []
    for e in extratos:
        doc = e.fornecedor_documento or ""
        if not elegivel(e, hoje) or doc not in no_pncp:
            continue
        if situacao(e, no_pncp[doc]) != "ausente":
            continue
        numero = f"nº {e.numero}" if e.numero else "sem número no extrato"
        quem = f" ({e.contratante})" if e.contratante else ""
        outros = len(no_pncp[doc])
        alertas.append(
            Alerta(
                regra=REGRA,
                severidade=Severidade.MEDIA,
                titulo=(
                    f"Contrato {numero}{quem} publicado no diário oficial em "
                    f"{_dia(e.diario_data)}, não encontrado no PNCP"
                ),
                descricao=(
                    f"O diário oficial de {cidade} de {_dia(e.diario_data)} traz o extrato do "
                    f"contrato {numero}, de {formatar_reais(e.valor or 0.0)}"
                    + (f", assinado em {_dia(e.data_assinatura)}" if e.data_assinatura else "")
                    + ". Não há no PNCP contrato com esse fornecedor e esse valor em nenhum "
                    "órgão da cidade"
                    + (
                        f" (o fornecedor tem {outros} outro(s) contrato(s) na cidade, longe "
                        "dessa data ou com outro valor)"
                        if outros
                        else ""
                    )
                    + ". Pela Lei 14.133/2021 (art. 94), divulgar o contrato no PNCP é "
                    "condição para ele valer. Confira o extrato e procure o contrato no PNCP "
                    "antes de concluir: ele pode ter sido publicado com outro CNPJ, valor ou "
                    "data, ou o diário pode ter lido o CNPJ errado."
                ),
                fornecedores=[],
                evidencias={
                    "diario": e.diario_url,
                    "data_diario": e.diario_data.isoformat(),
                    "numero": e.numero,
                    "contratante": e.contratante,
                    "cnpj_contratado": doc,
                    "valor": e.valor,
                    "data_assinatura": e.data_assinatura.isoformat() if e.data_assinatura else None,
                    "contratos_do_fornecedor_no_pncp_na_cidade": outros,
                    "extrato": e.trecho,
                },
            )
        )
    return alertas
