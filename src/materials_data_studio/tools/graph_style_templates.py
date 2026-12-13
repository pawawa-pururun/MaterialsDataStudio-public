"""User-defined Graph Editor styles, independent of waves and document history."""
from __future__ import annotations

import json
from dataclasses import replace

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QInputDialog, QMessageBox

from materials_data_studio.core.settings import create_settings
from materials_data_studio.ui.localization import tr

KEY = "graph/styleTemplatesV1"
GRAPH = ["width_points", "height_points", "width_aspect", "height_aspect", "margins", "plot_background", "dash_patterns", "font_size", "font_family", "relative_font_size", "font_multiplier", "marker_size"]
AXIS = ["tick", "mirror", "thickness", "major_length", "minor_length", "major_thickness", "minor_thickness", "medium_length", "medium_thickness", "minor_enabled", "grid", "font_family", "font_size", "font_style", "label_margin", "label_rotation", "tick_rotation", "axis_color", "label_color", "tick_color", "tick_label_color", "grid_color", "grid_hair", "standoff", "zero_line", "zero_thickness"]
TRACE = ["mode", "marker", "marker_size", "line_width", "color_igor", "marker_fill_igor", "marker_stroke_igor", "marker_thickness", "opaque", "use_marker_stroke", "line_style", "line_cap", "line_join"]


def capture(graph):
    def select(obj, keys):
        return {key: getattr(obj, key) for key in keys}

    return {
        "graph": select(graph.style, GRAPH),
        "defaults": select(graph.style.axis_defaults, AXIS),
        "axes": {axis.name: select(axis.style, AXIS) for axis in graph.axes},
        "traces": [select(trace, TRACE) for trace in graph.traces],
    }


def apply_style(graph, template):
    def restore(value):
        return tuple(map(restore, value)) if isinstance(value, list) else value

    def update(obj, values, keys):
        return replace(obj, **{key: restore(values[key]) for key in keys})

    defaults = update(graph.style.axis_defaults, template["defaults"], AXIS)
    style = replace(update(graph.style, template["graph"], GRAPH), axis_defaults=defaults)
    axes = tuple(
        replace(axis, style=update(axis.style, template["axes"].get(axis.name, template["defaults"]), AXIS))
        for axis in graph.axes
    )
    styles = template["traces"]
    traces = tuple(
        update(trace, styles[i], TRACE) if i < len(styles) else trace
        for i, trace in enumerate(graph.traces)
    )
    return replace(graph, style=style, axes=axes, traces=traces)


def manage_style(window, operation):
    title = tr({"save": "Save Current Style…", "apply": "Apply Saved Style…", "delete": "Delete Saved Style…"}[operation])
    graph = None
    if operation != "delete":
        if not window.confirm_property_edits():
            return
        graph = window.graph()
        if graph is None:
            QMessageBox.information(window, title, tr("Select a graph first."))
            return

    settings = create_settings()
    try:
        values = json.loads(str(settings.value(KEY, "{}")))
        if not isinstance(values, dict):
            raise ValueError
        if operation == "save":
            name, ok = QInputDialog.getText(window, title, tr("Template name"))
            name = name.strip()
            if not ok or not name:
                return
            if name in values and QMessageBox.question(
                window, title, tr("Overwrite this template?"), defaultButton=QMessageBox.StandardButton.No
            ) != QMessageBox.StandardButton.Yes:
                return
            values[name] = capture(graph)
        else:
            if not values:
                QMessageBox.information(window, title, tr("Save a graph style template first."))
                return
            name, ok = QInputDialog.getItem(window, title, tr("Template name"), sorted(values), 0, False)
            if not ok:
                return
            if operation == "apply":
                updated = apply_style(graph, values[name])
                if updated != graph:
                    window.editor.edit_graph(updated, tr("Apply Graph Style Template"))
                return
            if QMessageBox.question(
                window, title, tr("Delete this template?"), defaultButton=QMessageBox.StandardButton.No
            ) != QMessageBox.StandardButton.Yes:
                return
            del values[name]
        settings.setValue(KEY, json.dumps(values, ensure_ascii=False))
        settings.sync()
        if isinstance(settings, QSettings) and settings.status() != QSettings.Status.NoError:
            raise OSError
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        QMessageBox.warning(window, title, tr("Could not read or save graph style templates."))
