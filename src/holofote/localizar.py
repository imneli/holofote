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


def prefeitura(orgaos: list[OrgaoPublico]) -> OrgaoPublico | None:
    """O órgão principal da cidade: o 'MUNICIPIO DE ...' / 'PREFEITURA ...' da esfera municipal.

    Não dá para usar só o volume: autarquias como o DMAE às vezes publicam mais que a prefeitura.
    """
    municipais = [o for o in orgaos if o.municipal]
    for o in municipais:
        nome = normalizar(o.nome)
        if nome.startswith(("municipio de ", "prefeitura")):
            return o
    executivos = [o for o in municipais if o.poder != "L"]
    return max(executivos, key=lambda o: o.contratacoes, default=None)
