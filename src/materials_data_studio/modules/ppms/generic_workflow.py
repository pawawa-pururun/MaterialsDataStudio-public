"""Shared generic operations for desktop and native clients."""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from threading import Event
from typing import Any

import numpy as np

from materials_data_studio.core.fit_datasets import is_saved_fit, save_fit_curve
from materials_data_studio.core.fit_results import ResultRow
from materials_data_studio.core.models import Dataset, ModuleType, PlotStyle, source_sha256
from materials_data_studio.core.source_io import ImportedSource
from materials_data_studio.modules.mpms.formula import calculate_molar_mass
from materials_data_studio.modules.ppms.generic import (
    evaluate_expression,
    fit_user_expression,
)
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.plotting.styles import default_plot_style


class GenericWorkflow:
    def apply_duplicate_column(self: Any, dataset: Dataset, descriptor: dict[str, Any]) -> None:
        key = f"calculated_{uuid.uuid4().hex}"
        name = f"{descriptor.get('name', 'Column')} copy"
        dataset.processed_data[key] = np.array(self._array(dataset, descriptor), copy=True)
        self._descriptors(dataset).append(
            {
                "key": key,
                "name": name,
                "symbol": self._unique_symbol(dataset, name),
                "kind": descriptor.get("kind", "numeric"),
                "origin": "duplicate",
            }
        )
        self.state.modified = True
        self._load_selected(dataset)

    def apply_delete_column(self: Any, dataset: Dataset, descriptor: dict[str, Any]) -> None:
        self._descriptors(dataset).remove(descriptor)
        dataset.processed_data.pop(descriptor["key"], None)
        from materials_data_studio.core.processing import invalidate_results
        invalidate_results(dataset, "Input column removed")
        self.state.modified = True
        self._load_selected(dataset)

    def apply_edit_column(self: Any, dataset: Dataset, descriptor: dict[str, Any], edited) -> None:
        dataset.processed_data[descriptor["key"]] = edited
        from materials_data_studio.core.processing import invalidate_results
        invalidate_results(dataset, "Input column edited")
        if descriptor.get("origin") == "calculated":
            descriptor["frozen"] = True
            descriptor.pop("stale", None)
        dataset.analysis_results.pop("generic_fit", None)
        self.state.modified = True
        self.refresh_plot()

    def _add_result(self: Any, path: Path, result: Any, source: ImportedSource | None = None) -> None:
        dataset = Dataset(
            path.stem,
            ModuleType.PPMS,
            result.columns,
            source_filename=str(path),
            source_hash=source.sha256 if source else source_sha256(path),
            source_bytes=source.data if source else path.read_bytes(),
            metadata={
                "ppms_kind": self.kind,
                "generic_columns": result.descriptors,
                "sample_weight_mg": result.sample_weight_mg or 0.0,
                "formula": "",
                "molar_mass_g_mol": 0.0,
                "sample_moles": 0.0,
                "header_rows": result.header_rows,
            },
            plot_style=default_plot_style(len(self.dataset_list.datasets()), path.stem),
        )
        self.state.add_dataset(dataset)
        self.refresh()

    @staticmethod
    def _descriptors(dataset: Dataset) -> list[dict[str, Any]]:
        stored = dataset.metadata.get("generic_columns", [])
        return stored if isinstance(stored, list) else []

    @staticmethod
    def _array(dataset: Dataset, descriptor: dict[str, Any]) -> np.ndarray:
        return np.asarray(dataset.array(descriptor["key"]))

    def _numeric_descriptors(self: Any, dataset: Dataset) -> list[dict[str, Any]]:
        return [
            descriptor
            for descriptor in self._descriptors(dataset)
            if descriptor.get("kind") == "numeric"
        ]

    def _save_sample(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        dataset.metadata["sample_weight_mg"] = self.sample_weight.value()
        from materials_data_studio.core.processing import invalidate_results
        invalidate_results(dataset, "Sample mass changed")
        self._calculate_formula(show_errors=False)

    def _calculate_formula(self: Any, *, show_errors: bool = True, on_error=None) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        try:
            formula = self.formula.text().strip()
            from materials_data_studio.core.processing import invalidate_results
            invalidate_results(dataset, "Sample molar amount changed")
            molar_mass = calculate_molar_mass(formula)
            moles = self.sample_weight.value() * 1e-3 / molar_mass
            dataset.metadata.update(
                {
                    "formula": formula,
                    "sample_weight_mg": self.sample_weight.value(),
                    "molar_mass_g_mol": molar_mass,
                    "sample_moles": moles,
                }
            )
            self.state.modified = True
            self._update_sample_labels(dataset)
            self.dataset_list.refresh_diagnostics()
        except Exception as exc:
            if on_error is not None:
                raise
            if show_errors:
                self._report_error("Formula Error", str(exc))

    def _update_sample_labels(self: Any, dataset: Dataset) -> None:
        mass = float(dataset.metadata.get("molar_mass_g_mol", 0))
        moles = float(dataset.metadata.get("sample_moles", 0))
        self.molar_mass_label.setText(f"{mass:.10g}" if mass > 0 else "—")
        self.moles_label.setText(f"{moles:.10g}" if moles > 0 else "—")

    def _descriptor_by_key(self: Any, dataset: Dataset, key: str | None) -> dict[str, Any] | None:
        return next(
            (
                descriptor
                for descriptor in self._descriptors(dataset)
                if descriptor.get("key") == key
            ),
            None,
        )

    def _unique_symbol(self: Any, dataset: Dataset, name: str) -> str:
        base = re.sub(r"\W+", "_", name).strip("_").lower() or "calculated"
        if base[0].isdigit():
            base = f"value_{base}"
        used = {item.get("symbol") for item in self._descriptors(dataset)}
        symbol = base
        suffix = 2
        while symbol in used:
            symbol = f"{base}_{suffix}"
            suffix += 1
        return symbol

    def _create_column(self: Any, *, on_error=None) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        try:
            name = self.new_name.text().strip()
            if not name:
                raise ValueError("Enter a name for the new variable.")
            variables: dict[str, np.ndarray | float] = {
                descriptor["symbol"]: np.asarray(self._array(dataset, descriptor), dtype=float)
                for descriptor in self._numeric_descriptors(dataset)
            }
            variables["sample_weight_mg"] = float(dataset.metadata.get("sample_weight_mg", 0))
            variables["sample_moles"] = float(dataset.metadata.get("sample_moles", 0))
            result = evaluate_expression(self.expression.text(), variables)
            row_count = len(next(iter(dataset.raw_data.values())))
            if result.ndim == 0:
                result = np.full(row_count, result.item())
            result = np.asarray(result, dtype=float).reshape(-1)
            if len(result) != row_count:
                raise ValueError(
                    f"The expression returned {len(result)} values; expected {row_count}."
                )
            key = f"calculated_{uuid.uuid4().hex}"
            dataset.processed_data[key] = result
            self._descriptors(dataset).append(
                {
                    "key": key,
                    "name": name,
                    "symbol": self._unique_symbol(dataset, name),
                    "kind": "numeric",
                    "origin": "calculated",
                    "expression": self.expression.text(),
                }
            )
            self.state.modified = True
            self.new_name.clear()
            self._load_selected(dataset)
        except Exception as exc:
            if on_error is not None:
                raise
            self._report_error("Column Calculation Error", str(exc))

    def _recalculate_columns(self: Any, *, on_error=None) -> None:
        from materials_data_studio.core.processing import recalculate_columns
        dataset = self.dataset_list.current_dataset()
        if dataset is not None:
            try:
                recalculate_columns(dataset)
                self.state.modified = True
                self._load_selected(dataset)
            except Exception as exc:
                if on_error is not None:
                    raise
                self._report_error("Column Recalculation", str(exc))

    def build_plot_spec(self: Any) -> PlotSpec:
        curves: list[CurveSpec] = []
        x_label = self.x_axis.currentText() or "x"
        y_label = self.y_axis.currentText() or "y"
        active = self.dataset_list.current_dataset()
        for dataset in self.dataset_list.datasets():
            if not dataset.visible or dataset.metadata.get("measurement_container"):
                continue
            x_key = str(
                dataset.metadata.get(
                    "generic_x",
                    self.x_axis.currentData() if dataset is active else "",
                )
            )
            y_key = str(
                dataset.metadata.get(
                    "generic_y",
                    self.y_axis.currentData() if dataset is active else "",
                )
            )
            if dataset is active:
                x_key = str(self.x_axis.currentData() or "")
                y_key = str(self.y_axis.currentData() or "")
                dataset.metadata["generic_x"] = x_key
                dataset.metadata["generic_y"] = y_key
            x_descriptor = self._descriptor_by_key(dataset, x_key)
            y_descriptor = self._descriptor_by_key(dataset, y_key)
            if x_descriptor is None or y_descriptor is None:
                continue
            if dataset.metadata.get("fit_model") and dataset is not active and active is not None:
                active_keys = (str(self.x_axis.currentData()), str(self.y_axis.currentData()))
                if tuple(dataset.metadata.get("fit_axes", (x_key, y_key))) != active_keys:
                    continue
            try:
                x = np.asarray(self._array(dataset, x_descriptor), dtype=float)
                y = np.asarray(self._array(dataset, y_descriptor), dtype=float)
                curves.append(CurveSpec(x, y, dataset.display_name, dataset.plot_style,
                                        stack_group=str(dataset.metadata.get("fit_source", dataset.dataset_id))))
                if dataset is active:
                    x_label = x_descriptor["name"]
                    y_label = y_descriptor["name"]
            except (TypeError, ValueError) as exc:
                dataset.plot_warning = f"Not plotted: {exc}"
                continue
        if active is not None and active.visible and not active.metadata.get("measurement_container"):
            fit = active.analysis_results.get("generic_fit")
            if isinstance(fit, dict) and not is_saved_fit(active, "generic_fit"):
                style = PlotStyle(
                    color=active.plot_style.color,
                    line_style="--",
                    marker="none",
                    legend_text=f"{active.display_name} fit",
                )
                curves.append(
                    CurveSpec(
                        np.asarray(fit.get("x", []), dtype=float),
                        np.asarray(fit.get("y_fit", []), dtype=float),
                        style.legend_text,
                        style,
                    )
                )
        return PlotSpec(
            x_label,
            y_label,
            self.plot_stacking.apply(curves, logarithmic=self.log_y.isChecked()),
            legend_enabled=self.legend.isChecked(),
            y_log_scale=self.log_y.isChecked(),
            figure_width_cm=self.figure_width.value(),
            figure_height_cm=self.figure_height.value(),
            dpi=self.figure_dpi.value(),
            transparent=self.transparent.isChecked(),
        )

    def _run_fit(self: Any, *, on_error=None):
        dataset = self.dataset_list.current_dataset()
        if dataset is None or dataset.metadata.get("fit_model"):
            return
        x_descriptor = self._descriptor_by_key(dataset, str(self.x_axis.currentData() or ""))
        y_descriptor = self._descriptor_by_key(dataset, str(self.y_axis.currentData() or ""))
        if x_descriptor is None or y_descriptor is None:
            if on_error is not None:
                raise ValueError("Select numeric x and y columns first.")
            self._report_warning("Curve Fit", "Select numeric x and y columns first.")
            return
        if x_descriptor.get("stale") or y_descriptor.get("stale"):
            if on_error is not None:
                raise ValueError("Recalculate dependent columns before fitting.")
            self._report_warning("Curve Fit", "Recalculate dependent columns before fitting.")
            return
        try:
            x, y = self._array(dataset, x_descriptor), self._array(dataset, y_descriptor)
            formula, lower, upper = (
                self.fit_formula.text(),
                self.fit_min.value(),
                self.fit_max.value(),
            )
            cancelled = Event()
            return self._run_task("Curve fit",
                lambda: fit_user_expression(x, y, formula, lower, upper, cancel_event=cancelled),
                lambda fit: self._finish_expression_fit(
                    dataset, x_descriptor, y_descriptor, formula, lower, upper, fit
                ),
                state=self.state,
                dataset=dataset,
                cancelled=cancelled,
                on_error=on_error,
                show_progress=on_error is None,
            )
        except Exception as exc:
            if on_error is not None:
                raise
            self._report_error("Curve Fit Error", str(exc))

    def _finish_expression_fit(
        self: Any,
        dataset: Dataset,
        x_descriptor: dict[str, str],
        y_descriptor: dict[str, str],
        formula: str,
        lower: float,
        upper: float,
        fit: Any,
    ) -> None:
        self.show_results(0)
        dataset.analysis_results["generic_fit"] = {
            "formula": formula,
            "minimum_x": lower,
            "maximum_x": upper,
            "parameter_names": fit.parameter_names,
            "parameters": fit.parameters.tolist(),
            "standard_errors": fit.standard_errors.tolist(),
            "r_squared": fit.r_squared,
            "x": fit.x.tolist(),
            "y_fit": fit.y_fit.tolist(),
            "x_key": x_descriptor["key"],
            "y_key": y_descriptor["key"],
        }
        x_key, y_key = x_descriptor["key"], y_descriptor["key"]
        if x_key != y_key:
            columns = [{**descriptor, "key": descriptor["key"], "source": "raw"}
                       for descriptor in (x_descriptor, y_descriptor)]
        else:
            y_key = f"{y_key}_fit"
            columns = [{**x_descriptor, "source": "raw"}, {**y_descriptor, "key": y_key, "source": "raw"}]
        save_fit_curve(self.state, dataset, "generic_fit", "Curve fit", {x_key: fit.x, y_key: fit.y_fit},
                       {"ppms_kind": self.kind, "generic_columns": columns,
                        "generic_x": x_key, "generic_y": y_key,
                        "fit_axes": [x_descriptor["key"], y_descriptor["key"]]})
        self.dataset_list.refresh()
        from materials_data_studio.core.processing import record_operation
        record_operation(dataset, "expression_fit", {"x": x_descriptor["key"], "y": y_descriptor["key"], "expression": formula, "minimum_x": lower, "maximum_x": upper})
        self.state.modified = True
        self._refresh_fit_result(dataset)
        self.refresh_plot()

    def _clear_fit(self: Any) -> None:
        dataset = self.dataset_list.current_dataset()
        if dataset is None:
            return
        dataset.analysis_results.pop("generic_fit", None)
        self.state.modified = True
        self._refresh_fit_result(dataset)
        self.refresh_plot()

    def _refresh_fit_result(self: Any, dataset: Dataset | None) -> None:
        self._set_result_summary(dataset)
        result = dataset.analysis_results.get("generic_fit") if dataset else None
        if not isinstance(result, dict):
            self.fit_result.clear()
            return
        errors = result.get("standard_errors", [])
        rows = [
            ResultRow(name, value, errors[index] if index < len(errors) else None)
            for index, (name, value) in enumerate(zip(result.get("parameter_names", []),
                                                       result.get("parameters", []), strict=False))
        ]
        rows.extend((
            ResultRow("R²", result.get("r_squared")),
            ResultRow("Model expression", result.get("formula")),
        ))
        self.fit_result.set_rows(rows)

    def serialize_state(self: Any) -> dict[str, Any]:
        return {
            "x_key": self.x_axis.currentData(),
            "y_key": self.y_axis.currentData(),
            "fit_formula": self.fit_formula.text(),
            "fit_min": self.fit_min.value(),
            "fit_max": self.fit_max.value(),
            "legend": self.legend.isChecked(),
            "log_y": self.log_y.isChecked(),
            "figure_width": self.figure_width.value(),
            "figure_height": self.figure_height.value(),
            "figure_dpi": self.figure_dpi.value(),
            "transparent": self.transparent.isChecked(),
            "splitter_sizes": self.splitter.session_sizes(),
            "stacking": self.plot_stacking.serialize(),
        }

    def restore_state(self: Any, state: dict[str, Any]) -> None:
        self.fit_formula.setText(str(state.get("fit_formula", "a*x+b")))
        self.fit_min.setValue(float(state.get("fit_min", 0)))
        self.fit_max.setValue(float(state.get("fit_max", 300)))
        self.legend.setChecked(bool(state.get("legend", True)))
        self.log_y.setChecked(bool(state.get("log_y", False)))
        self.figure_width.setValue(float(state.get("figure_width", 16)))
        self.figure_height.setValue(float(state.get("figure_height", 11)))
        self.figure_dpi.setValue(int(state.get("figure_dpi", 300)))
        self.transparent.setChecked(bool(state.get("transparent", False)))
        self.plot_stacking.restore(state.get("stacking", {}))
        self.splitter.restore_session_sizes(state.get("splitter_sizes"))
        self.refresh()
        for combo, key in (
            (self.x_axis, state.get("x_key")),
            (self.y_axis, state.get("y_key")),
        ):
            index = combo.findData(key)
            if index >= 0:
                combo.setCurrentIndex(index)
