"""Página HTML do dossiê de um alerta: um arquivo só, sem dependências, pronto para imprimir.

A página é um documento de apuração, não um painel: uma coluna de leitura, com a linha do
tempo no centro. O fato que a regra aponta fica sob a luz do holofote (o feixe amarelo), e o
intervalo entre ele e o contrato seguinte fica escrito no trilho ("113 dias depois"), que é
o que a pessoa vai querer conferir primeiro.

Funciona sem JavaScript; o script só acrescenta o botão de copiar o pedido. Na impressão
(ou "Salvar como PDF"), os links mostram o endereço e nada se quebra no meio de um bloco.
"""

from __future__ import annotations

from datetime import date
from html import escape

from holofote.dossie import ContratoDossie, Dossie, Evento, Fornecedor
from holofote.explicacao import FONTES, oficial
from holofote.relatorio_html import _ICONE
from holofote.util import formatar_cnpj, formatar_reais

_SEV = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}

_CSS = """
:root{--marca:#0b1d33;--marca-2:#132a47;--luz:#f5b301;--luz-f:#fff4cf;--fundo:#f3f5f8;
--folha:#fff;--tinta:#16212d;--suave:#56677a;--linha:#dde3ea;--link:#1f5fa8;
--alta:#b42318;--alta-f:#fdecea;--media:#a15c07;--media-f:#fff3e0;--baixa:#5d6773;--baixa-f:#eef1f4;
color-scheme:light}
@media (prefers-color-scheme:dark){:root{--fundo:#0a1420;--folha:#111e2e;--tinta:#e6edf5;
--suave:#9aabbd;--linha:#22344a;--link:#8cc4ff;--luz-f:#3a2f0c;--alta:#ff8a80;--alta-f:#3a1c22;
--media:#ffb74d;--media-f:#3a2a14;--baixa:#a7b1bd;--baixa-f:#1f2c3c;color-scheme:dark}}
*{box-sizing:border-box;min-width:0}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--fundo);color:var(--tinta);
font:17px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
font-variant-numeric:tabular-nums}
a{color:var(--link);text-underline-offset:2px}
a:focus-visible,button:focus-visible,summary:focus-visible{outline:3px solid var(--luz);
outline-offset:2px;border-radius:4px}
.topo{background:var(--marca);color:#fff;padding:28px max(5vw,18px) 40px;
background-image:radial-gradient(ellipse 60% 90% at 100% 0,rgba(245,179,1,.22),transparent 70%)}
.topo .miolo,.folha{max-width:860px;margin:0 auto}
.marca{display:flex;align-items:center;gap:10px;color:#c9d4e0;font-size:15px}
.marca svg{width:30px;height:30px;flex:none}
.marca b{color:#fff}
.caso{margin:34px 0 0;color:var(--luz);font-weight:600;font-size:15px}
h1{font-size:clamp(28px,4.6vw,44px);line-height:1.1;margin:8px 0 14px;font-weight:750;
letter-spacing:-.01em;max-width:22ch}
.descricao{color:#d5dee8;margin:0;max-width:62ch;font-size:17px}
.ficha-topo{display:flex;flex-wrap:wrap;gap:8px 28px;margin:26px 0 0;padding:0;list-style:none;
color:#b7c5d4;font-size:15px}
.ficha-topo b{display:block;color:#fff;font-weight:600;font-size:16px}
.sev{display:inline-block;font-weight:650;font-size:14px;padding:1px 10px;border-radius:99px}
.sev.alta{background:var(--alta-f);color:var(--alta)}
.sev.media{background:var(--media-f);color:var(--media)}
.sev.baixa{background:var(--baixa-f);color:var(--baixa)}
.topo .sev.alta{background:#fbd5d0;color:#8a1c12}
.topo .sev.media{background:#ffe3b8;color:#7a4306}
.topo .sev.baixa{background:#dfe5ec;color:#3c4652}
.aviso{max-width:860px;margin:-18px auto 0;position:relative;background:var(--folha);
border:1px solid var(--linha);border-left:5px solid var(--luz);border-radius:10px;
padding:14px 18px;font-size:15px;color:var(--suave)}
.aviso b{color:var(--tinta)}
main{padding:8px max(5vw,18px) 56px}
section{margin-top:52px}
h2{font-size:24px;line-height:1.2;margin:0 0 6px;font-weight:720}
h3{font-size:18px;margin:26px 0 6px;line-height:1.3}
.explica{color:var(--suave);margin:0 0 18px;max-width:64ch;font-size:16px}
p{max-width:70ch}
/* linha do tempo: o elemento principal da página */
.tempo{list-style:none;margin:22px 0 0;padding:0;position:relative}
.tempo li{display:grid;grid-template-columns:7.2em 22px 1fr;gap:0 14px;position:relative}
.tempo li::before{content:"";grid-column:2;grid-row:1/span 2;justify-self:center;width:2px;
background:var(--linha)}
.tempo li:first-child::before{margin-top:12px}
.tempo li:last-child::before{height:14px}
.tempo time{grid-column:1;text-align:right;color:var(--suave);font-size:15px;padding-top:2px;
white-space:nowrap}
.tempo .ponto{grid-column:2;grid-row:1;justify-self:center;margin-top:7px;width:12px;height:12px;
border-radius:50%;background:var(--folha);border:2px solid var(--suave);position:relative;z-index:1}
.tempo .fato{grid-column:3;padding:0 0 18px}
.tempo .fato b{font-weight:600}
.tempo .fato small{display:block;color:var(--suave);font-size:15px;line-height:1.45}
.tempo .fato .fonte{display:block;font-size:13px;color:var(--suave)}
.tempo li.ev-contrato .ponto{border-color:var(--link);background:var(--link)}
.tempo li.destaque .ponto{width:16px;height:16px;margin-top:5px;background:var(--luz);
border-color:var(--luz);box-shadow:0 0 0 5px rgba(245,179,1,.25)}
.tempo li.destaque .fato{background:linear-gradient(90deg,var(--luz-f),transparent 85%);
border-radius:8px;padding:6px 12px 12px;margin:-6px 0 14px -12px}
.tempo li.intervalo{grid-template-columns:7.2em 22px 1fr}
.tempo li.intervalo .gap{grid-column:3;margin:-6px 0 14px;font-weight:650;color:var(--media);
font-size:15px}
.tempo li.intervalo::before{background:repeating-linear-gradient(var(--luz) 0 6px,transparent 6px 11px)}
.tempo li.futuro time,.tempo li.futuro .fato{opacity:.75}
/* blocos de conteúdo */
.grade{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:24px 40px}
@media (max-width:720px){
.tempo li,.tempo li.intervalo{grid-template-columns:5.6em 18px 1fr;gap:0 10px}}
ul.lista{margin:8px 0 0;padding-left:20px}
ul.lista li{margin:4px 0}
.empresa{margin-top:22px;padding:22px;background:var(--folha);border:1px solid var(--linha);
border-radius:12px}
.empresa h3{margin:26px 0 8px}
.empresa>h3:first-child{margin:0 0 2px;font-size:20px}
.empresa .doc{color:var(--suave);font-size:15px;margin:0 0 14px}
dl.dados{display:grid;grid-template-columns:minmax(9em,auto) 1fr;gap:6px 18px;margin:0}
dl.dados dt{color:var(--suave);font-size:15px}
dl.dados dd{margin:0}
@media (max-width:560px){dl.dados{grid-template-columns:1fr}dl.dados dd{margin-bottom:6px}}
.marcador{display:inline-block;font-size:13px;font-weight:650;padding:0 8px;border-radius:99px;
background:var(--alta-f);color:var(--alta);margin-left:6px;vertical-align:1px}
table{width:100%;border-collapse:collapse;font-size:15px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--linha);vertical-align:top}
th{color:var(--suave);font-weight:600}
.contrato{margin-top:18px;padding:18px 22px;background:var(--folha);border:1px solid var(--linha);
border-radius:12px;break-inside:avoid}
.contrato h3{margin:0;font-size:17px;overflow-wrap:anywhere}
.contrato .objeto{margin:6px 0 12px}
.contrato .valor{font-size:22px;font-weight:700;margin:2px 0 0}
.docs{margin:12px 0 0;padding:0;list-style:none}
.docs li{margin:4px 0;padding-left:22px;position:relative}
.docs li::before{content:"";position:absolute;left:2px;top:.35em;width:11px;height:14px;
border:2px solid var(--suave);border-radius:2px}
.passos{counter-reset:p;list-style:none;padding:0;margin:10px 0 0}
.passos li{counter-increment:p;position:relative;padding:0 0 12px 38px}
.passos li::before{content:counter(p);position:absolute;left:0;top:0;width:26px;height:26px;
border-radius:50%;background:var(--marca);color:#fff;font-size:14px;font-weight:700;
display:grid;place-items:center}
@media (prefers-color-scheme:dark){.passos li::before{background:var(--luz);color:var(--marca)}}
.pedido{margin-top:16px}
.pedido .barra{display:flex;justify-content:space-between;align-items:center;gap:12px;
margin:0 0 8px}
.pedido .barra span{color:var(--suave);font-size:15px}
.pedido pre{white-space:pre-wrap;font:15px/1.55 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
background:var(--folha);border:1px solid var(--linha);border-radius:12px;padding:20px 22px;
margin:0;max-height:32em;overflow:auto}
.pedido button{font:inherit;font-size:15px;font-weight:600;
padding:6px 14px;border-radius:8px;border:0;background:var(--marca);color:#fff;cursor:pointer}
@media (prefers-color-scheme:dark){.pedido button{background:var(--luz);color:var(--marca)}}
.confianca{margin-top:18px;padding:14px 18px;border-radius:10px;background:var(--baixa-f);
font-size:16px}
.falhas{color:var(--media)}
footer{padding:0 max(5vw,18px) 48px;color:var(--suave);font-size:14px}
footer p{max-width:860px;margin:0 auto;padding-top:22px;border-top:1px solid var(--linha)}
@media print{
body{background:#fff;font-size:12pt;color:#000}
.topo{-webkit-print-color-adjust:exact;print-color-adjust:exact;padding:18px 20px 26px}
.aviso{margin-top:12px}
main{padding:0 20px}
section{margin-top:28px;break-inside:auto}
.empresa,.contrato,.tempo li,.confianca,.passos li{break-inside:avoid}
h2,h3{break-after:avoid}
.pedido button{display:none}
.pedido pre{max-height:none;overflow:visible}
.tempo li.destaque .fato{-webkit-print-color-adjust:exact;print-color-adjust:exact}
main a[href^="http"]::after{content:" (" attr(href) ")";font-size:9pt;color:#555;
overflow-wrap:anywhere}
a{color:#000}}
@media (prefers-reduced-motion:no-preference){.tempo li.destaque .ponto{animation:acende 1.2s ease-out 1}}
@keyframes acende{from{box-shadow:0 0 0 0 rgba(245,179,1,.6)}to{box-shadow:0 0 0 5px rgba(245,179,1,.25)}}
"""

_JS = """
document.querySelectorAll('.pedido button').forEach(function(b){
  b.addEventListener('click',function(){
    var t=document.getElementById('texto-pedido').innerText;
    var ok=function(){b.textContent='Copiado';setTimeout(function(){b.textContent='Copiar pedido'},2500)};
    if(navigator.clipboard){navigator.clipboard.writeText(t).then(ok,function(){})}
  });
});
"""


def _e(texto) -> str:
    return escape(str(texto if texto is not None else ""))


def _data(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else "?"


def _link(url: str | None, texto: str) -> str:
    """Só links para sites oficiais; o resto vira texto."""
    if url and oficial(url):
        return f'<a href="{_e(url)}" rel="noopener">{_e(texto)}</a>'
    return _e(texto)


def _doc(d: str) -> str:
    return formatar_cnpj(d) if len(d) == 14 else d


def _dias(n: int) -> str:
    if abs(n) < 60:
        return f"{n} dia{'s' if abs(n) != 1 else ''}"
    meses = round(n / 30.44)
    if abs(n) < 730:
        return f"{n} dias (cerca de {meses} meses)"
    return f"{n} dias (cerca de {n / 365.25:.1f} anos)".replace(".", ",")


# ----------------------------------------------------------------------- linha do tempo


def _intervalo(eventos: list[Evento]) -> tuple[int, int] | None:
    """(índice do destaque, dias até o contrato) para o trilho da linha do tempo.

    Vale quando o destaque não é o próprio contrato (abertura da empresa, entrada do sócio,
    início da punição): é o último destaque antes do primeiro contrato que vem depois dele."""
    ultimo = None
    for i, e in enumerate(eventos):
        if e.destaque and e.tipo != "contrato":
            ultimo = i
        elif e.tipo == "contrato" and ultimo is not None:
            return ultimo, (e.data - eventos[ultimo].data).days
    return None


def _linha_do_tempo(d: Dossie) -> str:
    eventos = d.linha_do_tempo
    if not eventos:
        motivo = (
            "A análise salva não tem as datas: gere o dossiê com consulta às fontes."
            if not d.consultado
            else "As fontes não trouxeram datas para este alerta."
        )
        return f'<p class="explica">{_e(motivo)}</p>'
    hoje = d.gerado_em.date()
    gap = _intervalo(eventos)
    itens = []
    for i, e in enumerate(eventos):
        classes = [f"ev-{e.tipo}"]
        if e.destaque:
            classes.append("destaque")
        if e.data > hoje:
            classes.append("futuro")
        fonte = FONTES[e.fonte].nome if e.fonte in FONTES else e.fonte
        titulo = _link(e.link, e.titulo) if e.link else _e(e.titulo)
        detalhe = f"<small>{_e(e.detalhe)}</small>" if e.detalhe else ""
        quem = ""
        if e.tipo in ("contrato", "termo") and e.quem:
            quem = f" · contrato {_e(e.quem)}"
        itens.append(
            f'<li class="{" ".join(classes)}"><time datetime="{e.data.isoformat()}">'
            f"{_data(e.data)}</time><span class=ponto></span>"
            f"<div class=fato><b>{titulo}</b>{detalhe}<span class=fonte>{_e(fonte)}{quem}"
            f"{' · previsto' if e.data > hoje else ''}</span></div></li>"
        )
        if gap and i == gap[0]:
            itens.append(
                f"<li class=intervalo>"
                f"<div class=gap>{_e(_dias(gap[1]))} depois, o contrato</div></li>"
            )
    return f"<ol class=tempo>{''.join(itens)}</ol>"


# ---------------------------------------------------------------------------- empresas


def _ficha(f: Fornecedor, d: Dossie) -> str:
    e = f.empresa
    linhas: list[tuple[str, str]] = []
    if e:
        if e.nome_fantasia:
            linhas.append(("Nome fantasia", _e(e.nome_fantasia)))
        if e.data_inicio_atividade:
            idade = ""
            if f.dias_de_empresa_no_primeiro_contrato is not None:
                idade = (
                    f" ({_e(_dias(f.dias_de_empresa_no_primeiro_contrato))} antes do primeiro "
                    "contrato deste dossiê)"
                )
            linhas.append(("Aberta em", f"{_data(e.data_inicio_atividade)}{idade}"))
        sit = e.situacao_cadastral or "?"
        marca = "" if sit.upper() == "ATIVA" else "<span class=marcador>atenção</span>"
        desde = f" desde {_data(e.data_situacao_cadastral)}" if e.data_situacao_cadastral else ""
        linhas.append(("Situação na Receita", f"{_e(sit)}{desde}{marca}"))
        if e.capital_social is not None:
            linhas.append(("Capital social", _e(formatar_reais(e.capital_social))))
        porte = ", ".join(x for x in (e.porte, e.natureza_juridica) if x)
        if porte:
            linhas.append(("Porte e natureza", _e(porte)))
        mei = "sim" if e.mei else "não"
        if e.data_exclusao_mei:
            mei += f" (saiu em {_data(e.data_exclusao_mei)})"
        linhas.append(("Optante pelo MEI", _e(mei)))
        if e.cnae_principal:
            linhas.append(("Atividade principal", _e(e.cnae_principal)))
        if e.cnaes_secundarios:
            extra = len(e.cnaes_secundarios) - 6
            sec = "; ".join(e.cnaes_secundarios[:6]) + (f"; e mais {extra}" if extra > 0 else "")
            linhas.append(("Atividades secundárias", _e(sec)))
        end = ", ".join(
            x for x in (e.logradouro, e.numero, e.complemento, e.municipio, e.uf, e.cep) if x
        )
        if end:
            linhas.append(("Endereço", _e(end)))
        contato = "; ".join([*e.telefones, *([e.email] if e.email else [])])
        if contato:
            linhas.append(("Contato no cadastro", _e(contato)))
    if f.posicao:
        valor = f", {formatar_reais(f.valor_contratado)} contratados" if f.valor_contratado else ""
        linhas.append(
            (
                "No ranking da análise",
                f"{f.posicao}º de {f.total_ranking}, com {f.pontos} pontos{_e(valor)}",
            )
        )
    dados = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in linhas)
    if not e:
        dados += (
            "<dt>Cadastro</dt><dd>"
            + ("não consultado" if not d.consultado else "a Receita não respondeu para este CNPJ")
            + "</dd>"
        )

    socios = ""
    if e and e.socios:
        linhas_s = "".join(
            f"<tr><td>{_e(s.nome)}</td><td>{_e(s.qualificacao or '')}</td>"
            f"<td>{_data(s.data_entrada) if s.data_entrada else '—'}</td></tr>"
            for s in e.socios
        )
        socios = (
            "<h3>Quadro de sócios e administradores</h3><div style=overflow-x:auto><table>"
            "<thead><tr><th>Nome</th><th>Qualificação</th><th>Entrada</th></tr></thead>"
            f"<tbody>{linhas_s}</tbody></table></div>"
        )

    punicoes = ""
    if f.sancoes:
        linhas_p = "".join(
            f"<tr><td>{_link(_url_sancao(s.cadastro, s.codigo), s.cadastro.upper() + ' ' + s.codigo)}"
            f"</td><td>{_e(s.categoria)}</td><td>{_data(s.data_inicio)} a "
            f"{_data(s.data_fim) if s.data_fim else 'sem prazo'}</td>"
            f"<td>{_e(s.orgao_sancionador)}{' (' + _e(s.uf_sancionador) + ')' if s.uf_sancionador else ''}"
            f"</td></tr>"
            for s in f.sancoes
        )
        punicoes = (
            "<h3>Punições na CGU (CEIS e CNEP)</h3><div style=overflow-x:auto><table><thead><tr>"
            "<th>Registro</th><th>Punição</th><th>Período</th><th>Aplicada por</th></tr></thead>"
            f"<tbody>{linhas_p}</tbody></table></div>"
        )
    elif d.consultado and f.documento and len(f.documento) == 14:
        punicoes = "<p class=explica>Nenhuma punição no CEIS nem no CNEP na lista consultada.</p>"

    outros = ""
    if f.outros_alertas:
        itens = "".join(
            f"<li><span class='sev {a.severidade.value}'>{_SEV[a.severidade.value]}</span> "
            f"Alerta {a.numero}: <b>{_e(a.nome_regra)}</b>. {_e(a.titulo)}</li>"
            for a in f.outros_alertas
        )
        outros = (
            f"<h3>Outros alertas desta empresa na mesma análise</h3><ul class=lista>{itens}</ul>"
            f"<p class=explica>Para ver cada um: <code>holofote dossie {_e(d.arquivo_analise)} "
            f"--alerta N</code>.</p>"
        )
    receita = ""
    if len(f.documento) == 14:
        receita = (
            f" · {_link(FONTES['receita'].url + '?cnpj=' + f.documento, 'comprovante na Receita')}"
        )
    return (
        f"<div class=empresa><h3>{_e(f.nome)}</h3><p class=doc>{_e(_doc(f.documento))}{receita}</p>"
        f"<dl class=dados>{dados}</dl>{socios}{punicoes}{outros}</div>"
    )


def _url_sancao(cadastro: str, codigo: str) -> str | None:
    cad = cadastro.lower()
    if cad in ("ceis", "cnep") and str(codigo).isdigit():
        return f"https://portaldatransparencia.gov.br/sancoes/{cad}/{codigo}"
    return None


# ---------------------------------------------------------------------------- contratos


def _contrato(cd: ContratoDossie) -> str:
    c = cd.contrato
    cab = f"<h3>{_link(cd.link, 'Contrato ' + cd.id + ' no PNCP')}</h3>"
    if not c:
        return f"<div class=contrato>{cab}<p class=explica>Detalhes não consultados: abra o link.</p></div>"
    linhas = [
        ("Fornecedor", f"{_e(c.fornecedor_nome)} ({_e(_doc(c.fornecedor_documento))})"),
        ("Órgão", _e(c.orgao_nome + (f", {c.unidade_nome}" if c.unidade_nome else ""))),
    ]
    if c.tipo:
        linhas.append(("Tipo", _e(c.tipo)))
    if c.modalidade:
        linhas.append(("Modalidade", _e(c.modalidade)))
    if cd.processo:
        linhas.append(("Processo", _e(cd.processo)))
    if cd.numero:
        linhas.append(("Número", _e(cd.numero)))
    linhas.append(("Assinatura", _data(c.data_assinatura)))
    if c.vigencia_inicio or c.vigencia_fim:
        linhas.append(("Vigência", f"{_data(c.vigencia_inicio)} a {_data(c.vigencia_fim)}"))
    if c.data_publicacao:
        dias = cd.dias_para_publicar
        extra = f" ({_e(_dias(dias))} depois da assinatura)" if dias and dias > 0 else ""
        linhas.append(("Publicado no PNCP", f"{_data(c.data_publicacao)}{extra}"))
    if c.valor_inicial is not None and abs((c.valor_inicial or 0) - c.valor_global) > 0.005:
        linhas.append(("Valor inicial", _e(formatar_reais(c.valor_inicial))))
    if c.compra_id:
        linhas.append(("Compra de origem", _e(c.compra_id)))
    dados = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in linhas)
    docs = ""
    if cd.documentos:
        itens = "".join(
            f"<li>{_link(x.url, x.titulo)}"
            f"{' · ' + _e(x.tipo) if x.tipo else ''}"
            f"{' · publicado em ' + _data(x.publicado_em) if x.publicado_em else ''}</li>"
            for x in cd.documentos
        )
        docs = f"<h3>Documentos publicados com o contrato</h3><ul class=docs>{itens}</ul>"
    termos = ""
    if cd.termos:
        linhas_t = "".join(
            f"<tr><td>{_e(t.tipo or 'Termo')} {_e(t.numero or t.sequencial)}</td>"
            f"<td>{_data(t.data_assinatura)}</td>"
            f"<td>{_e(formatar_reais(t.valor_acrescido)) if t.valor_acrescido else '—'}</td>"
            f"<td>{_e(t.objeto[:160])}</td></tr>"
            for t in cd.termos
        )
        termos = (
            "<h3>Termos do contrato</h3><div style=overflow-x:auto><table><thead><tr><th>Termo</th>"
            "<th>Assinatura</th><th>Acréscimo</th><th>Objeto</th></tr></thead>"
            f"<tbody>{linhas_t}</tbody></table></div>"
        )
    info = (
        f"<p class=explica>Informação complementar: {_e(cd.informacao_complementar[:400])}</p>"
        if cd.informacao_complementar
        else ""
    )
    return (
        f"<div class=contrato>{cab}<p class=valor>{_e(formatar_reais(c.valor_global))}</p>"
        f"<p class=objeto>{_e(c.objeto)}</p><dl class=dados>{dados}</dl>{info}{docs}{termos}</div>"
    )


# --------------------------------------------------------------------------- a página


def gerar_html(d: Dossie) -> str:
    x = d.explicacao
    a = d.alerta
    sev = a.severidade.value
    orgao = d.orgao_nome or d.orgao_cnpj
    ficha_topo = [
        ("Severidade", f"<span class='sev {sev}'>{_SEV[sev]}</span>"),
        ("Regra", _e(d.nome_regra)),
        ("Órgão", _e(orgao)),
        ("Período analisado", f"{_data(d.data_inicial)} a {_data(d.data_final)}"),
    ]
    if d.contratos:
        total = d.valor_contratos
        qtd = len(d.contratos) + d.contratos_sem_consulta
        ficha_topo.append(
            (
                "Contratos",
                f"{qtd}" + (f", {_e(formatar_reais(total))}" if total else ""),
            )
        )
    topo_itens = "".join(f"<li>{k}<b>{v}</b></li>" for k, v in ficha_topo)

    caminho = "".join(
        f"<li><b>{_e(c['dado'])}</b>: {_link(c['pagina'], c['fonte'])}</li>"
        for c in x["caminho_dos_dados"]
    )
    detalhes = "".join(f"<li>{_e(t)}</li>" for t in x["detalhes"])
    conferir = "".join(f"<li>{_e(t)}</li>" for t in x["o_que_conferir"])
    alternativas = "".join(f"<li>{_e(t)}</li>" for t in x["explicacoes_alternativas"])
    confianca = (
        f"<p class=confianca><b>Quanto confiar nesta regra.</b> {_e(d.precisao.texto)} "
        "O método está em docs/precisao.md, no repositório do Holofote.</p>"
        if d.precisao
        else ""
    )

    empresas = "".join(_ficha(f, d) for f in d.fornecedores) or (
        "<p class=explica>O alerta não cita uma empresa específica.</p>"
    )
    contratos = "".join(_contrato(c) for c in d.contratos)
    if d.contratos_sem_consulta:
        contratos += (
            f"<p class=explica>E mais {d.contratos_sem_consulta} contratos, listados no "
            "relatório completo da análise.</p>"
        )
    if not contratos:
        contratos = "<p class=explica>O alerta não cita contratos.</p>"

    documentos = "".join(f"<li>{_e(t)}</li>" for t in x["documentos_para_pedir"])
    fontes = (
        ", ".join(d.fontes_consultadas)
        if d.consultado
        else "nenhuma: montado só com a análise salva, sem consultar a internet"
    )
    falhas = (
        "<p class=falhas><b>O que não foi possível consultar:</b></p><ul class='lista falhas'>"
        + "".join(f"<li>{_e(f)}</li>" for f in d.falhas)
        + "</ul>"
        if d.falhas
        else "<p>Todas as consultas responderam.</p>"
    )
    titulo_pagina = f"Dossiê do alerta {d.numero}: {a.titulo}"

    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>{_e(titulo_pagina)}</title>
<style>{_CSS}</style></head>
<body>
<header class=topo><div class=miolo>
<div class=marca>{_ICONE}<span><b>Holofote</b>, dossiê de apuração</span></div>
<p class=caso>Alerta {d.numero} da análise {_e(d.arquivo_analise)}</p>
<h1>{_e(a.titulo)}</h1>
<p class=descricao>{_e(a.descricao)}</p>
<ul class=ficha-topo>{topo_itens}</ul>
</div></header>
<div class=aviso><b>Indício não é prova.</b> {_e(d.aviso.split(". ", 1)[1])}</div>
<main><div class=folha>

<section id=linha-do-tempo>
<h2>Linha do tempo</h2>
<p class=explica>Os fatos datados deste alerta, nas fontes oficiais. Em destaque, o que a regra
aponta.</p>
{_linha_do_tempo(d)}
</section>

<section id=regra>
<h2>O que a regra verificou</h2>
<p>{_e(x["o_que_verifica"])} {_e(x["por_que_importa"])}</p>
{confianca}
<div class=grade>
<div><h3>De onde vieram os dados</h3><ul class=lista>{caminho}</ul></div>
{f"<div><h3>Números para procurar na fonte</h3><ul class=lista>{detalhes}</ul></div>" if detalhes else ""}
</div>
</section>

<section id=empresas>
<h2>{"Empresa" if len(d.fornecedores) == 1 else "Empresas"}</h2>
<p class=explica>Cadastro atual na Receita Federal e punições na CGU. O cadastro pode ter mudado
depois dos contratos: confira a data de cada informação.</p>
{empresas}
</section>

<section id=contratos>
<h2>Contratos</h2>
<p class=explica>Como estão publicados no PNCP. Os documentos publicados junto costumam incluir
o contrato assinado ou a nota de empenho.</p>
{contratos}
</section>

<section id=conferir>
<h2>Como conferir</h2>
<ol class=passos>{conferir}</ol>
{f"<h3>Explicações que não são irregularidade</h3><ul class=lista>{alternativas}</ul>" if alternativas else ""}
</section>

<section id=pedido>
<h2>Peça os documentos ao órgão</h2>
<p class=explica>Pedido pela Lei de Acesso à Informação, para protocolar no e-SIC do órgão. O
texto é neutro: não diz o que o radar encontrou. Complete os campos entre colchetes.</p>
<ul class=lista>{documentos}</ul>
<div class=pedido><div class=barra><span>Texto do pedido</span>
<button type=button>Copiar pedido</button></div>
<pre id=texto-pedido>{_e(d.pedido_lai)}</pre></div>
</section>

<section id=fontes>
<h2>Fontes e limites deste dossiê</h2>
<p>Fontes consultadas: {_e(fontes)}.</p>
{falhas}
</section>

</div></main>
<footer><p>Gerado pelo Holofote {_e(d.versao)} em {d.gerado_em.strftime("%d/%m/%Y às %H:%M")}.
Software livre (licença MIT): https://github.com/imneli/holofote. {_e(d.aviso)}</p></footer>
<script>{_JS}</script>
</body></html>
"""
