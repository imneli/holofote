"""Regras do radar de indícios.

Cada regra é uma função pura: recebe contratos + dados cadastrais das empresas e
devolve alertas. Para criar uma regra nova:

1. escreva uma função com a assinatura `(contratos, empresas) -> list[Alerta]`;
2. decore com `@regra("nome_da_regra", cadastro=...)`: `cadastro=True` se a regra lê dados
   da Receita (abertura, capital, MEI, situação, sócios, endereço, contatos, CNAE). Só
   quando alguma regra pedida tem `cadastro=True` a análise consulta a BrasilAPI;
3. documente o raciocínio em docs/regras-do-radar.md e escreva testes
   (um caso que dispara E um caso parecido que NÃO deve disparar).

Princípio: preferir poucos alertas bem explicados a muitos alertas ruidosos.
Todo alerta precisa dizer POR QUE foi gerado (campo `evidencias`) e QUEM está
envolvido (campo `fornecedores`), que alimenta o ranking de risco.
"""

from __future__ import annotations

import math
import re
import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from holofote.modelos import Alerta, Contrato, Empresa, Severidade, Socio
from holofote.radar.credenciamento import (
    Valores,
    anos_de_vigencia,
    e_credenciamento,
    valor_por_ano,
    valores_para_regras,
)
from holofote.radar.feriados import dias_uteis_entre
from holofote.radar.limites import LIMITE_FATURAMENTO_MEI, limite_dispensa
from holofote.util import formatar_reais, normalizar

Regra = Callable[[list[Contrato], dict[str, Empresa]], list[Alerta]]
REGRAS: dict[str, Regra] = {}
REGRAS_CADASTRAIS: set[str] = {"cnae_incompativel"}  # a regra de IA (radar/ia.py) lê o CNAE
"""Regras que precisam do cadastro da Receita (BrasilAPI). As outras só usam os contratos (e,
se houver cadastro, a razão social para nomear a empresa no texto do alerta); as de fonte
própria (CGU, PNCP, Anvisa, ANP, Querido Diário) também não usam."""

NOMES: dict[str, str] = {
    "empresa_recente": "Empresa recém-aberta",
    "capital_incompativel": "Capital social baixo",
    "mei_acima_do_limite": "MEI acima do limite",
    "situacao_irregular": "CNPJ irregular",
    "socio_recente": "Sócio recém-chegado",
    "socios_em_comum": "Sócios em comum",
    "contato_em_comum": "Contato em comum",
    "fracionamento": "Possível fracionamento",
    "concentracao_fornecedor": "Concentração em um fornecedor",
    "valor_atipico": "Valor atípico",
    "rede_entre_orgaos": "Rede em vários órgãos",
    "empresa_punida": "Empresa punida (CEIS/CNEP)",  # em radar/sancoes.py, usa dados da CGU
    "combustivel_acima_da_anp": "Combustível acima da ANP",  # em radar/combustivel.py
    "aditivo_acima_do_limite": "Aditivos acima do limite",  # em radar/aditivos.py, termos do PNCP
    "remedio_acima_do_teto_cmed": "Remédio acima do teto CMED",  # radar/remedios.py, Anvisa
    "contrato_fora_do_pncp": "Contrato fora do PNCP",  # radar/diario_oficial.py, Querido Diário
    "socio_doou_a_eleito": "Sócio doou para eleito",  # radar/doacoes.py, TSE
    "contratacao_direta_sem_pncp": "Contratação direta sem PNCP",  # radar/diretas.py, TCE-SP
    "publicacao_atrasada": "Publicação atrasada no PNCP",
    "cnae_incompativel": "Fora do ramo (IA)",  # regra opcional, em radar/ia.py
}
"""Nome legível de cada regra, para relatórios e para quem não programa."""


def nome_regra(regra: str) -> str:
    return NOMES.get(regra, regra.replace("_", " ").capitalize())


def regra(nome: str, *, cadastro: bool) -> Callable[[Regra], Regra]:
    """Registra a regra. `cadastro=True`: ela lê o cadastro da Receita (ver REGRAS_CADASTRAIS)."""

    def registrar(fn: Regra) -> Regra:
        REGRAS[nome] = fn
        if cadastro:
            REGRAS_CADASTRAIS.add(nome)
        return fn

    return registrar


def precisa_cadastro(regras: list[str] | None) -> bool:
    """A análise com estas regras (None = todas) precisa consultar a Receita?"""
    return not regras or bool(REGRAS_CADASTRAIS.intersection(regras))


def _por_fornecedor(contratos: list[Contrato]) -> dict[str, list[Contrato]]:
    grupos: dict[str, list[Contrato]] = defaultdict(list)
    for c in contratos:
        if c.fornecedor_documento:
            grupos[c.fornecedor_documento].append(c)
    return grupos


def empresas_distintas(docs: frozenset[str] | set[str]) -> bool:
    """Matriz e filiais têm o mesmo CNPJ raiz (8 primeiros dígitos): são a mesma empresa."""
    return len({d[:8] if len(d) == 14 else d for d in docs}) > 1


def _nome(doc: str, empresas: dict[str, Empresa], contratos: list[Contrato]) -> str:
    if emp := empresas.get(doc):
        return emp.razao_social
    return next((c.fornecedor_nome for c in contratos if c.fornecedor_documento == doc), doc)


# Papéis no quadro de sócios e administradores (QSA) da Receita. Pela tabela de qualificações
# da Receita: 22 sócio, 49 sócio-administrador, 65 titular (pessoa física)... são donos; 5 é o
# administrador que não é sócio; 10 diretor, 16 presidente, 8 conselheiro, 17 procurador...
# dirigem ou representam, mas não são donos (associações e cooperativas nem têm sócios).
SOCIO, ADMINISTRADOR, DIRIGENTE = "sócio", "administrador", "dirigente"
_FORCA_DO_PAPEL = {SOCIO: 3, ADMINISTRADOR: 2, DIRIGENTE: 1}
_CODIGOS_SOCIO = {22, 23, 24, 25, 26, 28, 29, 30, 31, 37, 38, 47, 48, 49, 50, 52, 53, 65, 74, 78}
_CODIGOS_ADMINISTRADOR = {5, 70}


def papel_no_quadro(socio: Socio, empresa: Empresa | None = None) -> str | None:
    """'sócio', 'administrador' ou 'dirigente'; None quando a Receita não diz.

    A descrição manda ('Sócio-Administrador' é sócio); sem ela, vale o código da tabela da
    Receita. 'Titular' e 'Empresário' são donos; qualquer outra qualificação conhecida
    (diretor, presidente, conselheiro, procurador, inventariante...) é dirigente.

    Na sociedade anônima, o quadro da Receita não lista acionistas, só a administração
    (diretoria e conselho, Lei 6.404/1976): ali, diretor, presidente e conselheiro contam
    como administrador. Procurador continua dirigente.
    """
    q = normalizar(socio.qualificacao or "")
    if q:
        if "socio" in q or "titular" in q or "empresario" in q:
            return SOCIO
        papel = ADMINISTRADOR if "administrador" in q else DIRIGENTE
    elif socio.codigo_qualificacao in _CODIGOS_SOCIO:
        return SOCIO
    elif socio.codigo_qualificacao in _CODIGOS_ADMINISTRADOR:
        return ADMINISTRADOR
    elif not socio.codigo_qualificacao:
        return None
    else:
        papel = DIRIGENTE
    anonima = "anonima" in normalizar((empresa.natureza_juridica if empresa else None) or "")
    if papel == DIRIGENTE and anonima and "procurador" not in q and socio.codigo_qualificacao != 17:
        return ADMINISTRADOR
    return papel


def _e_socio_de_fato(socio: Socio) -> bool:
    """'Sócio', 'Sócio-Administrador', 'Titular'... sim; 'Diretor', 'Conselheiro'... não."""
    return papel_no_quadro(socio) == SOCIO


def ultima_assinatura(contratos: Iterable[Contrato]) -> dict[str, date]:
    """Data do último contrato assinado por fornecedor (sem data, o fornecedor não entra)."""
    ultima: dict[str, date] = {}
    for c in contratos:
        if c.data_assinatura:
            d = c.fornecedor_documento
            ultima[d] = max(ultima.get(d, c.data_assinatura), c.data_assinatura)
    return ultima


@dataclass(frozen=True)
class PessoaEmComum:
    """A mesma pessoa (nome + trecho visível do CPF) no quadro de mais de uma empresa.

    `no_quadro` traz a qualificação e a entrada em cada empresa. `empresas` são as empresas
    em que ela já estava quando foi assinado o último contrato do grupo (`limite`): o quadro
    da Receita é o de hoje, e quem entrou depois não ligava as empresas na época dos
    contratos. Sem data de entrada ou sem data de contrato, a entrada conta (não dá para
    saber, e a regra prefere não derrubar um caso verdadeiro).
    """

    chave: str
    nome: str
    no_quadro: dict[str, Socio]
    papeis: dict[str, str | None]
    empresas: frozenset[str]
    limite: date | None

    @property
    def vigente(self) -> bool:
        """Já ligava pelo menos duas empresas distintas na data do último contrato."""
        return len(self.empresas) > 1 and empresas_distintas(self.empresas)

    @property
    def ligadas(self) -> frozenset[str]:
        """As empresas que ela liga: as da época dos contratos ou, se o vínculo é posterior,
        todas as do quadro de hoje."""
        return self.empresas if self.vigente else frozenset(self.no_quadro)

    @property
    def papel(self) -> str:
        """O papel mais fraco que ela tem nas empresas ligadas: sócio só se for sócio em
        todas. Qualificação desconhecida conta como sócio (cadastros antigos)."""
        papeis = [self.papeis[d] or SOCIO for d in self.ligadas]
        return min(papeis, key=_FORCA_DO_PAPEL.__getitem__)

    @property
    def em_comum_desde(self) -> date | None:
        """Quando ela passou a estar em todas as empresas ligadas (a entrada mais recente)."""
        datas = [s.data_entrada for d in self.ligadas if (s := self.no_quadro[d]).data_entrada]
        return max(datas) if datas else None

    def descrever(self, empresas: dict[str, Empresa]) -> str:
        """'JOÃO (sócio-administrador nas duas, em comum desde 03/02/2023)'."""
        quals = {(self.no_quadro[d].qualificacao or "sócio").lower() for d in self.ligadas}
        if len(quals) == 1:
            todas = "nas duas" if len(self.ligadas) == 2 else "em todas"
            papeis = f"{quals.pop()} {todas}"
        else:
            papeis = "; ".join(
                f"{(self.no_quadro[d].qualificacao or 'sócio').lower()} em "
                f"{empresas[d].razao_social}"
                for d in sorted(self.ligadas)
            )
        if desde := self.em_comum_desde:
            papeis += f", em comum desde {desde:%d/%m/%Y}"
        return f"{self.nome} ({papeis})"


def pessoas_em_comum(
    fornecedores: Iterable[str],
    empresas: dict[str, Empresa],
    ultimo_contrato: dict[str, date] | None = None,
) -> list[PessoaEmComum]:
    """Pessoas no quadro de duas ou mais empresas distintas (CNPJ raiz diferente).

    Base comum de `socios_em_comum`, `rede_entre_orgaos` e do grafo. Com `ultimo_contrato`
    ({fornecedor: data}), separa quem já estava nas empresas na época dos contratos.
    """
    quadro: dict[str, dict[str, Socio]] = defaultdict(dict)
    for doc in sorted(set(fornecedores)):
        for s in emp.socios if (emp := empresas.get(doc)) else []:
            quadro[s.chave].setdefault(doc, s)
    pessoas = []
    for chave, no_quadro in quadro.items():
        if len(no_quadro) < 2 or not empresas_distintas(set(no_quadro)):
            continue
        datas = [d for doc in no_quadro if (d := (ultimo_contrato or {}).get(doc))]
        limite = max(datas) if datas else None
        a_tempo = frozenset(
            doc
            for doc, s in no_quadro.items()
            if limite is None or s.data_entrada is None or s.data_entrada <= limite
        )
        nome = next(iter(no_quadro.values())).nome
        papeis = {doc: papel_no_quadro(s, empresas.get(doc)) for doc, s in no_quadro.items()}
        pessoas.append(PessoaEmComum(chave, nome, no_quadro, papeis, a_tempo, limite))
    return pessoas


# =========================================================================== cadastrais


def _separar_fora(
    fora: list[Contrato], valores: Valores
) -> tuple[list[Contrato], list[Contrato], list[Contrato]]:
    """(credenciamentos inteiros, totais da compra repetidos, empenhos do contrato) entre os
    contratos fora."""
    cred = {c.id for c in valores.credenciamentos}
    do_contrato = {c.id for c in valores.do_contrato}
    return (
        [c for c in fora if c.id in cred],
        [c for c in fora if c.id not in cred and c.id not in do_contrato],
        [c for c in fora if c.id in do_contrato],
    )


def _notas_valor(contados: list[Contrato], fora: list[Contrato], valores: Valores) -> str:
    """Frases para o fim da descrição do alerta, sobre contratos cujo valor publicado não é o
    da empresa (radar/credenciamento.py): corrigidos, fora da conta ou só a conferir."""
    notas = []
    credenciamentos, repetidos, do_contrato = _separar_fora(fora, valores)
    if credenciamentos:
        notas.append(
            f"{len(credenciamentos)} contrato(s) de credenciamento ficaram fora da conta: o "
            "valor publicado é o do credenciamento inteiro, dividido entre os credenciados."
        )
    if repetidos:
        notas.append(
            f"{len(repetidos)} contrato(s) ou empenho(s) repetem o total da compra de outro "
            "da mesma compra e ficaram fora da conta: o total entra uma vez."
        )
    if do_contrato:
        notas.append(
            f"{len(do_contrato)} empenho(s) publicado(s) junto com o seu contrato, com o mesmo "
            "valor, ficaram fora da conta: o valor entra uma vez."
        )
    if corrigidos := [c for c in contados if c.id in valores.publicados]:
        notas.append(
            f"{len(corrigidos)} empenho(s) da mesma compra repetem o total da compra no PNCP "
            "e entram com o valor inicial de cada um."
        )
    if somados := sum(1 for c in contados if e_credenciamento(c)):
        notas.append(
            f"{somados} contrato(s) somado(s) vêm de credenciamento: confira na cláusula de "
            "valor se o valor é desta empresa ou de todos os credenciados."
        )
    return "".join(f" {nota}" for nota in notas)


def _filial(cnpj: str) -> bool:
    """CNPJ de filial: a ordem do estabelecimento (dígitos 9 a 12) não é 0001."""
    return len(cnpj) == 14 and cnpj.isdigit() and cnpj[8:12] != "0001"


def _consorcio(emp: Empresa) -> bool:
    """Consórcio de empresas (Lei 14.133, art. 15): o CNPJ é aberto para executar um contrato
    já ganho, então nasce pouco antes da assinatura e costuma ter capital simbólico. Quem
    responde pelo contrato são as empresas consorciadas, não o CNPJ do consórcio."""
    return "consorcio" in normalizar(emp.natureza_juridica or "") or normalizar(
        emp.razao_social
    ).startswith("consorcio ")


@regra("empresa_recente", cadastro=True)
def empresa_recente(
    contratos: list[Contrato], empresas: dict[str, Empresa], dias: int = 180
) -> list[Alerta]:
    """Fornecedor aberto pouco tempo antes de assinar o contrato.

    Para MEI a severidade é baixa: é comum (e legítimo) abrir um MEI para prestar um
    serviço pontual, como artistas contratados para eventos.

    Filiais ficam de fora: a data de abertura de uma filial é a do estabelecimento, não a da
    empresa (na medição de precisão, uma empresa aberta havia anos apareceu como recém-aberta
    porque contratou pela filial nova). Consórcios também: o CNPJ é aberto depois de ganhar a
    licitação, para assinar o contrato (ver `_consorcio`).
    """
    alertas = []
    for doc, cs in _por_fornecedor(contratos).items():
        emp = empresas.get(doc)
        if not emp or not emp.data_inicio_atividade or _filial(doc) or _consorcio(emp):
            continue
        recentes = [
            c
            for c in cs
            if c.data_assinatura
            and 0 <= (c.data_assinatura - emp.data_inicio_atividade).days < dias
        ]
        if not recentes:
            continue
        idade = min((c.data_assinatura - emp.data_inicio_atividade).days for c in recentes)
        valor = sum(c.valor_global for c in recentes)
        if emp.mei:
            sev = Severidade.BAIXA
        else:
            sev = Severidade.ALTA if idade < 60 else Severidade.MEDIA
        alertas.append(
            Alerta(
                regra="empresa_recente",
                severidade=sev,
                titulo=f"{'MEI' if emp.mei else 'Empresa'} com {idade} dias de existência "
                "ao ser contratada",
                descricao=(
                    f"{emp.razao_social} foi aberta em {emp.data_inicio_atividade:%d/%m/%Y} e "
                    f"assinou {len(recentes)} contrato(s) somando {formatar_reais(valor)} "
                    f"em menos de {dias} dias."
                ),
                contratos=[c.id for c in recentes],
                fornecedores=[doc],
                evidencias={
                    "cnpj": doc,
                    "mei": emp.mei,
                    "data_abertura": emp.data_inicio_atividade.isoformat(),
                    "dias_ate_contrato": idade,
                    "valor_total": valor,
                },
            )
        )
    return alertas


@regra("capital_incompativel", cadastro=True)
def capital_incompativel(
    contratos: list[Contrato],
    empresas: dict[str, Empresa],
    fator: float = 20.0,
    valor_minimo: float = 50_000.0,
) -> list[Alerta]:
    """Valor contratado muito maior que o capital social declarado da empresa.

    Só considera valores a partir de `valor_minimo`: um contrato de R$ 5 mil com uma
    empresa de capital R$ 1 gera uma razão enorme, mas não diz nada.

    Não se aplica a MEI, cujo capital social não tem significado prático (o limite
    relevante para MEI é o de faturamento — ver regra `mei_acima_do_limite`). Nem a consórcio,
    cujo capital é simbólico: a capacidade que conta é a das empresas consorciadas.

    Contratos com o valor do credenciamento inteiro (radar/credenciamento.py) ficam fora da
    soma: a parte da empresa não é publicada. Empenhos que repetem o total da compra entram
    com o valor inicial de cada um, ou uma vez só se ele não aparecer.
    """
    valores = valores_para_regras(contratos)
    alertas = []
    for doc, cs in _por_fornecedor(valores.contados).items():
        emp = empresas.get(doc)
        if (
            not emp
            or emp.mei
            or _consorcio(emp)
            or not emp.capital_social
            or emp.capital_social <= 0
        ):
            continue
        valor = sum(c.valor_global for c in cs)
        razao = valor / emp.capital_social
        if razao < fator or valor < valor_minimo:
            continue
        alertas.append(
            Alerta(
                regra="capital_incompativel",
                severidade=Severidade.MEDIA if razao < 100 else Severidade.ALTA,
                titulo=f"Contratos {razao:.0f}x maiores que o capital social",
                descricao=(
                    f"{emp.razao_social} declara capital social de "
                    f"{formatar_reais(emp.capital_social)} e recebeu "
                    f"{formatar_reais(valor)} em contratos."
                    + _notas_valor(cs, valores.fora(doc), valores)
                ),
                contratos=[c.id for c in cs],
                fornecedores=[doc],
                evidencias={
                    "cnpj": doc,
                    "capital_social": emp.capital_social,
                    "valor_total": valor,
                    "razao": round(razao, 1),
                    **_evidencia_fora(cs, valores.fora(doc), valores),
                },
            )
        )
    return alertas


@regra("mei_acima_do_limite", cadastro=True)
def mei_acima_do_limite(contratos: list[Contrato], empresas: dict[str, Empresa]) -> list[Alerta]:
    """MEI com contratos, num único ano e num único órgão, acima do faturamento anual
    permitido ao MEI (LC 123/2006, art. 18-A).

    Indica empresa enquadrada errado ou possível "laranja" emprestando o CNPJ.

    O limite é anual: um contrato de mais de 12 meses conta só o valor de um ano
    (proporcional à vigência). Contratos com o valor do credenciamento inteiro
    (radar/credenciamento.py) ficam fora da soma; empenhos que repetem o total da compra
    entram com o valor inicial de cada um, ou uma vez só se ele não aparecer.
    """
    valores = valores_para_regras(contratos)
    por_ano: dict[tuple[str, int], list[Contrato]] = defaultdict(list)
    for c in valores.contados:
        emp = empresas.get(c.fornecedor_documento)
        if emp and emp.mei and c.data_assinatura:
            por_ano[(c.fornecedor_documento, c.data_assinatura.year)].append(c)

    alertas = []
    for (doc, ano), cs in por_ano.items():
        valor = sum(valor_por_ano(c) for c in cs)
        if valor <= LIMITE_FATURAMENTO_MEI:
            continue
        fora_ano = [c for c in valores.fora(doc) if _do_ano(c, ano)]
        longos = [c for c in cs if valor_por_ano(c) != c.valor_global]
        evidencias: dict = {"cnpj": doc, "ano": ano, "valor_total": valor}
        nota_longos = ""
        if longos:
            nota_longos = (
                f" {len(longos)} contrato(s) valem por mais de um ano e entram só com o valor "
                f"de um ano ({formatar_reais(sum(c.valor_global for c in longos))} no total)."
            )
            evidencias["valor_publicado"] = sum(c.valor_global for c in cs)
            evidencias["vigencia_anos"] = {
                c.id: round(anos_de_vigencia(c) or 0.0, 1) for c in longos
            }
        alertas.append(
            Alerta(
                regra="mei_acima_do_limite",
                severidade=Severidade.ALTA
                if valor > 2 * LIMITE_FATURAMENTO_MEI
                else Severidade.MEDIA,
                titulo=f"MEI com {formatar_reais(valor)} em contratos em {ano}",
                descricao=(
                    f"{empresas[doc].razao_social} é MEI, cujo faturamento anual máximo é "
                    f"{formatar_reais(LIMITE_FATURAMENTO_MEI)}, mas assinou {len(cs)} contrato(s) "
                    f"somando {formatar_reais(valor)} só com este órgão em {ano}."
                    + nota_longos
                    + _notas_valor(cs, fora_ano, valores)
                ),
                contratos=[c.id for c in cs],
                fornecedores=[doc],
                evidencias=evidencias | _evidencia_fora(cs, fora_ano, valores),
            )
        )
    return alertas


def _do_ano(c: Contrato, ano: int) -> bool:
    return bool(c.data_assinatura and c.data_assinatura.year == ano)


def _evidencia_fora(contados: list[Contrato], fora: list[Contrato], valores: Valores) -> dict:
    """Evidência dos contratos que ficaram fora da conta ou entraram com o valor inicial."""
    evidencias: dict = {}
    credenciamentos, repetidos, do_contrato = _separar_fora(fora, valores)
    if do_contrato:
        evidencias["empenho_do_contrato_fora"] = [c.id for c in do_contrato]
    if credenciamentos:
        evidencias["credenciamentos_fora"] = [c.id for c in credenciamentos]
        evidencias["valor_credenciamentos_fora"] = sum(c.valor_global for c in credenciamentos)
    if repetidos:
        evidencias["total_repetido_fora"] = [c.id for c in repetidos]
    if corrigidos := {c.id: c.valor_global for c in contados if c.id in valores.publicados}:
        evidencias["valor_inicial_usado"] = corrigidos
    return evidencias


@regra("situacao_irregular", cadastro=True)
def situacao_irregular(contratos: list[Contrato], empresas: dict[str, Empresa]) -> list[Alerta]:
    """Contrato assinado quando o CNPJ do fornecedor JÁ estava baixado, inapto, suspenso
    ou nulo na Receita.

    Empresas que fecharam depois do contrato não geram alerta: isso é normal.
    """
    alertas = []
    for doc, cs in _por_fornecedor(contratos).items():
        emp = empresas.get(doc)
        situacao = (emp.situacao_cadastral or "").upper() if emp else ""
        if not situacao or situacao == "ATIVA" or not emp.data_situacao_cadastral:
            continue
        depois = [
            c for c in cs if c.data_assinatura and c.data_assinatura >= emp.data_situacao_cadastral
        ]
        if not depois:
            continue
        alertas.append(
            Alerta(
                regra="situacao_irregular",
                severidade=Severidade.ALTA,
                titulo=f"Contratada com CNPJ já {situacao}",
                descricao=(
                    f"{emp.razao_social} está {situacao} na Receita desde "
                    f"{emp.data_situacao_cadastral:%d/%m/%Y} e assinou {len(depois)} contrato(s) "
                    "depois dessa data."
                ),
                contratos=[c.id for c in depois],
                fornecedores=[doc],
                evidencias={
                    "cnpj": doc,
                    "situacao_cadastral": situacao,
                    "desde": emp.data_situacao_cadastral.isoformat(),
                },
            )
        )
    return alertas


_SUFIXOS_SOCIETARIOS = {"ltda", "limitada", "me", "epp", "slu", "eireli", "ei", "mei", "unipessoal"}
_SINAIS_DE_OUTROS_SOCIOS = {"cia", "companhia", "filhos", "irmaos", "socios"}
"""'FULANO E CIA LTDA', 'FULANO & FILHOS LTDA': a firma já anuncia outros sócios."""
_OUTRA_PESSOA = {"filho", "filha", "neto", "neta", "junior", "jr", "sobrinho", "segundo"}
"""'JOAO DA SILVA FILHO LTDA' com o sócio 'JOAO DA SILVA': o nome é de outra pessoa."""


def _nome_da_firma(razao_social: str) -> list[str]:
    """Razão social sem pontuação, sem o CNPJ que abre o nome de MEI e sem sufixos de tipo."""
    texto = re.sub(r"^\d{2}\.?\d{3}\.?\d{3}\s+", "", (razao_social or "").strip())
    palavras = re.sub(r"[^a-z0-9 ]", " ", normalizar(texto)).split()
    while palavras and palavras[-1] in _SUFIXOS_SOCIETARIOS:
        palavras.pop()
    return palavras


def socio_da_nome_a_empresa(razao_social: str, nome_socio: str) -> bool:
    """O sócio dá nome à empresa? ('FULANO DE TAL LTDA', 'FULANO DE TAL COMERCIAL ME'...)

    É o nome que a lei dá ao empresário individual (Código Civil, art. 1.156: o nome civil,
    com uma designação da atividade se quiser). Ignora acentos, pontuação e os sufixos de tipo
    societário. Nome do sócio com uma palavra só não basta, e firma que anuncia outros sócios
    ('E CIA', '& FILHOS') ou nome de outra pessoa da família ('... FILHO') não contam.
    """
    firma = _nome_da_firma(razao_social)
    socio = re.sub(r"[^a-z0-9 ]", " ", normalizar(nome_socio)).split()
    if len(socio) < 2 or firma[: len(socio)] != socio:
        return False
    resto = firma[len(socio) :]
    if resto and resto[0] in _OUTRA_PESSOA:
        return False
    return not _SINAIS_DE_OUTROS_SOCIOS.intersection(resto)


@regra("socio_recente", cadastro=True)
def socio_recente(
    contratos: list[Contrato], empresas: dict[str, Empresa], dias: int = 90
) -> list[Alerta]:
    """Sócio que entrou numa empresa já estabelecida pouco antes de ela ser contratada.

    Pode indicar compra de empresa "pronta" para disputar contratos. Severidade baixa:
    sozinho, é um sinal fraco; ganha peso no ranking quando se soma a outros.

    Só conta quem é sócio de fato: diretores e conselheiros de grandes empresas
    (ex.: bancos públicos) mudam o tempo todo e não significam troca de dono.

    Mudança de tipo societário: o empresário individual (e o MEI, que é um empresário
    individual) não tem quadro de sócios na Receita. Quando ele vira sociedade limitada, o
    dono entra no quadro na data da mudança, sem que ninguém novo tenha chegado. O cadastro
    mostra só o quadro atual e a natureza atual, não a anterior nem a data da mudança, então o
    alerta continua, mas diz isso quando o único sócio dá nome à empresa (provável mudança de
    tipo) ou quando a empresa já foi MEI e o sócio entrou depois (possível mudança de tipo).
    Na medição de precisão, um caso com o nome do sócio era, de fato, uma venda seguida de
    troca do nome da empresa: por isso não descartamos.
    """
    alertas = []
    for doc, cs in _por_fornecedor(contratos).items():
        emp = empresas.get(doc)
        if not emp or not emp.data_inicio_atividade:
            continue
        de_fato = [s for s in emp.socios if _e_socio_de_fato(s)]
        for s in de_fato:
            if not s.data_entrada or (s.data_entrada - emp.data_inicio_atividade).days < 365:
                continue  # sócio fundador ou empresa nova: não é "mudança"
            proximos = [
                c
                for c in cs
                if c.data_assinatura
                and timedelta(0) <= c.data_assinatura - s.data_entrada < timedelta(days=dias)
            ]
            if not proximos:
                continue
            titulo = "Novo sócio pouco antes do contrato"
            descricao = (
                f"{s.nome} entrou em {emp.razao_social} em {s.data_entrada:%d/%m/%Y}, "
                f"menos de {dias} dias antes de {len(proximos)} contrato(s)."
            )
            evidencias: dict[str, object] = {
                "cnpj": doc,
                "socio": s.nome,
                "entrada": s.data_entrada.isoformat(),
            }
            unico = len(de_fato) == 1
            if unico and socio_da_nome_a_empresa(emp.razao_social, s.nome):
                titulo = "Sócio único entrou pouco antes do contrato (provável mudança de tipo)"
                descricao += (
                    " É o único sócio e dá nome à empresa: provável mudança de tipo societário "
                    "(empresário individual que virou sociedade limitada, quando o dono passa a "
                    "constar no quadro de sócios), e não troca de dono. A Receita não mostra o "
                    "tipo anterior: confira na Junta Comercial."
                )
                evidencias["provavel_mudanca_de_tipo"] = True
            elif unico and emp.data_exclusao_mei and s.data_entrada >= emp.data_exclusao_mei:
                descricao += (
                    f" A empresa foi MEI até {emp.data_exclusao_mei:%d/%m/%Y}, e o MEI não tem "
                    "quadro de sócios: se ele era o dono do MEI, a entrada pode ser só a "
                    "mudança de tipo societário. Confira na Junta Comercial."
                )
                evidencias["mei_ate"] = emp.data_exclusao_mei.isoformat()
            alertas.append(
                Alerta(
                    regra="socio_recente",
                    severidade=Severidade.BAIXA,
                    titulo=titulo,
                    descricao=descricao,
                    contratos=[c.id for c in proximos],
                    fornecedores=[doc],
                    evidencias=evidencias,
                )
            )
    return alertas


# =========================================================================== conluio


_SEVERIDADE_DO_PAPEL = {SOCIO: Severidade.ALTA, ADMINISTRADOR: Severidade.MEDIA}
_TITULO_DO_PAPEL = {
    SOCIO: "sócio(s) em comum",
    ADMINISTRADOR: "administrador(es) em comum",
    DIRIGENTE: "dirigente(s) em comum",
}


@regra("socios_em_comum", cadastro=True)
def socios_em_comum(contratos: list[Contrato], empresas: dict[str, Empresa]) -> list[Alerta]:
    """Fornecedores diferentes do mesmo órgão que compartilham sócios (ou quem os dirige).

    Pode indicar empresas "de fachada" disputando entre si para simular concorrência.

    O quadro da Receita é o de hoje, com a data de entrada de cada pessoa. O vínculo só conta
    se a pessoa já estava nas empresas quando foi assinado o último contrato delas no período
    (a disputa acontece antes da assinatura; um contrato com o vínculo já formado basta para
    a concorrência entre elas ter sido entre "parentes"). Vínculo formado depois de todos os
    contratos fica como alerta baixo, com a explicação: hoje são do mesmo grupo, mas não eram
    quando contrataram (vale acompanhar os próximos contratos).

    Severidade pelo papel: sócio nas duas é alta; administrador que não é sócio em alguma
    delas é média (gestão em comum, não necessariamente o mesmo dono); presidente, diretor,
    conselheiro ou procurador é baixa (associações e cooperativas não têm sócios, e elegem
    dirigentes; procurador pode ser só quem representa a empresa).
    """
    fornecedores = _por_fornecedor(contratos)
    ultimo = ultima_assinatura(contratos)
    grupos: dict[frozenset[str], list[PessoaEmComum]] = defaultdict(list)
    for p in pessoas_em_comum(fornecedores, empresas, ultimo):
        grupos[p.ligadas].append(p)

    alertas = []
    for docs, pessoas in grupos.items():
        nomes = sorted(empresas[d].razao_social for d in docs)
        ids = [c.id for d in sorted(docs) for c in fornecedores[d]]
        vigentes = [p for p in pessoas if p.vigente]
        quem = ", ".join(sorted(p.descrever(empresas) for p in vigentes or pessoas))
        descricao = f"{', '.join(nomes)} compartilham: {quem}."
        papel = max((p.papel for p in vigentes or pessoas), key=_FORCA_DO_PAPEL.__getitem__)
        if vigentes:
            severidade = _SEVERIDADE_DO_PAPEL.get(papel, Severidade.BAIXA)
            titulo = f"{len(docs)} fornecedores do mesmo órgão com {_TITULO_DO_PAPEL[papel]}"
            desde = min((d for p in vigentes if (d := p.em_comum_desde)), default=None)
            datas = [c.data_assinatura for d in docs for c in fornecedores[d] if c.data_assinatura]
            if desde and (antes := sum(d < desde for d in datas)):
                descricao += (
                    f" {antes} dos {len(datas)} contratos foram assinados antes de "
                    f"{desde:%d/%m/%Y}, quando o vínculo ainda não existia."
                )
        else:
            severidade = Severidade.BAIXA
            titulo = f"{len(docs)} fornecedores do mesmo órgão com vínculo posterior aos contratos"
            limite = max(p.limite for p in pessoas if p.limite)
            quem_ = "essas pessoas" if len(pessoas) > 1 else "essa pessoa"
            descricao += (
                f" O vínculo se formou depois do último contrato ({limite:%d/%m/%Y}): quando "
                f"os contratos foram assinados, as empresas não tinham {quem_} em comum. "
                "Hoje são do mesmo grupo; vale acompanhar os próximos contratos."
            )
        if papel == ADMINISTRADOR:
            descricao += (
                " Administrador que não aparece como sócio responde pela empresa, mas não é "
                "necessariamente dono (nas sociedades anônimas, o quadro da Receita lista a "
                "diretoria e o conselho, não os acionistas): é uma gestão em comum."
            )
        elif papel == DIRIGENTE:
            descricao += (
                " Presidente, diretor, conselheiro ou procurador não é dono (associações e "
                "cooperativas não têm sócios): é uma ligação mais fraca que sócio em comum."
            )
        vinculo = papel if vigentes else "posterior"
        alertas.append(
            Alerta(
                regra="socios_em_comum",
                severidade=severidade,
                titulo=titulo,
                descricao=descricao,
                contratos=ids,
                fornecedores=sorted(docs),
                evidencias={
                    "cnpjs": sorted(docs),
                    "socios": sorted(p.nome for p in pessoas),
                    "vinculo": vinculo,
                    "pessoas": [_evidencia_pessoa(p) for p in sorted(pessoas, key=_nome_p)],
                },
            )
        )
    return alertas


def _nome_p(p: PessoaEmComum) -> str:
    return p.nome


def _evidencia_pessoa(p: PessoaEmComum) -> dict[str, object]:
    return {
        "nome": p.nome,
        "papel": p.papel,
        "em_comum_desde": d.isoformat() if (d := p.em_comum_desde) else None,
        "posterior_aos_contratos": not p.vigente,
        "quadro": {
            doc: {
                "qualificacao": s.qualificacao,
                "entrada": s.data_entrada.isoformat() if s.data_entrada else None,
            }
            for doc, s in sorted(p.no_quadro.items())
            if doc in p.ligadas
        },
    }


# Contato compartilhado por mais empresas que isto é, quase sempre, de um contador.
MAX_EMPRESAS_POR_CONTATO = 4


def telefone_valido(telefone: str) -> bool:
    """A Receita guarda números de preenchimento como '(00) 0000-0000': não ligam ninguém."""
    digitos = "".join(ch for ch in telefone if ch.isdigit())
    return len(digitos) >= 10 and len(set(digitos[2:])) > 1 and not digitos.startswith("00")


def contatos(emp: Empresa) -> list[tuple[str, str]]:
    """Pares (tipo, valor normalizado) de endereço, telefones e e-mail de uma empresa."""
    pares = [("endereço", emp.endereco)] if emp.endereco else []
    pares += [("telefone", t) for t in emp.telefones if telefone_valido(t)]
    if emp.email:
        pares.append(("e-mail", emp.email))
    return pares


def _complemento(emp: Empresa) -> str:
    """Complemento normalizado para comparar ('SALA 01' == 'Sala 1')."""
    return re.sub(r"\b0+(?=\d)", "", normalizar(emp.complemento or ""))


def contatos_das_empresas(
    docs: Iterable[str], empresas: dict[str, Empresa]
) -> dict[str, list[tuple[str, str]]]:
    """`contatos` de cada empresa, com o endereço separado por sala quando preciso.

    O endereço compara CEP, logradouro e número. Quando, no mesmo número, as empresas
    informam complementos diferentes (salas 101 e 202 de um prédio comercial, torres
    diferentes de um centro empresarial), o complemento passa a fazer parte da chave: na
    segunda medição de precisão, salas diferentes do mesmo prédio apareciam como "mesmo
    endereço". Complemento vazio de um lado só não separa (pode ser o mesmo imóvel).
    """
    pares = {d: contatos(emp) for d in docs if (emp := empresas.get(d))}
    salas: dict[str, set[str]] = defaultdict(set)
    for d, ps in pares.items():
        for tipo, valor in ps:
            if tipo == "endereço" and (sala := _complemento(empresas[d])):
                salas[valor].add(sala)
    return {
        d: [
            (tipo, f"{valor}|{_complemento(empresas[d])}")
            if tipo == "endereço" and len(salas[valor]) > 1
            else (tipo, valor)
            for tipo, valor in ps
        ]
        for d, ps in pares.items()
    }


def membros_ligados(tipo: str, docs: set[str], empresas: dict[str, Empresa]) -> set[str]:
    """Quais empresas de `docs` uma ligação compartilhada realmente une.

    Telefone e e-mail em comum entre empresas de ramos diferentes (ex.: supermercado,
    clínica e oficina) quase sempre são do contador. Cartel precisa vender a mesma
    coisa: para esses tipos, só contam empresas da mesma divisão de CNAE (2 dígitos).
    Endereço e sócio valem sempre.
    """
    if tipo in ("telefone", "e-mail"):
        if len(docs) > MAX_EMPRESAS_POR_CONTATO:
            return set()
        por_ramo: dict[str, set[str]] = defaultdict(set)
        for d in docs:
            if (emp := empresas.get(d)) and emp.cnae_codigo:
                por_ramo[emp.cnae_codigo[:2]].add(d)
        docs = {d for grupo in por_ramo.values() if len(grupo) > 1 for d in grupo}
    elif tipo == "endereço" and len(docs) > MAX_EMPRESAS_POR_CONTATO:
        return set()  # centro comercial / endereço de contador
    return docs if len(docs) > 1 and empresas_distintas(docs) else set()


@regra("contato_em_comum", cadastro=True)
def contato_em_comum(
    contratos: list[Contrato],
    empresas: dict[str, Empresa],
    max_empresas: int = MAX_EMPRESAS_POR_CONTATO,
) -> list[Alerta]:
    """Fornecedores diferentes com o mesmo endereço, telefone ou e-mail na Receita.

    Escritórios de contabilidade costumam cadastrar o próprio telefone/e-mail para
    dezenas de clientes. Por isso, um contato compartilhado por mais de
    `max_empresas` fornecedores é tratado como contador e ignorado.
    """
    fornecedores = _por_fornecedor(contratos)
    por_chave: dict[tuple[str, str], set[str]] = defaultdict(set)
    for doc, pares in contatos_das_empresas(fornecedores, empresas).items():
        for par in pares:
            por_chave[par].add(doc)

    grupos: dict[frozenset[str], dict[str, str]] = defaultdict(dict)
    for (tipo, valor), docs in por_chave.items():
        if len(docs) > max_empresas:
            continue
        if ligados := membros_ligados(tipo, docs, empresas):
            grupos[frozenset(ligados)][tipo] = valor

    alertas = []
    for docs, compartilhado in grupos.items():
        if not empresas_distintas(docs):
            continue
        tipos = sorted(compartilhado)
        forte = "endereço" in compartilhado or len(compartilhado) >= 2
        nomes = sorted(empresas[d].razao_social for d in docs)
        alertas.append(
            Alerta(
                regra="contato_em_comum",
                severidade=Severidade.ALTA if forte else Severidade.MEDIA,
                titulo=f"{len(docs)} fornecedores com mesmo {' e '.join(tipos)}",
                descricao=f"{', '.join(nomes)} informam à Receita o mesmo {' e '.join(tipos)}.",
                contratos=[c.id for d in sorted(docs) for c in fornecedores[d]],
                fornecedores=sorted(docs),
                evidencias={"cnpjs": sorted(docs), **compartilhado},
            )
        )
    return alertas


# =========================================================================== padrões de gasto


_DISPENSA = 8  # código PNCP da modalidade "Dispensa de Licitação"

_DISPENSA_POR_VALOR = re.compile(
    r"14\.?133.*\bart\.?\s*75\s*,?\s*(?:inciso\s*)?i{1,2}\s*$"
    r"|8\.?666.*\bart\.?\s*24\s*,?\s*(?:inciso\s*)?i{1,2}\s*$"
)
"""Dispensa em razão do valor: art. 75, I e II da Lei 14.133 (art. 24, I e II da 8.666)."""


def dispensa_por_valor(c: Contrato) -> bool:
    """A dispensa é das que têm limite de valor (ou o amparo legal não foi consultado).

    Dispensa por emergência (art. 75, VIII), por licitação deserta (III), para gêneros
    perecíveis (IV, e) etc. não tem o limite do art. 75, II e não entra na soma do §1º: na
    segunda medição de precisão, duas dispensas emergenciais apareciam como fracionamento.
    """
    if not c.amparo_legal:
        return True
    return bool(_DISPENSA_POR_VALOR.search(normalizar(c.amparo_legal)))


def _unidade_gestora(c: Contrato) -> str:
    """Chave da unidade gestora do contrato: o código da unidade no PNCP, ou vazio quando o
    PNCP não informa (aí a soma volta a ser pelo órgão inteiro)."""
    return c.unidade_codigo or ""


def _grupos_fracionamento(contratos: list[Contrato]):
    """Grupos (órgão, unidade gestora, fornecedor, categoria, ano) com 2+ contratações abaixo
    do limite de dispensa que, somadas, passam dele.

    A Lei 14.133/2021, art. 75, §1º, I, soma o que for despendido "pela respectiva unidade
    gestora": dispensas do gabinete, do fundo de saúde e do fundo de educação, cada um com a
    sua unidade no PNCP, não se somam. Na segunda medição de precisão, um alerta juntava
    quatro unidades diferentes. Sem a unidade, a soma é pelo órgão (CNPJ).

    Contratos de modalidade conhecida e diferente de dispensa (pregão, concorrência...) ficam
    de fora: não são fracionamento; dispensas de amparo conhecido que não é o do valor
    (emergência, por exemplo) também."""
    grupos: dict[tuple[str, str, str, str, int], list[Contrato]] = defaultdict(list)
    for c in contratos:
        if not c.data_assinatura or c.valor_global <= 0:
            continue
        if c.modalidade_id is not None and c.modalidade_id != _DISPENSA:
            continue
        if not dispensa_por_valor(c):
            continue
        chave = (
            c.orgao_cnpj,
            _unidade_gestora(c),
            c.fornecedor_documento,
            c.categoria or "",
            c.data_assinatura.year,
        )
        grupos[chave].append(c)

    for (_orgao, _unidade, doc, categoria, ano), cs in grupos.items():
        limite, ano_ref = limite_dispensa(ano, categoria)
        abaixo = [c for c in cs if c.valor_global < limite]
        processos = {c.compra_id or c.id for c in abaixo}
        soma = sum(c.valor_global for c in abaixo)
        if len(processos) >= 2 and soma > limite:
            yield doc, categoria, ano, abaixo, processos, soma, limite, ano_ref


def candidatos_fracionamento(contratos: list[Contrato]) -> set[str]:
    """Compras que PODEM ser fracionamento — só delas vale buscar a modalidade no PNCP."""
    return {
        c.compra_id
        for *_, abaixo, _p, _s, _l, _a in _grupos_fracionamento(contratos)
        for c in abaixo
        if c.compra_id and c.modalidade_id is None
    }


@regra("fracionamento", cadastro=False)
def fracionamento(contratos: list[Contrato], empresas: dict[str, Empresa]) -> list[Alerta]:
    """Várias DISPENSAS com o mesmo fornecedor, na mesma unidade gestora, na mesma categoria e
    no mesmo ano, cada uma abaixo do limite de dispensa de licitação, mas que somadas passam
    do limite.

    É o padrão clássico de "fatiar" uma compra para fugir da licitação
    (Lei 14.133/2021, art. 75, §1º). Não conta:
    - contratos de pregão/concorrência (ex.: empenhos de registro de preços);
    - contratos da mesma compra (lotes de um mesmo processo contam como um só);
    - dispensas de unidades gestoras diferentes do mesmo órgão (gabinete, fundos).

    Quando a modalidade não foi verificada, o alerta sai com severidade baixa.
    """
    alertas = []
    for doc, categoria, ano, abaixo, processos, soma, limite, ano_ref in _grupos_fracionamento(
        contratos
    ):
        verificado = all(c.modalidade_id == _DISPENSA for c in abaixo)
        if not verificado:
            sev = Severidade.BAIXA
        elif len(processos) >= 3 and soma > 2 * limite:
            sev = Severidade.ALTA
        else:
            sev = Severidade.MEDIA
        tipo = "dispensas" if verificado else "contratações (modalidade não verificada)"
        unidade = abaixo[0].unidade_codigo
        nome_unidade = abaixo[0].unidade_nome
        onde = f" pela unidade {nome_unidade or unidade}" if unidade else ""
        alertas.append(
            Alerta(
                regra="fracionamento",
                severidade=sev,
                titulo=f"Possível fracionamento: {len(processos)} {tipo.split(' ')[0]} somando "
                f"{formatar_reais(soma)}",
                descricao=(
                    f"{_nome(doc, empresas, abaixo)} teve {len(processos)} {tipo} separadas de "
                    f"'{categoria or 'sem categoria'}' em {ano}{onde}, todas abaixo do limite "
                    f"de dispensa ({formatar_reais(limite)}), mas que juntas passam dele. "
                    "Confira se os objetos são da mesma natureza."
                    + (
                        f" O limite de {ano} ainda não está no Holofote: a conta usou o de "
                        f"{ano_ref}, que é menor, então confira o valor do ano."
                        if ano_ref < ano
                        else ""
                    )
                ),
                contratos=[c.id for c in abaixo],
                fornecedores=[doc],
                evidencias={
                    "documento": doc,
                    "ano": ano,
                    "categoria": categoria,
                    "unidade_codigo": unidade,
                    "unidade_nome": nome_unidade,
                    "soma": soma,
                    "limite_dispensa": limite,
                    "limite_referencia_ano": ano_ref,
                    "processos": len(processos),
                    "modalidade_verificada": verificado,
                },
            )
        )
    return alertas


@regra("concentracao_fornecedor", cadastro=False)
def concentracao_fornecedor(
    contratos: list[Contrato],
    empresas: dict[str, Empresa],
    limite: float = 0.5,
    minimo_contratos: int = 10,
) -> list[Alerta]:
    """Um único fornecedor fica com a maior parte do valor contratado pelo órgão.

    O valor de um credenciamento repetido em cada contrato (radar/credenciamento.py) entra uma
    vez no total do órgão e não entra na conta de nenhum fornecedor: a fatia de cada
    credenciado não é publicada. O total da compra repetido em vários empenhos do mesmo
    fornecedor entra uma vez (ou cada empenho com o seu valor inicial, quando eles o
    repartem).
    """
    valores = valores_para_regras(contratos)
    total = sum(c.valor_global for c in valores.contados) + valores.credenciamentos_no_total()
    if len(contratos) < minimo_contratos or total <= 0:
        return []
    alertas = []
    for doc, cs in _por_fornecedor(valores.contados).items():
        valor = sum(c.valor_global for c in cs)
        fatia = valor / total
        if fatia < limite:
            continue
        alertas.append(
            Alerta(
                regra="concentracao_fornecedor",
                severidade=Severidade.MEDIA,
                titulo=f"Um fornecedor concentra {fatia:.0%} do valor contratado",
                descricao=(
                    f"{_nome(doc, empresas, cs)} recebeu {formatar_reais(valor)} de "
                    f"{formatar_reais(total)} ({len(cs)} de {len(contratos)} contratos) no período."
                    + _notas_valor(cs, valores.fora(doc), valores)
                ),
                contratos=[c.id for c in cs],
                fornecedores=[doc],
                evidencias={"documento": doc, "fatia": round(fatia, 3), "valor": valor}
                | _evidencia_fora(cs, valores.fora(doc), valores),
            )
        )
    return alertas


@regra("valor_atipico", cadastro=False)
def valor_atipico(
    contratos: list[Contrato],
    empresas: dict[str, Empresa],
    limiar: float = 3.5,
    minimo_grupo: int = 8,
) -> list[Alerta]:
    """Contrato com valor muito fora do padrão da mesma categoria (z-score robusto).

    Usa log(valor) e o desvio absoluto mediano (MAD), que não é distorcido pelos
    próprios outliers como a média e o desvio padrão seriam.

    Um contrato com o valor do credenciamento inteiro (radar/credenciamento.py) não vira
    alerta: o valor publicado não é o daquele contrato. Empenhos que repetem o total da
    compra entram com o valor inicial de cada um, ou não viram alerta se ele não aparecer.
    Repetições do mesmo valor (o contrato e o seu empenho) entram uma vez.
    """
    valores = valores_para_regras(contratos)
    fora = {c.id for c in valores.credenciamentos} | valores.so_o_total
    grupos: dict[str, list[Contrato]] = defaultdict(list)
    for c in valores.contados + valores.credenciamentos:
        if c.valor_global > 0:
            grupos[c.categoria or "Sem categoria"].append(c)

    alertas = []
    for categoria, cs in grupos.items():
        if len(cs) < minimo_grupo:
            continue
        logs = [math.log(c.valor_global) for c in cs]
        mediana = statistics.median(logs)
        mad = statistics.median(abs(x - mediana) for x in logs)
        if mad == 0:
            continue
        mediana_reais = math.exp(mediana)
        for c, x in zip(cs, logs, strict=True):
            z = 0.6745 * (x - mediana) / mad
            if z < limiar or c.id in fora:  # só valores acima do padrão
                continue
            evidencias = {
                "categoria": categoria,
                "z_robusto": round(z, 2),
                "mediana_categoria": round(mediana_reais, 2),
                "tamanho_grupo": len(cs),
            }
            nota = ""
            if (publicado := valores.publicados.get(c.id)) is not None:
                evidencias["valor_publicado"] = publicado
                nota = (
                    f" O PNCP registra {formatar_reais(publicado)}, o total da compra repetido "
                    "noutro(s) empenho(s) do mesmo fornecedor; aqui vale o valor inicial deste."
                )
            alertas.append(
                Alerta(
                    regra="valor_atipico",
                    severidade=Severidade.ALTA if z > 2 * limiar else Severidade.MEDIA,
                    titulo=f"Valor {c.valor_global / mediana_reais:.0f}x acima do típico",
                    descricao=(
                        f"Contrato de {formatar_reais(c.valor_global)} com {c.fornecedor_nome} "
                        f"na categoria '{categoria}', cujo valor típico (mediana) é "
                        f"{formatar_reais(mediana_reais)}. Objeto: {c.objeto[:150]}" + nota
                    ),
                    contratos=[c.id],
                    fornecedores=[c.fornecedor_documento],
                    evidencias=evidencias,
                )
            )
    return alertas


# =========================================================================== entre órgãos


PRAZO_LICITACAO = 20
"""Dias úteis para divulgar no PNCP o contrato que veio de licitação (Lei 14.133, art. 94, I)."""
PRAZO_CONTRATACAO_DIRETA = 10
"""Dias úteis na contratação direta: dispensa e inexigibilidade (art. 94, II)."""
FOLGA_FERIADOS_LOCAIS = 3
"""Dias úteis de tolerância: a contagem só desconta feriados nacionais, e um feriado estadual ou
municipal no meio do prazo faria um contrato em dia parecer atrasado."""
_CONTRATACAO_DIRETA = {8, 9}  # códigos PNCP: dispensa e inexigibilidade
_AMPARO_DIRETA = re.compile(r"\bart\.?\s*7[45]\b")  # art. 74 (inexigibilidade), 75 (dispensa)
_MAX_NA_EVIDENCIA = 50


def _contratacao_direta(c: Contrato) -> bool | None:
    """Veio de contratação direta? None quando nem a modalidade nem o amparo legal dizem."""
    if c.modalidade_id is not None:
        return c.modalidade_id in _CONTRATACAO_DIRETA
    if c.amparo_legal and "14.133" in c.amparo_legal:
        return bool(_AMPARO_DIRETA.search(normalizar(c.amparo_legal)))
    return None


@regra("publicacao_atrasada", cadastro=False)
def publicacao_atrasada(contratos: list[Contrato], empresas: dict[str, Empresa]) -> list[Alerta]:
    """Contratos divulgados no PNCP depois do prazo da Lei 14.133/2021, art. 94.

    A divulgação no PNCP é condição de eficácia do contrato e tem prazo contado da assinatura:
    20 dias úteis quando houve licitação e 10 na contratação direta (dispensa ou
    inexigibilidade). A regra usa a modalidade ou o amparo legal informados pelo PNCP para
    escolher o prazo; sem essa informação, usa o de 20 dias, o mais longo. Conta os dias úteis
    descontando só os feriados nacionais e tolera mais 3 dias úteis pelos feriados locais.
    Ficam de fora notas de empenho (que substituem o contrato, art. 95), contratos sem as duas
    datas e contratos sem a compra de origem no PNCP: sob a Lei 14.133 toda contratação,
    licitação ou direta, tem a compra publicada lá, e um contrato sem ela pode ser da lei antiga
    (8.666/1993), que não tem esse prazo. O atraso é do órgão, não do fornecedor: um alerta
    por órgão, que não pesa no ranking de empresas.
    """
    atrasados = []
    avaliados = 0
    for c in contratos:
        if not (c.data_assinatura and c.data_publicacao and c.compra_id) or normalizar(
            c.tipo or ""
        ).startswith("empenho"):
            continue
        avaliados += 1
        direta = _contratacao_direta(c)
        prazo = PRAZO_CONTRATACAO_DIRETA if direta else PRAZO_LICITACAO
        dias = dias_uteis_entre(c.data_assinatura, c.data_publicacao)
        if dias > prazo + FOLGA_FERIADOS_LOCAIS:
            atrasados.append((dias, prazo, direta, c))
    if not atrasados:
        return []
    atrasados.sort(key=lambda x: (-x[0], x[3].id))
    dias, prazo, _, pior = atrasados[0]
    n = len(atrasados)
    return [
        Alerta(
            regra="publicacao_atrasada",
            severidade=Severidade.BAIXA,
            titulo=(
                f"{n} contrato{'s' if n > 1 else ''} divulgado{'s' if n > 1 else ''} no PNCP "
                "depois do prazo"
            ),
            descricao=(
                f"{n} de {avaliados} contratos com data de assinatura e de publicação foram "
                "divulgados no PNCP depois do prazo do art. 94 da Lei 14.133/2021 (20 dias úteis "
                "na licitação, 10 na contratação direta). O maior atraso: "
                f"{dias} dias úteis entre a assinatura, em {pior.data_assinatura:%d/%m/%Y}, e a "
                f"publicação, em {pior.data_publicacao:%d/%m/%Y}, para um prazo de {prazo}."
            ),
            contratos=[c.id for *_, c in atrasados],
            fornecedores=[],
            evidencias={
                "avaliados": avaliados,
                "atrasados": n,
                "maior_atraso_dias_uteis": dias,
                "folga_dias_uteis": FOLGA_FERIADOS_LOCAIS,
                "contratos_atrasados": [
                    {
                        "id": c.id,
                        "assinatura": c.data_assinatura.isoformat(),
                        "publicacao": c.data_publicacao.isoformat(),
                        "dias_uteis": d,
                        "prazo": p,
                        "contratacao_direta": dir_,
                    }
                    for d, p, dir_, c in atrasados[:_MAX_NA_EVIDENCIA]
                ],
            },
        )
    ]


@regra("rede_entre_orgaos", cadastro=True)
def rede_entre_orgaos(contratos: list[Contrato], empresas: dict[str, Empresa]) -> list[Alerta]:
    """Grupo de empresas ligadas entre si (sócios, endereço, telefone ou e-mail) que
    fornece para VÁRIOS órgãos.

    A pessoa em comum só liga as empresas se já estava no quadro de ambas quando foi
    assinado o último contrato delas (como em `socios_em_comum`); a ligação diz o papel
    ("sócio", "administrador" ou "dirigente").

    É o padrão de cartel que "roda" entre prefeituras vizinhas: as mesmas pessoas, com
    CNPJs diferentes, aparecendo como concorrentes em vários lugares. Só dispara quando
    a análise cobre mais de um órgão (comando `holofote rede`).

    Severidade alta quando o grupo atua em 3+ órgãos ou quando duas empresas do grupo
    fornecem para o MESMO órgão em pelo menos dois órgãos (concorrência simulada repetida).
    """
    fornecedores = _por_fornecedor(contratos)
    orgaos_de = {d: {c.orgao_cnpj for c in cs} for d, cs in fornecedores.items()}
    nome_orgao = {c.orgao_cnpj: c.orgao_nome for c in contratos}
    if len(nome_orgao) < 2:
        return []

    # Ligações compartilhadas, com os mesmos filtros das regras de conluio
    ligacoes: dict[tuple[str, str], set[str]] = defaultdict(set)
    rotulo: dict[tuple[str, str], str] = {}
    contatos_de = contatos_das_empresas(fornecedores, empresas)
    # Pessoas: só quem já estava nas empresas na época dos contratos (ver socios_em_comum)
    for p in pessoas_em_comum(fornecedores, empresas, ultima_assinatura(contratos)):
        if p.vigente:
            ligacoes[("sócio", p.chave)] = set(p.empresas)
            rotulo[("sócio", p.chave)] = f"{p.papel} {p.nome}"
    for doc in fornecedores:
        for par in contatos_de.get(doc, []):
            ligacoes[par].add(doc)

    pai = {d: d for d in fornecedores}

    def raiz(d: str) -> str:
        while pai[d] != d:
            pai[d] = pai[pai[d]]
            d = pai[d]
        return d

    usadas: dict[str, list[str]] = defaultdict(list)  # componente -> descrições das ligações
    for (tipo, valor), docs in ligacoes.items():
        docs = membros_ligados(tipo, docs, empresas)
        if not docs:
            continue
        primeiro, *resto = sorted(docs)
        for d in resto:
            pai[raiz(d)] = raiz(primeiro)
        usadas[primeiro].append(rotulo[(tipo, valor)] if tipo == "sócio" else tipo)

    grupos: dict[str, set[str]] = defaultdict(set)
    for d in fornecedores:
        grupos[raiz(d)].add(d)
    descricoes: dict[str, list[str]] = defaultdict(list)
    for d, ls in usadas.items():
        descricoes[raiz(d)].extend(ls)

    alertas = []
    for r, docs in grupos.items():
        if len(docs) < 2 or not empresas_distintas(docs):
            continue
        orgaos = set().union(*(orgaos_de[d] for d in docs))
        if len(orgaos) < 2:
            continue
        por_orgao = {o: sorted(d for d in docs if o in orgaos_de[d]) for o in sorted(orgaos)}
        disputados = [o for o, ds in por_orgao.items() if empresas_distintas(set(ds))]
        forte = len(orgaos) >= 3 or len(disputados) >= 2
        nomes = sorted(_nome(d, empresas, contratos) for d in docs)
        onde = "; ".join(
            f"{nome_orgao[o]} ({len(ds)} empresa{'s' if len(ds) > 1 else ''})"
            for o, ds in por_orgao.items()
        )
        ligacoes_txt = ", ".join(sorted(set(descricoes[r])))
        alertas.append(
            Alerta(
                regra="rede_entre_orgaos",
                severidade=Severidade.ALTA if forte else Severidade.MEDIA,
                titulo=f"Grupo de {len(docs)} empresas ligadas atua em {len(orgaos)} órgãos",
                descricao=(
                    f"{', '.join(nomes)} são ligadas por: {ligacoes_txt}. Fornecem para: {onde}."
                ),
                contratos=[c.id for d in sorted(docs) for c in fornecedores[d]],
                fornecedores=sorted(docs),
                evidencias={
                    "cnpjs": sorted(docs),
                    "orgaos": por_orgao,
                    "orgaos_com_concorrencia_interna": disputados,
                    "ligacoes": sorted(set(descricoes[r])),
                },
            )
        )
    return alertas
