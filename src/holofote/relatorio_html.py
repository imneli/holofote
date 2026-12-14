"""Gera um relatório HTML autocontido (um arquivo só, sem dependências) a partir de um Relatorio.

Pensado para jornalistas, conselheiros e cidadãos: dá para abrir no navegador,
anexar num e-mail ou publicar. Cada alerta leva ao contrato original no PNCP.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from holofote.modelos import Grafo, Relatorio
from holofote.util import formatar_reais

_ROTULO = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}

_CSS = """
:root{--fundo:#0b1d33;--tinta:#1c2733;--suave:#5b6b7c;--borda:#e3e8ee;--holofote:#f5b301;
--alta:#c62828;--media:#d97706;--baixa:#8a8f98;font-family:system-ui,-apple-system,"Segoe UI",
Roboto,sans-serif;color:var(--tinta)}
body{margin:0;background:#f6f8fa}
header{background:var(--fundo);color:#fff;padding:32px 24px}
header .marca{color:var(--holofote);font-weight:700;letter-spacing:.08em;font-size:13px}
header h1{margin:6px 0 4px;font-size:26px}
header p{margin:0;color:#c9d4e0}
main{max-width:960px;margin:0 auto;padding:24px}
.numeros{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:24px}
.numero{background:#fff;border:1px solid var(--borda);border-radius:10px;padding:14px 16px}
.numero b{display:block;font-size:24px}
.numero span{color:var(--suave);font-size:13px}
h2{font-size:18px;margin:32px 0 12px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--borda);
border-radius:10px;overflow:hidden;font-size:14px}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--borda);vertical-align:top}
th{background:#f0f3f6;font-weight:600}
td.num{text-align:right;white-space:nowrap}
.alerta{background:#fff;border:1px solid var(--borda);border-left:5px solid var(--baixa);
border-radius:10px;padding:14px 16px;margin-bottom:12px}
.alerta.alta{border-left-color:var(--alta)}.alerta.media{border-left-color:var(--media)}
.alerta h3{margin:0 0 6px;font-size:16px}
.tag{display:inline-block;font-size:12px;padding:2px 8px;border-radius:99px;background:#eef1f4;
color:var(--suave);margin-right:6px}
.tag.alta{background:#fdecea;color:var(--alta)}.tag.media{background:#fff4e5;color:var(--media)}
.alerta p{margin:6px 0}
.alerta a{color:#1f5fa8;font-size:13px;margin-right:10px}
.aviso{background:#fff8e1;border:1px solid #f5d77a;border-radius:10px;padding:12px 16px;
font-size:14px;margin-top:32px}
.expl{color:var(--suave);font-size:14px;margin:-4px 0 10px}
.legenda{display:flex;flex-wrap:wrap;gap:14px;font-size:13px;color:var(--suave);margin-bottom:8px}
.legenda i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px}
.grafo{background:#fff;border:1px solid var(--borda);border-radius:10px;overflow:auto}
.grafo svg{display:block;width:100%;height:auto;min-width:600px}
.grafo .arestas line{stroke:#c5d0dc;stroke-width:1.6}
.grafo .forn{stroke:#0b1d33;stroke-width:1.5}
.grafo text{text-anchor:middle;font-family:inherit;paint-order:stroke;stroke:#fff;
stroke-width:4px;stroke-linejoin:round}
.grafo .pts{stroke:none}
.grafo .lf{font-size:12px;font-weight:600;fill:#1c2733}
.grafo .ll{font-size:11px;fill:#5b6b7c}
.grafo .pts{font-size:11px;font-weight:700;fill:#0b1d33}
.grafo g:hover text{fill:#000}
footer{color:var(--suave);font-size:12px;text-align:center;padding:24px}
"""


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
    ("fornecedor com indícios", "#f5b301"),
    ("fornecedor", "#9fb0c3"),
    ("sócio", _COR["socio"]),
    ("endereço", _COR["endereço"]),
    ("telefone", _COR["telefone"]),
    ("e-mail", _COR["e-mail"]),
]


def _curto(texto: str, n: int = 30) -> str:
    return texto if len(texto) <= n else texto[: n - 1] + "…"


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
    legenda = "".join(
        f'<span><i style="background:{cor}"></i>{rotulo}</span>' for rotulo, cor in _LEGENDA
    )
    return (
        "<h2>Rede de relações</h2>"
        "<p class=expl>Fornecedores ligados por sócios, endereços, telefones ou e-mails em "
        "comum na Receita Federal. Empresas que se apresentam como concorrentes, mas têm os "
        "mesmos donos ou o mesmo endereço, merecem atenção. O número no círculo é a pontuação "
        "de risco. Telefones e e-mails aparecem mascarados.</p>"
        f'<div class="legenda">{legenda}</div>'
        f'<div class="grafo"><svg viewBox="0 0 {grafo.largura} {grafo.altura}" '
        f'role="img" aria-label="Rede de relações entre fornecedores">'
        f'<g class="arestas">{linhas}</g>{"".join(nos)}</svg></div>'
    )


def gerar_html(rel: Relatorio, max_links: int = 8) -> str:
    titulo = escape(rel.orgao_nome or rel.orgao_cnpj)
    altas = sum(a.severidade == "alta" for a in rel.alertas)
    verificados = rel.fornecedores_pj - len(rel.cnpjs_nao_verificados)

    linhas_ranking = "".join(
        f"<tr><td>{i}</td><td>{escape(r.nome)}<br><small>{escape(r.documento)}</small></td>"
        f"<td class=num><b>{r.pontos}</b></td><td>{escape(', '.join(r.regras))}</td>"
        f"<td class=num>{formatar_reais(r.valor_contratado)}</td></tr>"
        for i, r in enumerate(rel.ranking[:15], start=1)
    )
    ranking = (
        "<h2>Fornecedores com mais indícios</h2><table><tr><th>#</th><th>Fornecedor</th>"
        "<th>Pontos</th><th>Regras</th><th>Valor contratado</th></tr>"
        f"{linhas_ranking}</table>"
        if rel.ranking
        else ""
    )

    grafo = svg_grafo(rel.grafo)

    cartoes = []
    for a in rel.alertas:
        links = "".join(
            f'<a href="{_link_contrato(c)}" target="_blank" rel="noopener">{escape(c)}</a>'
            for c in a.contratos[:max_links]
        )
        extra = (
            f" <small>+{len(a.contratos) - max_links}</small>"
            if len(a.contratos) > max_links
            else ""
        )
        cartoes.append(
            f'<div class="alerta {a.severidade}"><span class="tag {a.severidade}">'
            f"{_ROTULO[a.severidade]}</span><span class=tag>{escape(a.regra)}</span>"
            f"<h3>{escape(a.titulo)}</h3><p>{escape(a.descricao)}</p>"
            f"<div>{links}{extra}</div></div>"
        )
    incompleto = (
        f'<div class="aviso">Não foi possível consultar o cadastro de '
        f"{len(rel.cnpjs_nao_verificados)} fornecedor(es): "
        f"{escape(', '.join(rel.cnpjs_nao_verificados[:20]))}. As regras cadastrais não foram "
        "aplicadas a eles. Gere o relatório de novo para completar.</div>"
        if rel.cnpjs_nao_verificados
        else ""
    )
    alertas = "".join(cartoes) or "<p>Nenhum indício encontrado pelas regras atuais.</p>"

    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Holofote — {titulo}</title><style>{_CSS}</style></head>
<body>
<header><div class="marca">HOLOFOTE · RADAR DE CONTRATAÇÕES PÚBLICAS</div>
<h1>{titulo}</h1>
<p>CNPJ {escape(rel.orgao_cnpj)} · {rel.data_inicial:%d/%m/%Y} a {rel.data_final:%d/%m/%Y}</p>
</header>
<main>
<div class="numeros">
<div class=numero><b>{rel.total_contratos}</b><span>contratos analisados</span></div>
<div class=numero><b>{formatar_reais(rel.valor_total)}</b><span>valor total</span></div>
<div class=numero><b>{len(rel.alertas)}</b><span>alertas</span></div>
<div class=numero><b>{altas}</b><span>de severidade alta</span></div>
<div class=numero><b>{verificados}/{rel.fornecedores_pj}</b>
<span>empresas com cadastro verificado</span></div>
</div>
{incompleto}
{ranking}
{grafo}
<h2>Alertas</h2>
{alertas}
<div class="aviso">⚠️ {escape(rel.aviso)}</div>
</main>
<footer>Gerado pelo Holofote em {datetime.now():%d/%m/%Y %H:%M} · dados: PNCP e Receita Federal
(via BrasilAPI) · software livre (MIT)</footer>
</body></html>
"""
