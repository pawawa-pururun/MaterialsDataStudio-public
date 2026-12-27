"""Non-modal Qt window for CIF-constrained whole-pattern peak fitting."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Any, cast

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.core.workers import Worker
from materials_data_studio.modules.xrd.peak_fitting.export import (
    export_analysis_log,
    export_fit_data,
    export_fit_figure,
    result_from_state,
    result_revision,
)
from materials_data_studio.modules.xrd.peak_fitting.models import (
    FitConfiguration,
    FitParameter,
    FitProgress,
    PeakFitResult,
)
from materials_data_studio.modules.xrd.peak_fitting.optimizer import (
    _check_cancel,
    correlation_safeguards,
    fit_pattern,
    preview_pattern,
)
from materials_data_studio.modules.xrd.peak_fitting.peak_workflow import PeakWorkflow
from materials_data_studio.modules.xrd.peak_fitting.reflections import (
    group_reflections,
)
from materials_data_studio.plotting.matplotlib_backend import (
    FIGURE_FILE_FILTERS,
    resolve_figure_export_path,
)
from materials_data_studio.plotting.pyqtgraph_backend import (
    create_plot_widget,
    interactive_surface,
)
from materials_data_studio.ui.action_layout import (
    ActionBar,
    button_role,
    compact_action,
    set_feedback,
    set_result_table_density,
)
from materials_data_studio.ui.controls import input_error, range_chip, segments
from materials_data_studio.ui.dialogs import show_error
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.localization import tr
from materials_data_studio.ui.numeric_inputs import (
    FlexibleDoubleSpinBox as QDoubleSpinBox,
)

LOGGER = logging.getLogger(__name__)

_PARAMETER_LABELS = {
    "a": "Lattice a",
    "b": "Lattice b",
    "c": "Lattice c",
    "alpha": "Lattice α",
    "beta": "Lattice β",
    "gamma": "Lattice γ",
    "wavelength": "Wavelength",
    "zero_shift": "Zero shift",
    "displacement": "Displacement coefficient",
    "fwhm": "Common FWHM",
    "eta": "Pseudo-Voigt η",
    "phase_scale": "Phase scale",
}


class ApplyPeakFitDialog(QDialog):
    """Choose which fitted values are copied into the in-memory simulation."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Apply Fit Result")
        layout = QVBoxLayout(self)
        explanation = QLabel(
            "Select values to copy into the in-memory simulation. "
            "The original CIF file will not be overwritten."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        self.options: dict[str, QCheckBox] = {}
        for key, label in (
            ("lattice", "Lattice parameters"),
            ("wavelength", "Wavelength"),
            ("shifts", "Zero/displacement shifts"),
            ("profile", "Profile FWHM"),
            ("scale", "Phase scale"),
        ):
            checkbox = QCheckBox(label)
            checkbox.setChecked(key in {"lattice", "profile"})
            self.options[key] = checkbox
            layout.addWidget(checkbox)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Ok
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected(self) -> set[str]:
        return {
            name for name, checkbox in self.options.items() if checkbox.isChecked()
        }


class FitSettingsScrollArea(QScrollArea):
    """Reserve enough width for the form and its vertical scrollbar."""

    def minimumSizeHint(self) -> QSize:
        hint = super().minimumSizeHint()
        content = self.widget()
        if content is not None:
            width = content.minimumSizeHint().width() + self.verticalScrollBar().sizeHint().width()
            hint.setWidth(max(hint.width(), width + 2 * self.frameWidth()))
        return hint


def _prepare_pattern(inputs, cancel, emit):
    config, build, baseline = inputs
    _check_cancel(cancel)
    if build:
        emit(-1, "Generating reflections…")
        config.reflections = build()
    _check_cancel(cancel)
    if baseline:
        from ..background import arpls_background
        emit(-1, "Preparing background…")
        try:
            config.current_background = arpls_background(
                config.y, smoothness=baseline[0], convergence_ratio=baseline[1],
                max_iterations=baseline[2], cancel_event=cancel)
        except InterruptedError:
            _check_cancel(cancel)
            raise
        return baseline, config.y.copy(), config.current_background
    if config.current_background is None:
        config.current_background = np.zeros_like(config.y)
    return None


def _preview_job(inputs, cancel, generation):
    config = inputs[0]
    try:
        cache = _prepare_pattern(inputs, cancel, lambda *_: None)
        _check_cancel(cancel)
        return generation, preview_pattern(config), cache
    except Exception:
        if not cancel.is_set():
            LOGGER.debug("Preview unavailable", exc_info=True)
        return generation, (np.zeros_like(config.y), np.zeros_like(config.y), []), None


def _solve(inputs, cancel, confirm, emit):
    config = inputs[0]
    cache = _prepare_pattern(inputs, cancel, emit)
    if not config.gsas:
        groups = group_reflections(config.reflections, fwhm_deg=config.parameters["fwhm"].value,
                                   grouping_factor=config.grouping_factor, fit_range=config.fit_range,
                                   excluded_ranges=config.excluded_ranges)
        warnings = correlation_safeguards(config, len(groups))
        if warnings:
            ready, approved = Event(), Event()
            confirm((warnings, ready, approved))
            while not ready.wait(.1):
                _check_cancel(cancel)
            if not approved.is_set():
                cancel.set()
    _check_cancel(cancel)
    config.external_progress = emit
    last = 0.0

    messages: list[str] = []
    percent = 0

    def report(progress: FitProgress):
        nonlocal last, percent
        percent, detail = progress.display()
        messages.append(detail)
        if monotonic() - last >= .08:
            emit(percent, "\n".join(messages))
            messages.clear()
            last = monotonic()

    result = fit_pattern(config, progress_callback=report, cancel_event=cancel,
                         stage_callback=lambda message: emit(-1, message))
    _check_cancel(cancel)
    if messages:
        emit(percent, "\n".join(messages))
    emit(-1, "Preparing results…")
    snapshot = result_revision(result)
    _check_cancel(cancel)
    return result, snapshot, cache


class XrdPeakFittingWindow(QMainWindow, PeakWorkflow):
    """CIF-constrained whole-pattern fitting without modifying raw XRD data."""

    confirm_fit = Signal(object)

    def __init__(
        self,
        state: ProjectState,
        *,
        apply_callback: Callable[[str, PeakFitResult, set[str]], None],
        saved_state: dict[str, Any] | None = None,
        sequence_template: Callable[..., None] | None = None,
        theme: str = "light",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self._restoring = True
        self.apply_callback = apply_callback
        self.sequence_template = sequence_template
        self.sequence_apply: Callable[[PeakFitResult, FitConfiguration], bool] | None = None
        self.sequence_background: np.ndarray | None = None
        self._fit_worker: Worker | None = None
        self._fit_cancel_event: Event | None = None
        self._pending_fit_state: dict[str, Any] | None = None
        self.models: list[dict] = []
        self._history: list[dict] = []
        self._undo_fit_state: dict[str, Any] | None = None
        self._current_result: PeakFitResult | None = None
        self._snapshot_owner: PeakFitResult | None = None
        self._result_snapshot = None
        self._stale_fit = False
        self._parameter_rows: dict[str, int] = {}
        self._parameter_errors: dict[str, float | None] = {}
        self._area_refine: dict[int, bool] = {}
        self._preview_groups = []
        self._updating_parameters = False
        self._updating_reflections = False
        self._updating_range = False
        self._theme = theme
        self.confirm_fit.connect(self._confirm_fit)
        self._elapsed_timer = QTimer(self, interval=1000)
        self._elapsed_timer.timeout.connect(self._show_elapsed)
        self._preview_active = None
        self._preview_pending = False
        self._preview_generation = 0
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(80)
        self._preview_timer.timeout.connect(self._refresh_plots)
        self.setWindowTitle("XRD Peak Fitting")
        self.resize(1320, 850)
        self._build_controls()
        self._build_layout()
        self._populate_datasets()
        self._populate_phases()
        self._initialize_selection()
        dataset = self._dataset()
        if dataset is not None:
            self.radiation.setCurrentText(str(dataset.metadata.get("radiation", "Cu Kα1")))
        if saved_state:
            self.restore_state(saved_state)
        self._restoring = False
        self.apply_theme(theme)
        self._refresh_plots()

    def _spin(
        self,
        minimum: float,
        maximum: float,
        value: float,
        decimals: int = 6,
    ) -> QDoubleSpinBox:
        field = QDoubleSpinBox()
        field.setDecimals(decimals)
        field.setRange(minimum, maximum)
        field.setValue(value)
        return field

    def _build_controls(self) -> None:
        from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
        self.radiation = QComboBox()
        for name in WAVELENGTH_PRESETS_A:
            self.radiation.addItem(name, name)
        self.alpha2_ratio = self._spin(0, 1, .5, 3)
        self.radiation.currentIndexChanged.connect(self._radiation_changed)
        self.alpha2_ratio.valueChanged.connect(self._model_options_changed)
        self.dataset_combo = QComboBox()
        self.phase_combo = QComboBox()
        self.dataset_combo.currentIndexChanged.connect(self._dataset_changed)
        self.phase_combo.currentIndexChanged.connect(self._phase_changed)
        self.phase_enabled = QCheckBox("Use phase")
        self.phase_enabled.setChecked(True)
        self.phase_enabled.toggled.connect(lambda _: self._range_options_changed())
        self.fit_min = self._spin(-1.0e9, 1.0e9, 1.0)
        self.fit_max = self._spin(-1.0e9, 1.0e9, 90.0)
        self.fit_min.valueChanged.connect(self._range_spin_changed)
        self.fit_max.valueChanged.connect(self._range_spin_changed)
        self.full_range = QPushButton("Use Full Range")
        self.full_range.clicked.connect(lambda: self._set_full_range())
        self.exclusions = QLineEdit()
        self.exclusions.setPlaceholderText("e.g. 25-27, 43.5-44.2")
        self.exclusions.textChanged.connect(self._range_options_changed)
        self.background_mode = QComboBox()
        self.background_mode.addItem("No background", "current")
        self.background_mode.addItem("arPLS background", "arpls")
        self.background_mode.setToolTip(
            "Optional arPLS background. Raw data are retained."
        )
        self.background_order = QSpinBox()
        self.background_order.setRange(0, 8)
        self.background_order.setValue(2)
        self.intensity_mode = QComboBox()
        self.intensity_mode.addItem(
            "Le Bail iterative intensities", "independent"
        )
        self.intensity_mode.addItem("CIF intensity-ratio mode", "cif_ratio")
        self.grouping_factor = self._spin(0.0, 10.0, 0.5, 3)
        self.le_bail_cycles = QSpinBox()
        self.le_bail_cycles.setRange(1, 500)
        self.le_bail_cycles.setValue(20)
        self.weighting = QComboBox()
        self.weighting.addItem("Uniform", "uniform")
        self.weighting.addItem("Poisson-like", "poisson")
        self.weighting.addItem("Custom uncertainty", "custom")
        self.loss = QComboBox()
        self.loss.addItem("Linear least squares", "linear")
        self.loss.addItem("Soft L1", "soft_l1")
        self.loss.addItem("Huber", "huber")
        for control in (
            self.intensity_mode,
            self.grouping_factor,
        ):
            if isinstance(control, QComboBox):
                control.currentIndexChanged.connect(self._model_options_changed)
            else:
                control.valueChanged.connect(self._model_options_changed)

        self.parameter_table = QTableWidget(0, 8)
        self.parameter_table.setHorizontalHeaderLabels(
            [
                "Refine",
                "Parameter",
                "Current value",
                "Standard error",
                "Lower bound",
                "Upper bound",
                "Unit",
                "Status",
            ]
        )
        self.parameter_table.setAlternatingRowColors(True)
        set_result_table_density(self.parameter_table)
        self.parameter_table.setMinimumHeight(96)
        for column, width in enumerate((60, 180, 105, 110, 95, 95, 70, 120)):
            self.parameter_table.setColumnWidth(column, width)
        parameter_header = self.parameter_table.horizontalHeader()
        parameter_header.setStretchLastSection(True)
        parameter_header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        parameter_header.customContextMenuRequested.connect(self._parameter_columns)
        self.parameter_table.itemChanged.connect(self._parameter_item_changed)
        self.reflection_table = QTableWidget(0, 12)
        set_result_table_density(self.reflection_table)
        self.reflection_table.setHorizontalHeaderLabels(
            [
                "Refine area",
                "Group",
                "Phase",
                "hkl",
                "Calc. 2θ",
                "Fit 2θ",
                "Calc. d",
                "Fit d",
                "Calc. I",
                "Fit area",
                "FWHM",
                "Status",
            ]
        )
        self.reflection_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )
        self.status = QPlainTextEdit()
        self.status.setReadOnly(True)
        self.status.setMaximumHeight(150)
        self.status.setPlainText("Choose a CIF or enter a space group and starting cell.")

        self.run_button = QPushButton("Run Fit")
        button_role(self.run_button, "primary", action="run")
        self.undo_fit_button = QPushButton("Undo Last Fit")
        compact_action(self.undo_fit_button, "undo")
        self.undo_fit_button.setToolTip(
            "Restore parameters, options, plots, and results to the state "
            "immediately before the last completed fit."
        )
        self.undo_fit_button.setEnabled(False)
        self.reset_button = QPushButton("Reset to Initial")
        compact_action(self.reset_button, "status_stale")
        self.apply_button = QPushButton("Apply Result to Simulation")
        self.save_button = QPushButton("Save Fit Data")
        compact_action(self.save_button, "save")
        self.figure_button = QPushButton("Export Figure")
        compact_action(self.figure_button, "export")
        self.run_button.clicked.connect(self._run_or_stop_fit)
        self.undo_fit_button.clicked.connect(self._undo_last_fit)
        self.reset_button.clicked.connect(self._reset_initial)
        self.apply_button.clicked.connect(self._apply_result)
        self.save_button.clicked.connect(self._save_fit_data)
        self.figure_button.clicked.connect(self._export_figure)
        self.apply_button.setEnabled(False)
        self.save_button.setEnabled(False)
        self.figure_button.setEnabled(False)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setAccessibleName("Fit progress")
        self.progress_bar.valueChanged.connect(lambda percent: self.progress_bar.setToolTip(f"{percent}%"))
        self.progress_bar.setValue(0)
        self.progress_label = QLabel("Not fitted")
        self.progress_details = QPlainTextEdit()
        self.progress_details.setReadOnly(True)
        self.progress_details.setMaximumBlockCount(600)
        self.progress_details.setMaximumHeight(150)
        self.progress_details.setPlaceholderText(
            "Le Bail cycle progress and parameter changes appear here."
        )

        self.main_plot = create_plot_widget(analysis_legend=True)
        self.residual_plot = create_plot_widget(cursor=False)
        self.residual_plot.setMinimumHeight(146)
        self.residual_plot.setMaximumHeight(280)
        self.reflection_hover = pg.TextItem(anchor=(0.5, 1.15))
        self.reflection_hover.setZValue(1000)
        self.reflection_hover.hide()
        cast(Any, self.main_plot.scene()).sigMouseMoved.connect(
            self._show_reflection_hover
        )

    def _parameter_columns(self, position) -> None:
        header = self.parameter_table.horizontalHeader()
        menu = QMenu(header)
        for column in (3, 4, 5, 6, 7):
            item = self.parameter_table.horizontalHeaderItem(column)
            if item is not None:
                action = menu.addAction(item.text())
                action.setCheckable(True)
                action.setChecked(not self.parameter_table.isColumnHidden(column))
                action.toggled.connect(lambda visible, index=column: self.parameter_table.setColumnHidden(index, not visible))
        menu.exec(header.mapToGlobal(position))
        menu.deleteLater()

    def _build_layout(self) -> None:
        from materials_data_studio.ui.analysis_canvas import DiffractionPlotHeader, ResultsDrawer
        from materials_data_studio.ui.panels import compact_forms
        toolbar = QWidget()
        toolbar.setProperty("sidebarPanel", True)
        toolbar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(6, 4, 6, 4)
        for button in (self.undo_fit_button, self.reset_button, self.save_button, self.figure_button):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        left_buttons: list[QWidget] = [self.undo_fit_button, self.reset_button, self.save_button, self.figure_button]
        if self.sequence_template is not None:
            template = QPushButton("Use as Sequential Template…")
            template.clicked.connect(self._send_sequence_template)
            left_buttons.append(template)
        self.history_button = QPushButton(tr("Restore…"))
        self.history_button.clicked.connect(self._restore_revision)
        self.history_button.setEnabled(False)
        left_buttons.append(self.history_button)
        left_actions = ActionBar([left_buttons])
        toolbar_layout.addWidget(left_actions)
        toolbar_layout.addStretch()
        self.progress_bar.setMaximumWidth(144)
        toolbar_layout.addWidget(self.progress_bar)
        self.progress_bar.setFormat("%p%")

        panel = QWidget()
        panel.setProperty("sidebarPanel", True)
        panel_layout = QVBoxLayout(panel)
        from .. import inspectors as ui
        selection = QWidget()
        selection.setProperty("flatSection", True)
        selection.setProperty("sidebarPanel", True)
        selection_form = QFormLayout(selection)
        selection_form.setContentsMargins(0, 0, 0, 0)
        selection_form.addRow(ui.heading("Fitting method"))
        method, self.methods = segments(("Le Bail", "CIF ratio"), self.intensity_mode.setCurrentIndex)
        self.methods[0].setChecked(True)
        self.intensity_mode.currentIndexChanged.connect(self._sync_method)
        self.intensity_mode.setParent(selection)
        self.intensity_mode.hide()
        selection_form.addRow(method)
        from ..gsas_controls import EngineSelector
        self.engine = EngineSelector()
        self.engine.changed.connect(self._engine_changed)
        selection_form.addRow(tr("Le Bail engine"), self.engine)
        selection_form.addRow(ui.heading("Crystal phases"))
        selection_form.addRow(self.phase_combo)
        self.phase_list = QListWidget()
        self.phase_list.setMaximumHeight(114)
        self.phase_list.setAccessibleName(tr("Crystal phases"))
        self.phase_list.setToolTip(tr("Use the checkboxes to include phases. Select a row to edit."))
        self.phase_list.itemChanged.connect(self._phase_checked)
        self.phase_list.itemActivated.connect(lambda *_: self._edit_phases())
        self.phase_list.hide()
        self._phase_pool = []
        selection_form.addRow(self.phase_list)
        self.phase_edit = QPushButton(tr("Le Bail phases…"))
        self.phase_edit.clicked.connect(self._edit_phases)
        selection_form.addRow(self.phase_edit)
        selection_form.addRow(self.phase_enabled)
        selection_form.addRow(ui.heading("Fit range · 2θ"))
        self.fit_min.setAccessibleName(tr("2θ minimum (deg)"))
        self.fit_max.setAccessibleName(tr("2θ maximum (deg)"))
        selection_form.addRow(ui.row(self.fit_min, self.fit_max))
        selection_form.addRow(self.full_range)
        self.draw_button = QPushButton(tr("Draw on plot"))
        self.draw_filter = ui.RangeDraw(self.main_plot, self.draw_button, self._append_exclusion)
        selection_form.addRow(tr("Excluded ranges"), self.draw_button)
        selection_form.addRow(self.exclusions)
        self.exclusion_hint = QLabel()
        self.exclusion_hint.setProperty("feedbackLevel", "error")
        self.exclusion_hint.setWordWrap(True)
        self.exclusion_hint.hide()
        selection_form.addRow(self.exclusion_hint)
        self.exclusion_bar = QWidget()
        self.chips = QVBoxLayout(self.exclusion_bar)
        self.chips.setContentsMargins(0, 0, 0, 0)
        self.exclusions.textChanged.connect(self._exclusion_chips)
        selection_form.addRow(self.exclusion_bar)
        self.restore_range = QPushButton(tr("Undo"))
        button_role(self.restore_range, "link")
        self.restore_range.hide()
        self.restore_range.clicked.connect(lambda: self.exclusions.setText(self._previous_ranges))
        selection_form.addRow(self.restore_range)
        self.selection_form = selection_form
        selection_form.addRow("Background", self.background_mode)
        self.background_fields = QWidget()
        selection_form.addRow(self.background_fields)
        from materials_data_studio.ui.analysis_canvas import _disclosure_button
        radiation_toggle = _disclosure_button(tr("Radiation"))
        selection_form.addRow(radiation_toggle)
        selection_form.addRow(self.radiation)
        selection_form.addRow("Cu Kα2 / Kα1 intensity", self.alpha2_ratio)
        advanced_toggle = _disclosure_button(tr("Advanced"))
        selection_form.addRow(advanced_toggle)
        selection_form.addRow("Grouping factor", self.grouping_factor)
        selection_form.addRow("Le Bail cycles", self.le_bail_cycles)
        selection_form.addRow("Weighting", self.weighting)
        selection_form.addRow("Robust loss", self.loss)
        for toggle, fields in (
            (radiation_toggle, (self.radiation, self.alpha2_ratio)),
            (advanced_toggle, (self.grouping_factor, self.le_bail_cycles, self.weighting, self.loss)),
        ):
            for field in fields:
                selection_form.setRowVisible(field, False)
                toggle.toggled.connect(lambda show, control=field: selection_form.setRowVisible(control, show))

        def captions(*_):
            radiation_toggle.setText(f"{tr('Radiation')} · {self.radiation.currentText()}")
            advanced_toggle.setText(f"{tr('Advanced')} · {self.le_bail_cycles.value()}")

        self.radiation.currentIndexChanged.connect(captions)
        self.le_bail_cycles.valueChanged.connect(captions)
        captions()
        panel_layout.addWidget(selection)
        panel_layout.addStretch()

        compact_forms(panel)
        ui.compact(selection_form)
        panel_scroll = ui.inspector(panel, FitSettingsScrollArea)
        self.phase_combo.setMinimumContentsLength(8)
        self.phase_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.fit_summary = ui.summary()
        fit_page = ui.footer(panel_scroll, self.fit_summary, self.run_button)

        self.settings_scroll = panel_scroll
        plots = QSplitter(Qt.Orientation.Vertical)
        plots.setProperty("diffractionResults", True)
        plot_card = QWidget()
        plot_card.setProperty("panelSurface", True)
        plots_layout = QVBoxLayout(plot_card)
        plots_layout.addWidget(self.progress_label)
        plots_layout.addWidget(interactive_surface(self.main_plot), 3)
        plots_layout.addWidget(self.residual_plot, 1)
        results = QTabWidget()
        results.setProperty("flatTabs", True)
        results.setProperty("sidebarPanel", True)
        results.addTab(self.parameter_table, "Parameters")
        results.addTab(self.reflection_table, "Reflection Groups")
        log = QWidget()
        log_layout = QVBoxLayout(log)
        log_layout.addWidget(self.status, 1)
        log_layout.addWidget(self.progress_details, 1)
        results.addTab(log, "Fit log")
        chart = QWidget()
        chart_layout = QVBoxLayout(chart)
        chart_layout.setContentsMargins(0, 0, 0, 0)
        chart_layout.setSpacing(0)
        focus = QAction("Focus plot", self)
        focus.setCheckable(True)
        self.plot_header = DiffractionPlotHeader(self.main_plot, focus)
        chart_layout.addWidget(self.plot_header)
        chart_layout.addWidget(plot_card, 1)
        plots.addWidget(chart)
        self.results_drawer = ResultsDrawer(results, plots)
        self.results_drawer.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.progress_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.results_drawer.header.addWidget(self.apply_button)
        self._results_drawer_chosen = False
        self.results_drawer.toggle.clicked.connect(self._remember_results_drawer)
        plots.addWidget(self.results_drawer)
        plots.setStretchFactor(0, 1)
        plots.setChildrenCollapsible(False)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.steps = fit_page
        self.steps.setProperty("sidebarPanel", True)
        background_page = QWidget()
        dataset_layout = QFormLayout(background_page)
        dataset_layout.setContentsMargins(0, 0, 0, 0)
        dataset_layout.addRow(ui.heading("Experimental dataset"))
        dataset_layout.addRow(self.dataset_combo)
        background_layout = QFormLayout(self.background_fields)
        self.arpls_smoothness = self._spin(1, 1e12, 1e5, 0)
        self.arpls_ratio = self._spin(.000001, .99, .01, 6)
        self.arpls_iterations = QSpinBox()
        self.arpls_iterations.setRange(1, 10000)
        self.arpls_iterations.setValue(50)
        background_layout.addRow("Smoothness λ", self.arpls_smoothness)
        self.smooth_slider = ui.log_slider(self.arpls_smoothness)
        background_layout.addRow(self.smooth_slider)
        background_layout.addRow("Convergence ratio", self.arpls_ratio)
        background_layout.addRow("Maximum iterations", self.arpls_iterations)
        self.background_mode.currentIndexChanged.connect(self._background_controls)
        self.background_mode.currentIndexChanged.connect(self._model_options_changed)
        for field in (self.arpls_smoothness, self.arpls_ratio, self.arpls_iterations):
            field.valueChanged.connect(self._model_options_changed)
        self._background_controls()
        self.background_status = QLabel("")
        self.background_status.setWordWrap(True)
        self.background_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        dataset_layout.addRow(self.background_status)
        compact_forms(background_page)
        ui.compact(background_layout)
        ui.compact(dataset_layout)
        background_layout.setContentsMargins(8, 8, 8, 8)
        background_page.setProperty("sidebarPanel", True)
        panel_layout.insertWidget(0, background_page)
        # Let fields use the form width even when a long dataset name or a
        # spin box's maximum value makes its preferred width unusually large.
        for form in (background_page, panel):
            for kind in (QComboBox, QAbstractSpinBox, QLineEdit):
                for field in form.findChildren(kind):
                    field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        results.setCurrentWidget(self.parameter_table)
        self.results_drawer.toggle.setChecked(True)
        self._compact_results = False
        splitter.addWidget(self.steps)
        focus.toggled.connect(self.steps.setHidden)
        splitter.addWidget(plots)
        self._initial_panel_width = 320
        splitter.setSizes([self._initial_panel_width, 920])
        splitter.setStretchFactor(1, 1)
        splitter.setChildrenCollapsible(False)
        self.splitter = splitter

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(toolbar)
        layout.addWidget(splitter, 1)
        self.setCentralWidget(central)

    def showEvent(self, event):
        super().showEvent(event)
        if self._initial_panel_width is not None:
            # Resolve the actual available width after Qt lays out the window.
            available = self.splitter.width() - self.splitter.handleWidth()
            width = min(self._initial_panel_width, max(260, available // 3))
            self.splitter.setSizes([width, max(1, available - width)])
            self._initial_panel_width = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "_compact_results"):
            return
        compact = self.height() < 620
        if compact != self._compact_results:
            self._compact_results = compact
            if not self._results_drawer_chosen:
                self.results_drawer.toggle.setChecked(not compact)

    def _remember_results_drawer(self) -> None:
        self._results_drawer_chosen = True

    def _radiation_changed(self) -> None:
        from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
        name = self.radiation.currentData()
        self._result = None
        self._set_result_actions(False)
        value = WAVELENGTH_PRESETS_A.get(name)
        if value is not None and "wavelength" in self._parameter_rows:
            parameters = self._current_table_parameters()
            parameters["wavelength"].value = value
            self._rebuild_parameters(parameters)
        self._range_options_changed()

    def _fit_background(self, observed):
        if self.engine.value() or self.background_mode.currentData() != "arpls":
            return np.zeros_like(observed)
        from ..background import arpls_background
        key = (self.arpls_smoothness.value(), self.arpls_ratio.value(), self.arpls_iterations.value())
        cached = getattr(self, "_arpls_cache", None)
        if cached is None or cached[0] != key or not np.array_equal(cached[1], observed):
            baseline = arpls_background(observed, smoothness=key[0], convergence_ratio=key[1], max_iterations=key[2])
            self._arpls_cache = (key, observed.copy(), baseline)
        return self._arpls_cache[2]

    def _background_controls(self):
        native = not self.engine.value()
        self.selection_form.setRowVisible(self.background_mode, native)
        self.background_fields.setVisible(native and self.background_mode.currentData() == "arpls")

    def _populate_datasets(self) -> None:
        self.dataset_combo.blockSignals(True)
        self.dataset_combo.clear()
        for dataset in self.compatible_datasets(self.state):
            wavelength = float(dataset.metadata.get("wavelength_a", 1.540598))
            self.dataset_combo.addItem(
                f"{dataset.display_name} — {wavelength:.6g} Å — "
                f"{len(dataset.array('x'))} points",
                dataset.dataset_id,
            )
        self.dataset_combo.blockSignals(False)

    def _populate_phases(self) -> None:
        self.phase_combo.blockSignals(True)
        self.phase_combo.clear()
        if self.models:
            self.phase_combo.addItem(" + ".join(m["name"] for m in self.models), self.models[0]["id"])
        for phase in self.phase_datasets(self.state):
            self.phase_combo.addItem(phase.display_name, phase.dataset_id)
        if self._phase_pool and not self.models:
            self.phase_combo.setCurrentIndex(-1)
        self.phase_combo.blockSignals(False)
        self._sync_phases()

    def _sync_method(self, *_):
        for index, button in enumerate(self.methods):
            button.setChecked(index == self.intensity_mode.currentIndex())
            button.setEnabled(self.intensity_mode.isEnabled())

    def _sync_phases(self):
        from PySide6.QtCore import QSignalBlocker
        from PySide6.QtGui import QColor

        from ..inspectors import phase_color
        if self.models and not self._phase_pool:
            self._phase_pool = self.models.copy()
        active = {model["id"] for model in self.models}
        with QSignalBlocker(self.phase_list):
            self.phase_list.clear()
            for i, model in enumerate(self._phase_pool):
                entry = QListWidgetItem(f"{i+1:02}  {model['name']}", self.phase_list)
                entry.setForeground(QColor(phase_color(i)))
                entry.setToolTip(model["name"])
                entry.setCheckState(Qt.CheckState.Checked if model["id"] in active else Qt.CheckState.Unchecked)
        self.phase_list.setVisible(bool(self._phase_pool))
        self.phase_enabled.setVisible(not self._phase_pool)
        self._sync_method()
        self._update_ready()

    def _update_ready(self):
        ready = bool(self._dataset() and self._phase() and self.phase_enabled.isChecked())
        self.fit_summary.setText((tr("Ready") if ready else tr("Select a dataset and phase")) +
                                 f"  ·  {tr('Phases')} {len(self.models) or int(ready)}")
        if not self._fit_worker:
            self.run_button.setEnabled(ready)

    def _phase_checked(self, item):
        from PySide6.QtCore import QSignalBlocker
        enabled = [model for i, model in enumerate(self._phase_pool)
                   if self.phase_list.item(i).checkState() == Qt.CheckState.Checked]
        if not self._confirm_clear_result():
            QTimer.singleShot(0, self, self._sync_phases)
            return
        self.models = enabled
        self.engine.options.pop("phase_seeds", None)
        self._area_refine.clear()
        with QSignalBlocker(self.phase_enabled):
            self.phase_enabled.setChecked(bool(enabled))
        self.phase_combo.blockSignals(True)
        if self.phase_combo.count() and self.phase_combo.currentData() in {m["id"] for m in self._phase_pool}:
            self.phase_combo.removeItem(0)
        if enabled:
            self.phase_combo.insertItem(0, " + ".join(m["name"] for m in enabled), enabled[0]["id"])
        self.phase_combo.setCurrentIndex(0 if enabled else -1)
        self.phase_combo.blockSignals(False)
        self._update_ready()
        if enabled:
            self._rebuild_parameters({})
        else:
            self._fill_parameter_table({})
            self._fill_reflection_table([])
        self._refresh_plots()

    def _append_exclusion(self, low, high):
        low, high = max(self.fit_min.value(), low), min(self.fit_max.value(), high)
        if high > low:
            self.exclusions.setText(", ".join(filter(None, (self.exclusions.text().strip(), f"{low:.10f}-{high:.10f}"))))

    def _remove_range(self, remaining):
        previous = self.exclusions.text()
        self.exclusions.setText(", ".join(f"{a}-{b}" for a, b in remaining))
        self._previous_ranges = previous
        self.restore_range.show()

    def _exclusion_chips(self):
        self.restore_range.hide()
        while self.chips.count():
            child = self.chips.takeAt(0)
            if child and (widget := child.widget()):
                widget.deleteLater()
        try:
            ranges = self._excluded_ranges()
        except ValueError as exc:
            input_error(self.exclusions, str(exc), hint=self.exclusion_hint, example="2θ (°)  12.5-13, 25-26")
            self.exclusion_bar.hide()
            return
        input_error(self.exclusions, hint=self.exclusion_hint)
        self.exclusion_bar.setVisible(bool(ranges))
        for i, (lo, hi) in enumerate(ranges):
            chip = range_chip(f"{lo:g}° – {hi:g}°")
            chip.clicked.connect(lambda checked=False, index=i: self._remove_range(
                ranges[:index] + ranges[index + 1:]))
            self.chips.addWidget(chip)

    def _initialize_selection(self) -> None:
        enabled = self.dataset_combo.count() > 0 and self.phase_combo.count() > 0
        self._update_ready()
        if enabled:
            self._set_full_range(refresh=False)
            self._rebuild_parameters()
            self._refresh_plots()
        else:
            self.status.setPlainText(
                "Peak fitting requires one angle-dispersive experimental XRD "
                "dataset and a phase with a starting cell."
            )

    def _dataset_changed(self) -> None:
        self.run_button.setEnabled(bool(self._dataset() and self._phase()))
        if self._restoring:
            return
        dataset = self._dataset()
        if dataset is not None:
            self.radiation.setCurrentText(str(dataset.metadata.get("radiation", "Cu Kα1")))
        if not self._confirm_clear_result():
            return
        self._set_full_range(refresh=False)
        self._rebuild_parameters()
        self._refresh_plots()

    def _restore_revision(self):
        if not self._history or self._fit_worker:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Restore…"))
        layout = QVBoxLayout(dialog)
        table = QTableWidget(len(self._history), 3)
        table.setAccessibleName(tr("Select fit history"))
        table.setHorizontalHeaderLabels([tr("Experimental dataset"), tr("Le Bail engine"), "Rwp"])
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setColumnWidth(0, 280)
        layout.addWidget(table)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        valid = set()
        for i, item in enumerate(self._history):
            options = item.get("gsas")
            result = item.get("last_result") or {}
            stats = result.get("statistics") or {}
            value = stats.get("r_wp")
            label = item.get("dataset_name") or tr("Missing dataset")
            engine = options.get("backend", "GSAS-II") if options else "MDS"
            available = self.dataset_combo.findData(item.get("selected_dataset_id")) >= 0
            if (available and stats and isinstance(value, (float, int))
                    and (item.get("models") or self.phase_combo.findData(item.get("selected_phase_id")) >= 0)):
                valid.add(i)
            score = f"{value:.2%}" if isinstance(value, (float, int)) and np.isfinite(value) else "—"
            for j, text in enumerate((label, engine, score)):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                if i not in valid:
                    cell.setFlags(Qt.ItemFlag.NoItemFlags)
                    cell.setToolTip(tr("Unavailable"))
                table.setItem(i, j, cell)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(bool(valid))
        if valid:
            table.selectRow(max(valid))
        table.cellDoubleClicked.connect(lambda i, j: dialog.accept() if i in valid else None)
        dialog.resize(600, 310)
        table.setFocus()
        if dialog.exec() and table.currentRow() in valid:
            self.restore_state(self._history[table.currentRow()])
            if self._result:
                self.status.setPlainText(self._result.statistics.message)
                self.results_drawer.summary.setText(f"Rwp {self._result.statistics.r_wp:.2%}")

    def _edit_phases(self):
        from ..le_bail_phases import edit_phases
        models = edit_phases(self, self._phase_pool, self.phase_datasets(self.state), self._phase())
        if models is None:
            return
        self.engine.options.pop("phase_seeds",None)
        inactive = {m["id"] for m in self._phase_pool} - {m["id"] for m in self.models}
        self._phase_pool = models.copy()
        self.models = [model for model in models if model["id"] not in inactive]
        self.phase_enabled.setChecked(bool(self.models) or not models)
        self._populate_phases()
        self._result=None
        self._set_result_actions(False)
        self._area_refine.clear()
        self.intensity_mode.setCurrentIndex(self.intensity_mode.findData("independent"))
        self.intensity_mode.setEnabled(not self.models and not self.engine.value())
        self._rebuild_parameters({})
        if self._phase() is None:
            self._fill_parameter_table({})
            self._refresh_plots()
        self._initialize_selection()

    def _phase_changed(self) -> None:
        if self._restoring:
            return
        if not self._confirm_clear_result():
            return
        if self._phase_pool and (not self.models or self.phase_combo.currentData()!=self.models[0]["id"]):
            self._phase_pool = []
            self.phase_enabled.setChecked(True)
            key=self.phase_combo.currentData()
            self.models=[]
            self._populate_phases()
            self.phase_combo.blockSignals(True)
            self.phase_combo.setCurrentIndex(self.phase_combo.findData(key))
            self.phase_combo.blockSignals(False)
        self.intensity_mode.setEnabled(not self.models and not self.engine.value())
        self._rebuild_parameters({})
        self._refresh_plots()

    def _engine_options(self):
        return self.engine.value()

    def _engine_changed(self) -> None:
        self._background_controls()
        external = bool(self.engine.value())
        for control in (self.intensity_mode, self.grouping_factor, self.loss):
            control.setEnabled(not external)
        self.intensity_mode.setEnabled(not self.models and not external)
        if external and not self._restoring:
            self.intensity_mode.setCurrentIndex(self.intensity_mode.findData("independent"))
        self._sync_method()
        self.reflection_table.setHorizontalHeaderItem(9, QTableWidgetItem("Fobs²" if self.engine.engine.currentIndex()==1 else tr("Fit area")))
        for column in (0, 4, 6, 8):
            self.reflection_table.setColumnHidden(column, external)
        for column in (4, 5):
            self.parameter_table.setColumnHidden(column, external)
        self._model_options_changed()

    def _model_options_changed(self) -> None:
        if self._restoring:
            return
        self._result = None
        self._set_result_actions(False)
        self._rebuild_parameters()
        self._refresh_plots()

    def _range_options_changed(self) -> None:
        """Refresh parameters, reflection rows, and plots after range edits."""
        if self._restoring or self._updating_range:
            return
        try:
            self._excluded_ranges()
        except ValueError:
            return
        self._result = None
        self._set_result_actions(False)
        self._rebuild_parameters()
        self._refresh_plots()

    def _confirm_clear_result(self) -> bool:
        if self._result is None:
            return True
        response = QMessageBox.question(
            self,
            "Clear Incompatible Fit",
            "Changing the selected dataset or phase clears the current fit result. Continue?",
        )
        if response != QMessageBox.StandardButton.Yes:
            return False
        self._result = None
        self._set_result_actions(False)
        return True

    def _current_table_parameters(self) -> dict[str, FitParameter]:
        values = {}
        for name, row in self._parameter_rows.items():
            checkbox = self.parameter_table.cellWidget(row, 0)
            current_item = self.parameter_table.item(row, 2)
            lower_item = self.parameter_table.item(row, 4)
            upper_item = self.parameter_table.item(row, 5)
            unit_item = self.parameter_table.item(row, 6)
            status_item = self.parameter_table.item(row, 7)
            assert current_item is not None
            assert lower_item is not None
            assert upper_item is not None
            assert unit_item is not None
            assert status_item is not None
            values[name] = FitParameter(
                name,
                float(current_item.text()),
                float(lower_item.text()),
                float(upper_item.text()),
                unit_item.text(),
                (
                    self._area_refine.get(
                        int(name.removeprefix("area_")), True
                    )
                    if name.startswith("area_")
                    else isinstance(checkbox, QCheckBox) and checkbox.isChecked()
                ),
                status_item.text(),
                self._parameter_errors.get(name),
            )
        return values

    def _fill_parameter_table(
        self, parameters: dict[str, FitParameter]
    ) -> None:
        self._updating_parameters = True
        self.parameter_table.blockSignals(True)
        try:
            self.parameter_table.clearContents()
            self.parameter_table.setRowCount(len(parameters))
            self._parameter_rows.clear()
            self._parameter_errors.clear()
            for row, (name, parameter) in enumerate(parameters.items()):
                self._parameter_rows[name] = row
                self._parameter_errors[name] = parameter.standard_error
                if name.startswith("area_"):
                    group_id = int(name.removeprefix("area_"))
                    self._area_refine[group_id] = parameter.refine
                    refine_item = QTableWidgetItem("Reflection Groups")
                    refine_item.setToolTip(
                        "Choose area refinement in the Reflection Groups table."
                    )
                    refine_item.setFlags(
                        refine_item.flags() & ~Qt.ItemFlag.ItemIsEditable
                    )
                    self.parameter_table.setItem(row, 0, refine_item)
                else:
                    checkbox = QCheckBox()
                    checkbox.setChecked(parameter.refine)
                    if self.engine.value():
                        checkbox.setEnabled(name.split(".")[-1] not in ("eA","Lam2") and not (name=="wavelength" and self.radiation.currentData()=="Cu Kα1/2"))
                        checkbox.toggled.connect(lambda active, key=name: self._refine_external(key, active))
                    checkbox.toggled.connect(self._parameter_checkbox_changed)
                    self.parameter_table.setCellWidget(row, 0, checkbox)
                label = (
                    f"Group {name.removeprefix('area_')} area"
                    if name.startswith("area_")
                    else f"Background c{name.removeprefix('background_')}"
                    if name.startswith("background_")
                    else _PARAMETER_LABELS.get(name, name)
                )
                name_item = QTableWidgetItem(label)
                name_item.setToolTip(label)
                name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.parameter_table.setItem(row, 1, name_item)
                error = (
                    "—"
                    if parameter.standard_error is None
                    else f"{parameter.standard_error:.6g}"
                )
                for column, value in (
                    (2, str(float(parameter.value))),
                    (3, error),
                    (4, str(float(parameter.lower))),
                    (5, str(float(parameter.upper))),
                    (6, parameter.unit),
                    (7, parameter.status),
                ):
                    item = QTableWidgetItem(value)
                    item.setToolTip(value)
                    if column in {2, 3, 4, 5}:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    derived = name not in {"a", "b", "c", "alpha", "beta", "gamma", "zero_shift", "wavelength"}
                    fixed_wave = name == "wavelength" and self.radiation.currentData() == "Cu Kα1/2"
                    if column in {3, 6, 7} or (self.engine.engine.currentIndex() and (derived or fixed_wave)):
                        item.setFlags(
                            item.flags() & ~Qt.ItemFlag.ItemIsEditable
                        )
                    self.parameter_table.setItem(row, column, item)
        finally:
            self.parameter_table.blockSignals(False)
            self._updating_parameters = False

    def _parameter_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating_parameters or item.column() not in {2, 4, 5}:
            return
        name = next(
            (
                parameter_name
                for parameter_name, row in self._parameter_rows.items()
                if row == item.row()
            ),
            None,
        )
        if name is not None:
            self._parameter_errors[name] = None
            error_item = self.parameter_table.item(item.row(), 3)
            if error_item is not None:
                error_item.setText("—")
        self._parameters_modified()

    def _refine_external(self, key, active):
        from ..gsas import expanded_flags, refinement_key
        flag=refinement_key(key)
        flags=expanded_flags(self.engine.options["refine"])
        (flags.add if active else flags.discard)(flag)
        self.engine.options["refine"]=sorted(flags)
        for name,row in self._parameter_rows.items():
            check=self.parameter_table.cellWidget(row,0)
            if isinstance(check,QCheckBox) and refinement_key(name)==flag:
                check.blockSignals(True)
                check.setChecked(active)
                check.blockSignals(False)

    def _parameter_checkbox_changed(self) -> None:
        if not self._updating_parameters:
            self._parameters_modified()

    def _parameters_modified(self) -> None:
        self._stale_fit = self._stale_fit or self._result is not None
        self._result = None
        self._set_result_actions(False)
        for name, row in self._parameter_rows.items():
            self._parameter_errors[name] = None
            error_item = self.parameter_table.item(row, 3)
            if error_item is not None and error_item.text() != "—":
                error_item.setText("—")
        set_feedback(self.progress_label, tr("Fit results are stale" if self._stale_fit else "Not fitted"), "warning" if self._stale_fit else "information")
        self._invalidate_preview()
        self._preview_timer.start()

    def _run_or_stop_fit(self) -> None:
        if self._fit_worker is not None:
            self._request_stop()
        else:
            self._run_fit()

    @property
    def _result(self) -> PeakFitResult | None:
        return self._current_result

    @_result.setter
    def _result(self, value):
        if value is not self._snapshot_owner:
            self._snapshot_owner = self._result_snapshot = None
        self._current_result = value

    def _job_inputs(self):
        from copy import deepcopy
        from functools import partial

        from .reflections import reflections_from_metadata

        config = self._configuration(defer=True)
        config.models = deepcopy(config.models)
        config.gsas = deepcopy(config.gsas)
        build = None
        if config.gsas:
            from ..gsas import check_installation
            check_installation(config.gsas)
        else:
            if config.models:
                from ..le_bail_phases import reflections
                build = partial(reflections, config.models, config.parameters["wavelength"].value, config.fit_range[1])
            else:
                phase = self._phase()
                if phase is None:
                    raise ValueError("Select a phase.")
                metadata = phase.metadata
                build = partial(
                    reflections_from_metadata, phase_id=phase.dataset_id, phase_name=phase.display_name,
                    labels=list(metadata.get("stick_hkl_labels", [])),
                    positions=list(metadata.get("stick_two_theta_deg", [])),
                    d_spacings=list(metadata.get("stick_d_spacing_a", [])),
                    intensities=list(metadata.get("stick_intensity", [])),
                )
        baseline = None
        if self.sequence_apply is None and not config.gsas and self.background_mode.currentData() == "arpls":
            key = (self.arpls_smoothness.value(), self.arpls_ratio.value(), self.arpls_iterations.value())
            cached = getattr(self, "_arpls_cache", None)
            if cached is not None and cached[0] == key and np.array_equal(cached[1], config.y):
                config.current_background = cached[2]
            else:
                baseline = key
        return config, build, baseline

    def _confirm_fit(self, request):
        warnings, ready, approved = request
        try:
            if not self._fit_cancel_event or self._fit_cancel_event.is_set():
                return
            if QMessageBox.question(self, "Parameter Correlation Warning",
                                        "\n\n".join(warnings) + "\n\nProceed with the fit?") == QMessageBox.StandardButton.Yes:
                approved.set()
        finally:
            ready.set()

    def _run_fit(self) -> None:
        if self._fit_worker is not None:
            return
        self._invalidate_preview()
        self._preview_timer.stop()
        self.progress_details.clear()
        self._started = monotonic()
        self._fit_progress(-1, "Preparing refinement…")
        try:
            inputs = self._job_inputs()
            self._pending_fit_state = self.serialize_state()
        except Exception as exc:
            self._fit_error(str(exc), "")
            return
        self._set_fitting(True)
        self.status.setPlainText("Le Bail fitting in a background worker…")
        self._elapsed_timer.start()
        cancel_event = Event()
        worker = Worker(_solve, inputs, cancel_event, self.confirm_fit.emit)
        worker.kwargs["emit"] = worker.signals.progress.emit
        worker.signals.progress.connect(self._fit_progress)
        worker.signals.result.connect(self._accept_fit)
        worker.signals.error.connect(self._fit_error)
        worker.signals.finished.connect(self._worker_finished)
        self._fit_cancel_event = cancel_event
        self._fit_worker = worker
        QThreadPool.globalInstance().start(worker)

    def _worker_finished(self):
        self._elapsed_timer.stop()
        self._set_fitting(False)

    def _accept_fit(self, output):
        if self._fit_cancel_event and self._fit_cancel_event.is_set():
            self._fit_error("Fit cancelled by user.", "")
            return
        result, snapshot, cache = output
        if cache:
            self._arpls_cache = cache
        self._snapshot_owner, self._result_snapshot = result, snapshot
        self._fit_finished(result)

    def _show_elapsed(self):
        if self._fit_cancel_event and self._fit_cancel_event.is_set():
            return
        set_feedback(self.progress_label, f"{self._stage} · {int(monotonic() - self._started)} s")

    def _request_stop(self) -> None:
        if self._fit_cancel_event is None:
            return
        self._fit_cancel_event.set()
        self.run_button.setText("Stopping…")
        self.run_button.setEnabled(False)
        self.progress_label.setText("Stopping after the current calculation…")

    def _fit_progress(self, percent: int, detail: str) -> None:
        if self._fit_cancel_event and self._fit_cancel_event.is_set():
            return
        self.progress_bar.setRange(0, 0 if percent < 0 else 100)
        if percent >= 0:
            self.progress_bar.setValue(percent)
        self.fit_summary.setText(tr("Running"))
        self._stage = next(line for line in reversed(detail.splitlines()) if not line.startswith(" "))
        self.progress_label.setToolTip(self._stage)
        set_feedback(self.progress_label, self._stage)
        self.progress_details.appendPlainText(detail)
        self.results_drawer.summary.setText(tr("Running"))

    def _fit_finished(self, result: object) -> None:
        if not isinstance(result, PeakFitResult):
            self._fit_error("The fitting worker returned an invalid result.", "")
            return
        self._result = result
        self._stale_fit = False
        if self._pending_fit_state is not None:
            self._undo_fit_state = self._pending_fit_state
            self.undo_fit_button.setEnabled(True)
        self._pending_fit_state = None
        if self.engine.value():
            from ..gsas import seed
            self.engine.options = seed(self.engine.options, result.parameters)
            if ratio := result.parameters.get("I(L2)/I(L1)"):
                self.alpha2_ratio.blockSignals(True)
                self.alpha2_ratio.setValue(ratio.value)
                self.alpha2_ratio.blockSignals(False)
        self._rebuild_parameters(result.parameters)
        snapshot=self.serialize_state()
        snapshot["dataset_name"]=self.dataset_combo.currentText().split(" — ")[0]
        self._history.append(snapshot)
        self._history = self._history[-12:]
        self.history_button.setEnabled(True)
        self._refresh_plots()
        self._set_result_actions(True)
        statistics = result.statistics
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)
        if statistics.success:
            caption = tr("Completed {count} Le Bail cycles").format(count=statistics.cycles)
            if self.engine.value():
                caption = tr("Converged · {count} cycles").format(count=statistics.cycles) if statistics.cycles else tr("Converged")
            set_feedback(self.progress_label, caption, "success")
        else:
            set_feedback(self.progress_label, "Fit finished without convergence", "warning")
        state = tr("Converged") if statistics.success else tr("Review required")
        if any("correlation" in warning.lower() for warning in result.warnings):
            state += " · " + tr("Check correlations in Fit log")
        self.results_drawer.summary.setText(f"{state} · Rwp {statistics.r_wp:.2%}")
        self._describe_result(result)
        self.state.modified = True

    def _fit_error(self, message: str, traceback_text: str) -> None:
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self._stale_fit = False
        self._pending_fit_state = None
        if message == "Fit cancelled by user.":
            self.results_drawer.summary.setText(tr("Cancelled"))
            self.status.setPlainText(message)
            set_feedback(self.progress_label, "Stopped by user", "warning")
            self.progress_details.appendPlainText("Fit stopped by user.")
            return
        LOGGER.error("Peak fitting failed: %s\n%s", message, traceback_text)
        set_feedback(self.progress_label, "Fit failed", "error")
        self.results_drawer.summary.setText(tr("Failed"))
        self.status.setPlainText(f"Fit failed: {message}")
        show_error(self, "Peak Fitting Error", message)

    def _set_fitting(self, fitting: bool) -> None:
        self.run_button.setText("Stop Fit" if fitting else "Run Fit")
        button_role(self.run_button, "stop" if fitting else "primary", action="stop" if fitting else "run")
        self.run_button.setEnabled(True)
        self.undo_fit_button.setEnabled(
            not fitting and self._undo_fit_state is not None
        )
        self.reset_button.setEnabled(not fitting)
        self.draw_button.setChecked(False)
        self.phase_list.setEnabled(not fitting and self.sequence_apply is None)
        self.settings_scroll.setEnabled(not fitting)
        self.engine.setEnabled(not fitting)
        self.history_button.setEnabled(not fitting and bool(self._history))
        self.phase_edit.setEnabled(not fitting and self.sequence_apply is None)
        self.parameter_table.setEnabled(not fitting)
        self.le_bail_cycles.setEnabled(not fitting)
        self.dataset_combo.setEnabled(not fitting and self.sequence_apply is None)
        self.phase_combo.setEnabled(not fitting and self.sequence_apply is None)
        self.radiation.setEnabled(not fitting)
        self.alpha2_ratio.setEnabled(not fitting)
        if not fitting:
            self._fit_worker = None
            self._fit_cancel_event = None
            self._sync_method()
            self._update_ready()

    def _undo_last_fit(self) -> None:
        if self._fit_worker is not None or self._undo_fit_state is None:
            return
        state = self._undo_fit_state
        self._undo_fit_state = None
        self.undo_fit_button.setEnabled(False)
        self._result = None
        self._set_result_actions(False)
        self.reflection_table.setRowCount(0)
        self.restore_state(state)
        self.progress_bar.setValue(0)
        self.progress_label.setText("Restored pre-fit state")
        self.progress_details.clear()
        self.status.setPlainText(
            "Restored the complete workspace state from immediately before "
            "the last completed fit."
        )

    def _set_result_actions(self, enabled: bool) -> None:
        self.apply_button.setEnabled(enabled and (not self.models or self.sequence_apply is not None))
        self.save_button.setEnabled(enabled)
        self.figure_button.setEnabled(enabled)
        if not enabled:
            self.results_drawer.summary.setText(tr("Previous result needs review") if self._stale_fit else tr("No fit result"))
        elif self._result is not None:
            statistics = self._result.statistics
            state = tr("Converged") if statistics.success else tr("Review required")
            self.results_drawer.summary.setText(f"{state} · Rwp {statistics.r_wp:.2%}")

    def _range_spin_changed(self) -> None:
        if not self._updating_range:
            self._range_options_changed()

    def _range_region_changed(self, region: pg.LinearRegionItem) -> None:
        if self._updating_range:
            return
        selected_range = np.asarray(region.getRegion(), dtype=float).reshape(-1)
        lower, upper = selected_range[0], selected_range[1]
        self._updating_range = True
        self.fit_min.setValue(float(lower))
        self.fit_max.setValue(float(upper))
        self._updating_range = False
        self._range_options_changed()

    def _invalidate_preview(self):
        self._preview_generation += 1
        self._preview_pending = False
        if self._preview_active is not None:
            self._preview_active.set()

    def _preview_done(self, output):
        generation, pattern, cache = output
        if generation != self._preview_generation:
            return
        if cache:
            self._arpls_cache = cache
        self._refresh_plots(prepared=pattern)

    def _preview_finished(self):
        self._preview_active = None
        if self._preview_pending:
            self._preview_pending = False
            self._refresh_plots()

    def _refresh_plots(self, *, prepared=None) -> None:
        if self._restoring:
            return
        self._sync_method()
        self._update_ready()
        self._preview_timer.stop()
        dataset = self._dataset()
        if dataset is None:
            return
        try:
            x, observed = self._experimental_arrays(dataset)
            exclusions = self._excluded_ranges()
        except Exception:
            return
        if prepared is None:
            self._invalidate_preview()
            expensive = (len(x) >= 10000 or self.models
                         or (self.background_mode.currentData() == "arpls" and self.arpls_iterations.value() > 100)
                         or len(getattr(self._phase(), "metadata", {}).get("stick_two_theta_deg", [])) >= 100)
            if expensive and self._result is None and not self.engine.value() and self._fit_worker is None:
                if self._preview_active is not None:
                    self._preview_pending = True
                    return
                try:
                    inputs = self._job_inputs()
                except Exception:
                    prepared = np.zeros_like(observed), np.zeros_like(observed), []
                else:
                    self._preview_active = Event()
                    worker = Worker(_preview_job, inputs, self._preview_active, self._preview_generation)
                    worker.signals.result.connect(self._preview_done)
                    worker.signals.finished.connect(self._preview_finished)
                    QThreadPool.globalInstance().start(worker)
                    return
        main_spec, residual_spec, groups = self._fit_preview(x, observed, preview_pattern, prepared=prepared)
        residual_spec.y_label = tr("Residual")
        self._fill_reflection_table(self._result or groups)
        from materials_data_studio.modules.xrd.peak_fitting.preview import render_fit

        render_fit(self.main_plot, self.residual_plot, main_spec, residual_spec, groups,
                   (self.fit_min.value(), self.fit_max.value()), exclusions, self._range_region_changed, phase_order=[m["id"] for m in self._phase_pool])
        self.residual_plot.setToolTip(tr("Residual = observed − calculated intensity"))
        cast(Any, self.main_plot.getPlotItem()).addItem(self.reflection_hover, ignoreBounds=True)
        self.reflection_hover.hide()
        self.apply_theme(self._theme)

    def _fill_reflection_table(
        self, source: PeakFitResult | list[Any]
    ) -> None:
        """Show every currently eligible CIF reflection group and its area control."""
        groups = source.groups if isinstance(source, PeakFitResult) else source
        self._updating_reflections = True
        try:
            self.reflection_table.setRowCount(len(groups))
            independent = str(self.intensity_mode.currentData()) == "independent"
            for row, group in enumerate(groups):
                parameter = (
                    source.parameters.get(f"area_{group.group_id}")
                    if isinstance(source, PeakFitResult)
                    else None
                )
                if parameter is not None:
                    self._area_refine[group.group_id] = parameter.refine
                checkbox = QCheckBox()
                checkbox.setChecked(
                    self._area_refine.get(group.group_id, True) and independent
                )
                checkbox.setEnabled(independent and not self.engine.value())
                if not independent:
                    checkbox.setToolTip(
                        "Area refinement is controlled by Phase scale in CIF "
                        "intensity-ratio mode."
                    )
                checkbox.toggled.connect(
                    lambda checked, group_id=group.group_id: (
                        self._reflection_area_refine_changed(group_id, checked)
                    )
                )
                self.reflection_table.setCellWidget(row, 0, checkbox)
                values = self._reflection_values(group)
                for column, value in enumerate(values, start=1):
                    self.reflection_table.setItem(
                        row, column, QTableWidgetItem(value)
                    )
        finally:
            self._updating_reflections = False

    def _reflection_area_refine_changed(
        self, group_id: int, checked: bool
    ) -> None:
        if self._updating_reflections:
            return
        self._area_refine[group_id] = checked
        self._parameters_modified()

    def _show_reflection_hover(self, position) -> None:  # type: ignore[no-untyped-def]
        plot_item = self.main_plot.getPlotItem()
        if plot_item is None or not plot_item.sceneBoundingRect().contains(position):
            self.reflection_hover.hide()
            return
        view_box = plot_item.getViewBox()
        cursor = view_box.mapSceneToView(position)
        peak = self._reflection_at(cursor.x(), 12 * abs(view_box.viewPixelSize()[0]))
        if peak is None:
            self.reflection_hover.hide()
            return
        peak_x, text = peak
        self.reflection_hover.setColor(
            "#E5E7EB" if self._theme == "dark" else "#172033"
        )
        self.reflection_hover.setText(text)
        self.reflection_hover.setPos(peak_x, float(cursor.y()))
        self.reflection_hover.show()

    def _reset_initial(self) -> None:
        response = QMessageBox.question(
            self,
            "Reset Peak Fit?",
            "Reset the fit range, exclusions, model options, parameters, and "
            "current fit result to their initial values?",
        )
        if response != QMessageBox.StandardButton.Yes:
            return
        self._pending_fit_state = None
        self.undo_fit_button.setEnabled(False)
        self._set_result_actions(False)
        self.background_mode.setCurrentIndex(self.background_mode.findData("current"))
        if self.engine.value():
            self.engine.switch(self.engine.engine.currentIndex())
        self._reset_fit_inputs()

    def _send_sequence_template(self) -> None:
        if self.sequence_template is None or self._fit_worker is not None:
            return
        try:
            settings = self._configuration()
        except ValueError as exc:
            self.background_status.setText(str(exc))
            return
        result = self._result if self._result is not None and self._result.statistics.success else None
        if result is not None:
            seed = tr("Use fitted parameters as reference")
            selected, confirmed = QInputDialog.getItem(self, tr("Use as Sequential Template…"), tr("Reference values"),
                                                       [seed, tr("Use the current settings")], editable=False)
            if not confirmed:
                return
            if selected != seed:
                result = None
        self.sequence_template(settings, result, (self.arpls_smoothness.value(), self.arpls_ratio.value(), self.arpls_iterations.value()))

    def open_sequence_input(self, dataset_id, phase_id, options, result, apply) -> None:
        self.sequence_apply = apply
        self._history.clear()
        self._undo_fit_state = None
        self.undo_fit_button.setEnabled(False)
        self.history_button.setEnabled(False)
        from ..sequential_actions import pattern_parameters, pattern_settings
        self.restore_state(pattern_settings(dataset_id, phase_id, options, result))
        self.arpls_smoothness.setValue(options.smoothness)
        self.arpls_ratio.setValue(options.background_ratio)
        self.arpls_iterations.setValue(options.background_iterations)
        self.apply_button.setText("Apply to Sequence")
        self.dataset_combo.setEnabled(False)
        self.phase_combo.setEnabled(False)
        self.phase_edit.setEnabled(False)
        if result is not None:
            self.sequence_background = result.background
            if options.gsas:
                from ..sequential import BACKGROUNDS
                dataset = self._dataset()
                self.sequence_background = None
                if dataset and options.background == BACKGROUNDS[1]:
                    self.sequence_background = dataset.processed_data.get("background")
                elif dataset and options.background == BACKGROUNDS[0]:
                    from ..background import arpls_background
                    self.sequence_background = arpls_background(dataset.array("intensity"), smoothness=options.smoothness,
                        convergence_ratio=options.background_ratio, max_iterations=options.background_iterations)
            self.run_button.setEnabled(True)
        else:
            self._rebuild_parameters(pattern_parameters(self._initial_parameters(), options))
        self._refresh_plots()

    def _apply_result(self) -> None:
        if self._result is None:
            return
        if self.sequence_apply is not None:
            try:
                applied = self.sequence_apply(self._result, self._configuration())
            except ValueError as exc:
                self.status.appendPlainText(str(exc))
                return
            self.status.appendPlainText("Applied to the sequence." if applied else "The sequence or source changed. Reopen this pattern from the sequence.")
            return
        dialog = ApplyPeakFitDialog(self)
        if self.engine.value():
            for key in ("profile", "scale", "shifts"):
                dialog.options[key].setChecked(False)
                dialog.options[key].setEnabled(False)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.apply_callback(
            str(self.phase_combo.currentData()), self._result, dialog.selected()
        )
        self.status.appendPlainText(
            "\nSelected fitted values were applied to the in-memory simulation. "
            "Use Save CIF As for a permanent structure file."
        )

    def _save_fit_data(self) -> None:
        if self._result is None:
            return
        name, _selected = QFileDialog.getSaveFileName(
            self,
            "Save Peak Fit Data",
            "xrd_peak_fit.csv",
            "CSV (*.csv);;TSV (*.tsv);;DAT (*.dat);;Igor ITX (*.itx)",
        )
        if not name:
            return
        path = Path(name)
        companions = [
            path.with_name(f"{path.stem}_parameters{path.suffix}"),
            path.with_name(f"{path.stem}_reflections{path.suffix}"),
            path.with_name(f"{path.stem}_analysis_log.txt"),
        ]
        existing = [candidate.name for candidate in companions if candidate.exists()]
        if existing:
            response = QMessageBox.question(
                self,
                "Overwrite Fit Files",
                "The following companion files exist:\n"
                + "\n".join(existing)
                + "\n\nOverwrite them?",
            )
            if response != QMessageBox.StandardButton.Yes:
                return
        context = self._analysis_context()
        metadata = [
            "XRD Peak Fitting",
            f"Source dataset: {context['source_dataset']}",
            f"Source CIF: {context['source_cif']}",
            "Residual definition: observed - calculated",
        ]
        try:
            export_fit_data(path, self._result, metadata=metadata)
            export_analysis_log(companions[-1], self._result, context=context)
            self.status.appendPlainText(f"\nSaved fit data to {path}.")
        except Exception as exc:
            show_error(self, "Peak Fit Export", str(exc))

    def _export_figure(self) -> None:
        if self._result is None:
            return
        name, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export Peak Fit Figure",
            "xrd_peak_fit.png",
            FIGURE_FILE_FILTERS,
        )
        if not name:
            return
        path = resolve_figure_export_path(name, selected_filter)
        try:
            export_fit_figure(path, self._result)
            self.status.appendPlainText(f"\nExported figure to {path}.")
        except Exception as exc:
            show_error(self, "Peak Fit Figure Export", str(exc))

    def serialize_state(self) -> dict[str, Any]:
        saved = super().serialize_state()
        saved.update(background_mode=self.background_mode.currentData(),
                     arpls=[self.arpls_smoothness.value(), self.arpls_ratio.value(), self.arpls_iterations.value()])
        saved["splitter_sizes"] = saved["splitter_sizes"][::-1]  # Plot width first in sessions.
        return saved

    def restore_state(self, state: dict[str, Any]) -> None:
        """Restore compatible optional state while leaving the main session usable."""
        was_restoring = self._restoring
        was_updating_range = self._updating_range
        self._restoring = True
        try:
            self._result = None
            self._set_result_actions(False)
            self.models = state.get("models", [])
            self._phase_pool = self.models.copy()
            self._area_refine.clear()
            self._populate_phases()
            self.engine.restore(state.get("gsas"))
            self._engine_changed()
            dataset_index = self.dataset_combo.findData(
                state.get("selected_dataset_id")
            )
            phase_index = self.phase_combo.findData(state.get("selected_phase_id"))
            if dataset_index >= 0:
                self.dataset_combo.setCurrentIndex(dataset_index)
            if phase_index >= 0:
                self.phase_combo.setCurrentIndex(phase_index)
            self.phase_enabled.setChecked(bool(state.get("phase_enabled", True)))
            fit_range = state.get("fit_range", [])
            if isinstance(fit_range, list) and len(fit_range) == 2:
                self._updating_range = True
                self.fit_min.setValue(float(fit_range[0]))
                self.fit_max.setValue(float(fit_range[1]))
                self._updating_range = False
            excluded = state.get("excluded_ranges", [])
            self.exclusions.setText(
                ", ".join(f"{item[0]}-{item[1]}" for item in excluded)
            )
            for combo, key in (
                (self.intensity_mode, "intensity_mode"),
                (self.background_mode, "background_mode"),
                (self.weighting, "weighting"),
                (self.loss, "loss"),
            ):
                index = combo.findData(state.get(key))
                if index >= 0:
                    combo.setCurrentIndex(index)
            self.grouping_factor.setValue(
                float(state.get("grouping_factor", 0.5))
            )
            self.le_bail_cycles.setValue(
                int(state.get("le_bail_cycles", 20))
            )
            for field, value in zip((self.arpls_smoothness, self.arpls_ratio, self.arpls_iterations), state.get("arpls", []), strict=False):
                field.setValue(value)
            self._background_controls()
            self.background_order.setValue(int(state.get("background_order", 2)))
            dataset = self._dataset()
            default_radiation = dataset.metadata.get("radiation", "Cu Kα1") if dataset else "Cu Kα1"
            self.radiation.setCurrentText(state.get("radiation", default_radiation))
            self.alpha2_ratio.setValue(float(state.get("alpha2_ratio", .5)))
            stored_parameters = {
                name: FitParameter(**value)
                for name, value in dict(state.get("parameters", {})).items()
            }
            self._area_refine.clear()
            self._rebuild_parameters(stored_parameters)
            sizes = state.get("splitter_sizes")
            if isinstance(sizes, list) and len(sizes) == 2:
                plot, panel = map(int, sizes)
                # Older desktops wrote panel first. There is no layout version,
                # so discard ambiguous, plot-starving sizes on restore only.
                if panel >= plot or min(panel, plot) <= 0:
                    panel, plot = 320, 920
                if self._initial_panel_width is not None:
                    self._initial_panel_width = panel
                self.splitter.setSizes([panel, plot])
            stored_result = state.get("last_result")
            if isinstance(stored_result, dict):
                self._result = result_from_state(stored_result)
                self._rebuild_parameters(self._result.parameters)
                self._snapshot_owner = self._result
                self._result_snapshot = result_revision(self._result)
                self._set_result_actions(True)
        except Exception as exc:
            LOGGER.warning("Ignoring incompatible peak-fitting session state: %s", exc)
            self.status.setPlainText(
                "Saved peak-fitting state was incompatible and was ignored. "
                "The rest of the session remains available."
            )
        finally:
            self._restoring = was_restoring
            self._updating_range = was_updating_range
            if not was_restoring:
                self.run_button.setEnabled(bool(self._dataset() and self._phase()))
                self._refresh_plots()

    def apply_theme(self, theme: str) -> None:
        """Update both fit plots to the application light/dark theme."""
        from ..inspectors import style_panels
        self._theme = theme if theme in {"light", "dark"} else "light"
        if getattr(self, "_panel_theme", None) != self._theme:
            self._panel_theme = self._theme
            style_panels(self, self._theme)
        from materials_data_studio.modules.xrd.peak_fitting.preview import apply_fit_theme

        apply_fit_theme(self.main_plot, self.residual_plot, self._theme)

    def refresh_sources(self) -> None:
        """Refresh source selectors while preserving compatible UUID selections."""
        dataset_id = self.dataset_combo.currentData()
        phase_id = self.phase_combo.currentData()
        self._populate_datasets()
        self._populate_phases()
        dataset_index = self.dataset_combo.findData(dataset_id)
        phase_index = self.phase_combo.findData(phase_id)
        if dataset_index >= 0:
            self.dataset_combo.setCurrentIndex(dataset_index)
        if phase_index >= 0:
            self.phase_combo.setCurrentIndex(phase_index)
        self._initialize_selection()

    def closeEvent(self, event) -> None:
        self._invalidate_preview()
        self._preview_timer.stop()
        if self._fit_worker is not None:
            self._request_stop()
        self.run_button.setEnabled(bool(self._dataset() and self._phase()))
        super().closeEvent(event)
