"""Formatage français des nombres, unités et libellés pour l'interface bureau."""

from __future__ import annotations

import math


def fmt_number(value: float | int | None, decimals: int = 4, min_decimals: int = 0) -> str:
    """Formate un nombre avec virgule décimale française et sans zéros superflus."""
    if value is None:
        return "Non calculé"
    if isinstance(value, bool):
        return "oui" if value else "non"
    number = float(value)
    if not math.isfinite(number):
        return "Non calculé"
    if abs(number) < 1e-12:
        number = 0.0
    if min_decimals == 0 and abs(number - round(number)) <= 1e-9:
        return str(int(round(number)))

    formatted = f"{number:.{decimals}f}"
    if "." in formatted:
        whole, frac = formatted.split(".")
        frac = frac.rstrip("0")
        if len(frac) < min_decimals:
            frac = frac.ljust(min_decimals, "0")
        formatted = f"{whole},{frac}" if frac else whole
    return formatted


def fmt_cores(value: float | int | None, show_unit: bool = True) -> str:
    if value is None:
        return "Non calculé"
    num = fmt_number(value, decimals=2)
    if not show_unit:
        return num
    unit = "cœur" if abs(float(value)) <= 1.0 + 1e-9 else "cœurs"
    return f"{num} {unit}"


def fmt_kwh(value: float | int | None) -> str:
    if value is None:
        return "Non calculé"
    return f"{fmt_number(value, decimals=4, min_decimals=3)} kWh"


def fmt_dt(value: float | int | None) -> str:
    if value is None:
        return "Non calculé"
    return f"{fmt_number(value, decimals=4, min_decimals=4)} DT"


def fmt_watts(value: float | int | None) -> str:
    if value is None:
        return "Non calculé"
    return f"{fmt_number(value, decimals=1)} W"


def fmt_price(value: float | int | None) -> str:
    if value is None:
        return "Non calculé"
    return f"{fmt_number(value, decimals=3, min_decimals=2)} DT/kWh"


def fmt_percent(value: float | int | None) -> str:
    if value is None:
        return "Non calculé"
    number = float(value)
    if abs(number - round(number)) <= 1e-6:
        return f"{int(round(number))} %"
    return f"{fmt_number(number, decimals=1)} %"
