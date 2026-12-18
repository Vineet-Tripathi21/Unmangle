"""Inputs with nothing in them."""

import pytest
from helpers import fix

GOOD = "id,n\n007,x\n"


@pytest.mark.parametrize("nothing", ["", "\n\n", "   ", b"\xef\xbb\xbf", b"\xff\xfe"])
def test_empty_file_is_refused(rejects, nothing):
    rejects({"a.csv": nothing, "b.csv": GOOD}, "a.csv", "b.csv", because="a.csv is empty")
    rejects({"a.csv": GOOD, "b.csv": nothing}, "a.csv", "b.csv", because="b.csv is empty")


def test_header_only(run):
    status, out, _ = run({"a.csv": "id,n\n", "b.csv": "id,n\r\n"}, "a.csv", "b.csv")
    assert status == 0
    assert "Nothing to fix" in out


def test_every_row_deleted():
    result = fix(GOOD, "id,n\n")
    assert result.rows_deleted == [2]
    assert result.data == b"id,n\n"


def test_blank_lines_and_empty_cells():
    original = "id,n\n007,\n\n008,y\n"
    assert fix(original, "id,n\r\n7,\r\n,\r\n8,y\r\n").data == original.encode()


def test_cell_cleared_by_a_person_stays_empty():
    assert fix("id,n\n007,x\n008,y\n", "id,n\n7,\n8,y\n").rows[1] == ["007", ""]


def test_empty_column_names():
    assert fix("id,,\n007,1.0,x\n", "id,,\n7,1,x\n").rows[1] == ["007", "1.0", "x"]
