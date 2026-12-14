"""Gera um relatório HTML autocontido (um arquivo só, sem dependências) a partir de um Relatorio.

Pensado para jornalistas, conselheiros e cidadãos: dá para abrir no navegador,
anexar num e-mail ou publicar. Cada alerta leva ao contrato original no PNCP.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

from holofote.modelos import Relatorio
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
<h2>Alertas</h2>
{alertas}
<div class="aviso">⚠️ {escape(rel.aviso)}</div>
</main>
<footer>Gerado pelo Holofote em {datetime.now():%d/%m/%Y %H:%M} · dados: PNCP e Receita Federal
(via BrasilAPI) · software livre (MIT)</footer>
</body></html>
"""
