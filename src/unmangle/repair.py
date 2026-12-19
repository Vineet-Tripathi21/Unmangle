"""Decides, cell by cell, what Excel broke and what a person changed.

Guarantee: every cell of the result is either the saved cell or the original cell. Nothing is
invented, and whatever is not certain is left alone and reported.
"""

import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from enum import StrEnum

from unmangle.align import Columns, Rows, has_header, pair_columns, pair_rows
from unmangle.csvfile import Format, Table, render
from unmangle.dates import looks_like_date
from unmangle.errors import UnmangleError
from unmangle.excel import DATE_ORDERS, Explanation, explain, hints_at_other_region

EXCEL_MAX_ROWS = 1_048_576
MANY_EDITS = 5  # a smaller column can easily be rewritten by hand
_ORDER_NAMES = {"dmy": "day-month", "mdy": "month-day", "ymd": "year-month-day"}


class State(StrEnum):
    RESTORED = "restored"  # Excel's damage, undone
    EDIT = "edit"  # a person's change, kept
    CHECK = "check"  # cannot tell; the saved value is kept until someone decides
    LOST = "lost"  # damaged, and there is no original to bring back


@dataclass(frozen=True)
class Decision:
    row: int  # row number as Excel shows it; the header is row 1
    column: int  # column position in the edited file, from 0
    column_name: str
    original: str | None  # None when there is no counterpart in the original, or several
    saved: str
    result: str
    state: State
    rule: str
    reason: str


@dataclass
class Repair:
    rows: list[list[str]]
    data: bytes
    format: Format
    decisions: list[Decision]
    rows_paired: int = 0
    rows_added: list[int] = field(default_factory=list)  # Excel row numbers in the edited file
    rows_deleted: list[int] = field(default_factory=list)  # row numbers in the original
    columns_added: list[str] = field(default_factory=list)
    columns_deleted: list[str] = field(default_factory=list)
    reordered: bool = False
    date_order: str = "dmy"
    warnings: list[str] = field(default_factory=list)  # each one needs a person
    notes: list[str] = field(default_factory=list)

    def count(self, state: State) -> int:
        return sum(decision.state is state for decision in self.decisions)

    @property
    def needs_review(self) -> bool:
        return bool(self.warnings or self.count(State.CHECK) or self.count(State.LOST))


# Asked about each uncertain cell. True: use the original. False: keep the saved. None: undecided.
Choose = Callable[[Decision], bool | None]


def repair(
    original: Table,
    edited: Table,
    *,
    key: str | None = None,
    dates: str = "auto",
    choose: Choose | None = None,
) -> Repair:
    header = has_header(original.rows, edited.rows)
    if header:
        columns = pair_columns(original.header, edited.header)
    elif key is not None:
        raise UnmangleError("--key: these files have no column names.")
    else:
        columns = Columns(list(range(len(edited.header))), [])
    pairs = [(a, b) for b, a in enumerate(columns.pairs) if a is not None]
    if not pairs:
        raise UnmangleError(
            "the two files have no column in common. Check that both are versions of the same"
            " table, and that the original comes first."
        )
    key_index = None if key is None else _find_key(key, original.header, pairs)
    skip = 1 if header else 0
    rows = pair_rows(original.rows, edited.rows, pairs, key_index, skip)
    changes = _changed_dates(original.rows, edited.rows[skip:], rows, pairs)
    order = _DateOrder.choose(dates, changes)
    return _Merge(original, edited, columns, rows, order, choose, skip).run()


def _find_key(name: str, header: list[str], pairs: list[tuple[int, int]]) -> int:
    for index, (column, _) in enumerate(pairs):
        if header[column] == name:
            return index
    raise UnmangleError(f"--key: no column named {name!r} is in both files.")


def _cell(row: list[str], column: int) -> str:
    return row[column] if column < len(row) else ""


def _changed_dates(
    original: list[list[str]],
    edited: list[list[str]],
    rows: Rows,
    pairs: list[tuple[int, int]],
) -> Iterator[tuple[str, str]]:
    for saved_row, candidates in zip(edited, rows.candidates, strict=True):
        if len(candidates) == 1:
            original_row = original[candidates[0]]
            for a, b in pairs:
                before, after = _cell(original_row, a), _cell(saved_row, b)
                if before != after and looks_like_date(before):
                    yield before, after


@dataclass(frozen=True)
class _DateOrder:
    """One Excel saved the file, in one region, so one day/month order must explain every date."""

    order: str
    is_certain: bool = True

    @classmethod
    def choose(cls, requested: str, changes: Iterable[tuple[str, str]]) -> "_DateOrder":
        if requested != "auto":
            return cls(requested)
        votes: Counter[str] = Counter()
        for before, after in changes:
            able = [o for o in DATE_ORDERS if _is_date_damage(explain(before, after, o))]
            if len(able) < len(DATE_ORDERS):  # a date that fits every order is no evidence
                votes.update(able)
        ranked = votes.most_common()
        if not ranked:
            return cls("dmy")
        # mdy and ymd agree on short dates, so a tie between those two is harmless.
        best, score = ranked[0]
        tied = {name for name, votes in ranked if votes == score}
        return cls(best, is_certain=not ("dmy" in tied and len(tied) > 1))


def _is_date_damage(explanation: Explanation | None) -> bool:
    return explanation is not None and explanation.rule in ("date", "date-serial")


class _Merge:
    def __init__(
        self,
        original: Table,
        edited: Table,
        columns: Columns,
        rows: Rows,
        order: _DateOrder,
        choose: Choose | None,
        skip: int,
    ):
        self.original = original
        self.edited = edited
        self.columns = columns
        self.rows = rows
        self.order = order
        self.choose = choose
        self.skip = skip  # header rows: 1 or 0
        self.decisions: list[Decision] = []
        self.profiles: dict[int, _Profile] = {}
        self.distinct: dict[tuple[int, int], tuple[set[str], str]] = {}

    def run(self) -> Repair:
        result, raw = [], []
        same_columns = self.columns.pairs == list(range(len(self.original.header)))
        header = [(0,)] * self.skip
        for number, candidates in enumerate([*header, *self.rows.candidates], start=1):
            row = self._merge_row(number, self.edited.rows[number - 1], candidates)
            known = None
            if len(candidates) == 1:
                source = self.original.rows[candidates[0]]
                row = _match_length(row, source)
                if same_columns and row == source:
                    known = self.original.raw[candidates[0]]
            result.append(row)
            raw.append(known)
        return self._report(result, raw)

    def _merge_row(self, number: int, saved: list[str], candidates: tuple[int, ...]) -> list[str]:
        result = list(saved)
        pairs = self.columns.pairs
        for column in range(max(len(saved), len(pairs)) if candidates else len(saved)):
            source = pairs[column] if column < len(pairs) else None
            value = _cell(saved, column)
            decision = self._decide(number, column, source, value, candidates)
            if decision is None:
                continue
            if decision.state is State.CHECK and decision.original is not None and self.choose:
                answer = self.choose(decision)
                if answer:
                    decision = replace(decision, state=State.RESTORED, result=decision.original)
                elif answer is False:
                    decision = replace(decision, state=State.EDIT)
            self.decisions.append(decision)
            if decision.result != value:
                result += [""] * (column + 1 - len(result))
                result[column] = decision.result
        return result

    def _decide(
        self, number: int, column: int, source: int | None, saved: str, candidates: tuple[int, ...]
    ) -> Decision | None:
        """What to say about one cell, or None if there is nothing to say."""

        def decision(state: State, rule: str, reason: str, original: str | None = None) -> Decision:
            result = original if state is State.RESTORED and original is not None else saved
            name = _cell(self.edited.header, column) if self.skip else f"column {column + 1}"
            return Decision(number, column, name, original, saved, result, state, rule, reason)

        if source is None:
            return None
        if not candidates:
            finding = self._profile(source).inspect(saved)
            return decision(*finding) if finding else None
        if len(candidates) > 1:
            originals, reason = self._possible_originals(candidates, source)
            if len(originals) > 1:
                if saved in originals:
                    return None
                return decision(State.CHECK, "ambiguous-row", reason)
        original = _cell(self.original.rows[candidates[0]], source)
        if original == saved:
            return None

        explanation = explain(original, saved, self.order.order)
        if _is_date_damage(explanation) and not self.order.is_certain:
            other = "mdy" if self.order.order == "dmy" else "dmy"
            if not explain(original, saved, other):
                reason = "The file mixes day-month and month-day dates. Choose one with --dates."
                return decision(State.CHECK, "date-order", reason, original)
        if explanation and explanation.certain:
            return decision(State.RESTORED, explanation.rule, explanation.reason, original)
        if explanation:
            reason = "This was a formula. Excel saved a result that Unmangle cannot verify."
            return decision(State.CHECK, explanation.rule, reason, original)
        if hints_at_other_region(original, saved):
            reason = "Excel set to another language may have done this. Did you type it?"
            return decision(State.CHECK, "other-region", reason, original)
        if number > self.skip and (finding := self._profile(source).inspect(saved)):
            return decision(*finding, original)
        reason = "No known Excel conversion gives this value, so it is yours."
        return decision(State.EDIT, "edit", reason, original)

    def _possible_originals(self, candidates: tuple[int, ...], source: int) -> tuple[set[str], str]:
        """Rows that look alike share one tuple object, so a large group is examined only once."""
        group = id(candidates), source
        if group not in self.distinct:
            values = {_cell(self.original.rows[c], source) for c in candidates}
            examples = ", ".join(sorted(values)[:3])
            if len(values) > 3:
                examples += f" or {len(values) - 3:,} more"
            reason = f"Excel made {len(candidates)} rows look alike. This could be: {examples}."
            self.distinct[group] = values, reason
        return self.distinct[group]

    def _profile(self, source: int) -> "_Profile":
        if source not in self.profiles:
            values = [_cell(row, source) for row in self.original.rows[self.skip :]]
            self.profiles[source] = _Profile([v for v in values if v])
        return self.profiles[source]

    def _report(self, result: list[list[str]], raw: list[str | None]) -> Repair:
        original, edited, columns = self.original, self.edited, self.columns
        warnings, notes = list(columns.warnings), []
        if self.rows.order_assumed:
            warnings.append(
                "Excel made rows look alike, so they were paired by position. If you sorted the"
                " file, do not use the result: the values may be in the wrong rows."
            )
        if len(original.rows) > EXCEL_MAX_ROWS == len(edited.rows):
            missing = len(original.rows) - EXCEL_MAX_ROWS
            warnings.append(
                f"Excel can only load {EXCEL_MAX_ROWS:,} rows, so the last {missing:,} rows of the"
                " original are missing from the edited file. Unmangle does not add them back."
            )
        warnings += self._unknown_changes()
        hidden = sum(_hides_an_edit(d) for d in self.decisions)
        if hidden:
            notes.append(
                f"Excel cut the digits of {hidden:,} long numbers, and they are back as they were."
                " If you had changed one of them yourself, type that change again."
            )
        if not self.skip:
            notes.append("The first row looks like data, so columns were paired by position.")
        if self._looks_swapped():
            warnings.append(
                "Every difference looks like damage in the original instead of the edited file."
                " Are the two files in the right order? It is ORIGINAL, then EDITED."
            )
        layout = original.format
        try:
            data = render(result, raw, layout)
        except UnicodeEncodeError:
            notes.append(
                f"Your edits use characters that the original's encoding ({layout.encoding}) cannot"
                " hold, so the result is written as UTF-8 with a byte order mark."
            )
            layout = replace(layout, encoding="utf-8", bom=b"\xef\xbb\xbf")
            data = render(result, raw, layout)
        candidates = self.rows.candidates
        return Repair(
            rows=result,
            data=data,
            format=layout,
            decisions=self.decisions,
            rows_paired=sum(bool(c) for c in candidates),
            rows_added=[n for n, c in enumerate(candidates, start=self.skip + 1) if not c],
            rows_deleted=[row + 1 for row in self.rows.deleted],
            columns_added=[edited.header[b] for b, a in enumerate(columns.pairs) if a is None],
            columns_deleted=[original.header[a] for a in columns.deleted],
            reordered=self.rows.reordered,
            date_order=_ORDER_NAMES[self.order.order],
            warnings=warnings,
            notes=notes,
        )

    def _unknown_changes(self) -> Iterator[str]:
        """People edit some cells. If nearly a whole column changed, we may not know the cause."""
        edits = Counter(d.column for d in self.decisions if d.state is State.EDIT)
        for column, count in edits.items():
            if count >= max(MANY_EDITS, 0.8 * len(self.edited.rows)):
                example = next(d for d in self.decisions if d.column == column)
                yield (
                    f"Nearly every value in column {example.column_name!r} changed, for example"
                    f" {example.original!r} to {example.saved!r}. Unmangle knows no reason, so"
                    " check that you did this."
                )

    def _looks_swapped(self) -> bool:
        if any(d.state is State.RESTORED for d in self.decisions):
            return False
        pairs = [(d.original, d.saved) for d in self.decisions if d.original is not None]
        return bool(pairs) and all(explain(b, a, self.order.order) for a, b in pairs)


def _hides_an_edit(decision: Decision) -> bool:
    """1.23457E+11 stands for many numbers, so a new one that starts the same looks untouched."""
    return (
        decision.state is State.RESTORED
        and decision.rule in ("long-number", "leading-zeros", "plus-sign")
        and _SCIENTIFIC.fullmatch(decision.saved) is not None
    )


def _match_length(row: list[str], source: list[str]) -> list[str]:
    """Excel pads short rows with empty cells. Drop the padding, never a value."""
    length = len(row)
    while length > len(source) and not row[length - 1]:
        length -= 1
    return row[:length]


_SCIENTIFIC = re.compile(r"-?[0-9](\.[0-9]+)?E[+-][0-9]{2,3}")
_NUMERIC_DATE = re.compile(r"([0-9]{1,4})([-/.])[0-9]{1,2}\2([0-9]{4}|[0-9]{1,2})( .*)?")
_DATE_LIKE = re.compile(r"[0-9]{1,2}-[A-Z][a-z]{2}(-[0-9]{2})?|[A-Z][a-z]{2}-[0-9]{2}")


def _date_style(text: str) -> tuple[bool, str] | None:
    """Is the year first, and what is the separator? That tells 2024-03-05 from 5/3/2024."""
    match = _NUMERIC_DATE.fullmatch(text)
    return (len(match[1]) == 4, match[2]) if match else None


class _Profile:
    """What a column's original values look like, to spot damage in values typed since."""

    def __init__(self, values: list[str]):
        self.has_scientific = any(_SCIENTIFIC.fullmatch(v) for v in values)
        self.has_dates = any(_DATE_LIKE.fullmatch(v) for v in values)
        self.has_question_marks = any("??" in v for v in values)
        zero_lengths = {len(v) for v in values if v.startswith("0") and v.isdecimal()}
        uniform = len(zero_lengths) == 1 and all(v.startswith("0") for v in values)
        styles = {_date_style(v) for v in values}
        self.date_style = styles.pop() if len(styles) == 1 else None
        self.lower_case_flags = bool(values) and set(values) <= {"true", "false"}
        self.zero_length = zero_lengths.pop() if uniform and len(values) > 1 else None

    def inspect(self, value: str) -> tuple[State, str, str] | None:
        if _SCIENTIFIC.fullmatch(value) and not self.has_scientific:
            reason = "Excel dropped digits from this new value. They cannot be recovered."
            return State.LOST, "long-number", reason
        if "??" in value and not self.has_question_marks:
            reason = "Excel replaced characters with '?' in this new value. They are lost."
            return State.LOST, "lost-characters", reason
        if _DATE_LIKE.fullmatch(value) and not self.has_dates:
            reason = "This new value looks like text that Excel turned into a date."
            return State.CHECK, "date", reason
        if self.date_style and _date_style(value) not in (None, self.date_style):
            reason = "Excel writes new dates in its own style. The original dates here differ."
            return State.CHECK, "date", reason
        if self.lower_case_flags and value in ("TRUE", "FALSE"):
            reason = "Every original value here is in lower case. Excel writes capitals."
            return State.CHECK, "boolean", reason
        if self.zero_length and value.isdecimal() and len(value) < self.zero_length:
            reason = f"Every original value here has {self.zero_length} digits and starts with 0."
            return State.CHECK, "leading-zeros", reason
        return None
