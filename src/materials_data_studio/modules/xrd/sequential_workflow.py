"""Shared sequential refinement state, job ordering and result lifecycle."""

from __future__ import annotations

from dataclasses import asdict, replace
from threading import Event
from typing import Any
from uuid import uuid4

from materials_data_studio.core.models import Dataset
from materials_data_studio.modules.xrd.sequential import (
    BACKGROUNDS,
    FAILURES,
    PARAMETERS,
    execution_order,
    is_pattern,
    is_phase,
    prepare_background,
    previous_records,
    reference_record,
    refine_pattern,
    source_checksum,
)


class SequentialWorkflow:
    def _measured_range(self, dataset: Dataset | None) -> tuple[float, float] | None:
        import numpy as np

        if dataset is None:
            return None
        x = np.asarray(dataset.raw_data["x"], dtype=float)
        finite = x[np.isfinite(x)]
        if finite.size < 2:
            return None
        lower, upper = float(np.min(finite)), float(np.max(finite))
        return (lower, upper) if lower < upper else None

    @property
    def datasets(self: Any) -> dict[str, Dataset]:
        return {ds.dataset_id: ds for ds in self.state.datasets if is_pattern(ds)}

    @property
    def phases(self: Any) -> dict[str, Dataset]:
        phases={ds.dataset_id:ds for ds in self.state.datasets if is_phase(ds)}
        if self.sequence.strategy.models:
            from .le_bail_phases import model_dataset
            ds=model_dataset(self.sequence.strategy.models[0])
            phases[ds.dataset_id]=ds
        return phases

    def serialize(self: Any) -> dict[str, Any]:
        return {
            "active": self.sequence.sequence_id,
            "sequences": [s.state() for s in self.sequences],
        }

    def dirty(self: Any):
        self.state.modified = True

    def apply_conditions(self: Any, rows, variable, unit):
        before = {row.dataset_id: row for row in self.sequence.patterns}
        self.sequence.patterns = [
            row
            for row in rows
            if row.dataset_id in before
            or row.enabled
            or row.condition is not None
            or row.branch
            or row.segment
            or row.phase_id
        ]
        self.sequence.variable = variable
        self.sequence.unit = unit
        after = self.sequence.patterns
        if list(before) != [row.dataset_id for row in after] or any(
            replace(row, enabled=before[row.dataset_id].enabled) != before[row.dataset_id]
            for row in after
        ):
            self.mark_stale()
        else:
            self.sequence.invalidate(
                {
                    record["revision"]
                    for row in after
                    if not row.enabled
                    and before[row.dataset_id].enabled
                    and (record := self.sequence.results.get(row.dataset_id))
                }
            )
        self.sync_workbench()
        self.dirty()
        self.refresh()

    def mark_stale(self: Any, keys=None):
        invalid = set()
        for key, row in list(self.sequence.results.items()):
            if (keys is None or key in keys) and row.get("fit") and row["status"] != "Stale":
                self.sequence.results[key] = {**row, "status": "Stale"}
                invalid.add(row["revision"])
        self.sequence.invalidate(invalid)
        self.sync_workbench()

    def sync_workbench(self: Any):
        method = "Sequential Le Bail · " + self.sequence.sequence_id
        patterns = {row.dataset_id: row for row in self.sequence.patterns if row.enabled}
        for key, dataset in self.datasets.items():
            result = self.sequence.results.get(key)
            if not result or result["status"] != "Accepted" or key not in patterns:
                dataset.analysis_results.pop(method, None)
                continue
            row = patterns[key]
            dataset.analysis_results[method] = {
                "parameters": result["values"],
                "standard_errors": result["errors"],
                "sequence_name": self.sequence.name,
                "sequence_id": self.sequence.sequence_id,
                "revision": result["revision"],
                "independent_variable": self.sequence.variable,
                "condition": row.condition,
                "unit": self.sequence.unit,
                "branch": row.branch,
                "segment_id": row.segment,
                "phase": result["phase_id"],
                "source_sha256": result["checksum"],
                "strategy": result["strategy"],
            }

    def inputs(self: Any, row):
        dataset = self.datasets.get(row.dataset_id)
        options = self.sequence.effective(row)
        phase = self.phases.get(options.phase_id)
        if dataset is None or phase is None:
            raise ValueError("Select an experimental pattern and a valid CIF phase.")
        return dataset, phase, options

    def validate_saved(self: Any):
        invalid = set()
        by_id = {row.dataset_id: row for row in self.sequence.patterns}
        for key, record in self.sequence.results.items():
            if not record.get("fit") or record["status"] == "Stale":
                continue
            try:
                row = by_id[key]
                if source_checksum(*self.inputs(row)) != record["checksum"]:
                    invalid.add(key)
            except (ValueError, KeyError):
                invalid.add(key)
        if invalid:
            self.mark_stale(invalid)
            self.dirty()

    def run(self: Any):
        self.run_scope("all")

    def run_scope(self: Any, scope):
        if self.task or self.queue:
            return
        self.validate_saved()
        try:
            self.validate_range()
            rows = execution_order(self.sequence)
            selected = self.selected()
            if scope == "selected":
                rows = [row for row in rows if row.dataset_id == selected]
            elif scope == "from":
                offset = next(
                    (i for i, row in enumerate(rows) if row.dataset_id == selected), len(rows)
                )
                rows = rows[offset:]
            else:
                rows = [
                    row
                    for row in rows
                    if self.sequence.results.get(row.dataset_id, {}).get("status")
                    not in ("Accepted", "Skipped")
                ]
            for row in rows:
                options = self.sequence.effective(row)
                if options.gsas:
                    from .gsas import check_installation
                    check_installation(options.gsas)
            if not rows:
                raise ValueError("No pending patterns. Use Retry selected to refine again.")
        except ValueError as exc:
            self.report_error(str(exc))
            return
        self.generation = self.state.generation
        self.queue = [row.dataset_id for row in rows]
        self.paused = self.retrying = self.continue_after_review = False
        self.review_pause = ""
        self.cancel = Event()
        self._next_background = None
        self.start_progress(len(rows))
        self.begin_next()

    def begin_next(self: Any):
        if (
            self.paused
            or not self.queue
            or self.cancel.is_set()
            or self.state.generation != self.generation
        ):
            self.refresh()
            return
        key = self.current = self.queue[0]
        row = next(r for r in self.sequence.patterns if r.dataset_id == key)
        try:
            dataset, phase, options = self.inputs(row)
            checksum = source_checksum(dataset, phase, options)
        except ValueError as exc:
            self.record_error(str(exc))
            self.advance()
            return
        previous = previous_records(self.sequence, row, self.sequence.results)
        reference = reference_record(self.sequence, row)
        supplied = (
            options
            if not self.retrying
            else replace(
                options, policies=dict.fromkeys(PARAMETERS, "Reference"), carry_intensities=False
            )
        )
        cancel, self.received = self.cancel, False
        source = replace(
            dataset,
            raw_data=dataset.raw_data.copy(),
            processed_data=dataset.processed_data.copy(),
            metadata=dataset.metadata.copy(),
        )
        model = replace(phase, metadata=phase.metadata.copy())

        def accept(record):
            self.received = True
            live, cif = self.datasets.get(key), self.phases.get(phase.dataset_id)
            if live is None or cif is None or source_checksum(live, cif, options) != checksum:
                self.record_error("The input changed during refinement. Retry this pattern.")
                return
            record["checksum"] = checksum
            if self.retrying:
                record["log"].insert(0, "Retried from reference values.")
            self.store(record)

        # Only the next independent baseline may overlap a fit. Never seed
        # lattice, intensity or profile values before the current row commits.
        prepared = None
        pending = getattr(self, "_next_background", None)
        if pending is not None and pending[0] == key:
            prepared = pending[1]
            self._next_background = None
        if len(self.queue) > 1 and getattr(self, "_next_background", None) is None:
            from concurrent.futures import ThreadPoolExecutor

            next_key = self.queue[1]
            following = next((r for r in self.sequence.patterns if r.dataset_id == next_key), None)
            settings = self.sequence.effective(following) if following is not None else None
            target = self.datasets.get(next_key)
            if target is not None and settings is not None and settings.background == BACKGROUNDS[0]:
                values = target.raw_data.get("intensity")
                if values is not None and 1024 <= len(values) <= 500000:
                    pool = ThreadPoolExecutor(max_workers=1)
                    try:
                        self._next_background = (next_key, pool.submit(prepare_background, values, settings, cancel))
                    except RuntimeError:
                        self._next_background = None  # No spare worker. Compute at normal turn.
                    finally:
                        pool.shutdown(wait=False)

        self.task = self.submit(
            lambda: refine_pattern(
                source,
                model,
                supplied,
                row,
                previous,
                cancel,
                self.report_progress,
                self.cache,
                reference=reference,
                prepared_background=prepared,
            ),
            accept,
            state=self.state,
            dataset=dataset,
            cancelled=cancel,
            on_error=self.record_error,
            show_progress=False,
        )
        self.task.finished.connect(self.finished)
        self.refresh()

    def record_error(self: Any, message):
        self.received = True
        self.store({"revision": uuid4().hex, "status": "Failed", "warnings": [message]})

    def store(self: Any, record):
        self.sequence.commit(self.current, record)
        self.sync_workbench()
        self.dirty()

    def finished(self: Any):
        self.task = None
        if not self.received or self.cancel.is_set() or self.state.generation != self.generation:
            if (
                self.cancel.is_set()
                and self.state.generation == self.generation
                and self.current
                and self.current not in self.sequence.results
            ):
                self.store({"revision": uuid4().hex, "status": "Cancelled", "warnings": []})
            self.queue.clear()
            self.refresh()
            return
        self.advance()

    def advance(self: Any):
        record = self.sequence.results[self.current]
        row = next(r for r in self.sequence.patterns if r.dataset_id == self.current)
        failure = self.sequence.effective(row).failure
        needs_review = record["status"] == "Review required"
        if record["status"] == "Failed" or (
            needs_review and not (self.continue_after_review and failure == FAILURES[0])
        ):
            if failure == FAILURES[4] and not self.retrying:
                self.retrying = True
                self.schedule_next()
                return
            if failure == FAILURES[0] and len(self.queue) > 1:
                self.paused = True
                self.review_pause = self.current
                self.select_key(self.current)
            elif failure in (FAILURES[1], FAILURES[4]):
                self.queue.clear()
            elif failure == FAILURES[2] and record["status"] == "Failed":
                self.store({**record, "status": "Skipped"})
        if self.queue:
            self.queue.pop(0)
        self.retrying = False
        self.step_progress()
        self.schedule_next()

    def pause(self: Any):
        self.paused = not self.paused
        if self.paused:
            self.message("Pausing after this pattern…" if self.task else "Paused")
        elif self.task is None:
            self.review_pause = ""
            self.begin_next()
        self.controls()

    def continue_remaining(self: Any):
        self.continue_after_review = True
        self.pause()

    def stop(self: Any):
        self.review_pause = ""
        self.cancel.set()
        self.queue.clear()
        self.paused = False
        self.controls()

    def set_reference(self: Any):
        self.sequence.reference_id = self.selected()
        if self.sequence.strategy.mode == "Reference-centered":
            self.mark_stale()
        self.dirty()
        self.refresh()

    def set_status(self: Any, status):
        key = self.selected()
        self.validate_saved()
        before = self.sequence.results.get(key, {})
        if status in ("Accepted", "Rejected") and (
            not before.get("fit") or before.get("status") == "Stale"
        ):
            return
        self.sequence.commit(key, {**before, "revision": uuid4().hex, "status": status})
        if status == "Skipped" and key in self.queue:
            self.queue.remove(key)
        self.sync_workbench()
        self.dirty()
        self.refresh()

    def remove_pattern(self: Any):
        key = self.selected()
        self.mark_stale({key})
        self.sequence.results.pop(key, None)
        self.sequence.patterns = [row for row in self.sequence.patterns if row.dataset_id != key]
        if self.sequence.reference_id == key:
            self.sequence.reference_id = ""
        self.dirty()
        self.refresh()

    def copy_sequence(self: Any, suffix):
        from materials_data_studio.modules.xrd.sequential import Sequence

        saved = self.sequence.state()
        saved.pop("sequence_id")
        saved["results"] = {}
        saved["history"] = {}
        saved["name"] += " · " + suffix
        self.sequence = Sequence.restore(saved)
        self.sequences.append(self.sequence)
        self.dirty()
        self.refresh()

    def pattern_callback(self: Any, row, dataset, phase, options):
        checksum = source_checksum(dataset, phase, options)
        expected = self.sequence.results.get(row.dataset_id, {}).get("revision")
        identity = self.sequence.sequence_id
        def apply(result, settings):
            if (self.task is not None or self.sequence.sequence_id != identity or row not in self.sequence.patterns or
                    settings.phase_id != phase.dataset_id or settings.dataset_id != dataset.dataset_id):
                return False
            current = self.sequence.results.get(row.dataset_id, {}).get("revision")
            live = self.datasets.get(row.dataset_id)
            cif = self.phases.get(phase.dataset_id)
            effective = self.sequence.effective(row)
            if live is None or cif is None or effective.phase_id != phase.dataset_id or current != expected or source_checksum(live, cif, effective) != checksum:
                return False
            from materials_data_studio.modules.xrd.cif_backend import (
                extract_cell,
                extract_cif_symmetry,
            )
            from materials_data_studio.modules.xrd.peak_fitting.configuration import phase_document
            from materials_data_studio.modules.xrd.sequential import assemble_result

            document = phase_document(cif)
            cell_ = extract_cell(document)
            symmetry = extract_cif_symmetry(document)
            record = assemble_result(result, options, row, [], set(), 0., checksum, ["Applied from Peak Fitting.", result.statistics.message],
                                     initial_cell=cell_, crystal_system=symmetry.crystal_system)
            record["manual_fit"] = {"fit_range": settings.fit_range, "excluded": settings.excluded_ranges,
                                    "radiation": settings.radiation, "cycles": settings.le_bail_cycles,
                                    "weighting": settings.weighting, "loss": settings.loss,
                                    "parameters": {name: asdict(value) for name, value in settings.parameters.items()}}
            self.sequence.commit(row.dataset_id, record)
            self.sync_workbench()
            self.dirty()
            self.refresh()
            return True
        return apply
