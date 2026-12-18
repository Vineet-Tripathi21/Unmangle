"""Command line: unmangle ORIGINAL EDITED, or unmangle check FILE..."""

import argparse
import gc
import os
import sys
from pathlib import Path

from unmangle import __version__
from unmangle.csvfile import Table, parse_table, read_table, write_atomically
from unmangle.errors import UnmangleError
from unmangle.excel import DATE_ORDERS
from unmangle.gitsource import NotInRevision, read_committed
from unmangle.html_report import as_html
from unmangle.repair import Decision, Repair, State, repair
from unmangle.report import as_json, as_text, printable

OK, NEEDS_REVIEW, FAILED = 0, 1, 2
_MANY_ROWS = 50_000  # below this the answer is there before a message would be read

_EPILOG = """\
examples:
  unmangle original.csv edited.csv          write edited.fixed.csv
  unmangle data.csv --from-git              the original is the committed data.csv
  unmangle check data.csv                   only look: exit 1 if Excel damaged it

exit codes:
  0  done, nothing is uncertain
  1  done, but some cells need your decision (check: damage was found)
  2  bad input or usage; no file was written
"""


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # old Windows consoles cannot print every character
            stream.reconfigure(errors="backslashreplace")
    # Millions of cells, no reference cycles, and a short life: collecting only costs time here.
    gc.disable()
    arguments = sys.argv[1:] if argv is None else argv
    try:
        if arguments[:1] == ["check"]:
            return _check(_check_parser().parse_args(arguments[1:]))
        return _fix(_fix_parser().parse_args(arguments))
    except UnmangleError as error:
        print(f"unmangle: {printable(str(error), 1000)}", file=sys.stderr)
        return FAILED
    except MemoryError:
        print("unmangle: this file is too large for the memory of this computer", file=sys.stderr)
        return FAILED
    except KeyboardInterrupt:
        print("unmangle: stopped; no file was written", file=sys.stderr)
        return FAILED


def _fix_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unmangle",
        description="Undo the damage Excel did to a CSV, and keep your edits.",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("files", nargs="+", metavar="FILE", help="ORIGINAL EDITED; with"
                        " --from-git only EDITED")  # fmt: skip
    parser.add_argument("-o", "--output", type=Path, help="default: EDITED.fixed.csv")
    parser.add_argument("-f", "--force", action="store_true", help="replace an existing output")
    parser.add_argument("--from-git", nargs="?", const="HEAD", metavar="REV",
                        help="the original is the committed version (default: HEAD)")  # fmt: skip
    _add_matching_options(parser)
    parser.add_argument("--review", action="store_true", help="ask about each uncertain cell")
    parser.add_argument("--dry-run", action="store_true", help="report only, write no CSV")
    parser.add_argument("--report", choices=("text", "json"), default="text")
    parser.add_argument("--html", type=Path, metavar="FILE", help="also write an HTML report")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    parser.add_argument("-v", "--verbose", action="store_true", help="list every changed cell")
    parser.add_argument("--version", action="version", version=f"unmangle {__version__}")
    return parser


def _check_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unmangle check",
        description="Exit 1 if Excel damaged a file since it was committed. Writes nothing.",
    )
    parser.add_argument("files", nargs="+", type=Path, metavar="FILE")
    parser.add_argument("--from-git", default="HEAD", metavar="REV", help="default: HEAD")
    _add_matching_options(parser)
    return parser


def _add_matching_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--key", metavar="COLUMN", help="column that identifies a row")
    parser.add_argument("--dates", choices=("auto", *DATE_ORDERS), default="auto",
                        help="date order of the Excel that saved the file")  # fmt: skip


def _fix(options: argparse.Namespace) -> int:
    original, edited_path = _inputs(options)
    edited = read_table(edited_path)
    output = options.output or edited_path.with_name(f"{edited_path.stem}.fixed.csv")
    sources = [edited_path] if options.from_git else [Path(options.files[0]), edited_path]
    targets = [] if options.dry_run else [output]
    if options.html:
        targets.append(options.html)
    _refuse_to_overwrite(targets, sources, options.force)
    if options.review and not sys.stdin.isatty():
        raise UnmangleError("--review asks questions, so it needs a terminal.")

    if sys.stderr.isatty() and len(edited.rows) > _MANY_ROWS:
        print(f"Comparing {len(edited.rows):,} rows ...", file=sys.stderr)
    choose = _Interview() if options.review else None
    result = repair(original, edited, key=options.key, dates=options.dates, choose=choose)

    # The page is built before anything is written, so a failure leaves no partial result.
    page = as_html(result, original.name, edited.name) if options.html else ""
    if not options.dry_run:
        write_atomically(output, result.data)
    if options.html:
        write_atomically(options.html, page.encode("utf-8", "replace"))

    if options.report == "json":
        print(as_json(result))
    else:
        print(as_text(result, colour=_use_colour(options.color), verbose=options.verbose))
        if not options.dry_run:
            print(f"\nWrote {output}")
        if options.html:
            print(f"Wrote {options.html}")
    return NEEDS_REVIEW if result.needs_review else OK


def _inputs(options: argparse.Namespace) -> tuple[Table, Path]:
    files = [Path(name) for name in options.files]
    if options.from_git:
        if len(files) != 1:
            raise UnmangleError("with --from-git, give only the edited file")
        committed = read_committed(files[0], options.from_git)
        return parse_table(committed, f"{files[0]} ({options.from_git})"), files[0]
    if len(files) != 2:
        raise UnmangleError(
            "give two files, ORIGINAL then EDITED, or one file with --from-git after it."
            " See unmangle --help"
        )
    return read_table(files[0]), files[1]


def _refuse_to_overwrite(targets: list[Path], sources: list[Path], force: bool) -> None:
    for target in targets:
        if any(target.exists() and s.exists() and target.samefile(s) for s in sources):
            raise UnmangleError(f"{target} is an input. Choose another name for the output.")
        if target.exists() and not force:
            raise UnmangleError(f"{target} already exists. Use --force to replace it.")
    if len({target.resolve() for target in targets}) < len(targets):
        raise UnmangleError("the CSV and the HTML report need different file names")


class _Interview:
    """Asks about uncertain cells. An answer in capitals settles the rest of that column."""

    def __init__(self) -> None:
        self.settled: dict[int, bool] = {}

    def __call__(self, decision: Decision) -> bool | None:
        if decision.column in self.settled:
            return self.settled[decision.column]
        place = f"row {decision.row}, {printable(decision.column_name)}"
        original, saved = printable(decision.original or ""), printable(decision.saved)
        print(f"\n{place}: {decision.reason}", file=sys.stderr)
        while True:
            print(f"  [o]riginal {original!r}, [s]aved {saved!r}, or Enter to skip."
                  " [O] or [S] answers for the whole column: ",
                  end="", file=sys.stderr, flush=True)  # fmt: skip
            answer = sys.stdin.readline().strip()
            if not answer:
                return None
            if answer in ("o", "O", "s", "S"):
                use_original = answer in ("o", "O")
                if answer.isupper():
                    self.settled[decision.column] = use_original
                return use_original


def _use_colour(choice: str) -> bool:
    if choice == "auto":
        return sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    return choice == "always"


def _check(options: argparse.Namespace) -> int:
    status = OK
    for path in options.files:
        try:
            committed = read_committed(path, options.from_git)
        except NotInRevision:
            print(f"{path}: new file, nothing to compare with")
            continue
        original = parse_table(committed, f"{path} ({options.from_git})")
        result = repair(original, read_table(path), key=options.key, dates=options.dates)
        damaged = bool(result.count(State.RESTORED) or result.needs_review)
        print(f"{path}: {'' if damaged else 'OK. '}{_check_message(path, result, damaged)}")
        status = max(status, NEEDS_REVIEW if damaged else OK)
    return status


def _check_message(path: Path, result: Repair, damaged: bool) -> str:
    if not damaged:
        return "No Excel damage."
    uncertain = result.count(State.CHECK) + result.count(State.LOST) + len(result.warnings)
    return (
        f"Excel damage found. Can be restored: {result.count(State.RESTORED):,}. Needs a person:"
        f" {uncertain:,}.\n  To repair it: unmangle {path} --from-git"
    )
