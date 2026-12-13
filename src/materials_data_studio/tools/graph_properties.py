"""Shared Graph Editor inspector fields and atomic property changes."""

from __future__ import annotations

import copy
import math
from dataclasses import replace
from decimal import Decimal
from typing import Any

import numpy as np

from materials_data_studio.plotting.colors import igor_color
from materials_data_studio.tools.graph_render import explicit_font, label_position
from materials_data_studio.tools.pxp_model import PxpAxis, PxpGraph
from materials_data_studio.tools.pxp_render import (
    _annotation_anchor,
    _graph_margins,
    _style,
    _visual_scale,
    annotation_offsets,
)
from materials_data_studio.tools.pxp_style import COLORMAPS


def visual_choices(kind: str) -> list[tuple[str, int]]:
    if kind == "line":
        return [("Solid" if i == 0 else f"Pattern {i}", i) for i in range(18)]
    labels = {0: "+", 1: "×", 2: "✳", 5: "□", 6: "△", 7: "◇", 8: "○", 16: "■", 17: "▲", 18: "◆", 19: "●"}
    return [(labels.get(i, "Symbol") + f"  ({i})", i) for i in range(63)]


class GraphProperties:
    def _property_style(self: Any):
        graph = self.graph()
        assert graph is not None
        return graph.style

    def graph_layout(self: Any) -> dict[str, Any]:
        graph = self.graph()
        return copy.deepcopy(self.editor.document.current.layout.get(graph.name, {})) if self.editor and graph else {}

    def _geometry_fields(self: Any, _identifier):
        graph = self.graph()
        assert graph is not None
        unit = self.graph_layout().get("dimension_unit", "pt")
        factor = {"pt": 1, "in": 72, "cm": 72 / 2.54}.get(unit, 1)
        def display(value):
            return None if value is None else value / factor
        return [
            ("dimension_unit", "Units", unit, [("Points", "pt"), ("Inches", "in"), ("Centimeters", "cm")]),
            ("width_points", "Plot width", display(graph.style.width_points), float),
            ("height_points", "Plot height", display(graph.style.height_points), float),
            ("width_aspect", "Width / height aspect", self._property_style().width_aspect, float),
            ("height_aspect", "Height / width aspect", self._property_style().height_aspect, float),
            ("font_family", "Graph default font", self._property_style().font_family, str),
            ("font_size", "Graph default size (pt; 0 = auto)", self._property_style().font_size, float),
            ("relative_font_size", "Relative font size (%)", self._property_style().relative_font_size, float),
            ("font_multiplier", "Font / marker multiplier (%)", self._property_style().font_multiplier, float),
            ("marker_size", "Graph default marker size", self._property_style().marker_size, float),
            *[(f"margin_{side}", f"{side.title()} margin", display(dict(graph.style.margins).get(side)), float)
              for side in ("left", "right", "bottom", "top")]]

    def _axis_fields(self: Any, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        axis = next((a for a in graph.axes if a.name == identifier), PxpAxis(identifier))
        style = _style(graph, identifier)
        position = self.graph_layout().get("labels", {}).get(identifier, {})
        document = self.editor.document.render_source() if self.editor else None
        waves = document.waves if document else ()
        locations = [("None", ""), *((w.igor_path, w.igor_path) for w in waves if len(w.shape) == 1 and np.dtype(w.dtype).kind in "iuf")]
        labels = [("None", ""), *((w.igor_path, w.igor_path) for w in waves if len(w.shape) in {1, 2} and np.dtype(w.dtype).kind in "US")]
        ticks = style.user_ticks or ("", "")
        def canonical(ref):
            wave = document.wave(ref) if document else None
            return wave.igor_path if wave is not None else ref
        return [
            ("tick_mode", "Tick mode", "waves" if style.user_ticks else "manual" if style.manual_ticks else "auto",
             [("Auto Ticks", "auto"), ("Computed Manual Ticks", "manual"), ("User Ticks from Waves", "waves")]),
            ("tick_locations", "Locations (numeric wave)", canonical(ticks[0]), locations),
            ("tick_labels", "Labels (text wave)", canonical(ticks[1]), labels),
            ("minimum", "Range minimum", axis.limits[0] if axis.limits else None, float),
            ("maximum", "Range maximum", axis.limits[1] if axis.limits else None, float),
            ("log", "Scale", "date" if style.date_info else style.log or 0,
             [("Linear", 0), ("Log 10", 1), ("Log 2", 2), ("Date/Time", "date")]),
            ("log_linear", "LogLin", bool(style.log_linear), bool),
            ("canonical_tick", "Canonic tick", style.manual_ticks[0] if style.manual_ticks else None, float),
            ("major_interval", "Tick increment", style.manual_ticks[1] if style.manual_ticks else None, float),
            ("manual_exponent", "Common power of ten", style.manual_ticks[2] if style.manual_ticks else None, int),
            ("manual_digits", "Digits after decimal point", style.manual_ticks[3] if style.manual_ticks else None, int),
            ("minor_count", "Number per major tick", style.manual_minor[0] if style.manual_minor else None, int),
            ("minor_emphasis", "Emphasize every", style.manual_minor[1] if style.manual_minor else None, int),
            ("tick_thousands", "Thousands separator", bool(style.tick_thousands), bool),
            ("zero_is_zero", "Zero is '0'", bool(style.zero_is_zero), bool),
            ("trim_trailing_zero", "No trailing zeros", bool(style.trim_trailing_zero), bool),
            ("trim_leading_zero", "No leading zero", bool(style.trim_leading_zero), bool),
            ("tick_prefix_exponent", "Tick unit prefix is exponent", bool(style.tick_prefix_exponent), bool),
            ("tick_unit", "No units in tick labels", bool(style.tick_unit), bool),
            ("tick_units_every", "Units in every tick label", bool(style.tick_units_every), bool),
            ("tick_count", "Approximate major tick count (auto subset)", style.tick_count, int),
            ("low_trip", "Switch to exponential below", style.low_trip, float),
            ("high_trip", "Switch to exponential above", style.high_trip, float),
            ("notation", "Exponential notation", style.notation, [("Automatic", None), ("Engineering", 0), ("Scientific", 1)]),
            ("prescale_exponent", "Exponent prescale", style.prescale_exponent, int),
            ("grid_from", "Draw from (%)", 100 * (style.grid_extent or (0, 1))[0], float),
            ("grid_to", "Draw to (%)", 100 * (style.grid_extent or (0, 1))[1], float),
            ("grid", "Grid lines", style.grid or 0, [("Off", 0), ("On", 1), ("Major Only", 2)]),
            ("grid_color", "Grid color", self._hex(style.grid_color) if style.grid_color is not None else "", str),
            ("grid_hair", "Grid thickness", style.grid_hair, [("Automatic", None), ("Normal", 0), ("Half", 1), ("Quarter", 2), ("Eighth", 3)]),
            ("zero_line", "Zero line style", style.zero_line or 0, [("Off", 0), ("Solid", 1), *((str(i - 1), i) for i in range(2, 19))]),
            ("zero_thickness", "Zero line thickness (pt)", style.zero_thickness, float),
            ("grid_style", "Grid style", style.grid_style or 0, [("Automatic", 0), ("Dotted / dashed", 1), ("All dotted", 2), ("Solid / dotted", 3), ("Solid / tiny dotted", 4), ("All solid", 5)]),
            ("tick_separation", "Minimum log minor separation (px)", style.tick_separation, float),
            ("tick_zap_text", "Hide tick labels at values (comma-separated)", ",".join(map(str, style.tick_zap or ())), str),
            ("minor_enabled", "Show minor ticks", style.minor_enabled is not False, bool),
            ("tick", "Tick direction", style.tick or 0, [("Outside", 0), ("Cross", 1), ("Inside", 2), ("None", 3)]),
            ("major_length", "Major tick length (pt)", style.major_length, float),
            ("minor_length", "Minor tick length (pt)", style.minor_length, float),
            ("medium_length", "Emphasized minor tick length (pt)", style.medium_length, float),
            ("medium_thickness", "Emphasized minor tick width (pt)", style.medium_thickness, float),
            ("tick_rotation", "Tick label rotation (deg)", style.tick_rotation, float),
            ("no_label", "Labels", style.no_label or 0, [("On", 0), ("Axis Only", 1), ("Off", 2)]),
            ("major_thickness", "Major tick width (pt)", style.major_thickness, float),
            ("minor_thickness", "Minor tick width (pt)", style.minor_thickness, float),
            ("subminor_length", "Log subminor tick length (pt)", style.subminor_length, float),
            ("subminor_thickness", "Log subminor tick width (pt)", style.subminor_thickness, float),
            ("standoff", "Axis stand-off", bool(style.standoff), bool),
            ("axis_offset", "Axis offset (character widths)", style.axis_offset, float),
            *(([("free_position_text", "Free position (points or value,axis)", ",".join(map(str, axis.free_position))
                 if isinstance(axis.free_position, tuple) else axis.free_position, str)])
              if identifier not in {"left", "right", "bottom", "top"} else []),
            ("axis_from", "Draw axis from (%)", 100 * (axis.enable or (0, 1))[0], float),
            ("axis_to", "Draw axis to (%)", 100 * (axis.enable or (0, 1))[1], float),
            ("axis_on_top", "Draw on top of traces", bool(style.axis_on_top), bool),
            ("category_gap_pct", "Category gap (%)", None if style.category_gap is None else style.category_gap * 100, float),
            ("bar_gap_pct", "Bar gap (%)", None if style.bar_gap is None else style.bar_gap * 100, float),
            ("font_style", "Font style", style.font_style or 0,
             [(label, (value & 7) | ((value & 8) << 1)) for value, label in enumerate(("Plain", "Bold", "Italic", "Bold + italic",
              "Underline", "Bold + underline", "Italic + underline", "Bold + italic + underline",
              "Strikethrough", "Bold + strikethrough", "Italic + strikethrough",
              "Bold + italic + strikethrough", "Underline + strikethrough", "Bold + underline + strikethrough",
              "Italic + underline + strikethrough", "Bold + italic + underline + strikethrough"))]),
            ("label_line_spacing", "Label extra line spacing (pt)", style.label_line_spacing, float),
            ("thickness", "Axis width (pt)", style.thickness, float),
            ("axis_color", "Axis line color (#RRGGBB)", self._hex(style.axis_color) if style.axis_color is not None else "", str),
            ("label_color", "Axis label color (#RRGGBB)", self._hex(style.label_color) if style.label_color is not None else "", str),
            ("major_tick_color", "Major tick color (blank inherits)", self._hex(style.major_tick_color) if style.major_tick_color is not None else "", str),
            ("minor_tick_color", "Minor tick color (blank inherits)", self._hex(style.minor_tick_color) if style.minor_tick_color is not None else "", str),
            ("tick_label_color", "Tick label color (#RRGGBB)", self._hex(style.tick_label_color) if style.tick_label_color is not None else "", str),
            ("tick_enable_min", "Tick / label lower bound (-inf = unbounded)", (style.tick_enable or (-math.inf, math.inf))[0], float),
            ("tick_enable_max", "Tick / label upper bound (inf = unbounded)", (style.tick_enable or (-math.inf, math.inf))[1], float),
            ("mirror", "Mirror / frame", style.mirror or 0, [("None", 0), ("Ticks", 1), ("Frame", 2), ("Ticks + labels", 3)]),
            ("label", "Label (Igor formatting allowed)", axis.label_raw, str),
            ("font_family", "Label / tick font", style.font_family, str),
            ("font_size", "Label / tick size (pt; 0 = graph default)", axis.style.font_size, float),
            ("label_rotation", "Label rotation offset (deg)", style.label_rotation, float),
            ("tick_label_offset", "Tick label offset (pt)", style.tick_label_offset, float),
            ("label_margin", "Axis label margin (pt)", style.label_margin, float),
            ("offset_points", "Label perpendicular offset (pt)", position.get("offset_points"), float),
            ("lateral", "Label lateral position (0–1)", position.get("lateral"), float),
            ("label_position_mode", "Native label coordinate mode", style.label_position_mode or 0, [("Compatibility", 0), ("Window absolute", 1), ("Window font-scaled", 2), ("Axis absolute", 3), ("Axis font-scaled", 4)]),
            ("label_position", "Native perpendicular position (pt)", axis.style.label_position, float),
            ("label_lateral_position", "Native lateral offset (pt; vertical positive down)", axis.style.label_lateral_position, float),
        ]

    def _trace_fields(self: Any, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        trace = next(t for t in graph.traces if t.name == identifier)
        settings = self.graph_layout().get("view", {}).get("traces", {}).get(identifier, {})
        channel_fields = [
            ("z_color_config", "Point color\nwave,min,max,table\n[,reverse[,colorWave]]", ",".join("*" if v is None else str(v) for v in trace.z_color).rstrip(",") if trace.z_color else "", str),
            ("log_z_color", "Logarithmic point colors", trace.log_z_color, bool),
            ("color_scale", "Show point color scale", trace.color_scale, bool),
            ("z_size_config", "Point size\nwave,min,max\nsizeMin,sizeMax[,axis]", ",".join("*" if v is None else str(v) for v in trace.z_size).rstrip(",") if trace.z_size else "", str),
            ("z_marker_config", "Point marker wave", trace.z_marker or "", str),
            ("z_pattern_config", "Pattern number wave", trace.z_pattern or "", str),
        ]
        box_fields = [] if trace.box is None else [
            ("box_notched", "Notched median confidence interval", trace.box.notched, bool),
            ("box_quartile_method", "Quartiles", trace.box.quartile_method, [("Tukey", 0), ("Minitab", 1), ("Moore and McCabe", 2), ("Mendenhall and Sincich", 3)]),
            ("box_whisker_config", "Whisker method[,parameters]", ",".join(map(str, trace.box.whisker_method)), str),
            ("box_outlier_config", "Outlier method[,parameters]", ",".join(map(str, trace.box.outlier_method)), str),
            ("box_show_data", "Show raw points", trace.box.show_data, [(n, n) for n in ["All", "None", "Outliers", "FarOutliers"]]),
            ("box_show_mean", "Show mean", trace.box.show_mean, bool),
            ("box_show_fences", "Show inner/outer fences", trace.box.show_fences, bool),
            ("box_jitter", "Maximum jitter (fraction of box width)", trace.box.jitter, float),
        ]
        violin_fields = [] if trace.violin is None else [
            ("violin_bandwidth", "KDE bandwidth (0=automatic)", trace.violin.bandwidth, float),
            ("violin_bandwidth_method", "Bandwidth method", trace.violin.bandwidth_method, [("Silverman", 0), ("Scott", 1), ("Bowman/Azzalini", 2)]),
            ("violin_kernel", "KDE kernel", trace.violin.kernel, [("Epanechnikov", 1), ("Bi-weight", 2), ("Tri-weight", 3), ("Triangular", 4), ("Gaussian", 5), ("Rectangular", 6)]),
            ("violin_extension", "KDE extension (bandwidths)", trace.violin.extension, float),
            ("violin_max_density", "Shared maximum density (0=auto)", trace.violin.max_density, float),
            ("violin_side", "Violin side", trace.violin.side, [("Both", 0), ("Left", 1), ("Right", 2)]),
            ("violin_show_data", "Show raw data", trace.violin.show_data, bool),
            ("violin_show_mean", "Show mean", trace.violin.show_mean, bool),
            ("violin_show_median", "Show median", trace.violin.show_median, bool),
            ("violin_jitter", "Jitter", trace.violin.jitter, float),
        ]
        return [("visible", "Visible", settings.get("visible", True), bool),
                ("axis", "Y axis", trace.axis, [(name,name) for name in dict.fromkeys(["left","right",*(a.name for a in graph.axes if (a.side or a.name) not in {"bottom", "top"})])]),
                ("x_axis", "X axis", trace.x_axis, [(name,name) for name in dict.fromkeys(["bottom","top",*(a.name for a in graph.axes if (a.side or a.name) in {"bottom", "top"})])]),
                ("color", "Color (#RRGGBB)", settings.get("color", self._hex(trace.color_igor)), str),
                ("line_width", "Line width (pt)", trace.line_width, float),
                ("x_offset", "Offset: X", trace.offset[0], float),
                ("y_offset", "Offset: Y", trace.offset[1], float),
                ("x_multiplier", "Offset: X Multiplier (0 = unchanged)", trace.multiplier[0], float),
                ("y_multiplier", "Offset: Y Multiplier (0 = unchanged)", trace.multiplier[1], float),
                ("point_range_text", "Display points first,last (blank=all)", ",".join(map(str, trace.point_range)) if trace.point_range else "", str),
                ("error_enabled", "Error bars", bool(trace.error_low or trace.error_high or trace.x_error_low or trace.x_error_high or trace.x_error_formula or trace.y_error_formula), bool),
                ("error_width", "Error bar width (pt)", trace.error_width, float),
                ("error_cap", "Error bar cap size (pt)", trace.error_cap, float),
                ("error_cap_thickness", "Error bar cap width (pt)", trace.error_cap_thickness, float),
                ("error_clip", "Clip error bars", trace.error_clip, bool),
                ("line_style", "Line style", trace.line_style, visual_choices("line")),
                ("marker", "Marker", trace.marker or 0, visual_choices("marker")),
                ("mode", "Trace mode", trace.mode or 0, [("Lines", 0), ("Dots", 2), ("Markers", 3), ("Lines + markers", 4), ("Histogram bars", 5), ("Steps", 6)]),
                ("marker_size", "Marker size (Igor diameter, pt)", trace.marker_size, float),
                ("marker_fill", "Marker fill (#RRGGBB / none)", settings.get("marker_fill", ""), str),
                ("marker_edge", "Marker edge (#RRGGBB)", settings.get("marker_edge", ""), str),
                ("marker_thickness", "Marker edge width (pt)", trace.marker_thickness, float),
                *channel_fields, *(box_fields if trace.box else violin_fields)]

    @staticmethod
    def _hex(color: tuple[int, ...] | None) -> str:
        return "#" + "".join(f"{round(value / 257):02x}" for value in color) if color else "#000000"

    def _annotation_fields(self: Any, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        annotation = next((a for a in graph.annotations if a.name == identifier), None)
        style = annotation.style if annotation else graph.legend_style
        x, y, _ = _annotation_anchor(style)
        settings = self.graph_layout().get("annotations", {}).get(identifier, {})
        return [("raw", "Text / legend (\\s(trace) symbol)", annotation.raw if annotation else graph.legend_raw, str),
                ("visible", "Visible", settings.get("visible", True), bool),
                ("x", "Position X (axes fraction)", x, float), ("y", "Position Y (axes fraction)", y, float),
                ("font", "Font", settings.get("font", ""), str),
                ("font_size", "Font size (pt)", style.font_size, float),
                ("color", "Text color (#RRGGBB)", self._hex(style.color), str),
                ("rotation", "Rotation (deg)", settings.get("rotation", 0), float),
                ("frame", "Border", style.frame != 0, bool),
                ("transparent", "Transparent background", style.transparent, bool)]

    def _image_fields(self: Any, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        image = next(i for i in graph.images if i.wave == identifier)
        values = image.color_range or (None, None)
        tables = sorted({*COLORMAPS, "viridis", "plasma", "magma", "inferno", "cividis", "gray", image.color_table})
        return [("color_table", "Colormap", image.color_table, [(t, t) for t in tables]),
                ("minimum", "Color minimum", values[0], float), ("maximum", "Color maximum", values[1], float),
                ("log_color", "Log normalization", image.log_color, bool),
                ("reverse", "Reverse colormap", image.reverse, bool),
                ("interpolation", "Bilinear interpolation", image.interpolation, bool),
                ("hidden", "Hide image", image.hidden, bool),
                ("colorbar_visible", "Show ColorScale", image.colorbar_visible, bool)]

    def _colorbar_fields(self: Any, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        image = next(i for i in graph.images if i.wave == identifier)
        style = image.colorbar_style
        settings = self.graph_layout().get("colorbars", {}).get(identifier, {})
        position = settings.get("position", (None, None))
        return [("colorbar_visible", "Visible", image.colorbar_visible, bool),
                ("colorbar_label_raw", "Label", image.colorbar_label_raw, str),
                ("x", "Position X (axes fraction)", position[0], float),
                ("y", "Position Y (axes fraction)", position[1], float),
                ("width", "Bar width (pt)", style.width, float),
                ("height", "Bar height (pt; 0 = relative)", style.height, float),
                ("height_percent", "Relative height (%)", style.height_percent, float),
                ("vertical", "Vertical", style.vertical, bool),
                ("font", "Font", settings.get("font", "Arial"), str),
                ("font_size", "Tick font size (pt)", style.font_size, float),
                ("label_size", "Label font size (pt)", settings.get("label_size", 14), float)]

    def _updated_properties(self: Any, kind, identifier, changes, graph, layout):
        assert self.editor is not None
        changes = dict(changes)
        for key, value in changes.items():
            if isinstance(value, float) and not math.isfinite(value) and key not in {"tick_enable_min", "tick_enable_max"}:
                raise ValueError(f"{key}: enter a finite number")
            if key == "font_size" and value is not None and value < 0:
                raise ValueError("Font size cannot be negative")
            if key == "font_size" and kind in {"geometry", "axis", "label"} and value is not None and value != 0 and not 3 <= value <= 99:
                raise ValueError("Font size must be 0 (inherited/auto) or 3..99 pt")
            if key in {"label_size", "width_points", "height_points", "width_aspect", "height_aspect", "width", "major_interval"} and value is not None and value <= 0:
                raise ValueError(f"{key}: enter a positive number")
            if key in {"error_width", "error_cap", "x_error_cap", "y_error_cap", "error_cap_thickness", "marker_size", "line_width", "marker_thickness", "minor_count", "height", "thickness", "major_length", "minor_length", "major_thickness", "minor_thickness", "medium_thickness", "medium_length", "subminor_length", "subminor_thickness", "tick_count", "tick_separation"} and value is not None and value < 0:
                raise ValueError(f"{key}: cannot be negative")
            if key in {"color", "marker_fill", "marker_edge"} and value:
                from matplotlib.colors import is_color_like
                if not is_color_like(value):
                    raise ValueError(f"{key}: invalid color")
        if kind in {"axis", "label"}:
            axis = next((a for a in graph.axes if a.name == identifier), PxpAxis(identifier))
            style = axis.style
            if "log" in changes:
                mode = changes.pop("log")
                changes.update(log=0 if mode == "date" else mode,
                               date_info=(style.date_info or (0, 1, 0)) if mode == "date" else None)
            for field in ("category_gap", "bar_gap"):
                key = field + "_pct"
                if key in changes:
                    value = changes.pop(key)
                    if value is not None and not 0 <= value <= 100:
                        raise ValueError("Enter a gap between 0 and 100 percent")
                    changes[field] = None if value is None else value / 100
            tick_mode = changes.pop("tick_mode", None)
            locations = changes.pop("tick_locations", None)
            labels = changes.pop("tick_labels", None)
            if tick_mode in {"auto", "manual"}:
                style = replace(style, user_ticks=None)
                style = replace(style, manual_ticks=None, manual_minor=None) if tick_mode == "auto" else replace(style, manual_ticks=style.manual_ticks or (0., 1., 0, 0))
            elif tick_mode == "waves" or locations is not None or labels is not None:
                locations = locations if locations is not None else (style.user_ticks or ("", ""))[0]
                labels = labels if labels is not None else (style.user_ticks or ("", ""))[1]
                document = self.editor.document.render_source()
                numeric, text = document.wave(locations), document.wave(labels)
                if numeric is None or numeric.data.ndim != 1 or numeric.data.dtype.kind not in "iuf" or not np.isfinite(numeric.data).all():
                    raise ValueError("Select a finite one-dimensional numeric locations wave")
                if text is None or text.data.dtype.kind not in "US" or text.data.ndim not in {1, 2} or len(text.data) != len(numeric.data):
                    raise ValueError("Select a text labels wave with the same number of rows as locations")
                style = replace(style, user_ticks=(numeric.igor_path, text.igor_path), manual_ticks=None)
            for key in ("axis_color", "label_color", "major_tick_color", "minor_tick_color", "tick_label_color", "grid_color"):
                if key not in changes:
                    continue
                value = changes[key]
                if value is None or value == "":
                    changes[key] = None
                elif isinstance(value, (tuple, list)) and len(value) in {3, 4} and all(
                    isinstance(channel, int) and not isinstance(channel, bool) and 0 <= channel <= 65535 for channel in value
                ):
                    changes[key] = tuple(value)
                else:
                    changes[key] = igor_color(str(value))
            if {"tick_enable_min", "tick_enable_max"}.intersection(changes):
                previous = _style(graph, identifier).tick_enable or (-math.inf, math.inf)
                lo = changes.pop("tick_enable_min", previous[0])
                hi = changes.pop("tick_enable_max", previous[1])
                lo, hi = (-math.inf if lo is None else float(lo)), (math.inf if hi is None else float(hi))
                if math.isnan(lo) or math.isnan(hi) or lo > hi:
                    raise ValueError("Tick / label bounds must be ordered numbers; -inf and inf are allowed, NaN is not")
                changes["tick_enable"] = (lo, hi)
            if "tick_zap_text" in changes:
                text = changes.pop("tick_zap_text")
                values = tuple(float(v.strip()) for v in str(text).split(",") if v.strip())
                if len(values) > 3 or not all(math.isfinite(v) for v in values):
                    raise ValueError("TickZap accepts at most three finite values")
                changes["tick_zap"] = values
            if "grid_from" in changes or "grid_to" in changes:
                lo, hi = style.grid_extent or (0, 1)
                start = changes.pop("grid_from", lo * 100)
                end = changes.pop("grid_to", hi * 100)
                start = 0 if start is None else start
                end = 100 if end is None else end
                if not 0 <= start <= end <= 100:
                    raise ValueError("Grid bounds must be ordered percentages between 0 and 100")
                changes["grid_extent"] = (start / 100, end / 100)
            for key, lower, upper in (("low_trip", 1e-38, 1), ("high_trip", 1, 1e38),
                                      ("zero_thickness", 0, 5), ("prescale_exponent", -100, 100)):
                value = changes.get(key)
                if value is not None and not lower <= value <= upper:
                    raise ValueError(f"{key} must be between {lower:g} and {upper:g}")
            limits = axis.limits
            if changes.get("log") and limits is not None and min(limits) <= 0 and not {"minimum", "maximum"}.intersection(changes):
                raise ValueError("Logarithmic limits must be positive; change the range first")
            if "minimum" in changes or "maximum" in changes:
                lo = changes.pop("minimum", limits[0] if limits else None)
                hi = changes.pop("maximum", limits[1] if limits else None)
                if (lo is None) != (hi is None) or (lo is not None and (lo == hi or ((changes.get("log", _style(graph, identifier).log) or 0) and min(lo, hi) <= 0))):
                    raise ValueError("Enter two different range endpoints; logarithmic limits must be positive")
                limits = (lo, hi) if lo is not None else None
            if {"canonical_tick", "major_interval", "manual_exponent", "manual_digits"}.intersection(changes):
                requested = set(changes)
                old_canon, old_step, old_exponent, old_digits = style.manual_ticks or (0., 1., 0, 0)
                canon = changes.pop("canonical_tick", old_canon)
                step = changes.pop("major_interval", old_step)
                exponent = changes.pop("manual_exponent", old_exponent)
                digits = changes.pop("manual_digits", old_digits)
                if step and exponent == 0 and "major_interval" in requested and "manual_digits" not in requested:
                    digits = min(15, max(old_digits, -int(Decimal(str(step)).normalize().as_tuple().exponent)))
                canon, step, exponent, digits = canon or 0., step or 1., exponent or 0, digits or 0
                if not -100 <= exponent <= 100 or not 0 <= digits <= 15:
                    raise ValueError("Tick exponent must be -100..100 and digits must be 0..15")
                if not math.isfinite(canon * 10.**exponent) or not 0 < step * 10.**exponent < math.inf:
                    raise ValueError("The scaled manual tick values must be finite")
                style = replace(style, manual_ticks=(canon, step, exponent, digits), tick_count=6 if graph.style.axis_defaults.tick_count == 0 else style.tick_count)
            if {"minor_count", "minor_emphasis"}.intersection(changes):
                old_count, old_emphasis = style.manual_minor or (4, 5)
                count = changes.pop("minor_count", old_count) or 0
                emphasis = changes.pop("minor_emphasis", old_emphasis) or 0
                if not 0 <= count <= 100 or not 0 <= emphasis <= 100:
                    raise ValueError("Minor tick count and emphasis must be 0..100")
                style = replace(style, manual_minor=(count, emphasis), minor_enabled=count > 0)
            for key in ("tick_unit", "tick_units_every"):
                if key in changes:
                    changes[key] = int(changes[key])
            position_changes = {key: changes.pop(key) for key in ("offset_points", "lateral") if key in changes}
            position: dict[str, Any] = {}
            if position_changes:
                position = self.current_label_position(identifier)
                position.update({key: value for key, value in position_changes.items() if value is not None})
            label = changes.pop("label", axis.label_raw)
            label = explicit_font(label, changes.get("font_size"), changes.get("font_family"))
            free = axis.free_position
            if "free_position_text" in changes:
                raw = str(changes.pop("free_position_text")).strip()
                location, sep, cross = raw.partition(",")
                if not location:
                    free = None
                else:
                    value = float(location)
                    cross = cross.strip()
                    axis_names = {a.name for a in graph.axes} | {"left", "right", "top", "bottom", "kwFraction"}
                    if not math.isfinite(value) or (sep and cross not in axis_names):
                        raise ValueError("Enter a finite free position and an existing crossing axis")
                    free = (value, cross) if sep else value
            enable = axis.enable
            if {"axis_from", "axis_to"}.intersection(changes):
                old_start, old_end = enable or (0., 1.)
                start = changes.pop("axis_from", old_start * 100)
                end = changes.pop("axis_to", old_end * 100)
                if start is None or end is None or not 0 <= start < end <= 100:
                    raise ValueError("Axis bounds must be ordered percentages between 0 and 100")
                enable = (start / 100, end / 100)
            style = replace(style, **changes)
            axis = replace(axis, limits=limits, label_raw=label, style=style, enable=enable, free_position=free)
            graph = replace(graph, axes=tuple(axis if a.name == identifier else a for a in graph.axes) if any(a.name == identifier for a in graph.axes) else (*graph.axes, axis))
            if position_changes:
                graph = self.store_label_position(graph, layout, identifier, position)
            graph = self.reserve_label_margin(graph, layout, identifier)
        elif kind == "trace":
            from materials_data_studio.tools.igor_box import modify_box
            from materials_data_studio.tools.igor_trace_channels import apply_channel
            from materials_data_studio.tools.igor_violin import modify_violin
            traces = list(graph.traces)
            if changes.pop("error_enabled", None) is False:
                changes.update(error_low=None, error_high=None, x_error_low=None, x_error_high=None,
                               x_error_formula=None, y_error_formula=None)
            for key, option in [("z_color_config", "zcolor"), ("z_size_config", "zmrksize"), ("z_marker_config", "zmrknum"), ("z_pattern_config", "zpatnum")]:
                if key in changes:
                    value = str(changes.pop(key)).strip()
                    from materials_data_studio.tools.command_services import DocumentServices
                    service = DocumentServices(self.editor.document)
                    apply_channel(traces, identifier, option, "{" + value + "}" if value else "0", lambda ref, svc=service: svc.wave(ref).igor_path)
            for key, option in [("box_notched", "notched"), ("box_quartile_method", "quartileMethod"), ("box_whisker_config", "whiskerMethod"), ("box_outlier_config", "outlierMethod"), ("box_show_data", "showData"), ("box_show_mean", "showMean"), ("box_show_fences", "showFences"), ("box_jitter", "jitter")]:
                if key in changes:
                    value = changes.pop(key)
                    if isinstance(value, bool):
                        value = int(value)
                    if "config" in key:
                        value = "{" + str(value) + "}"
                    modify_box(traces, f"trace={identifier},{option}={value}")
            for key, option in [("bandwidth", "bandwidth"), ("bandwidth_method", "bandwidthMethod"), ("kernel", "kernel"), ("extension", "curveExtension"), ("max_density", "maxDensity"), ("side", "plotSide"), ("show_data", "showData"), ("show_mean", "showMean"), ("show_median", "showMedian"), ("jitter", "jitter")]:
                if "violin_" + key in changes:
                    value = changes.pop("violin_" + key)
                    modify_violin(traces, f"trace={identifier},{option}={int(value) if isinstance(value, bool) else value}")
            graph = replace(graph, traces=tuple(traces))
            trace = next(item for item in graph.traces if item.name == identifier)
            for key, names in (("offset", ("x_offset", "y_offset")), ("multiplier", ("x_multiplier", "y_multiplier"))):
                if any(name in changes for name in names):
                    old = getattr(trace, key)
                    values = tuple(float(changes.pop(name, old[index])) for index, name in enumerate(names))
                    if not np.isfinite(values).all():
                        raise ValueError("Trace offsets and multipliers must be finite")
                    changes[key] = values
            if "axis" in changes or "x_axis" in changes:
                from materials_data_studio.tools.command_services import assign_trace_axes
                graph = assign_trace_axes(graph,identifier,axis=changes.pop("axis",None),x_axis=changes.pop("x_axis",None))
            if "point_range_text" in changes:
                text = str(changes.pop("point_range_text")).strip()
                values = tuple(int(v.strip()) for v in text.split(",")) if text else None
                source_wave = self.editor.document.render_source().wave(next(t.y_wave for t in graph.traces if t.name == identifier))
                if values is not None and (len(values) != 2 or source_wave is None or not 0 <= values[0] <= values[1] < source_wave.shape[0]):
                    raise ValueError("Point range requires first,last inside the Y wave")
                changes["point_range"] = values
            view = layout.setdefault("view", {}).setdefault("traces", {}).setdefault(identifier, {})
            for key in ("visible", "color", "marker_fill", "marker_edge"):
                if key in changes:
                    value = changes.pop(key)
                    if value == "":
                        view.pop(key, None)
                    else:
                        view[key] = value
            graph = replace(graph, traces=tuple(replace(t, **changes) if t.name == identifier else t for t in graph.traces))
        elif kind in {"image", "colorbar"}:
            image = next(i for i in graph.images if i.wave == identifier)
            if kind == "image":
                if "minimum" in changes or "maximum" in changes:
                    old = image.color_range or (None, None)
                    limits = changes.pop("minimum", old[0]), changes.pop("maximum", old[1])
                    if limits[0] is not None and limits[1] is not None and limits[0] >= limits[1]:
                        raise ValueError("Color minimum must be smaller than maximum")
                    changes["color_range"] = limits
                color_limits = changes.get("color_range", image.color_range)
                if changes.get("log_color", image.log_color) and color_limits and color_limits[0] is not None and color_limits[0] <= 0:
                    raise ValueError("Log color minimum must be positive")
                image = replace(image, **changes)
                if "color_table" in changes:
                    from materials_data_studio.tools.pxp_style import freeze_palette
                    image = freeze_palette(image)
            else:
                settings = layout.setdefault("colorbars", {}).setdefault(identifier, {})
                for key in ("font", "label_size"):
                    if key in changes:
                        settings[key] = changes.pop(key)
                bar_position = settings.get("position", self.current_colorbar_position(identifier))
                if "x" in changes or "y" in changes:
                    settings["position"] = [changes.pop("x", bar_position[0]), changes.pop("y", bar_position[1])]
                direct = {key: changes.pop(key) for key in ("colorbar_visible", "colorbar_label_raw") if key in changes}
                image = replace(image, **direct, colorbar_style=replace(image.colorbar_style, **changes))
            graph = replace(graph, images=tuple(image if i.wave == identifier else i for i in graph.images))
        elif kind == "annotation":
            annotation = next((a for a in graph.annotations if a.name == identifier), None)
            style = annotation.style if annotation else graph.legend_style
            raw = changes.pop("raw", annotation.raw if annotation else graph.legend_raw)
            settings = layout.setdefault("annotations", {}).setdefault(identifier, {})
            for key in ("visible", "font", "rotation"):
                if key in changes:
                    settings[key] = changes.pop(key)
            if annotation is None and "visible" in settings:
                layout.setdefault("view", {})["legend"] = settings["visible"]
            x, y, _ = _annotation_anchor(style)
            if "x" in changes or "y" in changes:
                x, y = changes.pop("x", x), changes.pop("y", y)
                # Keep the original alignment/anchor; store offsets explicitly.
                offset_x, offset_y = annotation_offsets(style, x, y)
                changes.update(x_percent=offset_x, y_percent=offset_y)
            if "color" in changes:
                changes["color"] = igor_color(changes["color"])
            raw = explicit_font(raw, changes.get("font_size"), settings.get("font") if "font" in settings else None)
            if "font_size" in changes:
                changes["inherit_graph_font"] = changes["font_size"] == 0
            if "padding" in changes:
                changes["padding_explicit"] = True
            style = replace(style, **changes)
            if annotation:
                updated = replace(annotation, raw=raw, style=style)
                graph = replace(graph, annotations=tuple(updated if a.name == identifier else a for a in graph.annotations))
            else:
                graph = replace(graph, legend_raw=raw, legend_style=style)
        elif kind == "geometry":
            if "dimension_unit" in changes:
                layout["dimension_unit"] = changes.pop("dimension_unit")
            unit = layout.get("dimension_unit", "pt")
            factor = {"pt": 1, "in": 72, "cm": 72 / 2.54}.get(unit, 1)
            for key, value in changes.items():
                if value is not None and (key in {"width_points", "height_points"} or key.startswith("margin_")):
                    changes[key] = value * factor
            if "font_size" in changes:
                changes["relative_font_size"] = None
            elif "relative_font_size" in changes:
                changes["font_size"] = None
            relative_size = changes.get("relative_font_size")
            if relative_size is not None and not 0 <= relative_size <= 100:
                raise ValueError("Relative font size must be 0..100%")
            if "font_multiplier" in changes and not 25 <= changes["font_multiplier"] <= 400:
                raise ValueError("Font multiplier must be 25..400%")
            if changes.get("width_aspect") is not None:
                changes["height_aspect"] = None
            elif changes.get("height_aspect") is not None:
                changes["width_aspect"] = None
            margins = dict(graph.style.margins)
            for key in list(changes):
                if key.startswith("margin_"):
                    value = changes.pop(key)
                    if value is None:
                        margins.pop(key[7:], None)
                    else:
                        margins[key[7:]] = value
            graph = replace(graph, style=replace(graph.style, margins=tuple(margins.items()), **changes))
        if kind == "trace":
            from materials_data_studio.tools.command_services import replace_graph_state
            from materials_data_studio.tools.graph_waves import validate_references
            validate_references(self.editor.document, replace_graph_state(self.editor.document, graph))
        return graph, layout

    @staticmethod
    def reserve_label_margin(graph: PxpGraph, layout: dict[str, Any], identifier: str) -> PxpGraph:
        """Moved labels reserve explicit saved margins, never auto-layout."""
        position = layout.get("labels", {}).get(identifier)
        if not position:
            return graph
        style = _style(graph, identifier)
        axis = next((a for a in graph.axes if a.name == identifier), None)
        side = axis.side if axis and axis.side else "bottom" if identifier == "bottom" else "top" if identifier == "top" else "right" if identifier == "right" else "left"
        if graph.swap_xy:
            side = {"bottom": "left", "left": "bottom", "top": "right", "right": "top"}[side]
        needed = max(0, position["offset_points"]) + (style.font_size or 16) * 1.8
        if needed <= _graph_margins(graph)[side]:
            return graph
        stored_side = {"bottom": "left", "left": "bottom", "top": "right", "right": "top"}[side] if graph.swap_xy else side
        margins = dict(graph.style.margins)
        margins[stored_side] = needed
        return replace(graph, style=replace(graph.style, margins=tuple(margins.items())))

    def current_label_position(self: Any, identifier: str) -> dict[str, Any]:
        self.canvas.draw()
        graph = self.graph()
        assert graph is not None
        artist = next((a for a, target in self.artist_targets.items() if target == ("label", identifier)), None)
        if artist is None:
            return {"coordinate_system": "axis_label", "offset_points": 34, "lateral": 0.5}
        x, y = artist.get_transform().transform(artist.get_position())
        return label_position(artist.axes, artist is artist.axes.xaxis.label, x, y, self.figure.dpi,
                              _visual_scale(self.figure, graph), identifier)

    def current_colorbar_position(self: Any, identifier: str) -> list[float]:
        artist = next((a for a, target in self.artist_targets.items() if target == ("colorbar", identifier)), None)
        if artist is None:
            return [1.05, 0.1]
        box = artist.get_position()
        x, y = self.figure.transFigure.transform((box.x0, box.y0))
        return [float(v) for v in self.figure.axes[0].transAxes.inverted().transform((x, y))]

    def store_label_position(self: Any, graph: PxpGraph, layout: dict[str, Any], identifier: str, position: dict[str, Any]) -> PxpGraph:
        from materials_data_studio.tools.graph_geometry import set_label_position
        artist = next((a for a, target in self.artist_targets.items() if target == ("label", identifier)), None)
        if artist is None:
            raise ValueError("Render the axis before positioning its label")
        horizontal = artist is artist.axes.xaxis.label
        extent = artist.axes.bbox.width if horizontal else artist.axes.bbox.height
        extent *= 72 / self.figure.dpi / _visual_scale(self.figure, graph)
        layout.get("labels", {}).pop(identifier, None)
        return set_label_position(graph, identifier, position, extent)


def property_section(kind: str, key: str) -> str:
    if kind == "axis":
        if key.startswith("grid"):
            return "Grid"
        if key in {"no_label", "label_rotation", "tick_rotation", "label_position_mode", "label_position",
                   "label_lateral_position", "label_margin", "offset_points", "lateral", "tick_label_offset"}:
            return "Label Options"
        if key in {"low_trip", "high_trip", "notation", "prescale_exponent"}:
            return "Ticks and Grids"
        if key in {"tick_thousands", "zero_is_zero", "trim_trailing_zero", "trim_leading_zero",
                   "tick_prefix_exponent", "tick_unit", "tick_units_every", "tick_zap_text", "tick_enable_min", "tick_enable_max"}:
            return "Tick Options"
        if key in {"minimum", "maximum"}:
            return "Axis Range"
        if key in {"tick_mode", "tick_locations", "tick_labels", "canonical_tick", "manual_exponent", "manual_digits", "major_interval", "minor_count", "minor_emphasis", "tick_count"}:
            return "Auto / Man Ticks"
        if key.startswith("label_") or key in {"label", "font", "font_family", "font_size"}:
            return "Axis Label"
        if "tick" in key or key.startswith(("major_", "minor_", "medium_", "subminor_")):
            return "Ticks and Grids"
        return "Axis"
    if kind == "trace":
        if key.startswith("z_") or key in {"log_z_color", "color_scale"}:
            return "Set as f(z)"
        if "offset" in key or "multiplier" in key:
            return "Offsets"
        if "error" in key:
            return "Error Bars"
        if key in {"axis", "x_axis"} or "wave" in key:
            return "Data and Axes"
        if "marker" in key:
            return "Symbol"
        return "Line"
    if kind == "geometry":
        return "Margins" if key.startswith("margin_") else "Fonts" if "font" in key or "marker" in key else "Size"
    if key in {"x", "y", "rotation", "anchor", "x_mode", "y_mode"}:
        return "Position"
    if "font" in key or "size" in key:
        return "Fonts"
    return "Appearance"


def property_group(kind: str, key: str) -> str:
    if kind != "axis":
        return ""
    if key in {"low_trip", "high_trip", "notation", "prescale_exponent"}:
        return "Exponential Labels"
    if key.startswith("grid"):
        return "Grid"
    if key.startswith("zero_line"):
        return "Zero Line"
    if key in {"tick_thousands", "zero_is_zero", "trim_trailing_zero", "trim_leading_zero",
               "tick_prefix_exponent", "tick_unit", "tick_units_every"}:
        return "Tick Label Tweaks"
    if key in {"tick_zap_text", "tick_enable_min", "tick_enable_max"}:
        return "Enable / Inhibit"
    if key in {"canonical_tick", "manual_exponent", "manual_digits", "major_interval"}:
        return "Major Ticks"
    if key in {"minor_count", "minor_emphasis"}:
        return "Minor Ticks"
    if key in {"tick_locations", "tick_labels"}:
        return "User Ticks from Waves"
    if property_section(kind, key) == "Ticks and Grids":
        return "Tick Dimensions"
    return ""
