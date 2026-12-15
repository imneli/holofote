"""Orquestra a análise: busca dados nas fontes, roda as regras e pontua os fornecedores."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from holofote.fontes import PNCP, CadastroSancoes, ConsultaCNPJ
from holofote.fontes.base_contratos import contratos_do_orgao
from holofote.http import ErroFonte
from holofote.modelos import (
    Alerta,
    Contrato,
    Empresa,
    Relatorio,
    ResumoIA,
    RiscoFornecedor,
    Sancao,
    TermoContrato,
)
from holofote.radar.aditivos import MAXIMO_CONTRATOS, aditivo_acima_do_limite, elegiveis_aditivos
from holofote.radar.grafo import montar_grafo
from holofote.radar.regras import REGRAS, candidatos_fracionamento
from holofote.radar.sancoes import empresa_punida
from holofote.util import so_digitos

_ORDEM = {"alta": 0, "media": 1, "baixa": 2}
REGRAS_COM_FONTE_PROPRIA = {"empresa_punida", "aditivo_acima_do_limite"}
"""Regras que precisam de dados além de contratos + cadastro (o CEIS/CNEP da CGU e os termos
aditivos do PNCP)."""
PESOS = {"alta": 5, "media": 3, "baixa": 1}
# Indícios de naturezas diferentes se reforçam: cada regra distinta além da primeira soma isto.
BONUS_REGRA_DISTINTA = 3


def aplicar_regras(
    contratos: list[Contrato],
    empresas: dict[str, Empresa],
    regras: list[str] | None = None,
) -> list[Alerta]:
    """Roda as regras escolhidas (ou todas) e ordena por severidade."""
    nomes = [n for n in (regras or list(REGRAS)) if n not in REGRAS_COM_FONTE_PROPRIA]
    desconhecidas = set(nomes) - set(REGRAS)
    if desconhecidas:
        raise ValueError(f"Regras desconhecidas: {sorted(desconhecidas)}")
    alertas = [a for nome in nomes for a in REGRAS[nome](contratos, empresas)]
    return sorted(alertas, key=lambda a: _ORDEM[a.severidade])


def ranquear(
    alertas: list[Alerta], contratos: list[Contrato], empresas: dict[str, Empresa]
) -> list[RiscoFornecedor]:
    """Pontua cada fornecedor pelos alertas em que aparece.

    pontos = soma dos pesos das severidades + bônus por regra distinta.
    Um fornecedor com 3 indícios médios de naturezas diferentes fica acima de um com
    um único indício alto — é o acúmulo que diferencia acaso de padrão.
    """
    pontos: dict[str, int] = defaultdict(int)
    regras: dict[str, set[str]] = defaultdict(set)
    qtd: dict[str, int] = defaultdict(int)
    for a in alertas:
        for doc in a.fornecedores:
            pontos[doc] += PESOS[a.severidade]
            regras[doc].add(a.regra)
            qtd[doc] += 1

    valor: dict[str, float] = defaultdict(float)
    nomes: dict[str, str] = {}
    for c in contratos:
        valor[c.fornecedor_documento] += c.valor_global
        nomes.setdefault(c.fornecedor_documento, c.fornecedor_nome)

    ranking = [
        RiscoFornecedor(
            documento=doc,
            nome=empresas[doc].razao_social if doc in empresas else nomes.get(doc, doc),
            pontos=p + BONUS_REGRA_DISTINTA * (len(regras[doc]) - 1),
            regras=sorted(regras[doc]),
            alertas=qtd[doc],
            valor_contratado=valor[doc],
        )
        for doc, p in pontos.items()
    ]
    return sorted(ranking, key=lambda r: (-r.pontos, -r.valor_contratado))


@dataclass
class Coleta:
    """Dados brutos de um órgão, antes das regras: base para análises individuais e regionais."""

    cnpj_orgao: str
    contratos: list[Contrato]
    empresas: dict[str, Empresa]
    falhas: list[str]
    sancoes: dict[str, list[Sancao]] = field(default_factory=dict)
    lista_sancoes: date | None = None
    """Data da lista CEIS/CNEP consultada; None = não foi possível consultar."""
    termos: dict[str, list[TermoContrato]] = field(default_factory=dict)
    """Termos (aditivos, apostilamentos) dos contratos consultados, por id do contrato."""
    termos_nao_verificados: list[str] = field(default_factory=list)
    termos_fora_do_limite: int = 0
    """Contratos elegíveis que ficaram sem os termos conferidos pelo limite de consultas."""

    @property
    def fornecedores_pj(self) -> list[str]:
        return [c.fornecedor_documento for c in self.contratos if c.fornecedor_e_empresa]

    @property
    def orgao_nome(self) -> str | None:
        return self.contratos[0].orgao_nome if self.contratos else None


async def coletar(
    cnpj_orgao: str,
    data_inicial: date,
    data_final: date,
    *,
    pncp: PNCP,
    cnpj: ConsultaCNPJ,
    sancoes: CadastroSancoes | None = None,
    limite_contratos: int = 2000,
    verificar_fracionamento: bool = True,
    verificar_aditivos: bool = True,
    recarregar: bool = False,
    avisar: Callable[[str], None] = lambda _msg: None,
) -> Coleta:
    """Baixa contratos e cadastro dos fornecedores e enriquece o que for necessário."""
    cnpj_orgao = so_digitos(cnpj_orgao)
    avisar("Baixando contratos do PNCP...")
    contratos = await contratos_do_orgao(
        pncp,
        cnpj_orgao,
        data_inicial,
        data_final,
        limite=limite_contratos,
        recarregar=recarregar,
        avisar=avisar,
    )
    fornecedores_pj = {c.fornecedor_documento for c in contratos if c.fornecedor_e_empresa}
    avisar(
        f"{len(contratos)} contratos. Consultando o cadastro de "
        f"{len(fornecedores_pj)} empresas na Receita..."
    )
    empresas, falhas = await cnpj.varias(sorted(fornecedores_pj))
    if verificar_fracionamento and (suspeitas := candidatos_fracionamento(contratos)):
        avisar(f"Verificando a modalidade de {len(suspeitas)} compras suspeitas...")
        contratos = await pncp.com_modalidades(contratos, suspeitas)
    punidas: dict[str, list[Sancao]] = {}
    lista: date | None = None
    if sancoes is not None:
        avisar("Conferindo a lista de empresas punidas (CEIS/CNEP, CGU)...")
        try:
            punidas = await sancoes.das_empresas({c.fornecedor_documento for c in contratos})
            lista = sancoes.data_lista
        except ErroFonte as e:
            avisar(f"⚠️  Lista de empresas punidas indisponível ({e}); seguindo sem ela.")
    coleta = Coleta(cnpj_orgao, contratos, empresas, falhas, punidas, lista)
    if verificar_aditivos:
        await conferir_termos(pncp, [coleta], MAXIMO_CONTRATOS, avisar)
    return coleta


async def conferir_termos(
    pncp: PNCP,
    coletas: list[Coleta],
    orcamento: int,
    avisar: Callable[[str], None] = lambda _msg: None,
) -> None:
    """Busca os termos aditivos dos contratos de maior valor, até `orcamento` contratos no
    total (somando todos os órgãos), e guarda em cada coleta o que achou e o que faltou."""
    elegiveis = sorted(
        ((c, col) for col in coletas for c in elegiveis_aditivos(col.contratos)),
        key=lambda par: (-(par[0].valor_inicial or par[0].valor_global), par[0].id),
    )
    escolhidos = elegiveis[:orcamento]
    if not escolhidos:
        return
    avisar(f"Conferindo os termos aditivos de {len(escolhidos)} contratos...")
    termos, sem_termos = await pncp.termos_dos_contratos({c.id for c, _ in escolhidos})
    if sem_termos:
        avisar(f"⚠️  Termos de {len(sem_termos)} contrato(s) indisponíveis; seguindo sem eles.")
    if fora := len(elegiveis) - len(escolhidos):
        avisar(f"⚠️  {fora} contrato(s) de menor valor ficaram sem os termos conferidos (limite).")
    falhou = set(sem_termos)
    for col in coletas:
        ids = {c.id for c in col.contratos}
        col.termos = {k: v for k, v in termos.items() if k in ids}
        col.termos_nao_verificados = sorted(ids & falhou)
        col.termos_fora_do_limite = sum(1 for _, dona in elegiveis[orcamento:] if dona is col)


def montar_relatorio(
    coleta: Coleta,
    data_inicial: date,
    data_final: date,
    regras: list[str] | None = None,
    *,
    alertas_extra: list[Alerta] = (),
    ia: ResumoIA | None = None,
) -> Relatorio:
    alertas = aplicar_regras(coleta.contratos, coleta.empresas, regras)
    if not regras or "empresa_punida" in regras:
        alertas += empresa_punida(coleta.contratos, coleta.sancoes)
    if not regras or "aditivo_acima_do_limite" in regras:
        alertas += aditivo_acima_do_limite(coleta.contratos, coleta.termos)
    alertas.sort(key=lambda a: _ORDEM[a.severidade])
    if alertas_extra:
        ordem = {"alta": 0, "media": 1, "baixa": 2}
        alertas = sorted([*alertas, *alertas_extra], key=lambda a: ordem[a.severidade])
    ranking = ranquear(alertas, coleta.contratos, coleta.empresas)
    fornecedores = coleta.fornecedores_pj
    return Relatorio(
        orgao_cnpj=coleta.cnpj_orgao,
        orgao_nome=coleta.orgao_nome,
        data_inicial=data_inicial,
        data_final=data_final,
        total_contratos=len(coleta.contratos),
        valor_total=sum(c.valor_global for c in coleta.contratos),
        alertas=alertas,
        ranking=ranking,
        grafo=montar_grafo(fornecedores, coleta.empresas, ranking),
        fornecedores_pj=len(set(fornecedores)),
        ia=ia,
        cnpjs_nao_verificados=coleta.falhas,
        lista_sancoes=coleta.lista_sancoes,
        termos_verificados=len(coleta.termos),
        termos_nao_verificados=coleta.termos_nao_verificados,
        termos_fora_do_limite=coleta.termos_fora_do_limite,
    )


async def analisar_orgao(
    cnpj_orgao: str,
    data_inicial: date,
    data_final: date,
    *,
    pncp: PNCP | None = None,
    cnpj: ConsultaCNPJ | None = None,
    sancoes: CadastroSancoes | None = None,
    limite_contratos: int = 2000,
    regras: list[str] | None = None,
    progresso: Callable[[str], None] | None = None,
    usar_ia: bool = False,
) -> Relatorio:
    """Coleta os contratos do órgão, consulta os fornecedores e aplica as regras.

    Com `usar_ia=True`, roda também a regra opcional CNAE x objeto (radar/ia.py), que
    chama a API da Anthropic e tem custo.
    """
    coleta = await coletar(
        cnpj_orgao,
        data_inicial,
        data_final,
        pncp=pncp or PNCP(),
        cnpj=cnpj or ConsultaCNPJ(),
        sancoes=sancoes if sancoes is not None else CadastroSancoes(),
        limite_contratos=limite_contratos,
        verificar_fracionamento=not regras or "fracionamento" in regras,
        verificar_aditivos=not regras or "aditivo_acima_do_limite" in regras,
        avisar=progresso or (lambda _msg: None),
    )
    alertas_ia: list[Alerta] = []
    resumo_ia = None
    if usar_ia:
        from holofote.radar.ia import verificar_cnae_objeto

        if progresso:
            progresso("Comparando o ramo das empresas com o que venderam (IA)...")
        alertas_ia, resumo_ia = await verificar_cnae_objeto(coleta.contratos, coleta.empresas)
    if progresso:
        progresso("Aplicando as regras do radar...")
    return montar_relatorio(
        coleta, data_inicial, data_final, regras, alertas_extra=alertas_ia, ia=resumo_ia
    )
