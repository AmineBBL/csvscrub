"""The cleaning run. The file is read twice, row by row, and never held in memory.

Pass 1 reads every row to infer the type of each column.
Pass 2 reads every row again, normalises it, and writes it to the clean file
or to the reject file.
"""

from __future__ import annotations

import csv
import hashlib
from collections import Counter
from pathlib import Path
from typing import Iterator, Optional

from .detect import detect_delimiter, detect_encoding, read_sample_lines
from .rules import Rules
from .values import convert, normalize_headers, strip, to_boolean, to_date, to_integer, to_number

REPLACEMENT = "\ufffd"  # what Python puts in place of bytes it cannot decode


def clean(input_path: str | Path, output_path: str | Path, rejects_path: str | Path,
          rules: Optional[Rules] = None) -> dict:
    """Clean one file. Returns the report as a dict."""
    rules = rules or Rules()
    encoding, encoding_how = (
        detect_encoding(input_path, rules.fallback_encoding)
        if rules.encoding == "auto" else (rules.encoding, "set in the rules")
    )
    if rules.delimiter == "auto":
        delimiter, delimiter_how = detect_delimiter(read_sample_lines(input_path, encoding)), "detected"
    else:
        delimiter, delimiter_how = rules.delimiter, "set in the rules"

    rows = lambda: _read_rows(input_path, encoding, delimiter)  # noqa: E731
    # The header is the first row that is not blank. Some exports start with empty lines.
    first = next((row for row in rows() if row[1]), None)
    if first is None:
        raise ValueError("the file has no header row")
    raw_header = [strip(name) for name in first[1]]
    header = normalize_headers(raw_header)
    unknown = [name for name in [*rules.columns, *rules.duplicate_keys] if name not in header]
    if unknown:
        raise ValueError(f"the rules name a column that is not in the file: {unknown[0]} "
                         f"(columns: {', '.join(header)})")

    types = _infer_types(rows(), header, raw_header, rules)

    report = {
        "input": {"path": str(input_path), "encoding": encoding, "encoding_found_by": encoding_how,
                  "delimiter": delimiter, "delimiter_found_by": delimiter_how, "undecodable_characters": 0},
        "rows": {"read": 0, "written": 0, "rejected": 0, "duplicates_removed": 0, "blank_skipped": 0,
                 "repeated_headers_skipped": 0},
        "rejects_by_reason": Counter(),
        "headers": [{"from": old, "to": new} for old, new in zip(first[1], header)],
        "columns": [{"name": name, "type": types[name], "empty": 0, "null_tokens_replaced": 0,
                     "trimmed": 0, "reformatted": 0, "type_errors": 0} for name in header],
    }
    _write(rows(), header, raw_header, types, rules, report, output_path, rejects_path)
    report["rejects_by_reason"] = dict(report["rejects_by_reason"])
    return report


def _read_rows(path: str | Path, encoding: str, delimiter: str) -> Iterator[tuple[int, list[str]]]:
    """Yield (line number, fields) for every row that is not blank."""
    with open(path, encoding=encoding, errors="replace", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        for fields in reader:
            if any(field.strip() for field in fields):
                yield reader.line_num, fields
            else:
                yield reader.line_num, []


def _skip_header(rows: Iterator[tuple[int, list[str]]]) -> int:
    """Move past the header row. Returns how many blank lines came before it."""
    blank = 0
    for _, fields in rows:
        if fields:
            break
        blank += 1
    return blank


def _kind(fields: list[str], raw_header: list[str], rules: Rules) -> str:
    if not fields:
        return "blank"
    if rules.drop_repeated_headers and [strip(f) for f in fields] == raw_header:
        return "header"
    if len(fields) != len(raw_header):
        return "wrong_count"
    return "data"


def _is_null(text: str, rules: Rules) -> bool:
    return text == "" or text.lower() in rules.null_tokens


def _infer_types(rows: Iterator[tuple[int, list[str]]], header: list[str], raw_header: list[str],
                 rules: Rules) -> dict[str, str]:
    """Pass 1. Count, per column, how many values fit each type."""
    fits = [Counter() for _ in header]
    _skip_header(rows)
    if rules.infer:
        for _, fields in rows:
            if _kind(fields, raw_header, rules) != "data":
                continue
            for counter, field in zip(fits, fields):
                text = strip(field)
                if _is_null(text, rules):
                    continue
                counter["values"] += 1
                if to_integer(text, rules.decimal) is not None:
                    counter["integer"] += 1
                    counter["decimal"] += 1
                elif to_number(text, rules.decimal) is not None:
                    counter["decimal"] += 1
                elif to_date(text, rules.date_formats) is not None:
                    counter["date"] += 1
                elif to_boolean(text) is not None:
                    counter["boolean"] += 1

    types = {}
    for name, counter in zip(header, fits):
        forced = rules.columns[name].type if name in rules.columns else None
        chosen = "string"
        # The first type that enough values fit wins. Integer is tried before decimal.
        for candidate in ("integer", "decimal", "date", "boolean"):
            if counter["values"] and counter[candidate] / counter["values"] >= rules.min_ratio:
                chosen = candidate
                break
        types[name] = forced or chosen
    return types


Change = tuple[int, str]  # (column position, name of the counter in the report)
Problem = tuple[str, str]  # (kind of reject, full reason)


def _clean_row(fields: list[str], header: list[str], types: dict[str, str], required: list[int],
               rules: Rules) -> tuple[list[str], list[Change], Optional[Problem]]:
    """Trim, replace null tokens and convert every value of one row. Writes nothing.

    Returns the cleaned values, what was changed, and the problem when the row
    must be rejected. The changes are counted by the caller only if the row is kept.
    """
    cleaned: list[str] = []
    changes: list[Change] = []
    for i, raw in enumerate(fields):
        text = strip(raw)
        if text != raw:
            changes.append((i, "trimmed"))
        if _is_null(text, rules):
            if text != "":
                changes.append((i, "null_tokens_replaced"))
            changes.append((i, "empty"))
            cleaned.append("")
            continue
        value = convert(text, types[header[i]], rules.decimal, rules.date_formats)
        if value is None:
            changes.append((i, "type_errors"))
            if rules.on_error == "reject":
                return cleaned, changes, ("bad value", f"column '{header[i]}': {text!r} is not a {types[header[i]]}")
            value = "" if rules.on_error == "null" else text
        elif value != text:
            changes.append((i, "reformatted"))
        cleaned.append(value)

    missing = next((i for i in required if cleaned[i] == ""), None)
    if missing is not None:
        return cleaned, changes, ("required value missing", f"column '{header[missing]}' is required and empty")
    return cleaned, changes, None


def _fingerprint(values: list[str]) -> int:
    """64 bits that stand for a row, so the set of rows already seen stays small."""
    digest = hashlib.blake2b("\x1f".join(values).encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big")


def _write(rows: Iterator[tuple[int, list[str]]], header: list[str], raw_header: list[str],
           types: dict[str, str], rules: Rules, report: dict, output_path: str | Path,
           rejects_path: str | Path) -> None:
    """Pass 2. Send every row to the clean file or to the reject file, or drop it, and count."""
    counts = report["rows"]
    columns = report["columns"]
    required = [i for i, name in enumerate(header) if name in rules.columns and rules.columns[name].required]
    key_positions = [header.index(name) for name in rules.duplicate_keys]
    seen: set[int] = set()
    counts["blank_skipped"] += _skip_header(rows)

    with open(output_path, "w", encoding="utf-8", newline="") as out_handle, \
            open(rejects_path, "w", encoding="utf-8", newline="") as reject_handle:
        out = csv.writer(out_handle, lineterminator="\n")
        rejects = csv.writer(reject_handle, lineterminator="\n")
        out.writerow(header)
        rejects.writerow(["line", "reason", "fields"])

        def reject(line: int, reason_kind: str, reason: str, fields: list[str]) -> None:
            counts["rejected"] += 1
            report["rejects_by_reason"][reason_kind] += 1
            rejects.writerow([line, reason, *fields])

        for line, fields in rows:
            # Counted on every row, kept or not: it is a fact about the input file.
            report["input"]["undecodable_characters"] += sum(f.count(REPLACEMENT) for f in fields)
            kind = _kind(fields, raw_header, rules)
            if kind == "blank":
                counts["blank_skipped"] += 1
                continue
            if kind == "header":
                counts["repeated_headers_skipped"] += 1
                continue
            counts["read"] += 1
            if kind == "wrong_count":
                reject(line, "wrong column count",
                       f"expected {len(header)} columns, found {len(fields)}", fields)
                continue

            cleaned, changes, problem = _clean_row(fields, header, types, required, rules)
            if problem is not None:
                reject(line, problem[0], problem[1], fields)
                continue

            if rules.duplicates == "drop":
                fingerprint = _fingerprint([cleaned[i] for i in key_positions] if key_positions else cleaned)
                if fingerprint in seen:
                    counts["duplicates_removed"] += 1
                    continue
                seen.add(fingerprint)

            for i, what in changes:
                columns[i][what] += 1
            out.writerow(cleaned)
            counts["written"] += 1
