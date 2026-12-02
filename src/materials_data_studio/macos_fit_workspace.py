"""Drive the shared XRD peak fitting workflow from the native Mac inspector."""

from __future__ import annotations

import math
from dataclasses import asdict
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QComboBox, QSpinBox

from materials_data_studio.modules.xrd.peak_fitting.export import export_fit_figure
from materials_data_studio.modules.xrd.widget import XrdWidget
from materials_data_studio.ui.tasks import Task

BACKGROUND = {"arpls_smoothness": "Background smoothness", "arpls_ratio": "Convergence ratio",
              "arpls_iterations": "Maximum iterations"}
FIT_OPTIONS = {"fit_min": "2θ minimum (deg)", "fit_max": "2θ maximum (deg)", "exclusions": "Excluded ranges",
               "alpha2_ratio": "Doublet intensity ratio", "grouping_factor": "Grouping factor", "le_bail_cycles": "Le Bail cycles"}
APPLY_OPTIONS = {"lattice", "wavelength", "shifts", "profile", "scale"}


class FitWorkspace:
    def __init__(self, widget: XrdWidget) -> None:
        self.window = widget.peak_fitting_window(show_progress=False)
        self.window.refresh_sources()
        self.selectors: dict[str, QComboBox] = {
            "dataset": self.window.dataset_combo, "phase": self.window.phase_combo,
            **{key: getattr(self.window, key) for key in ("radiation", "intensity_mode", "weighting", "loss")},
        }
        self.warnings: list[str] = []
        self.application_task: Task | None = None
        self.pending_checkpoint = False

    @property
    def busy(self) -> bool:
        return self.window._background_busy or self.window._fit_worker is not None or self.application_task is not None

    def fields(self, labels: dict[str, str]) -> list[dict[str, Any]]:
        return [{"id": key, "label": label,
                 "text": self.window.exclusions.text() if key == "exclusions" else None,
                 "value": None if key == "exclusions" else getattr(self.window, key).value()}
                for key, label in labels.items()]

    def set_fields(self, request: dict[str, Any]) -> None:
        controls = []
        labels = BACKGROUND | FIT_OPTIONS
        for key, raw in request.get("numeric", {}).items():
            if key not in labels or key == "exclusions":
                raise ValueError("Unknown peak fitting setting.")
            control = getattr(self.window, key)
            value = float(raw)
            if (not math.isfinite(value) or not control.minimum() <= value <= control.maximum()
                    or (isinstance(control, QSpinBox) and not value.is_integer())):
                raise ValueError(f"{labels[key]}: enter a value between {control.minimum():g} and {control.maximum():g}.")
            controls.append((control, int(value) if isinstance(control, QSpinBox) else value))
        for control, value in controls:
            control.setValue(value)
        if "exclusions" in request:
            self.window.exclusions.setText(str(request["exclusions"]))

    def set_parameter(self, request: dict[str, Any]) -> None:
        window = self.window
        parameters = window._current_table_parameters()
        parameter = parameters[request["id"]]
        field = request["field"]
        if field == "refine":
            parameter.refine = bool(request["value"])
        elif field in {"value", "lower", "upper"}:
            value = float(request["value"])
            if not math.isfinite(value):
                raise ValueError("Enter a finite parameter value.")
            setattr(parameter, field, value)
        else:
            raise ValueError("Unknown peak fitting parameter.")
        window._fill_parameter_table(parameters)
        window._parameters_modified()

    def act(self, action: str, request: dict[str, Any]) -> None:
        window = self.window
        if action == "poll":
            return
        if action == "stop":
            if self.application_task is not None:
                raise ValueError("Wait for the fitted pattern to finish recalculating.")
            if window._background_busy:
                window._background_stop.set()
                window.background_status.setText("Stopped by user")
            window._request_stop()
            return
        if self.busy:
            raise ValueError("Wait for peak fitting or stop it before editing.")
        self.warnings = []
        if action == "choose":
            box = self.selectors[request["key"]]
            index = box.findData(request["value"])
            if index < 0:
                raise ValueError("The selected fitting input is no longer available.")
            if request["key"] in {"dataset", "phase"} and window._result is not None and not request.get("confirmed"):
                raise ValueError("Confirm clearing the current result before switching the fitting input.")
            self.set_fields(request)
            box.setCurrentIndex(index)
        elif action == "parameter":
            self.set_fields(request)
            self.set_parameter(request)
        elif action == "apply":
            options = set(request["options"])
            if not options or options - APPLY_OPTIONS:
                raise ValueError("Choose valid fitting values to apply to the simulation.")
            task = window.apply_result(options)
            if isinstance(task, Task):
                self.application_task = task
                task.finished.connect(self.application_finished)
        elif action in {"figure", "data"}:
            if window._result is None:
                raise ValueError("Run a fit before exporting results.")
            path = Path(request["path"])
            if action == "figure":
                export_fit_figure(path, window._result)
            else:
                if not request.get("overwrite") and any(file.exists() for file in window.fit_data_companions(path)):
                    raise ValueError("Companion files already exist. Choose another name or confirm replacing them.")
                window.save_fit_data(path)
        else:
            def confirm(warnings: list[str]) -> bool:
                if request.get("confirmed"):
                    return True
                self.warnings = warnings
                return False

            handlers = {"background": window._apply_arpls, "run": lambda: window._run_fit(confirm=confirm),
                        "full_range": window._set_full_range, "undo": window._undo_last_fit,
                        "reset": window._reset_initial, "settings": lambda: None}
            if action not in handlers:
                raise ValueError("Unknown peak fitting action.")
            self.set_fields(request)
            handlers[action]()
        self.pending_checkpoint = True

    def application_finished(self) -> None:
        self.application_task = None

    def snapshot(self) -> dict[str, Any]:
        window = self.window
        groups = window._result.groups if window._result is not None else window._preview_groups
        parameters = []
        for key, value in window._current_table_parameters().items():
            label_item = window.parameter_table.item(window._parameter_rows[key], 1)
            parameters.append({**asdict(value), "label": label_item.text() if label_item else key})
        return {
            "busy": self.busy, "canStop": self.application_task is None, "hasResult": window._result is not None,
            "backgroundReady": window._background_ready, "canUndo": window._undo_fit_state is not None,
            "warnings": self.warnings, "backgroundStatus": window.background_status.text(),
            "status": window.status.toPlainText(), "progress": window.progress_bar.value(),
            "progressLabel": window.progress_label.text(),
            "choices": {name: {"items": [{"id": str(box.itemData(index)), "name": box.itemText(index)}
                                        for index in range(box.count())], "selected": str(box.currentData() or "")}
                        for name, box in self.selectors.items()},
            "background": self.fields(BACKGROUND), "settings": self.fields(FIT_OPTIONS),
            "parameters": parameters,
            "groups": [{"id": group.group_id, "hkl": ", ".join(str(reflection.hkl) for reflection in group.reflections),
                        "position": group.fitted_two_theta_deg if math.isfinite(group.fitted_two_theta_deg) else group.calculated_two_theta_deg,
                        "area": group.fitted_area if math.isfinite(group.fitted_area) else None}
                       for group in groups],
        }
