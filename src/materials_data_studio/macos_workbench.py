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


class Workbench:
    def __init__(self, window: AnalysisSession) -> None:
        self.window = window
        self.selected = {item.dataset_id for item in self.datasets() if item.visible}
        self.include_stale = False
        self.recipe = ""
        self.messages: list[str] = []
        self.jobs: set[Task] = set()
        self.preview: PlotSpec | None = None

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
        if action == "scope":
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
        elif action == "inspect":
            self.messages = [f"{d.display_name}: {len(recipe['steps'])} operations · "
                             f"{'Compatible' if recipe.get('module') == d.module_type.value else 'Module mismatch'}" for d in datasets]
        else:
            self.messages = []
            self.preview = None
            preview = action == "preview"
            if not preview:
                self.window.checkpoint(force=True)
            for dataset in datasets[:1] if preview else datasets:
                self.start_job(dataset, recipe, preview=preview)
        return None

    def start_job(self, dataset: Dataset, recipe: dict[str, Any], *, preview: bool) -> None:
        stop = Event()
        source = clone_dataset(dataset)

        def accept(result: Dataset) -> None:
            if preview:
                self.preview = recipe_plot(result)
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
                "recipe": self.recipe, "messages": self.messages, "busy": bool(self.jobs)}
