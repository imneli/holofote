"""Precisão de cada regra: dos alertas conferidos à mão, quantos se confirmaram.

Um radar que aponta contratos precisa dizer quanto erra. Este módulo cruza os alertas de uma
ou mais análises (salvas com --json) com um arquivo de rótulos, em que uma pessoa registrou o
que encontrou ao conferir cada alerta nos documentos oficiais:

- ``confirmado``: o fato que a regra aponta existe nos documentos (a empresa estava mesmo na
  lista de punidas, o aditivo passou mesmo do limite...). Não quer dizer que houve crime nem
  irregularidade: só que o radar leu certo;
- ``falso_positivo``: o dado ou a interpretação estava errado (cadastro desatualizado, item
  mal classificado, unidade de medida trocada...);
- ``inconclusivo``: não deu para conferir com o que está publicado.

Precisão = confirmados / (confirmados + falsos positivos), com o intervalo de Wilson de 95%.
Os rótulos com dados reais ficam fora do repositório; o projeto publica só os agregados
(veja docs/precisao.md).

Cada alerta ganha um id determinístico (``id_alerta``), calculado do órgão, da regra, dos
fornecedores e dos contratos: rodar a mesma análise de novo, com os mesmos dados, dá os mesmos
ids, e o rótulo continua valendo.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError, field_validator

from holofote.modelos import Alerta, Relatorio, RelatorioRegional
from holofote.radar.novidades import alertas_por_orgao
from holofote.radar.regras import nome_regra

AMOSTRA_MINIMA = 20
"""Abaixo de tantos alertas conferidos (confirmados + falsos positivos), a precisão é frágil."""


class Veredito(StrEnum):
    CONFIRMADO = "confirmado"
    FALSO_POSITIVO = "falso_positivo"
    INCONCLUSIVO = "inconclusivo"


class Rotulo(BaseModel):
    """Uma linha do arquivo de rótulos: o resultado da conferência manual de um alerta."""

    id: str = Field(description="id_alerta do alerta conferido")
    regra: str = Field(default="", description="Regra do alerta (redundante, ajuda a ler)")
    veredito: Veredito
    nota: str = Field(default="", description="O que foi conferido e onde, em uma frase")
    conferido_em: str = Field(default="", description="Data da conferência, AAAA-MM-DD")
    fonte: str = Field(default="", description="Link ou nome da fonte oficial consultada")

    @field_validator("veredito", mode="before")
    @classmethod
    def _normalizar(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower().replace(" ", "_").replace("-", "_")
        return v


def id_alerta(orgao: str, alerta: Alerta) -> str:
    """Id curto e estável de um alerta: o mesmo alerta, com os mesmos dados, dá o mesmo id.

    Entram o órgão, a regra, os fornecedores e os contratos (ordenados, para não depender da
    ordem em que o PNCP devolveu) e, quando houver, a compra de origem e o sócio. O título e
    a descrição não entram: eles trazem valores formatados e percentuais que podem mudar de
    redação entre versões sem que o alerta mude. Sem fornecedor nem contrato, o título é o
    que identifica.
    """
    partes = [
        orgao,
        alerta.regra,
        sorted(alerta.fornecedores),
        sorted(alerta.contratos),
        str(alerta.evidencias.get("compra") or ""),
    ]
    if socio := alerta.evidencias.get("socio"):
        partes.append(f"socio:{socio}")  # socio_recente: um alerta por sócio da empresa
    if not alerta.fornecedores and not alerta.contratos:
        partes.append(alerta.titulo)
    bruto = json.dumps(partes, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()[:16]


@dataclass
class AlertaIdentificado:
    id: str
    orgao: str
    alerta: Alerta


def identificar(relatorios: list[Relatorio | RelatorioRegional]) -> list[AlertaIdentificado]:
    """Todos os alertas das análises, cada um com seu id (repetidos entre análises contam 1)."""
    vistos: dict[str, AlertaIdentificado] = {}
    for rel in relatorios:
        ocorrencias: dict[str, int] = defaultdict(int)
        for orgao, alerta in alertas_por_orgao(rel):
            base = id_alerta(orgao, alerta)
            ocorrencias[base] += 1
            # Dois alertas com a mesma chave no mesmo relatório (raro) ganham sufixo pela
            # ordem; entre análises, a mesma chave é o mesmo alerta e conta uma vez.
            i = base if ocorrencias[base] == 1 else f"{base}-{ocorrencias[base]}"
            vistos.setdefault(i, AlertaIdentificado(i, orgao, alerta))
    return list(vistos.values())


def wilson(sucessos: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """Intervalo de confiança de Wilson para uma proporção (95% com z=1,96).

    Melhor que o intervalo "p ± erro" em amostras pequenas e perto de 0% ou 100%: nunca sai
    de [0, 1] e não vira um ponto quando todos os casos deram certo.
    """
    if total <= 0:
        return None
    if not 0 <= sucessos <= total:
        raise ValueError("sucessos precisa estar entre 0 e o total")
    p = sucessos / total
    z2 = z * z
    centro = (p + z2 / (2 * total)) / (1 + z2 / total)
    margem = z * math.sqrt(p * (1 - p) / total + z2 / (4 * total * total)) / (1 + z2 / total)
    return max(0.0, centro - margem), min(1.0, centro + margem)


# --- rótulos --------------------------------------------------------------------------------


def carregar_rotulos(caminho: str | Path) -> list[Rotulo]:
    """Lê rótulos em JSON Lines (.jsonl) ou CSV (a planilha "para conferir" preenchida).

    No CSV, linhas com o veredito em branco são alertas ainda não conferidos e ficam de fora.
    Se o mesmo id aparecer mais de uma vez, vale a última linha (a conferência mais nova).
    """
    caminho = Path(caminho)
    try:
        texto = caminho.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise ValueError(f"arquivo de rótulos não encontrado: {caminho}") from None
    linhas: list[tuple[int, dict]] = []
    if caminho.suffix.lower() == ".csv":
        for n, linha in enumerate(csv.DictReader(io.StringIO(texto)), start=2):
            if (linha.get("veredito") or "").strip():
                linhas.append((n, linha))
    else:
        for n, linha in enumerate(texto.splitlines(), start=1):
            if not linha.strip() or linha.lstrip().startswith("#"):
                continue
            try:
                linhas.append((n, json.loads(linha)))
            except json.JSONDecodeError as e:
                raise ValueError(f"{caminho}, linha {n}: JSON inválido ({e.msg})") from None
    rotulos: dict[str, Rotulo] = {}
    for n, dados in linhas:
        try:
            r = Rotulo.model_validate({k: v for k, v in dados.items() if k in Rotulo.model_fields})
        except ValidationError:
            vereditos = ", ".join(v.value for v in Veredito)
            raise ValueError(
                f"{caminho}, linha {n}: rótulo inválido (precisa de id e veredito: {vereditos})"
            ) from None
        rotulos[r.id] = r
    return list(rotulos.values())


# --- medição ----------------------------------------------------------------------------------


@dataclass
class PrecisaoRegra:
    regra: str
    alertas: int = 0
    confirmados: int = 0
    falsos_positivos: int = 0
    inconclusivos: int = 0

    @property
    def conferidos(self) -> int:
        return self.confirmados + self.falsos_positivos + self.inconclusivos

    @property
    def avaliados(self) -> int:
        """Conferidos com resposta (confirmados + falsos positivos): a base da precisão."""
        return self.confirmados + self.falsos_positivos

    @property
    def precisao(self) -> float | None:
        return self.confirmados / self.avaliados if self.avaliados else None

    @property
    def intervalo(self) -> tuple[float, float] | None:
        return wilson(self.confirmados, self.avaliados)

    @property
    def amostra_pequena(self) -> bool:
        return self.avaliados < AMOSTRA_MINIMA

    def como_dict(self) -> dict:
        ic = self.intervalo
        return {
            "regra": self.regra,
            "nome": nome_regra(self.regra),
            "alertas": self.alertas,
            "conferidos": self.conferidos,
            "confirmados": self.confirmados,
            "falsos_positivos": self.falsos_positivos,
            "inconclusivos": self.inconclusivos,
            "precisao": None if self.precisao is None else round(self.precisao, 4),
            "ic95": None if ic is None else [round(ic[0], 4), round(ic[1], 4)],
            "amostra_pequena": self.amostra_pequena,
        }


@dataclass
class Medicao:
    regras: list[PrecisaoRegra]
    sem_alerta: list[str] = field(default_factory=list)
    """Ids rotulados que não estão nas análises (ficam fora da conta)."""

    @property
    def total(self) -> PrecisaoRegra:
        t = PrecisaoRegra("total")
        for r in self.regras:
            t.alertas += r.alertas
            t.confirmados += r.confirmados
            t.falsos_positivos += r.falsos_positivos
            t.inconclusivos += r.inconclusivos
        return t


def medir(alertas: list[AlertaIdentificado], rotulos: list[Rotulo]) -> Medicao:
    """Cruza alertas e rótulos e conta, por regra, o que foi conferido e o que se confirmou.

    Só contam os rótulos de alertas presentes nas análises: um rótulo de outra análise não
    entra (fica em ``sem_alerta``), para a precisão sempre se referir aos alertas medidos.
    """
    por_id = {r.id: r for r in rotulos}
    regras: dict[str, PrecisaoRegra] = {}
    for a in alertas:
        linha = regras.setdefault(a.alerta.regra, PrecisaoRegra(a.alerta.regra))
        linha.alertas += 1
        rotulo = por_id.get(a.id)
        if rotulo is None:
            continue
        if rotulo.veredito is Veredito.CONFIRMADO:
            linha.confirmados += 1
        elif rotulo.veredito is Veredito.FALSO_POSITIVO:
            linha.falsos_positivos += 1
        else:
            linha.inconclusivos += 1
    ids = {a.id for a in alertas}
    return Medicao(
        regras=sorted(regras.values(), key=lambda r: (-r.conferidos, -r.alertas, r.regra)),
        sem_alerta=sorted(r.id for r in rotulos if r.id not in ids),
    )


def _pct(x: float | None) -> str:
    return "—" if x is None else f"{x:.0%}"


def _ic(r: PrecisaoRegra) -> str:
    ic = r.intervalo
    return "—" if ic is None else f"{ic[0]:.0%} a {ic[1]:.0%}"


def tabela_texto(m: Medicao) -> str:
    cab = [
        "regra",
        "alertas",
        "conferidos",
        "confirm.",
        "falsos +",
        "inconcl.",
        "precisão",
        "IC 95%",
    ]
    linhas = [cab]
    for r in [*m.regras, m.total]:
        nome = "Total" if r.regra == "total" else nome_regra(r.regra)
        aviso = " *" if r.conferidos and r.amostra_pequena else ""
        linhas.append(
            [
                nome,
                str(r.alertas),
                str(r.conferidos),
                str(r.confirmados),
                str(r.falsos_positivos),
                str(r.inconclusivos),
                _pct(r.precisao) + aviso,
                _ic(r),
            ]
        )
    larguras = [max(len(linha[i]) for linha in linhas) for i in range(len(cab))]
    saida = []
    for n, linha in enumerate(linhas):
        celulas = [linha[0].ljust(larguras[0])] + [
            c.rjust(larguras[i]) for i, c in enumerate(linha[1:], start=1)
        ]
        saida.append("  ".join(celulas).rstrip())
        if n == 0:
            saida.append("  ".join("-" * w for w in larguras))
    return "\n".join(saida)


def tabela_markdown(m: Medicao) -> str:
    """A tabela agregada pronta para docs/precisao.md (só números, nenhum nome)."""
    linhas = [
        "| Regra | Alertas | Conferidos | Confirmados | Falsos positivos | Inconclusivos "
        "| Precisão | IC 95% (Wilson) |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in [*m.regras, m.total]:
        nome = "**Total**" if r.regra == "total" else nome_regra(r.regra)
        aviso = " ⚠️" if r.conferidos and r.amostra_pequena else ""
        linhas.append(
            f"| {nome} | {r.alertas} | {r.conferidos} | {r.confirmados} | {r.falsos_positivos} "
            f"| {r.inconclusivos} | {_pct(r.precisao)}{aviso} | {_ic(r)} |"
        )
    return "\n".join(linhas) + "\n"


# --- planilha para conferir -----------------------------------------------------------------

_FONTE_RECEITA = (
    "https://solucoes.receita.fazenda.gov.br/Servicos/cnpjreva/Cnpjreva_Solicitacao.asp"
)
_FONTE_CMED = "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos"
_FONTE_ANP = "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos"

_CONFERIR: dict[str, tuple[str, list[str]]] = {
    "empresa_punida": (
        "A punição existia, valia na data da assinatura e o CNPJ é o mesmo? Veja início, fim e "
        "abrangência da sanção no Portal da Transparência.",
        [],
    ),
    "aditivo_acima_do_limite": (
        "Some os acréscimos dos termos aditivos no PNCP e compare com o valor inicial "
        "atualizado; reajuste e prorrogação sem acréscimo não contam (art. 125 da 14.133).",
        [],
    ),
    "remedio_acima_do_teto_cmed": (
        "O item é o mesmo medicamento e apresentação da tabela? O preço unitário no PNCP é por "
        "unidade ou por caixa? O teto usado (PMVG/PF) e o ICMS são os certos?",
        [_FONTE_CMED],
    ),
    "combustivel_acima_da_anp": (
        "O preço por litro no item do PNCP passa do maior preço da ANP no estado no mês? O item "
        "é mesmo só combustível (sem serviço junto)?",
        [_FONTE_ANP],
    ),
    "empresa_recente": (
        "A data de abertura no comprovante de CNPJ é mesmo pouco antes do contrato?",
        [_FONTE_RECEITA],
    ),
    "situacao_irregular": (
        "A situação cadastral (baixada, inapta, suspensa) já valia na data do contrato? Veja a "
        "data da situação no comprovante de CNPJ.",
        [_FONTE_RECEITA],
    ),
    "mei_acima_do_limite": (
        "A empresa era MEI no período e os contratos do ano passam do limite de faturamento?",
        [_FONTE_RECEITA],
    ),
    "capital_incompativel": (
        "O capital social no comprovante de CNPJ é o informado e o valor contratado é o do PNCP?",
        [_FONTE_RECEITA],
    ),
    "socio_recente": (
        "A data de entrada do sócio no quadro societário é mesmo pouco antes do contrato?",
        [_FONTE_RECEITA],
    ),
}
_CONFERIR_PADRAO = (
    "Confira nos documentos oficiais se o fato descrito no alerta existe.",
    [],
)

COLUNAS_PLANILHA = [
    "ordem",
    "id",
    "regra",
    "nome_regra",
    "severidade",
    "orgao",
    "titulo",
    "descricao",
    "fornecedores",
    "contratos",
    "links",
    "o_que_conferir",
    "veredito",
    "nota",
    "conferido_em",
    "fonte",
]


def _link_contrato(id_pncp: str) -> str | None:
    try:
        cnpj, _, resto = id_pncp.split("-", 2)
        seq, ano = resto.split("/")
        return f"https://pncp.gov.br/app/contratos/{cnpj}/{ano}/{int(seq)}"
    except ValueError:
        return None


def _link_compra(id_pncp: str) -> str | None:
    try:
        cnpj, _, resto = id_pncp.split("-", 2)
        seq, ano = resto.split("/")
        return f"https://pncp.gov.br/app/editais/{cnpj}/{ano}/{int(seq)}"
    except ValueError:
        return None


def links_oficiais(alerta: Alerta) -> list[str]:
    """Onde conferir o alerta: o contrato e a compra no PNCP e a fonte oficial da regra."""
    links: list[str] = []
    for c in alerta.contratos[:10]:
        if link := _link_contrato(c):
            links.append(link)
    compra = alerta.evidencias.get("compra")
    if isinstance(compra, str) and (link := _link_compra(compra)):
        links.append(link)
    if alerta.regra == "empresa_punida":
        links += [
            f"https://portaldatransparencia.gov.br/sancoes/consulta?cpfCnpj={doc}"
            for doc in alerta.fornecedores
        ]
    links += _CONFERIR.get(alerta.regra, _CONFERIR_PADRAO)[1]
    return list(dict.fromkeys(links))


def _sorteio(semente: int, id_: str) -> str:
    return hashlib.sha256(f"{semente}|{id_}".encode()).hexdigest()


def amostra_para_conferir(
    alertas: list[AlertaIdentificado],
    rotulos: list[Rotulo],
    *,
    semente: int = 2026,
    por_regra: int | None = None,
    regras: list[str] | None = None,
) -> list[tuple[int, AlertaIdentificado]]:
    """Alertas ainda sem rótulo, numa ordem sorteada dentro de cada regra.

    O sorteio é um hash da semente com o id do alerta, então é o mesmo em qualquer máquina,
    não depende da ordem do relatório e não muda quando entram alertas novos: quem conferir os
    N primeiros de cada regra está conferindo uma amostra aleatória, e não os mais graves ou os
    primeiros da lista (o que puxaria a precisão para cima ou para baixo).
    """
    feitos = {r.id for r in rotulos}
    grupos: dict[str, list[AlertaIdentificado]] = defaultdict(list)
    for a in alertas:
        if a.id not in feitos and (not regras or a.alerta.regra in regras):
            grupos[a.alerta.regra].append(a)
    saida: list[tuple[int, AlertaIdentificado]] = []
    for regra in sorted(grupos):
        ordenados = sorted(grupos[regra], key=lambda a: _sorteio(semente, a.id))
        if por_regra is not None:
            ordenados = ordenados[:por_regra]
        saida += list(enumerate(ordenados, start=1))
    return saida


def planilha_para_conferir(amostra: list[tuple[int, AlertaIdentificado]]) -> str:
    """CSV (com BOM, abre direto no Excel) com as colunas de veredito em branco.

    Preenchida, a própria planilha serve de arquivo de rótulos para ``holofote precisao``."""
    saida = io.StringIO()
    escritor = csv.DictWriter(saida, fieldnames=COLUNAS_PLANILHA, lineterminator="\n")
    escritor.writeheader()
    for ordem, a in amostra:
        al = a.alerta
        escritor.writerow(
            {
                "ordem": ordem,
                "id": a.id,
                "regra": al.regra,
                "nome_regra": nome_regra(al.regra),
                "severidade": al.severidade.value,
                "orgao": a.orgao,
                "titulo": al.titulo,
                "descricao": al.descricao,
                "fornecedores": ";".join(al.fornecedores),
                "contratos": ";".join(al.contratos),
                "links": " ".join(links_oficiais(al)),
                "o_que_conferir": _CONFERIR.get(al.regra, _CONFERIR_PADRAO)[0],
                "veredito": "",
                "nota": "",
                "conferido_em": "",
                "fonte": "",
            }
        )
    return "\ufeff" + saida.getvalue()
