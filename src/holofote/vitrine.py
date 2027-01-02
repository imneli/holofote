"""Vitrine pública de um vigia: só números, nenhum nome.

As issues e o relatório completo de um vigia trazem nomes reais de empresas ao lado da
palavra "indício", e por isso ficam num repositório privado. A vitrine é a parte que dá para
mostrar: quantos contratos foram olhados, quantos pontos merecem conferência, de que tipo,
e como isso evoluiu semana a semana. Sem razão social, CNPJ, pessoa ou número de contrato.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from html import escape
from pathlib import Path

from pydantic import BaseModel, Field

from holofote import __version__
from holofote.estilo import BASE, css_fontes
from holofote.modelos import Relatorio, RelatorioRegional, Severidade
from holofote.radar.novidades import alertas_por_orgao
from holofote.radar.regras import nome_regra
from holofote.relatorio_html import _ICONE, _reais_curto
from holofote.util import formatar_reais

O_QUE_PROCURA = {
    "empresa_punida": "Contrato com empresa que cumpria punição que impede contratar",
    "combustivel_acima_da_anp": "Litro de combustível bem acima do preço de bomba da ANP",
    "aditivo_acima_do_limite": "Contrato que cresceu por aditivos além do limite da lei",
    "remedio_acima_do_teto_cmed": "Remédio comprado acima do preço máximo da tabela da CMED",
    "contrato_fora_do_pncp": "Contrato publicado no diário oficial e não encontrado no PNCP",
    "publicacao_atrasada": "Contrato divulgado no PNCP depois do prazo da lei",
    "socio_doou_a_eleito": "Sócio de fornecedor que doou para a campanha de quem governa",
    "contratacao_direta_sem_pncp": "Dispensa ou inexigibilidade paga e não divulgada no PNCP",
    "rede_entre_orgaos": "Grupo de empresas ligadas entre si fornecendo para vários órgãos",
    "socios_em_comum": '"Concorrentes" que são, na verdade, dos mesmos donos',
    "contato_em_comum": "Fornecedores com o mesmo endereço, telefone ou e-mail",
    "fracionamento": "Compras fatiadas para ficar abaixo do limite que exige licitação",
    "mei_acima_do_limite": "MEI recebendo mais que o faturamento anual permitido",
    "situacao_irregular": "Contrato assinado com empresa já fechada ou inapta na Receita",
    "empresa_recente": "Empresa aberta pouco antes de ser contratada",
    "capital_incompativel": "Contratos muito maiores que o capital social da empresa",
    "socio_recente": "Troca de dono pouco antes do contrato",
    "valor_atipico": "Valor muito acima do padrão de compras parecidas",
    "concentracao_fornecedor": "Um fornecedor concentrando a maior parte do gasto",
    "cnae_incompativel": "Empresa vendendo algo fora do próprio ramo",
}


class ResumoPublico(BaseModel):
    """Uma semana do vigia, só em números."""

    data: date = Field(description="Fim do período analisado")
    dias: int
    orgaos: int
    contratos: int
    valor_total: float
    fornecedores: int
    fornecedores_com_indicio: int
    indicios: int
    novos: int | None = None
    por_severidade: dict[str, int]
    por_regra: dict[str, int]


def resumir(rel: Relatorio | RelatorioRegional) -> ResumoPublico:
    if isinstance(rel, Relatorio):
        relatorios = [rel]
    else:
        relatorios = rel.relatorios
    alertas = [a for _, a in alertas_por_orgao(rel)]
    com_indicio = {d for a in alertas for d in a.fornecedores}
    return ResumoPublico(
        data=rel.data_final,
        dias=(rel.data_final - rel.data_inicial).days + 1,
        orgaos=len(relatorios),
        contratos=sum(r.total_contratos for r in relatorios),
        valor_total=sum(r.valor_total for r in relatorios),
        fornecedores=sum(r.fornecedores_pj for r in relatorios),
        fornecedores_com_indicio=len(com_indicio),
        indicios=len(alertas),
        novos=None if rel.novos is None else len(rel.novos),
        por_severidade={s.value: sum(a.severidade == s for a in alertas) for s in Severidade},
        por_regra=dict(Counter(a.regra for a in alertas).most_common()),
    )


def registrar(historico: Path, resumo: ResumoPublico) -> list[ResumoPublico]:
    """Acrescenta a semana ao histórico (JSON Lines); a mesma data é substituída."""
    semanas: dict[date, ResumoPublico] = {}
    if historico.exists():
        for linha in historico.read_text(encoding="utf-8").splitlines():
            if linha.strip():
                r = ResumoPublico.model_validate_json(linha)
                semanas[r.data] = r
    semanas[resumo.data] = resumo
    ordem = [semanas[d] for d in sorted(semanas)]
    historico.parent.mkdir(parents=True, exist_ok=True)
    historico.write_text("".join(r.model_dump_json() + "\n" for r in ordem), encoding="utf-8")
    return ordem


def _n(valor: int) -> str:
    return f"{valor:,}".replace(",", ".")


def _kpis_html(kpis: list[tuple[str, str, bool]]) -> str:
    return "".join(
        f"<div{' class=aponta' if luz else ''}><b>{escape(v)}</b><span>{escape(t)}</span></div>"
        for v, t, luz in kpis
    )


def _secao(titulo: str, corpo: str, nota: str = "") -> str:
    nota = f"<p>{nota}</p>" if nota else ""
    return (
        f'<section class="secao"><div class="rotulo"><h2>{titulo}</h2>{nota}</div>'
        f'<div class="conteudo">{corpo}</div></section>'
    )


def _cabeca(
    tipo: str, manchete: str, kpis: str, ficha: list[tuple[str, str]] = (), lide: str = ""
) -> str:
    itens = "".join(f"<div><dt>{r}</dt><dd>{v}</dd></div>" for r, v in ficha)
    return (
        f'<header class="cabeca"><div class="linha"><a class="marca" '
        f'href="https://github.com/imneli/holofote">{_ICONE}holofote</a>'
        f'<span class="tipo">{tipo}</span></div>'
        + (f'<dl class="ficha">{itens}</dl>' if itens else "")
        + f"<h1>{manchete}</h1>"
        + (f'<p class="lide">{lide}</p>' if lide else "")
        + f'<div class="cifras">{kpis}</div></header>'
    )


def _pagina(titulo: str, descricao: str, corpo: str, css_extra: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{titulo}</title>
<meta name="description" content="{descricao}">
<style>{css_fontes()}{BASE}{_CSS_VITRINE}{css_extra}</style></head><body>
<div class="folha">{corpo}</div>
</body></html>
"""


def _barras_por_regra(r: ResumoPublico) -> str:
    if not r.por_regra:
        return '<p class="expl">Nenhum indício nesta semana.</p>'
    maior = max(r.por_regra.values()) or 1  # contagens zeradas não quebram a página
    linhas = []
    for regra, qtd in r.por_regra.items():
        largura = max(2.0, 100 * qtd / maior)
        dica = escape(O_QUE_PROCURA.get(regra, ""))
        linhas.append(
            f'<div class="barra-regra" title="{escape(nome_regra(regra))}: {qtd}">'
            f'<div class="nome"><b>{escape(nome_regra(regra))}</b><small>{dica}</small></div>'
            f'<div class="trilho"><i style="width:{largura:.1f}%"></i></div>'
            f'<div class="qtd">{_n(qtd)}</div></div>'
        )
    return '<div class="barras">' + "".join(linhas) + "</div>"


SEMANAS_NO_GRAFICO = 26
"""Quantas semanas o gráfico de evolução mostra; as mais antigas ficam só no histórico."""


def _graves(r: ResumoPublico) -> int:
    return r.por_severidade.get("alta", 0)


def _topo(maior: int) -> tuple[int, int]:
    """Topo do eixo e passo das marcas: números redondos (1, 2, 5 x 10^k), umas 4 faixas."""
    bruto = max(maior, 4) / 4
    escala = 10 ** max(len(str(int(bruto))) - 1, 0)
    passo = next(m * escala for m in (1, 2, 5, 10) if m * escala >= bruto)
    return passo * -(-max(maior, 4) // passo), passo


def _rotulos_x(n: int, maximo: int) -> set[int]:
    """Índices das semanas que ganham data no eixo: a primeira, a última e espaçadas entre elas."""
    k = max(1, -(-(n - 1) // max(maximo - 1, 1)))
    idx = list(range(0, n, k))
    if idx[-1] != n - 1:
        if n - 1 - idx[-1] < k * 0.75 and len(idx) > 1:
            idx[-1] = n - 1
        else:
            idx.append(n - 1)
    return set(idx)


def _dica(s: ResumoPublico) -> str:
    novos = "sem semana anterior para comparar" if s.novos is None else f"{_n(s.novos)} novos"
    return (
        f"Semana até {s.data:%d/%m/%Y}: {_n(s.indicios)} pontos para conferir, "
        f"{_n(_graves(s))} graves, {novos}"
    )


_ALTURA_PLANO = 200  # px; o gráfico estica na largura e mantém a altura


def _grafico_evolucao(semanas: list[ResumoPublico]) -> str:
    """Linha dos pontos para conferir e dos graves, no mesmo eixo, semana a semana.

    As marcas ficam num SVG que estica com a largura da página (traço que não escala); os textos
    dos eixos ficam em HTML por cima, para terem sempre o mesmo tamanho no celular e no desktop.
    """
    n = len(semanas)
    topo, passo = _topo(max(s.indicios for s in semanas))

    def x(i: int) -> float:
        return 100 * i / (n - 1)

    def y(v: int) -> float:
        return 100 - 100 * v / topo

    def linha(valores: list[int]) -> str:
        return " ".join(f"{x(i):.2f},{y(v):.2f}" for i, v in enumerate(valores))

    total = [s.indicios for s in semanas]
    graves = [_graves(s) for s in semanas]
    grade, marcas_y = [], []
    for v in range(0, topo + 1, passo):
        grade.append(f'<line class="grade" x1="0" x2="100" y1="{y(v):.2f}" y2="{y(v):.2f}"/>')
        marcas_y.append(f'<span style="top:{y(v):.2f}%">{_n(v)}</span>')
    area = f"0,100 {linha(total)} 100,100"
    faixa = 100 / (n - 1)
    alvos = []
    for i, s in enumerate(semanas):
        x0 = min(max(x(i) - faixa / 2, 0), 100)
        x1 = min(max(x(i) + faixa / 2, 0), 100)
        alvos.append(
            f'<g class="sem"><title>{escape(_dica(s))}</title>'
            f'<rect x="{x0:.2f}" y="0" width="{x1 - x0:.2f}" height="100"/>'
            f'<line class="guia" x1="{x(i):.2f}" x2="{x(i):.2f}" y1="0" y2="100"/></g>'
        )
    largo, estreito = _rotulos_x(n, 13), _rotulos_x(n, 5)
    datas = []
    for i, s in enumerate(semanas):
        if i not in largo and i not in estreito:
            continue
        classe = "" if i in largo and i in estreito else (" so-largo" if i in largo else " so-estr")
        lado = " ini" if i == 0 else " ult" if i == n - 1 else ""
        datas.append(
            f'<span class="d{classe}{lado}" style="left:{x(i):.2f}%">{s.data:%d/%m}</span>'
        )
    # Pontos finais: o valor da última semana na ponta de cada linha. Se os dois ficam colados,
    # só o total ganha rótulo (o dos graves segue na dica e na tabela).
    pontas = [("total", total[-1])]
    if (total[-1] - graves[-1]) * _ALTURA_PLANO / topo >= 16:
        pontas.append(("grave", graves[-1]))
    fim = "".join(
        f'<i class="ponto {c}" style="top:{y(v):.2f}%"></i>'
        f'<span class="valor {c}" style="top:{y(v):.2f}%">{_n(v)}</span>'
        for c, v in pontas
    )
    if len(pontas) == 1:
        fim += f'<i class="ponto grave" style="top:{y(graves[-1]):.2f}%"></i>'
    primeira, ultima = semanas[0], semanas[-1]
    descricao = (
        f"Pontos para conferir por semana, de {primeira.data:%d/%m/%Y} a {ultima.data:%d/%m/%Y}: "
        f"de {_n(primeira.indicios)} para {_n(ultima.indicios)}; graves de "
        f"{_n(_graves(primeira))} para {_n(_graves(ultima))}. Os números de cada semana estão "
        "na tabela logo abaixo."
    )
    return (
        f'<figure class="evol" role="img" aria-label="{escape(descricao)}">'
        f'<div class="eixo-y" aria-hidden="true">{"".join(marcas_y)}</div>'
        '<div class="plano">'
        '<svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">'
        f'{"".join(grade)}<polygon class="area" points="{area}"/>'
        f'<polyline class="linha total" points="{linha(total)}"/>'
        f'<polyline class="linha grave" points="{linha(graves)}"/>'
        f"{''.join(alvos)}</svg>"
        f'<div class="fim" aria-hidden="true">{fim}</div></div>'
        f'<div class="eixo-x" aria-hidden="true">{"".join(datas)}</div></figure>'
    )


def _tabela_semanas(semanas: list[ResumoPublico]) -> str:
    linhas = "".join(
        f'<tr><td>{s.data:%d/%m/%Y}</td><td class="num">{_n(s.indicios)}</td>'
        f'<td class="num">{_n(_graves(s))}</td>'
        f'<td class="num">{"—" if s.novos is None else _n(s.novos)}</td>'
        f'<td class="num">{_n(s.contratos)}</td></tr>'
        for s in reversed(semanas)
    )
    return (
        '<details class="numeros"><summary>Ver os números semana a semana</summary>'
        '<div class="tabela"><table><thead><tr><th>Semana até</th>'
        '<th class="num">Pontos para conferir</th><th class="num">Graves</th>'
        '<th class="num">Novos na semana</th><th class="num">Contratos</th></tr></thead>'
        f"<tbody>{linhas}</tbody></table></div></details>"
    )


def _semanas(historico: list[ResumoPublico]) -> str:
    """Evolução semana a semana: gráfico de linhas, legenda e a tabela com os números."""
    if len(historico) < 2:
        r = historico[-1]
        return (
            '<div class="vazio"><b>A evolução aparece a partir da segunda semana.</b>'
            f"<p>Esta é a primeira análise: {_n(r.indicios)} pontos para conferir, "
            f"{_n(_graves(r))} graves. O vigia roda toda segunda-feira e, a partir da próxima, "
            "este espaço mostra como os números mudam.</p></div>"
        )
    semanas = historico[-SEMANAS_NO_GRAFICO:]
    corte = (
        f'<p class="nota">Últimas {len(semanas)} de {len(historico)} semanas.</p>'
        if len(historico) > len(semanas)
        else ""
    )
    legenda = (
        '<div class="legenda"><span><i class="chave total"></i>Pontos para conferir</span>'
        '<span><i class="chave grave"></i>Graves</span></div>'
    )
    return (
        f'<div class="evolucao">{legenda}{_grafico_evolucao(semanas)}{corte}</div>'
        f"{_tabela_semanas(semanas)}"
    )


def _minilinha(historico: list[ResumoPublico], semanas: int = 12) -> str:
    """Minigráfico dos pontos para conferir nas últimas semanas, para o cartão da entrada."""
    ultimas = historico[-semanas:]
    if len(ultimas) < 2:
        return ""
    larg, alt, m = 104, 36, 5
    topo = max(s.indicios for s in ultimas) or 1
    passo = (larg - 2 * m) / (len(ultimas) - 1)
    pts = [
        (m + i * passo, alt - m - (alt - 2 * m) * s.indicios / topo) for i, s in enumerate(ultimas)
    ]
    xf, yf = pts[-1]
    descricao = (
        f"Pontos para conferir nas últimas {len(ultimas)} semanas: "
        f"de {_n(ultimas[0].indicios)} para {_n(ultimas[-1].indicios)}"
    )
    return (
        f'<div class="tendencia"><svg class="mini" viewBox="0 0 {larg} {alt}" width="{larg}" '
        f'height="{alt}" role="img" '
        f'aria-label="{escape(descricao)}"><title>{escape(descricao)}</title>'
        f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}"/>'
        f'<circle cx="{xf:.1f}" cy="{yf:.1f}" r="4"/></svg>'
        f"<span>últimas {len(ultimas)} semanas</span></div>"
    )


_CSS_VITRINE = """
:root{--serie:#1b4f8f;--grave:#b42318}
@media (prefers-color-scheme:dark){:root{--serie:#8db7f5;--grave:#ff8a7a}}
.barras{display:flex;flex-direction:column;border-top:1px solid var(--fio-forte)}
.barra-regra{display:grid;grid-template-columns:minmax(180px,2fr) 3fr 56px;gap:16px;
align-items:center;padding:12px 0;border-bottom:1px solid var(--fio)}
.barra-regra .nome b{display:block;font-size:15px;font-weight:600}
.barra-regra .nome small{display:block;color:var(--lapis);font-size:13px;line-height:1.4;margin-top:2px}
.trilho{height:8px;background:var(--trilho)}
.trilho i{display:block;height:100%;background:var(--luz)}
.qtd{text-align:right;font-stretch:80%;font-weight:700;font-size:20px;font-variant-numeric:tabular-nums}
@media (max-width:640px){.barra-regra{grid-template-columns:1fr 48px}.trilho{grid-column:1/-1;order:3}}
.evolucao{padding-top:4px}
.evol{position:relative;margin:0;height:236px}
.evol .eixo-y{position:absolute;left:0;top:8px;width:36px;height:200px}
.evol .eixo-y span,.evol .eixo-x .d{position:absolute;font-size:12px;color:var(--lapis);
font-variant-numeric:tabular-nums;white-space:nowrap;line-height:1}
.evol .eixo-y span{right:0;transform:translateY(-50%)}
.evol .plano{position:absolute;left:46px;right:52px;top:8px;height:200px}
.evol svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
.evol .grade{stroke:var(--fio);stroke-width:1;vector-effect:non-scaling-stroke}
.evol .area{fill:var(--serie);opacity:.08}
.evol .linha{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round;
vector-effect:non-scaling-stroke}
.evol .linha.total{stroke:var(--serie)}.evol .linha.grave{stroke:var(--grave)}
.evol .sem rect{fill:transparent}
.evol .guia{stroke:var(--lapis);stroke-width:1;vector-effect:non-scaling-stroke;opacity:0}
.evol .sem:hover .guia{opacity:.7}
.evol .fim{position:absolute;left:100%;top:0;height:100%;pointer-events:none}
.evol .ponto{position:absolute;left:0;width:10px;height:10px;border-radius:50%;
transform:translate(-50%,-50%);box-shadow:0 0 0 2px var(--papel)}
.evol .ponto.total{background:var(--serie)}.evol .ponto.grave{background:var(--grave)}
.evol .valor{position:absolute;left:11px;transform:translateY(-50%);font-weight:700;
font-size:14px;line-height:1;font-variant-numeric:tabular-nums;color:var(--tinta)}
.evol .eixo-x{position:absolute;left:46px;right:52px;top:218px;height:16px}
.evol .eixo-x .d{top:0;transform:translateX(-50%)}
.evol .eixo-x .ini{transform:none}.evol .eixo-x .ult{transform:translateX(-100%)}
.evol .so-estr{display:none}
@media (max-width:640px){.evol .so-largo{display:none}.evol .so-estr{display:block}}
.legenda{display:flex;gap:18px;font-size:14px;color:var(--lapis);margin:0 0 10px}
.legenda i{display:inline-block;margin-right:7px}
.legenda .chave{width:16px;height:3px;vertical-align:4px}
.legenda .chave.total{background:var(--serie)}.legenda .chave.grave{background:var(--grave)}
.nota{color:var(--lapis);font-size:13px;margin:6px 0 0}
.numeros{margin-top:12px;font-size:15px}.numeros .tabela{margin-top:8px}
.vazio b{display:block;font-size:17px}.vazio p{margin:4px 0 0;font:400 17px/1.5 var(--texto);
max-width:64ch}
.tendencia{display:flex;align-items:center;gap:10px;font-size:13px;color:var(--lapis)}
.mini{flex:none;overflow:visible}
.mini polyline{fill:none;stroke:var(--lapis);stroke-width:2;stroke-linejoin:round;
stroke-linecap:round;opacity:.8}
.mini circle{fill:var(--serie);stroke:var(--papel);stroke-width:2}
.passos{counter-reset:p;list-style:none;margin:0;padding:0;display:grid;
grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:20px 28px}
.passos li{counter-increment:p}
.passos li::before{content:counter(p);display:block;font:800 40px/1 var(--sans);font-stretch:75%;
color:var(--marinho);margin-bottom:8px}
.passos b{display:block;font-size:17px;font-weight:650;margin-bottom:4px}
.passos p{margin:0;font:400 16px/1.5 var(--texto)}
.cta{display:inline-block;margin-top:22px;background:#0b1d33;color:#fff;font-weight:650;
padding:12px 20px;border-radius:3px;text-decoration:none}
.cta:hover{background:#15305a}
@media (prefers-color-scheme:dark){.cta{background:var(--luz);color:#0b1d33}}
.conteudo>.expl code,.conteudo code{font:500 14px var(--sans);background:var(--trilho);
padding:1px 6px;border-radius:3px}
"""


def gerar_vitrine(titulo: str, historico: list[ResumoPublico]) -> str:
    """Página HTML autocontida com a semana mais recente e a evolução."""
    r = historico[-1]
    graves = r.por_severidade.get("alta", 0)
    orgaos = "na prefeitura" if r.orgaos == 1 else f"em {r.orgaos} órgãos municipais"
    novos = (
        f"{_n(r.novos)} {'apareceu' if r.novos == 1 else 'apareceram'} nesta semana"
        if r.novos is not None
        else "primeira análise"
    )
    kpis = [
        (_n(r.contratos), f"contratos nos últimos {r.dias} dias", False),
        (_reais_curto(r.valor_total), "em contratos analisados", False),
        (_n(r.indicios), "pontos para conferir", True),
        (_n(graves), "indícios graves", True),
        (
            f"{_n(r.fornecedores_com_indicio)} de {_n(r.fornecedores)}",
            "empresas com algum ponto",
            False,
        ),
    ]
    kpis_html = _kpis_html(kpis)
    ficha = [
        ("Cidade", escape(titulo)),
        ("Contratos", f"publicados {orgaos} no PNCP"),
        ("Semana até", f"{r.data:%d/%m/%Y}"),
        ("Esta semana", novos),
    ]
    corpo = (
        _cabeca(
            "Vigia semanal",
            f"{_n(r.contratos)} contratos de {escape(titulo)}, {_n(r.indicios)} pontos para "
            "conferir",
            kpis_html,
            ficha,
        )
        + _secao(
            "Que tipo de indício aparece",
            _barras_por_regra(r),
            "Cada regra do radar procura um padrão que costuma merecer uma segunda olhada. A "
            "barra mostra quantos casos de cada tipo apareceram nos contratos do período.",
        )
        + _secao(
            "Semana a semana",
            _semanas(historico),
            f"Toda segunda-feira o vigia analisa de novo os últimos {r.dias} dias e compara com "
            "a semana anterior. Só os indícios novos viram alerta.",
        )
        + _secao("Como funciona", _COMO_FUNCIONA)
        + '<p class="aviso">Indício não é prova: cada ponto é um convite para conferir os '
        "documentos originais, e muitos têm explicação perfeitamente legal. Por isso esta página "
        "mostra só números: nomes de empresas e pessoas ficam de fora de propósito.</p>"
        + '<footer class="rodape"><p>Gerado pelo <a href="https://github.com/imneli/holofote">'
        f"Holofote</a> {__version__}, software livre (licença MIT). Total analisado: "
        f"{escape(formatar_reais(r.valor_total))}.</p></footer>"
    )
    return _pagina(
        f"Vigia de {escape(titulo)}: Holofote",
        f"{_n(r.contratos)} contratos públicos de {escape(titulo)} analisados pelo Holofote: "
        f"{_n(r.indicios)} pontos para conferir.",
        corpo,
    )


_COMO_FUNCIONA = (
    "<ol class=passos><li><b>Lê os contratos</b><p>Tudo o que a prefeitura publica no Portal "
    "Nacional de Contratações Públicas (PNCP).</p></li><li><b>Cruza com a Receita</b><p>Data de "
    "abertura, capital, sócios, endereço e situação de cada empresa contratada.</p></li><li><b>"
    "Aponta e explica</b><p>Regras transparentes marcam o que merece conferência e dizem por "
    "quê, com o link de cada contrato.</p></li></ol>"
    '<a class="cta" href="https://github.com/imneli/holofote/blob/main/docs/vigia.md">'
    "Monte o vigia da sua cidade</a>"
)


def carregar_historico(caminho: Path) -> list[ResumoPublico]:
    if not caminho.exists():
        return []
    return [
        ResumoPublico.model_validate(json.loads(linha))
        for linha in caminho.read_text(encoding="utf-8").splitlines()
        if linha.strip()
    ]


def gerar_indice(vigias: list[tuple[str, str, ResumoPublico | list[ResumoPublico]]]) -> str:
    """Página de entrada com um cartão por vigia: (título, link da vitrine, resumo ou histórico).

    Com o histórico inteiro, o cartão ganha um minigráfico das últimas semanas.
    """
    cidades = [(titulo, link, h if isinstance(h, list) else [h]) for titulo, link, h in vigias if h]
    ultimos = [h[-1] for _, _, h in cidades]
    total_contratos = sum(r.contratos for r in ultimos)
    total_valor = sum(r.valor_total for r in ultimos)
    total_indicios = sum(r.indicios for r in ultimos)
    cartoes = "".join(
        f'<a class="vigia" href="{escape(link)}"><span class="cidade">{escape(titulo)}</span>'
        f'<span class="pts"><b>{_n(h[-1].indicios)}</b> pontos para conferir</span>'
        f"{_minilinha(h)}"
        f'<span class="valor">{_n(h[-1].contratos)} contratos, '
        f"{escape(_reais_curto(h[-1].valor_total))}, {_n(_graves(h[-1]))} graves. Semana até "
        f"{h[-1].data:%d/%m/%Y}.</span></a>"
        for titulo, link, h in cidades
    )
    kpis_html = _kpis_html(
        [
            (_n(len(cidades)), "cidades vigiadas toda semana", False),
            (_n(total_contratos), "contratos analisados", False),
            (_reais_curto(total_valor), "em contratos públicos", False),
            (_n(total_indicios), "pontos para conferir", True),
        ]
    )
    corpo = (
        _cabeca(
            "Vigias de contratos públicos",
            "Um robô lê os contratos da sua prefeitura toda semana e avisa o que merece "
            "conferência",
            kpis_html,
            lide="Open source e gratuito: cruza o Portal Nacional de Contratações Públicas com a "
            "Receita Federal e explica cada indício.",
        )
        + _secao(
            "Cidades vigiadas",
            f'<div class="vigias">{cartoes}</div>',
            "Cada vigia roda sozinho toda segunda-feira. As vitrines mostram só números: nomes de "
            "empresas e pessoas ficam de fora de propósito.",
        )
        + _secao(
            "Vigie a sua cidade",
            '<p class="expl">Leva 5 minutos e não custa nada: um arquivo num repositório do '
            "GitHub, e o vigia passa a abrir uma issue para você sempre que aparecer um indício "
            'novo.</p><a class="cta" href="https://github.com/imneli/holofote/blob/main/docs/'
            'vigia.md">Monte o vigia da sua cidade</a><p class="expl" style="margin-top:20px">'
            "Ou experimente agora, sem instalar nada: <code>uvx holofote demo --html demo.html"
            "</code></p>",
        )
        + '<p class="aviso">Indício não é prova: cada ponto é um convite para conferir os '
        "documentos originais, e muitos têm explicação perfeitamente legal.</p>"
        + '<footer class="rodape"><p><a href="https://github.com/imneli/holofote">Holofote</a> '
        f"{__version__}, software livre (licença MIT), com dados do PNCP e da Receita Federal "
        "(via BrasilAPI).</p></footer>"
    )
    return _pagina(
        "Holofote: vigias de contratos públicos",
        "Robôs open source que leem os contratos das prefeituras toda semana e apontam o que "
        "merece conferência.",
        corpo,
        _CSS_INDICE,
    )


_CSS_INDICE = """
h1{font-size:clamp(38px,5.6vw,68px);max-width:17ch}
.vigias{border-top:1px solid var(--fio-forte)}
.vigia{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) auto;
grid-template-areas:"cidade pts mini" "cidade valor mini";gap:2px 24px;align-items:center;
padding:16px 0;border-bottom:1px solid var(--fio);color:inherit;text-decoration:none}
.vigia .cidade{grid-area:cidade;font-stretch:85%;font-weight:700;font-size:24px;line-height:1.15;
color:var(--link);text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:.15em}
.vigia:hover .cidade{text-decoration-thickness:2px}
.vigia .pts{grid-area:pts;font-size:15px}
.vigia .pts b{font-stretch:80%;font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}
.vigia .valor{grid-area:valor;color:var(--lapis);font-size:14px}
.vigia .tendencia{grid-area:mini}
@media (max-width:700px){.vigia{grid-template-columns:1fr;grid-template-areas:"cidade" "pts"
"valor" "mini"}}
"""
