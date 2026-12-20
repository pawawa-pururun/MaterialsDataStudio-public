"""Native figure gestures, panel composition and document table operations."""
from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np

from materials_data_studio.plotting.colors import igor_color
from materials_data_studio.plotting.palettes import FIGURE_PALETTES, series_colors
from materials_data_studio.tools.graph_cells import DocumentTable, edited_wave
from materials_data_studio.tools.graph_controller import GraphController
from materials_data_studio.tools.graph_document import EditableGraphDocument
from materials_data_studio.tools.graph_waves import put_waves
from materials_data_studio.tools.pxp_model import (
    PxpAnnotation,
    PxpAnnotationStyle,
    PxpGraph,
    PxpGraphStyle,
    PxpLayoutItem,
)
from materials_data_studio.tools.pxp_render import annotation_offsets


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
                targets.append(dict(id=key, rect=list(box.bounds)))
        return dict(name=name, rect=list(ax.get_position().bounds), targets=targets,
                    x=mapping[ax.xaxis][1], y=mapping[ax.yaxis][1],
                    limits=[*ax.get_xlim(), *ax.get_ylim()],
                    logX=ax.get_xscale() == "log", logY=ax.get_yscale() == "log")
    return None


def graph_edit(editor: GraphController, name: str, request: dict) -> None:
    graph = editor.document.graph(name)
    if request["graph"] != name:
        raise ValueError("Select the graph again.")
    if request["command"] == "recolor":
        palette = request["palette"]
        if palette not in FIGURE_PALETTES or not graph.traces:
            raise ValueError("Select a graph with traces and a palette.")
        colors = series_colors(palette, len(graph.traces))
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
            parsed[axis_name] = (min(low, high), max(low, high))
        axes = tuple(replace(a, limits=parsed[a.name]) if a.name in parsed else a for a in graph.axes)
        editor.edit_graph(replace(graph, axes=axes), "Zoom Axes")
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


def panels(doc: EditableGraphDocument, names: list[str], columns: int) -> EditableGraphDocument:
    if (len(names), columns) not in {(4, 2), (3, 1), (3, 3)}:
        raise ValueError("Choose a complete panel grid.")
    graphs = []
    items = []
    width, height = 432, 324
    for i, name in enumerate(names):
        graph = doc.graph(name)
        if graph.window_kind != "Graph":
            raise ValueError("Choose individual graphs for each panel.")
        child = replace(annotated(graph, f"({chr(97+i)})", panel=True), name=f"Panel{i}")
        graphs.append(child)
        x, y = i % columns * width, i // columns * height
        items.append(PxpLayoutItem(child.name, (x, y, x + width, y + height)))
    size = (width * columns, height * (len(names) // columns))
    page = PxpGraph("Figure", window_kind="Layout", layout_items=tuple(items),
                    style=PxpGraphStyle(window_size=size, width_points=size[0], height_points=size[1]))
    return replace(doc, current=replace(doc.current, graphs=(*graphs, page)))
