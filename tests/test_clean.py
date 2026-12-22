import csv
import json
import tracemalloc
from pathlib import Path

import pytest

from csvscrub import clean, load_rules, parse_rules
from csvscrub.cli import main

EXAMPLES = Path(__file__).parent.parent / "examples"


def run(tmp_path, text, rules=None, encoding="utf-8"):
    source = tmp_path / "in.csv"
    source.write_bytes(text.encode(encoding))
    report = clean(source, tmp_path / "out.csv", tmp_path / "rejects.csv", parse_rules(rules or {}))
    with open(tmp_path / "out.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    with open(tmp_path / "rejects.csv", encoding="utf-8", newline="") as handle:
        rejects = list(csv.reader(handle))[1:]
    return report, rows, rejects


def column(report, name):
    return next(c for c in report["columns"] if c["name"] == name)


def test_types_are_inferred_and_values_normalised(tmp_path):
    text = "Id,Price,Day,Active,Name\n1,\"1,200.50\",2026-01-05,yes, Ann \n2,3.5,05/01/2026,No,Bob\n"
    report, rows, _ = run(tmp_path, text)
    assert rows == [["id", "price", "day", "active", "name"],
                    ["1", "1200.50", "2026-01-05", "true", "Ann"],
                    ["2", "3.5", "2026-01-05", "false", "Bob"]]
    assert [c["type"] for c in report["columns"]] == ["integer", "decimal", "date", "boolean", "string"]
    assert column(report, "price")["reformatted"] == 1
    assert column(report, "name")["trimmed"] == 1


def test_null_tokens_become_empty(tmp_path):
    report, rows, _ = run(tmp_path, "a,b\nNA,1\nn/a,2\n-,3\n,4\nNULL,5\nx,6\n")
    assert [r[0] for r in rows[1:]] == ["", "", "", "", "", "x"]
    assert column(report, "a")["null_tokens_replaced"] == 4
    assert column(report, "a")["empty"] == 5
    assert column(report, "b")["type"] == "integer"


def test_wrong_column_count_goes_to_the_reject_file_with_line_and_reason(tmp_path):
    report, rows, rejects = run(tmp_path, "a,b,c\n1,2,3\n4,5\n6,7,8,9\n10,11,12\n")
    assert rows[1:] == [["1", "2", "3"], ["10", "11", "12"]]
    assert rejects == [["3", "expected 3 columns, found 2", "4", "5"],
                       ["4", "expected 3 columns, found 4", "6", "7", "8", "9"]]
    assert report["rows"] == {"read": 4, "written": 2, "rejected": 2, "duplicates_removed": 0,
                              "blank_skipped": 0, "repeated_headers_skipped": 0}
    assert report["rejects_by_reason"] == {"wrong column count": 2}


def test_every_row_read_is_written_rejected_or_a_duplicate(tmp_path):
    report, _, _ = run(tmp_path, "a,b\n1,2\n1,2\n3\n\n5,6\na,b\n")
    rows = report["rows"]
    assert rows["read"] == rows["written"] + rows["rejected"] + rows["duplicates_removed"]
    assert (rows["blank_skipped"], rows["repeated_headers_skipped"]) == (1, 1)


def test_duplicates_are_compared_after_normalisation(tmp_path):
    report, rows, _ = run(tmp_path, "name,amount\nAnn,10.0\n Ann ,10.0\nAnn,10.00\nBob,1\n")
    # " Ann " equals "Ann" after trimming. 10.0 and 10.00 are different texts and both stay.
    assert rows[1:] == [["Ann", "10.0"], ["Ann", "10.00"], ["Bob", "1"]]
    assert report["rows"]["duplicates_removed"] == 1


def test_duplicate_keys_and_keep(tmp_path):
    text = "id,note\n1,first\n1,second\n2,x\n"
    _, rows, _ = run(tmp_path, text, {"rows": {"duplicate_keys": ["id"]}})
    assert rows[1:] == [["1", "first"], ["2", "x"]]
    _, rows, _ = run(tmp_path, "a\n1\n1\n", {"rows": {"duplicates": "keep"}})
    assert rows[1:] == [["1"], ["1"]]


def test_a_value_that_does_not_fit_the_type(tmp_path):
    text = "n\n" + "\n".join(str(i) for i in range(1, 10)) + "\nabc\n"
    report, rows, _ = run(tmp_path, text)
    assert column(report, "n")["type"] == "integer"  # 9 of 10 fit, the default ratio is 0.9
    assert column(report, "n")["type_errors"] == 1
    assert rows[-1] == ["abc"]  # kept by default

    _, rows, _ = run(tmp_path, text, {"types": {"on_error": "null"}})
    assert rows[-1] == [""]

    report, rows, rejects = run(tmp_path, text, {"types": {"on_error": "reject"}})
    assert len(rows) == 10
    assert rejects == [["11", "column 'n': 'abc' is not a integer", "abc"]]


def test_a_column_under_the_ratio_stays_a_string(tmp_path):
    report, rows, _ = run(tmp_path, "n\n1\n2\nabc\nxyz\n")
    assert column(report, "n")["type"] == "string"
    assert column(report, "n")["type_errors"] == 0


def test_leading_zeros_keep_a_column_as_text(tmp_path):
    report, rows, _ = run(tmp_path, "postcode\n01000\n06000\n75011\n")
    assert column(report, "postcode")["type"] == "string"
    assert [r[0] for r in rows[1:]] == ["01000", "06000", "75011"]


def test_column_rules_force_a_type_and_require_a_value(tmp_path):
    rules = {"columns": {"code": {"type": "string"}, "id": {"required": True}}}
    report, rows, rejects = run(tmp_path, "id,code\n1,100\n,200\n3,300\n", rules)
    assert column(report, "code")["type"] == "string"
    assert rows[1:] == [["1", "100"], ["3", "300"]]
    assert rejects == [["3", "column 'id' is required and empty", "", "200"]]


def test_rules_that_name_an_unknown_column_stop_the_run(tmp_path):
    with pytest.raises(ValueError, match="not in the file: zip"):
        run(tmp_path, "a,b\n1,2\n", {"columns": {"zip": {"type": "string"}}})


def test_inference_can_be_turned_off(tmp_path):
    report, rows, _ = run(tmp_path, "n,d\n 1 ,01/02/2026\n", {"types": {"infer": False}})
    assert rows[1] == ["1", "01/02/2026"]
    assert {c["type"] for c in report["columns"]} == {"string"}


def test_quoted_fields_with_delimiters_and_line_breaks(tmp_path):
    report, rows, _ = run(tmp_path, 'id;note\n1;"a; b"\n2;"line one\nline two"\n3;ok\n')
    assert report["input"]["delimiter"] == ";"
    assert rows[1:] == [["1", "a; b"], ["2", "line one\nline two"], ["3", "ok"]]


def test_windows_1252_input_becomes_utf8_output(tmp_path):
    report, rows, _ = run(tmp_path, "name\r\nZoé\r\nJürgen\r\n", encoding="cp1252")
    assert report["input"]["encoding"] == "cp1252"
    assert rows[1:] == [["Zoé"], ["Jürgen"]]
    assert (tmp_path / "out.csv").read_bytes() == "name\nZoé\nJürgen\n".encode("utf-8")


def test_bytes_that_cannot_be_decoded_are_counted(tmp_path):
    source = tmp_path / "in.csv"
    source.write_bytes(b"name\nok\nbad\xff\n")
    rules = parse_rules({"input": {"encoding": "utf-8"}})
    report = clean(source, tmp_path / "o.csv", tmp_path / "r.csv", rules)
    assert report["input"]["undecodable_characters"] == 1


def test_empty_file_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="no header"):
        run(tmp_path, "")


def test_memory_does_not_grow_with_the_file(tmp_path):
    """Ten times more rows must not need more memory."""
    rules = parse_rules({"values": {"decimal": ","}, "rows": {"duplicates": "keep"}})

    def peak_memory(row_count: int) -> tuple[int, int]:
        source = tmp_path / f"rows_{row_count}.csv"
        with open(source, "w", encoding="utf-8") as handle:
            handle.write("id;day;amount;label\n")
            for i in range(row_count):
                handle.write(f"{i};{1 + i % 28:02d}/03/2026;{i % 1000},50;row number {i}\n")
        tracemalloc.start()
        report = clean(source, tmp_path / "out.csv", tmp_path / "rejects.csv", rules)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        assert report["rows"]["written"] == row_count
        assert [c["type"] for c in report["columns"]] == ["integer", "date", "decimal", "string"]
        return peak, source.stat().st_size

    small_peak, _ = peak_memory(5_000)
    big_peak, big_size = peak_memory(50_000)
    assert big_size > 2_000_000
    assert big_peak < 500_000, f"peak {big_peak} bytes for a file of {big_size} bytes"
    assert big_peak < small_peak * 1.5, f"peak grew from {small_peak} to {big_peak} bytes"


def test_the_example_file(tmp_path, capsys):
    out, rejects, report_path = tmp_path / "clean.csv", tmp_path / "rejects.csv", tmp_path / "report.json"
    args = ["clean", str(EXAMPLES / "messy_orders.csv"), "--rules", str(EXAMPLES / "rules.toml"),
            "--out", str(out), "--rejects", str(rejects), "--report", str(report_path)]
    assert main(args) == 0
    assert main([*args, "--fail-on-rejects"]) == 1
    assert "rows written:         8" in capsys.readouterr().out

    report = json.loads(report_path.read_text())
    assert report["input"]["encoding"] == "cp1252" and report["input"]["delimiter"] == ";"
    assert report["rows"] == {"read": 13, "written": 8, "rejected": 3, "duplicates_removed": 2,
                              "blank_skipped": 2, "repeated_headers_skipped": 1}
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "order_id,customer_name,order_date,amount_eur,paid,postcode,notes"
    assert lines[1] == "1001,Élodie Martin,2026-11-03,1234.50,true,75011,"
    assert lines[2] == "1002,Jürgen Weiß,2026-11-04,19.99,false,01000,first order"
    assert len(rejects.read_text().splitlines()) == 4


def test_the_example_rules_file_loads():
    rules = load_rules(EXAMPLES / "rules.toml")
    assert rules.decimal == "," and rules.columns["order_id"].required
    assert rules.null_tokens == ["na", "n/a", "null", "none", "-", "?"]


def test_cli_errors(tmp_path, capsys):
    assert main(["clean", str(tmp_path / "missing.csv"), "--out", "o", "--rejects", "r"]) == 2
    assert main(["inspect", str(EXAMPLES / "messy_orders.csv")]) == 0
    assert "semicolon" in capsys.readouterr().out


def test_undecodable_characters_are_counted_on_rejected_rows_too(tmp_path):
    source = tmp_path / "in.csv"
    source.write_bytes(b"id,amount,name\n"
                       b"1,10,ok\n"
                       b"2,oops,caf\xff\n"      # rejected for the amount, the bad byte comes after it
                       b"3,30,caf\xff,extra\n"  # rejected for the column count
                       b"4,40,caf\xff\n")       # kept
    rules = parse_rules({"input": {"encoding": "utf-8"}, "types": {"on_error": "reject"},
                         "columns": {"amount": {"type": "integer"}}})
    report = clean(source, tmp_path / "out.csv", tmp_path / "rejects.csv", rules)
    assert report["rows"] == {**report["rows"], "read": 4, "written": 2, "rejected": 2}
    assert report["input"]["undecodable_characters"] == 3


def test_blank_lines_before_the_header_are_skipped(tmp_path):
    report, rows, rejects = run(tmp_path, "\n , \nId,Name\n1,Ann\n\n2,Bob\n")
    assert rows == [["id", "name"], ["1", "Ann"], ["2", "Bob"]]
    assert rejects == []
    assert report["rows"]["blank_skipped"] == 3
    assert [c["type"] for c in report["columns"]] == ["integer", "string"]


def test_a_file_with_only_blank_lines_has_no_header(tmp_path):
    with pytest.raises(ValueError, match="no header"):
        run(tmp_path, "\n\n  \n")


def test_inspect_shows_the_header_that_clean_will_use(tmp_path, capsys):
    source = tmp_path / "in.csv"
    source.write_text("\n;;\nOrder ID;Name\n1;Ann\n")
    assert main(["inspect", str(source)]) == 0
    out = capsys.readouterr().out
    assert "delimiter: semicolon" in out and "'Order ID' -> order_id" in out
