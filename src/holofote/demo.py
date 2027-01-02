"""Dados 100% fictícios para demonstrar o Holofote sem internet.

`holofote demo --html demo.html` gera um relatório completo de uma prefeitura inventada.
Serve para experimentar a ferramenta, gravar demonstrações e testar o relatório.

Todos os CNPJs daqui têm dígito verificador INVÁLIDO de propósito: não podem
coincidir com nenhuma empresa real. Nomes de empresas e pessoas também são inventados.
"""

from __future__ import annotations

from datetime import date, timedelta
from itertools import count

from holofote.fontes.anp import PrecoANP, TabelaANP
from holofote.fontes.cmed import ApresentacaoCMED, TabelaCMED
from holofote.fontes.extratos import ExtratoContrato
from holofote.fontes.pncp_itens import ItemCompra, ResultadoItem
from holofote.fontes.tcesp import EmpenhoDireto
from holofote.fontes.tse import Doacao
from holofote.modelos import (
    Contrato,
    Empresa,
    Relatorio,
    RelatorioRegional,
    Sancao,
    Socio,
    TermoContrato,
)
from holofote.radar.analise import montar_relatorio
from holofote.radar.coleta import Coleta, DiarioOficial, DiretasSemPNCP
from holofote.radar.diretas import credores
from holofote.radar.regional import montar_regional
from holofote.radar.remedios import IndiceCMED

ORGAO_CNPJ = "00000000000100"
ORGAO_NOME = "MUNICIPIO DE VILA SERENA (FICTICIO)"
INICIO = date(2024, 3, 1)
FIM = date(2024, 6, 30)

# (cnpj, razão social, ramo CNAE, capital, aberta em, extras)
_ANTIGA = date(2009, 5, 4)


def _cnpj(n: int) -> str:
    """CNPJ fictício: '0000000N000100' sempre tem dígito verificador inválido."""
    return f"{n:08d}000100"


def _empresa(n: int, nome: str, cnae: str, **kw) -> Empresa:
    base = dict(
        cnpj=_cnpj(n),
        razao_social=nome,
        data_inicio_atividade=_ANTIGA,
        capital_social=250_000.0,
        situacao_cadastral="ATIVA",
        cnae_codigo=cnae,
        logradouro=f"RUA FICTICIA {n}",
        numero=str(100 + n),
        cep=f"99{n:06d}",
        municipio="VILA SERENA",
        uf="ZZ",
        telefones=[f"99{n:04d}{n:04d}"],
        socios=[Socio(nome=f"PESSOA FICTICIA {n}", qualificacao="Sócio-Administrador")],
    )
    return Empresa(**(base | kw))


def _empresas() -> dict[str, Empresa]:
    cartel = [Socio(nome="JOANA PRADO (FICTICIA)", qualificacao="Sócio-Administrador")]
    lista = [
        # Duas "concorrentes" da merenda com a mesma dona e o mesmo endereço.
        _empresa(
            1,
            "ALFA MERENDA COMERCIAL LTDA",
            "4639701",
            socios=cartel,
            logradouro="AVENIDA DAS ACACIAS",
            numero="77",
            cep="99000077",
        ),
        _empresa(
            2,
            "BETA ALIMENTOS E SERVICOS LTDA",
            "4639701",
            socios=cartel,
            logradouro="AVENIDA DAS ACACIAS",
            numero="77",
            cep="99000077",
        ),
        # Aberta semanas antes de ganhar uma obra grande, com capital simbólico.
        _empresa(
            3,
            "GAMA PAVIMENTACAO LTDA",
            "4211101",
            data_inicio_atividade=date(2024, 2, 10),
            capital_social=1_000.0,
        ),
        _empresa(4, "DELTA PAPELARIA LTDA", "4761003"),
        # MEI que faturou bem acima do teto anual.
        _empresa(
            5,
            "EPSILON MANUTENCAO PREDIAL",
            "4321500",
            mei=True,
            porte="MICRO EMPRESA",
            capital_social=5_000.0,
        ),
        # CNPJ baixado antes da assinatura.
        _empresa(
            6,
            "ZETA TRANSPORTES LTDA",
            "4930202",
            situacao_cadastral="BAIXADA",
            data_situacao_cadastral=date(2023, 11, 20),
        ),
        # Sócio que entrou pouco antes do contrato.
        _empresa(
            7,
            "ETA LIMPEZA E CONSERVACAO LTDA",
            "8121400",
            socios=[
                Socio(nome="PESSOA FICTICIA 7", qualificacao="Sócio-Administrador"),
                Socio(
                    nome="CARLOS ANDRADE (FICTICIO)",
                    documento_mascarado="***000123**",
                    qualificacao="Sócio",
                    data_entrada=date(2024, 3, 2),
                ),
            ],
        ),
    ]
    normais = [
        "TETA INFORMATICA LTDA",
        "IOTA MATERIAIS DE CONSTRUCAO LTDA",
        "CAPA FARMACIA E DROGARIA LTDA",
        "LAMBDA COMBUSTIVEIS LTDA",
        "MI ELETRICA E HIDRAULICA LTDA",
        "NI GRAFICA E EDITORA LTDA",
        "XI SERVICOS MEDICOS LTDA",
        "OMICRON PNEUS LTDA",
        "PI MOVEIS ESCOLARES LTDA",
        "RO CLIMATIZACAO LTDA",
    ]
    cnaes = ["4751201", "4744099", "4771701", "4731800", "4742300"]
    lista += [_empresa(10 + i, nome, cnaes[i % 5]) for i, nome in enumerate(normais)]
    return {e.cnpj: e for e in lista}


def _contratos(empresas: dict[str, Empresa]) -> list[Contrato]:
    seq = count(1)

    def novo(n: int, objeto: str, valor: float, dia: int, categoria="Compras", **kw) -> Contrato:
        emp = empresas[_cnpj(n)]
        return Contrato(
            id=f"{ORGAO_CNPJ}-2-{next(seq):06d}/2024",
            orgao_cnpj=ORGAO_CNPJ,
            orgao_nome=ORGAO_NOME,
            orgao_esfera="M",
            uf="ZZ",
            municipio="Vila Serena",
            fornecedor_documento=emp.cnpj,
            fornecedor_nome=emp.razao_social,
            tipo_pessoa="PJ",
            objeto=objeto,
            categoria=categoria,
            valor_global=valor,
            data_assinatura=INICIO + timedelta(days=dia),
            **kw,
        )

    cs = [
        novo(1, "Gêneros alimentícios para a merenda escolar", 48_300.00, 5),
        novo(2, "Gêneros alimentícios para a merenda escolar", 46_900.00, 6),
        novo(1, "Hortifrutigranjeiros para as escolas municipais", 21_750.00, 40),
        novo(2, "Hortifrutigranjeiros para as escolas municipais", 22_180.00, 41),
        novo(3, "Recapeamento asfáltico de vias urbanas", 1_480_000.00, 20, "Obras"),
        novo(5, "Manutenção predial das unidades de saúde", 58_000.00, 12, "Serviços"),
        novo(5, "Manutenção predial das escolas", 56_400.00, 70, "Serviços"),
        novo(6, "Transporte escolar rural", 34_500.00, 15, "Serviços"),
        # Divulgado no PNCP 40 dias corridos depois da assinatura: passa do prazo do art. 94.
        novo(
            7,
            "Limpeza e conservação do paço municipal",
            29_800.00,
            25,
            "Serviços",
            data_publicacao=INICIO + timedelta(days=65),
            compra_id=f"{ORGAO_CNPJ}-1-000950/2024",
        ),
        # Cresceu 34% por termos aditivos de acréscimo (ver _termos), acima dos 25% da lei.
        novo(
            11,
            OBJETO_ADITIVADO,
            180_000.00,
            8,
            tipo="Contrato (termo inicial)",
            valor_inicial=180_000.00,
        ),
    ]
    # Três dispensas separadas da mesma papelaria: juntas passam do limite.
    for i, (valor, dia) in enumerate([(24_900.0, 10), (23_800.0, 38), (24_300.0, 66)]):
        cs.append(
            novo(
                4,
                "Material de expediente",
                valor,
                dia,
                compra_id=f"{ORGAO_CNPJ}-1-{900 + i:06d}/2024",
                modalidade_id=8,
                modalidade="Dispensa",
            )
        )
    # Pregão de combustível: a gasolina saiu bem acima do preço de bomba (ver _combustivel).
    cs.append(
        novo(
            13,
            "Aquisição de gasolina comum e óleo diesel S10 para a frota municipal",
            102_450.00,
            28,
            compra_id=COMPRA_COMBUSTIVEL,
        )
    )
    # Compras do dia a dia, de fornecedores sem nada de anormal.
    objetos = [
        "Suprimentos de informática",
        "Material de construção para reparos",
        "Medicamentos da farmácia básica",
        "Combustível para a frota",
        "Material elétrico",
        "Impressão de cartilhas",
        "Plantões médicos",
        "Pneus para a frota",
        "Carteiras escolares",
        "Manutenção de ar-condicionado",
    ]
    valores = [6_200, 8_750, 11_300, 15_900, 4_480, 9_120, 13_640, 7_350, 10_200, 5_980]
    for rodada in range(4):
        for i, objeto in enumerate(objetos):
            categoria = "Serviços" if i in (6, 9) else "Compras"
            valor = valores[(i + rodada * 3) % len(valores)] * (1 + 0.07 * rodada)
            extra = {"compra_id": COMPRA_REMEDIOS} if (rodada, i) == (0, 2) else {}
            cs.append(
                novo(10 + i, objeto, round(valor, 2), 3 + rodada * 27 + i, categoria, **extra)
            )
    return cs


OBJETO_ADITIVADO = "Material de construção para manutenção das escolas"


def _termos(contratos: list[Contrato]) -> dict[str, list[TermoContrato]]:
    """Dois aditivos de acréscimo (R$ 63 mil) e um reajuste no contrato de material de
    construção: o reajuste não conta e ainda aumenta a base de cálculo."""
    alvo = next(c for c in contratos if c.objeto == OBJETO_ADITIVADO)
    return {
        alvo.id: [
            TermoContrato(
                sequencial=1,
                numero="001/2024",
                tipo="Termo Aditivo",
                objeto="Acréscimo quantitativo de cimento e areia",
                data_assinatura=date(2024, 4, 20),
                acrescimo_supressao=True,
                valor_acrescido=36_000.00,
            ),
            TermoContrato(
                sequencial=2,
                numero="001/2024",
                tipo="Termo de Apostilamento",
                objeto="Reajuste de preços pelo INPC",
                data_assinatura=date(2024, 5, 10),
                reajuste=True,
                valor_acrescido=5_400.00,
            ),
            TermoContrato(
                sequencial=3,
                numero="002/2024",
                tipo="Termo Aditivo",
                objeto="Acréscimo quantitativo de blocos e telhas",
                data_assinatura=date(2024, 6, 5),
                acrescimo_supressao=True,
                valor_acrescido=27_000.00,
            ),
        ]
    }


COMPRA_REMEDIOS = f"{ORGAO_CNPJ}-1-000950/2024"


def _tabela_cmed() -> TabelaCMED:
    """Recorte inventado da lista da CMED (laboratórios e marcas fictícios)."""

    def ap(substancia: str, apresentacao: str, pf: float, produto: str) -> ApresentacaoCMED:
        return ApresentacaoCMED(
            substancia=substancia,
            laboratorio="LABORATORIO FICTICIO S.A.",
            produto=produto,
            apresentacao=apresentacao,
            pf=pf,
        )

    return TabelaCMED(
        publicada_em=FIM,
        arquivo="lista_pmvg_ficticia.xlsx",
        coluna="PF 23 %",
        apresentacoes=[
            ap("LOSARTANA POTÁSSICA", "50 MG COM REV CT BL AL PLAS TRANS X 30", 12.0, "PRESSAO"),
            ap("LOSARTANA POTÁSSICA", "50 MG COM REV CT BL AL PLAS TRANS X 10", 4.5, "TENSIL"),
            ap("DIPIRONA MONOIDRATADA", "500 MG COM CT BL AL PLAS TRANS X 10", 6.0, "DORZERO"),
        ],
    )


def _itens_remedios() -> list[ItemCompra]:
    """A farmácia venceu a losartana por mais que o dobro do teto da CMED; a dipirona, não."""
    doc = _cnpj(12)

    def item(n: int, descricao: str, valor: float) -> ItemCompra:
        return ItemCompra(
            compra_id=COMPRA_REMEDIOS,
            numero=n,
            descricao=descricao,
            material=True,
            unidade="COMPRIMIDO",
            quantidade=20_000,
            tem_resultado=True,
            resultados=[
                ResultadoItem(
                    fornecedor_documento=doc,
                    fornecedor_nome="CAPA FARMACIA E DROGARIA LTDA",
                    quantidade=20_000,
                    valor_unitario=valor,
                )
            ],
        )

    return [
        item(1, "LOSARTANA POTASSICA 50 MG COMPRIMIDO", 0.98),
        item(2, "DIPIRONA SODICA 500 MG COMPRIMIDO", 0.41),
    ]


def _sancoes() -> dict[str, list[Sancao]]:
    """A distribuidora de combustível foi declarada inidônea por outro órgão: a punição vale
    para toda a administração, inclusive para Vila Serena."""
    doc = _cnpj(13)
    return {
        doc: [
            Sancao(
                cadastro="CEIS",
                codigo="000001",
                documento=doc,
                nome="LAMBDA COMBUSTIVEIS LTDA",
                categoria="Declaração de Inidoneidade com prazo determinado",
                data_inicio=date(2023, 9, 1),
                data_fim=date(2026, 9, 1),
                abrangencia="Todas as Esferas em todos os Poderes",
                orgao_sancionador="SECRETARIA DE ESTADO FICTICIA",
                uf_sancionador="ZZ",
                esfera_sancionador="ESTADUAL",
                processo="0000/2023 (FICTICIO)",
            )
        ]
    }


COMPRA_COMBUSTIVEL = f"{ORGAO_CNPJ}-1-000950/2024"


def _combustivel() -> tuple[list[ItemCompra], TabelaANP]:
    """Itens do pregão de combustível e o preço de bomba (fictício) de Vila Serena: a
    gasolina saiu 33% acima do posto mais caro; o diesel, dentro do normal."""
    resultado = dict(fornecedor_documento=_cnpj(13), fornecedor_nome="LAMBDA COMBUSTIVEIS LTDA")
    dia = INICIO + timedelta(days=24)
    itens = [
        ItemCompra(
            compra_id=COMPRA_COMBUSTIVEL,
            numero=n,
            descricao=descricao,
            material=True,
            unidade="LITRO",
            quantidade=litros,
            tem_resultado=True,
            resultados=[
                ResultadoItem(
                    **resultado,
                    quantidade=litros,
                    valor_unitario=preco,
                    valor_total=preco * litros,
                    data=dia,
                )
            ],
        )
        for n, descricao, litros, preco in [
            (1, "GASOLINA COMUM", 6_000.0, 8.49),
            (2, "ÓLEO DIESEL S10", 8_000.0, 6.44),
        ]
    ]
    precos = [
        PrecoANP(produto=p, mes=dia.replace(day=1), uf="ZZ", municipio="VILA SERENA",
                 postos=9, medio=medio, minimo=medio - 0.20, maximo=maximo)
        for p, medio, maximo in [("GASOLINA COMUM", 6.19, 6.39), ("OLEO DIESEL S10", 6.21, 6.49)]
    ]  # fmt: skip
    return itens, TabelaANP(precos)


def _diario(contratos: list[Contrato]) -> DiarioOficial:
    """Dois extratos no diário oficial: um contrato que também está no PNCP e um que não está."""
    publicado = contratos[0]
    sumido = _cnpj(40)
    extratos = [
        ExtratoContrato(
            diario_data=publicado.data_assinatura + timedelta(days=3),
            diario_url="https://exemplo.invalid/vila-serena/diario-oficial.pdf",
            numero="12/2024",
            contratante="MUNICÍPIO DE VILA SERENA",
            fornecedor_documento=publicado.fornecedor_documento,
            valor=publicado.valor_global,
            data_assinatura=publicado.data_assinatura,
            leis=["14.133"],
            trecho="EXTRATO DO CONTRATO Nº 12/2024 (FICTÍCIO)",
        ),
        ExtratoContrato(
            diario_data=date(2024, 5, 8),
            diario_url="https://exemplo.invalid/vila-serena/diario-oficial.pdf",
            numero="31/2024",
            contratante="MUNICÍPIO DE VILA SERENA - SECRETARIA MUNICIPAL DE OBRAS",
            fornecedor_documento=sumido,
            valor=184_500.0,
            data_assinatura=date(2024, 5, 6),
            leis=["14.133"],
            trecho=(
                "EXTRATO DO CONTRATO Nº 31/2024 CONTRATANTE: MUNICÍPIO DE VILA SERENA - "
                "SECRETARIA MUNICIPAL DE OBRAS. CONTRATADA: CONSTRUTORA HORIZONTE FICTÍCIA "
                "LTDA, CNPJ: 00.000.040/0001-00. OBJETO: RECAPEAMENTO DE VIAS (FICTÍCIO). "
                "VALOR TOTAL: R$ 184.500,00. FUNDAMENTO: LEI Nº 14.133/2021. DATA DE "
                "ASSINATURA: 06/05/2024."
            ),
        ),
    ]
    no_pncp = {publicado.fornecedor_documento: [publicado], sumido: []}
    return DiarioOficial(
        cidade="Vila Serena (ZZ)", codigo_ibge="9999999", diarios=60, extratos=extratos,
        no_pncp=no_pncp,
    )  # fmt: skip


def _doacoes() -> list[Doacao]:
    """O sócio que entrou na empresa de limpeza doou para a campanha do prefeito fictício."""
    return [
        Doacao(
            doador="CARLOS ANDRADE (FICTICIO)", doador_meio_cpf="000123",
            candidato="PREFEITO FICTICIO DE VILA SERENA", cargo="Prefeito", partido="PFI",
            valor=20_000.0, data=date(2020, 10, 2), municipio="VILA SERENA", uf="ZZ",
            eleicao=2020,
        ),
        Doacao(
            doador="PESSOA QUE NAO E SOCIA (FICTICIA)", doador_meio_cpf="000999",
            candidato="PREFEITO FICTICIO DE VILA SERENA", cargo="Prefeito", partido="PFI",
            valor=1_000.0, data=date(2020, 10, 5), municipio="VILA SERENA", uf="ZZ",
            eleicao=2020,
        ),
    ]  # fmt: skip


def _diretas() -> DiretasSemPNCP:
    """Uma dispensa de R$ 640 mil empenhada (TCE fictício) que não aparece no PNCP."""
    empenhos = [
        EmpenhoDireto(
            orgao="PREFEITURA MUNICIPAL DE VILA SERENA",
            credor_documento="00000000009900",
            credor_nome="OMEGA EVENTOS FICTICIOS LTDA",
            valor=v,
            data=date(2024, m, 12),
            modalidade="dispensa",
            elemento="33903999 - OUTROS SERVIÇOS DE TERCEIROS - PJ",
            historico=f"Processo PVS.2024.00{n}/2024 - Locação de estrutura para eventos "
            "(fictício)",
            empenho=f"{n}-2024",
            ano=2024,
        )
        for n, m, v in ((311, 4, 400_000.0), (402, 5, 240_000.0))
    ]
    lista, _ = credores(empenhos, "prefeitura")
    for c in lista:
        c.no_pncp = 0
    return DiretasSemPNCP(
        cidade="Vila Serena", ano=2024, orgao="MUNICIPIO DE VILA SERENA (FICTICIO)",
        credores=lista,
    )  # fmt: skip


def coleta_demo() -> Coleta:
    empresas = _empresas()
    contratos = _contratos(empresas)
    return Coleta(
        cnpj_orgao=ORGAO_CNPJ,
        contratos=contratos,
        empresas=empresas,
        falhas=[],
        sancoes=_sancoes(),
        lista_sancoes=FIM,
        cmed=IndiceCMED.montar(_tabela_cmed()),
        itens_remedios=_itens_remedios(),
        termos=_termos(contratos),
        itens_combustivel=_combustivel()[0],
        precos_anp=_combustivel()[1],
        diario=_diario(contratos),
        doacoes=_doacoes(),
        diretas=_diretas(),
        doacoes_resumo=(
            "doações de campanha (TSE, eleição de 2020) a eleitos de VILA SERENA: 2 doador(es) "
            "pessoa física comparados aos sócios dos fornecedores"
        ),
    )


def relatorio_demo() -> Relatorio:
    """Relatório completo de uma prefeitura fictícia, sem acessar nenhuma API."""
    return montar_relatorio(coleta_demo(), INICIO, FIM)


# --------------------------------------------------------------------------- regional

VIZINHOS = {
    "00000000000200": "MUNICIPIO DE MONTE CLARO (FICTICIO)",
    "00000000000300": "MUNICIPIO DE RIO MANSO (FICTICIO)",
}


def _omega() -> Empresa:
    """Terceira empresa do grupo da merenda: mesma dona, endereço próprio."""
    return _empresa(
        8,
        "OMEGA DISTRIBUIDORA DE ALIMENTOS LTDA",
        "4639701",
        socios=[Socio(nome="JOANA PRADO (FICTICIA)", qualificacao="Sócio-Administrador")],
    )


def _contratos_vizinho(
    orgao: str, nome: str, empresas: dict[str, Empresa], itens: list[tuple[int, str, float, int]]
) -> list[Contrato]:
    cs = []
    for i, (n, objeto, valor, dia) in enumerate(itens, start=1):
        emp = empresas[_cnpj(n)]
        cs.append(
            Contrato(
                id=f"{orgao}-2-{i:06d}/2024",
                orgao_cnpj=orgao,
                orgao_nome=nome,
                uf="ZZ",
                fornecedor_documento=emp.cnpj,
                fornecedor_nome=emp.razao_social,
                tipo_pessoa="PJ",
                objeto=objeto,
                categoria="Compras",
                valor_global=valor,
                data_assinatura=INICIO + timedelta(days=dia),
            )
        )
    return cs


def coletas_regionais_demo() -> list[Coleta]:
    """Três prefeituras fictícias vizinhas; o grupo da merenda aparece nas três."""
    empresas = _empresas()
    omega = _omega()
    empresas[omega.cnpj] = omega
    merenda = "Gêneros alimentícios para a merenda escolar"
    vizinhos = {
        "00000000000200": [
            (1, merenda, 52_400.0, 9),
            (8, merenda, 49_800.0, 11),
            (13, "Combustível para a frota", 18_200.0, 14),
            (15, "Impressão de material escolar", 6_900.0, 30),
            (10, "Suprimentos de informática", 8_100.0, 45),
        ],
        "00000000000300": [
            (2, merenda, 61_300.0, 18),
            (8, merenda, 58_750.0, 19),
            (13, "Combustível para a frota", 22_400.0, 33),
            (18, "Carteiras escolares", 31_000.0, 52),
        ],
    }
    coletas = [coleta_demo()]
    for orgao, itens in vizinhos.items():
        contratos = _contratos_vizinho(orgao, VIZINHOS[orgao], empresas, itens)
        usadas = {c.fornecedor_documento for c in contratos}
        coletas.append(
            Coleta(
                cnpj_orgao=orgao,
                contratos=contratos,
                empresas={d: e for d, e in empresas.items() if d in usadas},
                falhas=[],
            )
        )
    return coletas


def relatorio_regional_demo() -> RelatorioRegional:
    """Análise regional de três prefeituras fictícias, sem acessar nenhuma API."""
    return montar_regional(coletas_regionais_demo(), INICIO, FIM)
