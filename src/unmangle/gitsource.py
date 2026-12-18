"""Uses the version of a file committed to git as the original."""

import subprocess
from pathlib import Path

from unmangle.errors import UnmangleError


class NotInRevision(UnmangleError):
    """The file exists, but that revision of the repository does not have it."""


def read_committed(path: Path, revision: str = "HEAD") -> bytes:
    if not path.is_file():
        raise UnmangleError(f"{path}: no such file")
    if revision.startswith("-"):  # would be read by git as an option
        raise UnmangleError(f"--from-git: {revision!r} is not a revision")
    folder = path.resolve().parent
    if _git(folder, "rev-parse", "--is-inside-work-tree").returncode:
        raise UnmangleError(f"{path} is not in a git repository. Give the original file instead.")
    if _git(folder, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}").returncode:
        raise UnmangleError(f"--from-git: there is no commit {revision!r} in this repository")
    blob = _git(folder, "cat-file", "blob", f"{revision}:./{path.name}")
    if blob.returncode:
        raise NotInRevision(f"{path} is not committed in {revision}, so there is no original.")
    return blob.stdout


def _git(folder: Path, *arguments: str) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True)
    except FileNotFoundError:
        raise UnmangleError("--from-git needs git, and git is not installed.") from None
