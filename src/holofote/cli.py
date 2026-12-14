"""Linha de comando do Holofote.

holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30
holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30 --json
holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30 --html relatorio.html
holofote rede CNPJ_1 CNPJ_2 CNPJ_3 --de 2024-01-01 --ate 2024-06-30 --html regiao.html
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date

from holofote import __version__
from holofote.modelos import Relatorio, RelatorioRegional
from holofote.radar import REGRAS, analisar_orgao
from holofote.radar.regional import analisar_regiao
from holofote.radar.regras import nome_regra
from holofote.relatorio_html import gerar_html, gerar_html_regional
from holofote.util import formatar_reais

_ICONE = {"alta": "🔴", "media": "🟠", "baixa": "🟡"}


def imprimir(rel: Relatorio) -> None:
    print(f"\n🔦 Holofote — {rel.orgao_nome or rel.orgao_cnpj}")
    print(f"   {rel.data_inicial:%d/%m/%Y} a {rel.data_final:%d/%m/%Y}")
    print(f"   {rel.total_contratos} contratos, {formatar_reais(rel.valor_total)}")
    verificados = rel.fornecedores_pj - len(rel.cnpjs_nao_verificados)
    print(f"   cadastro verificado: {verificados} de {rel.fornecedores_pj} empresas fornecedoras\n")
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
    if not rel.alertas:
        print("Nenhum indício encontrado pelas regras atuais.")
    for a in rel.alertas:
        print(f"{_ICONE[a.severidade]} [{nome_regra(a.regra)}] {a.titulo}")
        print(f"   {a.descricao}")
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
    em_varios = [r for r in rel.ranking if len(r.orgaos) >= 2]
    if em_varios:
        print("\n🏆 Fornecedores com indícios em mais de um órgão")
        for i, r in enumerate(em_varios[:10], start=1):
            print(f"   {i}. {r.nome} — {r.pontos} pts em {len(r.orgaos)} órgãos")
    print(f"\n🕸️  {len(rel.alertas_rede)} grupo(s) de empresas ligadas atuando em vários órgãos")
    for a in rel.alertas_rede:
        print(f"{_ICONE[a.severidade]} {a.titulo}")
        print(f"   {a.descricao}\n")
    print(f"⚠️  {rel.aviso}")


def _progresso(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def _salvar(caminho: str, conteudo: str) -> None:
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(conteudo)
    print(f"\n📄 Relatório salvo em {caminho}")


def main() -> None:
    p = argparse.ArgumentParser(
        prog="holofote", description="Radar de indícios em contratos públicos"
    )
    p.add_argument("--version", action="version", version=f"holofote {__version__}")
    sub = p.add_subparsers(dest="comando", required=True)

    r = sub.add_parser("radar", help="analisa os contratos de um órgão")
    r.add_argument("cnpj_orgao")
    r.add_argument("--regras", nargs="*", choices=sorted(REGRAS), help="padrão: todas")
    r.add_argument(
        "--ia",
        action="store_true",
        help="compara o ramo (CNAE) de cada empresa com o que ela vendeu usando o Claude "
        "(opcional, tem custo; requer `uv sync --extra ia` e credencial da Anthropic)",
    )

    rede = sub.add_parser(
        "rede", help="cruza vários órgãos (ex.: prefeituras vizinhas) atrás de grupos de empresas"
    )
    rede.add_argument("cnpjs_orgaos", nargs="+", metavar="CNPJ_ORGAO", help="2 a 15 órgãos")

    demo = sub.add_parser(
        "demo", help="roda o radar numa prefeitura fictícia, sem internet (para experimentar)"
    )
    demo.add_argument(
        "--rede", action="store_true", help="análise regional de três prefeituras fictícias"
    )

    for cmd in (r, rede):
        cmd.add_argument("--de", type=date.fromisoformat, required=True, help="AAAA-MM-DD")
        cmd.add_argument("--ate", type=date.fromisoformat, required=True, help="AAAA-MM-DD")
    for cmd in (r, rede, demo):
        cmd.add_argument("--json", action="store_true", help="saída em JSON")
        cmd.add_argument("--html", metavar="ARQUIVO", help="salva um relatório HTML")
    args = p.parse_args()

    if args.comando == "demo":
        from holofote import demo as exemplo

        print("Dados fictícios: nenhuma empresa ou pessoa deste exemplo existe.\n", file=sys.stderr)
        rel = exemplo.relatorio_demo()
    if args.comando == "rede" or (args.comando == "demo" and args.rede):
        if args.comando == "demo":
            reg = exemplo.relatorio_regional_demo()
        else:
            try:
                reg = asyncio.run(
                    analisar_regiao(args.cnpjs_orgaos, args.de, args.ate, progresso=_progresso)
                )
            except ValueError as e:
                p.error(str(e))
        if args.json:
            print(reg.model_dump_json(indent=2))
        else:
            imprimir_regional(reg)
        if args.html:
            _salvar(args.html, gerar_html_regional(reg))
        return
    if args.comando == "radar":
        rel = asyncio.run(
            analisar_orgao(
                args.cnpj_orgao,
                args.de,
                args.ate,
                regras=args.regras,
                progresso=_progresso,
                usar_ia=args.ia,
            )
        )
    if args.json:
        print(rel.model_dump_json(indent=2))
    else:
        imprimir(rel)
    if args.html:
        _salvar(args.html, gerar_html(rel))


if __name__ == "__main__":
    main()
