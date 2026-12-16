"""Extratos de contrato no texto dos diários oficiais municipais.

Pela Lei 14.133/2021 o extrato do contrato vai para o PNCP, mas muitas prefeituras seguem
publicando só (ou também) no diário oficial, em texto livre. Cada cidade tem seu modelo, e
o texto vem de PDF (quebras de linha, hifenização, CNPJ com ponto no lugar da barra). Aqui
só tiramos o que dá para tirar com segurança:

    EXTRATO DO CONTRATO Nº 015/2025 CONTRATANTE: ... CONTRATADA: ..., CNPJ: 00.000.000/0001-00
    ... VALOR TOTAL: R$ 20.146,05 ... DATA DE ASSINATURA: 03/02/2025.

O que fica de fora, de propósito:

- aditivos, apostilamentos, rescisões, convênios, termos de colaboração/fomento, atas de
  registro de preço, contratação temporária de pessoal, estágio, doação, cessão de uso
  (também quando o título diz "extrato de contrato" e o objeto é prorrogação ou reajuste, ou
  o contrato citado é de dois ou mais anos antes do diário);
- contratos de estatais (Lei 13.303/2016, contratante "S/A", "Cia.", "Empresa de..."), de
  entidades privadas que publicam no diário, de consórcios públicos, e contratos com
  consórcio de empresas (no PNCP podem estar no CNPJ da líder);
- CNPJ com dígito verificador errado (erro de digitação ou de leitura do PDF): um CNPJ errado
  faria um contrato "sumir" do PNCP sem ter sumido.

Em muitas cidades o extrato não traz o CNPJ do contratado, só o nome. Esses extratos são
contados (`sem_cnpj`), mas não entram no cruzamento com o PNCP.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from pydantic import BaseModel, Field

from holofote.util import cnpj_valido

TAMANHO_MAXIMO = 2500
"""Um extrato raramente passa de 1.500 caracteres; o limite evita engolir o ato seguinte."""

_CNPJ = re.compile(
    r"(?<![\d.])0?(\d{2})\s?\.?\s?(\d{3})\s?\.?\s?(\d{3})\s?[/.]\s?(\d{4})\s?[-.]?\s?(\d{2})(?!\d)"
    r"|(?<![\d.])(\d{14})(?!\d)"
)
_INICIO = re.compile(r"\bEXTRATOS?\b|\bRESUMO D[OE] CONTRATO\b", re.IGNORECASE)
_E_CONTRATO = re.compile(
    r"^(?:EXTRATOS? D[OE]S? (?:CONTRATOS?|INSTRUMENTOS? CONTRATU|TERMOS? DE CONTRATO)"
    r"|RESUMO D[OE] CONTRATO)",
    re.IGNORECASE,
)
_NAO_E_CONTRATO = re.compile(
    r"ADITIV|ADITAMENTO|APOSTILA|RESCIS|DISTRATO|CONV[ÊE]NIO|COLABORA[ÇC][ÃA]O|FOMENTO"
    r"|ATAS? D[EA] REGISTRO|PRORROGA|REAJUSTE|SUPRESS|ACR[ÉE]SCIMO|CREDENCIAMENTO|COMODATO"
    r"|CONCESS[ÃA]O D|PERMISS[ÃA]O D|CESS[ÃA]O D|DOA[ÇC][ÃA]O|ADO[ÇC][ÃA]O|CONTRATOS? DE TRABALHO"
    r"|EST[ÁA]GIO|TERMO DE COMPROMISSO|AJUSTAMENTO|PARCERIA|ACORDO DE COOPERA"
    r"|EXECU[ÇC][ÃA]O CULTURAL|TEMPO DE-? ?TERMINADO"
    r"|PRAZO DETERMINADO|TEMPOR[ÁA]RI|FILIA[ÇC][ÃA]O|ALTERA[ÇC][ÃA]O CONTRATUAL",
    re.IGNORECASE,
)
"""No cabeçalho (início do extrato): não é contrato novo de compra ou serviço."""
_OBJETO_DE_ADITIVO = re.compile(
    r"OBJETO\s*(?:DO CONTRATO)?\s*:?\s*(?:A\s+|O\s+)?(?:PRORROGA|REAJUSTE|ACR[ÉE]SCIMO|SUPRESS"
    r"|ALTERA|ADITIV|REPACTUA|REEQUIL|RENOVA)",
    re.IGNORECASE,
)
_CONTRATANTE_FORA_DA_LEI = re.compile(
    r"\bS/A\b|\bS\.\s?A\.?(?=[\s,;–-])|\bCIA\b|COMPANHIA|EMPRESA MUNICIPAL|EMPRESA DE "
    r"|SOCIEDADE DE ECONOMIA|DIREITO PRIVADO|CONS[ÓO]RCIO",
    re.IGNORECASE,
)
"""Contratante estatal (Lei 13.303), privado (entidade que publica no diário) ou consórcio
público: fora da obrigação de publicar no PNCP que a regra cobra."""
_PESSOAL = re.compile(
    r"TEMPO DE-? ?TERMINADO|PRAZO DETERMINADO|CONTRATA[ÇC][ÃA]O TEMPOR[ÁA]RIA"
    r"|EXCEPCIONAL INTERESSE P[ÚU]BLICO|SERVIDORES CONTRATADOS",
    re.IGNORECASE,
)
_FIM_DO_ATO = re.compile(
    r"\b(?:AVISO D[EO]|PORTARIA N|DECRETO N|NOTIFICA[ÇC][ÃA]O|EDITAL D|RESOLU[ÇC][ÃA]O N"
    r"|ERRATA|TERMO DE HOMOLOGA)"
)
"""Começo de outro ato (só em maiúsculas, como nos títulos): o extrato acabou."""
_ROTULO_CONTRATADO = re.compile(
    r"\bCONTRATAD[AO]\(?A?\)?S?\b|\bLOCADOR[AE]?S?\b|\bFORNECEDOR(?:A|ES)?\b|\ba empresa\b",
    re.IGNORECASE,
)
_ROTULO_PARTES = re.compile(r"\bPARTES\s*:", re.IGNORECASE)
_ROTULO_VALOR_TOTAL = re.compile(
    r"VALOR\s+(?:TOTAL|GLOBAL|ESTIMADO|DO CONTRATO|CONTRATADO)", re.IGNORECASE
)
_ROTULO_VALOR = re.compile(r"\bVALOR\b", re.IGNORECASE)
_REAIS = re.compile(r"R\s?\$\s*((?:\d{1,3}(?:\.\s?\d{3})+|\d+),\s?\d{2})")
_NUMERO = re.compile(r"N[º°o.]*\s*:?\s*(\d{1,6})\s*/\s*(\d{4})", re.IGNORECASE)
_CONTRATANTE = re.compile(r"CONTRATANTE\s*:?\s*(.{4,150}?)(?:[.;,]\s|\s[-–]\s|\sCNPJ|\sCONTRATAD)")
_MULTIPLOS = re.compile(r"CONTRATO\s+N\S{0,3}\s*\d+\s*/\s*\d{4}\s*[-–.:]?\s*CONTRATANTE", re.I)
_DATA_NUMERICA = re.compile(
    r"(?:(?:DATA\s+D[AE]\s+)?ASSINATURA(?:\s+DO\s+(?:CONTRATO|INSTRUMENTO))?\s*:"
    r"|ASSINADO\s+EM|DATA\s*:)\s*(\d{1,2})\s*[/.]\s*(\d{1,2})\s*[/.]\s*(\d{4})",
    re.IGNORECASE,
)
_DATA_EXTENSO = re.compile(
    r"(?:ASSINATURA(?:\s+DO\s+(?:CONTRATO|INSTRUMENTO))?\s*:|ASSINADO\s+EM)\s*"
    r"(\d{1,2})[º°o]?\s+DE\s+([A-Z]+)\s+DE\s+(\d{4})",
    re.IGNORECASE,
)
_MESES = [
    "janeiro", "fevereiro", "marco", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]  # fmt: skip
_LEIS = {"14.133": r"14\.?133", "8.666": r"8\.?666", "13.303": r"13\.?303"}


class ExtratoContrato(BaseModel):
    """Um extrato de contrato lido do diário oficial."""

    diario_data: date = Field(description="Data de publicação do diário")
    diario_url: str = ""
    numero: str | None = Field(default=None, description='Ex.: "15/2025"')
    contratante: str | None = None
    fornecedor_documento: str | None = Field(default=None, description="CNPJ do contratado")
    valor: float | None = None
    data_assinatura: date | None = None
    leis: list[str] = Field(default_factory=list, description="Leis citadas (14.133, 8.666...)")
    trecho: str = Field(description="O extrato, como saiu no diário (até 1.500 caracteres)")

    @property
    def completo(self) -> bool:
        """Tem o que o cruzamento com o PNCP precisa: CNPJ e valor."""
        return bool(self.fornecedor_documento and self.valor)

    @property
    def data_referencia(self) -> date:
        return self.data_assinatura or self.diario_data


def _sem_acento(texto: str) -> str:
    sem = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sem if not unicodedata.combining(c))


def plano(texto: str) -> str:
    """Uma linha só: o texto do PDF quebra linhas no meio de nomes, valores e CNPJs."""
    return re.sub(r"\s+", " ", texto or "").strip()


def cnpjs(texto: str) -> list[str]:
    """CNPJs válidos no texto, na ordem, aceitando os tropeços comuns do PDF."""
    achados = []
    for m in _CNPJ.finditer(texto):
        doc = "".join(g for g in m.groups() if g)
        if cnpj_valido(doc) and doc not in achados:
            achados.append(doc)
    return achados


def valor_em_reais(texto: str) -> float | None:
    """'R$ 1.234,56' -> 1234.56 (o primeiro valor em reais do texto)."""
    if not (m := _REAIS.search(texto)):
        return None
    return float(re.sub(r"[\s.]", "", m.group(1)).replace(",", "."))


def _valor(bloco: str) -> float | None:
    for rotulo in (_ROTULO_VALOR_TOTAL, _ROTULO_VALOR):
        for m in rotulo.finditer(bloco):
            if (v := valor_em_reais(bloco[m.end() : m.end() + 160])) is not None:
                return v
    return None


def _data(bloco: str) -> date | None:
    t = _sem_acento(bloco)
    try:
        if m := _DATA_NUMERICA.search(t):
            dia, mes, ano = (int(g) for g in m.groups())
            return date(ano, mes, dia)
        if (m := _DATA_EXTENSO.search(t)) and m.group(2).lower() in _MESES:
            return date(int(m.group(3)), _MESES.index(m.group(2).lower()) + 1, int(m.group(1)))
    except ValueError:
        return None
    return None


def _fornecedor(bloco: str, ignorar: set[str]) -> str | None:
    """CNPJ logo depois do rótulo do contratado (ou de "Partes:"), fora os do próprio órgão."""
    for rotulo, alcance in ((_ROTULO_CONTRATADO, 250), (_ROTULO_PARTES, 300)):
        for m in rotulo.finditer(bloco):
            candidatos = [c for c in cnpjs(bloco[m.end() : m.end() + alcance]) if c not in ignorar]
            if candidatos:
                return candidatos[0]
    return None


def _lado_do_contratante(bloco: str) -> str:
    """O pedaço do extrato que fala de quem contratou: antes do rótulo do contratado, ou o
    primeiro nome depois de "Partes:" (até o " e " que separa as partes)."""
    if m := _ROTULO_CONTRATADO.search(bloco):
        return bloco[: m.start()]
    if m := _ROTULO_PARTES.search(bloco):
        return re.split(r"\s[eE]\s", bloco[m.end() : m.end() + 200], maxsplit=1)[0]
    return bloco[:200]


def _contratado_e_consorcio(bloco: str) -> bool:
    m = _ROTULO_CONTRATADO.search(bloco)
    return bool(m and re.search(r"CONS[ÓO]RCIO", bloco[m.end() : m.end() + 80], re.I))


def _dividir(bloco: str) -> list[str]:
    """Extrato com vários contratos em sequência ("Contrato nº 25/2025 – Contratante: ...
    Contrato nº 26/2025 – Contratante: ..."): um pedaço por contrato."""
    inicios = [m.start() for m in _MULTIPLOS.finditer(bloco)]
    if len(inicios) < 2:
        return [bloco]
    return [bloco[a:b] for a, b in zip(inicios, [*inicios[1:], len(bloco)], strict=True)]


def blocos(texto: str) -> list[str]:
    """Trechos que começam num título de extrato de contrato, até o próximo ato."""
    t = plano(texto)
    inicios = [m.start() for m in _INICIO.finditer(t)]
    resultado = []
    for i, ini in enumerate(inicios):
        if not _E_CONTRATO.match(t[ini : ini + 80]):
            continue
        fim = min(inicios[i + 1] if i + 1 < len(inicios) else len(t), ini + TAMANHO_MAXIMO)
        bloco = t[ini:fim]
        if m := _FIM_DO_ATO.search(bloco, 60):
            bloco = bloco[: m.start()]
        resultado.append(bloco.strip())
    return resultado


def extratos_de_contrato(
    texto: str, diario_data: date, diario_url: str = "", *, ignorar: set[str] = frozenset()
) -> list[ExtratoContrato]:
    """Extratos de contrato novo no texto de um diário.

    `ignorar`: CNPJs que não podem ser do contratado (os dos órgãos da própria cidade, que
    aparecem no extrato como contratante).
    """
    extratos = []
    for bloco in blocos(texto):
        if _NAO_E_CONTRATO.search(bloco[:200]) or _PESSOAL.search(bloco):
            continue
        if _OBJETO_DE_ADITIVO.search(bloco):
            continue
        if not (_ROTULO_CONTRATADO.search(bloco) or _ROTULO_PARTES.search(bloco)):
            continue  # título solto (sumário) ou menção a "extratos de contrato" no texto
        for pedaco in _dividir(bloco):
            leis = [lei for lei, padrao in _LEIS.items() if re.search(padrao, pedaco)]
            if "13.303" in leis and "14.133" not in leis:
                continue  # estatal: Lei 13.303, fora da Lei 14.133 e do PNCP obrigatório
            if _CONTRATANTE_FORA_DA_LEI.search(_lado_do_contratante(pedaco)):
                continue
            if _contratado_e_consorcio(pedaco):
                continue  # no PNCP o contrato pode estar no CNPJ da empresa líder
            numero = _NUMERO.search(pedaco[:250])
            if numero and int(numero.group(2)) < diario_data.year - 1:
                continue  # contrato antigo citado num extrato novo: quase sempre um aditivo
            contratante = _CONTRATANTE.search(pedaco)
            extratos.append(
                ExtratoContrato(
                    diario_data=diario_data,
                    diario_url=diario_url,
                    numero=f"{int(numero.group(1))}/{numero.group(2)}" if numero else None,
                    contratante=contratante.group(1).strip(" -–:") if contratante else None,
                    fornecedor_documento=_fornecedor(pedaco, set(ignorar)),
                    valor=_valor(pedaco),
                    data_assinatura=_data(pedaco),
                    leis=leis,
                    trecho=pedaco[:1500],
                )
            )
    return extratos
