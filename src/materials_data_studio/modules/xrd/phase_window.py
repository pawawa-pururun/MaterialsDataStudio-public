"""Non-modal XRD phase-search workflow using existing cancellable task services."""
from __future__ import annotations

import json
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np
from PySide6.QtCore import QItemSelectionModel, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGroupBox,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.logging_config import user_data_directory
from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.modules.xrd.phase_forms import SearchForm, fill_peaks, fill_table, table
from materials_data_studio.modules.xrd.phase_models import Candidate
from materials_data_studio.modules.xrd.phase_overlays import (
    phase_key,
)
from materials_data_studio.modules.xrd.phase_plot import CandidateCheckFilter, StickScaleFilter
from materials_data_studio.modules.xrd.phase_reference import (
    ReferenceSearchEngine,
)
from materials_data_studio.modules.xrd.phase_search import (
    PhaseSearchService,
)
from materials_data_studio.modules.xrd.phase_store import PhaseStore
from materials_data_studio.modules.xrd.qualx_database import ReferenceDatabaseManager
from materials_data_studio.modules.xrd.reference_dialog import ReferenceDatabaseDialog
from materials_data_studio.modules.xrd.search_workflow import SearchWorkflow
from materials_data_studio.plotting.plot_spec import PlotSpec
from materials_data_studio.plotting.pyqtgraph_backend import (
    apply_plot_theme,
    create_plot_widget,
    render_plot,
    update_rendered_plot_data,
)
from materials_data_studio.ui.action_layout import (
    ActionBar,
    action_row,
    button_role,
    compact_action,
)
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

    def __init__(self, state: ProjectState, parent: QWidget, *, saved_state: dict[str, Any] | None = None, store: PhaseStore | None = None, refresh_callback=lambda: None, selected_dataset_id: str | None = None, show_progress: bool = True):
        super().__init__(parent)
        self.setWindowTitle("XRD Phase Search–Match")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMinMaxButtonsHint)
        self.resize(1400, 900)
        self.state, self.refresh_callback = state, refresh_callback
        self.show_progress = show_progress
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
        self.tabs = QTabWidget()
        self.tabs.setProperty("flatTabs", True)
        self.tabs.setProperty("sidebarPanel", True)
        self.peak_table = table(["Use", "2θ (deg)", "Intensity", "Width (deg)", "Origin"])
        peak_page = QWidget()
        peak_layout = QVBoxLayout(peak_page)
        self.detect_button = self._button("Detect peaks", self.detect)
        self.detect_button.setProperty("primary", True)
        self.fit_button = self._button("Use fitted peaks", self.use_fitted)
        self.detection_stop_button = self._button("Stop", self.cancel)
        button_role(self.detection_stop_button, "stop")
        policy = self.detection_stop_button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.detection_stop_button.setSizePolicy(policy)
        peak_layout.addWidget(QLabel("Checked peaks are used for matching. Unchecked peaks remain visible."))
        peak_layout.addWidget(self.form.observation)
        detect_row = ActionBar([[self.detect_button, self.detection_stop_button]])
        detect_row.setMinimumHeight(32)
        peak_layout.addWidget(detect_row)
        peak_layout.addWidget(self.fit_button)
        peak_layout.addWidget(self.peak_table)
        self.tabs.addTab(self._scroll(peak_page), "Step 1 · Observed peaks")
        search_page = QWidget()
        search_layout = QVBoxLayout(search_page)
        search_layout.addWidget(self._scroll(self.form), 1)
        self.tabs.addTab(search_page, "Step 2 · Search settings")
        library_page = QWidget()
        library_layout = QVBoxLayout(library_page)
        library_layout.addWidget(QLabel("Registered CIFs are local snapshots. Originals are never changed or uploaded."))
        library_layout.addWidget(action_row([
            self._button("Register CIF files…", self.register_files),
            self._button("Register CIF folder…", self.register_folder),
        ]))
        self.library_table = table(["Filename", "Formula", "Space group", "Identity"])
        library_layout.addWidget(self.library_table)
        remove = self._button("Remove selected registrations", self.remove_local)
        button_role(remove, "stop")
        library_layout.addWidget(remove)
        self.tabs.addTab(library_page, "Local library")
        left = QWidget()
        left.setProperty("sidebarPanel", True)
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(QLabel("Experimental dataset"))
        left_layout.addWidget(self.dataset_combo)
        self.database_button = self._button("Reference Databases…", self.manage_reference_databases)
        left_layout.addWidget(self.database_button)
        left_layout.addWidget(self.tabs)
        self.search_button = self._button("Search candidates · score and rank", self.search)
        self.search_button.setProperty("primary", True)
        self.cancel_button = self._button("Stop", self.cancel)
        button_role(self.cancel_button, "secondary")
        self.cancel_button.setEnabled(False)
        search_layout.addWidget(ActionBar([[self.search_button, self.cancel_button]]))
        self.candidate_table = table(["Rank", "Formula", "Source", "ID", "Space group", "MDS Match Score", "Matched", "Peak coverage", "Lattice (Å; deg)", "Source rank", "Possible group", "Hull (eV/atom)", "Cell scale", "DB version"])
        self.candidate_table.setMinimumHeight(104)
        self.candidate_table.setAlternatingRowColors(True)
        self.candidate_table.horizontalHeader().setResizeContentsPrecision(80)
        self.candidate_table.itemChanged.connect(self._candidate_checked)
        self.candidate_check_filter = CandidateCheckFilter(self.candidate_table)
        self.candidate_table.viewport().installEventFilter(self.candidate_check_filter)
        self.plot = create_plot_widget(cursor=False)
        self.scale_filter = StickScaleFilter(self.plot)
        self.plot.viewport().installEventFilter(self.scale_filter)
        self.scale_filter.scaled.connect(self.scale_sticks)
        self.details = QPlainTextEdit(self)
        self.details.setReadOnly(True)
        self.details.hide()
        from materials_data_studio.ui.analysis_canvas import ResultsDrawer

        center = QWidget()
        center.setProperty("panelSurface", True)
        center_layout = QVBoxLayout(center)
        title = QLabel("Diffraction pattern")
        title.setProperty("inspectorHeader", True)
        center_layout.addWidget(title)
        previews = QSplitter(Qt.Orientation.Vertical)
        previews.setChildrenCollapsible(False)
        previews.addWidget(self.plot)
        self.candidate_drawer = ResultsDrawer(self.candidate_table, previews)
        self._candidate_drawer_chosen = False
        self.candidate_drawer.toggle.clicked.connect(self._remember_candidate_drawer)
        previews.addWidget(self.candidate_drawer)
        previews.setStretchFactor(0, 1)
        center_layout.addWidget(previews, 1)
        right = QWidget()
        right.setProperty("sidebarPanel", True)
        right_layout = QVBoxLayout(right)
        heading = QLabel("Selected candidate")
        heading.setProperty("inspectorHeader", True)
        right_layout.addWidget(heading)
        self.candidate_info = QLabel()
        self.candidate_info.setTextFormat(Qt.TextFormat.PlainText)
        self.candidate_info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.candidate_info.setProperty("mdsLiteralData", True)
        self.candidate_info.setWordWrap(True)
        self.candidate_info.setMinimumWidth(0)
        right_layout.addWidget(self.candidate_info)
        self.add_button = self._button("Add calculated pattern to XRD", self.add_overlay)
        self.markers_button = self._button("Add matched markers to XRD", lambda: self.add_annotations("matched"))
        self.ticks_button = self._button("Add phase ticks to XRD", lambda: self.add_annotations("ticks"))
        self.url_button = self._button("Open source", self.open_source)
        self.cif_button = self._button("View CIF / structure", self.view_cif)
        button_role(self.add_button, "primary")
        use_results = QGroupBox("Working with results")
        use_results.setProperty("flatSection", True)
        use_layout = QVBoxLayout(use_results)
        for button, caption in ((self.add_button, "Add calculated pattern"),
                                (self.markers_button, "Add matched markers"), (self.ticks_button, "Add phase ticks")):
            button.setToolTip(button.text())
            button.setText(caption)
            use_layout.addWidget(button)
        references = QGroupBox("Reference information")
        references.setProperty("flatSection", True)
        reference_layout = QVBoxLayout(references)
        reference_layout.addWidget(self.url_button)
        reference_layout.addWidget(self.cif_button)
        right_layout.addWidget(use_results)
        right_layout.addWidget(references)
        right_layout.addWidget(self._button("Score details…", self._show_score_details))
        score_note = QLabel("Score is a search ranking. Ctrl + wheel changes calculated-stick intensity.")
        score_note.setWordWrap(True)
        right_layout.addWidget(score_note)
        right_layout.addStretch(1)
        self.status = StatusLabel("Step 1: confirm radiation and detect observed peaks. Step 2: set chemical filters and search. Results are saved in the MDS session.")
        self.status.setWordWrap(True)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(left)
        split.addWidget(center)
        review = self._scroll(right)
        review.setProperty("sidebarPanel", True)
        review.setMinimumWidth(208)
        split.addWidget(review)
        split.setSizes([300, 720, 282])
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        layout = QVBoxLayout(self)
        layout.addWidget(split, 1)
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
        self.form.mp_scale.valueChanged.connect(self.changed)
        self.form.crystal_system.currentIndexChanged.connect(self.changed)
        self.refresh_sources()
        self.refresh_library()
        self.restore(saved_state or {})
        self._restoring = False
        self._buttons()

        from materials_data_studio.ui.theme import current_theme
        self.apply_theme(current_theme())
        self.preview()

    def _remember_candidate_drawer(self) -> None:
        self._candidate_drawer_chosen = True

    def _show_score_details(self) -> None:
        from materials_data_studio.ui.action_layout import show_details

        show_details(self, self.details.toPlainText())

    def _summarize_candidate(self, current: bool) -> None:
        candidate = self.selected_candidate()
        result = self.selected_result()
        if candidate is None or result is None or not current:
            self.candidate_info.setText(tr("Select a current candidate to inspect its match.") if current else tr("No current search results."))
            return
        match = result["match"]
        coverage = match["components"].get("observed_coverage")
        self.candidate_info.setText("\n".join((
            candidate.formula,
            f"{tr('Space group')}  {candidate.space_group or '—'}",
            f"{tr('MDS Match Score')}  {match['score']:.2f}",
            f"{tr('Peak coverage')}  " + (f"{coverage:.1%}" if coverage is not None else "—"),
            f"{tr('Source')}  {candidate.source} · {candidate.identity[:20]}",
        )))
        self.candidate_info.setToolTip(candidate.identity)

    def apply_theme(self, theme: str) -> None:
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
            if dataset.module_type == ModuleType.XRD and not dataset.metadata.get("is_simulated_phase") and not dataset.metadata.get("phase_annotation"):
                self.dataset_combo.addItem(dataset.display_name, dataset.dataset_id)
        found = self.dataset_combo.findData(current)
        if found >= 0:
            self.dataset_combo.setCurrentIndex(found)
        self.dataset_combo.blockSignals(False)

    def dataset_changed(self) -> None:
        if self._restoring:
            return
        self.cancel()
        self.begin_workflow()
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

    def settings_changed(self) -> None:
        if not self._restoring:
            if self._step1_ready and not self.detection_current():
                self.begin_workflow()
            self.changed()
            self.queue_preview()

    def _buttons(self, signature: str | None = None) -> None:
        self._summarize_candidate(self.current_results(signature))
        result = self.selected_result()
        ready = self._step1_ready and not self._busy and self.current_results(signature) and bool(self.selected_results())
        self.add_button.setEnabled(ready)
        self.markers_button.setEnabled(ready)
        self.ticks_button.setEnabled(ready)
        self.cif_button.setEnabled(not self._busy and result is not None)
        selected = self.selected_candidate()
        self.url_button.setEnabled(not self._busy and selected is not None and selected.source in {"COD", "Materials Project"})
        self.tabs.setTabEnabled(1, self._step1_ready)
        self.search_button.setEnabled(not self._busy and self._step1_ready and any(p.get("included", True) for p in self.peaks))
        self.detection_stop_button.setEnabled(self._busy)
        self.detection_stop_button.setVisible(self._busy)
        self.database_button.setEnabled(not self._busy)

    def manage_reference_databases(self) -> None:
        dialog = ReferenceDatabaseDialog(self.reference_manager, self)
        dialog.exec()
        self.changed()

    def begin_workflow(self) -> None:
        """A new opening or measurement requires explicit Step 1 confirmation."""
        self._step1_ready = False
        self.tabs.setCurrentIndex(0)
        self.tabs.setTabEnabled(1, False)
        message = "Step 1: run Detect peaks or Use fitted peaks before opening Step 2."
        if any(r.get("database", {}).get("source", "").startswith("QualX COD") for r in self.results):
            info = self.reference_manager.configuration()
            if not info or not Path(info["path"]).is_file():
                message += " Saved reference results remain visible; their database is unavailable for a new search."
        self.status.setText(message)
        self._buttons()

    def showEvent(self, event) -> None:
        self.begin_workflow()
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
        self._busy = True
        self.stop = Event()
        self.tabs.tabBar().setEnabled(False)
        self.form.setEnabled(False)
        self.form.observation.setEnabled(False)
        self.detect_button.setEnabled(False)
        self.fit_button.setEnabled(False)
        self.dataset_combo.setEnabled(False)
        self.cancel_button.setEnabled(True)
        button_role(self.cancel_button, "stop")
        self._buttons()
        task = run_task(self, title, lambda: work(self.stop), accept, state=self.state, dataset=dataset, cancelled=self.stop,
                        on_error=lambda message: self.status.setText(message), show_progress=self.show_progress)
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
        if self.stop.is_set():
            self.status.setText("Stopped. Previous results were retained; no partial result was applied.")
        self._buttons()

    def cancel(self) -> None:
        self.stop.set()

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

    def remove_local(self) -> None:
        indices = {index.row() for index in self.library_table.selectionModel().selectedRows()}
        self.service.store.remove({self.library[i].identity for i in indices})
        self.refresh_library()

    def search_mp(self) -> None:
        self.search(materials_project=True)

    def refilter(self) -> None:
        checked = set(self._checked_phases)
        self._candidate_rows()
        if self.display_candidates:
            self._selecting_phases = True
            try:
                for row in range(len(self.display_candidates)):
                    result = self._result_for_row(row)
                    if result is not None and phase_key(result) in checked:
                        self.candidate_table.selectionModel().select(self.candidate_table.model().index(row, 0), QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
            finally:
                self._selecting_phases = False
            if not self.selected_results():
                self.candidate_table.selectRow(0)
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
        return self.display_candidates[row] if 0 <= row < len(self.display_candidates) else None

    def selected_result(self) -> dict[str, Any] | None:
        return self._result_for_row(self.candidate_table.currentRow())

    def queue_preview(self) -> None:
        self._preview_timer.start(0)

    def open_source(self) -> None:
        if url := self.source_link():
            QDesktopServices.openUrl(QUrl(url))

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

    _translate = staticmethod(tr)

    def _show_peaks(self, peaks):
        fill_peaks(self.peak_table, peaks)

    def _show_observations(self):
        self.tabs.setCurrentIndex(0)

    def _begin_preview(self):
        self._preview_timer.stop()

    def _set_preview(self, spec):
        if not update_rendered_plot_data(self.plot, spec):
            render_plot(self.plot, spec)
        for index, item in enumerate(getattr(self.plot, "_materials_curve_items", [])):
            item.setZValue(index)

    def _report_error(self, *args, **kwargs):
        return show_error(self, *args, **kwargs)

    def _report_progress(self, message):
        self.progress.emit(message)

    def _saved_fit(self):
        from typing import cast
        return cast(Any, self.parentWidget()).peak_fitting_state()
