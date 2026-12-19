import pytest
from helpers import fix, states

from unmangle.errors import UnmangleError
from unmangle.repair import State

ORIGINAL = """\
id,name,city,code
00123,Asha,Delhi,MARCH1
00456,Ravi,Pune,1-2
00789,Meera,Delhi,A7
"""
DAMAGED = """\
id,name,city,code\r
123,Asha,Delhi,Mar-01\r
456,Ravi,Pune,01-Feb\r
789,Meera,Delhi,A7\r
"""


def test_damage_only_gives_back_the_original_bytes():
    assert fix(ORIGINAL, DAMAGED).data == ORIGINAL.encode()


def test_edits_survive_next_to_damage():
    result = fix(ORIGINAL, DAMAGED.replace("Ravi,Pune", "Ravi,Nagpur"))
    assert result.data == ORIGINAL.replace("Ravi,Pune", "Ravi,Nagpur").encode()
    assert states(result)[3, "city"] is State.EDIT


def test_sorted_rows_keep_their_new_order():
    edited = "id,name,city,code\n789,Meera,Delhi,A7\n123,Asha,Delhi,Mar-01\n456,Ravi,Pune,01-Feb\n"
    result = fix(ORIGINAL, edited)
    assert result.reordered
    assert [row[0] for row in result.rows[1:]] == ["00789", "00123", "00456"]


def test_sorted_and_edited_rows_are_matched_by_a_damaged_key():
    result = fix("code,n\nMARCH1,a\nSEPT2,b\n", "code,n\nSep-02,b\nMar-01,changed\n")
    assert result.rows[1:] == [["SEPT2", "b"], ["MARCH1", "changed"]]


def test_deleted_rows_stay_deleted():
    result = fix(ORIGINAL, DAMAGED.replace("456,Ravi,Pune,01-Feb\r\n", ""))
    assert result.rows_deleted == [3]
    assert [row[0] for row in result.rows] == ["id", "00123", "00789"]


def test_added_rows_are_kept_and_their_damage_is_flagged():
    result = fix(ORIGINAL, DAMAGED + "999,Zoya,1.23457E+11,Mar-05\r\n")
    assert result.rows_added == [5]
    assert result.rows[-1] == ["999", "Zoya", "1.23457E+11", "Mar-05"]
    assert states(result)[5, "id"] is State.CHECK
    assert states(result)[5, "city"] is State.LOST
    assert states(result)[5, "code"] is State.CHECK


def test_columns_moved_added_and_removed():
    edited = "code,new,id,name\nMar-01,x,123,Asha\n01-Feb,y,456,Ravi\nA7,z,789,Meera\n"
    result = fix(ORIGINAL, edited)
    assert result.columns_added == ["new"]
    assert result.columns_deleted == ["city"]
    assert result.rows[1] == ["MARCH1", "x", "00123", "Asha"]


def test_renamed_column_is_still_repaired():
    result = fix(ORIGINAL, DAMAGED.replace("id,name", "roll,name"))
    assert result.rows[0][0] == "roll"
    assert result.rows[1][0] == "00123"


def test_damaged_header_is_restored():
    assert fix("item,1-2\na,5\nb,6\n", "item,01-Feb\na,5\nb,6\n").rows[0] == ["item", "1-2"]


def test_table_without_any_unique_column():
    original = "a,b,c\n01,x,red\n01,y,red\n02,x,red\n02,y,blue\n"
    result = fix(original, "a,b,c\n2,y,blue\n1,x,red\n2,x,green\n1,y,red\n")
    rows = ["02,y,blue", "01,x,red", "02,x,green", "01,y,red"]
    assert result.rows[1:] == [row.split(",") for row in rows]


def test_region_is_inferred_from_the_dates_themselves():
    us = fix("id,d\na,1-2\nb,2024-02-01\n", "id,d\na,2-Jan\nb,2/1/2024\n")
    assert us.date_order == "month-day"
    assert us.rows[1:] == [["a", "1-2"], ["b", "2024-02-01"]]


def test_dates_option_overrides_the_inference():
    result = fix("id,d\na,1-2\n", "id,d\na,2-Jan\n", dates="dmy")
    assert result.rows[1] == ["a", "2-Jan"]
    assert states(result) == {(2, "d"): State.CHECK}


def test_key_option():
    original = "x,id\n1,007\n2,008\n"
    result = fix(original, "x,id\n9,8\n8,7\n", key="id")
    assert result.rows[1:] == [["9", "008"], ["8", "007"]]
    with pytest.raises(UnmangleError, match="no column named 'nope'"):
        fix(original, original, key="nope")


def test_edits_the_original_encoding_cannot_hold_switch_to_utf8():
    result = fix("id,n\n01,José\n02,Ana\n".encode("cp1252"), "id,n\n1,José\n2,अना\n")
    assert result.data == "\ufeffid,n\n01,José\n02,अना\n".encode()
    assert "UTF-8" in result.notes[0]


def test_rows_beyond_excels_limit_are_reported(monkeypatch):
    monkeypatch.setattr("unmangle.repair.EXCEL_MAX_ROWS", 3)
    result = fix(ORIGINAL, "".join(DAMAGED.splitlines(keepends=True)[:3]))
    assert "last 1 rows" in result.warnings[0]
    assert result.needs_review


def test_text_cut_by_a_person_is_an_edit_even_in_a_very_long_cell():
    long = "x" * 40_000
    result = fix(f"id,n\n1,{long}\n", f"id,n\n1,{long[:100]}\n")
    assert states(result) == {(2, "n"): State.EDIT}


def test_blank_ids_are_not_a_key():
    original = "id,a,b,c\n,p,q,r\n,s,t,u\n"
    assert fix(original, "id,a,b,c\n,s,t,new\n,p,q,r\n").rows_deleted == []


def test_an_unchanged_file_order_is_not_called_sorted():
    assert not fix(ORIGINAL, DAMAGED).reordered


def test_a_row_replaced_in_place_is_paired_by_position():
    result = fix("id,n\n01,a\n02,b\n03,c\n", "id,n\n1,a\n9,z\n3,c\n")
    assert result.rows_added == []
    assert result.rows_paired == 3


def test_empty_cells_at_the_end_are_dropped_only_if_excel_added_them():
    assert fix("id,n,m\n01,x,\n02,y\n", "id,n,m\n1,x,\n2,y,\n").data == (b"id,n,m\n01,x,\n02,y\n")


def test_a_column_with_repeated_values_is_not_used_as_the_key():
    original = "team,id,n\nred,01,a\nred,02,b\nblue,03,c\n"
    result = fix(original, "team,id,n\nblue,2,new\nred,1,a\nred,3,other\n")
    assert [row[1] for row in result.rows[1:]] == ["02", "01", "03"]


def test_question_marks_are_normal_where_the_original_has_them():
    result = fix("id,n\n1,what??\n2,b\n", "id,n\n1,what??\n2,b\n3,why??\n")
    assert not result.decisions
    result = fix("id,n\n1,a\n2,b\n", "id,n\n1,a\n2,b\n3,????\n")
    assert states(result) == {(4, "n"): State.LOST}


def test_dates_are_normal_where_the_original_has_them():
    result = fix("id,d\n1,05-Mar-24\n2,b\n", "id,d\n1,05-Mar-24\n2,b\n3,06-Mar-24\n")
    assert not result.decisions


DATED = "id,day,ok\n01,2024-02-01,true\n02,2024-02-11,false\n03,2024-02-21,true\n"


@pytest.mark.parametrize("typed", ["05-03-2024", "3/5/2024", "05.03.2024", "05-03-2024 10:30"])
def test_a_newly_typed_date_that_excel_rewrote_is_questioned(typed):
    """Typing 2024-03-05 gives 05-03-2024: kept, but never as if nothing had happened."""
    result = fix(DATED, f"id,day,ok\n1,01-02-2024,TRUE\n2,{typed},FALSE\n3,21-02-2024,TRUE\n")
    assert states(result)[3, "day"] is State.CHECK
    assert result.rows[2][1] == typed
    edited = "id,day,ok\n1,01-02-2024,TRUE\n2,11-02-2024,FALSE\n3,21-02-2024,TRUE\n"
    assert states(fix(DATED, edited + f"4,{typed},x\n"))[5, "day"] is State.CHECK


def test_a_changed_flag_in_capitals_is_questioned():
    edited = "id,day,ok\n1,01-02-2024,FALSE\n2,11-02-2024,FALSE\n3,21-02-2024,TRUE\n"
    assert states(fix(DATED, edited))[2, "ok"] is State.CHECK


def test_a_new_date_in_the_style_of_the_column_is_an_ordinary_edit():
    original = "id,day\n01,01-02-2024\n02,11-02-2024\n"
    result = fix(original, "id,day\n1,05-02-2024\n2,11-02-2024\n")
    assert states(result)[2, "day"] is State.EDIT


def test_columns_that_mix_styles_raise_no_questions():
    original = "id,day,ok\n01,2024-02-01,true\n02,11/02/2024,TRUE\n"
    result = fix(original, "id,day,ok\n1,05-03-2024,FALSE\n2,11-02-2024,TRUE\n")
    assert states(result)[2, "day"] is State.EDIT
    assert states(result)[2, "ok"] is State.EDIT


def test_long_numbers_come_with_a_word_about_hidden_edits():
    """123456999999 typed over 123456789012 is saved as 1.23457E+11 too: nobody can tell."""
    result = fix("id,n\n123456789012,a\n998877665544,b\n", "id,n\n1.23457E+11,a\n9.98878E+11,b\n")
    assert result.rows[1][0] == "123456789012"
    assert not result.needs_review
    assert any(
        "2 long numbers" in note and "type that change again" in note for note in result.notes
    )
    assert fix("id,n\n01,a\n02,b\n", "id,n\n1,a\n2,b\n").notes == []


def test_a_whole_column_changed_for_no_known_reason_is_reported():
    names = [f"n{i}" for i in range(10)]
    original = "name,v\n" + "".join(f"{n},a{i}\n" for i, n in enumerate(names))
    every, few = (
        "name,v\n" + "".join(f"{n},{'b' if i < count else 'a'}{i}\n" for i, n in enumerate(names))
        for count in (10, 4)
    )
    assert "Nearly every value in column 'v'" in fix(original, every).warnings[0]
    assert fix(original, few).warnings == []
