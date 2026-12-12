"""Shared document operations for desktop and native clients."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_fit import FitResult
from materials_data_studio.tools.graph_waves import make_wave, put_waves, unique_name
from materials_data_studio.tools.pxp_model import PxpAnnotation, PxpAnnotationStyle, PxpTrace


def fit_state(document: EditableGraphDocument, graph_name: str, trace_name: str,
              result: FitResult, text_box: bool = True) -> GraphState:
    graph = document.graph(graph_name)
    source = document.render_source()
    base = unique_name("fit_" + trace_name, [w.name for w in source.waves])
    # Allocate the whole group without collisions, including residual waves.
    names = [base + suffix for suffix in ("_x", "_y", "_residual_x", "_residual")]
    while any(source.wave(name) is not None for name in names):
        base += "_2"
        names = [base + suffix for suffix in ("_x", "_y", "_residual_x", "_residual")]
    x, y = (result.calculated, result.x) if graph.swap_xy else (result.x, result.calculated)
    waves = [make_wave(name, data) for name, data in zip(names, (x, y, result.data_x, result.residual), strict=True)]
    state = put_waves(document, waves)
    original = next(t for t in graph.traces if t.name == trace_name)
    name = unique_name(base, [t.name for t in graph.traces])
    fitted = PxpTrace(name, waves[1].igor_path, waves[0].igor_path, original.axis, x_axis=original.x_axis,
                     mode=0, color_igor=(55000, 10000, 10000), line_width=1.5)
    annotations = graph.annotations
    if text_box:
        annotation_name = unique_name("Quick Fit", [a.name for a in annotations])
        annotations += (PxpAnnotation(annotation_name, result.summary(),
                         PxpAnnotationStyle(anchor="RT", x_percent=-3, y_percent=-3, font_size=10, frame=1)),)
    updated = replace(graph, traces=(*graph.traces, fitted), annotations=annotations)
    state.graphs = tuple(updated if g.name == graph.name else g for g in state.graphs)
    state.layout.setdefault(graph.name, {}).setdefault("fits", {})[name] = {
        "model": result.model, "source_trace": trace_name, "parameters": list(result.parameters),
        "values": list(result.values), "standard_errors": [e if np.isfinite(e) else None for e in result.errors],
        "count": result.count, "rss": result.rss, "x_offset": result.x_offset,
        "range": [float(result.data_x.min()), float(result.data_x.max())], "waves": names,
    }
    return state
