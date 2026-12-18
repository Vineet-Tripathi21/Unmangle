"""Pairs the columns and rows of the edited file with those of the original.

People sort, filter, insert and delete in Excel, and Excel damages the very IDs we would like to
match on. So cells are compared by `match_key`, which looks the same before and after damage.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass, field
from itertools import groupby, pairwise

from unmangle.errors import UnmangleError
from unmangle.excel import match_key

Key = tuple[Hashable, ...]

# A value shared by more rows than this ("Delhi", "TRUE") says little about which row it is.
# Skipping such values also keeps the similarity search linear instead of quadratic.
MAX_SHARED = 8
MAX_COMPARED_COLUMNS = 50
_BLANK = match_key("")


@dataclass
class Columns:
    pairs: list[int | None]  # for each edited column, the original column or None if it is new
    deleted: list[int]
    warnings: list[str] = field(default_factory=list)


@dataclass
class Rows:
    """Positions are those in Table.rows, where the header, if there is one, is 0."""

    # For each edited row below the header: no original row if it is new, one if it is certain,
    # several if they cannot be told apart. Rows in one such group share one tuple object.
    candidates: list[tuple[int, ...]]
    deleted: list[int]
    reordered: bool
    order_assumed: bool  # rows that look alike were paired by position, with nothing to confirm it


def has_header(original: Sequence[list[str]], edited: Sequence[list[str]]) -> bool:
    """False if a first row turns up among the other file's data: then it was data as well.

    That happens when a file without column names is sorted in Excel.
    """
    first, other = _row_key(original[0]), _row_key(edited[0])
    if len(first) != len(other) or first == other:
        return True
    return first not in map(_row_key, edited) and other not in map(_row_key, original)


def pair_columns(original: list[str], edited: list[str]) -> Columns:
    pairs: list[int | None] = [None] * len(edited)
    warnings = []
    free = dict.fromkeys(range(len(original)))
    compare_by: tuple[Callable[[str], Hashable], ...] = (str, match_key)  # headers get damaged too
    for same in compare_by:
        wanted: dict[Hashable, list[int]] = defaultdict(list)
        offered: dict[Hashable, list[int]] = defaultdict(list)
        for column in free:
            offered[same(original[column])].append(column)
        for column, name in enumerate(edited):
            if pairs[column] is None:
                wanted[same(name)].append(column)
        for shared, columns in wanted.items():
            matches = offered.get(shared, [])
            if len(matches) == len(columns):
                for column, match in zip(columns, matches, strict=True):
                    pairs[column] = match
                    del free[match]
            elif matches and len(matches) + len(columns) > 2 and edited[columns[0]].strip():
                warnings.append(
                    f"The column name {edited[columns[0]]!r} is used {len(matches)} times in the"
                    f" original and {len(columns)} times in the edited file, so those columns"
                    " cannot be paired and were left as they are."
                )
    if len(original) == len(edited) and not warnings:
        # Same width: a column in the same place with a new name was renamed, not replaced.
        for column in range(len(edited)):
            if pairs[column] is None and column in free:
                pairs[column] = column
                del free[column]
    return Columns(pairs, list(free), list(dict.fromkeys(warnings)))


def pair_rows(
    original: Sequence[list[str]],
    edited: Sequence[list[str]],
    columns: Sequence[tuple[int, int]],
    key: int | None = None,
    skip: int = 0,
) -> Rows:
    """`columns` holds (original, edited) pairs; `key` is an index into it chosen by the user.

    The first `skip` rows are headers and are left out.
    """
    original, edited = original[skip:], edited[skip:]
    original_keys = [_row_key(row, [a for a, _ in columns]) for row in original]
    edited_keys = [_row_key(row, [b for _, b in columns]) for row in edited]
    matcher = _Matcher(original, original_keys, edited_keys)
    matcher.match_whole_rows()
    if key is None:
        key = _find_key_column(original_keys, len(columns))
    if key is not None:
        matcher.match_by_key(key)
    matcher.match_by_similarity(key)
    if original and edited and not matcher.has_evidence:
        raise UnmangleError(
            "no row of the edited file resembles any row of the original. Check that both files"
            " are versions of the same table, and that the original comes first."
        )
    matcher.match_by_position()
    return matcher.result(skip)


def _row_key(row: list[str], columns: Iterable[int] | None = None) -> Key:
    if columns is None:
        return tuple(map(match_key, row))
    width = len(row)
    return tuple(match_key(row[c]) if c < width else _BLANK for c in columns)


def _find_key_column(rows: list[Key], width: int) -> int | None:
    """The first column whose values are all present and all different."""
    for column in range(width):
        values = {row[column] for row in rows}
        if len(values) == len(rows) and _BLANK not in values:
            return column
    return None


class _Matcher:
    def __init__(self, rows: Sequence[list[str]], original: list[Key], edited: list[Key]):
        self.rows = rows
        self.original = original
        self.edited = edited
        self.candidates: list[tuple[int, ...]] = [()] * len(edited)
        self.free_original = dict.fromkeys(range(len(original)))
        self.free_edited = dict.fromkeys(range(len(edited)))
        self.has_evidence = False
        self.order_assumed = False

    def _assign(self, edited: int, originals: tuple[int, ...]) -> None:
        self._assign_group([edited], originals)

    def _assign_group(self, group: list[int], originals: tuple[int, ...]) -> None:
        """Every row of the group may be any of the originals."""
        for row in group:
            self.candidates[row] = originals
            del self.free_edited[row]
        for row in originals:
            del self.free_original[row]
        if any(cell != _BLANK for cell in self.edited[group[0]]):
            self.has_evidence = True

    def _in_order(self) -> bool:
        certain = [c[0] for c in self.candidates if len(c) == 1]
        return all(a < b for a, b in pairwise(certain))

    def match_whole_rows(self) -> None:
        """Rows where every cell is unchanged or plausibly damaged."""
        originals, edits = defaultdict(list), defaultdict(list)
        for index, row in enumerate(self.original):
            originals[row].append(index)
        for index, row in enumerate(self.edited):
            if row in originals:
                edits[row].append(index)

        unclear = []
        for row, group in edits.items():
            choices = originals[row]
            if len(choices) == 1 == len(group):
                self._assign(group[0], (choices[0],))
            else:
                unclear.append((choices, group))
        # Pair look-alikes first with first, second with second. If that puts the whole file in its
        # old order, nobody sorted it and the pairs are right. Otherwise they would be a guess.
        certain = {row: c[0] for row, c in enumerate(self.candidates) if c}
        by_place = [z for c, g in unclear if len(c) == len(g) for z in zip(g, c, strict=True)]
        together = sorted([*certain.items(), *by_place])
        in_order = all(a < b for (_, a), (_, b) in pairwise(together))
        for choices, group in unclear:
            identical = all(self.rows[c] == self.rows[choices[0]] for c in choices)
            if identical or (in_order and len(choices) == len(group)):
                self.order_assumed |= not identical and not certain
                for index, choice in zip(group, choices, strict=False):
                    self._assign(index, (choice,))
            else:
                # 123456789012 and 123456789999 both became 1.23457E+11. Keep every candidate.
                self._assign_group(group, tuple(choices))

    def match_by_key(self, column: int) -> None:
        originals, edits = defaultdict(list), defaultdict(list)
        for index in self.free_original:
            originals[self.original[index][column]].append(index)
        for index in self.free_edited:
            edits[self.edited[index][column]].append(index)
        for value, group in edits.items():
            choices = originals.get(value, ())
            if value != _BLANK and len(choices) == 1 == len(group):
                self._assign(group[0], (choices[0],))

    def match_by_similarity(self, key: int | None) -> None:
        """Rows with no usable key: the original row that shares the most cells wins."""
        if not self.free_original or not self.free_edited:
            return
        width = min(len(self.edited[0]), MAX_COMPARED_COLUMNS)
        index = defaultdict(list)
        for row in self.free_original:
            for column, cell in enumerate(self.original[row][:width]):
                if cell != _BLANK:
                    index[column, cell].append(row)

        found = []
        for row in self.free_edited:
            cells = self.edited[row][:width]
            shared = (index.get((c, cell), ()) for c, cell in enumerate(cells))
            votes = Counter(r for rows in shared if len(rows) <= MAX_SHARED for r in rows)
            for candidate in votes:
                other = self.original[candidate][:width]
                filled = [(a, b) for a, b in zip(cells, other, strict=True) if a != _BLANK != b]
                score = sum(a == b for a, b in filled) / width
                # A different key usually means a different row, so ask for stronger evidence.
                if score >= (0.5 if key is None else 0.75):
                    found.append((-score, row, candidate))
        found.sort()
        for (_, row), group in groupby(found, key=lambda match: match[:2]):
            if row in self.free_edited:
                best = [candidate for *_, candidate in group if candidate in self.free_original]
                if len(best) == 1:  # on a tie, do not guess
                    self._assign(row, (best[0],))

    def match_by_position(self) -> None:
        """In an unsorted file, equally long gaps between paired rows hold the same rows."""
        if not self._in_order():
            return
        anchors = [(-1, -1)]
        anchors += [(i, c[0]) for i, c in enumerate(self.candidates) if len(c) == 1]
        anchors.append((len(self.edited), len(self.original)))
        for (edited, original), (next_edited, next_original) in pairwise(anchors):
            gap = range(edited + 1, next_edited)
            places = range(original + 1, next_original)
            if len(gap) == len(places) and all(i in self.free_edited for i in gap):
                for row, place in zip(gap, places, strict=True):
                    if place in self.free_original:
                        self._assign(row, (place,))

    def result(self, skip: int) -> Rows:
        shifted: dict[int, tuple[int, ...]] = {}
        for group in self.candidates:
            if id(group) not in shifted:
                shifted[id(group)] = tuple(row + skip for row in group)
        candidates = [shifted[id(group)] for group in self.candidates]
        deleted = [row + skip for row in self.free_original]
        return Rows(candidates, deleted, not self._in_order(), self.order_assumed)
