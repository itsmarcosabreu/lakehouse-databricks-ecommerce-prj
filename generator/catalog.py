"""Dados fixos do domínio: categorias, marcas, UFs, transportadoras e prazos."""

from typing import NamedTuple


class CategorySpec(NamedTuple):
    price_range: tuple[int, int]
    models: tuple[tuple[str, str], ...]


CATEGORIES: dict[str, CategorySpec] = {
    "Processadores": CategorySpec(
        (600, 4500),
        (("AMD", "Ryzen 5"), ("AMD", "Ryzen 7"), ("AMD", "Ryzen 9"),
         ("Intel", "Core i5"), ("Intel", "Core i7"), ("Intel", "Core i9")),
    ),
    "Placas de vídeo": CategorySpec(
        (1200, 15000),
        (("ASUS", "GeForce RTX"), ("Gigabyte", "GeForce RTX"), ("MSI", "GeForce RTX"),
         ("Sapphire", "Radeon RX"), ("XFX", "Radeon RX")),
    ),
    "Placas-mãe": CategorySpec(
        (500, 3500),
        (("ASUS", "Prime"), ("Gigabyte", "Aorus"), ("MSI", "MAG"), ("ASRock", "Steel Legend")),
    ),
    "Memória RAM": CategorySpec(
        (150, 1500),
        (("Kingston", "Fury Beast"), ("Corsair", "Vengeance"), ("XPG", "Lancer"), ("Crucial", "Pro")),
    ),
    "Armazenamento": CategorySpec(
        (200, 2500),
        (("Kingston", "NV2"), ("Samsung", "990 EVO"), ("WD", "Black SN"), ("Crucial", "P3")),
    ),
    "Fontes": CategorySpec(
        (300, 2000),
        (("Corsair", "RM"), ("Cooler Master", "MWE"), ("XPG", "Core Reactor"), ("MSI", "MAG A")),
    ),
    "Gabinetes": CategorySpec(
        (250, 1800),
        (("Lian Li", "Lancool"), ("NZXT", "H"), ("Cooler Master", "MasterBox"), ("Montech", "Air")),
    ),
    "Coolers": CategorySpec(
        (80, 1200),
        (("Deepcool", "AK"), ("Noctua", "NH"), ("Cooler Master", "Hyper"), ("Corsair", "iCUE H")),
    ),
    "Monitores": CategorySpec(
        (700, 6000),
        (("LG", "UltraGear"), ("Samsung", "Odyssey"), ("AOC", "Hero"), ("Dell", "S")),
    ),
    "Periféricos": CategorySpec(
        (60, 1500),
        (("Logitech", "G"), ("Razer", "DeathAdder"), ("HyperX", "Alloy"), ("Redragon", "Kumara")),
    ),
}

MODEL_SUFFIXES = ("00", "50", "60", "70", "80")

# Peso aproximado de cada UF na população, para a distribuição dos endereços.
UF_WEIGHTS: dict[str, float] = {
    "SP": 21.9, "MG": 10.0, "RJ": 7.9, "BA": 6.9, "PR": 5.6, "RS": 5.3, "PE": 4.4,
    "CE": 4.3, "PA": 4.0, "SC": 3.8, "GO": 3.5, "MA": 3.3, "AM": 1.9, "ES": 1.9,
    "PB": 1.9, "MT": 1.8, "RN": 1.6, "PI": 1.6, "AL": 1.5, "DF": 1.4, "MS": 1.4,
    "SE": 1.1, "RO": 0.8, "TO": 0.7, "AC": 0.4, "AP": 0.4, "RR": 0.3,
}

REGION_BY_UF: dict[str, str] = {
    **dict.fromkeys(("AC", "AP", "AM", "PA", "RO", "RR", "TO"), "N"),
    **dict.fromkeys(("AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"), "NE"),
    **dict.fromkeys(("DF", "GO", "MT", "MS"), "CO"),
    **dict.fromkeys(("ES", "MG", "RJ", "SP"), "SE"),
    **dict.fromkeys(("PR", "RS", "SC"), "S"),
}

# Prazo prometido (dias corridos a partir do pagamento) e chance de atraso por região.
DELIVERY_DAYS: dict[str, int] = {"SE": 5, "S": 6, "CO": 7, "NE": 9, "N": 12}
LATE_PROBABILITY: dict[str, float] = {"SE": 0.08, "S": 0.10, "CO": 0.15, "NE": 0.22, "N": 0.30}

CARRIERS = ("Correios", "Jadlog", "Loggi", "Total Express")

PAYMENT_METHODS = ("pix", "cartao_credito", "boleto")
PAYMENT_WEIGHTS = (45, 45, 10)


def region(uf: str | None) -> str:
    """Região da UF; UFs desconhecidas caem no Sudeste."""
    return REGION_BY_UF.get((uf or "").strip().upper(), "SE")
