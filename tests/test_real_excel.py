"""Ground truth: files that a real Excel 2021 (region en-IN) opened and saved.

The expected side of every test here was written by Excel, not by Unmangle.
"""

import csv
from pathlib import Path

import pytest

from unmangle.excel import decode_cp1252, explain, match_key

FIXTURES = Path(__file__).parent / "fixtures/real_excel"


def read(name: str) -> dict[str, str]:
    data = (FIXTURES / name).read_bytes()
    text = decode_cp1252(data) if ".ansi." in name else data.decode("utf-8-sig")
    return dict(csv.reader(text.splitlines(keepends=True)))


SAVES = [
    ("values.csv", "values.utf8.csv"),
    ("values.csv", "values.ansi.csv"),
    ("values_bom.csv", "values_bom.utf8.csv"),
    ("values_bom.csv", "values_bom.ansi.csv"),
    ("values_bom.csv", "values_bom.utf8.twice.csv"),
]

# Excel did change these, and Unmangle does not claim to know why. See "Not handled" in the README.
NOT_HANDLED = {"12:60", "-1:30", "=1=1", "0 1/2"}


def changed_cells():
    for source, saved_name in SAVES:
        original, saved = read(source), read(saved_name)
        assert original.keys() == saved.keys()
        for case, value in original.items():
            if value != saved[case] and value not in NOT_HANDLED:
                yield pytest.param(value, saved[case], id=f"{saved_name}:{case}")


@pytest.mark.parametrize(("original", "saved"), changed_cells())
def test_every_real_change_is_explained(original, saved):
    assert explain(original, saved, "dmy") is not None


@pytest.mark.parametrize(("original", "saved"), changed_cells())
def test_damaged_values_still_pair_with_their_original(original, saved):
    if not explain(original, saved, "dmy").certain:
        pytest.skip("the result of a function call says nothing about its formula")
    assert match_key(original) == match_key(saved)
