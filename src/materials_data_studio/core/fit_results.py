"""Fit result values shared by the native and Qt inspectors."""

from math import isfinite
from typing import NamedTuple


class ResultRow(NamedTuple):
    parameter: str
    value: str | float | None
    error: float | None = None
    unit: str = ""
    state: str = ""


def _display(value: str | float | None, digits: int) -> str:
    if isinstance(value, str):
        return value
    return format(value, f".{digits}g") if value is not None and isfinite(value) else "—"
