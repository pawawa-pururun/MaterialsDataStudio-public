"""Interactive PPMS Heat Capacity workspace."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.export import export_numeric
from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.core.source_io import import_source
from materials_data_studio.core.workers import Worker
from materials_data_studio.modules.ppms.heat_capacity_parser import (
    parse_heat_capacity_text,
)
from materials_data_studio.modules.ppms.heat_workflow import HeatWorkflow
from materials_data_studio.modules.ppms.io import read_ppms_text
from materials_data_studio.plotting.colors import color_code, qt_color
from materials_data_studio.plotting.matplotlib_backend import (
    FIGURE_FILE_FILTERS,
    export_figure,
    resolve_figure_export_path,
)
from materials_data_studio.plotting.pyqtgraph_backend import (
    apply_plot_theme,
    create_plot_widget,
    render_plot,
)
from materials_data_studio.ui.action_layout import button_role, install_dataset_import
from materials_data_studio.ui.analysis_canvas import (
    AnalysisCanvas,
    add_ppms_log_action,
    reveal_results,
    set_result_summary,
)
from materials_data_studio.ui.dialogs import show_error, show_warning
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.fit_results import FitResultTable
from materials_data_studio.ui.measurement_tree import MeasurementTree
from materials_data_studio.ui.numeric_inputs import (
    FlexibleDoubleSpinBox as QDoubleSpinBox,
)
from materials_data_studio.ui.panels import dataset_context, install_settings_panel
from materials_data_studio.ui.plot_stacking import PlotStacking
from materials_data_studio.ui.style_inputs import ColorButton, ColorEdit, StyleCombo, get_plot_color
from materials_data_studio.ui.tasks import blocking_task, run_task
from materials_data_studio.ui.workspace_layout import (
    WorkspaceSplitter,
    install_workspace,
    set_residual_available,
    with_residual_controls,
)


class HeatCapacityWidget(QWidget, HeatWorkflow):
    """Load, segment, fit, integrate, and export PPMS Heat Capacity data."""

    kind = "heat_capacity"


    show_results = reveal_results
    _set_result_summary = set_result_summary

    def _report_error(self, *args, **kwargs):
        return show_error(self, *args, **kwargs)

    def _report_warning(self, *args, **kwargs):
        return show_warning(self, *args, **kwargs)

    def _run_task(self, *args, **kwargs):
        return run_task(self, *args, **kwargs)

    def __init__(self, state: ProjectState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._workers: set[Worker] = set()
        self.dataset_list = MeasurementTree(
            state,
            ModuleType.PPMS,
            dataset_predicate=lambda dataset: dataset.metadata.get("ppms_kind") == self.kind,
            kind=self.kind,
        )
        self.cp_plot = create_plot_widget(analysis_legend=True)
        self.ct_plot = create_plot_widget(analysis_legend=True)
        self.ct_temperature_plot = create_plot_widget(analysis_legend=True)
        self.plot_widget = self.cp_plot
        self.plot_tabs = QTabWidget()
        self.plot_tabs.setProperty("plotModeTabs", True)
        self.plot_tabs.setDocumentMode(True)
        self.plot_tabs.tabBar().setProperty("navigation", "plot")
        self.plot_tabs.tabBar().setExpanding(False)
        self.plot_tabs.addTab(self.cp_plot, "Cp–T")
        self.plot_tabs.addTab(self.ct_plot, "Cp/T–T²")
        self.plot_tabs.addTab(self.ct_temperature_plot, "Cp/T–T")
        self.plot_tabs.currentChanged.connect(self._plot_tab_changed)
        self.residual_widget = create_plot_widget()
        self._build_controls()
        from materials_data_studio.ui.branch_controls import BranchControls
        self.branch_controls = BranchControls(self.state, {"low_min": self.low_min, "low_max": self.low_max, "low_weighted": self.low_weighted, "fix_low_gamma": self.fix_low_gamma, "de_min": self.de_min, "de_max": self.de_max, "excluded_ranges": self.excluded_ranges, "entropy_min": self.entropy_min, "entropy_max": self.entropy_max, "einstein_terms": self.einstein_terms, "theta_d": self.theta_d, "theta_e1": self.theta_e1, "theta_e2": self.theta_e2, "weight_d": self.weight_d, "weight_e1": self.weight_e1, "weight_e2": self.weight_e2, "gamma": self.gamma, "fix_gamma": self.fix_gamma, "fix_theta_d": self.fix_theta_d, "fix_theta_e1": self.fix_theta_e1, "fix_theta_e2": self.fix_theta_e2, "fix_weight_d": self.fix_weight_d, "fix_weight_e1": self.fix_weight_e1, "fix_weight_e2": self.fix_weight_e2, "constrain_atoms": self.constrain_atoms, "de_weighted": self.de_weighted})
        self._build_layout()
        from materials_data_studio.ui.analysis_ranges import install_fit_range
        install_fit_range(self.cp_plot, self.de_min, self.de_max, exclusions=self.excluded_ranges)
        install_fit_range(self.ct_plot, self.low_min, self.low_max, to_plot=lambda v: v*v, to_physical=lambda v: np.sqrt(max(0, v)))
        self.dataset_list.current_dataset_changed.connect(self._load_selected)
        self.dataset_list.datasets_changed.connect(self.refresh_plot)
        self.refresh()

    def _spin(
        self, minimum: float, maximum: float, value: float, decimals: int = 4
    ) -> QDoubleSpinBox:
        field = QDoubleSpinBox()
        field.setRange(minimum, maximum)
        field.setDecimals(decimals)
        field.setValue(value)
        return field

    def _build_controls(self) -> None:
        self.mass = self._spin(0, 1e9, 1, 6)
        self.mass_source = QLabel("From file header")
        self.formula = QLineEdit()
        self.calculate_formula = QPushButton("Calculate Formula Values")
        self.calculate_formula.clicked.connect(self._calculate_formula)
        self.molar_mass = self._spin(0, 1e9, 1, 6)
        self.molar_mass_source = QLabel("From file header")
        self.atoms = self._spin(0, 1e6, 1, 4)
        self.atoms_source = QLabel("From file header")
        self.reset_header = QPushButton("Reset to Header Values")
        self.reset_header.clicked.connect(self._reset_header)
        for field in (self.mass, self.molar_mass, self.atoms):
            field.editingFinished.connect(self._save_sample)
        self.formula.editingFinished.connect(self._save_sample)

        self.segment = QComboBox()
        self.segment.currentIndexChanged.connect(self._selected_segment_changed)
        self.segment_start = QSpinBox()
        self.segment_stop = QSpinBox()
        for field in (self.segment_start, self.segment_stop):
            field.setRange(0, 0)
        self.apply_segment_bounds = QPushButton("Apply Manual Segment Bounds")
        self.apply_segment_bounds.clicked.connect(self._apply_segment_bounds)
        self.reset_segment_bounds = QPushButton("Reset Automatic Bounds")
        self.reset_segment_bounds.clicked.connect(self._reset_segment_bounds)
        self.plot_mode = QComboBox()
        self.plot_mode.addItem("Cp vs T", "cp_t")
        self.plot_mode.addItem("C/T vs T²", "cp_over_t")
        self.plot_mode.addItem("C/T vs T", "cp_over_t_linear")
        self.unit = QComboBox()
        self.unit.addItem("Raw sample heat capacity (µJ/K)", "raw")
        self.unit.addItem("Molar heat capacity (J mol⁻¹ K⁻¹)", "molar")
        self.unit.currentIndexChanged.connect(self.refresh_plot)
        self.log_y = QCheckBox("Log Y")
        self.log_y.toggled.connect(self.refresh_plot)
        self.legend = QCheckBox("Show legend")
        self.legend.setChecked(True)
        self.legend.toggled.connect(self.refresh_plot)
        self.style_color = ColorButton("#2563EB", choose=False)
        self.style_color.clicked.connect(self._choose_style_color)
        self.line_style = StyleCombo("line")
        self.line_style.addItems(["-", "--", ":", "-.", "none"])
        self.marker = StyleCombo("marker")
        self.marker.addItems(["none", "o", "s", "^", "v", "d", "x", "+"])
        self.marker_size = self._spin(0, 50, 6, 2)
        self.marker_fill = ColorEdit("none")
        self.line_style.currentIndexChanged.connect(self._apply_style)
        self.marker.currentIndexChanged.connect(self._apply_style)
        self.marker_size.valueChanged.connect(self._apply_style)
        self.marker_fill.editingFinished.connect(self._apply_style)
        self.figure_width = self._spin(4, 60, 16, 2)
        self.figure_height = self._spin(4, 60, 11, 2)
        self.figure_dpi = QSpinBox()
        self.figure_dpi.setRange(72, 1200)
        self.figure_dpi.setValue(300)
        self.transparent = QCheckBox("Transparent background")

        self.low_min = self._spin(0.001, 1e5, 2)
        self.low_max = self._spin(0.001, 1e5, 10)
        self.low_weighted = QCheckBox("Use experimental uncertainties")
        self.fix_low_gamma = QCheckBox("Fix γ = 0")
        self.run_low = QPushButton("Run Low-T Fit")
        button_role(self.run_low, "primary")
        self.run_low.clicked.connect(self._run_low_fit)
        self.low_result = FitResultTable()
        self.show_low_residual = QCheckBox("Show low-T residuals")
        self.show_low_residual.toggled.connect(self.refresh_plot)

        self.de_min = self._spin(0.001, 1e5, 2)
        self.de_max = self._spin(0.001, 1e5, 300)
        self.einstein_terms = QComboBox()
        for count in range(3):
            self.einstein_terms.addItem(str(count), count)
        self.einstein_terms.setCurrentIndex(2)
        self.theta_d = self._spin(0.001, 1e5, 250)
        self.theta_e1 = self._spin(0.001, 1e5, 450)
        self.theta_e2 = self._spin(0.001, 1e5, 800)
        self.weight_d = self._spin(0, 1e5, 1)
        self.weight_e1 = self._spin(0, 1e5, 1)
        self.weight_e2 = self._spin(0, 1e5, 1)
        self.gamma = self._spin(0, 1e5, 0, 8)
        self.fix_gamma = QCheckBox("Fix γ = 0")
        self.fix_theta_d = QCheckBox("Fix ΘD")
        self.fix_theta_e1 = QCheckBox("Fix ΘE1")
        self.fix_theta_e2 = QCheckBox("Fix ΘE2")
        self.fix_weight_d = QCheckBox("Fix wD")
        self.fix_weight_e1 = QCheckBox("Fix wE1")
        self.fix_weight_e2 = QCheckBox("Fix wE2")
        self.constrain_atoms = QCheckBox(
            "Constrain total oscillator weight to atoms per formula unit"
        )
        self.constrain_atoms.setChecked(True)
        self.de_weighted = QCheckBox("Use experimental uncertainties")
        self.excluded_ranges = QLineEdit()
        self.excluded_ranges.setPlaceholderText("e.g. 45-55, 90-100 K")
        self.run_de = QPushButton("Run Debye–Einstein Fit")
        button_role(self.run_de, "primary")
        self.run_de.clicked.connect(self._run_debye_fit)
        self.de_result = FitResultTable()
        self.show_de_residual = QCheckBox("Show Debye–Einstein residuals")
        self.show_de_residual.setChecked(True)
        self.show_de_residual.toggled.connect(self.refresh_plot)

        self.entropy_min = self._spin(0.001, 1e5, 2)
        self.entropy_max = self._spin(0.001, 1e5, 300)
        self.run_entropy = QPushButton("Integrate ΔCp/T")
        self.run_entropy.clicked.connect(self._run_entropy)
        self.entropy_result = FitResultTable()

    def _build_layout(self) -> None:
        left = QGroupBox("Heat Capacity Datasets")
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(self.dataset_list)
        self.plot_stacking = PlotStacking(self.dataset_list, "heat_capacity", self.refresh_plot)
        import_button = QPushButton("Import Heat Capacity DAT")
        import_button.setProperty("primary", True)
        import_button.clicked.connect(self.choose_import_files)
        install_dataset_import(self.dataset_list.toolbar, import_button)

        center = QSplitter(Qt.Orientation.Vertical)
        center.addWidget(self.plot_tabs)
        center.addWidget(self.residual_widget)
        center.setSizes([620, 230])

        right = QWidget()
        right_layout = QVBoxLayout(right)
        sample_card = QGroupBox("Sample Information")
        sample_card.setProperty("sampleScope", True)
        sample_form = QFormLayout(sample_card)
        sample_form.addRow("Sample mass (mg)", self.mass)
        sample_form.addRow("Mass source", self.mass_source)
        sample_form.addRow("Chemical formula", self.formula)
        sample_form.addRow(self.calculate_formula)
        sample_form.addRow("Molar mass (g/mol)", self.molar_mass)
        sample_form.addRow("Molar-mass source", self.molar_mass_source)
        sample_form.addRow("Atoms / formula unit", self.atoms)
        sample_form.addRow("Atom-count source", self.atoms_source)
        sample_form.addRow(self.reset_header)
        selection_card = QGroupBox("Data and Plot")
        selection_form = QFormLayout(selection_card)
        selection_form.addRow(QLabel("Select a branch in Datasets. Use the file context menu to edit branches and adjacent-pair averaging."))
        self.segment.hide()
        # Branch bounds are edited in the raw-data branch dialog.
        style_card = QGroupBox("Plot Style")
        style_form = QFormLayout(style_card)
        display_card = QGroupBox("Display")
        display_form = QFormLayout(display_card)
        display_form.addRow("Heat-capacity unit", self.unit)
        display_form.addRow(self.log_y)
        style_form.addRow("Color", self.style_color)
        style_form.addRow("Line style", self.line_style)
        style_form.addRow("Marker", self.marker)
        style_form.addRow("Marker size", self.marker_size)
        style_form.addRow("Marker fill", self.marker_fill)
        low_card = QGroupBox("C/T vs T² Low-T Fit")
        low_form = QFormLayout(low_card)
        low_form.addRow("Minimum T (K)", self.low_min)
        low_form.addRow("Maximum T (K)", self.low_max)
        low_form.addRow(self.low_weighted)
        low_form.addRow(self.fix_low_gamma)
        low_form.addRow(self.run_low)
        clear_low = QPushButton("Clear fit result")
        clear_low.clicked.connect(lambda: self._clear_fit("low_temperature", "low_t_fit"))
        low_form.addRow(clear_low)
        low_form.addRow(self.show_low_residual)
        de_card = QGroupBox("Debye–Einstein Fit")
        de_form = QFormLayout(de_card)
        for label, widget in (
            ("Minimum T (K)", self.de_min),
            ("Maximum T (K)", self.de_max),
            ("Einstein terms", self.einstein_terms),
            ("Initial ΘD (K)", self.theta_d),
            ("Initial ΘE1 (K)", self.theta_e1),
            ("Initial ΘE2 (K)", self.theta_e2),
            ("Initial wD", self.weight_d),
            ("Initial wE1", self.weight_e1),
            ("Initial wE2", self.weight_e2),
            ("Initial γ", self.gamma),
        ):
            de_form.addRow(label, widget)
        for widget in (
            self.fix_gamma,
            self.fix_theta_d,
            self.fix_theta_e1,
            self.fix_theta_e2,
            self.fix_weight_d,
            self.fix_weight_e1,
            self.fix_weight_e2,
            self.constrain_atoms,
            self.de_weighted,
        ):
            de_form.addRow(widget)
        de_form.addRow("Excluded T ranges", self.excluded_ranges)
        de_form.addRow(self.run_de)
        clear_de = QPushButton("Clear fit result")
        clear_de.clicked.connect(lambda: self._clear_fit(
            "debye_einstein", "debye_einstein_fit", "debye_einstein_residual",
        ))
        de_form.addRow(clear_de)
        de_form.addRow(self.show_de_residual)
        entropy_card = QGroupBox("Residual Entropy")
        entropy_form = QFormLayout(entropy_card)
        entropy_form.addRow("Minimum T (K)", self.entropy_min)
        entropy_form.addRow("Maximum T (K)", self.entropy_max)
        entropy_form.addRow(self.run_entropy)
        figure_card = QGroupBox("Figure Export")
        figure_form = QFormLayout(figure_card)
        figure_form.addRow("Width (cm)", self.figure_width)
        figure_form.addRow("Height (cm)", self.figure_height)
        figure_form.addRow("DPI", self.figure_dpi)
        figure_form.addRow(self.transparent)
        for card in (
            sample_card,
            selection_card,
            style_card,
            low_card,
            de_card,
            entropy_card,
            figure_card,
        ):
            right_layout.addWidget(card)
        right_layout.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        install_settings_panel(scroll, right, "heat_capacity", "File-shared sample", sections={
            style_card: "Style", low_card: "Analysis",
            de_card: "Analysis", entropy_card: "Analysis", figure_card: "Export",
        })
        splitter = WorkspaceSplitter()
        splitter.addWidget(left)
        splitter.addWidget(with_residual_controls(center, self.residual_widget, "heat_capacity"))
        splitter.addWidget(scroll)
        splitter.setSizes([280, 850, 360])
        self.splitter = splitter
        layout = QVBoxLayout(self)
        install_workspace(layout, splitter, "heat_capacity", results=[
            ("Low-T fit", self.low_result), ("Debye–Einstein", self.de_result),
            ("Residual Entropy", self.entropy_result),
        ])
        canvas = splitter.widget(1)
        if isinstance(canvas, AnalysisCanvas):
            canvas.set_legend(self.legend)
            add_ppms_log_action(canvas, self.dataset_list, "Heat Capacity")
            canvas.set_plot_mode(self.plot_tabs)
            canvas.add_plot_settings(display_card, choices={self.unit: ("µJ/K", "J mol⁻¹ K⁻¹")})

    def choose_import_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(
            self, "Import PPMS Heat Capacity", "", "PPMS DAT (*.dat);;All files (*)"
        )
        if names:
            self.import_files([Path(name) for name in names])

    def import_files(self, paths: list[Path]) -> None:
        for path in paths:
            try:
                source = blocking_task(
                    self,
                    f"Import {path.name}",
                    lambda source_path=path: import_source(
                        source_path, lambda file: parse_heat_capacity_text(read_ppms_text(file))
                    ),
                )
                self._add_result(path, source.result, source)
            except Exception as exc:
                show_error(self, "Heat Capacity Import Error", f"{path.name}: {exc}")

    def _load_selected(self, dataset: Dataset | None) -> None:
        self.branch_controls.load(dataset)
        dataset_context(self, dataset)
        from materials_data_studio.ui.branch_controls import branch_context
        branch_context(self, dataset)
        if dataset is None:
            self._refresh_results(None)
            return
        controls = (
            self.mass,
            self.molar_mass,
            self.atoms,
            self.line_style,
            self.marker,
            self.marker_size,
            self.marker_fill,
        )
        for control in controls:
            control.blockSignals(True)
        self.mass.setValue(float(dataset.metadata.get("sample_mass_mg", 0)))
        self.formula.setText(str(dataset.metadata.get("formula", "")))
        self.molar_mass.setValue(float(dataset.metadata.get("molar_mass_g_mol", 0)))
        self.atoms.setValue(float(dataset.metadata.get("atoms_per_formula_unit", 0)))
        self.line_style.setCurrentText(dataset.plot_style.line_style)
        self.marker.setCurrentText(dataset.plot_style.marker)
        self.marker_size.setValue(dataset.plot_style.marker_size)
        self.marker_fill.setText(dataset.plot_style.marker_fill_color or "none")
        self.style_color.set_color(dataset.plot_style.color)
        self.mass_source.setText(str(dataset.metadata.get("mass_source", "")))
        self.molar_mass_source.setText(str(dataset.metadata.get("molar_mass_source", "")))
        self.atoms_source.setText(str(dataset.metadata.get("atoms_source", "")))
        for control in controls:
            control.blockSignals(False)
        self._refresh_segments()
        self._refresh_results(dataset)
        self.refresh_plot()

    def _refresh_segments(self) -> None:
        dataset = self.dataset_list.current_dataset()
        self.segment.blockSignals(True)
        self.segment.clear()
        if dataset is not None:
            _selected, segments = self._current_segment(dataset)
            for segment in segments:
                self.segment.addItem(segment.label, segment.segment_id)
            self.segment.setCurrentIndex(
                min(int(dataset.metadata.get("selected_segment", 0)), len(segments) - 1)
            )
            selected, _segments = self._current_segment(dataset)
            maximum = len(self._data_array(dataset, "temperature_k")) - 1
            for field in (self.segment_start, self.segment_stop):
                field.setRange(0, maximum)
            self.segment_start.setValue(int(selected.indices[0]))
            self.segment_stop.setValue(int(selected.indices[-1]))
        self.segment.blockSignals(False)

    def _selected_segment_changed(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is not None and self.segment.currentIndex() >= 0:
            dataset.metadata["selected_segment"] = self.segment.currentIndex()
            self.state.modified = True
            self._refresh_segments()
            self.refresh_plot()

    def _apply_segment_bounds(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        if self.segment_start.value() > self.segment_stop.value():
            show_warning(
                self,
                "Segment Bounds",
                "The first measurement index must not exceed the last index.",
            )
            return
        overrides = dataset.metadata.setdefault("manual_segment_bounds", {})
        if isinstance(overrides, dict):
            overrides[str(self.segment.currentIndex())] = [
                self.segment_start.value(),
                self.segment_stop.value(),
            ]
        dataset.processed_data.clear()
        dataset.analysis_results.clear()
        self.state.modified = True
        self._refresh_segments()
        self.refresh_plot()

    def _choose_style_color(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        color = get_plot_color(qt_color(dataset.plot_style.color), self)
        if color.isValid():
            dataset.plot_style.color = color_code(color)
            self.style_color.set_color(color_code(color))
            self.state.modified = True
            self.dataset_list.refresh_style_indicators()
            self.refresh_plot()

    def _apply_style(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        dataset.plot_style.line_style = self.line_style.currentText()
        dataset.plot_style.marker = self.marker.currentText()
        dataset.plot_style.marker_size = self.marker_size.value()
        fill = self.marker_fill.text().strip()
        dataset.plot_style.marker_fill_color = None if fill.lower() == "none" else fill
        self.state.modified = True
        self.dataset_list.refresh_style_indicators()
        self.refresh_plot()

    def _reset_segment_bounds(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        overrides = dataset.metadata.get("manual_segment_bounds", {})
        if isinstance(overrides, dict):
            overrides.pop(str(self.segment.currentIndex()), None)
        dataset.processed_data.clear()
        dataset.analysis_results.clear()
        self.state.modified = True
        self._refresh_segments()
        self.refresh_plot()

    def _plot_tab_changed(self, index: int) -> None:
        self.plot_mode.setCurrentIndex(max(0, min(index, self.plot_mode.count() - 1)))
        self.refresh_plot()

    def refresh_plot(self) -> None:
        from materials_data_studio.plotting.pyqtgraph_backend import link_residual_plot

        index = self.plot_tabs.currentIndex()
        plot = (self.cp_plot, self.ct_plot, self.ct_temperature_plot)[index]
        render_plot(plot, self.build_plot_spec())
        residual = self._residual_spec()
        render_plot(self.residual_widget, residual)
        if residual.curves:
            self.residual_widget.addItem(pg.InfiniteLine(
                pos=0, angle=0, pen=pg.mkPen("#64748B", style=Qt.PenStyle.DashLine),
            ))
            bounds = (self.entropy_min.value(), self.entropy_max.value())
            region = pg.LinearRegionItem(
                values=tuple(t * t for t in bounds) if index == 1 else bounds,
                movable=False, brush=pg.mkBrush(37, 99, 235, 35), pen=pg.mkPen(None),
            )
            residual_item = self.residual_widget.getPlotItem()
            assert residual_item is not None
            residual_item.addItem(region, ignoreBounds=True)
            link_residual_plot(plot, self.residual_widget)
        set_residual_available(self.residual_widget, bool(residual.curves))
        self.dataset_list.refresh_diagnostics()

    def refresh(self) -> None:
        self.dataset_list.refresh()
        self._load_selected(self.dataset_list.current_dataset())
        self.refresh_plot()

    def export_data(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        name, _ = QFileDialog.getSaveFileName(
            self,
            "Export Heat Capacity Data",
            f"{dataset.display_name}.csv",
            "Data (*.csv *.tsv *.dat *.itx)",
        )
        if not name:
            return
        try:
            temperature = self._data_array(dataset, "temperature_k")
            cp, error = self._molar_arrays(dataset)
            segment_ids = np.full(len(temperature), -1.0)
            branch_ids = np.full(len(temperature), -1.0)
            _selected, segments = self._current_segment(dataset)
            for segment in segments:
                segment_ids[segment.indices] = segment.segment_id
                branch_ids[segment.indices] = 1 if segment.direction == "warming" else -1
            nan = np.full(len(temperature), np.nan)
            export_numeric(
                Path(name),
                {
                    "Temperature_K": temperature,
                    "Field_Oe": self._data_array(dataset, "field_oe"),
                    "Cp_raw_uJ_per_K": self._data_array(dataset, "cp_raw_uj_k"),
                    "Cp_raw_error_uJ_per_K": self._data_array(dataset, "cp_raw_error_uj_k"),
                    "Cp_molar_J_per_mol_K": cp,
                    "Cp_molar_error_J_per_mol_K": error,
                    "Temperature_squared_K2": temperature**2,
                    "Original_source_row_start": self._data_array(dataset, "source_row_start"),
                    "Original_source_row_stop": self._data_array(dataset, "source_row_stop"),
                    "Cp_over_T_J_per_mol_K2": cp / temperature,
                    "LowT_fit_value": dataset.processed_data.get("low_t_fit", nan),
                    "Debye_Einstein_fit_J_per_mol_K": dataset.processed_data.get(
                        "debye_einstein_fit", nan
                    ),
                    "Residual_Cp_J_per_mol_K": dataset.processed_data.get(
                        "debye_einstein_residual", nan
                    ),
                    "Residual_Cp_over_T_J_per_mol_K2": dataset.processed_data.get(
                        "debye_einstein_residual", nan
                    )
                    / temperature,
                    "Field_segment": segment_ids,
                    "Temperature_branch": branch_ids,
                },
                metadata=[dataset.display_name, dataset.source_filename],
            )
        except Exception as exc:
            show_error(self, "Heat Capacity Export Error", str(exc))

    def export_figure(self) -> None:
        name, selected_filter = QFileDialog.getSaveFileName(
            self, "Export Heat Capacity Figure", "heat-capacity.png", FIGURE_FILE_FILTERS
        )
        if name:
            try:
                export_figure(
                    resolve_figure_export_path(name, selected_filter),
                    self.build_plot_spec(),
                )
            except Exception as exc:
                show_error(self, "Figure Export Error", str(exc))

    def apply_theme(self, theme: str) -> None:
        apply_plot_theme(self.cp_plot, theme)
        apply_plot_theme(self.ct_plot, theme)
        apply_plot_theme(self.ct_temperature_plot, theme)
        apply_plot_theme(self.residual_widget, theme)
