"""Sequential workflow around the existing single-pattern Le Bail optimizer."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from threading import Event
from time import monotonic
from typing import Any
from uuid import uuid4

import numpy as np

from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.modules.xrd.background import arpls_background
from materials_data_studio.modules.xrd.cif_backend import (
    UnitCell,
    extract_cell,
    extract_cif_symmetry,
)
from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
from materials_data_studio.modules.xrd.peak_fitting.configuration import (
    initial_parameters,
    phase_document,
)
from materials_data_studio.modules.xrd.peak_fitting.export import (
    FIT_ARRAY_FIELDS,
    result_from_state,
    result_to_state,
)
from materials_data_studio.modules.xrd.peak_fitting.models import (
    FitConfiguration,
    PeakFitResult,
)
from materials_data_studio.modules.xrd.peak_fitting.optimizer import (
    FitCancelledError,
    constrained_fit_cell,
    fit_pattern,
    reflection_identity,
)
from materials_data_studio.modules.xrd.peak_fitting.reflections import reflections_from_metadata
from materials_data_studio.modules.xrd.simulation import simulate_cif

CELL = ("a", "b", "c", "alpha", "beta", "gamma")
PROFILE = ("fwhm", "eta")
INSTRUMENT = ("wavelength", "zero_shift", "displacement")
PARAMETERS = CELL + PROFILE + INSTRUMENT
POLICIES = ("Reference", "Previous accepted", "Extrapolate", "Per dataset")
MODES = ("Independent", "Sequential", "Reference-centered")
PRESETS = ("Lattice Parameters Only", "Lattice + Profile", "High-pressure DAC",
           "Variable-temperature XRD", "Composition Series", "Fast Screening", "Custom")
FAILURES = ("Pause for review", "Stop sequence", "Skip failed pattern",
            "Continue from last accepted", "Retry with reference")
BACKGROUNDS = ("Recalculate arPLS", "Use existing background", "No background")
STATUSES = ("Pending", "Running", "Accepted", "Review required", "Failed", "Cancelled",
            "Skipped", "Rejected", "Stale")
MAX_MAP_CELLS = 1_500_000


@dataclass(slots=True)
class Stage:
    name: str
    refine: tuple[str, ...] = ()
    cycles: int = 12
    max_evaluations: int = 50
    tolerance: float = 1e-5
    enabled: bool = True


def default_stages() -> list[Stage]:
    return [Stage("Reflection intensities", cycles=8), Stage("Lattice", CELL), Stage("Lattice + profile", CELL + PROFILE)]


@dataclass(slots=True)
class Strategy:
    preset: str = "Lattice + Profile"
    phase_id: str = ""
    mode: str = "Sequential"
    radiation: str = "Custom"
    wavelength: float | None = None
    alpha2_ratio: float = .5
    background: str = "Recalculate arPLS"
    smoothness: float = 1e5
    background_ratio: float = .01
    background_iterations: int = 50
    peak_grouping: float = .5
    weighting: str = "uniform"
    loss: str = "linear"
    fit_range: tuple[float, float] | None = None
    excluded: tuple[tuple[float, float], ...] = ()
    policies: dict[str, str] = field(default_factory=dict)
    values: dict[str, float] = field(default_factory=dict)
    bounds: dict[str, tuple[float, float]] = field(default_factory=dict)
    stages: list[Stage] = field(default_factory=default_stages)
    failure: str = "Pause for review"
    max_rwp: float = .25
    max_cell_change: float = .04
    require_converged: bool = True
    carry_intensities: bool = False
    gsas: dict = field(default_factory=dict)
    models: list[dict] = field(default_factory=list)

    @classmethod
    def restore(cls, data: dict[str, Any]) -> Strategy:
        options = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        if isinstance(options.get("fit_range"), list):
            options["fit_range"] = tuple(options["fit_range"])
        if "stages" in options:
            options["stages"] = [Stage(**stage) for stage in options["stages"]]
        return cls(**options)


@dataclass(slots=True)
class Pattern:
    dataset_id: str
    condition: float | None = None
    branch: str = ""
    segment: str = ""
    phase_id: str = ""
    enabled: bool = True
    overrides: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Sequence:
    name: str = "New sequence"
    sequence_id: str = field(default_factory=lambda: uuid4().hex)
    variable: str = "Pressure"
    unit: str = "GPa"
    reference_id: str = ""
    patterns: list[Pattern] = field(default_factory=list)
    strategy: Strategy = field(default_factory=Strategy)
    segments: dict[str, dict[str, Any]] = field(default_factory=dict)
    results: dict[str, dict[str, Any]] = field(default_factory=dict)
    history: dict[str, list[dict]] = field(default_factory=dict)

    def state(self) -> dict[str, Any]:
        # Result records are immutable after publication. Keep the large encoded
        # arrays shared between the editor, session and undo snapshot.
        return {"name": self.name, "sequence_id": self.sequence_id, "variable": self.variable,
                "unit": self.unit, "reference_id": self.reference_id,
                "patterns": [asdict(row) for row in self.patterns], "strategy": asdict(self.strategy),
                "segments": self.segments.copy(), "results": self.results.copy(), "history": self.history.copy()}

    @classmethod
    def restore(cls, data: dict[str, Any]) -> Sequence:
        from materials_data_studio.core.immutable_json import prepare_revision

        def restore_record(record):
            fit = record.get("fit")
            if fit and "arrays" in fit:
                return {**record, "fit": {**fit, "arrays": prepare_revision(fit["arrays"])}}
            return record

        return cls(
            name=data.get("name", "New sequence"), sequence_id=data.get("sequence_id") or uuid4().hex,
            variable=data.get("variable", "Pressure"), unit=data.get("unit", "GPa"),
            reference_id=data.get("reference_id", ""), patterns=[Pattern(**row) for row in data.get("patterns", [])],
            strategy=Strategy.restore(data.get("strategy", {})), segments=data.get("segments", {}).copy(),
            results={k: restore_record(v) for k, v in data.get("results", {}).items()},
            history={k: [restore_record(r) for r in rows] for k, rows in data.get("history", {}).items()},
        )

    def effective(self, row: Pattern) -> Strategy:
        data = asdict(self.strategy)
        for update in (self.segments.get(row.segment, {}), row.overrides):
            for name, value in update.items():
                if name in ("policies", "values", "bounds"):
                    data[name].update(value)
                elif name in data:
                    data[name] = value
        if row.phase_id:
            data["phase_id"] = row.phase_id
        if data["models"] and data["phase_id"] != data["models"][0]["id"]:
            data["models"] = []
        return Strategy.restore(data)

    def commit(self, dataset_id: str, record: dict[str, Any]) -> None:
        previous = self.results.get(dataset_id, {}).get("revision")
        if previous and self.results[dataset_id].get("fit"):
            self.history[dataset_id] = [*self.history.get(dataset_id, []), self.results[dataset_id]][-12:]
        self.results[dataset_id] = record
        if previous and previous != record.get("revision"):
            self.invalidate({previous})

    def invalidate(self, revisions: set[str]) -> None:
        """Propagate along recorded seed edges, including extrapolation's two inputs."""
        while revisions:
            children = {key: result for key, result in self.results.items()
                        if result["status"] != "Stale" and revisions.intersection(result.get("dependencies", ()))}
            revisions = {result["revision"] for result in children.values()}
            for key, result in children.items():
                self.results[key] = {**result, "status": "Stale"}


def is_pattern(dataset: Dataset) -> bool:
    return (dataset.module_type is ModuleType.XRD and not dataset.metadata.get("is_simulated_phase")
            and not dataset.metadata.get("phase_annotation") and dataset.metadata.get("source_axis", "two_theta") == "two_theta"
            and {"x", "intensity"} <= dataset.raw_data.keys())


def is_phase(dataset: Dataset) -> bool:
    return dataset.module_type is ModuleType.XRD and bool(dataset.metadata.get("is_simulated_phase"))


def apply_preset(strategy: Strategy, preset: str) -> Strategy:
    stages = default_stages()
    if preset in {"Lattice Parameters Only", "Fast Screening"}:
        stages.pop()
    if preset == "Fast Screening":
        stages = [replace(stage, cycles=4, max_evaluations=20) for stage in stages]
    if preset == "High-pressure DAC":
        stages[-1] = replace(stages[-1], refine=(*CELL, "fwhm"))
    if preset == "Variable-temperature XRD":
        stages[-1] = replace(stages[-1], refine=(*CELL, *PROFILE, "displacement"))
    if preset == "Custom":
        stages = strategy.stages
    policies = {key: "Reference" for key in INSTRUMENT}
    return replace(strategy, preset=preset, stages=stages, policies=policies, carry_intensities=False)


def condition_from_filename(
    name: str, expression: str | None = None, factor: float = 1.0, *, prefix: str = "", suffix: str = "",
) -> tuple[float | None, str]:
    """Read a single unambiguous condition, with optional literal filename anchors."""
    if expression is not None:
        match = re.search(expression, name)
        if match is None:
            return None, ""
        fields = match.groupdict()
        value = fields.get("value") if "value" in fields else (match.group(1) if match.lastindex else match.group())
        branch = fields.get("branch") or ""
    else:
        # Keep extension-like decimal fractions, e.g. when only a display name is available.
        stem = re.sub(r"\.[a-zA-Z][a-zA-Z0-9]*$", "", name)
        branch = ""
        # A lookahead also exposes overlapping underscore tokens such as 10_3_24.
        # Prefer an explicit decimal, and require anchors if several readings remain.
        token = r"[+-]?\d+(?:[pP._-]\d+)?"
        starts = re.escape(prefix) if prefix else r"(?<![\d.+-])(?<!\d[pP])"
        ends = re.escape(suffix) if suffix else r"(?![\d.]|[pP]\d)"
        matches = re.finditer(rf"(?={starts}({token}){ends})", stem)
        candidates = [match.group(1) for match in matches]
        explicit = [item for item in candidates if re.search(r"[pP.]|(?<=\d)-", item)]
        decimal = [item for item in candidates if "_" in item]
        plausible = explicit or decimal or candidates
        value = plausible[0] if len(plausible) == 1 else None
    try:
        normalized = re.sub(r"(?<=\d)[pP_-](?=\d)", ".", value) if value else ""
        number = float(normalized) * factor if normalized else math.nan
    except ValueError:
        return None, ""
    return (number if math.isfinite(number) else None), branch


def source_checksum(dataset: Dataset, phase: Dataset, strategy: Strategy) -> str:
    digest = hashlib.sha256(phase_document(phase).edited_text.encode())
    for array in (dataset.raw_data["x"], dataset.raw_data["intensity"],
                  dataset.processed_data.get("background") if strategy.background == BACKGROUNDS[1] else None,
                  *(dataset.array(key) for key in ("intensity_error", "uncertainty", "sigma")
                    if key in dataset.raw_data or key in dataset.processed_data)):
        if array is not None:
            values = np.ascontiguousarray(array, dtype="<f8")
            digest.update(str(values.shape).encode())
            digest.update(memoryview(values).cast("B"))
    settings = asdict(strategy)
    if not strategy.models:
        settings.pop("models")
    if not strategy.gsas:
        settings.pop("gsas")  # Preserve checksums of existing MDS sequences.
    digest.update(json.dumps([dataset.metadata.get("wavelength_a"), dataset.metadata.get("radiation"),
                              settings], sort_keys=True).encode())
    return digest.hexdigest()


def execution_order(sequence: Sequence) -> list[Pattern]:
    rows = [row for row in sequence.patterns if row.enabled]
    if sequence.strategy.mode != "Reference-centered":
        return rows
    reference = next((i for i, row in enumerate(rows) if row.dataset_id == sequence.reference_id), None)
    if reference is None:
        raise ValueError("Select an enabled reference pattern for reference-centered refinement.")
    return [rows[reference], *reversed(rows[:reference]), *rows[reference + 1:]]


def previous_records(sequence: Sequence, row: Pattern, results: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    if sequence.strategy.mode == "Independent":
        return []
    rows = [pattern for pattern in sequence.patterns if pattern.enabled]
    index = rows.index(row)
    reference = next((i for i, pattern in enumerate(rows) if pattern.dataset_id == sequence.reference_id), None)
    if sequence.strategy.mode == "Reference-centered" and reference is not None:
        candidates = (rows[reference:index] if index > reference else
                      list(reversed(rows[index + 1:reference + 1])) if index < reference else [])
    else:
        candidates = rows[:index]
    # Stop at a boundary even if an earlier segment later reuses the same phase.
    context = (row.branch, row.segment, sequence.effective(row).phase_id)
    accepted = []
    for candidate in reversed(candidates):
        if (candidate.branch, candidate.segment, sequence.effective(candidate).phase_id) != context:
            break
        result = results.get(candidate.dataset_id)
        if result and result["status"] == "Accepted":
            accepted.append(result)
    return accepted


def reference_record(sequence: Sequence, row: Pattern) -> dict[str, Any] | None:
    if sequence.strategy.mode == "Independent" or row.dataset_id == sequence.reference_id:
        return None
    reference = next((item for item in sequence.patterns if item.dataset_id == sequence.reference_id and item.enabled), None)
    if reference is None or (reference.branch, reference.segment, sequence.effective(reference).phase_id) != (
            row.branch, row.segment, sequence.effective(row).phase_id):
        return None
    result = sequence.results.get(reference.dataset_id)
    return result if result and result["status"] == "Accepted" else None


def seeded_value(name: str, policy: str, value: float, bounds: tuple[float, float],
                 row: Pattern, previous: list[dict[str, Any]]) -> tuple[float, tuple[str, ...]]:
    if policy not in POLICIES[1:3]:
        return value, ()
    candidates = [r for r in previous if math.isfinite(r["values"].get(name, math.nan))]
    if not candidates:
        return value, ()
    recent = candidates[0]
    last = recent["values"][name]
    if policy == "Extrapolate" and len(candidates) >= 2:
        before = candidates[1]
        x, x1, x0 = row.condition, recent.get("condition"), before.get("condition")
        if x is not None and x1 is not None and x0 is not None and all(map(math.isfinite, (x, x1, x0))) and x1 != x0:
            fraction = (x - x1) / (x1 - x0)
            extrapolated = last + fraction * (last - before["values"][name])
            if 0 < fraction <= 2 and bounds[0] <= extrapolated <= bounds[1]:
                return extrapolated, (recent["revision"], before["revision"])
    if bounds[0] <= last <= bounds[1]:
        return last, (recent["revision"],)
    return value, ()


def prepare_background(observed, options, cancel):
    values = np.array(observed, dtype=float, copy=True)
    if values.ndim != 1 or cancel.is_set():
        return None
    return (values, options.smoothness, options.background_ratio, options.background_iterations,
            arpls_background(values.copy(), smoothness=options.smoothness, convergence_ratio=options.background_ratio,
                             max_iterations=options.background_iterations, cancel_event=cancel))


def configuration(dataset: Dataset, phase: Dataset, options: Strategy, row: Pattern,
                  previous: list[dict[str, Any]], cancel: Event,
                  reflection_cache: dict[tuple, tuple] | None = None,
                  reference: dict[str, Any] | None = None, prepared_background=None) -> tuple[FitConfiguration, set[str]]:
    x = np.asarray(dataset.raw_data["x"], dtype=float)
    observed = np.asarray(dataset.raw_data["intensity"], dtype=float)
    if x.ndim != 1 or observed.shape != x.shape or not np.isfinite(x).any() or not np.isfinite(observed).any():
        raise ValueError("Fitting requires aligned XRD data with finite points.")
    low, high = float(np.nanmin(x)), float(np.nanmax(x))
    fit_range = tuple(options.fit_range) if options.fit_range is not None else (low, high)
    if len(fit_range) != 2 or not low - 1e-8 <= fit_range[0] < fit_range[1] <= high + 1e-8:
        raise ValueError("Set the fit range within the measured 2θ range.")
    exclusions = tuple((float(a), float(b)) for a, b in options.excluded)
    if any(a >= b for a, b in exclusions):
        raise ValueError("Each excluded range needs increasing limits.")
    mask = np.isfinite(x) & np.isfinite(observed) & (x >= fit_range[0]) & (x <= fit_range[1])
    for a, b in exclusions:
        mask &= (x < a) | (x > b)
    if np.count_nonzero(mask) < 4:
        raise ValueError("The selected fit range contains too few valid data points.")
    document = phase_document(phase)
    cell = extract_cell(document)
    symmetry = extract_cif_symmetry(document)
    preset = WAVELENGTH_PRESETS_A.get(options.radiation)
    wavelength = float(options.wavelength if options.wavelength is not None else
                       preset if preset is not None else dataset.metadata.get("wavelength_a", 1.540598))
    if not math.isfinite(wavelength) or wavelength <= 0:
        raise ValueError("Wavelength must be positive.")
    if not math.isfinite(cell_volume(asdict(cell))) or cell_volume(asdict(cell)) <= 0:
        raise ValueError("The CIF unit cell must have positive volume.")
    parameters = initial_parameters(phase, cell, symmetry, wavelength, observed)
    dependencies: set[str] = set()
    for name in PARAMETERS:
        if name not in parameters:
            continue
        parameter = parameters[name]
        bounds = tuple(options.bounds.get(name, (parameter.lower, parameter.upper)))
        if len(bounds) != 2 or not all(map(math.isfinite, bounds)) or bounds[0] >= bounds[1]:
            raise ValueError(f"Invalid bounds for {name}.")
        policy = options.policies.get(name, "Previous accepted" if name in CELL + PROFILE else "Reference")
        base = float(options.values.get(name, parameter.value))
        if policy == "Per dataset":
            base = float(row.overrides.get("values", {}).get(name, base))
        if policy == "Reference" and name not in options.values and reference:
            value, sources = seeded_value(name, "Previous accepted", base, bounds, row, [reference])
        else:
            value, sources = seeded_value(name, policy, base, bounds, row, previous)
        if not math.isfinite(value) or not bounds[0] <= value <= bounds[1]:
            raise ValueError(f"Initial value for {name} is outside its bounds.")
        dependencies.update(sources)
        parameters[name] = replace(parameter, value=value, lower=bounds[0], upper=bounds[1], refine=False)
    if cancel.is_set():
        raise FitCancelledError("Refinement cancelled.")
    wavelength = parameters["wavelength"].value
    # Generate an envelope of candidate HKLs and let the shared optimizer
    # position and group them at each stage's current geometry.
    pad = max(1.0, .08 * fit_range[1])
    envelope = (max(.01, fit_range[0] - pad), min(179.9, fit_range[1] + pad))
    key: tuple = (phase.dataset_id, document.edited_text, wavelength, envelope)
    if options.models:
        key += (json.dumps(options.models, sort_keys=True), fit_range[1])
    reflections = reflection_cache.get(key) if reflection_cache is not None else None
    if options.gsas:
        reflections = ()
    elif options.models and reflections is None:
        from .le_bail_phases import reflections as generate
        reflections = generate(options.models, wavelength, fit_range[1])
        if reflection_cache is not None:
            if len(reflection_cache) >= 12:
                reflection_cache.pop(next(iter(reflection_cache)))
            reflection_cache[key] = reflections
    elif reflections is None:
        sticks = simulate_cif(document, wavelength_a=wavelength, two_theta_range=envelope, occupancy_preview=False)
        if sticks.d_spacing_a is None:
            raise ValueError("The CIF simulation did not provide reflection spacings.")
        reflections = reflections_from_metadata(phase_id=phase.dataset_id, phase_name=phase.display_name,
                                               labels=sticks.hkl_labels or [], positions=sticks.two_theta_deg.tolist(),
                                               d_spacings=sticks.d_spacing_a.tolist(), intensities=sticks.intensity.tolist())
        if reflection_cache is not None:
            if len(reflection_cache) >= 12:
                reflection_cache.pop(next(iter(reflection_cache)))
            reflection_cache[key] = reflections
    if not reflections and not options.gsas:
        raise ValueError("No calculated CIF reflection lies inside the fit range.")
    background = np.zeros_like(observed)
    if options.background == BACKGROUNDS[0]:
        prepared = None
        if prepared_background is not None:
            try:
                prepared = prepared_background.result()
            except Exception:
                # A failed speculative job must not mask normal validation or retries.
                prepared = None
        if (prepared is not None and prepared[1:4] == (options.smoothness, options.background_ratio, options.background_iterations)
                and np.array_equal(prepared[0], observed, equal_nan=True)):
            background = prepared[4]
        else:
            background = arpls_background(observed, smoothness=options.smoothness,
                                          convergence_ratio=options.background_ratio, max_iterations=options.background_iterations,
                                          cancel_event=cancel)
    elif options.background == BACKGROUNDS[1]:
        saved_background = dataset.processed_data.get("background")
        if saved_background is None or np.shape(saved_background) != observed.shape:
            raise ValueError("This dataset has no compatible saved background.")
        background = np.asarray(saved_background, dtype=float)
    uncertainty = next((np.asarray(dataset.array(k), dtype=float) for k in ("intensity_error", "uncertainty", "sigma")
                        if k in dataset.raw_data or k in dataset.processed_data), None)
    if options.models:
        from .le_bail_phases import extra_parameters
        for name, param in extra_parameters(options.models).items():
            value = options.values.get(name, param.value)
            lower, upper = options.bounds.get(name, (param.lower, param.upper))
            if options.policies.get(name) != "Reference" and previous and name in previous[0]["values"]:
                value = previous[0]["values"][name]
                dependencies.add(previous[0]["revision"])
            if value is None or not math.isfinite(value) or not lower <= value <= upper:
                raise ValueError(f"Initial value for {name} is outside its bounds.")
            parameters[name] = replace(param, value=value, lower=lower, upper=upper)
    return FitConfiguration(
        dataset.dataset_id, dataset.display_name, phase.dataset_id, phase.display_name,
        phase.source_filename, x, observed, reflections, cell, symmetry.crystal_system, parameters,
        (fit_range[0], fit_range[1]), exclusions, intensity_mode="independent",
        gsas=options.gsas, space_group=symmetry.name, models=options.models,
        grouping_factor=options.peak_grouping, current_background=background, uncertainty=uncertainty,
        weighting=options.weighting, loss=options.loss, radiation=options.radiation, alpha2_ratio=options.alpha2_ratio,
    ), dependencies


def cell_volume(values: dict[str, float]) -> float:
    a, b, c, alpha, beta, gamma = (values.get(key, math.nan) for key in CELL)
    if not all(map(math.isfinite, (a, b, c, alpha, beta, gamma))):
        return math.nan
    ca, cb, cg = (math.cos(math.radians(angle)) for angle in (alpha, beta, gamma))
    factor = 1 + 2 * ca * cb * cg - ca * ca - cb * cb - cg * cg
    return a * b * c * math.sqrt(factor) if min(a, b, c, factor) > 0 else math.nan


def derived(values: dict[str, float], errors: dict[str, float | None]) -> tuple[dict[str, float], dict[str, float | None]]:
    def strain(val):
        a, b = val["a"], val["b"]
        return (b - a) / (b + a)

    def ratio(val):
        return val["a"] / val["b"]

    output, uncertainty = {}, {}
    for name, fn, keys in (("Volume", cell_volume, CELL), ("Orthorhombic strain", strain, ("a", "b")),
                           ("a/b", ratio, ("a", "b"))):
        if any(not math.isfinite(values.get(k, math.nan)) for k in keys):
            continue
        estimate = fn(values)
        if not math.isfinite(estimate):
            continue
        output[name] = estimate
        uncertainty[name] = None
        if all(errors.get(k) is not None for k in keys):
            variance = 0.0
            for key in keys:
                h = max(abs(values[key]), 1.) * 1e-5
                delta = (fn({**values, key: values[key] + h}) - fn({**values, key: values[key] - h})) / (2 * h)
                variance += (delta * float(errors[key] or 0.)) ** 2
            uncertainty[name] = math.sqrt(variance)
    return output, uncertainty


def fit_record(result: PeakFitResult) -> dict[str, Any]:
    state = result_to_state(result, include_arrays=False)
    state["arrays"] = {
        name: base64.b64encode(np.asarray(getattr(result, name), dtype="?" if name.endswith("_mask") else "<f8")).decode("ascii")
        for name in FIT_ARRAY_FIELDS
    }
    from materials_data_studio.core.immutable_json import prepare_revision
    state["arrays"] = prepare_revision(state["arrays"])
    return state


def decode_fit_array(name: str, data: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(data, validate=True), dtype="?" if name.endswith("_mask") else "<f8")


def read_fit(record: dict[str, Any] | None) -> PeakFitResult | None:
    if not record or not record.get("fit"):
        return None
    state = record["fit"]
    arrays = {name: decode_fit_array(name, data) for name, data in state["arrays"].items()}
    return result_from_state({**state, **arrays})


def materialize_cell(result: PeakFitResult, initial: UnitCell, symmetry: str) -> tuple[dict[str, float], dict[str, float | None]]:
    variables = {name: parameter.value for name, parameter in result.parameters.items() if name in CELL}
    active = [name for name in variables if result.parameters[name].refine]

    def metrics(inputs):
        cell = asdict(constrained_fit_cell(initial, inputs, symmetry))
        return {**cell, **derived(cell, {})[0]}

    values = metrics(variables)
    gradients: dict[str, dict[str, float]] = {metric: {} for metric in values}
    for name in active:
        step = max(abs(variables[name]), 1.) * 1e-5
        plus = metrics({**variables, name: variables[name] + step})
        minus = metrics({**variables, name: variables[name] - step})
        for metric in values:
            derivative = (plus.get(metric, math.nan) - minus.get(metric, math.nan)) / (2 * step)
            if abs(derivative) > 1e-12:
                gradients[metric][name] = derivative
    errors: dict[str, float | None] = {}
    for key, gradient in gradients.items():
        if any(result.parameters[name].standard_error is None for name in gradient):
            errors[key] = None
            continue
        scaled = {name: derivative * float(result.parameters[name].standard_error or 0.)
                  for name, derivative in gradient.items()}
        covariance = sum(value * value for value in scaled.values())
        matrix = result.correlation_matrix
        if matrix is not None:
            for i, first in enumerate(result.correlation_names):
                for j, second in enumerate(result.correlation_names[:i]):
                    coefficient = float(matrix[i, j])
                    if first in scaled and second in scaled and math.isfinite(coefficient):
                        covariance += 2 * scaled[first] * scaled[second] * coefficient
        errors[key] = math.sqrt(max(0., covariance))
    return values, errors


def assemble_result(result: PeakFitResult, options: Strategy, row: Pattern, previous: list[dict[str, Any]],
                    dependencies: set[str], elapsed: float, checksum: str, logs: list[str],
                    *, initial_cell: UnitCell, crystal_system: str) -> dict[str, Any]:
    values = {name: parameter.value for name, parameter in result.parameters.items() if name in PARAMETERS or (name.startswith("P") and "." in name)}
    errors = {name: parameter.standard_error if parameter.refine else 0. for name, parameter in result.parameters.items()
              if name in PARAMETERS or (name.startswith("P") and "." in name)}
    geometry, geometry_errors = materialize_cell(result, initial_cell, crystal_system)
    values.update(geometry, Rwp=result.statistics.r_wp, Rp=result.statistics.r_p,
                  Cycles=float(result.statistics.cycles), Seconds=elapsed)
    errors.update(geometry_errors)
    notes = [warning for warning in result.warnings
             if warning.startswith(("Le Bail intensity errors are local linearized", "Parameter uncertainties from a robust-loss",
                                    "Strong correlation:", "Parameter correlations unavailable:"))]
    warnings = [warning for warning in result.warnings if warning not in notes]
    statistics = result.statistics
    if not statistics.success:
        reason = statistics.message.partition("\n")[0]
        warnings.append(f"Optimizer did not converge: {reason}")
    if options.require_converged and statistics.le_bail_converged is False:
        warnings.append(f"Le Bail did not stabilize within {statistics.cycles} cycles.")
    if not math.isfinite(values["Rwp"]):
        warnings.append("Rwp is undefined for this pattern.")
    elif values["Rwp"] > options.max_rwp:
        warnings.append(f"Rwp {values['Rwp']:.2%} exceeds the quality threshold of {options.max_rwp:.2%}.")
    if previous:
        last = previous[0]["values"]
        if any(k in last and last[k] and abs(values[k] / last[k] - 1) > options.max_cell_change
               for k in ("a", "b", "c", "Volume") if k in values):
            warnings.append("Lattice parameters or cell volume changed abruptly. Review the fit.")
    for key in PARAMETERS:
        parameter = result.parameters.get(key)
        if parameter and parameter.refine and min(abs(parameter.value - parameter.lower), abs(parameter.value - parameter.upper)) <= 1e-6 * (parameter.upper - parameter.lower):
            warnings.append(f"{key} reached a refinement bound.")
    return {"revision": uuid4().hex, "status": "Review required" if warnings else "Accepted",
            "values": values, "errors": errors, "fit": fit_record(result), "condition": row.condition,
            "dependencies": sorted(dependencies), "warnings": warnings, "log": [*logs, *notes], "checksum": checksum,
            "phase_id": options.phase_id, "strategy": asdict(options), "branch": row.branch, "segment": row.segment}


def refine_pattern(dataset: Dataset, phase: Dataset, options: Strategy, row: Pattern,
                   previous: list[dict[str, Any]], cancel: Event, progress: Callable[[int, str], None],
                   reflection_cache: dict[tuple, tuple], *,
                   reference: dict[str, Any] | None = None, prepared_background=None) -> dict[str, Any]:
    start = monotonic()
    config, dependencies = configuration(dataset, phase, options, row, previous, cancel, reflection_cache, reference,
                                         prepared_background)
    stages = [stage for stage in options.stages if stage.enabled]
    if not stages:
        raise ValueError("Enable at least one refinement stage.")
    if any(stage.cycles < 1 or stage.max_evaluations < 1 or stage.tolerance <= 0 for stage in stages):
        raise ValueError("Refinement limits must be positive.")
    if options.gsas:
        cycles = sum(stage.cycles for stage in stages)
        progress(0, options.gsas.get("backend","GSAS-II")+" · Le Bail")
        if previous and previous[0].get("strategy",{}).get("gsas")==options.gsas:
            from .gsas import seed
            prior = read_fit(previous[0])
            if prior:
                dependencies.add(previous[0]["revision"])
                ratio=prior.parameters.get("I(L2)/I(L1)")
                config=replace(config,gsas=seed(options.gsas,prior.parameters),
                               alpha2_ratio=ratio.value if ratio else config.alpha2_ratio)
        result = fit_pattern(replace(config, le_bail_cycles=cycles, external_progress=progress), cancel_event=cancel)
        return assemble_result(result, options, row, previous, dependencies,
                               monotonic() - start, source_checksum(dataset, phase, options),
                               [result.statistics.message], initial_cell=config.initial_cell,
                               crystal_system=config.crystal_system)
    seed_areas = {}
    if options.carry_intensities and previous and len(options.models) < 2:
        prior = read_fit(previous[0])
        if prior is not None:
            dependencies.add(previous[0]["revision"])
            seed_areas = {reflection_identity(group): group.fitted_area for group in prior.groups if group.enabled}
    logs = []
    result = None
    for index, stage in enumerate(stages):
        if cancel.is_set():
            raise FitCancelledError("Refinement cancelled.")
        parameters = {name: replace(param, refine=name in stage.refine or (name.startswith("P") and name.split(".")[-1] in stage.refine), standard_error=None)
                      for name, param in config.parameters.items()}
        stage_config = replace(config, parameters=parameters, le_bail_cycles=stage.cycles,
                               le_bail_tolerance=stage.tolerance, max_evaluations=stage.max_evaluations,
                               group_intensity_seeds=seed_areas)
        result = fit_pattern(stage_config, cancel_event=cancel, progress_callback=lambda p, i=index, name=stage.name:
                             progress(round(100 * (i + p.cycle / p.total_cycles) / len(stages)),
                                      f"{name} · {p.cycle}/{p.total_cycles} · Rwp {p.r_wp:.4g}"))
        logs.append(f"{stage.name}: {result.statistics.message} · Rwp {result.statistics.r_wp:.6g}")
        config = replace(config, parameters={name: result.parameters.get(name, param) for name, param in config.parameters.items()})
        if len(options.models) > 1:
            config.parameters.update({name: p for name, p in result.parameters.items() if name.startswith("area_")})
        else:
            seed_areas = {reflection_identity(group): group.fitted_area for group in result.groups if group.enabled}
    assert result is not None
    return assemble_result(result, options, row, previous, dependencies,
                           monotonic() - start, source_checksum(dataset, phase, options), logs,
                           initial_cell=config.initial_cell, crystal_system=config.crystal_system)
