import pytest

from unmangle.cli import main


def _write(folder, files):
    for name, content in files.items():
        (folder / name).write_bytes(content.encode() if isinstance(content, str) else content)


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Run the command line inside an empty folder: run({name: content}, "arg", ...)."""
    monkeypatch.chdir(tmp_path)

    def run_command(files: dict[str, str | bytes], *arguments: str):
        _write(tmp_path, files)
        status = main(list(arguments))
        captured = capsys.readouterr()
        return status, captured.out, captured.err

    return run_command


@pytest.fixture
def rejects(run, tmp_path):
    """The command must exit 2, explain itself on stderr only, and leave every file alone."""

    def folder():
        return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    def check(files, *arguments, because: str):
        _write(tmp_path, files)
        before = folder()
        status, out, err = run({}, *arguments)
        assert status == 2
        assert because in err
        assert out == ""
        assert folder() == before

    return check
