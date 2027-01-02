"""Resumo em Markdown, pensado para virar o corpo de uma issue no GitHub (o "vigia").

Com `novos` preenchido (--novos-desde), lista só os indícios novos; sem ele, todos.
"""

from __future__ import annotations

import re

from holofote import __version__
from holofote.explicacao import explicar_alerta, numeros
from holofote.modelos import (
    Alerta,
    Relatorio,
    RelatorioRegional,
    Severidade,
    aviso_limite_contratos,
)
from holofote.radar.aditivos import aviso_termos
from holofote.radar.novidades import alertas_por_orgao
from holofote.radar.regras import nome_regra
from holofote.relatorio_html import _link_contrato, _nome_orgao
from holofote.util import formatar_reais

_SECAO = {
    Severidade.ALTA: "🔴 Indícios graves",
    Severidade.MEDIA: "🟠 Indícios médios",
    Severidade.BAIXA: "🟡 Indícios leves",
}
MAX_CONTRATOS = 5
# O GitHub recusa issues com mais de 65.536 caracteres; sobra folga para o rodapé do vigia.
LIMITE_CARACTERES = 60_000


def _texto(s: str) -> str:
    """Texto vindo dos dados, seguro para Markdown do GitHub: sem HTML, sem marcar pessoas
    (@fulano) e sem virar link para issues (#123)."""
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    s = re.sub(r"#(?=\d)", "&#35;", s)  # antes do "@", cuja entidade também tem "#"
    return s.replace("@", "&#64;")


def _contratos(alerta: Alerta) -> str:
    links = [f"[{c}]({_link_contrato(c)})" for c in alerta.contratos[:MAX_CONTRATOS]]
    resto = len(alerta.contratos) - MAX_CONTRATOS
    return ", ".join(links) + (f" e mais {resto}" if resto > 0 else "")


MAX_LINKS = 4


def _como_conferir(alerta: Alerta, numero: int | None, arquivo: str) -> str:
    """Bloco recolhido "Como conferir" (o mesmo conteúdo do relatório HTML, resumido)."""
    exp = explicar_alerta(alerta, numero, arquivo)
    g = exp.guia
    # os contratos já estão listados no alerta; aqui entram as outras fontes oficiais
    outros = [x for x in exp.links if "/app/contratos/" not in x.url][:MAX_LINKS]
    linhas = ["", "  <details><summary>Como conferir</summary>", ""]
    linhas += [f"  - {_texto(d)}" for d in exp.detalhes]
    linhas += [f"  - {c}" for c in g.conferir]
    if outros:
        linhas.append("  - Fontes: " + " · ".join(f"[{_texto(x.rotulo)}]({x.url})" for x in outros))
    if g.alternativas:
        linhas.append("  - Explicações comuns:")
        linhas += [f"    - {c}" for c in g.alternativas]
    linhas.append(f"  - Peça os documentos (LAI): `{exp.comando}`")
    linhas += ["", "  </details>"]
    return "\n".join(linhas)


def _alerta(
    alerta: Alerta,
    orgao: str | None,
    numero: int | None = None,
    *,
    explicar: bool = True,
    arquivo: str = "ANALISE.json",
) -> str:
    titulo = f"**{_texto(alerta.titulo)}** · _{nome_regra(alerta.regra)}_"
    linhas = [f"- {f'`#{numero}` ' if numero is not None else ''}{titulo}"]
    if orgao:
        linhas.append(f"  Órgão: {_texto(orgao)}")
    linhas.append(f"  {_texto(alerta.descricao)}")
    if alerta.contratos:
        linhas.append(f"  Contratos: {_contratos(alerta)}")
    texto = "  \n".join(linhas)
    if explicar:
        texto += "\n" + _como_conferir(alerta, numero, arquivo)
    return texto


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def gerar_markdown(
    rel: Relatorio | RelatorioRegional,
    limite: int = LIMITE_CARACTERES,
    arquivo: str = "ANALISE.json",
    numeracao: dict[int, int] | None = None,
) -> str:
    """Resumo em Markdown. Cada indício leva o número do `holofote lai`/`explicar` e um bloco
    recolhido "Como conferir". Passando de `limite` caracteres, os indícios menos graves
    perdem primeiro esse bloco e depois ficam de fora, e o texto diz quantos faltaram (o
    relatório HTML continua com todos). `arquivo` é a análise salva com --json, citada no
    comando do pedido de acesso à informação."""
    regional = isinstance(rel, RelatorioRegional)
    if regional:
        nomes = {r.orgao_cnpj: _nome_orgao(r.orgao_nome or r.orgao_cnpj) for r in rel.relatorios}
        nomes["rede"] = "vários órgãos (grupo de empresas ligadas)"
        onde = f"{len(rel.orgaos)} órgãos"
        contratos = sum(o.total_contratos for o in rel.orgaos)
        valor = sum(o.valor_total for o in rel.orgaos)
    else:
        nomes = {}
        onde = _nome_orgao(rel.orgao_nome or rel.orgao_cnpj)
        contratos, valor = rel.total_contratos, rel.valor_total

    todos = alertas_por_orgao(rel)
    num = numeros(rel) if numeracao is None else numeracao
    comparado = rel.novos is not None
    if comparado:
        ids = {id(a) for a in rel.novos}
        lista = [(o, a) for o, a in todos if id(a) in ids]
        qual = "novo" if len(lista) == 1 else "novos"
    else:
        lista, qual = todos, ""

    titulo = f"{len(lista)} {'indício' if len(lista) == 1 else 'indícios'}"
    titulo += f" {qual}" if qual else ""
    partes = [
        f"## 🔦 {titulo} · {_texto(onde)}",
        "",
        f"Período analisado: {rel.data_inicial:%d/%m/%Y} a {rel.data_final:%d/%m/%Y} · "
        f"{_plural(contratos, 'contrato', 'contratos')} · {formatar_reais(valor)}",
    ]
    if comparado:
        partes.append(
            f"Comparado com a análise anterior: {_plural(len(todos), 'indício', 'indícios')} "
            f"no total, {len(lista)} {'é novo' if len(lista) == 1 else 'são novos'}."
        )
    if rel.cnpjs_nao_verificados:
        partes.append(
            f"⚠️ {_plural(len(rel.cnpjs_nao_verificados), 'empresa', 'empresas')} sem "
            "cadastro verificado nesta rodada: alguns indícios podem aparecer só na próxima."
        )
    if aviso := aviso_limite_contratos(rel):
        partes.append(f"⚠️ {aviso}")
    if aviso := aviso_termos(len(rel.termos_nao_verificados), rel.termos_fora_do_limite):
        partes.append(f"⚠️ {aviso}")
    if not lista:
        partes += ["", "Nenhum indício novo. 🎉" if comparado else "Nenhum indício encontrado."]
    rodape = [
        "",
        f"> ⚠️ {_texto(rel.aviso)}",
        "",
        f"<sub>Gerado pelo [Holofote](https://github.com/imneli/holofote) {__version__}.</sub>",
        "",
    ]
    orcamento = limite - len("\n".join(partes + rodape)) - 300  # 300: aviso de corte
    fora = 0
    for sev in (Severidade.ALTA, Severidade.MEDIA, Severidade.BAIXA):
        do_grupo = [(o, a) for o, a in lista if a.severidade == sev]
        if not do_grupo:
            continue
        cabecalho = ["", f"### {_SECAO[sev]} ({len(do_grupo)})", ""]
        cabe = len("\n".join(cabecalho)) + 1 <= orcamento and not fora
        if cabe:
            partes += cabecalho
            orcamento -= len("\n".join(cabecalho)) + 1
        for o, a in do_grupo:
            args = (a, nomes.get(o) if regional else None, num.get(id(a)))
            texto = _alerta(*args, arquivo=arquivo)
            if cabe and not fora and len(texto) + 1 > orcamento:
                texto = _alerta(*args, explicar=False)  # sem o "Como conferir", mas presente
            if cabe and not fora and len(texto) + 1 <= orcamento:
                partes.append(texto)
                orcamento -= len(texto) + 1
            else:
                fora += 1
    if fora:
        partes += [
            "",
            f"_E mais {_plural(fora, 'indício', 'indícios')} que não "
            f"{'coube' if fora == 1 else 'couberam'} "
            "aqui (os menos graves): veja todos no relatório completo em HTML._",
        ]
    partes += rodape
    return "\n".join(partes)
