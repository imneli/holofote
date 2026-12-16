from __future__ import annotations

import re
import unicodedata


def so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto or "")


def normalizar(texto: str) -> str:
    """Minúsculas e sem acentos — para comparar nomes ('São Paulo' == 'sao paulo')."""
    sem_acento = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def cnpj_valido(cnpj: str) -> bool:
    """Valida os dígitos verificadores de um CNPJ."""
    d = so_digitos(cnpj)
    if len(d) != 14 or d == d[0] * 14:
        return False

    def digito(base: str, pesos: list[int]) -> str:
        resto = sum(int(n) * p for n, p in zip(base, pesos, strict=True)) % 11
        return "0" if resto < 2 else str(11 - resto)

    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    p2 = [6, *p1]
    return d[12] == digito(d[:12], p1) and d[13] == digito(d[:13], p2)


def formatar_cnpj(cnpj: str) -> str:
    """'12345678000195' -> '12.345.678/0001-95' (devolve como veio se não tiver 14 dígitos)."""
    d = so_digitos(cnpj)
    if len(d) != 14:
        return cnpj
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"


def formatar_reais(valor: float) -> str:
    inteiro = f"{valor:,.2f}"
    return "R$ " + inteiro.replace(",", "X").replace(".", ",").replace("X", ".")
