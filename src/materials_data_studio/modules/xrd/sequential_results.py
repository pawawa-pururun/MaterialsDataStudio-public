"""Derived views and portable snapshots of sequential Le Bail results."""

from __future__ import annotations

import csv
import json
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from materials_data_studio.core.models import Dataset, PlotStyle
from materials_data_studio.modules.xrd.sequential import CELL, MAX_MAP_CELLS, Sequence, read_fit
from materials_data_studio.modules.xrd.transforms import two_theta_to_d
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec

PALETTE = ("#087F8C", "#BF8029", "#7B56A0", "#3477C4", "#AD4058", "#3F8459")
UNITS = {**dict.fromkeys(CELL[:3], "Å"), **dict.fromkeys(CELL[3:], "deg"),
         "Volume": "Å³", "fwhm": "deg", "wavelength": "Å", "zero_shift": "deg", "Seconds": "s"}
MAP_AXES = ("2θ (deg)", "d (Å)", "Q (Å⁻¹)")
TREND_METRICS = (*CELL, "Volume", "Orthorhombic strain", "a/b", "a/a₀", "b/b₀", "c/c₀", "V/V₀",
                 "fwhm", "eta", "zero_shift", "Rwp", "Rp", "Cycles", "Seconds")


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


def diffraction_map(sequence: Sequence, datasets: dict[str, Dataset], field: str, branch: str,
                    *, measured_conditions: bool = True, axis: str = MAP_AXES[0],
                    condition_step: float | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Resample in 2θ only. Rows retain actual measurement coordinates or order."""
    rows = [(i, row) for i, row in enumerate(sequence.patterns, 1) if row.enabled and (not branch or branch == row.branch)]
    if condition_step is not None and (not measured_conditions or len({row.branch for _, row in rows}) > 1
                                        or not math.isfinite(condition_step) or condition_step <= 0):
        raise ValueError("Interpolation requires a positive step and one branch with measured conditions.")
    spectra: list[tuple[float, np.ndarray, np.ndarray]] = []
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
            fit = read_fit(record)
            if fit is None or record is None or record["status"] not in ("Accepted", "Review required"):
                continue
            x, values = fit.x, np.where(fit.fit_mask, getattr(fit, field.lower()), np.nan)
        if axis != MAP_AXES[0]:
            value = record.get("values", {}).get("wavelength") if record and record["status"] in ("Accepted", "Review required") else None
            if value is None and dataset is not None:
                value = dataset.metadata.get("wavelength_a")
            if value is None or not math.isfinite(float(value)) or float(value) <= 0:
                raise ValueError("Set the wavelength for each pattern to use d or Q.")
            d = two_theta_to_d(x, float(value))
            x = d if axis == MAP_AXES[1] else 2 * np.pi / d
        finite = np.isfinite(x)
        if np.count_nonzero(finite) >= 2:
            ranges.append((float(np.min(x[finite])), float(np.max(x[finite]))))
            spectra.append((coordinate, x, values))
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
    for i, (_coordinate, x, values) in enumerate(spectra):
        order = np.argsort(x)
        finite_x = np.isfinite(x[order])
        matrix[i] = np.interp(grid, x[order][finite_x], values[order][finite_x], left=np.nan, right=np.nan)
    if condition_step is not None and len(coordinates) > 1:
        samples = coordinates[0] + condition_step * np.arange(grid_count)
        matrix = np.column_stack([np.interp(samples, coordinates, col, left=np.nan, right=np.nan) for col in matrix.T])
        coordinates = samples
    return grid, coordinates, matrix


def csv_summary(path: Path, rows: list[dict[str, Any]]) -> None:
    names = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=names)
        writer.writeheader()
        writer.writerows(rows)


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
