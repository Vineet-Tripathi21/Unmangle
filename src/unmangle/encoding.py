"""The two ways Excel damages text that is not plain English."""

import re

_UNDEFINED = re.compile(rb"[\x81\x8d\x8f\x90\x9d]")
_CP1252 = [
    chr(b) if _UNDEFINED.match(bytes([b])) else bytes([b]).decode("cp1252") for b in range(256)
]
_CP1252_BYTES = {character: bytes([b]) for b, character in enumerate(_CP1252)}


def misread_as_cp1252(text: str) -> str:
    """UTF-8 bytes read as Windows-1252, the way Excel opens a UTF-8 file without a BOM."""
    return decode_cp1252(text.encode("utf-8", "surrogatepass"))


def lose_characters(text: str) -> str:
    """Characters Windows-1252 lacks become one '?' per UTF-16 unit, so emoji become '??'."""
    return "".join(
        c if _fits_cp1252(c) else "?" * (len(c.encode("utf-16-le", "surrogatepass")) // 2)
        for c in text
    )


def decode_cp1252(data: bytes) -> str:
    """Windows-1252 leaves five bytes undefined. Excel passes them through, and so must we."""
    return "".join(_CP1252[b] for b in data) if _UNDEFINED.search(data) else data.decode("cp1252")


def encode_cp1252(text: str) -> bytes:
    """Inverse of decode_cp1252; raises UnicodeEncodeError for anything it cannot hold."""
    try:
        return text.encode("cp1252")
    except UnicodeEncodeError:
        if not all(_fits_cp1252(c) for c in text):
            raise
        return b"".join(_CP1252_BYTES[c] for c in text)


def _fits_cp1252(character: str) -> bool:
    return character in _CP1252_BYTES
