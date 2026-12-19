"""One line per claim about Excel.

The RESTORED pairs were seen in real Excel, see test_real_excel.py. The KEPT pairs are near
misses: the value changed in a way that Excel does not cause.
"""

import calendar

import pytest

from unmangle.excel import explain

RESTORED = [
    ("leading-zeros", "00123", "123"),
    ("leading-zeros", "09876543210", "9876543210"),
    ("leading-zeros", "007.50", "7.5"),
    ("leading-zeros", " 00123", "123"),
    ("leading-zeros", "00123", "123.00"),  # then formatted as a number
    ("long-number", "123456789012", "1.23457E+11"),
    ("long-number", "4111111111111111", "4.11111E+15"),
    ("long-number", "4111111111111111", "4.11E+15"),  # saved twice
    ("long-number", "4111111111111111", "4111111111111110"),  # then formatted as a number
    ("long-number", "+919876543210", "9.19877E+11"),
    ("long-number", "99999999999.5", "1E+11"),
    ("e-notation", "1E5", "1.00E+05"),
    ("e-notation", "2310009E13", "2.31E+19"),
    ("number-format", "2.50", "2.5"),
    ("number-format", "0.1234567890123456789", "0.123456789"),
    ("number-format", "(5)", "-5"),
    ("plus-sign", "+5", "5"),
    ("thousands", "1,234.5", "1,234.50"),
    ("thousands", "1000,000", "10,00,000"),
    ("percent", "0.125%", "0.13%"),
    ("currency", "₹500", "₹ 500"),
    ("currency", "₹500", "? 500"),
    ("boolean", "true", "TRUE"),
    ("date", "MARCH1", "Mar-01"),
    ("date", "SEPT2", "Sep-02"),
    ("date", "1-2", "01-Feb"),
    ("date", "31-1", "31-Jan"),
    ("date", "30-4", "30-Apr"),
    ("date", "1/1/49", "01-01-2049"),
    ("date", "1/1/50", "01-01-1950"),
    ("date-serial", "1-2", "46054"),
    ("time", "0:30 am", "12:30 AM"),
    ("currency", "-₹500", "₹ -500"),
    ("thousands", "(1,234.5)", "-1,234.50"),
    ("date", "12-13", "Dec-13"),
    ("date", "2024-02-01", "01-02-2024"),
    ("date", "2024-02-01 10:30:45", "01-02-2024 10:30"),
    ("date-serial", "MARCH1", "36951"),
    ("time", "1:2:3", "01:02:03"),
    ("time", "12:30:45.5", "30:45.5"),
    ("formula", "=1+1", "2"),
    ("formula", "+1-999-9999999", "-10000997"),
    ("formula", "=1/0", "#DIV/0!"),
    ("formula", "-foo", "#NAME?"),
    ("formula", '="00123"', "00123"),
    ("time", "5 PM", "5:00 PM"),
    ("time", "0 a", "12:00 AM"),
    ("time", "2:", "02:00"),
    ("time", "3:60", "0.166666667"),  # four hours, as a part of a day
    ("time", "61:30.5", "01:30.5"),
    ("time", "22:26.85", "22:26.8"),  # rounded down, unlike most halves
    ("time", "56:49.98", "56:50.0"),
    ("time", "32:61.39", "33:01.4"),
    ("date", "30   Dec 1904", "30-Dec-04"),
    ("date", "1 - 2", "01-Feb"),
    ("date", "12May24", "12-May-24"),
    ("date", "12/1900", "Dec-00"),
    ("percent", "1,000%", "1000%"),
    ("percent", "(5%)", "-5%"),
    ("percent", "%5.5", "5.50%"),
    ("thousands", "1,0000", "10,000"),
    ("currency", "5.5€", "5.50 €"),
    ("fraction", "0 3/4", " 3/4"),
    ("fraction", "0 10/16", "  5/8 "),
    ("fraction", "0 5/4", "1 1/4"),
    ("mojibake", "José", "JosÃ©"),
    ("lost-characters", "नमस्ते", "??????"),
    ("lost-characters", "😀", "??"),
]

KEPT = [
    ("00123", "124"),
    ("00123", "0123"),
    ("4111111111111111", "5.5E+15"),
    ("4111111111111111", "4.12E+15"),
    ("123456789012", "123456789013"),
    ("MARCH1", "Apr-01"),
    ("MARCH1", "Mar-02"),
    ("MARCH1", "36952"),
    ("1-2", "02-Jan"),  # wrong way round for a day-month region
    ("2024-02-01", "02-01-2024"),
    ("José", "Jose"),
    ("नमस्ते", "?????"),  # one question mark too few
    ("true", "yes"),
    ("true", "FALSE"),
    ("2.50", "2.6"),
    ("2.50", "2.500"),
    ("5", "5.00"),  # Excel leaves 5 alone, so a person chose this format
    ("1,000", "1000"),
    ("=1+1", "3"),
    ("₹500", "₹ 501"),
    ("₹500", "€ 500"),
    ("10%", "0.1"),
    ("12:30", "12:31"),
    ("31-4", "31-Apr"),  # no such day, so Excel leaves 31-4 alone
    ("29/2/2023", "29-02-2023"),
    ("13:00 pm", "1:00 PM"),
    ("5 PM", "6:00 PM"),
    ("5PM", "5:00 PM"),  # without the blank Excel leaves it alone
    ("12:00AM", "12:00 AM"),
    ("24:60", "1.041666667"),
    ("22:26.85", "22:27.0"),
    ("12:30:45.5", "00:00.0"),
    ("12/1900", "Dec-01"),
    ("1,00", "100"),
    ("0,100", "100"),
    ("1,000%", "1000.00%"),
    ("€5", "5 €"),
    ("5£", "5 £"),
    ("0 3/4", " 1/4"),
    ("1 1/2", "1 2/4"),
    ("1 1/2", "1  1/2"),
    ("1-0", "Jan-00"),
    ("1-2", "32874"),  # 1 January 1990: the right kind of number, the wrong day
    ("1.2.3", "01-02-2003"),
    ("00123", ""),
    ("", "0"),
    ("abc", "ABC"),
    ("-foo", "foo"),
]


@pytest.mark.parametrize(("rule", "original", "saved"), RESTORED)
def test_excel_damage_is_recognised(rule, original, saved):
    explanation = explain(original, saved, "dmy")
    assert explanation is not None
    assert (explanation.rule, explanation.certain) == (rule, True)


@pytest.mark.parametrize(("original", "saved"), KEPT)
def test_human_edits_are_not_blamed_on_excel(original, saved):
    assert explain(original, saved, "dmy") is None


@pytest.mark.parametrize(
    ("original", "saved"),
    [("1-2", "2-Jan"), ("MARCH1", "1-Mar"), ("2024-02-01", "2/1/2024"), ("MARCH32", "Mar-32")],
)
def test_us_dates(original, saved):
    """Documented behaviour of US Excel; there was no US machine to verify it on."""
    assert explain(original, saved, "mdy").rule == "date"


def test_uncheckable_formula_is_never_certain():
    assert not explain("=SUM(1,2)", "3", "dmy").certain


def test_cell_cut_at_excels_limit():
    assert explain("x" * 40000, "x" * 32767).rule == "cell-limit"


@pytest.mark.parametrize("month", range(1, 13))
def test_the_last_day_of_every_month(month):
    last, name = calendar.monthrange(2024, month)[1], calendar.month_abbr[month]
    assert explain(f"{last}/{month}/2024", f"{last}-{month:02}-2024").rule == "date"
    assert explain(f"{last}-{month}", f"{last}-{name}").rule == "date"
    assert explain(f"{last + 1}/{month}/2024", f"{last + 1}-{month:02}-2024") is None


@pytest.mark.parametrize("year", [1900, 1904, 2000, 2023, 2024])
def test_leap_years(year):
    explained = explain(f"29/2/{year}", f"29-02-{year}") is not None
    assert explained == (calendar.isleap(year) or year == 1900)  # Excel gets 1900 wrong
