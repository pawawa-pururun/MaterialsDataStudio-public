"""Native figure gestures, panel composition, styling, preflight and table operations."""
from __future__ import annotations

import json
import math
import re
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np

from materials_data_studio.plotting.colors import igor_color
from materials_data_studio.plotting.palettes import FIGURE_PALETTES, series_colors
from materials_data_studio.tools.graph_cells import DocumentTable, edited_wave
from materials_data_studio.tools.graph_controller import GraphController
from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_waves import put_waves
from materials_data_studio.tools.pxp_model import (
    PxpAnnotation,
    PxpAnnotationStyle,
    PxpAxisStyle,
    PxpGraph,
    PxpLayoutItem,
)
from materials_data_studio.tools.pxp_render import annotation_offsets

STYLE_SCHEMA = "mdsstyle/1"

_SUPERSCRIPT_MAP = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")

_SCIENTIFIC_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b2-?theta\b", re.IGNORECASE), "2θ"),
    (re.compile(r"\btheta\b"), "θ"),
    (re.compile(r"\bmu_?B\b"), "μ_B"),
    (re.compile(r"\bchi\b"), "χ"),
    (re.compile(r"\bOmega\b"), "Ω"),
    (re.compile(r"\bDelta\b"), "Δ"),
    (re.compile(r"\balpha\b"), "α"),
    (re.compile(r"\bbeta\b"), "β"),
    (re.compile(r"\bgamma\b"), "γ"),
    (re.compile(r"\blambda\b"), "λ"),
    (re.compile(r"\bsigma\b"), "σ"),
    (re.compile(r"\brho\b"), "ρ"),
    (re.compile(r"\bkappa\b"), "κ"),
    (re.compile(r"\+/-"), "±"),
)

_SUPERSCRIPT_RE = re.compile(r"\^([+-]?\d+)")
_MINUS_BEFORE_DIGIT_RE = re.compile(r"(^|[\s(,=])-(?=\d)")


def format_scientific_label(text: str) -> str:
    """Convert common ASCII scientific notation in axis labels to publication typography."""
    if not text or "\\" in text:
        return text
    formatted = text
    for pattern, replacement in _SCIENTIFIC_REPLACEMENTS:
        formatted = pattern.sub(replacement, formatted)
    formatted = _SUPERSCRIPT_RE.sub(lambda m: m.group(1).translate(_SUPERSCRIPT_MAP), formatted)
    formatted = _MINUS_BEFORE_DIGIT_RE.sub(r"\1−", formatted)
    return formatted


class StopToken(Event):
    """The worker's serial command pipe cannot receive a second command while rendering."""

    def __init__(self, marker: str = ""):
        super().__init__()
        self.marker = Path(marker) if marker else None

    def is_set(self) -> bool:
        return super().is_set() or (self.marker is not None and self.marker.exists())

    def check(self) -> None:
        if self.is_set():
            raise InterruptedError("Cancelled")


def stats(model: DocumentTable, col: int) -> str:
    wave, index, _ = model.columns[col]
    values = wave.data if wave.data.ndim == 1 else wave.data[:, index]
    if values.dtype.kind not in "biuf":
        return f"n = {len(values)}"
    numeric = np.asarray(values, dtype=float)
    finite = np.isfinite(numeric)
    span = ""
    if finite.any():
        valid = numeric[finite]
        span = f" · min {float(np.min(valid)):.7g} · max {float(np.max(valid)):.7g}"
    return f"n = {len(numeric)} · NaN {int(np.isnan(numeric).sum())}{span}"


def mask(editor: GraphController, model: DocumentTable, request: dict) -> None:
    start, end, col = request["start"], request["end"], request["column"]
    if not 0 <= col < len(model.columns) or end - start >= 50:
        raise ValueError("Select cells on one table page.")
    wave, index, readonly = model.columns[col]
    if readonly or wave.data.dtype.kind != "f" or not 0 <= start <= end < wave.shape[0]:
        raise ValueError("Select editable floating-point cells.")
    edits: dict[tuple[int, ...], Any] = {(i,) if wave.data.ndim == 1 else (i, index): np.nan for i in range(start, end + 1)}
    updated = edited_wave(wave, edits)
    doc = editor.document
    editor.commit(doc.current, put_waves(doc, [updated], overwrite=True), "Mask Cells")


def info(figure: Any, mapping: dict, name: str) -> dict | None:
    for ax in figure.axes:
        if ax.xaxis not in mapping or ax.yaxis not in mapping:
            continue
        if any(scale not in ("linear", "log") for scale in (ax.get_xscale(), ax.get_yscale())):
            continue
        targets = []
        for artist, (kind, key) in mapping.items():
            if kind not in {"legend", "annotation"} or not artist.get_visible():
                continue
            box = artist.get_window_extent().transformed(figure.transFigure.inverted())
            if box.width > 0 and box.height > 0 and np.isfinite(box.bounds).all():
                targets.append(dict(id=key, kind=kind, rect=list(box.bounds)))
        pos = ax.get_position()
        x_axis_id = mapping[ax.xaxis][1]
        y_axis_id = mapping[ax.yaxis][1]
        targets.append(dict(id=x_axis_id, kind="axis", rect=[float(pos.x0), float(max(0.0, pos.y0 - 0.12)), float(pos.width), 0.12]))
        targets.append(dict(id=y_axis_id, kind="axis", rect=[float(max(0.0, pos.x0 - 0.14)), float(pos.y0), 0.14, float(pos.height)]))
        return dict(name=name, rect=list(pos.bounds), targets=targets,
                    x=mapping[ax.xaxis][1], y=mapping[ax.yaxis][1],
                    limits=[*ax.get_xlim(), *ax.get_ylim()],
                    logX=ax.get_xscale() == "log", logY=ax.get_yscale() == "log")
    return None


def _color_hex(rgb: tuple[int, ...] | None) -> str | None:
    if not rgb or len(rgb) < 3:
        return None
    return "#" + "".join(f"{max(0, min(255, round(channel / 257))):02x}" for channel in rgb[:3])


# These optional records extend mdsstyle/1 without changing the legacy font,
# legend and trace fields. Never copy wave paths, data ranges or annotations.
_CANVAS = ("width_points", "height_points", "width_aspect", "height_aspect",
           "margins", "plot_background", "dash_patterns", "marker_size", "relative_font_size", "font_multiplier")
_STROKE = ("marker", "line_style", "line_cap", "line_join", "marker_fill_igor", "marker_stroke_igor",
           "marker_thickness", "opaque", "use_marker_stroke")


def _style_fields(record: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    """Validate imported fields and restore nested tuples after JSON decoding."""
    if not isinstance(record, dict):
        raise ValueError("Invalid Style Kit settings.")

    def number(value: Any) -> bool:
        return type(value) in (float, int) and math.isfinite(value)

    result: dict[str, Any] = {}
    for key in keys:
        if key not in record:
            continue
        value = record[key]
        if key in ("margins", "dash_patterns"):
            pairs = []
            if not isinstance(value, (tuple, list)):
                raise ValueError(f"Invalid {key}")
            for pair in value:
                if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                    raise ValueError(f"Invalid {key}")
                name, item = pair
                if key == "margins":
                    if not isinstance(name, str) or not number(item):
                        raise ValueError("Invalid margin")
                else:
                    if (type(name) is not int or not isinstance(item, (list, tuple))
                            or not all(number(n) and n >= 0 for n in item)):
                        raise ValueError("Invalid dash pattern")
                    item = tuple(item)
                pairs.append((name, item))
            result[key] = tuple(pairs)
            continue
        if key in ("plot_background", "marker_fill_igor", "marker_stroke_igor"):
            if value is not None:
                if (not isinstance(value, (tuple, list)) or len(value) not in (3, 4)
                        or not all(type(n) is int and 0 <= n <= 65535 for n in value)):
                    raise ValueError(f"Invalid {key}")
                value = tuple(value)
        elif key in ("opaque", "use_marker_stroke"):
            if not isinstance(value, bool):
                raise ValueError(f"Invalid {key}")
        elif key in ("line_style", "line_cap", "line_join", "marker"):
            if type(value) is not int and not (key == "marker" and value is None):
                raise ValueError(f"Invalid {key}")
        elif not number(value) and (value is not None or key == "font_multiplier"):
            raise ValueError(f"Invalid {key}")
        result[key] = value
    return result


def extract_style(graph: PxpGraph) -> dict[str, Any]:
    """Extract reusable visual style settings from a graph for Copy Style / .mdsstyle."""
    axis_style = graph.style.axis_defaults
    primary_axis = graph.axes[0].style if graph.axes else axis_style
    legend_ann = next((a for a in graph.annotations if a.kind == "Legend"), None)
    legend_style = legend_ann.style if legend_ann is not None else graph.legend_style
    return {
        "schema": STYLE_SCHEMA,
        "canvas": {key: getattr(graph.style, key) for key in _CANVAS},
        "fontFamily": graph.style.font_family or primary_axis.font_family,
        "fontSize": graph.style.font_size or primary_axis.font_size,
        "axis": {
            "tick": primary_axis.tick if primary_axis.tick is not None else axis_style.tick,
            "mirror": primary_axis.mirror if primary_axis.mirror is not None else axis_style.mirror,
            "thickness": primary_axis.thickness if primary_axis.thickness is not None else axis_style.thickness,
            "minorEnabled": primary_axis.minor_enabled if primary_axis.minor_enabled is not None else axis_style.minor_enabled,
            "grid": primary_axis.grid if primary_axis.grid is not None else axis_style.grid,
            "standoff": primary_axis.standoff if primary_axis.standoff is not None else axis_style.standoff,
        },
        "legend": {
            "anchor": legend_style.anchor,
            "frame": legend_style.frame,
            "transparent": legend_style.transparent,
            "fontSize": legend_style.font_size,
        },
        "traces": [
            {
                "stroke": {key: getattr(trace, key) for key in _STROKE},
                "color": _color_hex(trace.color_igor),
                "lineWidth": trace.line_width,
                "markerSize": trace.marker_size,
                "mode": trace.mode,
            }
            for trace in graph.traces
        ],
    }


def _merge_axis_style(current: PxpAxisStyle, spec: dict[str, Any], font_family: str | None, font_size: float | None) -> PxpAxisStyle:
    updates: dict[str, Any] = {}
    if font_family:
        updates["font_family"] = str(font_family)
    if isinstance(font_size, int | float) and math.isfinite(float(font_size)) and float(font_size) > 0:
        updates["font_size"] = float(font_size)
    if isinstance(spec.get("tick"), int):
        updates["tick"] = spec["tick"]
    if isinstance(spec.get("mirror"), int):
        updates["mirror"] = spec["mirror"]
    if isinstance(spec.get("thickness"), int | float) and float(spec["thickness"]) > 0:
        updates["thickness"] = float(spec["thickness"])
    if isinstance(spec.get("minorEnabled"), bool):
        updates["minor_enabled"] = spec["minorEnabled"]
    if isinstance(spec.get("grid"), int):
        updates["grid"] = spec["grid"]
    if isinstance(spec.get("standoff"), bool):
        updates["standoff"] = spec["standoff"]
    return replace(current, **updates) if updates else current


def apply_style(editor: GraphController, name: str, style_data: dict[str, Any], title: str = "Paste Style") -> None:
    """Apply a copied style or .mdsstyle Style Kit to the active graph."""
    if not isinstance(style_data, dict):
        raise ValueError("Invalid style data.")
    graph = editor.document.graph(name)
    raw_family = style_data.get("fontFamily")
    font_family = raw_family if isinstance(raw_family, str) and raw_family else None
    raw_size = style_data.get("fontSize")
    font_size = float(raw_size) if isinstance(raw_size, int | float) and math.isfinite(float(raw_size)) and float(raw_size) > 0 else None
    raw_axis = style_data.get("axis")
    axis_spec: dict[str, Any] = raw_axis if isinstance(raw_axis, dict) else {}

    graph_style_updates: dict[str, Any] = {
        "axis_defaults": _merge_axis_style(graph.style.axis_defaults, axis_spec, font_family, font_size),
    }
    if font_family is not None:
        graph_style_updates["font_family"] = font_family
    if font_size is not None:
        graph_style_updates["font_size"] = font_size
    graph_style_updates.update(_style_fields(style_data.get("canvas", {}), _CANVAS))
    new_graph_style = replace(graph.style, **graph_style_updates)

    new_axes = tuple(
        replace(axis, style=_merge_axis_style(axis.style, axis_spec, font_family, font_size))
        for axis in graph.axes
    )

    raw_legend = style_data.get("legend")
    legend_spec: dict[str, Any] = raw_legend if isinstance(raw_legend, dict) else {}

    def _update_legend_style(cur: PxpAnnotationStyle) -> PxpAnnotationStyle:
        updates: dict[str, Any] = {}
        if isinstance(legend_spec.get("anchor"), str) and legend_spec["anchor"]:
            updates["anchor"] = legend_spec["anchor"]
        if isinstance(legend_spec.get("frame"), int):
            updates["frame"] = legend_spec["frame"]
        if isinstance(legend_spec.get("transparent"), bool):
            updates["transparent"] = legend_spec["transparent"]
        if isinstance(legend_spec.get("fontSize"), int | float) and float(legend_spec["fontSize"]) > 0:
            updates["font_size"] = float(legend_spec["fontSize"])
        return replace(cur, **updates) if updates else cur

    new_legend_style = _update_legend_style(graph.legend_style)
    new_annotations = tuple(
        replace(ann, style=_update_legend_style(ann.style)) if ann.kind == "Legend" else ann
        for ann in graph.annotations
    )

    raw_traces = style_data.get("traces")
    trace_specs: list[Any] = raw_traces if isinstance(raw_traces, list) else []
    new_traces = []
    for idx, trace in enumerate(graph.traces):
        if not trace_specs:
            new_traces.append(trace)
            continue
        spec = trace_specs[idx % len(trace_specs)]
        if not isinstance(spec, dict):
            new_traces.append(trace)
            continue
        updates: dict[str, Any] = {}
        updates.update(_style_fields(spec.get("stroke", {}), _STROKE))
        color = spec.get("color")
        if isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            updates["color_igor"] = igor_color(color)
        if isinstance(spec.get("lineWidth"), int | float) and float(spec["lineWidth"]) > 0:
            updates["line_width"] = float(spec["lineWidth"])
        if isinstance(spec.get("markerSize"), int | float) and float(spec["markerSize"]) > 0:
            updates["marker_size"] = float(spec["markerSize"])
        if isinstance(spec.get("mode"), int):
            updates["mode"] = spec["mode"]
        new_traces.append(replace(trace, **updates) if updates else trace)

    updated = replace(
        graph,
        style=new_graph_style,
        axes=new_axes,
        traces=tuple(new_traces),
        legend_style=new_legend_style,
        annotations=new_annotations,
    )
    editor.edit_graph(updated, title)


def load_style_file(path: Path) -> tuple[str, dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid Style Kit file.")
    name = str(data.get("name") or path.stem).strip() or path.stem
    style = data.get("style") if isinstance(data.get("style"), dict) else data
    if not isinstance(style, dict):
        raise ValueError("Invalid Style Kit file.")
    return name, style


def save_style_file(path: Path, name: str, style: dict[str, Any]) -> None:
    payload = {"schema": STYLE_SCHEMA, "name": name, "style": style}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _quadrant_counts(doc: EditableGraphDocument, graph: PxpGraph) -> tuple[dict[str, int], int]:
    source = doc.render_source()
    counts = {"RT": 0, "LT": 0, "RB": 0, "LB": 0}
    total_points = 0
    for trace in graph.traces:
        y_wave = source.wave(trace.y_wave)
        if y_wave is None or y_wave.data.ndim != 1 or y_wave.data.size == 0:
            continue
        y = np.asarray(y_wave.data, dtype=float)
        if trace.x_wave:
            x_wave = source.wave(trace.x_wave)
            if x_wave is None or x_wave.data.size != y.size:
                x = np.arange(y.size, dtype=float)
            else:
                x = np.asarray(x_wave.data, dtype=float)
        else:
            x = np.arange(y.size, dtype=float)
        mask_ok = np.isfinite(x) & np.isfinite(y)
        if not mask_ok.any():
            continue
        xv, yv = x[mask_ok], y[mask_ok]
        x_min, x_max = float(np.min(xv)), float(np.max(xv))
        y_min, y_max = float(np.min(yv)), float(np.max(yv))
        if x_max <= x_min or y_max <= y_min:
            continue
        x_mid = 0.5 * (x_min + x_max)
        y_mid = 0.5 * (y_min + y_max)
        counts["RT"] += int(np.sum((xv >= x_mid) & (yv >= y_mid)))
        counts["LT"] += int(np.sum((xv < x_mid) & (yv >= y_mid)))
        counts["RB"] += int(np.sum((xv >= x_mid) & (yv < y_mid)))
        counts["LB"] += int(np.sum((xv < x_mid) & (yv < y_mid)))
        total_points += int(xv.size)
    return counts, total_points


def _legend_anchor(graph: PxpGraph) -> str | None:
    legend_ann = next((a for a in graph.annotations if a.kind == "Legend"), None)
    if legend_ann is not None:
        return legend_ann.style.anchor
    if graph.legend_raw:
        return graph.legend_style.anchor
    return None


def preflight(graph: PxpGraph, doc: EditableGraphDocument | None = None) -> list[dict[str, Any]]:
    """Return publication-readiness issues for the active graph."""
    issues: list[dict[str, Any]] = []
    min_font: float | None = None
    for size in [graph.style.font_size, *(a.style.font_size for a in graph.axes)]:
        if size is not None and size > 0 and (min_font is None or size < min_font):
            min_font = size
    if min_font is not None and min_font < 7.0:
        issues.append({
            "id": "small_font",
            "severity": "warning",
            "message": f"Small font size ({min_font:g} pt < 7 pt).",
            "fixable": True,
        })

    ascii_axes = [
        axis.name for axis in graph.axes
        if axis.label_raw and format_scientific_label(axis.label_raw) != axis.label_raw
    ]
    if ascii_axes:
        issues.append({
            "id": "ascii_notation",
            "severity": "warning",
            "message": f"ASCII scientific notation in axis labels ({', '.join(ascii_axes)}).",
            "fixable": True,
        })

    missing_labels = [
        axis.name for axis in graph.axes
        if axis.name in {"bottom", "left"} and not axis.label_raw.strip()
    ]
    if missing_labels:
        issues.append({
            "id": "missing_axis_label",
            "severity": "info",
            "message": f"Missing axis label ({', '.join(missing_labels)}).",
            "fixable": False,
        })

    seen_colors: dict[tuple[int, ...], int] = {}
    for trace in graph.traces:
        if trace.color_igor is not None:
            key = tuple(trace.color_igor[:3])
            seen_colors[key] = seen_colors.get(key, 0) + 1
    has_legend = _legend_anchor(graph) is not None
    # Uniform monochrome series without a legend (e.g. Bands / Phonon) are intentional.
    if (
        len(graph.traces) > 1
        and any(count > 1 for count in seen_colors.values())
        and (has_legend or len(seen_colors) > 1)
    ):
        issues.append({
            "id": "duplicate_colors",
            "severity": "info",
            "message": "Multiple traces share the same color. Choose a Color palette to recolor if needed.",
            "fixable": False,
        })

    if doc is not None:
        anchor = _legend_anchor(graph)
        if anchor in {"RT", "LT", "RB", "LB"}:
            counts, total = _quadrant_counts(doc, graph)
            if total >= 4:
                best = min(("RT", "LT", "RB", "LB"), key=lambda k: counts[k])
                cur_count = counts[anchor]
                if best != anchor and cur_count >= max(2, int(total * 0.25)) and counts[best] * 2 <= cur_count:
                    issues.append({
                        "id": "legend_overlap",
                        "severity": "warning",
                        "message": f"Legend ({anchor}) overlaps dense data; {best} is clearer.",
                        "fixable": True,
                    })

    return issues


def preflight_fix(editor: GraphController, name: str) -> None:
    """Fix all auto-fixable preflight issues in a single undoable step."""
    graph = editor.document.graph(name)
    graph_style = graph.style
    if graph_style.font_size is not None and graph_style.font_size < 9.0:
        graph_style = replace(graph_style, font_size=9.0)

    new_axes = []
    for axis in graph.axes:
        style = axis.style
        if style.font_size is not None and style.font_size < 9.0:
            style = replace(style, font_size=9.0)
        label = format_scientific_label(axis.label_raw) if axis.label_raw else axis.label_raw
        new_axes.append(replace(axis, label_raw=label, style=style))

    # Keep trace colors untouched during Auto-Fix; recoloring is always an explicit palette action.
    new_traces = graph.traces

    new_legend_style = graph.legend_style
    new_annotations = graph.annotations
    if any(issue["id"] == "legend_overlap" for issue in preflight(graph, editor.document)):
        best = _sparsest_legend_anchor(editor.document, graph)
        new_legend_style = replace(new_legend_style, anchor=best)
        new_annotations = tuple(
            replace(ann, style=replace(ann.style, anchor=best)) if ann.kind == "Legend" else ann
            for ann in new_annotations
        )

    updated = replace(
        graph,
        style=graph_style,
        axes=tuple(new_axes),
        traces=new_traces,
        legend_style=new_legend_style,
        annotations=new_annotations,
    )
    editor.edit_graph(updated, "Fix Figure Preflight")


def _sparsest_legend_anchor(doc: EditableGraphDocument, graph: PxpGraph) -> str:
    """Choose the quadrant (RT, LT, RB, LB) with the fewest trace points."""
    counts, total_points = _quadrant_counts(doc, graph)
    if total_points == 0:
        return "RT"
    return min(("RT", "LT", "RB", "LB"), key=lambda k: counts[k])


def auto_polish(editor: GraphController, name: str) -> None:
    """Apply publication-ready ticks, typography, box frame and non-overlapping legend placement."""
    graph = editor.document.graph(name)
    best_anchor = _sparsest_legend_anchor(editor.document, graph)

    base_font = graph.style.font_size if (graph.style.font_size is not None and graph.style.font_size >= 10.0) else 10.0
    polished_defaults = replace(
        graph.style.axis_defaults,
        tick=2,
        mirror=1,
        minor_enabled=True,
        thickness=1.0,
        font_size=base_font,
    )
    polished_graph_style = replace(graph.style, font_size=base_font, axis_defaults=polished_defaults)

    new_axes = tuple(
        replace(
            axis,
            label_raw=format_scientific_label(axis.label_raw) if axis.label_raw else axis.label_raw,
            style=replace(
                axis.style,
                tick=2,
                mirror=1,
                minor_enabled=True,
                thickness=axis.style.thickness if (axis.style.thickness is not None and axis.style.thickness >= 0.8) else 1.0,
                font_size=axis.style.font_size if (axis.style.font_size is not None and axis.style.font_size >= 10.0) else base_font,
            ),
        )
        for axis in graph.axes
    )

    def _polish_legend(style: PxpAnnotationStyle) -> PxpAnnotationStyle:
        return replace(style, anchor=best_anchor, frame=0, transparent=True, x_percent=3, y_percent=3)

    new_legend_style = _polish_legend(graph.legend_style)
    new_annotations = tuple(
        replace(ann, style=_polish_legend(ann.style)) if ann.kind == "Legend" else ann
        for ann in graph.annotations
    )

    updated = replace(
        graph,
        style=polished_graph_style,
        axes=new_axes,
        legend_style=new_legend_style,
        annotations=new_annotations,
    )
    editor.edit_graph(updated, "Auto-Polish Figure")


def graph_edit(
    editor: GraphController,
    name: str,
    request: dict[str, Any],
    *,
    custom_palettes: dict[str, list[str]] | None = None,
) -> None:
    graph = editor.document.graph(name)
    if request["graph"] != name:
        raise ValueError("Select the graph again.")
    if request["command"] == "recolor":
        palette = str(request.get("palette", ""))
        if graph.window_kind == "Layout":
            siblings = layout_sibling_names(editor.document, name)
            targets = [editor.document.graph(s) for s in siblings]
            total = sum(len(g.traces) for g in targets)
        else:
            targets = [graph]
            total = len(graph.traces)
        if total == 0:
            raise ValueError("Select a graph with traces and a palette.")
        if palette in FIGURE_PALETTES:
            colors = series_colors(palette, total)
        elif custom_palettes and palette.startswith("custom:") and palette.removeprefix("custom:") in custom_palettes:
            stops = [c for c in custom_palettes[palette.removeprefix("custom:")] if re.fullmatch(r"#[0-9a-fA-F]{6}", c)]
            if not stops:
                raise ValueError("Select a graph with traces and a palette.")
            colors = [stops[i % len(stops)] for i in range(total)]
        else:
            raise ValueError("Select a graph with traces and a palette.")
        if graph.window_kind == "Layout":
            color_iter = iter(colors)
            target_set = {g.name for g in targets}
            updated_graphs = []
            for item in editor.document.current.graphs:
                if item.name in target_set and item.traces:
                    new_traces = tuple(replace(t, color_igor=igor_color(next(color_iter))) for t in item.traces)
                    updated_graphs.append(replace(item, traces=new_traces))
                else:
                    updated_graphs.append(item)
            doc = editor.document
            editor.commit(doc.current, replace(doc.current, graphs=tuple(updated_graphs)), "Apply Palette")
        else:
            traces = tuple(replace(t, color_igor=igor_color(color)) for t, color in zip(graph.traces, colors, strict=True))
            editor.edit_graph(replace(graph, traces=traces), "Apply Palette")
    elif request["command"] == "graph_zoom":
        bounds = request["bounds"]
        if len(bounds) != 2 or not set(bounds) <= {a.name for a in graph.axes}:
            raise ValueError("Select two editable axes.")
        parsed: dict[str, tuple[float, float]] = {}
        for axis_name, limits in bounds.items():
            if len(limits) != 2 or not all(map(math.isfinite, limits)) or limits[0] == limits[1]:
                raise ValueError("Select a larger rectangle.")
            low, high = float(limits[0]), float(limits[1])
            original = next(a.limits for a in graph.axes if a.name == axis_name)
            if original and original[0] > original[1]:
                parsed[axis_name] = (max(low, high), min(low, high))
            else:
                parsed[axis_name] = (min(low, high), max(low, high))
        update_axes(editor, name, dict(parsed), title="Zoom Axes")
    else:
        key = request["target"]

        def moved(style: PxpAnnotationStyle) -> PxpAnnotationStyle:
            x, y = annotation_offsets(style, request["dx"], request["dy"])
            origin_x, origin_y = annotation_offsets(style, 0, 0)
            return replace(style, x_percent=style.x_percent + x - origin_x, y_percent=style.y_percent + y - origin_y)

        annotations = tuple(replace(a, style=moved(a.style)) if a.name == key else a for a in graph.annotations)
        if key == "legend" and not graph.annotations and graph.legend_raw:
            graph = replace(graph, legend_style=moved(graph.legend_style))
        editor.edit_graph(replace(graph, annotations=annotations), "Move Annotation")


def annotated(graph: PxpGraph, text: str, *, panel: bool = False) -> PxpGraph:
    existing = {a.name for a in graph.annotations}
    index = 0
    while f"Result{index}" in existing:
        index += 1
    label = PxpAnnotation(f"Result{index}", text.replace(chr(92), " "),
                          PxpAnnotationStyle(anchor="LT" if panel else "RT", exterior=int(panel),
                                             x_percent=2, y_percent=3, offset_mode="native",
                                             frame=0, transparent=True), kind="TextBox")
    annotations = graph.annotations
    if graph.legend_raw and not annotations:
        annotations = (PxpAnnotation("legend", graph.legend_raw, graph.legend_style, kind="Legend"),)
    return replace(graph, annotations=(*annotations, label))


_SHARED_AXES = {"bottom": "x", "left": "y"}


def parent_layout(doc: EditableGraphDocument, graph_name: str) -> PxpGraph | None:
    graph = doc.graph(graph_name)
    if graph.window_kind == "Layout":
        return graph
    parents = [g for g in doc.current.graphs if g.window_kind == "Layout"
               and any(item.graph == graph_name for item in g.layout_items)]
    # Multiple pages may reuse this graph. Do not pick an arbitrary page.
    return parents[0] if len(parents) == 1 else None


def shared_axes(doc: EditableGraphDocument, page: PxpGraph | None) -> str:
    if page is None:
        return "none"
    mode = doc.current.layout.get(page.name, {}).get("shareAxes")
    if mode in ("none", "x", "y", "xy"):
        return str(mode)
    # Older diffraction pages have phase strips with the same 2θ wave.
    children = [doc.graph(name) for name in layout_sibling_names(doc, page.name)]
    if any(a.name == "phase_label" for g in children for a in g.annotations):
        grids = {trace.x_wave for g in children for trace in g.traces}
        if len(grids) == 1 and all(grids):
            return "x"
    return "none"


def axis_target(children: list[PxpGraph], axis: str) -> str:
    candidates = [(child.name, a) for child in children for a in child.axes if a.name == axis]
    return next((name for name, a in candidates if a.label_raw), candidates[0][0] if candidates else "")


def update_axes(editor: GraphController, name: str, limits: dict[str, tuple[float, float] | None],
                *, label: str | None = None, sync: bool | None = None, title: str = "Edit Axis") -> None:
    doc = editor.document
    page = parent_layout(doc, name)
    siblings = {item.graph for item in page.layout_items} if page else set()
    mode = shared_axes(doc, page)
    state = doc.current.clone()
    if page and sync is not None:
        key = _SHARED_AXES.get(next(iter(limits)))
        if key:
            linked = {k for k in "xy" if k in mode}
            if sync:
                linked.add(key)
            else:
                linked.discard(key)
            mode = "".join(sorted(linked)) or "none"
            state.layout.setdefault(page.name, {})["shareAxes"] = mode
    children = [doc.graph(key) for key in layout_sibling_names(doc, name)] if page and page.name == name else []
    targets = {axis: axis_target(children, axis) if children else name for axis in limits}
    if any(not target or not any(a.name == axis for a in doc.graph(target).axes)
           for axis, target in targets.items()):
        raise ValueError("Axis is unavailable.")

    updated = []
    for item in state.graphs:
        if item.name != name and item.name not in siblings:
            updated.append(item)
            continue
        axes = []
        for axis in item.axes:
            primary = item.name == targets.get(axis.name)
            linked_axis = _SHARED_AXES.get(axis.name, "-") in mode and item.name in siblings
            if axis.name in limits and (primary or linked_axis):
                override = state.layout.get(item.name, {}).get("view", {}).get("axes", {}).get(axis.name, {})
                override.pop("limits", None)
                if primary and label is not None:
                    override.pop("label", None)
                axis = replace(axis, limits=limits[axis.name], label_raw=label if primary and label is not None else axis.label_raw)
            axes.append(axis)
        updated.append(replace(item, axes=tuple(axes)))
    state.graphs = tuple(updated)
    editor.commit(doc.current, state, title)


def _panel_letter(index: int) -> str:
    text = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        text = chr(97 + remainder) + text
    return text


def _initial_panel_ranges(doc: EditableGraphDocument, state: GraphState, items: list[PxpLayoutItem], sharing: str) -> None:
    """Show all selected data on shared axes before the first explicit zoom."""
    linked = {axis for axis, key in _SHARED_AXES.items() if key in sharing}
    names = dict.fromkeys(item.graph for item in items)
    if not linked or len(names) < 2:
        return
    staged = replace(doc, current=state)
    ranges: dict[str, list[tuple[float, float]]] = {axis: [] for axis in linked}
    for name in names:
        graph = staged.graph(name)
        overrides = state.layout.get(name, {}).get("view", {}).get("axes", {})
        limits = {a.name: overrides.get(a.name, {}).get("limits", a.limits) for a in graph.axes if a.name in linked}
        if any(value is None for value in limits.values()):
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            from matplotlib.figure import Figure

            from materials_data_studio.tools.graph_render import IgorMatplotlibRenderer

            # Ask the normal renderer for automatic bounds, including images,
            # error bars, reversed axes, log scales and implicit X coordinates.
            figure = Figure(figsize=IgorMatplotlibRenderer.export_size(graph))
            FigureCanvasAgg(figure)
            mapping = IgorMatplotlibRenderer().render(figure, staged, name)
            for ax in figure.axes:
                for obj, span in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
                    key = mapping[obj][1] if obj in mapping else ""
                    if key in limits and limits[key] is None:
                        limits[key] = (float(span[0]), float(span[1]))
            figure.clear()
        for key, value in limits.items():
            if value is not None:
                ranges[key].append(value)
    shared = {}
    for key, spans in ranges.items():
        if len(spans) < 2:
            continue
        lower = min(min(span) for span in spans)
        upper = max(max(span) for span in spans)
        shared[key] = (upper, lower) if spans[0][0] > spans[0][1] else (lower, upper)
    for name in names:
        overrides = state.layout.get(name, {}).get("view", {}).get("axes", {})
        for key in shared:
            overrides.get(key, {}).pop("limits", None)
    state.graphs = tuple(
        replace(g, axes=tuple(replace(a, limits=shared[a.name]) if a.name in shared else a for a in g.axes))
        if g.name in names else g for g in state.graphs
    )


def fit_all_axes(editor: GraphController, name: str) -> None:
    document = editor.document
    graph = document.graph(name)
    if graph.window_kind != "Layout":
        update_axes(editor, name, {a.name: None for a in graph.axes}, title="Fit Axes to Data")
        return
    state = document.current.clone()
    children = {item.graph for item in graph.layout_items}
    for child in children:
        for override in state.layout.get(child, {}).get("view", {}).get("axes", {}).values():
            override.pop("limits", None)
    state.graphs = tuple(replace(g, axes=tuple(replace(axis, limits=None) for axis in g.axes))
                         if g.name in children else g for g in state.graphs)
    _initial_panel_ranges(document, state, list(graph.layout_items), shared_axes(document, graph))
    editor.commit(document.current, state, "Fit Axes to Data")


def duplicate_graph(editor: GraphController, name: str) -> str:
    """Copy a figure and its editable panels in a single undo step, sharing source waves."""
    from materials_data_studio.plotting.igor_names import unique_igor_name

    doc = editor.document
    before = doc.current
    graphs = {g.name: g for g in before.graphs}
    children: dict[str, list[str]] = {}
    for graph in before.graphs:
        if graph.host:
            children.setdefault(graph.host, []).append(graph.name)
    used = {key.casefold() for key in graphs} | {t.casefold() for t in doc.render_source().tables}
    names: dict[str, str] = {}
    pending = [name]
    while pending:
        key = pending.pop()
        if key in names:
            continue
        if key not in graphs:
            raise ValueError(f"Graph not found: {key}")
        names[key] = unique_igor_name(key + "_copy", used, fallback="Graph_copy")
        pending.extend(children.get(key, []))
        pending.extend(item.graph for item in graphs[key].layout_items)

    after = before.clone()
    copies = []
    for key, new_name in names.items():
        original = graphs[key]
        host = names.get(original.host, "") if key != name else ""
        panels = tuple(replace(item, graph=names[item.graph]) for item in original.layout_items)
        copies.append(replace(original, name=new_name, host=host, layout_items=panels,
                              host_rect=original.host_rect if host else None))
        if key in before.layout:
            after.layout[new_name] = deepcopy(before.layout[key])
    after.graphs += tuple(copies)
    editor.commit(before, after, "Duplicate Graph")
    return names[name]


def delete_graph(editor: GraphController, name: str) -> None:
    """Delete one graph without deleting waves, other panels or hosted graphs."""
    before = editor.document.current
    if not any(graph.name == name for graph in before.graphs):
        raise ValueError(f"Graph not found: {name}")
    for graph in before.graphs:
        if any(item.graph == name for item in graph.layout_items):
            raise ValueError(f"Remove {name} from layout {graph.name} first.")
    after = before.clone()
    after.graphs = tuple(replace(graph, host="", host_rect=None) if graph.host == name else graph
                         for graph in before.graphs if graph.name != name)
    after.layout.pop(name, None)
    editor.commit(before, after, "Delete Graph")


def panel_grid(doc: EditableGraphDocument, names: list[str], columns: int, *, title: str = "Figure",
               updating: str = "", annotate: bool = False, sharing: str = "none", letter_offset: int = 0) -> tuple[EditableGraphDocument, str]:
    from materials_data_studio.plotting.igor_names import unique_igor_name

    if (not names or not any(names) or type(columns) is not int or not 1 <= columns <= len(names)
            or sharing not in ("none", "x", "y", "xy")):
        raise ValueError("Choose a grid with at least one graph.")
    sources = {g.name: g for g in doc.current.graphs if g.window_kind == "Graph"}
    if any(name and name not in sources for name in names):
        raise ValueError("Choose individual graphs for each panel.")
    state = doc.current.clone()
    used = {g.name.casefold() for g in state.graphs} | {t.casefold() for t in doc.render_source().tables}
    if updating and not any(g.name == updating and g.window_kind == "Layout" for g in state.graphs):
        raise ValueError("Choose an existing layout.")
    page_name = updating or unique_igor_name(title, used, fallback="Figure")
    items = []
    width, height = 432, 324
    extras: list[PxpGraph] = []
    for i, name in enumerate(names):
        if not name:
            continue
        if annotate:
            new_name = unique_igor_name(f"Panel{i}", used)
            extras.append(replace(annotated(sources[name], f"({_panel_letter(letter_offset + len(items))})", panel=True), name=new_name))
            if name in state.layout:
                state.layout[new_name] = deepcopy(state.layout[name])
            name = new_name
        x, y = i % columns * width, i // columns * height
        items.append(PxpLayoutItem(name, (x, y, x + width, y + height)))
    size = (width * columns, height * math.ceil(len(names) / columns))
    base = doc.graph(updating) if updating else PxpGraph(page_name, window_kind="Layout")
    page = replace(base, layout_items=tuple(items),
                   style=replace(base.style, window_size=size, width_points=size[0], height_points=size[1]))
    state.graphs = tuple(page if g.name == updating else g for g in state.graphs) + tuple(extras)
    if not updating:
        state.graphs += (page,)
    _initial_panel_ranges(doc, state, items, sharing)
    state.layout.setdefault(page.name, {}).update(
        shareAxes=sharing, gridColumns=columns, gridSlots=[bool(name) for name in names])
    return replace(doc, current=state), page_name


def panel_settings(doc: EditableGraphDocument, page: PxpGraph) -> dict[str, Any] | None:
    settings = doc.current.layout.get(page.name, {})
    slots = settings.get("gridSlots")
    columns = settings.get("gridColumns")
    if (not isinstance(slots, list) or type(columns) is not int or not 1 <= columns <= len(slots)
            or not all(type(v) is bool for v in slots) or sum(slots) != len(page.layout_items)):
        return None
    items = iter(page.layout_items)
    names = [next(items).graph if present else "" for present in slots]
    return {"names": names, "columns": columns, "sharing": shared_axes(doc, page)}


def panels(doc: EditableGraphDocument, names: list[str], columns: int) -> EditableGraphDocument:
    return panel_grid(doc, names, columns, annotate=True)[0]


def layout_sibling_names(doc: EditableGraphDocument, graph_name: str) -> list[str]:
    """List editable graphs once even when a page repeats a panel."""
    available = {g.name for g in doc.current.graphs if g.window_kind == "Graph"}
    page = parent_layout(doc, graph_name)
    if page is None:
        return []
    return list(dict.fromkeys(item.graph for item in page.layout_items if item.graph in available))
