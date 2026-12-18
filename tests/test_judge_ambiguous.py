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


def test_damage_by_an_excel_in_another_language_is_questioned():
    """Constructed from how German Excel is known to behave, not recorded from one."""
    original = "id;a;b;c\nx;1.5;1,50;1234567890123\ny;2.50;3;1.2.3\n"
    result = fix(original, "id;a;b;c\nx;01. Mai;1,5;1,23457E+12\ny;Feb 50;3;01.02.2003\n")
    assert set(states(result).values()) == {State.CHECK}
    assert len(result.decisions) == 5


def test_words_next_to_numbers_are_not_mistaken_for_foreign_dates():
    result = fix("id,a\nx,1.5\ny,3-4\n", "id,a\nx,7 Mai\ny,about 12\n")
    assert set(states(result).values()) == {State.EDIT}


def test_swapped_arguments_are_noticed():
    original, edited = "id,g\n007,MARCH1\n008,x\n", "id,g\n7,Mar-01\n8,x\n"
    assert "right order" in fix(edited, original).warnings[0]
    assert not fix(original, edited).warnings


def test_dates_rewritten_year_first_are_not_taken_for_swapped_files():
    original = "id,d\na,2/13/2024\nb,1/2/2024\n"
    result = fix(original, "id,d\na,2024-02-13\nb,2024-01-02\n")
    assert result.data == original.encode()
    assert not result.needs_review


def test_sorted_file_without_column_names():
    result = fix("007,x\n003,y\n005,z\n", "3,y\n5,z\n7,x\n")
    assert result.rows == [["003", "y"], ["005", "z"], ["007", "x"]]
    assert "paired by position" in result.notes[0]
    assert {d.column_name for d in result.decisions} == {"column 1"}


def test_unsorted_file_without_column_names():
    assert fix("007,x\n003,y\n", "7,x\n3,y\n").data == b"007,x\n003,y\n"


def test_title_row_inserted_above_the_header():
    result = fix("id,n\n007,x\n008,y\n", "My list,\nid,n\n7,x\n8,y\n")
    assert result.rows == [["My list", ""], ["id", "n"], ["007", "x"], ["008", "y"]]
    assert result.rows_added == [1]


def test_header_deleted():
    assert fix("id,n\n007,x\n008,y\n", "7,x\n8,y\n").rows == [["007", "x"], ["008", "y"]]


def test_key_needs_column_names(rejects):
    files = {"a.csv": "007,x\n003,y\n", "b.csv": "3,y\n7,x\n"}
    rejects(files, "a.csv", "b.csv", "--key", "x", because="no column names")


def test_a_long_list_of_possible_originals_is_shortened():
    rows = "".join(f"99999900000{i},x\n" for i in range(5))
    result = fix(f"id,n\n{rows}1,a\n", "id,n\n1,a\n" + "9.99999E+11,x\n" * 5)
    assert result.decisions[0].reason.endswith("999999000001, 999999000002 or 2 more.")
