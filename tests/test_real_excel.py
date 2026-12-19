"""Ground truth: files that a real Excel 2021 (region en-IN) opened and saved.

The expected side of every test here was written by Excel, not by Unmangle.
"""

import csv
import io
import json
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
    ("hunted.csv", "hunted.utf8.csv"),
    ("hunted.csv", "hunted.ansi.csv"),
    ("hunted.csv", "hunted.utf8.twice.csv"),
]

# Excel did change these, and Unmangle does not claim to know why. See "Not handled" in the README.
NOT_HANDLED = {
    "2024-02-01 24:00",
    "1E-308",
    "1:30.",
    "1:30.5 pm",
    "12 3/100",
    "0 99/100",
    "1 33/100",
}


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
    (changed,) = {saved for original, saved in first_saves() if original == value}
    assert changed != value
    assert explain(value, changed, "dmy") is None


def first_saves() -> list[tuple[str, str]]:
    pairs = []
    for name in ("values_bom", "hunted"):
        original, saved = read(f"{name}.csv"), read(f"{name}.utf8.csv")
        pairs += [(value, saved[case]) for case, value in original.items()]
    return pairs


def all_saves() -> dict[str, set[str]]:
    """Every original value with everything real Excel turned it into."""
    saves = {}
    for source, saved_name in SAVES:
        original, saved = read(source), read(saved_name)
        for case, value in original.items():
            saves.setdefault(value, set()).add(saved[case])
    return saves


# Spellings of one value, which Excel happens to keep apart.
SAME_MEANING = [
    {"$5", "$ 5"},
    {"£5", "£ 5"},
    {"-$5", "$-5"},
    {"0:0", "0:00", "00:00", "0:0:0", "00:00:00"},
    {"2024-1-5", "05-Jan-24", "5-Jan-24", "5 Jan, 2024", "05-01-2024"},
    {"1-2-3", "1/2/3", "1.2.2003", "01.02.2003"},
    {"1-1-1", "1/1/1", "1Jan1", "1Jan01", "01-Jan-01", "01-01-2001"},
    {"1 January 2024", "1.1.2024"},
    {"29/2/2000", "29-Feb-00"},
    {"29/2/2024", "29-Feb-2024", "29-Feb-24", "29-02-2024"},
    {
        "29/2/1900",
        "29-2-1900",
        "29-Feb-1900",
        "29 Feb 1900",
        "1900-02-29",
        "29-Feb-00",
        "29-02-1900",
    },
    {"1 1/2 ", "1  1/2"},
    {"1:30.55", "01:30.5"},  # Excel rounds halves up or down
]


def same_number(a: str, b: str) -> bool:
    try:
        return f"{float(a):.2E}" == f"{float(b):.2E}"
    except ValueError:
        return False


def test_no_value_is_blamed_for_the_damage_of_another():
    """Over 500,000 pairs: an original must not explain what Excel made of another value."""
    saves = all_saves()
    wrong = []
    for original, real in saves.items():
        for saved in set().union(*saves.values()) - real - {original}:
            explanation = explain(original, saved, "dmy")
            if not explanation or not explanation.certain or saved.startswith("#"):
                continue
            if any({original, saved} <= group for group in SAME_MEANING):
                continue
            if not any(same_number(saved, own) for own in real):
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


@pytest.mark.parametrize("saved", ["utf8", "ansi", "utf8.twice"])
@pytest.mark.parametrize(("name", "changed"), [("random", 3800), ("random_hard", 4000)])
def test_12000_random_values_come_back_byte_for_byte(name, changed, saved):
    """tools/make_random.py drew the values, 6,000 in each file."""
    result = repair(table(f"{name}.csv"), table(f"{name}.{saved}.csv"))
    assert result.count(State.RESTORED) > changed
    assert result.count(State.RESTORED) == len(result.decisions)
    assert result.data == (FIXTURES / f"{name}.csv").read_bytes()


PLANS = json.loads((FIXTURES / "sheets/plans.json").read_text("utf-8"))


def without_tag(name: str):
    """The sheet as Unmangle gets it, and the original row number that each row's tag names."""
    rows = list(csv.reader(io.StringIO((FIXTURES / name).read_text("utf-8-sig"), newline="")))
    text = io.StringIO()
    csv.writer(text).writerows(row[:-1] for row in rows)
    tags = [int(row[-1].removeprefix("tag_").removesuffix("x")) + 1 for row in rows[1:]]
    return parse_table(text.getvalue().encode(), name), [0, *tags]


@pytest.mark.parametrize("plan", PLANS, ids=[f"sheet {plan['name']}" for plan in PLANS])
def test_random_sheets_sorted_and_edited_in_real_excel(plan):
    """Every cell must be right or reported. The right answer comes from the tags, not from us."""
    original, _ = without_tag(f"sheets/{plan['name']}.csv")
    edited, sources = without_tag(f"sheets/{plan['name']}.edited.csv")
    result = repair(original, edited)

    typed = {(e["row"] - 1, e["column"] - 1): e["value"] for e in plan["edits"]}
    asked = {(d.row, d.column) for d in result.decisions if d.state in (State.CHECK, State.LOST)}
    wrong = []
    for number, source in enumerate(sources):
        for column, got in enumerate(result.rows[number]):
            before, saved = original.rows[source][column], edited.rows[number][column]
            by_hand = typed.get((source, column), before) != before
            if (number + 1, column) in asked or got == (saved if by_hand else before):
                continue
            # A new ID can be shown just like the old one. The report says so: see the README.
            if (
                by_hand
                and "E+" in saved
                and any("type that change again" in n for n in result.notes)
            ):
                continue
            wrong.append((number + 1, original.header[column], before, saved, got))
    assert wrong == []
