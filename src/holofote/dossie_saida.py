"""Os arquivos do dossiê: a pasta que a pessoa leva para a apuração.

dossie-alerta-6/
  index.html           a página, para abrir no navegador, imprimir ou salvar em PDF
  dossie.md            o mesmo conteúdo em Markdown, para colar num documento ou e-mail
  pedido-lai.txt       o pedido pela Lei de Acesso à Informação, pronto para o e-SIC
  linha-do-tempo.csv   os fatos datados, para planilha (separador ;, como o Excel em pt-BR)
  contratos.csv        os contratos, com valores e links
  dossie.json          tudo, para quem quiser processar
  LEIA-ME.txt          o que é cada arquivo e o aviso de uso responsável
"""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

from holofote.dossie import Dossie
from holofote.dossie_html import gerar_html
from holofote.explicacao import FONTES
from holofote.util import formatar_cnpj, formatar_reais

ARQUIVOS = (
    "index.html",
    "dossie.md",
    "pedido-lai.txt",
    "linha-do-tempo.csv",
    "contratos.csv",
    "dossie.json",
    "LEIA-ME.txt",
)


def _data(d) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def _doc(d: str) -> str:
    return formatar_cnpj(d) if len(d) == 14 else d


_COLUNAS_TEMPO = ("data", "fato", "detalhe", "fonte", "referencia", "destaque", "link")
_COLUNAS_CONTRATOS = (
    "contrato",
    "fornecedor",
    "documento_fornecedor",
    "objeto",
    "tipo",
    "processo",
    "assinatura",
    "fim_vigencia",
    "publicacao_pncp",
    "valor_global",
    "termos",
    "documentos",
    "link",
)


def _csv(colunas: tuple[str, ...], linhas: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=colunas, delimiter=";", lineterminator="\n")
    w.writeheader()
    w.writerows(linhas)
    return "\ufeff" + buf.getvalue()  # BOM: o Excel abre os acentos certos


def linha_do_tempo_csv(d: Dossie) -> str:
    return _csv(
        _COLUNAS_TEMPO,
        [
            {
                "data": e.data.isoformat(),
                "fato": e.titulo,
                "detalhe": e.detalhe,
                "fonte": FONTES[e.fonte].nome if e.fonte in FONTES else e.fonte,
                "referencia": e.quem or "",
                "destaque": "sim" if e.destaque else "",
                "link": e.link or "",
            }
            for e in d.linha_do_tempo
        ],
    )


def contratos_csv(d: Dossie) -> str:
    linhas = []
    for cd in d.contratos:
        c = cd.contrato
        linhas.append(
            {
                "contrato": cd.id,
                "fornecedor": c.fornecedor_nome if c else "",
                "documento_fornecedor": c.fornecedor_documento if c else "",
                "objeto": c.objeto if c else "",
                "tipo": (c.tipo or "") if c else "",
                "processo": cd.processo or "",
                "assinatura": c.data_assinatura.isoformat() if c and c.data_assinatura else "",
                "fim_vigencia": c.vigencia_fim.isoformat() if c and c.vigencia_fim else "",
                "publicacao_pncp": c.data_publicacao.isoformat() if c and c.data_publicacao else "",
                "valor_global": f"{c.valor_global:.2f}".replace(".", ",") if c else "",
                "termos": str(len(cd.termos)),
                "documentos": str(len(cd.documentos)),
                "link": cd.link,
            }
        )
    return _csv(_COLUNAS_CONTRATOS, linhas)


def markdown(d: Dossie) -> str:
    x, a = d.explicacao, d.alerta
    linhas = [
        f"# Dossiê do alerta {d.numero}: {a.titulo}",
        "",
        f"> **Indício não é prova.** {d.aviso.split('. ', 1)[1]}",
        "",
        a.descricao,
        "",
        f"- **Regra:** {d.nome_regra} (severidade {a.severidade.value})",
        f"- **Órgão:** {d.orgao_nome or d.orgao_cnpj}",
        f"- **Período analisado:** {_data(d.data_inicial)} a {_data(d.data_final)}",
        f"- **Análise:** `{d.arquivo_analise}`, alerta {d.numero}",
        "",
        "## Linha do tempo",
        "",
    ]
    if d.linha_do_tempo:
        linhas += ["| Data | Fato | Fonte |", "|---|---|---|"]
        for e in d.linha_do_tempo:
            fato = f"**{e.titulo}**" if e.destaque else e.titulo
            if e.detalhe:
                fato += f"<br>{e.detalhe}"
            fonte = FONTES[e.fonte].nome if e.fonte in FONTES else e.fonte
            linhas.append(f"| {_data(e.data)} | {fato.replace('|', '/')} | {fonte} |")
        linhas.append("")
        linhas.append("Em negrito, o que a regra aponta.")
    else:
        linhas.append("Sem datas: o dossiê foi montado sem consultar as fontes.")
    linhas += [
        "",
        "## O que a regra verificou",
        "",
        f"{x['o_que_verifica']} {x['por_que_importa']}",
    ]
    if d.precisao:
        linhas += ["", f"**Quanto confiar nesta regra.** {d.precisao.texto}"]
    if x["detalhes"]:
        linhas += ["", "Números para procurar na fonte:", ""] + [f"- {t}" for t in x["detalhes"]]

    linhas += ["", "## Empresas" if len(d.fornecedores) > 1 else "## Empresa", ""]
    for f in d.fornecedores:
        e = f.empresa
        linhas.append(f"### {f.nome} ({_doc(f.documento)})")
        linhas.append("")
        if e:
            if e.data_inicio_atividade:
                linhas.append(f"- Aberta em {_data(e.data_inicio_atividade)}")
            linhas.append(f"- Situação na Receita: {e.situacao_cadastral or '?'}")
            if e.capital_social is not None:
                linhas.append(f"- Capital social: {formatar_reais(e.capital_social)}")
            if e.cnae_principal:
                linhas.append(f"- Atividade principal: {e.cnae_principal}")
            if e.socios:
                linhas.append(
                    "- Sócios e administradores: "
                    + "; ".join(
                        f"{s.nome} ({s.qualificacao or '?'}"
                        + (f", desde {_data(s.data_entrada)})" if s.data_entrada else ")")
                        for s in e.socios
                    )
                )
        for s in f.sancoes:
            fim = _data(s.data_fim) if s.data_fim else "sem prazo"
            linhas.append(
                f"- Punição {s.cadastro.upper()} {s.codigo}: {s.categoria}, "
                f"{_data(s.data_inicio)} a {fim}, aplicada por {s.orgao_sancionador or '?'}"
            )
        for o in f.outros_alertas:
            linhas.append(f"- Outro alerta na análise: {o.numero}, {o.nome_regra}: {o.titulo}")
        linhas.append("")

    linhas += ["## Contratos", ""]
    for cd in d.contratos:
        c = cd.contrato
        if c:
            linhas.append(
                f"- [{cd.id}]({cd.link}): {formatar_reais(c.valor_global)}, assinado em "
                f"{_data(c.data_assinatura)}. {c.objeto}"
            )
            for doc in cd.documentos:
                linhas.append(f"  - Documento: [{doc.titulo}]({doc.url})")
        else:
            linhas.append(f"- [{cd.id}]({cd.link})")
    if d.contratos_sem_consulta:
        linhas.append(f"- e mais {d.contratos_sem_consulta} contratos (veja o relatório completo)")

    linhas += ["", "## Como conferir", ""] + [
        f"{i}. {t}" for i, t in enumerate(x["o_que_conferir"], start=1)
    ]
    if x["explicacoes_alternativas"]:
        linhas += ["", "Explicações que não são irregularidade:", ""] + [
            f"- {t}" for t in x["explicacoes_alternativas"]
        ]
    linhas += [
        "",
        "## Pedido pela Lei de Acesso à Informação",
        "",
        "```text",
        d.pedido_lai.rstrip(),
        "```",
        "",
        "## Fontes e limites",
        "",
        "Fontes consultadas: "
        + (", ".join(d.fontes_consultadas) if d.consultado else "nenhuma (só a análise salva)")
        + ".",
    ]
    if d.falhas:
        linhas += ["", "Não foi possível consultar:", ""] + [f"- {f}" for f in d.falhas]
    linhas += [
        "",
        "---",
        f"Gerado pelo Holofote {d.versao} em {d.gerado_em.strftime('%d/%m/%Y %H:%M')}. "
        "https://github.com/imneli/holofote",
    ]
    return "\n".join(linhas) + "\n"


def leia_me(d: Dossie) -> str:
    quando = d.gerado_em.strftime("%d/%m/%Y %H:%M")
    return f"""DOSSIÊ DO ALERTA {d.numero}: {d.alerta.titulo}
Gerado pelo Holofote {d.versao} em {quando}, a partir de {d.arquivo_analise}.

{d.aviso}

Este dossiê tem nomes reais de empresas e pessoas, tirados de dados públicos. Use-o para
apurar, não para publicar como está: quem publica é responsável por conferir cada fato e por
ouvir o órgão e as empresas.

Arquivos:
  index.html           a página do dossiê (abra no navegador; dá para imprimir ou salvar em PDF)
  dossie.md            o mesmo conteúdo em Markdown
  pedido-lai.txt       o pedido pela Lei de Acesso à Informação, para protocolar no e-SIC
  linha-do-tempo.csv   os fatos datados, para planilha
  contratos.csv        os contratos, com valores e links para o PNCP
  dossie.json          todos os dados do dossiê, para processar

Como cada regra funciona: https://github.com/imneli/holofote/blob/main/docs/regras-do-radar.md
"""


def arquivos(d: Dossie) -> dict[str, str]:
    """Nome do arquivo -> conteúdo."""
    return {
        "index.html": gerar_html(d),
        "dossie.md": markdown(d),
        "pedido-lai.txt": d.pedido_lai,
        "linha-do-tempo.csv": linha_do_tempo_csv(d),
        "contratos.csv": contratos_csv(d),
        "dossie.json": d.model_dump_json(indent=2),
        "LEIA-ME.txt": leia_me(d),
    }


def pasta_padrao(d: Dossie) -> str:
    return f"dossie-alerta-{d.numero}"


def escrever(d: Dossie, pasta: str | Path, *, zip_: bool = False) -> Path:
    """Escreve a pasta do dossiê (ou um .zip com ela). Devolve o caminho criado."""
    destino = Path(pasta)
    conteudo = arquivos(d)
    if zip_:
        arquivo = destino if destino.suffix == ".zip" else destino.with_suffix(".zip")
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        raiz = arquivo.stem
        with zipfile.ZipFile(arquivo, "w", zipfile.ZIP_DEFLATED) as z:
            for nome, texto in conteudo.items():
                z.writestr(f"{raiz}/{nome}", texto)
        return arquivo
    destino.mkdir(parents=True, exist_ok=True)
    for nome, texto in conteudo.items():
        (destino / nome).write_text(texto, encoding="utf-8")
    return destino
