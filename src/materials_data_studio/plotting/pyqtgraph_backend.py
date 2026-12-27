"""Interactive PyQtGraph rendering from PlotSpec."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any, cast

import numpy as np
import pyqtgraph as pg
from pyqtgraph.graphicsItems.ViewBox.ViewBox import ViewBox
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QFont, QPen
from PySide6.QtWidgets import QDialog, QMenu, QMessageBox, QSizePolicy

from materials_data_studio.core.array_revision import ArrayRevisionCache
from materials_data_studio.plotting.appearance import active_plot_appearance
from materials_data_studio.plotting.colors import qt_color
from materials_data_studio.plotting.igor_export import graph_export_state_from_plot_spec
from materials_data_studio.plotting.interactive_export import (
    InteractiveExportDialog,
    export_plot_curves,
    figure_export_spec,
)
from materials_data_studio.plotting.interactive_options import ScientificPlotItem
from materials_data_studio.plotting.marker_symbols import qt_symbol
from materials_data_studio.plotting.matplotlib_backend import export_figure
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.popup_style import prepare_menu_tree

_PEN_STYLES = {
    "solid": Qt.PenStyle.SolidLine,
    "-": Qt.PenStyle.SolidLine,
    "dash": Qt.PenStyle.DashLine,
    "--": Qt.PenStyle.DashLine,
    "dot": Qt.PenStyle.DotLine,
    ":": Qt.PenStyle.DotLine,
    "dash_dot": Qt.PenStyle.DashDotLine,
    "-.": Qt.PenStyle.DashDotLine,
}


class PeakTextItem(pg.TextItem):
    """Keep the start of rotated text anchored just above its marker."""

    def __init__(self, *args, gap=8., **kwargs):
        self.gap = gap
        self._materials_label_options: tuple[Any, ...] | None = None
        super().__init__(*args, **kwargs)

    def updateTextPos(self):
        super().updateTextPos()
        anchor = self.mapToScene(QPointF(0, 0))
        bounds = self.textItem.boundingRect()
        start = self.textItem.mapToScene(QPointF(bounds.left(), bounds.center().y()))
        delta = QPointF(anchor.x() - start.x(), anchor.y() - self.gap - start.y())
        local = self.mapFromScene(anchor + delta) - self.mapFromScene(anchor)
        self.textItem.moveBy(local.x(), local.y())

    def dataBounds(self, ax, frac=1., orthoRange=None):
        return [0., 0.]

    def pixelPadding(self):
        bounds = self.textItem.boundingRect()
        return self.gap + float(np.hypot(bounds.width(), bounds.height()))

_SYMBOLS = {
    "o": "o",
    "s": "s",
    "^": "t1",
    "v": "t",
    "d": "d",
    "D": "d",
    "+": "+",
    "x": "x",
}


class ScientificAxisItem(pg.AxisItem):
    """Independent major/minor tick lengths, including minor-only axes."""

    major_length: float = 6.0
    minor_length: float = 3.0
    grid_pen: QPen | None = None

    def generateDrawSpecs(self, p: Any) -> Any:
        specs = super().generateDrawSpecs(p)
        if specs is None:
            return None
        axis_spec, ticks, labels = specs
        if self.grid:
            grid_pen = getattr(self, "grid_pen", None)
            if grid_pen is not None:
                colored = []
                for pen, start, end in ticks:
                    color = grid_pen.color()
                    color.setAlphaF(color.alphaF() * pen.color().alphaF())
                    colored.append((pg.mkPen(color, width=grid_pen.widthF()), start, end))
                ticks = colored
            return axis_spec, ticks, labels
        baseline = abs(cast(Any, self).style["tickLength"])
        adjusted = []
        for pen, start, end in ticks:
            vector = end - start
            length = float(np.hypot(vector.x(), vector.y()))
            major = abs(length - baseline) < 0.01
            desired = self.major_length if major else self.minor_length
            if length > 0 and desired > 0:
                adjusted.append((pen, start, start + vector * (desired / length)))
        return axis_spec, adjusted, labels


class AnalysisLegend(pg.LegendItem):
    """Return a displaced legend to the nearest visible position after a drag."""

    def mouseDragEvent(self, ev) -> None:
        super().mouseDragEvent(ev)
        if ev.button() == Qt.MouseButton.LeftButton and ev.isFinish():
            self.restore_if_hidden()

    def restore_if_hidden(self) -> None:
        parent = self.parentItem()
        if parent is None:
            return
        frame = parent.boundingRect()
        legend = self.mapRectToParent(self.boundingRect())
        if frame.isEmpty() or legend.isEmpty() or frame.intersects(legend):
            return
        margin = 6.
        left, top = frame.left() + margin, frame.top() + margin
        right = max(left, frame.right() - legend.width() - margin)
        bottom = max(top, frame.bottom() - legend.height() - margin)
        target = QPointF(min(max(legend.left(), left), right), min(max(legend.top(), top), bottom))
        self.autoAnchor(self.pos() + target - legend.topLeft())


class RightDragZoomViewBox(ViewBox):
    """Keep three-button panning but use right-drag for rectangle zoom."""

    def enableAutoRange(self, axis: Any = None, enable: Any = True, x: Any = None, y: Any = None) -> None:
        super().enableAutoRange(axis=axis, enable=enable, x=x, y=y)
        if self.autoRangeEnabled()[0]:
            # Bounds of a clipped curve describe only its old zoomed display.
            # Rebuild through the public API before asking Auto Scale for bounds.
            for item in getattr(self, "addedItems", ()):
                if isinstance(item, pg.PlotDataItem) and item.opts.get("clipToView"):
                    item.setClipToView(False)
                    item.setClipToView(True)
            self.updateAutoRange()

    def mouseDragEvent(self, event, axis=None) -> None:  # type: ignore[no-untyped-def]
        if (
            axis is None
            and self.state["mouseMode"] == ViewBox.PanMode
            and event.button() == Qt.MouseButton.RightButton
        ):
            event.accept()
            if event.isFinish():
                self.rbScaleBox.hide()
                rectangle = QRectF(
                    event.buttonDownPos(Qt.MouseButton.RightButton),
                    event.pos(),
                ).normalized()
                if rectangle.width() > 0 and rectangle.height() > 0:
                    axis_rectangle = self.childGroup.mapRectFromParent(rectangle)
                    self.showAxRect(axis_rectangle)
                    self.axHistoryPointer += 1
                    self.axHistory = [
                        *self.axHistory[: self.axHistoryPointer],
                        axis_rectangle,
                    ]
            else:
                self.updateScaleBox(event.buttonDownPos(Qt.MouseButton.RightButton), event.pos())
                self.rbScaleBox.setBrush(pg.mkBrush(108, 144, 186, 48))
                self.rbScaleBox.setPen(pg.mkPen("#7294BC", width=1))
            return
        super().mouseDragEvent(event, axis=axis)


def interactive_surface(plot):
    import sys

    if sys.platform == "win32":
        from PySide6.QtGui import QGuiApplication

        from materials_data_studio.core.settings import create_settings
        if QGuiApplication.instance() is None or QGuiApplication.platformName() != "windows":
            return plot
        mode = create_settings().value("plot/renderEngine", "d3d11")
        if mode in ("auto", "d3d11"):
            try:
                from materials_data_studio.plotting.rhi_plot import wrap

                return wrap(plot, automatic=mode == "auto")
            except Exception:
                import logging

                logging.getLogger(__name__).exception("Using PyQtGraph for interactive plot")
    return plot


def create_plot_widget(*, cursor: bool = True, analysis_legend: bool = False) -> pg.PlotWidget:
    """Create a plot with the application's three-button mouse behavior."""
    plot_item = ScientificPlotItem(
        viewBox=RightDragZoomViewBox(),
        axisItems={
            name: ScientificAxisItem(orientation=name)
            for name in ("left", "bottom", "top", "right")
        },
    )
    widget = pg.PlotWidget(plotItem=plot_item)
    widget.setProperty("analysisLegend", analysis_legend)
    # Reserve a small outside margin for the upper/right frame strokes. Without
    # it, fractional-width pens can be clipped by the GraphicsView viewport.
    cast(Any, plot_item.layout).setContentsMargins(2, 2, 8, 3)
    view_box = widget.getViewBox()
    # PyQtGraph's stock View All performs a one-shot range update.  Make it
    # equivalent to enabling Auto Scale on both axes, as users expect from the
    # X axis and Y axis context-menu controls.
    menu = view_box.getMenu(None)
    # The upstream axis form caps its width at 200 even when Qt reports
    # a larger minimum. Size the embedded form before QMenu measures it.
    for ctrl in getattr(menu, "ctrl", ()):
        form = ctrl.invertCheck.parentWidget()
        form.setMaximumWidth(16777215)
        for field in (ctrl.minText, ctrl.maxText):
            field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            field.setMinimumWidth(field.fontMetrics().horizontalAdvance("-0.000e+00") + 20)
        ctrl.gridLayout.setColumnStretch(2, 1)
        ctrl.gridLayout.setColumnStretch(3, 1)
        # Ignored fields can disappear from Qt's grid size hint, but still
        # enforce their minimum width during layout. Reserve both editors.
        caption = max(ctrl.manualRadio.sizeHint().width(), ctrl.autoRadio.sizeHint().width(),
                      ctrl.label.sizeHint().width())
        editors = ctrl.minText.minimumWidth() + ctrl.maxText.minimumWidth()
        form.setMinimumWidth(max(form.minimumSizeHint().width(), caption + editors + 48))
        form.setMinimumHeight(form.minimumSizeHint().height())
    options = plot_item.getMenu()
    # PyQtGraph creates both menus without parents. Tie their nested forms
    # to this plot's window so the popup can sample its proper backdrop.
    for popup in (menu, options):
        if popup is not None:
            popup.setParent(widget, popup.windowFlags())
            prepare_menu_tree(popup)
    if menu is not None and hasattr(menu, "viewAll"):
        menu.viewAll.triggered.disconnect()
        menu.viewAll.triggered.connect(
            lambda _checked=False: view_box.enableAutoRange(axis=ViewBox.XYAxes, enable=True)
        )
    scene = cast(Any, widget.scene())
    if scene is not None and getattr(scene, "contextMenu", None):
        export_action = scene.contextMenu[0]
        export_action.setObjectName("materialsInteractiveExport")
        export_action.triggered.disconnect()
        export_action.triggered.connect(lambda _checked=False: export_interactive_plot(widget))
    if cursor:
        from materials_data_studio.plotting.interactive_cursor import PlotCursor

        cursor_action = QAction("Plot cursor", widget)
        cursor_action.setCheckable(True)
        assert options is not None
        plot_item.install_trace_order_action(widget)
        options.addAction(cursor_action)
        cast(Any, widget)._materials_cursor = PlotCursor(widget, cursor_action)
    from materials_data_studio.ui.theme import current_theme
    apply_plot_theme(widget, current_theme())
    return widget


def add_interactive_plot_actions(menu: QMenu, widget: pg.PlotWidget) -> None:
    """Share the active plot's live actions with the main View menu."""
    plot = widget.getPlotItem()
    if plot is None:
        return
    view_menu = plot.getViewBox().getMenu(None)
    options = plot.getMenu()
    scene_actions = getattr(widget.scene(), "contextMenu", ())
    parent_actions = [*([options.menuAction()] if options else []), *scene_actions]
    menu.addSeparator()
    if view_menu is not None:
        native = cast(Any, view_menu)
        if not native.valid:
            native.updateState()
        for action in view_menu.actions():
            if action.isSeparator() or action in parent_actions:
                continue
            menu.addAction(action)
    menu.addActions(parent_actions)


def export_interactive_plot(widget: pg.PlotWidget, *, default_kind: str = "data") -> Path | None:
    """Export selected plot data or the visible view with explicit image settings."""
    spec = getattr(widget, "_materials_plot_spec", None)
    if not isinstance(spec, PlotSpec):
        QMessageBox.warning(widget, "Export Interactive Plot", "There is no plot to export.")
        return None
    if widget.property("plotLegendVisible") is False:
        spec = replace(spec, legend_enabled=False)
    dialog = InteractiveExportDialog(spec, widget)
    dialog.tabs.setCurrentIndex(
        {"data": 0, "vector": 1, "raster": 2, "h5xp": 3}.get(default_kind, 0)
    )
    try:
        return _complete_interactive_export(widget, spec, dialog)
    finally:
        dialog.deleteLater()


def _complete_interactive_export(widget: pg.PlotWidget, spec: PlotSpec, dialog: InteractiveExportDialog) -> Path | None:
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    export_format = dialog.selected_format()
    filters = {
        "csv": "CSV (*.csv)",
        "tsv": "TSV (*.tsv)",
        "itx": "Igor Text (*.itx)",
        "svg": "SVG (*.svg)",
        "pdf": "PDF (*.pdf)",
        "png": "PNG (*.png)",
        "tiff": "TIFF (*.tiff)",
        "jpg": "JPEG (*.jpg)",
        "h5xp": "Igor HDF5 Packed Experiment (*.h5xp)",
    }
    name, _selected_filter = QFileDialog.getSaveFileName(
        widget,
        "Export Interactive Plot",
        f"interactive-plot.{export_format}",
        filters[export_format],
    )
    if not name:
        return None
    path = Path(name).with_suffix(f".{export_format}")
    if dialog.export_kind() == "data":
        try:
            from materials_data_studio.ui.tasks import blocking_task
            indices = dialog.selected_curve_indices()
            blocking_task(widget, "Export plotted data", lambda: export_plot_curves(path, spec, indices), allow_cancel=False)
        except Exception as exc:
            QMessageBox.critical(widget, "Export Interactive Plot", str(exc))
            return None
        return path
    if dialog.export_kind() == "h5xp":
        try:
            from materials_data_studio.plotting.igor_h5xp import IgorH5xpExporter

            module_name = str(widget.property("materialsIgorModule") or "Graph")
            graph_state = graph_export_state_from_plot_spec(spec, module_name)
            from materials_data_studio.ui.tasks import blocking_task
            blocking_task(widget, "Export Igor experiment", lambda: IgorH5xpExporter().export_graph(graph_state, path), allow_cancel=False)
        except Exception as exc:
            QMessageBox.critical(widget, "Export Interactive Plot", str(exc))
            return None
        return path
    visible_spec = figure_export_spec(spec, *dialog.image_options(), view_range=widget.getViewBox().viewRange())
    try:
        from materials_data_studio.ui.tasks import blocking_task
        appearance = getattr(dialog, "appearance_override", None) or active_plot_appearance()
        theme = str(widget.property("materialsTheme") or "light")
        blocking_task(widget, "Export figure", lambda: export_figure(path, visible_spec, appearance=appearance, theme=theme), allow_cancel=False)
    except Exception as exc:
        QMessageBox.critical(widget, "Export Interactive Plot", str(exc))
        return None
    return path


def install_legend_toggle(
    widget: pg.PlotWidget,
    on_toggled: Callable[[bool], None],
    *,
    checked: bool = True,
) -> QAction:
    """Add a persistent Legends toggle to the Plot Options context menu."""
    action = QAction("Legends", widget)
    action.setObjectName("materialsLegendToggle")
    action.setCheckable(True)
    action.setChecked(checked)
    action.toggled.connect(on_toggled)
    plot_item = widget.getPlotItem()
    assert plot_item is not None
    menu = plot_item.getMenu()
    assert menu is not None
    menu.addSeparator()
    menu.addAction(action)
    return action


def set_plot_legend_visible(widget: pg.PlotWidget, shown: bool) -> None:
    widget.setProperty("plotLegendVisible", shown)
    spec = getattr(widget, "_materials_plot_spec", None)
    item = widget.getPlotItem()
    if item is not None and item.legend is not None:
        item.legend.setVisible(shown and isinstance(spec, PlotSpec) and spec.legend_enabled
                               and bool(spec.curves) and active_plot_appearance().show_legend)


def apply_plot_theme(widget: pg.PlotWidget, theme: str) -> None:
    """Apply light/dark colors to the graphics scene and its legend."""
    from materials_data_studio.ui.theme import interactive_plot_theme

    dark = interactive_plot_theme(theme) == "dark"
    appearance = active_plot_appearance()
    colors = appearance.dark if dark else appearance.light
    spec = getattr(widget, "_materials_plot_spec", None)
    widget.setProperty("materialsTheme", "dark" if dark else "light")
    widget.setBackground(qt_color(colors.background))
    plot_item = widget.getPlotItem()
    assert plot_item is not None
    if isinstance(spec, PlotSpec):
        default_grid = spec.grid_enabled, appearance.show_grid
        if getattr(widget, "_materials_grid_default", None) != default_grid:
            widget.showGrid(x=all(default_grid), y=all(default_grid))
            widget._materials_grid_default = default_grid  # type: ignore[attr-defined]
    # The ViewBox owns an opaque background item of its own. Updating only the
    # PlotWidget leaves that item at its previous (often light-theme) color.
    plot_item.getViewBox().setBackgroundColor(qt_color(colors.background))
    for axis_name, visible in (
        ("left", appearance.show_left_axis),
        ("bottom", appearance.show_bottom_axis),
        ("right", appearance.show_right_axis),
        ("top", appearance.show_top_axis),
    ):
        plot_item.showAxis(axis_name, visible)
    axis_label_color = qt_color(colors.axis_label)
    label_format = QColor.NameFormat.HexRgb if axis_label_color.alpha() == 255 else QColor.NameFormat.HexArgb
    axis_label_css = axis_label_color.name(label_format)
    axis_label_font = QFont(appearance.axis_label_font)
    axis_label_font.setWeight(QFont.Weight.Normal)
    axis_label_font.setPointSize(appearance.axis_label_font_size)
    tick_label_font = QFont(appearance.tick_label_font)
    tick_label_font.setPointSize(appearance.tick_label_font_size)
    title_font = QFont()
    title_font.setPointSize(appearance.title_font_size)
    for axis_name in ("left", "bottom", "right", "top"):
        axis = plot_item.getAxis(axis_name)
        axis.setPen(pg.mkPen(qt_color(colors.frame), width=appearance.frame_width))
        axis.setTextPen(pg.mkPen(qt_color(colors.tick_label)))
        axis.setTickPen(pg.mkPen(qt_color(colors.tick), width=appearance.tick_width))
        axis.setStyle(
            tickFont=tick_label_font,
            tickLength=-max(1, round(appearance.tick_length)),
            maxTickLevel=1 if appearance.show_minor_ticks else 0,
            showValues=(appearance.show_tick_labels and axis_name in {"left", "bottom"}),
        )
        if isinstance(axis, ScientificAxisItem):
            axis.grid_pen = pg.mkPen(qt_color(colors.grid), width=appearance.grid_width)
            grid_color = axis.grid_pen.color()
            grid_color.setAlphaF(grid_color.alphaF() * appearance.grid_opacity)
            axis.grid_pen.setColor(grid_color)
            axis.major_length = appearance.tick_length if appearance.show_major_ticks else 0
            axis.minor_length = appearance.minor_tick_length if appearance.show_minor_ticks else 0
            axis.picture = None
        if axis_name == "right":
            axis.setWidth(max(10, round(appearance.tick_length + appearance.frame_width + 4)))
        elif axis_name == "top":
            axis.setHeight(max(10, round(appearance.tick_length + appearance.frame_width + 4)))
        if axis_name in {"bottom", "top"}:
            major = appearance.x_major_tick_interval
            minor = appearance.x_minor_tick_interval
        else:
            major = appearance.y_major_tick_interval
            minor = appearance.y_minor_tick_interval
        logarithmic = (
            plot_item.ctrl.logYCheck.isChecked()
            if axis_name in {"left", "right"}
            else plot_item.ctrl.logXCheck.isChecked()
        )
        if major > 0 and not logarithmic:
            axis.setTickSpacing(
                major=major,
                minor=minor if appearance.show_minor_ticks and minor > 0 else major / 5.0,
            )
        else:
            axis.setTickSpacing()
        assert axis.label is not None
        axis.label.setFont(axis_label_font)
        if axis.labelStyle.get("color") != axis_label_css:
            axis.labelStyle["color"] = axis_label_css
            axis.label.setHtml(axis.labelString())
        axis.label.setVisible(appearance.show_axis_labels and axis_name in {"left", "bottom"})
    title_item = plot_item.titleLabel
    title_item.setFont(title_font)
    if isinstance(spec, PlotSpec):
        widget.setTitle(spec.title, color=qt_color(colors.title))
        title_item.setVisible(appearance.show_title and bool(spec.title))
    legend = plot_item.legend
    if legend is not None:
        legend.setVisible(
            isinstance(spec, PlotSpec)
            and spec.legend_enabled
            and bool(spec.curves)
            and appearance.show_legend
            and widget.property("plotLegendVisible") is not False
        )
        legend.setBrush(pg.mkBrush(qt_color(colors.legend_background)))
        legend.setPen(pg.mkPen(qt_color(colors.legend_border)))
        for _sample, label in legend.items:
            label.setText(
                label.text,
                color=qt_color(colors.legend_text),
                size=f"{appearance.legend_font_size}pt",
            )


    layer = getattr(widget, "_rhi_layer", None)
    if layer is not None:
        layer.background = qt_color(colors.background)
        layer.sync()


def link_residual_plot(main: pg.PlotWidget, residual: pg.PlotWidget) -> None:
    """Align the two ViewBoxes and use the main plot's exact x limits."""
    item = main.getPlotItem()
    lower = residual.getPlotItem()
    assert item is not None and lower is not None
    top = lower.getAxis("top")
    top.setHeight(max(12, abs(top.style["tickLength"]) + 4))
    for side, minimum in (("left", 78), ("right", 16)):
        upper_axis, lower_axis = item.getAxis(side), lower.getAxis(side)
        width = max(minimum, upper_axis.width(), lower_axis.width())
        upper_axis.setWidth(width)
        lower_axis.setWidth(width)

    view = residual.getViewBox()
    primary = main.getViewBox()
    previous = getattr(residual, "_materials_residual_source", None)
    if previous is None or previous[0] is not primary:
        if previous is not None:
            previous[0].sigXRangeChanged.disconnect(previous[1])
            view.sigXRangeChanged.disconnect(previous[1])

        def sync(changed, limits):
            if view.xInverted() != primary.xInverted():
                view.invertX(primary.xInverted())
            # Commands addressed to the residual can change its y limits independently.
            expected = limits if changed is primary else primary.viewRange()[0]
            if view.viewRange()[0] != list(expected):
                view.setXRange(*expected, padding=0)

        cast(Any, residual)._materials_residual_source = primary, sync
        primary.sigXRangeChanged.connect(sync)
        view.sigXRangeChanged.connect(sync)
        view.setMouseEnabled(x=False)
    view.enableAutoRange(axis="x", enable=False)
    cast(Any, residual)._materials_residual_source[1](primary, primary.viewRange()[0])


def render_plot(widget: pg.PlotWidget, spec: PlotSpec) -> None:
    """Replace a PyQtGraph preview while retaining full source arrays."""
    previous = getattr(widget, "_materials_plot_spec", None)
    first_data = bool(spec.curves) and (not isinstance(previous, PlotSpec) or not previous.curves)
    if update_rendered_plot_data(widget, spec):
        plot = widget.getPlotItem()
        assert plot is not None
        retained = [*getattr(widget, "_materials_curve_items", []), *getattr(widget, "_materials_point_labels", []), *getattr(widget, "_materials_persistent_overlays", [])]
        if isinstance(plot, ScientificPlotItem):
            retained.append(plot.average_item)
        for item in list(plot.items):
            if item not in retained and not isinstance(item, pg.GridItem):
                plot.removeItem(item)
        return
    widget._materials_plot_spec = spec  # type: ignore[attr-defined]
    widget.clear()
    widget._materials_point_labels = []  # type: ignore[attr-defined]
    mode_changed = isinstance(previous, PlotSpec) and (previous.x_log_scale != spec.x_log_scale or previous.y_log_scale != spec.y_log_scale)
    # AxisItem interprets its current range as exponents immediately on enabling
    # log mode. Never let an old linear intensity range (e.g. 0..100000) become
    # that exponent range, even for one synchronous axis update.
    if mode_changed:
        widget.getViewBox().setRange(xRange=(0, 1), yRange=(0, 1), padding=0)
    widget.setLogMode(x=spec.x_log_scale, y=spec.y_log_scale)
    widget.setLabel("bottom", spec.x_label)
    widget.setLabel("left", spec.y_label)
    widget.setTitle(spec.title)
    colors = (
        active_plot_appearance().dark
        if str(widget.property("materialsTheme") or "light") == "dark"
        else active_plot_appearance().light
    )
    plot_item = widget.getPlotItem()
    assert plot_item is not None
    plot_item.getViewBox().setBackgroundColor(qt_color(colors.background))
    legend = plot_item.legend
    if spec.legend_enabled and spec.curves and active_plot_appearance().show_legend:
        if legend is None and widget.property("analysisLegend"):
            legend = AnalysisLegend(offset=(-12, 12))
            plot_item.legend = legend
            view = plot_item.getViewBox()
            legend.setParentItem(view)
            view.sigResized.connect(legend.restore_if_hidden)
        elif legend is None:
            legend = widget.addLegend()
        legend.setVisible(widget.property("plotLegendVisible") is not False)
    elif legend is not None:
        legend.setVisible(False)
    curve_items: list[pg.PlotDataItem] = []
    for curve in spec.curves:
        style = curve.style
        # PyQtGraph's clip-to-view/downsampling path uses binary searches that
        # assume ascending x values.  FC cooling branches and hysteresis loops
        # are commonly descending or non-monotonic; enabling the optimisation
        # for those curves makes them disappear after zooming.
        ascending_x = _can_reduce(curve)
        item = widget.plot(
            curve.x,
            curve.y,
            name=style.legend_text or curve.label,
            pen=None
            if style.line_style.lower() == "none"
            else pg.mkPen(
                qt_color(style.color),
                width=style.line_width,
                style=_PEN_STYLES.get(style.line_style, Qt.PenStyle.SolidLine),
            ),
            symbol=qt_symbol(style.marker) if style.marker in {"dagger", "|"} else _SYMBOLS.get(style.marker),
            symbolSize=curve.marker_sizes if curve.marker_sizes is not None else style.marker_size,
            symbolPen=pg.mkPen(qt_color(style.marker_edge_color or style.color), width=style.marker_edge_width),
            symbolBrush=pg.mkBrush(qt_color(style.marker_fill_color)) if style.marker_fill_color else None,
            autoDownsample=ascending_x,
            antialias=hasattr(widget, "_rhi_layer") or pg.getConfigOption("antialias"),
        )
        # PyQtGraph 0.14 with PySide 6.10 can resolve the PlotWidget instead of
        # its ViewBox when clipToView is supplied to PlotItem.plot(). Enabling
        # clipping after the item has joined the scene avoids that broken
        # initialization path while retaining fast interaction for large data.
        item.setClipToView(ascending_x)
        item.setDownsampling(auto=ascending_x, method="peak")
        curve_items.append(item)
    _update_point_labels(widget, spec)
    widget._materials_curve_items = curve_items  # type: ignore[attr-defined]
    widget._materials_curve_labels = [  # type: ignore[attr-defined]
        curve.label for curve in spec.curves
    ]
    widget._materials_curve_styles = [curve.style.to_dict() for curve in spec.curves]  # type: ignore[attr-defined]
    widget._materials_curve_sizes = [None if curve.marker_sizes is None else curve.marker_sizes.copy() for curve in spec.curves]  # type: ignore[attr-defined]
    if isinstance(plot_item, ScientificPlotItem):
        plot_item.set_source_curves(spec.curves, curve_items, [_can_reduce(c) for c in spec.curves])
    if first_data or mode_changed:
        widget.getViewBox().enableAutoRange(axis=ViewBox.XYAxes, enable=True)
    if not spec.curves:
        hint = pg.TextItem(
            "No plottable data\nImport or drop measurement files to begin",
            color=qt_color(colors.tick_label),
            anchor=(0.5, 0.5),
        )
        hint.setPos(0.5, 0.5)
        plot_item.addItem(hint, ignoreBounds=True)
        widget.getViewBox().setRange(xRange=(0, 1), yRange=(0, 1), padding=0)
    _apply_spec_ranges(widget, spec)
    apply_plot_theme(widget, str(widget.property("materialsTheme") or "light"))

    for overlay in getattr(widget, "_materials_persistent_overlays", []):
        widget.addItem(overlay)



_ascending_cache = ArrayRevisionCache(64)


def _can_reduce(curve: CurveSpec) -> bool:
    # PlotDataItem clips/downsamples x/y without slicing per-point symbolSize.
    # Keep sparse marker data paired, while retaining LOD for dense observations.
    return curve.marker_sizes is None and not curve.point_labels and _ascending_cache.get_or_create((curve.x,), "ascending", lambda: bool(len(curve.x) < 2 or np.all(curve.x[1:] >= curve.x[:-1])))


def _update_point_labels(widget: pg.PlotWidget, spec: PlotSpec) -> None:
    plot_item = widget.getPlotItem()
    assert plot_item is not None
    old_items = list(getattr(widget, "_materials_point_labels", []))
    label_items = []
    for curve in spec.curves:
        for x, y, text in zip(curve.x, curve.y, curve.point_labels, strict=False):
            if not text or not np.isfinite([x, y]).all() or (spec.x_log_scale and x <= 0) or (spec.y_log_scale and y <= 0):
                continue
            index = len(label_items)
            label = old_items[index] if index < len(old_items) else PeakTextItem(anchor=(0., 1.))
            gap = (curve.style.marker_size / 2 if curve.style.marker != "none" else 0.) + 4
            options = (text, curve.label_color, curve.label_font, curve.label_size, curve.label_angle, gap)
            if getattr(label, "_materials_label_options", None) != options:
                label.gap = gap
                label.setText(text, color=qt_color(curve.label_color))
                font = QFont(curve.label_font)
                font.setPointSizeF(curve.label_size)
                label.setFont(font)
                label.setAngle(curve.label_angle)
                label.updateTextPos()
                label._materials_label_options = options
            position = QPointF(float(np.log10(x) if spec.x_log_scale else x), float(np.log10(y) if spec.y_log_scale else y))
            if label.pos() != position:
                label.setPos(position)
            if index >= len(old_items):
                label.setZValue(100)
                plot_item.addItem(label)
            label_items.append(label)
    for label in old_items[len(label_items):]:
        plot_item.removeItem(label)
    widget._materials_point_labels = label_items  # type: ignore[attr-defined]
    order = np.argsort([label.pos().x() for label in label_items])
    cast(Any, widget)._materials_label_index = np.array([label_items[i].pos().x() for i in order]), order, max((label.pixelPadding() for label in label_items), default=0.0)
    widget._materials_visible_labels = set(range(len(label_items)))  # type: ignore[attr-defined]
    if not getattr(widget, "_materials_label_culling", False):
        widget.getViewBox().sigRangeChanged.connect(lambda *_args: _cull_point_labels(widget))
        widget._materials_label_culling = True  # type: ignore[attr-defined]
    _cull_point_labels(widget)


def _cull_point_labels(widget: pg.PlotWidget) -> None:
    """Cull display artists only; exports retain the complete point-label pairs."""
    viewport = widget.getViewBox().sceneBoundingRect().adjusted(-2, -2, 2, 2)
    labels = getattr(widget, "_materials_point_labels", [])
    catalog = getattr(widget, "_materials_label_index", None)
    if catalog is None:
        return
    xs, order, padding = catalog
    left, right = widget.getViewBox().viewRange()[0]
    margin = (right - left) * (padding + 4) / max(viewport.width(), 1.)
    start, stop = np.searchsorted(xs, [left - margin, right + margin], side="left")
    candidates = {int(index) for index in order[start:min(len(order), stop + 1)]}
    for index in getattr(widget, "_materials_visible_labels", set()) - candidates:
        labels[index].setVisible(False)
    for index in candidates:
        label = labels[index]
        if not label.isVisible():
            label.setVisible(True)
        # Keep the parent active so PyQtGraph still updates its pixel transform
        # when zooming back to a previously hidden label.
        label.updateTransform()
        visible = label.textItem.sceneBoundingRect().intersects(viewport)
        if label.textItem.isVisible() != visible:
            label.textItem.setVisible(visible)
    widget._materials_visible_labels = candidates  # type: ignore[attr-defined]


def _apply_spec_ranges(widget: pg.PlotWidget, spec: PlotSpec) -> None:
    """PlotSpec limits are physical values; ViewBox log limits are exponents."""
    for axis, bounds, logarithmic in (("x", spec.x_range, spec.x_log_scale), ("y", spec.y_range, spec.y_log_scale)):
        if bounds is not None and np.isfinite(bounds).all() and (not logarithmic or min(bounds) > 0):
            values = tuple(float(v) for v in (np.log10(bounds) if logarithmic else bounds))
            widget.getViewBox().setRange(**{axis + "Range": values}, padding=0)


def update_rendered_plot_data(widget: pg.PlotWidget, spec: PlotSpec) -> bool:
    """Replace curve arrays in place when plot structure and styling are unchanged."""
    items = getattr(widget, "_materials_curve_items", None)
    labels = getattr(widget, "_materials_curve_labels", None)
    previous = getattr(widget, "_materials_plot_spec", None)
    if (
        not isinstance(items, list)
        or not isinstance(labels, list)
        or not isinstance(previous, PlotSpec)
        or len(items) != len(spec.curves)
        or previous.x_log_scale != spec.x_log_scale
        or previous.y_log_scale != spec.y_log_scale
        or previous.x_label != spec.x_label
        or previous.y_label != spec.y_label
        or previous.title != spec.title
        or previous.legend_enabled != spec.legend_enabled
        or previous.grid_enabled != spec.grid_enabled
        or not spec.curves
    ):
        return False
    plot_item = widget.getPlotItem()
    if plot_item is None:
        return False
    styles = [curve.style.to_dict() for curve in spec.curves]
    old_styles = getattr(widget, "_materials_curve_styles", [])
    old_sizes = getattr(widget, "_materials_curve_sizes", [])
    if len(old_styles) != len(styles) or len(old_sizes) != len(styles):
        return False
    for index, (item, curve, old_curve) in enumerate(zip(items, spec.curves, previous.curves, strict=True)):
        if not isinstance(item, pg.PlotDataItem) or item not in plot_item.items:
            return False
        name = curve.style.legend_text or curve.label
        if item.name() != name:
            item.opts["name"] = name
            if plot_item.legend is not None:
                for sample, legend_label in plot_item.legend.items:
                    if sample.item is item and legend_label.text != name:
                        legend_label.setText(name)
        scientific_same = curve.x is old_curve.x and curve.y is old_curve.y and not curve.x.flags.writeable and not curve.y.flags.writeable
        if scientific_same and {k: v for k, v in styles[index].items() if k != "legend_text"} == {k: v for k, v in old_styles[index].items() if k != "legend_text"}:
            same_style = True
        else:
            same_style = styles[index] == old_styles[index]
        same_sizes = (curve.marker_sizes is None and old_sizes[index] is None) or (curve.marker_sizes is not None and old_sizes[index] is not None and np.array_equal(curve.marker_sizes, old_sizes[index]))
        if same_style and same_sizes and curve.x is old_curve.x and curve.y is old_curve.y and not curve.x.flags.writeable and not curve.y.flags.writeable:
            continue
        ascending = _can_reduce(curve)
        if not ascending:
            item.setClipToView(False)
            item.setDownsampling(ds=1, auto=False)
        if same_style and same_sizes:
            item.setData(curve.x, curve.y)
        else:
            style = curve.style
            item.setData(curve.x, curve.y, name=name,
                         pen=None if style.line_style.lower() == "none" else pg.mkPen(qt_color(style.color), width=style.line_width, style=_PEN_STYLES.get(style.line_style, Qt.PenStyle.SolidLine)),
                         symbol=qt_symbol(style.marker) if style.marker in {"dagger", "|"} else _SYMBOLS.get(style.marker),
                         symbolSize=curve.marker_sizes if curve.marker_sizes is not None else style.marker_size,
                         symbolPen=pg.mkPen(qt_color(style.marker_edge_color or style.color), width=style.marker_edge_width),
                         symbolBrush=pg.mkBrush(qt_color(style.marker_fill_color)) if style.marker_fill_color else None)
            if plot_item.legend is not None:
                for sample, _legend_label in plot_item.legend.items:
                    if sample.item is item:
                        sample.update()
        if not isinstance(plot_item, ScientificPlotItem):
            item.setClipToView(ascending)
            item.setDownsampling(auto=ascending, method="peak")
    _update_point_labels(widget, spec)
    widget._materials_curve_labels = [curve.label for curve in spec.curves]  # type: ignore[attr-defined]
    widget._materials_curve_styles = styles  # type: ignore[attr-defined]
    widget._materials_curve_sizes = [None if curve.marker_sizes is None else curve.marker_sizes.copy() for curve in spec.curves]  # type: ignore[attr-defined]
    _apply_spec_ranges(widget, spec)
    widget._materials_plot_spec = spec  # type: ignore[attr-defined]
    if isinstance(plot_item, ScientificPlotItem):
        plot_item.set_source_curves(spec.curves, items, [_can_reduce(c) for c in spec.curves])
    layer = getattr(widget, "_rhi_layer", None)
    if layer is not None:
        layer.sync()
    return True
