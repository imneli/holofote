"""Feriados nacionais e contagem de dias úteis.

Os prazos da Lei 14.133/2021 em dias úteis (art. 94, por exemplo) contam os dias depois da
data de início (art. 183: exclui o dia do começo e inclui o do fim). Aqui só entram os
feriados nacionais: os estaduais e municipais não estão em nenhuma base aberta, e quem usa a
contagem deve dar uma folga para eles.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import cache

_FIXOS = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25)]
"""Confraternização, Tiradentes, Trabalho, Independência, Aparecida, Finados, República e
Natal (Lei 662/1949, Lei 6.802/1980 e Lei 10.607/2002)."""


def pascoa(ano: int) -> date:
    """Domingo de Páscoa pelo calendário gregoriano (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    mes = (h + el - 7 * m + 114) // 31
    dia = (h + el - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


@cache
def feriados_nacionais(ano: int) -> frozenset[date]:
    """Feriados nacionais do ano: os fixos, a Sexta-feira Santa e, desde 2024, o Dia da
    Consciência Negra (Lei 14.759/2023). Carnaval e Corpus Christi são ponto facultativo."""
    dias = {date(ano, m, d) for m, d in _FIXOS}
    dias.add(pascoa(ano) - timedelta(days=2))
    if ano >= 2024:
        dias.add(date(ano, 11, 20))
    return frozenset(dias)


def dia_util(d: date) -> bool:
    return d.weekday() < 5 and d not in feriados_nacionais(d.year)


def dias_uteis_entre(inicio: date, fim: date) -> int:
    """Dias úteis depois de `inicio` até `fim`, inclusive (0 se `fim` não passa de `inicio`)."""
    total, d = 0, inicio + timedelta(days=1)
    while d <= fim:
        total += dia_util(d)
        d += timedelta(days=1)
    return total
