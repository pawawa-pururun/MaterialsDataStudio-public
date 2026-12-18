"""Shared document operations for desktop and native clients."""

from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

import numpy as np

from materials_data_studio.core.export import sanitize_column_name
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec


def figure_export_spec(
    spec: PlotSpec, width: float, height: float, dpi: int, transparent: bool,
    *, view_range: list[list[float]] | None = None,
) -> PlotSpec:
    """Apply export dimensions and an optional interactive range to the shared plot."""
    x_range, y_range = spec.x_range, spec.y_range
    if view_range is not None:
        ranges = []
        for values, logarithmic in zip(view_range, (spec.x_log_scale, spec.y_log_scale), strict=True):
            if logarithmic:
                values = [float(np.power(10.0, np.clip(value, -300.0, 300.0))) for value in values]
            ranges.append((float(values[0]), float(values[1])))
        x_range, y_range = ranges
    return replace(spec, x_range=x_range, y_range=y_range, figure_width_cm=width,
                   figure_height_cm=height, dpi=dpi, transparent=transparent)


def _unique_curve_names(curves: list[CurveSpec]) -> list[str]:
    names: list[str] = []
    counts: dict[str, int] = {}
    for index, curve in enumerate(curves, start=1):
        try:
            base = sanitize_column_name(curve.style.legend_text or curve.label)
        except ValueError:
            base = f"Curve_{index}"
        counts[base] = counts.get(base, 0) + 1
        names.append(base if counts[base] == 1 else f"{base}_{counts[base]}")
    return names


def export_plot_curves(path: Path, spec: PlotSpec, selected_indices: list[int]) -> None:
    """Write selected plotted curves as paired x/y columns, padding shorter curves."""
    if path.suffix.lower() not in {".csv", ".tsv"}:
        raise ValueError("Interactive data export supports CSV and TSV files.")
    curves = [spec.curves[index] for index in selected_indices]
    if not curves:
        raise ValueError("Select at least one curve to export.")
    names = _unique_curve_names(curves)
    delimiter = "," if path.suffix.lower() == ".csv" else "\t"
    from materials_data_studio.core.native_numeric_text import write_columns

    row_count = max(len(curve.x) for curve in curves)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter, lineterminator="\n")
        headers: list[str] = []
        for name in names:
            headers.extend((f"{name}_x", f"{name}_y"))
        writer.writerow(headers)
        if write_columns(handle, [column for curve in curves for column in (curve.x, curve.y)], delimiter):
            return
        for row in range(row_count):
            values: list[str | float] = []
            for curve in curves:
                if row < len(curve.x):
                    values.extend((float(curve.x[row]), float(curve.y[row])))
                else:
                    values.extend(("", ""))
            writer.writerow(values)
