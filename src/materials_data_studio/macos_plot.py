"""Interactive SwiftUI plots. Only the service thread touches the Agg canvas."""
from __future__ import annotations

import base64
import math
from io import BytesIO
from typing import Any
from uuid import uuid4

import numpy as np
from matplotlib.figure import Figure


def render_preview(figure: Figure) -> str:
    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=figure.dpi)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class InteractivePlot:
    """Keep data and artists in the service, including linked residual axes."""

    def __init__(self, figure: Figure):
        self.figure = figure
        self.token = uuid4().hex
        self.logs = [[a.get_xscale() == "log", a.get_yscale() == "log"] for a in figure.axes]
        self.home = self.limits()
        self.legends = [legend for a in figure.axes if (legend := a.get_legend()) is not None]
        self.cursor_cache: dict = {}
        self.points: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        self.grid = [any(line.get_visible() for line in lines) for lines in
                     (figure.axes[0].get_xgridlines(), figure.axes[0].get_ygridlines())]
        self.default_grid = self.grid.copy()

    def limits(self) -> list[list[float]]:
        return [[math.log10(v) if flags[i // 2] else float(v)
                 for i, v in enumerate((*a.get_xlim(), *a.get_ylim()))]
                for a, flags in zip(self.figure.axes, self.logs, strict=True)]

    def snapshot(self) -> dict[str, Any]:
        image = render_preview(self.figure)
        return {"preview": image, "plotInfo": {
            "token": self.token, "home": self.home, "logs": self.logs, "grid": self.grid,
            "hasLegend": bool(self.legends), "legend": all(item.get_visible() for item in self.legends),
            "axes": [[*a.get_position().bounds, *limits]
                     for a, limits in zip(self.figure.axes, self.limits(), strict=True)],
        }}

    def cursor(self, request: dict[str, Any]) -> dict[str, Any]:
        from materials_data_studio.plotting.cursor_values import intersections

        index, x, y = request["axis"], request["x"], request["y"]
        axis = self.figure.axes[index]
        values = set()
        for line in axis.lines:
            if not line.get_visible() or line.get_transform() != axis.transData:
                continue
            key = id(line)
            if key not in self.points:
                px, py = line.get_xydata().T
                with np.errstate(invalid="ignore", divide="ignore"):
                    self.points[key] = (np.log10(px) if self.logs[index][0] else px,
                                        np.log10(py) if self.logs[index][1] else py)
            px, py = self.points[key]
            values.update(intersections(self.cursor_cache, key, px, py, x, y, request["tolerance"],
                                        line.get_linestyle() == "None"))
        low, high = self.limits()[index][2:]
        return {"values": sorted(v for v in values if low <= v <= high), "guides": []}

    def settings_for(self, target: InteractivePlot) -> dict[str, Any] | None:
        current = self.limits()
        legend = all(item.get_visible() for item in self.legends)
        if current == self.home and self.grid == self.default_grid and legend:
            return None
        ranges = [row.copy() for row in target.home]
        for old, actual, updated in zip(self.home, current, ranges, strict=True):
            for i in (0, 2):
                if old[i:i+2] != actual[i:i+2]:
                    updated[i:i+2] = actual[i:i+2]
        return {"ranges": ranges, "grid": self.grid, "legend": legend}

    def redraw(self, request: dict[str, Any]) -> dict[str, Any]:
        ranges = request["ranges"]
        grid = request["grid"]
        if len(ranges) != len(self.home) or len(grid) != 2 or not all(type(g) is bool for g in grid):
            raise ValueError("Invalid plot settings.")
        for bounds, flags, original in zip(ranges, self.logs, self.home, strict=True):
            if len(bounds) != 4 or not all(math.isfinite(v) for v in bounds):
                raise ValueError("Invalid plot limits.")
            for i in (0, 2):
                span = bounds[i + 1] - bounds[i]
                ratio = span / (original[i + 1] - original[i])
                if not 1e-10 <= ratio <= 100 or (flags[i // 2] and max(map(abs, bounds[i:i+2])) > 300):
                    raise ValueError("Plot limits outside supported range.")
        for axis, bounds, flags in zip(self.figure.axes, ranges, self.logs, strict=True):
            for i, setter in ((0, axis.set_xlim), (2, axis.set_ylim)):
                setter(*(10.0**v if flags[i // 2] else v for v in bounds[i:i+2]))
            axis.xaxis.grid(grid[0])
            axis.yaxis.grid(grid[1])
        self.grid = grid
        for legend in self.legends:
            legend.set_visible(request["legend"] is True)
        return self.snapshot()


def linked_figure(main, residual, theme: str) -> Figure:
    from dataclasses import replace

    from materials_data_studio.plotting.appearance import active_plot_appearance
    from materials_data_studio.plotting.matplotlib_backend import draw_spec

    figure = Figure(figsize=(7, 5.5), dpi=145)
    upper, lower = figure.subplots(2, sharex=True, height_ratios=[3, 1])
    appearance = active_plot_appearance()
    draw_spec(upper, main, appearance=appearance, theme=theme)
    draw_spec(lower, replace(residual, x_range=main.x_range, x_log_scale=main.x_log_scale),
              appearance=appearance, theme=theme)
    upper.set_xlabel("")
    upper.tick_params(labelbottom=False)
    lower.axhline(0, color="#94A3B8", linestyle="--", linewidth=0.8)
    figure.tight_layout()
    return figure


def fit_preview(window, theme: str) -> Figure:
    """Show the same curves and regions before, during and after refinement."""
    from dataclasses import replace

    from materials_data_studio.core.models import PlotStyle
    from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec

    spec = window.main_plot
    result = window._result
    if result is not None:
        curves = [replace(c, x=result.x, y=y) for c, y in zip(
            spec.curves, (result.observed, result.calculated, result.background), strict=True)]
        spec = replace(spec, curves=curves)
    if theme == "dark":
        observed = spec.curves[0]
        spec = replace(spec, curves=[replace(observed, style=replace(observed.style, color="#CBD5E1")),
                                     *spec.curves[1:]])
    observed, calculated = spec.curves[:2]
    residual = CurveSpec(observed.x, observed.y - calculated.y, "Residual",
                         PlotStyle(color="#CBD5E1" if theme == "dark" else "#475569", line_width=0.8, marker="none"))
    figure = linked_figure(spec, PlotSpec(spec.x_label, "Residual", [residual], legend_enabled=False), theme)
    groups = result.groups if result is not None else window._preview_groups
    if groups:
        low = float(np.nanmin(observed.y))
        span = max(float(np.nanmax(observed.y)) - low, 1.0)
        positions = [g.fitted_two_theta_deg if math.isfinite(g.fitted_two_theta_deg)
                     else g.calculated_two_theta_deg for g in groups]
        figure.axes[0].vlines(positions, low - .08 * span, low - .02 * span, color="#2563EB", linewidth=.8)
    for axis in figure.axes:
        axis.axvspan(window.fit_min.value(), window.fit_max.value(), color="#2563EB", alpha=.07, zorder=-20)
        for start, end in window._excluded_ranges():
            axis.axvspan(start, end, color="#DC2626", alpha=.14, zorder=-10)
    return figure
