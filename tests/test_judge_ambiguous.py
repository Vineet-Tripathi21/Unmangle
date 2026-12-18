"""Inputs with more than one reading. Unmangle must ask instead of guessing."""

from helpers import fix, states

from unmangle.repair import State


def test_ids_that_excel_made_identical_are_not_guessed_after_sorting():
    original = "id,n\n123456789012,a\n999999000001,x\n999999000002,x\n"
    result = fix(original, "id,n\n9.99999E+11,x\n9.99999E+11,x\n1.23457E+11,a\n")
    assert states(result)[2, "id"] is State.CHECK
    assert states(result)[3, "id"] is State.CHECK
    assert result.rows[3] == ["123456789012", "a"]
    assert "999999000001, 999999000002" in result.decisions[0].reason


def test_ids_that_excel_made_identical_are_safe_in_an_unsorted_file():
    original = "id,n\n123456789012,a\n999999000001,x\n999999000002,x\n"
    result = fix(original, "id,n\n1.23457E+11,a\n9.99999E+11,x\n9.99999E+11,x\n")
    assert result.data == original.encode()


def test_position_is_not_trusted_when_nothing_confirms_it():
    result = fix("id\n999999000001\n999999000002\n", "id\n9.99999E+11\n9.99999E+11\n")
    assert "paired by position" in result.warnings[0]
    assert result.needs_review


def test_day_month_and_month_day_in_one_file():
    original = "id,d\na,1-2\nb,3-4\n"
    edited = "id,d\na,01-Feb\nb,4-Mar\n"
    assert set(states(fix(original, edited)).values()) == {State.CHECK}
    assert fix(original, edited, dates="dmy").rows[1:] == [["a", "1-2"], ["b", "4-Mar"]]


def test_repeated_column_names_pair_in_order():
    assert fix("v,v\n007,1.0\n", "v,v\n7,1\n").rows[1] == ["007", "1.0"]


def test_repeated_column_name_with_one_deleted_is_reported():
    result = fix("id,v,v\na,007,008\nb,1,2\n", "id,v\na,8\nb,2\n")
    assert result.rows[1] == ["a", "8"]
    assert "cannot be paired" in result.warnings[0]
    assert result.needs_review


def test_identical_rows():
    result = fix("id,n\n007,x\n007,x\n007,x\n", "id,n\n7,x\n7,x\n")
    assert result.rows[1:] == [["007", "x"], ["007", "x"]]
    assert not result.needs_review


def test_one_column_has_no_delimiter_to_detect():
    assert fix("id\n007\n008\n", "id\r\n7\r\n8\r\n").data == b"id\n007\n008\n"


def test_formula_result_that_cannot_be_verified():
    result = fix("id,f\na,=SUM(B1:B9)\nb,x\n", "id,f\na,45\nb,x\n")
    assert states(result) == {(2, "f"): State.CHECK}
    assert result.rows[1] == ["a", "45"]


def test_the_same_file_twice(run):
    status, out, _ = run({"a.csv": "id,n\n007,Mar-01\n"}, "a.csv", "a.csv")
    assert status == 0
    assert "Nothing to fix" in out
