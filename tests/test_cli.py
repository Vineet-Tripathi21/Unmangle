import io
import json
import os
import subprocess
import sys

import pytest

from unmangle.cli import _use_colour

FILES = {"a.csv": "id,n\n007,x\n008,y\n", "b.csv": "id,n\r\n7,x\r\n8,z\r\n"}
UNSURE = {"a.csv": "id,n\n1,=SUM(A1)\n2,x\n", "b.csv": "id,n\n1,5\n2,x\n"}


def test_repairs_next_to_the_edited_file(run, tmp_path):
    status, out, err = run(FILES, "a.csv", "b.csv")
    assert (status, err) == (0, "")
    assert "Restored 2 damaged cells, kept 1 edit." in out
    assert (tmp_path / "b.fixed.csv").read_bytes() == b"id,n\n007,x\n008,z\n"
    assert (tmp_path / "a.csv").read_bytes() == FILES["a.csv"].encode()
    assert (tmp_path / "b.csv").read_bytes() == FILES["b.csv"].encode()


def test_exit_1_when_something_needs_a_person(run):
    status, out, _ = run(UNSURE, "a.csv", "b.csv")
    assert status == 1
    assert "1 item for you to check" in out


def test_running_on_its_own_output_changes_nothing(run, tmp_path):
    run(FILES, "a.csv", "b.csv")
    fixed = (tmp_path / "b.fixed.csv").read_bytes()
    run({}, "a.csv", "b.fixed.csv", "-o", "again.csv")
    assert (tmp_path / "again.csv").read_bytes() == fixed


def test_dry_run_writes_nothing(run, tmp_path):
    run(FILES, "a.csv", "b.csv", "--dry-run")
    assert {p.name for p in tmp_path.iterdir()} == {"a.csv", "b.csv"}


def test_json_report_is_complete_and_alone_on_stdout(run):
    _, out, _ = run(FILES, "a.csv", "b.csv", "--report", "json")
    report = json.loads(out)
    assert report["counts"] == {"restored": 2, "edit": 1, "check": 0, "lost": 0}
    first = report["decisions"][0]
    assert first.pop("reason")
    assert first == {
        "row": 2, "column": 0, "column_name": "id", "original": "007", "saved": "7",
        "result": "007", "state": "restored", "rule": "leading-zeros",
    }  # fmt: skip


def test_never_overwrites_an_input_even_with_force(rejects):
    rejects(FILES, "a.csv", "b.csv", "-o", "a.csv", "--force", because="is an input")
    rejects(FILES, "a.csv", "b.csv", "--html", "b.csv", "--force", because="is an input")


def test_never_overwrites_an_input_through_a_link(rejects, tmp_path):
    (tmp_path / "a.csv").write_text("id\n1\n")
    os.link(tmp_path / "a.csv", tmp_path / "link.csv")
    rejects({}, "a.csv", "a.csv", "-o", "link.csv", "-f", because="is an input")


def test_existing_output_needs_force(run, rejects):
    rejects({**FILES, "b.fixed.csv": "mine"}, "a.csv", "b.csv", because="already exists")
    assert run({}, "a.csv", "b.csv", "--force")[0] == 0


@pytest.mark.parametrize(
    ("arguments", "because"),
    [
        (["a.csv", "missing.csv"], "no such file"),
        (["a.csv"], "give two files"),
        (["a.csv", "b.csv", "a.csv"], "give two files"),
        (["a.csv", "b.csv", "--key", "zzz"], "no column named 'zzz'"),
        (["a.csv", "b.csv", "--review"], "needs a terminal"),
        (["a.csv", "b.csv", "-o", "no/such/folder/x.csv"], "cannot write"),
        (["a.csv", "b.csv", "-o", "x", "--html", "x"], "different file names"),
        (["a.csv", "."], "cannot read"),
    ],
)
def test_bad_usage_is_explained(rejects, arguments, because):
    rejects(FILES, *arguments, because=because)


@pytest.mark.parametrize(
    ("answers", "status", "cell"),
    [
        ("o\n", 0, "=SUM(A1)"),
        ("s\n", 0, "5"),
        ("\n", 1, "5"),
        ("what\no\n", 0, "=SUM(A1)"),
        ("", 1, "5"),  # the terminal was closed
    ],
)
def test_review_asks_and_obeys(run, tmp_path, monkeypatch, answers, status, cell):
    terminal = io.StringIO(answers)
    terminal.isatty = lambda: True
    monkeypatch.setattr("sys.stdin", terminal)
    assert run(UNSURE, "a.csv", "b.csv", "--review")[0] == status
    assert (tmp_path / "b.fixed.csv").read_text().splitlines()[1] == f"1,{cell}"


def test_escape_sequences_in_cells_do_not_reach_the_terminal(run):
    files = {"a.csv": "id,n\n1,x\n2,y\n", "b.csv": "id,n\n1,\x1b[2Jboo\n2,y\n"}
    _, out, _ = run(files, "a.csv", "b.csv")
    assert "\x1b" not in out
    assert "\\x1b[2Jboo" in out


def test_colour_only_when_asked_for(run):
    assert "\x1b[" in run(FILES, "a.csv", "b.csv", "--color", "always")[1]
    assert "\x1b[" not in run({}, "a.csv", "b.csv", "-f")[1]


def test_runs_as_a_module():
    done = subprocess.run([sys.executable, "-m", "unmangle", "--version"], capture_output=True)
    assert done.returncode == 0
    assert done.stdout.startswith(b"unmangle ")


def test_html_report_is_written_next_to_the_result(run, tmp_path):
    status, out, _ = run(FILES, "a.csv", "b.csv", "--html", "report.html")
    assert status == 0
    assert "Wrote report.html" in out
    assert "Restored 2 damaged cells" in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_no_color_is_respected(monkeypatch):
    monkeypatch.setattr("sys.stdout", type("Terminal", (), {"isatty": lambda self: True})())
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert _use_colour("auto")
    monkeypatch.setenv("NO_COLOR", "1")
    assert not _use_colour("auto")


def test_one_review_answer_can_settle_a_whole_column(run, tmp_path, monkeypatch):
    terminal = io.StringIO("O\ns\n")
    terminal.isatty = lambda: True
    monkeypatch.setattr("sys.stdin", terminal)
    original = "id,n,m\n1,=A1,x\n2,=A2,x\n3,=A3,=B1\n"
    edited = "id,n,m\n1,5,x\n2,6,x\n3,7,8\n"
    status, _, err = run({"a.csv": original, "b.csv": edited}, "a.csv", "b.csv", "--review")
    assert status == 0
    assert err.count("[o]riginal") == 2  # one question per column, not one per cell
    assert (tmp_path / "b.fixed.csv").read_text() == "id,n,m\n1,=A1,x\n2,=A2,x\n3,=A3,8\n"


def test_review_shows_both_values(run, monkeypatch):
    terminal = io.StringIO("o\n")
    terminal.isatty = lambda: True
    monkeypatch.setattr("sys.stdin", terminal)
    _, _, err = run(UNSURE, "a.csv", "b.csv", "--review")
    assert "row 2, n" in err
    assert "'=SUM(A1)'" in err
    assert "'5'" in err


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such permissions")
def test_others_can_read_the_result_as_usual(run, tmp_path):
    run({"a.csv": "id\n01\n02\n", "b.csv": "id\n1\n2\n"}, "a.csv", "b.csv")
    assert (tmp_path / "b.fixed.csv").stat().st_mode == (tmp_path / "b.csv").stat().st_mode
