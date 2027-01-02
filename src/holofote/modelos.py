"""Modelos de dados comuns a todas as fontes.

Cada fonte (PNCP, BrasilAPI, IBGE...) devolve formatos diferentes. Os conectores
convertem tudo para estes modelos, que são o que o servidor MCP e o radar usam.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from holofote.util import normalizar


class Contrato(BaseModel):
    """Um contrato público publicado no PNCP."""

    id: str = Field(description="Número de controle no PNCP")
    orgao_cnpj: str
    orgao_nome: str
    orgao_esfera: str | None = Field(
        default=None,
        description="Esfera do órgão no PNCP: F (federal), E (estadual), M (municipal)",
    )
    uf: str | None = None
    municipio: str | None = None
    codigo_ibge: str | None = None
    unidade_codigo: str | None = Field(
        default=None,
        description="Unidade do órgão que assinou o contrato (unidadeOrgao.codigoUnidade): "
        "gabinete, fundo, secretaria. É a unidade gestora que a lei usa para somar dispensas",
    )
    unidade_nome: str | None = Field(default=None, description="unidadeOrgao.nomeUnidade")
    fornecedor_documento: str = Field(description="CNPJ ou CPF do fornecedor")
    fornecedor_nome: str
    tipo_pessoa: str | None = Field(default=None, description="PJ, PF ou PE (estrangeiro)")
    objeto: str
    categoria: str | None = None
    tipo: str | None = Field(
        default=None, description="Tipo do instrumento no PNCP (Contrato, Empenho...)"
    )
    valor_global: float = 0.0
    valor_inicial: float | None = Field(
        default=None, description="Valor na assinatura (valorInicial), antes de termos aditivos"
    )
    data_assinatura: date | None = None
    vigencia_inicio: date | None = Field(
        default=None, description="Início da vigência (dataVigenciaInicio)"
    )
    vigencia_fim: date | None = Field(
        default=None, description="Fim da vigência original (dataVigenciaFim)"
    )
    data_publicacao: date | None = Field(default=None, description="Publicação no PNCP")
    atualizado_em: datetime | None = Field(
        default=None, description="Última atualização no PNCP (dataAtualizacaoGlobal)"
    )
    compra_id: str | None = Field(
        default=None, description="Licitação/dispensa de origem (numeroControlePncpCompra)"
    )
    modalidade_id: int | None = Field(
        default=None, description="Modalidade da compra de origem (8 = dispensa de licitação)"
    )
    modalidade: str | None = None
    amparo_legal: str | None = Field(
        default=None,
        description="Amparo legal da compra de origem (ex.: 'Lei 14.133/2021, Art. 79, I')",
    )
    compra_valor_estimado: float | None = Field(
        default=None, description="Valor total estimado da compra de origem"
    )
    compra_valor_homologado: float | None = Field(
        default=None, description="Valor total homologado da compra de origem"
    )
    url: str | None = None

    @property
    def fornecedor_e_empresa(self) -> bool:
        return self.tipo_pessoa == "PJ" or len(self.fornecedor_documento) == 14


class Socio(BaseModel):
    nome: str
    documento_mascarado: str | None = None
    qualificacao: str | None = None
    codigo_qualificacao: int | None = Field(
        default=None, description="Código da qualificação na tabela da Receita (49 = sócio-adm.)"
    )
    data_entrada: date | None = Field(
        default=None, description="Entrada no quadro desta empresa (data_entrada_sociedade)"
    )

    @property
    def chave(self) -> str:
        """Identifica o sócio entre empresas diferentes.

        A Receita mascara o CPF (ex.: ***571038**), então combinamos nome + trecho
        visível do documento para reduzir homônimos.
        """
        return f"{self.nome.strip().upper()}|{self.documento_mascarado or ''}"


class Empresa(BaseModel):
    cnpj: str
    razao_social: str
    nome_fantasia: str | None = None
    data_inicio_atividade: date | None = None
    capital_social: float | None = None
    situacao_cadastral: str | None = None
    data_situacao_cadastral: date | None = None
    porte: str | None = None
    natureza_juridica: str | None = None
    mei: bool = Field(default=False, description="Optante pelo MEI (microempreendedor individual)")
    data_exclusao_mei: date | None = Field(
        default=None, description="Quando a empresa deixou o MEI, se já foi MEI e não é mais"
    )
    cnae_principal: str | None = None
    cnae_codigo: str | None = Field(default=None, description="CNAE principal, 7 dígitos")
    cnaes_secundarios: list[str] = Field(
        default_factory=list, description="Atividades secundárias, como 'código - descrição'"
    )
    logradouro: str | None = None
    numero: str | None = None
    complemento: str | None = Field(
        default=None, description="Sala, loja, bloco... (separa salas do mesmo prédio)"
    )
    cep: str | None = None
    municipio: str | None = None
    uf: str | None = None
    telefones: list[str] = Field(default_factory=list)
    email: str | None = None
    socios: list[Socio] = Field(default_factory=list)

    @property
    def endereco(self) -> str | None:
        """Endereço normalizado para comparação entre empresas (None se incompleto)."""
        if not (self.cep and self.logradouro and self.numero):
            return None
        numero = self.numero.strip().upper()
        if numero in {"", "S/N", "SN", "0"}:
            return None  # "sem número" junta empresas que não têm nada a ver
        return f"{self.cep}|{normalizar(self.logradouro)}|{numero}"


class Municipio(BaseModel):
    codigo_ibge: str
    nome: str
    uf: str
    regiao: str | None = None
    populacao: int | None = Field(
        default=None, description="População estimada pelo IBGE (só quando consultada)"
    )


class RegiaoGeografica(BaseModel):
    """Região geográfica do IBGE (divisão de 2017) que agrupa cidades vizinhas."""

    codigo: str
    nome: str
    nivel: str = Field(description="imediata ou intermediaria")


class Vizinhanca(BaseModel):
    """Uma cidade e as outras cidades da mesma região geográfica do IBGE."""

    municipio: Municipio
    regiao: RegiaoGeografica
    vizinhas: list[Municipio] = Field(
        description="Outras cidades da região, das mais populosas para as menos"
    )


class OrgaoPublico(BaseModel):
    """Órgão que publicou contratações no PNCP (prefeitura, câmara, autarquia, consórcio...)."""

    cnpj: str
    nome: str
    esfera: str | None = Field(
        default=None, description="M municipal, E estadual, F federal, D distrital, N outra"
    )
    poder: str | None = Field(default=None, description="E executivo, L legislativo, J judiciário")
    municipio: str | None = None
    codigo_ibge: str | None = None
    contratacoes: int = Field(0, description="Contratações publicadas no período consultado")

    @property
    def municipal(self) -> bool:
        return self.esfera == "M"


class TermoContrato(BaseModel):
    """Um termo de contrato publicado no PNCP: aditivo, apostilamento, rescisão...

    As qualificações dizem o que o termo alterou, como o órgão informou ao PNCP. Um mesmo
    termo pode ter várias (ex.: prorrogação com acréscimo).
    """

    sequencial: int
    numero: str | None = None
    tipo: str = Field(default="", description="Ex.: Termo Aditivo, Termo de Apostilamento")
    objeto: str = ""
    data_assinatura: date | None = None
    acrescimo_supressao: bool = Field(
        default=False, description="Altera quantidades/valor (acréscimo ou supressão)"
    )
    vigencia: bool = Field(default=False, description="Altera o prazo (prorrogação)")
    reajuste: bool = Field(
        default=False, description="Reajuste, repactuação ou reequilíbrio de preços"
    )
    fornecedor: bool = Field(default=False, description="Troca do fornecedor")
    valor_acrescido: float | None = Field(
        default=None, description="Quanto o termo somou (negativo = supressão)"
    )
    valor_global: float | None = Field(default=None, description="Valor do contrato após o termo")
    prazo_aditado_dias: int | None = None
    vigencia_fim: date | None = Field(default=None, description="Fim da vigência do termo")


class Severidade(StrEnum):
    BAIXA = "baixa"
    MEDIA = "media"
    ALTA = "alta"


class Sancao(BaseModel):
    """Uma punição registrada no CEIS ou no CNEP (CGU) que impede contratar com o governo."""

    cadastro: str = Field(description="CEIS ou CNEP")
    codigo: str
    documento: str = Field(description="CNPJ ou CPF punido")
    nome: str
    categoria: str
    data_inicio: date | None = None
    data_fim: date | None = Field(default=None, description="None = sem prazo determinado")
    abrangencia: str = ""
    orgao_sancionador: str = ""
    uf_sancionador: str = ""
    esfera_sancionador: str = Field(default="", description="FEDERAL, ESTADUAL ou MUNICIPAL")
    processo: str = ""

    def vigente_em(self, dia: date) -> bool:
        if self.data_inicio and dia < self.data_inicio:
            return False
        return self.data_fim is None or dia <= self.data_fim


class Alerta(BaseModel):
    """Um indício encontrado pelo radar.

    Um alerta NÃO é acusação de irregularidade: é um ponto que merece olhar humano.
    """

    regra: str
    severidade: Severidade
    titulo: str
    descricao: str
    contratos: list[str] = Field(default_factory=list, description="IDs PNCP envolvidos")
    fornecedores: list[str] = Field(default_factory=list, description="CNPJ/CPF envolvidos")
    evidencias: dict = Field(default_factory=dict)


class RiscoFornecedor(BaseModel):
    """Pontuação de um fornecedor: indícios somam, e regras diferentes pesam mais."""

    documento: str
    nome: str
    pontos: int
    regras: list[str]
    alertas: int
    valor_contratado: float


class No(BaseModel):
    """Nó do grafo de relações; x/y já vêm calculados pelo layout."""

    id: str
    tipo: str = Field(description="fornecedor, socio, endereço, telefone, e-mail ou orgao")
    rotulo: str
    pontos: int = 0
    x: float = 0.0
    y: float = 0.0


class Aresta(BaseModel):
    origem: str
    destino: str


class Grafo(BaseModel):
    nos: list[No] = Field(default_factory=list)
    arestas: list[Aresta] = Field(default_factory=list)
    largura: float = 0.0
    altura: float = 0.0

    @property
    def vazio(self) -> bool:
        return not self.nos


class ResumoIA(BaseModel):
    """O que a IA avaliou, para o relatório dizer com clareza o que foi e o que não foi visto."""

    modelo: str
    avaliados: int
    nao_avaliados: list[str] = Field(
        default_factory=list, description="CNPJs que ficaram de fora (limite, recusa ou erro)"
    )


class Relatorio(BaseModel):
    orgao_cnpj: str
    orgao_nome: str | None = None
    data_inicial: date
    data_final: date
    total_contratos: int
    valor_total: float
    alertas: list[Alerta]
    ranking: list[RiscoFornecedor] = Field(default_factory=list)
    grafo: Grafo = Field(
        default_factory=lambda: Grafo(),
        description="Relações compartilhadas (sócios, endereços, contatos) entre fornecedores",
    )
    fornecedores_pj: int = Field(default=0, description="Empresas fornecedoras no período")
    ia: ResumoIA | None = Field(
        default=None, description="Presente quando a regra com IA (CNAE x objeto) rodou"
    )
    novos: list[Alerta] | None = Field(
        default=None,
        description="Com --novos-desde: alertas que não estavam na análise anterior",
    )
    cnpjs_nao_verificados: list[str] = Field(
        default_factory=list,
        description="Fornecedores cujo cadastro não pôde ser consultado: regras cadastrais "
        "não foram aplicadas a eles",
    )
    cadastro_consultado: bool = Field(
        default=True,
        description="False quando nenhuma regra escolhida usa o cadastro da Receita e ele não "
        "foi consultado (o ranking usa então o nome que está no contrato)",
    )
    lista_sancoes: date | None = Field(
        default=None,
        description="Data da lista de empresas punidas (CEIS/CNEP, CGU) usada; None = não "
        "foi possível verificar",
    )
    termos_verificados: int = Field(
        default=0, description="Contratos cujos termos aditivos foram conferidos no PNCP"
    )
    termos_nao_verificados: list[str] = Field(
        default_factory=list,
        description="Contratos cujos termos não puderam ser consultados: a regra de aditivos "
        "não foi aplicada a eles",
    )
    contratos_no_limite: int | None = Field(
        default=None,
        description="Limite de contratos em que a análise parou (o período tinha mais, e os "
        "que faltaram não foram analisados); None = o período inteiro foi analisado",
    )
    termos_fora_do_limite: int = Field(
        default=0,
        description="Contratos que ficaram sem os termos conferidos pelo limite de consultas "
        "ao PNCP (os de menor valor)",
    )
    lista_cmed: str | None = Field(
        default=None,
        description="Lista de preços de remédios da CMED usada (mês e coluna de ICMS); None = "
        "regra de remédios não rodou",
    )
    diario_oficial: str | None = Field(
        default=None,
        description="O que foi lido do diário oficial da cidade (Querido Diário) e procurado "
        "no PNCP, ou por que não deu; None = regra contrato_fora_do_pncp não rodou",
    )
    contratacao_direta: str | None = Field(
        default=None,
        description="Contratação direta empenhada (TCE-SP) conferida no PNCP, ou por que não "
        "deu; None = regra contratacao_direta_sem_pncp não rodou",
    )
    doacoes_eleitorais: str | None = Field(
        default=None,
        description="Doações de campanha (TSE) comparadas aos sócios dos fornecedores, ou por "
        "que não deu; None = regra socio_doou_a_eleito não rodou",
    )
    aviso: str = (
        "Alertas são indícios estatísticos e cadastrais, não provas de irregularidade. "
        "Sempre confira os documentos originais antes de tirar conclusões."
    )


class OrgaoResumo(BaseModel):
    cnpj: str
    nome: str | None = None
    total_contratos: int
    valor_total: float
    alertas: int


class RiscoRegional(BaseModel):
    """Fornecedor visto em toda a região: indícios somados de todos os órgãos."""

    documento: str
    nome: str
    pontos: int
    orgaos: list[str] = Field(description="Órgãos em que o fornecedor tem indícios")
    regras: list[str]
    valor_contratado: float


class GrupoRegional(BaseModel):
    """Grupo de empresas ligadas visto órgão a órgão: quem recebeu quanto de quem."""

    severidade: Severidade
    empresas: dict[str, str] = Field(description="CNPJ -> razão social")
    orgaos: dict[str, str] = Field(description="CNPJ do órgão -> nome")
    ligacoes: list[str]
    valores: dict[str, dict[str, float]] = Field(
        description="CNPJ da empresa -> CNPJ do órgão -> valor contratado"
    )
    disputados: list[str] = Field(
        description="Órgãos onde duas ou mais empresas do grupo foram contratadas"
    )
    valor_total: float


class RelatorioRegional(BaseModel):
    data_inicial: date
    data_final: date
    orgaos: list[OrgaoResumo]
    ranking: list[RiscoRegional]
    alertas_rede: list[Alerta] = Field(description="Grupos de empresas atuando em vários órgãos")
    grupos: list[GrupoRegional] = Field(
        default_factory=list, description="Os mesmos grupos, como matriz empresa x órgão"
    )
    grafo: Grafo = Field(default_factory=lambda: Grafo())
    relatorios: list[Relatorio] = Field(description="Relatório individual de cada órgão")
    cnpjs_nao_verificados: list[str] = Field(default_factory=list)
    termos_nao_verificados: list[str] = Field(
        default_factory=list, description="Contratos cujos termos não puderam ser consultados"
    )
    termos_fora_do_limite: int = Field(
        default=0, description="Contratos sem os termos conferidos pelo limite de consultas"
    )
    novos: list[Alerta] | None = Field(
        default=None,
        description="Com --novos-desde: alertas que não estavam na análise anterior",
    )
    aviso: str = (
        "Alertas são indícios estatísticos e cadastrais, não provas de irregularidade. "
        "Empresas do mesmo grupo econômico atuando em vários municípios é algo comum e "
        "legal; o que merece atenção é elas aparecerem como concorrentes."
    )


def aviso_limite_contratos(rel: Relatorio | RelatorioRegional) -> str | None:
    """Aviso de que a análise não viu o período inteiro, ou None se viu."""
    rels = rel.relatorios if isinstance(rel, RelatorioRegional) else [rel]
    cortados = [r for r in rels if r.contratos_no_limite]
    if not cortados:
        return None
    if isinstance(rel, Relatorio):
        return (
            f"A análise parou no limite de {rel.contratos_no_limite} contratos: o período tem "
            "mais, e os que ficaram de fora não foram analisados. Use --max-contratos para "
            "aumentar o limite ou analise um período menor."
        )
    return (
        f"{len(cortados)} de {len(rels)} órgãos pararam no limite de contratos: o período tem "
        "mais, e os que ficaram de fora não foram analisados. Use --max-contratos ou um "
        "período menor."
    )
