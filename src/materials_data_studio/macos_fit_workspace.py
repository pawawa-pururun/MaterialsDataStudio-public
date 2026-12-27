"""Drive the shared XRD peak fitting workflow from the native Mac inspector."""

from __future__ import annotations

import math
from dataclasses import asdict
from pathlib import Path
from queue import SimpleQueue
from threading import Event
from typing import Any

from materials_data_studio.macos_analysis import Diffraction
from materials_data_studio.macos_engine_options import controls, parse_options
from materials_data_studio.macos_fields import (
    Choice,
    Flag,
    Integer,
    SavedLayout,
    Scalar,
    Task,
    Text,
)
from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
from materials_data_studio.modules.xrd.peak_fitting.export import (
    export_fit_figure,
    result_from_state,
)
from materials_data_studio.modules.xrd.peak_fitting.models import FitParameter
from materials_data_studio.modules.xrd.peak_fitting.optimizer import (
    correlation_safeguards,
    fit_pattern,
)
from materials_data_studio.modules.xrd.peak_fitting.peak_workflow import (
    _PARAMETER_LABELS,
    PeakWorkflow,
)
from materials_data_studio.modules.xrd.peak_fitting.reflections import group_reflections


def require_connected(options):
    from materials_data_studio.modules.xrd import fullprof, gsas

    adapter = fullprof if options.get("backend") == "FullProf" else gsas
    if adapter._native_paths is None:
        raise ValueError("Connect the engine in Peak Fitting first.")
    gsas.check_installation(options)


class PeakAnalysis(PeakWorkflow):
    def __init__(self, xrd: Diffraction):
        self.xrd, self.state = xrd, xrd.state
        self.sequence_apply: Any = None
        self.sequence_background: Any = None
        self.apply_callback = lambda identity, result, options: xrd._apply_peak_fit_result(identity, result, options, show_progress=False)
        self.splitter = SavedLayout()
        self.status, self.background_status, self.progress_label = Text(), Text(), Text()
        self.cycles: SimpleQueue[tuple[int, str]] = SimpleQueue()
        self.log: list[str] = []
        self.progress_bar = Integer(0, 0, 100)
        self._result: Any = None
        self.main_plot = None
        self.job: Task | None = None
        self._undo_fit_state = None
        self._background_ready = False
        self._area_refine = {}
        self._preview_groups = []
        self._parameter_rows: dict[str, FitParameter] = {}
        self.alpha2_ratio = Scalar(0.5, 0.0, 1.0, 3)
        self.arpls_iterations = Integer(50, 1, 10000)
        self.arpls_ratio = Scalar(0.01, 1e-06, 0.99, 6)
        self.arpls_smoothness = Scalar(100000.0, 1.0, 1000000000000.0, 0)
        self.dataset_combo = Choice()
        self.exclusions = Text('')
        self.fit_max = Scalar(90.0, -1000000000.0, 1000000000.0, 6)
        self.fit_min = Scalar(1.0, -1000000000.0, 1000000000.0, 6)
        self.grouping_factor = Scalar(0.5, 0.0, 10.0, 3)
        self.intensity_mode = Choice([('Le Bail iterative intensities', 'independent'), ('CIF intensity-ratio mode', 'cif_ratio')])
        self.le_bail_cycles = Integer(20, 1, 500)
        self.loss = Choice([('Linear least squares', 'linear'), ('Soft L1', 'soft_l1'), ('Huber', 'huber')])
        self.phase_combo = Choice()
        self.phase_enabled = Flag(True)
        self.radiation = Choice([('Cu Kα1/2', 'Cu Kα1/2'), ('Cu Kα1', 'Cu Kα1'), ('Cu Kα average', 'Cu Kα average'), ('Mo Kα1', 'Mo Kα1'), ('Co Kα1', 'Co Kα1'), ('Fe Kα1', 'Fe Kα1'), ('Cr Kα1', 'Cr Kα1'), ('Ag Kα1', 'Ag Kα1'), ('Custom', 'Custom')])
        self.weighting = Choice([('Uniform', 'uniform'), ('Poisson-like', 'poisson'), ('Custom uncertainty', 'custom')])
        for dataset in self.compatible_datasets(self.state):
            self.dataset_combo.addItem(dataset.display_name, dataset.dataset_id)
        self.history: list[dict] = []
        self.restore(xrd.peak_settings)

    def _engine_options(self):
        return self.external

    def restore(self, saved):
        self.external = saved.get("gsas") or {}
        self.models = saved.get("models") or []
        self.phase_combo.clear()
        if self.models:
            self.phase_combo.addItem(" + ".join(m["name"] for m in self.models), self.models[0]["id"])
        for phase in self.phase_datasets(self.state):
            self.phase_combo.addItem(phase.display_name, phase.dataset_id)
        self.log.clear()
        self.progress_bar.setValue(0)
        self.progress_label.setText("Not fitted")
        self._result = None
        for key, choice in (("selected_dataset_id", self.dataset_combo), ("selected_phase_id", self.phase_combo),
                            ("intensity_mode", self.intensity_mode), ("weighting", self.weighting), ("loss", self.loss)):
            choice.setCurrentIndex(choice.findData(saved.get(key)))
        self.splitter.setSizes(saved.get("splitter_sizes", []))
        self.phase_enabled.setChecked(saved.get("phase_enabled", True))
        self._set_full_range(refresh=False)
        if len(saved.get("fit_range", [])) == 2:
            self.fit_min.setValue(saved["fit_range"][0])
            self.fit_max.setValue(saved["fit_range"][1])
        self.exclusions.setText(", ".join(f"{a}-{b}" for a, b in saved.get("excluded_ranges", [])))
        self.grouping_factor.setValue(saved.get("grouping_factor", 0.5))
        self.le_bail_cycles.setValue(saved.get("le_bail_cycles", 20))
        self.alpha2_ratio.setValue(saved.get("alpha2_ratio", 0.5))
        dataset = self._dataset()
        radiation = dataset.metadata.get("radiation", "Cu Kα1") if dataset else "Cu Kα1"
        self.radiation.setCurrentText(saved.get("radiation", radiation))
        if isinstance(saved.get("last_result"), dict):
            self._result = result_from_state(saved["last_result"])
            self._describe_result(self._result)
        self._area_refine.clear()
        parameters = (self._result.parameters if self._result is not None else
                      {key: FitParameter(**params) for key, params in saved.get("parameters", {}).items()})
        self._rebuild_parameters(parameters)
        self._refresh_plots()

    def _current_table_parameters(self):
        return {k: FitParameter(**asdict(v)) for k, v in self._parameter_rows.items()}

    def _fill_parameter_table(self, parameters):
        self._parameter_rows = parameters
        self._area_refine.update({int(key[5:]): param.refine for key, param in parameters.items()
                                  if key.startswith("area_")})

    def _parameters_modified(self):
        self._result = None
        self._refresh_plots()

    def _refresh_plots(self):
        dataset = self._dataset()
        if dataset is not None:
            x, observed = self._experimental_arrays(dataset)
            self.main_plot, self.residual_plot, _ = self._fit_preview(x, observed)

    def _apply_arpls(self):
        from materials_data_studio.modules.xrd.background import arpls_background

        dataset = self._dataset()
        if dataset is None:
            raise ValueError("Select a dataset first.")
        stop = Event()
        options: dict[str, Any] = dict(smoothness=self.arpls_smoothness.value(), convergence_ratio=self.arpls_ratio.value(),
                       max_iterations=self.arpls_iterations.value())
        self._background_ready = False

        def accept(background):
            if self.sequence_apply is None:
                self._save_background(dataset, background, options)
            else:
                self.sequence_background = background
            self._background_ready = True
            self.state.modified = True
            self.background_status.setText("arPLS background applied.")
            self.xrd.refresh_plot()
            self._parameters_modified()

        self.job = Task(lambda: arpls_background(dataset.array("intensity"), **options, cancel_event=stop),
                        accept, cancelled=stop, on_error=self.background_status.setText)

    def _run_fit(self, confirm):
        if self.external:
            require_connected(self.external)
        config = self._configuration()
        groups = group_reflections(config.reflections, fwhm_deg=config.parameters["fwhm"].value,
                                   grouping_factor=config.grouping_factor, fit_range=config.fit_range,
                                   excluded_ranges=config.excluded_ranges)
        warnings = [] if self.external else correlation_safeguards(config, len(groups))
        config.external_progress = lambda percent, message: self.cycles.put((percent, message))
        if warnings and not confirm(warnings):
            return
        previous = self.serialize_state()
        stop = Event()
        self.progress_bar.setValue(0)

        self.log.clear()
        self.progress_label.setText(f"Starting 0/{config.le_bail_cycles} cycles")
        self.status.setText("Le Bail fitting in a background worker…")

        def failure(message):
            self.progress_label.setText("Fit failed")
            self.status.setText(message)

        def accept(result):
            self._undo_fit_state = previous
            self._result = result
            self._rebuild_parameters(result.parameters)
            self._describe_result(result)
            self.history = [*self.history, self.serialize_state()][-12:]
            self._refresh_plots()
            self.progress_bar.setValue(100)
            stats = result.statistics
            self.progress_label.setText(f"Completed {stats.cycles} Le Bail cycles" if stats.success
                                        else "Fit finished without convergence")
            self.state.modified = True

        def run():
            return fit_pattern(config, progress_callback=lambda info: self.cycles.put(info.display()), cancel_event=stop)

        self.job = Task(run, accept, cancelled=stop, on_error=failure)

    def _undo_last_fit(self):
        if self._undo_fit_state is not None:
            self.restore(self._undo_fit_state)
            self._undo_fit_state = None

    def _reset_initial(self):
        self.log.clear()
        self.progress_bar.setValue(0)
        self.progress_label.setText("Not fitted")
        self._reset_fit_inputs()


BACKGROUND = {"arpls_smoothness": "Background smoothness", "arpls_ratio": "Convergence ratio",
              "arpls_iterations": "Maximum iterations"}
FIT_OPTIONS = {"fit_min": "2θ minimum (deg)", "fit_max": "2θ maximum (deg)", "exclusions": "Excluded ranges",
               "alpha2_ratio": "Doublet intensity ratio", "grouping_factor": "Grouping factor", "le_bail_cycles": "Le Bail cycles"}
APPLY_OPTIONS = {"lattice", "wavelength", "shifts", "profile", "scale"}


class FitWorkspace:
    def __init__(self, widget: Diffraction) -> None:
        self.window = PeakAnalysis(widget)
        self.selectors: dict[str, Choice] = {
            "dataset": self.window.dataset_combo, "phase": self.window.phase_combo,
            **{key: getattr(self.window, key) for key in ("radiation", "intensity_mode", "weighting", "loss")},
        }
        self.warnings: list[str] = []
        self.pending_checkpoint = False

    @property
    def busy(self) -> bool:
        return self.window.job is not None

    def from_sequence(self, sequence, key):
        from materials_data_studio.modules.xrd.sequential import read_fit
        from materials_data_studio.modules.xrd.sequential_actions import (
            pattern_parameters,
            pattern_settings,
        )

        row = next(r for r in sequence.sequence.patterns if r.dataset_id == key)
        dataset, phase, options = sequence.inputs(row)
        fit = read_fit(sequence.sequence.results.get(key))
        window = self.window
        window.sequence_apply = sequence.pattern_callback(row, dataset, phase, options)
        window.sequence_background = fit.background if fit is not None else None
        window.restore(pattern_settings(key, phase.dataset_id, options, fit))
        window.arpls_smoothness.setValue(options.smoothness)
        window.arpls_ratio.setValue(options.background_ratio)
        window.arpls_iterations.setValue(options.background_iterations)
        window._background_ready = fit is not None
        window._rebuild_parameters(fit.parameters if fit else pattern_parameters(window._initial_parameters(), options))
        window._refresh_plots()

    def save(self) -> None:
        if self.window.sequence_apply is not None:
            return
        self.window.xrd.peak_settings = self.window.serialize_state()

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
                    or (isinstance(control, Integer) and not value.is_integer())):
                raise ValueError(f"{labels[key]}: enter a value between {control.minimum():g} and {control.maximum():g}.")
            controls.append((control, int(value) if isinstance(control, Integer) else value))
        for control, value in controls:
            control.setValue(value)
        if "phaseEnabled" in request:
            self.window.phase_enabled.setChecked(request["phaseEnabled"] is True)
        if "exclusions" in request:
            self.window.exclusions.setText(str(request["exclusions"]))

    def set_parameter(self, request: dict[str, Any]) -> None:
        window = self.window
        parameters = window._current_table_parameters()
        parameter = parameters[request["id"]]
        field = request["field"]
        if field == "refine":
            parameter.refine = bool(request["value"])
            if parameter.name.startswith("area_"):
                window._area_refine[int(parameter.name[5:])] = parameter.refine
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
            if window.job:
                # Once the future is done all cycle messages have been published.
                done = window.job.future.done()
                while not window.cycles.empty():
                    percent, detail = window.cycles.get_nowait()
                    if not window.job.cancelled.is_set():
                        window.progress_bar.setValue(percent)
                        window.progress_label.setText(detail.splitlines()[0])
                        window.log.append(detail)
                if done:
                    window.job.poll()
                if window.job.delivered:
                    window.job = None
            return
        if action == "stop":
            if window.job:
                window.job.cancelled.set()
                window.status.setText("Stopped by user")
                window.progress_label.setText("Stopped by user")
                if not window._background_ready:
                    window.background_status.setText("Stopped by user")
            return
        if self.busy:
            raise ValueError("Wait for peak fitting or stop it before editing.")
        if action in {"engine", "models", "restore", "options"}:
            if window.sequence_apply is not None:
                raise ValueError("Edit the parent strategy first.")
            self.configure(action, request)
            self.pending_checkpoint = True
            return
        if window.external and action == "apply":
            raise ValueError("External engine parameters cannot be applied to an MDS simulation.")
        if window.models and (action == "apply" or (action == "choose" and request["key"] in {"phase", "intensity_mode"})):
            raise ValueError("Use the phase list to change a multi-phase model.")
        self.warnings = []
        if action == "choose":
            if window.sequence_apply is not None and request["key"] in ("phase", "dataset"):
                raise ValueError("The sequence fixes these inputs.")
            box = self.selectors[request["key"]]
            index = box.findData(request["value"])
            if index < 0:
                raise ValueError("The selected fitting input is no longer available.")
            if request["key"] in {"dataset", "phase"} and window._result is not None and not request.get("confirmed"):
                raise ValueError("Confirm clearing the current result before switching the fitting input.")
            self.set_fields(request)
            box.setCurrentIndex(index)
            previous_radiation = window.radiation.currentData()
            if request["key"] == "dataset":
                dataset = window._dataset()
                if dataset is not None:
                    window.radiation.setCurrentText(dataset.metadata.get("radiation", "Cu Kα1"))
                window._background_ready = False
                window._set_full_range(refresh=False)
            if ("wavelength" in window._parameter_rows
                    and (request["key"] == "radiation" or previous_radiation != window.radiation.currentData())):
                wavelength = WAVELENGTH_PRESETS_A.get(window.radiation.currentData())
                if wavelength is not None:
                    window._parameter_rows["wavelength"].value = wavelength
            window._rebuild_parameters()
            window._parameters_modified()
        elif action == "parameter":
            self.set_fields(request)
            self.set_parameter(request)
        elif action == "apply":
            options = set(request["options"])
            if not options or options - APPLY_OPTIONS:
                raise ValueError("Choose valid fitting values to apply to the simulation.")
            window.apply_result(options)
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
            if action == "full_range":
                window._set_full_range(refresh=False)
            if action in {"settings", "full_range"}:
                window._rebuild_parameters()
                window._parameters_modified()
            else:
                handlers[action]()
        self.pending_checkpoint = True

    def configure(self, action, request):
        from materials_data_studio.modules.xrd import fullprof, gsas
        from materials_data_studio.modules.xrd.le_bail_phases import from_dataset, geometry

        window = self.window
        saved = window.serialize_state()
        if action == "restore":
            revision = window.history[request["index"]]
            window.history = [*window.history, saved][-12:]
            window.restore(revision)
            return
        next_state = dict(saved, last_result=None, parameters={}, intensity_mode="independent")
        if action == "options":
            next_state["gsas"] = parse_options(window.external, request)
        elif action == "engine":
            engine = request["engine"]
            if engine == "MDS":
                next_state["gsas"] = {}
            else:
                adapter = {"FullProf": fullprof, "GSAS-II": gsas}[engine]
                paths = [request["folder"]]
                version = adapter.probe(paths)
                if engine == "FullProf":
                    fullprof._native_paths = paths
                else:
                    gsas._native_paths = paths
                window.status.setText(f"{engine} · {version}")
                if window.external and window.external.get("backend", "GSAS-II") == engine:
                    return
                next_state["gsas"] = gsas.defaults()
                if engine == "FullProf":
                    next_state["gsas"]["backend"] = engine
        else:
            models = list(window.models)
            if "replace" in request:
                index = int(request["replace"])
                original = models[index]
                values = [float(v) for v in request["cell"].replace(",", " ").split()]
                if len(values) != 6:
                    raise ValueError("Enter a b c α β γ.")
                models[index] = geometry(request["name"], request["group"], values, original["id"])
            elif "remove" in request:
                models.pop(request["remove"])
            else:
                if not models and window._phase() is not None and request.get("append", True):
                    models.append(from_dataset(window._phase()))
                if "cif" in request:
                    phase = next(p for p in window.phase_datasets(window.state) if p.dataset_id == request["cif"])
                    item = from_dataset(phase)
                else:
                    cell = [float(v) for v in request["cell"].replace(",", " ").split()]
                    if len(cell) != 6:
                        raise ValueError("Enter a b c α β γ.")
                    item = geometry(request["name"], request["group"], cell)
                if any(m["id"] == item["id"] for m in models):
                    raise ValueError("Phase already included.")
                models.append(item)
            next_state["gsas"] = {k: v for k, v in window.external.items() if k != "phase_seeds"}
            next_state.update(models=models, phase_enabled=True, selected_phase_id=models[0]["id"] if models else None)
        window.history = [*window.history, saved][-12:]
        try:
            window.restore(next_state)
            window._rebuild_parameters()
            window._refresh_plots()
        except Exception:
            window.restore(saved)
            raise

    def snapshot(self) -> dict[str, Any]:
        window = self.window
        groups = window._result.groups if window._result is not None else window._preview_groups
        parameters = []
        for key, value in window._current_table_parameters().items():
            parameters.append({**asdict(value), "label": _PARAMETER_LABELS.get(key, key)})
        return {
            "phaseNames": [m["name"] for m in window.models],
            "phaseGroups": [m["group"] for m in window.models],
            "phaseCells": [" ".join(map(str, m["cell"])) for m in window.models],
            "availablePhases": {p.dataset_id: p.display_name for p in window.phase_datasets(window.state)},
            "revisions": [f"{i+1} · " + (" + ".join(m["name"] for m in s.get("models", [])) or "CIF")
                          + (" · Rwp {:.3%}".format(s["last_result"]["statistics"]["r_wp"]) if s.get("last_result") else "")
                          for i, s in enumerate(window.history)],
            "engineOptions": controls(window.external), "externalEngine": window.external.get("backend", "GSAS-II") if window.external else None,
            "sequenceFit": window.sequence_apply is not None, "busy": self.busy, "canStop": True, "hasResult": window._result is not None,
            "phaseEnabled": window.phase_enabled.isChecked(),
            "backgroundReady": window._background_ready, "canUndo": window._undo_fit_state is not None,
            "warnings": self.warnings, "backgroundStatus": window.background_status.text(),
            "status": window.status.toPlainText(), "progress": window.progress_bar.value(),
            "progressLabel": window.progress_label.text(), "progressDetails": "\n".join(window.log),
            "choices": {name: {"items": [{"id": str(box.itemData(index)), "name": box.itemText(index)}
                                        for index in range(box.count())], "selected": str(box.currentData() or "")}
                        for name, box in self.selectors.items()},
            "background": self.fields(BACKGROUND), "settings": self.fields(FIT_OPTIONS),
            "parameters": parameters,
            "groups": [{"id": group.group_id, "cells": window._reflection_values(group)}
                       for group in groups],
        }
