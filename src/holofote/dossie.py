"""Dossiê de um alerta: tudo o que alguém precisa para apurar um indício, numa pasta só.

O relatório do radar mostra muitos alertas de uma vez. Quem vai apurar um deles (uma
jornalista, um conselheiro, uma pessoa do controle interno) precisa do contrário: um alerta
só, com tudo junto e com o caminho de volta para cada fonte oficial. O dossiê junta

- o alerta e a explicação da regra (o que verifica, de onde vieram os dados, o que conferir,
  as explicações alternativas comuns), de `explicacao.py`;
- os contratos completos no PNCP, com os documentos publicados junto (o arquivo do contrato,
  quando o órgão publicou) e os termos aditivos;
- a ficha de cada empresa na Receita e as punições na CGU;
- a **linha do tempo**: abertura da empresa, entrada de sócios, punições, assinatura de cada
  contrato e de cada aditivo, publicação, fim da vigência, em ordem de data. É nela que um
  indício de "empresa aberta 40 dias antes do contrato" fica visível de relance;
- os outros alertas do mesmo fornecedor na mesma análise e a posição dele no ranking;
- a precisão medida da regra, quando há (docs/precisao.md);
- o pedido pela Lei de Acesso à Informação, pronto para protocolar.

A análise salva em JSON (`--json`) guarda só os números dos contratos. O resto vem das
fontes, por `FontesDossie`: as reais (PNCP, BrasilAPI, CGU), as da demonstração (dados
fictícios, sem rede) ou nenhuma (`consultar=False`: só o que está no JSON). O que não pôde
ser consultado fica listado em `falhas`, como no relatório: quem lê tem que saber o que o
dossiê NÃO conferiu.

O dossiê tem nomes reais. Ele é um arquivo local para apuração: não vai para a vitrine
pública, e cada página repete que indício não é prova.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol

from pydantic import BaseModel, Field

from holofote import __version__
from holofote.explicacao import explicar
from holofote.lai import alertas_numerados, link_contrato, pedido
from holofote.modelos import (
    Alerta,
    Contrato,
    Empresa,
    Relatorio,
    RelatorioRegional,
    Sancao,
    Severidade,
    TermoContrato,
)
from holofote.radar.regras import nome_regra
from holofote.util import formatar_reais, so_digitos

log = logging.getLogger(__name__)

MAX_CONTRATOS = 20
"""Contratos consultados um a um no PNCP; os demais ficam só com o link."""

MAX_EMPRESAS = 6
"""Empresas com ficha completa (alertas de rede podem citar muitas)."""

AVISO = (
    "Indício não é prova. Este dossiê reúne dados públicos para conferir um alerta do radar; "
    "ele não afirma que houve irregularidade. Confira cada ponto nos documentos originais e "
    "ouça o órgão e as empresas antes de tirar conclusões."
)


# ---------------------------------------------------------------- precisão medida da regra


@dataclass(frozen=True)
class Medida:
    amostra: str
    conferidos: int
    confirmados: int
    falsos: int

    @property
    def inconclusivos(self) -> int:
        return self.conferidos - self.confirmados - self.falsos


_REFERENCIA = "amostra de referência: 6 prefeituras de 6 estados, 1º semestre de 2026"
_DIRIGIDA = "medição dirigida: órgãos escolhidos para a regra disparar"

PRECISAO: dict[str, Medida] = {
    # docs/precisao.md, segunda medição (o número de referência do projeto).
    "capital_incompativel": Medida(_REFERENCIA, 10, 9, 1),
    "socio_recente": Medida(_REFERENCIA, 10, 8, 0),
    "contato_em_comum": Medida(_REFERENCIA, 10, 6, 3),
    "empresa_recente": Medida(_REFERENCIA, 8, 8, 0),
    "socios_em_comum": Medida(_REFERENCIA, 6, 4, 0),
    "empresa_punida": Medida(_REFERENCIA, 5, 5, 0),
    "fracionamento": Medida(_REFERENCIA, 5, 2, 1),
    "valor_atipico": Medida(_REFERENCIA, 5, 4, 1),
    "concentracao_fornecedor": Medida(_REFERENCIA, 1, 1, 0),
    "situacao_irregular": Medida(_REFERENCIA, 1, 1, 0),
    # docs/precisao.md, medição dirigida das regras raras.
    "remedio_acima_do_teto_cmed": Medida(_DIRIGIDA, 10, 9, 0),
    "aditivo_acima_do_limite": Medida(_DIRIGIDA, 10, 1, 2),
}
"""Alertas conferidos à mão por regra (docs/precisao.md). As regras que mudaram depois da
medição (MEI, corrigido na medição dirigida) ficam de fora até a próxima."""


class Precisao(BaseModel):
    amostra: str
    conferidos: int
    confirmados: int
    falsos_positivos: int
    inconclusivos: int
    texto: str


def precisao(regra: str) -> Precisao | None:
    m = PRECISAO.get(regra)
    if not m:
        return None
    if m.conferidos == 1:
        veredito = "se confirmou" if m.confirmados else "não se confirmou"
        partes = [f"o único alerta desta regra conferido à mão {veredito}"]
    else:
        partes = [
            f"{m.confirmados} de {m.conferidos} alertas desta regra conferidos à mão se confirmaram"
        ]
        if m.falsos:
            partes.append(
                f"{m.falsos} {'era falso positivo' if m.falsos == 1 else 'eram falsos positivos'}"
            )
        if m.inconclusivos:
            partes.append(
                f"{m.inconclusivos} "
                + ("ficou inconclusivo" if m.inconclusivos == 1 else "ficaram inconclusivos")
            )
    texto = partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " e " + partes[-1]
    return Precisao(
        amostra=m.amostra,
        conferidos=m.conferidos,
        confirmados=m.confirmados,
        falsos_positivos=m.falsos,
        inconclusivos=m.inconclusivos,
        texto=f"Na {m.amostra.split(':')[0]} ({m.amostra.split(': ', 1)[1]}), {texto}. "
        "A amostra é pequena: o número ainda pode mudar.",
    )


# ------------------------------------------------------------------------------ o modelo


class Documento(BaseModel):
    """Arquivo publicado no PNCP junto com o contrato (o contrato assinado, um anexo...)."""

    titulo: str
    tipo: str | None = None
    url: str
    publicado_em: date | None = None


class ContratoDossie(BaseModel):
    id: str
    link: str
    contrato: Contrato | None = Field(
        default=None, description="None quando o PNCP não respondeu ou não foi consultado"
    )
    processo: str | None = None
    numero: str | None = Field(default=None, description="Número do contrato ou do empenho")
    informacao_complementar: str | None = None
    documentos: list[Documento] = Field(default_factory=list)
    termos: list[TermoContrato] = Field(default_factory=list)

    @property
    def dias_para_publicar(self) -> int | None:
        c = self.contrato
        if c and c.data_assinatura and c.data_publicacao:
            return (c.data_publicacao - c.data_assinatura).days
        return None


class AlertaRef(BaseModel):
    numero: int
    regra: str
    nome_regra: str
    severidade: Severidade
    titulo: str


class Fornecedor(BaseModel):
    documento: str
    nome: str
    empresa: Empresa | None = None
    sancoes: list[Sancao] = Field(default_factory=list)
    pontos: int | None = Field(default=None, description="Pontos no ranking desta análise")
    posicao: int | None = Field(default=None, description="Posição no ranking (1 = primeiro)")
    total_ranking: int = 0
    valor_contratado: float | None = None
    outros_alertas: list[AlertaRef] = Field(default_factory=list)
    dias_de_empresa_no_primeiro_contrato: int | None = None


class Evento(BaseModel):
    """Um fato datado da linha do tempo."""

    data: date
    tipo: str = Field(
        description="empresa, socio, situacao, mei, sancao, contrato, termo, publicacao, "
        "vigencia, diario ou doacao"
    )
    titulo: str
    detalhe: str = ""
    fonte: str = Field(description="Chave de explicacao.FONTES")
    quem: str | None = Field(default=None, description="CNPJ/CPF ou número do contrato")
    destaque: bool = Field(default=False, description="É o fato que a regra aponta")
    link: str | None = None


class Dossie(BaseModel):
    versao: str = __version__
    gerado_em: datetime
    arquivo_analise: str
    numero: int
    orgao_cnpj: str
    orgao_nome: str | None = None
    data_inicial: date
    data_final: date
    alerta: Alerta
    explicacao: dict
    fornecedores: list[Fornecedor] = Field(default_factory=list)
    contratos: list[ContratoDossie] = Field(default_factory=list)
    contratos_sem_consulta: int = Field(
        default=0, description="Contratos além do limite, só com o link"
    )
    linha_do_tempo: list[Evento] = Field(default_factory=list)
    pedido_lai: str
    precisao: Precisao | None = None
    consultado: bool = Field(description="False: montado só com a análise salva, sem rede")
    fontes_consultadas: list[str] = Field(default_factory=list)
    falhas: list[str] = Field(default_factory=list)
    aviso: str = AVISO

    @property
    def nome_regra(self) -> str:
        return nome_regra(self.alerta.regra)

    @property
    def valor_contratos(self) -> float:
        return sum(c.contrato.valor_global for c in self.contratos if c.contrato)

    @property
    def documentos(self) -> int:
        return sum(len(c.documentos) for c in self.contratos)


# ------------------------------------------------------------------------------ as fontes


class FontesDossie(Protocol):
    """De onde o dossiê tira o que a análise salva não guarda."""

    nomes: list[str]

    async def contrato(self, id_pncp: str) -> tuple[Contrato, dict[str, Any]] | None: ...

    async def documentos(self, id_pncp: str) -> list[Documento]: ...

    async def termos(self, id_pncp: str) -> list[TermoContrato]: ...

    async def empresa(self, cnpj: str) -> Empresa | None: ...

    async def sancoes(self, documentos: set[str]) -> dict[str, list[Sancao]]: ...


def _partes(id_pncp: str) -> tuple[str, int, int] | None:
    from holofote.fontes.pncp import partes_contrato

    return partes_contrato(id_pncp)


def documento_de_pncp(bruto: dict[str, Any]) -> Documento | None:
    url = bruto.get("url") or bruto.get("uri")
    if not isinstance(url, str) or not url.startswith("https://pncp.gov.br/"):
        return None
    publicado = str(bruto.get("dataPublicacaoPncp") or "")[:10]
    try:
        quando = date.fromisoformat(publicado) if publicado else None
    except ValueError:
        quando = None
    return Documento(
        titulo=(bruto.get("titulo") or "Documento").strip(),
        tipo=(bruto.get("tipoDocumentoNome") or "").strip() or None,
        url=url,
        publicado_em=quando,
    )


class FontesPublicas:
    """PNCP (contrato, arquivos e termos), BrasilAPI (Receita) e CGU (CEIS e CNEP)."""

    nomes = ["PNCP", "Receita Federal (BrasilAPI)", "CGU (CEIS e CNEP)"]

    def __init__(self, pncp=None, cnpj=None, sancoes=None) -> None:
        from holofote.fontes.cnpj import ConsultaCNPJ
        from holofote.fontes.pncp import PNCP
        from holofote.fontes.sancoes import CadastroSancoes

        self._pncp = pncp or PNCP()
        self._cnpj = cnpj or ConsultaCNPJ()
        self._cgu = sancoes or CadastroSancoes()

    async def contrato(self, id_pncp: str) -> tuple[Contrato, dict[str, Any]] | None:
        from holofote.fontes.pncp import contrato_de_pncp

        if not (p := _partes(id_pncp)):
            return None
        cnpj, ano, seq = p
        bruto = await self._pncp.http_integracao.get_json(
            f"/v1/orgaos/{cnpj}/contratos/{ano}/{seq}"
        )
        if not isinstance(bruto, dict):
            return None
        return contrato_de_pncp(bruto), bruto

    async def documentos(self, id_pncp: str) -> list[Documento]:
        if not (p := _partes(id_pncp)):
            return []
        cnpj, ano, seq = p
        lista = await self._pncp.http_integracao.get_json(
            f"/v1/orgaos/{cnpj}/contratos/{ano}/{seq}/arquivos"
        )
        docs = (
            [documento_de_pncp(d) for d in lista if isinstance(d, dict)]
            if isinstance(lista, list)
            else []
        )
        return [d for d in docs if d]

    async def termos(self, id_pncp: str) -> list[TermoContrato]:
        return await self._pncp.termos_do_contrato(id_pncp)

    async def empresa(self, cnpj: str) -> Empresa | None:
        return await self._cnpj.empresa(cnpj)

    async def sancoes(self, documentos: set[str]) -> dict[str, list[Sancao]]:
        return await self._cgu.das_empresas(documentos)


class FontesDemo:
    """Os dados fictícios da demonstração (`holofote demo`), sem rede."""

    nomes = ["dados fictícios da demonstração"]

    def __init__(self) -> None:
        from holofote.demo import coleta_demo

        coleta = coleta_demo()
        self._contratos = {c.id: c for c in coleta.contratos}
        self._termos = coleta.termos
        self._empresas = coleta.empresas
        self._sancoes = coleta.sancoes

    async def contrato(self, id_pncp: str) -> tuple[Contrato, dict[str, Any]] | None:
        c = self._contratos.get(id_pncp)
        if not c:
            return None
        ano = id_pncp.rsplit("/", 1)[-1]
        seq = id_pncp.split("-")[2].split("/")[0]
        return c, {
            "processo": f"{int(seq)}/{ano} (fictício)",
            "numeroContratoEmpenho": f"{int(seq)}/{ano}",
        }

    async def documentos(self, id_pncp: str) -> list[Documento]:
        return []

    async def termos(self, id_pncp: str) -> list[TermoContrato]:
        return list(self._termos.get(id_pncp, []))

    async def empresa(self, cnpj: str) -> Empresa | None:
        return self._empresas.get(cnpj)

    async def sancoes(self, documentos: set[str]) -> dict[str, list[Sancao]]:
        return {d: list(self._sancoes[d]) for d in documentos if self._sancoes.get(d)}


# ------------------------------------------------------------------------------ a montagem


def relatorio_de_um_alerta(
    alerta: Alerta,
    *,
    orgao_cnpj: str = "",
    orgao_nome: str | None = None,
    data_inicial: date | None = None,
    data_final: date | None = None,
) -> Relatorio:
    """Uma análise mínima com um alerta só (o número 1), para quem tem o alerta e não a
    análise salva (o servidor MCP, por exemplo). Sem ranking nem outros alertas."""
    datas = [
        date.fromisoformat(p.split("/")[-1] + "-01-01")
        for p in alerta.contratos
        if p.rsplit("/", 1)[-1].isdigit()
    ]
    inicio = data_inicial or (min(datas) if datas else date.today())
    orgao = orgao_cnpj or next(
        (c.split("-", 1)[0] for c in alerta.contratos if c.split("-", 1)[0].isdigit()), ""
    )
    return Relatorio(
        orgao_cnpj=orgao,
        orgao_nome=orgao_nome,
        data_inicial=inicio,
        data_final=data_final or date.today(),
        total_contratos=len(alerta.contratos),
        valor_total=0.0,
        alertas=[alerta],
    )


def _orgao(rel: Relatorio | RelatorioRegional, orgao: str) -> tuple[str, str | None]:
    if isinstance(rel, Relatorio):
        return rel.orgao_cnpj, rel.orgao_nome
    for r in rel.relatorios:
        if r.orgao_cnpj == orgao:
            return r.orgao_cnpj, r.orgao_nome
    nomes = ", ".join(r.orgao_nome or r.orgao_cnpj for r in rel.relatorios[:4])
    return "rede", f"Rede de órgãos ({nomes})"


def _documentos_do_alerta(alerta: Alerta) -> list[str]:
    """CNPJs e CPFs citados pelo alerta, na ordem em que aparecem."""
    ev = alerta.evidencias
    docs = list(alerta.fornecedores) + list(ev.get("cnpjs") or [])
    if c := ev.get("cnpj_contratado"):
        docs.append(c)
    vistos = [so_digitos(d) for d in docs if isinstance(d, str)]
    return [d for d in dict.fromkeys(vistos) if len(d) in (11, 14)]


def _ranking(rel: Relatorio | RelatorioRegional) -> list[tuple[str, str, int, float]]:
    return [(r.documento, r.nome, r.pontos, r.valor_contratado) for r in rel.ranking]


def _nome_no_relatorio(rel: Relatorio | RelatorioRegional, doc: str) -> str | None:
    for d, nome, *_ in _ranking(rel):
        if d == doc:
            return nome
    if isinstance(rel, RelatorioRegional):
        for g in rel.grupos:
            if doc in g.empresas:
                return g.empresas[doc]
    return None


async def _tentar(falhas: list[str], rotulo: str, coro, padrao=None):
    try:
        return await coro
    except Exception as e:  # uma fonte que falha não derruba o dossiê, mas fica registrada
        log.warning("%s: %s", rotulo, e)
        falhas.append(f"{rotulo}: {e}")
        return padrao


async def _um_contrato(
    fontes: FontesDossie, id_pncp: str, falhas: list[str], sem: asyncio.Semaphore
) -> ContratoDossie:
    cd = ContratoDossie(id=id_pncp, link=link_contrato(id_pncp))
    async with sem:
        achado = await _tentar(falhas, f"contrato {id_pncp} no PNCP", fontes.contrato(id_pncp))
        if achado:
            cd.contrato, bruto = achado
            cd.processo = (str(bruto.get("processo") or "").strip()) or None
            cd.numero = (str(bruto.get("numeroContratoEmpenho") or "").strip()) or None
            cd.informacao_complementar = (
                str(bruto.get("informacaoComplementar") or "").strip()
            ) or None
        elif achado is None and not any(id_pncp in f for f in falhas):
            falhas.append(f"contrato {id_pncp}: o PNCP não encontrou o contrato")
        cd.documentos = await _tentar(
            falhas, f"documentos do contrato {id_pncp}", fontes.documentos(id_pncp), []
        )
        cd.termos = await _tentar(
            falhas, f"termos do contrato {id_pncp}", fontes.termos(id_pncp), []
        )
    return cd


def _outros_alertas(
    numerados: list[tuple[int, str, Alerta]], numero: int, doc: str
) -> list[AlertaRef]:
    return [
        AlertaRef(
            numero=n,
            regra=a.regra,
            nome_regra=nome_regra(a.regra),
            severidade=a.severidade,
            titulo=a.titulo,
        )
        for n, _, a in numerados
        if n != numero and doc in a.fornecedores
    ]


async def montar(
    rel: Relatorio | RelatorioRegional,
    numero: int,
    fontes: FontesDossie | None = None,
    *,
    arquivo: str = "ANALISE.json",
    hoje: date | None = None,
    agora: datetime | None = None,
) -> Dossie:
    """Dossiê do alerta `numero` (a numeração do `holofote lai` e do relatório HTML).

    Sem `fontes`, usa só o que a análise salva guarda (números dos contratos e o texto do
    alerta): útil sem internet, mas sem ficha da empresa nem linha do tempo completa."""
    numerados = alertas_numerados(rel)
    if not 1 <= numero <= len(numerados):
        raise ValueError(f"não há alerta {numero}: a análise tem {len(numerados)}")
    _, orgao, alerta = numerados[numero - 1]
    orgao_cnpj, orgao_nome = _orgao(rel, orgao)
    falhas: list[str] = []

    ids = list(dict.fromkeys(alerta.contratos))
    consultados, sobra = ids[:MAX_CONTRATOS], ids[MAX_CONTRATOS:]
    docs = _documentos_do_alerta(alerta)

    if fontes is None:
        contratos = [ContratoDossie(id=c, link=link_contrato(c)) for c in consultados]
        empresas: dict[str, Empresa] = {}
        sancoes: dict[str, list[Sancao]] = {}
    else:
        sem = asyncio.Semaphore(4)
        contratos = list(
            await asyncio.gather(*(_um_contrato(fontes, c, falhas, sem) for c in consultados))
        )
        # Fornecedores que só aparecem nos contratos (alertas sem a lista) também entram.
        for cd in contratos:
            if cd.contrato and cd.contrato.fornecedor_documento:
                docs.append(cd.contrato.fornecedor_documento)
        docs = list(dict.fromkeys(docs))
        cnpjs = [d for d in docs if len(d) == 14][:MAX_EMPRESAS]
        achadas = await asyncio.gather(
            *(_tentar(falhas, f"CNPJ {c} na Receita", fontes.empresa(c)) for c in cnpjs)
        )
        empresas = {c: e for c, e in zip(cnpjs, achadas, strict=True) if e}
        sancoes = (
            await _tentar(falhas, "lista de punidas da CGU", fontes.sancoes(set(docs)), {}) or {}
        )

    ranking = _ranking(rel)
    posicoes = {d: (i, pts, valor) for i, (d, _, pts, valor) in enumerate(ranking, start=1)}
    nomes_contrato = {
        cd.contrato.fornecedor_documento: cd.contrato.fornecedor_nome
        for cd in contratos
        if cd.contrato
    }
    fornecedores = []
    for d in docs[: max(MAX_EMPRESAS, len(alerta.fornecedores))]:
        emp = empresas.get(d)
        nome = (
            (emp.razao_social if emp else None)
            or nomes_contrato.get(d)
            or _nome_no_relatorio(rel, d)
            or d
        )
        pos = posicoes.get(d)
        f = Fornecedor(
            documento=d,
            nome=nome,
            empresa=emp,
            sancoes=sorted(sancoes.get(d, []), key=lambda s: s.data_inicio or date.min),
            posicao=pos[0] if pos else None,
            pontos=pos[1] if pos else None,
            valor_contratado=pos[2] if pos else None,
            total_ranking=len(ranking),
            outros_alertas=_outros_alertas(numerados, numero, d),
        )
        assinaturas = [
            cd.contrato.data_assinatura
            for cd in contratos
            if cd.contrato and cd.contrato.fornecedor_documento == d and cd.contrato.data_assinatura
        ]
        if emp and emp.data_inicio_atividade and assinaturas:
            f.dias_de_empresa_no_primeiro_contrato = (
                min(assinaturas) - emp.data_inicio_atividade
            ).days
        fornecedores.append(f)

    explicacao = explicar(rel, numero, arquivo).como_dict()
    return Dossie(
        gerado_em=agora or datetime.now().astimezone().replace(microsecond=0),
        arquivo_analise=arquivo,
        numero=numero,
        orgao_cnpj=orgao_cnpj,
        orgao_nome=orgao_nome,
        data_inicial=rel.data_inicial,
        data_final=rel.data_final,
        alerta=alerta,
        explicacao=explicacao,
        fornecedores=fornecedores,
        contratos=contratos,
        contratos_sem_consulta=len(sobra),
        linha_do_tempo=linha_do_tempo(alerta, fornecedores, contratos),
        pedido_lai=pedido(rel, numero, hoje=hoje),
        precisao=precisao(alerta.regra),
        consultado=fontes is not None,
        fontes_consultadas=list(fontes.nomes) if fontes is not None else [],
        falhas=falhas,
    )


# ------------------------------------------------------------------------- linha do tempo

_ORDEM = {
    "empresa": 0,
    "socio": 1,
    "situacao": 2,
    "mei": 3,
    "sancao": 4,
    "diario": 5,
    "doacao": 5,
    "contrato": 6,
    "publicacao": 7,
    "termo": 8,
    "vigencia": 9,
}

_DESTAQUE_POR_REGRA = {
    "empresa_recente": {"empresa"},
    "socio_recente": {"socio"},
    "socios_em_comum": {"socio"},
    "situacao_irregular": {"situacao"},
    "mei_acima_do_limite": {"mei"},
    "empresa_punida": {"sancao"},
    "aditivo_acima_do_limite": {"termo"},
    "contrato_fora_do_pncp": {"diario"},
    "publicacao_atrasada": {"publicacao"},
    "socio_doou_a_eleito": {"socio", "doacao"},
}

_MAX_EVENTOS_DE_CONTRATO = 12
"""Acima disso, a linha do tempo mostra só a assinatura de cada contrato (sem publicação e
fim de vigência), para não virar uma lista de datas."""


def _curto(texto: str, n: int = 90) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= n else texto[: n - 1].rstrip() + "…"


def _data_br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def linha_do_tempo(
    alerta: Alerta, fornecedores: list[Fornecedor], contratos: list[ContratoDossie]
) -> list[Evento]:
    """Os fatos datados do alerta, do mais antigo ao mais recente."""
    destaque = _DESTAQUE_POR_REGRA.get(alerta.regra, set())
    ev = alerta.evidencias
    # Quando o alerta diz qual sócio ou qual punição, só esses ficam em destaque.
    socios_citados = {
        str(x).strip().upper()
        for x in [ev.get("socio"), *(ev.get("socios") or [])]
        if isinstance(x, str) and x.strip()
    }
    sancoes_citadas = {
        str(p.get("codigo_sancao"))
        for p in ev.get("punicoes") or []
        if isinstance(p, dict) and p.get("codigo_sancao")
    }
    # Aditivos: como o radar tratou cada termo (acréscimo, reajuste, fora da conta).
    motivos_termo: dict[int, tuple[str, bool]] = {}
    for chave, conta in (("termos_considerados", True), ("termos_ignorados", False)):
        for t in ev.get(chave) or []:
            if isinstance(t, dict) and isinstance(t.get("sequencial"), int):
                motivos_termo[t["sequencial"]] = (str(t.get("motivo") or ""), conta)
    eventos: list[Evento] = []
    varios = len(fornecedores) > 1

    def quem(f: Fornecedor) -> str:
        return f" ({_curto(f.nome, 40)})" if varios else ""

    for f in fornecedores:
        e = f.empresa
        if e and e.data_inicio_atividade:
            eventos.append(
                Evento(
                    data=e.data_inicio_atividade,
                    tipo="empresa",
                    titulo=f"Empresa aberta{quem(f)}",
                    detalhe=(
                        f"Capital social declarado {formatar_reais(e.capital_social)}."
                        if e.capital_social is not None
                        else ""
                    ),
                    fonte="receita",
                    quem=f.documento,
                    destaque="empresa" in destaque,
                )
            )
        for s in e.socios if e else []:
            if s.data_entrada:
                eventos.append(
                    Evento(
                        data=s.data_entrada,
                        tipo="socio",
                        titulo=f"{s.nome} entra no quadro{quem(f)}",
                        detalhe=s.qualificacao or "",
                        fonte="receita",
                        quem=f.documento,
                        destaque="socio" in destaque
                        and (not socios_citados or s.nome.strip().upper() in socios_citados),
                    )
                )
        if e and e.data_situacao_cadastral and (e.situacao_cadastral or "").upper() != "ATIVA":
            eventos.append(
                Evento(
                    data=e.data_situacao_cadastral,
                    tipo="situacao",
                    titulo=f"CNPJ passa a {e.situacao_cadastral.lower()}{quem(f)}",
                    fonte="receita",
                    quem=f.documento,
                    destaque="situacao" in destaque,
                )
            )
        if e and e.data_exclusao_mei:
            eventos.append(
                Evento(
                    data=e.data_exclusao_mei,
                    tipo="mei",
                    titulo=f"Empresa deixa o MEI{quem(f)}",
                    fonte="receita",
                    quem=f.documento,
                    destaque="mei" in destaque,
                )
            )
        for s in f.sancoes:
            alcance = f" Alcance: {s.abrangencia}." if s.abrangencia else ""
            if s.data_inicio:
                eventos.append(
                    Evento(
                        data=s.data_inicio,
                        tipo="sancao",
                        titulo=f"Punição no {s.cadastro.upper()}: {s.categoria}{quem(f)}",
                        detalhe=f"Aplicada por {s.orgao_sancionador or '?'}.{alcance}",
                        fonte="cgu",
                        quem=f.documento,
                        destaque="sancao" in destaque
                        and (not sancoes_citadas or str(s.codigo) in sancoes_citadas),
                    )
                )
            citada = not sancoes_citadas or str(s.codigo) in sancoes_citadas
            if s.data_fim and citada:
                eventos.append(
                    Evento(
                        data=s.data_fim,
                        tipo="sancao",
                        titulo=f"Fim da punição no {s.cadastro.upper()}{quem(f)}",
                        fonte="cgu",
                        quem=f.documento,
                    )
                )

    if alerta.regra == "contrato_fora_do_pncp" and ev.get("data_diario"):
        try:
            quando = date.fromisoformat(str(ev["data_diario"])[:10])
        except ValueError:
            quando = None
        if quando:
            eventos.append(
                Evento(
                    data=quando,
                    tipo="diario",
                    titulo="Extrato do contrato no diário oficial",
                    detalhe=(
                        f"Contrato {ev.get('numero') or '?'}, "
                        f"{formatar_reais(float(ev.get('valor') or 0))}."
                    ),
                    fonte="querido_diario",
                    destaque=True,
                    link=str(ev["diario"]) if ev.get("diario") else None,
                )
            )

    if alerta.regra == "socio_doou_a_eleito":
        for d in ev.get("doacoes") or []:
            try:
                quando = date.fromisoformat(str(d.get("data") or "")[:10])
            except ValueError:
                continue
            eventos.append(
                Evento(
                    data=quando,
                    tipo="doacao",
                    titulo=(
                        f"{d.get('socio')} doa {formatar_reais(float(d.get('valor') or 0))} "
                        "à campanha"
                    ),
                    detalhe=(
                        f"Para {d.get('candidato')} ({str(d.get('cargo') or '').lower()}, "
                        f"{d.get('partido')}), eleito em {ev.get('eleicao')}."
                    ),
                    fonte="tse",
                    destaque=True,
                )
            )

    enxuto = len(contratos) > _MAX_EVENTOS_DE_CONTRATO
    for cd in contratos:
        c = cd.contrato
        if not c:
            continue
        if c.data_assinatura:
            eventos.append(
                Evento(
                    data=c.data_assinatura,
                    tipo="contrato",
                    titulo=f"Contrato assinado: {formatar_reais(c.valor_global)}",
                    detalhe=_curto(c.objeto),
                    fonte="pncp",
                    quem=cd.id,
                    destaque=not destaque,
                    link=cd.link,
                )
            )
        if not enxuto and c.data_publicacao and (dias := cd.dias_para_publicar) is not None:
            eventos.append(
                Evento(
                    data=c.data_publicacao,
                    tipo="publicacao",
                    titulo="Contrato publicado no PNCP",
                    detalhe=(
                        "No mesmo dia da assinatura."
                        if dias == 0
                        else f"{dias} dia{'s' if abs(dias) != 1 else ''} depois da assinatura."
                        if dias > 0
                        else f"{-dias} dias antes da data de assinatura informada."
                    ),
                    fonte="pncp",
                    quem=cd.id,
                    link=cd.link,
                )
            )
        for t in cd.termos:
            if not t.data_assinatura:
                continue
            partes = []
            if t.valor_acrescido:
                sinal = "+" if t.valor_acrescido > 0 else "−"
                partes.append(f"{sinal}{formatar_reais(abs(t.valor_acrescido))}")
            if t.vigencia_fim and t.vigencia:
                partes.append(f"vigência até {_data_br(t.vigencia_fim)}")
            motivo, conta = motivos_termo.get(t.sequencial, ("", True))
            acrescimo = conta and "reajuste" not in motivo and "prorroga" not in motivo
            na_conta = ""
            if motivo and "termo" in destaque:
                na_conta = (
                    f" Na conta do radar: {motivo}." if conta else f" Fora da conta: {motivo}."
                )
            eventos.append(
                Evento(
                    data=t.data_assinatura,
                    tipo="termo",
                    titulo=f"{t.tipo or 'Termo'} nº {t.numero or t.sequencial}"
                    + (f": {', '.join(partes)}" if partes else ""),
                    detalhe=(_curto(t.objeto) + na_conta).strip(),
                    fonte="pncp",
                    quem=cd.id,
                    destaque="termo" in destaque and (not motivos_termo or acrescimo),
                    link=cd.link,
                )
            )
        if not enxuto and c.vigencia_fim:
            eventos.append(
                Evento(
                    data=c.vigencia_fim,
                    tipo="vigencia",
                    titulo="Fim da vigência do contrato",
                    fonte="pncp",
                    quem=cd.id,
                    link=cd.link,
                )
            )

    return sorted(eventos, key=lambda e: (e.data, _ORDEM.get(e.tipo, 99), e.titulo))
