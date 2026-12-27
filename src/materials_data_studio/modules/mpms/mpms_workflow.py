"""Shared mpms operations for desktop and native clients."""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np

from materials_data_studio.core.fit_datasets import is_saved_fit, save_fit_curve
from materials_data_studio.core.fit_results import ResultRow
from materials_data_studio.core.measurement_branches import share_sample
from materials_data_studio.core.models import Dataset, ModuleType, PlotStyle, source_sha256
from materials_data_studio.core.source_io import ImportedSource
from materials_data_studio.core.units import (
    FieldUnit,
    MagnetizationUnit,
    convert_field,
    convert_moment,
)
from materials_data_studio.modules.mpms.curie_weiss import (
    c_from_mu_eff,
    curie_weiss_inverse,
    fit_curie_weiss,
)
from materials_data_studio.modules.mpms.formula import calculate_molar_mass
from materials_data_studio.modules.mpms.mh_analysis import center_field, detect_sweep_segments
from materials_data_studio.modules.mpms.models import BranchSplit, FitResult, SweepSegment
from materials_data_studio.modules.mpms.mt_analysis import (
    automatic_split,
    calculate_susceptibility,
    split_branches,
)
from materials_data_studio.modules.mpms.parser import MpmsParseResult
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.plotting.styles import default_plot_style

LOGGER = logging.getLogger(__name__)


class MpmsWorkflow:
    def _finish_import(self: Any, path: Path, result: object) -> None:
        """Create a dataset on the GUI thread after background parsing."""
        imported = result if isinstance(result, ImportedSource) else None
        result = imported.result if imported else result
        if not isinstance(result, MpmsParseResult):
            self._import_error(path, "The parser returned an invalid result.", "")
            return
        parsed = result
        split = automatic_split(parsed.temperature_k)
        segments = detect_sweep_segments(parsed.temperature_k, parsed.field_oe)
        dataset = Dataset(
            display_name=path.name.removesuffix(".dc.dat"),
            module_type=ModuleType.MPMS,
            source_filename=str(path),
            source_hash=imported.sha256 if imported else source_sha256(path),
            source_bytes=imported.data if imported else path.read_bytes(),
            raw_data={
                "time_s": parsed.time_s,
                "field_oe": parsed.field_oe,
                "temperature_k": parsed.temperature_k,
                "moment_emu": parsed.long_moment_emu,
            },
            metadata={
                "sample_weight_mg": parsed.sample_weight_mg,
                "molar_mass_g_mol": 1.0,
                "molar_mass_confirmed": False,
                "formula": "",
                "automatic_split_index": split.automatic_index,
                "manual_split_index": None,
                "sweep_segments": [dataclasses.asdict(item) for item in segments],
            },
            warnings=parsed.warnings,
            plot_style=default_plot_style(len(self.dataset_list.datasets()), path.stem),
        )
        self.state.add_dataset(dataset)
        if parsed.invalid_rows:
            LOGGER.warning(
                "%s: imported %d valid rows and rejected %d rows",
                path,
                parsed.valid_rows,
                parsed.invalid_rows,
            )
        self.refresh()

    def _calculate_mass(self: Any, *, on_error=None) -> None:
        try:
            self.molar_mass.setValue(calculate_molar_mass(self.formula.text()))
        except ValueError as exc:
            if on_error is not None:
                raise
            self._report_error("Formula Error", str(exc))

    def _apply_sample_information(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        from materials_data_studio.core.processing import invalidate_results
        if dataset.metadata.get("formula", "") != self.formula.text().strip() or float(dataset.metadata.get("molar_mass_g_mol", 1)) != self.molar_mass.value() or float(dataset.metadata.get("sample_weight_mg", 1)) != self.sample_weight.value():
            invalidate_results(dataset, "Sample information changed")
            self.fit_result.clear()
        dataset.metadata["sample_weight_mg"] = self.sample_weight.value()
        dataset.metadata["formula"] = self.formula.text().strip()
        dataset.metadata["molar_mass_g_mol"] = self.molar_mass.value()
        dataset.metadata["molar_mass_confirmed"] = True
        share_sample(self.state, dataset)
        self.state.modified = True
        self.refresh_plot()

    @staticmethod
    def _split_for(dataset: Dataset) -> BranchSplit:
        if dataset.metadata.get("measurement_parent"):
            return BranchSplit(len(dataset.raw_data["temperature_k"]) - 1)
        corrected = automatic_split(dataset.raw_data["temperature_k"]).automatic_index
        # Recompute this derived boundary so sessions saved by versions that
        # included the first descending FC point in ZFC are corrected on load.
        dataset.metadata["automatic_split_index"] = corrected
        return BranchSplit(
            automatic_index=corrected,
            manual_index=dataset.metadata.get("manual_split_index"),
        )

    @staticmethod
    def _branch_style(dataset: Dataset, branch: str) -> PlotStyle:
        if dataset.metadata.get("measurement_parent") or dataset.metadata.get("fit_model"):
            return dataclasses.replace(dataset.plot_style)
        stored = dataset.metadata.get(f"{branch.lower()}_style")
        if isinstance(stored, dict):
            return PlotStyle.from_dict(stored)
        if branch == "ZFC":
            return dataclasses.replace(
                dataset.plot_style,
                marker="o",
                marker_fill_color="#FFFFFF",
                legend_text="",
            )
        return dataclasses.replace(
            dataset.plot_style,
            line_style="--",
            marker="s",
            marker_fill_color="#FFFFFF",
            legend_text="",
        )

    def _mt_spec(self: Any) -> PlotSpec:
        mode = str(self.mt_mode.currentData())
        curves: list[CurveSpec] = []
        y_label = "Signal"
        for dataset in self.state.visible_datasets(ModuleType.MPMS):
            if dataset.metadata.get("measurement_container"):
                continue
            dataset.plot_warning = (
                ""
                if dataset.metadata.get(
                    "molar_mass_confirmed", float(dataset.metadata.get("molar_mass_g_mol", 1)) != 1
                )
                else "Molar mass is provisional (1 g/mol). Calculate and Apply Sample Information before interpreting molar results."
            )
            temperature = np.asarray(dataset.raw_data["temperature_k"], dtype=float)
            moment = np.asarray(dataset.raw_data["moment_emu"], dtype=float)
            if mode == "moment":
                values = moment
                y_label = "Moment (emu)"
            else:
                susceptibility, inverse = self._cached_susceptibility(
                    moment,
                    dataset.raw_data["field_oe"],
                    sample_weight_mg=float(dataset.metadata["sample_weight_mg"]),
                    molar_mass_g_mol=float(dataset.metadata.get("molar_mass_g_mol", 1.0)),
                )
                if mode == "chi_t":
                    values = susceptibility * temperature
                    y_label = "χT (emu·K/mol/Oe)"
                elif mode == "chi_inverse":
                    values = inverse
                    y_label = "χ⁻¹ (mol Oe emu⁻¹)"
                else:
                    values = susceptibility
                    y_label = "χ (emu mol⁻¹ Oe⁻¹)"
            if dataset.metadata.get("fit_model"):
                curves.append(CurveSpec(temperature, values, dataset.display_name, dataset.plot_style,
                                        stack_group=str(dataset.metadata.get("fit_source", ""))))
                continue
            split = self._split_for(dataset)
            zfc_t_raw, fc_t_raw = split_branches(temperature, split)
            zfc_y_raw, fc_y_raw = split_branches(values, split)
            zfc_t = np.asarray(zfc_t_raw, dtype=float)
            fc_t = np.asarray(fc_t_raw, dtype=float)
            zfc_y = np.asarray(zfc_y_raw, dtype=float)
            fc_y = np.asarray(fc_y_raw, dtype=float)
            if dataset.metadata.get("measurement_branch", {}).get("mode") == "mh":
                continue
            if len(zfc_t):
                curves.append(
                    CurveSpec(
                        zfc_t,
                        zfc_y,
                        dataset.display_name if dataset.metadata.get("measurement_parent") else f"{dataset.display_name} ZFC",
                        self._branch_style(dataset, "ZFC"),
                        stack_group=dataset.dataset_id,
                    )
                )
            if len(fc_t):
                curves.append(
                    CurveSpec(
                        fc_t,
                        fc_y,
                        f"{dataset.display_name} FC",
                        self._branch_style(dataset, "FC"),
                        stack_group=dataset.dataset_id,
                    )
                )
            fit_data = dataset.analysis_results.get("curie_weiss_fit")
            if mode == "chi_inverse" and isinstance(fit_data, dict) and not is_saved_fit(dataset, "curie_weiss_fit"):
                result = FitResult(**fit_data)
                fit_t = np.linspace(result.t_min, result.t_max, 400)
                fit_style = PlotStyle(
                    color="#DC2626",
                    line_style="--",
                    line_width=1.5,
                    legend_text=f"{dataset.display_name} fit",
                )
                curves.append(
                    CurveSpec(
                        fit_t,
                        curie_weiss_inverse(fit_t, result.c, result.theta, result.chi0),
                        f"{dataset.display_name} fit",
                        fit_style,
                    )
                )
        return PlotSpec(
            "Temperature (K)",
            y_label,
            self.plot_stacking.apply(curves),
            legend_enabled=self.legend_enabled.isChecked(),
            figure_width_cm=self.figure_width.value(),
            figure_height_cm=self.figure_height.value(),
            dpi=self.figure_dpi.value(),
            transparent=self.transparent.isChecked(),
        )

    def _run_fit(self: Any, *, on_error=None):
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            if on_error is not None:
                raise ValueError("Select an MPMS dataset first.")
            self._report_warning("Curie-Weiss Fit", "Select an MPMS dataset first.")
            return
        if dataset.metadata.get("fit_model") or self.mt_mode.currentData() != "chi_inverse":
            if on_error is not None:
                raise ValueError("Switch to χ⁻¹–T mode to fit Curie–Weiss parameters.")
            self._report_warning("Curie-Weiss Fit",
                "Legacy Curie-Weiss fitting is available only in χ⁻¹–T mode.",
            )
            return
        try:
            susceptibility, inverse = self._cached_susceptibility(
                dataset.raw_data["moment_emu"],
                dataset.raw_data["field_oe"],
                sample_weight_mg=float(dataset.metadata["sample_weight_mg"]),
                molar_mass_g_mol=float(dataset.metadata["molar_mass_g_mol"]),
            )
            del susceptibility
            temperature = np.asarray(dataset.raw_data["temperature_k"], dtype=float)
            split = self._split_for(dataset)
            zfc_t_raw, fc_t_raw = split_branches(temperature, split)
            zfc_y_raw, fc_y_raw = split_branches(inverse, split)
            zfc_t = np.asarray(zfc_t_raw, dtype=float)
            fc_t = np.asarray(fc_t_raw, dtype=float)
            zfc_y = np.asarray(zfc_y_raw, dtype=float)
            fc_y = np.asarray(fc_y_raw, dtype=float)
            branch = self.fit_branch.currentText()
            if dataset.metadata.get("measurement_parent"):
                branch = dataset.display_name
                branch_t, branch_y = temperature, inverse
            else:
                branch_t, branch_y = (fc_t, fc_y) if branch == "FC" else (zfc_t, zfc_y)
            selected = (branch_t >= self.fit_t_min.value()) & (branch_t <= self.fit_t_max.value())
            fit_t, fit_y = branch_t[selected], branch_y[selected]
            options: dict[str, Any] = {
                "c_init": c_from_mu_eff(self.mu_eff.value()),
                "chi0_init": self.chi0.value(),
                "fix_c": self.fix_c.isChecked(),
                "fix_chi0": self.fix_chi0.isChecked(),
                "branch": branch,
            }
            cancelled = Event()
            return self._run_task("Curie–Weiss fit",
                lambda: fit_curie_weiss(fit_t, fit_y, **options, cancel_event=cancelled),
                lambda result: self._finish_curie_fit(dataset, fit_t, fit_y, result, options),
                state=self.state,
                dataset=dataset,
                cancelled=cancelled,
                on_error=on_error,
                show_progress=on_error is None,
            )
        except Exception as exc:
            if on_error is not None:
                raise
            self._report_error("Curie-Weiss Fit Error", str(exc))

    def _finish_curie_fit(
        self: Any, dataset: Dataset, fit_t: np.ndarray, fit_y: np.ndarray, result: FitResult, options: dict[str, Any] | None = None
    ) -> None:
        self._set_result_summary(dataset)
        self.show_results(0)
        dataset.analysis_results["curie_weiss_fit"] = dataclasses.asdict(result)
        temperature = np.asarray(dataset.raw_data["temperature_k"], dtype=float)
        field = np.asarray(dataset.raw_data["field_oe"], dtype=float)
        if not dataset.metadata.get("measurement_parent"):
            split = self._split_for(dataset)
            position = int(result.branch == "FC")
            temperature, field = (np.asarray(split_branches(values, split)[position], dtype=float)
                                  for values in (temperature, field))
        selected = (temperature >= result.t_min) & (temperature <= result.t_max)
        temperature, field = temperature[selected], field[selected]
        order = np.argsort(temperature, kind="stable")
        temperature, field = temperature[order], field[order]
        inverse = curie_weiss_inverse(temperature, result.c, result.theta, result.chi0)
        mass = float(dataset.metadata["sample_weight_mg"])
        molar_mass = float(dataset.metadata["molar_mass_g_mol"])
        with np.errstate(divide="ignore", invalid="ignore"):
            moment = (mass * 1.e-3 / molar_mass) * field / inverse
        if temperature.size:
            save_fit_curve(
                self.state, dataset, "curie_weiss_fit", "Curie–Weiss fit",
                {"temperature_k": temperature, "field_oe": field, "moment_emu": moment},
                {"sample_weight_mg": mass, "molar_mass_g_mol": molar_mass,
                 "molar_mass_confirmed": True, "formula": dataset.metadata.get("formula", "")},
            )
            self.dataset_list.refresh()
        dataset.metadata.pop("analysis_status", None)
        from materials_data_studio.core.processing import record_operation
        record_operation(dataset, "curie_weiss", {"x": "__mpms_temperature", "y": "__mpms_inverse", "minimum_k": result.t_min, "maximum_k": result.t_max, **(options or {"c_init": result.c, "theta_init": result.theta, "chi0_init": result.chi0, "branch": result.branch})})
        self._show_curie_result(result)
        predicted = curie_weiss_inverse(fit_t, result.c, result.theta, result.chi0)
        residual_spec = PlotSpec(
            "Temperature (K)",
            "Residual",
            [
                CurveSpec(
                    fit_t,
                    fit_y - predicted,
                    "Residual",
                    PlotStyle(color="#475569", marker="o", line_style="none"),
                )
            ],
            legend_enabled=False,
        )
        self._set_residual(residual_spec)
        self.state.modified = True
        self.refresh_plot()

    def _mh_spec(self: Any) -> PlotSpec:
        selected_dataset = self.dataset_list.current_dataset()
        field_unit = FieldUnit(str(self.field_unit.currentData()))
        vertical_unit = MagnetizationUnit(str(self.magnetization_unit.currentData()))
        if selected_dataset is None:
            return PlotSpec(f"Field ({field_unit.value})", vertical_unit.value)
        curves: list[CurveSpec] = []
        selected_segment_indices = self._selected_segments()
        for dataset in self.state.visible_datasets(ModuleType.MPMS):
            if dataset.metadata.get("measurement_container") or dataset.metadata.get("fit_model"):
                continue
            field = np.asarray(dataset.raw_data["field_oe"], dtype=float)
            if self.center_zero.isChecked():
                field = center_field(field)
            display_field = convert_field(field, field_unit)
            display_moment = self._cached_moment(
                dataset.raw_data["moment_emu"],
                vertical_unit,
                sample_weight_mg=float(dataset.metadata["sample_weight_mg"]),
                molar_mass_g_mol=float(dataset.metadata.get("molar_mass_g_mol", 1.0)),
            )
            if dataset.metadata.get("measurement_parent"):
                if dataset.metadata.get("measurement_branch", {}).get("mode") == "mh":
                    curves.append(CurveSpec(display_field, display_moment, dataset.display_name, dataset.plot_style))
                continue
            for segment_index, segment_data in enumerate(
                dataset.metadata.get("sweep_segments", [])
            ):
                if (
                    dataset.dataset_id == selected_dataset.dataset_id
                    and segment_index not in selected_segment_indices
                ):
                    continue
                segment = SweepSegment(**segment_data)
                selection = slice(segment.start_index, segment.stop_index + 1)
                label = (
                    f"{dataset.display_name} · {segment.nominal_temperature_k:.2f} K · "
                    f"{segment.direction} · cycle {segment.cycle_index + 1}"
                )
                style = default_plot_style(len(curves), label)
                curves.append(
                    CurveSpec(
                        display_field[selection],
                        display_moment[selection],
                        label,
                        style,
                    )
                )
        return PlotSpec(
            f"Field ({field_unit.value})",
            vertical_unit.value,
            self.plot_stacking.apply(curves),
            legend_enabled=self.legend_enabled.isChecked(),
            figure_width_cm=self.figure_width.value(),
            figure_height_cm=self.figure_height.value(),
            dpi=self.figure_dpi.value(),
            transparent=self.transparent.isChecked(),
        )

    def _cached_susceptibility(self: Any, moment, field, **options):
        from materials_data_studio.core.array_revision import ArrayRevisionCache
        if not hasattr(self, "_susceptibility_cache"):
            self._susceptibility_cache = ArrayRevisionCache(24)
        arrays = (np.asarray(moment), np.asarray(field))
        def calculate():
            result = calculate_susceptibility(*arrays, **options)
            for values in result:
                values.setflags(write=False)
            return result
        return self._susceptibility_cache.get_or_create(arrays, tuple(sorted(options.items())), calculate)

    def _cached_moment(self: Any, moment, unit, **options):
        from materials_data_studio.core.array_revision import ArrayRevisionCache
        if not hasattr(self, "_moment_cache"):
            self._moment_cache = ArrayRevisionCache(24)
        array = np.asarray(moment)
        def calculate():
            result = convert_moment(array, unit, **options)
            result.setflags(write=False)
            return result
        return self._moment_cache.get_or_create((array,), (unit, tuple(sorted(options.items()))), calculate)

    def _restore_fit(self: Any, dataset: Dataset) -> None:
        fit_data = dataset.analysis_results.get("curie_weiss_fit")
        self._show_curie_result(FitResult(**fit_data) if isinstance(fit_data, dict) else None)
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
        self._set_residual(PlotSpec("Temperature (K)", "Residual", residual_curves, legend_enabled=False))

    def _show_curie_result(self: Any, result: FitResult | None) -> None:
        if result is None:
            self.fit_result.clear()
            return
        chi_unit = "emu mol⁻¹ Oe⁻¹"
        self.fit_result.set_rows((
            ResultRow("C", result.c, result.c_err if not result.c_fixed else None,
                      f"K {chi_unit}", "Fixed" if result.c_fixed else ""),
            ResultRow("θ", result.theta, result.theta_err, "K"),
            ResultRow("χ₀", result.chi0, result.chi0_err if not result.chi0_fixed else None,
                      chi_unit, "Fixed" if result.chi0_fixed else ""),
            ResultRow("μeff", result.mu_eff_calc, unit="μB", state="Derived"),
            ResultRow("R²", result.r2),
            ResultRow("Included points", result.point_count),
            ResultRow("Fit range", f"{result.t_min:.8g} – {result.t_max:.8g}", unit="K"),
            ResultRow("Branch", result.branch or None),
        ))

    def _clear_fit(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        dataset.analysis_results.pop("curie_weiss_fit", None)
        self.state.modified = True
        self._load_selected(dataset)



class MpmsModuleState:
    def serialize_state(self: Any) -> dict[str, Any]:
        if self.widget is not None:
            self._state["stacking"] = self.widget.plot_stacking.serialize()
            self._state["active_sub_tab"] = self.widget.tabs.currentIndex()
            self._state["splitter_sizes"] = self.widget.splitter.sizes()
            self._state["mt"] = {
                "plot_mode": self.widget.mt_mode.currentData(),
                "fit_branch": self.widget.fit_branch.currentText(),
                "t_min": self.widget.fit_t_min.value(),
                "t_max": self.widget.fit_t_max.value(),
                "mu_eff": self.widget.mu_eff.value(),
                "chi0": self.widget.chi0.value(),
                "fix_c": self.widget.fix_c.isChecked(),
                "fix_chi0": self.widget.fix_chi0.isChecked(),
            }
            self._state["mh"] = {
                "field_unit": self.widget.field_unit.currentData(),
                "vertical_unit": self.widget.magnetization_unit.currentData(),
                "center_zero": self.widget.center_zero.isChecked(),
            }
            self._state["figure"] = {
                "legend_enabled": self.widget.legend_enabled.isChecked(),
                "width_cm": self.widget.figure_width.value(),
                "height_cm": self.widget.figure_height.value(),
                "dpi": self.widget.figure_dpi.value(),
                "transparent": self.widget.transparent.isChecked(),
                "current_view": self.widget.export_current_view.isChecked(),
            }
        return dict(self._state)

    def restore_state(self: Any, state: dict[str, Any]) -> None:
        self._state = dict(state)
        if self.widget is not None:
            self.widget.plot_stacking.restore(state.get("stacking", {}))
            self.widget.tabs.setCurrentIndex(int(state.get("active_sub_tab", 0)))
            sizes = state.get("splitter_sizes")
            if isinstance(sizes, list):
                self.widget.splitter.setSizes([int(value) for value in sizes])
            mt = state.get("mt")
            if isinstance(mt, dict):
                index = self.widget.mt_mode.findData(mt.get("plot_mode"))
                if index >= 0:
                    self.widget.mt_mode.setCurrentIndex(index)
                self.widget.fit_branch.setCurrentText(
                    str(mt.get("fit_branch", "FC"))
                )
                self.widget.fit_t_min.setValue(float(mt.get("t_min", 100.0)))
                self.widget.fit_t_max.setValue(float(mt.get("t_max", 350.0)))
                self.widget.mu_eff.setValue(float(mt.get("mu_eff", 4.9)))
                self.widget.chi0.setValue(float(mt.get("chi0", 0.0)))
                self.widget.fix_c.setChecked(bool(mt.get("fix_c", False)))
                self.widget.fix_chi0.setChecked(bool(mt.get("fix_chi0", False)))
            mh = state.get("mh")
            if isinstance(mh, dict):
                field_index = self.widget.field_unit.findData(mh.get("field_unit"))
                vertical_index = self.widget.magnetization_unit.findData(
                    mh.get("vertical_unit")
                )
                if field_index >= 0:
                    self.widget.field_unit.setCurrentIndex(field_index)
                if vertical_index >= 0:
                    self.widget.magnetization_unit.setCurrentIndex(vertical_index)
                self.widget.center_zero.setChecked(
                    bool(mh.get("center_zero", False))
                )
            figure = state.get("figure")
            if isinstance(figure, dict):
                self.widget.legend_enabled.setChecked(
                    bool(figure.get("legend_enabled", True))
                )
                self.widget.figure_width.setValue(
                    float(figure.get("width_cm", 14.0))
                )
                self.widget.figure_height.setValue(
                    float(figure.get("height_cm", 10.0))
                )
                self.widget.figure_dpi.setValue(int(figure.get("dpi", 300)))
                self.widget.transparent.setChecked(
                    bool(figure.get("transparent", False))
                )
                self.widget.export_current_view.setChecked(
                    bool(figure.get("current_view", False))
                )
            self.widget.refresh()
