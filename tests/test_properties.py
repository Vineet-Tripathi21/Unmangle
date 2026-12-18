"""Promises that must hold for every input, tried on inputs nobody thought of.

Damage is simulated here with Python's own formatting, independently of Unmangle's Excel model.
"""

import calendar
import csv
import io

from helpers import fix
from hypothesis import given, settings
from hypothesis import strategies as st

from unmangle.csvfile import parse_table
from unmangle.errors import UnmangleError
from unmangle.excel import explain, match_key
from unmangle.numeric import read_number
from unmangle.repair import State

settings.register_profile("unmangle", deadline=None)
settings.load_profile("unmangle")


def to_csv(rows):
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue()


text = st.text(st.characters(exclude_categories=["Cs"], exclude_characters="\0"), max_size=12)
tricky = st.sampled_from(
    ["007", "7", "1E5", "1-2", "MARCH1", "Mar-01", "1.23457E+11", "true", "=1+1", "??", "", "₹5"]
)
tables = st.integers(1, 4).flatmap(
    lambda width: st.lists(
        st.lists(text | tricky, min_size=width, max_size=width), min_size=1, max_size=8
    )
)


@given(tables, tables)
def test_nothing_is_ever_invented(original, edited):
    try:
        result = fix(to_csv(original), to_csv(edited))
    except UnmangleError:
        return
    originals = {cell for row in original for cell in row} | {""}
    saved = parse_table(to_csv(edited).encode(), "edited").rows
    for row, saved_row in zip(result.rows, saved, strict=True):
        for column, cell in enumerate(row):
            kept = column < len(saved_row) and cell == saved_row[column]
            assert kept or cell in originals


@given(st.binary(max_size=300), st.binary(max_size=300))
def test_random_bytes_are_refused_politely_or_handled(original, edited):
    try:
        fix(original, edited)
    except UnmangleError as error:
        assert str(error)


@given(tables)
def test_comparing_a_file_with_itself_changes_nothing(rows):
    content = to_csv(rows).encode()
    try:
        result = fix(content, content)
    except UnmangleError:
        return
    assert result.data == content
    assert not result.decisions


def damage(number, zeros, long, month, day, year, flag):
    """One row before and after Excel (region en-IN)."""
    name = calendar.month_abbr[month]
    mantissa, exponent = f"{long:.5E}".split("E")
    original = [
        "0" * zeros + str(number),
        str(long),
        f"{year}-{month:02}-{day:02}",
        f"{name.upper()}{day}",
        flag,
    ]
    saved = [
        str(number),
        f"{mantissa.rstrip('0').rstrip('.')}E{exponent}",
        f"{day:02}-{month:02}-{year}",
        f"{name}-{day:02}",
        flag.upper(),
    ]
    return original, saved


damaged_rows = st.builds(
    damage,
    number=st.integers(1, 10**6),
    zeros=st.integers(1, 4),
    long=st.integers(10**11, 10**15 - 1),
    month=st.integers(1, 12),
    day=st.integers(1, 28),
    year=st.integers(1950, 2048),
    flag=st.sampled_from(["true", "false"]),
)
HEADER = ["id", "long", "date", "gene", "flag"]


@given(st.lists(damaged_rows, min_size=1, max_size=15, unique_by=lambda r: r[1][0]), st.randoms())
def test_damage_is_undone_and_edits_survive_in_any_row_order(pairs, random):
    original = [row for row, _ in pairs]
    random.shuffle(pairs)
    expected = [list(before) for before, _ in pairs]
    saved = [list(after) for _, after in pairs]
    edited = random.randrange(len(pairs))
    expected[edited][4] = saved[edited][4] = "edited by hand"
    result = fix(to_csv([HEADER, *original]), to_csv([HEADER, *saved]))
    assert result.rows[1:] == expected
    assert result.count(State.EDIT) == 1


words = st.text(st.sampled_from("abcdefghijklmnopqrstuvwxyz"), min_size=1)


@given(text | tricky, words)
def test_typing_a_word_is_always_an_edit(original, typed):
    explanation = explain(original, typed)
    # The result of =some_function() could be any text, so that one becomes a question.
    assert explanation is None or not explanation.certain


@given(text | tricky, text | tricky, st.sampled_from(["dmy", "mdy", "ymd"]))
def test_whatever_is_explained_can_also_be_paired(original, saved, order):
    explanation = explain(original, saved, order)
    if explanation and explanation.certain and explanation.rule != "date-serial":
        assert match_key(original) == match_key(saved)


@given(st.integers(0, 10**11 - 1), st.integers(0, 3))
def test_the_shortcut_for_plain_integers_changes_no_key(number, zeros):
    text = ("0" * zeros + str(number))[:11]
    assert match_key(text) == read_number(text).key


numberlike = st.text(st.sampled_from("0123456789" * 3 + ".,%₹$()+-=*/^Ee: "), max_size=80)


@given(numberlike, numberlike, st.sampled_from(["dmy", "mdy", "ymd"]))
def test_nothing_that_looks_like_a_number_can_crash_it(original, saved, order):
    explain(original, saved, order)
    match_key(original)
