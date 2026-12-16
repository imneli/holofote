"""Orquestra a análise: busca dados nas fontes, roda as regras e pontua os fornecedores."""

from __future__ import annotations

import asyncio
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from holofote.fontes import (
    IBGE,
    PNCP,
    CadastroSancoes,
    ConsultaCNPJ,
    ItensPNCP,
    ListaCMED,
    PrecosANP,
)
from holofote.fontes.anp import TabelaANP
from holofote.fontes.base_contratos import contratos_do_orgao
from holofote.fontes.extratos import ExtratoContrato, extratos_de_contrato
from holofote.fontes.pncp_busca import BuscaPNCP
from holofote.fontes.pncp_itens import ItemCompra
from holofote.fontes.querido_diario import QueridoDiario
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
from holofote.radar.combustivel import (
    anos_da_janela,
    combustivel_acima_da_anp,
    compras_de_combustivel,
    itens_de_combustivel,
)
from holofote.radar.diario_oficial import contrato_fora_do_pncp, elegivel, pode_so_no_diario
from holofote.radar.grafo import montar_grafo
from holofote.radar.regras import REGRAS, candidatos_fracionamento
from holofote.radar.remedios import IndiceCMED, casar, remedio_acima_do_teto_cmed
from holofote.radar.sancoes import empresa_punida
from holofote.util import so_digitos

_ORDEM = {"alta": 0, "media": 1, "baixa": 2}
REGRAS_COM_FONTE_PROPRIA = {
    "empresa_punida",
    "aditivo_acima_do_limite",
    "remedio_acima_do_teto_cmed",
    "combustivel_acima_da_anp",
    "contrato_fora_do_pncp",
}
"""Regras que precisam de dados além de contratos + cadastro (o CEIS/CNEP da CGU, os termos
aditivos do PNCP, a lista de preços da CMED, os preços de combustível da ANP, os itens das
compras no PNCP e os diários oficiais do Querido Diário)."""
MAXIMO_DIARIOS = 100
"""Diários oficiais lidos por análise (1 download cada, guardado em cache): um trimestre de
diário diário. Acima disso, ficam os mais recentes."""
MAXIMO_FORNECEDORES_DIARIO = 100
"""Fornecedores dos extratos procurados na busca do PNCP (1 chamada cada)."""
MAXIMO_COMPRAS_REMEDIOS = 40
"""Compras de remédio cujos itens são baixados por análise (1 chamada ao PNCP cada, mais 1 por
item casado com a CMED): o PNCP limita requisições (HTTP 429)."""
_OBJETO_REMEDIO = re.compile(r"medicament|f[aá]rmaco|farmac[eê]utic|rem[eé]dio", re.IGNORECASE)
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
class DiarioOficial:
    """Extratos de contrato lidos no diário oficial da cidade e a busca deles no PNCP."""

    cidade: str
    codigo_ibge: str
    diarios: int = 0
    extratos: list[ExtratoContrato] = field(default_factory=list)
    no_pncp: dict[str, list[Contrato]] = field(default_factory=dict)
    """CNPJ do fornecedor -> contratos dele no PNCP na cidade (ausente = não consultado)."""
    aviso: str | None = None

    def resumo(self) -> str:
        if self.aviso:
            return self.aviso
        completos = sum(1 for e in self.extratos if e.completo)
        conferidos = sum(
            1 for e in self.extratos if e.completo and e.fornecedor_documento in self.no_pncp
        )
        return (
            f"diário oficial de {self.cidade} (Querido Diário): {self.diarios} edição(ões), "
            f"{len(self.extratos)} extrato(s) de contrato, {completos} com CNPJ e valor, "
            f"{conferidos} procurado(s) no PNCP"
        )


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
    cmed: IndiceCMED | None = None
    """Lista de preços da CMED; None = regra de remédios não rodou ou a lista falhou."""
    itens_remedios: list[ItemCompra] = field(default_factory=list)
    """Itens de remédio casados com a CMED, com o preço homologado."""
    termos: dict[str, list[TermoContrato]] = field(default_factory=dict)
    """Termos (aditivos, apostilamentos) dos contratos consultados, por id do contrato."""
    termos_nao_verificados: list[str] = field(default_factory=list)
    termos_fora_do_limite: int = 0
    """Contratos elegíveis que ficaram sem os termos conferidos pelo limite de consultas."""
    itens_combustivel: list[ItemCompra] = field(default_factory=list)
    """Itens de combustível das compras do órgão, com o preço homologado."""
    precos_anp: TabelaANP | None = None
    """Preços de bomba da ANP; None = a regra de combustível não rodou."""
    diario: DiarioOficial | None = None
    """Extratos do diário oficial e o que foi achado no PNCP; None = regra não rodou."""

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
    cmed: ListaCMED | None = None,
    anp: PrecosANP | None = None,
    itens: ItensPNCP | None = None,
    diarios: QueridoDiario | None = None,
    busca: BuscaPNCP | None = None,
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
    if cmed is not None:
        await _remedios(coleta, cmed, itens or ItensPNCP(), avisar)
    if anp is not None:
        await _coletar_combustivel(coleta, itens or ItensPNCP(), anp, avisar)
    if verificar_aditivos:
        await conferir_termos(pncp, [coleta], MAXIMO_CONTRATOS, avisar)
    if diarios is not None:
        coleta.diario = await diario_oficial(
            coleta, data_inicial, data_final, diarios, busca or BuscaPNCP(), avisar
        )
    return coleta


async def _coletar_combustivel(
    coleta: Coleta, itens: ItensPNCP, anp: PrecosANP, avisar: Callable[[str], None]
) -> None:
    """Itens de combustível (com preço homologado) e os preços da ANP da época.

    Poucas requisições: só as compras cujo contrato fala de combustível (uma chamada por
    compra) e só os itens de combustível em litro (uma chamada por item)."""
    compras = compras_de_combustivel(coleta.contratos)
    if not compras:
        return
    avisar(f"Conferindo o preço do litro em {len(compras)} compras de combustível...")
    achados, falhas = await itens_de_combustivel(itens, compras)
    if falhas:
        avisar(f"⚠️  {falhas} compra(s) de combustível sem itens no PNCP agora; ficaram de fora.")
    if not achados:
        return
    try:
        coleta.precos_anp = await anp.carregar(anos_da_janela(achados, coleta.contratos))
    except ErroFonte as e:
        avisar(f"⚠️  Preços da ANP indisponíveis ({e}); seguindo sem a regra de combustível.")
        return
    coleta.itens_combustivel = achados


def _cidade(contratos: list[Contrato]) -> tuple[str, str] | None:
    """(código IBGE, "Cidade (UF)") do órgão, pela unidade dos contratos dele."""
    contagem: dict[tuple[str, str], int] = defaultdict(int)
    for c in contratos:
        if c.codigo_ibge and c.orgao_esfera == "M":
            contagem[(c.codigo_ibge, f"{c.municipio} ({c.uf})")] += 1
    return max(contagem, key=lambda k: contagem[k], default=None)


async def diario_oficial(
    coleta: Coleta,
    data_inicial: date,
    data_final: date,
    diarios: QueridoDiario,
    busca: BuscaPNCP,
    avisar: Callable[[str], None] = lambda _msg: None,
    *,
    ibge: IBGE | None = None,
) -> DiarioOficial | None:
    """Lê os extratos de contrato do diário oficial da cidade do órgão (só órgãos municipais)
    e procura cada fornecedor no PNCP. Falha de fonte vira aviso: a análise segue sem a regra."""
    if not (cidade := _cidade(coleta.contratos)):
        return None
    codigo, nome = cidade
    resultado = DiarioOficial(cidade=nome, codigo_ibge=codigo)
    try:
        populacao = (await (ibge or IBGE()).populacao([codigo])).get(codigo)
    except ErroFonte:
        populacao = None
    if populacao is None or pode_so_no_diario(populacao, data_final):
        resultado.aviso = (
            f"diário oficial de {nome}: não conferido (população desconhecida)"
            if populacao is None
            else f"diário oficial de {nome}: não conferido, cidade com até 20 mil habitantes "
            "(até 01/04/2027 a Lei 14.133, art. 176, permite publicar só no diário oficial)"
        )
        return resultado
    avisar(f"Lendo os extratos de contrato do diário oficial de {nome} (Querido Diário)...")
    try:
        cobertura = await diarios.cobertura(codigo)
        if not cobertura or not cobertura.coberta:
            resultado.aviso = f"diário oficial de {nome}: cidade sem cobertura no Querido Diário"
            return resultado
        edicoes = await diarios.diarios(
            codigo, data_inicial, data_final, busca="extrato | extratos"
        )
        if not edicoes:
            resultado.aviso = (
                f"diário oficial de {nome}: nenhuma edição no período no Querido Diário"
            )
            return resultado
        edicoes = edicoes[-MAXIMO_DIARIOS:]
        for d in edicoes:
            texto = await diarios.texto(d)
            resultado.extratos += extratos_de_contrato(
                texto, d.data, d.url, ignorar={coleta.cnpj_orgao}
            )
        resultado.diarios = len(edicoes)
    except ErroFonte as e:
        avisar(f"⚠️  Querido Diário indisponível ({e}); seguindo sem o diário oficial.")
        resultado.aviso = f"diário oficial de {nome}: Querido Diário indisponível"
        return resultado
    hoje = date.today()
    elegiveis = {e.fornecedor_documento for e in resultado.extratos if elegivel(e, hoje)}
    fornecedores = sorted(d for d in elegiveis if d)[:MAXIMO_FORNECEDORES_DIARIO]
    if fornecedores:
        avisar(
            f"Procurando no PNCP os contratos de {len(fornecedores)} fornecedor(es) do diário..."
        )
    sem = asyncio.Semaphore(2)

    async def um(doc: str) -> tuple[str, list[Contrato] | None]:
        async with sem:
            try:
                return doc, await busca.contratos_do_fornecedor(doc, codigo)
            except ErroFonte:
                return doc, None

    for doc, achados in await asyncio.gather(*(um(d) for d in fornecedores)):
        if achados is not None:
            resultado.no_pncp[doc] = achados
    if falhas := len(fornecedores) - len(resultado.no_pncp):
        avisar(f"⚠️  {falhas} fornecedor(es) do diário não puderam ser procurados no PNCP.")
    return resultado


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


def compras_de_remedio(contratos: list[Contrato]) -> list[str]:
    """Compras de origem de contratos de remédio, das que têm mais contratos para as que têm
    menos (as primeiras são as atas de registro de preço com vários fornecedores)."""
    contagem: dict[str, int] = defaultdict(int)
    for c in contratos:
        if c.compra_id and _OBJETO_REMEDIO.search(c.objeto):
            contagem[c.compra_id] += 1
    return sorted(contagem, key=lambda k: (-contagem[k], k))


async def _remedios(
    coleta: Coleta, cmed: ListaCMED, itens: ItensPNCP, avisar: Callable[[str], None]
) -> None:
    """Baixa a lista CMED e os itens das compras de remédio, e o preço homologado só dos itens
    que casaram com a CMED. Falha de fonte vira aviso: a análise segue sem a regra."""
    compras = compras_de_remedio(coleta.contratos)
    if not compras:
        return
    try:
        avisar("Baixando a lista de preços de remédios da CMED (Anvisa)...")
        indice = IndiceCMED.montar(await cmed.carregar())
    except ErroFonte as e:
        avisar(f"⚠️  Lista de preços da CMED indisponível ({e}); seguindo sem ela.")
        return
    if len(compras) > MAXIMO_COMPRAS_REMEDIOS:
        avisar(
            f"⚠️  {len(compras)} compras de remédio; conferindo os itens das "
            f"{MAXIMO_COMPRAS_REMEDIOS} com mais contratos."
        )
        compras = compras[:MAXIMO_COMPRAS_REMEDIOS]
    avisar(f"Conferindo os itens de {len(compras)} compra(s) de remédio no PNCP...")
    sem = asyncio.Semaphore(3)

    async def da_compra(compra_id: str) -> list[ItemCompra]:
        async with sem:
            try:
                return await itens.itens(compra_id)
            except (ErroFonte, ValueError):
                return []

    lotes = await asyncio.gather(*(da_compra(c) for c in compras))
    casados = [i for lote in lotes for i in lote if i.tem_resultado and casar(i, indice)]
    try:
        coleta.itens_remedios = await itens.com_resultados(casados, concorrencia=3)
    except ErroFonte as e:
        avisar(f"⚠️  Preços homologados indisponíveis no PNCP ({e}); seguindo sem eles.")
        return
    coleta.cmed = indice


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
    if coleta.cmed is not None and (not regras or "remedio_acima_do_teto_cmed" in regras):
        alertas += remedio_acima_do_teto_cmed(coleta.contratos, coleta.itens_remedios, coleta.cmed)
    if not regras or "aditivo_acima_do_limite" in regras:
        alertas += aditivo_acima_do_limite(coleta.contratos, coleta.termos)
    if (not regras or "combustivel_acima_da_anp" in regras) and coleta.precos_anp:
        alertas += combustivel_acima_da_anp(
            coleta.contratos, coleta.itens_combustivel, coleta.precos_anp
        )
    if coleta.diario and (not regras or "contrato_fora_do_pncp" in regras):
        d = coleta.diario
        alertas += contrato_fora_do_pncp(d.extratos, d.no_pncp, cidade=d.cidade)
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
        lista_cmed=coleta.cmed.tabela.referencia if coleta.cmed else None,
        termos_verificados=len(coleta.termos),
        termos_nao_verificados=coleta.termos_nao_verificados,
        termos_fora_do_limite=coleta.termos_fora_do_limite,
        diario_oficial=coleta.diario.resumo() if coleta.diario else None,
    )


async def analisar_orgao(
    cnpj_orgao: str,
    data_inicial: date,
    data_final: date,
    *,
    pncp: PNCP | None = None,
    cnpj: ConsultaCNPJ | None = None,
    sancoes: CadastroSancoes | None = None,
    cmed: ListaCMED | None = None,
    anp: PrecosANP | None = None,
    itens: ItensPNCP | None = None,
    diarios: QueridoDiario | None = None,
    busca: BuscaPNCP | None = None,
    limite_contratos: int = 2000,
    regras: list[str] | None = None,
    progresso: Callable[[str], None] | None = None,
    usar_ia: bool = False,
) -> Relatorio:
    """Coleta os contratos do órgão, consulta os fornecedores e aplica as regras.

    Com `usar_ia=True`, roda também a regra opcional CNAE x objeto (radar/ia.py), que
    chama a API da Anthropic e tem custo.
    """
    combustivel = not regras or "combustivel_acima_da_anp" in regras
    coleta = await coletar(
        cnpj_orgao,
        data_inicial,
        data_final,
        pncp=pncp or PNCP(),
        cnpj=cnpj or ConsultaCNPJ(),
        sancoes=sancoes if sancoes is not None else CadastroSancoes(),
        cmed=(cmed or ListaCMED())
        if not regras or "remedio_acima_do_teto_cmed" in regras
        else None,
        anp=(anp or PrecosANP()) if combustivel else None,
        itens=itens or ItensPNCP(),
        diarios=(diarios or QueridoDiario())
        if not regras or "contrato_fora_do_pncp" in regras
        else None,
        busca=busca,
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
