"""Inputs that are broken, or are not CSV at all: a clear refusal and no output file."""

import pytest
from helpers import fix

GOOD = "id,n\n007,x\n"


@pytest.mark.parametrize(
    ("content", "because"),
    [
        (b"PK\x03\x04rest of a workbook", "is an Excel workbook (.xlsx), not a CSV"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1", "is an old Excel workbook (.xls)"),
        (b"%PDF-1.7", "is a PDF"),
        (b"id,n\n1,\x00\x01\x02", "is not a text file"),
        ("id,n\n1,x\n".encode("utf-16-le"), "is not a text file"),  # UTF-16 without its mark
        (b"\xef\xbb\xbfid,n\n1,\xff\n", "byte 10 is not valid UTF-8"),
        (b"\xff\xfei\x00d", "is not valid UTF-16-LE"),
        ('id,n\n1,x\n2,"never closed\n3,y\n', "line 3: a quoted cell that starts here"),
        ('id,n\n1,"a"b"\n', "line 2: a quote"),
    ],
)
def test_broken_file_is_refused(rejects, content, because):
    rejects({"a.csv": GOOD, "b.csv": content}, "a.csv", "b.csv", because=because)
    rejects({"a.csv": content, "b.csv": GOOD}, "a.csv", "b.csv", because=because)


def test_two_unrelated_files(rejects):
    files = {"a.csv": GOOD, "b.csv": "x,y,z\n1,2,3\n"}
    rejects(files, "a.csv", "b.csv", because="no column in common")
    files = {"a.csv": "id,n\n1,a\n2,b\n", "b.csv": "id,n\n8,q\n9,r\n"}
    rejects(files, "a.csv", "b.csv", because="no row of the edited file resembles")


def test_rows_of_different_lengths():
    original = "id,n,m\n007,x\n008,y,z,extra\n"
    assert fix(original, "id,n,m,\r\n7,x,,\r\n8,y,z,extra\r\n").data == original.encode()


def test_mixed_line_endings():
    assert fix("id,n\r\n007,x\n008,y\r\n", "id,n\n7,x\n8,y\n").data == b"id,n\r\n007,x\n008,y\r\n"


@pytest.mark.parametrize("brackets", [100, 198, 250])
def test_a_cell_full_of_brackets_is_a_question_not_a_crash(run, brackets):
    files = {"a.csv": f"id,n\n01,={'(' * brackets}1\n02,b\n", "b.csv": "id,n\n1,7\n2,b\n"}
    status, out, _ = run(files, "a.csv", "b.csv")
    assert status == 1
    assert "1 item for you to check" in out
