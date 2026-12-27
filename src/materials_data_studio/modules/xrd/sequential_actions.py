"""Toolkit-independent setup, checks and exports for sequential refinement."""

import math
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from materials_data_studio.modules.xrd.sequential import configuration, read_fit


def parse_range(text_: str) -> tuple[float, float] | None:
    if not text_.strip():
        return None
    parts = text_.split(",")
    if len(parts) != 2:
        raise ValueError("Enter two limits separated by a comma.")
    a, b = map(float, parts)
    if not a < b or not all(map(math.isfinite, (a, b))):
        raise ValueError("Range limits must be finite and increasing.")
    return a, b


def preflight(requests, cancel):
    from materials_data_studio.core.exceptions import AnalysisError
    from materials_data_studio.modules.xrd.peak_fitting.optimizer import (
        correlation_safeguards,
    )
    from materials_data_studio.modules.xrd.peak_fitting.reflections import group_reflections

    result = []
    cache: dict[tuple, tuple] = {}
    for row, dataset, phase, options in requests:
        if cancel.is_set():
            break
        try:
            config, _ = configuration(dataset, phase, replace(options, background="No background"), row, [], cancel, cache)
            if config.gsas:
                from .gsas import check_installation
                check_installation(config.gsas)
                if not any(stage.enabled for stage in options.stages):
                    raise ValueError("Enable a refinement stage.")
                continue
            groups = group_reflections(config.reflections, fwhm_deg=config.parameters["fwhm"].value,
                                       grouping_factor=config.grouping_factor, fit_range=config.fit_range,
                                       excluded_ranges=config.excluded_ranges)
            if not groups or not any(stage.enabled for stage in options.stages):
                raise ValueError("Enable a stage and include at least one reflection.")
            if options.background == "Use existing background" and "background" not in dataset.processed_data:
                raise ValueError("This dataset has no compatible saved background.")
            for stage in options.stages:
                if stage.enabled:
                    config.parameters = {name: replace(param, refine=name in stage.refine)
                                         for name, param in config.parameters.items()}
                    result.extend(f"{dataset.display_name} · {stage.name}: {warning}"
                                  for warning in correlation_safeguards(config, len(groups)))
        except (ValueError, AnalysisError) as exc:
            result.append(f"{dataset.display_name}: {exc}")
    return result


def template_strategy(configuration, result, background):
    from materials_data_studio.modules.xrd.sequential import PARAMETERS, Stage, Strategy

    parameters = {key: param for key, param in configuration.parameters.items()
                  if key in PARAMETERS or (key.startswith("P") and "." in key)}
    seeds = result.parameters if result is not None else parameters
    options = Strategy(
        preset="Custom", phase_id=configuration.phase_id, radiation=configuration.radiation,
        gsas=deepcopy(configuration.gsas), models=deepcopy(configuration.models),
        wavelength=seeds["wavelength"].value, alpha2_ratio=configuration.alpha2_ratio,
        peak_grouping=configuration.grouping_factor, fit_range=configuration.fit_range,
        excluded=configuration.excluded_ranges, weighting=configuration.weighting, loss=configuration.loss,
        values={name: seeds.get(name, parameter).value for name, parameter in parameters.items()},
        bounds={name: (parameter.lower, parameter.upper) for name, parameter in parameters.items()},
        smoothness=background[0], background_ratio=background[1], background_iterations=background[2],
        stages=[Stage("From Peak Fitting", tuple(name for name, parameter in parameters.items() if parameter.refine),
                      configuration.le_bail_cycles)],
    )
    return options


def export_details(sequence, path):
    from materials_data_studio.modules.xrd.peak_fitting.export import export_fit_data

    for i, (key, record) in enumerate(sequence.results.items(), 1):
        if (fit := read_fit(record)) is not None:
            export_fit_data(Path(path) / f"pattern_{i:04d}_{key[:8]}.csv", fit, metadata=[
                f"Sequence {sequence.name} · {sequence.sequence_id}", f"Source {record['checksum']}",
                f"Revision {record['revision']} · {record['status']}",
            ])


def export_cell(record, phase, path):
    from materials_data_studio.modules.xrd.cif_backend import (
        UnitCell,
        extract_cif_tables,
        save_cif_as,
        update_cif_tables,
    )
    from materials_data_studio.modules.xrd.peak_fitting.configuration import phase_document
    from materials_data_studio.modules.xrd.sequential import CELL

    if record["status"] != "Accepted" or phase is None or any(k not in record["values"] for k in CELL):
        raise ValueError("Select an accepted fit with a complete refined cell.")
    document = phase_document(phase)
    _cell, sites, _warnings = extract_cif_tables(document)
    update_cif_tables(document, UnitCell(**{key: record["values"][key] for key in CELL}), sites)
    save_cif_as(document, Path(path))


def validated_strategy(data):
    from materials_data_studio.modules.xrd.sequential import (
        BACKGROUNDS,
        FAILURES,
        MODES,
        PARAMETERS,
        POLICIES,
        Strategy,
    )
    strategy = Strategy.restore(data)
    if (strategy.mode not in MODES or strategy.background not in BACKGROUNDS or strategy.failure not in FAILURES
            or strategy.loss not in ("linear", "soft_l1", "huber", "cauchy", "arctan")
            or strategy.weighting not in ("uniform", "poisson", "custom")):
        raise ValueError("Invalid refinement mode or objective.")
    for value in (strategy.smoothness, strategy.background_ratio, strategy.peak_grouping, strategy.max_rwp,
                  strategy.max_cell_change, strategy.background_iterations):
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Background, grouping and quality limits must be positive.")
    if strategy.background_ratio >= 1 or strategy.alpha2_ratio < 0 or not math.isfinite(strategy.alpha2_ratio):
        raise ValueError("Invalid background or doublet ratio.")
    if strategy.wavelength is not None and (not math.isfinite(strategy.wavelength) or strategy.wavelength <= 0):
        raise ValueError("Wavelength must be positive.")
    if not any(stage.enabled for stage in strategy.stages):
        raise ValueError("Enable at least one refinement stage.")
    allowed = set(PARAMETERS)
    if strategy.models:
        from .le_bail_phases import extra_parameters
        allowed.update(extra_parameters(strategy.models))
    for stage in strategy.stages:
        if (stage.cycles < 1 or stage.max_evaluations < 1 or not math.isfinite(stage.tolerance)
                or stage.tolerance <= 0 or set(stage.refine) - allowed):
            raise ValueError("Invalid refinement stage.")
    if (any(policy not in POLICIES for policy in strategy.policies.values())
            or not all(math.isfinite(value) for value in strategy.values.values())
            or (set(strategy.values) | set(strategy.bounds) | set(strategy.policies)) - allowed):
        raise ValueError("Invalid parameter settings.")
    for pair in [*strategy.bounds.values(), *strategy.excluded, *([strategy.fit_range] if strategy.fit_range is not None else [])]:
        if len(pair) != 2 or not all(map(math.isfinite, pair)) or pair[0] >= pair[1]:
            raise ValueError("Range limits must be finite and increasing.")
    return strategy


def pattern_settings(dataset_id, phase_id, options, result):
    from materials_data_studio.modules.xrd.peak_fitting.export import result_to_state

    return {
        "gsas": deepcopy(options.gsas), "models": deepcopy(options.models),
        "selected_dataset_id": dataset_id, "selected_phase_id": phase_id,
        "fit_range": list(options.fit_range) if options.fit_range else [], "excluded_ranges": options.excluded,
        "intensity_mode": "independent", "grouping_factor": options.peak_grouping, "radiation": options.radiation,
        "alpha2_ratio": options.alpha2_ratio, "weighting": options.weighting, "loss": options.loss,
        "le_bail_cycles": next((stage.cycles for stage in reversed(options.stages) if stage.enabled), 20),
        "last_result": result_to_state(result) if result is not None else None,
    }


def pattern_parameters(parameters, options):
    for name, parameter in parameters.items():
        if name in options.values:
            parameter.value = options.values[name]
        if name in options.bounds:
            parameter.lower, parameter.upper = options.bounds[name]
        parameter.refine = any(stage.enabled and (name in stage.refine or name.split(".")[-1] in stage.refine) for stage in options.stages)
    if options.wavelength is not None and "wavelength" in parameters:
        parameters["wavelength"].value = options.wavelength
    return parameters
