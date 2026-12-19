"""A model of what Excel does to the text of a CSV cell when it opens and saves the file.

The central question is `explain(original, saved, order)`: could Excel alone have turned
`original` into `saved`? We do not predict Excel's exact text, because it depends on version and
region. We work out the value Excel reads from `original`, then ask whether `saved` shows that
same value. Every behaviour here was observed in real Excel; see tests/test_real_excel.py.
"""

import re
from collections.abc import Hashable
from dataclasses import dataclass
from functools import lru_cache

from unmangle import arithmetic
from unmangle.dates import date_key, read_date, read_time, shows_serial
from unmangle.encoding import lose_characters, misread_as_cp1252
from unmangle.numeric import (
    amount_key,
    number_reading,
    parse_money,
    read_fraction,
    read_money,
    read_number,
    read_parentheses,
    read_percent,
    read_thousands,
    to_excel_precision,
)
from unmangle.reading import MAX_CONVERTIBLE, Reading

DATE_ORDERS = ("dmy", "mdy", "ymd")

MAX_CELL = 32767
_NOT_PLAIN = re.compile(r"[^\x20-\x3e\x40-\x7e]")

RULES = {
    "leading-zeros": "Excel reads this as a number and drops the leading zeros.",
    "long-number": "Excel shows numbers of 12 or more characters in scientific notation.",
    "e-notation": "Excel reads digits around an E as scientific notation.",
    "number-format": "Excel reads this as a number and rewrites it in its own format.",
    "plus-sign": "Excel reads this as a number and drops the plus sign.",
    "percent": "Excel reads this as a percentage and shows at most two decimals.",
    "thousands": "Excel reads this as a number and regroups its digits.",
    "currency": "Excel reads this as money and rewrites it in its own format.",
    "boolean": "Excel reads this as a logical value and upper-cases it.",
    "date": "Excel reads this as a date and rewrites it.",
    "date-serial": "Excel read this as a date, then showed the date's internal day number.",
    "time": "Excel reads this as a time and rewrites it.",
    "fraction": "Excel reads this as a fraction and rewrites it.",
    "formula": "Excel reads this as a formula and saves the result.",
    "mojibake": "Excel read UTF-8 text with the wrong encoding (Windows-1252).",
    "lost-characters": "Excel's plain CSV format cannot hold these characters and writes '?'.",
    "line-break": "Excel rewrites line breaks inside a cell.",
    "cell-limit": f"Excel cuts cells off after {MAX_CELL:,} characters.",
}


@dataclass(frozen=True)
class Explanation:
    rule: str
    certain: bool = True  # False: Excel would have changed it, but we cannot verify to what

    @property
    def reason(self) -> str:
        return RULES[self.rule]


@lru_cache(maxsize=1 << 18)  # the same dates, prices and flags come back all the time
def explain(original: str, saved: str, order: str = "dmy") -> Explanation | None:
    """Return why Excel would have turned `original` into `saved`, or None if it would not."""
    if original == saved:
        return None
    if len(original) <= MAX_CONVERTIBLE:
        reading = _read(original, order)
        if reading and reading.shown_by(saved):
            return Explanation(reading.rule, reading.certain or saved in _ERRORS)
        if reading and reading.rule == "date" and shows_serial(original, saved, order):
            return Explanation("date-serial")
    if not original.isascii():
        if saved == misread_as_cp1252(original):
            return Explanation("mojibake")
        if saved == lose_characters(original):
            return Explanation("lost-characters")
    if "\r" in original and saved == _unify_newlines(original):
        return Explanation("line-break")
    if len(original) > MAX_CELL and saved == original[:MAX_CELL]:
        return Explanation("cell-limit")
    return None


_FOREIGN_DATE = re.compile(
    r"[0-9]{1,2}[-./ ]+[^\W\d_]{2,}\.?([-./ ]+[0-9]{2,4})?|[^\W\d_]{2,}\.?[-./ ]+[0-9]{2}"
    r"|[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4}"
)
_DATE_PIECES = re.compile(r"[0-9]{1,4}([-/. ][0-9]{1,4}){1,2}|[^\W\d_]{3,}[- ]?[0-9]{1,4}")
_SWAP_SEPARATORS = str.maketrans(",.", ".,")


def hints_at_other_region(original: str, saved: str) -> bool:
    """Could an Excel with decimal commas or foreign month names have done this?

    A German Excel reads 1.5 as the first of May and saves "01. Mai". There was no such Excel to
    verify this on, so it is a reason to ask and never a reason to restore.
    """
    if max(len(original), len(saved)) > MAX_CONVERTIBLE:
        return False
    if "," in original + saved:
        swapped = original.translate(_SWAP_SEPARATORS), saved.translate(_SWAP_SEPARATORS)
        explanation = explain(*swapped)
        if explanation and explanation.certain:
            return True
    if not (_FOREIGN_DATE.fullmatch(saved) and _DATE_PIECES.fullmatch(original)):
        return False
    given, shown = (
        {int(n) % 100 for n in re.findall("[0-9]+", text)} for text in (original, saved)
    )
    return shown <= given


@lru_cache(maxsize=1 << 18)
def match_key(text: str) -> Hashable:
    """A coarse form of a cell that survives Excel: used to pair rows, never to decide a repair.

    If Excel can turn a into b, match_key(a) == match_key(b), except for formulas we cannot
    evaluate. The reverse does not hold.
    """
    if text in _ERRORS:
        return _ERROR_KEY
    if money := parse_money(text):
        return amount_key(money[1])
    # Mojibake and '?' loss only touch other characters, so plain ASCII is what survives.
    plain = _NOT_PLAIN.sub("", text).strip(" ")
    if plain.isdecimal() and len(plain) <= 11:  # most cells; the long way gives the same key
        return "number", plain.lstrip("0") or "0"
    if len(text) <= MAX_CONVERTIBLE and (reading := _read(plain, "dmy", for_key=True)):
        return reading.key
    return plain.replace(" ", "")[:MAX_CONVERTIBLE]


def _unify_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _read_boolean(text: str) -> Reading | None:
    upper = text.upper()
    if upper not in ("TRUE", "FALSE"):
        return None
    return Reading("boolean", ("boolean", upper), lambda saved: saved == upper)


_ERRORS = ("#NAME?", "#VALUE!", "#REF!", "#DIV/0!", "#NUM!", "#N/A", "#NULL!", "#SPILL!", "#CALC!")
_ERROR_KEY = "#ERROR"


def _read_formula(text: str) -> Reading | None:
    if len(text) < 2 or text[0] not in "=+-":
        return None
    expression = text[1:] if text[0] == "=" else text
    try:
        value = arithmetic.evaluate(expression)
    except ZeroDivisionError:
        return Reading("formula", _ERROR_KEY, lambda saved: saved == "#DIV/0!")
    except OverflowError:
        return Reading("formula", _ERROR_KEY, lambda saved: saved == "#NUM!")
    except arithmetic.NotArithmetic:
        return _read_unknown_formula(text)
    exact = to_excel_precision(repr(value))
    return None if exact is None else number_reading(exact, text, "formula")


# +A1, -$B$2, +SUM(1,2) and -TRUE are formulas even without an equals sign.
_SIGNED_FORMULA = re.compile(
    r"[+-](\$?[a-z]{1,3}\$?[0-9]{1,7}\b|[a-z][a-z0-9.]*\(|(true|false)\b)", re.I
)


def _read_unknown_formula(text: str) -> Reading:
    """References and functions. An Excel error is proof; any other result is only a suspicion."""
    if text[0] != "=" and not _SIGNED_FORMULA.match(text):
        return Reading("formula", _ERROR_KEY, lambda saved: saved in _ERRORS)
    quoted = re.fullmatch(r'="([^"]*)"', text)
    if quoted:  # ="00123" is the classic trick to protect zeros, until Excel saves the file
        inner = quoted[1]
        return Reading(
            "formula",
            match_key(inner),
            lambda saved: saved == inner or explain(inner, saved) is not None,
        )
    return Reading("formula", _ERROR_KEY, lambda saved: True, certain=False)


_MAYBE_CONVERTED = re.compile(r"[0-9]|[=+-]|true$|false$", re.I)


def _read(text: str, order: str, for_key: bool = False) -> Reading | None:
    """Return what Excel makes of the text, or None if it stays text."""
    if not _MAYBE_CONVERTED.search(text):
        return None
    return (
        _read_boolean(text)
        or read_number(text)
        or (date_key(text) if for_key else read_date(text, order))
        or read_time(text)
        or read_fraction(text, match_key)
        or read_percent(text)
        or read_thousands(text)
        or read_money(text)
        or read_parentheses(text)
        or _read_formula(text)
    )
