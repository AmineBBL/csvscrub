# csvscrub

A Python tool that cleans messy CSV and other delimited files.

It reads one file and writes three: a clean file, a reject file with the reason for every row that was not kept, and a report of what was changed. It works row by row, so the file does not have to fit in memory.

## Why it exists

Flat files from exports and from other teams are rarely clean. The encoding is not UTF-8, the delimiter is a semicolon, dates come in three formats, "no value" is written five ways, and a few rows have one field too many. Loading such a file often fails on row 40 000, or worse, it loads and the numbers are wrong.

I wanted a small tool that makes each fix visible: nothing is dropped without a line in the reject file, and nothing is changed without a count in the report.

## Install

Python 3.11 or newer.

```sh
git clone https://github.com/AmineBBL/csvscrub.git
cd csvscrub
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Runtime dependencies: none, only the standard library. Tests use `pytest`.

## One-minute example

`examples/messy_orders.csv` is a small file that is wrong in many ways on purpose. The data is invented. `examples/make_messy_sample.py` builds it and lists what is wrong with it. It is in Windows-1252 with semicolons, and starts like this:

```
 Order ID ;Customer Name;Order Date;Amount (EUR);Paid?;Postcode;Notes
1001;Élodie Martin;03/11/2026;1.234,50;yes;75011;
1002;  Jürgen Weiß ;2026-11-04;19,99;No;01000;first order
1003;Zoé Lefèvre;5 Nov 2026;250;Y;69003;N/A
1001;Élodie Martin;03/11/2026;1.234,50;yes;75011;
1004;"Dupont; Marie";06/11/2026;NA;no;13001;amount to confirm
1005;Ana Gómez;07/11/2026;abc;yes;31000;-

1006;Liam O'Brien;08/11/2026;75,00;yes
```

```sh
sh examples/run.sh
```

Real output:

```
$ csvscrub clean messy_orders.csv --rules rules.toml --out out/clean.csv --rejects out/rejects.csv --report out/report.json
encoding:  cp1252 (not valid UTF-8, fallback used)
delimiter: semicolon (detected)

rows read:            13
rows written:         8
rows rejected:        3
  wrong column count: 2
  required value missing: 1
duplicates removed:   2
blank lines skipped:  2
repeated headers:     1

COLUMN         WAS            TYPE     EMPTY  NULL TOKENS  TRIMMED  REFORMATTED  TYPE ERRORS
order_id       Order ID       integer  0      0            0        0            0
customer_name  Customer Name  string   0      0            1        0            0
order_date     Order Date     date     0      0            0        5            1
amount_eur     Amount (EUR)   decimal  1      1            0        5            1
paid           Paid?          boolean  1      1            0        7            0
postcode       Postcode       string   0      0            0        0            0
notes          Notes          string   4      3            1        0            0
exit code: 0

$ cat out/clean.csv
order_id,customer_name,order_date,amount_eur,paid,postcode,notes
1001,Élodie Martin,2026-11-03,1234.50,true,75011,
1002,Jürgen Weiß,2026-11-04,19.99,false,01000,first order
1003,Zoé Lefèvre,2026-11-05,250,true,69003,
1004,Dupont; Marie,2026-11-06,,false,13001,amount to confirm
1005,Ana Gómez,2026-11-07,abc,true,31000,
1007,Sofia Rossi,31/02/2026,12.50,false,06000,
1009,Mia Novák,2026-11-10,-15.00,false,59000,refund
1010,Emma Dubois,2026-11-11,3.5,,67000,paid by transfer

$ cat out/rejects.csv
line,reason,fields
9,"expected 7 columns, found 5",1006,Liam O'Brien,08/11/2026,"75,00",yes
12,"expected 7 columns, found 8",1008,Noah Schmidt,09/11/2026,1.000,YES,33000,call back,extra field
15,column 'order_id' is required and empty,,Unknown Buyer,10/11/2026,"40,00",yes,44000,no order id
```

Two values did not fit the type of their column: the amount `abc` and the date `31/02/2026`, a day that does not exist. With the default `on_error = "keep"` they stay as they are and are counted under TYPE ERRORS. The other choices are `null` and `reject`.

The clean file is always UTF-8, comma separated, with `\n` line ends and ISO 8601 dates.

## Commands

```sh
csvscrub inspect file.csv          # detected encoding, delimiter, header names
csvscrub clean file.csv --out clean.csv --rejects rejects.csv \
    [--rules rules.toml] [--report report.json] [--fail-on-rejects]
```

Exit codes: `0` ok, `1` rows were rejected and `--fail-on-rejects` was given, `2` the command or a file is wrong.

## The rules file

Every key is optional. `examples/rules.toml` shows all of them with comments.

| Key | Default | Meaning |
| --- | --- | --- |
| `input.encoding` | `auto` | A codec name to skip detection. |
| `input.delimiter` | `auto` | One character to skip detection. |
| `input.fallback_encoding` | `cp1252` | Used when the file is not valid UTF-8. |
| `values.null_tokens` | `na, n/a, null, none, nan, -, ?` | Texts that mean "no value". Case is ignored. |
| `values.decimal` | `.` | `.` reads `1,234.50`. `,` reads `1.234,50`. |
| `values.date_formats` | ISO, then day first | `strptime` formats, tried in order. |
| `types.infer` | `true` | Infer a type per column. |
| `types.min_ratio` | `0.9` | Share of the values of a column that must fit a type. |
| `types.on_error` | `keep` | For a value that does not fit: `keep`, `null` or `reject`. |
| `rows.duplicates` | `drop` | `drop` or `keep`. The first row is the one kept. |
| `rows.duplicate_keys` | `[]` | Columns that define a duplicate. Empty means the whole row. |
| `rows.drop_repeated_headers` | `true` | Skip a header row repeated inside the file. |
| `columns.<name>.type` | | Force `string`, `integer`, `decimal`, `date` or `boolean`. |
| `columns.<name>.required` | `false` | Reject rows where this column is empty. |

Column names in the rules are the normalised names, for example `order_id`.

## What happens to a row

1. A blank line, or a line with only delimiters, is skipped and counted.
2. A row equal to the header is skipped and counted.
3. A row with the wrong number of fields goes to the reject file.
4. Each value is trimmed. A null token becomes empty.
5. Each value is converted to the type of its column. Numbers lose their thousands separators and use a point. Dates become ISO 8601. Booleans become `true` or `false`.
6. A row with an empty required column goes to the reject file.
7. A row already seen is dropped and counted.
8. The row is written.

Every row read ends in exactly one place: `read = written + rejected + duplicates removed`. A test checks this.

## Design choices and their limits

* **Two passes, constant memory.** Types cannot be known before the whole column has been seen, so the file is read once to infer types and once to write. A test checks that ten times more rows do not need more memory. Limit: it takes twice the read time, and the input must be a file, not a pipe.
* **Duplicate detection is the one part that uses memory.** It keeps one 64-bit fingerprint per distinct row, which in Python is some tens of bytes each. For a very large file, set `rows.duplicates = "keep"` and remove duplicates in the database. Limit: two different rows with the same fingerprint would be seen as duplicates. With 64 bits this is very unlikely but not impossible.
* **Encoding: UTF-8 can be checked, other encodings can only be assumed.** A byte order mark decides. Otherwise the whole file is tested as UTF-8. If the test fails, the fallback is used. Limit: the tool cannot tell Windows-1252 from Latin-9 or from a Mac encoding. Bytes that cannot be decoded are replaced and counted in the report.
* **Delimiter: the candidate that splits most lines into the same number of fields**, among comma, semicolon, tab and pipe, counted outside quotes on the first 50 lines. Limit: a file with one column, or with a rare delimiter, needs `input.delimiter`.
* **A type is given to a column when enough values fit**, 90% by default. The order is integer, decimal, date, boolean, then string. Limit: a column that is half numbers and half text stays a string and nothing is converted.
* **A value with a leading zero is not a number.** `01000` is a postcode, and turning it into `1000` is data loss. So a column with such values stays a string. You can force it either way in the rules.
* **Numbers are rewritten as text, never through a float**, so `19,99` becomes `19.99` exactly. Limit: `1,234` is ambiguous. With `decimal = "."` it is read as 1234, with `decimal = ","` as 1.234. The tool does not guess, you say which.
* **Dates follow the order of the formats.** `03/11/2026` fits both day first and month first. The first format in the list wins, for the whole file. Limit: a file that mixes both conventions cannot be fixed by any tool.
* **Values that do not fit are kept by default.** Dropping or blanking data without being asked is worse than leaving it. The report shows the count, and `on_error` changes the behaviour.
* **Duplicates are compared after cleaning.** ` Ann ` and `Ann` are the same row. `10.0` and `10.00` are not: the tool does not change the precision of a number.
* **Rejects keep the line number of the source file**, so a person can open the file and look.

## Not done

* No fixed-width files, no Excel files, no JSON lines.
* No output format other than CSV. No Parquet, no database load.
* No currency symbols or percent signs in numbers, no scientific notation.
* No time zones. Date and time values are written as they are read.
* No per-column date formats or null tokens. They are set for the whole file.
* No schema check against an expected list of columns.
* No parallel reading. One process, one file at a time.
* Tested on files up to a few megabytes. The memory test shows that memory does not grow with the row count, but no file larger than memory was actually run.

## Tests

```sh
pytest -q
```

## License

MIT
