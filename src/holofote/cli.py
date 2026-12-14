"""Linha de comando do Holofote.

holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30
holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30 --json
holofote radar 44705055000172 --de 2024-01-01 --ate 2024-06-30 --html relatorio.html
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date

from holofote.modelos import Relatorio
from holofote.radar import REGRAS, analisar_orgao
from holofote.relatorio_html import gerar_html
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
            print(f"   {i}. {r.nome} — {r.pontos} pts ({', '.join(r.regras)})")
        print()
    if not rel.alertas:
        print("Nenhum indício encontrado pelas regras atuais.")
    for a in rel.alertas:
        print(f"{_ICONE[a.severidade]} [{a.regra}] {a.titulo}")
        print(f"   {a.descricao}")
        print(f"   contratos: {', '.join(a.contratos[:5])}{' …' if len(a.contratos) > 5 else ''}\n")
    print(f"⚠️  {rel.aviso}")


def main() -> None:
    p = argparse.ArgumentParser(
        prog="holofote", description="Radar de indícios em contratos públicos"
    )
    sub = p.add_subparsers(dest="comando", required=True)
    r = sub.add_parser("radar", help="analisa os contratos de um órgão")
    r.add_argument("cnpj_orgao")
    r.add_argument("--de", type=date.fromisoformat, required=True, help="AAAA-MM-DD")
    r.add_argument("--ate", type=date.fromisoformat, required=True, help="AAAA-MM-DD")
    r.add_argument("--regras", nargs="*", choices=sorted(REGRAS), help="padrão: todas")
    r.add_argument("--json", action="store_true", help="saída em JSON")
    r.add_argument("--html", metavar="ARQUIVO", help="salva um relatório HTML")
    args = p.parse_args()

    rel = asyncio.run(
        analisar_orgao(
            args.cnpj_orgao,
            args.de,
            args.ate,
            regras=args.regras,
            progresso=lambda msg: print(msg, file=sys.stderr, flush=True),
        )
    )
    if args.json:
        print(rel.model_dump_json(indent=2))
    else:
        imprimir(rel)
    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(gerar_html(rel))
        print(f"\n📄 Relatório salvo em {args.html}")


if __name__ == "__main__":
    main()
