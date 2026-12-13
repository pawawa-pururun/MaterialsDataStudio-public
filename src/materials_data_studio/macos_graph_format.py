"""SwiftUI adapter to the common desktop Graph Editor property inspector."""
from __future__ import annotations

import math
from typing import Any

from materials_data_studio.tools.graph_properties import GraphProperties, property_section


class NativeProperties(GraphProperties):
    def __init__(self, editor, selection):
        self.editor = editor
        self.selection = selection

    def graph(self):
        return self.editor.document.graph(self.selection)

    def targets(self):
        graph = self.graph()
        yield "geometry", graph.name, self._geometry_fields
        axes = [a.name for a in graph.axes] + ["bottom"]
        axes.extend(t.axis for t in graph.traces)
        axes.extend(t.x_axis for t in graph.traces)
        if not graph.traces:
            axes.append("left")
        for axis in dict.fromkeys(axes):
            yield "axis", axis, self._axis_fields
        for trace in graph.traces:
            yield "trace", trace.name, self._trace_fields
        for annotation in graph.annotations:
            yield "annotation", annotation.name, self._annotation_fields
        if not graph.annotations:
            yield "annotation", "legend", self._annotation_fields
        for image in graph.images:
            yield "image", image.wave, self._image_fields
            yield "colorbar", image.wave, self._colorbar_fields

    def snapshot(self):
        for kind, name, fields in self.targets():
            yield {"id": kind + ":" + name, "kind": kind, "name": name,
                   "fields": [descriptor(kind, *item) for item in fields(name)]}

    def prepare_positions(self):
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        from materials_data_studio.tools.graph_render import IgorMatplotlibRenderer

        renderer = IgorMatplotlibRenderer()
        self.figure = Figure(figsize=renderer.export_size(self.graph()))
        self.canvas = FigureCanvasAgg(self.figure)
        self.artist_targets = renderer.render(self.figure, self.editor.document, self.selection)

    def apply(self, request):
        for kind, name, fields in self.targets():
            if request["target"] != kind + ":" + name:
                continue
            specs = {key: spec for key, _, _, spec in fields(name)}
            changes = {key: parse(specs[key], value) for key, value in request["changes"].items()}
            if kind == "colorbar" or {"offset_points", "lateral"} & changes.keys():
                self.prepare_positions()
            graph, layout = self._updated_properties(kind, name, changes, self.graph(), self.graph_layout())
            if kind == "axis":
                additional = set(request.get("axes", ()))
                for group, axis, _ in self.targets():
                    if group == "axis" and axis in additional and axis != name:
                        graph, layout = self._updated_properties(kind, axis, changes, graph, layout)
                        additional.remove(axis)
                if additional:
                    raise ValueError("An axis is no longer available.")
            self.editor.edit_graph(graph, "Format Graph", layout)
            return
        raise ValueError("The formatting target is no longer available.")


def descriptor(kind, key, label, value, spec):
    item: dict[str, Any] = {"id": key, "label": label, "section": property_section(kind, key)}
    if isinstance(spec, list):
        item["choices"] = [str(title) for title, _ in spec]
        value = next((i for i, (_, option) in enumerate(spec) if option == value), -1)
        item["kind"] = "choice"
    elif (key.endswith("_color") and spec is str) or key in ("color", "marker_fill", "marker_edge"):
        item["kind"] = "color"
    else:
        item["kind"] = spec.__name__
    item["value"] = "" if value is None or (isinstance(value, float) and not math.isfinite(value)) else str(value)
    return item


def parse(spec, value):
    if isinstance(spec, list):
        index = int(value)
        if 0 <= index < len(spec):
            return spec[index][1]
    elif spec is bool and value in ("True", "False"):
        return value == "True"
    elif spec in (int, float):
        return spec(value) if value.strip() else None
    elif spec is str:
        return value
    raise ValueError("Invalid graph formatting value.")
