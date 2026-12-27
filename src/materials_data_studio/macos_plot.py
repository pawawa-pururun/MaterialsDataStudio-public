"""Render the desktop plot widgets offscreen for SwiftUI's image and gesture layer."""
from __future__ import annotations

import base64
import math
from io import BytesIO
from typing import Any
from uuid import uuid4

import numpy as np
from matplotlib.figure import Figure

from materials_data_studio.plotting.plot_spec import PlotSpec


def render_preview(figure: Figure, *, transparent: bool = False) -> str:
    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=figure.dpi, transparent=transparent)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


_application = None


def _ensure_application():
    from PySide6.QtWidgets import QApplication

    global _application
    if QApplication.instance() is None:
        _application = QApplication(["MDSPlotWorker", "-platform", "offscreen"])
        _application.setQuitOnLastWindowClosed(False)
        _application.setStyle("Fusion")


class InteractivePlot:
    """The service owns the same PlotWidgets and ViewBoxes as the desktop."""

    def __init__(self, spec: PlotSpec, theme: str, residual: PlotSpec | None = None, *, fit=None, analysis=False, selection=None, annotate=None):
        import weakref

        from PySide6.QtCore import QCoreApplication, QEvent, Qt
        from PySide6.QtWidgets import QLayout, QVBoxLayout, QWidget

        from materials_data_studio.plotting.pyqtgraph_backend import (
            create_plot_widget,
            link_residual_plot,
            render_plot,
        )

        _ensure_application()
        self.theme = theme
        self.hover = False
        self.token = uuid4().hex
        self.specs = [spec] if residual is None else [spec, residual]
        self.labels = [(s.x_label, s.y_label) for s in self.specs]
        self.logs = [[s.x_log_scale, s.y_log_scale] for s in self.specs]
        self.cursor_cache: dict = {}
        self.points: dict = {}
        self.canvas = QWidget()
        self.canvas.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.canvas.resize(1000, 310 if selection else 780 if residual else 710)
        layout = QVBoxLayout(self.canvas)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.widgets = []
        for i in range(len(self.specs)):
            widget = create_plot_widget(cursor=False, analysis_legend=analysis)
            widget.setProperty("materialsTheme", theme)
            layout.addWidget(widget, 1 if i else 3)
            self.widgets.append(widget)
        self.canvas.show()
        if fit is not None:
            from materials_data_studio.modules.xrd.peak_fitting.preview import (
                apply_fit_theme,
                render_fit,
            )

            render_fit(self.widgets[0], self.widgets[1], spec, residual, fit._preview_groups,
                       (fit.fit_min.value(), fit.fit_max.value()), fit._excluded_ranges())
            apply_fit_theme(self.widgets[0], self.widgets[1], theme)
        else:
            for widget, source in zip(self.widgets, self.specs, strict=True):
                render_plot(widget, source)
            if residual is not None:
                link_residual_plot(*self.widgets)
            if annotate is not None:
                annotate(*self.widgets)
            if selection is not None:
                import pyqtgraph as pg

                self.widgets[0].addItem(pg.LinearRegionItem(selection, movable=False, brush=pg.mkBrush(15, 107, 120, 35)))
        # The stdio service has no running Qt event loop. Flush posted layouts
        # and deferred deletes so replacing a preview releases its source data.
        weakref.finalize(self, self.canvas.deleteLater)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self._layout()
        self.canvas.grab()
        self._layout()
        self.legends = [w.getPlotItem().legend for w in self.widgets if w.getPlotItem().legend is not None]
        item = self.widgets[0].getPlotItem()
        self.grid = [bool(item.getAxis(side).grid) for side in ("bottom", "left")]
        self.default_grid = self.grid.copy()
        self.home = self.limits()
        self._set_ranges(self.home)

    def _layout(self):
        for widget in self.widgets:
            item = widget.getPlotItem()
            item.layout.activate()
            widget.getViewBox().updateAutoRange()

    def _set_ranges(self, ranges):
        for widget, bounds in zip(self.widgets, ranges, strict=True):
            widget.getViewBox().setRange(xRange=bounds[:2], yRange=bounds[2:], padding=0)

    def limits(self) -> list[list[float]]:
        return [[float(v) for axis in widget.getViewBox().viewRange() for v in axis] for widget in self.widgets]

    def image(self) -> str:
        from PySide6.QtCore import QBuffer, QIODevice

        self._layout()
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if not self.canvas.grab().save(buffer, "PNG"):
            raise RuntimeError("Could not encode the analysis preview.")
        return bytes(buffer.data().toBase64().data()).decode("ascii")

    def snapshot(self) -> dict[str, Any]:
        image = self.image()
        axes = []
        width, height = self.canvas.width(), self.canvas.height()
        for widget, bounds in zip(self.widgets, self.limits(), strict=True):
            rect = widget.getViewBox().sceneBoundingRect()
            axes.append([(widget.x() + rect.left()) / width, 1 - (widget.y() + rect.bottom()) / height,
                         rect.width() / width, rect.height() / height, *bounds])
        return {"preview": image, "plotInfo": {
            "renderer": "pyqtgraph", "hover": self.hover, "token": self.token, "home": self.home, "logs": self.logs, "grid": self.grid,
            "hasLegend": bool(self.legends), "legend": all(item.isVisible() for item in self.legends),
            "axes": axes,
        }}

    def cursor(self, request: dict[str, Any]) -> dict[str, Any]:
        from materials_data_studio.plotting.cursor_values import intersections

        index, x, y = request["axis"], request["x"], request["y"]
        values = set()
        for curve in self.specs[index].curves:
            key = id(curve)
            if key not in self.points:
                with np.errstate(invalid="ignore", divide="ignore"):
                    self.points[key] = (np.log10(curve.x) if self.logs[index][0] else curve.x,
                                        np.log10(curve.y) if self.logs[index][1] else curve.y)
            px, py = self.points[key]
            values.update(intersections(self.cursor_cache, key, px, py, x, y, request["tolerance"],
                                        curve.style.line_style == "none"))
        low, high = self.limits()[index][2:]
        return {"values": sorted(v for v in values if low <= v <= high), "guides": []}

    def settings_for(self, target: InteractivePlot) -> dict[str, Any] | None:
        current = self.limits()
        legend = all(item.isVisible() for item in self.legends)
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
        if request.get("fitY"):
            for widget, bounds in zip(self.widgets, ranges, strict=True):
                values = []
                for item in widget.listDataItems():
                    if not item.isVisible():
                        continue
                    x, y = item.getData()
                    if x is not None and y is not None and len(x) == len(y):
                        visible = y[(x >= bounds[0]) & (x <= bounds[1]) & np.isfinite(y)]
                        if visible.size:
                            values.extend([float(visible.min()), float(visible.max())])
                if values:
                    low, high = min(values), max(values)
                    margin = (high - low or abs(low) or 1.) * .05
                    bounds[2:] = [low - margin, high + margin]
        self._set_ranges(ranges)
        self.grid = grid
        for widget in self.widgets:
            widget.showGrid(x=grid[0], y=grid[1])
        for legend in self.legends:
            legend.setVisible(request["legend"] is True)
        return self.snapshot()
