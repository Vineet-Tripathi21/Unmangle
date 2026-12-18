from unmangle.csvfile import parse_table
from unmangle.repair import Repair, State, repair


def fix(original: str | bytes, edited: str | bytes, **options) -> Repair:
    def table(content, name):
        data = content.encode() if isinstance(content, str) else content
        return parse_table(data, name)

    return repair(table(original, "original.csv"), table(edited, "edited.csv"), **options)


def states(result: Repair) -> dict[tuple[int, str], State]:
    return {(d.row, d.column_name): d.state for d in result.decisions}
