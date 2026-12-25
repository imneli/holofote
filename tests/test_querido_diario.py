"""Diário oficial (Querido Diário) x PNCP: leitura de extratos, conectores e a regra
`contrato_fora_do_pncp`. Órgãos, empresas, CNPJs e valores fictícios; os formatos imitam os
modelos de extrato vistos em diários de verdade."""

from __future__ import annotations

from datetime import date

import httpx
import pytest
import respx

from holofote.fontes.extratos import cnpjs, extratos_de_contrato, valor_em_reais
from holofote.fontes.pncp_busca import BuscaPNCP
from holofote.fontes.querido_diario import QueridoDiario
from holofote.http import ClienteHTTP
from holofote.modelos import Contrato
from holofote.radar.diario_oficial import contrato_fora_do_pncp, elegivel, situacao

EMPRESA = "12345678000195"  # fictício, com dígitos verificadores válidos
OUTRA = "98765432000198"
ORGAO = "11222333000181"
DIA = date(2025, 2, 5)


def _ler(texto: str, **kw):
    return extratos_de_contrato(texto, DIA, "https://exemplo.invalid/diario.pdf", **kw)


# ---------------------------------------------------------------- leitura dos extratos


def test_cnpj_com_tropecos_do_pdf():
    assert cnpjs("CNPJ: 12.345.678/0001-95") == [EMPRESA]
    assert cnpjs("CNPJ: 12.345.678.0001- 95") == [EMPRESA]  # ponto no lugar da barra
    assert cnpjs("CNPJ: 012.345.678/0001-95") == [EMPRESA]  # zero a mais na frente
    assert cnpjs("CNPJ: 12345.678/0001-95") == [EMPRESA]  # ponto faltando
    assert cnpjs("CNPJ 12345678000195") == [EMPRESA]
    assert cnpjs("CNPJ: 12.345.678/0001-96") == []  # dígito verificador errado


def test_valor_em_reais():
    assert valor_em_reais("R$ 1.234.567,89 (um milhão...)") == 1234567.89
    assert valor_em_reais("R$840,00") == 840.0
    assert valor_em_reais("R$ 17.407, 20") == 17407.20
    assert valor_em_reais("sem valor") is None


UBERLANDIA = """
Uberlândia, 3 de fevereiro de 2025. FULANO DE TAL Diretor
EXTRATO DO CONTRATO ADMINISTRATIVO Nº 007/2025 CONTRATANTE: DEPARTAMENTO MUNICIPAL DE ÁGUA E
ESGOTO – DMAE. CONTRATADA: EMPRESA FICTÍCIA DE RESÍDUOS S.A., CNPJ: 12.345.678.0001-
95. REPRESENTANTE DA CONTRATADA: PESSOA FICTÍCIA. OBJETO: RECOLHIMENTO DE RESÍDUOS. PREGÃO
ELETRÔNICO Nº: 290/2024 ATA DE REGISTRO DE PREÇOS Nº: 027/2024 CONTRATO ADMINISTRATIVO Nº:
007/2025 DOTAÇÃO ORÇAMENTÁRIA: 17.01.17.512.5001.2.959.3.3.90.39. VALOR TOTAL DO CONTRATO: O
VALOR TOTAL/GLOBAL DA CONTRATAÇÃO É DE R$ 17.407,20 (DEZESSETE MIL, QUATROCENTOS E SETE REAIS
E VINTE CENTAVOS). PRAZO DE VIGÊNCIA: DA DATA DE ASSINATURA ATÉ 31/12/2025, NA FORMA DO ART.
105 DA LEI FEDERAL N° 14.133, DE 2021. DATA DE ASSINATURA: 30 DE JANEIRO DE 2025.
EXTRATO DO SEGUNDO ADITAMENTO AO CONTRATO Nº 100/2023 CONTRATANTE: MUNICÍPIO DE EXEMPLO
CONTRATADA: OUTRA EMPRESA LTDA, CNPJ: 98.765.432/0001-98. VALOR: R$ 1.000,00.
"""


def test_modelo_contratante_contratada_com_data_por_extenso():
    (e,) = _ler(UBERLANDIA)  # o aditamento fica de fora
    assert e.numero == "7/2025"
    assert e.contratante.startswith("DEPARTAMENTO MUNICIPAL DE ÁGUA")
    assert e.fornecedor_documento == EMPRESA
    assert e.valor == 17407.20
    assert e.data_assinatura == date(2025, 1, 30)  # não confunde com "ATÉ 31/12/2025"
    assert e.leis == ["14.133"]
    assert e.completo


BELO_HORIZONTE = """
Extrato do Contrato Administrativo Processo: 01.000000.24.00 Nº do Contrato GRP: 000030
Modalidade: Inexigibilidade de Licitação nº 014/2024 Contratante: Fundação Municipal de
Cultura Contratado(a): Editora Fictícia Ltda., CNPJ nº: 12.345.678/0001-95 Objeto: Assinatura
de periódicos. Valor total: R$ 37.946,00 Prazo: 31/10/2024 a 30/10/2025 Assinatura: 31/10/2024
Belo Horizonte, 12 de novembro de 2024 Fulano Diretor NOTIFICAÇÃO POR DESCUMPRIMENTO
CONTRATUAL OUTRA EMPRESA LTDA, CNPJ 98.765.432/0001-98, multa de R$ 5.000,00.
"""


def test_modelo_contratado_a_e_corte_no_ato_seguinte():
    (e,) = _ler(BELO_HORIZONTE)
    assert e.fornecedor_documento == EMPRESA
    assert e.valor == 37946.0
    assert e.data_assinatura == date(2024, 10, 31)
    assert "NOTIFICAÇÃO" not in e.trecho  # o ato seguinte não entra no extrato


MARINGA = """
EXTRATO DE CONTRATO Nº 5770942/2025 Processo nº 01.14.00000000/2024.35 CONTRATO DE AQUISIÇÃO
DE BENS Nº 305/2025 MUNICÍPIO DE EXEMPLO, pessoa jurídica de direito público interno, inscrito
no CNPJ sob nº 11.222.333/0001-81, doravante denominado Contratante, e a empresa EMPRESA
FICTÍCIA LTDA, pessoa jurídica de direito privado, inscrita no CNPJ sob o nº
12.345.678/0001-95, doravante denominada Contratada. OBJETO: aquisição de caixas de som.
VALOR MENSAL: R$ 1.000,00. VALOR GLOBAL: R$ 12.000,00.
"""


def test_cnpj_do_contratante_vem_antes_e_valor_global_ganha_do_mensal():
    (e,) = _ler(MARINGA, ignorar={ORGAO})
    assert e.fornecedor_documento == EMPRESA
    assert e.valor == 12000.0
    assert e.data_assinatura is None
    assert e.data_referencia == DIA  # sem data de assinatura, vale a do diário


ALAGOINHAS = """
EXTRATO DE CONTRATO Contrato n.º 025/2025 – Contratante: Município de Exemplo – CNPJ/MF n.º
11.222.333/0001-81 – Contratada: EMPRESA FICTÍCIA LTDA – CNPJ/MF nº 12.345.678/0001-95 –
Procedimento Licitatório: Pregão Eletrônico nº 083/2023. – Objeto: AQUISIÇÃO DE MEDICAMENTOS.
– Valor estimado: R$ 1.001.070,76 (um milhão...). - Data de Assinatura: 04 de fevereiro de
2025. Contrato n.º 026/2025 – Contratante: Município de Exemplo – CNPJ/MF n.º
11.222.333/0001-81 – Contratada: OUTRA EMPRESA LTDA. – CNPJ/MF nº 98.765.432/0001-98. –
Objeto: AQUISIÇÃO DE CURATIVOS. – Valor estimado: R$ 50.000,00. - Data de Assinatura: 05 de
fevereiro de 2025.
"""


def test_extrato_com_varios_contratos_vira_um_por_contrato():
    a, b = _ler(ALAGOINHAS, ignorar={ORGAO})
    assert (a.numero, a.fornecedor_documento, a.valor) == ("25/2025", EMPRESA, 1001070.76)
    assert (b.numero, b.fornecedor_documento, b.valor) == ("26/2025", OUTRA, 50000.0)
    assert b.data_assinatura == date(2025, 2, 5)


RIO = """
EXTRATO DE INSTRUMENTO CONTRATUAL Processo Instrutivo nº: XXX-PRO-2025/00001 Contrato nº:
04/2025 Data da assinatura: 20/02/2025. Partes: O Município de Exemplo e EMPRESA FICTÍCIA
LTDA. Objeto: manutenção predial. Valor: R$ 250.000,00.
"""


def test_extrato_sem_cnpj_e_lido_mas_fica_incompleto():
    (e,) = _ler(RIO)
    assert e.fornecedor_documento is None
    assert e.valor == 250000.0
    assert e.data_assinatura == date(2025, 2, 20)
    assert not e.completo


@pytest.mark.parametrize(
    "texto",
    [
        # contratação temporária de pessoal
        "EXTRATO DE INSTRUMENTO CONTRATUAL - Partes: Município de Exemplo e Servidores "
        "Contratados por Prazo Determinado. CNPJ 12.345.678/0001-95 Valor: R$ 10,00",
        "Extrato de Contrato de Prestação de Serviço por Tempo Determinado CONTRATADO: Fulano",
        "EXTRATO DE CONTRATO DE TRABALHO N° 004/2025 CONTRATADO: Fulano FUNÇÃO: Enfermeiro",
        # estatal (Lei 13.303)
        "EXTRATO DO CONTRATO Nº 001/2025 CONTRATANTE: EMPRESA MUNICIPAL. CONTRATADA: EMPRESA "
        "FICTÍCIA LTDA - CNPJ 12.345.678/0001-95 FUNDAMENTO: LEI Nº 13.303/2016. VALOR: R$ 10,00",
        # termos que não são contrato novo
        "EXTRATO DO TERMO DE COLABORAÇÃO Nº 1/2025 PARTES: MUNICÍPIO E ASSOCIAÇÃO",
        "EXTRATO DO CONTRATO DE DOAÇÃO COM ENCARGO CONTRATADA: EMPRESA CNPJ 12.345.678/0001-95",
        # estatal, entidade privada e consórcio: fora do PNCP obrigatório que a regra cobra
        "Extrato do Contrato PDB.1.2025 Contratante: Empresa de Processamento de Dados do "
        "Município S/A. CNPJ: 11.222.333/0001-81 Nome e CNPJ do Contratado: Empresa Fictícia "
        "Ltda, 12.345.678/0001-95. Valor: R$ 10,00",
        "EXTRATO DE CONTRATO - FORNECIMENTO PARTES: CIA DE SANEAMENTO DE EXEMPLO e EMPRESA "
        "FICTÍCIA LTDA - C.N.P.J. 12.345.678/0001-95. VALOR: R$ 10,00",
        "EXTRATO DE CONTRATO Nº 1/2025 CONTRATANTE: ASSOCIAÇÃO FICTÍCIA, PESSOA JURÍDICA DE "
        "DIREITO PRIVADO. CONTRATADA: EMPRESA FICTÍCIA LTDA, CNPJ 12.345.678/0001-95",
        "EXTRATO DO CONTRATO Nº 198/2024 CONTRATANTE: MUNICÍPIO DE EXEMPLO. CONTRATADA: "
        "CONSÓRCIO FICTÍCIO, CNPJ: 12.345.678/0001-95. VALOR TOTAL: R$ 6.000.000,00",
        # "extrato de contrato" que é alteração de contrato antigo
        "EXTRATO DE CONTRATO 2026 – Contrato nº 20/2023 – 3ª Alteração Contratual PARTES: "
        "MUNICÍPIO e EMPRESA FICTÍCIA. CNPJ: 12.345.678/0001-95 OBJETO: PRORROGAÇÃO",
        "Extrato do Contrato: Contrato Nº 460/2022 Partes: MUNICÍPIO DE EXEMPLO e a empresa "
        "FICTÍCIA, CNPJ 12.345.678/0001-95. Valor: R$ 10,00",
        "EXTRATO DE CONTRATO Nº 5/2025 PARTES: MUNICÍPIO DE EXEMPLO e EMPRESA FICTÍCIA. CNPJ: "
        "12.345.678/0001-95 OBJETO: REAJUSTE de 4,22% Valor: R$ 10,00",
        # título solto (sumário) e menção no meio do texto
        "EXTRATO DE CONTRATO . . . . . . . . . . . . . 12",
        "a publicação de extratos de contrato no diário dá agilidade à aquisição",
    ],
)
def test_o_que_nao_e_extrato_de_contrato_novo(texto):
    assert _ler(texto) == []


# ---------------------------------------------------------------- a regra


def _extrato(**kw):
    (e,) = _ler(UBERLANDIA)
    return e.model_copy(update=kw)


def _no_pncp(valor=17407.20, assinatura=date(2025, 1, 30), cnpj=EMPRESA, **kw) -> Contrato:
    return Contrato(
        id="11222333000181-2-000007/2025",
        orgao_cnpj=ORGAO,
        orgao_nome="AUTARQUIA DE EXEMPLO",
        fornecedor_documento=cnpj,
        fornecedor_nome="EMPRESA FICTÍCIA",
        objeto="",
        valor_global=valor,
        data_assinatura=assinatura,
        codigo_ibge="9999999",
        **kw,
    )


HOJE = date(2025, 12, 1)


def test_achado_no_pncp_nao_dispara():
    e = _extrato()
    assert situacao(e, [_no_pncp()]) == "achado"
    # outro estabelecimento da mesma empresa, centavos de diferença, outra data: é o mesmo
    filial = _no_pncp(valor=17407.0, cnpj="12345678000276", assinatura=date(2025, 6, 1))
    assert situacao(e, [filial]) == "achado"
    assert contrato_fora_do_pncp([e], {EMPRESA: [_no_pncp()]}, cidade="X", hoje=HOJE) == []


def test_mesmo_fornecedor_perto_da_data_com_outro_valor_e_duvida_e_nao_dispara():
    e = _extrato()
    perto = _no_pncp(valor=99_000.0, assinatura=date(2025, 3, 1))
    assert situacao(e, [perto]) == "duvida"
    assert contrato_fora_do_pncp([e], {EMPRESA: [perto]}, cidade="X", hoje=HOJE) == []


def test_busca_cortada_nao_afirma_ausencia():
    e = _extrato()
    recentes = [_no_pncp(valor=1.0, assinatura=date(2026, 11, 1))] * 300
    assert situacao(e, recentes) == "duvida"
    assert situacao(e, recentes[:10]) == "ausente"


def test_ausente_dispara_com_link_e_extrato():
    e = _extrato()
    longe = _no_pncp(valor=99_000.0, assinatura=date(2023, 3, 1))
    (a,) = contrato_fora_do_pncp([e], {EMPRESA: [longe]}, cidade="Exemplo (MG)", hoje=HOJE)
    assert a.regra == "contrato_fora_do_pncp"
    assert a.severidade == "media"
    assert "publicado no diário oficial em 05/02/2025, não encontrado no PNCP" in a.titulo
    assert "nº 7/2025" in a.titulo
    assert "R$ 17.407,20" in a.descricao and "30/01/2025" in a.descricao
    assert "1 outro(s) contrato(s)" in a.descricao
    assert a.evidencias["diario"] == "https://exemplo.invalid/diario.pdf"
    assert a.evidencias["cnpj_contratado"] == EMPRESA
    assert "EXTRATO DO CONTRATO" in a.evidencias["extrato"]
    assert a.fornecedores == []  # a falha é de quem contratou: não pesa no ranking da empresa


def test_sem_consulta_ao_pncp_nao_dispara():
    assert contrato_fora_do_pncp([_extrato()], {}, cidade="X", hoje=HOJE) == []


def test_elegibilidade():
    e = _extrato()
    assert elegivel(e, HOJE)
    assert not elegivel(e, date(2025, 2, 20))  # ainda no prazo legal de divulgação
    assert not elegivel(e.model_copy(update={"fornecedor_documento": None}), HOJE)
    assert not elegivel(e.model_copy(update={"leis": ["8.666"]}), HOJE)
    antigo = e.model_copy(update={"leis": [], "data_assinatura": date(2023, 5, 1)})
    assert not elegivel(antigo, HOJE)  # antes de 2024 sem citar a 14.133: pode ser 8.666
    assert elegivel(e.model_copy(update={"leis": []}), HOJE)


# ---------------------------------------------------------------- conectores


def _gazette(dia: str, n: int) -> dict:
    return {
        "territory_id": "9999999",
        "date": dia,
        "edition": str(n),
        "is_extra_edition": False,
        "url": f"https://data.exemplo.invalid/9999999/{dia}/{n}.pdf",
        "txt_url": f"https://data.exemplo.invalid/9999999/{dia}/{n}.txt",
        "excerpts": [],
    }


def _qd() -> QueridoDiario:
    http = ClienteHTTP("https://api.queridodiario.org.br", tentativas=2, espera_base=0)
    return QueridoDiario(http, espera_base=0)


@respx.mock
async def test_querido_diario_pagina_os_diarios():
    paginas = [
        {"total_gazettes": 101, "gazettes": [_gazette("2025-02-03", i) for i in range(100)]},
        {"total_gazettes": 101, "gazettes": [_gazette("2025-02-04", 100)]},
    ]
    rota = respx.get("https://api.queridodiario.org.br/gazettes").mock(
        side_effect=[httpx.Response(200, json=p) for p in paginas]
    )
    diarios = await _qd().diarios("9999999", date(2025, 2, 1), date(2025, 2, 28))
    assert len(diarios) == 101
    assert diarios[-1].data == date(2025, 2, 4) and diarios[-1].edicao == "100"
    assert rota.calls[1].request.url.params["offset"] == "100"
    assert rota.calls[0].request.url.params["territory_ids"] == "9999999"


@respx.mock
async def test_querido_diario_texto_fica_em_cache_e_tenta_de_novo():
    rota = respx.get("https://data.exemplo.invalid/9999999/2025-02-03/1.txt").mock(
        side_effect=[httpx.Response(520), httpx.Response(200, text=UBERLANDIA)]
    )
    qd = _qd()
    from holofote.fontes.querido_diario import diario_de_qd

    d = diario_de_qd(_gazette("2025-02-03", 1))
    assert await qd.texto(d) == UBERLANDIA
    assert await qd.texto(d) == UBERLANDIA  # do disco
    assert rota.call_count == 2


@respx.mock
async def test_querido_diario_cobertura():
    respx.get("https://api.queridodiario.org.br/cities/9999999").mock(
        return_value=httpx.Response(
            200,
            json={
                "city": {
                    "territory_id": "9999999",
                    "territory_name": "Exemplo",
                    "state_code": "MG",
                    "level": "3",
                    "availability_date": "2024-04-18",
                }
            },
        )
    )
    c = await _qd().cobertura("9999999")
    assert c.coberta and c.nivel == 3 and c.disponivel_desde == date(2024, 4, 18)


@respx.mock
async def test_busca_pncp_fica_so_com_o_fornecedor_e_a_cidade():
    def item(ni: str, ibge: str, valor: float) -> dict:
        return {
            "numero_controle_pncp": f"{ORGAO}-2-000001/2025",
            "item_url": f"/contratos/{ORGAO}/2025/1",
            "orgao_cnpj": ORGAO,
            "orgao_nome": "MUNICIPIO DE EXEMPLO",
            "esfera_id": "M",
            "codigo_ibge": ibge,
            "municipio_nome": "Exemplo",
            "fornecedor_ni": ni,
            "valor_global": valor,
            "data_assinatura": "2025-01-30",
        }

    rota = respx.get("https://pncp.gov.br/api/search/").mock(
        return_value=httpx.Response(
            200,
            json={
                "items": [
                    item(EMPRESA, "9999999", 10.0),
                    item("12345678000276", "9999999", 20.0),  # filial: mesma empresa
                    item(OUTRA, "9999999", 30.0),  # o CNPJ apareceu em outro campo
                    item(EMPRESA, "8888888", 40.0),  # outra cidade
                ],
                "total": 4,
            },
        )
    )
    busca = BuscaPNCP(ClienteHTTP("https://pncp.gov.br/api/search", tentativas=1))
    achados = await busca.contratos_do_fornecedor(EMPRESA, "9999999")
    assert [c.valor_global for c in achados] == [10.0, 20.0]
    assert achados[0].url == f"https://pncp.gov.br/app/contratos/{ORGAO}/2025/1"
    params = rota.calls[0].request.url.params
    assert params["q"] == EMPRESA and params["municipios"] == "9999999"


# ---------------------------------------------------------------- na análise


class _IBGE:
    def __init__(self, populacao):
        self._p = populacao

    async def populacao(self, codigos):
        return {c: self._p for c in codigos}


class _QD:
    def __init__(self, texto: str, nivel: int = 3):
        self.texto_diario, self.nivel = texto, nivel

    async def cobertura(self, codigo):
        from holofote.fontes.querido_diario import Cobertura

        return Cobertura(codigo_ibge=codigo, nome="Exemplo", uf="MG", nivel=self.nivel)

    async def diarios(self, codigo, ini, fim, busca=None):
        from holofote.fontes.querido_diario import diario_de_qd

        return [diario_de_qd(_gazette("2025-02-05", 1))]

    async def texto(self, diario):
        return self.texto_diario


class _Busca:
    def __init__(self, achados):
        self.achados, self.pedidos = achados, []

    async def contratos_do_fornecedor(self, cnpj, codigo):
        self.pedidos.append((cnpj, codigo))
        return self.achados


def _coleta(contrato):
    from holofote.radar.analise import Coleta

    c = contrato(orgao_esfera="M", codigo_ibge="9999999", municipio="Exemplo", uf="MG")
    return Coleta(cnpj_orgao=c.orgao_cnpj, contratos=[c], empresas={}, falhas=[])


async def test_analise_le_o_diario_e_procura_no_pncp(contrato):
    from holofote.radar.analise import diario_oficial, montar_relatorio

    coleta = _coleta(contrato)
    busca = _Busca([])
    coleta.diario = await diario_oficial(
        coleta, date(2025, 2, 1), date(2025, 2, 28), _QD(UBERLANDIA), busca, ibge=_IBGE(700_000)
    )
    assert busca.pedidos == [(EMPRESA, "9999999")]
    rel = montar_relatorio(coleta, date(2025, 2, 1), date(2025, 2, 28))
    assert [a.regra for a in rel.alertas if a.regra == "contrato_fora_do_pncp"] == [
        "contrato_fora_do_pncp"
    ]
    assert "1 extrato(s) de contrato, 1 com CNPJ e valor, 1 procurado(s)" in rel.diario_oficial
    rel = montar_relatorio(coleta, date(2025, 2, 1), date(2025, 2, 28), ["fracionamento"])
    assert rel.alertas == []  # regra não escolhida


async def test_cidade_pequena_pode_publicar_so_no_diario(contrato):
    from holofote.radar.analise import diario_oficial

    coleta = _coleta(contrato)
    busca = _Busca([])
    d = await diario_oficial(
        coleta, date(2025, 2, 1), date(2025, 2, 28), _QD(UBERLANDIA), busca, ibge=_IBGE(15_000)
    )
    assert "art. 176" in d.aviso and d.extratos == [] and busca.pedidos == []


async def test_cidade_sem_cobertura_no_querido_diario(contrato):
    from holofote.radar.analise import diario_oficial

    d = await diario_oficial(
        _coleta(contrato),
        date(2025, 2, 1),
        date(2025, 2, 28),
        _QD(UBERLANDIA, nivel=0),
        _Busca([]),
        ibge=_IBGE(700_000),
    )
    assert "sem cobertura" in d.resumo()


async def test_edicao_sem_texto_fica_de_fora_e_as_outras_sao_lidas(contrato):
    from holofote.fontes.querido_diario import diario_de_qd
    from holofote.http import ErroFonte
    from holofote.radar.analise import diario_oficial

    class QDComFalha(_QD):
        async def diarios(self, codigo, ini, fim, busca=None):
            return [
                diario_de_qd(_gazette("2025-02-05", 1)),
                diario_de_qd(_gazette("2025-02-06", 2)),
            ]

        async def texto(self, diario):
            if diario.data.day == 6:
                raise ErroFonte("texto indisponível")
            return self.texto_diario

    busca = _Busca([])
    d = await diario_oficial(
        _coleta(contrato), date(2025, 2, 1), date(2025, 2, 28), QDComFalha(UBERLANDIA), busca,
        ibge=_IBGE(700_000),
    )  # fmt: skip
    assert d.aviso is None and d.diarios == 1 and d.nao_baixados == 1
    assert busca.pedidos == [(EMPRESA, "9999999")]  # o extrato da edição lida foi procurado
    assert "1 edição(ões) sem texto disponível ficaram de fora" in d.resumo()
