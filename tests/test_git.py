import re
import subprocess
from pathlib import Path

import pytest

from unmangle.cli import main

ROOT = Path(__file__).parent.parent


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def git(*arguments):
        settings = ["user.name=t", "user.email=t@example.com", "core.autocrlf=false",
                    "commit.gpgsign=false"]  # fmt: skip
        options = [part for setting in settings for part in ("-c", setting)]
        subprocess.run(["git", *options, *arguments], cwd=tmp_path, check=True, capture_output=True)

    git("init")
    folder = tmp_path / "my data"  # a subfolder with a space in its name
    folder.mkdir()
    (folder / "d.csv").write_bytes(b"id,n\n007,old\n")
    git("add", ".")
    git("commit", "-m", "1")
    (folder / "d.csv").write_bytes(b"id,n\n007,x\n")
    git("commit", "-am", "2")
    monkeypatch.chdir(folder)
    return folder


def test_original_comes_from_the_last_commit(repo):
    (repo / "d.csv").write_bytes(b"id,n\r\n7,x\r\n")
    assert main(["d.csv", "--from-git"]) == 0
    assert (repo / "d.fixed.csv").read_bytes() == b"id,n\n007,x\n"


def test_original_comes_from_an_older_commit(repo, capsys):
    (repo / "d.csv").write_bytes(b"id,n\r\n7,x\r\n")
    assert main(["d.csv", "--from-git", "HEAD~1", "--dry-run"]) == 0
    assert "x (was old)" in capsys.readouterr().out


def test_check_passes_clean_files_and_human_edits(repo, capsys):
    (repo / "d.csv").write_bytes(b"id,n\n007,changed\n")
    (repo / "new.csv").write_bytes(b"a\n1\n")
    assert main(["check", "d.csv", "new.csv"]) == 0
    assert "new file" in capsys.readouterr().out


def test_check_fails_on_damage_and_writes_nothing(repo, capsys):
    (repo / "d.csv").write_bytes(b"id,n\r\n7,x\r\n")
    assert main(["check", "d.csv"]) == 1
    assert "Excel damage found. Can be restored: 1." in capsys.readouterr().out
    assert [p.name for p in repo.iterdir()] == ["d.csv"]


@pytest.mark.parametrize(
    ("revision", "because"),
    [("nope", "no commit 'nope'"), ("HEAD~99", "no commit"), ("--output=x", "not a revision")],
)
def test_bad_revision(repo, capsys, revision, because):
    assert main(["d.csv", f"--from-git={revision}"]) == 2
    assert because in capsys.readouterr().err
    assert [p.name for p in repo.iterdir()] == ["d.csv"]


def test_file_that_was_never_committed(repo, capsys):
    (repo / "new.csv").write_bytes(b"a\n1\n")
    assert main(["new.csv", "--from-git"]) == 2
    assert "is not committed in HEAD" in capsys.readouterr().err


def test_outside_a_repository(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    (tmp_path / "x.csv").write_text("a\n1\n")
    assert main([str(tmp_path / "x.csv"), "--from-git"]) == 2
    assert "not in a git repository" in capsys.readouterr().err


def test_the_pre_commit_hook_runs_a_command_that_exists(repo, capsys):
    hook = (ROOT / ".pre-commit-hooks.yaml").read_text()
    entry = re.search(r"entry: (.+)", hook)[1].split()
    assert entry[0] == "unmangle"
    assert main([*entry[1:], "d.csv"]) == 0  # pre-commit adds the file names
    assert "OK" in capsys.readouterr().out
