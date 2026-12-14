"""Interactive MPMS M–T/Curie-Weiss and M–H workspace."""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.export import export_numeric
from materials_data_studio.core.models import Dataset, ModuleType, PlotStyle
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.core.source_io import import_source
from materials_data_studio.core.units import (
    FieldUnit,
    MagnetizationUnit,
)
from materials_data_studio.core.workers import Worker
from materials_data_studio.modules.mpms.curie_weiss import (
    curie_weiss_inverse,
)
from materials_data_studio.modules.mpms.models import FitResult, SweepSegment
from materials_data_studio.modules.mpms.mpms_workflow import MpmsWorkflow
from materials_data_studio.modules.mpms.mt_analysis import (
    split_branches,
)
from materials_data_studio.modules.mpms.parser import parse_mpms_dc
from materials_data_studio.plotting.colors import color_code, qt_color
from materials_data_studio.plotting.matplotlib_backend import (
    FIGURE_FILE_FILTERS,
    export_figure,
    resolve_figure_export_path,
)
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.plotting.pyqtgraph_backend import (
    apply_plot_theme,
    create_plot_widget,
    install_legend_toggle,
    render_plot,
)
from materials_data_studio.plotting.styles import default_plot_style
from materials_data_studio.ui.action_layout import button_role, install_dataset_import
from materials_data_studio.ui.analysis_canvas import (
    AnalysisCanvas,
    ResultsDrawer,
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
from materials_data_studio.ui.tasks import run_task
from materials_data_studio.ui.workspace_layout import (
    WorkspaceSplitter,
    install_workspace,
    set_residual_available,
    with_residual_controls,
)

LOGGER = logging.getLogger(__name__)


class MpmsWidget(QWidget, MpmsWorkflow):
    """Multi-dataset MPMS workspace backed by testable numerical functions."""


    show_results = reveal_results
    _set_result_summary = set_result_summary

    def _selected_segments(self):
        return {
            int(self.segment_list.item(row).data(Qt.ItemDataRole.UserRole))
            for row in range(self.segment_list.count())
            if self.segment_list.item(row).checkState() == Qt.CheckState.Checked
        }

    def _set_residual(self, spec):
        render_plot(self.residual_plot, spec)
        set_residual_available(self.residual_plot, bool(spec.curves))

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
        self.current_spec = PlotSpec("Temperature (K)", "χ⁻¹ (mol Oe emu⁻¹)")
        self.dataset_list = MeasurementTree(state, ModuleType.MPMS)
        self.tabs = QTabWidget()
        self.tabs.setProperty("plotModeTabs", True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setProperty("navigation", "mode")
        self.tabs.tabBar().setExpanding(False)
        self.mt_plot = create_plot_widget(analysis_legend=True)
        self.mh_plot = create_plot_widget(analysis_legend=True)
        self.tabs.addTab(self.mt_plot, "M–T / Curie–Weiss")
        self.tabs.addTab(self.mh_plot, "M–H")
        self._build_controls()
        self.legend_context_actions = [
            install_legend_toggle(
                plot,
                self.legend_enabled.setChecked,
                checked=self.legend_enabled.isChecked(),
            )
            for plot in (self.mt_plot, self.mh_plot)
        ]
        self.legend_enabled.toggled.connect(self._sync_legend_context_actions)
        from materials_data_studio.ui.branch_controls import BranchControls
        self.branch_controls = BranchControls(self.state, {"fit_t_min": self.fit_t_min, "fit_t_max": self.fit_t_max, "mu_eff": self.mu_eff, "chi0": self.chi0, "fix_c": self.fix_c, "fix_chi0": self.fix_chi0})
        self._build_layout()
        from materials_data_studio.ui.analysis_ranges import install_fit_range
        install_fit_range(self.mt_plot, self.fit_t_min, self.fit_t_max)
        self.dataset_list.current_dataset_changed.connect(self._load_selected)
        self.dataset_list.datasets_changed.connect(self.refresh_plot)
        self.tabs.currentChanged.connect(self.refresh_plot)
        self.refresh()

    def _build_controls(self) -> None:
        self.formula = QLineEdit()
        self.molar_mass = QDoubleSpinBox()
        self.molar_mass.setRange(0.000001, 1e7)
        self.molar_mass.setDecimals(6)
        self.molar_mass.setValue(1.0)
        calculate = QPushButton("Calculate Molar Mass")
        calculate.clicked.connect(self._calculate_mass)
        self.apply_sample = QPushButton("Apply Sample Information")
        self.apply_sample.clicked.connect(self._apply_sample_information)
        self.weight_label = QLabel("Sample weight: —")
        self.sample_weight = QDoubleSpinBox()
        self.sample_weight.setRange(0.000001, 1e9)
        self.sample_weight.setDecimals(6)

        self.mt_mode = QComboBox()
        self.mt_mode.addItem("M–T", "moment")
        self.mt_mode.addItem("χ–T", "chi")
        self.mt_mode.addItem("χT–T", "chi_t")
        self.mt_mode.addItem("χ⁻¹–T", "chi_inverse")
        self.mt_mode.setCurrentIndex(self.mt_mode.findData("chi_inverse"))
        self.mt_mode.currentIndexChanged.connect(self.refresh_plot)
        self.manual_split = QSpinBox()
        self.manual_split.setRange(-1, 10_000_000)
        self.manual_split.setSpecialValueText("Automatic")
        self.manual_split.setValue(-1)
        self.manual_split.valueChanged.connect(self._apply_manual_split)
        self.fit_branch = QComboBox()
        self.fit_branch.addItems(["FC", "ZFC"])
        self.fit_t_min = QDoubleSpinBox()
        self.fit_t_min.setRange(-1e6, 1e6)
        self.fit_t_min.setValue(100)
        self.fit_t_max = QDoubleSpinBox()
        self.fit_t_max.setRange(-1e6, 1e6)
        self.fit_t_max.setValue(350)
        self.mu_eff = QDoubleSpinBox()
        self.mu_eff.setRange(0, 1000)
        self.mu_eff.setDecimals(6)
        self.mu_eff.setValue(4.9)
        self.chi0 = QDoubleSpinBox()
        self.chi0.setRange(-1e6, 1e6)
        self.chi0.setDecimals(9)
        self.fix_c = QCheckBox("Fix C")
        self.fix_chi0 = QCheckBox("Fix χ₀")
        run_fit = QPushButton("Run Curie-Weiss Fit")
        button_role(run_fit, "primary")
        run_fit.clicked.connect(self._run_fit)
        self.fit_result = FitResultTable()
        self.residual_plot = create_plot_widget()

        self.field_unit = QComboBox()
        for unit in FieldUnit:
            self.field_unit.addItem(unit.value, unit.value)
        self.magnetization_unit = QComboBox()
        for unit in MagnetizationUnit:
            self.magnetization_unit.addItem(unit.value, unit.value)
        self.center_zero = QCheckBox("Center field around zero")
        self.segment_list = QListWidget()
        self.segment_list.setMinimumHeight(150)
        self.field_unit.currentIndexChanged.connect(self.refresh_plot)
        self.magnetization_unit.currentIndexChanged.connect(self.refresh_plot)
        self.center_zero.toggled.connect(self.refresh_plot)
        self.segment_list.itemChanged.connect(self.refresh_plot)

        self.style_branch = QComboBox()
        self.style_branch.addItems(["ZFC", "FC"])
        self.style_branch.currentTextChanged.connect(self._load_branch_style)
        self.branch_color = ColorButton("#2563EB", choose=False)
        self.branch_color.clicked.connect(self._choose_branch_color)
        self.branch_line_style = StyleCombo("line")
        self.branch_line_style.addItems(["-", "--", ":", "-.", "none"])
        self.branch_line_width = QDoubleSpinBox()
        self.branch_line_width.setRange(0, 20)
        self.branch_line_width.setValue(1.6)
        self.branch_marker = StyleCombo("marker")
        self.branch_marker.addItems(["none", "o", "s", "^", "v", "d", "x", "+"])
        self.branch_marker_size = QDoubleSpinBox()
        self.branch_marker_size.setRange(0, 50)
        self.branch_marker_size.setValue(6)
        self.branch_marker_fill = ColorEdit("#FFFFFF", allow_none=True)
        self.branch_legend = QLineEdit()
        for control in (
            self.branch_line_style,
            self.branch_line_width,
            self.branch_marker,
            self.branch_marker_size,
            self.branch_marker_fill,
            self.branch_legend,
        ):
            if isinstance(control, QComboBox):
                control.currentIndexChanged.connect(self._apply_branch_style)
            elif isinstance(control, (QLineEdit, ColorEdit)):
                control.editingFinished.connect(self._apply_branch_style)
            else:
                control.valueChanged.connect(self._apply_branch_style)
        self.reset_branch_style = QPushButton("Reset Branch Style")
        self.reset_branch_style.clicked.connect(self._reset_branch_style)

        self.legend_enabled = QCheckBox("Show legend")
        self.legend_enabled.setChecked(True)
        self.legend_enabled.toggled.connect(self.refresh_plot)
        self.figure_width = QDoubleSpinBox()
        self.figure_height = QDoubleSpinBox()
        for field, value in ((self.figure_width, 14), (self.figure_height, 10)):
            field.setRange(1, 100)
            field.setValue(value)
        self.figure_dpi = QSpinBox()
        self.figure_dpi.setRange(50, 2400)
        self.figure_dpi.setValue(300)
        self.transparent = QCheckBox("Transparent background")
        self.export_current_view = QCheckBox("Export current view")

    def _build_layout(self) -> None:
        left = QGroupBox("Datasets")
        left_layout = QVBoxLayout(left)
        left_layout.addWidget(self.dataset_list)
        self.plot_stacking = PlotStacking(self.dataset_list, "mpms", self.refresh_plot)
        import_button = QPushButton("Import MPMS Data")
        button_role(import_button, "primary")
        import_button.clicked.connect(self.choose_import_files)
        install_dataset_import(self.dataset_list.toolbar, import_button)

        plot_splitter = QSplitter(Qt.Orientation.Vertical)
        plot_splitter.addWidget(self.tabs)
        plot_splitter.addWidget(self.residual_plot)
        plot_splitter.setSizes([620, 180])
        center = with_residual_controls(plot_splitter, self.residual_plot, "mpms")

        controls = QWidget()
        controls_layout = QVBoxLayout(controls)
        sample_card = QGroupBox("Sample Information")
        sample_card.setProperty("sampleScope", True)
        sample_form = QFormLayout(sample_card)
        sample_form.addRow(self.weight_label)
        sample_form.addRow("Sample weight (mg)", self.sample_weight)
        sample_form.addRow("Formula", self.formula)
        sample_form.addRow("Molar mass (g/mol)", self.molar_mass)
        calculate = QPushButton("Calculate Molar Mass")
        calculate.clicked.connect(self._calculate_mass)
        sample_form.addRow(calculate)
        sample_form.addRow(self.apply_sample)

        mt_card = QGroupBox("M–T and Curie-Weiss")
        mt_form = QFormLayout(mt_card)
        display_card = QGroupBox("M–T display")
        QFormLayout(display_card).addRow("Plot", self.mt_mode)
        self.manual_split.hide()
        self.fit_branch.hide()
        mt_form.addRow("T min (K)", self.fit_t_min)
        mt_form.addRow("T max (K)", self.fit_t_max)
        mt_form.addRow("Initial μ_eff", self.mu_eff)
        mt_form.addRow("Initial χ₀", self.chi0)
        fixed_row = QHBoxLayout()
        fixed_row.addWidget(self.fix_c)
        fixed_row.addWidget(self.fix_chi0)
        mt_form.addRow(fixed_row)
        run_fit = QPushButton("Run Curie-Weiss Fit")
        button_role(run_fit, "primary")
        run_fit.clicked.connect(self._run_fit)
        mt_form.addRow(run_fit)
        clear_fit = QPushButton("Clear fit result")
        clear_fit.clicked.connect(self._clear_fit)
        mt_form.addRow(clear_fit)

        mh_card = QGroupBox("M–H Sweeps")
        mh_form = QFormLayout(mh_card)
        mh_form.addRow("Field unit", self.field_unit)
        mh_form.addRow("Vertical unit", self.magnetization_unit)
        mh_form.addRow(self.center_zero)
        self.segment_list.hide()
        style_card = QGroupBox("ZFC / FC Style")
        style_form = QFormLayout(style_card)
        self.style_branch.hide()
        style_form.addRow("Color", self.branch_color)
        style_form.addRow("Line style", self.branch_line_style)
        style_form.addRow("Line width", self.branch_line_width)
        style_form.addRow("Marker", self.branch_marker)
        style_form.addRow("Marker size", self.branch_marker_size)
        style_form.addRow("Marker fill", self.branch_marker_fill)
        style_form.addRow("Legend text", self.branch_legend)
        style_form.addRow(self.reset_branch_style)
        figure_card = QGroupBox("Export")
        figure_form = QFormLayout(figure_card)
        figure_form.addRow("Width (cm)", self.figure_width)
        figure_form.addRow("Height (cm)", self.figure_height)
        figure_form.addRow("DPI", self.figure_dpi)
        figure_form.addRow(self.transparent)
        figure_form.addRow(self.export_current_view)
        controls_layout.addWidget(sample_card)
        controls_layout.addWidget(mt_card)
        controls_layout.addWidget(style_card)
        controls_layout.addWidget(figure_card)
        controls_layout.addStretch(1)
        controls_scroll = QScrollArea()
        controls_scroll.setWidgetResizable(True)
        install_settings_panel(controls_scroll, controls, "mpms", "File-shared sample", sections={
            mt_card: "Analysis",
            style_card: "Style", figure_card: "Export",
        })

        splitter = WorkspaceSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(left)
        splitter.addWidget(center)
        splitter.addWidget(controls_scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 4)
        splitter.setStretchFactor(2, 1)
        splitter.setSizes([280, 900, 340])
        self.splitter = splitter
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        install_workspace(layout, splitter, "mpms", results=[("Curie–Weiss", self.fit_result)])
        canvas = splitter.widget(1)
        if isinstance(canvas, AnalysisCanvas):
            canvas.set_legend(self.legend_enabled)
            canvas.set_plot_mode(self.tabs)
            row = canvas.add_plot_settings(display_card, mh_card, visible_when={
                self.mt_mode: lambda: self.tabs.currentIndex() == 0,
                self.field_unit: lambda: self.tabs.currentIndex() == 1,
                self.magnetization_unit: lambda: self.tabs.currentIndex() == 1,
                self.center_zero: lambda: self.tabs.currentIndex() == 1,
            }, choices={self.mt_mode: ("M", "χ", "χT", "χ⁻¹"), self.field_unit: None,
                        self.magnetization_unit: ("emu", "emu/g", "emu/mol", "μB/f.u.")})
            self.tabs.currentChanged.connect(row.refresh)
            from materials_data_studio.ui.action_layout import icon_action
            drawer = canvas.findChild(ResultsDrawer)
            if drawer is not None:
                drawer.add_header_action(icon_action("Export Analysis Log", "export", self.export_analysis_log))

    def choose_import_files(self) -> None:
        """Open a multi-file MPMS chooser."""
        names, _ = QFileDialog.getOpenFileNames(
            self,
            "Import MPMS Data",
            "",
            "MPMS data (*.dat *.dc.dat);;All files (*)",
        )
        if names:
            self.import_files([Path(name) for name in names])

    def import_files(self, paths: list[Path]) -> None:
        """Import MPMS datasets without letting one failure affect existing data."""
        for path in paths:
            run_task(
                self,
                f"Import {path.name}",
                lambda source=path: import_source(source, parse_mpms_dc),
                lambda result, source=path: self._finish_import(source, result),
                state=self.state,
            )

    def _import_error(self, path: Path, message: str, traceback_text: str) -> None:
        LOGGER.error("Import failed for %s: %s\n%s", path, message, traceback_text)
        show_error(self, "MPMS Import Error", f"{path.name}: {message}")

    def _load_selected(self, dataset: Dataset | None) -> None:
        self.branch_controls.load(dataset)
        dataset_context(self, dataset)
        from materials_data_studio.ui.branch_controls import branch_context
        branch_context(self, dataset)
        if dataset is None:
            render_plot(self.residual_plot, PlotSpec("Temperature (K)", "Residual", legend_enabled=False))
            set_residual_available(self.residual_plot, False)
            self.fit_result.clear()
            return
        controls = (self.formula, self.molar_mass, self.manual_split)
        for control in controls:
            control.blockSignals(True)
        self.weight_label.setText(
            f"Sample weight: {float(dataset.metadata['sample_weight_mg']):g} mg"
        )
        self.sample_weight.setValue(float(dataset.metadata.get("sample_weight_mg", 1)))
        self.formula.setText(str(dataset.metadata.get("formula", "")))
        self.molar_mass.setValue(float(dataset.metadata.get("molar_mass_g_mol", 1.0)))
        manual = dataset.metadata.get("manual_split_index")
        self.manual_split.setMaximum(len(dataset.raw_data["temperature_k"]) - 1)
        self.manual_split.setValue(-1 if manual is None else int(manual))
        for control in controls:
            control.blockSignals(False)
        fit_data = dataset.analysis_results.get("curie_weiss_fit")
        self._show_curie_result(FitResult(**fit_data) if isinstance(fit_data, dict) else None)
        self._load_segments(dataset)
        self._load_branch_style()
        residual_curves = []
        if isinstance(fit_data, dict):
            result = FitResult(**fit_data)
            temperature = np.asarray(dataset.raw_data["temperature_k"], dtype=float)
            _, inverse = self._cached_susceptibility(dataset.raw_data["moment_emu"], dataset.raw_data["field_oe"],
                sample_weight_mg=float(dataset.metadata["sample_weight_mg"]), molar_mass_g_mol=float(dataset.metadata["molar_mass_g_mol"]))
            if not dataset.metadata.get("measurement_parent"):
                position = 1 if result.branch == "FC" else 0
                split = self._split_for(dataset)
                temperature = np.asarray(split_branches(temperature, split)[position], dtype=float)
                inverse = np.asarray(split_branches(inverse, split)[position], dtype=float)
            mask = (temperature >= result.t_min) & (temperature <= result.t_max)
            residual_curves = [CurveSpec(temperature[mask], inverse[mask] - curie_weiss_inverse(temperature[mask], result.c, result.theta, result.chi0), "Residual", PlotStyle(color="#475569", marker="o", line_style="none"))]
        render_plot(self.residual_plot, PlotSpec("Temperature (K)", "Residual", residual_curves, legend_enabled=False))
        set_residual_available(self.residual_plot, bool(residual_curves))
        self.refresh_plot()

    def _apply_manual_split(self, value: int) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        from materials_data_studio.core.processing import invalidate_results
        if dataset.metadata.get("manual_split_index") == (None if value < 0 else value):
            return
        invalidate_results(dataset, "ZFC/FC boundary changed")
        self.fit_result.clear()
        dataset.metadata["manual_split_index"] = None if value < 0 else value
        self.state.modified = True
        self.refresh_plot()

    def _load_branch_style(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        style = self._branch_style(dataset, self.style_branch.currentText())
        controls = (
            self.branch_line_style,
            self.branch_line_width,
            self.branch_marker,
            self.branch_marker_size,
            self.branch_marker_fill,
            self.branch_legend,
        )
        for control in controls:
            control.blockSignals(True)
        self.branch_line_style.setCurrentText(style.line_style)
        self.branch_line_width.setValue(style.line_width)
        self.branch_marker.setCurrentText(style.marker)
        self.branch_marker_size.setValue(style.marker_size)
        self.branch_marker_fill.setText(style.marker_fill_color or "none")
        self.branch_legend.setText(
            style.legend_text or f"{dataset.display_name} {self.style_branch.currentText()}"
        )
        self.branch_color.set_color(style.color)
        for control in controls:
            control.blockSignals(False)

    def _apply_branch_style(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        branch = self.style_branch.currentText()
        style = self._branch_style(dataset, branch)
        style.line_style = self.branch_line_style.currentText()
        style.line_width = self.branch_line_width.value()
        style.marker = self.branch_marker.currentText()
        style.marker_size = self.branch_marker_size.value()
        fill = self.branch_marker_fill.text().strip()
        style.marker_fill_color = None if fill.lower() == "none" else fill
        style.legend_text = self.branch_legend.text().strip()
        dataset.metadata[f"{branch.lower()}_style"] = style.to_dict()
        if dataset.metadata.get("measurement_parent") or dataset.metadata.get("fit_model"):
            dataset.plot_style = style
        self.state.modified = True
        self.dataset_list.refresh_style_indicators()
        self.refresh_plot()

    def _choose_branch_color(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        branch = self.style_branch.currentText()
        style = self._branch_style(dataset, branch)
        color = get_plot_color(qt_color(style.color), self)
        if color.isValid():
            style.color = color_code(color)
            dataset.metadata[f"{branch.lower()}_style"] = style.to_dict()
            if dataset.metadata.get("measurement_parent") or dataset.metadata.get("fit_model"):
                dataset.plot_style = style
            self.branch_color.set_color(color_code(color))
            self.state.modified = True
            self.dataset_list.refresh_style_indicators()
            self.refresh_plot()

    def _reset_branch_style(self) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        branch = self.style_branch.currentText()
        if dataset.metadata.get("measurement_parent") or dataset.metadata.get("fit_model"):
            dataset.plot_style = default_plot_style(dataset.plot_order, dataset.display_name)
        dataset.metadata.pop(f"{branch.lower()}_style", None)
        self._load_branch_style()
        self.state.modified = True
        self.dataset_list.refresh_style_indicators()
        self.refresh_plot()

    def _load_segments(self, dataset: Dataset) -> None:
        self.segment_list.blockSignals(True)
        self.segment_list.clear()
        for index, data in enumerate(dataset.metadata.get("sweep_segments", [])):
            segment = SweepSegment(**data)
            item = QListWidgetItem(
                f"{segment.nominal_temperature_k:.2f} K · {segment.direction} · "
                f"cycle {segment.cycle_index + 1}"
            )
            item.setData(Qt.ItemDataRole.UserRole, index)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.segment_list.addItem(item)
        self.segment_list.blockSignals(False)

    def refresh_plot(self) -> None:
        """Refresh the active MPMS sub-tab."""
        if self.tabs.currentIndex() == 0:
            self.current_spec = self._mt_spec()
            render_plot(self.mt_plot, self.current_spec)
            dataset = self.dataset_list.current_dataset()
            if dataset is not None and not any(dataset.metadata.get(key) for key in ("fit_model", "measurement_container", "measurement_parent")):
                split = self._split_for(dataset)
                temperature = dataset.raw_data["temperature_k"]
                if len(temperature):
                    self.mt_plot.addItem(
                        pg.InfiniteLine(
                            pos=float(temperature[split.active_index]),
                            angle=90,
                            pen=pg.mkPen("#94A3B8", style=Qt.PenStyle.DotLine),
                            label="ZFC/FC split",
                        )
                    )
        else:
            self.current_spec = self._mh_spec()
            render_plot(self.mh_plot, self.current_spec)
        residual = getattr(self.residual_plot, "_materials_plot_spec", None)
        # Curie-Weiss minimizes residuals in inverse susceptibility.
        available = (self.tabs.currentIndex() == 0 and self.mt_mode.currentData() != "chi_t"
                     and isinstance(residual, PlotSpec) and bool(residual.curves))
        if available:
            from materials_data_studio.plotting.pyqtgraph_backend import link_residual_plot

            link_residual_plot(self.mt_plot, self.residual_plot)
        set_residual_available(self.residual_plot, available)
        self.dataset_list.refresh_diagnostics()

    def _sync_legend_context_actions(self, checked: bool) -> None:
        for action in self.legend_context_actions:
            action.blockSignals(True)
            action.setChecked(checked)
            action.blockSignals(False)

    def apply_theme(self, theme: str) -> None:
        """Apply the selected theme to every MPMS plot scene."""
        for plot in (self.mt_plot, self.mh_plot, self.residual_plot):
            apply_plot_theme(plot, theme)

    def refresh(self) -> None:
        """Refresh controls and plots after state replacement."""
        self.dataset_list.refresh()
        self._load_selected(self.dataset_list.current_dataset())
        self.refresh_plot()

    def export_data(self) -> None:
        """Export active plot data with explicit units."""
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            show_warning(self, "Export Data", "Select an MPMS dataset first.")
            return
        path_text, _ = QFileDialog.getSaveFileName(
            self,
            "Export MPMS Data",
            f"{dataset.display_name}.tsv",
            "Tab-separated (*.dat *.tsv);;CSV (*.csv);;Igor Text Wave (*.itx)",
        )
        if not path_text:
            return
        try:
            columns = {
                "Temperature_K": dataset.raw_data["temperature_k"],
                "Field_Oe": dataset.raw_data["field_oe"],
                "Moment_emu": dataset.raw_data["moment_emu"],
            }
            susceptibility, inverse = self._cached_susceptibility(
                dataset.raw_data["moment_emu"],
                dataset.raw_data["field_oe"],
                sample_weight_mg=float(dataset.metadata["sample_weight_mg"]),
                molar_mass_g_mol=float(dataset.metadata.get("molar_mass_g_mol", 1.0)),
            )
            columns["Chi_emu_mol_Oe"] = susceptibility
            columns["ChiInv_mol_Oe_emu"] = inverse
            split = self._split_for(dataset)
            branch_flag = np.zeros(len(inverse), dtype=float)
            branch_flag[split.active_index + 1 :] = 1
            columns["ZFC_0_FC_1"] = branch_flag
            fit_data = dataset.analysis_results.get("curie_weiss_fit")
            if isinstance(fit_data, dict):
                result = FitResult(**fit_data)
                columns["Fit_value"] = curie_weiss_inverse(
                    dataset.raw_data["temperature_k"],
                    result.c,
                    result.theta,
                    result.chi0,
                )
            export_numeric(Path(path_text), columns, metadata=[dataset.display_name])
        except Exception as exc:
            show_error(self, "Export Error", str(exc))

    def export_figure(self) -> None:
        """Export the active MPMS plot with Matplotlib."""
        path_text, selected_filter = QFileDialog.getSaveFileName(
            self,
            "Export MPMS Figure",
            "mpms-plot.png",
            FIGURE_FILE_FILTERS,
        )
        if path_text:
            try:
                spec = self.current_spec
                if self.export_current_view.isChecked():
                    active_plot = self.mt_plot if self.tabs.currentIndex() == 0 else self.mh_plot
                    x_range, y_range = active_plot.viewRange()
                    spec = dataclasses.replace(
                        spec,
                        x_range=(float(x_range[0]), float(x_range[1])),
                        y_range=(float(y_range[0]), float(y_range[1])),
                    )
                export_figure(resolve_figure_export_path(path_text, selected_filter), spec)
            except Exception as exc:
                show_error(self, "Figure Export Error", str(exc))

    def export_analysis_log(self) -> None:
        """Export selected sample, split, warnings, and fit provenance as text."""
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            show_warning(self, "Analysis Log", "Select an MPMS dataset first.")
            return
        name, _ = QFileDialog.getSaveFileName(
            self,
            "Export Analysis Log",
            f"{dataset.display_name}.log",
            "Analysis log (*.log *.txt)",
        )
        if not name:
            return
        split = self._split_for(dataset)
        lines = [
            "=== Materials Data Studio MPMS Analysis Log ===",
            f"Dataset: {dataset.display_name}",
            f"Source: {dataset.source_filename}",
            f"Source SHA-256: {dataset.source_hash}",
            f"Sample weight (mg): {dataset.metadata['sample_weight_mg']}",
            f"Formula: {dataset.metadata.get('formula', '')}",
            f"Molar mass (g/mol): {dataset.metadata.get('molar_mass_g_mol', '')}",
            f"Automatic ZFC/FC split row: {split.automatic_index}",
            f"Manual ZFC/FC split row: {split.manual_index}",
            "",
            "[Warnings]",
            *(dataset.warnings or ["None"]),
            "",
            "[Curie-Weiss fit]",
        ]
        fit_data = dataset.analysis_results.get("curie_weiss_fit")
        lines.extend(
            FitResult(**fit_data).to_text().splitlines()
            if isinstance(fit_data, dict)
            else ["Fit was not performed."]
        )
        try:
            Path(name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError as exc:
            show_error(self, "Analysis Log Error", str(exc))
