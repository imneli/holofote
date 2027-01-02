"""Regra `socio_doou_a_eleito`: sócio de fornecedor que doou para a campanha de quem governa.

Doar para campanha é legal, e pessoa física pode doar até 10% do que ganhou no ano anterior.
O indício está no encontro: a pessoa é sócia de uma empresa que recebe contratos do mesmo
município cujos eleitos ela ajudou a financiar. É o caminho clássico do "investimento" na
campanha que volta como contrato, e o que jornalistas e o Ministério Público costumam checar
primeiro nesses casos.

O cruzamento é por nome e pelos seis dígitos do meio do CPF, que a Receita mostra no quadro de
sócios (***123456**) e o TSE publica completo. Homônimo com os mesmos seis dígitos é muito
raro, mas possível: o alerta diz o que conferir.

Gravidade:
- média: doação ao prefeito ou vice, quando quem contratou é a administração (a prefeitura,
  suas secretarias, fundos e autarquias), ou a um vereador, quando quem contratou é a câmara;
- baixa: nos outros casos (ex.: doação a vereador e contrato com a prefeitura). O vereador não
  assina o contrato, mas vota o orçamento e fiscaliza quem assina.

Só vale para órgãos municipais: estado e União dependem de outras eleições.
"""

from __future__ import annotations

from collections import defaultdict

from holofote.fontes.tse import Doacao, chave_pessoa
from holofote.modelos import Alerta, Contrato, Empresa, Severidade
from holofote.util import normalizar

REGRA = "socio_doou_a_eleito"


def _e_camara(contrato: Contrato) -> bool:
    return "camara" in normalizar(contrato.orgao_nome)


def _reais(valor: float) -> str:
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def socio_doou_a_eleito(
    contratos: list[Contrato], empresas: dict[str, Empresa], doacoes: list[Doacao]
) -> list[Alerta]:
    """Um alerta por fornecedor com sócio que doou a eleitos do município que contrata."""
    if not doacoes:
        return []
    por_doador: dict[tuple[str, str], list[Doacao]] = defaultdict(list)
    for d in doacoes:
        por_doador[(normalizar(d.doador), d.doador_meio_cpf)].append(d)

    contratos_de: dict[str, list[Contrato]] = defaultdict(list)
    for c in contratos:
        if c.orgao_esfera == "M" and c.fornecedor_documento in empresas:
            contratos_de[c.fornecedor_documento].append(c)

    alertas = []
    for doc, cs in contratos_de.items():
        empresa = empresas[doc]
        achados: list[tuple[str, list[Doacao]]] = []
        for s in empresa.socios:
            chave = chave_pessoa(s.nome, s.documento_mascarado)
            if chave and chave in por_doador:
                achados.append((s.nome, por_doador[chave]))
        if not achados:
            continue
        camara = any(_e_camara(c) for c in cs)
        todas = [d for _, ds in achados for d in ds]
        # Doação a quem manda em quem contratou: prefeito/vice na prefeitura, vereador na câmara.
        ligadas = [d for d in todas if (d.cargo == "Vereador") == camara]
        severidade = Severidade.MEDIA if ligadas else Severidade.BAIXA
        total_doado = sum(d.valor for d in todas)
        valor_contratos = sum(c.valor_global for c in cs)
        d0 = max(ligadas or todas, key=lambda d: d.valor)
        quem = ", ".join(sorted({nome for nome, _ in achados}))
        eleitos = sorted({f"{d.candidato} ({d.cargo.lower()}, {d.partido})" for d in todas})
        descricao = (
            f"{empresa.razao_social}: {quem} {'é sócio' if len(achados) == 1 else 'são sócios'} "
            f"da empresa e doou {_reais(total_doado)} à campanha de "
            f"{', '.join(eleitos)}, {'eleito' if len(eleitos) == 1 else 'eleitos'} em "
            f"{d0.eleicao} em {d0.municipio}. A empresa tem "
            f"{len(cs)} contrato(s) com {cs[0].orgao_nome}, somando {_reais(valor_contratos)}. "
            "Doar é legal; o que merece conferência é o financiador de campanha virar "
            "fornecedor de quem ele ajudou a eleger."
        )
        alertas.append(
            Alerta(
                regra=REGRA,
                severidade=severidade,
                titulo="Sócio doou para a campanha de quem governa a cidade",
                descricao=descricao,
                fornecedores=[doc],
                contratos=[c.id for c in cs],
                evidencias={
                    "socios_doadores": sorted({nome for nome, _ in achados}),
                    "eleicao": d0.eleicao,
                    "municipio": d0.municipio,
                    "uf": d0.uf,
                    "doacoes": [
                        {
                            "socio": d.doador,
                            "candidato": d.candidato,
                            "cargo": d.cargo,
                            "partido": d.partido,
                            "valor": d.valor,
                            "data": d.data.isoformat() if d.data else None,
                        }
                        for d in sorted(todas, key=lambda d: -d.valor)
                    ],
                    "total_doado": round(total_doado, 2),
                    "valor_contratado": round(valor_contratos, 2),
                    "contrato_com_a_camara": camara,
                    "fonte": "TSE, prestação de contas eleitorais (dados abertos)",
                },
            )
        )
    return sorted(alertas, key=lambda a: -a.evidencias["total_doado"])
