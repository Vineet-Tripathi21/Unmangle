"""Reads a CSV together with how it was written, and writes it back the same way."""

import csv
import io
import os
import tempfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path

from unmangle.encoding import decode_cp1252, encode_cp1252
from unmangle.errors import UnmangleError

_DELIMITERS = ",;\t|"
_NOT_CSV = {
    b"PK\x03\x04": "is an Excel workbook (.xlsx), not a CSV. In Excel use File > Save As > CSV",
    b"\xd0\xcf\x11\xe0": "is an old Excel workbook (.xls), not a CSV. In Excel use File > Save As"
    " > CSV",
    b"%PDF": "is a PDF, not a CSV",
}
_BOMS = {b"\xef\xbb\xbf": "utf-8", b"\xff\xfe": "utf-16-le", b"\xfe\xff": "utf-16-be"}

# Python refuses cells over 128 KB by default. Ours are limited by memory only.
csv.field_size_limit(2**31 - 1)


@dataclass(frozen=True)
class Format:
    """Everything about a CSV file except its values."""

    encoding: str = "utf-8"
    bom: bytes = b""
    delimiter: str = ","
    newline: str = "\n"
    quote_all: bool = False
    ends_with_newline: bool = True

    def decode(self, data: bytes) -> str:
        data = data[len(self.bom) :]
        return decode_cp1252(data) if self.encoding == "cp1252" else data.decode(self.encoding)

    def encode(self, text: str) -> bytes:
        body = encode_cp1252(text) if self.encoding == "cp1252" else text.encode(self.encoding)
        return self.bom + body


@dataclass
class Table:
    name: str
    format: Format
    rows: list[list[str]]  # the header is rows[0]
    raw: list[str] = field(repr=False)  # the exact text of each row, line ending included

    @property
    def header(self) -> list[str]:
        return self.rows[0]


def read_table(path: Path) -> Table:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise UnmangleError(f"{path}: no such file") from None
    except OSError as error:
        raise UnmangleError(f"{path}: cannot read it ({error.strerror})") from None
    return parse_table(data, str(path))


def parse_table(data: bytes, name: str) -> Table:
    for magic, problem in _NOT_CSV.items():
        if data.startswith(magic):
            raise UnmangleError(f"{name} {problem}.")
    bom = next((b for b in _BOMS if data.startswith(b)), b"")
    encoding = _BOMS.get(bom) or _guess_encoding(data)
    try:
        text = Format(encoding, bom).decode(data)
    except UnicodeDecodeError as error:
        raise UnmangleError(
            f"{name}: byte {error.start + len(bom)} is not valid {encoding.upper()}, although the"
            " file starts by saying that it is. Re-export the file."
        ) from None
    if "\0" in text:
        raise UnmangleError(
            f"{name} is not a text file (it has a NUL at character {text.index(chr(0))})."
            " If it is UTF-16, save it with a byte order mark or as UTF-8."
        )
    if not text.strip():
        raise UnmangleError(f"{name} is empty.")

    delimiter = _guess_delimiter(text)
    rows, raw = _parse(text, delimiter, name)
    newline = next((n for n in ("\r\n", "\n", "\r") if raw[0].endswith(n)), "\n")
    layout = Format(encoding, bom, delimiter, newline, _quotes_all(rows, raw, delimiter),
                    raw[-1].endswith(("\n", "\r")))  # fmt: skip
    return Table(name, layout, rows, raw)


def _guess_encoding(data: bytes) -> str:
    try:
        data.decode("utf-8")
        return "utf-8"
    except UnicodeDecodeError:
        return "cp1252"  # what Excel's plain "CSV" format writes


def _parse(text: str, delimiter: str, name: str) -> tuple[list[list[str]], list[str]]:
    lines = _RecordingLines(text)
    rows, raw = [], []
    reader = csv.reader(lines, delimiter=delimiter, strict=True)
    start = 1
    try:
        for row in reader:
            rows.append(row)
            raw.append(lines.take())
            start = reader.line_num + 1
    except csv.Error as error:
        if "unexpected end" in str(error):
            problem = "a quoted cell that starts here is never closed"
        else:
            problem = 'a quote (") is in the wrong place; inside a cell it must be doubled ("")'
        raise UnmangleError(f"{name}, line {start}: {problem}.") from None
    return rows, raw


class _RecordingLines:
    """Feeds lines to csv.reader and remembers them, so a row's exact text can be kept."""

    def __init__(self, text: str):
        self._lines: Iterator[str] = io.StringIO(text, newline="")
        self._taken: list[str] = []

    def __iter__(self) -> "_RecordingLines":
        return self

    def __next__(self) -> str:
        line = next(self._lines)
        self._taken.append(line)
        return line

    def take(self) -> str:
        taken = "".join(self._taken)
        self._taken.clear()
        return taken


def _guess_delimiter(text: str) -> str:
    """Pick the delimiter that splits the first rows into the most consistent table."""

    def score(delimiter: str) -> tuple[float, int]:
        lines = io.StringIO(text[:1_000_000], newline="")
        widths = [len(row) for row in islice(csv.reader(lines, delimiter=delimiter), 50) if row]
        width, count = Counter(widths).most_common(1)[0] if widths else (1, 0)
        return (count / len(widths), width) if width > 1 else (0, 0)

    return max(_DELIMITERS, key=score)  # on a tie, for example one column, the comma wins


def _quotes_all(rows: list[list[str]], raw: list[str], delimiter: str) -> bool:
    return all(
        _render_row(row, delimiter, True) == text.rstrip("\r\n")
        for row, text in islice(zip(rows, raw, strict=True), 20)
    )


def _render_row(row: list[str], delimiter: str, quote_all: bool) -> str:
    out = io.StringIO()
    csv.writer(
        out,
        delimiter=delimiter,
        quoting=csv.QUOTE_ALL if quote_all else csv.QUOTE_MINIMAL,
        lineterminator="",
    ).writerow(row)
    return out.getvalue()


def render(rows: list[list[str]], raw: list[str | None], layout: Format) -> bytes:
    """Build the file. A row whose raw text is known is copied exactly, quoting and all."""
    parts = []
    for row, known in zip(rows, raw, strict=True):
        text = _render_row(row, layout.delimiter, layout.quote_all) if known is None else known
        parts.append(text if text.endswith(("\n", "\r")) and known else text + layout.newline)
    text = "".join(parts)
    if not layout.ends_with_newline:
        text = text.removesuffix(layout.newline)
    data = layout.encode(text)

    # The file is the product, so prove that it reads back as exactly the rows we meant.
    written, _ = _parse(layout.decode(data), layout.delimiter, "output")
    if written != rows:
        raise UnmangleError("internal check failed: the repaired file would not read back the same")
    return data


def write_atomically(path: Path, data: bytes) -> None:
    """Either the whole file appears under its name or nothing does."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except OSError as error:
        raise UnmangleError(f"{path}: cannot write it ({error.strerror})") from None
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
