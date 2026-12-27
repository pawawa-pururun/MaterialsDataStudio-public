"""Shared peak operations for desktop and native clients."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

from materials_data_studio.core.models import (
    AxisType,
    Dataset,
    ModuleType,
    NormalizationMode,
    PlotStyle,
)
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.modules.xrd.cif_backend import (
    CifDocument,
    extract_cell,
    extract_cif_symmetry,
)
from materials_data_studio.modules.xrd.peak_fitting.configuration import (
    initial_parameters,
    phase_document,
)
from materials_data_studio.modules.xrd.peak_fitting.export import (
    export_analysis_log,
    export_fit_data,
    result_revision,
)
from materials_data_studio.modules.xrd.peak_fitting.models import (
    FitConfiguration,
    FitParameter,
)
from materials_data_studio.modules.xrd.peak_fitting.optimizer import preview_pattern
from materials_data_studio.modules.xrd.peak_fitting.reflections import (
    group_reflections,
    reflections_from_metadata,
)
from materials_data_studio.modules.xrd.transforms import (
    normalization_factor,
    process_intensity,
)
from materials_data_studio.plotting.palettes import CLASSIC
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec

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


class PeakWorkflow:
    @staticmethod
    def compatible_datasets(state: ProjectState) -> list[Dataset]:
        """Return experimental angle-dispersive datasets only."""
        return [
            dataset
            for dataset in state.datasets
            if dataset.module_type is ModuleType.XRD
            and not dataset.metadata.get("is_simulated_phase")
            and not dataset.metadata.get("fit_model")
            and not dataset.metadata.get("phase_annotation")
            and str(dataset.metadata.get("source_axis", "two_theta"))
            == AxisType.TWO_THETA.value
        ]

    @staticmethod
    def phase_datasets(state: ProjectState) -> list[Dataset]:
        """Return simulated CIF phase datasets with reflection metadata."""
        return [
            dataset
            for dataset in state.datasets
            if dataset.module_type is ModuleType.XRD
            and dataset.metadata.get("is_simulated_phase")
            and dataset.metadata.get("stick_hkl_labels")
        ]

    def _dataset(self: Any) -> Dataset | None:
        dataset_id = self.dataset_combo.currentData()
        return next(
            (
                dataset
                for dataset in self.state.datasets
                if dataset.dataset_id == dataset_id
            ),
            None,
        )

    def _phase(self: Any) -> Dataset | None:
        phase_id = self.phase_combo.currentData()
        if self.models and phase_id == self.models[0]["id"]:
            from ..le_bail_phases import model_dataset
            return model_dataset(self.models[0])
        return next(
            (
                dataset
                for dataset in self.state.datasets
                if dataset.dataset_id == phase_id
            ),
            None,
        )

    def _experimental_arrays(
        self: Any, dataset: Dataset
    ) -> tuple[np.ndarray, np.ndarray]:
        if (
            str(dataset.metadata.get("source_axis", AxisType.TWO_THETA.value))
            != AxisType.TWO_THETA.value
        ):
            raise ValueError("TOF datasets are not supported by this Bragg-angle fit.")
        x = np.asarray(dataset.array("x"), dtype=float)
        raw = np.asarray(dataset.array("intensity"), dtype=float)
        if hasattr(self, "_fit_background") or getattr(self, "sequence_apply", None) is not None:
            return x, raw
        y = process_intensity(
            x,
            raw,
            normalization=NormalizationMode(
                str(dataset.metadata.get("normalization", "none"))
            ),
            scale=float(dataset.metadata.get("scale", 1.0)),
            offset=float(dataset.metadata.get("offset", 0.0)),
            background=dataset.processed_data.get("background"),
            subtract_background=bool(
                dataset.metadata.get("background_enabled", False)
            ),
        )
        return x, y

    def _excluded_ranges(self: Any) -> tuple[tuple[float, float], ...]:
        from materials_data_studio.core.analysis_ranges import parse_excluded_ranges

        return parse_excluded_ranges(self.exclusions.text())

    def _initial_parameters(self: Any) -> dict[str, FitParameter]:
        dataset, phase = self._dataset(), self._phase()
        if dataset is None or phase is None:
            return {}
        document = phase_document(phase)
        cell = extract_cell(document)
        symmetry = extract_cif_symmetry(document)
        _x, y = self._experimental_arrays(dataset)
        from ..le_bail_phases import extra_parameters
        return {**initial_parameters(phase, cell, symmetry, float(dataset.metadata.get("wavelength_a", 1.540598)), y),
                **extra_parameters(self.models)}

    def _phase_document(self: Any, phase: Dataset) -> CifDocument:
        return phase_document(phase)

    def _reflections(self: Any):
        if self._engine_options():
            return ()
        phase = self._phase()
        if phase is None:
            return ()
        if self.models:
            from ..le_bail_phases import reflections
            parameters = self._current_table_parameters()
            wavelength = parameters["wavelength"].value if "wavelength" in parameters else 1.540598
            return reflections(self.models, wavelength, self.fit_max.value())
        return reflections_from_metadata(
            phase_id=phase.dataset_id,
            phase_name=phase.display_name,
            labels=list(phase.metadata.get("stick_hkl_labels", [])),
            positions=list(phase.metadata.get("stick_two_theta_deg", [])),
            d_spacings=list(phase.metadata.get("stick_d_spacing_a", [])),
            intensities=list(phase.metadata.get("stick_intensity", [])),
        )

    def _configuration(self: Any, *, defer=False) -> FitConfiguration:
        dataset, phase = self._dataset(), self._phase()
        if dataset is None or phase is None or not self.phase_enabled.isChecked():
            raise ValueError("Select a measurement and enable a phase.")
        x, y = self._experimental_arrays(dataset)
        document = phase_document(phase)
        cell = extract_cell(document)
        symmetry = extract_cif_symmetry(document)
        if getattr(self, "sequence_apply", None) is not None:
            current_background = self.sequence_background if self.sequence_background is not None else np.zeros_like(y)
        elif defer:
            current_background = None
        elif hasattr(self, "_fit_background"):
            current_background = self._fit_background(y)
        else:
            current_background = dataset.processed_data.get("background")
            if current_background is not None:
                normalization = NormalizationMode(
                    str(dataset.metadata.get("normalization", "none"))
                )
                scale = float(dataset.metadata.get("scale", 1.0))
                offset = float(dataset.metadata.get("offset", 0.0))
                raw = np.asarray(dataset.array("intensity"), dtype=float)
                if dataset.metadata.get("background_enabled", False):
                    current_background = np.full_like(raw, offset)
                else:
                    current_background = (
                        np.asarray(current_background, dtype=float)
                        * normalization_factor(x, raw, normalization)
                        * scale
                        + offset
                    )
            else:
                current_background = np.zeros_like(y)
        uncertainty = next(
            (
                np.asarray(dataset.array(name), dtype=float)
                for name in ("intensity_error", "uncertainty", "sigma")
                if name in dataset.raw_data or name in dataset.processed_data
            ),
            None,
        )
        return FitConfiguration(
            dataset.dataset_id,
            dataset.display_name,
            phase.dataset_id,
            phase.display_name,
            phase.source_filename,
            x,
            y,
            () if defer else self._reflections(),
            cell,
            symmetry.crystal_system,
            self._current_table_parameters(),
            (self.fit_min.value(), self.fit_max.value()),
            self._excluded_ranges(),
            str(self.intensity_mode.currentData()),
            self.grouping_factor.value(),
            "current",
            0,
            (
                np.asarray(current_background, dtype=float)
                if current_background is not None
                else None
            ),
            str(self.weighting.currentData()),
            uncertainty,
            str(self.loss.currentData()),
            le_bail_cycles=self.le_bail_cycles.value(),
            radiation=self.radiation.currentData(),
            alpha2_ratio=self.alpha2_ratio.value(),
            gsas=self._engine_options(), space_group=symmetry.name, models=self.models,
        )

    def apply_result(self: Any, selected: set[str]) -> object:
        if self._result is None:
            return None
        task = self.apply_callback(str(self.phase_combo.currentData()), self._result, selected)
        self.status.appendPlainText(
            "\nSelected fitted values were applied to the in-memory simulation. "
            "Use Save CIF As for a permanent structure file."
        )
        return task

    @staticmethod
    def fit_data_companions(path: Path) -> list[Path]:
        return [path.with_name(f"{path.stem}_parameters{path.suffix}"),
                path.with_name(f"{path.stem}_reflections{path.suffix}"),
                path.with_name(f"{path.stem}_analysis_log.txt")]

    def save_fit_data(self: Any, path: Path) -> None:
        if self._result is None:
            return
        context = self._analysis_context()
        metadata = [
            "XRD Peak Fitting",
            f"Source dataset: {context['source_dataset']}",
            f"Source CIF: {context['source_cif']}",
            "Residual definition: observed - calculated",
        ]
        export_fit_data(path, self._result, metadata=metadata)
        export_analysis_log(self.fit_data_companions(path)[-1], self._result, context=context)
        self.status.appendPlainText(f"\nSaved fit data to {path}.")

    def _analysis_context(self: Any) -> dict[str, Any]:
        dataset, phase = self._dataset(), self._phase()
        initial_parameters = self._initial_parameters()
        return {
            "source_dataset": dataset.display_name if dataset else "",
            "source_dataset_uuid": dataset.dataset_id if dataset else "",
            "source_cif": phase.source_filename if phase else "",
            "source_phase_uuid": phase.dataset_id if phase else "",
            "fit_range": [self.fit_min.value(), self.fit_max.value()],
            "excluded_ranges": [list(value) for value in self._excluded_ranges()],
            "fitting_model": (self._engine_options().get("backend", "GSAS-II") if self._engine_options() else "MDS")+" Le Bail",
            "phases":self.models,
            "radiation": self.radiation.currentData(),
            "alpha2_ratio": self.alpha2_ratio.value(),
            "shift_model": "2theta_Bragg + zero_shift + displacement*cos(theta_B)",
            "background_model": "current",
            "background_algorithm": ("Sequence" if self.sequence_apply is not None else
                                     "External engine" if self._engine_options() else
                                     self.background_mode.currentText() if hasattr(self, "_fit_background")
                                     else "fixed current processed background"),
            "background_order": 0,
            "intensity_mode": str(self.intensity_mode.currentData()),
            "weighting_mode": str(self.weighting.currentData()),
            "loss_function": str(self.loss.currentData()),
            "initial_parameters": {
                name: parameter.value
                for name, parameter in initial_parameters.items()
            },
        }

    def _snapshot_result(self: Any, result):
        if getattr(self, "_snapshot_owner", None) is not result:
            self._result_snapshot = result_revision(result)
            self._snapshot_owner = result
        return self._result_snapshot

    def serialize_state(self: Any) -> dict[str, Any]:
        """Return all configuration and optional fitted arrays for a session."""
        try:
            parameters = {
                name: {
                    "name": parameter.name,
                    "value": parameter.value,
                    "lower": parameter.lower,
                    "upper": parameter.upper,
                    "unit": parameter.unit,
                    "refine": parameter.refine,
                    "status": parameter.status,
                    "standard_error": parameter.standard_error,
                }
                for name, parameter in self._current_table_parameters().items()
            }
            exclusions = [list(value) for value in self._excluded_ranges()]
        except Exception:
            parameters = {}
            exclusions = []
        return {
            "gsas": self._engine_options(), "models": self.models,
            "selected_dataset_id": self.dataset_combo.currentData(),
            "selected_phase_id": self.phase_combo.currentData(),
            "phase_enabled": self.phase_enabled.isChecked(),
            "fit_range": [self.fit_min.value(), self.fit_max.value()],
            "excluded_ranges": exclusions,
            "parameters": parameters,
            "intensity_mode": self.intensity_mode.currentData(),
            "grouping_factor": self.grouping_factor.value(),
            "le_bail_cycles": self.le_bail_cycles.value(),
            "radiation": self.radiation.currentData(),
            "alpha2_ratio": self.alpha2_ratio.value(),
            "background_mode": "current",
            "background_order": 0,
            "weighting": self.weighting.currentData(),
            "loss": self.loss.currentData(),
            "splitter_sizes": self.splitter.sizes(),
            "last_result": (
                self._snapshot_result(self._result) if self._result is not None else None
            ),
        }

    def _set_full_range(self: Any, *, refresh: bool = True) -> None:
        dataset = self._dataset()
        if dataset is None:
            return
        x, _y = self._experimental_arrays(dataset)
        finite = x[np.isfinite(x)]
        if not len(finite):
            return
        self._updating_range = True
        self.fit_min.setValue(float(np.min(finite)))
        self.fit_max.setValue(float(np.max(finite)))
        self._updating_range = False
        if refresh:
            self._refresh_plots()

    def _rebuild_parameters(
        self: Any, supplied: dict[str, FitParameter] | None = None
    ) -> None:
        try:
            preserved = (
                self._current_table_parameters()
                if self._parameter_rows and supplied is None
                else supplied or {}
            )
        except (TypeError, ValueError):
            preserved = {}
        parameters = self._initial_parameters()
        parameters.update(
            {
                name: value
                for name, value in preserved.items()
                if name in parameters
            }
        )
        try:
            groups = group_reflections(
                self._reflections(),
                fwhm_deg=parameters["fwhm"].value,
                grouping_factor=self.grouping_factor.value(),
                fit_range=(self.fit_min.value(), self.fit_max.value()),
                excluded_ranges=self._excluded_ranges(),
            )
        except Exception:
            groups = []
        if str(self.intensity_mode.currentData()) == "independent":
            for group in groups:
                name = f"area_{group.group_id}"
                parameters[name] = preserved.get(
                    name,
                    FitParameter(
                        name,
                        max(group.calculated_intensity, 0.0),
                        0.0,
                        1.0e15,
                        "intensity·deg",
                        self._area_refine.get(group.group_id, True),
                    ),
                )
        if self._engine_options():
            from ..gsas import CELL, expanded_flags, refinement_key
            flags = self._engine_options()["refine"]
            parameters = {key: value for key, value in parameters.items() if key in (*CELL, "wavelength", "zero_shift") or (key.startswith("P") and "." in key)}
            for key, value in parameters.items():
                value.refine = refinement_key(key) in expanded_flags(flags)
                if key == "wavelength" and self.radiation.currentData() == "Cu Kα1/2":
                    value.refine = False
            if supplied:
                parameters.update({key: value for key, value in supplied.items()
                                   if key not in {"fwhm", "eta", "phase_scale", "displacement"} and not key.startswith("area_")})
        self._fill_parameter_table(parameters)

    @staticmethod
    def _reflection_values(group):
        hkl = "; ".join(
            " ".join(str(value) for value in member)
            for reflection in group.reflections
            for member in reflection.member_hkls
        )
        return (
            str(group.group_id),
            group.phase_name,
            hkl,
            f"{group.calculated_two_theta_deg:.7g}",
            f"{group.fitted_two_theta_deg:.7g}",
            f"{group.calculated_d_a:.7g}",
            f"{group.fitted_d_a:.7g}",
            f"{group.calculated_intensity:.7g}",
            f"{group.fitted_area:.7g}",
            f"{group.fwhm_deg:.7g}",
            group.status,
        )

    @staticmethod
    def _tick_positions(groups, observed):
        low = float(np.nanmin(observed))
        span = max(float(np.nanmax(observed)) - low, 1.0)
        positions = [g.fitted_two_theta_deg if np.isfinite(g.fitted_two_theta_deg)
                     else g.calculated_two_theta_deg for g in groups]
        return positions, low - .08 * span, low - .02 * span

    def _reset_fit_inputs(self: Any) -> None:
        self._result = None
        self._undo_fit_state = None
        self._area_refine.clear()
        self.exclusions.clear()
        self.intensity_mode.setCurrentIndex(
            self.intensity_mode.findData("independent")
        )
        self.grouping_factor.setValue(0.5)
        self.weighting.setCurrentIndex(self.weighting.findData("uniform"))
        self.loss.setCurrentIndex(self.loss.findData("linear"))
        self._set_full_range(refresh=False)
        self._rebuild_parameters({})
        self.status.setPlainText("Restored initial phase and dataset values.")
        self._refresh_plots()

    def _reflection_at(self: Any, x: float, tolerance: float) -> tuple[float, str] | None:
        groups = self._preview_groups
        if not groups:
            return None
        positions = np.asarray(
            [
                group.fitted_two_theta_deg
                if np.isfinite(group.fitted_two_theta_deg)
                else group.calculated_two_theta_deg
                for group in groups
            ]
        )
        index = int(np.argmin(np.abs(positions - x)))
        if abs(positions[index] - x) > tolerance:
            return None
        group = groups[index]
        hkl = "; ".join(
            " ".join(str(value) for value in member)
            for reflection in group.reflections
            for member in reflection.member_hkls
        )
        fitted_position = (
            group.fitted_two_theta_deg
            if np.isfinite(group.fitted_two_theta_deg)
            else group.calculated_two_theta_deg
        )
        fitted_d = (
            group.fitted_d_a
            if np.isfinite(group.fitted_d_a)
            else group.calculated_d_a
        )
        engine = self._engine_options()
        phase_area = "Fobs²" if engine and engine.get("backend") != "FullProf" else "area"
        return float(positions[index]), (
            f"{group.phase_name} — Group {group.group_id}\n"
            f"hkl: {hkl}\n"
            f"2θ calc/fit: {group.calculated_two_theta_deg:.7g} / "
            f"{fitted_position:.7g} deg\n"
            f"d calc/fit: {group.calculated_d_a:.7g} / {fitted_d:.7g} Å\n"
            f"Icalc: {group.calculated_intensity:.7g}; "
            f"{phase_area}: {group.fitted_area:.7g}"
        )

    def _fit_preview(self: Any, x, observed, calculate=preview_pattern, *, prepared=None):
        # Reuse the solved arrays. Re-evaluating a preview can change refined areas.
        if self._result is not None:
            result = self._result
            x, observed = result.x, result.observed
            calculated, background, groups = result.calculated, result.background, result.groups
        else:
            try:
                if prepared is not None:
                    calculated, background, groups = prepared
                elif self._engine_options():
                    calculated, background, groups = np.full_like(observed, np.nan), np.zeros_like(observed), []
                else:
                    calculated, background, groups = calculate(self._configuration())
            except Exception:
                calculated = np.zeros_like(observed)
                background = np.zeros_like(observed)
                groups = []
        self._preview_groups = groups
        main_spec = PlotSpec(
            "2θ (deg)",
            "Intensity",
            [
                CurveSpec(
                    x,
                    observed,
                    "Observed",
                    PlotStyle(
                        color=CLASSIC.observed,
                        line_style="none", marker_size=2,
                        marker="o",
                        legend_text="Observed",
                    ),
                ),
                CurveSpec(
                    x,
                    calculated,
                    "Calculated",
                    PlotStyle(
                        color=CLASSIC.fit,
                        line_width=1.5,
                        marker="none",
                        legend_text="Calculated",
                    ),
                ),
                CurveSpec(
                    x,
                    background,
                    "Background",
                    PlotStyle(
                        color=CLASSIC.background,
                        line_style="-",
                        line_width=1.2,
                        marker="none",
                        legend_text="Background",
                    ),
                ),
            ],
            title="Observed, calculated, background, and reflection ticks",
        )
        residual = CurveSpec(x, observed - calculated, "Residual",
                             PlotStyle(color=CLASSIC.residual, line_width=0.9, marker="none"))
        residual_spec = PlotSpec(main_spec.x_label, "Residual", [residual], legend_enabled=False)
        return main_spec, residual_spec, groups

    def _describe_result(self: Any, result):
        statistics = result.statistics
        lines = [
            f"Success: {statistics.success}",
            statistics.message,
            f"Points: {statistics.data_points}; excluded: {statistics.excluded_points}",
            f"Nonlinear parameters: {statistics.nonlinear_parameters}; "
            f"linear parameters: {statistics.linear_parameters}; "
            f"groups: {statistics.active_groups}",
            f"SSR: {statistics.sum_squared_residuals:.7g}; "
            f"RMS: {statistics.rms_residual:.7g}",
            f"Rp: {statistics.r_p:.7g}; Rwp residual indicator: {statistics.r_wp:.7g}",
            (
                "Reduced χ² residual indicator: "
                + (
                    f"{statistics.reduced_chi_square:.7g}"
                    if statistics.reduced_chi_square is not None
                    else "not meaningful"
                )
            ),
            *([f"Optimizer evaluations: {statistics.evaluations}", f"Le Bail cycles: {statistics.cycles}"]
              if not self._engine_options() else []),
        ]
        if result.warnings:
            lines.extend(["", "Warnings:", *result.warnings])
        if result.correlation_matrix is not None:
            pairs = [(float(result.correlation_matrix[i, j]), left, right)
                     for i, left in enumerate(result.correlation_names)
                     for j, right in enumerate(result.correlation_names[:i])]
            lines.extend(f"r({left}, {right}) = {value:.4f}"
                         for value, left, right in sorted(pairs, key=lambda p: -abs(p[0]))[:12])
        self.status.setPlainText("\n".join(lines))

    @staticmethod
    def _save_background(dataset, background, options):
        from materials_data_studio.core.processing import record_operation
        dataset.processed_data["background"] = background
        dataset.metadata.update(background_method="arpls", background_enabled=True, background_preview=False,
                                arpls_smoothness=options["smoothness"], arpls_convergence_ratio=options["convergence_ratio"], arpls_max_iterations=options["max_iterations"])
        record_operation(dataset, "background", options)
