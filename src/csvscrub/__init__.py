"""csvscrub: clean messy CSV and other delimited files, in streaming."""

from .clean import clean
from .detect import detect_delimiter, detect_encoding
from .rules import ColumnRule, Rules, RulesError, load_rules, parse_rules
from .values import convert, normalize_headers, to_boolean, to_date, to_integer, to_number

__version__ = "0.1.0"
