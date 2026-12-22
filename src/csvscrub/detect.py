"""Guess the encoding and the delimiter of a file."""

from __future__ import annotations

import codecs
from collections import Counter
from pathlib import Path

CANDIDATE_DELIMITERS = [",", ";", "\t", "|"]
CHUNK = 1 << 16  # bytes read at a time when checking the encoding


def detect_encoding(path: str | Path, fallback: str = "cp1252") -> tuple[str, str]:
    """Return (encoding, how it was found).

    1. A byte order mark decides.
    2. If the whole file is valid UTF-8, it is UTF-8. The file is read in
       chunks, so this costs time but no memory. Text in another encoding
       almost never passes this test by accident.
    3. Otherwise use the fallback. There is no way to be sure which 8-bit
       encoding a file uses, so this is a choice, not a detection.
    """
    with open(path, "rb") as handle:
        head = handle.read(4)
        if head.startswith(codecs.BOM_UTF8):
            return "utf-8-sig", "byte order mark"
        if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return "utf-16", "byte order mark"
        handle.seek(0)
        decoder = codecs.getincrementaldecoder("utf-8")()
        try:
            while chunk := handle.read(CHUNK):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            return fallback, "not valid UTF-8, fallback used"
    return "utf-8", "valid UTF-8"


def detect_delimiter(lines: list[str]) -> str:
    """Pick the delimiter that splits most lines into the same number of fields.

    For each candidate, count it on every line (outside double quotes), take
    the most common count, and score (share of lines with that count, count).
    """
    lines = [line for line in lines if line.strip()]
    best, best_score = ",", (0.0, 0)
    for delimiter in CANDIDATE_DELIMITERS:
        counts = Counter(_count_outside_quotes(line, delimiter) for line in lines)
        counts.pop(0, None)
        if not counts:
            continue
        count, times = counts.most_common(1)[0]
        score = (times / len(lines), count)
        if score > best_score:
            best, best_score = delimiter, score
    return best


def _count_outside_quotes(line: str, delimiter: str) -> int:
    total, quoted = 0, False
    for char in line:
        if char == '"':
            quoted = not quoted
        elif char == delimiter and not quoted:
            total += 1
    return total


def read_sample_lines(path: str | Path, encoding: str, limit: int = 50) -> list[str]:
    lines = []
    with open(path, encoding=encoding, errors="replace", newline="") as handle:
        for line in handle:
            lines.append(line.rstrip("\r\n"))
            if len(lines) >= limit:
                break
    return lines
