"""Dados brutos de um órgão, antes das regras: o que cada fonte trouxe e o que faltou."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from holofote.fontes.anp import TabelaANP
from holofote.fontes.extratos import ExtratoContrato
from holofote.fontes.pncp_itens import ItemCompra
from holofote.fontes.tse import Doacao
from holofote.modelos import Contrato, Empresa, Sancao, TermoContrato
from holofote.radar.remedios import IndiceCMED


@dataclass
class DiarioOficial:
    """Extratos de contrato lidos no diário oficial da cidade e a busca deles no PNCP."""

    cidade: str
    codigo_ibge: str
    diarios: int = 0
    extratos: list[ExtratoContrato] = field(default_factory=list)
    no_pncp: dict[str, list[Contrato]] = field(default_factory=dict)
    """CNPJ do fornecedor -> contratos dele no PNCP na cidade (ausente = não consultado)."""
    aviso: str | None = None
    nao_baixados: int = 0
    """Edições cujo texto não pôde ser baixado (ficaram de fora; as outras foram lidas)."""

    def resumo(self) -> str:
        if self.aviso:
            return self.aviso
        completos = sum(1 for e in self.extratos if e.completo)
        conferidos = sum(
            1 for e in self.extratos if e.completo and e.fornecedor_documento in self.no_pncp
        )
        faltaram = (
            f" ({self.nao_baixados} edição(ões) sem texto disponível ficaram de fora)"
            if self.nao_baixados
            else ""
        )
        return (
            f"diário oficial de {self.cidade} (Querido Diário): {self.diarios} edição(ões), "
            f"{len(self.extratos)} extrato(s) de contrato, {completos} com CNPJ e valor, "
            f"{conferidos} procurado(s) no PNCP{faltaram}"
        )


@dataclass
class Coleta:
    """Dados brutos de um órgão, antes das regras: base para análises individuais e regionais."""

    cnpj_orgao: str
    contratos: list[Contrato]
    empresas: dict[str, Empresa]
    falhas: list[str]
    sancoes: dict[str, list[Sancao]] = field(default_factory=dict)
    lista_sancoes: date | None = None
    """Data da lista CEIS/CNEP consultada; None = não foi possível consultar."""
    cmed: IndiceCMED | None = None
    """Lista de preços da CMED; None = regra de remédios não rodou ou a lista falhou."""
    itens_remedios: list[ItemCompra] = field(default_factory=list)
    """Itens de remédio casados com a CMED, com o preço homologado."""
    termos: dict[str, list[TermoContrato]] = field(default_factory=dict)
    """Termos (aditivos, apostilamentos) dos contratos consultados, por id do contrato."""
    termos_nao_verificados: list[str] = field(default_factory=list)
    termos_fora_do_limite: int = 0
    contratos_no_limite: int | None = None
    """Limite de contratos em que a coleta parou; None = veio o período inteiro."""
    """Contratos elegíveis que ficaram sem os termos conferidos pelo limite de consultas."""
    itens_combustivel: list[ItemCompra] = field(default_factory=list)
    """Itens de combustível das compras do órgão, com o preço homologado."""
    precos_anp: TabelaANP | None = None
    """Preços de bomba da ANP; None = a regra de combustível não rodou."""
    diario: DiarioOficial | None = None
    """Extratos do diário oficial e o que foi achado no PNCP; None = regra não rodou."""
    cadastro_consultado: bool = True
    """False quando nenhuma regra pedida usa o cadastro da Receita e ele não foi consultado."""
    doacoes: list[Doacao] | None = None
    """Doações de campanha (TSE) aos eleitos da cidade; None = regra não rodou ou a fonte falhou."""
    doacoes_resumo: str | None = None
    """O que foi comparado (ou por que não deu); None = regra socio_doou_a_eleito não rodou."""

    @property
    def fornecedores_pj(self) -> list[str]:
        return [c.fornecedor_documento for c in self.contratos if c.fornecedor_e_empresa]

    @property
    def orgao_nome(self) -> str | None:
        return self.contratos[0].orgao_nome if self.contratos else None
