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
    extract_cif_symmetry,
    extract_cif_tables,
)
from materials_data_studio.modules.xrd.peak_fitting.export import (
    export_analysis_log,
    export_fit_data,
    result_to_state,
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
        text = self.exclusions.text().strip()
        if not text:
            return ()
        ranges = []
        for part in text.split(","):
            pieces = [value.strip() for value in part.split("-")]
            if len(pieces) != 2:
                raise ValueError(
                    "Excluded ranges must use comma-separated minimum-maximum pairs."
                )
            lower, upper = (float(value) for value in pieces)
            if lower >= upper:
                raise ValueError("Excluded range minimum must be smaller than maximum.")
            ranges.append((lower, upper))
        return tuple(ranges)

    def _initial_parameters(self: Any) -> dict[str, FitParameter]:
        dataset, phase = self._dataset(), self._phase()
        if dataset is None or phase is None:
            return {}
        document = self._phase_document(phase)
        cell, _sites, _warnings = extract_cif_tables(document)
        symmetry = extract_cif_symmetry(document)
        parameters = {}
        for name in symmetry.independent_parameters():
            value = float(getattr(cell, name))
            if name in {"a", "b", "c"}:
                lower, upper, unit = value * 0.9, value * 1.1, "Å"
            else:
                lower, upper, unit = max(0.1, value - 10), min(179.9, value + 10), "deg"
            parameters[name] = FitParameter(
                name, value, lower, upper, unit, False
            )
        wavelength = float(dataset.metadata.get("wavelength_a", 1.540598))
        fwhm_value = phase.metadata.get("fwhm_deg", 0.15)
        fwhm = 0.15 if fwhm_value is None else float(fwhm_value)
        _x, y = self._experimental_arrays(dataset)
        phase_scale = max(float(np.nanmax(y) - np.nanmin(y)) * fwhm, 1.0)
        parameters.update(
            {
                "wavelength": FitParameter(
                    "wavelength",
                    wavelength,
                    wavelength * 0.5,
                    wavelength * 1.5,
                    "Å",
                    False,
                ),
                "zero_shift": FitParameter(
                    "zero_shift",
                    float(phase.metadata.get("simulation_zero_shift_deg", 0.0)),
                    -1.0,
                    1.0,
                    "deg 2θ",
                    True,
                ),
                "displacement": FitParameter(
                    "displacement", 0.0, -1.0, 1.0, "deg", False
                ),
                "fwhm": FitParameter(
                    "fwhm", fwhm, 0.001, 5.0, "deg", True
                ),
                "eta": FitParameter("eta", 0.3, 0.0, 1.0, "", False),
                "phase_scale": FitParameter(
                    "phase_scale",
                    phase_scale,
                    0.0,
                    max(phase_scale * 1000, 1.0e6),
                    "intensity·deg",
                    True,
                ),
            }
        )
        return parameters

    def _phase_document(self: Any, phase: Dataset) -> CifDocument:
        original = (
            phase.source_bytes.decode("utf-8", errors="replace")
            if phase.source_bytes is not None
            else str(phase.metadata.get("edited_cif", ""))
        )
        return CifDocument(
            Path(phase.source_filename or f"{phase.display_name}.cif"),
            original,
            str(phase.metadata.get("edited_cif", original)),
        )

    def _reflections(self: Any):
        phase = self._phase()
        if phase is None:
            return ()
        return reflections_from_metadata(
            phase_id=phase.dataset_id,
            phase_name=phase.display_name,
            labels=list(phase.metadata.get("stick_hkl_labels", [])),
            positions=list(phase.metadata.get("stick_two_theta_deg", [])),
            d_spacings=list(phase.metadata.get("stick_d_spacing_a", [])),
            intensities=list(phase.metadata.get("stick_intensity", [])),
        )

    def _configuration(self: Any) -> FitConfiguration:
        dataset, phase = self._dataset(), self._phase()
        if dataset is None or phase is None or not self.phase_enabled.isChecked():
            raise ValueError("Select and enable an experimental dataset and CIF phase.")
        x, y = self._experimental_arrays(dataset)
        document = self._phase_document(phase)
        cell, _sites, _warnings = extract_cif_tables(document)
        symmetry = extract_cif_symmetry(document)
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
            self._reflections(),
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
            "CIF-constrained whole-pattern peak fitting",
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
            "fitting_model": "CIF-constrained symmetric pseudo-Voigt peak groups",
            "radiation": self.radiation.currentData(),
            "alpha2_ratio": self.alpha2_ratio.value(),
            "shift_model": "2theta_Bragg + zero_shift + displacement*cos(theta_B)",
            "background_model": "current",
            "background_algorithm": "fixed current processed background",
            "background_order": 0,
            "intensity_mode": str(self.intensity_mode.currentData()),
            "weighting_mode": str(self.weighting.currentData()),
            "loss_function": str(self.loss.currentData()),
            "initial_parameters": {
                name: parameter.value
                for name, parameter in initial_parameters.items()
            },
        }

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
                result_to_state(self._result) if self._result is not None else None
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
        self._fill_parameter_table(parameters)

    def _fit_preview(self: Any, x, observed):
        try:
            calculated, background, groups = preview_pattern(
                self._configuration()
            )
        except Exception:
            if self._result is not None and np.array_equal(self._result.x, x):
                calculated = self._result.calculated
                background = self._result.background
                groups = self._result.groups
            else:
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
                        color="#334155",
                        line_width=0.8,
                        marker="none",
                        legend_text="Observed",
                    ),
                ),
                CurveSpec(
                    x,
                    calculated,
                    "Calculated",
                    PlotStyle(
                        color="#DC2626",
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
                        color="#F59E0B",
                        line_style="--",
                        line_width=1.2,
                        marker="none",
                        legend_text="Background",
                    ),
                ),
            ],
            title="Observed, calculated, background, and CIF reflection ticks",
        )
        return main_spec, calculated, background, groups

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
            f"Optimizer evaluations: {statistics.evaluations}",
            f"Le Bail cycles: {statistics.cycles}",
        ]
        if result.warnings:
            lines.extend(["", "Warnings:", *result.warnings])
        self.status.setPlainText("\n".join(lines))

    @staticmethod
    def _save_background(dataset, background, options):
        from materials_data_studio.core.processing import record_operation
        dataset.processed_data["background"] = background
        dataset.metadata.update(background_method="arpls", background_enabled=True, background_preview=False,
                                arpls_smoothness=options["smoothness"], arpls_convergence_ratio=options["convergence_ratio"], arpls_max_iterations=options["max_iterations"])
        record_operation(dataset, "background", options)
