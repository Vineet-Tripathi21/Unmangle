"""A model of what Excel does to the text of a CSV cell when it opens and saves the file.

The central question is `explain(original, saved, order)`: could Excel alone have turned
`original` into `saved`? We do not predict Excel's exact text, because it depends on version and
region. We work out the value Excel reads from `original`, then ask whether `saved` shows that
same value. Every behaviour here was observed in real Excel; see tests/test_real_excel.py.
"""

import re
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from unmangle import arithmetic

DATE_ORDERS = ("dmy", "mdy", "ymd")

# Excel only converts short cells; this also keeps hostile megabyte-long "numbers" cheap.
MAX_CONVERTIBLE = 255
MAX_CELL = 32767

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


@dataclass(frozen=True)
class Reading:
    """The value Excel takes from a cell's text."""

    rule: str
    key: Hashable  # equal for the original and for anything Excel saves it as
    shown_by: Callable[[str], bool]  # could this saved text be how Excel shows the value?
    certain: bool = True


def explain(original: str, saved: str, order: str = "dmy") -> Explanation | None:
    """Return why Excel would have turned `original` into `saved`, or None if it would not."""
    if original == saved:
        return None
    if len(original) <= MAX_CONVERTIBLE:
        reading = _read(original, order)
        if reading and reading.shown_by(saved):
            return Explanation(reading.rule, reading.certain or saved in _ERRORS)
        if reading and reading.rule == "date" and _shows_serial(original, saved, order):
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


@lru_cache(maxsize=1 << 18)
def match_key(text: str) -> Hashable:
    """A coarse form of a cell that survives Excel: used to pair rows, never to decide a repair.

    If Excel can turn a into b, match_key(a) == match_key(b), except for formulas we cannot
    evaluate. The reverse does not hold.
    """
    if text in _ERRORS:
        return _ERROR_KEY
    # Mojibake and '?' loss only touch other characters, so plain ASCII is what survives.
    plain = _NOT_PLAIN.sub("", text).strip(" ")
    if len(text) <= MAX_CONVERTIBLE and (reading := _read(plain, "dmy", for_key=True)):
        return reading.key
    return plain.replace(" ", "")[:MAX_CONVERTIBLE]


# --- Text encoding ---------------------------------------------------------------------------


def misread_as_cp1252(text: str) -> str:
    """UTF-8 bytes read as Windows-1252, the way Excel opens a UTF-8 file without a BOM."""
    return decode_cp1252(text.encode("utf-8", "surrogatepass"))


def lose_characters(text: str) -> str:
    """Characters Windows-1252 lacks become one '?' per UTF-16 unit, so emoji become '??'."""
    return "".join(
        c if _fits_cp1252(c) else "?" * (len(c.encode("utf-16-le", "surrogatepass")) // 2)
        for c in text
    )


def decode_cp1252(data: bytes) -> str:
    """Windows-1252 leaves five bytes undefined. Excel passes them through, and so must we."""
    return "".join(_CP1252[b] for b in data) if _UNDEFINED.search(data) else data.decode("cp1252")


def encode_cp1252(text: str) -> bytes:
    """Inverse of decode_cp1252; raises UnicodeEncodeError for anything it cannot hold."""
    try:
        return text.encode("cp1252")
    except UnicodeEncodeError:
        if not all(_fits_cp1252(c) for c in text):
            raise
        return b"".join(_CP1252_BYTES[c] for c in text)


_NOT_PLAIN = re.compile(r"[^\x20-\x3e\x40-\x7e]")
_UNDEFINED = re.compile(rb"[\x81\x8d\x8f\x90\x9d]")
_CP1252 = [
    chr(b) if _UNDEFINED.match(bytes([b])) else bytes([b]).decode("cp1252") for b in range(256)
]
_CP1252_BYTES = {character: bytes([b]) for b, character in enumerate(_CP1252)}


def _fits_cp1252(character: str) -> bool:
    return character in _CP1252_BYTES


def _unify_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


# --- Numbers ---------------------------------------------------------------------------------

_NUMBER = re.compile(r" *([+-]?)([0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE]([+-]?[0-9]+))? *")
_PLAIN = r"[0-9]+(?:\.[0-9]*)?"
_GROUPED = r"[0-9]+(?:,[0-9]+)*,[0-9]{3}(?:\.[0-9]*)?"
_PERCENT = re.compile(rf" *([+-]?{_PLAIN}) *% *")
_THOUSANDS = re.compile(rf" *([+-]?{_GROUPED}) *")
_PARENTHESES = re.compile(rf" *\(({_PLAIN})\) *")
_MONEY = re.compile(rf" *([₹€£$¥?]) *({_GROUPED}|{_PLAIN}) *")


def _read_number(text: str) -> Reading | None:
    match = _NUMBER.fullmatch(text)
    if not match:
        return None
    sign, digits, exponent = match.groups()
    value = _to_excel_precision(text)
    if value is None:  # beyond what Excel can store, so it stays text
        return None
    if exponent is not None:
        rule = "e-notation"
    elif value and _is_scientific(_general(value)):
        rule = "long-number"
    elif _has_leading_zero(digits):
        rule = "leading-zeros"
    elif sign == "+":
        rule = "plus-sign"
    else:
        rule = "number-format"
    return _number(value, text, rule, scientific=exponent is not None)


def _number(value: Decimal, text: str, rule: str, scientific: bool = False) -> Reading:
    general = _general(value)
    first_save = _scientific(value) if scientific else general

    def shown_by(saved: str) -> bool:
        # If Excel would have left the text alone, then whoever changed it was not Excel.
        if first_save == text:
            return False
        shown = _NUMBER.fullmatch(saved)
        if not shown or saved != saved.strip():
            return False
        if shown[1] == "+" or _has_leading_zero(shown[2]):
            return False  # Excel never writes these
        nothing_lost = Decimal(general) == value and rule != "leading-zeros"
        if shown[3] is None and _has_padding(saved) and nothing_lost:
            return False  # 2.50 -> 2.500: a person chose this format
        shown_value = Decimal(saved)
        if shown_value == Decimal(first_save):
            return True
        # Re-opening a file that says 4.11111E+15 shows it as 4.11E+15: each save loses digits.
        # All 15 digits appear if someone picks the "Number" format to "repair" the cell.
        later = value, Decimal(general), Decimal(_scientific(value)), _rescientific(general)
        return shown_value in later

    key = _scientific(Decimal(general)) if _is_scientific(first_save) else general
    return Reading(rule, ("number", key), shown_by)


def _has_leading_zero(digits: str) -> bool:
    return len(digits) > 1 and digits[0] == "0" and digits[1] != "."


def _has_padding(text: str) -> bool:
    return "." in text and text.endswith("0")


def _to_excel_precision(text: str) -> Decimal | None:
    """Excel stores 15 significant digits and turns the rest into zeros."""
    value = Decimal(text.strip())
    if value and not -307 <= value.adjusted() <= 307:
        return None
    sign, digits, exponent = value.as_tuple()
    assert isinstance(exponent, int)  # the caller's pattern excludes NaN and infinity
    stripped = "".join(map(str, digits)).lstrip("0")
    dropped = max(0, len(stripped) - 15)
    kept = int(stripped[:15] or "0")
    return Decimal(kept).scaleb(exponent + dropped) * (-1 if sign and kept else 1)


def _general(value: Decimal) -> str:
    """Excel's default format: at most 11 characters, else scientific with 6 digits."""
    size = abs(value)
    whole_digits = max(1, size.adjusted() + 1) if size else 1
    if whole_digits <= 11:
        decimals = max(0, 10 - whole_digits)
        rounded = _round(size, decimals)
        fits = rounded.adjusted() < 11 and (size == rounded or size >= Decimal("0.0001"))
        if fits:
            text = _strip_zeros(f"{rounded:f}")
            return f"-{text}" if value < 0 and text != "0" else text
    mantissa, exponent = f"{value:.5E}".split("E")
    return f"{_strip_zeros(mantissa)}E{int(exponent):+03d}"


def _scientific(value: Decimal) -> str:
    mantissa, exponent = f"{value:.2E}".split("E")
    return f"{mantissa}E{int(exponent) if value else 0:+03d}"


def _rescientific(shown: str) -> Decimal:
    return Decimal(_scientific(Decimal(shown)) if _is_scientific(shown) else shown)


def _is_scientific(shown: str) -> bool:
    return "E" in shown


def _round(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)


def _strip_zeros(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


def _two_decimals(number: str) -> Decimal:
    """Percentages, money and grouped numbers keep no decimals, or exactly two."""
    plain = number.replace(",", "")
    return _round(Decimal(plain), 2 if "." in plain.rstrip(".") else 0)


def _same_amount(a: str, b: str) -> bool:
    value = _two_decimals(a)
    return Decimal(b.replace(",", "")) == value and ("." in b) == ("." in a.rstrip("."))


def _read_percent(text: str) -> Reading | None:
    match = _PERCENT.fullmatch(text)
    if not match:
        return None

    def shown_by(saved: str) -> bool:
        shown = _PERCENT.fullmatch(saved)
        return bool(shown) and _same_amount(match[1], shown[1])

    return Reading("percent", ("percent", _two_decimals(match[1])), shown_by)


def _read_thousands(text: str) -> Reading | None:
    match = _THOUSANDS.fullmatch(text)
    if not match:
        return None

    def shown_by(saved: str) -> bool:
        # Only Excel's regrouping counts: 1,000 -> 1000 is somebody removing the comma.
        shown = _THOUSANDS.fullmatch(saved)
        return bool(shown) and _same_amount(match[1], shown[1])

    return Reading("thousands", ("thousands", _two_decimals(match[1])), shown_by)


def _read_parentheses(text: str) -> Reading | None:
    """Accountants write -5 as (5), and Excel agrees."""
    match = _PARENTHESES.fullmatch(text)
    value = _to_excel_precision("-" + match[1]) if match else None
    return None if value is None else _number(value, text, "number-format")


def _read_money(text: str) -> Reading | None:
    match = _MONEY.fullmatch(text)
    if not match:
        return None

    def shown_by(saved: str) -> bool:
        shown = _MONEY.fullmatch(saved)
        symbols = {match[1], lose_characters(match[1])}
        return bool(shown) and shown[1] in symbols and _same_amount(match[2], shown[2])

    return Reading("currency", ("money", _two_decimals(match[2])), shown_by)


# --- Dates and times -------------------------------------------------------------------------

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_FULL_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
                "september", "october", "november", "december")  # fmt: skip
_MONTH_NUMBER = {
    name: number
    for names in (_MONTHS, _FULL_MONTHS)
    for number, name in enumerate(names, start=1)
} | {"sept": 9}
_DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

_NAME = "(" + "|".join(sorted(_MONTH_NUMBER, key=len, reverse=True)) + ")"
_TWO_NUMBERS = re.compile(r"([0-9]{1,2})[-/]([0-9]{1,2}|[0-9]{4})")
_NAME_FIRST = re.compile(_NAME + r"[-/ ]?([0-9]{1,2}|[0-9]{4})", re.I)
_DAY_NAME = re.compile(r"([0-9]{1,2})[-/ ]?" + _NAME, re.I)
_DAY_NAME_YEAR = re.compile(r"([0-9]{1,2})[-/ ]?" + _NAME + r"[-/ ,]+([0-9]{2}|[0-9]{4})", re.I)
_NAME_DAY_YEAR = re.compile(_NAME + r"[- ]?([0-9]{1,2}),? *([0-9]{4})", re.I)
_THREE_NUMBERS = re.compile(
    r"([0-9]{1,4})([-/.])([0-9]{1,2})\2([0-9]{4}|[0-9]{1,2})"
    r"(?: +([0-9]{1,2}):([0-9]{2})(?::[0-9]{2}(?:\.[0-9]+)?)?)?"
)
_CLOCK = re.compile(r"([0-9]{1,4}):([0-9]{1,2})(?::([0-9]{1,2})(\.[0-9]+)?)? *([ap]m)?", re.I)


@dataclass(frozen=True)
class Calendar:
    """A date as Excel understood it. A part is None when the text did not give it."""

    month: int
    day: int | None = None
    year: int | None = None
    time: tuple[int, int] | None = None

    @property
    def is_valid(self) -> bool:
        if not 1 <= self.month <= 12:
            return False
        if self.day is not None and not 1 <= self.day <= _DAYS_IN_MONTH[self.month - 1]:
            return False
        if self.time and not (self.time[0] < 24 and self.time[1] < 60):
            return False
        if self.year is None:
            return True
        leap_day_in_wrong_year = (self.month, self.day) == (2, 29) and (
            self.year % 4 or (self.year % 100 == 0 and self.year % 400)
        )
        return self.year >= 1900 and not leap_day_in_wrong_year


def parse_date(text: str, order: str) -> Calendar | None:
    """Read text as a date the way Excel does in a region that writes dates in `order`."""
    day_first = order == "dmy"
    if match := _TWO_NUMBERS.fullmatch(text):
        first, second = int(match[1]), int(match[2])
        day_month = (first, second) if day_first else (second, first)
        with_day = Calendar(day=day_month[0], month=day_month[1])
        if len(match[2]) < 4 and with_day.is_valid:
            return with_day
        # 12-13 has no 13th month, so Excel reads December 2013.
        return _month_and_year(first, match[2])
    if match := _NAME_FIRST.fullmatch(text):
        month = _MONTH_NUMBER[match[1].lower()]
        with_day = Calendar(day=int(match[2]), month=month)
        if not day_first and len(match[2]) < 4 and with_day.is_valid:
            return with_day  # US Excel: MARCH1 is the first of March
        return _month_and_year(month, match[2])  # day-first Excel: MARCH1 is March 2001
    if match := _DAY_NAME.fullmatch(text):
        return _valid(Calendar(day=int(match[1]), month=_MONTH_NUMBER[match[2].lower()]))
    if match := _DAY_NAME_YEAR.fullmatch(text):
        month = _MONTH_NUMBER[match[2].lower()]
        return _valid(Calendar(day=int(match[1]), month=month, year=_full_year(match[3])))
    if not day_first and (match := _NAME_DAY_YEAR.fullmatch(text)):
        month = _MONTH_NUMBER[match[1].lower()]
        return _valid(Calendar(day=int(match[2]), month=month, year=int(match[3])))
    if match := _THREE_NUMBERS.fullmatch(text):
        return _three_numbers(match, order)
    return None


def _three_numbers(match: re.Match[str], order: str) -> Calendar | None:
    parts = match[1], match[3], match[4]
    if len(match[1]) == 4:
        order = "ymd"
    elif len(match[1]) == 3 or (order == "ymd" and len(match[4]) == 4):
        return None
    named = dict(zip(order, parts, strict=True))
    if len(named["m"]) > 2 or len(named["d"]) > 2:
        return None
    time = (int(match[5]), int(match[6])) if match[5] else None
    return _valid(Calendar(int(named["m"]), int(named["d"]), _full_year(named["y"]), time))


def _month_and_year(month: int, year: str) -> Calendar | None:
    return _valid(Calendar(month=month, year=_full_year(year)))


def _valid(candidate: Calendar) -> Calendar | None:
    return candidate if candidate.is_valid else None


def _full_year(year: str) -> int:
    number = int(year)
    if len(year) > 2:
        return number
    return number + (2000 if number < 50 else 1900)


def _parse_shown_date(saved: str, order: str) -> Calendar | None:
    """Read a date the way Excel *displays* it: Mar-01 is always a month and a year."""
    if match := re.fullmatch(r"([A-Z][a-z]{2})-([0-9]{2})", saved):
        month = _MONTH_NUMBER.get(match[1].lower())
        return _month_and_year(month, match[2]) if month else None
    if re.fullmatch(r"[0-9]{1,2}-[A-Z][a-z]{2}(-[0-9]{2})?", saved):
        return parse_date(saved, order)
    return parse_date(saved, order) if _THREE_NUMBERS.fullmatch(saved) else None


def _read_date(text: str, order: str) -> Reading | None:
    value = parse_date(text.strip(" "), order)
    if not value:
        return None
    return Reading("date", None, lambda saved: _parse_shown_date(saved, order) == value)


def _shows_serial(original: str, saved: str, order: str) -> bool:
    """Choosing the General format shows a date as days since 1900: MARCH1 becomes 36951."""
    value = parse_date(original.strip(" "), order)
    if not value or value.time or not re.fullmatch(r"[0-9]{5}", saved):
        return False
    shown = date.fromordinal(date(1899, 12, 30).toordinal() + int(saved))
    if value.year is None:  # Excel adds the year of opening, which we cannot know
        recent = 2000 <= shown.year <= date.today().year + 1
        return recent and (shown.day, shown.month) == (value.day, value.month)
    return shown == date(value.year, value.month, value.day or 1)


def looks_like_date(text: str) -> bool:
    """Could Excel read this as a date in any region?"""
    return len(text) <= MAX_CONVERTIBLE and _date_key(text) is not None


def _date_key(text: str) -> Reading | None:
    """Day/month order is not known while rows are being paired, so the key ignores it."""
    text = text.strip(" ")
    patterns = (_TWO_NUMBERS, _NAME_FIRST, _DAY_NAME, _DAY_NAME_YEAR, _NAME_DAY_YEAR)
    if match := _THREE_NUMBERS.fullmatch(text):
        parts = [match[1], match[3], match[4]]
        time = (int(match[5]), int(match[6])) if match[5] else ()
    elif match := next(filter(None, (p.fullmatch(text) for p in patterns)), None):
        parts, time = list(match.groups()), ()
    else:
        return None
    numbers = sorted(_MONTH_NUMBER.get(p.lower()) or int(p) % 100 for p in parts)
    return Reading("date", ("date", *numbers, *time), lambda saved: False)


_WITHOUT_HOUR = re.compile(r"([0-9]{2}):([0-9]{2}\.[0-9])")


def _read_time(text: str) -> Reading | None:
    if short := _WITHOUT_HOUR.fullmatch(text):
        key = ("time", None, int(short[1]), int(Decimal(short[2])))
        return Reading("time", key, lambda saved: False)
    value = _clock(text.strip(" "))
    if not value:
        return None

    def shown_by(saved: str) -> bool:
        # With fractions of a second Excel shows mm:ss.0 and drops the hour.
        if value[3] and (short := _WITHOUT_HOUR.fullmatch(saved)):
            seconds = _round(Decimal(value[2]) + value[3], 1)
            return (int(short[1]), Decimal(short[2])) == (value[1], seconds)
        return saved == saved.strip() and _clock(saved) == value

    # The hour may be gone after a save, so the key cannot use it when there are fractions.
    key = ("time", None, *value[1:3]) if value[3] else ("time", *value)
    return Reading("time", key, shown_by)


def _clock(text: str) -> tuple[int, int, int, Decimal, str] | None:
    match = _CLOCK.fullmatch(text)
    if not match:
        return None
    hour, minute, second = int(match[1]), int(match[2]), int(match[3] or 0)
    half = (match[5] or "").upper()
    if minute > 59 or second > 59 or (half and not 1 <= hour <= 12):
        return None
    return hour, minute, second, Decimal(match[4] or 0), half


# --- Logical values and formulas -------------------------------------------------------------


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
    exact = _to_excel_precision(repr(value))
    return None if exact is None else _number(exact, text, "formula")


def _read_unknown_formula(text: str) -> Reading:
    """References and functions. An Excel error is proof; any other result is only a suspicion."""
    if text[0] != "=":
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
        or _read_number(text)
        or (_date_key(text) if for_key else _read_date(text, order))
        or _read_time(text)
        or _read_percent(text)
        or _read_thousands(text)
        or _read_money(text)
        or _read_parentheses(text)
        or _read_formula(text)
    )
