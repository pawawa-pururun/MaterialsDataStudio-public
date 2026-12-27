"""Non-modal XRD phase-search workflow using existing cancellable task services."""
from __future__ import annotations

import copy
import json
import math
from contextlib import suppress
from pathlib import Path
from threading import Event
from typing import Any, cast

import numpy as np
from PySide6.QtCore import QItemSelectionModel, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QAction, QColor, QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.exceptions import InvalidAxisConversionError
from materials_data_studio.core.logging_config import user_data_directory
from materials_data_studio.core.models import Dataset, ModuleType, PlotStyle
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.modules.xrd.phase_forms import SearchForm, fill_peaks, fill_table, table
from materials_data_studio.modules.xrd.phase_models import Candidate
from materials_data_studio.modules.xrd.phase_overlays import (
    above_peaks,
    annotation_dataset,
    peak_owners,
    phase_key,
    phase_label,
    prepare_annotation_parent,
    reflections,
)
from materials_data_studio.modules.xrd.phase_plot import CandidateCheckFilter, StickScaleFilter
from materials_data_studio.modules.xrd.phase_reference import (
    ReferenceSearchEngine,
)
from materials_data_studio.modules.xrd.phase_search import (
    PhaseSearchService,
    experimental_data,
    experimental_signature,
    stick_segments,
)
from materials_data_studio.modules.xrd.phase_store import PhaseStore
from materials_data_studio.modules.xrd.qualx_database import ReferenceDatabaseManager
from materials_data_studio.modules.xrd.reference_dialog import ReferenceDatabaseDialog
from materials_data_studio.modules.xrd.search_workflow import SearchWorkflow
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.plotting.pyqtgraph_backend import (
    apply_plot_theme,
    create_plot_widget,
    interactive_surface,
    render_plot,
    update_rendered_plot_data,
)
from materials_data_studio.ui.action_layout import (
    ActionBar,
    action_row,
    button_role,
    compact_action,
    search_button,
)
from materials_data_studio.ui.controls import segments
from materials_data_studio.ui.dialogs import show_error
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.localization import StatusLabel, tr
from materials_data_studio.ui.tasks import run_task


class PhaseSearchWindow(QDialog, SearchWorkflow):
    progress = Signal(str)

    def __setattr__(self, name: str, value: Any) -> None:
        if name in {"results", "analysis", "matched_peaks", "engine_metrics", "search_conditions"}:
            from materials_data_studio.core.immutable_json import freeze
            value = freeze(value)
        super().__setattr__(name, value)

    def __init__(self, state: ProjectState, parent: QWidget, *, saved_state: dict[str, Any] | None = None, store: PhaseStore | None = None, refresh_callback=lambda: None, selected_dataset_id: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("XRD Phase Search–Match")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMinMaxButtonsHint)
        self.resize(1400, 900)
        self.state, self.refresh_callback = state, refresh_callback
        self.service = PhaseSearchService(store or PhaseStore(user_data_directory() / "phase_search"))
        self.engine = ReferenceSearchEngine(self.service)
        self.reference_manager = ReferenceDatabaseManager(self.service.store)
        self.engine_metrics: dict[str, Any] = {}
        self.peaks: list[dict[str, Any]] = []
        self.candidates: list[Candidate] = []
        self.results: list[dict[str, Any]] = []
        self._checked_phases: set[str] = set()
        self._selecting_phases = False
        self._preview_cache: tuple[Any, ...] | None = None
        self._closed_view: tuple[Any, ...] | None = None
        self.matched_peaks: list[dict[str, Any]] = []
        self.matched_signature = ""
        self.analysis: dict[str, Any] = {}
        self.stick_scale = .6
        self.display_candidates: list[Candidate] = []
        self._preferred_dataset = selected_dataset_id
        self.search_conditions: dict[str, Any] = {}
        self.stop = Event()
        self._busy = False
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self.preview)
        self._step1_ready = False
        self._restoring = True
        self.dataset_combo = QComboBox()
        self.form = SearchForm(1.540598)
        from . import inspectors as ui
        self.tabs = QTabWidget()
        self.tabs.setProperty("flatTabs", True)
        self.tabs.setProperty("sidebarPanel", True)
        self.tabs.setUsesScrollButtons(True)
        self.peak_table = table(["Use", "2θ (deg)", "Intensity", "Width (deg)", "Origin"])
        peak_page = QWidget()
        peak_layout = QVBoxLayout(peak_page)
        self.detect_button = self._button("Detect peaks", self.detect)
        button_role(self.detect_button, "primary", action="run")
        self.fit_button = self._button("Use fitted peaks", self.use_fitted)
        self.detection_stop_button = self._button("Stop", self.cancel)
        button_role(self.detection_stop_button, "secondary")
        policy = self.detection_stop_button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.detection_stop_button.setSizePolicy(policy)
        peak_note = QLabel("Checked peaks are used for matching. Unchecked peaks remain visible.")
        peak_note.setWordWrap(True)
        peak_layout.addWidget(ui.heading("Observed peaks"))
        peak_layout.addWidget(peak_note)
        peak_layout.addWidget(self.form.observation)
        detect_row = ActionBar([[self.detect_button, self.detection_stop_button]])
        detect_row.setMinimumHeight(32)
        self.detect_row = detect_row
        peak_layout.addWidget(self.fit_button)
        peak_layout.addWidget(self.peak_table)
        self.tabs.addTab(self._scroll(peak_page), "Step 1 · Observed peaks")
        search_page = QWidget()
        search_layout = QVBoxLayout(search_page)
        search_layout.addWidget(ui.heading("Search scope"))
        search_layout.addWidget(self._scroll(self.form), 1)
        self.tabs.addTab(search_page, "Step 2 · Search settings")
        library_page = QWidget()
        library_layout = QVBoxLayout(library_page)
        library_note = QLabel("Registered CIFs are local snapshots. Originals are never changed or uploaded.")
        library_note.setWordWrap(True)
        library_layout.addWidget(library_note)
        self.library_search = QLineEdit()
        self.library_search.setPlaceholderText("Filter local CIFs…")
        self.library_search.setClearButtonEnabled(True)
        self.library_search.textChanged.connect(self._filter_library)
        library_layout.addWidget(action_row([
            self._button("Register CIF files…", self.register_files),
            self._button("Register CIF folder…", self.register_folder),
            search_button(self.library_search, "Search local library"),
        ]))
        library_layout.addWidget(self.library_search)
        self.library_table = table(["Filename", "Formula", "Space group", "Identity"])
        self.library_table.setMinimumWidth(124)
        library_layout.addWidget(self.library_table)
        remove = self._button("Remove selected", self.remove_local)
        button_role(remove, "delete")
        library_layout.addWidget(remove)
        self.tabs.addTab(library_page, "Databases")
        left = QWidget()
        left.setProperty("sidebarPanel", True)
        left.setProperty("xrdInspector", True)
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(ui.heading("Search settings"))
        left_layout.addWidget(self.dataset_combo)
        self.database_button = self._button("Reference Databases…", self.manage_reference_databases)
        library_layout.insertWidget(0, self.database_button)
        self.tabs.tabBar().hide()
        self.switch, self.pages = segments(("1 · Peaks", "2 · Search"), self.tabs.setCurrentIndex)
        left_layout.addWidget(self.switch)
        self.search_summary = ui.summary()
        left_layout.addWidget(self.search_summary)
        left_layout.addWidget(self.tabs, 1)
        self.manage = QPushButton(tr("Manage databases…"))
        self.manage.clicked.connect(lambda: self.tabs.setCurrentIndex(2))
        left_layout.addWidget(self.manage)
        self.search_button = self._button("Search candidates", self.search)
        button_role(self.search_button, "primary", action="search")
        self.cancel_button = self._button("Stop", self.cancel)
        button_role(self.cancel_button, "secondary")
        self.cancel_button.setEnabled(False)
        self.search_row = ActionBar([[self.search_button, self.cancel_button]])
        left_layout.addWidget(self.detect_row)
        search_layout.addWidget(self.search_row)
        self.tabs.currentChanged.connect(self._page)
        self._page(0)
        self.candidate_table = table(["Rank", "Formula", "Source", "ID", "Space group", "MDS Match Score", "Matched", "Peak coverage", "Lattice (Å; deg)", "Source rank", "Possible group", "Hull (eV/atom)", "Cell scale", "DB version"])
        self.candidate_table.horizontalHeader().setSortIndicator(0, Qt.SortOrder.AscendingOrder)
        header = self.candidate_table.horizontalHeader()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._columns)
        for column in range(self.candidate_table.columnCount()):
            self.candidate_table.setColumnHidden(column, column not in (0, 1, 2, 5, 6))
        self.candidate_table.setSortingEnabled(True)
        self.candidate_table.setMinimumHeight(104)
        self.candidate_table.setAlternatingRowColors(True)
        self.candidate_table.horizontalHeader().setResizeContentsPrecision(80)
        self.candidate_table.itemChanged.connect(self._candidate_checked)
        self.candidate_check_filter = CandidateCheckFilter(self.candidate_table)
        self.candidate_table.viewport().installEventFilter(self.candidate_check_filter)
        self.plot = create_plot_widget(analysis_legend=True)
        self.scale_filter = StickScaleFilter(self.plot)
        self.plot.viewport().installEventFilter(self.scale_filter)
        self.scale_filter.scaled.connect(self.scale_sticks)
        self.details = QPlainTextEdit(self)
        self.details.setReadOnly(True)
        self.details.hide()
        from materials_data_studio.ui.analysis_canvas import DiffractionPlotHeader, ResultsDrawer

        center = QWidget()
        center.setProperty("panelSurface", True)
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(0)
        focus = QAction("Focus plot", self)
        focus.setCheckable(True)
        self.plot_header = DiffractionPlotHeader(self.plot, focus)
        center_layout.addWidget(self.plot_header)
        previews = QSplitter(Qt.Orientation.Vertical)
        previews.setProperty("diffractionResults", True)
        previews.setChildrenCollapsible(False)
        previews.addWidget(interactive_surface(self.plot))
        self.candidate_drawer = ResultsDrawer(self.candidate_table, previews)
        self._candidate_drawer_chosen = False
        self.candidate_drawer.toggle.clicked.connect(self._remember_candidate_drawer)
        previews.addWidget(self.candidate_drawer)
        previews.setStretchFactor(0, 1)
        center_layout.addWidget(previews, 1)
        right = QWidget()
        right.setProperty("sidebarPanel", True)
        right_layout = QVBoxLayout(right)
        right_layout.addWidget(ui.heading("Selected candidate"))
        self.candidate_info = QLabel()
        self.candidate_info.setTextFormat(Qt.TextFormat.PlainText)
        self.candidate_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.candidate_info.setProperty("mdsLiteralData", True)
        self.candidate_info.setWordWrap(True)
        self.candidate_info.setMinimumWidth(0)
        self.candidate_info.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.formula = ui.heading("")
        self.formula.setStyleSheet("font-weight:600")
        self.formula.setProperty("mdsLiteralData", True)
        right_layout.addWidget(self.formula)
        right_layout.addWidget(self.candidate_info)
        self.add_button = self._button("Add calculated pattern to XRD", self.add_overlay)
        self.markers_button = self._button("Add matched markers to XRD", lambda: self.add_annotations("matched"))
        self.ticks_button = self._button("Add phase ticks to XRD", lambda: self.add_annotations("ticks"))
        self.url_button = self._button("Open source", self.open_source)
        self.cif_button = self._button("View CIF / structure", self.view_cif)
        button_role(self.add_button, "primary")
        self.match_text = ui.summary()
        right_layout.addWidget(self.match_text)
        self.match_bar = QProgressBar()
        self.match_bar.setFixedHeight(8)
        self.match_bar.setTextVisible(False)
        self.match_bar.hide()
        right_layout.addWidget(self.match_bar)
        self.score_details = self._button("Score details…", self._show_score_details)
        right_layout.addWidget(self.score_details)
        self.cell_heading = ui.heading("Lattice")
        right_layout.addWidget(self.cell_heading)
        self.lattice = ui.summary()
        right_layout.addWidget(self.lattice)
        right_layout.addWidget(self.cif_button)
        right_layout.addWidget(self.url_button)
        right_layout.addWidget(ui.heading("Add to XRD"))
        for button, caption in ((self.markers_button, "Add matched markers"), (self.ticks_button, "Add phase ticks"),
                                (self.add_button, "Add calculated pattern")):
            button.setToolTip(button.text())
            button.setText(tr(caption))
        right_layout.addWidget(self.markers_button)
        right_layout.addWidget(self.ticks_button)
        score_note = QLabel("Score is a search ranking. Ctrl + wheel changes calculated-stick intensity.")
        score_note.setWordWrap(True)
        right_layout.addWidget(score_note)
        right_layout.addStretch(1)
        self.status = StatusLabel("Step 1: confirm radiation and detect observed peaks. Step 2: set chemical filters and search. Results are saved in the MDS session.")
        self.status.setWordWrap(True)
        from materials_data_studio.ui.workspace_layout import (
            WorkspaceSplitter,
            install_workspace,
            panel_button,
        )
        split = WorkspaceSplitter()
        split.setMinimumWidth(420)
        from PySide6.QtWidgets import QAbstractSpinBox, QFormLayout
        for layout in left.findChildren(QFormLayout):
            ui.compact(layout)
            layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for control in [*left.findChildren(QComboBox), *left.findChildren(QAbstractSpinBox)]:
            control.setMinimumWidth(0)
            control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for label in left.findChildren(QLabel):
            label.setWordWrap(True)
        for layout in left.findChildren(QFormLayout):
            layout.setContentsMargins(2, 3, 2, 3)
        for layout in (peak_layout, search_layout, library_layout):
            layout.setContentsMargins(4, 5, 4, 5)
        left.setMinimumWidth(268)
        split.addWidget(left)
        split.addWidget(center)
        review = ui.inspector(right)
        split.addWidget(ui.footer(review, self.add_button))
        layout = QVBoxLayout(self)
        install_workspace(layout, split, "phase_search", canvas_controls=False)
        self.splitter = split
        if split.expanded_sizes == [232, 850, 308]:
            split.expanded_sizes = [320, 800, 320]
        header_layout = self.plot_header.layout()
        if header_layout:
            for action in split.panel_actions:
                header_layout.addWidget(panel_button(action))
        focus.toggled.connect(split.focus_action.setChecked)
        split.focus_action.toggled.connect(focus.setChecked)
        split.update_panels()
        layout.addWidget(self.status)
        self.progress.connect(self._progress, Qt.ConnectionType.QueuedConnection)
        self.dataset_combo.currentIndexChanged.connect(self.dataset_changed)
        self.peak_table.itemChanged.connect(self.peak_changed)
        self.candidate_table.itemSelectionChanged.connect(self._candidate_selection_changed)
        self.candidate_table.currentCellChanged.connect(lambda *_: self._summarize_candidate(self.current_results()))
        for key, field in self.form.numeric.items():
            field.valueChanged.connect(self.refilter if key == "min_score" else self.settings_changed)
        self.form.radiation.currentTextChanged.connect(self.settings_changed)
        for field in self.form.fields.values():
            field.editingFinished.connect(self.changed)
        self.form.source.currentIndexChanged.connect(self.changed)
        self.form.source.currentTextChanged.connect(self.form.source.setToolTip)
        self.form.source.setToolTip(self.form.source.currentText())
        self.form.mp_scale.valueChanged.connect(self.changed)
        self.form.crystal_system.currentIndexChanged.connect(self.changed)
        self._detecting = False
        self._search_cache = dict((saved_state or {}).get("other_searches", {}))
        self.refresh_sources()
        self.refresh_library()
        self.restore(saved_state or {})
        self._active_id = self.dataset_combo.currentData()
        self._restoring = False
        self._buttons()

        from materials_data_studio.ui.theme import current_theme
        self.apply_theme(current_theme())
        self.preview()

    def _columns(self, position):
        header = self.candidate_table.horizontalHeader()
        menu = QMenu(self)
        for i in range(1, self.candidate_table.columnCount()):
            title = self.candidate_table.horizontalHeaderItem(i)
            if title is None:
                continue
            action = menu.addAction(title.text())
            action.setCheckable(True)
            action.setChecked(not self.candidate_table.isColumnHidden(i))
            action.toggled.connect(lambda visible, column=i: self.candidate_table.setColumnHidden(column, not visible))
        menu.exec(header.mapToGlobal(position))
        menu.deleteLater()

    def _page(self, index):
        self.detect_row.setVisible(index == 0)
        self.search_row.setVisible(index == 1)
        self.manage.setVisible(index != 2)
        for i, button in enumerate(self.pages):
            button.setAutoExclusive(False)
            button.setChecked(i == index)
            button.setAutoExclusive(True)
        self._summary()

    def _summary(self):
        count = sum(p.get("included", True) for p in self.peaks)
        info = " · ".join(v.text() for v in self.form.fields.values() if v.text())
        tolerance = self.form.numeric["tolerance"].value()
        scope = f"{self.form.source.currentText()}  ±{tolerance:g}°"
        self.search_summary.setText(f"{tr('Observed peaks')}  {count}\n{scope}" + (f"\n{info[:55]}" if info else ""))
        self.search_summary.setToolTip(info)

    def _remember_candidate_drawer(self) -> None:
        self._candidate_drawer_chosen = True

    def _show_score_details(self) -> None:
        from materials_data_studio.ui.action_layout import show_details

        show_details(self, self.details.toPlainText())

    def _summarize_candidate(self, current: bool) -> None:
        candidate = self.selected_candidate()
        result = self.selected_result()
        self.match_bar.hide()
        self.formula.clear()
        self.match_text.clear()
        self.cell_heading.hide()
        self.lattice.clear()
        if candidate is None or result is None or not current:
            self.candidate_info.setText(tr("Select a current candidate to inspect its match.") if current else tr("No current search results."))
            return
        match = result["match"]
        total = sum(p.get("included", True) for p in self.peaks)
        matched = len({pair["observed"] for pair in match["assignments"]})
        if total:
            self.match_bar.setRange(0, total)
            self.match_bar.setValue(matched)
            self.match_text.setText(f"{tr('Matched peaks')}   {matched} / {total}")
            self.match_bar.show()
        self.cell_heading.setVisible(bool(candidate.lattice))
        self.formula.setText(candidate.formula)
        self.lattice.setText("  ·  ".join(f"{name} {value:.6g}" for name, value in
                                         zip(("a", "b", "c", "α", "β", "γ"), candidate.lattice, strict=False)))
        rank = self.candidate_table.item(self.candidate_table.currentRow(), 0)
        coverage = match["components"].get("observed_coverage")
        self.candidate_info.setText("\n".join((
            f"{tr('Rank')}  {rank.text() if rank else '—'} / {len(self.results)}",
            f"{tr('Space group')}  {candidate.space_group or '—'}",
            f"{tr('MDS Match Score')}  {match['score']:.2f}",
            f"{tr('Peak coverage')}  " + (f"{coverage:.1%}" if coverage is not None else "—"),
            f"{tr('Source')}  {candidate.source} · {candidate.identity[:20]}",
        )))
        self.candidate_info.setToolTip(candidate.identity)

    def apply_theme(self, theme: str) -> None:
        from .inspectors import style_panels
        style_panels(self, theme)
        self._theme = theme
        apply_plot_theme(self.plot, theme)
        self.queue_preview()

    @staticmethod
    def _button(label, callback) -> QPushButton:
        button = QPushButton(label)
        icon = {
            "Register CIF files…": "import", "Register CIF folder…": "folder",
        }.get(label)
        if icon:
            compact_action(button, icon)
        button.clicked.connect(callback)
        return button

    @staticmethod
    def _scroll(widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def refresh_sources(self) -> None:
        current = self._preferred_dataset or self.dataset_combo.currentData()
        self._preferred_dataset = None
        self.dataset_combo.blockSignals(True)
        self.dataset_combo.clear()
        for dataset in self.state.datasets:
            if dataset.module_type == ModuleType.XRD and not dataset.metadata.get("is_simulated_phase") and not dataset.metadata.get("phase_annotation") and not dataset.metadata.get("fit_model"):
                self.dataset_combo.addItem(dataset.display_name, dataset.dataset_id)
        found = self.dataset_combo.findData(current)
        if found >= 0:
            self.dataset_combo.setCurrentIndex(found)
        self.dataset_combo.blockSignals(False)

    def serialize_state(self):
        return {**super().serialize_state(), "other_searches": dict(self._search_cache)}

    def dataset_changed(self) -> None:
        if self._restoring:
            return
        previous = self._active_id
        self._active_id = self.dataset_combo.currentData()
        if previous and previous != self._active_id and self.matched_signature:
            snapshot = super().serialize_state()
            snapshot["dataset_id"] = previous
            snapshot["source_hash"] = next((d.source_hash for d in self.state.datasets if d.dataset_id == previous), "")
            self._search_cache[previous] = snapshot
        self.cancel()
        self.begin_workflow()
        self.matched_signature = ""
        self.matched_peaks = []
        if saved := self._search_cache.pop(self._active_id, None):
            self._restoring = True
            try:
                self.restore(saved)
            finally:
                self._restoring = False
            if self.current_results():
                self._step1_ready = True
                self._buttons()
                self.tabs.setCurrentIndex(1)
                return
        self.peaks, self.results, self.matched_peaks = [], [], []
        self._checked_phases.clear()
        self._preview_cache = None
        self._closed_view = None
        self.analysis = {}
        try:
            wavelength = float(self.dataset().metadata.get("wavelength_a", 1.540598))
            self.form.numeric["wavelength"].setValue(wavelength)
            self.use_measured_range()
        except StopIteration:
            pass
        fill_peaks(self.peak_table, self.peaks)
        self._candidate_rows()
        self.queue_preview()
        self.changed()

    def changed(self) -> None:
        if not self._restoring:
            self.state.modified = True
        self._buttons()

    def _measured_range(self, dataset: Dataset, wavelength: float) -> tuple[float, float]:
        x, _y = experimental_data(dataset, wavelength, subtract_background=False)
        finite = x[np.isfinite(x)]
        if not finite.size:
            raise ValueError(tr("No finite measured 2θ range is available."))
        return float(finite.min()), float(finite.max())

    def _editable_range(self, measured: tuple[float, float]) -> tuple[float, float]:
        lower_field, upper_field = self.form.numeric["lower"], self.form.numeric["upper"]
        lower_scale, upper_scale = 10 ** lower_field.decimals(), 10 ** upper_field.decimals()
        # Round toward the inside so the spin boxes do not extend past the scan.
        lower = max(lower_field.minimum(), math.ceil(measured[0] * lower_scale - 1e-9) / lower_scale)
        upper = min(upper_field.maximum(), math.floor(measured[1] * upper_scale + 1e-9) / upper_scale)
        if lower >= upper or lower > lower_field.maximum() or upper < upper_field.minimum():
            raise ValueError(tr("No usable measured 2θ interval is available."))
        return lower, upper

    def settings_changed(self) -> None:
        if not self._restoring:
            if self._step1_ready and not self.detection_current():
                self.begin_workflow()
            self.changed()
            self.queue_preview()

    def _buttons(self, signature: str | None = None) -> None:
        result = self.selected_result()
        current = self._step1_ready and not self._busy and self.current_results(signature)
        ready = current and bool(self.selected_results())
        self.score_details.setEnabled(current and result is not None)
        self.add_button.setEnabled(ready)
        self.markers_button.setEnabled(ready)
        self.ticks_button.setEnabled(ready)
        self.cif_button.setEnabled(not self._busy and result is not None)
        selected = self.selected_candidate()
        self.url_button.setEnabled(not self._busy and selected is not None and selected.source in {"COD", "Materials Project"})
        self.tabs.setTabEnabled(1, self._step1_ready)
        self.pages[1].setEnabled(self._step1_ready)
        self.switch.setEnabled(not self._busy)
        self.manage.setEnabled(not self._busy)
        self._summary()
        self.search_button.setEnabled(not self._busy and self._step1_ready and any(p.get("included", True) for p in self.peaks))
        self.detection_stop_button.setEnabled(self._busy and self._detecting and not self.stop.is_set())
        self.database_button.setEnabled(not self._busy)

    def manage_reference_databases(self) -> None:
        dialog = ReferenceDatabaseDialog(self.reference_manager, self)
        dialog.exec()
        self.changed()

    def begin_workflow(self) -> None:
        """Invalidate actions until peak detection or restoration succeeds."""
        self._step1_ready = False
        self.tabs.setCurrentIndex(0)
        self.tabs.setTabEnabled(1, False)
        self.pages[1].setEnabled(False)
        message = "Step 1: run Detect peaks or Use fitted peaks before opening Step 2."
        if any(r.get("database", {}).get("source", "").startswith("QualX COD") for r in self.results):
            info = self.reference_manager.configuration()
            if not info or not Path(info["path"]).is_file():
                message += " Saved reference results remain visible; their database is unavailable for a new search."
        self.status.setText(message)
        self._buttons()

    def _auto_detect(self):
        if self.isVisible() and not self._busy and not self._step1_ready and self.dataset_combo.currentData():
            self.detect()

    def showEvent(self, event) -> None:
        if not event.spontaneous() and not self._busy and self.dataset_combo.currentData():
            if self.current_results() or (self.matched_signature and self.matched_peaks == self.peaks
                    and not self.results and self.peaks and self.detection_current()):
                self._step1_ready = True
                self._buttons()
                self.tabs.setCurrentIndex(1)
                if self.display_candidates and not self.selected_results():
                    self.candidate_table.selectRow(0)
            else:
                self.begin_workflow()
                QTimer.singleShot(0, self, self._auto_detect)
        self.preview()
        if self._closed_view and self._preview_cache and self._closed_view[0] == self._preview_cache[0][0]:
            _signature, ranges, automatic = self._closed_view
            view = self.plot.getViewBox()
            view.setRange(xRange=ranges[0], yRange=ranges[1], padding=0)
            for axis, enabled in zip(("x", "y"), automatic, strict=True):
                view.enableAutoRange(axis, enabled)
        self._closed_view = None
        super().showEvent(event)

    @Slot(str)
    def _progress(self, message: str) -> None:
        self.status.setText(message)

    def _job(self, title, work, accept, *, dataset: Dataset | None = None) -> None:
        if self._busy:
            return
        self._detecting = title == "Background subtraction and peak fitting"
        self._busy = True
        self.stop = Event()
        self.switch.setEnabled(False)
        self.manage.setEnabled(False)
        self.tabs.tabBar().setEnabled(False)
        self.form.setEnabled(False)
        self.form.observation.setEnabled(False)
        self.detect_button.setEnabled(False)
        self.fit_button.setEnabled(False)
        self.dataset_combo.setEnabled(False)
        self.cancel_button.setEnabled(True)
        button_role(self.detection_stop_button if self._detecting else self.cancel_button, "stop")
        self._buttons()
        task = run_task(self, title, lambda: work(self.stop), accept, state=self.state, dataset=dataset, cancelled=self.stop,
                        on_error=lambda message: self.status.setText(message))
        task.finished.connect(self._finished)

    def _finished(self) -> None:
        self._busy = False
        self.tabs.tabBar().setEnabled(True)
        self.form.setEnabled(True)
        self.form.observation.setEnabled(True)
        self.detect_button.setEnabled(True)
        self.fit_button.setEnabled(True)
        self.dataset_combo.setEnabled(True)
        self.cancel_button.setEnabled(False)
        button_role(self.cancel_button, "secondary")
        button_role(self.detection_stop_button, "secondary")
        if self.stop.is_set():
            self.status.setText("Stopped. Previous results were retained; no partial result was applied.")
        self._buttons()

    def cancel(self) -> None:
        self.stop.set()
        self.cancel_button.setEnabled(False)
        self.detection_stop_button.setEnabled(False)

    def closeEvent(self, event) -> None:
        self.cancel()
        self._preview_timer.stop()
        if self._preview_cache:
            view = self.plot.getViewBox()
            self._closed_view = (self._preview_cache[0][0], view.viewRange(), list(view.state["autoRange"]))
        self._preview_cache = None
        self._height_cache = None
        render_plot(self.plot, PlotSpec("2θ (deg)", tr("Relative intensity"), []))
        super().closeEvent(event)

    def _peaks_ready(self, peaks) -> None:
        self.peaks = peaks
        self._step1_ready = any(p.get("included", True) for p in peaks)
        fill_peaks(self.peak_table, peaks)
        self.tabs.setCurrentIndex(0)
        self.status.setText(f"{len(peaks)} fitted reflections after automatic background subtraction. Check peak selection, then go to Step 2 and Search candidates.")
        self.queue_preview()
        self.changed()

    def use_fitted(self) -> None:
        try:
            parent = self.parentWidget()
            saved = cast(Any, parent).peak_fitting_state()
            if saved.get("selected_dataset_id") != self.dataset().dataset_id:
                raise ValueError(tr("No saved fit for this experimental dataset. Use Detect peaks."))
            groups = (saved.get("last_result") or {}).get("groups", [])
            peaks = [{"position": float(g["fitted_two_theta_deg"]), "intensity": float(g["fitted_area"]),
                      "width": float(g["fwhm_deg"]), "included": bool(g.get("enabled", True)), "origin": "fitted"}
                     for g in groups if np.isfinite(g.get("fitted_two_theta_deg", np.nan)) and g.get("fitted_area", 0) > 0]
            if not peaks:
                raise ValueError(tr("No usable fitted groups. Use Detect peaks."))
            self.analysis = {}
            self._peaks_ready(peaks)
        except Exception as exc:
            self.status.setText(str(exc))

    def peak_changed(self, item) -> None:
        if item.column() == 0 and item.row() < len(self.peaks):
            self.peaks[item.row()]["included"] = item.checkState() == Qt.CheckState.Checked
            self.status.setText("Peak selection changed. Search candidates again to update scores.")
            self.queue_preview()
            self.changed()

    def register_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "Register local CIF snapshots", "", "CIF (*.cif)")
        self.register([Path(p) for p in paths])

    def register_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Register folder (top-level CIF files)")
        if folder:
            from itertools import islice
            paths = list(islice((p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() == ".cif"), 1001))
            self.register(paths)

    def refresh_library(self) -> None:
        self.library = self.service.store.library()
        fill_table(self.library_table, [[Path(c.filename).name, c.formula, c.space_group, c.identity[:22]] for c in self.library])
        self._filter_library(self.library_search.text())

    def _filter_library(self, query: str) -> None:
        terms = query.casefold().split()
        for row, candidate in enumerate(self.library):
            fields = " ".join((Path(candidate.filename).name, candidate.formula, candidate.space_group or "", candidate.identity)).casefold()
            hidden = not all(term in fields for term in terms)
            if hidden and self.library_table.selectionModel().isRowSelected(row, self.library_table.rootIndex()):
                model = self.library_table.selectionModel()
                model.select(self.library_table.model().index(row, 0),
                             QItemSelectionModel.SelectionFlag.Deselect | QItemSelectionModel.SelectionFlag.Rows)
            self.library_table.setRowHidden(row, hidden)

    def remove_local(self) -> None:
        indices = {index.row() for index in self.library_table.selectionModel().selectedRows()}
        self.service.store.remove({self.library[i].identity for i in indices})
        self.refresh_library()

    def _request(self):
        dataset, settings = self.dataset(), self.form.settings()
        if not self._step1_ready:
            raise ValueError("Complete Step 1 with Detect peaks or Use fitted peaks before searching.")
        if not any(p.get("included", True) for p in self.peaks):
            raise ValueError("Step 1: detect/select observed peaks before searching.")
        if not self.detection_current():
            raise ValueError("Radiation, input data or detection settings changed. Run Detect peaks again in Step 1.")
        measured = self._measured_range(dataset, settings.wavelength)
        measured_lower, measured_upper = self._editable_range(measured)
        lower, upper = max(settings.lower, measured_lower), min(settings.upper, measured_upper)
        # Accept endpoints rounded to the nearest digit by older sessions.
        lower_tolerance = .5 * 10 ** -self.form.numeric["lower"].decimals() + 1e-9
        upper_tolerance = .5 * 10 ** -self.form.numeric["upper"].decimals() + 1e-9
        if lower >= upper or settings.lower < measured[0] - lower_tolerance or settings.upper > measured[1] + upper_tolerance:
            raise ValueError(tr("Set the calculation range within the measured 2θ range ({lower:g}–{upper:g}°).").format(
                lower=measured_lower, upper=measured_upper))
        if (lower, upper) != (settings.lower, settings.upper):
            self.form.numeric["lower"].setValue(lower)
            self.form.numeric["upper"].setValue(upper)
            settings = self.form.settings()
        return dataset, settings

    def search_mp(self) -> None:
        self.search(materials_project=True)

    def search(self, *, materials_project=False) -> None:
        try:
            dataset, settings = self._request()
            query, source = self.form.query(), self.form.source.currentIndex()
            peaks, conditions = copy.deepcopy(self.peaks), self.form.state()
            signature = experimental_signature(dataset)
            def work(stop):
                return self.engine.search(
                    peaks, query, settings,
                    cod=not materials_project and source in {0, 1},
                    user=not materials_project and source in {0, 3},
                    mp=materials_project or source in {0, 2},
                    mp_scale_limit=conditions["mp_scale_percent"] / 100,
                    candidate_limit=int(conditions["limits"]["candidate_limit"]),
                    result_limit=int(conditions["limits"]["result_limit"]),
                    stop=stop, report=self.progress.emit)
            self._job("Search, calculate and rank phases", work,
                      lambda outcome: self._ranked(outcome, peaks, conditions, signature), dataset=dataset)
        except Exception as exc:
            self.status.setText(str(exc))

    def calculate(self) -> None:
        """Re-evaluate retained candidates without another metadata request."""
        if any(r.get("database") and not r.get("cif") for r in self.results):
            self.search()
            return
        try:
            dataset, settings = self._request()
            selected = copy.deepcopy(self.candidates)
            peaks, conditions = copy.deepcopy(self.peaks), self.form.state()
            signature = experimental_signature(dataset)
            snapshots = {r["candidate"]["content_hash"]: r["cif"] for r in self.results}
            def work(stop):
                results, errors = self.service.calculate(selected, peaks, settings, stop, self.progress.emit, snapshots=snapshots)
                return selected, results, errors
            self._job("Recalculate retained phase matches", work,
                      lambda outcome: self._ranked(outcome, peaks, conditions, signature), dataset=dataset)
        except Exception as exc:
            self.status.setText(str(exc))

    def refilter(self) -> None:
        checked = set(self._checked_phases)
        self._candidate_rows()
        if self.display_candidates:
            self._selecting_phases = True
            try:
                self.candidate_table.clearSelection()
                self._checked_phases = checked
                for row in range(len(self.display_candidates)):
                    result = self._result_for_row(row)
                    if result is not None and phase_key(result) in checked:
                        self.candidate_table.selectionModel().select(self.candidate_table.model().index(row, 0), QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
            finally:
                self._selecting_phases = False
            if not self.selected_results():
                self.candidate_table.selectRow(0)
            else:
                selected = self.candidate_table.selectionModel().selectedRows()
                if selected:
                    self.candidate_table.setCurrentCell(selected[0].row(), 0, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.queue_preview()
        self.changed()

    def scale_sticks(self, factor: float) -> None:
        previous_scale = self.stick_scale
        self.stick_scale = float(np.clip(self.stick_scale * factor, .001, 1000))
        spec = getattr(self.plot, "_materials_plot_spec", None)
        if not self._preview_timer.isActive() and spec is not None and self.current_results() and previous_scale > 0:
            for curve in spec.curves:
                if curve.label.startswith(tr("Calculated sticks")):
                    curve.y = curve.y * (self.stick_scale / previous_scale)
            if not update_rendered_plot_data(self.plot, spec):
                self.preview()
        else:
            self.preview()
        self.changed()

    def _candidate_rows(self) -> None:
        threshold = self.form.numeric["min_score"].value()
        matches = [(i, r) for i, r in enumerate(self.results, 1) if r["match"]["score"] >= threshold and r["match"]["assignments"]]
        self.display_candidates = [Candidate(**r["candidate"]) for _, r in matches]
        rows = []
        for rank, result in matches:
            c = Candidate(**result["candidate"])
            rows.append([rank, c.formula, "MP — DFT-relaxed" if c.source == "Materials Project" else c.source,
                         c.identity if c.source in {"COD", "Materials Project"} else c.identity[:14] + "…", c.space_group,
                         f"{result['match']['score']:.2f}", len(result["match"]["assignments"]), f"{result['match']['components'].get('observed_coverage', 0):.1%}", ", ".join(f"{v:.4g}" for v in c.lattice),
                         result.get("source_rank", ""), result.get("possible_group", ""), "" if result.get("mp_details", {}).get("energy_above_hull") is None else result["mp_details"]["energy_above_hull"], f"{result.get('lattice_scale', 1):.6f}", c.revision])
        self.candidate_table.setSortingEnabled(False)
        fill_table(self.candidate_table, rows)
        self.candidate_drawer.summary.setText(tr("{count} matching candidates").format(count=len(rows)))
        if rows and not self._candidate_drawer_chosen:
            self.candidate_drawer.toggle.setChecked(True)
        self.candidate_table.blockSignals(True)
        try:
            for row, (_, result) in enumerate(matches):
                item = self.candidate_table.item(row, 0)
                assert item is not None
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                for column in (5, 6, 7, 9, 11, 12):
                    cell = self.candidate_table.item(row, column)
                    if cell is not None:
                        alignment = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                        if cell.textAlignment() != alignment:
                            cell.setTextAlignment(alignment)
                identifier = self.candidate_table.item(row, 3)
                if identifier is not None:
                    identifier.setToolTip(self.display_candidates[row].identity)
                item.setCheckState(Qt.CheckState.Checked if phase_key(result) in self._checked_phases else Qt.CheckState.Unchecked)
                item.setForeground(QColor(self.result_color(result)))
        finally:
            self.candidate_table.setSortingEnabled(True)
            self.candidate_table.blockSignals(False)
        self._buttons()

    def _candidate_checked(self, item) -> None:
        if item.column() != 0 or self._selecting_phases:
            return
        result = self._result_for_row(item.row())
        if result is None:
            return
        self._selecting_phases = True
        try:
            key = phase_key(result)
            checked = item.checkState() == Qt.CheckState.Checked
            self._checked_phases.discard(key)
            if checked:
                self._checked_phases.add(key)
            flags = QItemSelectionModel.SelectionFlag.Rows | (QItemSelectionModel.SelectionFlag.Select if checked else QItemSelectionModel.SelectionFlag.Deselect)
            self.candidate_table.selectionModel().select(self.candidate_table.model().index(item.row(), 0), flags)
        finally:
            self._selecting_phases = False
        self.queue_preview()

    def _candidate_selection_changed(self) -> None:
        if self._selecting_phases:
            return
        rows = {index.row() for index in self.candidate_table.selectionModel().selectedRows()}
        self._selecting_phases = True
        self.candidate_table.blockSignals(True)
        try:
            self._checked_phases = {phase_key(result) for row in rows if (result := self._result_for_row(row)) is not None}
            for row in range(self.candidate_table.rowCount()):
                item = self.candidate_table.item(row, 0)
                if item is not None:
                    item.setCheckState(Qt.CheckState.Checked if row in rows else Qt.CheckState.Unchecked)
        finally:
            self.candidate_table.blockSignals(False)
            self._selecting_phases = False
        self.queue_preview()

    def selected_candidate(self) -> Candidate | None:
        row = self.candidate_table.currentRow()
        result = self._result_for_row(row)
        return Candidate(**result["candidate"]) if result else None

    def _result_for_row(self, row):
        item = self.candidate_table.item(row, 0) if row >= 0 else None
        if item and item.text().isdigit() and 0 < int(item.text()) <= len(self.results):
            return self.results[int(item.text()) - 1]
        return None

    def selected_result(self) -> dict[str, Any] | None:
        return self._result_for_row(self.candidate_table.currentRow())

    def queue_preview(self) -> None:
        self._preview_timer.start(0)

    def preview(self) -> None:
        self._preview_timer.stop()
        signature = None
        try:
            dataset = self.dataset()
            signature = experimental_signature(dataset)
            wavelength = self.form.settings().wavelength
            main_background = bool(dataset.metadata.get("background_enabled") and "background" in dataset.processed_data)
            analysis_current = bool(self.analysis and self.analysis.get("signature") == signature)
            cache_key = (signature, wavelength, id(self.analysis), analysis_current)
            if self._preview_cache is None or self._preview_cache[0] != cache_key:
                x, y = experimental_data(dataset, wavelength)
                raw = experimental_data(dataset, wavelength, subtract_background=False)[1] if main_background else y
                if analysis_current:
                    y = y - np.interp(x, self.analysis["baseline_x"], self.analysis["baseline"])
                maximum = float(np.max(np.abs(y))) or 1.0
                y = y * 100 / maximum
                raw = raw * 100 / maximum if main_background or analysis_current else y
                for values in (x, y, raw):
                    values.setflags(write=False)
                self._preview_cache = (cache_key, x, y, raw)
            _, x, y, raw = self._preview_cache
            spec = PlotSpec("2θ (deg)", tr("Relative intensity"), [])
            if analysis_current or main_background:
                spec.curves.append(CurveSpec(x, raw, tr("Before automatic background"), PlotStyle(color="#aab3c2", marker="none")))
            spec.curves.append(CurveSpec(x, y, tr("Observed"), PlotStyle(color="#e2e8f0" if getattr(self, "_theme", "light") == "dark" else "#334155", marker="none")))
            results = self.selected_results() if self.current_results(signature) else []
            result = results[0] if results else None
            owners = peak_owners(results)
            markers = [("Matched" if len(results) == 1 else tr("Matched") + " · " + phase_label(item),
                        self.result_color(item), [peak for peak, owner in owners.items() if owner == index])
                       for index, item in enumerate(results)]
            peak_conditions = tuple((peak["position"], peak.get("width", 0.)) for peak in self.peaks)
            cached_heights = getattr(self, "_height_cache", None)
            if cached_heights is None or cached_heights[0] is not x or cached_heights[1] is not y or cached_heights[2] != peak_conditions:
                peak_heights = above_peaks(x, y, np.array([p[0] for p in peak_conditions]), percent=4., widths=[p[1] for p in peak_conditions], reference=prepare_annotation_parent(x, y))
                self._height_cache = (x, y, peak_conditions, peak_heights)
            else:
                peak_heights = cached_heights[3]
            for label, color, mask in [*markers,
                                       ("Unexplained", "#dc2626", [i for i, p in enumerate(self.peaks) if p.get("included", True) and i not in owners]),
                                       ("Excluded", "#94a3b8", [i for i, p in enumerate(self.peaks) if not p.get("included", True)])]:
                if mask:
                    px = np.array([self.peaks[i]["position"] for i in mask])
                    py = peak_heights[mask]
                    spec.curves.append(CurveSpec(px, py, tr(label), PlotStyle(color=color, line_style="none", marker="o", marker_fill_color=color, marker_edge_color=color)))
            for item in results:
                positions, intensities = reflections(item)
                maximum = max(item["pattern"]["intensities"], default=0) or 1
                px, py = stick_segments(positions, intensities * (100 / maximum) * self.stick_scale)
                label = tr("Calculated sticks") + (" · " + phase_label(item) if len(results) > 1 else "")
                spec.curves.append(CurveSpec(px, py, label, PlotStyle(color=self.result_color(item), marker="none")))
            if result:
                s = result["settings"]
                m = result["match"]
                if len(results) == 1 and m["missing"]:
                    missing_x = np.array([m["groups"][i]["position"] for i in m["missing"]])
                    spec.curves.append(CurveSpec(missing_x, np.full(len(missing_x), -4.), tr("Predicted not observed"), PlotStyle(color="#9333ea", line_style="none", marker="^")))
                database = result.get("database", {})
                provenance = f"Reference: {database.get('source', 'CIF calculation')}; version {database.get('snapshot', '')}; identity {database.get('content_hash', '')[:12]}\n"
                self.details.setPlainText(tr("MDS Match Score {score}; matched {matched}; unexplained {unexplained}; predicted not observed {missing}; fixed shift {shift}°").format(score=f"{m['score']:.2f}", matched=len(m["assignments"]), unexplained=len(m["unmatched"]), missing=len(m["missing"]), shift=f"{s['zero_shift']:+.4f}") + "\n" + provenance + json.dumps(m["components"], indent=2) + "\n" + result["candidate"].get("title", ""))
                if len(results) > 1:
                    combined = tr("Selected phases: {count}; matched observed peaks: {matched}; unexplained: {unexplained}. Scores remain per phase.").format(count=len(results), matched=len(owners), unexplained=sum(p.get("included", True) and i not in owners for i, p in enumerate(self.peaks)))
                    self.details.setPlainText(combined + "\n" + "\n".join(f"{phase_label(item)}: {item['match']['score']:.2f}" for item in results))
            else:
                c = self.selected_candidate()
                self.details.setPlainText(json.dumps(c.to_dict(), ensure_ascii=False, indent=2) if c else tr("Detect peaks, then Search candidates to calculate and rank all retrieved phases. Only matches above Minimum match score are listed."))
            if not update_rendered_plot_data(self.plot, spec):
                render_plot(self.plot, spec)
            for index, item in enumerate(getattr(self.plot, "_materials_curve_items", [])):
                item.setZValue(index)
        except (StopIteration, ValueError, KeyError, InvalidAxisConversionError) as exc:
            self.details.setPlainText(str(exc))
        self._summarize_candidate(self.current_results(signature))
        self._buttons(signature)

    def add_annotations(self, kind: str) -> None:
        results = self.selected_results()
        if not results or not self.current_results():
            return
        parent = self.dataset()
        for index, result in enumerate(results):
            assignments = result["match"]["assignments"]
            maximum = max(result["pattern"]["intensities"], default=0) or 1
            positions = [self.peaks[item["observed"]]["position"] for item in assignments]
            strengths = [result["match"]["groups"][item["predicted"]]["intensity"] * 100 / maximum for item in assignments]
            from materials_data_studio.modules.xrd.phase_labels import assigned_indices
            child = annotation_dataset(parent, result, self.result_color(result), kind, positions=positions, strengths=strengths,
                                       widths=[self.peaks[item["observed"]].get("width", 0.) for item in assignments], indices=assigned_indices(result), row=index)
            child.display_name = phase_label(result) + " · " + tr("Matched" if kind == "matched" else "Phase ticks")
            # Reapply without duplicating children or discarding custom styling.
            existing = next((item for item in self.state.datasets if item.metadata.get("phase_parent") == parent.dataset_id
                             and item.metadata.get("phase_annotation") == kind
                             and item.metadata.get("phase_identity") == phase_key(result)), None)
            if existing is None:
                self.state.add_dataset(child)
            else:
                existing.raw_data = child.raw_data
                for key in ("phase_indices", "phase_index_ordering", "phase_formula", "label_reference"):
                    existing.metadata[key] = child.metadata[key]
                existing.metadata.pop("phase_indices_resolved", None)
                existing.visible = True
        self.state.modified = True
        self.refresh_callback()
        self.status.setText("Phase annotations added below the measured dataset. Select each child to adjust its style and position.")
        self.changed()

    def open_source(self) -> None:
        c = self.selected_candidate()
        if c is not None and c.source == "COD" and c.identity.isdigit() and len(c.identity) == 7:
            QDesktopServices.openUrl(QUrl(f"https://www.crystallography.net/cod/{c.identity}.html"))
        elif c is not None and c.source == "Materials Project" and c.identity.startswith("mp-"):
            QDesktopServices.openUrl(QUrl("https://materialsproject.org/materials/" + c.identity))

    def _show_cif(self, result) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("CIF snapshot / structure information")
        dialog.resize(800, 650)
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(json.dumps({"candidate": result["candidate"], "reference_database": result.get("database", {}),
                                     "mp_details": result.get("mp_details", {}), "lattice_scale": result.get("lattice_scale", 1),
                                     "scale_penalty": result.get("scale_penalty", 0), "cif_provenance": result.get("cif_provenance", {})}, indent=2, ensure_ascii=False) + "\n\n" + result["cif"])
        export = QPushButton("Export selected CIF…")
        compact_action(export, "export")
        def save_cif():
            name, _ = QFileDialog.getSaveFileName(dialog, "Export CIF", result["candidate"]["identity"] + ".cif", "CIF (*.cif)")
            if name:
                Path(name).write_text(result["cif"], encoding="utf-8")
        export.clicked.connect(save_cif)
        layout.addWidget(export)
        layout.addWidget(text)
        dialog.exec()

    def restore(self, saved: dict[str, Any]) -> None:
        try:
            if saved.get("form"):
                self.form.restore(saved["form"])
            index = self.dataset_combo.findData(saved.get("dataset_id"))
            if index >= 0:
                self.dataset_combo.setCurrentIndex(index)
            elif not saved.get("form"):
                with suppress(StopIteration):
                    self.form.numeric["wavelength"].setValue(float(self.dataset().metadata.get("wavelength_a", 1.540598)))
                    self.use_measured_range()
            self.analysis = copy.deepcopy(saved.get("analysis", {}))
            self.engine_metrics = copy.deepcopy(saved.get("engine_metrics", {}))
            self.stick_scale = float(saved.get("stick_scale", .6))
            from materials_data_studio.core.immutable_json import thaw
            self.peaks = thaw(saved.get("peaks", []))
            self.matched_peaks = copy.deepcopy(saved.get("matched_peaks", []))
            self.matched_signature = saved.get("matched_signature", "")
            self.candidates = [Candidate(**thaw(r)) for r in saved.get("candidates", [])]
            self.results = copy.deepcopy(saved.get("results", []))
            self._checked_phases = set(saved.get("checked_phases", []))
            self.search_conditions = copy.deepcopy(saved.get("search_conditions", {}))
            fill_peaks(self.peak_table, self.peaks)
            self.refilter()
            self.queue_preview()
            if any(r.get("database", {}).get("source", "").startswith("QualX COD") for r in self.results):
                installed = self.reference_manager.configuration()
                if not installed or not Path(installed["path"]).is_file():
                    self.status.setText("Saved reference sticks/results are available. The reference database is unavailable; import it to search again.")
        except Exception as exc:
            show_error(self, "Restore phase search", str(exc))
