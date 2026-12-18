"""Inputs that are large in every direction. The limits are generous so that slow machines pass,
and tight enough that anything quadratic fails."""

import time
from contextlib import contextmanager

import pytest
from helpers import fix

from unmangle.excel import explain
from unmangle.repair import State


@contextmanager
def within(seconds):
    start = time.perf_counter()
    yield
    assert time.perf_counter() - start < seconds


def table(rows):
    return "id,city,v\n" + "".join(",".join(row) + "\n" for row in rows)


def test_100_000_rows_sorted_and_damaged():
    numbers = range(100_000)
    original = table([f"{i:07}", f"c{i % 9}", "true"] for i in numbers)
    with within(90):
        result = fix(original, table([str(i), f"c{i % 9}", "TRUE"] for i in reversed(numbers)))
    assert result.rows[1:] == [[f"{i:07}", f"c{i % 9}", "true"] for i in reversed(numbers)]


def test_20_000_rows_that_excel_made_identical():
    original = table([str(123456000000 + i), "x", "y"] for i in range(20_000))
    with within(60):
        result = fix(original, table(["1.23456E+11", "x", "y"] for _ in range(19_999)))
    assert result.count(State.CHECK) == 19_999
    assert result.count(State.RESTORED) == 0


def test_20_000_edited_rows_without_a_key():
    original = table([f"a{i // 2}", f"b{i % 7}", "0" + str(i % 50)] for i in range(20_000))
    with within(60):
        fix(original, table([f"a{i // 2}", "edited", str(i % 50)] for i in range(19_999, 0, -1)))


def test_10_000_columns():
    header = ",".join(f"c{i}" for i in range(10_000))
    original = f"{header}\n{','.join(['007'] * 10_000)}\n"
    with within(30):
        edited = f"{header}\n{','.join(['7'] * 10_000)}\n"
        assert fix(original, edited).data == original.encode()


def test_10_megabyte_cells():
    original = f"id,n\n007,{'x' * 10_000_000}\n008,{'9' * 10_000_000}\n"
    with within(30):
        assert fix(original, original.replace("00", "", 2)).data == original.encode()


def test_very_long_number_is_text_not_a_calculation():
    with within(1):
        assert explain("9" * 5_000_000, "1E+300") is None


FORMS = ["{}", "₹{}", "-${}", "{}%", "({})", "+{}", "={}*2", "{}.5", "1.{}%"]


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("digits", [15, 16, 20, 21, 28, 29, 40, 254, 255, 256, 400])
def test_numbers_of_any_length_do_not_crash(form, digits):
    for number in ("9" * digits, ",".join(["999"] * (digits // 3))):
        original = form.format(number)
        result = fix(f'id,n\n01,"{original}"\n', 'id,n\n1,"5"\n')
        assert result.rows[1][0] == "01"
        assert result.rows[1][1] == "5"
