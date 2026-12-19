"""Dates and times, as Excel reads and shows them."""

import re
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from unmangle.numeric import number_reading, to_excel_precision
from unmangle.reading import MAX_CONVERTIBLE, Reading

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_FULL_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
                "september", "october", "november", "december")  # fmt: skip
_MONTH_NUMBER = {
    name: number for names in (_MONTHS, _FULL_MONTHS) for number, name in enumerate(names, start=1)
} | {"sept": 9}
_DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

_NAME = "(" + "|".join(sorted(_MONTH_NUMBER, key=len, reverse=True)) + ")"
_TWO_NUMBERS = re.compile(r"([0-9]{1,2})[-/]([0-9]{1,2}|[0-9]{4})")
_NAME_FIRST = re.compile(_NAME + r"[-/ ]?([0-9]{1,2}|[0-9]{4})", re.I)
_DAY_NAME = re.compile(r"([0-9]{1,2})[-/ ]?" + _NAME, re.I)
_DAY_NAME_YEAR = re.compile(r"([0-9]{1,2})[-/ ]?" + _NAME + r"[-/ ,]*([0-9]{1,2}|[0-9]{4})", re.I)
_NAME_DAY_YEAR = re.compile(_NAME + r"[- ]?([0-9]{1,2}),? *([0-9]{4})", re.I)
_THREE_NUMBERS = re.compile(
    r"([0-9]{1,4})(?:[-/]([0-9]{1,2})[-/]|\.([0-9]{1,2})\.)([0-9]{4}|[0-9]{1,2})"
    r"(?: +([0-9]{1,2}):([0-9]{2})(?::[0-9]{2}(?:\.[0-9]+)?)?)?"
)
_CLOCK = re.compile(
    r"([0-9]{1,4}):([0-9]{1,3})(?::([0-9]{1,2})(\.[0-9]+)?)?(?: +([ap])m?)?"
    r"|([0-9]{1,2}|[1-9][0-9]{2,3}):(?:([0-9]{1,2}):)?|([0-9]{1,2}) +([ap])m?",
    re.I,
)
_AROUND_SEPARATOR = re.compile(r" *([-/]) *| {2,}")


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
        # Excel believes that 1900 was a leap year.
        leap_day_in_wrong_year = (
            (self.month, self.day) == (2, 29)
            and self.year != 1900
            and (self.year % 4 or (self.year % 100 == 0 and self.year % 400))
        )
        return self.year >= 1900 and not leap_day_in_wrong_year


def _tidy(text: str) -> str:
    """Excel does not mind extra blanks: 1 - 2 and 5   Jan are dates too."""
    return _AROUND_SEPARATOR.sub(lambda match: match[1] or " ", text.strip(" "))


def parse_date(text: str, order: str) -> Calendar | None:
    """Read text as a date the way Excel does in a region that writes dates in `order`."""
    day_first = order == "dmy"
    if match := _TWO_NUMBERS.fullmatch(text):
        first, second = int(match[1]), int(match[2])
        day_month = (first, second) if day_first else (second, first)
        with_day = Calendar(day=day_month[0], month=day_month[1])
        if len(match[2]) < 4 and with_day.is_valid:
            return with_day
        if match[2] == "0":  # 1-0 stays text
            return None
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
    parts = match[1], match[2] or match[3], match[4]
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
    if "." in saved and not saved[-5:].startswith("."):
        return None  # 01.02.2003 is a date, 1.2.3 is a version number
    return parse_date(saved, order) if _THREE_NUMBERS.fullmatch(saved) else None


_SHORT_YEAR = re.compile(r"[a-z]-[0-9]{2}$")


def read_date(text: str, order: str) -> Reading | None:
    value = parse_date(_tidy(text), order)
    if not value or "." in text:  # 1.2.3 stays text, except in regions that write dates like that
        return None

    def shown_by(saved: str) -> bool:
        shown = _parse_shown_date(saved, order)
        if shown and shown.year and value.year and _SHORT_YEAR.search(saved):
            # Dec-00 is how Excel shows December 1900 as well as December 2000.
            return shown.year % 100 == value.year % 100 and replace(shown, year=value.year) == value
        return shown == value

    return Reading("date", None, shown_by)


def shows_serial(original: str, saved: str, order: str) -> bool:
    """Choosing the General format shows a date as days since 1900: MARCH1 becomes 36951."""
    value = parse_date(_tidy(original), order)
    if (
        not value
        or value.time
        or (value.year or 2000) < 1927
        or not re.fullmatch(r"[0-9]{5}", saved)
    ):
        return False
    shown = date.fromordinal(date(1899, 12, 30).toordinal() + int(saved))
    if value.year is None:  # Excel adds the year of opening, which we cannot know
        recent = 2000 <= shown.year <= date.today().year + 1
        return recent and (shown.day, shown.month) == (value.day, value.month)
    return shown == date(value.year, value.month, value.day or 1)


def looks_like_date(text: str) -> bool:
    """Could Excel read this as a date in any region?"""
    return len(text) <= MAX_CONVERTIBLE and date_key(text) is not None


def date_key(text: str) -> Reading | None:
    """Day/month order is not known while rows are being paired, so the key ignores it."""
    text = _tidy(text)
    patterns = (_TWO_NUMBERS, _NAME_FIRST, _DAY_NAME, _DAY_NAME_YEAR, _NAME_DAY_YEAR)
    if match := _THREE_NUMBERS.fullmatch(text):
        parts = [match[1], match[2] or match[3], match[4]]
        time = (int(match[5]), int(match[6])) if match[5] else ()
    elif match := next(filter(None, (p.fullmatch(text) for p in patterns)), None):
        parts, time = list(match.groups()), ()
    else:
        return None
    numbers = sorted(_MONTH_NUMBER.get(p.lower()) or int(p) % 100 for p in parts)
    return Reading("date", ("date", *numbers, *time), lambda saved: False)


_WITHOUT_HOUR = re.compile(r"([0-9]{2}):([0-9]{2}\.[0-9])")
_MINUTES_SECONDS = re.compile(r"([0-9]{1,2}):([0-9]{1,2}\.[0-9]+)")


def read_time(text: str) -> Reading | None:
    if short := _MINUTES_SECONDS.fullmatch(text):
        seconds = int(short[1]) * 60 + Decimal(short[2])
        return Reading(
            "time", _SHORT_TIME_KEY, lambda saved: saved != text and _is_short(saved, seconds)
        )
    value = _clock(text.strip(" "))
    if not value:
        return _read_overflowing_time(text.strip(" "))

    def shown_by(saved: str) -> bool:
        # With fractions of a second Excel shows mm:ss.0 and drops the hour.
        if value[3] and _WITHOUT_HOUR.fullmatch(saved):
            return _is_short(saved, value[1] * 60 + value[2] + value[3])
        return saved == saved.strip() and _clock(saved) == value

    key = _SHORT_TIME_KEY if value[3] else ("time", *value)
    return Reading("time", key, shown_by)


# 56:49.98 is saved as 56:50.0, so neither the hour nor the minutes can be part of the key.
_SHORT_TIME_KEY = ("time", None)


def _is_short(saved: str, seconds: Decimal) -> bool:
    """Is this how Excel shows a time with fractions: mm:ss.0? It rounds .85 up or down."""
    shown = _WITHOUT_HOUR.fullmatch(saved)
    if not shown:
        return False
    off = abs(int(shown[1]) * 60 + Decimal(shown[2]) - seconds) % 3600
    return min(off, 3600 - off) <= Decimal("0.05")


def _read_overflowing_time(text: str) -> Reading | None:
    """3:60 is four hours to Excel, shown as a part of a day: 0.166666667."""
    match = _CLOCK.fullmatch(text)
    if not match or not match[1] or match[4] or match[5] or int(match[1]) > 23:
        return None
    hours, minutes, seconds = int(match[1]), int(match[2]), int(match[3] or 0)
    if (minutes > 59) == (seconds > 59):  # both at once is text
        return None
    day = to_excel_precision(str(Decimal(hours * 3600 + minutes * 60 + seconds) / 86400))
    return None if day is None else number_reading(day, text, "time")


def _clock(text: str) -> tuple[int, int, int, Decimal, str] | None:
    match = _CLOCK.fullmatch(text)
    if not match:
        return None
    hour = int(match[1] or match[6] or match[8])
    minute, second = int(match[2] or match[7] or 0), int(match[3] or 0)
    half = (match[5] or match[9] or "").upper()
    if minute > 59 or second > 59 or (half and hour > 12):
        return None
    if half:
        hour = hour or 12  # 0:30 am is another way to write 12:30 AM
    return hour, minute, second, Decimal(match[4] or 0), half
