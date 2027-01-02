"""Linha de comando do Holofote.

holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30
holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30 --json
holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30 --html relatorio.html
holofote rede CNPJ_1 CNPJ_2 CNPJ_3 --de 2024-01-01 --ate 2024-06-30 --html regiao.html
holofote orgaos "Uberlândia MG"
holofote radar --municipio "Uberlândia MG" --de 2024-01-01 --ate 2024-06-30
holofote rede --municipios "Uberlândia MG" "Araguari MG" --de 2024-01-01 --ate 2024-06-30
holofote rede --municipios "Uberlândia MG" --vizinhos --de 2024-01-01 --ate 2024-06-30
holofote vizinhos "Uberlândia MG"
holofote precisao analise.json --rotulos rotulos.jsonl --para-conferir conferir.csv
holofote explicar analise.json --alerta 3
holofote avisar analise.json --telegram --link https://github.com/voce/vigia/issues/7
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from holofote import __version__
from holofote.avisos import ErroAviso
from holofote.explicacao import numeros
from holofote.fontes import IBGE, PNCP
from holofote.fontes.ibge import NIVEIS_REGIAO
from holofote.http import ErroFonte
from holofote.localizar import (
    MAXIMO_VIZINHAS_PADRAO,
    ErroMunicipio,
    cidades_vizinhas,
    escolher_vizinhas,
    fatia_da_prefeitura,
    maiores_orgaos_municipais,
    orgaos_da_cidade,
    prefeitura,
)
from holofote.modelos import (
    Municipio,
    OrgaoPublico,
    Relatorio,
    RelatorioRegional,
    Vizinhanca,
    aviso_limite_contratos,
)
from holofote.radar import REGRAS, analisar_orgao
from holofote.radar.aditivos import aviso_termos
from holofote.radar.novidades import carregar_relatorio, marcar_novos
from holofote.radar.regional import MAXIMO_ORGAOS, analisar_regiao
from holofote.radar.regras import nome_regra
from holofote.relatorio_html import gerar_html, gerar_html_regional
from holofote.relatorio_md import gerar_markdown
from holofote.util import formatar_reais

_ICONE = {"alta": "🔴", "media": "🟠", "baixa": "🟡"}
_ORDEM_SEVERIDADE = {"baixa": 0, "media": 1, "alta": 2}


def _filtrar_por_severidade(
    rel: Relatorio | RelatorioRegional, severidade: str | None
) -> Relatorio | RelatorioRegional:
    """Cópia para exibição com só os alertas da severidade pedida ou mais graves.

    O modelo original fica intacto: o JSON e a análise salva continuam completos, e a
    numeração dos alertas é preservada (ver `numeros`)."""
    if severidade is None:
        return rel
    minimo = _ORDEM_SEVERIDADE[severidade]

    def manter(alerta) -> bool:
        return _ORDEM_SEVERIDADE[alerta.severidade.value] >= minimo

    def filtrar_relatorio(r: Relatorio) -> Relatorio:
        dados = {"alertas": [a for a in r.alertas if manter(a)]}
        if r.novos is not None:
            dados["novos"] = [a for a in r.novos if manter(a)]
        return r.model_copy(update=dados)

    if isinstance(rel, Relatorio):
        return filtrar_relatorio(rel)
    relatorios = [filtrar_relatorio(r) for r in rel.relatorios]
    dados = {
        "relatorios": relatorios,
        "alertas_rede": [a for a in rel.alertas_rede if manter(a)],
        "grupos": [g for g in rel.grupos if _ORDEM_SEVERIDADE[g.severidade.value] >= minimo],
        "orgaos": [
            o.model_copy(update={"alertas": len(r.alertas)})
            for o, r in zip(rel.orgaos, relatorios, strict=True)
        ],
    }
    if rel.novos is not None:
        dados["novos"] = [a for a in rel.novos if manter(a)]
    return rel.model_copy(update=dados)


def imprimir(rel: Relatorio) -> None:
    print(f"\n🔦 Holofote — {rel.orgao_nome or rel.orgao_cnpj}")
    print(f"   {rel.data_inicial:%d/%m/%Y} a {rel.data_final:%d/%m/%Y}")
    print(f"   {rel.total_contratos} contratos, {formatar_reais(rel.valor_total)}")
    if rel.cadastro_consultado:
        verificados = rel.fornecedores_pj - len(rel.cnpjs_nao_verificados)
        print(
            f"   cadastro verificado: {verificados} de {rel.fornecedores_pj} empresas fornecedoras"
        )
    else:
        print("   cadastro da Receita não consultado (nenhuma regra escolhida usa)")
    if rel.lista_sancoes:
        print(f"   empresas punidas (CEIS/CNEP, CGU): lista de {rel.lista_sancoes:%d/%m/%Y}")
    else:
        print("   ⚠️  lista de empresas punidas (CEIS/CNEP) não consultada")
    if rel.lista_cmed:
        print(f"   preços de remédios: {rel.lista_cmed}")
    if rel.diario_oficial:
        print(f"   {rel.diario_oficial}")
    if rel.doacoes_eleitorais:
        print(f"   {rel.doacoes_eleitorais}")
    if rel.contratacao_direta:
        print(f"   {rel.contratacao_direta}")
    print()
    if aviso := aviso_limite_contratos(rel):
        print(f"⚠️  {aviso}\n")
    if aviso := aviso_termos(len(rel.termos_nao_verificados), rel.termos_fora_do_limite):
        print(f"⚠️  {aviso}\n")
    if rel.cnpjs_nao_verificados:
        print(
            f"⚠️  Não foi possível consultar {len(rel.cnpjs_nao_verificados)} CNPJ(s); "
            "rode de novo para completar a análise.\n"
        )
    if rel.ranking:
        print("🏆 Fornecedores com mais indícios")
        for i, r in enumerate(rel.ranking[:5], start=1):
            print(f"   {i}. {r.nome} — {r.pontos} pts ({', '.join(map(nome_regra, r.regras))})")
        print()
    alertas = rel.alertas if rel.novos is None else rel.novos
    if rel.novos is not None:
        print(
            f"🆕 {len(rel.novos)} de {len(rel.alertas)} indício(s) são novos "
            "desde a última análise\n"
        )
    if not alertas:
        print("Nada novo." if rel.novos is not None else "Nenhum indício pelas regras atuais.")
    for a in alertas:
        print(f"{_ICONE[a.severidade]} [{nome_regra(a.regra)}] {a.titulo}")
        print(f"   {a.descricao}")
        if diario := a.evidencias.get("diario"):
            print(f"   diário oficial: {diario}")
        print(f"   contratos: {', '.join(a.contratos[:5])}{' …' if len(a.contratos) > 5 else ''}\n")
    print(f"⚠️  {rel.aviso}")


def imprimir_regional(rel: RelatorioRegional) -> None:
    print(f"\n🔦 Holofote — análise regional de {len(rel.orgaos)} órgãos")
    print(f"   {rel.data_inicial:%d/%m/%Y} a {rel.data_final:%d/%m/%Y}\n")
    for o in rel.orgaos:
        print(f"   • {o.nome or o.cnpj}: {o.total_contratos} contratos, {o.alertas} alertas")
    if rel.cnpjs_nao_verificados:
        print(
            f"\n⚠️  Não foi possível consultar {len(rel.cnpjs_nao_verificados)} CNPJ(s); "
            "rode de novo para completar a análise."
        )
    if aviso := aviso_limite_contratos(rel):
        print(f"\n⚠️  {aviso}")
    if aviso := aviso_termos(len(rel.termos_nao_verificados), rel.termos_fora_do_limite):
        print(f"\n⚠️  {aviso}")
    em_varios = [r for r in rel.ranking if len(r.orgaos) >= 2]
    if em_varios:
        print("\n🏆 Fornecedores com indícios em mais de um órgão")
        for i, r in enumerate(em_varios[:10], start=1):
            print(f"   {i}. {r.nome} — {r.pontos} pts em {len(r.orgaos)} órgãos")
    print(f"\n🕸️  {len(rel.alertas_rede)} grupo(s) de empresas ligadas atuando em vários órgãos")
    for a in rel.alertas_rede:
        print(f"{_ICONE[a.severidade]} {a.titulo}")
        print(f"   {a.descricao}\n")
    if rel.novos is not None:
        print(f"🆕 {len(rel.novos)} indício(s) novo(s) desde a análise anterior")
        for a in rel.novos:
            print(f"{_ICONE[a.severidade]} [{nome_regra(a.regra)}] {a.titulo}")
            print(f"   {a.descricao}\n")
    print(f"⚠️  {rel.aviso}")


def _progresso(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _criar_pasta(caminho: str) -> None:
    """Cria a pasta do arquivo de saída, se faltar (ex.: vitrine/index.html)."""
    Path(caminho).parent.mkdir(parents=True, exist_ok=True)


def _salvar(caminho: str, conteudo: str) -> None:
    _criar_pasta(caminho)
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(conteudo)
    print(f"📄 Relatório salvo em {caminho}", file=sys.stderr)


def _datas(cmd: argparse.ArgumentParser, obrigatorias: bool = True) -> None:
    ajuda = "AAAA-MM-DD" if obrigatorias else "AAAA-MM-DD (padrão: últimos 90 dias)"
    cmd.add_argument("--de", type=date.fromisoformat, required=obrigatorias, help=ajuda)
    cmd.add_argument("--ate", type=date.fromisoformat, required=obrigatorias, help=ajuda)


def _limite(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument(
        "--max-contratos",
        type=int,
        default=2000,
        metavar="N",
        help="máximo de contratos por órgão (padrão: 2000); se o período tiver mais, o "
        "relatório avisa que os demais ficaram de fora",
    )


def _saidas(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--json", action="store_true", help="saída em JSON")
    cmd.add_argument("--html", metavar="ARQUIVO", help="salva um relatório HTML")
    cmd.add_argument("--csv", metavar="ARQUIVO", help="salva os alertas em CSV")
    cmd.add_argument(
        "--markdown",
        metavar="ARQUIVO",
        help="salva um resumo em Markdown (ex.: corpo de uma issue no GitHub)",
    )
    cmd.add_argument(
        "--analise-salva",
        metavar="ARQUIVO.json",
        default="ANALISE.json",
        help="com --markdown: onde a análise em JSON fica salva, para o comando do pedido de "
        "acesso à informação de cada indício (padrão: ANALISE.json)",
    )
    cmd.add_argument(
        "--novos-desde",
        metavar="ANTERIOR.json",
        help="compara com uma análise anterior salva com --json e destaca só os indícios novos",
    )
    cmd.add_argument(
        "--severidade",
        choices=["alta", "media", "baixa"],
        help="mostra só os indícios desta severidade ou mais graves (ex.: media inclui alta); "
        "vale para terminal, CSV, Markdown e HTML; o JSON e a análise salva continuam completos",
    )


def _texto_csv(valor: str) -> str:
    """Impede que o Excel interprete como fórmula um texto vindo de dados externos.

    Veja https://owasp.org/www-community/attacks/CSV_Injection."""
    return f"'{valor}" if valor.startswith(("=", "+", "-", "@")) else valor


def _salvar_csv(caminho: str, rel: Relatorio | RelatorioRegional) -> None:
    """Exporta um alerta por linha, incluindo os relatórios individuais da região.

    Usa ``;`` como separador: é o que o Excel em português espera ao abrir com dois cliques."""
    relatorios = [rel] if isinstance(rel, Relatorio) else rel.relatorios
    alertas = [(r.orgao_nome or r.orgao_cnpj, a) for r in relatorios for a in r.alertas]
    if isinstance(rel, RelatorioRegional):
        alertas += [("rede", a) for a in rel.alertas_rede]
    colunas = ["orgao", "severidade", "regra", "titulo", "descricao", "fornecedores", "contratos"]
    _criar_pasta(caminho)
    with open(caminho, "w", encoding="utf-8-sig", newline="") as arquivo:
        escritor = csv.DictWriter(arquivo, fieldnames=colunas, delimiter=";")
        escritor.writeheader()
        for orgao, alerta in alertas:
            linha = {
                "orgao": orgao,
                "severidade": alerta.severidade.value,
                "regra": nome_regra(alerta.regra),
                "titulo": alerta.titulo,
                "descricao": alerta.descricao,
                "fornecedores": ", ".join(alerta.fornecedores),
                "contratos": ", ".join(alerta.contratos),
            }
            escritor.writerow({coluna: _texto_csv(valor) for coluna, valor in linha.items()})
    print(f"📄 Alertas salvos em {caminho}", file=sys.stderr)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="holofote", description="Radar de indícios em contratações públicas"
    )
    p.add_argument("--version", action="version", version=f"holofote {__version__}")
    sub = p.add_subparsers(dest="comando", required=True)

    r = sub.add_parser("radar", help="analisa os contratos de um órgão")
    r.add_argument("cnpj_orgao", nargs="?", help="CNPJ do órgão (ou use --municipio)")
    r.add_argument(
        "--municipio",
        metavar="CIDADE",
        help='analisa a prefeitura da cidade, sem precisar do CNPJ (ex.: "Uberlândia MG")',
    )
    r.add_argument(
        "--regras",
        nargs="*",
        choices=sorted(
            [
                *REGRAS,
                "empresa_punida",
                "aditivo_acima_do_limite",
                "remedio_acima_do_teto_cmed",
                "combustivel_acima_da_anp",
                "contrato_fora_do_pncp",
                "socio_doou_a_eleito",
                "contratacao_direta_sem_pncp",
            ]
        ),
        help="padrão: todas",
    )
    r.add_argument(
        "--ia",
        action="store_true",
        help="compara o ramo (CNAE) de cada empresa com o que ela vendeu usando o Claude "
        "(opcional, tem custo; requer `uv sync --extra ia` e credencial da Anthropic)",
    )
    _datas(r)
    _limite(r)
    _saidas(r)

    rede = sub.add_parser(
        "rede", help="cruza vários órgãos (ex.: prefeituras vizinhas) atrás de grupos de empresas"
    )
    rede.add_argument("cnpjs_orgaos", nargs="*", metavar="CNPJ_ORGAO", help="2 a 15 órgãos")
    rede.add_argument(
        "--municipios",
        nargs="+",
        metavar="CIDADE",
        default=[],
        help='usa a prefeitura de cada cidade (ex.: "Uberlândia MG" "Araguari MG")',
    )
    rede.add_argument(
        "--cidade-inteira",
        action="store_true",
        help="com --municipios: inclui todos os órgãos municipais (câmara, autarquias...), "
        "não só a prefeitura",
    )
    rede.add_argument(
        "--vizinhos",
        nargs="?",
        const="imediata",
        choices=list(NIVEIS_REGIAO),
        metavar="NIVEL",
        help="com --municipios: inclui as cidades da mesma região geográfica do IBGE, das "
        "mais populosas para as menos. NIVEL: imediata (padrão, a área de influência da "
        "cidade, em geral 5 a 15 cidades) ou intermediaria (dezenas de cidades)",
    )
    rede.add_argument(
        "--max-vizinhos",
        type=int,
        default=MAXIMO_VIZINHAS_PADRAO,
        metavar="N",
        help=f"com --vizinhos: no máximo N cidades vizinhas (padrão: {MAXIMO_VIZINHAS_PADRAO}). "
        "Cada cidade a mais são dezenas de consultas ao PNCP",
    )
    _datas(rede)
    _limite(rede)
    _saidas(rede)

    orgaos = sub.add_parser(
        "orgaos", help='lista os órgãos públicos de uma cidade e seus CNPJs (ex.: "Uberlândia MG")'
    )
    orgaos.add_argument("cidade")
    orgaos.add_argument(
        "--todos", action="store_true", help="inclui órgãos estaduais e federais na cidade"
    )
    _datas(orgaos, obrigatorias=False)
    orgaos.add_argument("--json", action="store_true", help="saída em JSON")

    viz = sub.add_parser(
        "vizinhos",
        help='lista as cidades da mesma região do IBGE (ex.: "Uberlândia MG"), para o rede',
    )
    viz.add_argument("cidade")
    viz.add_argument(
        "--nivel",
        choices=list(NIVEIS_REGIAO),
        default="imediata",
        help="imediata (padrão: a área de influência da cidade) ou intermediaria (maior)",
    )
    viz.add_argument("--json", action="store_true", help="saída em JSON")

    vit = sub.add_parser(
        "vitrine",
        help="página pública de um vigia: só números, sem nomes de empresas ou pessoas",
    )
    vit.add_argument("analise", metavar="ANALISE.json", help="análise salva com --json")
    vit.add_argument("--titulo", required=True, help='nome do lugar, ex.: "São Paulo (SP)"')
    vit.add_argument(
        "--historico",
        metavar="ARQUIVO.jsonl",
        help="guarda o resumo da semana neste arquivo e mostra a evolução",
    )
    vit.add_argument("--html", metavar="ARQUIVO", required=True, help="onde salvar a página")

    ind = sub.add_parser(
        "indice",
        help="página de entrada da vitrine: um cartão por cidade (lê PASTA/<slug>/historico.jsonl)",
    )
    ind.add_argument("pasta", metavar="PASTA", help="pasta do site")
    ind.add_argument(
        "--cidades",
        metavar="ARQUIVO.json",
        required=True,
        help='lista [{"slug": "sao-paulo", "titulo": "São Paulo (SP)"}, ...]',
    )

    lai = sub.add_parser(
        "lai",
        help="escreve o pedido de acesso à informação (LAI) para conferir um alerta",
        description="Sem --alerta, lista os alertas numerados da análise. Com --alerta N, "
        "escreve o pedido à prefeitura (Lei 12.527/2011) com os documentos que confirmam ou "
        "derrubam aquele indício, pronto para protocolar no e-SIC. O texto é neutro: pede "
        "documentos, não acusa ninguém. Não é orientação jurídica.",
    )
    lai.add_argument("analise", metavar="ANALISE.json", help="análise salva com --json")
    lai.add_argument("--alerta", type=int, metavar="N", help="número do alerta (veja a lista)")
    lai.add_argument("--saida", metavar="ARQUIVO", help="salva o pedido num arquivo de texto")

    pre = sub.add_parser(
        "precisao",
        help="mede a precisão de cada regra cruzando alertas com rótulos de conferência manual",
        description="Cruza os alertas de uma ou mais análises (salvas com --json) com um "
        "arquivo de rótulos (JSON Lines ou a planilha CSV preenchida) e mostra, por regra, "
        "quantos alertas foram conferidos e quantos se confirmaram, com o intervalo de Wilson "
        "de 95%. 'Confirmado' quer dizer que o fato apontado existe nos documentos, não que "
        "houve irregularidade. Com --para-conferir, gera a planilha dos alertas ainda sem "
        "rótulo, numa ordem sorteada por regra. Veja docs/precisao.md.",
    )
    pre.add_argument(
        "analises", nargs="+", metavar="ANALISE.json", help="análises salvas com --json"
    )
    pre.add_argument(
        "--rotulos",
        metavar="ARQUIVO",
        help="rótulos em .jsonl ou .csv (sem ele, só lista os alertas e seus ids)",
    )
    pre.add_argument(
        "--para-conferir",
        metavar="ARQUIVO.csv",
        help="salva a planilha dos alertas ainda sem rótulo, em ordem sorteada por regra",
    )
    pre.add_argument(
        "--por-regra", type=int, metavar="N", help="com --para-conferir: até N alertas por regra"
    )
    pre.add_argument("--semente", type=int, default=2026, help="semente do sorteio (padrão: 2026)")
    pre.add_argument(
        "--regras",
        nargs="+",
        metavar="REGRA",
        help="com --para-conferir: só estas regras (ex.: empresa_punida aditivo_acima_do_limite)",
    )
    pre.add_argument("--json", action="store_true", help="saída em JSON")
    pre.add_argument(
        "--markdown", metavar="ARQUIVO", help="salva a tabela agregada em Markdown (só números)"
    )

    exp = sub.add_parser(
        "explicar",
        help="explica um alerta: o que a regra verifica, de onde vieram os dados e o que conferir",
        description="Sem --alerta, lista os alertas numerados da análise (a mesma numeração do "
        "lai e das âncoras #alerta-N do relatório HTML). Com --alerta N, mostra o que a regra "
        "verifica, a fonte de cada dado, os links oficiais, o que conferir, as explicações "
        "alternativas comuns e o comando do pedido de acesso à informação.",
    )
    exp.add_argument("analise", metavar="ANALISE.json", help="análise salva com --json")
    exp.add_argument("--alerta", type=int, metavar="N", help="número do alerta (veja a lista)")

    dos = sub.add_parser(
        "dossie",
        help="monta o dossiê de um alerta: linha do tempo, empresa, contratos, documentos e LAI",
        description="Junta numa pasta tudo o que é preciso para apurar um alerta: a linha do "
        "tempo (abertura da empresa, sócios, punições, contratos, aditivos), a ficha da empresa "
        "na Receita e na CGU, os contratos completos no PNCP com os documentos publicados, o que "
        "conferir e o pedido pela Lei de Acesso à Informação. Consulta o PNCP, a Receita e a CGU "
        "(use --sem-consulta para montar só com a análise salva). O dossiê tem nomes reais: é "
        "para apuração, não para publicar como está.",
    )
    dos.add_argument("analise", metavar="ANALISE.json", nargs="?", help="análise salva com --json")
    dos.add_argument("--alerta", type=int, metavar="N", help="número do alerta (veja a lista)")
    dos.add_argument(
        "--saida",
        metavar="PASTA",
        help="onde criar o dossiê (padrão: dossie-alerta-N na pasta atual)",
    )
    dos.add_argument("--zip", action="store_true", help="cria um arquivo .zip em vez da pasta")
    dos.add_argument(
        "--sem-consulta",
        action="store_true",
        help="não consulta a internet: usa só o que a análise salva guarda",
    )
    dos.add_argument(
        "--demo",
        action="store_true",
        help="usa a prefeitura fictícia da demonstração, sem internet",
    )

    av = sub.add_parser(
        "avisar",
        help="manda os indícios novos de uma análise para o Telegram, um webhook ou e-mail",
        description="Manda um resumo curto dos indícios novos (análise feita com --novos-desde) "
        "ou de todos (sem comparação). Sem indício novo, nada é enviado. Tokens, URLs de "
        "webhook e senhas vêm só de variáveis de ambiente: veja docs/vigia.md.",
    )
    av.add_argument("analise", metavar="ANALISE.json", help="análise salva com --json")
    av.add_argument(
        "--telegram",
        action="store_true",
        help="envia pelo bot do Telegram (HOLOFOTE_TELEGRAM_TOKEN e HOLOFOTE_TELEGRAM_CHAT)",
    )
    av.add_argument(
        "--webhook",
        action="store_true",
        help="faz um POST JSON em HOLOFOTE_WEBHOOK_URL (Discord, Slack ou sistema próprio)",
    )
    av.add_argument(
        "--formato",
        choices=["json", "discord", "slack"],
        default="json",
        help="com --webhook: formato do corpo (padrão: json)",
    )
    av.add_argument(
        "--email",
        action="store_true",
        help="envia por SMTP com TLS (HOLOFOTE_SMTP_HOST, HOLOFOTE_SMTP_USUARIO, "
        "HOLOFOTE_SMTP_SENHA, HOLOFOTE_EMAIL_PARA)",
    )
    av.add_argument("--link", metavar="URL", help="link do relatório completo (issue, execução)")
    av.add_argument("--titulo", metavar="NOME", help='nome do lugar, ex.: "Uberlândia (MG)"')
    av.add_argument(
        "--sempre",
        action="store_true",
        help='avisa mesmo sem indício novo ("nada de novo"), para saber que o vigia rodou',
    )
    av.add_argument("--previa", action="store_true", help="só mostra a mensagem, sem enviar nada")

    demo = sub.add_parser(
        "demo", help="roda o radar numa prefeitura fictícia, sem internet (para experimentar)"
    )
    demo.add_argument(
        "--rede", action="store_true", help="análise regional de três prefeituras fictícias"
    )
    _saidas(demo)

    sub.add_parser(
        "mcp",
        help="inicia o servidor MCP por stdio (o mesmo que holofote-mcp), para assistentes de IA",
    )
    return p


def imprimir_orgaos(municipio, orgaos, todos: bool) -> None:
    print(
        f"\n🏛️  Órgãos públicos em {municipio.nome} ({municipio.uf}), IBGE {municipio.codigo_ibge}"
    )
    principal = prefeitura(orgaos, municipio.nome)
    mostrados = [o for o in orgaos if todos or o.municipal or o.esfera == "N"]
    esfera = {"M": "municipal", "E": "estadual", "F": "federal", "D": "distrital", "N": "outro"}
    for o in mostrados:
        marca = "  ⭐" if principal and o.cnpj == principal.cnpj else ""
        print(
            f"   {o.cnpj}  {o.nome} ({esfera.get(o.esfera or '', 'outro')}, "
            f"{o.contratacoes} {'contratação' if o.contratacoes == 1 else 'contratações'}){marca}"
        )
    if not mostrados:
        print("   Nenhum órgão publicou contratações no período. Tente um período maior.")
    ocultos = len(orgaos) - len(mostrados)
    if ocultos:
        print(f"   (+{ocultos} órgãos estaduais/federais na cidade: use --todos para ver)")
    if principal:
        print(f"\n⭐ Prefeitura. Para analisar: holofote radar {principal.cnpj} --de ... --ate ...")


def _habitantes(m: Municipio) -> str:
    return f"{m.populacao:,} hab.".replace(",", ".") if m.populacao else "população n/d"


def _nomes(cidades: list[Municipio], limite: int = 10) -> str:
    nomes = ", ".join(f"{m.nome} ({m.uf})" for m in cidades[:limite])
    return nomes + (f" e mais {len(cidades) - limite}" if len(cidades) > limite else "")


_NOME_NIVEL = {"imediata": "imediata", "intermediaria": "intermediária"}


def imprimir_vizinhos(viz: Vizinhanca) -> None:
    m = viz.municipio
    total = len(viz.vizinhas) + 1
    print(
        f"\n🗺️  Região geográfica {_NOME_NIVEL[viz.regiao.nivel]} de {viz.regiao.nome} "
        f"(IBGE {viz.regiao.codigo}): {total} {'cidade' if total == 1 else 'cidades'}"
    )
    print(f"   ⭐ {m.nome} ({m.uf}), {_habitantes(m)}")
    for v in viz.vizinhas:
        print(f"   {v.nome} ({v.uf}), {_habitantes(v)}")
    if not viz.vizinhas:
        print("   Nenhuma outra cidade nesta região.")
        return
    nivel = "" if viz.regiao.nivel == "imediata" else f" {viz.regiao.nivel}"
    print(
        f'\nPara cruzar com as vizinhas: holofote rede --municipios "{m.nome} {m.uf}" '
        f"--vizinhos{nivel} --de ... --ate ..."
    )


async def _vizinhas_da_rede(
    cidades: list[tuple[Municipio, list[OrgaoPublico]]],
    nivel: str,
    maximo: int,
    de: date,
    ate: date,
    so_prefeitura: bool,
    ibge: IBGE,
    pncp: PNCP,
) -> list[tuple[Municipio, list[OrgaoPublico]]]:
    """Escolhe as vizinhas e conta ao usuário quais entraram e quais ficaram de fora."""
    escolha = await escolher_vizinhas(
        [m for m, _ in cidades],
        nivel,
        maximo,
        de,
        ate,
        so_prefeitura=so_prefeitura,
        ibge=ibge,
        pncp=pncp,
    )
    for viz in escolha.regioes:
        _progresso(
            f"🗺️  {viz.municipio.nome} ({viz.municipio.uf}): região "
            f"{_NOME_NIVEL[nivel]} de {viz.regiao.nome}, com {len(viz.vizinhas)} "
            f"{'cidade vizinha' if len(viz.vizinhas) == 1 else 'cidades vizinhas'}"
        )
    if escolha.incluidas:
        _progresso(f"   ✅ entram: {_nomes([m for m, _ in escolha.incluidas], limite=99)}")
    if escolha.sem_orgao_no_pncp:
        o_que = "prefeitura" if so_prefeitura else "órgão municipal"
        _progresso(f"   ⏭️  sem {o_que} no PNCP no período: {_nomes(escolha.sem_orgao_no_pncp)}")
    if escolha.fora_do_limite:
        _progresso(
            f"   ✂️  de fora pelo limite de {maximo} (--max-vizinhos), das menos populosas: "
            f"{_nomes(escolha.fora_do_limite)}"
        )
    if not escolha.incluidas and len(cidades) == 1:
        m = cidades[0][0]
        dica = " ou --vizinhos intermediaria" if nivel == "imediata" else ""
        raise ErroMunicipio(
            f"Nenhuma cidade vizinha de {m.nome} ({m.uf}) pôde entrar na análise. "
            f"Informe outras cidades em --municipios{dica}."
        )
    return escolha.incluidas


async def _cnpjs_das_cidades(
    cidades: list[str],
    de: date,
    ate: date,
    cidade_inteira: bool,
    vizinhos: str | None = None,
    max_vizinhos: int = MAXIMO_VIZINHAS_PADRAO,
    vagas: int = MAXIMO_ORGAOS,
) -> list[str]:
    ibge, pncp = IBGE(), PNCP()
    resolvidas = [await orgaos_da_cidade(c, de, ate, ibge=ibge, pncp=pncp) for c in cidades]
    if vizinhos:
        maximo = min(max_vizinhos, vagas - len(cidades))
        if maximo < max_vizinhos:
            _progresso(
                f"A análise regional aceita até {MAXIMO_ORGAOS} órgãos: no máximo {maximo} "
                "cidades vizinhas cabem."
            )
        if maximo >= 1:
            resolvidas += await _vizinhas_da_rede(
                resolvidas, vizinhos, maximo, de, ate, not cidade_inteira, ibge, pncp
            )
    cnpjs: list[str] = []
    por_cidade = max(1, MAXIMO_ORGAOS // len(resolvidas))
    for municipio, orgaos in resolvidas:
        cidade = f"{municipio.nome} {municipio.uf}"
        local = f"{municipio.nome} ({municipio.uf})"
        if not any(o.municipal for o in orgaos):
            raise ErroMunicipio(
                f"Nenhum órgão municipal de {local} publicou contratações no PNCP nesse período."
            )
        if cidade_inteira:
            escolhidos = maiores_orgaos_municipais(orgaos, por_cidade)
            total = sum(o.municipal for o in orgaos)
            if total > len(escolhidos):
                _progresso(
                    f"{local} tem {total} órgãos municipais; analisando os {len(escolhidos)} "
                    "com mais contratações."
                )
        else:
            principal = prefeitura(orgaos, municipio.nome)
            if principal is None:
                raise ErroMunicipio(
                    f"Não achei a prefeitura de {local} entre os órgãos do PNCP. Veja os órgãos "
                    f'com: holofote orgaos "{cidade}". Para a cidade inteira, use: '
                    f'holofote rede --municipios "{cidade}" --cidade-inteira'
                )
            escolhidos = [principal]
            if fatia_da_prefeitura(orgaos, principal) < 0.3:
                _progresso(
                    f"⚠️  Em {local}, a maior parte das contratações é publicada por secretarias "
                    "e fundos com CNPJ próprio, não pela prefeitura. Para a cidade inteira, use: "
                    f'holofote rede --municipios "{cidade}" --cidade-inteira'
                )
        for o in escolhidos:
            _progresso(f"{municipio.nome} ({municipio.uf}): {o.nome} ({o.cnpj})")
        cnpjs += [o.cnpj for o in escolhidos]
    return cnpjs


def _resultado(args, rel: Relatorio | None = None, reg: RelatorioRegional | None = None) -> None:
    modelo = rel or reg
    if args.novos_desde:
        marcar_novos(modelo, carregar_relatorio(args.novos_desde))
    # O JSON completo é a base de lai/explicar/dossie e --novos-desde; o filtro vale só
    # para o que é exibido (terminal, CSV, Markdown e HTML).
    if args.json:
        print(modelo.model_dump_json(indent=2))
    exibicao = _filtrar_por_severidade(modelo, args.severidade)
    numeracao = numeros(modelo) if args.html or args.markdown else None
    if not args.json:
        if rel:
            imprimir(exibicao)
        else:
            imprimir_regional(exibicao)
    if args.html:
        _salvar(
            args.html,
            gerar_html(exibicao, numeracao=numeracao)
            if rel
            else gerar_html_regional(exibicao, numeracao=numeracao),
        )
    if args.csv:
        _salvar_csv(args.csv, exibicao)
    if args.markdown:
        _salvar(
            args.markdown,
            gerar_markdown(exibicao, arquivo=args.analise_salva, numeracao=numeracao),
        )


def _avisar(p: argparse.ArgumentParser, args) -> None:
    from holofote import avisos

    canais = [c for c in ("telegram", "webhook", "email") if getattr(args, c)]
    if not canais and not args.previa:
        p.error("escolha onde avisar: --telegram, --webhook e/ou --email (ou --previa)")
    aviso = avisos.montar_aviso(carregar_relatorio(args.analise), link=args.link, local=args.titulo)
    if not aviso.indicios and not args.sempre:
        _progresso("Nenhum indício novo: nenhum aviso enviado (use --sempre para avisar assim).")
        return
    if args.previa:
        print(avisos.texto_aviso(aviso))
        return

    async def telegram() -> None:
        await avisos.enviar_telegram(
            avisos.texto_aviso(aviso),
            token=avisos.segredo(avisos.ENV_TELEGRAM_TOKEN),
            chat=avisos.segredo(avisos.ENV_TELEGRAM_CHAT),
        )

    async def webhook() -> None:
        await avisos.enviar_webhook(
            avisos.payload_webhook(aviso, args.formato),
            url=avisos.segredo(avisos.ENV_WEBHOOK_URL),
        )

    async def email() -> None:
        texto = avisos.texto_aviso(aviso, limite=avisos.LIMITE_EMAIL, max_destaques=20)
        await asyncio.to_thread(avisos.enviar_email, aviso.titulo, texto)

    # Um canal com problema não impede os outros; no fim, os erros saem todos juntos.
    envios = {"telegram": telegram, "webhook": webhook, "email": email}
    erros = []
    for canal in canais:
        try:
            asyncio.run(envios[canal]())
            _progresso(f"📨 Aviso enviado ({canal}).")
        except ErroAviso as e:
            erros.append(str(e))
    if erros:
        raise ErroAviso("\n".join(erros))


def _listar_alertas(rel, exemplo: str) -> bool:
    """Lista os alertas numerados; devolve False se não houver nenhum."""
    from holofote.lai import alertas_numerados, resumo_para_quem_pede

    lista = alertas_numerados(rel)
    if not lista:
        print("A análise não tem alertas.")
        return False
    for n, _, alerta in lista:
        print(f"{n:>3}. {resumo_para_quem_pede(alerta)}")
    print(f"\nEscolha um e rode de novo com --alerta N (ex.: {exemplo}).")
    return True


def _explicar(args) -> None:
    from holofote.explicacao import explicar, texto
    from holofote.radar.novidades import carregar_relatorio

    rel = carregar_relatorio(args.analise)
    if args.alerta is None:
        _listar_alertas(rel, "--alerta 1")
        return
    try:
        print(texto(explicar(rel, args.alerta, arquivo=args.analise)), end="")
    except ValueError as e:
        raise SystemExit(f"Erro: {e}") from None


def _dossie(args) -> None:
    from holofote.dossie import FontesDemo, FontesPublicas, montar
    from holofote.dossie_saida import escrever, pasta_padrao
    from holofote.radar.novidades import carregar_relatorio

    if args.demo:
        from holofote.demo import relatorio_demo

        rel, arquivo, fontes = relatorio_demo(), "demo", FontesDemo()
    elif args.analise:
        rel, arquivo = carregar_relatorio(args.analise), args.analise
        fontes = None if args.sem_consulta else FontesPublicas()
    else:
        raise SystemExit("Erro: informe a análise (ANALISE.json) ou use --demo")
    if args.alerta is None:
        comando = "--demo --alerta 1" if args.demo else "--alerta 1"
        _listar_alertas(rel, comando)
        return
    if fontes is not None and not args.demo:
        print("Consultando PNCP, Receita e CGU...", file=sys.stderr)
    try:
        d = asyncio.run(montar(rel, args.alerta, fontes, arquivo=arquivo))
    except ValueError as e:
        raise SystemExit(f"Erro: {e}") from None
    criado = escrever(d, args.saida or pasta_padrao(d), zip_=args.zip)
    eventos = len(d.linha_do_tempo)
    docs = d.documentos
    print(f"Dossiê do alerta {d.numero} ({d.nome_regra}): {criado}")
    print(
        f"  {eventos} fatos na linha do tempo, {len(d.contratos)} contrato(s), "
        f"{docs} documento(s) publicado(s), {len(d.fornecedores)} empresa(s)"
    )
    for f in d.falhas[:5]:
        print(f"  ⚠️  não consultado: {f}")
    if len(d.falhas) > 5:
        print(f"  ⚠️  e mais {len(d.falhas) - 5} consultas que falharam (veja o dossiê)")
    if not args.zip:
        print(f"  Abra {criado / 'index.html'} no navegador.")
    if args.demo:
        print("  Dados fictícios da demonstração.")
    else:
        print("  O dossiê tem nomes reais: é para apuração. Indício não é prova.")


def _lai(args) -> None:
    from holofote.lai import alertas_numerados, pedido
    from holofote.radar.novidades import carregar_relatorio

    rel = carregar_relatorio(args.analise)
    if args.alerta is None:
        _listar_alertas(rel, "--alerta 1 --saida pedido.txt")
        return
    try:
        texto = pedido(rel, args.alerta)
    except ValueError as e:
        raise SystemExit(f"Erro: {e}") from None
    if args.saida:
        _salvar(args.saida, texto)
    else:
        print(texto)
    if alertas_numerados(rel)[args.alerta - 1][1] == "rede":
        print(
            "Este alerta envolve vários órgãos: o pedido foi para o órgão do primeiro contrato. "
            "Faça um pedido para cada órgão.",
            file=sys.stderr,
        )
    print(
        "Protocole no e-SIC (Serviço de Informação ao Cidadão) do órgão. Indício não é prova: "
        "o pedido serve justamente para conferir.",
        file=sys.stderr,
    )


def _precisao(args) -> None:
    from holofote import precisao as pr
    from holofote.radar.novidades import carregar_relatorio

    alertas = pr.identificar([carregar_relatorio(a) for a in args.analises])
    rotulos = pr.carregar_rotulos(args.rotulos) if args.rotulos else []
    if args.para_conferir:
        if args.por_regra is not None and args.por_regra < 1:
            raise ValueError("--por-regra precisa ser pelo menos 1")
        amostra = pr.amostra_para_conferir(
            alertas, rotulos, semente=args.semente, por_regra=args.por_regra, regras=args.regras
        )
        _criar_pasta(args.para_conferir)
        Path(args.para_conferir).write_text(pr.planilha_para_conferir(amostra), encoding="utf-8")
        _progresso(
            f"📝 {len(amostra)} alerta(s) para conferir salvos em {args.para_conferir} "
            f"(semente {args.semente}). Preencha veredito ({', '.join(pr.Veredito)}) e nota, "
            "de cima para baixo dentro de cada regra, e passe o arquivo em --rotulos."
        )
    m = pr.medir(alertas, rotulos)
    if args.markdown:
        _salvar(args.markdown, pr.tabela_markdown(m))
    if args.json:
        print(
            json.dumps(
                {
                    "regras": [r.como_dict() for r in m.regras],
                    "total": m.total.como_dict(),
                    "rotulos_sem_alerta": m.sem_alerta,
                    "amostra_minima": pr.AMOSTRA_MINIMA,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    print(f"\n🎯 Precisão por regra ({len(alertas)} alertas, {len(rotulos)} rótulos)\n")
    print(pr.tabela_texto(m))
    print(
        "\nPrecisão = confirmados / (confirmados + falsos positivos); inconclusivos ficam fora."
        "\n'Confirmado' quer dizer que o fato apontado existe nos documentos, não que houve "
        "irregularidade."
    )
    if any(r.conferidos and r.amostra_pequena for r in m.regras):
        print(
            f"* amostra pequena (menos de {pr.AMOSTRA_MINIMA} conferidos com resposta): "
            "o intervalo é largo, leia com cuidado."
        )
    if m.sem_alerta:
        print(
            f"⚠️  {len(m.sem_alerta)} rótulo(s) de alertas que não estão nestas análises "
            "ficaram fora da conta."
        )
    if not rotulos and not args.para_conferir:
        print("\nNenhum rótulo ainda: gere a planilha com --para-conferir conferir.csv.")


def main() -> None:
    p = _parser()
    args = p.parse_args()
    if args.comando == "mcp":
        from holofote.servidor import main as servidor

        servidor()
        return
    try:
        if args.comando == "demo":
            from holofote import demo as exemplo

            print(
                "Dados fictícios: nenhuma empresa ou pessoa deste exemplo existe.\n",
                file=sys.stderr,
            )
            if args.rede:
                _resultado(args, reg=exemplo.relatorio_regional_demo())
            else:
                _resultado(args, rel=exemplo.relatorio_demo())

        elif args.comando == "vitrine":
            from holofote.radar.novidades import carregar_relatorio
            from holofote.vitrine import gerar_vitrine, registrar, resumir

            resumo = resumir(carregar_relatorio(args.analise))
            historico = registrar(Path(args.historico), resumo) if args.historico else [resumo]
            _salvar(args.html, gerar_vitrine(args.titulo, historico))

        elif args.comando == "lai":
            _lai(args)

        elif args.comando == "precisao":
            _precisao(args)
        elif args.comando == "explicar":
            _explicar(args)
        elif args.comando == "dossie":
            _dossie(args)

        elif args.comando == "avisar":
            _avisar(p, args)

        elif args.comando == "indice":
            from holofote.vitrine import carregar_historico, gerar_indice

            pasta = Path(args.pasta)
            cartoes = []
            for c in json.loads(Path(args.cidades).read_text(encoding="utf-8")):
                if historico := carregar_historico(pasta / c["slug"] / "historico.jsonl"):
                    cartoes.append((c["titulo"], f"{c['slug']}/", historico))
                else:
                    print(f"⚠️  sem histórico para {c['slug']}; fica fora", file=sys.stderr)
            _salvar(str(pasta / "index.html"), gerar_indice(cartoes))
            (pasta / ".nojekyll").touch()

        elif args.comando == "orgaos":
            ate = args.ate or date.today()
            de = args.de or ate - timedelta(days=90)
            municipio, orgaos = asyncio.run(orgaos_da_cidade(args.cidade, de, ate))
            if args.json:
                print(json.dumps([o.model_dump() for o in orgaos], ensure_ascii=False, indent=2))
            else:
                imprimir_orgaos(municipio, orgaos, args.todos)

        elif args.comando == "vizinhos":
            viz = asyncio.run(cidades_vizinhas(args.cidade, args.nivel))
            if args.json:
                print(viz.model_dump_json(indent=2))
            else:
                imprimir_vizinhos(viz)

        elif args.comando == "rede":
            if args.vizinhos and not args.municipios:
                p.error('--vizinhos precisa de --municipios "Cidade UF"')
            if args.max_vizinhos < 1:
                p.error("--max-vizinhos precisa ser pelo menos 1")
            cnpjs = list(args.cnpjs_orgaos)
            if args.municipios:
                cnpjs += asyncio.run(
                    _cnpjs_das_cidades(
                        args.municipios,
                        args.de,
                        args.ate,
                        args.cidade_inteira,
                        vizinhos=args.vizinhos,
                        max_vizinhos=args.max_vizinhos,
                        vagas=MAXIMO_ORGAOS - len(cnpjs),
                    )
                )
            reg = asyncio.run(
                analisar_regiao(
                    cnpjs,
                    args.de,
                    args.ate,
                    limite_contratos=args.max_contratos,
                    progresso=_progresso,
                )
            )
            _resultado(args, reg=reg)

        else:  # radar
            if bool(args.cnpj_orgao) == bool(args.municipio):
                p.error('informe o CNPJ do órgão OU --municipio "Cidade UF"')
            cnpj = (
                args.cnpj_orgao
                or asyncio.run(_cnpjs_das_cidades([args.municipio], args.de, args.ate, False))[0]
            )
            rel = asyncio.run(
                analisar_orgao(
                    cnpj,
                    args.de,
                    args.ate,
                    regras=args.regras,
                    limite_contratos=args.max_contratos,
                    progresso=_progresso,
                    usar_ia=args.ia,
                )
            )
            _resultado(args, rel=rel)
    except ValueError as e:  # inclui ErroMunicipio: mensagens feitas para o usuário
        p.exit(2, f"holofote: erro: {e}\n")
    except ErroAviso as e:
        p.exit(4, f"holofote: erro ao avisar: {e}\n")
    except ErroFonte as e:
        p.exit(
            3,
            f"holofote: erro: uma fonte de dados não respondeu ({e}).\n"
            "Isso costuma ser passageiro: tente de novo em alguns minutos. O que já foi baixado "
            "fica em cache.\n",
        )


if __name__ == "__main__":
    main()
