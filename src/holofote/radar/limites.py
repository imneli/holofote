"""Valores de referência da legislação usados pelas regras.

Os limites de dispensa são atualizados todo ano (por decreto até 2026, por portaria do
Ministério da Gestão a partir de 2027). Ao virar o ano, adicione
o valor novo aqui (com a fonte) — é uma ótima primeira contribuição!
"""

from __future__ import annotations

# Lei 14.133/2021, art. 75, I (obras e serviços de engenharia) e II (demais compras e serviços).
# ano: (obras_e_engenharia, compras_e_servicos). Desde 2027 a atualização sai por portaria do
# Ministério da Gestão (delegação do art. 3º do Decreto 12.807/2025), publicada no DOU no fim
# do ano anterior.
LIMITES_DISPENSA: dict[int, tuple[float, float]] = {
    2021: (100_000.00, 50_000.00),  # valores originais da lei
    2022: (100_000.00, 50_000.00),
    2023: (114_416.65, 57_208.33),  # Decreto 11.317/2022
    2024: (119_812.44, 59_906.02),  # Decreto 11.871/2023
    2025: (125_451.15, 62_725.59),  # Decreto 12.343/2024
    2026: (130_984.20, 65_492.11),  # Decreto 12.807/2025
    2027: (137_634.36, 68_817.19),  # Portaria MGI 10.379/2026 (DOU de 31/12/2026)
}

# LC 123/2006, art. 18-A, §1º — faturamento anual máximo do MEI.
LIMITE_FATURAMENTO_MEI = 81_000.00

_CATEGORIAS_OBRAS = ("obra", "engenharia")


def limite_dispensa(ano: int, categoria: str | None) -> tuple[float, int]:
    """Limite de dispensa para o ano e a categoria. Retorna (valor, ano_de_referencia).

    Para anos ainda não cadastrados, usa o último ano conhecido; quem chama compara
    ano_de_referencia com o ano pedido para avisar que o valor pode estar desatualizado.
    """
    ano_ref = min(max(ano, min(LIMITES_DISPENSA)), max(LIMITES_DISPENSA))
    obras, demais = LIMITES_DISPENSA[ano_ref]
    e_obra = any(p in (categoria or "").lower() for p in _CATEGORIAS_OBRAS)
    return (obras if e_obra else demais), ano_ref
