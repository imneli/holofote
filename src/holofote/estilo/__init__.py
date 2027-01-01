"""Identidade visual das páginas do Holofote (relatório, dossiê): fontes embutidas e a base CSS.

As páginas abrem sem internet, então as fontes vão dentro do próprio HTML (base64). São
subconjuntos do Archivo (títulos, números e interface) e do Newsreader (texto corrido),
ambos sob a SIL Open Font License (veja OFL.txt nesta pasta).

A ideia visual é um caderno de apuração: folha branca sobre a mesa, tinta azul-escura, fios
finos separando os blocos e um único marca-texto amarelo, usado só no que o radar aponta.
"""

from __future__ import annotations

import base64
from functools import cache
from importlib import resources


@cache
def css_fontes() -> str:
    pasta = resources.files(__name__)

    def url(nome: str) -> str:
        dados = base64.b64encode((pasta / nome).read_bytes()).decode("ascii")
        return f"url(data:font/woff2;base64,{dados}) format('woff2')"

    return (
        "@font-face{font-family:'Archivo';font-style:normal;font-weight:400 800;"
        f"font-stretch:75% 100%;font-display:swap;src:{url('archivo.woff2')}}}"
        "@font-face{font-family:'Newsreader';font-style:normal;font-weight:400 600;"
        f"font-display:swap;src:{url('newsreader.woff2')}}}"
    )


# Tokens e peças comuns às duas páginas. Cada página acrescenta o CSS dela depois deste.
BASE = """
:root{--mesa:#e4e8ec;--papel:#fff;--tinta:#16202b;--lapis:#5b6774;--fio:#d7dce2;
--fio-forte:#16202b;--marinho:#0b1d33;--luz:#f5b301;--marca-texto:rgba(245,179,1,.38);
--link:#1b4f8f;--alta:#b42318;--media:#9a5800;--baixa:#5b6774;--trilho:#e9edf1;
--sans:'Archivo',system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;
--texto:'Newsreader',Georgia,'Times New Roman',serif;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--mesa:#0a0f14;--papel:#121a22;--tinta:#e2e7ed;
--lapis:#9aa6b3;--fio:#27323e;--fio-forte:#c9d1da;--marinho:#e2e7ed;--marca-texto:rgba(245,179,1,.4);
--link:#8db7f5;--alta:#ff8a7a;--media:#eeb15a;--baixa:#a3aebb;--trilho:#1d2732;color-scheme:dark}}
*{box-sizing:border-box;min-width:0}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--mesa);color:var(--tinta);font:400 16px/1.5 var(--sans);
-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
a{color:var(--link);text-underline-offset:.18em;text-decoration-thickness:1px}
a:hover{text-decoration-thickness:2px}
:focus-visible{outline:3px solid var(--luz);outline-offset:2px}
.folha{max-width:1080px;margin:clamp(0px,3vw,36px) auto;background:var(--papel);
border-top:6px solid #0b1d33;padding:clamp(22px,4.6vw,60px) clamp(18px,5vw,68px) 28px}
.cabeca .linha{display:flex;align-items:center;justify-content:space-between;gap:16px;
flex-wrap:wrap;padding-bottom:14px;border-bottom:1px solid var(--fio)}
.marca{display:flex;align-items:center;gap:9px;font-weight:700;font-size:17px;
letter-spacing:-.01em;color:var(--marinho);text-decoration:none}
.marca svg{width:26px;height:26px;flex:none}
.cabeca .tipo{color:var(--lapis);font-size:15px}
.ficha{display:flex;flex-wrap:wrap;gap:10px 36px;margin:22px 0 0;font-size:15px}
.ficha div{display:flex;flex-direction:column}
.ficha dt{color:var(--lapis);font-size:13px}
.ficha dd{margin:0;font-weight:600;overflow-wrap:anywhere}
h1{font-stretch:75%;font-weight:800;font-size:clamp(40px,6.6vw,80px);line-height:.96;
letter-spacing:-.012em;color:var(--marinho);margin:26px 0 0;max-width:15ch;text-wrap:balance}
.lide{font:400 clamp(18px,2vw,21px)/1.5 var(--texto);max-width:62ch;margin:18px 0 0}
.cifras{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin:34px 0 0;
border-top:2px solid var(--fio-forte)}
.cifras div{padding:12px 18px 2px 0}
.cifras div+div{padding-left:18px;border-left:1px solid var(--fio)}
.cifras b{display:block;font-stretch:80%;font-weight:700;font-size:clamp(28px,3.4vw,38px);
line-height:1.05;font-variant-numeric:tabular-nums lining-nums;letter-spacing:-.01em}
.cifras span{color:var(--lapis);font-size:14px;line-height:1.3;display:block;margin-top:4px}
.cifras .aponta b{color:var(--marinho)}
.secao{margin-top:clamp(44px,6vw,72px);padding-top:14px;border-top:2px solid var(--fio-forte)}
.secao>.rotulo h2{font-stretch:85%;font-weight:700;font-size:23px;line-height:1.12;
letter-spacing:-.005em;margin:0;text-wrap:balance}
.secao>.rotulo p{color:var(--lapis);font-size:14px;line-height:1.45;margin:10px 0 0}
.secao>.conteudo{margin-top:16px}
@media (min-width:900px){.secao{display:grid;grid-template-columns:200px minmax(0,1fr);gap:0 44px}
.secao>.conteudo{margin-top:2px}
.secao>.rotulo{position:sticky;top:16px;align-self:start}}
.expl{font:400 18px/1.55 var(--texto);max-width:64ch;margin:0 0 20px}
.mt{background:linear-gradient(100deg,transparent .3em,var(--marca-texto) .3em,
var(--marca-texto) calc(100% - .2em),transparent calc(100% - .2em)) 0 60%/100% 72% no-repeat;
-webkit-box-decoration-break:clone;box-decoration-break:clone;padding:0 .28em;margin:0 -.28em}
.sev{display:inline-flex;align-items:center;gap:7px;font:600 14px/1.3 var(--sans)}
.sev::before{content:"";width:9px;height:9px;flex:none;border:1.5px solid currentColor}
.sev.alta{color:var(--alta)}.sev.alta::before{background:currentColor}
.sev.media{color:var(--media)}
.sev.media::before{background:linear-gradient(135deg,currentColor 50%,transparent 50%)}
.sev.baixa{color:var(--baixa)}
.regras{color:var(--lapis);font-size:14px;line-height:1.45}
.regras span:not(:last-child)::after{content:", "}
.tabela{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:15px;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:11px 12px 11px 0;border-bottom:1px solid var(--fio);
vertical-align:top}
th{font-size:13px;color:var(--lapis);font-weight:500;border-bottom:1px solid var(--fio-forte);
padding-top:0}
td small{color:var(--lapis);font-size:13px}
td.num,th.num{text-align:right;white-space:nowrap;padding-left:16px}
th:last-child,td:last-child{padding-right:0}
details>summary{cursor:pointer;color:var(--link);list-style:none;display:inline-flex;
align-items:center;gap:6px;min-height:32px}
details>summary::-webkit-details-marker{display:none}
details>summary::before{content:"+";font-weight:700;width:.8em;text-align:center}
details[open]>summary::before{content:"\\2212"}
.aviso{border-left:3px solid var(--media);padding:2px 0 2px 14px;margin:18px 0 0;font-size:15px;
max-width:80ch}
.rodape{margin-top:clamp(44px,6vw,72px);padding-top:16px;border-top:1px solid var(--fio);
color:var(--lapis);font-size:13px;line-height:1.5;max-width:90ch}
.rodape p{margin:0 0 6px}
@media (max-width:620px){.cifras div+div{padding-left:14px}
.cifras div:nth-child(odd){padding-left:0;border-left:0}
.cifras{grid-template-columns:1fr 1fr}}
@media print{@page{margin:16mm 14mm}body{background:#fff}
.folha{margin:0;padding:0;max-width:none;border-top:0}
.secao>.rotulo{position:static}a{color:inherit}
.mt,.sev::before{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""
