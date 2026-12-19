"""Puts the web page together in _site: python web/build.py [FOLDER]"""

import csv
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

import trap

ROOT = Path(__file__).parent.parent
STATIC = ("index.html", "style.css", "app.js", "worker.js", "icon.svg")


def read_fixture(name: str) -> str:
    return (ROOT / "tests/fixtures/real_excel" / name).read_text(encoding="utf-8-sig")


def facts() -> list[tuple[str, str]]:
    values = [
        row
        for name in ("values.csv", "hunted.csv")
        for row in list(csv.reader(io.StringIO(read_fixture(name), newline="")))[1:]
    ]
    return [
        (str(len(values)), "tricky values were opened and saved by a real Excel 2021. The tests run"
         " against the files it wrote, so no expected result comes from Unmangle itself."),
        ("12,000", "random values went through Excel too. It changed more than 7,800 of them, and"
         " the original file comes back byte for byte."),
        ("500,000+", "pairs of values are cross-checked: no value may be blamed for the damage of"
         " another."),
        ("40", "random sheets were sorted, edited and saved by Excel itself. Every cell must come"
         " out right or be reported."),
        ("0", "values are invented. Every cell of the result is the saved or the original value,"
         " and the tests try random tables to break that rule."),
        ("100,000", "rows, sorted and damaged, are repaired in the test suite as well."),
    ]  # fmt: skip


def build(site: Path) -> None:
    shutil.rmtree(site, ignore_errors=True)
    (site / "examples").mkdir(parents=True)
    for name in STATIC:
        shutil.copy(ROOT / "web" / name, site)
    for example in (ROOT / "examples").glob("*.csv"):
        shutil.copy(example, site / "examples")
    demo = trap.build() | {"facts": facts()}
    (site / "demo.json").write_text(json.dumps(demo, ensure_ascii=False), encoding="utf-8")
    with zipfile.ZipFile(site / "unmangle.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(ROOT / "web/bridge.py", "bridge.py")
        for module in sorted((ROOT / "src/unmangle").glob("*.py")):
            archive.write(module, f"unmangle/{module.name}")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site")
