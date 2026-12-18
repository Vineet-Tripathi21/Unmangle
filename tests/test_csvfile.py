"""The output must look like the original file, not like Excel's."""

import pytest
from helpers import fix

from unmangle.csvfile import parse_table, write_atomically
from unmangle.errors import UnmangleError

ROWS = "id{d}note{n}007{d}a{n}008{d}b{n}"
ENCODINGS = [
    ("utf-8", b""),
    ("utf-8", b"\xef\xbb\xbf"),
    ("utf-16-le", b"\xff\xfe"),
    ("utf-16-be", b"\xfe\xff"),
]


@pytest.mark.parametrize("delimiter", [",", ";", "\t", "|"])
@pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize(("encoding", "bom"), ENCODINGS)
def test_format_of_the_original_is_kept(delimiter, newline, encoding, bom):
    original = bom + ROWS.format(d=delimiter, n=newline).encode(encoding)
    assert fix(original, "id,note\r\n7,a\r\n8,b\r\n").data == original


@pytest.mark.parametrize(
    "original",
    [
        'id,note\n"007","a"\n008,b\n',  # quotes that were not needed
        '"id","note"\n"007","a"\n"008","b"\n',
        "id,note\n007,a\n008,b",  # no newline at the end
    ],
)
def test_quoting_and_last_line_are_kept(original):
    assert fix(original, "id,note\r\n7,a\r\n8,b\r\n").data == original.encode()


def test_edited_row_follows_a_fully_quoted_style():
    result = fix('"id","n"\n"007","a"\n"008","b"\n', "id,n\n7,a\n8,c\n")
    assert result.data == b'"id","n"\n"007","a"\n"008","c"\n'


def test_old_windows_encoding_survives_including_undefined_bytes():
    original = b"id,n\n007,caf\xe9 \x81\n"
    assert fix(original, "id,n\n7,café \x81\n").data == original


def test_quotes_commas_and_newlines_inside_cells():
    original = 'id,n\n007,"a ""b"", c"\n008,"two\nlines"\n'
    assert fix(original, original.replace("00", "")).data == original.encode()


def test_failed_write_leaves_the_old_file_and_no_rubbish(tmp_path, monkeypatch):
    target = tmp_path / "out.csv"
    target.write_text("old")

    def fail(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(UnmangleError, match="No space left"):
        write_atomically(target, b"new")
    assert [p.name for p in tmp_path.iterdir()] == ["out.csv"]
    assert target.read_text() == "old"


def test_delimiter_is_not_fooled_by_commas_inside_cells():
    table = parse_table(b"id;price;note\n1;2,50;a, b\n2;3,50;c\n", "t")
    assert table.header == ["id", "price", "note"]
