"""Grafo de relações entre fornecedores: sócios, endereços, telefones e e-mails em comum.

Só entram ligações COMPARTILHADAS por empresas diferentes (CNPJ raiz diferente). Uma
ligação exclusiva de uma empresa não diz nada e só polui o desenho.

O layout é calculado aqui, em Python puro e de forma determinística, para o relatório
HTML poder ser um SVG estático (sem JavaScript) e para o layout ser testável.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import date

from holofote.modelos import Aresta, Empresa, Grafo, No, RiscoFornecedor, RiscoRegional
from holofote.radar.regras import (
    SOCIO,
    contatos_das_empresas,
    membros_ligados,
    pessoas_em_comum,
)

# --------------------------------------------------------------------------- rótulos


def _mascarar_telefone(tel: str) -> str:
    return f"({tel[:2]}) ****-{tel[-4:]}" if len(tel) >= 10 else "****"


def _mascarar_email(email: str) -> str:
    usuario, _, dominio = email.partition("@")
    return f"{usuario[:1]}***@{dominio}" if dominio else "***"


def _rotulo_contato(tipo: str, valor: str, emp: Empresa) -> str:
    if tipo == "telefone":
        return _mascarar_telefone(valor)
    if tipo == "e-mail":
        return _mascarar_email(valor)
    cep = emp.cep or ""
    return f"{emp.logradouro}, {emp.numero} · CEP {cep[:5]}-{cep[5:]}".title()


# --------------------------------------------------------------------------- montagem


def montar_grafo(
    fornecedores: list[str],
    empresas: dict[str, Empresa],
    ranking: Sequence[RiscoFornecedor | RiscoRegional] | None = None,
    *,
    orgaos: dict[str, dict[str, str]] | None = None,
    ultimo_contrato: dict[str, date] | None = None,
) -> Grafo:
    """Grafo das ligações compartilhadas entre os fornecedores dados.

    `orgaos` ({fornecedor: {cnpj_orgao: nome}}) acrescenta os órgãos como nós, ligados
    aos fornecedores que atendem — usado na análise regional. Com `ultimo_contrato`
    ({fornecedor: data}), a pessoa em comum só liga as empresas em que já estava na época
    dos contratos, como nas regras. Administradores e dirigentes que não são sócios levam o
    papel no rótulo.
    """
    pontos = {r.documento: r.pontos for r in ranking or []}
    # chave do nó de ligação -> (tipo, rótulo, empresas ligadas)
    ligacoes: dict[str, tuple[str, str, set[str]]] = {}

    def ligar(chave: str, tipo: str, rotulo: str, doc: str) -> None:
        ligacoes.setdefault(chave, (tipo, rotulo, set()))[2].add(doc)

    contatos_de = contatos_das_empresas(set(fornecedores), empresas)
    for p in pessoas_em_comum(fornecedores, empresas, ultimo_contrato):
        if p.vigente:
            papel = "" if p.papel == SOCIO else f" ({p.papel})"
            for doc in p.empresas:
                ligar(f"s:{p.chave}", "socio", p.nome.title() + papel, doc)
    for doc in sorted(set(fornecedores)):
        emp = empresas.get(doc)
        if not emp:
            continue
        for tipo, valor in contatos_de.get(doc, []):
            ligar(f"c:{tipo}:{valor}", tipo, _rotulo_contato(tipo, valor, emp), doc)

    nos: dict[str, No] = {}
    arestas: list[Aresta] = []
    for chave, (tipo, rotulo, docs) in sorted(ligacoes.items()):
        docs = membros_ligados(tipo, docs, empresas)
        if not docs:
            continue
        nos[chave] = No(id=chave, tipo=tipo, rotulo=rotulo)
        for doc in sorted(docs):
            fid = f"f:{doc}"
            if fid not in nos:
                nos[fid] = No(
                    id=fid,
                    tipo="fornecedor",
                    rotulo=empresas[doc].razao_social,
                    pontos=pontos.get(doc, 0),
                )
            arestas.append(Aresta(origem=fid, destino=chave))

    for fid in [i for i in nos if i.startswith("f:")]:
        for cnpj_orgao, nome in sorted((orgaos or {}).get(fid[2:], {}).items()):
            oid = f"o:{cnpj_orgao}"
            nos.setdefault(oid, No(id=oid, tipo="orgao", rotulo=nome))
            arestas.append(Aresta(origem=oid, destino=fid))

    grafo = Grafo(nos=list(nos.values()), arestas=arestas)
    _posicionar(grafo)
    return grafo


# --------------------------------------------------------------------------- layout


def _componentes(grafo: Grafo) -> list[list[No]]:
    vizinhos: dict[str, set[str]] = defaultdict(set)
    for a in grafo.arestas:
        vizinhos[a.origem].add(a.destino)
        vizinhos[a.destino].add(a.origem)
    por_id = {n.id: n for n in grafo.nos}
    vistos: set[str] = set()
    comps = []
    for n in grafo.nos:
        if n.id in vistos:
            continue
        pilha, comp = [n.id], []
        vistos.add(n.id)
        while pilha:
            atual = pilha.pop()
            comp.append(por_id[atual])
            for v in sorted(vizinhos[atual] - vistos):
                vistos.add(v)
                pilha.append(v)
        comps.append(comp)
    # componentes com fornecedores mais pontuados primeiro
    return sorted(comps, key=lambda c: (-max(n.pontos for n in c), -len(c)))


def _forcas(comp: list[No], arestas: list[Aresta], iteracoes: int = 300) -> None:
    """Layout de forças (Fruchterman-Reingold) de um componente, determinístico."""
    ids = {n.id for n in comp}
    pares = [(a.origem, a.destino) for a in arestas if a.origem in ids]
    n = len(comp)
    raio = 40 + 18 * n
    for i, no in enumerate(comp):  # começa num círculo: sem aleatoriedade
        ang = 2 * math.pi * i / n
        no.x, no.y = raio * math.cos(ang), raio * math.sin(ang)
    if n == 1:
        return
    # distância ideal entre nós: componentes médios precisam de espaço para os rótulos;
    # nos grandes, a gravidade e a separação de rótulos cuidam do espaço
    k = 80.0 if n <= 3 else 130.0 if n <= 12 else 105.0
    por_id = {no.id: no for no in comp}
    temperatura = raio
    for _ in range(iteracoes):
        desloc = {no.id: [0.0, 0.0] for no in comp}
        for i, a in enumerate(comp):
            for b in comp[i + 1 :]:
                dx, dy = a.x - b.x, a.y - b.y
                d = max(math.hypot(dx, dy), 0.01)
                f = k * k / d
                desloc[a.id][0] += dx / d * f
                desloc[a.id][1] += dy / d * f
                desloc[b.id][0] -= dx / d * f
                desloc[b.id][1] -= dy / d * f
        for o, d_ in pares:
            a, b = por_id[o], por_id[d_]
            dx, dy = a.x - b.x, a.y - b.y
            d = max(math.hypot(dx, dy), 0.01)
            f = d * d / k
            desloc[a.id][0] -= dx / d * f
            desloc[a.id][1] -= dy / d * f
            desloc[b.id][0] += dx / d * f
            desloc[b.id][1] += dy / d * f
        # gravidade: puxa todos para o centro e evita "correntes" compridas
        cx = sum(no.x for no in comp) / n
        cy = sum(no.y for no in comp) / n
        for no in comp:
            desloc[no.id][0] -= GRAVIDADE * (no.x - cx)
            desloc[no.id][1] -= GRAVIDADE * (no.y - cy)
        for no in comp:
            dx, dy = desloc[no.id]
            d = max(math.hypot(dx, dy), 0.01)
            passo = min(d, temperatura)
            no.x += dx / d * passo
            no.y += dy / d * passo
        temperatura = max(temperatura * 0.97, 1.0)
    _separar_rotulos(comp)


GRAVIDADE = 0.3
ALTURA_ROTULO = 44.0  # do topo do nó até a base do texto abaixo dele


def _meia_largura(no: No) -> float:
    """Metade da largura ocupada pelo nó + rótulo (o texto é centralizado no nó)."""
    if no.tipo in ("fornecedor", "orgao"):
        return min(len(no.rotulo), 34) * 3.7 + 6
    return min(len(no.rotulo), 34) * 3.2 + 6


def _separar_rotulos(comp: list[No], passadas: int = 80) -> None:
    """Empurra nós cujos rótulos se sobrepõem. Prefere afastar na vertical, que custa
    menos espaço do que afastar rótulos largos na horizontal."""
    for _ in range(passadas):
        mexeu = False
        for i, a in enumerate(comp):
            for b in comp[i + 1 :]:
                sobra_x = _meia_largura(a) + _meia_largura(b) - abs(a.x - b.x)
                sobra_y = ALTURA_ROTULO - abs(a.y - b.y)
                if sobra_x <= 0 or sobra_y <= 0:
                    continue
                mexeu = True
                # desempate determinístico quando estão exatamente alinhados
                sinal = 1 if (a.y, a.x, a.id) <= (b.y, b.x, b.id) else -1
                passo = sobra_y / 2 + 0.5
                a.y -= sinal * passo
                b.y += sinal * passo
        if not mexeu:
            return


def _posicionar(
    grafo: Grafo, largura_max: float = 1000.0, margem_x: float = 125.0, margem_y: float = 40.0
) -> None:
    """Calcula o layout de cada componente e empacota os componentes em linhas."""
    x0, y0, altura_linha = 0.0, 0.0, 0.0
    largura_total = 0.0
    for comp in _componentes(grafo):
        _forcas(comp, grafo.arestas)
        minx, maxx = min(n.x for n in comp), max(n.x for n in comp)
        miny, maxy = min(n.y for n in comp), max(n.y for n in comp)
        w, h = maxx - minx + 2 * margem_x, maxy - miny + 2 * margem_y
        if x0 > 0 and x0 + w > largura_max:
            x0, y0, altura_linha = 0.0, y0 + altura_linha, 0.0
        for n in comp:
            n.x = round(n.x - minx + margem_x + x0, 1)
            n.y = round(n.y - miny + margem_y + y0, 1)
        x0 += w
        altura_linha = max(altura_linha, h)
        largura_total = max(largura_total, x0)
    grafo.largura = round(largura_total, 1)
    grafo.altura = round(y0 + altura_linha, 1)
