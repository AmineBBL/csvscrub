import pytest

from csvscrub import (RulesError, detect_delimiter, detect_encoding, normalize_headers, parse_rules,
                      to_boolean, to_date, to_integer, to_number)


def test_headers_are_normalised():
    assert normalize_headers([" Order ID ", "Amount (EUR)", "Paid?", "Prénom", "e-mail"]) == \
        ["order_id", "amount_eur", "paid", "prenom", "e_mail"]


def test_empty_and_duplicate_headers_get_a_number():
    assert normalize_headers(["name", "", "Name", "NAME", "???"]) == \
        ["name", "column_2", "name_2", "name_3", "column_5"]


@pytest.mark.parametrize("text, expected", [
    ("42", "42"), ("-7", "-7"), ("+7", "7"), ("0", "0"),
    ("1,234", "1234"), ("1,234,567.89", "1234567.89"), ("1 234.5", "1234.5"), ("19.99", "19.99"),
    ("0.50", "0.50"),
    ("01000", None), ("007", None),  # leading zero: an identifier, not a number
    ("12,34", None), ("1.2.3", None), ("abc", None), ("", None), ("1e5", None), ("12 apples", None),
])
def test_numbers_with_a_decimal_point(text, expected):
    assert to_number(text, ".") == expected


@pytest.mark.parametrize("text, expected", [
    ("1.234,50", "1234.50"), ("19,99", "19.99"), ("1.000", "1000"), ("-15,00", "-15.00"),
    ("1\u00a0234,5", "1234.5"), ("3,5", "3.5"), ("250", "250"),
    ("1,234.50", None), ("19.99", None),
])
def test_numbers_with_a_decimal_comma(text, expected):
    assert to_number(text, ",") == expected


def test_integers_have_no_fraction():
    assert to_integer("1,234", ".") == "1234"
    assert to_integer("12.0", ".") is None


def test_dates_use_the_first_format_that_fits():
    day_first = ["%d/%m/%Y", "%m/%d/%Y", "%Y-%m-%d", "%d %b %Y"]
    assert to_date("03/11/2026", day_first) == "2026-11-03"
    assert to_date("03/11/2026", ["%m/%d/%Y", "%d/%m/%Y"]) == "2026-03-11"  # the order decides
    assert to_date("25/11/2026", ["%m/%d/%Y", "%d/%m/%Y"]) == "2026-11-25"  # only one can fit
    assert to_date("5 Nov 2026", day_first) == "2026-11-05"
    assert to_date("2026-11-04", day_first) == "2026-11-04"
    assert to_date("31/02/2026", day_first) is None  # no such day
    assert to_date("2026-11-04 18:30", ["%Y-%m-%d %H:%M"]) == "2026-11-04 18:30:00"


def test_booleans():
    assert [to_boolean(t) for t in ("yes", "Y", "TRUE", "No", "n", "false")] == \
        ["true", "true", "true", "false", "false", "false"]
    assert to_boolean("1") is None and to_boolean("maybe") is None


@pytest.mark.parametrize("lines, expected", [
    (["a,b,c", "1,2,3", "4,5,6"], ","),
    (["a;b;c", "1,5;2;3", "4,5;5;6"], ";"),  # commas inside values, but not on every line
    (["a\tb\tc", "1\t2\t3"], "\t"),
    (["a|b|c", "1|2|3"], "|"),
    (['name;note', '"x, y, z";ok', '"a, b";fine'], ";"),  # commas inside quotes do not count
    (["one column", "no delimiter"], ","),
])
def test_delimiter_detection(lines, expected):
    assert detect_delimiter(lines) == expected


def test_encoding_detection(tmp_path):
    def found(data: bytes) -> str:
        path = tmp_path / "f.csv"
        path.write_bytes(data)
        return detect_encoding(path)[0]

    assert found("name\nZoé\n".encode("utf-8")) == "utf-8"
    assert found(b"\xef\xbb\xbfname\nZo\xc3\xa9\n") == "utf-8-sig"
    assert found("name\nZoé\n".encode("utf-16")) == "utf-16"
    assert found("name\nZoé\n".encode("cp1252")) == "cp1252"
    assert found(b"plain ascii\n") == "utf-8"
    assert found(b"") == "utf-8"
    # The bad byte is far from the start: the whole file is checked, not a sample.
    assert found(b"a" * 3_000_000 + "é".encode("cp1252")) == "cp1252"
    # A multi-byte character cut by a chunk border is still valid UTF-8.
    assert found(b"a" * ((1 << 16) - 1) + "é".encode("utf-8")) == "utf-8"


@pytest.mark.parametrize("data, message", [
    ({"values": {"decimal": ";"}}, "values.decimal"),
    ({"types": {"on_error": "explode"}}, "types.on_error"),
    ({"types": {"min_ratio": 0}}, "min_ratio"),
    ({"rows": {"duplicates": "maybe"}}, "rows.duplicates"),
    ({"input": {"delimiter": "::"}}, "input.delimiter"),
    ({"input": {"speed": "fast"}}, "unknown key 'speed'"),
    ({"output": {}}, "unknown section"),
    ({"columns": {"a": {"type": "money"}}}, "type must be one of"),
    ({"columns": {"a": {"kind": "string"}}}, "unknown key 'kind'"),
])
def test_bad_rules_are_refused(data, message):
    with pytest.raises(RulesError, match=message):
        parse_rules(data)
