"""SwiftUI bindings for the shared sequential refinement workflow."""

from dataclasses import asdict, replace
from math import isfinite
from pathlib import Path
from threading import Event
from typing import Any

from materials_data_studio.macos_analysis import Diffraction
from materials_data_studio.macos_engine_options import controls, parse_options
from materials_data_studio.macos_fields import Task
from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
from materials_data_studio.modules.xrd.sequential import (
    BACKGROUNDS,
    FAILURES,
    MODES,
    PARAMETERS,
    POLICIES,
    PRESETS,
    Pattern,
    Sequence,
    apply_preset,
    condition_from_filename,
    execution_order,
)
from materials_data_studio.modules.xrd.sequential_actions import (
    export_cell,
    export_details,
    preflight,
    validated_strategy,
)
from materials_data_studio.modules.xrd.sequential_results import (
    MAP_AXES,
    TREND_METRICS,
    csv_summary,
    diffraction_map,
    graph_snapshot,
    map_rows,
    map_snapshot,
    parse_hkl_overlays,
    pattern_snapshot,
    reflection_tracks,
    series_rows,
    trend_sequences,
    trends,
)
from materials_data_studio.modules.xrd.sequential_workflow import SequentialWorkflow


class SequenceWorkspace(SequentialWorkflow):
    def __init__(self, widget: Diffraction):
        self.widget = widget
        self.state = widget.state
        saved = widget.sequence_state()
        self.sequences = [Sequence.restore(item) for item in saved.get("sequences", [])] or [
            Sequence()
        ]
        self.sequence = next(
            (s for s in self.sequences if s.sequence_id == saved.get("active")), self.sequences[0]
        )
        self.queue: list[str] = []
        self.cache: dict[tuple, tuple] = {}
        self.task: Task | None = None
        self.cancel = Event()
        self.current = self.selection = self.status = ""
        self.paused = self.pending = False
        self.refresh()
        self.validate_saved()

    def refresh(self):
        if not self.sequence.strategy.phase_id and self.phases:
            self.sequence.strategy.phase_id = next(iter(self.phases))
        self.widget.sequence_settings = self.serialize()

    def selected(self):
        return self.selection

    def select_key(self, key):
        self.selection = key

    def submit(self, work, accept, **kwargs):
        return Task(work, accept, cancelled=self.cancel, on_error=self.record_error)

    def schedule_next(self):
        self.pending = bool(self.queue)
        if not self.pending:
            self.paused = False
            self.status = ""
        self.refresh()

    def report_progress(self, percent, message):
        self.status = f"{percent}% · {message}"

    def message(self, text):
        self.status = text

    def report_error(self, text):
        raise ValueError(text)

    def start_progress(self, count):
        self.status = f"0 / {count}"

    def step_progress(self):
        self.status = ""

    def controls(self):
        self.refresh()

    def validate_range(self):
        limits = self.sequence.strategy.fit_range
        if limits and (not all(map(isfinite, limits)) or limits[0] >= limits[1]):
            raise ValueError("Enter increasing 2θ limits.")

    def choices(self):
        seq = self.sequence
        return {
            "phase": (list(self.phases), seq.strategy.phase_id),
            "mode": (list(MODES), seq.strategy.mode),
            "radiation": (list(WAVELENGTH_PRESETS_A), seq.strategy.radiation),
            "preset": (list(PRESETS), seq.strategy.preset),
            "sequences_box": ([s.sequence_id for s in self.sequences], seq.sequence_id),
        }

    def choose(self, key, index):
        items, current = self.choices()[key]
        if not 0 <= index < len(items):
            raise ValueError("Unknown choice.")
        value = items[index]
        if value == current:
            return
        if key == "sequences_box":
            self.sequence = self.sequences[index]
            self.refresh()
            self.validate_saved()
        else:
            strategy = self.sequence.strategy
            if key == "preset":
                self.sequence.strategy = apply_preset(strategy, value)
            elif key == "phase":
                if strategy.models:
                    raise ValueError("Edit the phase list in Peak Fitting first.")
                strategy.phase_id = value
            elif key == "radiation":
                strategy.radiation = value
                strategy.wavelength = WAVELENGTH_PRESETS_A[value]
            else:
                strategy.mode = value
            self.mark_stale()
        self.dirty()

    def run_scope(self, scope):
        self.require_native_engine()
        super().run_scope(scope)

    def require_native_engine(self):
        from materials_data_studio.macos_fit_workspace import require_connected
        for row in self.sequence.patterns:
            if row.enabled and (options := self.sequence.effective(row)).gsas:
                require_connected(options.gsas)

    def start_preflight(self):
        self.require_native_engine()
        requests = [(row, *self.inputs(row)) for row in execution_order(self.sequence)]
        if not requests:
            raise ValueError("Enable at least one pattern.")
        cancel = self.cancel = Event()
        self.status = "Checking patterns…"

        def accept(records):
            self.status = "\n".join(records) or "All selected patterns passed preflight."

        def done():
            self.task = None
            if cancel.is_set():
                self.status = "Cancelled"

        self.task = Task(lambda: preflight(requests, cancel), accept, cancelled=cancel, on_error=self.message)
        self.task.finished.connect(done)

    def edit_strategy(self, request):
        seq = self.sequence
        target = request["target"]
        base = asdict(seq.strategy)
        if target == "pattern":
            base = asdict(seq.effective(next(row for row in seq.patterns if row.dataset_id == request["id"])))
        elif target == "segment":
            base.update(seq.segments.get(request["id"], {}))
        options = validated_strategy({**base, **request["strategy"]})
        if options.models and options.phase_id != options.models[0]["id"]:
            raise ValueError("Create a new phase list in Peak Fitting first.")
        if options.phase_id not in self.phases:
            raise ValueError("Choose a CIF phase.")
        if target == "sequence":
            seq.strategy = options
            self.mark_stale()
        elif target == "segment":
            name = request["id"]
            keys = {row.dataset_id for row in seq.patterns if row.segment == name}
            if not name or not keys:
                raise ValueError("Assign the segment to at least one pattern.")
            seq.segments[name] = asdict(options)
            self.mark_stale(keys)
        elif target == "pattern":
            row = next(row for row in seq.patterns if row.dataset_id == request["id"])
            row.overrides = asdict(options)
            row.phase_id = options.phase_id
            self.mark_stale({row.dataset_id})
        else:
            raise ValueError("Unknown strategy scope.")
        self.dirty()

    def act(self, action: str, request: dict[str, Any]):
        seq = self.sequence
        if action in {"from", "run", "preflight", "phase", "preset", "mode", "radiation", "inherit"}:
            self.require_native_engine()
        if action == "poll":
            if self.task:
                self.task.poll()
            if self.pending and not self.paused and self.task is None:
                self.pending = False
                self.begin_next()
        elif action == "stop":
            self.pending = False
            self.stop()
        elif action == "pause" and self.queue:
            self.pending = False
            self.pause()
        elif self.task or self.queue:
            raise ValueError("Stop refinement first.")
        elif action in {"restore", "seed"}:
            from uuid import uuid4

            from materials_data_studio.modules.xrd.gsas import seed
            from materials_data_studio.modules.xrd.sequential import read_fit

            key = request["id"]
            if action == "restore":
                record = seq.history[key][request["index"]]
                seq.commit(key, dict(record, status="Review required", revision=uuid4().hex))
                self.validate_saved()
            else:
                record = seq.results[key]
                fit = read_fit(record)
                source = validated_strategy(record["strategy"])
                strategy = seq.strategy
                if (not fit or source.phase_id != strategy.phase_id or source.models != strategy.models
                        or source.gsas.get("backend", bool(source.gsas)) != strategy.gsas.get("backend", bool(strategy.gsas))):
                    raise ValueError("Select a compatible fit, phase list and engine.")
                for name, parameter in fit.parameters.items():
                    if name in PARAMETERS or (name.startswith("P") and "." in name):
                        strategy.values[name] = parameter.value
                        strategy.policies[name] = "Reference"
                if strategy.gsas:
                    strategy.gsas = dict(seed(source.gsas, fit.parameters), refine=strategy.gsas["refine"])
                self.mark_stale()
            self.dirty()
        elif action == "options":
            seq.strategy.gsas = parse_options(seq.strategy.gsas, request)
            self.mark_stale()
            self.dirty()
        elif action == "strategy":
            self.edit_strategy(request)
        elif action == "duplicate":
            self.copy_sequence("Copy")
        elif action == "details":
            export_details(seq, Path(request["path"]))
        elif action == "cif":
            self.validate_saved()
            record = seq.results[request["id"]]
            export_cell(record, self.phases.get(str(record.get("phase_id") or "")), request["path"])
        elif action == "infer":
            rows = []
            for pattern in seq.patterns:
                dataset = self.datasets.get(pattern.dataset_id)
                if not dataset:
                    rows.append(pattern)
                    continue
                value, branch = condition_from_filename(dataset.source_filename or dataset.display_name,
                    request.get("expression") or None, float(request.get("factor") or 1),
                    prefix=request.get("prefix", ""), suffix=request.get("suffix", ""))
                rows.append(replace(pattern, condition=value, branch=branch or pattern.branch) if value is not None else pattern)
            self.apply_conditions(rows, seq.variable, seq.unit)
        elif action == "bulk":
            rows = {row.dataset_id: row for row in seq.patterns}
            for key in self.datasets:
                rows[key] = replace(rows.get(key, Pattern(key)), enabled=request["enabled"])
            self.apply_conditions(list(rows.values()), seq.variable, seq.unit)
        elif action in {"remove", "move", "from", "inherit"}:
            key = request["id"]
            self.select_key(key)
            index = next(i for i, row in enumerate(seq.patterns) if row.dataset_id == key)
            if action == "remove":
                self.remove_pattern()
                self.sync_workbench()
            elif action == "from":
                self.run_scope("from")
            elif action == "inherit":
                seq.patterns[index].overrides = {}
                seq.patterns[index].phase_id = ""
                self.mark_stale({key})
                self.dirty()
            else:
                dest = index + request["direction"]
                if 0 <= dest < len(seq.patterns):
                    rows = list(seq.patterns)
                    rows.insert(dest, rows.pop(index))
                    self.apply_conditions(rows, seq.variable, seq.unit)
        elif action in self.choices():
            self.choose(action, request["index"])
        elif action == "new":
            self.sequence = Sequence(name=f"Sequence {len(self.sequences) + 1}")
            self.sequences.append(self.sequence)
            self.dirty()
        elif action == "labels":
            name = request["name"].strip()
            variable = request["variable"].strip()
            if not name or not variable:
                raise ValueError("Enter a sequence name and a condition label.")
            seq.name = name
            self.apply_conditions(seq.patterns, variable, request["unit"].strip())
        elif action == "pattern":
            key = request["id"]
            if key not in self.datasets:
                raise ValueError("Missing pattern.")
            rows = list(seq.patterns)
            index = next((i for i, row in enumerate(rows) if row.dataset_id == key), len(rows))
            if index == len(rows):
                rows.append(Pattern(key))
            condition = float(request["condition"]) if request.get("condition") else None
            if condition is not None and not isfinite(condition):
                raise ValueError("Invalid condition.")
            rows[index] = replace(rows[index], enabled=request["enabled"], condition=condition,
                                  branch=request.get("branch", rows[index].branch),
                                  segment=request.get("segment", rows[index].segment))
            self.apply_conditions(rows, seq.variable, seq.unit)
        elif action in {"run", "preflight"}:
            limits = seq.strategy.fit_range if "minimum" not in request else None
            if request.get("minimum") or request.get("maximum"):
                limits = float(request["minimum"]), float(request["maximum"])
            if limits != seq.strategy.fit_range:
                old = seq.strategy.fit_range
                seq.strategy.fit_range = limits
                try:
                    self.validate_range()
                except ValueError:
                    seq.strategy.fit_range = old
                    raise
                self.mark_stale()
                self.dirty()
            if action == "preflight":
                self.start_preflight()
            else:
                self.run()
        elif action == "export":
            csv_summary(Path(request["path"]), series_rows(seq, self.datasets))
        elif action in {"Accepted", "Rejected", "Skipped", "retry", "reference"}:
            if not any(row.dataset_id == request["id"] and row.enabled for row in seq.patterns):
                raise ValueError("Unknown pattern.")
            self.select_key(request["id"])
            if action == "retry":
                self.run_scope("selected")
            elif action == "reference":
                self.set_reference()
            else:
                self.set_status(action)
        elif action != "close":
            raise ValueError("Unknown sequence action.")
        self.refresh()

    def graph(self, request):
        from materials_data_studio.modules.xrd.sequential import read_fit

        if self.task or self.queue:
            raise ValueError("Stop refinement first.")
        seq = self.sequence
        kind = request["kind"]
        if kind == "pattern":
            fit = read_fit(seq.results.get(request["id"]))
            if fit is None:
                raise ValueError("No fit available.")
            return pattern_snapshot(fit)
        if kind == "trend":
            metric = request["metric"]
            if metric not in TREND_METRICS:
                raise ValueError("Unknown trend metric.")
            selected = trend_sequences(seq, self.sequences, request.get("compare", False))
            plot = trends(selected, self.datasets, metric, request.get("review", True))
            if not plot.curves:
                raise ValueError("Enter measurement conditions and refine the patterns first.")
            return graph_snapshot(seq, series_rows(seq, self.datasets), plot)
        if kind != "map":
            raise ValueError("Unknown graph type.")
        field, axis = request["field"], request["axis"]
        if field not in {"Observed", "Calculated", "Residual", "Background"} or axis not in MAP_AXES:
            raise ValueError("Invalid map settings.")
        order = request["order"]
        branch = request.get("branch", "")
        step = request.get("step")
        data = diffraction_map(seq, self.datasets, field, branch, measured_conditions=not order, axis=axis,
                               condition_step=float(step) if step else None)
        tracks = reflection_tracks(parse_hkl_overlays(request["hkl"]), map_rows(seq, branch, order), seq.results, axis)
        label = "Order" if order else f"{seq.variable} ({seq.unit})"
        return map_snapshot(data, axis, label, tracks, field)

    def snapshot(self):
        seq = self.sequence
        patterns = {row.dataset_id: row for row in seq.patterns}
        datasets = self.datasets
        rows = []
        for key in dict.fromkeys([*patterns, *datasets]):
            row = patterns.get(key, Pattern(key, enabled=False))
            result = seq.results.get(key, {})
            rwp = result.get("values", {}).get("Rwp")
            rows.append(
                dict(
                    id=key,
                    name=datasets[key].display_name if key in datasets else "Missing dataset",
                    enabled=row.enabled,
                    condition="" if row.condition is None else str(row.condition),
                    status=result.get("status", "Pending"),
                    rwp="" if rwp is None else f"{rwp:.3%}",
                    warnings="\n".join(result.get("warnings", [])),
                    fitted=bool(result.get("fit")),
                    revisions=[f"{i+1} · Rwp {r['values']['Rwp']:.3%}" for i, r in enumerate(seq.history.get(key, []))],
                    reference=key == seq.reference_id,
                    branch=row.branch, segment=row.segment, member=key in patterns,
                    log="\n".join(result.get("log", [])),
                )
            )
        choices = {
            key: dict(index=items.index(value) if value in items else -1, items=items)
            for key, (items, value) in self.choices().items()
        }
        choices["phase"]["items"] = [item.display_name for item in self.phases.values()]
        choices["sequences_box"]["items"] = [item.name for item in self.sequences]
        return dict(
            engineOptions=controls(seq.strategy.gsas), strategy=asdict(seq.strategy), phases={k:v.display_name for k,v in self.phases.items()},
            parameters=PARAMETERS, policies=POLICIES, backgrounds=BACKGROUNDS, failures=FAILURES,
            segments=list(dict.fromkeys(row.segment for row in seq.patterns if row.segment)),
            name=seq.name,
            metrics=TREND_METRICS,
            axes=MAP_AXES,
            rows=rows,
            busy=bool(self.task or self.queue),
            paused=self.paused and self.task is None,
            queued=bool(self.queue),
            message=self.status,
            limits=seq.strategy.fit_range,
            unit=seq.unit,
            variable=seq.variable,
            choices=choices,
        )
