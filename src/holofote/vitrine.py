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
from holofote.modelos import Relatorio, RelatorioRegional, Severidade
from holofote.radar.novidades import alertas_por_orgao
from holofote.radar.regras import nome_regra
from holofote.relatorio_html import _CSS, _ICONE, _reais_curto
from holofote.util import formatar_reais

O_QUE_PROCURA = {
    "empresa_punida": "Contrato com empresa que cumpria punição que impede contratar",
    "aditivo_acima_do_limite": "Contrato que cresceu por aditivos além do limite da lei",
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
        f'<div class="kpi{" luz" if luz else ""}"><b>{escape(v)}</b><span>{escape(t)}</span></div>'
        for v, t, luz in kpis
    )


def _barras_por_regra(r: ResumoPublico) -> str:
    if not r.por_regra:
        return '<p class="expl">Nenhum indício nesta semana.</p>'
    maior = max(r.por_regra.values())
    linhas = []
    for regra, qtd in r.por_regra.items():
        largura = max(2.0, 100 * qtd / maior)
        dica = escape(O_QUE_PROCURA.get(regra, ""))
        linhas.append(
            f'<div class="linha" title="{escape(nome_regra(regra))}: {qtd}">'
            f'<div class="rotulo"><b>{escape(nome_regra(regra))}</b><small>{dica}</small></div>'
            f'<div class="trilho"><i style="width:{largura:.1f}%"></i></div>'
            f'<div class="qtd">{_n(qtd)}</div></div>'
        )
    return '<div class="barras">' + "".join(linhas) + "</div>"


def _semanas(historico: list[ResumoPublico]) -> str:
    """Barras empilhadas por semana: indícios já conhecidos + novos."""
    if len(historico) < 2:
        return (
            '<p class="expl">O gráfico semana a semana aparece a partir da segunda análise. '
            "O vigia roda toda segunda-feira.</p>"
        )
    semanas = historico[-26:]
    larg, alt, base = 640, 200, 170
    maior = max(s.indicios for s in semanas) or 1
    passo = larg / len(semanas)
    barra = min(36.0, passo - 6)
    partes = []
    for i, s in enumerate(semanas):
        x = i * passo + (passo - barra) / 2
        novos = s.indicios if s.novos is None else s.novos
        conhecidos = s.indicios - novos
        h_total = (base - 10) * s.indicios / maior
        h_novos = (base - 10) * novos / maior
        dica = f"{s.data:%d/%m/%Y}: {s.indicios} indícios, {novos} novos"
        partes.append(f"<g><title>{escape(dica)}</title>")
        if conhecidos:
            partes.append(
                f'<rect class="conhecido" x="{x:.1f}" y="{base - h_total:.1f}" '
                f'width="{barra:.1f}" height="{max(h_total - h_novos - 2, 0):.1f}" rx="3"/>'
            )
        if novos:
            partes.append(
                f'<rect class="novo" x="{x:.1f}" y="{base - h_novos:.1f}" width="{barra:.1f}" '
                f'height="{h_novos:.1f}" rx="3"/>'
            )
        partes.append(
            f'<text x="{x + barra / 2:.1f}" y="{base + 18}" text-anchor="middle">'
            f"{s.data:%d/%m}</text></g>"
        )
    eixo = f'<line x1="0" x2="{larg}" y1="{base}" y2="{base}" class="eixo"/>'
    legenda = (
        '<div class="legenda"><span><i class="novo"></i>Novos na semana</span>'
        '<span><i class="conhecido"></i>Já conhecidos</span></div>'
    )
    return (
        f'{legenda}<svg class="semanas" viewBox="0 0 {larg} {alt}" role="img" '
        f'aria-label="Indícios por semana">{eixo}{"".join(partes)}</svg>'
    )


_CSS_VITRINE = """
.barras{display:flex;flex-direction:column;gap:14px;background:var(--cartao);
border:1px solid var(--borda);border-radius:14px;padding:20px}
.linha{display:grid;grid-template-columns:minmax(180px,2fr) 3fr 56px;gap:14px;align-items:center}
.rotulo b{display:block;font-size:15px}.rotulo small{color:var(--suave);font-size:13px}
.trilho{height:10px;background:var(--trilho);border-radius:99px;overflow:hidden}
.trilho i{display:block;height:100%;background:var(--luz);border-radius:4px}
.qtd{text-align:right;font-weight:700;font-variant-numeric:tabular-nums}
@media (max-width:640px){.linha{grid-template-columns:1fr 48px}.trilho{grid-column:1/-1;order:3}}
.semanas{width:100%;height:260px;background:var(--cartao);border:1px solid var(--borda);
border-radius:14px;padding:12px}
.semanas text{font-size:11px;fill:var(--suave)}.semanas .eixo{stroke:var(--borda)}
@media (max-width:640px){.semanas{height:auto}}
.semanas .novo,.legenda .novo{fill:var(--luz);background:var(--luz)}
.semanas .conhecido,.legenda .conhecido{fill:var(--suave);background:var(--suave);opacity:.45}
.legenda{display:flex;gap:18px;font-size:14px;color:var(--suave);margin:0 0 10px}
.legenda i{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;
vertical-align:-1px}
.passos{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}
.passo{background:var(--cartao);border:1px solid var(--borda);border-radius:14px;padding:18px}
.passo b{display:block;font-size:17px;margin-bottom:4px}.passo p{margin:0;color:var(--suave)}
.cta{display:inline-block;margin-top:18px;background:var(--luz);color:#0b1d33;font-weight:700;
padding:12px 20px;border-radius:10px;text-decoration:none}
.aviso{background:var(--cartao);border:1px solid var(--borda);border-left:4px solid var(--luz);
border-radius:10px;padding:14px 18px;color:var(--suave)}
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
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vigia de {escape(titulo)} · Holofote</title>
<meta name="description" content="{_n(r.contratos)} contratos públicos de {escape(titulo)} \
analisados pelo Holofote: {_n(r.indicios)} pontos para conferir.">
<style>{_CSS}{_CSS_VITRINE}</style></head><body>
<header class="topo faixa"><div class="miolo">
<div class="marca">{_ICONE}<span>Holofote <small>· vigia de {escape(titulo)}</small></span></div>
<h1>{_n(r.contratos)} contratos de {escape(titulo)} olhados de perto. \
<em>{_n(r.indicios)} pontos merecem conferência.</em></h1>
<p class="sub">Contratos publicados {orgaos} no PNCP até {r.data:%d/%m/%Y} · {novos}.</p>
<div class="kpis">{kpis_html}</div>
</div></header>
<main class="faixa"><div class="miolo">
<section><h2>Que tipo de indício aparece</h2>
<p class="expl">Cada regra do radar procura um padrão que costuma merecer uma segunda olhada. \
A barra mostra quantos casos de cada tipo apareceram nos contratos do período.</p>
{_barras_por_regra(r)}</section>
<section><h2>Semana a semana</h2>
<p class="expl">Toda segunda-feira o vigia analisa de novo os últimos {r.dias} dias e \
compara com a semana anterior. Só os indícios novos viram alerta.</p>
{_semanas(historico)}</section>
<section><h2>Como funciona</h2><div class="passos">
<div class="passo"><b>1. Lê os contratos</b><p>Tudo o que a prefeitura publica no Portal \
Nacional de Contratações Públicas (PNCP).</p></div>
<div class="passo"><b>2. Cruza com a Receita</b><p>Data de abertura, capital, sócios, \
endereço e situação de cada empresa contratada.</p></div>
<div class="passo"><b>3. Aponta e explica</b><p>Regras transparentes marcam o que merece \
conferência e dizem por quê, com o link de cada contrato.</p></div>
</div>
<a class="cta" href="https://github.com/imneli/holofote/blob/main/docs/vigia.md">\
Monte o vigia da sua cidade em 5 minutos →</a></section>
<section><p class="aviso">Indício não é prova: cada ponto é um convite para conferir os \
documentos originais, e muitos têm explicação perfeitamente legal. Por isso esta página \
mostra só números: nomes de empresas e pessoas ficam de fora de propósito.</p></section>
</div></main>
<footer class="faixa"><div class="miolo"><small>Gerado pelo \
<a href="https://github.com/imneli/holofote">Holofote</a> {__version__}, open source (MIT). \
Total analisado: {escape(formatar_reais(r.valor_total))}.</small></div></footer>
</body></html>
"""


def carregar_historico(caminho: Path) -> list[ResumoPublico]:
    if not caminho.exists():
        return []
    return [
        ResumoPublico.model_validate(json.loads(linha))
        for linha in caminho.read_text(encoding="utf-8").splitlines()
        if linha.strip()
    ]


def gerar_indice(vigias: list[tuple[str, str, ResumoPublico]]) -> str:
    """Página de entrada com um cartão por vigia: (título, link da vitrine, resumo)."""
    total_contratos = sum(r.contratos for _, _, r in vigias)
    total_valor = sum(r.valor_total for _, _, r in vigias)
    total_indicios = sum(r.indicios for _, _, r in vigias)
    cartoes = "".join(
        f'<a class="destaque vigia" href="{escape(link)}">'
        f'<span class="pos">Vigia semanal · até {r.data:%d/%m/%Y}</span>'
        f"<h3>{escape(titulo)}</h3>"
        f'<div class="pts"><b>{_n(r.indicios)}</b><span>pontos para conferir</span></div>'
        f'<span class="valor">{_n(r.contratos)} contratos · {escape(_reais_curto(r.valor_total))}'
        f" · {_n(r.por_severidade.get('alta', 0))} graves</span>"
        f'<span class="ver">Ver a vitrine →</span></a>'
        for titulo, link, r in vigias
    )
    kpis_html = _kpis_html(
        [
            (_n(len(vigias)), "cidades vigiadas toda semana", False),
            (_n(total_contratos), "contratos analisados", False),
            (_reais_curto(total_valor), "em contratos públicos", False),
            (_n(total_indicios), "pontos para conferir", True),
        ]
    )
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Holofote · vigias de contratos públicos</title>
<meta name="description" content="Robôs open source que leem os contratos das prefeituras \
toda semana e apontam o que merece conferência.">
<style>{_CSS}{_CSS_VITRINE}
.vigia{{text-decoration:none;color:inherit;transition:border-color .15s}}
.vigia:hover{{border-color:var(--luz)}}.vigia .ver{{color:var(--link);font-weight:600}}
</style></head><body>
<header class="topo faixa"><div class="miolo">
<div class="marca">{_ICONE}<span>Holofote <small>· radar de contratos públicos</small></span></div>
<h1>Um robô lê os contratos da sua prefeitura toda semana. \
<em>E avisa o que merece conferência.</em></h1>
<p class="sub">Open source e gratuito: cruza o Portal Nacional de Contratações Públicas com \
a Receita Federal e explica cada indício.</p>
<div class="kpis">{kpis_html}</div>
</div></header>
<main class="faixa"><div class="miolo">
<section><h2>Cidades vigiadas</h2>
<p class="expl">Cada vigia roda sozinho toda segunda-feira. As vitrines mostram só números: \
nomes de empresas e pessoas ficam de fora de propósito.</p>
<div class="destaques">{cartoes}</div></section>
<section><h2>Vigie a sua cidade</h2>
<p class="expl">Leva 5 minutos e não custa nada: um arquivo num repositório do GitHub, e o \
vigia passa a abrir uma issue para você sempre que aparecer um indício novo.</p>
<a class="cta" href="https://github.com/imneli/holofote/blob/main/docs/vigia.md">\
Monte o vigia da sua cidade →</a>
<p class="expl" style="margin-top:14px">Ou experimente agora, sem instalar nada: \
<code>uvx holofote demo --html demo.html</code></p></section>
<section><p class="aviso">Indício não é prova: cada ponto é um convite para conferir os \
documentos originais, e muitos têm explicação perfeitamente legal.</p></section>
</div></main>
<footer class="faixa"><div class="miolo"><small>
<a href="https://github.com/imneli/holofote">Holofote</a> {__version__} · open source (MIT) · \
dados: PNCP e Receita Federal (via BrasilAPI).</small></div></footer>
</body></html>
"""
