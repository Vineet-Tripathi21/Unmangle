"""The common shape of what Excel understands from a cell."""

from collections.abc import Callable, Hashable
from dataclasses import dataclass

# Excel only converts short cells; this also keeps hostile megabyte-long "numbers" cheap.
MAX_CONVERTIBLE = 255


@dataclass(frozen=True)
class Reading:
    """The value Excel takes from a cell's text."""

    rule: str
    key: Hashable  # equal for the original and for anything Excel saves it as
    shown_by: Callable[[str], bool]  # could this saved text be how Excel shows the value?
    certain: bool = True
