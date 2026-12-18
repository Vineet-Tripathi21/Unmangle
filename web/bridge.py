"""What the web page asks of Unmangle. Runs in the visitor's browser, inside Pyodide."""

import json
from base64 import b64encode

from unmangle.csvfile import parse_table
from unmangle.errors import UnmangleError
from unmangle.html_report import as_html
from unmangle.repair import Decision, repair
from unmangle.report import as_dict, by_importance, structure

MAX_LISTED = 2000  # the page shows this many changes; the downloads contain all of them


def compare(original: bytes, edited: bytes, names: list[str], answers: str = "{}") -> str:
    """Repair `edited` and return JSON for the page.

    `answers` maps "row,column" to true (use the original) or false (keep the saved value).
    """
    chosen: dict[str, bool] = json.loads(answers)

    def choose(decision: Decision) -> bool | None:
        return chosen.get(f"{decision.row},{decision.column}")

    try:
        tables = [parse_table(bytes(d), n) for d, n in zip((original, edited), names, strict=True)]
        result = repair(*tables, choose=choose)
    except UnmangleError as error:
        return json.dumps({"error": str(error)})
    except MemoryError:
        return json.dumps({"error": "These files are too large for a browser. Use the command."})
    listed = by_importance(result)[:MAX_LISTED]
    return json.dumps(
        as_dict(result)
        | {
            "decisions": [
                {
                    "row": d.row,
                    "column": d.column,
                    "column_name": d.column_name,
                    "original": d.original,
                    "saved": d.saved,
                    "state": d.state.value,
                    "reason": d.reason,
                }
                for d in listed
            ],
            "total": len(result.decisions),
            "structure": structure(result),
            "file": b64encode(result.data).decode(),
            "report": as_html(result, *names),
        }
    )
