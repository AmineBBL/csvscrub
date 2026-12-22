"""Normalise headers and single values. Every function here is pure."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Optional

BOOLEANS = {"true": "true", "yes": "true", "y": "true", "false": "false", "no": "false", "n": "false"}

# sign, whole part (plain digits, or groups of three with a separator), fraction
NUMBER_POINT = re.compile(r"([+-]?)(\d+|\d{1,3}(?:[, ]\d{3})+)(?:\.(\d+))?")  # 1,234.50
NUMBER_COMMA = re.compile(r"([+-]?)(\d+|\d{1,3}(?:[. ]\d{3})+)(?:,(\d+))?")  # 1.234,50


def normalize_headers(names: list[str]) -> list[str]:
    """Lower case, ASCII, words joined by "_". Empty names and duplicates get a number."""
    result: list[str] = []
    used: set[str] = set()
    for position, name in enumerate(names, start=1):
        ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
        base = re.sub(r"[^a-z0-9]+", "_", ascii_name.lower()).strip("_") or f"column_{position}"
        candidate, n = base, 1
        while candidate in used:
            n += 1
            candidate = f"{base}_{n}"
        used.add(candidate)
        result.append(candidate)
    return result


def strip(text: str) -> str:
    """Remove spaces around a value, including the non-breaking space."""
    return text.replace("\u00a0", " ").strip()


def to_number(text: str, decimal: str) -> Optional[str]:
    """Return the number written with "." and no thousands separator, or None.

    Digits are moved around as text. The value never goes through a float,
    so 19,99 becomes 19.99 exactly.
    A value with a leading zero, such as 01000 or 007, is not a number here:
    it is most often a postcode or an identifier, and the zero must stay.
    """
    match = (NUMBER_POINT if decimal == "." else NUMBER_COMMA).fullmatch(text.replace("\u00a0", " "))
    if not match:
        return None
    sign, whole, fraction = match.groups()
    whole = re.sub(r"[., ]", "", whole)
    if len(whole) > 1 and whole.startswith("0"):
        return None
    number = ("-" if sign == "-" else "") + whole
    return f"{number}.{fraction}" if fraction else number


def to_integer(text: str, decimal: str) -> Optional[str]:
    number = to_number(text, decimal)
    return number if number is not None and "." not in number else None


def to_date(text: str, formats: list[str]) -> Optional[str]:
    """Try each format in order. Return an ISO 8601 date, or date and time."""
    for fmt in formats:
        try:
            moment = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return moment.isoformat(sep=" ") if "%H" in fmt else moment.date().isoformat()
    return None


def to_boolean(text: str) -> Optional[str]:
    return BOOLEANS.get(text.lower())


def convert(text: str, type_name: str, decimal: str, date_formats: list[str]) -> Optional[str]:
    """Return the normalised value, or None when the text does not fit the type."""
    if type_name == "string":
        return text
    if type_name == "integer":
        return to_integer(text, decimal)
    if type_name == "decimal":
        return to_number(text, decimal)
    if type_name == "date":
        return to_date(text, date_formats)
    if type_name == "boolean":
        return to_boolean(text)
    raise ValueError(type_name)
