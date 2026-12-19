"""Numbers, percentages and money, as Excel reads and shows them."""

import math
import re
from collections.abc import Callable, Hashable
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from functools import lru_cache

from unmangle.encoding import lose_characters
from unmangle.reading import Reading

_NUMBER = re.compile(r" *([+-]?)([0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE]([+-]?[0-9]+))? *")
# Amounts have at most 20 whole digits here: nobody owns more, and Decimal rounds no further.
_PLAIN = r"[0-9]{1,20}(?:\.[0-9]*)?"
# 1,0000 counts as grouped, but 1,00 and 0,100 do not.
_GROUPED = r"(?=[0-9,]{1,26}(?:[^0-9,]|$))0*[1-9][0-9]*(?:,[0-9]+)*,[0-9]{3,}(?:\.[0-9]*)?"
_AMOUNT = rf"{_GROUPED}|{_PLAIN}"
_PERCENT = re.compile(rf" *([+-]?)(?:({_AMOUNT}) *%|% *([+-]?)({_AMOUNT})) *")
_PERCENT_IN_PARENTHESES = re.compile(rf" *\(({_AMOUNT})%\) *| *\(%({_AMOUNT})\) *")
_THOUSANDS = re.compile(rf" *([+-]?{_GROUPED}) *")
_PARENTHESES = re.compile(rf" *\(({_AMOUNT})\) *")
_MONEY = re.compile(rf" *(-?)([₹€£$¥?]) *(-?)({_AMOUNT}) *")
_EURO_AFTER = re.compile(rf" *(-?(?:{_AMOUNT})) *€ *")  # no other symbol works after the amount
_FRACTION = re.compile(r" *(-?)([0-9]{1,9}) {1,2}([0-9]{1,3})/([0-9]{1,3}) *")
_SHOWN_FRACTION = re.compile(r"(-?)([0-9]*) +([0-9]+)/([0-9]+) *")


@lru_cache(maxsize=1 << 18)  # pairing the rows and explaining a cell both read it
def read_number(text: str) -> Reading | None:
    match = _NUMBER.fullmatch(text)
    if not match:
        return None
    sign, digits, exponent = match.groups()
    value = to_excel_precision(text)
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
    return number_reading(value, text, rule, scientific=exponent is not None)


def number_reading(value: Decimal, text: str, rule: str, scientific: bool = False) -> Reading:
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


def to_excel_precision(text: str) -> Decimal | None:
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
        rounded = round_half_up(size, decimals)
        fits = rounded.adjusted() < 11 and (size == rounded or size >= Decimal("0.0001"))
        if fits:
            text = _strip_zeros(f"{rounded:f}")
            return f"-{text}" if value < 0 and text != "0" else text
    mantissa, exponent = _mantissa(value, 5)
    return f"{_strip_zeros(mantissa)}E{exponent:+03d}"


def _scientific(value: Decimal) -> str:
    mantissa, exponent = _mantissa(value, 2)
    return f"{mantissa}E{exponent:+03d}"


def _mantissa(value: Decimal, decimals: int) -> tuple[str, int]:
    """64.65E8 is 6.47E+09: Excel rounds halves up, while Python's formatting does not."""
    if not value:
        return f"{0:.{decimals}f}", 0
    exponent = value.adjusted()
    rounded = round_half_up(value.scaleb(-exponent), decimals)
    if abs(rounded) >= 10:
        return f"{rounded / 10:.{decimals}f}", exponent + 1
    return f"{rounded:f}", exponent


def _rescientific(shown: str) -> Decimal:
    return Decimal(_scientific(Decimal(shown)) if _is_scientific(shown) else shown)


def _is_scientific(shown: str) -> bool:
    return "E" in shown


def round_half_up(value: Decimal, decimals: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)


def _strip_zeros(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


def _two_decimals(number: str) -> Decimal:
    """Percentages, money and grouped numbers keep no decimals, or exactly two."""
    plain = number.replace(",", "")
    return round_half_up(Decimal(plain), 2 if "." in plain.rstrip(".") else 0)


def _same_amount(a: str, b: str) -> bool:
    value = _two_decimals(a)
    return Decimal(b.replace(",", "")) == value and ("." in b) == ("." in a.rstrip("."))


def _percentage(text: str) -> str | None:
    """The signed amount of 5%, %5, -%5 or (5%)."""
    if match := _PERCENT_IN_PARENTHESES.fullmatch(text):
        return "-" + (match[1] or match[2])
    match = _PERCENT.fullmatch(text)
    if not match or (match[1] and match[3]):
        return None
    return match[1] + (match[2] or match[3] + match[4])


def read_percent(text: str) -> Reading | None:
    amount = _percentage(text)
    if amount is None:
        return None

    def shown_by(saved: str) -> bool:
        shown = _percentage(saved) if saved.endswith("%") and "," not in saved else None
        return shown is not None and _same_amount(amount, shown)

    return Reading("percent", ("percent", _two_decimals(amount)), shown_by)


def read_thousands(text: str) -> Reading | None:
    match = _THOUSANDS.fullmatch(text)
    if not match:
        return None
    amount = match[1]

    def shown_by(saved: str) -> bool:
        # Only Excel's regrouping counts: 1,000 -> 1000 is somebody removing the comma.
        shown = _THOUSANDS.fullmatch(saved)
        return shown is not None and _same_amount(amount, shown[1])

    return Reading("thousands", amount_key(amount), shown_by)


def read_parentheses(text: str) -> Reading | None:
    """Accountants write -5 as (5), and Excel agrees."""
    match = _PARENTHESES.fullmatch(text)
    if match and "," in match[1]:
        return read_thousands("-" + match[1])
    value = to_excel_precision("-" + match[1]) if match else None
    return None if value is None else number_reading(value, text, "number-format")


def amount_key(amount: str) -> tuple[str, str]:
    """The same key as the plain number has, since a lossy save can remove the currency symbol."""
    return "number", _strip_zeros(f"{_two_decimals(amount):f}")


def parse_money(text: str) -> tuple[str, str] | None:
    """The symbol and the signed amount: -₹500 and ₹ -500 are the same, 5€ and €5 are not."""
    if after := _EURO_AFTER.fullmatch(text):
        return " €", after[1]
    match = _MONEY.fullmatch(text)
    if not match or (match[1] and match[3]):
        return None
    return match[2], match[1] + match[3] + match[4]


def read_money(text: str) -> Reading | None:
    money = parse_money(text)
    if not money:
        return None
    symbol, amount = money
    symbols = symbol, lose_characters(symbol)

    def shown_by(saved: str) -> bool:
        shown = parse_money(saved)
        return shown is not None and shown[0] in symbols and _same_amount(amount, shown[1])

    return Reading("currency", amount_key(amount), shown_by)


def read_fraction(text: str, key_of_text: Callable[[str], Hashable]) -> Reading | None:
    """Excel reads 0 3/4 as 0.75 and shows " 3/4", lined up with blanks and in lowest terms."""
    match = _FRACTION.fullmatch(text)
    if not match or not int(match[4]):
        return None
    value = int(match[2]) + Fraction(int(match[3]), int(match[4]))
    if match[1]:
        value = -value
    whole, rest = divmod(abs(value), 1)
    number = _general(Decimal(value.numerator) / value.denominator)
    half_negative = bool(match[1]) and not whole  # "- 1/2" is a formula to Excel next time

    left_alone = text.replace("  ", " ") == f"{match[1]}{whole} {rest}" and rest.denominator < 10

    def shown_by(saved: str) -> bool:
        if left_alone and whole:
            return False
        if not rest:  # 1 4/4 is shown as "2    ", and as 2 after another save
            return saved.strip(" ") == str(value)
        if half_negative and saved == number:
            return True
        shown = _SHOWN_FRACTION.fullmatch(saved)
        if not shown or not int(shown[4]) or math.gcd(int(shown[3]), int(shown[4])) > 1:
            return False
        amount = int(shown[2] or 0) + Fraction(int(shown[3]), int(shown[4]))
        return (-amount if shown[1] else amount) == value

    # What is left of 0 3/4 looks like the date 3/4, and shares its key.
    key: Hashable = ("fraction", match[1], whole, rest)
    if not rest or half_negative:
        key = key_of_text(number)
    elif not whole:
        key = key_of_text(str(rest))
    return Reading("fraction", key, shown_by)
