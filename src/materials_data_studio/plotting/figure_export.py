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
    if path.suffix.lower() not in {".csv", ".tsv", ".itx"}:
        raise ValueError("Interactive data export supports CSV, TSV and ITX files.")
    curves = [spec.curves[index] for index in selected_indices]
    if not curves:
        raise ValueError("Select at least one curve to export.")
    from materials_data_studio.core.native_numeric_text import write_columns

    names = _unique_curve_names(curves)
    if path.suffix.lower() == ".itx":
        # Each pair keeps its own length. Classic Igor names allow 31 characters.
        used: set[str] = set()
        with path.open("w", encoding="ascii", newline="\n") as handle:
            handle.write("IGOR\n")
            for curve, base in zip(curves, names, strict=True):
                name = base[:29]
                counter = 1
                while name.lower() in used:
                    counter += 1
                    suffix = f"_{counter}"
                    name = base[:29-len(suffix)] + suffix
                used.add(name.lower())
                handle.write(f"WAVES/D {name}_x {name}_y\nBEGIN\n")
                if write_columns(handle, [curve.x, curve.y], "\t"):
                    handle.write("END\n")
                    continue
                for start in range(0, len(curve.x), 8192):
                    part = slice(start, start + 8192)
                    np.savetxt(handle, np.column_stack((curve.x[part], curve.y[part])), fmt="%.17g", delimiter="\t")
                handle.write("END\n")
        return
    delimiter = "," if path.suffix.lower() == ".csv" else "\t"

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
