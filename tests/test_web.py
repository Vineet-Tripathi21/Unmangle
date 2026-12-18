"""The web page: what it claims about the trap, and the Python it runs in the browser."""

import base64
import json
import re
import zipfile
from pathlib import Path

import bridge
import build
import pytest
import trap
from test_real_excel import all_saves

WEB = Path(trap.__file__).parent
PAGE = (WEB / "index.html").read_text(encoding="utf-8")
SCRIPT = (WEB / "app.js").read_text(encoding="utf-8")


def compare(original: str, edited: str, **answers):
    names = ["original.csv", "edited.csv"]
    files = original.encode(), edited.encode()
    return json.loads(bridge.compare(*files, names, json.dumps(answers.get("answers", {}))))


def test_the_obvious_fixes_fail_and_unmangle_does_not():
    counts = {name: view["counts"] for name, view in trap.build()["strategies"].items()}
    assert counts["excel"]["damaged"] == 39
    assert counts["original"]["edit-lost"] == 3
    assert counts["paste"]["wrong-row"] == 40
    bad = ("damaged", "edit-lost", "wrong-row")
    assert [counts["unmangle"][state] for state in bad] == [0, 0, 0]
    assert (counts["unmangle"]["restored"], counts["unmangle"]["asked"]) == (36, 4)


def test_the_numbers_written_in_the_page_are_the_computed_ones():
    demo = trap.build()
    damaged = demo["strategies"]["excel"]["counts"]["damaged"]
    assert f'<span id="damage-count">{damaged}</span>' in PAGE
    assert f"You changed {len(trap.EDITS)}&nbsp;cells" in PAGE
    cells = sum(len(row) for row in demo["strategies"]["excel"]["rows"])
    assert f"of {cells} cells are wrong" in SCRIPT
    assert len({row[0] for row in demo["strategies"]["excel"]["rows"]}) == 1  # "the same ID"


@pytest.mark.parametrize(("before", "after"), trap.QUIZ)
def test_quiz_answers_agree_with_real_excel(before, after):
    real = all_saves()[before]
    item = trap.quiz_item(before, after)
    assert item["excel"] == (after in real)
    if not item["excel"]:
        assert real == {before}  # "Excel leaves this value alone"


def test_the_page_gets_the_repaired_file_and_the_report():
    result = compare("id,n\n007,x\n008,y\n", "id,n\r\n7,x\r\n8,z\r\n")
    assert base64.b64decode(result["file"]) == b"id,n\n007,x\n008,z\n"
    assert result["verdict"] == "Restored 2 damaged cells, kept 1 edit."
    assert result["report"].startswith("<!DOCTYPE html>")


def test_answers_given_on_the_page_are_applied():
    files = "id,f\na,=SUM(B1)\nb,=SUM(B2)\n", "id,f\na,4\nb,5\n"
    assert compare(*files)["counts"]["check"] == 2
    result = compare(*files, answers={"2,1": True, "3,1": False})
    assert base64.b64decode(result["file"]) == b"id,f\na,=SUM(B1)\nb,5\n"
    assert not result["needs_review"]


def test_bad_files_become_a_message_for_the_page():
    assert "is empty" in compare("", "a\n1\n")["error"]


def test_the_site_contains_everything_it_loads(tmp_path):
    site = tmp_path / "site"
    build.build(site)
    wanted = set(re.findall(r'(?:href|src)="([\w./]+\.\w+)"', PAGE))
    wanted |= set(re.findall(r'(?:fetch|Worker)\("([\w./]+)"', SCRIPT))
    wanted |= {"examples/students.csv", "examples/students_after_excel.csv", "unmangle.zip"}
    assert {name for name in wanted if not (site / name).exists()} == set()
    with zipfile.ZipFile(site / "unmangle.zip") as archive:
        packed = set(archive.namelist())
    assert {"bridge.py", "unmangle/__init__.py", "unmangle/repair.py"} <= packed


def test_untrusted_cells_cannot_become_markup():
    for dangerous in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert dangerous not in SCRIPT
    assert "default-src 'none'" in PAGE


def test_the_readme_table_shows_the_computed_numbers():
    readme = (WEB.parent / "README.md").read_text(encoding="utf-8")
    labels = {
        "excel": "Leave it",
        "original": "Go back to the original",
        "paste": "Paste the original columns back",
        "unmangle": "**Unmangle**",
    }
    for name, view in trap.build()["strategies"].items():
        line = next(x for x in readme.splitlines() if x.startswith(f"| {labels[name]} |"))
        counts = view["counts"]
        silent = counts["damaged"] + counts["edit-lost"] + counts["wrong-row"]
        assert line.split("|")[2].strip() == f"**{silent}**"


def test_pasting_columns_back_loses_every_edit():
    original, edited = trap.load("original.csv"), trap.load("after_excel.csv")
    pasted = trap.paste_columns_back(original, edited.rows[1:])
    for patient, column, typed in trap.EDITS:
        row = next(row for row in pasted if row[1] == patient)
        assert row[original.header.index(column)] != typed
