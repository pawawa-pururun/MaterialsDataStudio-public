"""Non-modal Le Bail sequence editor and task coordinator."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, Any, cast
from uuid import uuid4

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.models import Dataset, PlotStyle
from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
from materials_data_studio.modules.xrd.sequential import (
    FAILURES,
    MODES,
    PARAMETERS,
    Pattern,
    Sequence,
    Strategy,
    configuration,
    execution_order,
    is_pattern,
    is_phase,
    previous_records,
    read_fit,
    reference_record,
    refine_pattern,
    source_checksum,
)
from materials_data_studio.modules.xrd.sequential_dialogs import (
    ConditionsDialog,
    FitRangeInput,
    StrategyDialog,
    button,
    cell,
    choice,
    table,
)
from materials_data_studio.modules.xrd.sequential_results import (
    MAP_AXES,
    TREND_METRICS,
    csv_summary,
    diffraction_map,
    graph_snapshot,
    parse_hkl_overlays,
    pattern_curves,
    pattern_snapshot,
    reflection_tracks,
    series_rows,
    trends,
)
from materials_data_studio.plotting.colors import qt_color
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.plotting.pyqtgraph_backend import (
    apply_plot_theme,
    create_plot_widget,
    link_residual_plot,
    render_plot,
)
from materials_data_studio.ui.action_layout import ActionBar, action_row, set_feedback
from materials_data_studio.ui.analysis_ranges import parse_excluded_ranges
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.icons import interface_icon, toolbar_icon
from materials_data_studio.ui.localization import tr, translate_tree
from materials_data_studio.ui.panels import fit_combo_contents
from materials_data_studio.ui.tasks import Task, run_task

if TYPE_CHECKING:
    from materials_data_studio.modules.xrd.widget import XrdWidget


_PATTERN_ICONS = {
    "Accepted": ("status_check", "success"),
    "Review required": ("status_warning", "warning"),
    "Failed": ("status_cross", "danger"),
    "Rejected": ("status_cross", "text_muted"),
    "Running": ("status_running", "information"),
    "Cancelled": ("status_cancelled", "text_muted"),
    "Skipped": ("status_skipped", "text_muted"),
    "Stale": ("status_stale", "warning"),
}


class _PatternDelegate(QStyledItemDelegate):
    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        option.decorationPosition = QStyleOptionViewItem.Position.Right

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        view = self.parent()
        if isinstance(view, QListWidget):
            size.setWidth(max(1, min(size.width(), view.viewport().width())))
        return size


class SequentialLeBailWindow(QMainWindow):
    progress = Signal(int, str)

    def __init__(self, xrd: XrdWidget, saved: dict[str, Any]):
        super().__init__(xrd.window())
        self.xrd, self.state = xrd, xrd.state
        self.setWindowTitle("Sequential Le Bail")
        self.resize(1390, 850)
        self.setMinimumSize(800, 480)
        self.setAcceptDrops(True)
        self.sequences = [Sequence.restore(value) for value in saved.get("sequences", [])] or [Sequence()]
        self.sequence = next((s for s in self.sequences if s.sequence_id == saved.get("active")), self.sequences[0])
        self.task: Task | None = None
        self.queue: list[str] = []
        self.current = ""
        self.review_pause = ""
        self.continue_after_review = False
        self.cancel = Event()
        self.paused = self.rendering = self.retrying = self.received = False
        self.generation = self.state.generation
        self.cache: dict[tuple, tuple] = {}
        self.selected_fit: tuple[str, Any] = ("", None)
        self.map_data: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None
        self.colorbar: pg.ColorBarItem | None = None
        self.trend_spec = PlotSpec("", "")

        host = QWidget()
        self.setCentralWidget(host)
        layout = QVBoxLayout(host)
        self.run_button = button("Run Sequence", self.run, "primary")
        self.pause_button = button("Pause", self.pause)
        self.continue_button = button("Continue with remaining patterns", self.continue_remaining)
        self.continue_button.setToolTip("Keep results that need review and continue this run without pausing for them.")
        self.stop_button = button("Stop", self.stop, "stop")
        self.new_button = button("New sequence", self.new_sequence, icon="add")
        self.sequence_caption = self.heading("")
        self.sequence_caption.setTextFormat(Qt.TextFormat.PlainText)
        self.sequence_caption.setProperty("mdsLiteralData", True)
        self.sequence_caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.sequence_caption.setMinimumWidth(90)
        self.sequence_caption.setMaximumWidth(260)
        self.bar = QProgressBar()
        self.bar.setMaximumWidth(155)
        toolbar = QHBoxLayout()
        toolbar.addWidget(self.new_button)
        toolbar.addWidget(button("Export…", self.export, icon="export"))
        toolbar.addWidget(self.sequence_caption, 1)
        toolbar.addStretch()
        toolbar.addWidget(self.bar)
        for control in (self.continue_button, self.pause_button, self.stop_button, self.run_button):
            toolbar.addWidget(control)
        layout.addLayout(toolbar)
        from materials_data_studio.ui.workspace_layout import (
            WorkspaceSplitter,
            install_workspace,
            populate_view_menu,
        )
        splitter = WorkspaceSplitter()
        left = QVBoxLayout(self.sidebar(splitter))
        left.addWidget(self.heading("Patterns"))
        self.sequences_box = QComboBox()
        fit_combo_contents(self.sequences_box)
        self.sequences_box.currentIndexChanged.connect(self.change_sequence)
        left.addWidget(self.sequences_box)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter datasets…")
        self.filter.textChanged.connect(self.filter_patterns)
        left.addWidget(self.filter)
        self.patterns = QListWidget()
        self.patterns.setProperty("sidebarNavigation", True)
        self.patterns.setItemDelegate(_PatternDelegate(self.patterns))
        self.patterns.setIconSize(QSize(15, 15))
        self.patterns.currentItemChanged.connect(self._pattern_selection_changed)
        self.patterns.itemChanged.connect(self.toggle_pattern)
        self.patterns.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.patterns.customContextMenuRequested.connect(self.pattern_menu)
        self.patterns.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.patterns.setResizeMode(QListView.ResizeMode.Adjust)
        selection = QHBoxLayout()
        self.check_all = button("Check all", lambda: self.set_patterns_enabled(list(self.sequence.patterns), True), icon="check_all")
        self.uncheck_all = button("Uncheck all", lambda: self.set_patterns_enabled(list(self.sequence.patterns), False), icon="uncheck_all")
        selection.addWidget(self.check_all)
        selection.addWidget(self.uncheck_all)
        selection.addWidget(button("Import XRD files…", self.import_files, icon="import"))
        selection.addStretch()
        left.addLayout(selection)
        left.addWidget(self.patterns, 1)
        self.conditions_button = button("Datasets…", self.edit_conditions)
        self.conditions_button.setToolTip("Datasets and conditions…")
        left.addWidget(self.conditions_button)
        self.tabs = QTabWidget()
        self.tabs.setProperty("sidebarPanel", True)
        self.tabs.setProperty("flatTabs", True)
        self.tabs.setMinimumWidth(300)
        splitter.addWidget(self.tabs)
        self.build_views(splitter)
        self.tabs.currentChanged.connect(self.update_view)
        self.build_inspector(splitter)
        install_workspace(layout, splitter, "sequential_le_bail", canvas_controls=False)
        splitter.focus_action.toggled.connect(self.pattern_header.focus_action.setChecked)
        from materials_data_studio.ui.workspace_layout import panel_button

        self.menuBar().setNativeMenuBar(False)
        panels = QWidget(self.menuBar())
        panel_row = QHBoxLayout(panels)
        panel_row.setContentsMargins(0, 0, 4, 0)
        panel_row.setSpacing(3)
        for action in splitter.panel_actions:
            panel_row.addWidget(panel_button(action))
        self.menuBar().setCornerWidget(panels, Qt.Corner.TopRightCorner)
        from materials_data_studio.ui.analysis_canvas import action_button

        self.send_graph_action = QAction("Send to Graph Editor", self)
        self.send_graph_action.triggered.connect(self.send_graph)
        self.statusBar().addPermanentWidget(action_button(self.send_graph_action))
        self.progress.connect(self.show_progress)
        menu = self.menuBar().addMenu("File")
        menu.addAction("New sequence", self.new_sequence)
        menu.addAction("Rename sequence…", self.rename_sequence)
        menu.addAction("Duplicate sequence", self.duplicate_sequence)
        menu.addAction("Import XRD folder…", self.import_folder)
        menu.addAction("Export detailed fits…", self.export_details)
        menu.addAction("Export fitted CIF…", self.export_cif)
        menu = self.menuBar().addMenu("Refinement")
        menu.addAction("Edit Strategy…", self.edit_strategy)
        menu.addAction("Preflight check", self.preflight)
        populate_view_menu(self.menuBar().addMenu("View"), splitter)
        self.apply_theme(str(xrd.plot_widget.property("materialsTheme") or "light"))
        self.refresh()

    @staticmethod
    def heading(title):
        label = QLabel(title)
        label.setProperty("inspectorHeader", True)
        return label

    @staticmethod
    def sidebar(splitter):
        pane = QWidget()
        pane.setProperty("sidebarPanel", True)
        splitter.addWidget(pane)
        return pane

    def build_views(self, splitter):
        from materials_data_studio.ui.analysis_canvas import DiffractionPlotHeader, ResultsDrawer

        pattern_page = QWidget()
        layout = QVBoxLayout(pattern_page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.pattern_plot = create_plot_widget(analysis_legend=True)
        focus = QAction("Focus plot", self)
        focus.setCheckable(True)
        focus.toggled.connect(lambda enabled: splitter.focus_action.setChecked(enabled))
        self.pattern_header = DiffractionPlotHeader(self.pattern_plot, focus)
        layout.addWidget(self.pattern_header)
        pattern_summary = QWidget()
        pattern_summary.setProperty("plotHeader", True)
        pattern_summary.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        summary_layout = QVBoxLayout(pattern_summary)
        summary_layout.setContentsMargins(10, 0, 10, 6)
        summary_layout.setSpacing(2)
        self.pattern_title = self.heading("Pattern")
        summary_layout.addWidget(self.pattern_title)
        layout.addWidget(pattern_summary)
        self.pattern_review_reason = QLabel()
        self.pattern_review_reason.setWordWrap(True)
        self.pattern_review_reason.setTextFormat(Qt.TextFormat.PlainText)
        self.pattern_review_reason.hide()
        summary_layout.addWidget(self.pattern_review_reason)
        self.residual_plot = create_plot_widget(cursor=False)
        self.residual_plot.setMinimumHeight(90)
        self.residual_plot.setMaximumHeight(190)
        pattern_panels = QSplitter(Qt.Orientation.Vertical)
        pattern_panels.setProperty("diffractionResults", True)
        pattern_panels.setChildrenCollapsible(False)
        charts = QWidget()
        charts.setProperty("panelSurface", True)
        charts_layout = QVBoxLayout(charts)
        charts_layout.setContentsMargins(4, 4, 4, 4)
        charts_layout.addWidget(self.pattern_plot, 4)
        charts_layout.addWidget(self.residual_plot, 1)
        pattern_panels.addWidget(charts)
        details = QTabWidget()
        details.setProperty("sidebarPanel", True)
        details.setProperty("flatTabs", True)
        self.review_results = table(("Order", "Condition", "Status", "Rwp (%)"))
        self.review_results.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.review_results.currentCellChanged.connect(self._review_result_row)
        self.parameters = table(("Parameter", "Value", "Std. error"))
        self.parameters.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.reflections = table(("Reflection", "2θ (deg)", "Area"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        details.addTab(self.review_results, "Sequence")
        details.addTab(self.parameters, "Parameters")
        details.addTab(self.reflections, "Reflections")
        details.addTab(self.log, "Fit log")
        self.review_drawer = ResultsDrawer(details, pattern_panels)
        self.review_drawer.toggle.toggled.connect(self._open_review)
        pattern_panels.addWidget(self.review_drawer)
        pattern_panels.setStretchFactor(0, 1)
        layout.addWidget(pattern_panels, 1)
        self.tabs.addTab(pattern_page, "Pattern")

        trend_page = QWidget()
        layout = QVBoxLayout(trend_page)
        self.trend_metric = choice(TREND_METRICS)
        self.show_review = QCheckBox("Show results requiring review")
        self.show_review.setChecked(True)
        self.compare = QCheckBox("Compare compatible sequences")
        self.trend_metric.currentIndexChanged.connect(self.update_view)
        self.show_review.toggled.connect(self.update_view)
        self.compare.toggled.connect(self.update_view)
        layout.addWidget(ActionBar([[self.trend_metric, self.show_review, self.compare]]))
        self.trend_plot = create_plot_widget()
        layout.addWidget(self.trend_plot, 1)
        self.tabs.addTab(trend_page, "Trends")

        self.results = table(("Order", "Dataset", "Condition", "Branch", "Phase / CIF", "Status", "a (Å)", "b (Å)", "c (Å)", "Volume (Å³)", "Rwp (%)"))
        self.results.cellDoubleClicked.connect(self.open_result_row)
        for view in (self.review_results, self.results):
            copy = view.addAction("Copy selected values", lambda _checked=False, control=view: self.copy_selected_values(control))
            copy.setShortcut(QKeySequence.StandardKey.Copy)
            copy.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.tabs.addTab(self.results, "Results")
        map_page = QWidget()
        layout = QVBoxLayout(map_page)
        self.map_field = choice(("Observed", "Calculated", "Residual", "Background"))
        self.map_axis = choice(MAP_AXES)
        self.map_step = QLineEdit()
        self.map_step.setPlaceholderText("Measured conditions")
        self.map_step.setToolTip("Optional condition step for display interpolation. Choose one branch.")
        self.map_hkl = QLineEdit()
        self.map_hkl.setPlaceholderText("HKL overlays (h k l; h k l)")
        self.map_hkl.setToolTip("Separate HKL triples with semicolons.")
        self.map_hkl.editingFinished.connect(self.refresh_reflection_tracks)
        self.map_step.editingFinished.connect(self.update_view)
        self.map_axis.currentIndexChanged.connect(self.update_view)
        self.map_branch = QComboBox()
        self.map_order = QCheckBox("Use acquisition order")
        self.map_message = QLabel()
        self.map_message.setWordWrap(True)
        self.map_field.currentIndexChanged.connect(self.update_view)
        self.map_branch.currentIndexChanged.connect(self.update_view)
        self.map_order.toggled.connect(self.update_view)
        layout.addWidget(ActionBar([[QLabel("Signal"), self.map_field], [self.map_order, self.map_branch]]))
        layout.addWidget(ActionBar([[QLabel("Diffraction axis"), self.map_axis],
                                    [QLabel("Condition step"), self.map_step], [self.map_hkl]]))
        layout.addWidget(self.map_message)
        self.map_plot = create_plot_widget(cursor=False)
        self.map_legend = self.map_plot.addLegend()
        self.map_tracks: list[CurveSpec] = []
        self.map_track_items: list[Any] = []
        self.map_summary = ""
        cast(Any, self.map_plot.scene()).sigMouseClicked.connect(self.on_map_click)
        layout.addWidget(self.map_plot, 1)
        self.tabs.addTab(map_page, "Diffraction Map")

    def build_inspector(self, splitter):
        pane = QWidget()
        pane.setProperty("sidebarPanel", True)
        right = QVBoxLayout(pane)
        heading = self.heading("Refinement strategy")
        heading.setWordWrap(True)
        right.addWidget(heading)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.mode = choice(MODES)
        self.phase = QComboBox()
        self.phase.currentTextChanged.connect(self.phase.setToolTip)
        self.radiation = choice(tuple(WAVELENGTH_PRESETS_A), "Custom")
        for combo in (self.mode, self.phase, self.radiation):
            fit_combo_contents(combo)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.wavelength = QLineEdit()
        self.wavelength.setPlaceholderText("From each dataset")
        self.radiation.currentIndexChanged.connect(self.show_wavelength_hint)
        self.wavelength.editingFinished.connect(self.strategy_changed)
        self.fit_range = FitRangeInput(self.sequence.strategy.fit_range)
        self.fit_range.changed.connect(self.strategy_changed)
        self.exclusions = QLineEdit()
        self.exclusions.setPlaceholderText("e.g. 25-27, 43.5-44.2")
        self.exclusions.editingFinished.connect(self.strategy_changed)
        self.preset, self.stages, self.failure = QLabel(), QLabel(), QLabel()
        self.stages.setWordWrap(True)
        self.failure.setWordWrap(True)
        for label, widget in (("Preset", self.preset), ("Mode", self.mode), ("Phase / CIF", self.phase),
                              ("Radiation", self.radiation), ("Wavelength (Å)", self.wavelength),
                              ("Fit range (2θ deg)", self.fit_range), ("Excluded ranges", self.exclusions),
                              ("Stages", self.stages), ("On failure", self.failure)):
            form.addRow(label, widget)
        for control in (self.mode, self.phase, self.radiation):
            control.currentIndexChanged.connect(self.strategy_changed)
        right.addLayout(form)
        right.addWidget(action_row([
            button("Edit Strategy…", self.edit_strategy, icon="settings"),
            button("Phase Segments…", self.edit_segments, icon="table"),
            button("Preflight check", self.preflight, icon="status_check"),
        ]))
        right.addStretch(1)
        self.inspector = QScrollArea()
        self.inspector.setWidget(pane)
        self.inspector.setWidgetResizable(True)
        self.inspector.setFrameShape(QScrollArea.Shape.NoFrame)
        self.inspector.setMinimumWidth(154)
        self.inspector.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.inspector.setProperty("sidebarPanel", True)
        splitter.addWidget(self.inspector)

    @property
    def datasets(self) -> dict[str, Dataset]:
        return {ds.dataset_id: ds for ds in self.state.datasets if is_pattern(ds)}

    @property
    def phases(self) -> dict[str, Dataset]:
        return {ds.dataset_id: ds for ds in self.state.datasets if is_phase(ds)}

    def serialize(self) -> dict[str, Any]:
        return {"active": self.sequence.sequence_id, "sequences": [s.state() for s in self.sequences]}

    def dirty(self):
        self.state.modified = True

    def selected(self) -> str:
        item = self.patterns.currentItem()
        return str(item.data(Qt.ItemDataRole.UserRole)) if item is not None else ""

    def refresh(self):
        self.rendering = True
        self.sequences_box.clear()
        for sequence in self.sequences:
            self.sequences_box.addItem(sequence.name, sequence.sequence_id)
        self.sequences_box.setCurrentIndex(self.sequences.index(self.sequence))
        self.phase.clear()
        for key, phase in self.phases.items():
            self.phase.addItem(phase.display_name, key)
        strategy = self.sequence.strategy
        if not strategy.phase_id and self.phase.count():
            strategy.phase_id = str(self.phase.itemData(0))
        self.phase.setCurrentIndex(self.phase.findData(strategy.phase_id))
        self.mode.setCurrentIndex(self.mode.findData(strategy.mode))
        self.radiation.setCurrentIndex(max(0, self.radiation.findData(strategy.radiation)))
        self.show_wavelength_hint()
        self.wavelength.setText("" if strategy.wavelength is None else str(strategy.wavelength))
        self.preset.setText(tr(strategy.preset))
        self.failure.setText(tr(strategy.failure))
        self.stages.setText("\n".join(f"{i}. {tr(stage.name)}" for i, stage in enumerate(strategy.stages, 1) if stage.enabled))
        branch = self.map_branch.currentData()
        self.map_branch.clear()
        self.map_branch.addItem(tr("All branches"), "")
        for name in dict.fromkeys(row.branch for row in self.sequence.patterns if row.branch):
            self.map_branch.addItem(name, name)
        self.map_branch.setCurrentIndex(max(0, self.map_branch.findData(branch)))
        selected, datasets = self.selected(), self.datasets
        self.patterns.clear()
        for i, row in enumerate(self.sequence.patterns, 1):
            ds = datasets.get(row.dataset_id)
            title = ds.display_name if ds else tr("Missing dataset")
            status = "Running" if row.dataset_id == self.current and self.task else self.sequence.results.get(row.dataset_id, {}).get("status", "Pending")
            condition = f" · {row.condition:g} {self.sequence.unit}" if row.condition is not None else ""
            label = f"{i}. {title}{condition}" + (f"\n{row.branch}" if row.branch else "")
            icon, tone = _PATTERN_ICONS.get(status, ("status_circle", "text_muted"))
            item = QListWidgetItem(interface_icon(icon, tone=tone), label)
            item.setData(Qt.ItemDataRole.UserRole, row.dataset_id)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{label}, {tr(status)}")
            item.setToolTip("\n".join([title, tr(status), *self.sequence.results.get(row.dataset_id, {}).get("warnings", [])]))
            item.setCheckState(Qt.CheckState.Checked if row.enabled else Qt.CheckState.Unchecked)
            self.patterns.addItem(item)
            if row.dataset_id == selected:
                self.patterns.setCurrentItem(item)
        if self.patterns.currentRow() < 0 and self.patterns.count():
            self.patterns.setCurrentRow(0)
        self.rendering = False
        self.filter_patterns(self.filter.text())
        self.sequence_caption.setText(self.sequence.name)
        self.sequence_caption.setToolTip(self.sequence.name)
        condition = f"{self.sequence.variable} ({self.sequence.unit})" if self.sequence.unit else self.sequence.variable
        for grid, index in ((self.review_results, 1), (self.results, 2)):
            header = grid.horizontalHeaderItem(index)
            if header is not None:
                header.setText(condition)
                header.setData(258, condition)
        self._refresh_fit_range()
        self.exclusions.setText(", ".join(f"{lower}-{upper}" for lower, upper in self.sequence.strategy.excluded))
        self.controls()
        self.update_view()
        if self.review_drawer.toggle.isChecked():
            self._open_review(True)

    def filter_patterns(self, query):
        for i in range(self.patterns.count()):
            item = self.patterns.item(i)
            if item is not None:
                item.setHidden(query.casefold() not in item.text().casefold())

    def controls(self):
        active = bool(self.task or self.queue)
        self.run_button.setEnabled(not active and any(row.enabled for row in self.sequence.patterns))
        self.check_all.setEnabled(not active and any(not row.enabled for row in self.sequence.patterns))
        self.uncheck_all.setEnabled(not active and any(row.enabled for row in self.sequence.patterns))
        self.pause_button.setEnabled(bool(self.queue))
        self.pause_button.setText(tr("Resume" if self.paused else "Pause"))
        self.stop_button.setEnabled(active)
        review = self.sequence.results.get(self.review_pause, {})
        paused_for_review = bool(self.paused and self.queue and self.review_pause)
        self.continue_button.setVisible(paused_for_review and review.get("status") != "Failed")
        if paused_for_review:
            dataset = self.datasets.get(self.review_pause)
            self.statusBar().showMessage(tr("Paused to review {pattern}. See Fit log, then resume.").format(
                pattern=dataset.display_name if dataset else tr("Missing dataset")
            ))
        for control in (self.inspector, self.sequences_box, self.conditions_button, self.new_button):
            control.setEnabled(not active)
        if not active:
            counts = Counter(self.sequence.results.get(p.dataset_id, {}).get("status", "Pending") for p in self.sequence.patterns)
            self.statusBar().showMessage(" · ".join(f"{counts[k]} {tr(k)}" for k in counts) or tr("Select datasets and a CIF phase to begin."))

    def toggle_pattern(self, item):
        if self.rendering:
            return
        row = next((r for r in self.sequence.patterns if r.dataset_id == item.data(Qt.ItemDataRole.UserRole)), None)
        if row is not None:
            if self.task or self.queue:
                self.refresh()
                return
            self.set_patterns_enabled([row], item.checkState() == Qt.CheckState.Checked)

    def set_patterns_enabled(self, rows: list[Pattern], enabled: bool) -> None:
        if self.task or self.queue:
            return
        changed = [row for row in rows if row.enabled != enabled]
        if not changed:
            return
        for row in changed:
            row.enabled = enabled
        if not enabled:
            self.sequence.invalidate({record["revision"] for row in changed
                                      if (record := self.sequence.results.get(row.dataset_id))})
        self.sync_workbench()
        self.dirty()
        self.controls()
        QTimer.singleShot(0, self, self.refresh)

    def change_sequence(self):
        if self.rendering or self.task or self.queue:
            return
        active = next((item for item in self.sequences if item.sequence_id == self.sequences_box.currentData()), None)
        if active is not None:
            self.sequence = active
            self.dirty()
            self.refresh()

    def new_sequence(self):
        self.new_from_template()

    def new_from_template(self, strategy=None, dataset_id=""):
        if self.task or self.queue:
            return
        name, ok = QInputDialog.getText(self, tr("New sequence"), tr("Sequence name"))
        if ok and name.strip():
            self.sequence = Sequence(name=name.strip(), strategy=strategy or Strategy(),
                                     patterns=[Pattern(dataset_id)] if dataset_id else [], reference_id=dataset_id)
            self.sequences.append(self.sequence)
            self.dirty()
            self.refresh()

    def rename_sequence(self):
        if self.task or self.queue:
            return
        name, ok = QInputDialog.getText(self, tr("Rename sequence…"), tr("Sequence name"), text=self.sequence.name)
        if ok and name.strip():
            self.sequence.name = name.strip()
            self.sync_workbench()
            self.dirty()
            self.refresh()

    def duplicate_sequence(self):
        if self.task or self.queue:
            return
        saved = self.sequence.state()
        saved.pop("sequence_id")
        saved["results"] = {}
        saved["name"] += " · " + tr("Copy")
        self.sequence = Sequence.restore(saved)
        self.sequences.append(self.sequence)
        self.dirty()
        self.refresh()

    def edit_conditions(self):
        if self.task or self.queue:
            return
        dialog = ConditionsDialog(self.sequence, self.datasets, list(self.phases.values()), self)
        if dialog.exec():
            before = {row.dataset_id: row for row in self.sequence.patterns}
            self.sequence.patterns = [row for row in dialog.rows
                                      if row.dataset_id in before or row.enabled or row.condition is not None
                                      or row.branch or row.segment or row.phase_id]
            self.sequence.variable = dialog.variable.text().strip() or tr("Condition")
            self.sequence.unit = dialog.unit.text().strip()
            after = self.sequence.patterns
            if list(before) != [row.dataset_id for row in after] or any(
                replace(row, enabled=before[row.dataset_id].enabled) != before[row.dataset_id] for row in after
            ):
                self.mark_stale()
            else:
                self.sequence.invalidate({
                    record["revision"] for row in after if not row.enabled and before[row.dataset_id].enabled
                    and (record := self.sequence.results.get(row.dataset_id))
                })
            self.sync_workbench()
            self.dirty()
            self.refresh()

    def edit_strategy(self):
        if self.task or self.queue:
            return
        dialog = StrategyDialog(self.sequence.strategy, self, measured=self._measured_range(self.datasets.get(self.selected())))
        if dialog.exec() and asdict(dialog.strategy) != asdict(self.sequence.strategy):
            self.sequence.strategy = dialog.strategy
            self.mark_stale()
            self.dirty()
            self.refresh()

    def edit_segments(self):
        if self.task or self.queue:
            return
        names = list(dict.fromkeys(row.segment for row in self.sequence.patterns if row.segment))
        if not names or not self.phases:
            self.statusBar().showMessage(tr("Assign segment names in Datasets and conditions first."))
            return
        name, ok = QInputDialog.getItem(self, tr("Phase Segments…"), tr("Segment"), names, editable=False)
        if not ok:
            return
        phases = list(self.phases.values())
        labels = [f"{i + 1}. {phase.display_name}" for i, phase in enumerate(phases)]
        selected, ok = QInputDialog.getItem(self, tr("Phase Segments…"), tr("Phase / CIF"), labels, editable=False)
        if ok:
            phase = phases[labels.index(selected)]
            dialog = StrategyDialog(self.sequence.effective(Pattern("", segment=name, phase_id=phase.dataset_id)), self)
            if dialog.exec():
                self.sequence.segments[name] = asdict(dialog.strategy)
                self.mark_stale({row.dataset_id for row in self.sequence.patterns if row.segment == name})
                self.dirty()
                self.refresh()

    def show_wavelength_hint(self, *_args):
        value = WAVELENGTH_PRESETS_A.get(str(self.radiation.currentData()))
        self.wavelength.setPlaceholderText(tr("From each dataset") if value is None else f"{value:g}")

    def strategy_changed(self, *_args) -> bool:
        if self.rendering or self.task or self.queue:
            return False
        try:
            wavelength = float(self.wavelength.text()) if self.wavelength.text().strip() else None
            if wavelength is not None and (not math.isfinite(wavelength) or wavelength <= 0):
                raise ValueError
        except ValueError:
            self.statusBar().showMessage(tr("Wavelength must be positive."))
            return False
        strategy = replace(self.sequence.strategy, phase_id=str(self.phase.currentData() or ""),
                           mode=str(self.mode.currentData()), radiation=str(self.radiation.currentData()), wavelength=wavelength)
        try:
            strategy.fit_range = self.fit_range.fitted_range()
            strategy.excluded = parse_excluded_ranges(self.exclusions.text())
        except ValueError as exc:
            self.statusBar().showMessage(tr(str(exc)))
            return False
        if strategy != self.sequence.strategy:
            self.sequence.strategy = strategy
            self.mark_stale()
            self.dirty()
            self.refresh()
        return True

    def _measured_range(self, dataset: Dataset | None) -> tuple[float, float] | None:
        if dataset is None:
            return None
        x = np.asarray(dataset.raw_data["x"], dtype=float)
        finite = x[np.isfinite(x)]
        if finite.size < 2:
            return None
        lower, upper = float(np.min(finite)), float(np.max(finite))
        return (lower, upper) if lower < upper else None

    def _refresh_fit_range(self) -> None:
        options = self.sequence.strategy
        self.fit_range.set_range(options.fit_range, self._measured_range(self.datasets.get(self.selected())))

    def _range_dragged(self, region: pg.LinearRegionItem) -> None:
        if self.task or self.queue:
            return
        lower, upper = np.asarray(region.getRegion(), dtype=float).reshape(-1)
        if lower < upper:
            self.fit_range.set_range((float(lower), float(upper)))
            self.strategy_changed()

    def _draw_fit_range(self, dataset: Dataset | None) -> None:
        if dataset is None:
            return
        row = next((row for row in self.sequence.patterns if row.dataset_id == dataset.dataset_id), None)
        measured = self._measured_range(dataset)
        if row is None or measured is None:
            return
        options = self.sequence.effective(row)
        values = tuple(options.fit_range) if options.fit_range is not None else measured
        override = "fit_range" in row.overrides or "fit_range" in self.sequence.segments.get(row.segment, {})
        within_data = measured[0] - 1e-8 <= values[0] < values[1] <= measured[1] + 1e-8
        movable = within_data and not (override or self.task or self.queue)
        for plot, can_move in ((self.pattern_plot, movable), (self.residual_plot, False)):
            region = pg.LinearRegionItem(values, movable=can_move, brush=pg.mkBrush(37, 99, 235, 18), pen=pg.mkPen("#2563EB"))
            region.setZValue(-20)
            if can_move:
                region.setBounds(measured)
                region.sigRegionChangeFinished.connect(lambda region=region: self._range_dragged(region))
            item = cast(Any, plot.getPlotItem())
            item.addItem(region, ignoreBounds=True)
            for lower, upper in options.excluded:
                excluded = pg.LinearRegionItem((lower, upper), movable=False,
                                               brush=pg.mkBrush(220, 38, 38, 35), pen=pg.mkPen(None))
                excluded.setZValue(-10)
                item.addItem(excluded, ignoreBounds=True)

    def mark_stale(self, keys=None):
        invalid = set()
        for key, row in list(self.sequence.results.items()):
            if (keys is None or key in keys) and row.get("fit") and row["status"] != "Stale":
                self.sequence.results[key] = {**row, "status": "Stale"}
                invalid.add(row["revision"])
        self.sequence.invalidate(invalid)
        self.sync_workbench()

    def sync_workbench(self):
        method = "Sequential Le Bail · " + self.sequence.sequence_id
        patterns = {row.dataset_id: row for row in self.sequence.patterns if row.enabled}
        for key, dataset in self.datasets.items():
            result = self.sequence.results.get(key)
            if not result or result["status"] != "Accepted" or key not in patterns:
                dataset.analysis_results.pop(method, None)
                continue
            row = patterns[key]
            dataset.analysis_results[method] = {
                "parameters": result["values"], "standard_errors": result["errors"], "sequence_name": self.sequence.name,
                "sequence_id": self.sequence.sequence_id, "revision": result["revision"], "independent_variable": self.sequence.variable,
                "condition": row.condition, "unit": self.sequence.unit, "branch": row.branch, "segment_id": row.segment,
                "phase": result["phase_id"], "source_sha256": result["checksum"], "strategy": result["strategy"],
            }

    def inputs(self, row):
        dataset = self.datasets.get(row.dataset_id)
        options = self.sequence.effective(row)
        phase = self.phases.get(options.phase_id)
        if dataset is None or phase is None:
            raise ValueError("Select an experimental pattern and a valid CIF phase.")
        return dataset, phase, options

    def validate_saved(self):
        invalid = set()
        by_id = {row.dataset_id: row for row in self.sequence.patterns}
        for key, record in self.sequence.results.items():
            if not record.get("fit") or record["status"] == "Stale":
                continue
            try:
                row = by_id[key]
                if source_checksum(*self.inputs(row)) != record["checksum"]:
                    invalid.add(key)
            except (ValueError, KeyError):
                invalid.add(key)
        if invalid:
            self.mark_stale(invalid)
            self.dirty()

    def preflight(self):
        if not self.strategy_changed():
            return
        try:
            requests = [(row, *self.inputs(row)) for row in execution_order(self.sequence)]
            if not requests:
                raise ValueError("Enable at least one pattern.")
        except ValueError as exc:
            self.statusBar().showMessage(tr(str(exc)))
            return
        cancel = Event()
        def check():
            from materials_data_studio.core.exceptions import AnalysisError
            from materials_data_studio.modules.xrd.peak_fitting.optimizer import (
                correlation_safeguards,
            )
            from materials_data_studio.modules.xrd.peak_fitting.reflections import group_reflections

            result = []
            cache: dict[tuple, tuple] = {}
            for row, dataset, phase, options in requests:
                if cancel.is_set():
                    break
                try:
                    config, _ = configuration(dataset, phase, replace(options, background="No background"), row, [], cancel, cache)
                    groups = group_reflections(config.reflections, fwhm_deg=config.parameters["fwhm"].value,
                                               grouping_factor=config.grouping_factor, fit_range=config.fit_range,
                                               excluded_ranges=config.excluded_ranges)
                    if not groups or not any(stage.enabled for stage in options.stages):
                        raise ValueError("Enable a stage and include at least one reflection.")
                    if options.background == "Use existing background" and "background" not in dataset.processed_data:
                        raise ValueError("This dataset has no compatible saved background.")
                    for stage in options.stages:
                        if stage.enabled:
                            config.parameters = {name: replace(param, refine=name in stage.refine)
                                                 for name, param in config.parameters.items()}
                            result.extend(f"{dataset.display_name} · {stage.name}: {warning}"
                                          for warning in correlation_safeguards(config, len(groups)))
                except (ValueError, AnalysisError) as exc:
                    result.append(f"{dataset.display_name}: {exc}")
            return result
        self.cancel = cancel
        def present(records) -> None:
            QMessageBox.information(self, tr("Preflight check"),
                                    "\n".join(records) if records else tr("All selected patterns passed preflight."))
        self.task = run_task(self, tr("Preflight check"), check, present, state=self.state, cancelled=cancel)
        self.task.finished.connect(self.preflight_done)
        self.controls()

    def preflight_done(self):
        self.task = None
        self.controls()

    def run(self):
        self.run_scope("all")

    def run_scope(self, scope):
        if not self.strategy_changed():
            return
        self.validate_saved()
        try:
            rows = execution_order(self.sequence)
            selected = self.selected()
            if scope == "selected":
                rows = [row for row in rows if row.dataset_id == selected]
            elif scope == "from":
                offset = next((i for i, row in enumerate(rows) if row.dataset_id == selected), len(rows))
                rows = rows[offset:]
            else:
                rows = [row for row in rows if self.sequence.results.get(row.dataset_id, {}).get("status") not in ("Accepted", "Skipped")]
            if not rows:
                raise ValueError("No pending patterns. Use Retry selected to refine again.")
        except ValueError as exc:
            self.statusBar().showMessage(tr(str(exc)))
            return
        self.generation = self.state.generation
        self.queue = [row.dataset_id for row in rows]
        self.paused = self.retrying = self.continue_after_review = False
        self.review_pause = ""
        self.cancel = Event()
        self.bar.setRange(0, 100 * len(rows))
        self.bar.setValue(0)
        self.begin_next()

    def begin_next(self):
        if self.paused or not self.queue or self.cancel.is_set() or self.state.generation != self.generation:
            self.refresh()
            return
        key = self.current = self.queue[0]
        row = next(r for r in self.sequence.patterns if r.dataset_id == key)
        try:
            dataset, phase, options = self.inputs(row)
            checksum = source_checksum(dataset, phase, options)
        except ValueError as exc:
            self.record_error(str(exc))
            self.advance()
            return
        previous = previous_records(self.sequence, row, self.sequence.results)
        reference = reference_record(self.sequence, row)
        supplied = options if not self.retrying else replace(options, policies=dict.fromkeys(PARAMETERS, "Reference"), carry_intensities=False)
        cancel, self.received = self.cancel, False
        source = replace(dataset, raw_data=dataset.raw_data.copy(), processed_data=dataset.processed_data.copy(),
                         metadata=dataset.metadata.copy())
        model = replace(phase, metadata=phase.metadata.copy())
        def accept(record):
            self.received = True
            live, cif = self.datasets.get(key), self.phases.get(phase.dataset_id)
            if live is None or cif is None or source_checksum(live, cif, options) != checksum:
                self.record_error(tr("The input changed during refinement. Retry this pattern."))
                return
            record["checksum"] = checksum
            if self.retrying:
                record["log"].insert(0, "Retried from reference values.")
            self.store(record)
        self.task = run_task(self, tr("Sequential Le Bail"),
                             lambda: refine_pattern(source, model, supplied, row, previous, cancel, self.progress.emit, self.cache,
                                                    reference=reference),
                             accept, state=self.state, dataset=dataset, cancelled=cancel, on_error=self.record_error, show_progress=False)
        self.task.finished.connect(self.finished)
        self.refresh()

    def record_error(self, message):
        self.received = True
        self.store({"revision": uuid4().hex, "status": "Failed", "warnings": [message]})

    def store(self, record):
        self.sequence.commit(self.current, record)
        self.sync_workbench()
        self.dirty()

    def finished(self):
        self.task = None
        if not self.received or self.cancel.is_set() or self.state.generation != self.generation:
            if (self.cancel.is_set() and self.state.generation == self.generation and
                    self.current and self.current not in self.sequence.results):
                self.store({"revision": uuid4().hex, "status": "Cancelled", "warnings": []})
            self.queue.clear()
            self.refresh()
            return
        self.advance()

    def advance(self):
        record = self.sequence.results[self.current]
        row = next(r for r in self.sequence.patterns if r.dataset_id == self.current)
        failure = self.sequence.effective(row).failure
        needs_review = record["status"] == "Review required"
        if record["status"] == "Failed" or (needs_review and not (self.continue_after_review and failure == FAILURES[0])):
            if failure == FAILURES[4] and not self.retrying:
                self.retrying = True
                QTimer.singleShot(0, self, self.begin_next)
                return
            if failure == FAILURES[0] and len(self.queue) > 1:
                self.paused = True
                self.review_pause = self.current
                self.select_key(self.current)
            elif failure in (FAILURES[1], FAILURES[4]):
                self.queue.clear()
            elif failure == FAILURES[2] and record["status"] == "Failed":
                self.store({**record, "status": "Skipped"})
        if self.queue:
            self.queue.pop(0)
        self.retrying = False
        self.bar.setValue(self.bar.maximum() - len(self.queue) * 100)
        QTimer.singleShot(0, self, self.begin_next)

    def show_progress(self, percent, message):
        if self.task is not None and self.queue:
            dataset = self.datasets.get(self.current)
            self.bar.setValue(self.bar.maximum() - len(self.queue) * 100 + percent)
            self.statusBar().showMessage((dataset.display_name if dataset else "") + " · " + message)

    def pause(self):
        self.paused = not self.paused
        if self.paused:
            self.statusBar().showMessage(tr("Pausing after this pattern…") if self.task else tr("Paused"))
        elif self.task is None:
            self.review_pause = ""
            self.begin_next()
        self.controls()

    def continue_remaining(self):
        self.continue_after_review = True
        self.pause()

    def stop(self):
        self.review_pause = ""
        self.cancel.set()
        self.queue.clear()
        self.paused = False
        self.controls()

    def select_key(self, key):
        for i in range(self.patterns.count()):
            item = self.patterns.item(i)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == key:
                self.patterns.setCurrentItem(item)
                return

    def open_result_row(self, row, *_args):
        item = self.results.item(row, 0)
        if item is not None:
            self.select_key(item.data(Qt.ItemDataRole.UserRole))
            self.tabs.setCurrentIndex(0)
            self.review_drawer.toggle.setChecked(True)

    def _review_result_row(self, row, *_args) -> None:
        item = self.review_results.item(row, 0)
        if item is not None:
            self.select_key(item.data(Qt.ItemDataRole.UserRole))

    def _open_review(self, opened: bool) -> None:
        if opened:
            self._fill_results(self.review_results, ("Order", "Condition", "Status", "Rwp"))
            self._sync_review_selection()

    def _sync_review_selection(self) -> None:
        if not self.review_drawer.toggle.isChecked():
            return
        selected = self.selected()
        blocked = self.review_results.blockSignals(True)
        for row in range(self.review_results.rowCount()):
            item = self.review_results.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == selected:
                self.review_results.setCurrentCell(row, 0)
                break
        self.review_results.blockSignals(blocked)

    def pattern_menu(self, position):
        if not self.selected():
            return
        menu = QMenu(self)
        for title, callback, review in (
            ("Set as reference", self.set_reference, False),
            ("Run selected", lambda: self.run_scope("selected"), False),
            ("Run from selected", lambda: self.run_scope("from"), False),
            ("Retry selected", self.retry_selected, True),
            ("Accept result", lambda: self.set_status("Accepted"), True),
            ("Reject result", lambda: self.set_status("Rejected"), True),
            ("Skip", lambda: self.set_status("Skipped"), True),
            ("Open in Peak Fitting…", self.open_in_peak_fitting, True),
            ("Pattern overrides…", self.edit_override, True),
            ("Remove from sequence", self.remove_pattern, False),
        ):
            menu.addAction(tr(title), callback).setEnabled(not self.task and (not self.queue or (self.paused and review)))
        menu.exec(self.patterns.viewport().mapToGlobal(position))

    def retry_selected(self):
        selected = self.selected()
        if selected and self.paused and not self.task and self.queue:
            self.queue = [selected, *(key for key in self.queue if key != selected)]
            self.paused = False
            self.review_pause = ""
            self.bar.setRange(0, 100 * len(self.queue))
            self.begin_next()
        else:
            self.run_scope("selected")

    def set_reference(self):
        self.sequence.reference_id = self.selected()
        if self.sequence.strategy.mode == "Reference-centered":
            self.mark_stale()
        self.dirty()
        self.refresh()

    def set_status(self, status):
        key = self.selected()
        self.validate_saved()
        before = self.sequence.results.get(key, {})
        if status in ("Accepted", "Rejected") and (not before.get("fit") or before.get("status") == "Stale"):
            return
        self.sequence.commit(key, {**before, "revision": uuid4().hex, "status": status})
        if status == "Skipped" and key in self.queue:
            self.queue.remove(key)
        self.sync_workbench()
        self.dirty()
        self.refresh()

    def remove_pattern(self):
        key = self.selected()
        self.mark_stale({key})
        self.sequence.results.pop(key, None)
        self.sequence.patterns = [row for row in self.sequence.patterns if row.dataset_id != key]
        if self.sequence.reference_id == key:
            self.sequence.reference_id = ""
        self.dirty()
        self.refresh()

    def edit_override(self):
        row = next((r for r in self.sequence.patterns if r.dataset_id == self.selected()), None)
        if row is not None:
            dialog = StrategyDialog(self.sequence.effective(row), self, measured=self._measured_range(self.datasets.get(row.dataset_id)))
            if dialog.exec():
                row.overrides = asdict(dialog.strategy)
                self.mark_stale({row.dataset_id})
                self.dirty()
                self.refresh()

    def import_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, tr("Import XRD files…"), "", "Diffraction (*.xy *.dat *.txt *.csv *.rasx *.cif)")
        if paths:
            self.xrd.import_files([Path(name) for name in paths])

    def import_folder(self):
        directory = QFileDialog.getExistingDirectory(self, tr("Import XRD folder…"), "")
        if directory:
            self.import_paths([Path(directory)])

    def import_paths(self, paths):
        try:
            files = [item for path in paths for item in (sorted(path.iterdir()) if path.is_dir() else [path])
                     if item.is_file() and item.suffix.lower() in {".xy", ".dat", ".txt", ".csv", ".rasx", ".cif"}]
        except OSError as exc:
            self.statusBar().showMessage(str(exc))
            return
        if files:
            self.xrd.import_files(files)

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime is not None and mime.hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        mime = event.mimeData()
        if mime is None:
            return
        paths = [Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile()]
        if paths:
            self.import_paths(paths)
            event.acceptProposedAction()

    def _pattern_selection_changed(self):
        if self.rendering:
            return
        self._refresh_fit_range()
        if self.tabs.currentIndex() == 0:
            self._sync_review_selection()
            self.update_view()

    def update_view(self, *_args):
        if not self.rendering:
            (self.draw_pattern, self.draw_trends, self.draw_results, self.draw_map)[self.tabs.currentIndex()]()

    def selected_result(self):
        key = self.selected()
        record = self.sequence.results.get(key)
        cache_key = f"{self.sequence.sequence_id}:{key}:{record.get('revision') if record else ''}"
        if self.selected_fit[0] != cache_key:
            self.selected_fit = cache_key, read_fit(record)
        return self.selected_fit[1]

    def draw_pattern(self):
        key = self.selected()
        dataset = self.datasets.get(key)
        record = self.sequence.results.get(key, {})
        fit = self.selected_result()
        header = dataset.display_name if dataset else tr("Select a pattern")
        if record:
            header += " · " + tr(record["status"])
            if "Rwp" in record.get("values", {}):
                header += f" · Rwp {record['values']['Rwp']:.2%}"
        status = "Running" if key == self.current and self.task else record.get("status", "Pending")
        self.review_drawer.summary.setText(tr(status) if dataset else "")
        self.pattern_title.setText(header)
        if dataset and status == "Review required":
            reasons = [tr(reason) for reason in record.get("warnings", []) if reason]
            if not reasons:
                reasons = [tr("See Fit log for the review reason.")]
            set_feedback(self.pattern_review_reason, "\n".join(reasons), "warning")
            self.pattern_review_reason.show()
        else:
            self.pattern_review_reason.hide()
        curves, residual = [], []
        if fit is not None:
            curves, residual = pattern_curves(fit, tr)
            ticks = np.array([group.fitted_two_theta_deg for group in fit.groups if group.enabled and math.isfinite(group.fitted_two_theta_deg)])
            if len(ticks):
                floor = float(np.nanmin(fit.observed))
                curves.append(CurveSpec(ticks, np.full_like(ticks, floor), tr("Reflections"),
                                        PlotStyle(color="#357ACC", line_style="none", marker="|", marker_size=6)))
        elif dataset:
            curves = [CurveSpec(np.asarray(dataset.raw_data["x"], dtype=float), np.asarray(dataset.raw_data["intensity"], dtype=float), tr("Observed"), PlotStyle(color="#397DAF"))]
        render_plot(self.pattern_plot, PlotSpec("2θ (deg)", tr("Intensity"), curves, legend_enabled=len(curves) > 1))
        render_plot(self.residual_plot, PlotSpec("2θ (deg)", tr("Residual"), residual, legend_enabled=False))
        self._draw_fit_range(dataset)
        link_residual_plot(self.pattern_plot, self.residual_plot)
        residual_axis = cast(Any, self.residual_plot.getPlotItem()).getAxis("left")
        residual_axis.enableAutoSIPrefix(False)
        residual_axis.setStyle(maxTickLevel=0)
        residual_axis.setTickDensity(.45)
        show_residual = bool(residual)
        self.residual_plot.setVisible(show_residual)
        pattern_axis = cast(Any, self.pattern_plot.getPlotItem()).getAxis("bottom")
        pattern_axis.setStyle(showValues=not show_residual)
        pattern_axis.label.setVisible(not show_residual and pattern_axis.label.isVisible())
        parameters = [item for item in fit.parameters.values() if item.name in PARAMETERS] if fit else []
        self.parameters.setRowCount(len(parameters))
        for i, item in enumerate(parameters):
            for j, value in enumerate((item.name, f"{item.value:.7g}", tr("Fixed") if not item.refine else self.number(item.standard_error))):
                cell(self.parameters, i, j, value, editable=False, numeric=j > 0)
        groups = fit.groups if fit else []
        self.reflections.setRowCount(len(groups))
        for i, group in enumerate(groups):
            caption = ", ".join(" ".join(map(str, entry.hkl)) for entry in group.reflections)
            for j, value in enumerate((caption, self.number(group.fitted_two_theta_deg), self.number(group.fitted_area))):
                cell(self.reflections, i, j, value, editable=False, numeric=j > 0)
        self.log.setPlainText("\n".join([*record.get("warnings", []), *record.get("log", [])]))

    @staticmethod
    def number(number):
        return f"{number:.7g}" if number is not None and math.isfinite(number) else "—"

    def draw_trends(self):
        selected = [self.sequence]
        if self.compare.isChecked():
            selected.extend(s for s in self.sequences if s is not self.sequence and (s.variable, s.unit) == (self.sequence.variable, self.sequence.unit))
        self.trend_spec = trends(selected, self.datasets, str(self.trend_metric.currentData()), self.show_review.isChecked())
        display = replace(self.trend_spec, curves=[
            replace(curve, style=replace(curve.style, marker_size=8)) for curve in self.trend_spec.curves
        ])
        render_plot(self.trend_plot, display)
        for curve in self.trend_spec.curves:
            if curve.error_y is not None:
                valid = np.isfinite(curve.error_y)
                if np.any(valid):
                    self.trend_plot.addItem(pg.ErrorBarItem(x=curve.x[valid], y=curve.y[valid], height=2 * curve.error_y[valid],
                                                           pen=pg.mkPen(qt_color(curve.style.color))))

    def draw_results(self):
        headers = ("Order", "Dataset", "Condition", "Branch", "Phase", "Status", "a", "b", "c", "Volume", "Rwp")
        self._fill_results(self.results, headers)

    @staticmethod
    def copy_selected_values(control) -> None:
        rows = {}
        for item in sorted(control.selectedItems(), key=lambda entry: (entry.row(), entry.column())):
            raw = item.data(Qt.ItemDataRole.UserRole + 1)
            header = control.horizontalHeaderItem(item.column())
            if isinstance(raw, (float, int)):
                value = raw * 100 if header is not None and header.text() == "Rwp (%)" else raw
                display = str(value)
            else:
                display = item.text() if raw is not None else ""
            rows.setdefault(item.row(), []).append(display)
        if rows:
            QApplication.clipboard().setText("\n".join("\t".join(row) for row in rows.values()))

    def _fill_results(self, control, headers):
        rows = series_rows(self.sequence, self.datasets)
        blocked = control.blockSignals(True)
        control.setRowCount(len(rows))
        phases = self.phases
        for i, row in enumerate(rows):
            for j, name in enumerate(headers):
                raw = value = row.get(name)
                if name == "Rwp":
                    value = f"{raw * 100:.2f}" if raw is not None and math.isfinite(raw) else "—"
                elif isinstance(value, float):
                    value = self.number(value)
                if name == "Status":
                    value = tr("Running" if self.task and self.sequence.patterns[i].dataset_id == self.current else str(value))
                if name == "Phase" and value in phases:
                    value = phases[value].display_name
                entry = cell(control, i, j, "—" if value is None else value, editable=False,
                             numeric=name in {"Order", "Condition", "a", "b", "c", "Volume", "Rwp"})
                entry.setData(Qt.ItemDataRole.UserRole, self.sequence.patterns[i].dataset_id)
                entry.setData(Qt.ItemDataRole.UserRole + 1, raw)
                entry.setToolTip("\n".join(filter(None, (str(value or ""), row["Warnings"], row["Seed revisions"]))))
        control.blockSignals(blocked)

    @staticmethod
    def edges(x):
        if len(x) == 1:
            return np.array([x[0] - .5, x[0] + .5])
        return np.r_[x[0] - (x[1] - x[0]) / 2, (x[1:] + x[:-1]) / 2, x[-1] + (x[-1] - x[-2]) / 2]

    def draw_map(self):
        self.map_plot.clear()
        self.map_tracks = []
        self.map_track_items.clear()
        self.map_legend.hide()
        if self.colorbar is not None:
            cast(Any, self.map_plot.getPlotItem()).layout.removeItem(self.colorbar)
            self.colorbar.close()
            self.colorbar = None
        field = str(self.map_field.currentData())
        axis = str(self.map_axis.currentData())
        try:
            step = float(self.map_step.text()) if self.map_step.text().strip() else None
            x, y, z = diffraction_map(self.sequence, self.datasets, field, str(self.map_branch.currentData() or ""),
                                       measured_conditions=not self.map_order.isChecked(), axis=axis, condition_step=step)
        except ValueError as exc:
            self.map_data = None
            self.map_message.setText(tr(str(exc)))
            return
        self.map_data = x, y, z
        gx, gy = np.meshgrid(self.edges(x), self.edges(y), indexing="ij")
        colors = pg.colormap.get("CET-D1" if field == "Residual" else "viridis")
        mesh = pg.PColorMeshItem(gx, gy, z.T, colorMap=colors)
        self.map_plot.addItem(mesh)
        finite = z[np.isfinite(z)]
        levels = (float(np.min(finite)), float(np.max(finite))) if finite.size else (0., 1.)
        if field == "Residual":
            limit = max(abs(levels[0]), abs(levels[1]), 1e-12)
            levels = (-limit, limit)
        if levels[0] == levels[1]:
            levels = levels[0] - .5, levels[1] + .5
        mesh.setLevels(levels)
        self.colorbar = pg.ColorBarItem(values=levels, colorMap=colors, interactive=False)
        cast(Any, self.map_plot.getPlotItem()).layout.addItem(self.colorbar, 2, 5)
        self.map_plot.setLabel("bottom", axis)
        self.map_plot.setLabel("left", tr("Order") if self.map_order.isChecked() else self.sequence.variable,
                               units=None if self.map_order.isChecked() else self.sequence.unit)
        description = tr("Interpolated for display only") if step is not None else tr("Measured patterns")
        branch = self.map_branch.currentText()
        coordinate = tr("Acquisition order") if self.map_order.isChecked() else f"{self.sequence.variable} ({self.sequence.unit})"
        self.map_summary = f"{tr(field)} · {branch} · {coordinate} · {len(y)} · {description} · {tr('Intensity')}"
        self.refresh_reflection_tracks()

    def map_rows(self):
        branch = str(self.map_branch.currentData() or "")
        for order, row in enumerate(self.sequence.patterns, 1):
            if row.enabled and (not branch or row.branch == branch):
                coordinate = float(order) if self.map_order.isChecked() else row.condition
                if coordinate is not None:
                    yield row, coordinate

    def refresh_reflection_tracks(self):
        if self.map_data is None:
            return
        for item in self.map_track_items:
            self.map_plot.removeItem(item)
        self.map_track_items.clear()
        self.map_tracks = []
        self.map_legend.hide()
        self.map_message.setText(self.map_summary)
        try:
            requested = parse_hkl_overlays(self.map_hkl.text())
        except ValueError as exc:
            self.map_message.setText(tr(str(exc)))
            return
        if not requested:
            return
        axis = str(self.map_axis.currentData())
        self.map_tracks = reflection_tracks(requested, self.map_rows(), self.sequence.results, axis)
        self.map_legend.setVisible(bool(self.map_tracks))
        for curve in self.map_tracks:
            pen_style = {"--": Qt.PenStyle.DashLine, ":": Qt.PenStyle.DotLine,
                         "-.": Qt.PenStyle.DashDotLine}.get(curve.style.line_style, Qt.PenStyle.SolidLine)
            item = self.map_plot.plot(curve.x, curve.y, name=curve.label,
                                      pen=pg.mkPen(qt_color(curve.style.color), width=1.5, style=pen_style),
                                      symbol="o", symbolSize=4, symbolBrush=qt_color(curve.style.color), connect="finite")
            self.map_track_items.append(item)
        if len(self.map_tracks) < len(requested):
            self.map_message.setText(self.map_message.text() + " · " + tr("Some HKL tracks have no fitted reflections."))

    def on_map_click(self, event):
        if self.map_data is None or event.button() != Qt.MouseButton.LeftButton:
            return
        plot = cast(Any, self.map_plot.getPlotItem())
        point = plot.vb.mapSceneToView(event.scenePos())
        x, y, _matrix = self.map_data
        if x[0] <= point.x() <= x[-1] and self.edges(y)[0] <= point.y() <= self.edges(y)[-1]:
            closest = min(self.map_rows(), key=lambda pair: abs(pair[1] - point.y()), default=None)
            if closest is not None:
                self.select_key(closest[0].dataset_id)
                self.tabs.setCurrentIndex(0)

    def send_graph(self):
        from materials_data_studio.tools.graph_waves import empty_document, make_wave
        from materials_data_studio.tools.pxp_model import (
            PxpAnnotationStyle,
            PxpAxis,
            PxpGraph,
            PxpGraphStyle,
            PxpImage,
        )

        index = self.tabs.currentIndex()
        if index == 3:
            if self.map_data is None:
                return
            x, y, z = self.map_data
            from materials_data_studio.tools.graph_workflows import from_plot_spec

            axis = str(self.map_axis.currentData())
            label = "Order" if self.map_order.isChecked() else f"{self.sequence.variable} ({self.sequence.unit})"
            document = from_plot_spec(PlotSpec(axis, label, self.map_tracks)) if self.map_tracks else empty_document()
            overlay = document.current.graphs[0] if document.current.graphs else None
            x_edges = make_wave("DiffractionCoordinateEdges", self.edges(x))
            y_edges = make_wave("ConditionEdges", self.edges(y))
            intensity = make_wave("Diffraction", z.T.copy())
            document.current.waves = (
                *(document.current.waves or ()), x_edges, y_edges, intensity,
                make_wave("DiffractionCoordinate", x.copy()), make_wave("Condition", y.copy())
            )
            residual = self.map_field.currentData() == "Residual"
            levels = self.colorbar.levels() if self.colorbar is not None else None
            document.current.graphs = (
                PxpGraph("Diffraction map", traces=overlay.traces if overlay else (),
                         axes=(PxpAxis("bottom", axis), PxpAxis("left", label)),
                         legend_raw=overlay.legend_raw if overlay else "",
                         style=PxpGraphStyle(margins=(("right", 72.),)),
                         images=(PxpImage(intensity.igor_path, x_wave=x_edges.igor_path, y_wave=y_edges.igor_path,
                                          color_table="ColdWarm" if residual else "Viridis", color_range=levels,
                                          colorbar_visible=True,
                                          colorbar_style=PxpAnnotationStyle(anchor="LC", x_percent=103, width=10.)),)),
            )
        elif index == 0:
            fit = self.selected_result()
            if fit is None:
                return
            document = pattern_snapshot(fit)
        else:
            document = graph_snapshot(self.sequence, series_rows(self.sequence, self.datasets), self.trend_spec if index == 1 else None)
        if callable(transfer := getattr(self.xrd.window(), "send_plot_document", None)):
            try:
                transfer(document, parent=self)
            except ValueError as exc:
                self.statusBar().showMessage(tr(str(exc)))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Export…"), "sequence.csv", "CSV (*.csv)")
        if path:
            try:
                csv_summary(Path(path), series_rows(self.sequence, self.datasets))
            except OSError as exc:
                self.statusBar().showMessage(str(exc))

    def export_details(self):
        from materials_data_studio.modules.xrd.peak_fitting.export import export_fit_data
        path = QFileDialog.getExistingDirectory(self, tr("Export detailed fits…"), "")
        if not path:
            return
        try:
            for i, (key, record) in enumerate(self.sequence.results.items(), 1):
                if (fit := read_fit(record)) is not None:
                    export_fit_data(Path(path) / f"pattern_{i:04d}_{key[:8]}.csv", fit, metadata=[
                        f"Sequence {self.sequence.name} · {self.sequence.sequence_id}", f"Source {record['checksum']}",
                        f"Revision {record['revision']} · {record['status']}",
                    ])
        except OSError as exc:
            self.statusBar().showMessage(str(exc))

    def export_cif(self):
        from materials_data_studio.modules.xrd.cif_backend import (
            UnitCell,
            extract_cif_tables,
            save_cif_as,
            update_cif_tables,
        )
        from materials_data_studio.modules.xrd.peak_fitting.configuration import phase_document
        from materials_data_studio.modules.xrd.sequential import CELL

        self.validate_saved()
        record = self.sequence.results.get(self.selected())
        phase = self.phases.get(str(record.get("phase_id", ""))) if record else None
        if record is None or record["status"] != "Accepted" or phase is None:
            self.statusBar().showMessage(tr("Select an accepted fit to export its CIF."))
            return
        if any(key not in record["values"] for key in CELL):
            self.statusBar().showMessage(tr("The refined cell is incomplete."))
            return
        path, _ = QFileDialog.getSaveFileName(self, tr("Export fitted CIF…"), "", "CIF (*.cif)")
        if path:
            try:
                document = phase_document(phase)
                _cell, sites, _warnings = extract_cif_tables(document)
                update_cif_tables(document, UnitCell(**{key: record["values"][key] for key in CELL}), sites)
                save_cif_as(document, Path(path))
            except (OSError, ValueError) as exc:
                self.statusBar().showMessage(str(exc))

    def open_in_peak_fitting(self):
        row = next((row for row in self.sequence.patterns if row.dataset_id == self.selected()), None)
        if row is None or self.task:
            return
        try:
            dataset, phase, options = self.inputs(row)
        except ValueError as exc:
            self.statusBar().showMessage(tr(str(exc)))
            return
        checksum = source_checksum(dataset, phase, options)
        expected = self.sequence.results.get(row.dataset_id, {}).get("revision")
        identity = self.sequence.sequence_id
        def apply(result, settings):
            if (self.task is not None or self.sequence.sequence_id != identity or row not in self.sequence.patterns or
                    settings.phase_id != phase.dataset_id or settings.dataset_id != dataset.dataset_id):
                return False
            current = self.sequence.results.get(row.dataset_id, {}).get("revision")
            live = self.datasets.get(row.dataset_id)
            cif = self.phases.get(phase.dataset_id)
            effective = self.sequence.effective(row)
            if live is None or cif is None or effective.phase_id != phase.dataset_id or current != expected or source_checksum(live, cif, effective) != checksum:
                return False
            from materials_data_studio.modules.xrd.cif_backend import (
                extract_cif_symmetry,
                extract_cif_tables,
            )
            from materials_data_studio.modules.xrd.peak_fitting.configuration import phase_document
            from materials_data_studio.modules.xrd.sequential import assemble_result

            document = phase_document(cif)
            cell_, _sites, _warnings = extract_cif_tables(document)
            symmetry = extract_cif_symmetry(document)
            record = assemble_result(result, options, row, [], set(), 0., checksum, ["Applied from Peak Fitting."],
                                     initial_cell=cell_, crystal_system=symmetry.crystal_system)
            record["manual_fit"] = {"fit_range": settings.fit_range, "excluded": settings.excluded_ranges,
                                    "radiation": settings.radiation, "cycles": settings.le_bail_cycles,
                                    "weighting": settings.weighting, "loss": settings.loss,
                                    "parameters": {name: asdict(value) for name, value in settings.parameters.items()}}
            self.sequence.commit(row.dataset_id, record)
            self.sync_workbench()
            self.dirty()
            self.refresh()
            return True
        self.xrd.open_sequence_pattern(dataset.dataset_id, phase.dataset_id, options, self.selected_result(), apply)

    def apply_theme(self, theme):
        self.send_graph_action.setIcon(toolbar_icon("edit_graph", theme))
        for plot in (self.pattern_plot, self.residual_plot, self.trend_plot, self.map_plot):
            apply_plot_theme(plot, theme)
        translate_tree(self)
        self.update_view()

    def closeEvent(self, event):
        if self.task or self.queue:
            selected = QMessageBox.question(self, tr("Sequential Le Bail"), tr("Stop the sequence and close? Completed results stay in the session."),
                                           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
            if selected != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.stop()
        super().closeEvent(event)
