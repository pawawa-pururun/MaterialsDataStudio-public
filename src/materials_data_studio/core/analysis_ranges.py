"""Parse excluded ranges for both analysis interfaces."""

import math
import re

_ENDPOINT = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_EXCLUDED_PAIR = re.compile(rf"\s*({_ENDPOINT})\s*[-–]\s*({_ENDPOINT})\s*")


def parse_excluded_ranges(text: str) -> tuple[tuple[float, float], ...]:
    """Read comma-separated angular ranges without treating a minus sign as a separator."""
    if not text.strip():
        return ()
    ranges = []
    for part in text.split(","):
        match = _EXCLUDED_PAIR.fullmatch(part)
        if match is None:
            raise ValueError("Excluded ranges must use comma-separated minimum-maximum pairs.")
        lower, upper = map(float, match.groups())
        if not math.isfinite(lower) or not math.isfinite(upper) or lower >= upper:
            raise ValueError("Excluded range minimum must be smaller than maximum.")
        ranges.append((lower, upper))
    return tuple(ranges)
