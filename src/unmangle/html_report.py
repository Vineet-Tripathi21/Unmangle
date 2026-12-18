"""The result as one HTML file that works offline and can be forwarded to anyone.

The page contains no script at all, and its policy forbids any: cells are untrusted text.
"""

from html import escape

from unmangle import __version__
from unmangle.repair import Decision, Repair, State
from unmangle.report import LABELS, by_importance, structure, verdict

MAX_ROWS = 5000  # browsers struggle with much longer tables

_STYLE = """
:root { color-scheme: light dark; --text: #1b1f24; --page: #fff; --soft: #f4f6f8; --line: #d5dae0;
  --muted: #57606a; --restored: #0072b2; --edit: #00785a; --check: #8a5a00; --lost: #b34700; }
@media (prefers-color-scheme: dark) { :root { --text: #e6eaef; --page: #14171b; --soft: #1e2329;
  --line: #363d46; --muted: #a2acb8; --restored: #56b4e9; --edit: #2fc79b; --check: #e69f00;
  --lost: #ff8a4c; } }
* { box-sizing: border-box; }
body { margin: 0 auto; padding: 2rem 1.25rem; max-width: 75rem; color: var(--text);
  background: var(--page); font: 16px/1.5 system-ui, sans-serif; }
h1 { font-size: 1.5rem; line-height: 1.3; margin: 0 0 .25rem; text-wrap: balance; }
.files, footer { color: var(--muted); }
.restored { --state: var(--restored); } .edit { --state: var(--edit); }
.check { --state: var(--check); } .lost { --state: var(--lost); }
fieldset { border: 0; margin: 1.5rem 0 1rem; padding: 0; display: flex; flex-wrap: wrap;
  gap: .5rem; }
legend { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
label { border: 1px solid var(--line); border-radius: 6px; padding: .5rem .9rem; cursor: pointer; }
label b { color: var(--state, inherit); font-size: 1.25rem; margin-right: .3rem; }
label input { accent-color: var(--state, var(--text)); margin: 0 .5rem 0 0; }
label:has(:checked) { background: var(--soft); border-color: var(--state, var(--text)); }
label:has(:focus-visible) { outline: 2px solid var(--restored); outline-offset: 2px; }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: .45rem .7rem; border-bottom: 1px solid var(--line);
  vertical-align: top; }
thead th { border-bottom: 2px solid var(--line); white-space: nowrap; }
td.state { color: var(--state); font-weight: 600; white-space: nowrap; }
td.value { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; white-space: pre-wrap;
  overflow-wrap: anywhere; min-width: 8rem; }
mark { background: color-mix(in srgb, var(--state) 25%, transparent); color: inherit;
  border-radius: 2px; }
td:last-child { min-width: 18rem; }
.empty { color: var(--muted); font-style: italic; }
.warning { border: 1px solid var(--check); border-radius: 6px; padding: .6rem .9rem; }
"""
_FILTERS = "".join(
    f"body:has(#only-{state}:checked) tbody tr:not(.{state}) {{ display: none; }}\n"
    for state in State
)


def as_html(repair: Repair, original_name: str, edited_name: str) -> str:
    warnings = "".join(f'<p class="warning">? {escape(text)}</p>' for text in repair.warnings)
    details = "".join(f"<li>{escape(line)}</li>" for line in structure(repair))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Unmangle report: {escape(edited_name)}</title>
<style>{_STYLE}{_FILTERS}</style>
</head>
<body>
<main>
<h1>{escape(verdict(repair))}</h1>
<p class="files">Compared {escape(edited_name)} with the original {escape(original_name)}.
{repair.rows_paired:,} rows paired.</p>
{warnings}{f"<ul>{details}</ul>" if details else ""}
{_changes(repair) if repair.decisions else ""}
</main>
<footer>
<p>A cell is restored only when Excel's own conversion of the original explains the saved value.
Every cell of the result is either the saved or the original value. Dates were read in
{escape(repair.date_order)} order. Unmangle {__version__}.</p>
</footer>
</body>
</html>
"""


def _changes(repair: Repair) -> str:
    shown = by_importance(repair)[:MAX_ROWS]
    filters = "".join(_filter(state, repair.count(state)) for state in State)
    cut = ""
    if len(repair.decisions) > len(shown):
        cut = (
            f"<p>The first {MAX_ROWS:,} of {len(repair.decisions):,} changes are listed."
            " Use --report json for all of them.</p>"
        )
    return f"""<fieldset><legend>Show</legend>
<label><input type="radio" name="show" id="all" checked><b>{len(repair.decisions):,}</b> All</label>
{filters}</fieldset>
{cut}<div class="scroll"><table>
<thead><tr><th scope="col">Row</th><th scope="col">Column</th><th scope="col">Result</th>
<th scope="col">Original</th><th scope="col">After Excel</th><th scope="col">Why</th></tr></thead>
<tbody>
{"".join(map(_row, shown))}</tbody>
</table></div>"""


def _filter(state: State, count: int) -> str:
    icon, label = LABELS[state]
    return (
        f'<label class="{state}"><input type="radio" name="show" id="only-{state}">'
        f"<b>{count:,}</b> {icon} {label}</label>\n"
    )


def _row(decision: Decision) -> str:
    icon, label = LABELS[decision.state]
    original, saved = _highlight(decision.original, decision.saved)
    return (
        f'<tr class="{decision.state}"><td>{decision.row}</td>'
        f"<td>{escape(decision.column_name)}</td>"
        f'<td class="state">{icon} {label}</td><td class="value">{original}</td>'
        f'<td class="value">{saved}</td><td>{escape(decision.reason)}</td></tr>\n'
    )


def _highlight(original: str | None, saved: str) -> tuple[str, str]:
    """Mark the part that differs: everything between the common start and the common end."""
    if original is None:
        return '<span class="empty">no original</span>', _cell("", saved, "")
    shortest = min(len(original), len(saved))
    start = 0
    while start < shortest and original[start] == saved[start]:
        start += 1
    end = 0
    while end < shortest - start and original[-1 - end] == saved[-1 - end]:
        end += 1

    def marked(text: str) -> str:
        return _cell(text[:start], text[start : len(text) - end], text[len(text) - end :])

    return marked(original), marked(saved)


def _cell(before: str, changed: str, after: str) -> str:
    if not before + changed + after:
        return '<span class="empty">empty</span>'
    middle = f"<mark>{_shorten(changed)}</mark>" if changed else ""
    return _shorten(before) + middle + _shorten(after)


def _shorten(text: str) -> str:
    return escape(text if len(text) <= 500 else f"{text[:500]}... ({len(text):,} characters)")
