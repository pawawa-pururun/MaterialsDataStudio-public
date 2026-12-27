"""Shared PyQtGraph fit regions, reflection ticks and linked residual plot."""

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt

from materials_data_studio.modules.xrd.peak_fitting.peak_workflow import PeakWorkflow
from materials_data_studio.plotting.pyqtgraph_backend import render_plot


def apply_fit_theme(main, residual, theme):
    """Keep observed and residual traces legible without changing source or export styles."""
    from materials_data_studio.plotting.pyqtgraph_backend import apply_plot_theme

    for widget, dark_color in ((main, "#E2E8F0"), (residual, "#CBD5E1")):
        apply_plot_theme(widget, theme)
        items = getattr(widget, "_materials_curve_items", [])
        if items:
            style = widget._materials_plot_spec.curves[0].style
            dark = widget.property("materialsTheme") == "dark"
            items[0].setPen(pg.mkPen(dark_color if dark else style.color, width=style.line_width))
            layer = getattr(widget, "_rhi_layer", None)
            if layer is not None:
                layer.sync()
    main.getPlotItem().getAxis("bottom").setStyle(showValues=False)


def render_fit(main, residual, main_spec, residual_spec, groups, fit_range, exclusions, on_range=None, *, phase_order=()):
    render_plot(main, main_spec)
    render_plot(residual, residual_spec)
    main_item, residual_item = main.getPlotItem(), residual.getPlotItem()
    if main_item is not None and residual_item is not None:
        main_item.setLabel("bottom", "")
        main_item.getAxis("bottom").setStyle(showValues=False)
        main_item.getAxis("bottom").setHeight(12)
    from materials_data_studio.plotting.pyqtgraph_backend import link_residual_plot

    link_residual_plot(main, residual)
    residual.addItem(
        pg.InfiniteLine(
            pos=0,
            angle=0,
            pen=pg.mkPen("#94A3B8", style=Qt.PenStyle.DashLine),
        )
    )
    fit_region = pg.LinearRegionItem(
        values=fit_range,
        orientation="vertical",
        movable=False,
        brush=pg.mkBrush(106, 142, 184, 18),
        pen=pg.mkPen("#7294BC"),
    )
    fit_region.setZValue(-20)
    if on_range is not None:
        for edge in fit_region.lines:
            edge.setMovable(True)
        fit_region.sigRegionChangeFinished.connect(lambda: on_range(fit_region))
    main.addItem(fit_region)
    residual_fit_region = pg.LinearRegionItem(
        values=fit_range,
        orientation="vertical",
        movable=False,
        brush=pg.mkBrush(106, 142, 184, 12),
        pen=pg.mkPen("#7294BC"),
    )
    residual_fit_region.setZValue(-20)
    residual.addItem(residual_fit_region)
    for lower, upper in exclusions:
        for plot in (main, residual):
            excluded_region = pg.LinearRegionItem(
                values=(lower, upper),
                movable=False,
                brush=pg.mkBrush(184, 104, 104, 35),
                pen=pg.mkPen(None),
            )
            excluded_region.setZValue(-10)
            plot.addItem(excluded_region)
    if groups:
        from ..inspectors import phase_color

        positions, low, high = PeakWorkflow._tick_positions(groups, main_spec.curves[0].y)
        by_phase = {}
        for group, position in zip(groups, positions, strict=True):
            by_phase.setdefault(group.phase_id, []).append(position)
        for lane, (key, ticks) in enumerate(by_phase.items()):
            index = phase_order.index(key) if key in phase_order else lane
            shift = lane * (high - low) * 1.2
            main.plot(
                np.asarray([[pos, pos, np.nan] for pos in ticks]).ravel(),
                np.tile([low - shift, high - shift, np.nan], len(ticks)),
                pen=pg.mkPen(phase_color(index), width=1),
            )
