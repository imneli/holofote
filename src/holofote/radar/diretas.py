"""Regra `contratacao_direta_sem_pncp`: dispensa ou inexigibilidade empenhada e não divulgada.

Desde 2024 toda contratação direta segue a Lei 14.133/2021, e a lei manda divulgar no PNCP o
ato que autoriza a contratação direta e o contrato (arts. 72, parágrafo único, e 94). A regra
cruza o que a prefeitura **empenhou** por dispensa ou inexigibilidade no ano, segundo o
Tribunal de Contas do Estado, com o que aparece no PNCP: credor que recebeu muito e não tem
nenhum registro no PNCP em nenhum órgão da cidade.

Por enquanto só para prefeituras e câmaras de São Paulo (TCE-SP), menos a capital.

Cuidados, medidos no primeiro cruzamento (docs/investigacao-pagamentos.md):

- empenho que cita a Lei 8.666 é de contrato antigo, que não precisava estar no PNCP: sai;
- serviços bancários, despesas de exercícios anteriores, sentenças, tributos e contas de
  concessionárias (energia, água, telefone) não são contratação nova: saem;
- quando o histórico só traz número de processo de 2023 ou antes, o contrato pode ser antigo
  e ainda valer: o alerta cai para baixa.

A falha, se confirmada, é de quem contratou: o alerta não pesa no ranking do fornecedor.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from holofote.fontes.tcesp import EmpenhoDireto
from holofote.modelos import Alerta, Severidade
from holofote.util import formatar_reais, normalizar

REGRA = "contratacao_direta_sem_pncp"
PISO = 200_000.0
"""Soma empenhada por credor no ano a partir da qual vale procurar no PNCP."""
MAXIMO_BUSCAS = 25
"""Credores procurados na busca do PNCP (1 chamada cada), dos que receberam mais."""
ALTA_A_PARTIR_DE = 5_000_000.0
_FORA = (
    "bancari",
    "exercicios anteriores",
    "sentenca",
    "indeniza",
    "obrigac",
    "tribut",
    "energia eletrica",
    "agua e esgoto",
    "telecomunica",
    "contribuic",
    "auxilio",
)
_LEI_ANTIGA = re.compile(r"8\.?666")
_PROCESSO = re.compile(r"\b(20[0-2]\d)[./-]0*\d{3,}")


@dataclass
class Credor:
    """Um credor de contratação direta do órgão no ano, com o que foi achado no PNCP."""

    documento: str
    nome: str
    total: float
    modalidades: set[str]
    elementos: set[str]
    empenhos: list[EmpenhoDireto] = field(default_factory=list)
    no_pncp: int | None = None
    """Contratos e empenhos do credor no PNCP em órgãos da cidade; None = não procurado."""

    @property
    def anos_de_processo(self) -> set[int]:
        return {int(a) for e in self.empenhos for a in _PROCESSO.findall(e.historico)}

    @property
    def processo_antigo(self) -> bool:
        anos = self.anos_de_processo
        return bool(anos) and max(anos) <= 2023


def orgao_no_tce(orgao_nome: str) -> str | None:
    """Prefixo do nome do órgão no Audesp ('prefeitura' ou 'camara'), ou None se não der para
    casar com segurança (autarquias e fundações têm nomes livres)."""
    n = normalizar(orgao_nome)
    if n.startswith(("municipio de", "prefeitura")):
        return "prefeitura"
    if n.startswith("camara"):
        return "camara"
    return None


def credores(empenhos: list[EmpenhoDireto], tipo_orgao: str) -> tuple[list[Credor], int]:
    """Credores de contratação direta do órgão acima do piso, do que mais recebeu ao que menos
    recebeu, sem os tipos de despesa que não são contratação nova. Devolve também quantos
    credores saíram por citar a Lei 8.666."""
    por_doc: dict[str, list[EmpenhoDireto]] = defaultdict(list)
    for e in empenhos:
        if not normalizar(e.orgao).startswith(tipo_orgao):
            continue
        if any(p in normalizar(e.elemento) for p in _FORA):
            continue
        por_doc[e.credor_documento].append(e)
    saida, lei_antiga = [], 0
    for doc, es in por_doc.items():
        total = sum(e.valor for e in es)
        if total < PISO:
            continue
        if any(_LEI_ANTIGA.search(e.historico) for e in es):
            lei_antiga += 1
            continue
        saida.append(
            Credor(
                documento=doc,
                nome=next((e.credor_nome for e in es if e.credor_nome), doc),
                total=total,
                modalidades={e.modalidade for e in es},
                elementos={e.elemento for e in es if e.elemento},
                empenhos=sorted(es, key=lambda e: -e.valor),
            )
        )
    return sorted(saida, key=lambda c: -c.total), lei_antiga


def contratacao_direta_sem_pncp(
    lista: list[Credor], *, cidade: str, ano: int, orgao: str
) -> list[Alerta]:
    """Um alerta por credor procurado no PNCP e não encontrado em nenhum órgão da cidade."""
    alertas = []
    for c in lista:
        if c.no_pncp != 0:
            continue
        if c.processo_antigo:
            severidade = Severidade.BAIXA
        elif c.total >= ALTA_A_PARTIR_DE:
            severidade = Severidade.ALTA
        else:
            severidade = Severidade.MEDIA
        como = " e ".join(sorted(c.modalidades))
        antigo = (
            " O histórico só cita processo de "
            f"{max(c.anos_de_processo)} ou antes: o contrato pode ser anterior à Lei 14.133 e "
            "ainda valer, e aí não precisava estar no PNCP."
            if c.processo_antigo
            else ""
        )
        alertas.append(
            Alerta(
                regra=REGRA,
                severidade=severidade,
                titulo=f"Contratação direta de {formatar_reais(c.total)} sem registro no PNCP",
                descricao=(
                    f"{orgao} empenhou {formatar_reais(c.total)} em {ano} para {c.nome} por "
                    f"{como}, segundo o Tribunal de Contas do Estado, e não há no PNCP nenhum "
                    f"contrato ou empenho dessa empresa com órgãos de {cidade}. Desde 2024 a "
                    "contratação direta segue a Lei 14.133/2021, que manda divulgar no PNCP o "
                    "ato que a autoriza e o contrato (arts. 72 e 94)." + antigo + " Confira o "
                    "processo antes de concluir: ele pode ter sido publicado com outro CNPJ."
                ),
                fornecedores=[],
                evidencias={
                    "cnpj_contratado": c.documento,
                    "credor": c.nome,
                    "ano": ano,
                    "total_empenhado": round(c.total, 2),
                    "modalidades": sorted(c.modalidades),
                    "elementos": sorted(c.elementos)[:5],
                    "empenhos": [
                        {
                            "numero": e.empenho,
                            "data": e.data.isoformat() if e.data else None,
                            "valor": round(e.valor, 2),
                            "historico": e.historico,
                        }
                        for e in c.empenhos[:8]
                    ],
                    "processo_antigo": c.processo_antigo,
                    "fonte": "TCE-SP, despesas municipais (Audesp, dados abertos)",
                },
            )
        )
    return alertas
