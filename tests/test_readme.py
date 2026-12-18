"""Keeps the README honest: every claim names a test that exists, and its example is real output."""

import re
from pathlib import Path

from unmangle.cli import main

ROOT = Path(__file__).parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_every_claim_has_a_test():
    table = README.split("## Edge cases")[1].split("### Not handled")[0]
    claims = [line for line in table.splitlines() if line.startswith("| ")][1:]
    assert len(claims) > 15
    assert all(re.search(r"`test_\w+`", claim) for claim in claims)


def test_every_test_it_names_exists():
    sources = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py"))
    named = set(re.findall(r"`(test_\w+)`", README))
    missing = {name for name in named if f"def {name}(" not in sources}
    assert not missing


def test_the_example_prints_what_the_readme_says(tmp_path, capsys):
    examples = ROOT / "examples"
    files = [str(examples / "students.csv"), str(examples / "students_after_excel.csv")]
    assert main([*files, "-o", str(tmp_path / "out.csv")]) == 1
    assert capsys.readouterr().out.splitlines()[0] in README
