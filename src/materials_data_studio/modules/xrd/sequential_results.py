"""Derived views and portable snapshots of sequential Le Bail results."""

from __future__ import annotations

import csv
import json
import math
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from materials_data_studio.core.models import Dataset, PlotStyle
from materials_data_studio.modules.xrd.sequential import (
    CELL,
    MAX_MAP_CELLS,
    Sequence,
    decode_fit_array,
)
from materials_data_studio.modules.xrd.transforms import two_theta_to_d
from materials_data_studio.plotting.palettes import CLASSIC
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec

PALETTE = CLASSIC.series
UNITS = {**dict.fromkeys(CELL[:3], "Å"), **dict.fromkeys(CELL[3:], "deg"),
         "Volume": "Å³", "fwhm": "deg", "wavelength": "Å", "zero_shift": "deg", "Seconds": "s"}
MAP_AXES = ("2θ (deg)", "d (Å)", "Q (Å⁻¹)")
TREND_METRICS = (*CELL, "Volume", "Orthorhombic strain", "a/b", "a/a₀", "b/b₀", "c/c₀", "V/V₀",
                 "fwhm", "eta", "zero_shift", "Rwp", "Rp", "Cycles", "Seconds")


def parse_hkl_overlays(text: str) -> list[tuple[int, int, int]]:
    tracks = []
    for group in re.split(r"[;；\n]+", text.strip()):
        if not group.strip():
            continue
        values = re.fullmatch(r"\s*\(?\s*([+-]?\d+)[\s,]+([+-]?\d+)[\s,]+([+-]?\d+)\s*\)?\s*", group)
        if not values:
            raise ValueError("Enter HKL triples separated by semicolons, e.g. 1 0 0; 1 1 0.")
        hkl = (int(values[1]), int(values[2]), int(values[3]))
        if hkl == (0, 0, 0):
            raise ValueError("The reflection 0 0 0 cannot be overlaid.")
        if hkl not in tracks:
            tracks.append(hkl)
    return tracks


def reflection_tracks(requested, rows, results, axis) -> list[CurveSpec]:
    tracks = {hkl: defaultdict(list) for hkl in requested}
    for row, condition in rows:
        record = results.get(row.dataset_id)
        if not record or record.get("status") not in ("Accepted", "Review required"):
            continue
        key = (row.branch, row.segment, record["phase_id"])
        coordinates = {}
        for group in record["fit"]["groups"]:
            if not group["enabled"]:
                continue
            d = group["fitted_d_a"]
            coordinate = group["fitted_two_theta_deg"] if axis == MAP_AXES[0] else (
                d if axis == MAP_AXES[1] else 2 * math.pi / d if d > 0 else math.nan)
            for member in group["reflections"]:
                for hkl in (member["hkl"], *member["member_hkls"]):
                    coordinates.setdefault(tuple(hkl), coordinate)
        for hkl, branches in tracks.items():
            branches[key].append((coordinates.get(hkl, math.nan), condition))

    curves = []
    for index, (hkl, branches) in enumerate(tracks.items()):
        points = []
        for branch in branches.values():
            points.extend([*branch, (math.nan, math.nan)])
        if not points:
            continue
        xy = np.asarray(points, dtype=float)
        x, y = xy[:, 0], xy[:, 1]
        if np.isfinite(x).any():
            curves.append(CurveSpec(x, y, "(" + " ".join(map(str, hkl)) + ")",
                PlotStyle(color=PALETTE[index % len(PALETTE)], marker="o", marker_size=4,
                          line_style=("-", "--", ":", "-.")[(index // len(PALETTE)) % 4])))
    return curves


def series_rows(sequence: Sequence, datasets: dict[str, Dataset]) -> list[dict[str, Any]]:
    reference = sequence.results.get(sequence.reference_id)
    reference = reference if reference and reference["status"] == "Accepted" else None
    rows = []
    for i, row in enumerate(sequence.patterns, 1):
        result = sequence.results.get(row.dataset_id, {})
        ds = datasets.get(row.dataset_id)
        values, errors = dict(result.get("values", {})), dict(result.get("errors", {}))
        for label, key in (("a/a₀", "a"), ("b/b₀", "b"), ("c/c₀", "c"), ("V/V₀", "Volume")):
            base = reference["values"].get(key) if reference else None
            if key not in values or base is None or not math.isfinite(base) or not base:
                continue
            values[label] = values[key] / base
            numerator, denominator = errors.get(key), reference["errors"].get(key) if reference else None
            if numerator is not None and denominator is not None:
                errors[label] = 0.0 if row.dataset_id == sequence.reference_id else math.hypot(
                    numerator / base, values[key] * denominator / base**2)
        rows.append({
            "Order": i, "Dataset": ds.display_name if ds else row.dataset_id, "dataset_id": row.dataset_id,
            "Condition": row.condition, "Condition name": sequence.variable, "Condition unit": sequence.unit,
            "Branch": row.branch, "Segment": row.segment,
            "Phase": result.get("phase_id") or sequence.effective(row).phase_id,
            "Status": result.get("status", "Pending"), "Revision": result.get("revision", ""),
            "Source SHA-256": result.get("checksum", ""), "Seed revisions": " | ".join(result.get("dependencies", [])),
            "Warnings": " | ".join(result.get("warnings", [])), **values,
            **{f"{key} error": value for key, value in errors.items()},
        })
    return rows


def trend_sequences(active: Sequence, sequences: list[Sequence], compare: bool) -> list[Sequence]:
    selected = [active]
    if compare:
        selected.extend(s for s in sequences if s is not active and (s.variable, s.unit) == (active.variable, active.unit))
    return selected


def trends(sequences: list[Sequence], datasets: dict[str, Dataset], metric: str, show_review: bool) -> PlotSpec:
    curves = []
    active = sequences[0]
    scale_label = f"{active.variable} ({active.unit})" if active.unit else active.variable
    unit = UNITS.get(metric)
    for sequence in sequences:
        by_branch = defaultdict(list)
        for row in series_rows(sequence, datasets):
            state = row["Status"]
            allowed = state == "Accepted" or (show_review and state == "Review required")
            if allowed and row["Condition"] is not None and math.isfinite(row.get(metric, math.nan)):
                by_branch[(row["Branch"], row["Segment"], row["Phase"])].append(row)
        for key, branch in by_branch.items():
            name = " / ".join(filter(None, (sequence.name, *key[:2])))
            color = PALETTE[len(curves) % len(PALETTE)]
            for status in ("Accepted", "Review required"):
                points = [row for row in branch if row["Status"] == status]
                if not points:
                    continue
                curves.append(CurveSpec(np.array([r["Condition"] for r in points]),
                                        np.array([r[metric] for r in points]),
                                        name if status == "Accepted" else name + " · review",
                                        PlotStyle(color=color, marker="o", marker_size=5,
                                                  line_style="-" if status == "Accepted" else "none",
                                                  marker_fill_color=color if status == "Accepted" else "#00000000"),
                                        error_y=np.array([r.get(f"{metric} error") if r.get(f"{metric} error") is not None
                                                          else np.nan for r in points])))
    return PlotSpec(scale_label, f"{metric} ({unit})" if unit else metric, curves, grid_enabled=True)


@lru_cache(maxsize=8)
def _condition_plan(coords: tuple[float, ...], step: float, count: int):
    axis = np.asarray(coords)
    samples = axis[0] + step * np.arange(count)
    upper = np.searchsorted(axis, samples, side="right").clip(1, axis.size - 1)
    lower = upper - 1
    return samples, lower, upper, (samples-axis[lower]) / (axis[upper]-axis[lower])


def _condition_map(matrix, coordinates, step, count):
    # Cache only bounded, immutable geometry. Intensities may change in place.
    plan = _condition_plan if count + len(coordinates) <= 16384 else _condition_plan.__wrapped__
    samples, lo, hi, weight = plan(tuple(coordinates), step, count)
    result = np.empty((count, matrix.shape[1]))
    block = max(1, 65536 // matrix.shape[1])
    for start in range(0, count, block):
        rows = slice(start, start + block)
        left = matrix[lo[rows]]
        out = result[rows]
        np.subtract(matrix[hi[rows]], left, out=out)
        out *= weight[rows, None]
        out += left
        # Preserve finite samples next to excluded (NaN) ranges.
        exact = samples[rows] == coordinates[lo[rows]]
        out[exact] = left[exact]
        right = samples[rows] == coordinates[hi[rows]]
        out[right] = matrix[hi[rows][right]]
        out[samples[rows] > coordinates[-1]] = np.nan
    return samples.copy(), result


def diffraction_map(sequence: Sequence, datasets: dict[str, Dataset], field: str, branch: str,
                    *, measured_conditions: bool = True, axis: str = MAP_AXES[0],
                    condition_step: float | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Resample in 2θ only. Rows retain actual measurement coordinates or order."""
    rows = [(i, row) for i, row in enumerate(sequence.patterns, 1) if row.enabled and (not branch or branch == row.branch)]
    if condition_step is not None and (not measured_conditions or len({row.branch for _, row in rows}) > 1
                                        or not math.isfinite(condition_step) or condition_step <= 0):
        raise ValueError("Interpolation requires a positive step and one branch with measured conditions.")
    spectra: list[tuple[float, np.ndarray, np.ndarray, bool]] = []
    ranges: list[tuple[float, float]] = []
    for i, row in rows:
        if measured_conditions and row.condition is None:
            continue
        coordinate = float(row.condition) if measured_conditions and row.condition is not None else float(i)
        record = sequence.results.get(row.dataset_id)
        dataset = datasets.get(row.dataset_id)
        if field == "Observed":
            if dataset is None:
                continue
            x, values = (np.asarray(dataset.raw_data[key], dtype=float) for key in ("x", "intensity"))
        else:
            if not record or not record.get("fit") or record["status"] not in ("Accepted", "Review required"):
                continue
            arrays = record["fit"]["arrays"]
            name = field.lower()
            x = decode_fit_array("x", arrays["x"])
            values = np.where(decode_fit_array("fit_mask", arrays["fit_mask"]),
                              decode_fit_array(name, arrays[name]), np.nan)
        if axis != MAP_AXES[0]:
            value = record.get("values", {}).get("wavelength") if record and record["status"] in ("Accepted", "Review required") else None
            if value is None and dataset is not None:
                value = dataset.metadata.get("wavelength_a")
            if value is None or not math.isfinite(float(value)) or float(value) <= 0:
                raise ValueError("Set the wavelength for each pattern to use d or Q.")
            d = two_theta_to_d(x, float(value))
            x = d if axis == MAP_AXES[1] else 2 * np.pi / d
        finite = np.isfinite(x)
        count = np.count_nonzero(finite)
        if count >= 2:
            complete = count == x.size
            finite_x = x if complete else x[finite]
            ranges.append((float(np.min(finite_x)), float(np.max(finite_x))))
            spectra.append((coordinate, x, values, complete))
    if not spectra:
        raise ValueError("No compatible patterns are available for this map.")
    spectra.sort(key=lambda row: row[0])
    coordinates = np.array([row[0] for row in spectra])
    if np.any(np.diff(coordinates) <= 0):
        raise ValueError("Conditions repeat in this map. Choose a branch or use acquisition order.")
    lo, hi = min(r[0] for r in ranges), max(r[1] for r in ranges)
    if hi <= lo:
        raise ValueError("The map needs an increasing diffraction range.")
    grid_count = len(coordinates)
    if condition_step is not None and len(coordinates) > 1:
        grids = (coordinates[-1] - coordinates[0]) / condition_step
        if grids >= MAX_MAP_CELLS // 2:
            raise ValueError("The interpolation step would create too many map rows.")
        grid_count = int(grids) + 1
    width = max(2, min(2048, MAX_MAP_CELLS // max(len(spectra), grid_count)))
    grid = np.linspace(lo, hi, width)
    matrix = np.empty((len(spectra), width))
    for i, (_coordinate, x, values, complete) in enumerate(spectra):
        if complete and np.all(x[1:] > x[:-1]):
            ordered_x, ordered_values = x, values
        elif complete and np.all(x[1:] < x[:-1]):
            ordered_x, ordered_values = x[::-1], values[::-1]
        else:
            order = np.argsort(x)
            order = order[np.isfinite(x[order])]
            ordered_x, ordered_values = x[order], values[order]
        matrix[i] = np.interp(grid, ordered_x, ordered_values, left=np.nan, right=np.nan)
    if condition_step is not None and len(coordinates) > 1:
        coordinates, matrix = _condition_map(matrix, coordinates, condition_step, grid_count)
    return grid, coordinates, matrix


def csv_summary(path: Path, rows: list[dict[str, Any]]) -> None:
    names = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=names)
        writer.writeheader()
        writer.writerows(rows)


def pattern_curves(fit, label):
    curves = [CurveSpec(fit.x, values, label(name), PlotStyle(color=color, line_style=line,
                  marker="o" if name == "Observed" else "none", marker_size=2,
                  line_width=1.5 if name == "Calculated" else 1.0))
              for name, values, color, line in (("Observed", fit.observed, CLASSIC.observed, "none"),
                                                ("Calculated", fit.calculated, CLASSIC.fit, "-"),
                                                ("Background", fit.background, CLASSIC.background, "-"))]
    residual = CurveSpec(fit.x, np.where(fit.fit_mask, fit.residual, np.nan), label("Residual"),
                         PlotStyle(color=CLASSIC.residual))
    return curves, [residual]


def preview_curves(fit, label):

    curves, residual = pattern_curves(fit, label)
    ticks = np.array([group.fitted_two_theta_deg for group in fit.groups if group.enabled and math.isfinite(group.fitted_two_theta_deg)])
    if len(ticks):
        floor = float(np.nanmin(fit.observed))
        curves.append(CurveSpec(ticks, np.full_like(ticks, floor), label("Reflections"),
                                PlotStyle(color=CLASSIC.background, line_style="none", marker="|", marker_size=6)))
    return curves, residual


def pattern_snapshot(fit):
    from dataclasses import replace

    from materials_data_studio.tools.graph_workflows import from_plot_spec

    curves, residual = pattern_curves(fit, str)
    document = from_plot_spec(PlotSpec("2θ (deg)", "Intensity", [*curves, *residual]))
    fitted = np.concatenate([curve.y[np.isfinite(curve.y)] for curve in curves])
    errors = residual[0].y[np.isfinite(residual[0].y)]
    if fitted.size and errors.size:
        floor, ceiling = float(np.min(fitted)), float(np.max(fitted))
        gap = .06 * (ceiling - floor)
        if gap <= 0:
            gap = .06 * max(abs(floor), float(np.max(np.abs(errors))), 1.)
        offset = min(-gap, floor - float(np.max(errors)) - gap)
        if np.isfinite(offset):
            graph, = document.current.graphs
            document.current.graphs = (replace(graph, traces=(
                *graph.traces[:-1], replace(graph.traces[-1], offset=(0., offset)),
            )),)
    return document


def graph_snapshot(sequence: Sequence, rows: list[dict[str, Any]], plot: PlotSpec | None = None):
    from materials_data_studio.plotting.igor_export import GraphExportWave
    from materials_data_studio.tools.graph_workflows import from_plot_spec
    from materials_data_studio.tools.pxp_model import PxpTable

    values = []
    for name in dict.fromkeys(key for row in rows for key in row):
        column = [row.get(name) for row in rows]
        numeric = all(value is None or isinstance(value, (float, int)) for value in column)
        if numeric and not any(value is not None for value in column):
            continue
        data = np.array([value if value is not None else (np.nan if numeric else "") for value in column],
                        dtype=float if numeric else str)
        note = json.dumps({"sequence_id": sequence.sequence_id, "sequence_name": sequence.name, "column": name})
        wave_name = re.sub(r"[^\w]+", "_", name).strip("_")
        values.append(GraphExportWave(wave_name, data, "Sequence", sequence.unit if name == "Condition" else UNITS.get(name, ""), note))
    document = from_plot_spec(plot or PlotSpec("", ""), extra_waves=values)
    table_columns = tuple(wave.igor_path for wave in (document.current.waves or ()) if wave.igor_path.startswith("root:Data:Sequence:"))
    if table_columns:
        document.current.tables = (*(document.current.tables or ()), PxpTable("Sequence results", table_columns))
    return document


def map_edges(x):
    if len(x) == 1:
        return np.array([x[0] - .5, x[0] + .5])
    return np.r_[x[0] - (x[1] - x[0]) / 2, (x[1:] + x[:-1]) / 2, x[-1] + (x[-1] - x[-2]) / 2]

def map_levels(z, field):
    finite = z[np.isfinite(z)]
    levels = (float(np.min(finite)), float(np.max(finite))) if finite.size else (0., 1.)
    if field == "Residual":
        limit = max(abs(levels[0]), abs(levels[1]), 1e-12)
        levels = (-limit, limit)
    if levels[0] == levels[1]:
        levels = levels[0] - .5, levels[1] + .5
    return levels


def map_rows(sequence, branch, order_axis):
    for order, row in enumerate(sequence.patterns, 1):
        if row.enabled and (not branch or row.branch == branch):
            coordinate = float(order) if order_axis else row.condition
            if coordinate is not None:
                yield row, coordinate

def map_snapshot(data, axis, label, tracks, field, levels=None):
    from materials_data_studio.tools.graph_waves import empty_document, make_wave
    from materials_data_studio.tools.graph_workflows import from_plot_spec
    from materials_data_studio.tools.pxp_model import (
        PxpAnnotationStyle,
        PxpAxis,
        PxpGraph,
        PxpGraphStyle,
        PxpImage,
    )

    x, y, z = data
    document = from_plot_spec(PlotSpec(axis, label, tracks)) if tracks else empty_document()
    overlay = document.current.graphs[0] if document.current.graphs else None
    x_edges = make_wave("DiffractionCoordinateEdges", map_edges(x))
    y_edges = make_wave("ConditionEdges", map_edges(y))
    intensity = make_wave("Diffraction", z.T.copy())
    document.current.waves = (
        *(document.current.waves or ()), x_edges, y_edges, intensity,
        make_wave("DiffractionCoordinate", x.copy()), make_wave("Condition", y.copy())
    )
    residual = field == "Residual"
    levels = map_levels(z, field) if levels is None else levels
    document.current.graphs = (
        PxpGraph("Diffraction map", traces=overlay.traces if overlay else (),
                 axes=(PxpAxis("bottom", axis), PxpAxis("left", label)),
                 legend_raw=overlay.legend_raw if overlay else "",
                 style=PxpGraphStyle(margins=(("right", 72.),)),
                 images=(PxpImage(intensity.igor_path, x_wave=x_edges.igor_path, y_wave=y_edges.igor_path,
                                  color_table="ColdWarm" if residual else "Viridis", color_range=levels,
                                  colorbar_visible=True,
                                  colorbar_style=PxpAnnotationStyle(anchor="LC", x_percent=103, width=10.)),)),
    )
    return document
