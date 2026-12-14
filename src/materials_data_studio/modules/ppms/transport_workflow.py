"""Shared transport operations for desktop and native clients."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from materials_data_studio.core.fit_datasets import is_saved_fit, save_fit_curve
from materials_data_studio.core.fit_results import ResultRow
from materials_data_studio.core.models import Dataset, ModuleType, PlotStyle, source_sha256
from materials_data_studio.core.source_io import ImportedSource
from materials_data_studio.core.units import FieldUnit, convert_field
from materials_data_studio.modules.ppms.resistivity import (
    fit_arrhenius,
    fit_mott_vrh,
    geometry_factor,
    resistance_to_resistivity,
    segment_transport,
    source_resistivity_to_ohm_cm,
)
from materials_data_studio.modules.ppms.resistivity_parser import (
    ResistivityParseResult,
)
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.plotting.styles import default_plot_style


def _default_bridge_setting(
    bridge: int, available: bool, name: str, source: str, kind: str, unit: str
) -> dict[str, Any]:
    style = default_plot_style(bridge - 1, name or f"Bridge {bridge}")
    return {
        "visible": available,
        "name": name or f"Bridge {bridge}",
        "source": source,
        "kind": kind,
        "unit": unit,
        "geometry_mode": "width_thickness_length",
        "width_cm": 0.0,
        "thickness_cm": 0.0,
        "length_cm": 0.0,
        "style": style.to_dict(),
    }


class TransportWorkflow:
    def _add_result(
        self: Any, path: Path, result: ResistivityParseResult, source: ImportedSource | None = None
    ) -> None:
        raw: dict[str, np.ndarray] = {
            "timestamp_s": result.timestamp_s,
            "temperature_k": result.temperature_k,
            "field_oe": result.field_oe,
            "measurement_order": result.measurement_order,
        }
        bridge_settings: dict[str, Any] = {}
        bridge_metadata: dict[str, Any] = {}
        for bridge, values in result.bridge_data.items():
            for key, array in values.items():
                raw[f"bridge_{bridge}_{key}"] = array
            metadata = result.bridges[bridge]
            bridge_metadata[str(bridge)] = {
                "sample_name": metadata.sample_name,
                "cross_section": metadata.cross_section,
                "length": metadata.length,
                "configured_unit": metadata.configured_unit,
                "available": metadata.available,
                "source_columns": metadata.source_columns,
            }
            bridge_settings[str(bridge)] = _default_bridge_setting(
                bridge,
                metadata.available,
                metadata.sample_name,
                metadata.selected_source,
                metadata.selected_kind,
                metadata.selected_unit,
            )
        dataset = Dataset(
            path.stem,
            ModuleType.PPMS,
            raw,
            source_filename=str(path),
            source_hash=source.sha256 if source else source_sha256(path),
            source_bytes=source.data if source else path.read_bytes(),
            metadata={
                "ppms_kind": self.kind,
                "bridges": bridge_metadata,
                "bridge_settings": bridge_settings,
                "plot_type": "rho_t",
                "selected_segment": 0,
                "manual_segment_bounds": {},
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

    def _settings(self: Any, dataset: Dataset) -> dict[str, dict[str, Any]]:
        settings = dataset.metadata.get("bridge_settings", {})
        return settings if isinstance(settings, dict) else {}

    def _bridge_setting(self: Any, dataset: Dataset, bridge: int) -> dict[str, Any]:
        setting = self._settings(dataset).get(str(bridge), {})
        return setting if isinstance(setting, dict) else {}

    def _segments(self: Any, dataset: Dataset):
        from dataclasses import replace

        from materials_data_studio.core.array_revision import ArrayRevisionCache
        if not hasattr(self, "_segment_cache"):
            self._segment_cache = ArrayRevisionCache(32)
        arrays = (dataset.array("temperature_k"), dataset.array("field_oe"), dataset.array("measurement_order"))
        mode = str(dataset.metadata.get("plot_type", "rho_t"))
        def calculate():
            result = segment_transport(*arrays[:2], mode=mode, measurement_order=arrays[2])
            for segment in result:
                segment.indices.setflags(write=False)
            return result
        return [replace(segment) for segment in self._segment_cache.get_or_create(arrays, mode, calculate)]

    def _selected_segment(self: Any, dataset: Dataset):
        if dataset.metadata.get("measurement_parent") or dataset.metadata.get("fit_model"):
            from dataclasses import replace

            from materials_data_studio.core.array_revision import ArrayRevisionCache
            from materials_data_studio.modules.ppms.resistivity import TransportSegment
            if not hasattr(self, "_branch_segment_cache"):
                self._branch_segment_cache = ArrayRevisionCache(32)
            values = np.asarray(dataset.array("field_oe"), dtype=float)
            def calculate():
                indices = np.arange(len(values), dtype=np.int64)
                indices.setflags(write=False)
                return TransportSegment(0, indices, "temperature", "manual branch", float(np.mean(values)), float(np.min(values)), float(np.max(values)))
            segment = replace(self._branch_segment_cache.get_or_create((values,), "branch", calculate))
            return segment, [segment]
        segments = self._segments(dataset)
        index = min(int(dataset.metadata.get("selected_segment", 0)), len(segments) - 1)
        selected = segments[index]
        overrides = dataset.metadata.get("manual_segment_bounds", {})
        stored = overrides.get(str(selected.segment_id)) if isinstance(overrides, dict) else None
        if isinstance(stored, list) and len(stored) == 2:
            start = max(0, min(int(stored[0]), len(dataset.array("temperature_k")) - 1))
            stop = max(start, min(int(stored[1]), len(dataset.array("temperature_k")) - 1))
            indices = np.arange(start, stop + 1, dtype=np.int64)
            indices.setflags(write=False)
            selected.indices = indices
        return selected, segments

    def _save_bridge(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        setting = self._bridge_setting(dataset, int(self.bridge.currentData()))
        setting.update(
            {
                "geometry_mode": "width_thickness_length",
                "width_cm": self.sample_width.value(),
                "thickness_cm": self.thickness.value(),
                "length_cm": self.length.value(),
            }
        )
        dataset.processed_data.clear()
        dataset.analysis_results.clear()
        self.state.modified = True
        self._update_geometry_status(setting)
        self.refresh_plot()

    def _factor(self: Any, setting: dict[str, Any]) -> float:
        return geometry_factor(
            "width_thickness_length",
            width_cm=float(setting.get("width_cm", 0)),
            thickness_cm=float(setting.get("thickness_cm", 0)),
            length_cm=float(setting.get("length_cm", 0)),
        )

    def _update_geometry_status(self: Any, setting: dict[str, Any]) -> None:
        if setting.get("kind") == "resistivity":
            self.geometry_status.setText("Already geometry corrected; geometry is not applied.")
            return
        try:
            self.geometry_status.setText(f"A/L = {self._factor(setting):.8g} cm")
        except Exception:
            self.geometry_status.setText("Geometry incomplete; raw resistance remains available.")

    def _bridge_values(
        self: Any, dataset: Dataset, bridge: int, *, resistivity: bool
    ) -> tuple[np.ndarray, np.ndarray | None]:
        setting = self._bridge_setting(dataset, bridge)
        source = str(setting.get("source", ""))
        if not source:
            raise ValueError(f"Bridge {bridge} has no selected source.")
        values = np.asarray(dataset.array(f"bridge_{bridge}_{source}"), dtype=float)
        error_key = f"bridge_{bridge}_standard_deviation"
        error = (
            np.asarray(dataset.array(error_key), dtype=float)
            if error_key in dataset.raw_data
            else None
        )
        kind = str(setting.get("kind", ""))
        if not resistivity:
            if kind != "resistance":
                raise ValueError(f"Bridge {bridge} supplies already corrected resistivity, not raw resistance.")
            return values, error
        from materials_data_studio.core.array_revision import ArrayRevisionCache
        if not hasattr(self, "_bridge_cache"):
            self._bridge_cache = ArrayRevisionCache(32)
        unit = str(setting.get("unit"))
        factor = {"ohm_cm": 1.0, "ohm_m": 100.0, "mohm_cm": 1e-3}.get(unit) if kind == "resistivity" else self._factor(setting)
        def convert():
            if kind == "resistivity":
                converted = source_resistivity_to_ohm_cm(values, unit)
            else:
                assert factor is not None
                converted = resistance_to_resistivity(values, factor)
            propagated = None if error is None or factor is None else error * factor
            converted.setflags(write=False)
            if propagated is not None:
                propagated.setflags(write=False)
            return converted, propagated
        return self._bridge_cache.get_or_create((values,) if error is None else (values, error), (kind, unit, factor), convert)

    def _transform(
        self: Any, temperature: np.ndarray, values: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray, str, str]:
        mode = str(self.display_mode.currentData())
        vertical = "ρ" if self.vertical_unit.currentData() == "resistivity" else "R"
        if mode == "arrhenius":
            scale = 1000.0 if self.arrhenius_x.currentData() == "thousand" else 1.0
            return (
                scale / temperature,
                np.log(values),
                "1000/T (K⁻¹)" if scale == 1000 else "1/T (K⁻¹)",
                f"ln({vertical})",
            )
        if mode == "vrh":
            dimension = int(self.vrh_dimension.currentData())
            p = 1 / (dimension + 1)
            return temperature ** (-p), np.log(values), f"T^(-{p:.4g})", f"ln({vertical})"
        return (
            temperature,
            values,
            "Temperature (K)",
            ("ρ (ohm·cm)" if vertical == "ρ" else "R (ohm)"),
        )

    def build_plot_spec(self: Any) -> PlotSpec:
        curves: list[CurveSpec] = []
        x_label, y_label = "Temperature (K)", "ρ (ohm·cm)"
        mode = str(self.plot_type.currentData())
        resistivity = self.vertical_unit.currentData() == "resistivity"
        for dataset in self.dataset_list.datasets():
            if not dataset.visible or dataset.metadata.get("measurement_container"):
                continue
            if dataset.metadata.get("fit_model") and mode != "rho_t":
                continue
            if dataset.metadata.get("measurement_parent") and dataset.metadata.get("measurement_branch", {}).get("mode") != mode:
                continue
            dataset.plot_warning = ""
            segment, _segments = self._selected_segment(dataset)
            indices = segment.indexer
            for bridge in range(1, 5):
                setting = self._bridge_setting(dataset, bridge)
                if dataset.metadata.get("measurement_parent") and bridge != dataset.metadata["measurement_branch"]["bridge"]:
                    continue
                if not setting.get("visible"):
                    continue
                try:
                    values, error = self._bridge_values(dataset, bridge, resistivity=resistivity)
                    sigma = error[indices] if error is not None else None
                    temperature = np.asarray(dataset.array("temperature_k"), dtype=float)
                    if mode == "rho_h":
                        field_unit = FieldUnit(str(self.field_unit.currentData()))
                        x = convert_field(dataset.array("field_oe")[indices], field_unit)
                        y = values[indices]
                        x_label = f"Magnetic field ({field_unit.value})"
                        y_label = "ρ (ohm·cm)" if resistivity else "R (ohm)"
                    else:
                        x, y, x_label, y_label = self._transform(
                            temperature[indices], values[indices]
                        )
                        if sigma is not None and self.display_mode.currentData() in {"arrhenius", "vrh"}:
                            with np.errstate(divide="ignore", invalid="ignore"):
                                sigma = sigma / np.abs(values[indices])
                    style_data = setting.get("style", {})
                    style = (
                        PlotStyle.from_dict(style_data)
                        if isinstance(style_data, dict)
                        else dataset.plot_style
                    )
                    is_fit = bool(dataset.metadata.get("fit_model"))
                    label = dataset.display_name if is_fit else f"{dataset.display_name} — {setting.get('name')} — {segment.label}"
                    source_id = str(dataset.metadata.get("fit_source", dataset.dataset_id))
                    curves.append(
                        CurveSpec(
                            x,
                            y,
                            label,
                            style,
                            error_y=sigma,
                            stack_group=f"{source_id}:{bridge}",
                        )
                    )
                    fit_key = (
                        f"bridge_{bridge}_arrhenius_fit"
                        if self.display_mode.currentData() == "arrhenius"
                        else f"bridge_{bridge}_vrh_fit"
                    )
                    if mode == "rho_t" and self.display_mode.currentData() in {"arrhenius", "vrh"} and fit_key in dataset.processed_data and not is_saved_fit(dataset, fit_key):
                        fit = np.asarray(dataset.processed_data[fit_key], dtype=float)[indices]
                        result = dataset.analysis_results.get(f"{self.display_mode.currentData()}_bridge_{bridge}", {})
                        fit_mask = (temperature[indices] >= result.get("minimum_k", -np.inf)) & (temperature[indices] <= result.get("maximum_k", np.inf)) & np.isfinite(fit)
                        fit_style = PlotStyle(
                            color=style.color,
                            line_style="--",
                            marker="none",
                            legend_text=f"{setting.get('name')} fit",
                        )
                        curves.append(CurveSpec(x[fit_mask], fit[fit_mask], fit_style.legend_text, fit_style))
                except Exception as exc:
                    dataset.plot_warning = f"Not plotted: {exc}"
                    continue
        log_y = self.log_y.isChecked() and (mode == "rho_h" or self.display_mode.currentData() == "normal")
        return PlotSpec(
            x_label,
            y_label,
            self.plot_stacking.apply(curves, logarithmic=log_y),
            legend_enabled=self.legend.isChecked(),
            y_log_scale=log_y,
            figure_width_cm=self.figure_width.value(),
            figure_height_cm=self.figure_height.value(),
            dpi=self.figure_dpi.value(),
            transparent=self.transparent.isChecked(),
        )

    def _run_fit(self: Any, *, on_error=None) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None or dataset.metadata.get("fit_model") or self.plot_type.currentData() != "rho_t":
            return
        bridge = int(self.bridge.currentData())
        try:
            segment, _segments = self._selected_segment(dataset)
            values, error = self._bridge_values(
                dataset,
                bridge,
                resistivity=self.vertical_unit.currentData() == "resistivity",
            )
            indices = segment.indices
            temperature = np.asarray(dataset.array("temperature_k"), dtype=float)[indices]
            fit_error = (
                error[indices] if error is not None and self.fit_weighted.isChecked() else None
            )
            model = str(self.display_mode.currentData())
            if model == "arrhenius":
                result = fit_arrhenius(
                    temperature,
                    values[indices],
                    minimum_k=self.fit_min.value(),
                    maximum_k=self.fit_max.value(),
                    error=fit_error,
                )
                key = f"bridge_{bridge}_arrhenius_fit"
            elif model == "vrh":
                result = fit_mott_vrh(
                    temperature,
                    values[indices],
                    dimension=int(self.vrh_dimension.currentData()),
                    minimum_k=self.fit_min.value(),
                    maximum_k=self.fit_max.value(),
                    error=fit_error,
                )
                key = f"bridge_{bridge}_vrh_fit"
            else:
                if on_error is not None:
                    raise ValueError("Choose Arrhenius or variable-range hopping mode before fitting.")
                return
            full_fit = np.full(len(values), np.nan)
            full_residual = np.full(len(values), np.nan)
            full_fit[indices] = result.fitted_values
            transformed_y = np.log(values[indices])
            full_residual[indices] = transformed_y - result.fitted_values
            dataset.processed_data[key] = full_fit
            dataset.processed_data["transport_fit_residual"] = full_residual
            self.show_results(0)
            dataset.analysis_results[f"{model}_bridge_{bridge}"] = {
                "slope": result.slope,
                "intercept": result.intercept,
                "slope_error": result.slope_error,
                "intercept_error": result.intercept_error,
                "r_squared": result.r_squared,
                "point_count": result.point_count,
                "excluded_count": result.excluded_count,
                "activation_energy_ev": result.activation_energy_ev,
                "activation_energy_error_ev": result.activation_energy_error_ev,
                "characteristic_temperature_k": result.characteristic_temperature_k,
                "characteristic_temperature_error_k": result.characteristic_temperature_error_k,
                "prefactor": result.prefactor,
                "prefactor_error": result.prefactor_error,
                "minimum_k": self.fit_min.value(),
                "maximum_k": self.fit_max.value(),
                "bridge": bridge,
                "segment_id": segment.segment_id,
                "dimension": int(self.vrh_dimension.currentData()),
                "vertical_source": str(self.vertical_unit.currentData()),
            }
            from materials_data_studio.core.processing import record_operation
            parameters = {"x": "__transport_temperature", "y": "__transport_value", "bridge": bridge, "vertical_source": str(self.vertical_unit.currentData()), "sigma": "__transport_sigma" if fit_error is not None else None, "minimum_k": self.fit_min.value(), "maximum_k": self.fit_max.value()}
            if model == "vrh":
                parameters["dimension"] = int(self.vrh_dimension.currentData())
            record_operation(dataset, "mott_vrh" if model == "vrh" else "arrhenius", parameters)
            fit_mask = ((temperature >= self.fit_min.value()) & (temperature <= self.fit_max.value())
                        & np.isfinite(result.fitted_values))
            self._save_transport_fit(dataset, bridge, key, model, indices[fit_mask],
                                     temperature[fit_mask], np.exp(result.fitted_values[fit_mask]))
            self.state.modified = True
            self._refresh_result(dataset)
            self.refresh_plot()
        except Exception as exc:
            if on_error is not None:
                raise
            self._report_error("Transport Fit Error", str(exc))

    def _reset_fit(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        bridge = int(self.bridge.currentData())
        model = str(self.display_mode.currentData())
        dataset.analysis_results.pop(f"{model}_bridge_{bridge}", None)
        dataset.processed_data.pop(f"bridge_{bridge}_{model}_fit", None)
        dataset.processed_data.pop("transport_fit_residual", None)
        self.state.modified = True
        self._refresh_result(dataset)
        self.refresh_plot()

    def _refresh_result(self: Any, dataset: Dataset | None) -> None:
        self._set_result_summary(dataset)
        bridge = self.bridge.currentData()
        model = str(self.display_mode.currentData())
        result = dataset.analysis_results.get(f"{model}_bridge_{bridge}") if dataset and bridge is not None else None
        if not isinstance(result, dict):
            self.fit_result.clear()
            return
        if model == "arrhenius":
            energy = result.get("activation_energy_ev")
            energy_error = result.get("activation_energy_error_ev")
            rows = [ResultRow("Activation energy", energy, energy_error, "eV")]
            if energy is not None:
                rows.append(ResultRow("Activation energy", float(energy) * 1000,
                                      float(energy_error) * 1000 if energy_error is not None else None, "meV"))
            slope_unit = "K"
        else:
            dimension = int(result.get("dimension", 3))
            rows = [
                ResultRow("Characteristic temperature", result.get("characteristic_temperature_k"),
                          result.get("characteristic_temperature_error_k"), "K"),
                ResultRow("Dimension", dimension),
            ]
            slope_unit = f"K^(1/{dimension + 1})"
        vertical_source = str(result.get("vertical_source", ""))
        prefactor_unit = {"raw": "Ω", "resistivity": "Ω·cm"}.get(vertical_source, "")
        rows.extend((
            ResultRow("Prefactor", result.get("prefactor"), result.get("prefactor_error"), prefactor_unit),
            ResultRow("Slope", result.get("slope"), result.get("slope_error"), slope_unit),
            ResultRow("Intercept", result.get("intercept"), result.get("intercept_error")),
            ResultRow("R²", result.get("r_squared")),
            ResultRow("Included points", result.get("point_count")),
            ResultRow("Excluded points", result.get("excluded_count")),
            ResultRow("Minimum temperature", result.get("minimum_k"), unit="K"),
            ResultRow("Maximum temperature", result.get("maximum_k"), unit="K"),
        ))
        self.fit_result.set_rows(rows)

    def serialize_state(self: Any) -> dict[str, Any]:
        return {
            "plot_type": str(self.plot_type.currentData()),
            "plot_tab": self.plot_tabs.currentIndex(),
            "vertical_unit": str(self.vertical_unit.currentData()),
            "display_mode": str(self.display_mode.currentData()),
            "arrhenius_x": str(self.arrhenius_x.currentData()),
            "field_unit": str(self.field_unit.currentData()),
            "log_y": self.log_y.isChecked(),
            "legend": self.legend.isChecked(),
            "figure_width": self.figure_width.value(),
            "figure_height": self.figure_height.value(),
            "figure_dpi": self.figure_dpi.value(),
            "transparent": self.transparent.isChecked(),
            "splitter_sizes": self.splitter.session_sizes(),
            "stacking": self.plot_stacking.serialize(),
        }

    def restore_state(self: Any, state: dict[str, Any]) -> None:
        for combo, key in (
            (self.plot_type, "plot_type"),
            (self.vertical_unit, "vertical_unit"),
            (self.display_mode, "display_mode"),
            (self.arrhenius_x, "arrhenius_x"),
            (self.field_unit, "field_unit"),
        ):
            index = combo.findData(state.get(key))
            if index >= 0:
                combo.setCurrentIndex(index)
        self.log_y.setChecked(bool(state.get("log_y", False)))
        self.legend.setChecked(bool(state.get("legend", True)))
        tab_index = int(
            state.get(
                "plot_tab",
                1 if state.get("plot_type") == "rho_h" else 0,
            )
        )
        self.plot_tabs.setCurrentIndex(max(0, min(tab_index, 1)))
        self.figure_width.setValue(float(state.get("figure_width", 16)))
        self.figure_height.setValue(float(state.get("figure_height", 11)))
        self.figure_dpi.setValue(int(state.get("figure_dpi", 300)))
        self.transparent.setChecked(bool(state.get("transparent", False)))
        self.plot_stacking.restore(state.get("stacking", {}))
        self.splitter.restore_session_sizes(state.get("splitter_sizes"))
        self.refresh()

    def _source_changed(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None or self.source.currentData() is None:
            return
        bridge = int(self.bridge.currentData())
        setting = self._bridge_setting(dataset, bridge)
        source = str(self.source.currentData())
        setting["source"] = source
        if source == "resistance":
            setting.update({"kind": "resistance", "unit": "ohm"})
        elif source == "resistivity_ohm":
            configured = (
                dataset.metadata.get("bridges", {}).get(str(bridge), {}).get("configured_unit", "")
            )
            setting.update(
                {
                    "kind": "resistance"
                    if str(configured).lower() in {"ohm", "ohms"}
                    else "unknown",
                    "unit": "ohm",
                }
            )
        else:
            setting.update({"kind": "resistivity", "unit": source.removeprefix("resistivity_")})
        dataset.processed_data.clear()
        dataset.analysis_results.clear()
        self.state.modified = True
        self._update_geometry_status(setting)
        self.refresh_plot()

    def _residual_spec(self: Any) -> PlotSpec:
        dataset = self.dataset_list.current_dataset()
        curves: list[CurveSpec] = []
        if dataset is not None:
            model = str(self.display_mode.currentData())
            bridge = int(self.bridge.currentData())
            key = f"bridge_{bridge}_{model}_fit"
            fitted = dataset.processed_data.get(key)
            if fitted is not None and model in {"arrhenius", "vrh"} and self.plot_type.currentData() == "rho_t":
                segment, _segments = self._selected_segment(dataset)
                temperature = np.asarray(dataset.array("temperature_k"), dtype=float)[
                    segment.indices
                ]
                values, _error = self._bridge_values(dataset, bridge, resistivity=self.vertical_unit.currentData() == "resistivity")
                with np.errstate(divide="ignore", invalid="ignore"):
                    residual_values = np.log(values) - np.asarray(fitted, dtype=float)
                result = dataset.analysis_results.get(f"{model}_bridge_{bridge}", {})
                mask = (temperature >= result.get("minimum_k", -np.inf)) & (temperature <= result.get("maximum_k", np.inf)) & np.isfinite(residual_values[segment.indices])
                curves.append(
                    CurveSpec(
                        temperature[mask],
                        residual_values[segment.indices][mask],
                        "Fit residual",
                        dataset.plot_style,
                    )
                )
        return PlotSpec("Temperature (K)", "ln-value residual", curves, legend_enabled=False)

    def _save_transport_fit(self: Any, dataset: Dataset, bridge: int, key: str, model: str,
                            indices: np.ndarray, temperature: np.ndarray, values: np.ndarray) -> None:
        if not len(temperature):
            return
        original = self._bridge_setting(dataset, bridge)
        kind = str(original["kind"])
        if kind == "resistance":
            source, unit = "resistance", "ohm"
            if self.vertical_unit.currentData() == "resistivity":
                values = values / self._factor(original)
        else:
            source, kind, unit = "resistivity_ohm_cm", "resistivity", "ohm_cm"
        order = np.argsort(temperature, kind="stable")
        setting = {**original, "visible": True, "source": source, "kind": kind, "unit": unit}
        caption = "Arrhenius fit" if model == "arrhenius" else "Mott VRH fit"
        fit = save_fit_curve(self.state, dataset, key, f"{caption} · Bridge {bridge}", {
            "temperature_k": temperature[order], "field_oe": dataset.array("field_oe")[indices][order],
            "measurement_order": np.arange(len(order)), f"bridge_{bridge}_{source}": values[order],
        }, {"ppms_kind": self.kind, "plot_type": "rho_t", "fit_bridge": bridge,
             "bridges": {str(bridge): {"available": True, "source_columns": [source]}},
             "bridge_settings": {str(bridge): setting}})
        setting["style"] = fit.plot_style.to_dict()
        self.dataset_list.refresh()
