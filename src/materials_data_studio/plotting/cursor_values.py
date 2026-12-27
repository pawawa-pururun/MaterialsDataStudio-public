"""Intersections in displayed coordinates, shared by the desktop and SwiftUI."""
from __future__ import annotations

import numpy as np


def intersections(cache: dict, key: int, px: np.ndarray, py: np.ndarray,
                  x: float, mouse_y: float, tolerance: float, markers_only: bool) -> list[float]:
    entry = cache.get(key)
    if entry is None or entry[0] is not px or entry[1] is not py:
        valid = np.flatnonzero(np.isfinite(px) & np.isfinite(py))
        valid_x = px if valid.size == px.size and px.flags.c_contiguous else px[valid]
        descending = bool(np.all(valid_x[:-1] >= valid_x[1:]))
        monotonic = descending or bool(np.all(valid_x[:-1] <= valid_x[1:]))
        if descending:
            valid = valid[::-1]
            valid_x = valid_x[::-1]
        elif not monotonic:
            order = np.argsort(valid_x, kind="stable")
            valid, valid_x = valid[order], valid_x[order]
        entry = cache[key] = (px, py, valid_x, valid, monotonic)
    _, _, sorted_x, indices, monotonic = entry
    if not len(indices) or not sorted_x[0] - tolerance <= x <= sorted_x[-1] + tolerance:
        return []
    right = int(np.searchsorted(sorted_x, x))
    if markers_only:
        start = int(np.searchsorted(sorted_x, x - tolerance))
        stop = int(np.searchsorted(sorted_x, x + tolerance, side="right"))
        return py[indices[start:stop]].tolist()
    if monotonic:
        stop = int(np.searchsorted(sorted_x, x, side="right"))
        nearby = indices[max(0, right - 1):stop + 1]
        adjacent = np.abs(np.diff(nearby)) == 1
        left, right_indices = nearby[:-1][adjacent], nearby[1:][adjacent]
    else:
        crosses = ((px[:-1] <= x) & (x <= px[1:])) | ((px[1:] <= x) & (x <= px[:-1]))
        left = np.flatnonzero(crosses & np.isfinite(py[:-1]) & np.isfinite(py[1:]))
        right_indices = left + 1
    x0, x1 = px[left], px[right_indices]
    y0, y1 = py[left], py[right_indices]
    regular = x0 != x1
    fraction = np.divide(x - x0, x1 - x0, out=np.zeros_like(x0, dtype=float), where=regular)
    values = np.where(regular, y0 + fraction * (y1 - y0), np.clip(mouse_y, np.minimum(y0, y1), np.maximum(y0, y1)))
    return values.tolist()
