"""Native Workbench routing for shared scalar results and analysis recipes."""

from __future__ import annotations

import json
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING, Any

from materials_data_studio.core.analysis_workflows import (
    RESULT_FIELDS,
    capture_recipe,
    comparison_plot,
    read_recipe,
    recipe_plot,
    result_rows,
    run_recipe,
    validate_recipe,
    write_json_atomic,
    write_result_rows,
)
from materials_data_studio.core.models import Dataset
from materials_data_studio.core.sample_registry import SAMPLE_FIELDS, apply_registry, parse_registry
from materials_data_studio.core.workspace_snapshot import clone_dataset
from materials_data_studio.macos_fields import Task, run_task
from materials_data_studio.plotting.plot_spec import PlotSpec

if TYPE_CHECKING:
    from materials_data_studio.macos_session import AnalysisSession


def recipe_step_defaults(dataset: Dataset | None) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Only suggest model inputs supplied by the selected measurement type."""
    if dataset is None:
        return {}, []
    keys = [key for key, array in {**dataset.raw_data, **dataset.processed_data}.items()
            if array.ndim == 1 and array.dtype.kind in "biuf"]
    steps: dict[str, dict[str, Any]] = {
        "settings": {"normalization": "max_100", "scale": 1.0, "offset": 0.0},
    }
    if dataset.module_type.value == "xrd":
        steps.update(background={"smoothness": 1e5, "convergence_ratio": 0.01, "max_iterations": 50},
                     clear_background={})
    kind = dataset.metadata.get("ppms_kind")
    if dataset.metadata.get("generic_columns"):
        steps.update(derive_column={"name": "Derived", "symbol": "derived", "expression": "sample_moles",
                                    "key": "derived_recipe"}, recalculate_columns={})
    if len(keys) >= 2:
        steps["expression_fit"] = dict(expression="a*x+b", minimum_x=0.0, maximum_x=300.0, x=keys[0], y=keys[1])
    columns: tuple[str, ...] = ()
    if kind == "heat_capacity":
        columns = ("__heat_temperature", "__heat_cp_molar", "__heat_sigma")
        inputs = dict(x=columns[0], y=columns[1], sigma=None, minimum_k=2.0)
        steps["low_temperature"] = dict(inputs, maximum_k=10.0, fix_gamma_zero=False)
        steps["debye_einstein"] = dict(inputs, maximum_k=300.0, n_einstein=2)
    elif kind == "resistivity":
        columns = ("__transport_temperature", "__transport_value", "__transport_sigma")
        bridge = next(iter(dataset.metadata.get("bridge_settings", {})), 1)
        steps["arrhenius"] = dict(x=columns[0], y=columns[1], sigma=None, minimum_k=2.0, maximum_k=300.0,
                                  bridge=int(bridge), vertical_source="resistivity")
        steps["mott_vrh"] = dict(steps["arrhenius"], dimension=3)
    elif dataset.module_type.value == "mpms" and {"moment_emu", "temperature_k", "field_oe"} <= dataset.raw_data.keys():
        columns = ("__mpms_temperature", "__mpms_inverse")
        steps["curie_weiss"] = dict(x=columns[0], y=columns[1], branch="ZFC", minimum_k=100., maximum_k=300.,
                                    c_init=1.0, fix_c=False, fix_chi0=False)
    return steps, [*keys, *columns]


class Workbench:
    def __init__(self, window: AnalysisSession) -> None:
        self.window = window
        self.selected = {item.dataset_id for item in self.datasets() if item.visible}
        self.include_stale = False
        self.recipe = ""
        self.messages: list[str] = []
        self.jobs: set[Task] = set()
        self.preview: PlotSpec | None = None
        self.previews: dict[str, PlotSpec] = {}

    def datasets(self) -> list[Dataset]:
        return [d for d in self.window.state.datasets if not d.metadata.get("measurement_container")]

    def selection(self) -> list[Dataset]:
        return [d for d in self.datasets() if d.dataset_id in self.selected]

    def set_scope(self, request: dict[str, Any]) -> None:
        if "ids" in request:
            self.selected = set(request["ids"])
        if "includeStale" in request:
            self.include_stale = request["includeStale"] is True

    def act(self, action: str, request: dict[str, Any]) -> PlotSpec | None:
        if action == "poll":
            for task in list(self.jobs):
                task.poll()
            return None
        if action == "stop":
            for task in self.jobs:
                task.cancelled.set()
            return None
        if self.jobs:
            raise ValueError("Wait for the recipe or stop the current operations.")
        self.set_scope(request)
        datasets = self.selection()
        if action == "figure":
            if self.preview is None or request["recipe"] != self.recipe:
                raise ValueError("Preview the current recipe first.")
            return self.preview
        if action == "scope":
            self.preview = None
            self.messages = []
            return None
        if action == "save_samples":
            registry = parse_registry(request["samples"])
            sample_id = request.get("sample", "").strip() or None
            self.window.checkpoint(force=True)
            apply_registry(self.window.state, datasets, registry, sample_id, override=request.get("override") is True)
            self.window.refresh_analysis_modules()
            self.window.checkpoint()
            return None
        if action == "export":
            write_result_rows(Path(request["path"]), result_rows(datasets, include_stale=self.include_stale))
            return None
        if action == "compare":
            method, parameter = request["parameter"].split(" / ", 1)
            return comparison_plot(datasets, method, parameter, request["condition"])
        if action in {"capture", "load"}:
            self.preview = None
            self.messages = []
        if action == "capture":
            if not datasets:
                raise ValueError("Select a dataset with recorded processing steps.")
            self.recipe = json.dumps(capture_recipe(datasets[0]), ensure_ascii=False, indent=2)
            return None
        if action == "load":
            self.recipe = json.dumps(read_recipe(Path(request["path"])), ensure_ascii=False, indent=2)
            return None
        if action not in {"save", "inspect", "preview", "apply"}:
            raise ValueError("Unknown Workbench action.")
        if self.recipe != request["recipe"]:
            self.preview = None
            self.messages = []
        self.recipe = request["recipe"]
        if len(self.recipe.encode("utf-8")) > 2 * 1024**2:
            raise ValueError("Recipe is too large.")
        recipe = validate_recipe(json.loads(self.recipe))
        if action == "save":
            path = Path(request["path"])
            write_json_atomic(path, recipe)
            state = self.window.state
            state.axis_settings.setdefault("analysis_recipes", {})[recipe.get("name", path.stem)] = recipe
            state.modified = True
            self.window.checkpoint()
        elif not datasets:
            raise ValueError("Select datasets first.")
        elif action == "apply" and request.get("allOrNothing"):
            self.messages = []
            self.preview = None
            self.window.checkpoint()
            before = self.window.last
            sources = [clone_dataset(dataset) for dataset in datasets]
            stop = Event()

            def prepare():
                results = []
                for source in sources:
                    if stop.is_set():
                        raise InterruptedError("Recipe stopped")
                    try:
                        results.append(run_recipe(source, recipe, stop))
                    except ValueError as error:
                        raise ValueError(f"{source.display_name}: {error}") from error
                return results

            def commit(results):
                try:
                    for dataset, result in zip(datasets, results, strict=True):
                        self.window.accept_recipe(dataset, result, checkpoint=False)
                    self.window.refresh_analysis_modules()
                    self.window.checkpoint()
                except Exception:
                    self.window.restore(before)
                    raise
                self.messages.append(f"{len(results)} datasets updated")

            task = run_task(self.window, "Apply analysis recipe", prepare, commit, cancelled=stop,
                            on_error=lambda error: self.messages.append(f"No changes applied. {error}"))
            self.jobs.add(task)
            task.finished.connect(lambda: self.jobs.discard(task))
        elif action == "inspect":
            self.messages = []
            for dataset in datasets:
                self.start_job(dataset, recipe, preview=True, inspect=True)
        else:
            self.messages = []
            self.preview = None
            self.previews.clear()
            preview = action == "preview"
            if not preview:
                self.window.checkpoint(force=True)
            for dataset in datasets:
                self.start_job(dataset, recipe, preview=preview)
        return None

    def start_job(self, dataset: Dataset, recipe: dict[str, Any], *, preview: bool, inspect: bool = False) -> None:
        stop = Event()
        source = clone_dataset(dataset)

        def accept(result: Dataset) -> None:
            if inspect:
                self.messages.append(f"{dataset.display_name}: Compatible")
                return
            if preview:
                from dataclasses import replace

                spec = recipe_plot(result)
                if self.preview and (spec.x_label, spec.y_label) != (self.preview.x_label, self.preview.y_label):
                    raise ValueError("Cannot combine results with different axes.")
                self.previews[dataset.dataset_id] = spec
                curves = [replace(c, label=f"{d.display_name} · {c.label}") for d in self.selection()
                          if d.dataset_id in self.previews for c in self.previews[d.dataset_id].curves]
                self.preview = replace(spec, curves=curves)
            else:
                self.window.accept_recipe(dataset, result)
            self.messages.append(f"{dataset.display_name}: Completed")

        task = run_task(self.window, "Run analysis recipe", lambda: run_recipe(source, recipe, stop), accept,
                        state=self.window.state, dataset=dataset, cancelled=stop, show_progress=False,
                        on_error=lambda message: self.messages.append(f"{dataset.display_name}: {message}"))
        self.jobs.add(task)

        def finished() -> None:
            self.jobs.discard(task)
            if stop.is_set():
                self.messages.append(f"{dataset.display_name}: Stopped")
            if not self.jobs and not preview:
                self.window.checkpoint()

        task.finished.connect(finished)

    def snapshot(self) -> dict[str, Any]:
        datasets = self.selection()
        defaults, columns = recipe_step_defaults(datasets[0] if datasets else None)
        rows = result_rows(datasets, include_stale=self.include_stale)
        samples = self.window.state.axis_settings.get("sample_registry", {})
        return {"datasets": [{"id": d.dataset_id, "name": d.display_name, "detail": d.module_type.value.upper()}
                             for d in self.datasets()], "selected": sorted(self.selected), "includeStale": self.include_stale,
                "rows": [{"id": index, **{key: str(row[key]) if row[key] is not None else "" for key in RESULT_FIELDS}}
                         for index, row in enumerate(rows)],
                "parameters": sorted({f"{row['method']} / {row['parameter']}" for row in rows
                                      if isinstance(row["value"], (int, float)) and not isinstance(row["value"], bool)}),
                "samples": [{"id": name, **{key: str(values.get(key, "")) for key in SAMPLE_FIELDS if key not in {"id", "conditions"}},
                             "conditions": json.dumps(values.get("conditions", {}), ensure_ascii=False)} for name, values in samples.items()],
                "history": json.dumps([{"dataset": item.display_name, "source_sha256": item.source_hash,
                                         "operations": item.metadata.get("processing_history", []), "last_recipe": item.metadata.get("last_recipe")}
                                        for item in datasets], ensure_ascii=False, indent=2),
                "stepDefaults": json.dumps(defaults, ensure_ascii=False), "numericKeys": columns,
                "recipe": self.recipe, "messages": self.messages, "busy": bool(self.jobs)}
