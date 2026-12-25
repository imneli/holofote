"""Gera um relatório HTML autocontido (um arquivo só, sem dependências) a partir de um Relatorio.

Pensado para jornalistas, conselheiros e cidadãos: dá para abrir no navegador,
anexar num e-mail, imprimir ou publicar. Cada alerta leva ao contrato original no PNCP.
O relatório funciona sem JavaScript; o script só acrescenta os filtros.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from holofote.explicacao import FONTES, explicar_alerta, numeros, oficial
from holofote.modelos import (
    Alerta,
    Grafo,
    GrupoRegional,
    Relatorio,
    RelatorioRegional,
    aviso_limite_contratos,
)
from holofote.radar.aditivos import aviso_termos
from holofote.radar.regras import nome_regra
from holofote.util import formatar_reais

_ROTULO = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}

_CSS = """
:root{--marca:#0b1d33;--luz:#f5b301;--fundo:#f4f6f9;--cartao:#fff;--tinta:#16212d;
--suave:#5b6b7c;--borda:#e1e6ec;--trilho:#eaeef3;--link:#1f5fa8;
--alta:#c62828;--alta-f:#fdecea;--media:#b45309;--media-f:#fff3e0;--baixa:#6b7380;--baixa-f:#eef1f4;
color-scheme:light}
@media (prefers-color-scheme:dark){:root{--fundo:#0d1622;--cartao:#152233;--tinta:#e6edf5;
--suave:#9aabbd;--borda:#24364b;--trilho:#203247;--link:#8cc4ff;--alta:#ff8a80;--alta-f:#3a1c22;
--media:#ffb74d;--media-f:#3a2a14;--baixa:#a7b1bd;--baixa-f:#1f2c3c;color-scheme:dark}}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--fundo);color:var(--tinta);
font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
a{color:var(--link)}
.faixa{padding:clamp(24px,4vw,48px) max(5vw,16px)}
.miolo{max-width:1180px;margin:0 auto}
.topo{background:var(--marca);color:#fff;
background-image:radial-gradient(ellipse at 88% -20%,rgba(245,179,1,.28),transparent 55%)}
.marca{display:flex;align-items:center;gap:10px;font-weight:700;font-size:18px}
.marca svg{width:34px;height:34px;flex:none}
.marca small{font-weight:400;color:#9fb0c3;font-size:14px}
.topo h1{font-size:clamp(28px,4.4vw,46px);line-height:1.08;margin:28px 0 10px;max-width:24ch}
.topo h1 em{font-style:normal;color:var(--luz)}
.topo .sub{color:#c9d4e0;margin:0}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:1px;
margin-top:32px;background:rgba(255,255,255,.12);border-radius:14px;overflow:hidden}
.kpi{background:var(--marca);padding:16px 18px}
.kpi b{display:block;font-size:clamp(22px,2.6vw,30px);line-height:1.15}
.kpi span{color:#9fb0c3;font-size:14px}
.kpi.luz b{color:var(--luz)}
h2{font-size:clamp(22px,2.6vw,28px);line-height:1.15;margin:0 0 6px}
section{margin-top:clamp(32px,5vw,56px)}
main .miolo>:first-child{margin-top:0}
.expl{color:var(--suave);margin:0 0 18px;max-width:70ch}
.destaques{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:14px}
.destaque{background:var(--cartao);border:1px solid var(--borda);border-radius:14px;padding:18px;
display:flex;flex-direction:column;gap:10px}
.destaque .pos{font-size:13px;color:var(--suave)}
.destaque h3{margin:0;font-size:18px;line-height:1.25;overflow-wrap:anywhere}
.destaque .doc{color:var(--suave);font-size:13px}
.destaque .pts{display:flex;align-items:baseline;gap:8px}
.destaque .pts b{font-size:34px;line-height:1;color:var(--marca)}
@media (prefers-color-scheme:dark){.destaque .pts b{color:var(--luz)}}
.destaque .pts span{color:var(--suave);font-size:14px}
.destaque .valor{margin-top:auto;font-size:14px;color:var(--suave)}
.barra{height:8px;background:var(--trilho);border-radius:99px;overflow:hidden}
.barra i{display:block;height:100%;background:var(--luz);border-radius:99px}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{font-size:13px;padding:2px 10px;border-radius:99px;background:var(--baixa-f);color:var(--tinta);
white-space:nowrap}
.sev{font-weight:600}
.sev.alta{background:var(--alta-f);color:var(--alta)}
.sev.media{background:var(--media-f);color:var(--media)}
.sev.baixa{background:var(--baixa-f);color:var(--baixa)}
.tabela{overflow-x:auto;background:var(--cartao);border:1px solid var(--borda);border-radius:14px}
table{width:100%;border-collapse:collapse;font-size:15px}
th,td{text-align:left;padding:12px 14px;border-bottom:1px solid var(--borda);vertical-align:top}
tr:last-child td{border-bottom:0}
th{font-size:13px;color:var(--suave);font-weight:600}
td small{color:var(--suave)}
td.num{text-align:right;white-space:nowrap}
td.risco{min-width:140px}
td.risco b{display:block;margin-bottom:4px}
.filtros{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:16px}
.filtros button,.filtros select{font:inherit;font-size:15px;min-height:44px;padding:0 16px;
border-radius:99px;border:1px solid var(--borda);background:var(--cartao);color:var(--tinta);
cursor:pointer}
.filtros button[aria-pressed=true]{background:var(--marca);color:#fff;border-color:var(--marca)}
@media (prefers-color-scheme:dark){.filtros button[aria-pressed=true]{background:var(--luz);
color:#0b1d33;border-color:var(--luz)}}
.filtros :focus-visible{outline:3px solid var(--luz);outline-offset:2px}
.filtros .conta{color:var(--suave);font-size:14px;margin-left:auto}
.alerta{background:var(--cartao);border:1px solid var(--borda);border-radius:14px;
padding:16px 18px;margin-bottom:12px;display:grid;grid-template-columns:6px 1fr;gap:0 16px}
.alerta::before{content:"";grid-row:1/span 9;border-radius:99px;background:var(--baixa)}
.alerta.alta::before{background:var(--alta)}.alerta.media::before{background:var(--media)}
.alerta h3{margin:8px 0 4px;font-size:17px;line-height:1.3}
.alerta p{margin:0 0 6px;color:var(--suave);max-width:80ch}
.alerta details{font-size:14px}
.alerta summary{cursor:pointer;color:var(--link);min-height:32px;display:flex;align-items:center}
.alerta:target{outline:3px solid var(--luz);outline-offset:2px}
.alerta .num{color:var(--suave);font-size:13px;text-decoration:none;margin-left:auto;
align-self:center}
.como>div{border-left:3px solid var(--borda);padding:2px 0 4px 14px;margin:4px 0 8px}
.como h4{font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:var(--suave);
margin:12px 0 4px}
.como h4:first-child{margin-top:4px}
.como ul{margin:0;padding-left:20px}.como li{margin:2px 0;max-width:80ch}
.como p{color:var(--tinta)}
.como code{font-size:13px;background:var(--trilho);padding:2px 6px;border-radius:6px;
overflow-wrap:anywhere}
.contratos{display:flex;flex-wrap:wrap;gap:6px 14px;padding:4px 0}
.contratos a{font-size:13px;font-variant-numeric:tabular-nums}
.oculto{display:none}
.aviso{background:var(--media-f);border:1px solid var(--borda);border-radius:14px;padding:14px 18px;
font-size:15px;margin-top:20px}
.aviso.final{margin-top:clamp(32px,5vw,56px)}
.legenda{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:14px;color:var(--suave);margin-bottom:10px}
.legenda i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;
vertical-align:-1px}
.grafo{background:#fff;border:1px solid var(--borda);border-radius:14px;overflow:auto}
.grafo svg{display:block;height:auto}
.grafo .arestas line{stroke:#c5d0dc;stroke-width:1.6}
.grafo .forn{stroke:#0b1d33;stroke-width:1.5}
.grafo text{text-anchor:middle;font-family:inherit;paint-order:stroke;stroke:#fff;
stroke-width:4px;stroke-linejoin:round}
.grafo .lf{font-size:12px;font-weight:600;fill:#1c2733}
.grafo .ll{font-size:11px;fill:#5b6b7c}
.grafo .pts{font-size:11px;font-weight:700;fill:#0b1d33;stroke:none}
.orgao{background:var(--cartao);border:1px solid var(--borda);border-radius:14px;margin-bottom:10px}
.orgao>summary{cursor:pointer;padding:14px 18px;font-weight:600;display:flex;flex-wrap:wrap;
gap:4px 12px;align-items:center;min-height:44px}
.orgao>summary small{color:var(--suave);font-weight:400}
.orgao>div{padding:0 14px 4px}
.orgao .alerta{border-color:var(--borda)}
.vazio{color:var(--suave)}
.grupo{background:var(--cartao);border:1px solid var(--borda);border-radius:14px;padding:18px;
margin-bottom:14px}
.grupo h3{margin:10px 0 4px;font-size:19px;line-height:1.3}
.grupo .lig{color:var(--suave);margin:0 0 14px}
.grupo .tabela{border-radius:10px}
.matriz th{white-space:nowrap}
.matriz td.num,.matriz th.num{text-align:right}
.matriz .disp{background:var(--media-f)}
.matriz th.disp{color:var(--media)}
.matriz td.vz{color:var(--suave);text-align:right}
.matriz td:first-child{min-width:190px}
.matriz tfoot td{font-weight:600}
.nota{font-size:14px;color:var(--suave);margin:10px 0 0}
footer{color:var(--suave);font-size:13px;padding:32px max(5vw,16px);text-align:center}
@media (max-width:640px){table{font-size:14px}.stack thead{display:none}
.stack tr{display:grid;padding:10px 0;border-bottom:1px solid var(--borda)}
.stack td{display:flow-root;border:0;padding:3px 14px 3px 8.5em;text-align:left}
.stack td::before{content:attr(data-l);float:left;width:7.5em;margin-left:-7.5em;color:var(--suave);
font-size:13px}.stack td.num{text-align:left}}
@media print{body{background:#fff}.topo{background:#0b1d33!important;-webkit-print-color-adjust:exact;
print-color-adjust:exact}.filtros{display:none}.oculto{display:flex}.alerta,.destaque,.orgao{
break-inside:avoid}.grafo{overflow:visible}.grafo svg{width:100%!important}a{color:inherit}}
@media (prefers-reduced-motion:no-preference){.barra i{transition:width .3s}}
"""

_ICONE = (
    '<svg viewBox="0 0 128 128" aria-hidden="true"><rect width="128" height="128" rx="28" '
    'fill="#132a47"/><path d="M42 80L27 113M42 80L57 113M42 80V113" stroke="#9fb0c3" '
    'stroke-width="5" stroke-linecap="round"/><g transform="translate(42 80) rotate(-38)">'
    '<polygon points="16,-15 112,-44 112,44 16,15" fill="#f5b301" opacity=".55"/>'
    '<rect x="-18" y="-16" width="32" height="32" rx="7" fill="#e8edf3"/>'
    '<ellipse cx="14" cy="0" rx="5" ry="16" fill="#ffe08a"/>'
    '<path d="M74-11L77.5-3.5L85 0L77.5 3.5L74 11L70.5 3.5L63 0L70.5-3.5Z" fill="#fff"/></g></svg>'
)

# Filtros por severidade e por regra. Sem JS, tudo aparece; com JS, dá para filtrar.
_SCRIPT = """<script>{
const cards=[...document.querySelectorAll('.alerta[data-sev]')];
const conta=document.getElementById('conta');
const sel=document.getElementById('f-regra');
let sev='todas';
function aplicar(){let n=0;for(const c of cards){const ok=(sev==='todas'||c.dataset.sev===sev)&&
(!sel||!sel.value||c.dataset.regra===sel.value);c.classList.toggle('oculto',!ok);if(ok)n++}
for(const d of document.querySelectorAll('.orgao')){const v=d.querySelectorAll('.alerta:not(.oculto)')
.length;const s=d.querySelector('[data-vis]');if(s)s.textContent=v}
if(conta)conta.textContent=n+(n===1?' alerta':' alertas')}
for(const b of document.querySelectorAll('[data-filtro]'))b.addEventListener('click',()=>{
sev=b.dataset.filtro;for(const o of document.querySelectorAll('[data-filtro]'))
o.setAttribute('aria-pressed',o===b);aplicar()});
if(sel)sel.addEventListener('change',aplicar);
document.getElementById('filtros')?.removeAttribute('hidden');aplicar();
function abrir(){const a=location.hash&&document.getElementById(location.hash.slice(1));if(!a)return;
let p=a.parentElement;while(p){if(p.tagName==='DETAILS')p.open=true;p=p.parentElement}
a.classList.remove('oculto');a.scrollIntoView()}
addEventListener('hashchange',abrir);abrir();
}</script>
<script>new MutationObserver(()=>{for(const c of document.querySelectorAll('.stack td:not([data-l])'))
{let i=0,p=c;while(p=p.previousElementSibling)i+=p.colSpan;
c.dataset.l=c.closest('table').rows[0].cells[i]?.textContent||''}}).observe(document,
{childList:true,subtree:true})</script>"""


def _link_contrato(id_pncp: str) -> str:
    """'CNPJ-2-SEQUENCIAL/ANO' -> URL pública do contrato no PNCP."""
    try:
        cnpj, _, resto = id_pncp.split("-", 2)
        seq, ano = resto.split("/")
        return f"https://pncp.gov.br/app/contratos/{cnpj}/{ano}/{int(seq)}"
    except ValueError:
        return "https://pncp.gov.br"


_COR = {
    "socio": "#2f6fdb",
    "endereço": "#12946b",
    "telefone": "#7c4dcc",
    "e-mail": "#c2418f",
}
_LEGENDA = [
    ("órgão público", "#0b1d33", "orgao"),
    ("fornecedor com indícios", "#f5b301", "fornecedor-indicio"),
    ("fornecedor", "#9fb0c3", "fornecedor"),
    ("sócio", _COR["socio"], "socio"),
    ("endereço", _COR["endereço"], "endereço"),
    ("telefone", _COR["telefone"], "telefone"),
    ("e-mail", _COR["e-mail"], "e-mail"),
]


def _curto(texto: str, n: int = 30) -> str:
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def _numero(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _reais_curto(valor: float) -> str:
    """R$ 149.035.620,31 -> 'R$ 149,0 mi': cabe num cartão; o valor exato fica no title."""
    for limite, sufixo in ((1e9, "bi"), (1e6, "mi")):
        if abs(valor) >= limite:
            return f"R$ {valor / limite:.1f} {sufixo}".replace(".", ",")
    return formatar_reais(valor)


def _nome_orgao(nome: str) -> str:
    """'MUNICIPIO DE MONTE CARMELO' -> 'Monte Carmelo' (para caber em etiquetas)."""
    for prefixo in ("MUNICIPIO DE ", "MUNICÍPIO DE ", "PREFEITURA MUNICIPAL DE "):
        if nome.upper().startswith(prefixo):
            nome = nome[len(prefixo) :]
            break
    minusculas = {"de", "da", "do", "das", "dos", "e"}
    return " ".join(
        p.lower() if p.lower() in minusculas and i else p.capitalize()
        for i, p in enumerate(nome.split())
    )


def svg_grafo(grafo: Grafo) -> str:
    """Desenha o grafo (layout já calculado) como SVG estático."""
    if grafo.vazio:
        return ""
    pos = {n.id: n for n in grafo.nos}
    linhas = "".join(
        f'<line x1="{pos[a.origem].x}" y1="{pos[a.origem].y}" '
        f'x2="{pos[a.destino].x}" y2="{pos[a.destino].y}"/>'
        for a in grafo.arestas
    )
    nos = []
    for n in grafo.nos:
        titulo = f"<title>{escape(n.rotulo)}</title>"
        x, y = n.x, n.y
        if n.tipo == "fornecedor":
            r = 9 + min(n.pontos, 20) * 0.6
            cor = "#f5b301" if n.pontos else "#9fb0c3"
            forma = f'<circle cx="{x}" cy="{y}" r="{r:.1f}" fill="{cor}" class="forn"/>'
            texto = (
                f'<text x="{x}" y="{y + r + 14:.1f}" class="lf">{escape(_curto(n.rotulo))}</text>'
            )
            if n.pontos:
                texto += f'<text x="{x}" y="{y + 4:.1f}" class="pts">{n.pontos}</text>'
        elif n.tipo == "orgao":
            forma = (
                f'<rect x="{x - 13}" y="{y - 13}" width="26" height="26" rx="5" '
                f'fill="#0b1d33"/><path d="M{x - 7} {y + 6}h14M{x - 6} {y + 4}v-7M{x} {y + 4}v-7'
                f'M{x + 6} {y + 4}v-7M{x - 8} {y - 5}l8-5 8 5z" stroke="#f5b301" '
                f'stroke-width="1.6" fill="none"/>'
            )
            texto = f'<text x="{x}" y="{y + 29}" class="lf">{escape(_curto(n.rotulo, 34))}</text>'
        elif n.tipo == "socio":
            forma = f'<circle cx="{x}" cy="{y}" r="7" fill="{_COR["socio"]}"/>'
            texto = f'<text x="{x}" y="{y + 20}" class="ll">{escape(_curto(n.rotulo, 26))}</text>'
        elif n.tipo == "endereço":
            forma = (
                f'<rect x="{x - 7}" y="{y - 7}" width="14" height="14" rx="3" '
                f'fill="{_COR["endereço"]}"/>'
            )
            texto = f'<text x="{x}" y="{y + 21}" class="ll">{escape(_curto(n.rotulo, 34))}</text>'
        else:
            cor = _COR.get(n.tipo, "#888")
            forma = (
                f'<polygon points="{x},{y - 8} {x + 8},{y} {x},{y + 8} {x - 8},{y}" fill="{cor}"/>'
            )
            texto = f'<text x="{x}" y="{y + 21}" class="ll">{escape(n.rotulo)}</text>'
        nos.append(f"<g>{titulo}{forma}{texto}</g>")
    presentes = {n.tipo for n in grafo.nos} | {
        "fornecedor-indicio" for n in grafo.nos if n.tipo == "fornecedor" and n.pontos
    }
    legenda = "".join(
        f'<span><i style="background:{cor}"></i>{rotulo}</span>'
        for rotulo, cor, tipo in _LEGENDA
        if tipo in presentes
    )
    return (
        "<section><h2>Quem está ligado a quem</h2>"
        "<p class=expl>Fornecedores ligados por sócios, endereços, telefones ou e-mails em "
        "comum na Receita Federal. Empresas que se apresentam como concorrentes, mas têm os "
        "mesmos donos ou o mesmo endereço, merecem atenção. O número no círculo é a pontuação "
        "de risco. Telefones e e-mails aparecem mascarados.</p>"
        f'<div class="legenda">{legenda}</div>'
        f'<div class="grafo"><svg viewBox="0 0 {grafo.largura} {grafo.altura}" '
        f'style="width:{grafo.largura:.0f}px;max-width:none;margin:0 auto" '
        f'role="img" aria-label="Rede de relações entre fornecedores">'
        f'<g class="arestas">{linhas}</g>{"".join(nos)}</svg></div></section>'
    )


def _chips_regras(regras: list[str]) -> str:
    return "".join(f"<span class=chip>{escape(nome_regra(r))}</span>" for r in regras)


def _como_conferir(a: Alerta, numero: int | None) -> str:
    """Bloco expansível com a explicação do alerta (explicacao.py): o que a regra verifica,
    de onde vieram os dados, links oficiais, o que conferir e o próximo passo."""
    exp = explicar_alerta(a, numero)
    g = exp.guia

    def lista(itens) -> str:
        return "<ul>" + "".join(f"<li>{i}</li>" for i in itens) + "</ul>"

    caminho = lista(
        f'{escape(d)}: <a href="{FONTES[f].url}" target="_blank" rel="noopener">'
        f"{escape(FONTES[f].nome)}</a>"
        for d, f in g.caminho
    )
    outros = [x for x in exp.links if x.fonte != "pncp" or not x.rotulo.startswith("Contrato ")]
    links = (
        "<h4>Links oficiais</h4>"
        + lista(
            f'<a href="{escape(x.url)}" target="_blank" rel="noopener">{escape(x.rotulo)}</a>'
            for x in outros
        )
        if outros
        else ""
    )
    numeros_fonte = (
        "<h4>Números para procurar na fonte</h4>" + lista(escape(d) for d in exp.detalhes)
        if exp.detalhes
        else ""
    )
    alternativas = (
        "<h4>Explicações alternativas comuns</h4>" + lista(escape(x) for x in g.alternativas)
        if g.alternativas
        else ""
    )
    passo = (
        "<h4>Próximo passo</h4><p>Peça os documentos ao órgão pela Lei de Acesso à Informação. "
        f"Com a análise salva em JSON (<code>--json &gt; ANALISE.json</code>), rode "
        f"<code>{escape(exp.comando)}</code>.</p>"
        if numero is not None
        else ""
    )
    return (
        '<details class="como"><summary>Como conferir</summary><div>'
        f"<h4>O que a regra verifica</h4><p>{escape(g.verifica)} {escape(g.por_que)}</p>"
        f"<h4>De onde vieram os dados</h4>{caminho}"
        + ("<p>Os links dos contratos no PNCP estão logo acima.</p>" if a.contratos else "")
        + f"{numeros_fonte}{links}"
        f"<h4>O que conferir</h4>{lista(escape(c) for c in g.conferir)}"
        f"{alternativas}{passo}</div></details>"
    )


def _cartao(a: Alerta, max_links: int, numero: int | None = None) -> str:
    links = "".join(
        f'<a href="{_link_contrato(c)}" target="_blank" rel="noopener">{escape(c)}</a>'
        for c in a.contratos[:max_links]
    )
    if len(a.contratos) > max_links:
        links += f"<small>e mais {len(a.contratos) - max_links}</small>"
    contratos = (
        f"<details><summary>Ver {_plural(len(a.contratos), 'contrato', 'contratos')} no PNCP"
        f'</summary><div class="contratos">{links}</div></details>'
        if a.contratos
        else ""
    )
    contratos += _extrato_do_diario(a) + _como_conferir(a, numero)
    ancora = f' id="alerta-{numero}"' if numero is not None else ""
    marca = (
        f'<a class=num href="#alerta-{numero}" title="Link para este alerta">#{numero}</a>'
        if numero is not None
        else ""
    )
    return (
        f'<article{ancora} class="alerta {a.severidade}" data-sev="{a.severidade}" '
        f'data-regra="{escape(a.regra)}"><div class=chips><span class="chip sev {a.severidade}">'
        f"{_ROTULO[a.severidade]}</span><span class=chip>{escape(nome_regra(a.regra))}</span>"
        f"{marca}</div><h3>{escape(a.titulo)}</h3><p>{escape(a.descricao)}</p>{contratos}"
        "</article>"
    )


def _extrato_do_diario(a: Alerta) -> str:
    """Alerta que vem do diário oficial: o extrato como saiu e o link para o diário."""
    diario, extrato = a.evidencias.get("diario"), a.evidencias.get("extrato")
    if not extrato:
        return ""
    link = (
        f'<a href="{escape(diario)}" target="_blank" rel="noopener">Abrir o diário (PDF)</a>'
        if diario and oficial(str(diario))  # só o acervo do Querido Diário ou sites gov.br
        else ""
    )
    return (
        f"<details><summary>Ver o extrato no diário oficial</summary><p>{escape(extrato)}</p>"
        f"{link}</details>"
    )


def _cartoes(
    alertas: list[Alerta], max_links: int = 8, numeracao: dict[int, int] | None = None
) -> str:
    """`numeracao`: id(alerta) -> número do `holofote lai` (âncora #alerta-N)."""
    numeracao = numeracao or {}
    return "".join(_cartao(a, max_links, numeracao.get(id(a))) for a in alertas) or (
        "<p class=vazio>Nenhum indício encontrado pelas regras atuais.</p>"
    )


def _filtros(alertas: list[Alerta]) -> str:
    """Botões de severidade e seletor de regra. Ficam ocultos até o script rodar."""
    if not alertas:
        return ""
    botoes = [
        f'<button type="button" data-filtro="todas" aria-pressed="true">Todas '
        f"({len(alertas)})</button>"
    ]
    for sev in ("alta", "media", "baixa"):
        n = sum(a.severidade == sev for a in alertas)
        if n:
            botoes.append(
                f'<button type="button" data-filtro="{sev}" aria-pressed="false">'
                f"{_ROTULO[sev]} ({n})</button>"
            )
    regras = sorted({a.regra for a in alertas}, key=nome_regra)
    opcoes = "".join(
        f'<option value="{escape(r)}">{escape(nome_regra(r))}</option>' for r in regras
    )
    return (
        f'<div class="filtros" id="filtros" hidden>{"".join(botoes)}'
        f'<select id="f-regra" aria-label="Filtrar por regra"><option value="">Todas as regras'
        f'</option>{opcoes}</select><span class="conta" id="conta"></span></div>'
    )


def _incompleto(falhas: list[str]) -> str:
    if not falhas:
        return ""
    return (
        f'<div class="aviso">Não foi possível consultar o cadastro de '
        f"{_plural(len(falhas), 'fornecedor', 'fornecedores')}: "
        f"{escape(', '.join(falhas[:20]))}. As regras cadastrais não foram aplicadas a eles. "
        "Gere o relatório de novo para completar.</div>"
    )


def _nota_termos(rel: Relatorio | RelatorioRegional) -> str:
    avisos = [
        aviso_limite_contratos(rel),
        aviso_termos(len(rel.termos_nao_verificados), rel.termos_fora_do_limite),
    ]
    return "".join(f'<div class="aviso">{escape(a)}</div>' for a in avisos if a)


def _nota_sancoes(rel: Relatorio) -> str:
    if rel.lista_sancoes:
        return ""
    return (
        '<div class="aviso">Não foi possível consultar a lista de empresas punidas (CEIS/CNEP, '
        "da CGU): a regra de empresa punida não foi aplicada. Gere o relatório de novo para "
        "completar.</div>"
    )


def _nota_diario(rel: Relatorio) -> str:
    """O que foi lido do diário oficial (regra contrato_fora_do_pncp), ou por que não deu."""
    if not rel.diario_oficial:
        return ""
    texto = rel.diario_oficial[:1].upper() + rel.diario_oficial[1:]
    return f'<div class="aviso">{escape(texto)}.</div>'


def _nota_ia(rel: Relatorio) -> str:
    if not rel.ia:
        return ""
    fora = len(rel.ia.nao_avaliados)
    resto = f" {_plural(fora, 'fornecedor ficou', 'fornecedores ficaram')} de fora." if fora else ""
    return (
        f'<div class="aviso">A regra "Fora do ramo" usou IA ({escape(rel.ia.modelo)}) para '
        f"comparar o ramo declarado à Receita com o objeto dos contratos de "
        f"{_plural(rel.ia.avaliados, 'fornecedor', 'fornecedores')}.{resto} É uma triagem "
        "automática: confira cada caso.</div>"
    )


def _kpis(itens: list[tuple[str, str, bool]]) -> str:
    return (
        '<div class="kpis">'
        + "".join(
            f'<div class="kpi{" luz" if destaque else ""}"><b>{v}</b><span>{r}</span></div>'
            for v, r, destaque in itens
        )
        + "</div>"
    )


def _destaques(ranking: list, extra=None) -> str:
    """Os três fornecedores com mais pontos, em cartões grandes."""
    if not ranking:
        return ""
    maximo = max(r.pontos for r in ranking) or 1
    cartoes = []
    for i, r in enumerate(ranking[:3], start=1):
        complemento = extra(r) if extra else ""
        cartoes.append(
            f'<div class="destaque"><span class="pos">{i}º em risco</span>'
            f"<h3>{escape(r.nome)}</h3><span class=doc>CNPJ {escape(r.documento)}</span>"
            f'<div class="pts"><b>{r.pontos}</b><span>{"ponto" if r.pontos == 1 else "pontos"}</span></div>'
            f'<div class="barra"><i style="width:{100 * r.pontos / maximo:.0f}%"></i></div>'
            f'<div class="chips">{_chips_regras(r.regras)}</div>{complemento}'
            f'<span class="valor">{formatar_reais(r.valor_contratado)} contratados</span></div>'
        )
    return (
        "<section><h2>Onde olhar primeiro</h2><p class=expl>Os fornecedores que somam mais "
        "indícios. Indícios de regras diferentes na mesma empresa pesam mais que um alerta "
        "isolado.</p>"
        f'<div class="destaques">{"".join(cartoes)}</div></section>'
    )


def _matriz_grupo(g: GrupoRegional) -> str:
    """Empresa x órgão com o valor contratado; destaca órgãos onde o grupo 'concorreu'."""
    disputados = set(g.disputados)
    cab = "".join(
        f'<th class="num{" disp" if o in disputados else ""}" title="{escape(nome)}">'
        f"{escape(_curto(_nome_orgao(nome), 24))}</th>"
        for o, nome in g.orgaos.items()
    )
    linhas = []
    for doc, nome in g.empresas.items():
        celulas = []
        for o in g.orgaos:
            v = g.valores.get(doc, {}).get(o)
            if v is None:
                celulas.append('<td class="vz">—</td>')
            else:
                classe = "num disp" if o in disputados else "num"
                celulas.append(f'<td class="{classe}">{formatar_reais(v)}</td>')
        linhas.append(
            f"<tr><td>{escape(nome)}<br><small>{escape(doc)}</small></td>{''.join(celulas)}</tr>"
        )
    totais = "".join(
        f'<td class="num">{formatar_reais(sum(v.get(o, 0.0) for v in g.valores.values()))}</td>'
        for o in g.orgaos
    )
    nota = (
        f"<p class=nota>Em destaque: {_plural(len(disputados), 'órgão', 'órgãos')} onde duas ou "
        "mais empresas do grupo foram contratadas. Se elas disputaram as mesmas compras, a "
        "concorrência pode ter sido só de fachada.</p>"
        if disputados
        else ""
    )
    titulo = (
        f"{len(g.empresas)} empresas ligadas em {len(g.orgaos)} órgãos · "
        f"{formatar_reais(g.valor_total)}"
    )
    return (
        f'<div class="grupo"><div class=chips><span class="chip sev {g.severidade}">'
        f"{_ROTULO[g.severidade]}</span></div><h3>{titulo}</h3>"
        f'<p class="lig">Ligadas por: {escape(", ".join(g.ligacoes))}</p>'
        f'<div class="tabela"><table class="matriz"><thead><tr><th>Empresa</th>{cab}</tr>'
        f"</thead><tbody>{''.join(linhas)}</tbody><tfoot><tr><td>Total do grupo</td>{totais}"
        f"</tr></tfoot></table></div>{nota}</div>"
    )


def _grupos(grupos: list[GrupoRegional]) -> str:
    if not grupos:
        return ""
    return (
        "<section><h2>Grupos que circulam entre órgãos</h2><p class=expl>Empresas com sócios, "
        "endereço ou contatos em comum, e quanto cada uma recebeu de cada órgão. Um grupo "
        "econômico atuar em várias cidades é legal; o que merece atenção é as empresas dele "
        "aparecerem como concorrentes.</p>"
        + "".join(_matriz_grupo(g) for g in grupos)
        + "</section>"
    )


def _celula_risco(pontos: int, maximo: int) -> str:
    return (
        f'<td class="risco"><b>{pontos} {"pt" if pontos == 1 else "pts"}</b><div class="barra">'
        f'<i style="width:{100 * pontos / (maximo or 1):.0f}%"></i></div></td>'
    )


def _pagina(
    titulo_aba: str, manchete: str, subtitulo: str, kpis: str, corpo: str, aviso: str
) -> str:
    descricao = (
        "Relatório do Holofote, radar de indícios em contratações públicas brasileiras: "
        "cruza contratos do PNCP com o cadastro da Receita Federal e mostra fornecedores, "
        "alertas e a rede de relações entre empresas."
    )
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Holofote: {titulo_aba}</title>
<meta name="description" content="{descricao}">
<style>{_CSS}</style></head>
<body>
<header class="topo faixa"><div class="miolo">
<div class="marca">{_ICONE}holofote <small>radar de contratações públicas</small></div>
<h1>{manchete}</h1>
<p class="sub">{subtitulo}</p>
{kpis}
</div></header>
<main class="faixa"><div class="miolo">
{corpo}
<div class="aviso final">{escape(aviso)}</div>
</div></main>
<footer>Gerado pelo Holofote em {datetime.now():%d/%m/%Y %H:%M} · dados: PNCP, Receita Federal
(via BrasilAPI) e empresas punidas CEIS/CNEP (CGU) · software livre (MIT) ·
github.com/imneli/holofote</footer>
{_SCRIPT}
</body></html>
"""


def _manchete(altas: int, total_alertas: int, contratos: int) -> str:
    base = f"em {_numero(contratos)} {'contrato' if contratos == 1 else 'contratos'}"
    if altas:
        return f"<em>{_plural(altas, 'indício grave', 'indícios graves')}</em> {base}"
    if total_alertas:
        return f"<em>{_plural(total_alertas, 'indício', 'indícios')}</em> {base}"
    return f"Nenhum indício {base}"


def gerar_html(rel: Relatorio, max_links: int = 8) -> str:
    nome = escape(rel.orgao_nome or rel.orgao_cnpj)
    altas = sum(a.severidade == "alta" for a in rel.alertas)
    verificados = rel.fornecedores_pj - len(rel.cnpjs_nao_verificados)
    maximo = max((r.pontos for r in rel.ranking), default=1)

    linhas = "".join(
        f"<tr><td>{i}</td><td>{escape(r.nome)}<br><small>{escape(r.documento)}</small></td>"
        f"{_celula_risco(r.pontos, maximo)}<td><div class=chips>{_chips_regras(r.regras)}</div>"
        f"</td><td class=num>{formatar_reais(r.valor_contratado)}</td></tr>"
        for i, r in enumerate(rel.ranking[:15], start=1)
    )
    ranking = (
        "<section><h2>Ranking de risco</h2><p class=expl>Pontos: alta vale 5, média 3, baixa 1, "
        "e cada regra diferente na mesma empresa soma 3.</p>"
        '<div class="tabela"><table class="stack"><thead><tr><th>#</th><th>Fornecedor</th>'
        "<th>Risco</th><th>Indícios</th><th>Contratado</th></tr></thead>"
        f"<tbody>{linhas}</tbody></table></div></section>"
        if rel.ranking
        else ""
    )
    corpo = (
        _incompleto(rel.cnpjs_nao_verificados)
        + _nota_termos(rel)
        + _nota_sancoes(rel)
        + _nota_diario(rel)
        + _nota_ia(rel)
        + _destaques(rel.ranking)
        + ranking
        + svg_grafo(rel.grafo)
        + "<section><h2>Todos os alertas</h2><p class=expl>Cada alerta diz qual regra disparou, "
        "por quê, e leva aos contratos originais no PNCP.</p>"
        + _filtros(rel.alertas)
        + _cartoes(rel.alertas, max_links, numeros(rel))
        + "</section>"
    )
    kpis = _kpis(
        [
            (_numero(rel.total_contratos), "contratos analisados", False),
            (_reais_curto(rel.valor_total), "valor total", False),
            (_numero(len(rel.ranking)), "fornecedores com indícios", True),
            (f"{verificados}/{rel.fornecedores_pj}", "empresas com cadastro verificado", False)
            if rel.cadastro_consultado
            else ("—", "cadastro da Receita não consultado", False),
        ]
    )
    subtitulo = (
        f"{nome} · CNPJ {escape(rel.orgao_cnpj)} · "
        f"{rel.data_inicial:%d/%m/%Y} a {rel.data_final:%d/%m/%Y}"
    )
    return _pagina(
        nome,
        _manchete(altas, len(rel.alertas), rel.total_contratos),
        subtitulo,
        kpis,
        corpo,
        rel.aviso,
    )


def gerar_html_regional(rel: RelatorioRegional, max_links: int = 8) -> str:
    valor = sum(o.valor_total for o in rel.orgaos)
    contratos = sum(o.total_contratos for o in rel.orgaos)
    em_varios = [r for r in rel.ranking if len(r.orgaos) >= 2]
    maximo = max((r.pontos for r in rel.ranking), default=1)
    maior_valor = max((o.valor_total for o in rel.orgaos), default=1) or 1

    linhas_orgaos = "".join(
        f"<tr><td>{escape(o.nome or o.cnpj)}<br><small>{escape(o.cnpj)}</small></td>"
        f"<td class=num>{_numero(o.total_contratos)}</td>"
        f'<td class="risco"><b>{formatar_reais(o.valor_total)}</b><div class="barra">'
        f'<i style="width:{100 * o.valor_total / maior_valor:.0f}%"></i></div></td>'
        f"<td class=num>{o.alertas}</td></tr>"
        for o in rel.orgaos
    )
    linhas_ranking = "".join(
        f"<tr><td>{i}</td><td>{escape(r.nome)}<br><small>{escape(r.documento)}</small></td>"
        f"<td><div class=chips>"
        + (
            "".join(
                f"<span class=chip>{escape(_curto(_nome_orgao(o), 32))}</span>" for o in r.orgaos
            )
            or "—"
        )
        + f"</div></td>{_celula_risco(r.pontos, maximo)}"
        f"<td><div class=chips>{_chips_regras(r.regras)}</div></td>"
        f"<td class=num>{formatar_reais(r.valor_contratado)}</td></tr>"
        for i, r in enumerate(rel.ranking[:20], start=1)
    )
    numeracao = numeros(rel)
    por_orgao = "".join(
        f'<details class="orgao"><summary>{escape(r.orgao_nome or r.orgao_cnpj)}'
        f"<small><span data-vis>{len(r.alertas)}</span> de "
        f"{_plural(len(r.alertas), 'alerta', 'alertas')}</small></summary>"
        f"<div>{_cartoes(r.alertas, max_links, numeracao)}</div></details>"
        for r in rel.relatorios
    )
    todos = rel.alertas_rede + [a for r in rel.relatorios for a in r.alertas]

    def onde(r) -> str:
        if not r.orgaos:
            return ""
        return f"<span class=doc>Com indícios em {_plural(len(r.orgaos), 'órgão', 'órgãos')}</span>"

    corpo = (
        _incompleto(rel.cnpjs_nao_verificados)
        + _nota_termos(rel)
        + _grupos(rel.grupos)
        + _destaques(em_varios or rel.ranking, onde)
        + "<section><h2>Órgãos analisados</h2>"
        '<div class="tabela"><table class="stack"><thead><tr><th>Órgão</th><th>Contratos</th>'
        f"<th>Valor</th><th>Alertas</th></tr></thead><tbody>{linhas_orgaos}</tbody></table></div>"
        "</section>"
        + (
            "<section><h2>Ranking regional de risco</h2><p class=expl>Fornecedores ordenados "
            "pelo número de órgãos onde têm indícios e, depois, pelos pontos somados.</p>"
            '<div class="tabela"><table class="stack"><thead><tr><th>#</th><th>Fornecedor</th>'
            "<th>Órgãos</th><th>Risco</th><th>Indícios</th><th>Contratado</th></tr></thead>"
            f"<tbody>{linhas_ranking}</tbody></table></div></section>"
            if rel.ranking
            else ""
        )
        + svg_grafo(rel.grafo)
        + "<section><h2>Alertas</h2><p class=expl>Primeiro, grupos de empresas ligadas que "
        "aparecem em mais de um órgão. Depois, os alertas de cada órgão.</p>"
        + _filtros(todos)
        + "<h3>Grupos atuando em vários órgãos</h3>"
        + _cartoes(rel.alertas_rede, max_links, numeracao)
        + f"<h3>Por órgão</h3>{por_orgao}</section>"
    )
    kpis = _kpis(
        [
            (str(len(rel.orgaos)), "órgãos", False),
            (_numero(contratos), "contratos analisados", False),
            (_reais_curto(valor), "valor total", False),
            (str(len(rel.alertas_rede)), "grupos em vários órgãos", True),
            (str(len(em_varios)), "fornecedores com indícios em 2+ órgãos", True),
        ]
    )
    if rel.alertas_rede:
        manchete = (
            f"<em>{_plural(len(rel.alertas_rede), 'grupo de empresas', 'grupos de empresas')}"
            f"</em> {'atua' if len(rel.alertas_rede) == 1 else 'atuam'} em vários órgãos"
        )
    else:
        manchete = f"Nenhum grupo atuando em vários dos {len(rel.orgaos)} órgãos"
    subtitulo = (
        f"Análise regional de {len(rel.orgaos)} órgãos · "
        f"{rel.data_inicial:%d/%m/%Y} a {rel.data_final:%d/%m/%Y}"
    )
    return _pagina("análise regional", manchete, subtitulo, kpis, corpo, rel.aviso)
