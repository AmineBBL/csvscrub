"""Command line: `csvscrub clean` and `csvscrub inspect`.

Exit codes: 0 ok, 1 rows were rejected and --fail-on-rejects was given, 2 the command or a file is wrong.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

from .clean import clean
from .detect import detect_delimiter, detect_encoding, read_sample_lines
from .rules import RulesError, load_rules
from .values import normalize_headers, strip

NAMES = {",": "comma", ";": "semicolon", "\t": "tab", "|": "pipe"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="csvscrub", description="Clean messy delimited files.")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("clean", help="write a clean file, a reject file and a report")
    run.add_argument("input")
    run.add_argument("--out", required=True, help="clean file (UTF-8, comma, ISO dates)")
    run.add_argument("--rejects", required=True, help="rows that were not kept, with the reason")
    run.add_argument("--report", help="write the report to this JSON file")
    run.add_argument("--rules", help="TOML file with the cleaning rules")
    run.add_argument("--fail-on-rejects", action="store_true", help="exit 1 when a row was rejected")

    look = sub.add_parser("inspect", help="show the detected encoding, delimiter and headers")
    look.add_argument("input")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "inspect":
            return _inspect(args.input)
        report = clean(args.input, args.out, args.rejects, load_rules(args.rules))
    except (RulesError, OSError, ValueError, LookupError) as error:
        print(f"csvscrub: {error}", file=sys.stderr)
        return 2
    print(format_report(report))
    if args.report:
        Path(args.report).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 1 if args.fail_on_rejects and report["rows"]["rejected"] else 0


def _inspect(path: str) -> int:
    encoding, how = detect_encoding(path)
    lines = read_sample_lines(path, encoding)
    delimiter = detect_delimiter(lines)
    print(f"encoding:  {encoding} ({how})")
    print(f"delimiter: {NAMES.get(delimiter, repr(delimiter))}")
    first = next((line for line in lines if line.strip(delimiter + " ")), None)  # as in clean: skip blank lines
    if first is not None:
        names = next(csv.reader([first], delimiter=delimiter))
        print("headers:")
        for old, new in zip(names, normalize_headers([strip(n) for n in names])):
            print(f"  {old!r} -> {new}")
    return 0


def format_report(report: dict) -> str:
    source, rows = report["input"], report["rows"]
    lines = [
        f"encoding:  {source['encoding']} ({source['encoding_found_by']})",
        f"delimiter: {NAMES.get(source['delimiter'], repr(source['delimiter']))} ({source['delimiter_found_by']})",
        "",
        f"rows read:            {rows['read']}",
        f"rows written:         {rows['written']}",
        f"rows rejected:        {rows['rejected']}",
    ]
    lines += [f"  {reason}: {count}" for reason, count in report["rejects_by_reason"].items()]
    lines += [
        f"duplicates removed:   {rows['duplicates_removed']}",
        f"blank lines skipped:  {rows['blank_skipped']}",
        f"repeated headers:     {rows['repeated_headers_skipped']}",
    ]
    if source["undecodable_characters"]:
        lines.append(f"undecodable characters: {source['undecodable_characters']}")
    table = [["COLUMN", "WAS", "TYPE", "EMPTY", "NULL TOKENS", "TRIMMED", "REFORMATTED", "TYPE ERRORS"]]
    for column, header in zip(report["columns"], report["headers"]):
        table.append([column["name"], header["from"].strip(), column["type"], column["empty"],
                      column["null_tokens_replaced"], column["trimmed"], column["reformatted"],
                      column["type_errors"]])
    widths = [max(len(str(row[i])) for row in table) for i in range(len(table[0]))]
    lines.append("")
    lines += ["  ".join(str(cell).ljust(width) for cell, width in zip(row, widths)).rstrip() for row in table]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
