"""Write examples/messy_orders.csv, a small file that is wrong in many ways on purpose.

The data is invented. The file is kept in the repository, this script is here
so that anyone can see exactly what is in it and build it again.

What is wrong with it:
  * Windows-1252 encoding, not UTF-8, with accented names
  * semicolons as delimiter, CRLF line ends
  * headers with spaces, capitals, brackets and a question mark
  * three date formats, and one date that does not exist
  * European numbers (1.234,50), one amount that is not a number
  * several ways to say "no value": NA, N/A, -, null, empty
  * spaces around values
  * a postcode column where the leading zero matters
  * two exact duplicate rows, and one duplicate that differs only by spaces
  * a row with a field missing, a row with a field too many
  * a blank line, a line with only delimiters, the header repeated in the middle
  * a quoted value that holds the delimiter
  * a row with no order id
"""
from pathlib import Path

LINES = [
    " Order ID ;Customer Name;Order Date;Amount (EUR);Paid?;Postcode;Notes",
    "1001;Élodie Martin;03/11/2026;1.234,50;yes;75011;",
    "1002;  Jürgen Weiß ;2026-11-04;19,99;No;01000;first order",
    "1003;Zoé Lefèvre;5 Nov 2026;250;Y;69003;N/A",
    "1001;Élodie Martin;03/11/2026;1.234,50;yes;75011;",
    "1004;\"Dupont; Marie\";06/11/2026;NA;no;13001;amount to confirm",
    "1005;Ana Gómez;07/11/2026;abc;yes;31000;-",
    "",
    "1006;Liam O'Brien;08/11/2026;75,00;yes",
    "1007;Sofia Rossi;31/02/2026;12,50;n;06000;null",
    " Order ID ;Customer Name;Order Date;Amount (EUR);Paid?;Postcode;Notes",
    "1008;Noah Schmidt;09/11/2026;1.000;YES;33000;call back;extra field",
    ";;;;;;",
    "1009;Mia Novák;2026-11-10;-15,00;no;59000;refund",
    ";Unknown Buyer;10/11/2026;40,00;yes;44000;no order id",
    "1002;Jürgen Weiß;2026-11-04;19,99;No;01000;first order",
    "1010;Emma Dubois;11/11/2026;3,5;?;67000;  paid by transfer  ",
]

path = Path(__file__).parent / "messy_orders.csv"
path.write_bytes("\r\n".join(LINES).encode("cp1252") + b"\r\n")
print(f"wrote {path.name}: {len(LINES)} lines, {path.stat().st_size} bytes, Windows-1252")
