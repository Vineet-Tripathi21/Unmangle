"""Scores the obvious fixes and Unmangle on one file that real Excel damaged.

The file is examples/trap. tools/make_fixtures.ps1 made it: in Excel, the rows were sorted by
patient and three cells were edited. `INTENDED` repeats those steps without Excel's damage, so it is
what the person wanted. Everything the page claims about the trap is computed here.
"""

import json
from pathlib import Path

from unmangle.csvfile import Table, parse_table
from unmangle.excel import explain
from unmangle.repair import State, repair

FOLDER = Path(__file__).parent.parent / "examples/trap"

# (patient, column, what the person typed)
EDITS = [
    ("Meera Das", "dose_mg", "7.5"),
    ("Kabir Sen", "phone", "9811111111"),
    ("Omar Khan", "gene", "MARCH3"),
]

# Which of these did Excel do? Every answer was seen in real Excel (tests/test_web.py checks it).
QUIZ = [
    ("-5", "-5.00"),
    ("1234567890.55", "1234567891"),
    ("12-13", "Dec-13"),
    ("1.2.3", "01-02-2003"),
    ("1,000", "1000"),
    ("+1-999-9999999", "-10000997"),
]

Rows = list[list[str]]


def load(name: str) -> Table:
    return parse_table((FOLDER / name).read_bytes(), name)


def intended(original: Table) -> Rows:
    header, *rows = original.rows
    rows = sorted((list(row) for row in rows), key=lambda row: row[1])  # stable, like Excel's sort
    for patient, column, typed in EDITS:
        next(row for row in rows if row[1] == patient)[header.index(column)] = typed
    return rows


def paste_columns_back(original: Table, saved: Rows) -> Rows:
    """Copy every damaged column from the original file over the damaged one."""
    rows = original.rows[1:]
    damaged = {
        column
        for column in range(len(original.header))
        if any(row[column] not in {r[column] for r in rows} for row in saved)
    }
    return [
        [source[c] if c in damaged else cell for c, cell in enumerate(row)]
        for row, source in zip(saved, rows, strict=True)
    ]


def judge(cell: str, wanted: str, before: str, saved: str, *, asked: bool = False) -> str:
    """What became of one cell, compared with what the person wanted."""
    if asked:
        return "asked"
    if cell == wanted:
        return "kept" if wanted != before else "restored" if saved != wanted else "same"
    if cell == before:
        return "edit-lost"
    return "damaged" if cell == saved else "wrong-row"


def build() -> dict[str, object]:
    original, edited = load("original.csv"), load("after_excel.csv")
    saved, wanted = edited.rows[1:], intended(original)
    by_row = sorted((list(row) for row in original.rows[1:]), key=lambda row: row[1])
    result = repair(original, edited)
    asked = {(d.row - 2, d.column) for d in result.decisions if d.state is State.CHECK}

    def view(rows: Rows, questions: frozenset[tuple[int, int]] = frozenset()) -> dict[str, object]:
        states = [
            [
                judge(cell, wanted[r][c], by_row[r][c], saved[r][c], asked=(r, c) in questions)
                for c, cell in enumerate(row)
            ]
            for r, row in enumerate(rows)
        ]
        flat = [state for row in states for state in row]
        names = ("damaged", "edit-lost", "wrong-row", "asked", "kept", "restored")
        return {"rows": rows, "states": states, "counts": {n: flat.count(n) for n in names}}

    return {
        "header": original.header,
        "original": original.rows[1:],
        "strategies": {
            "excel": view(saved),
            "original": view(by_row),
            "paste": view(paste_columns_back(original, saved)),
            "unmangle": view(result.rows[1:], frozenset(asked)),
        },
        "quiz": [quiz_item(before, after) for before, after in QUIZ],
    }


def quiz_item(before: str, after: str) -> dict[str, object]:
    explanation = explain(before, after, "dmy")
    return {
        "before": before,
        "after": after,
        "excel": explanation is not None,
        "why": explanation.reason if explanation else "Excel leaves this value alone.",
    }


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False, indent=1))
