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
from holofote.estilo import BASE, css_fontes
from holofote.explicacao import FONTES, oficial
from holofote.relatorio_html import _ICONE
from holofote.util import formatar_cnpj, formatar_reais

_SEV = {"alta": "Alta", "media": "Média", "baixa": "Baixa"}

_CSS = """
h1{font-size:clamp(36px,5.2vw,62px);max-width:18ch;line-height:.98}
.cabeca .aviso{border-left-color:var(--luz);color:var(--lapis)}
.cabeca .aviso b{color:var(--tinta)}
.conteudo>p,.conteudo li{max-width:68ch}
.conteudo>p{font:400 18px/1.55 var(--texto);margin:0 0 14px}
.explica{color:var(--lapis);font-size:15px;margin:6px 0 12px;max-width:68ch}
.conteudo h3{font-size:16px;font-weight:650;margin:24px 0 6px}
ul.lista{margin:6px 0 0;padding-left:18px;font:400 17px/1.55 var(--texto)}
ul.lista li{margin:3px 0}
ul.lista b{font-family:var(--sans);font-weight:600;font-size:15px}
.grade{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:8px 40px}
/* linha do tempo */
.tempo{list-style:none;margin:6px 0 0;padding:0}
.tempo li{display:grid;grid-template-columns:6.4em 20px minmax(0,1fr);gap:0 14px}
.tempo li::before{content:"";grid-column:2;grid-row:1/span 2;justify-self:center;width:1px;
background:var(--fio)}
.tempo li:first-child::before{margin-top:10px}
.tempo li:last-child::before{height:12px}
.tempo time{grid-column:1;text-align:right;color:var(--lapis);font-size:14px;padding-top:3px;
white-space:nowrap;font-variant-numeric:tabular-nums}
.tempo .ponto{grid-column:2;grid-row:1;justify-self:center;margin-top:8px;width:9px;height:9px;
border-radius:50%;background:var(--papel);border:1.5px solid var(--lapis);position:relative;z-index:1}
.tempo .fato{grid-column:3;padding:0 0 20px}
.tempo .fato b{font-weight:600;font-size:16px}
.tempo .fato small{display:block;font:400 16px/1.5 var(--texto);margin-top:2px}
.tempo .fato .fonte{display:block;font-size:13px;color:var(--lapis);margin-top:3px}
.tempo li.ev-contrato .ponto{border-color:var(--tinta);background:var(--tinta)}
.tempo li.destaque .ponto{width:13px;height:13px;margin-top:6px;border:0;background:var(--luz)}
.tempo li.destaque .fato b{background:var(--marca-texto);-webkit-box-decoration-break:clone;
box-decoration-break:clone;padding:0 .25em;margin:0 -.25em}
.tempo li.intervalo::before{width:2px;background:repeating-linear-gradient(var(--luz) 0 5px,
transparent 5px 10px)}
.tempo li.intervalo .gap{grid-column:3;margin:-8px 0 16px;font-stretch:85%;font-weight:700;
font-size:16px}
.tempo li.futuro time,.tempo li.futuro .fato{opacity:.7}
@media (max-width:620px){.tempo li{grid-template-columns:5.4em 14px minmax(0,1fr);gap:0 10px}}
/* empresa e contratos */
.empresa{padding:0 0 24px;margin:0 0 24px;border-bottom:1px solid var(--fio)}
.empresa:last-child{border-bottom:0;margin-bottom:0}
.empresa>h3:first-child{margin:0;font-size:21px;font-weight:650;line-height:1.25}
.empresa .doc{color:var(--lapis);font-size:14px;margin:4px 0 14px;font-variant-numeric:tabular-nums}
dl.dados{display:grid;grid-template-columns:minmax(9em,auto) minmax(0,1fr);margin:0;font-size:15px;
border-top:1px solid var(--fio)}
dl.dados dt,dl.dados dd{padding:7px 0;border-bottom:1px solid var(--fio);margin:0}
dl.dados dt{color:var(--lapis);padding-right:16px}
dl.dados dd{overflow-wrap:anywhere}
@media (max-width:560px){dl.dados{grid-template-columns:1fr}dl.dados dt{border:0;padding-bottom:0}}
.marcador{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:650;
color:var(--alta);margin-left:8px}
.marcador::before{content:"";width:8px;height:8px;background:currentColor}
.contrato{padding:16px 0 22px;border-bottom:1px solid var(--fio);break-inside:avoid}
.contrato:first-child{padding-top:0}
.contrato:last-child{border-bottom:0}
.contrato h3{margin:0;font-size:15px;font-weight:500;overflow-wrap:anywhere}
.contrato .valor{font-stretch:80%;font-size:30px;font-weight:700;margin:4px 0 0;
font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.contrato .objeto{font:400 18px/1.5 var(--texto);margin:2px 0 14px}
.docs{margin:8px 0 0;padding:0;list-style:none}
.docs li{margin:5px 0;padding-left:20px;position:relative;font-size:15px}
.docs li::before{content:"";position:absolute;left:1px;top:.3em;width:10px;height:13px;
border:1.5px solid var(--lapis);border-radius:1px}
/* como conferir: uma sequência de verdade */
.passos{counter-reset:p;list-style:none;padding:0;margin:0}
.passos li{counter-increment:p;display:grid;grid-template-columns:2.2em minmax(0,1fr);
padding:10px 0;border-bottom:1px solid var(--fio);font:400 17px/1.5 var(--texto)}
.passos li::before{content:counter(p);font:800 22px/1.1 var(--sans);font-stretch:75%;
color:var(--marinho)}
.confianca{margin:18px 0 4px;padding:2px 0 2px 14px;border-left:3px solid var(--marinho);
font:400 17px/1.5 var(--texto);max-width:66ch}
.confianca b{font-family:var(--sans);font-size:15px;font-weight:650}
/* pedido: uma carta, não código */
.pedido{margin-top:18px;max-width:70ch}
.pedido .barra{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:0 0 8px}
.pedido .barra span{color:var(--lapis);font-size:14px}
.pedido pre{white-space:pre-wrap;font:400 16px/1.6 var(--texto);background:var(--papel);
border:1px solid var(--fio);border-top:3px solid var(--fio-forte);padding:22px 26px;margin:0;
max-height:34em;overflow:auto}
.pedido button{font:inherit;font-size:15px;font-weight:650;padding:8px 16px;border-radius:3px;
border:0;background:#0b1d33;color:#fff;cursor:pointer;min-height:40px}
@media (prefers-color-scheme:dark){.pedido button{background:var(--luz);color:#0b1d33}}
.falhas{color:var(--media)}
code{font:500 14px var(--sans);background:var(--trilho);padding:1px 5px;border-radius:3px}
@media print{body{font-size:11pt}
.empresa,.contrato,.tempo li,.confianca,.passos li{break-inside:avoid}
h2,h3{break-after:avoid}.pedido button{display:none}
.pedido pre{max-height:none;overflow:visible;max-width:none}
main a[href^="http"]::after{content:" (" attr(href) ")";font-size:8.5pt;color:#555;
overflow-wrap:anywhere}}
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
            quem = f", contrato {_e(e.quem)}"
        itens.append(
            f'<li class="{" ".join(classes)}"><time datetime="{e.data.isoformat()}">'
            f"{_data(e.data)}</time><span class=ponto></span>"
            f"<div class=fato><b>{titulo}</b>{detalhe}<span class=fonte>{_e(fonte)}{quem}"
            f"{', previsto' if e.data > hoje else ''}</span></div></li>"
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
            f". {_link(FONTES['receita'].url + '?cnpj=' + f.documento, 'Comprovante na Receita')}"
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
            f"{', ' + _e(x.tipo).lower() if x.tipo else ''}"
            f"{', publicado em ' + _data(x.publicado_em) if x.publicado_em else ''}</li>"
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
        ("Alerta", f"{d.numero} de {_e(d.arquivo_analise)}"),
        ("Severidade", f"<span class='sev {sev}'>{_SEV[sev]}</span>"),
        ("Regra", _e(d.nome_regra)),
        ("Órgão", _e(orgao)),
        ("Período", f"{_data(d.data_inicial)} a {_data(d.data_final)}"),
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
    topo_itens = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in ficha_topo)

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

    def secao(ident: str, titulo: str, corpo: str, nota: str = "") -> str:
        nota = f"<p>{nota}</p>" if nota else ""
        return (
            f'<section class="secao" id="{ident}"><div class="rotulo"><h2>{titulo}</h2>{nota}'
            f'</div><div class="conteudo">{corpo}</div></section>'
        )

    regra = (
        f"<p>{_e(x['o_que_verifica'])} {_e(x['por_que_importa'])}</p>{confianca}"
        f"<div class=grade><div><h3>De onde vieram os dados</h3><ul class=lista>{caminho}</ul>"
        "</div>"
        + (
            f"<div><h3>Números para procurar na fonte</h3><ul class=lista>{detalhes}</ul></div>"
            if detalhes
            else ""
        )
        + "</div>"
    )
    conferir_html = f"<ol class=passos>{conferir}</ol>" + (
        f"<h3>Explicações que não são irregularidade</h3><ul class=lista>{alternativas}</ul>"
        if alternativas
        else ""
    )
    pedido = (
        f"<ul class=lista>{documentos}</ul><div class=pedido><div class=barra>"
        "<span>Texto do pedido</span><button type=button>Copiar pedido</button></div>"
        f"<pre id=texto-pedido>{_e(d.pedido_lai)}</pre></div>"
    )
    corpo = (
        secao(
            "linha-do-tempo",
            "Linha do tempo",
            _linha_do_tempo(d),
            "Os fatos datados deste alerta, nas fontes oficiais. Marcado, o que a regra aponta.",
        )
        + secao("regra", "O que a regra verificou", regra)
        + secao(
            "empresas",
            "Empresa" if len(d.fornecedores) == 1 else "Empresas",
            empresas,
            "Cadastro atual na Receita Federal e punições na CGU. O cadastro pode ter mudado "
            "depois dos contratos: confira a data de cada informação.",
        )
        + secao(
            "contratos",
            "Contratos",
            contratos,
            "Como estão publicados no PNCP. Os documentos publicados junto costumam incluir o "
            "contrato assinado ou a nota de empenho.",
        )
        + secao("conferir", "Como conferir", conferir_html)
        + secao(
            "pedido",
            "Peça os documentos ao órgão",
            pedido,
            "Pedido pela Lei de Acesso à Informação, para protocolar no e-SIC do órgão. O texto "
            "é neutro: não diz o que o radar encontrou. Complete os campos entre colchetes.",
        )
        + secao(
            "fontes",
            "Fontes e limites",
            f"<p>Fontes consultadas: {_e(fontes)}.</p>{falhas}",
        )
    )

    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>{_e(titulo_pagina)}</title>
<style>{css_fontes()}{BASE}{_CSS}</style></head>
<body><div class="folha">
<header class="cabeca">
<div class="linha"><span class="marca">{_ICONE}holofote</span>
<span class="tipo">Dossiê de apuração</span></div>
<dl class="ficha">{topo_itens}</dl>
<h1>{_e(a.titulo)}</h1>
<p class="lide">{_e(a.descricao)}</p>
<div class="aviso"><b>Indício não é prova.</b> {_e(d.aviso.split(". ", 1)[1])}</div>
</header>
<main>
{corpo}
</main>
<footer class="rodape"><p>Gerado pelo Holofote {_e(d.versao)} em
{d.gerado_em.strftime("%d/%m/%Y às %H:%M")}. Software livre (licença MIT):
github.com/imneli/holofote.</p><p>{_e(d.aviso)}</p></footer>
</div>
<script>{_JS}</script>
</body></html>
"""
