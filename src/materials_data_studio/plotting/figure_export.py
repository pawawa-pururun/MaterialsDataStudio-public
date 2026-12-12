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


def analysis_view_range(spec: PlotSpec, *, custom_plot: bool = False, heat_capacity: bool = False) -> list[list[float]]:
    """Reproduce the default offscreen view's data, stroke and fractional margins.

    The previous analysis service used a fixed 640 × 480 canvas. Its axis labels
    left 564.2 × 394.2 points for data. Explicit ranges always take precedence.
    """
    # Preserve the original per-panel insets independently of label text.
    plot_width = 561.8 if heat_capacity else 564.2
    plot_height = 424.2 if custom_plot else 394.2
    bounds = []
    for axis, length, override, logarithmic in (
        ("x", plot_width, spec.x_range, spec.x_log_scale), ("y", plot_height, spec.y_range, spec.y_log_scale),
    ):
        if override is not None:
            bounds.append([float(np.log10(v)) if logarithmic else float(v) for v in override])
            continue
        extents = []
        for curve in spec.curves:
            values = np.asarray(getattr(curve, axis), dtype=float)
            values = values[np.isfinite(values)]
            if logarithmic:
                values = np.log10(values[values > 0])
            if values.size:
                style = curve.style
                width = style.line_width if style.line_style.lower() != "none" else 0
                if not width and style.marker.lower() != "none":
                    size = float(np.max(curve.marker_sizes)) if curve.marker_sizes is not None else style.marker_size
                    width = max(width, size + style.marker_edge_width)
                extents.append((float(values.min()), float(values.max()), width * 0.7072))
        if not extents:
            bounds.append([0., 1.])
            continue
        low, high = min(e[0] for e in extents), max(e[1] for e in extents)
        if low == high:
            bounds.append([low - .5, high + .5])
            continue
        scale = (high - low) / length
        low = min(a - pad * scale for a, _, pad in extents)
        high = max(b + pad * scale for _, b, pad in extents)
        margin = (high - low) / length**.5
        bounds.append([low - margin, high + margin])
    return bounds
