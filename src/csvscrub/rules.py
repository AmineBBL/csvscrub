"""The cleaning rules, with defaults, read from a TOML file."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

TYPES = ("string", "integer", "decimal", "date", "boolean")


class RulesError(ValueError):
    """The rules file is wrong."""


@dataclass
class ColumnRule:
    type: Optional[str] = None  # forces the type, no inference for this column
    required: bool = False  # a row with no value here is rejected


@dataclass
class Rules:
    # [input]
    encoding: str = "auto"
    delimiter: str = "auto"
    fallback_encoding: str = "cp1252"
    # [values]
    null_tokens: list[str] = field(default_factory=lambda: ["na", "n/a", "null", "none", "nan", "-", "?"])
    decimal: str = "."  # "." reads 1,234.50 and "," reads 1.234,50
    date_formats: list[str] = field(default_factory=lambda: ["%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d-%m-%Y"])
    # [types]
    infer: bool = True
    min_ratio: float = 0.9  # share of the values of a column that must fit a type
    on_error: str = "keep"  # what to do with a value that does not fit: keep, null, reject
    # [rows]
    duplicates: str = "drop"  # drop or keep
    duplicate_keys: list[str] = field(default_factory=list)  # empty: the whole row
    drop_repeated_headers: bool = True
    # [columns.<name>]
    columns: dict[str, ColumnRule] = field(default_factory=dict)


SECTIONS = {
    "input": ("encoding", "delimiter", "fallback_encoding"),
    "values": ("null_tokens", "decimal", "date_formats"),
    "types": ("infer", "min_ratio", "on_error"),
    "rows": ("duplicates", "duplicate_keys", "drop_repeated_headers"),
}


def load_rules(path: Optional[str | Path]) -> Rules:
    if path is None:
        return Rules()
    with open(path, "rb") as handle:
        return parse_rules(tomllib.load(handle))


def parse_rules(data: dict) -> Rules:
    rules = Rules()
    for section, content in data.items():
        if section == "columns":
            for name, raw in content.items():
                unknown = set(raw) - {"type", "required"}
                if unknown:
                    raise RulesError(f"[columns.{name}]: unknown key '{sorted(unknown)[0]}'")
                rules.columns[name] = ColumnRule(raw.get("type"), bool(raw.get("required", False)))
        elif section in SECTIONS:
            for key, value in content.items():
                if key not in SECTIONS[section]:
                    raise RulesError(f"[{section}]: unknown key '{key}'")
                setattr(rules, key, value)
        else:
            raise RulesError(f"unknown section [{section}]")
    _check(rules)
    return rules


def _check(rules: Rules) -> None:
    if rules.decimal not in (".", ","):
        raise RulesError('values.decimal must be "." or ","')
    if rules.on_error not in ("keep", "null", "reject"):
        raise RulesError("types.on_error must be keep, null or reject")
    if rules.duplicates not in ("drop", "keep"):
        raise RulesError("rows.duplicates must be drop or keep")
    if not 0 < rules.min_ratio <= 1:
        raise RulesError("types.min_ratio must be above 0 and at most 1")
    if rules.delimiter != "auto" and len(rules.delimiter) != 1:
        raise RulesError('input.delimiter must be "auto" or one character')
    for name, column in rules.columns.items():
        if column.type is not None and column.type not in TYPES:
            raise RulesError(f"[columns.{name}]: type must be one of {', '.join(TYPES)}")
    rules.null_tokens = [token.strip().lower() for token in rules.null_tokens]
