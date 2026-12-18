"""Numeric conversion and copy-on-edit semantics shared by both table editors."""

from typing import Any

import numpy as np


def convert_value(values: np.ndarray, value: Any) -> Any:
    kind = values.dtype.kind
    converted: Any = (
        str(value) if kind in "SU" else complex(value) if kind == "c" else float(value)
    )
    if kind in "biu":
        if not np.isfinite(converted) or int(converted) != converted:
            raise ValueError("Invalid integer value.")
        if (
            kind != "b"
            and not np.iinfo(values.dtype).min
            <= converted
            <= np.iinfo(values.dtype).max
        ):
            raise ValueError("Invalid integer value.")
        if kind == "b" and converted not in {0, 1}:
            raise ValueError("Invalid integer value.")
        converted = int(converted)
    return converted


def edited_array(values: np.ndarray, edits: dict[tuple[int, int], Any]) -> np.ndarray:
    dtype = values.dtype
    if dtype.kind in "SU":
        width = max(
            [
                dtype.itemsize // (4 if dtype.kind == "U" else 1),
                *(len(str(v)) for v in edits.values()),
            ]
        )
        dtype = np.dtype(f"U{width}")
    if values.size * dtype.itemsize > 512 * 1024**2:
        raise ValueError("Edited column exceeds the 512 MiB memory safety limit")
    result = np.array(values, dtype=dtype, copy=True)
    for (row, column), value in edits.items():
        if result.ndim == 1:
            result[row] = value
        else:
            result[row, column] = value
    return result
