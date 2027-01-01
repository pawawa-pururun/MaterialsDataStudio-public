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
        self.results: dict[str, Dataset] = {}
        self.link: dict[str, Any] = {}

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
            self.results.clear()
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
            self.link = {}
            self.results.clear()
            self.preview = None
            self.messages = []
        if action == "capture":
            if not datasets:
                raise ValueError("Select a dataset with recorded processing steps.")
            self.recipe = json.dumps(capture_recipe(datasets[0]), ensure_ascii=False, indent=2)
            return None
        if action == "load":
            loaded = read_recipe(Path(request["path"]))
            link = loaded.pop("figure_link", {})
            if link:
                preset = link["preset"]
                bindings = link["bindings"]
                if (not isinstance(link["name"], str) or not isinstance(bindings, dict)
                        or not all(isinstance(v, str) for v in bindings.values())
                        or int(preset.get("count", 1)) > len(bindings) + len(preset.get("fields", {})) + 2):
                    raise ValueError("Invalid figure assignments.")
                self.slots(preset)
                self.link = link
            self.recipe = json.dumps(loaded, ensure_ascii=False, indent=2)
            return None
        if action == "series":
            preset = self.link["preset"]
            minimum = self.minimum_series(preset)
            preset["count"] = max(minimum, preset.get("count", minimum) + (1 if request["add"] else -1))
            return None
        if action == "link":
            template = request["template"]
            if template:
                preset = self.presets()[template]
                if preset.get("kind") == "xrd_rietveld":
                    # Graph Editor presets count scans separately from Bragg rows.
                    preset["count"] = max(1, len(preset.get("phases", [])),
                                          sum(k.startswith("phase_") and k.endswith("_angle")
                                              for k in preset.get("fields", {})))
                self.link = {"name": template, "preset": preset, "bindings": {}}
            else:
                self.link = {}
            return None
        if action not in {"save", "inspect", "preview", "apply"}:
            raise ValueError("Unknown Workbench action.")
        if self.recipe != request["recipe"]:
            self.results.clear()
            self.preview = None
            self.messages = []
        self.recipe = request["recipe"]
        if len(self.recipe.encode("utf-8")) > 2 * 1024**2:
            raise ValueError("Recipe is too large.")
        recipe = validate_recipe(json.loads(self.recipe))
        if action == "save":
            path = Path(request["path"])
            recipe.pop("figure_link", None)
            if self.link:
                if self.link["preset"].get("kind") in {"inverse_chi", "inverse_chi_raw"}:
                    from materials_data_studio.tools.graph_templates import parse_chi0

                    self.link["preset"]["chi0"] = parse_chi0(request.get("chi0", self.link["preset"].get("chi0", "")))
                self.link["bindings"] = {s.key: request["bindings"].get(s.key, "") for s in self.slots()}
                recipe["figure_link"] = self.link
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
            self.results.clear()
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
            self.results.clear()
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

                self.results[dataset.dataset_id] = result
                try:
                    spec = recipe_plot(result)
                except ValueError:
                    self.messages.append(f"{dataset.display_name}: Columns ready for template")
                    return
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

    @staticmethod
    def presets() -> dict[str, Any]:
        from materials_data_studio.core.settings import create_settings
        from materials_data_studio.macos_standard_figures import TEMPLATE_NAMES
        from materials_data_studio.tools.graph_figure_templates import PRESETS

        saved = json.loads(str(create_settings().value(PRESETS, "{}")))
        return {**{f"★ {name}": {"kind": key} for key, name in TEMPLATE_NAMES.items()},
                **{f"◇ {name}": value for name, value in saved.items()}}

    @staticmethod
    def minimum_series(preset):
        from materials_data_studio.tools.graph_templates import VARIABLE_SERIES

        kind = preset.get("kind")
        return 2 if (kind in VARIABLE_SERIES and kind != "xps") or preset.get("mapScans") else 1

    def slots(self, preset=None):
        from materials_data_studio.macos_standard_figures import inputs
        from materials_data_studio.tools.graph_figure_templates import figure_slots

        if preset is None:
            if not self.link:
                return []
            preset = self.link["preset"]
        if "figure" in preset:
            return list(figure_slots(preset["figure"]))
        from materials_data_studio.macos_standard_figures import TEMPLATE_NAMES

        kind = preset["kind"]
        if kind not in TEMPLATE_NAMES:
            raise ValueError("Unknown standard template.")
        count = max(self.minimum_series(preset), int(preset.get("count", 1)))
        if kind == "xrd_map" and preset.get("mapScans"):
            return inputs(kind)[:2] + inputs("xrd_stack", count)[1:]
        if kind == "xrd_stack" and "phase_1_angle" in preset.get("fields", {}):
            kind = "xrd_parent"
        return inputs(kind, count)

    def available_columns(self):
        for index, item in enumerate(self.selection()):
            dataset = self.results.get(item.dataset_id)
            if dataset is None:
                continue
            for origin, data in (("raw", dataset.raw_data), ("result", dataset.processed_data)):
                for key, values in data.items():
                    if 1 <= values.ndim <= 4 and values.size and values.dtype.kind in "biufSU":
                        yield f"{index}/{origin}/{key}", f"{index+1} · {item.display_name} · {origin}/{key}", values

    def linked_document(self, request, stop):
        from materials_data_studio.macos_standard_figures import build, build_saved
        from materials_data_studio.tools.graph_templates import InputColumn
        from materials_data_studio.tools.graph_waves import empty_document, make_wave

        if self.jobs or not self.link or request["recipe"] != self.recipe or not self.results:
            raise ValueError("Preview this recipe first.")
        bindings = {s.key: request["bindings"].get(s.key, "") for s in self.slots()}
        needed = set(bindings.values()) - {""}
        columns = {key: InputColumn(title, "", make_wave(f"Input{i}", data))
                   for i, (key, title, data) in enumerate(self.available_columns()) if key in needed}
        if needed - columns.keys():
            raise ValueError("Update missing column assignments before plotting.")
        preset = self.link["preset"]
        doc = empty_document()
        options = {"name": preset.get("kind"), "chi0": request.get("chi0", preset.get("chi0", "")), "bindings": bindings, "mass": request.get("mass"),
                   "molar": request.get("molar"), "mapScans": preset.get("mapScans"),
                   "normalize": preset.get("normalize"), "palette": preset.get("palette"),
                   "legends": {k: (preset.get("fields", {}).get(k) or [""] * 5)[4] or columns[v].title
                               for k, v in bindings.items() if v and k.startswith("scan_")},
                   "units": {k: v[2] for k, v in preset.get("fields", {}).items() if v},
                   "rows": {k: v[3] for k, v in preset.get("fields", {}).items() if v}}
        if "figure" in preset:
            name, state = build_saved(doc, options, columns, preset["figure"], stop)
        else:
            name, state = build(doc, options, columns, stop)
        doc.current = state
        return doc, name

    def snapshot(self) -> dict[str, Any]:
        datasets = self.selection()
        defaults, columns = recipe_step_defaults(datasets[0] if datasets else None)
        rows = result_rows(datasets, include_stale=self.include_stale)
        samples = self.window.state.axis_settings.get("sample_registry", {})
        from materials_data_studio.macos_standard_figures import extra_slots

        preset = self.link.get("preset", {})
        kind = preset.get("kind")
        repeatable = bool(kind and extra_slots(kind) and (kind != "xrd_map" or preset.get("mapScans")))
        return {"repeatable": repeatable, "phaseRows": kind == "xrd_rietveld", "templates": sorted(self.presets()), "linked": self.link.get("name", ""),
                "linkedBindings": self.link.get("bindings", {}),
                "chi0": str(preset.get("chi0", "")) if kind in {"inverse_chi", "inverse_chi_raw"} else None,
                "requiresMass": kind in {"mpms_zfc_fc", "ppms_cp", "inverse_chi_raw"},
                "slots": [{"id": s.key, "name": s.label, "required": s.required} for s in self.slots()],
                "available": [{"id": key, "name": title} for key, title, _ in self.available_columns()],
                "datasets": [{"id": d.dataset_id, "name": d.display_name, "detail": d.module_type.value.upper()}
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
