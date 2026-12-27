"""Analysis state for the SwiftUI service, using the same workflows as the desktop."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from materials_data_studio.core.measurement_branches import branch_controls, ensure_hierarchies
from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.macos_fields import (
    Choice,
    Field,
    Flag,
    Integer,
    ResultTable,
    SavedLayout,
    Scalar,
    Text,
    run_task,
)
from materials_data_studio.modules.mpms.mpms_workflow import MpmsModuleState, MpmsWorkflow
from materials_data_studio.modules.ppms.generic_workflow import GenericWorkflow
from materials_data_studio.modules.ppms.heat_workflow import HeatWorkflow
from materials_data_studio.modules.ppms.transport_workflow import TransportWorkflow
from materials_data_studio.modules.xrd.display_cache import DisplayDataCache
from materials_data_studio.modules.xrd.xrd_workflow import XrdModuleState, XrdWorkflow
from materials_data_studio.plotting.plot_spec import PlotSpec
from materials_data_studio.plotting.stacking import StackingWorkflow


class Stacking(StackingWorkflow):
    def __init__(self):
        self.mode = Choice([("None", "none"), ("Constant", "constant"), ("Automatic", "automatic")])
        self.step = Scalar(1.0, 0, 1.e12, 6)


class Selection:
    def __init__(self, state: ProjectState, module: ModuleType, kind: str | None):
        self.state, self.module, self.kind = state, module, kind
        self.key = f"measurement_selection/{module.value}/{kind or ''}"
        self.selected = state.axis_settings.get(self.key)

    def datasets(self) -> list[Dataset]:
        return sorted((d for d in self.state.datasets if d.module_type == self.module
                       and (self.kind is None or d.metadata.get("ppms_kind") == self.kind)),
                      key=lambda d: d.plot_order)

    def current_dataset(self) -> Dataset | None:
        rows = [d for d in self.datasets() if not d.metadata.get("measurement_container")]
        return next((d for d in rows if d.dataset_id == self.selected), rows[0] if rows else None)

    def select(self, identity: str) -> None:
        if not any(d.dataset_id == identity and not d.metadata.get("measurement_container") for d in self.datasets()):
            raise ValueError("This dataset is unavailable in the selected view.")
        self.selected = identity
        if self.module != ModuleType.XRD:
            self.state.axis_settings[self.key] = identity

    def refresh(self) -> None:
        """datasets() reads the live project, including newly saved fits."""

    def refresh_diagnostics(self) -> None:
        # The protocol reads diagnostics from the dataset on every snapshot.
        pass


class Analysis:
    def _set_result_summary(self, dataset) -> None:
        """SwiftUI displays the active dataset alongside the result table."""

    def show_results(self, index: int) -> None:
        """SwiftUI reads all result fields from the next workspace snapshot."""

    kind: str | None = None
    module = ModuleType.PPMS

    def __init__(self, state: ProjectState):
        self.state = state
        self.dataset_list = Selection(state, self.module, self.kind)
        self.splitter = SavedLayout()
        self.plot_stacking = Stacking()
        self.stack_mode = self.plot_stacking.mode
        self.stack_step = self.plot_stacking.step
        self.current_spec: PlotSpec | None = None
        self.residual: PlotSpec | None = None
        self._state: dict[str, Any] = {}
        self.export_current_view = Flag(False)
        self._branch_defaults: dict[str, Any] = {}

    def branch_values(self) -> dict[str, Any]:
        values = {}
        for key, control in branch_controls(self, self.kind or self.module.value).items():
            if isinstance(control, Choice):
                values[key] = control.currentIndex()
            elif isinstance(control, Flag):
                values[key] = control.isChecked()
            elif isinstance(control, Text):
                values[key] = control.text()
            else:
                values[key] = control.value()
        return values

    def save_branch(self, key: str) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is not None and dataset.metadata.get("measurement_parent") and key in self._branch_defaults:
            dataset.metadata["branch_analysis_controls"] = self.branch_values()

    def load_branch(self, dataset: Dataset) -> None:
        if not dataset.metadata.get("measurement_parent"):
            return
        saved = dataset.metadata.get("branch_analysis_controls", {})
        for key, control in branch_controls(self, self.kind or self.module.value).items():
            value = saved.get(key, self._branch_defaults[key])
            if isinstance(control, Choice):
                control.setCurrentIndex(int(value))
            elif isinstance(control, Flag):
                control.setChecked(bool(value))
            elif isinstance(control, Text):
                control.setText(str(value))
            else:
                control.setValue(float(value))

    def refresh(self) -> None:
        if self.module != ModuleType.XRD:
            ensure_hierarchies(self.state, self.module, self.kind)
        dataset = self.dataset_list.current_dataset()
        if dataset:
            self.load_branch(dataset)
            self._load_selected(dataset)
        self.refresh_plot()

    def _load_selected(self, dataset: Dataset) -> None:
        raise NotImplementedError

    def refresh_plot(self) -> None:
        raise NotImplementedError

    def changed(self, name: str) -> None:
        self.refresh_plot()

    def _report_error(self, title, message):
        raise ValueError(message)

    _report_warning = _report_error

    def _import_error(self, path, message, trace):
        raise ValueError(message)

    _run_task = run_task


class Diffraction(Analysis, XrdWorkflow, XrdModuleState):
    module = ModuleType.XRD

    def __init__(self, state: ProjectState):
        super().__init__(state)
        self.widget = self
        self._display_data_cache = DisplayDataCache()
        self._live_cif_previews = {}
        self._occupancy_preview_models = {}
        self._peak_fitting_window: Any = None
        self.sequence_settings: dict = {}
        self.peak_settings: dict = {}
        self.search_settings: dict = {}
        self.compatibility_warning = Text()
        self.background_enabled = Flag(False)
        self.particle_size = Scalar(0, 0, 100000, 2)
        self.isotropic_strain = Scalar(0, 0, 20, 4)
        self.orientation_enabled = Flag(False)
        self.orientation_geometry = Choice([("Plates", "plates"), ("Needles", "needles")])
        self.orientation_h, self.orientation_k, self.orientation_l = (Integer(i, -99, 99) for i in (0, 0, 1))
        self.orientation_hkl = [self.orientation_h, self.orientation_k, self.orientation_l]
        self.orientation_alignment = Scalar(1, 0.1, 1, 3)
        self._phase_label_jobs = set()
        self.phase_lift = Scalar(2, 0, 1000, 2)
        self.phase_tick_offset = Scalar(6, -1000, 1000, 2)
        self.phase_label_enabled = Flag(False)
        self.phase_label_formula = Flag(False)
        self.phase_label_all = Flag(False)
        self.phase_label_size = Scalar(10, 3, 99, 2)
        self.phase_label_angle = Scalar(90, -360, 360, 2)
        self.phase_label_font = Text("Arial")
        self.phase_label_color = Text("#334155")
        self.arpls_smoothness = Scalar(1e5, 1, 1e15, 1)
        self.arpls_ratio = Scalar(0.01, 1e-6, 0.5, 6)
        self.arpls_iterations = Integer(50, 1, 1000)
        self.display_axis = Choice([('2θ (deg)', 'two_theta'), ('d (Å)', 'd_spacing'), ('1/d (Å⁻¹)', 'inverse_d'), ('TOF', 'tof'), ('Q (Å⁻¹)', 'q')])
        self.figure_dpi = Integer(300, 50, 2400)
        self.figure_height = Scalar(10.0, 1.0, 100.0, 2)
        self.figure_width = Scalar(14.0, 1.0, 100.0, 2)
        self.legend_enabled = Flag(True)
        self.log_y_axis = Flag(False)
        self.normalization = Choice([('No normalization', 'none'), ('Maximum = 1', 'max_1'), ('Maximum = 100', 'max_100'), ('Integrated area', 'area')])
        self.offset = Scalar(0.0, -1000000000000.0, 1000000000000.0, 6)
        self.scale = Scalar(1.0, -1000000000.0, 1000000000.0, 6)
        self.stacking = Choice([('No stacking', 'none'), ('Constant offset', 'constant'), ('Automatic offset', 'automatic'), ('Individual offsets', 'individual')])
        self.stacking_offset = Scalar(100.0, -1000000000000.0, 1000000000000.0, 2)
        self.transparent = Flag(False)
        self.wavelength = Scalar(1.540598, 0.01, 10.0, 6)
        self.difa = Scalar(0, -1e12, 1e12, 6)
        self.difc = Scalar(0, -1e12, 1e12, 6)
        self.tzero = Scalar(0, -1e12, 1e12, 6)
        self.wavelength_preset = Choice(['Cu Kα1/2', 'Cu Kα1', 'Cu Kα average', 'Mo Kα1', 'Co Kα1', 'Fe Kα1', 'Cr Kα1', 'Ag Kα1', 'Custom'])

    def _load_selected(self, dataset: Dataset) -> None:
        meta = dataset.metadata
        self.background_enabled.setChecked(bool(meta.get("background_enabled")))
        self.arpls_smoothness.setValue(meta.get("arpls_smoothness", 1e5))
        self.arpls_ratio.setValue(meta.get("arpls_convergence_ratio", .01))
        self.arpls_iterations.setValue(meta.get("arpls_max_iterations", 50))
        self.particle_size.setValue(meta.get("particle_size_nm", 0))
        self.isotropic_strain.setValue(meta.get("isotropic_strain_percent", 0))
        self.orientation_enabled.setChecked(bool(meta.get("preferred_orientation")))
        self.orientation_geometry.setCurrentIndex(int(meta.get("orientation_geometry") == "needles"))
        for control, value in zip(self.orientation_hkl, meta.get("orientation_hkl", (0, 0, 1)), strict=True):
            control.setValue(value)
        self.orientation_alignment.setValue(meta.get("orientation_alignment", 1))
        self.phase_lift.setValue(meta.get("marker_lift_percent", 2))
        self.phase_tick_offset.setValue(meta.get("tick_offset_percent", 6))
        for key in ("phase_label_enabled", "phase_label_formula", "phase_label_all"):
            getattr(self, key).setChecked(bool(meta.get(key)))
        self.phase_label_font.setText(meta.get("phase_label_font") or "Arial")
        self.phase_label_color.setText(meta.get("phase_label_color", "#334155"))
        self.phase_label_size.setValue(meta.get("phase_label_size", 10))
        self.phase_label_angle.setValue(meta.get("phase_label_angle", 90))
        self.scale.setValue(meta.get("scale", 1.0))
        self.offset.setValue(meta.get("offset", 0.0))
        self.normalization.setCurrentIndex(self.normalization.findData(meta.get("normalization", "none")))
        calibration = meta.get("tof_calibration")
        for name in ("difa", "difc", "tzero"):
            getattr(self, name).setValue(calibration.get(name, 0.) if isinstance(calibration, dict) else 0.)
        self.wavelength.setValue(meta.get("wavelength_a", 1.540598))
        self.wavelength_preset.setCurrentText(meta.get("radiation", "Custom"))

    def refresh_plot(self) -> None:
        self.current_spec = self.build_plot_spec()

    def changed(self, name: str) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset and name == "background_enabled":
            self._toggle_background(dataset, self.background_enabled.isChecked())
            return
        if dataset and (name.startswith("orientation_") or name in {"particle_size", "isotropic_strain"}):
            self._update_profile(dataset)
            return
        if dataset and name.startswith("phase_"):
            control = getattr(self, name)
            key = {"phase_lift": "marker_lift_percent", "phase_tick_offset": "tick_offset_percent"}.get(name, name)
            dataset.metadata[key] = (control.isChecked() if isinstance(control, Flag) else
                                     control.text() if isinstance(control, Text) else control.value())
            self.state.modified = True
        if name == "log_y_axis":
            log = self.log_y_axis.isChecked()
            self.stacking.items[1:3] = [("Constant multiplier" if log else "Constant offset", "constant"),
                                        ("Automatic multiplier" if log else "Automatic offset", "automatic")]
            self.stacking_offset.low = 1.0 if log else -1e12
            self.stacking_offset.setValue(self.stacking_offset.value())
        if dataset is not None and name in {"difa", "difc", "tzero"}:
            dataset.metadata["tof_calibration"] = {key: getattr(self, key).value() for key in ("difa", "difc", "tzero")}
        if name == "wavelength_preset":
            from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A

            value = WAVELENGTH_PRESETS_A[self.wavelength_preset.currentText()]
            if value is not None:
                self.wavelength.setValue(value)
        if dataset is not None and name in {"wavelength", "wavelength_preset", "normalization", "scale", "offset"}:
            if name == "wavelength":
                self.wavelength_preset.setCurrentText("Custom")
            dataset.metadata.update(wavelength_a=self.wavelength.value(), radiation=self.wavelength_preset.currentText(),
                                    normalization=self.normalization.currentData(), scale=self.scale.value(), offset=self.offset.value())
            if name in {"wavelength", "wavelength_preset"} and dataset.metadata.get("is_simulated_phase"):
                self._recalculate_cif_dataset(dataset, show_progress=False)
        self.refresh_plot()

    def _profile_cell(self):
        from dataclasses import astuple

        from materials_data_studio.modules.xrd.cif_backend import CifDocument, extract_cif_tables

        dataset = self.dataset_list.current_dataset()
        if not dataset or not self.orientation_enabled.isChecked():
            return ()
        text = dataset.metadata["edited_cif"]
        return astuple(extract_cif_tables(CifDocument(Path(dataset.source_filename), text, text))[0])

    def _refresh_live_plot_data(self):
        self.refresh_plot()

    def experimental(self):
        dataset = self.dataset_list.current_dataset()
        return bool(dataset and not dataset.metadata.get("is_simulated_phase") and not dataset.metadata.get("phase_annotation"))

    def estimate_background(self, dataset, on_error):
        from threading import Event

        from materials_data_studio.modules.xrd.background import arpls_background

        values = dataset.array("intensity")
        options: dict[str, Any] = dict(smoothness=self.arpls_smoothness.value(), convergence_ratio=self.arpls_ratio.value(),
                       max_iterations=self.arpls_iterations.value())
        stop = Event()

        def accept(background):
            self.background_enabled.setChecked(False)
            self._store_background(dataset, background, options)

        return run_task(self, "Estimate arPLS background",
                        lambda: arpls_background(values, **options, cancel_event=stop),
                        accept, cancelled=stop, on_error=on_error)

    def _queue_cif(self, path: Path, document, settings, **kwargs):
        from materials_data_studio.modules.xrd.simulation import simulate_cif
        pattern = simulate_cif(document, **{k: settings[k] for k in (
            "wavelength_a", "two_theta_range", "fwhm_deg", "profile_step_deg", "radiation")})
        self._finish_cif_import(path, document, settings, pattern)

    def restore_sequence_state(self, saved):
        self.sequence_settings = saved

    def sequence_state(self):
        return self.sequence_settings

    def restore_peak_fitting_state(self, saved):
        self.peak_settings = saved

    def restore_phase_search_state(self, saved):
        self.search_settings = saved

    def peak_fitting_state(self):
        return self.peak_settings

    def phase_search_state(self):
        return self.search_settings


class Magnetization(Analysis, MpmsWorkflow, MpmsModuleState):
    module = ModuleType.MPMS

    def __init__(self, state: ProjectState):
        super().__init__(state)
        self.widget = self
        self.tabs = Choice(["M–T / Curie–Weiss", "M–H"])
        self.fit_result = ResultTable()
        self.center_zero = Flag(False)
        self.chi0 = Scalar(0.0, -1000000.0, 1000000.0, 9)
        self.field_unit = Choice([('Oe', 'Oe'), ('kOe', 'kOe'), ('T', 'T')])
        self.figure_dpi = Integer(300, 50, 2400)
        self.figure_height = Scalar(10.0, 1.0, 100.0, 2)
        self.figure_width = Scalar(14.0, 1.0, 100.0, 2)
        self.fit_branch = Choice(['FC', 'ZFC'])
        self.fit_t_max = Scalar(350.0, -1000000.0, 1000000.0, 2)
        self.fit_t_min = Scalar(100.0, -1000000.0, 1000000.0, 2)
        self.fix_c = Flag(False)
        self.fix_chi0 = Flag(False)
        self.formula = Text('')
        self.legend_enabled = Flag(True)
        self.magnetization_unit = Choice([('emu', 'emu'), ('emu/g', 'emu/g'), ('emu/mol', 'emu/mol'), ('mu_B/f.u.', 'mu_B/f.u.')])
        self.molar_mass = Scalar(1.0, 1e-06, 10000000.0, 6)
        self.mt_mode = Choice([('M–T', 'moment'), ('χ–T', 'chi'), ('χT–T', 'chi_t'), ('χ⁻¹–T', 'chi_inverse')], index=3)
        self.mu_eff = Scalar(4.9, 0.0, 1000.0, 6)
        self.sample_weight = Scalar(1e-06, 1e-06, 1000000000.0, 6)
        self.transparent = Flag(False)
        self._branch_defaults = self.branch_values()

    def _load_selected(self, dataset: Dataset) -> None:
        self.sample_weight.setValue(dataset.metadata.get("sample_weight_mg", 1.0))
        self.formula.setText(dataset.metadata.get("formula", ""))
        self.molar_mass.setValue(dataset.metadata.get("molar_mass_g_mol", 1.0))
        self.fit_branch.setEnabled(not bool(dataset.metadata.get("measurement_parent")))
        self._restore_fit(dataset)

    def _selected_segments(self):
        dataset = self.dataset_list.current_dataset()
        return range(len(dataset.metadata.get("sweep_segments", []))) if dataset else range(0)

    def _set_residual(self, spec):
        self.residual = spec

    def refresh_plot(self) -> None:
        self.current_spec = self._mt_spec() if self.tabs.currentIndex() == 0 else self._mh_spec()


class Heat(Analysis, HeatWorkflow):
    kind = "heat_capacity"

    def __init__(self, state: ProjectState):
        super().__init__(state)
        self.low_result, self.de_result, self.entropy_result = ResultTable(), ResultTable(), ResultTable()
        self.run_low, self.run_de = Field(), Field()
        self.atoms = Scalar(1.0, 0.0, 1000000.0, 4)
        self.constrain_atoms = Flag(True)
        self.de_max = Scalar(300.0, 0.001, 100000.0, 4)
        self.de_min = Scalar(2.0, 0.001, 100000.0, 4)
        self.de_weighted = Flag(False)
        self.einstein_terms = Choice([('0', 0), ('1', 1), ('2', 2)], 2)
        self.entropy_max = Scalar(300.0, 0.001, 100000.0, 4)
        self.entropy_min = Scalar(2.0, 0.001, 100000.0, 4)
        self.excluded_ranges = Text('')
        self.figure_dpi = Integer(300, 72, 1200)
        self.figure_height = Scalar(11.0, 4.0, 60.0, 2)
        self.figure_width = Scalar(16.0, 4.0, 60.0, 2)
        self.fix_gamma = Flag(False)
        self.fix_low_gamma = Flag(False)
        self.fix_theta_d = Flag(False)
        self.fix_theta_e1 = Flag(False)
        self.fix_theta_e2 = Flag(False)
        self.fix_weight_d = Flag(False)
        self.fix_weight_e1 = Flag(False)
        self.fix_weight_e2 = Flag(False)
        self.formula = Text('')
        self.gamma = Scalar(0.0, 0.0, 100000.0, 8)
        self.legend = Flag(True)
        self.log_y = Flag(False)
        self.low_max = Scalar(10.0, 0.001, 100000.0, 4)
        self.low_min = Scalar(2.0, 0.001, 100000.0, 4)
        self.low_weighted = Flag(False)
        self.mass = Scalar(1.0, 0.0, 1000000000.0, 6)
        self.molar_mass = Scalar(1.0, 0.0, 1000000000.0, 6)
        self.plot_mode = Choice([('Cp vs T', 'cp_t'), ('C/T vs T²', 'cp_over_t'), ('C/T vs T', 'cp_over_t_linear')])
        self.plot_tabs = Choice(['Cp–T', 'Cp/T–T²', 'Cp/T–T'])
        self.show_de_residual = Flag(True)
        self.show_low_residual = Flag(False)
        self.theta_d = Scalar(250.0, 0.001, 100000.0, 4)
        self.theta_e1 = Scalar(450.0, 0.001, 100000.0, 4)
        self.theta_e2 = Scalar(800.0, 0.001, 100000.0, 4)
        self.transparent = Flag(False)
        self.unit = Choice([('Raw sample heat capacity (µJ/K)', 'raw'), ('Molar heat capacity (J mol⁻¹ K⁻¹)', 'molar')])
        self.weight_d = Scalar(1.0, 0.0, 100000.0, 4)
        self.weight_e1 = Scalar(1.0, 0.0, 100000.0, 4)
        self.weight_e2 = Scalar(1.0, 0.0, 100000.0, 4)
        self._branch_defaults = self.branch_values()

    def _clear_low_fit(self) -> None:
        self._clear_fit("low_temperature", "low_t_fit")

    def _clear_debye_fit(self) -> None:
        self._clear_fit("debye_einstein", "debye_einstein_fit", "debye_einstein_residual")

    def _load_selected(self, dataset: Dataset) -> None:
        self.mass.setValue(dataset.metadata.get("sample_mass_mg", 0))
        self.formula.setText(dataset.metadata.get("formula", ""))
        self.molar_mass.setValue(dataset.metadata.get("molar_mass_g_mol", 0))
        self.atoms.setValue(dataset.metadata.get("atoms_per_formula_unit", 0))
        self._refresh_results(dataset)

    def refresh_plot(self) -> None:
        self.plot_mode.setCurrentIndex(self.plot_tabs.currentIndex())
        self.current_spec = self.build_plot_spec()
        self.residual = self._residual_spec()


class Transport(Analysis, TransportWorkflow):
    kind = "resistivity"

    def __init__(self, state: ProjectState):
        super().__init__(state)
        self.fit_result, self.geometry_status = ResultTable(), Text()
        self.arrhenius_x = Choice([('1/T (K⁻¹)', 'inverse'), ('1000/T (K⁻¹)', 'thousand')])
        self.bridge = Choice()
        self.display_mode = Choice([('Normal', 'normal'), ('Arrhenius', 'arrhenius'), ('Mott variable-range hopping', 'vrh')])
        self.field_unit = Choice([('Oe', 'Oe'), ('kOe', 'kOe'), ('T', 'T')])
        self.figure_dpi = Integer(300, 72, 1200)
        self.figure_height = Scalar(11.0, 4.0, 60.0, 8)
        self.figure_width = Scalar(16.0, 4.0, 60.0, 8)
        self.fit_max = Scalar(300.0, 0.0, 1000000000000.0, 8)
        self.fit_min = Scalar(2.0, 0.0, 1000000000000.0, 8)
        self.fit_weighted = Flag(False)
        self.legend = Flag(True)
        self.length = Scalar(0.0, 0.0, 1000000000000.0, 8)
        self.log_y = Flag(False)
        self.plot_tabs = Choice(['ρ–T', 'ρ–H'])
        self.plot_type = Choice([('rho vs T', 'rho_t'), ('rho vs H', 'rho_h')])
        self.sample_width = Scalar(0.0, 0.0, 1000000000000.0, 8)
        self.source = Choice()
        self.thickness = Scalar(0.0, 0.0, 1000000000000.0, 8)
        self.transparent = Flag(False)
        self.vertical_unit = Choice([('Raw resistance (ohm)', 'raw'), ('Resistivity (ohm·cm)', 'resistivity')])
        self.vrh_dimension = Choice([('Mott VRH, d = 1', 1), ('Mott VRH, d = 2', 2), ('Mott VRH, d = 3', 3)])
        self._branch_defaults = self.branch_values()

    def _load_selected(self, dataset: Dataset) -> None:
        self.bridge.clear()
        for index in range(1, 5):
            available = dataset.metadata.get("bridges", {}).get(str(index), {}).get("available")
            self.bridge.addItem(f"Bridge {index}" + ("" if available else " — No valid data"), index)
        branch = dataset.metadata.get("measurement_branch", {})
        bridge = dataset.metadata.get("fit_bridge", branch.get("bridge"))
        self.bridge.setCurrentIndex(self.bridge.findData(bridge))
        self.bridge.setEnabled(bridge is None)
        self.plot_tabs.setCurrentIndex(self.plot_type.findData(branch.get("mode", dataset.metadata.get("plot_type", "rho_t"))))
        self._load_bridge(dataset)
        self._refresh_result(dataset)

    def _load_bridge(self, dataset: Dataset) -> None:
        index = self.bridge.currentData()
        setting = self._bridge_setting(dataset, index)
        self.source.clear()
        for item in dataset.metadata.get("bridges", {}).get(str(index), {}).get("source_columns", []):
            self.source.addItem(str(item), str(item))
        self.source.setCurrentIndex(self.source.findData(setting.get("source")))
        for control, key in ((self.sample_width, "width_cm"), (self.thickness, "thickness_cm"), (self.length, "length_cm")):
            control.setValue(float(setting.get(key, 0)))
        self._update_geometry_status(setting)

    def changed(self, name: str) -> None:
        if name == "bridge" and (dataset := self.dataset_list.current_dataset()):
            self._load_bridge(dataset)
        elif name == "source":
            self._source_changed()
        if name in {"display_mode", "bridge", "source"}:
            self._refresh_result(self.dataset_list.current_dataset())
        self.refresh_plot()

    def refresh_plot(self) -> None:
        self.plot_type.setCurrentIndex(self.plot_tabs.currentIndex())
        self.current_spec = self.build_plot_spec()
        self.residual = self._residual_spec()


class CustomPlot(Analysis, GenericWorkflow):
    kind = "generic"

    def __init__(self, state: ProjectState):
        super().__init__(state)
        self.molar_mass_label, self.moles_label = Text(), Text()
        self.fit_result, self.variables_label = ResultTable(), Text()
        self.expression = Text('')
        self.figure_dpi = Integer(300, 72, 1200)
        self.figure_height = Scalar(11.0, 4.0, 60.0, 2)
        self.figure_width = Scalar(16.0, 4.0, 60.0, 2)
        self.fit_formula = Text('a*x+b')
        self.fit_max = Scalar(300.0, -1000000000000000.0, 1000000000000000.0, 6)
        self.fit_min = Scalar(0.0, -1000000000000000.0, 1000000000000000.0, 6)
        self.formula = Text('')
        self.legend = Flag(True)
        self.log_y = Flag(False)
        self.new_name = Text('')
        self.sample_weight = Scalar(0.0, 0.0, 1000000000000.0, 6)
        self.transparent = Flag(False)
        self.x_axis = Choice()
        self.y_axis = Choice()
        self._branch_defaults = self.branch_values()

    def _load_selected(self, dataset: Dataset) -> None:
        self.sample_weight.setValue(dataset.metadata.get("sample_weight_mg", 0))
        self.formula.setText(dataset.metadata.get("formula", ""))
        self._update_sample_labels(dataset)
        descriptors = self._numeric_descriptors(dataset)
        for combo, key in ((self.x_axis, "generic_x"), (self.y_axis, "generic_y")):
            combo.clear()
            for column in descriptors:
                combo.addItem(column.get("name", ""), column.get("key"))
            combo.setCurrentIndex(combo.findData(dataset.metadata.get(key)))
        if self.y_axis.count() > 1 and not dataset.metadata.get("generic_y"):
            self.y_axis.setCurrentIndex(1)
        self.variables_label.setText("\n".join([*(item.get("symbol", "") for item in descriptors), "sample_weight_mg", "sample_moles"]))
        self._refresh_fit_result(dataset)
        self.refresh_plot()

    def refresh_plot(self) -> None:
        self.current_spec = self.build_plot_spec()


class PPMS:
    def __init__(self, state: ProjectState):
        self.heat_capacity, self.resistivity, self.generic = Heat(state), Transport(state), CustomPlot(state)
        self.views = (self.heat_capacity, self.resistivity, self.generic)
        self.tabs = Choice(["Heat Cap.", "Resistivity", "Custom Plot"])

    @property
    def active_workspace(self) -> Analysis:
        return self.views[self.tabs.currentIndex()]

    def refresh(self) -> None:
        for view in self.views:
            view.refresh()

    def serialize_state(self):
        return {"active_tab": self.tabs.currentIndex(), **{v.kind: v.serialize_state() for v in self.views}}

    def restore_state(self, saved):
        self.refresh()
        for view in self.views:
            if view.kind in saved:
                view.restore_state(saved[view.kind])
                view.refresh_plot()
        self.tabs.setCurrentIndex(int(saved.get("active_tab", 0)))
