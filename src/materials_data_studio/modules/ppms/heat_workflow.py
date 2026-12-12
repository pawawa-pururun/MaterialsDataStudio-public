"""Shared heat operations for desktop and native clients."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np

from materials_data_studio.core.measurement_branches import share_sample
from materials_data_studio.core.models import Dataset, ModuleType, PlotStyle, source_sha256
from materials_data_studio.core.source_io import ImportedSource
from materials_data_studio.modules.mpms.formula import calculate_molar_mass, parse_formula
from materials_data_studio.modules.ppms.heat_capacity import (
    DebyeEinsteinFit,
    average_adjacent_heat_capacity,
    convert_to_molar_heat_capacity,
    fit_debye_einstein,
    fit_low_temperature,
    integrate_residual_entropy,
    segment_heat_capacity,
)
from materials_data_studio.modules.ppms.heat_capacity_parser import (
    HeatCapacityParseResult,
)
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.plotting.styles import default_plot_style


class HeatWorkflow:
    def _add_result(
        self: Any, path: Path, result: HeatCapacityParseResult, source: ImportedSource | None = None
    ) -> None:
        raw = {
            "timestamp_s": result.timestamp_s,
            "field_oe": result.field_oe,
            "temperature_k": result.temperature_k,
            "cp_raw_uj_k": result.heat_capacity_uj_k,
            "cp_raw_error_uj_k": result.heat_capacity_error_uj_k,
            "source_row_index": result.source_row_index,
            "fit_deviation": result.fit_deviation,
            "sample_coupling": result.sample_coupling,
            "system_status": result.system_status,
        }
        header = dataclasses.asdict(result.metadata)
        dataset = Dataset(
            path.stem,
            ModuleType.PPMS,
            raw,
            source_filename=str(path),
            source_hash=source.sha256 if source else source_sha256(path),
            source_bytes=source.data if source else path.read_bytes(),
            metadata={
                "ppms_kind": self.kind,
                "header": header,
                "sample_mass_mg": result.metadata.sample_mass_mg or 0.0,
                "mass_source": "From file header",
                "formula": "",
                "molar_mass_g_mol": result.metadata.molar_mass_g_mol or 0.0,
                "molar_mass_source": "From file header",
                "atoms_per_formula_unit": result.metadata.atoms_per_formula_unit or 0.0,
                "atoms_source": "From file header",
                "selected_segment": 0,
                "manual_segment_bounds": {},
                "comments": result.comments,
            },
            plot_style=default_plot_style(len(self.dataset_list.datasets()), path.stem),
            warnings=[
                f"Imported {len(result.temperature_k)} measurement rows; "
                f"skipped {result.skipped_rows} informational/error rows.",
                *result.messages,
            ],
        )
        self.state.add_dataset(dataset)
        self.refresh()

    def _current_segment(self: Any, dataset: Dataset):
        if dataset.metadata.get("measurement_parent"):
            from materials_data_studio.modules.ppms.heat_capacity import HeatCapacitySegment
            field = self._data_array(dataset, "field_oe")
            segment = HeatCapacitySegment(0, np.arange(len(field), dtype=np.int64), float(np.mean(field)), float(np.min(field)), float(np.max(field)), "manual branch")
            return segment, [segment]
        temperature = self._data_array(dataset, "temperature_k")
        field = self._data_array(dataset, "field_oe")
        segments = segment_heat_capacity(
            temperature,
            field,
        )
        index = min(int(dataset.metadata.get("selected_segment", 0)), len(segments) - 1)
        selected = segments[index]
        overrides = dataset.metadata.get("manual_segment_bounds", {})
        stored = overrides.get(str(selected.segment_id)) if isinstance(overrides, dict) else None
        if isinstance(stored, list) and len(stored) == 2:
            start = max(0, min(int(stored[0]), len(temperature) - 1))
            stop = max(start, min(int(stored[1]), len(temperature) - 1))
            indices = np.arange(start, stop + 1, dtype=np.int64)
            selected_field = field[indices]
            selected = dataclasses.replace(
                selected,
                indices=indices,
                mean_field_oe=float(np.mean(selected_field)),
                min_field_oe=float(np.min(selected_field)),
                max_field_oe=float(np.max(selected_field)),
                direction="manual field segment",
            )
        return selected, segments

    def _averaged_arrays(self: Any, dataset: Dataset) -> dict[str, np.ndarray]:
        if dataset.metadata.get("measurement_branch", {}).get("average_pairs") is False:
            return {key: np.asarray(value, dtype=float) for key, value in dataset.raw_data.items()}
        if dataset.metadata.get("averaging_revision") != 2:
            if "averaged_temperature_k" in dataset.processed_data:
                dataset.processed_data.clear()
                dataset.analysis_results.clear()
                dataset.metadata["manual_segment_bounds"] = {}
                dataset.warnings.append("Averaging updated: separate magnetic fields and propagated uncertainties. Re-run previous fits; original raw data is unchanged.")
            dataset.metadata["averaging_revision"] = 2
        if "averaged_temperature_k" not in dataset.processed_data:
            temperature = np.asarray(dataset.raw_data["temperature_k"], dtype=float)
            aligned = {
                name: values
                for name, values in dataset.raw_data.items()
                if name != "temperature_k" and np.asarray(values).shape == temperature.shape
            }
            averaged = average_adjacent_heat_capacity(temperature, aligned)
            for name, values in averaged.items():
                values.setflags(write=False)
                dataset.processed_data[f"averaged_{name}"] = values
        return {
            name.removeprefix("averaged_"): np.asarray(values, dtype=float)
            for name, values in dataset.processed_data.items()
            if name.startswith("averaged_")
        }

    def _data_array(self: Any, dataset: Dataset, name: str) -> np.ndarray:
        return self._averaged_arrays(dataset)[name]

    def _molar_arrays(self: Any, dataset: Dataset) -> tuple[np.ndarray, np.ndarray]:
        from materials_data_studio.core.array_revision import ArrayRevisionCache
        if not hasattr(self, "_molar_cache"):
            self._molar_cache = ArrayRevisionCache(16)
        arrays = (self._data_array(dataset, "cp_raw_uj_k"), self._data_array(dataset, "cp_raw_error_uj_k"))
        condition = (float(dataset.metadata.get("sample_mass_mg", 0)), float(dataset.metadata.get("molar_mass_g_mol", 0)))
        def convert():
            result = convert_to_molar_heat_capacity(*arrays, sample_mass_mg=condition[0], molar_mass_g_mol=condition[1])
            for values in result:
                values.setflags(write=False)
            return result
        return self._molar_cache.get_or_create(arrays, condition, convert)

    def _save_sample(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        dataset.metadata.update(
            {
                "sample_mass_mg": self.mass.value(),
                "mass_source": "Manual override",
                "formula": self.formula.text().strip(),
                "molar_mass_g_mol": self.molar_mass.value(),
                "molar_mass_source": "Manual override",
                "atoms_per_formula_unit": self.atoms.value(),
                "atoms_source": "Manual override",
            }
        )
        dataset.processed_data.clear()
        dataset.analysis_results.clear()
        self.state.modified = True
        share_sample(self.state, dataset)
        self._load_selected(dataset)
        self.refresh_plot()

    def _calculate_formula(self: Any, *, on_error=None) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        try:
            formula = self.formula.text().strip()
            counts = parse_formula(formula)
            self.molar_mass.setValue(calculate_molar_mass(formula))
            self.atoms.setValue(sum(counts.values()))
            dataset.metadata.update(
                {
                    "formula": formula,
                    "molar_mass_g_mol": self.molar_mass.value(),
                    "molar_mass_source": "Calculated from formula",
                    "atoms_per_formula_unit": self.atoms.value(),
                    "atoms_source": "Calculated from formula",
                }
            )
            dataset.processed_data.clear()
            dataset.analysis_results.clear()
            self.state.modified = True
            share_sample(self.state, dataset)
            self._load_selected(dataset)
            self.refresh_plot()
        except Exception as exc:
            if on_error is not None:
                raise
            self._report_error("Formula Error", str(exc))

    def _reset_header(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        header = dataset.metadata.get("header", {})
        if not isinstance(header, dict):
            return
        dataset.metadata.update(
            {
                "sample_mass_mg": float(header.get("sample_mass_mg") or 0),
                "mass_source": "From file header",
                "molar_mass_g_mol": float(header.get("molar_mass_g_mol") or 0),
                "molar_mass_source": "From file header",
                "atoms_per_formula_unit": float(header.get("atoms_per_formula_unit") or 0),
                "atoms_source": "From file header",
                "formula": "",
            }
        )
        dataset.processed_data.clear()
        dataset.analysis_results.clear()
        self.state.modified = True
        share_sample(self.state, dataset)
        self._load_selected(dataset)
        self.refresh_plot()

    def build_plot_spec(self: Any, mode: str | None = None) -> PlotSpec:
        curves: list[CurveSpec] = []
        mode = mode or ("cp_over_t" if self.plot_tabs.currentIndex() == 1 else "cp_t")
        molar = self.unit.currentData() == "molar"
        for dataset in self.dataset_list.datasets():
            if not dataset.visible or dataset.metadata.get("measurement_container"):
                continue
            dataset.plot_warning = ""
            try:
                segment, _segments = self._current_segment(dataset)
                indices = segment.indices
                temperature = self._data_array(dataset, "temperature_k")
                if molar:
                    cp, error = self._molar_arrays(dataset)
                else:
                    values = self._averaged_arrays(dataset)
                    cp = values["cp_raw_uj_k"]
                    error = values.get("cp_raw_error_uj_k")
                sigma = error[indices] if error is not None else None
                if mode == "cp_over_t":
                    x = temperature[indices] ** 2
                    y = cp[indices] / temperature[indices]
                    if sigma is not None:
                        with np.errstate(divide="ignore", invalid="ignore"):
                            sigma = sigma / np.abs(temperature[indices])
                else:
                    x, y = temperature[indices], cp[indices]
                curves.append(
                    CurveSpec(
                        x,
                        y,
                        f"{dataset.display_name} — {segment.label}",
                        dataset.plot_style,
                        error_y=sigma,
                    )
                )
                if molar and mode == "cp_over_t" and "low_t_fit" in dataset.processed_data:
                    fit = np.asarray(dataset.processed_data["low_t_fit"], dtype=float)[indices]
                    bounds = dataset.analysis_results.get("low_temperature", {}).get("temperature_range_k", (-np.inf, np.inf))
                    fit_mask = (temperature[indices] >= bounds[0]) & (temperature[indices] <= bounds[1]) & np.isfinite(fit)
                    style = PlotStyle(
                        color=dataset.plot_style.color,
                        line_style="--",
                        marker="none",
                        legend_text=f"{dataset.display_name} low-T fit",
                    )
                    curves.append(CurveSpec(x[fit_mask], fit[fit_mask], style.legend_text, style))
                if molar and mode == "cp_t" and "debye_einstein_fit" in dataset.processed_data:
                    fit = np.asarray(dataset.processed_data["debye_einstein_fit"], dtype=float)[
                        indices
                    ]
                    style = PlotStyle(
                        color=dataset.plot_style.color,
                        line_style="--",
                        marker="none",
                        legend_text=f"{dataset.display_name} D–E fit",
                    )
                    curves.append(CurveSpec(temperature[indices], fit, style.legend_text, style))
            except Exception as exc:
                dataset.plot_warning = f"Not plotted: {exc}"
                continue
        return PlotSpec(
            "T² (K²)" if mode == "cp_over_t" else "Temperature (K)",
            (
                "Cp/T (J mol⁻¹ K⁻²)"
                if molar and mode == "cp_over_t"
                else "Cp/T (µJ K⁻²)"
                if mode == "cp_over_t"
                else "Cp (J mol⁻¹ K⁻¹)"
                if molar
                else "Sample heat capacity (µJ K⁻¹)"
            ),
            curves,
            legend_enabled=self.legend.isChecked(),
            y_log_scale=self.log_y.isChecked(),
            figure_width_cm=self.figure_width.value(),
            figure_height_cm=self.figure_height.value(),
            dpi=self.figure_dpi.value(),
            transparent=self.transparent.isChecked(),
        )

    def _residual_spec(self: Any) -> PlotSpec:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return PlotSpec("Temperature (K)", "Residual")
        segment, _segments = self._current_segment(dataset)
        indices = segment.indices
        temperature = self._data_array(dataset, "temperature_k")
        curves: list[CurveSpec] = []
        if (
            self.show_de_residual.isChecked()
            and "debye_einstein_residual" in dataset.processed_data
        ):
            residual = np.asarray(dataset.processed_data["debye_einstein_residual"], dtype=float)
            curves.append(
                CurveSpec(
                    temperature[indices],
                    residual[indices],
                    "ΔCp",
                    dataset.plot_style,
                )
            )
        elif self.show_low_residual.isChecked() and "low_t_fit" in dataset.processed_data:
            cp, _error = self._molar_arrays(dataset)
            residual = cp / temperature - np.asarray(
                dataset.processed_data["low_t_fit"], dtype=float
            )
            bounds = dataset.analysis_results.get("low_temperature", {}).get("temperature_range_k", (-np.inf, np.inf))
            mask = (temperature[indices] >= bounds[0]) & (temperature[indices] <= bounds[1]) & np.isfinite(residual[indices])
            curves.append(
                CurveSpec(
                    temperature[indices][mask] ** 2,
                    residual[indices][mask],
                    "Low-T residual",
                    dataset.plot_style,
                )
            )
            return PlotSpec("T² (K²)", "Residual Cp/T", curves, legend_enabled=False)
        return PlotSpec(
            "Temperature (K)",
            "ΔCp (J mol⁻¹ K⁻¹)",
            curves,
            legend_enabled=False,
        )

    def _run_low_fit(self: Any, *, on_error=None):
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        try:
            segment, _segments = self._current_segment(dataset)
            cp, error = self._molar_arrays(dataset)
            indices = segment.indices.copy()
            temperature = self._data_array(dataset, "temperature_k")
            options = {"minimum_k": self.low_min.value(), "maximum_k": self.low_max.value(),
                       "atoms_per_formula_unit": float(dataset.metadata.get("atoms_per_formula_unit", 0)) or None,
                       "fix_gamma_zero": self.fix_low_gamma.isChecked()}
            weighted = self.low_weighted.isChecked()
            stop = Event()
            def work():
                if stop.is_set():
                    raise InterruptedError("Fit stopped")
                result = fit_low_temperature(temperature[indices], cp[indices], error_j_mol_k=error[indices] if weighted else None, **options)
                if stop.is_set():
                    raise InterruptedError("Fit stopped")
                full = np.full(len(cp), np.nan)
                full[indices] = result.fitted_values
                stored = {field.name: getattr(result, field.name) for field in dataclasses.fields(result) if field.name != "fitted_values"}
                return full, stored
            def accept(outcome):
                if self.dataset_list.current_dataset() is not dataset:
                    return
                full, stored = outcome
                dataset.processed_data["low_t_fit"] = full
                stored.update(segment_id=segment.segment_id, branch=segment.direction, fix_gamma_zero=options["fix_gamma_zero"])
                self.show_results(0)
                dataset.analysis_results["low_temperature"] = stored
                from materials_data_studio.core.processing import record_operation
                record_operation(dataset, "low_temperature", {"x": "__heat_temperature", "y": "__heat_cp_molar", "sigma": "__heat_sigma" if weighted else None,
                    **{k: v for k, v in options.items() if k != "atoms_per_formula_unit"}})
                self.state.modified = True
                self._refresh_results(dataset)
                self.refresh_plot()
            if len(indices) < 2000:
                accept(work())
            else:
                task = self._run_task("Low-T fit", work, accept, state=self.state, dataset=dataset, cancelled=stop,
                                on_error=on_error, show_progress=on_error is None)
                self.run_low.setEnabled(False)
                task.finished.connect(lambda: self.run_low.setEnabled(True))
                return task
        except Exception as exc:
            if on_error is not None:
                raise
            self._report_error("Low-T Fit Error", str(exc))

    def _excluded(self: Any) -> tuple[tuple[float, float], ...]:
        text = self.excluded_ranges.text().strip()
        if not text:
            return ()
        ranges = []
        for item in text.split(","):
            cleaned = item.strip().removesuffix("K").strip()
            lower, upper = cleaned.split("-", 1)
            ranges.append((float(lower), float(upper)))
        return tuple(ranges)

    def _run_debye_fit(self: Any, *, on_error=None):
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        try:
            segment, _segments = self._current_segment(dataset)
            cp, error = self._molar_arrays(dataset)
            indices = segment.indices
            initial = {
                "gamma": self.gamma.value(),
                "theta_d": self.theta_d.value(),
                "weight_d": self.weight_d.value(),
                "theta_e1": self.theta_e1.value(),
                "weight_e1": self.weight_e1.value(),
                "theta_e2": self.theta_e2.value(),
                "weight_e2": self.weight_e2.value(),
            }
            fixed = {}
            for checked, name, value in (
                (self.fix_gamma.isChecked(), "gamma", 0.0),
                (self.fix_theta_d.isChecked(), "theta_d", self.theta_d.value()),
                (self.fix_theta_e1.isChecked(), "theta_e1", self.theta_e1.value()),
                (self.fix_theta_e2.isChecked(), "theta_e2", self.theta_e2.value()),
                (self.fix_weight_d.isChecked(), "weight_d", self.weight_d.value()),
                (self.fix_weight_e1.isChecked(), "weight_e1", self.weight_e1.value()),
                (self.fix_weight_e2.isChecked(), "weight_e2", self.weight_e2.value()),
            ):
                if checked:
                    fixed[name] = value
            atoms = float(dataset.metadata.get("atoms_per_formula_unit", 0))
            temperature = self._data_array(dataset, "temperature_k")[indices]
            fit_cp = cp[indices]
            fit_error = error[indices] if self.de_weighted.isChecked() else None
            context = {
                "minimum_k": self.de_min.value(),
                "maximum_k": self.de_max.value(),
                "excluded_ranges": self._excluded(),
            }
            options = {
                **context,
                "n_einstein": int(self.einstein_terms.currentData()),
                "initial": initial,
                "fixed": fixed,
                "errors": fit_error,
                "constrain_atoms": atoms
                if self.constrain_atoms.isChecked() and atoms > 0
                else None,
            }
            cancelled = Event()
            task = self._run_task("Debye–Einstein fit",
                lambda: fit_debye_einstein(temperature, fit_cp, **options, cancel_event=cancelled),
                lambda result: self._finish_debye_fit(dataset, indices, result, context, {"x": "__heat_temperature", "y": "__heat_cp_molar", "sigma": "__heat_sigma" if fit_error is not None else None, **{k: v for k, v in options.items() if k not in {"errors", "constrain_atoms"}}, "use_sample_atoms": options["constrain_atoms"] is not None}),
                state=self.state,
                dataset=dataset,
                cancelled=cancelled,
                on_error=on_error,
                show_progress=on_error is None,
            )
            self.run_de.setEnabled(False)
            task.finished.connect(lambda: self.run_de.setEnabled(True))
            return task
        except Exception as exc:
            if on_error is not None:
                raise
            self._report_error("Debye–Einstein Fit Error", str(exc))

    def _finish_debye_fit(
        self: Any,
        dataset: Dataset,
        indices: np.ndarray,
        result: object,
        context: dict[str, Any] | None = None,
        recipe_options: dict[str, Any] | None = None,
    ) -> None:
        self.run_de.setEnabled(True)
        if not isinstance(result, DebyeEinsteinFit):
            return
        full_fit = np.full(len(self._data_array(dataset, "temperature_k")), np.nan)
        full_residual = np.full_like(full_fit, np.nan)
        full_fit[indices] = result.fitted_values
        full_residual[indices] = result.residuals
        dataset.processed_data["debye_einstein_fit"] = full_fit
        dataset.processed_data["debye_einstein_residual"] = full_residual
        self.show_results(1)
        dataset.analysis_results["debye_einstein"] = {
            "parameters": result.parameters,
            "standard_errors": result.standard_errors,
            "r_squared": result.r_squared,
            "reduced_chi_squared": result.reduced_chi_squared,
            "converged": result.converged,
            "covariance_warning": result.covariance_warning,
            **(
                context
                or {
                    "minimum_k": self.de_min.value(),
                    "maximum_k": self.de_max.value(),
                    "excluded_ranges": self._excluded(),
                }
            ),
        }
        if recipe_options is not None:
            from materials_data_studio.core.processing import record_operation
            record_operation(dataset, "debye_einstein", recipe_options)
        self.state.modified = True
        self._refresh_results(dataset)
        self.refresh_plot()

    def _run_entropy(self: Any, *, on_error=None) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None or "debye_einstein_residual" not in dataset.processed_data:
            if on_error is not None:
                raise ValueError("Run a Debye–Einstein fit first.")
            self._report_warning("Residual Entropy", "Run a Debye–Einstein fit first.")
            return
        try:
            segment, _segments = self._current_segment(dataset)
            value = integrate_residual_entropy(
                self._data_array(dataset, "temperature_k")[segment.indices],
                dataset.processed_data["debye_einstein_residual"][segment.indices],
                minimum_k=self.entropy_min.value(),
                maximum_k=self.entropy_max.value(),
            )
            self.show_results(2)
            dataset.analysis_results["entropy"] = {
                "value_j_mol_k": value,
                "minimum_k": self.entropy_min.value(),
                "maximum_k": self.entropy_max.value(),
                "segment_id": segment.segment_id,
            }
            self.state.modified = True
            self._refresh_results(dataset)
        except Exception as exc:
            if on_error is not None:
                raise
            self._report_error("Residual Entropy Error", str(exc))

    def _refresh_results(self: Any, dataset: Dataset) -> None:
        low = dataset.analysis_results.get("low_temperature")
        if isinstance(low, dict):
            theta = low.get("debye_temperature_k")
            self.low_result.setText(
                f"γ = {float(low['gamma_j_mol_k2']):.6g} ± {float(low.get('gamma_error', float('nan'))):.3g} J mol⁻¹ K⁻² "
                f"({float(low['gamma_j_mol_k2']) * 1000:.6g} mJ mol⁻¹ K⁻²)\n"
                f"β = {float(low['beta_j_mol_k4']):.6g} ± {float(low.get('beta_error', float('nan'))):.3g} J mol⁻¹ K⁻⁴\n"
                f"ΘD = {float(theta):.6g} ± {float(low.get('debye_temperature_error_k') or float('nan')):.3g} K"
                if theta is not None
                else "Low-T fit complete; ΘD unavailable because β or atom count is invalid."
            )
        else:
            self.low_result.setText("No low-temperature fit.")
        de = dataset.analysis_results.get("debye_einstein")
        if isinstance(de, dict):
            params = de.get("parameters", {})
            self.de_result.setText(
                "\n".join(f"{name} = {float(value):.6g} ± {float(de.get('standard_errors', {}).get(name, float('nan'))):.3g}" for name, value in params.items())
                + f"\nR² = {float(de.get('r_squared', float('nan'))):.6g}"
                + f"\nConverged: {de.get('converged', 'unknown')}\n{de.get('covariance_warning', '')}"
            )
        else:
            self.de_result.setText("No Debye–Einstein fit.")
        entropy = dataset.analysis_results.get("entropy")
        self.entropy_result.setText(
            f"ΔS = {float(entropy['value_j_mol_k']):.8g} J mol⁻¹ K⁻¹"
            if isinstance(entropy, dict)
            else "No entropy result."
        )

    def serialize_state(self: Any) -> dict[str, Any]:
        return {
            "plot_mode": str(self.plot_mode.currentData()),
            "plot_tab": self.plot_tabs.currentIndex(),
            "unit": str(self.unit.currentData()),
            "log_y": self.log_y.isChecked(),
            "legend": self.legend.isChecked(),
            "fix_low_gamma": self.fix_low_gamma.isChecked(),
            "show_low_residual": self.show_low_residual.isChecked(),
            "show_de_residual": self.show_de_residual.isChecked(),
            "figure_width": self.figure_width.value(),
            "figure_height": self.figure_height.value(),
            "figure_dpi": self.figure_dpi.value(),
            "transparent": self.transparent.isChecked(),
            "splitter_sizes": self.splitter.session_sizes(),
        }

    def restore_state(self: Any, state: dict[str, Any]) -> None:
        for combo, value in (
            (self.plot_mode, state.get("plot_mode")),
            (self.unit, state.get("unit")),
        ):
            index = combo.findData(value)
            if index >= 0:
                combo.setCurrentIndex(index)
        self.log_y.setChecked(bool(state.get("log_y", False)))
        self.legend.setChecked(bool(state.get("legend", True)))
        self.fix_low_gamma.setChecked(bool(state.get("fix_low_gamma", False)))
        self.show_low_residual.setChecked(bool(state.get("show_low_residual", False)))
        self.show_de_residual.setChecked(bool(state.get("show_de_residual", True)))
        tab_index = int(
            state.get(
                "plot_tab",
                1 if state.get("plot_mode") == "cp_over_t" else 0,
            )
        )
        self.plot_tabs.setCurrentIndex(max(0, min(tab_index, 1)))
        self.figure_width.setValue(float(state.get("figure_width", 16)))
        self.figure_height.setValue(float(state.get("figure_height", 11)))
        self.figure_dpi.setValue(int(state.get("figure_dpi", 300)))
        self.transparent.setChecked(bool(state.get("transparent", False)))
        self.splitter.restore_session_sizes(state.get("splitter_sizes"))
        self.refresh()
