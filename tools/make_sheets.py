"""Writes random sheets, and random things a person does to them, for make_fixtures.ps1.

The last column is a tag that Excel leaves alone. The tests use it to know which row is which and
take it out before Unmangle sees the files, so the right answer for every cell is known.
"""

import csv
import json
import random
from pathlib import Path

SEED = 4242
COUNT = 40
OUT = Path(__file__).parent.parent / "tests/fixtures/real_excel/sheets"
FIRST = [
    "Asha",
    "Ravi",
    "Meera",
    "Omar",
    "Diya",
    "Kabir",
    "Zoya",
    "Ivan",
    "Lena",
    "Tom",
    "Priya",
    "Arun",
    "Neha",
    "Sam",
    "Anil",
]
LAST = ["Rao", "Iyer", "Das", "Khan", "Nair", "Sen", "Roy", "Shah", "Gill", "Bose"]

random.seed(SEED)
below, pick = random.randrange, random.choice

COLUMNS = {
    "id12": lambda row: f"5001{below(10**8):08}",
    "serial_id": lambda row: f"50012001{row:04}",
    "phone": lambda row: f"098{below(10**8):08}",
    "roll": lambda row: f"{below(1, 9999):05}",
    "name": lambda row: f"{pick(FIRST)} {pick(LAST)}",
    "city": lambda row: pick(["Pune", "Delhi", "Goa", "Agra"]),
    "gene": lambda row: f"{pick(['MARCH', 'SEPT', 'DEC', 'OCT'])}{below(1, 12)}",
    "date": lambda row: f"20{below(10, 25)}-{below(1, 13):02}-{below(1, 29):02}",
    "dose": lambda row: f"{below(2000) / 100:.2f}",
    "flag": lambda row: pick(["true", "false"]),
    "time": lambda row: f"{below(24):02}:{below(60):02}",
    "opens": lambda row: f"{below(1, 13)} {pick(['AM', 'PM'])}",
    "size": lambda row: f"{below(1, 13)}-{below(1, 29)}",
    "share": lambda row: f"{below(1000) / 10}%",
    "fee": lambda row: f"₹{below(1, 99999)}",
    "note": lambda row: pick(["ok", "", "late", "see file", "n/a"]),
}
IDENTIFYING = ["id12", "serial_id", "phone", "roll", "name"]


def make_sheet(number: int) -> dict:
    names = list(dict.fromkeys([pick(IDENTIFYING), *random.sample(list(COLUMNS), below(3, 8))]))
    random.shuffle(names)
    rows = [[COLUMNS[name](row) for name in names] for row in range(pick([8, 25, 60]))]
    with (OUT / f"{number}.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow([*names, "tag"])
        writer.writerows([*cells, f"tag_{row}x"] for row, cells in enumerate(rows))
    edits = {(below(len(rows)), below(len(names))) for _ in range(below(5))}
    untouched = [row for row in range(len(rows)) if row not in {row for row, _ in edits}]
    return {  # rows and columns are counted as Excel does, from 1, with the header in row 1
        "name": str(number),
        "edits": [
            {
                "row": row + 2,
                "column": column + 1,
                "value": COLUMNS[names[column]](below(5000, 9000)),
            }
            for row, column in sorted(edits)
        ],
        "deleted": [row + 2 for row in random.sample(untouched, pick([0, 0, 1, 2]))],
        "sort": pick([0, below(len(names)) + 1, below(len(names)) + 1]),
        "descending": pick([True, False]),
    }


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    plans = [make_sheet(number) for number in range(COUNT)]
    (OUT / "plans.json").write_text(json.dumps(plans, indent=1, ensure_ascii=False), "utf-8")
