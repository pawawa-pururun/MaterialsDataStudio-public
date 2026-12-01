"""Merge an analysis plot snapshot into an editable graph document in one undo step."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from uuid import uuid4

from materials_data_studio.plotting.igor_names import unique_igor_name
from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_waves import relocate_waves, validate_references


def merge_plot(
    target: EditableGraphDocument,
    incoming: EditableGraphDocument,
    *,
    mode: str,
    graph_name: str = "",
) -> GraphState:
    if mode not in {"waves", "graph", "traces"}:
        raise ValueError("Unknown plot transfer mode")
    projected = target.render_source()
    folder = "root:" + unique_igor_name(
        "Transfer", {p.split(":")[1].lower() for p in projected.folders if ":" in p},
    )
    names: set[str] = set()
    mapping = {wave.igor_path: f"{folder}:{unique_igor_name(wave.name, names)}"
               for wave in incoming.render_source().waves}
    detached = relocate_waves(incoming, mapping)
    result = target.current.clone()
    result.waves = (*projected.waves, *(replace(wave, id=uuid4().hex, wave_note="") for wave in detached.waves or ()))
    if mode == "graph":
        source = detached.graphs[0]
        name = unique_igor_name(source.name, {graph.name.lower() for graph in result.graphs})
        result.graphs = (*result.graphs, replace(source, name=name))
        result.layout[name] = deepcopy(detached.layout.get(source.name, {}))
    elif mode == "traces":
        original = target.graph(graph_name)
        source = detached.graphs[0]
        if original.window_kind != "Graph" or original.swap_xy != source.swap_xy:
            raise ValueError("Select an XY graph with the same axis orientation.")
        # A target graph retains its axes/legend. Imported traces use its
        # bottom/left scales and preserve per-series styles and attached errors.
        names = {trace.name.lower() for trace in original.traces}
        trace_names = {trace.name: unique_igor_name(trace.name, names) for trace in source.traces}
        traces = tuple(replace(trace, name=trace_names[trace.name]) for trace in source.traces)
        annotation_names = {annotation.name.casefold() for annotation in original.annotations}
        added = {}
        for annotation in source.annotations:
            if annotation.trace in trace_names:
                name = unique_igor_name(annotation.name, annotation_names)
                added[annotation.name] = replace(annotation, name=name, trace=trace_names[annotation.trace])
        updated = replace(original, traces=(*original.traces, *traces),
                          annotations=(*original.annotations, *added.values()))
        result.graphs = tuple(updated if graph.name == original.name else graph for graph in result.graphs)
        source_styles = detached.layout.get(source.name, {}).get("view", {}).get("traces", {})
        target_styles = result.layout.setdefault(original.name, {}).setdefault("view", {}).setdefault("traces", {})
        target_styles.update({trace_names[name]: deepcopy(settings) for name, settings in source_styles.items() if name in trace_names})
        source_annotation_styles = detached.layout.get(source.name, {}).get("annotations", {})
        target_annotation_styles = result.layout[original.name].setdefault("annotations", {})
        target_annotation_styles.update({added[name].name: deepcopy(settings)
                                         for name, settings in source_annotation_styles.items() if name in added})
    validate_references(target, result)
    return result
