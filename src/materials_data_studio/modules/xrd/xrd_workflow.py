"""Shared xrd operations for desktop and native clients."""

from __future__ import annotations

import dataclasses
import hashlib
import logging
import math
from contextlib import suppress
from pathlib import Path
from typing import Any

import numpy as np

from materials_data_studio.core.exceptions import InvalidAxisConversionError
from materials_data_studio.core.models import (
    AxisType,
    Dataset,
    ModuleType,
    NormalizationMode,
    PlotStyle,
    source_sha256,
)
from materials_data_studio.core.source_io import ImportedSource
from materials_data_studio.modules.xrd.cif_backend import (
    CifDocument,
    UnitCell,
    constrain_unit_cell,
    extract_cif_symmetry,
    extract_cif_tables,
    update_cif_tables,
)
from materials_data_studio.modules.xrd.cif_profile import apply_cif_profile
from materials_data_studio.modules.xrd.models import TofCalibration
from materials_data_studio.modules.xrd.parser import (
    XrdParseResult,
)
from materials_data_studio.modules.xrd.peak_fitting.models import PeakFitResult
from materials_data_studio.modules.xrd.radiation import CU_ALPHA1, CU_ALPHA2, CU_BETA
from materials_data_studio.modules.xrd.simulation import (
    SimulatedPattern,
    display_pattern_data,
    store_occupancy_preview_model,
)
from materials_data_studio.modules.xrd.transforms import (
    convert_x_axis,
    normalization_factor,
    tof_to_d,
)
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.plotting.styles import default_plot_style

LOGGER = logging.getLogger(__name__)

AXIS_LABELS = {
    AxisType.TWO_THETA: "2θ (deg)",
    AxisType.D_SPACING: "d (Å)",
    AxisType.INV_D: "1/d (Å⁻¹)",
    AxisType.TOF: "TOF",
    AxisType.Q: "Q (Å⁻¹)",
}


class XrdWorkflow:
    def _apply_normalization_to_all(self: Any) -> None:
        mode = str(self.normalization.currentData())
        datasets = [
            dataset for dataset in self.state.datasets if dataset.module_type is ModuleType.XRD
        ]
        for dataset in datasets:
            dataset.metadata["normalization"] = mode
        if datasets:
            self.state.modified = True
            self.refresh_plot()

    def _apply_wavelength_to_all(self: Any) -> None:
        wavelength = self.wavelength.value()
        datasets = [
            dataset for dataset in self.state.datasets if dataset.module_type is ModuleType.XRD
        ]
        for dataset in datasets:
            dataset.metadata["wavelength_a"] = wavelength
            dataset.metadata["radiation"] = self.wavelength_preset.currentText()
            if dataset.metadata.get("is_simulated_phase"):
                self._recalculate_cif_dataset(dataset)
        if datasets:
            self.state.modified = True
            self.refresh_plot()


    def _apply_current_cif_profile(self: Any, dataset: Dataset) -> None:
        positions = np.asarray(dataset.metadata.get("stick_two_theta_deg", []), dtype=float)
        intensities = np.asarray(dataset.metadata.get("stick_intensity", []), dtype=float)
        if len(positions) == 0 or len(positions) != len(intensities):
            return
        d_spacing_values = np.asarray(dataset.metadata.get("stick_d_spacing_a", []), dtype=float)
        sticks = self._live_cif_previews.get(dataset.dataset_id) or SimulatedPattern(
            positions,
            intensities,
            hkl_labels=list(dataset.metadata.get("stick_hkl_labels", [])),
            d_spacing_a=(d_spacing_values if len(d_spacing_values) == len(positions) else None),
        )
        self._write_cif_profile(dataset, sticks)
        self._refresh_live_plot_data()

    def _write_cif_profile(self: Any, dataset: Dataset, sticks: SimulatedPattern) -> None:
        pattern = apply_cif_profile(sticks, dataset.metadata, cell=self._profile_cell())
        px, py = display_pattern_data(pattern, dataset.metadata.get("radiation", "Custom"))
        dataset.processed_data["x"] = px
        dataset.processed_data["intensity"] = py

    def _store_background(self: Any, dataset: Dataset, background: np.ndarray, options: dict[str, Any]) -> None:
        dataset.processed_data["background"] = background
        dataset.metadata["background_method"] = "arpls"
        dataset.metadata["arpls_smoothness"] = options["smoothness"]
        dataset.metadata["arpls_convergence_ratio"] = options["convergence_ratio"]
        dataset.metadata["arpls_max_iterations"] = options["max_iterations"]
        dataset.metadata["background_enabled"] = False
        dataset.metadata["background_preview"] = True
        self.state.modified = True
        self.refresh_plot()

    def _toggle_background(self: Any, dataset: Dataset, enabled: bool) -> None:
        dataset.metadata["background_enabled"] = enabled
        dataset.metadata["background_preview"] = not enabled
        from materials_data_studio.core.processing import record_operation
        if enabled:
            record_operation(dataset, "background", {"smoothness": dataset.metadata.get("arpls_smoothness", 1e5), "convergence_ratio": dataset.metadata.get("arpls_convergence_ratio", .01), "max_iterations": dataset.metadata.get("arpls_max_iterations", 50)})
        self.state.modified = True
        self.refresh_plot()

    def _remove_background(self: Any, dataset: Dataset) -> None:
        dataset.processed_data.pop("background", None)
        from materials_data_studio.core.processing import record_operation
        record_operation(dataset, "clear_background", {})
        dataset.metadata["background_enabled"] = False
        dataset.metadata["background_preview"] = False
        self.state.modified = True
        self.refresh_plot()

    def _update_profile(self: Any, dataset: Dataset) -> None:
        dataset.metadata.update(
            particle_size_nm=self.particle_size.value(),
            isotropic_strain_percent=self.isotropic_strain.value(),
            preferred_orientation=self.orientation_enabled.isChecked(),
            orientation_geometry=self.orientation_geometry.currentData(),
            orientation_hkl=[field.value() for field in self.orientation_hkl],
            orientation_alignment=self.orientation_alignment.value(),
        )
        self.state.modified = True
        self._apply_current_cif_profile(dataset)

    def _resolve_labels(self: Any, dataset: Dataset, run_task, on_error):
        from threading import Event
        needs_indices = not any(dataset.metadata.get("phase_indices", [])) or not dataset.metadata.get("phase_index_ordering")
        if dataset.metadata.get("phase_label_enabled") and needs_indices and (not dataset.metadata.get("phase_indices_resolved") or not dataset.metadata.get("phase_index_ordering")) and dataset.metadata.get("label_reference") and dataset.dataset_id not in self._phase_label_jobs:
            from materials_data_studio.core.logging_config import user_data_directory
            from materials_data_studio.modules.xrd.phase_labels import resolve_indices
            from materials_data_studio.modules.xrd.phase_search import PhaseSearchService
            from materials_data_studio.modules.xrd.phase_store import PhaseStore
            reference = dict(dataset.metadata["label_reference"])
            positions = dataset.array("x").copy()
            stop = Event()
            self._phase_label_jobs.add(dataset.dataset_id)
            def work():
                service = PhaseSearchService(PhaseStore(user_data_directory() / "phase_search"))
                return resolve_indices(reference, positions, service, stop)
            def accept(labels):
                if not any(item is dataset for item in self.state.datasets) or dataset.metadata.get("label_reference") != reference or not np.array_equal(dataset.array("x"), positions):
                    return
                dataset.metadata["phase_indices"] = labels
                dataset.metadata["phase_index_ordering"] = 1
                dataset.metadata["phase_indices_resolved"] = True
                self.state.modified = True
                self.refresh_plot()
            task = run_task(self, "Read reflection indices", work, accept, state=self.state, cancelled=stop, on_error=on_error)
            task.finished.connect(lambda: self._phase_label_jobs.discard(dataset.dataset_id))
            return task

    def _finish_text_import(self: Any, path: Path, result: object, *, mapped: tuple[XrdParseResult, dict[str, Any]] | None = None) -> None:
        """Complete an XRD import on the GUI thread after background parsing."""
        imported = result if isinstance(result, ImportedSource) else None
        result = imported.result if imported else result
        if not isinstance(result, XrdParseResult):
            self._import_error(path, "The parser returned an invalid result.", "")
            return
        preview = result
        import_options = {}
        if mapped is not None:
            preview, import_options = mapped
        elif result.ambiguous and path.suffix.lower() != ".rasx":
            selection = self._preview_import(path, imported)
            if selection is None:
                return
            preview, import_options = selection
        source_axis = AxisType.TOF if import_options.get("axis") == "tof" else AxisType.TWO_THETA
        style = default_plot_style(len(self.dataset_list.datasets()), legend_text=path.stem)
        dataset = Dataset(
            display_name=path.stem,
            module_type=ModuleType.XRD,
            source_filename=str(path),
            source_hash=imported.sha256 if imported else source_sha256(path),
            source_bytes=imported.data if imported else path.read_bytes(),
            raw_data={"x": preview.x, "intensity": preview.intensity, **({"intensity_error": preview.intensity_error} if preview.intensity_error is not None else {})},
            metadata={
                "source_axis": source_axis.value,
                "import_options": import_options,
                "intensity_unit": import_options.get("y_unit", "counts"),
                "source_format": path.suffix.lower().removeprefix(".") or "text",
                "wavelength_a": 1.540598,
                "radiation": "Cu Kα1/2",
                "normalization": NormalizationMode.NONE.value,
                "scale": 1.0,
                "offset": 0.0,
                "background_enabled": False,
                "fit_ranges": [],
                "excluded_ranges": [],
            },
            warnings=preview.warnings,
            plot_style=style,
        )
        self.state.add_dataset(dataset)
        if preview.invalid_rows:
            LOGGER.warning(
                "%s: imported %d valid rows and rejected %d rows",
                path,
                preview.valid_rows,
                preview.invalid_rows,
            )
        self.refresh()

    def _finish_cif_import(
        self: Any,
        path: Path,
        document: object,
        settings: dict[str, Any],
        result: object,
    ) -> None:
        """Create a phase dataset after background diffraction simulation."""
        if not isinstance(document, CifDocument) or not isinstance(result, SimulatedPattern):
            self._import_error(path, "The CIF simulator returned an invalid result.", "")
            return
        pattern = result
        symmetry = extract_cif_symmetry(document)
        x_values, intensity = display_pattern_data(pattern, settings.get("radiation", "Custom"))
        assert x_values is not None and intensity is not None
        style = default_plot_style(len(self.dataset_list.datasets()), legend_text=path.stem)
        style.line_style = "-"
        style.marker = "none"
        target_id = settings.get("target_dataset_id")
        target = next(
            (dataset for dataset in self.state.datasets if dataset.dataset_id == target_id),
            None,
        )
        if target is not None:
            profile_settings = {**target.metadata, **settings, "space_group_name": symmetry.name}
            if any(profile_settings.get(key) for key in (
                "preferred_orientation", "particle_size_nm", "isotropic_strain_percent",
            )):
                cell = dataclasses.astuple(extract_cif_tables(document)[0]) if profile_settings.get("preferred_orientation") else ()
                pattern = apply_cif_profile(pattern, profile_settings, cell=cell)
                x_values, intensity = display_pattern_data(pattern, settings.get("radiation", "Custom"))
            target.processed_data.clear()
            target.processed_data["x"] = np.asarray(x_values, dtype=float)
            target.processed_data["intensity"] = np.asarray(intensity, dtype=float)
            target.metadata.update(
                {
                    "wavelength_a": settings["wavelength_a"],
                    "radiation": settings.get("radiation", "Custom"),
                    "scale": settings["relative_scale"],
                    "offset": settings["vertical_offset"],
                    "edited_cif": document.edited_text,
                    "stick_two_theta_deg": pattern.two_theta_deg.tolist(),
                    "stick_intensity": result.intensity.tolist(),
                    "stick_hkl_labels": pattern.hkl_labels or [],
                    "stick_d_spacing_a": (
                        pattern.d_spacing_a.tolist() if pattern.d_spacing_a is not None else []
                    ),
                    "space_group_name": symmetry.name,
                    "space_group_number": symmetry.number,
                    "crystal_system": symmetry.crystal_system,
                    "fwhm_deg": settings["fwhm_deg"],
                    "profile_step_deg": settings["profile_step_deg"],
                    "two_theta_range": list(settings["two_theta_range"]),
                    "background_enabled": False,
                    "background_preview": False,
                }
            )
            target.plot_style.line_style = "-"
            target.plot_style.marker = "none"
            self._occupancy_preview_models.pop(target.dataset_id, None)
            if pattern.occupancy_model is not None:
                self._occupancy_preview_models[target.dataset_id] = pattern.occupancy_model
            store_occupancy_preview_model(
                pattern.occupancy_model, target.processed_data, target.metadata
            )
            self.state.modified = True
            self.refresh()
            return
        dataset = Dataset(
            display_name=path.stem,
            module_type=ModuleType.XRD,
            source_filename=str(path),
            source_hash=hashlib.sha256(document.source_bytes or document.original_text.encode("utf-8")).hexdigest(),
            source_bytes=document.source_bytes or document.original_text.encode("utf-8"),
            raw_data={"x": x_values, "intensity": intensity},
            metadata={
                "source_axis": AxisType.TWO_THETA.value,
                "wavelength_a": settings["wavelength_a"],
                "radiation": settings.get("radiation", "Custom"),
                "normalization": NormalizationMode.NONE.value,
                "scale": settings["relative_scale"],
                "offset": settings["vertical_offset"],
                "background_enabled": False,
                "fit_ranges": [],
                "excluded_ranges": [],
                "is_simulated_phase": True,
                "edited_cif": document.edited_text,
                "stick_two_theta_deg": pattern.two_theta_deg.tolist(),
                "stick_intensity": pattern.intensity.tolist(),
                "stick_hkl_labels": pattern.hkl_labels or [],
                "stick_d_spacing_a": (
                    pattern.d_spacing_a.tolist() if pattern.d_spacing_a is not None else []
                ),
                "space_group_name": symmetry.name,
                "space_group_number": symmetry.number,
                "crystal_system": symmetry.crystal_system,
                "fwhm_deg": settings["fwhm_deg"],
                "profile_step_deg": settings["profile_step_deg"],
                "two_theta_range": list(settings["two_theta_range"]),
            },
            plot_style=style,
        )
        self.state.add_dataset(dataset)
        if pattern.occupancy_model is not None:
            self._occupancy_preview_models[dataset.dataset_id] = pattern.occupancy_model
        store_occupancy_preview_model(
            pattern.occupancy_model, dataset.processed_data, dataset.metadata
        )
        self.refresh()

    def _cif_peak_at(self: Any, dataset: Dataset, x: float) -> tuple[float, float, str] | None:
        preview = self._live_cif_previews.get(dataset.dataset_id)
        positions = np.asarray(
            preview.two_theta_deg
            if preview is not None
            else dataset.metadata.get("stick_two_theta_deg", []),
            dtype=float,
        )
        theta = np.deg2rad(positions / 2.0)
        positions = (
            positions
            + float(dataset.metadata.get("simulation_zero_shift_deg", 0.0))
            + float(dataset.metadata.get("simulation_displacement_coefficient_deg", 0.0))
            * np.cos(theta)
        )
        d_spacing = np.asarray(
            preview.d_spacing_a
            if preview is not None and preview.d_spacing_a is not None
            else dataset.metadata.get("stick_d_spacing_a", []),
            dtype=float,
        )
        hkl_labels = (
            preview.hkl_labels
            if preview is not None
            else dataset.metadata.get("stick_hkl_labels", [])
        )
        if (
            not isinstance(hkl_labels, list)
            or len(positions) == 0
            or len(d_spacing) != len(positions)
            or len(hkl_labels) != len(positions)
        ):
            return None
        try:
            display_positions = convert_x_axis(
                positions,
                AxisType.TWO_THETA,
                AxisType(str(self.display_axis.currentData())),
                wavelength_a=float(dataset.metadata.get("wavelength_a", 1.540598)),
            )
        except Exception:
            return None
        peak_index = int(np.argmin(np.abs(display_positions - x)))
        peak_x = float(display_positions[peak_index])
        curve = next(
            (
                candidate
                for candidate in self.current_spec.curves
                if candidate.label == dataset.display_name
            ),
            None,
        )
        if curve is None or len(curve.x) == 0:
            return None
        plotted_index = int(np.argmin(np.abs(curve.x - peak_x)))
        peak_y = float(curve.y[plotted_index])
        peak_y_view = (
            float(np.log10(peak_y)) if self.log_y_axis.isChecked() and peak_y > 0 else peak_y
        )
        return peak_x, peak_y_view, f"{hkl_labels[peak_index]}\nd = {d_spacing[peak_index]:.7g} Å"

    def _cursor_readout(self: Any, x: float, radiation: bool) -> tuple[str, list[tuple[str, float]]]:
        axis = AxisType(str(self.display_axis.currentData()))
        wavelength = CU_ALPHA1 if radiation and axis == AxisType.TWO_THETA else self.wavelength.value()
        angle = math.nan
        spacing = math.nan
        if axis == AxisType.TWO_THETA:
            angle = x
            if 0 < angle <= 180:
                spacing = wavelength / (2 * math.sin(math.radians(angle / 2)))
        else:
            if axis == AxisType.D_SPACING:
                spacing = x
            elif axis == AxisType.INV_D and x > 0:
                spacing = 1 / x
            elif axis == AxisType.Q and x > 0:
                spacing = math.tau / x
            elif axis == AxisType.TOF:
                with suppress(InvalidAxisConversionError):
                    spacing = float(tof_to_d(x, TofCalibration(
                        self.difa.value(), self.difc.value(), self.tzero.value()
                    )).item())
            if spacing >= wavelength / 2:
                angle = math.degrees(2 * math.asin(wavelength / (2 * spacing)))
        guides = []
        if radiation and axis == AxisType.TWO_THETA and math.isfinite(spacing):
            for label, wave in (("Cu Kα2", CU_ALPHA2), ("Cu Kβ", CU_BETA)):
                if spacing >= wave / 2:
                    guides.append((label, math.degrees(2 * math.asin(wave / (2 * spacing)))))
        angle_text = f"{angle:.6g}°" if math.isfinite(angle) else "—"
        spacing_text = f"{spacing:.6g} Å" if math.isfinite(spacing) and spacing > 0 else "—"
        other = "" if axis in (AxisType.TWO_THETA, AxisType.D_SPACING) else f"{AXIS_LABELS[axis]} = {x:.6g} · "
        return f"{other}2θ = {angle_text} · d = {spacing_text}", guides

    def build_plot_spec(self: Any) -> PlotSpec:
        """Build one PlotSpec using each dataset's wavelength and processing state."""
        display_axis = AxisType(str(self.display_axis.currentData()))
        curves: list[CurveSpec] = []
        incompatible: list[str] = []
        stacking_mode = str(self.stacking.currentData())
        automatic_offset = 0.0
        automatic_log_top: float | None = None
        log_scale = self.log_y_axis.isChecked()
        stack_value = self.stacking_offset.value()
        displayed = {}
        datasets = self.state.visible_datasets(ModuleType.XRD)
        parents = [dataset for dataset in datasets if not dataset.metadata.get("phase_annotation")]
        self._display_data_cache.retain({dataset.dataset_id for dataset in parents})
        for dataset_index, dataset in enumerate(parents):
            try:
                x_values, y_values = self._display_data_cache.get(dataset, display_axis)
                normalization = NormalizationMode(str(dataset.metadata.get("normalization", NormalizationMode.NONE.value)))
                intensity = np.asarray(dataset.array("intensity"), dtype=float)
                scale = float(dataset.metadata.get("scale", 1.0))
                offset = float(dataset.metadata.get("offset", 0.0))
                vertical_offset = 0.0
                vertical_multiplier = 1.0
                if log_scale and stacking_mode == "constant":
                    exponent = float(np.clip(dataset_index * np.log(stack_value), -700.0, 700.0))
                    vertical_multiplier = float(np.exp(exponent))
                elif log_scale and stacking_mode == "automatic":
                    positive = y_values[np.isfinite(y_values) & (y_values > 0)]
                    if positive.size and automatic_log_top is not None:
                        vertical_multiplier = (
                            automatic_log_top * stack_value / float(np.min(positive))
                        )
                elif stacking_mode == "constant":
                    vertical_offset = dataset_index * self.stacking_offset.value()
                elif stacking_mode == "automatic":
                    vertical_offset = automatic_offset
                if vertical_multiplier != 1. or vertical_offset != 0.:
                    y_values = y_values * vertical_multiplier + vertical_offset
                    y_values.setflags(write=False)
                if log_scale and stacking_mode == "automatic":
                    displayed_positive = y_values[np.isfinite(y_values) & (y_values > 0)]
                    if displayed_positive.size:
                        automatic_log_top = float(np.max(displayed_positive))
                elif stacking_mode == "automatic":
                    finite = y_values[np.isfinite(y_values)]
                    if finite.size:
                        automatic_offset += max(
                            float(np.ptp(finite)) * 1.1,
                            self.stacking_offset.value(),
                        )
            except Exception:
                incompatible.append(dataset.display_name)
                continue
            curves.append(
                CurveSpec(
                    x=x_values,
                    y=y_values,
                    label=dataset.display_name,
                    style=dataset.plot_style,
                )
            )
            displayed[dataset.dataset_id] = (dataset, x_values, y_values)
            background = dataset.processed_data.get("background")
            if (
                background is not None
                and dataset.metadata.get("background_preview", False)
                and not dataset.metadata.get("background_enabled", False)
            ):
                background_values = (
                    np.asarray(background, dtype=float)
                    * normalization_factor(x_values, intensity, normalization)
                    * scale
                    + offset
                ) * vertical_multiplier + vertical_offset
                curves.append(
                    CurveSpec(
                        x=x_values,
                        y=background_values,
                        label=f"{dataset.display_name} background",
                        style=PlotStyle(
                            color="#F97316",
                            line_style="--",
                            line_width=1.5,
                            marker="none",
                            legend_text=f"{dataset.display_name} background",
                        ),
                    )
                )
        from materials_data_studio.modules.xrd.phase_overlays import (
            annotation_data,
            visible_marker_masks,
        )
        marker_masks = visible_marker_masks(datasets)
        for dataset in datasets:
            if not dataset.metadata.get("phase_annotation"):
                continue
            parent_info = displayed.get(dataset.metadata.get("phase_parent"))
            if parent_info is None:
                continue
            parent, px, py = parent_info
            try:
                positions = convert_x_axis(dataset.array("x"), AxisType.TWO_THETA, display_axis,
                                           wavelength_a=float(parent.metadata.get("wavelength_a", 1.540598)),
                                           tof_calibration=TofCalibration(**parent.metadata["tof_calibration"]) if parent.metadata.get("tof_calibration") else None)
                if dataset.metadata["phase_annotation"] == "matched":
                    mask = marker_masks[dataset.dataset_id]
                    widths = np.asarray(dataset.raw_data.get("peak_width", np.zeros(len(positions))), float)
                    # Convert the fitted angular window to the displayed axis units.
                    edges = convert_x_axis(np.asarray(dataset.array("x"), float) + widths / 2, AxisType.TWO_THETA, display_axis,
                                           wavelength_a=float(parent.metadata.get("wavelength_a", 1.540598)),
                                           tof_calibration=TofCalibration(**parent.metadata["tof_calibration"]) if parent.metadata.get("tof_calibration") else None)
                    widths = 2 * np.abs(edges - positions)[mask]
                    positions = positions[mask]
                else:
                    mask, widths = None, None
                reference = self._display_data_cache.annotation_parent(parent.dataset_id, px, py)
                ax, ay = annotation_data(dataset, px, py, positions, log=log_scale, widths=widths, reference=reference)
                style = dataset.plot_style
                curve = CurveSpec(ax, ay, dataset.display_name, style)
                if dataset.metadata["phase_annotation"] == "ticks":
                    curve.style = dataclasses.replace(style, line_style="none", marker="|" if style.marker == "none" else style.marker)
                    curve.marker_sizes = style.marker_size * np.asarray(dataset.array("intensity"), float)[:len(ax)]
                elif dataset.metadata.get("phase_label_enabled"):
                    from materials_data_studio.modules.xrd.phase_labels import display_indices
                    assert mask is not None
                    indices = dataset.metadata.get("phase_indices", [])
                    labels = [display_indices(indices[i], dataset.metadata.get("phase_label_all", False)) if i < len(indices) else "" for i in np.flatnonzero(mask)]
                    formula = dataset.metadata.get("phase_formula", "")
                    curve.point_labels = tuple((formula + ", " + label if dataset.metadata.get("phase_label_formula") else label) if label else "" for label in labels)
                    curve.label_font = dataset.metadata.get("phase_label_font") or "Arial"
                    curve.label_size = dataset.metadata.get("phase_label_size", 10.)
                    curve.label_color = dataset.metadata.get("phase_label_color", style.color)
                    curve.label_angle = dataset.metadata.get("phase_label_angle", 90.)
                curves.append(curve)
            except (ValueError, InvalidAxisConversionError):
                incompatible.append(dataset.display_name)
        if incompatible:
            LOGGER.warning(
                "XRD datasets incompatible with %s: %s",
                display_axis,
                ", ".join(incompatible),
            )
            self.compatibility_warning.setText(
                "Not plotted because the selected axis is unavailable: " + ", ".join(incompatible)
            )
        else:
            self.compatibility_warning.clear()
        return PlotSpec(
            x_label=AXIS_LABELS[display_axis],
            y_label="Intensity",
            curves=curves,
            legend_enabled=self.legend_enabled.isChecked(),
            figure_width_cm=self.figure_width.value(),
            figure_height_cm=self.figure_height.value(),
            dpi=self.figure_dpi.value(),
            transparent=self.transparent.isChecked(),
            y_log_scale=self.log_y_axis.isChecked(),
        )

    def igor_reflection_traces(self: Any):  # type: ignore[no-untyped-def]
        """Return visible CIF reflection positions as editable native XY traces."""
        from materials_data_studio.plotting.igor_export import GraphExportTrace, split_axis_unit

        display_axis = AxisType(str(self.display_axis.currentData()))
        curves = self.current_spec.curves
        finite_y = (
            np.concatenate(
                [np.asarray(curve.y, dtype=float)[np.isfinite(curve.y)] for curve in curves]
            )
            if curves
            else np.asarray([], dtype=float)
        )
        if finite_y.size:
            if self.current_spec.y_log_scale:
                positive = finite_y[finite_y > 0]
                baseline = float(np.min(positive)) if positive.size else 1.0
            else:
                baseline = float(np.min(finite_y))
        else:
            baseline = 1.0 if self.current_spec.y_log_scale else 0.0
        _x_label, x_unit = split_axis_unit(self.current_spec.x_label)
        _y_label, y_unit = split_axis_unit(self.current_spec.y_label)
        traces = []
        for dataset in self.state.visible_datasets(ModuleType.XRD):
            if not dataset.metadata.get("is_simulated_phase"):
                continue
            preview = self._live_cif_previews.get(dataset.dataset_id)
            positions = np.asarray(
                preview.two_theta_deg
                if preview is not None
                else dataset.metadata.get("stick_two_theta_deg", []),
                dtype=float,
            )
            if positions.size == 0:
                continue
            try:
                converted = convert_x_axis(
                    positions,
                    AxisType.TWO_THETA,
                    display_axis,
                    wavelength_a=float(dataset.metadata.get("wavelength_a", 1.540598)),
                )
            except Exception:
                continue
            traces.append(
                GraphExportTrace(
                    converted,
                    np.full(converted.shape, baseline, dtype=float),
                    f"{dataset.display_name} Bragg positions",
                    PlotStyle(
                        color=dataset.plot_style.color,
                        line_style="none",
                        marker="|",
                        marker_size=max(5.0, dataset.plot_style.marker_size),
                    ),
                    role="reflection_positions",
                    x_unit=x_unit,
                    y_unit=y_unit,
                )
            )
        return traces

    def _apply_peak_fit_result(
        self: Any,
        phase_id: str,
        result: PeakFitResult,
        selected: set[str],
        *,
        show_progress: bool = True,
    ):
        phase = next(
            (dataset for dataset in self.state.datasets if dataset.dataset_id == phase_id),
            None,
        )
        if phase is None or not phase.metadata.get("is_simulated_phase"):
            if not show_progress:
                raise ValueError("The fitted CIF phase is no longer available.")
            self._report_error("Apply Peak Fit", "The fitted CIF phase is no longer available.")
            return
        recalculate = False
        if "lattice" in selected:
            document = CifDocument(
                Path(phase.source_filename),
                (
                    phase.source_bytes.decode("utf-8", errors="replace")
                    if phase.source_bytes is not None
                    else str(phase.metadata.get("edited_cif", ""))
                ),
                str(phase.metadata.get("edited_cif", "")),
            )
            cell, sites, _warnings = extract_cif_tables(document)
            symmetry = extract_cif_symmetry(document)
            cell_values = {
                name: (
                    result.parameters[name].value
                    if name in result.parameters
                    else float(getattr(cell, name))
                )
                for name in ("a", "b", "c", "alpha", "beta", "gamma")
            }
            constrained = constrain_unit_cell(
                UnitCell(**cell_values), symmetry, changed_parameter="a"
            )
            update_cif_tables(document, constrained, sites, symmetry)
            phase.metadata["edited_cif"] = document.edited_text
            recalculate = True
        if "wavelength" in selected:
            phase.metadata["wavelength_a"] = result.parameters["wavelength"].value
            recalculate = True
        if "shifts" in selected:
            phase.metadata["simulation_zero_shift_deg"] = result.parameters["zero_shift"].value
            phase.metadata["simulation_displacement_coefficient_deg"] = result.parameters[
                "displacement"
            ].value
        if "profile" in selected:
            phase.metadata["fwhm_deg"] = result.parameters["fwhm"].value
            recalculate = True
        if "scale" in selected and result.groups:
            fwhm = result.parameters["fwhm"].value
            eta = result.parameters["eta"].value
            peak_maximum = (1.0 - eta) * 2.0 * np.sqrt(np.log(2.0)) / (
                fwhm * np.sqrt(np.pi)
            ) + eta * 2.0 / (np.pi * fwhm)
            phase.metadata["scale"] = (
                max(group.fitted_area for group in result.groups) * peak_maximum / 100.0
            )
        self.state.modified = True
        if recalculate:
            window = self._peak_fitting_window
            on_error = window.status.appendPlainText if not show_progress and window is not None else None
            return self._recalculate_cif_dataset(phase, show_progress=show_progress, on_error=on_error)
        self.refresh_plot()

    def _recalculate_cif_dataset(self: Any, dataset: Dataset, *, show_progress=True, on_error=None):
        source_path = Path(dataset.source_filename)
        original_text = (
            dataset.source_bytes.decode("utf-8", errors="replace")
            if dataset.source_bytes is not None
            else str(dataset.metadata.get("edited_cif", ""))
        )
        document = CifDocument(
            source_path,
            original_text,
            str(dataset.metadata.get("edited_cif", original_text)),
        )
        settings: dict[str, Any] = {
            "wavelength_a": float(dataset.metadata.get("wavelength_a", 1.540598)),
            "radiation": dataset.metadata.get("radiation", "Custom"),
            "two_theta_range": tuple(dataset.metadata.get("two_theta_range", (1.0, 90.0))),
            "fwhm_deg": dataset.metadata.get("fwhm_deg", 0.15),
            "profile_step_deg": float(dataset.metadata.get("profile_step_deg", 0.01)),
            "relative_scale": float(dataset.metadata.get("scale", 1.0)),
            "vertical_offset": float(dataset.metadata.get("offset", 0.0)),
            "target_dataset_id": dataset.dataset_id,
        }
        return self._queue_cif(source_path, document, settings, show_progress=show_progress, on_error=on_error)



class XrdModuleState:
    def serialize_state(self: Any) -> dict[str, Any]:
        if self.widget is not None:
            self._state["display_axis"] = str(self.widget.display_axis.currentData())
            self._state["y_log_scale"] = self.widget.log_y_axis.isChecked()
            self._state["stacking"] = str(self.widget.stacking.currentData())
            self._state["stacking_offset"] = self.widget.stacking_offset.value()
            self._state["splitter_sizes"] = self.widget.splitter.sizes()
            self._state["background"] = {
                "smoothness": self.widget.arpls_smoothness.value(),
                "convergence_ratio": self.widget.arpls_ratio.value(),
                "max_iterations": self.widget.arpls_iterations.value(),
            }
            self._state["figure"] = {
                "legend_enabled": self.widget.legend_enabled.isChecked(),
                "width_cm": self.widget.figure_width.value(),
                "height_cm": self.widget.figure_height.value(),
                "dpi": self.widget.figure_dpi.value(),
                "transparent": self.widget.transparent.isChecked(),
                "current_view": self.widget.export_current_view.isChecked(),
            }
            self._state["peak_fitting"] = self.widget.peak_fitting_state()
            if sequence := self.widget.sequence_state():
                self._state["sequential_le_bail"] = sequence
            self._state["phase_search"] = self.widget.phase_search_state()
        return dict(self._state)

    def restore_state(self: Any, state: dict[str, Any]) -> None:
        self._state = dict(state)
        if self.widget is not None:
            index = self.widget.display_axis.findData(state.get("display_axis"))
            if index >= 0:
                self.widget.display_axis.setCurrentIndex(index)
            self.widget.log_y_axis.setChecked(bool(state.get("y_log_scale", False)))
            stacking_index = self.widget.stacking.findData(state.get("stacking"))
            if stacking_index >= 0:
                self.widget.stacking.setCurrentIndex(stacking_index)
            self.widget.stacking_offset.setValue(
                float(state.get("stacking_offset", 100.0))
            )
            sizes = state.get("splitter_sizes")
            if isinstance(sizes, list):
                self.widget.splitter.setSizes([int(value) for value in sizes])
            background = state.get("background")
            if isinstance(background, dict):
                self.widget.arpls_smoothness.setValue(
                    float(background.get("smoothness", 1.0e5))
                )
                self.widget.arpls_ratio.setValue(
                    float(background.get("convergence_ratio", 0.01))
                )
                self.widget.arpls_iterations.setValue(
                    int(background.get("max_iterations", 50))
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
            peak_fitting = state.get("peak_fitting")
            self.widget.restore_peak_fitting_state(
                peak_fitting if isinstance(peak_fitting, dict) else {}
            )
            self.widget.restore_sequence_state(state.get("sequential_le_bail", {}))
            self.widget.restore_phase_search_state(state.get("phase_search", {}))
            self.widget.refresh()
