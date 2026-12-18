"""Ground truth: files that a real Excel 2021 (region en-IN) opened and saved.

The expected side of every test here was written by Excel, not by Unmangle.
"""

import csv
import io
from pathlib import Path

import pytest

from unmangle.csvfile import parse_table
from unmangle.encoding import decode_cp1252
from unmangle.excel import explain, match_key
from unmangle.repair import State, repair

FIXTURES = Path(__file__).parent / "fixtures/real_excel"


def read(name: str) -> dict[str, str]:
    data = (FIXTURES / name).read_bytes()
    text = decode_cp1252(data) if ".ansi." in name else data.decode("utf-8-sig")
    return dict(csv.reader(io.StringIO(text, newline="")))


SAVES = [
    ("values.csv", "values.utf8.csv"),
    ("values.csv", "values.ansi.csv"),
    ("values_bom.csv", "values_bom.utf8.csv"),
    ("values_bom.csv", "values_bom.ansi.csv"),
    ("values_bom.csv", "values_bom.utf8.twice.csv"),
]

# Excel did change these, and Unmangle does not claim to know why. See "Not handled" in the README.
NOT_HANDLED = {"12:60", "1:2:60", "0 1/2", "2024-02-01 24:00", "1E-308"}


def changed_cells() -> list:
    cells = []
    for source, saved_name in SAVES:
        original, saved = read(source), read(saved_name)
        assert original.keys() == saved.keys()
        for case, value in original.items():
            if value != saved[case] and value not in NOT_HANDLED:
                cells.append(pytest.param(value, saved[case], id=f"{saved_name}:{case}"))
    return cells


@pytest.mark.parametrize(("original", "saved"), changed_cells())
def test_every_real_change_is_explained(original, saved):
    assert explain(original, saved, "dmy") is not None


@pytest.mark.parametrize(("original", "saved"), changed_cells())
def test_damaged_values_still_pair_with_their_original(original, saved):
    if not explain(original, saved, "dmy").certain:
        pytest.skip("the result of a function call says nothing about its formula")
    assert match_key(original) == match_key(saved)


@pytest.mark.parametrize("value", sorted(NOT_HANDLED))
def test_unexplained_changes_are_kept_not_guessed(value):
    original, saved = read("values_bom.csv"), read("values_bom.utf8.csv")
    case = next(case for case, v in original.items() if v == value)
    assert saved[case] != value
    assert explain(value, saved[case], "dmy") is None


def all_saves() -> dict[str, set[str]]:
    """Every original value with everything real Excel turned it into."""
    saves = {}
    for source, saved_name in SAVES:
        original, saved = read(source), read(saved_name)
        for case, value in original.items():
            saves.setdefault(value, set()).add(saved[case])
    return saves


# Two spellings of one value, which Excel happens to keep apart.
SAME_MEANING = [{"$5", "$ 5"}, {"2024-1-5", "05-Jan-24"}, {"5-Jan-24", "05-01-2024"}]


def same_number(a: str, b: str) -> bool:
    try:
        return f"{float(a):.2E}" == f"{float(b):.2E}"
    except ValueError:
        return False


def test_no_value_is_blamed_for_the_damage_of_another():
    """About 100,000 pairs: an original must not explain what Excel made of a different value."""
    saves = all_saves()
    wrong = []
    for original, real in saves.items():
        for saved in set().union(*saves.values()) - real - {original}:
            explanation = explain(original, saved, "dmy")
            if not explanation or not explanation.certain or saved.startswith("#"):
                continue
            if {original, saved} not in SAME_MEANING and not any(
                same_number(saved, own) for own in real
            ):
                wrong.append((original, saved))
    assert wrong == []


def table(name: str):
    return parse_table((FIXTURES / name).read_bytes(), name)


def test_a_column_reformatted_in_excel_comes_back_byte_for_byte():
    result = repair(table("students.csv"), table("students.reformatted.csv"))
    assert result.data == (FIXTURES / "students.csv").read_bytes()


def test_sorting_editing_deleting_and_adding_in_real_excel():
    """The steps are in tools/make_fixtures.ps1: sort by name, two edits, one row out, one in."""
    original = table("students.csv")
    result = repair(original, table("students.edited.csv"))
    edits = [(d.column_name, d.result) for d in result.decisions if d.state is State.EDIT]
    assert edits == [("city", "Kochi"), ("marks", "77")]

    by_id = {row[0]: row for row in original.rows[1:]}
    *students, added = result.rows[1:]
    assert len(students) == len(by_id) - 1
    for row in students:
        differing = [new for old, new in zip(by_id[row[0]], row, strict=True) if old != new]
        assert set(differing) <= {"Kochi", "77"}
    assert added[:4] == ["999", "Zara New", "9800000999", "9.999E+11"]
    assert result.count(State.LOST) == 1


@pytest.mark.parametrize("saved", ["random.utf8.csv", "random.ansi.csv", "random.utf8.twice.csv"])
def test_6000_random_values_come_back_byte_for_byte(saved):
    """tools/make_random.py chose the values and real Excel changed more than 3,800 of them."""
    result = repair(table("random.csv"), table(saved))
    assert result.count(State.RESTORED) > 3800
    assert result.count(State.RESTORED) == len(result.decisions)
    assert result.data == (FIXTURES / "random.csv").read_bytes()
