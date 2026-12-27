"""Data-free Graph Editor templates derived from the selected figure."""
from __future__ import annotations

import json
import uuid
from dataclasses import replace
from threading import Event

import numpy as np

from materials_data_studio.core.settings import create_settings
from materials_data_studio.plotting.igor_names import unique_igor_name
from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_templates import Binding, LoadedTable, Slot
from materials_data_studio.tools.graph_waves import (
    empty_document,
    make_wave,
    relocate_waves,
    trace_wave_references,
    validate_references,
)
from materials_data_studio.tools.pxp_model import PxpGraph
from materials_data_studio.tools.pxp_snapshot import decode_document, encode_document

PRESETS = "graph/inputTemplatesV1"


def references(graph: PxpGraph):
    for trace in graph.traces:
        yield from trace_wave_references(trace)
    for image in graph.images:
        yield from (image.wave, image.x_wave, image.y_wave)
    for contour in graph.contours:
        yield contour.wave
    yield from graph.style.axis_defaults.user_ticks or ()
    for axis in graph.axes:
        yield from axis.style.user_ticks or ()


def capture_figure(document: EditableGraphDocument, graph: PxpGraph) -> dict:
    source = document.render_source()
    graphs = {graph.name: graph}
    pending = [graph]
    while pending:
        parent = pending.pop()
        children = {item.graph for item in parent.layout_items}
        for child in source.graphs:
            if child.name not in graphs and (child.host == parent.name or child.name in children):
                graphs[child.name] = child
                pending.append(child)

    inputs = {}
    for item in graphs.values():
        for ref in references(item):
            if not ref:
                continue
            wave = source.wave(ref)
            if wave is None:
                raise ValueError(f"Missing wave: {ref}")
            inputs[wave.igor_path] = dict(name=wave.name, unit=wave.data_units, ndim=len(wave.shape),
                                          text=np.dtype(wave.dtype).kind in "SU",
                                          scaling=wave.dimension_scaling, units=wave.dimension_units)

    # Only encode the selected graph tree. Never persist arrays, procedures or file history.
    clean = tuple(replace(g, recreation_raw="", issues=(),
                          host=g.host if g.host in graphs else "",
                          host_rect=g.host_rect if g.host in graphs else None) for g in graphs.values())
    metadata, _ = encode_document(replace(empty_document().source, graphs=clean), include_arrays=False)
    return dict(metadata=metadata, inputs=inputs,
                layout={name: document.current.layout[name] for name in graphs if name in document.current.layout})


def figure_slots(figure: dict) -> tuple[Slot, ...]:
    return tuple(Slot(path, f"{path.removeprefix('root:')} · {spec['ndim']}D" + (" · text" if spec["text"] else ""),
                      spec["unit"] or "1") for path, spec in figure["inputs"].items())


def save_figure(window) -> None:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from materials_data_studio.ui.localization import tr

    if not window.confirm_property_edits():
        return
    graph = window.graph()
    title = tr("Save Figure as Template…")
    if graph is None:
        QMessageBox.information(window, title, tr("Select a graph first."))
        return
    name, ok = QInputDialog.getText(window, title, tr("Template name"), text=graph.name)
    name = name.strip()
    if not ok or not name:
        return
    settings = create_settings()
    try:
        saved = json.loads(str(settings.value(PRESETS, "{}")))
        if not isinstance(saved, dict):
            raise ValueError
        if name in saved and QMessageBox.question(
            window, name, tr("Overwrite this template?"), defaultButton=QMessageBox.StandardButton.No
        ) != QMessageBox.StandardButton.Yes:
            return
        saved[name] = dict(figure=capture_figure(window.editor.document, graph), fields={})
        settings.setValue(PRESETS, json.dumps(saved, ensure_ascii=False, allow_nan=False))
        settings.sync()
        if isinstance(settings, QSettings) and settings.status() != QSettings.Status.NoError:
            raise OSError
    except (OSError, TypeError, ValueError) as error:
        QMessageBox.warning(window, title, f"{tr('Could not save templates.')} {error}")


def create_figure(document: EditableGraphDocument, figure: dict, bindings: dict[str, Binding],
                  stop: Event) -> tuple[str, GraphState]:

    snapshot = decode_document(figure["metadata"], b"", wave_headers={})
    target = document.render_source()
    paths = {wave.igor_path.casefold() for wave in target.waves}
    number = 1
    while any(path.startswith(f"root:templates:custom_{number}:") for path in paths):
        number += 1
    waves = []
    renames = {}
    for path, spec in figure["inputs"].items():
        if stop.is_set():
            raise InterruptedError
        binding = bindings[path]
        source = binding.column.source
        dimension = 1 if isinstance(source, LoadedTable) else len(source.shape)
        text = not isinstance(source, LoadedTable) and np.dtype(source.dtype).kind in "SU"
        if dimension != spec["ndim"] or text != spec["text"]:
            raise ValueError(f"{path}: Choose a wave of the indicated dimension and type.")
        if isinstance(source, LoadedTable):
            data, _ = binding.read(spec["name"], allow_gaps=True, cancelled=stop)
            wave = replace(make_wave(path, data), dimension_scaling=tuple(map(tuple, spec["scaling"])),
                           dimension_units=tuple(spec["units"]))
        else:
            # Full waves can share immutable storage while retaining independent identities.
            wave = replace(source, igor_path=path, name=spec["name"], id=uuid.uuid4().hex)
            if binding.rows:
                start, end = binding.rows
                if end > source.shape[0]:
                    raise ValueError(f"{path}: Invalid row range")
                wave = make_wave(path, source.data[start:end], wave)
                if source.dimension_scaling:
                    offset, delta = source.dimension_scaling[0]
                    wave = replace(wave, dimension_scaling=((offset + start * delta, delta), *wave.dimension_scaling[1:]))
                if source.dimension_labels:
                    wave = replace(wave, dimension_labels=(source.dimension_labels[0][start:end], *wave.dimension_labels[1:]))
            if binding.factor != 1.0 or binding.offset:
                if text:
                    raise ValueError("Cannot convert text waves.")
                wave = make_wave(path, np.asarray(wave.data, dtype=float) * binding.factor + binding.offset, wave)
        waves.append(replace(wave, data_units=binding.unit if binding.unit != "1" else ""))
        renames[path] = f"root:Templates:Custom_{number}:" + path.removeprefix("root:")

    working = empty_document()
    working.current = GraphState(snapshot.graphs, figure["layout"], tuple(waves))
    moved = relocate_waves(working, renames)
    used = {g.name.casefold() for g in target.graphs} | {name.casefold() for name in target.tables}
    names = {}
    for graph in moved.graphs:
        names[graph.name] = unique_igor_name(graph.name, used, fallback="Graph")
    after = document.current.clone()
    after.waves = (*target.waves, *(moved.waves or ()))
    for graph in moved.graphs:
        name = names[graph.name]
        items = tuple(replace(item, graph=names[item.graph]) for item in graph.layout_items)
        style = graph.style
        if ticks := style.axis_defaults.user_ticks:
            old = working.render_source()
            values, labels = (old.wave(ref) for ref in ticks)
            if values is None or labels is None:
                raise ValueError("Missing wave")
            updated = (renames[values.igor_path], renames[labels.igor_path])
            style = replace(style, axis_defaults=replace(style.axis_defaults, user_ticks=updated))
        after.graphs += (replace(graph, name=name, host=names.get(graph.host, ""), layout_items=items, style=style),)
        if graph.name in moved.layout:
            after.layout[name] = moved.layout[graph.name]
    validate_references(document, after)
    return names[moved.graphs[0].name], after
