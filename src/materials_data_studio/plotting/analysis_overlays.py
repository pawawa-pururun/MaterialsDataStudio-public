"""Analysis annotations shared by the desktop and SwiftUI plot widgets."""

import pyqtgraph as pg
from PySide6.QtCore import Qt

from materials_data_studio.plotting.pyqtgraph_backend import link_residual_plot


def mark_branch_split(panel, plot):
    dataset = panel.dataset_list.current_dataset()
    if dataset is not None and not any(dataset.metadata.get(key) for key in ("fit_model", "measurement_container", "measurement_parent")):
        split = panel._split_for(dataset)
        temperature = dataset.raw_data["temperature_k"]
        if len(temperature):
            plot.addItem(
                pg.InfiniteLine(
                    pos=float(temperature[split.active_index]),
                    angle=90,
                    pen=pg.mkPen("#94A3B8", style=Qt.PenStyle.DotLine),
                    label="ZFC/FC split",
                )
            )


def mark_entropy_range(panel, residual):
    index = panel.plot_tabs.currentIndex()
    residual.addItem(pg.InfiniteLine(
        pos=0, angle=0, pen=pg.mkPen("#64748B", style=Qt.PenStyle.DashLine),
    ))
    bounds = (panel.entropy_min.value(), panel.entropy_max.value())
    region = pg.LinearRegionItem(
        values=tuple(t * t for t in bounds) if index == 1 else bounds,
        movable=False, brush=pg.mkBrush(106, 142, 184, 35), pen=pg.mkPen(None),
    )
    residual_item = residual.getPlotItem()
    assert residual_item is not None
    residual_item.addItem(region, ignoreBounds=True)


def mark_sequence(panel, dataset, main, residual, show_residual, on_drag=None):
    _mark_fit_range(panel, dataset, main, residual, on_drag)
    link_residual_plot(main, residual)
    residual_axis = residual.getPlotItem().getAxis("left")
    residual_axis.enableAutoSIPrefix(False)
    residual_axis.setStyle(maxTickLevel=0)
    residual_axis.setTickDensity(.45)
    pattern_axis = main.getPlotItem().getAxis("bottom")
    pattern_axis.setStyle(showValues=not show_residual)
    pattern_axis.label.setVisible(not show_residual and pattern_axis.label.isVisible())


def _mark_fit_range(panel, dataset, main, residual, on_drag):
    if dataset is None:
        return
    row = next((row for row in panel.sequence.patterns if row.dataset_id == dataset.dataset_id), None)
    measured = panel._measured_range(dataset)
    if row is None or measured is None:
        return
    options = panel.sequence.effective(row)
    values = tuple(options.fit_range) if options.fit_range is not None else measured
    override = "fit_range" in row.overrides or "fit_range" in panel.sequence.segments.get(row.segment, {})
    within_data = measured[0] - 1e-8 <= values[0] < values[1] <= measured[1] + 1e-8
    movable = on_drag is not None and within_data and not (override or panel.task or panel.queue)
    for plot, can_move in ((main, movable), (residual, False)):
        region = pg.LinearRegionItem(values, movable=False, brush=pg.mkBrush(106, 142, 184, 18), pen=pg.mkPen("#7294BC"))
        region.setZValue(-20)
        if can_move and on_drag is not None:
            # Drag the boundaries to edit the interval; pan inside the band.
            for edge in region.lines:
                edge.setMovable(True)
            region.setBounds(measured)
            region.sigRegionChangeFinished.connect(lambda region=region: on_drag(region))
        item = plot.getPlotItem()
        item.addItem(region, ignoreBounds=True)
        for lower, upper in options.excluded:
            excluded = pg.LinearRegionItem((lower, upper), movable=False,
                                           brush=pg.mkBrush(184, 104, 104, 35), pen=pg.mkPen(None))
            excluded.setZValue(-10)
            item.addItem(excluded, ignoreBounds=True)
