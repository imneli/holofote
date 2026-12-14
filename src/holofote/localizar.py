"""Do nome da cidade aos órgãos públicos dela, sem precisar saber CNPJ.

    "Uberlândia MG"  ->  IBGE 3170206  ->  prefeitura, câmara, autarquias, consórcios...

O IBGE resolve o nome; o PNCP diz quais órgãos publicaram contratações no município.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from holofote.fontes import IBGE, PNCP
from holofote.modelos import Municipio, OrgaoPublico
from holofote.util import normalizar

UFS = {
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
}  # fmt: skip

# Só uma parte dos órgãos publica toda semana: olhamos pelo menos este período para trás.
JANELA_MINIMA_DIAS = 90


class ErroMunicipio(ValueError):
    """Cidade não encontrada ou ambígua. A mensagem diz o que fazer."""


def separar_uf(texto: str) -> tuple[str, str | None]:
    """'Uberlândia MG', 'Uberlândia/MG', 'Uberlândia - mg' -> ('Uberlândia', 'MG')."""
    texto = texto.strip()
    if (m := re.match(r"^(.*?)[\s/,\-]+([A-Za-z]{2})$", texto)) and m.group(2).upper() in UFS:
        return m.group(1).strip(), m.group(2).upper()
    return texto, None


async def resolver_municipio(texto: str, ibge: IBGE | None = None) -> Municipio:
    """Nome da cidade (com ou sem UF) -> município do IBGE. Erra se não achar ou se for ambíguo."""
    nome, uf = separar_uf(texto)
    if not nome:
        raise ErroMunicipio('Informe o nome da cidade, ex.: "Uberlândia MG".')
    encontrados = await (ibge or IBGE()).buscar_municipio(nome, uf)
    exatos = [m for m in encontrados if normalizar(m.nome) == normalizar(nome)]
    opcoes = exatos or encontrados
    if not opcoes:
        onde = f" em {uf}" if uf else ""
        raise ErroMunicipio(f'Não achei a cidade "{nome}"{onde} no IBGE.')
    if len(opcoes) > 1:
        lista = ", ".join(f"{m.nome} {m.uf}" for m in opcoes[:10])
        raise ErroMunicipio(
            f'"{texto}" pode ser mais de uma cidade: {lista}. Informe também a UF, '
            f'ex.: "{opcoes[0].nome} {opcoes[0].uf}".'
        )
    return opcoes[0]


def janela_de_busca(data_inicial: date, data_final: date) -> tuple[date, date]:
    """Período usado para descobrir órgãos: o da análise, com no mínimo 90 dias."""
    return min(data_inicial, data_final - timedelta(days=JANELA_MINIMA_DIAS)), data_final


async def orgaos_da_cidade(
    texto: str,
    data_inicial: date,
    data_final: date,
    *,
    ibge: IBGE | None = None,
    pncp: PNCP | None = None,
) -> tuple[Municipio, list[OrgaoPublico]]:
    """Município e órgãos que publicaram contratações nele (municipais primeiro)."""
    municipio = await resolver_municipio(texto, ibge)
    ini, fim = janela_de_busca(data_inicial, data_final)
    orgaos = await (pncp or PNCP()).orgaos_do_municipio(municipio.codigo_ibge, ini, fim)
    return municipio, orgaos


_NOMES_DE_PREFEITURA = (
    "municipio de ",
    "prefeitura municipal",
    "prefeitura de ",
    "prefeitura do municipio",
)
_NAO_E_A_PREFEITURA = ("regional", "subprefeitura")


def prefeitura(orgaos: list[OrgaoPublico], cidade: str | None = None) -> OrgaoPublico | None:
    """O órgão principal da cidade: o 'MUNICÍPIO DE ...' / 'PREFEITURA MUNICIPAL ...'.

    Só pelo nome: o volume engana (autarquias como o DMAE às vezes publicam mais que a
    prefeitura) e cidades grandes têm "prefeituras regionais" e subprefeituras, que não são
    a prefeitura. Sem nenhum candidato, devolve None em vez de chutar.
    """
    candidatos = []
    for o in orgaos:
        nome = normalizar(o.nome)
        if not o.municipal or any(p in nome for p in _NAO_E_A_PREFEITURA):
            continue
        if nome.startswith(_NOMES_DE_PREFEITURA):
            candidatos.append(o)
    if cidade:
        alvo = normalizar(cidade)
        candidatos = [o for o in candidatos if alvo in normalizar(o.nome)] or candidatos
    return max(candidatos, key=lambda o: o.contratacoes, default=None)


def fatia_da_prefeitura(orgaos: list[OrgaoPublico], principal: OrgaoPublico) -> float:
    """Que parte das contratações municipais é da prefeitura. Em capitais como São Paulo,
    cada secretaria tem CNPJ próprio e a "prefeitura" é uma fatia pequena da cidade."""
    total = sum(o.contratacoes for o in orgaos if o.municipal)
    return principal.contratacoes / total if total else 1.0


def maiores_orgaos_municipais(orgaos: list[OrgaoPublico], limite: int) -> list[OrgaoPublico]:
    """Os órgãos municipais com mais contratações (a lista já vem nessa ordem)."""
    return [o for o in orgaos if o.municipal][:limite]
