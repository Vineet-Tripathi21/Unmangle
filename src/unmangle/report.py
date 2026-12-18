"""The result as text for a terminal and as JSON for other programs."""

import json
from dataclasses import asdict
from typing import Any

from unmangle import __version__
from unmangle.repair import Decision, Repair, State

LABELS = {  # icon and word, so that meaning never depends on colour alone
    State.RESTORED: ("↺", "Restored"),
    State.EDIT: ("✎", "Your edit"),
    State.CHECK: ("?", "Check"),
    State.LOST: ("!", "Lost by Excel"),
}
_ANSI = {State.RESTORED: "34", State.EDIT: "32", State.CHECK: "33", State.LOST: "31"}
# What needs a person comes first; restored cells are the bulk and come last.
_IMPORTANCE = (State.LOST, State.CHECK, State.EDIT, State.RESTORED)
_SHOWN = 20
_WIDTH = 24


def by_importance(repair: Repair) -> list[Decision]:
    return sorted(repair.decisions, key=lambda d: (_IMPORTANCE.index(d.state), d.row, d.column))


def verdict(repair: Repair) -> str:
    """The whole result in one sentence."""
    restored, edits = repair.count(State.RESTORED), repair.count(State.EDIT)
    lost = repair.count(State.LOST)
    pending = repair.count(State.CHECK) + len(repair.warnings)
    if not repair.decisions and not repair.warnings:
        return "Nothing to fix: Excel damaged no cells."
    parts = [f"Restored {_plural(restored, 'damaged cell')}", f"kept {_plural(edits, 'edit')}"]
    if pending:
        parts.append(f"{_plural(pending, 'item')} for you to check")
    if lost:
        parts.append(f"{_plural(lost, 'cell')} lost by Excel")
    return ", ".join(parts) + "."


def structure(repair: Repair) -> list[str]:
    """What happened to whole rows and columns."""
    lines = []
    if repair.reordered:
        lines.append("Rows were sorted or moved in Excel; they were matched by content.")
    if repair.rows_added:
        lines.append(f"Rows added (kept): {_numbers(repair.rows_added)}")
    if repair.rows_deleted:
        lines.append(f"Rows deleted (still deleted), by original row: "
                     f"{_numbers(repair.rows_deleted)}")  # fmt: skip
    if repair.columns_added:
        lines.append(f"Columns added (kept): {', '.join(map(printable, repair.columns_added))}")
    if repair.columns_deleted:
        names = ", ".join(map(printable, repair.columns_deleted))
        lines.append(f"Columns deleted (still deleted): {names}")
    return lines + repair.notes


def as_text(repair: Repair, *, colour: bool = False, verbose: bool = False) -> str:
    def paint(text: str, state: State) -> str:
        return f"\x1b[{_ANSI[state]}m{text}\x1b[0m" if colour else text

    lines = [verdict(repair)]
    lines += [paint(f"? {printable(w, 400)}", State.CHECK) for w in repair.warnings]
    lines += [f"  {line}" for line in structure(repair)]
    ordered = by_importance(repair)
    shown = ordered if verbose else ordered[:_SHOWN]
    for state in _IMPORTANCE:
        group = [d for d in shown if d.state is state]
        if group:
            icon, label = LABELS[state]
            lines += ["", paint(f"{icon} {label} ({repair.count(state)})", state)]
            lines += [_line(decision) for decision in group]
    if hidden := len(ordered) - len(shown):
        lines += ["", f"... and {_plural(hidden, 'more cell')}. See all with --verbose or --html."]
    return "\n".join(lines)


def _line(decision: Decision) -> str:
    place = f"row {decision.row}, {printable(decision.column_name) or 'unnamed'}"
    saved = printable(decision.saved) or "(empty)"
    if decision.original is None:
        change = saved
    elif decision.state is State.RESTORED:
        change = f"{saved} -> {printable(decision.original) or '(empty)'}"
    else:
        change = f"{saved} (was {printable(decision.original) or 'empty'})"
    return f"  {place:<24} {change:<42} {printable(decision.reason, 200)}".rstrip()


def as_json(repair: Repair) -> str:
    return json.dumps(as_dict(repair), ensure_ascii=False, indent=2)


def as_dict(repair: Repair) -> dict[str, Any]:
    return {
        "version": __version__,
        "verdict": verdict(repair),
        "needs_review": repair.needs_review,
        "counts": {state.value: repair.count(state) for state in State},
        "rows": {
            "paired": repair.rows_paired,
            "added": repair.rows_added,
            "deleted": repair.rows_deleted,
            "reordered": repair.reordered,
        },
        "columns": {"added": repair.columns_added, "deleted": repair.columns_deleted},
        "date_order": repair.date_order,
        "warnings": repair.warnings,
        "notes": repair.notes,
        "decisions": [asdict(decision) for decision in repair.decisions],
    }


def printable(text: str, width: int = _WIDTH) -> str:
    """Cells are untrusted: an escape sequence in one must not reach the terminal."""
    safe = "".join(c if c.isprintable() else repr(c)[1:-1] for c in text[: width + 1])
    return safe if len(safe) <= width else safe[: width - 3] + "..."


def _plural(count: int, noun: str) -> str:
    return f"{count:,} {noun}{'' if count == 1 else 's'}"


def _numbers(rows: list[int]) -> str:
    text = ", ".join(map(str, rows[:10]))
    return f"{text} and {len(rows) - 10:,} more" if len(rows) > 10 else text
