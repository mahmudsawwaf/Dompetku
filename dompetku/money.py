"""Membaca dan menampilkan nominal Rupiah. Semua nominal berupa bilangan bulat."""

import re
from decimal import Decimal

MIN_AMOUNT = 100
MAX_AMOUNT = 1_000_000_000_000

_AMOUNT = re.compile(
    r"(?:rp\.?\s*)?"
    r"(?:(?P<grouped>[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]{1,3}(?:,[0-9]{3})+)"
    r"|(?P<number>[0-9]+(?:[.,][0-9]+)?)"
    r"(?:\s*(?P<unit>ribu|rb|k|juta|jt))?)"
    r"(?=\s|$)",
    re.IGNORECASE,
)
_UNITS = {"ribu": 1_000, "rb": 1_000, "k": 1_000, "juta": 1_000_000, "jt": 1_000_000}


class AmountError(ValueError):
    """Nominal tidak bisa dibaca dengan pasti."""


def parse_amount(text: str, minimum: int = MIN_AMOUNT) -> tuple[int, str]:
    """Memisahkan nominal di awal teks dari keterangannya.

    Tulisan yang bermakna ganda ditolak, bukan ditebak.
    """
    text = text.strip()
    match = _AMOUNT.match(text)
    if match is None:
        raise AmountError("Nominal tidak terbaca.")
    rest = text[match.end() :].strip()

    if match["grouped"]:
        amount = Decimal(re.sub(r"[.,]", "", match["grouped"]))
    else:
        unit = (match["unit"] or "").lower()
        amount = Decimal(match["number"].replace(",", ".")) * _UNITS.get(unit, 1)

    # Misalnya "25 000 kopi", "1 juta 500 ribu", atau "1.500 ribu".
    first_word = rest.split(maxsplit=1)[0].lower() if rest else ""
    if first_word[:1].isdigit() or first_word in _UNITS:
        raise AmountError("Nominal meragukan. Tulis misalnya 1.500.000 atau 1,5jt.")
    if amount != amount.to_integral_value():
        raise AmountError("Nominal harus Rupiah bulat.")
    if not minimum <= amount <= MAX_AMOUNT:
        raise AmountError(
            f"Nominal harus antara {format_rupiah(minimum)} "
            f"dan {format_rupiah(MAX_AMOUNT)}."
        )
    return int(amount), rest


def format_rupiah(amount: int) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}Rp{abs(amount):,}".replace(",", ".")
