"""Non-destructive measurement hierarchies and shared sample information."""

from __future__ import annotations

import copy
import uuid
from itertools import pairwise
from typing import Any

import numpy as np

from materials_data_studio.core.models import Dataset, ModuleType, PlotStyle
from materials_data_studio.core.project_state import ProjectState

SAMPLE_KEYS = (
    "sample_weight_mg",
    "sample_mass_mg",
    "mass_source",
    "formula",
    "molar_mass_g_mol",
    "molar_mass_confirmed",
    "molar_mass_source",
    "atoms_per_formula_unit",
    "atoms_source",
)


def root_dataset(state: ProjectState, dataset: Dataset) -> Dataset:
    parent = dataset.metadata.get("measurement_parent")
    return next((item for item in state.datasets if item.dataset_id == parent), dataset)


def share_sample(state: ProjectState, dataset: Dataset) -> None:
    """Propagate sample edits and invalidate all affected derived results."""
    root = root_dataset(state, dataset)
    sample = {key: dataset.metadata[key] for key in SAMPLE_KEYS if key in dataset.metadata}
    family = [
        item
        for item in state.datasets
        if item is root or item.metadata.get("measurement_parent") == root.dataset_id
    ]
    if any(
        any(item.metadata.get(key) != value for key, value in sample.items()) for item in family
    ):
        for item in family:
            item.metadata.update(copy.deepcopy(sample))
            item.processed_data.clear()
            item.analysis_results.clear()
            item.metadata["analysis_status"] = "Sample information changed"
    state.modified = True


def measurement_row_count(dataset: Dataset) -> int:
    """Use original columns for arbitrary PPMS files, without inventing channels."""
    key = "temperature_k" if "temperature_k" in dataset.raw_data else next(iter(dataset.raw_data))
    return len(dataset.raw_data[key])


MT_PROTOCOLS = ("ZFCW", "FCC", "FCW", "ZFCC")


def set_protocol(entry, protocol):
    if entry.get("mode") != "mt":
        entry.pop("branch", None)
        return
    if not protocol:
        return
    if protocol not in MT_PROTOCOLS:
        raise ValueError("Invalid M–T protocol.")
    prefix, sep, suffix = entry["name"].partition(" · ")
    if prefix == entry.get("branch"):
        entry["name"] = protocol + sep + suffix
    entry["branch"] = protocol


def automatic_branches(dataset: Dataset) -> list[dict[str, Any]]:
    """Describe inclusive raw-row intervals in original measurement order."""
    from materials_data_studio.modules.mpms.mh_analysis import detect_sweep_segments
    from materials_data_studio.modules.ppms.heat_capacity import segment_heat_capacity
    from materials_data_studio.modules.ppms.resistivity import segment_transport

    if dataset.metadata.get("ppms_kind") == "generic":
        size = measurement_row_count(dataset)
        return [{"id": str(uuid.uuid4()), "start": 0, "stop": size - 1, "name": "All rows", "mode": "generic"}] if size else []
    t = np.asarray(dataset.raw_data["temperature_k"], dtype=float)
    h = np.asarray(dataset.raw_data["field_oe"], dtype=float)
    branches: list[dict[str, Any]] = []

    def add(start: int, stop: int, name: str, **extra: Any) -> None:
        if stop >= start:
            branches.append(
                {"id": str(uuid.uuid4()), "start": start, "stop": stop, "name": name, **extra}
            )

    if dataset.module_type == ModuleType.MPMS:
        # An isothermal variable-field experiment is an M-H measurement.
        mh = (np.ptp(t) < 1.0 and np.ptp(h) > 2.0) or (
            np.count_nonzero(np.abs(np.diff(h)) > 2) >= max(2, len(h) // 10)
            and np.mean(np.abs(np.diff(t)) < 0.5) > 0.8
        )
        if mh:
            for segment in detect_sweep_segments(t, h):
                add(
                    segment.start_index,
                    segment.stop_index,
                    f"{segment.nominal_temperature_k:g} K · {segment.direction} · {segment.cycle_index + 1}",
                    mode="mh",
                )
        else:
            # A field change at the turnaround belongs to the next sweep.
            zero = np.abs(h) <= 2.0
            jumps = np.abs(np.diff(h)) > np.maximum(4., .02 * np.maximum(np.abs(h[:-1]), np.abs(h[1:])))
            starts = [0, *(np.flatnonzero(jumps | (zero[:-1] != zero[1:])) + 1).tolist(), len(t)]
            cooled_at = 0.0  # Assume zero-field cooling before acquisition.
            for start, end in pairwise(starts):
                field = float(np.median(h[start:end]))
                delta = np.diff(t[start:end])
                valid = np.flatnonzero(np.isfinite(delta) & (np.abs(delta) >= .01))
                runs = []
                if valid.size:
                    warming = delta[valid] > 0
                    turns = np.flatnonzero(warming[1:] != warming[:-1]) + 1
                    boundaries = [start, *(start + valid[turns] + 1).tolist(), end]
                    direction = 1 if warming[0] else -1
                    for first, stop in pairwise(boundaries):
                        runs.append((first, stop - 1, direction))
                        direction = -direction
                else:
                    runs.append((start, end - 1, 0))
                for first, last, direction in runs:
                    if direction < 0:
                        cooled_at = field
                        protocol = "ZFCC" if abs(field) <= 2 else "FCC"
                    elif direction > 0 and abs(field) > 2:
                        if abs(cooled_at) <= 2:
                            protocol = "ZFCW"
                        elif np.isclose(cooled_at, field, rtol=.02, atol=2):
                            protocol = "FCW"
                        else:
                            protocol = "Warming (field changed)"
                    else:
                        protocol = "Warming (unknown history)" if direction else "M–T"
                    add(first, last, f"{protocol} · {field:g} Oe", mode="mt", branch=protocol)
    elif dataset.metadata.get("ppms_kind") == "heat_capacity":
        for segment in segment_heat_capacity(t, h):
            add(
                int(segment.indices[0]), int(segment.indices[-1]), segment.label, average_pairs=True
            )
    else:
        for bridge, info in dataset.metadata.get("bridges", {}).items():
            if not info.get("available"):
                continue
            setting = dataset.metadata.get("bridge_settings", {}).get(bridge, {})
            values = dataset.raw_data.get(f"bridge_{bridge}_{setting.get('source', '')}")
            if values is None or not np.any(np.isfinite(values)):
                continue
            # Files can contain both R-T and R-H experiments. First identify
            # contiguous temperature regimes; never mistake each step of an
            # isothermal field sweep for a separate constant-field experiment.
            for temperature_segment in segment_transport(t, h, mode="rho_t"):
                indices = temperature_segment.indices
                is_field_sweep = np.ptp(t[indices]) <= 0.1 and np.ptp(h[indices]) > 50
                mode = "rho_h" if is_field_sweep else "rho_t"
                if is_field_sweep:
                    blocks = [indices]
                else:
                    blocks = [
                        indices[block.indices]
                        for block in segment_heat_capacity(
                            t[indices], h[indices], field_threshold_oe=50
                        )
                    ]
                for block in blocks:
                    for segment in segment_transport(t[block], h[block], mode=mode):
                        start, stop = (
                            int(block[segment.indices[0]]),
                            int(block[segment.indices[-1]]),
                        )
                        if np.any(np.isfinite(values[start : stop + 1])):
                            add(start, stop, segment.label, bridge=int(bridge), mode=mode)
    return branches


def apply_branches(state: ProjectState, root: Dataset, definitions: list[dict[str, Any]]) -> None:
    """Commit validated definitions; unchanged children keep identity and fits."""
    size = measurement_row_count(root)
    ids: set[str] = set()
    for definition in definitions:
        start, stop = int(definition["start"]), int(definition["stop"])
        if not 0 <= start <= stop < size or not str(definition["name"]).strip():
            raise ValueError("Each branch needs a name and valid inclusive raw-row bounds.")
        if definition["id"] in ids:
            raise ValueError("Branch identifiers must be unique.")
        ids.add(definition["id"])
        bridge = definition.get("bridge")
        if bridge is not None and not root.metadata.get("bridges", {}).get(str(bridge), {}).get(
            "available"
        ):
            raise ValueError("The selected bridge has no valid data.")
        if bridge is not None:
            setting = root.metadata.get("bridge_settings", {}).get(str(bridge), {})
            values = root.raw_data.get(f"bridge_{bridge}_{setting.get('source', '')}")
            if values is None or not np.isfinite(values[start : stop + 1]).any():
                raise ValueError("The selected bridge has no valid data within this branch.")
    previous = {
        item.metadata["measurement_branch"]["id"]: item
        for item in state.datasets
        if item.metadata.get("measurement_parent") == root.dataset_id
    }
    children = []
    for definition in definitions:
        child = previous.get(definition["id"])
        old = child.metadata.get("measurement_branch", {}) if child else {}
        changed = any(
            old.get(key) != definition.get(key)
            for key in ("start", "stop", "bridge", "average_pairs", "mode")
        )
        if child is None:
            metadata = copy.deepcopy(root.metadata)
            for key in ("measurement_container", "branch_definitions"):
                metadata.pop(key, None)
            child = Dataset(
                str(definition["name"]),
                root.module_type,
                {},
                source_filename=root.source_filename,
                source_hash=root.source_hash,
                metadata=metadata,
                plot_style=PlotStyle.from_dict(root.plot_style.to_dict()),
                warnings=list(root.warnings),
            )
            # Legacy fits stay on the parent for inspection, never silently
            # attributed to a different subset of measured points.
            child.analysis_results.clear()
            branch = definition.get("branch", "").lower()
            legacy_style = root.metadata.get(f"{branch}_style")
            if isinstance(legacy_style, dict):
                child.plot_style = PlotStyle.from_dict(legacy_style)
            elif root.module_type == ModuleType.MPMS and definition.get("mode") == "mt":
                child.plot_style.marker = "s" if branch.startswith("fc") else "o"
                child.plot_style.line_style = "--" if branch.startswith("fc") else "-"
                child.plot_style.marker_fill_color = "#FFFFFF"
            child.plot_style.legend_text = f"{root.display_name} · {definition['name']}"
            changed = True
        if child.plot_style.legend_text == f"{root.display_name} · {child.display_name}":
            child.plot_style.legend_text = f"{root.display_name} · {definition['name']}"
        child.display_name = str(definition["name"]).strip()
        child.metadata["measurement_parent"] = root.dataset_id
        child.metadata["measurement_branch"] = copy.deepcopy(definition)
        child.metadata["selected_segment"] = 0
        child.metadata["manual_segment_bounds"] = {}
        if changed:
            start, stop = int(definition["start"]), int(definition["stop"]) + 1
            # Immutable contiguous views avoid copying every channel/bridge.
            child.raw_data = {
                key: value[start:stop] if value.ndim and len(value) == size else value
                for key, value in root.raw_data.items()
            }
            child.processed_data.clear()
            if root.metadata.get("ppms_kind") == "generic":
                # Preserve edited/derived columns, but never inherit fitted results.
                for descriptor in root.metadata.get("generic_columns", []):
                    key = descriptor["key"]
                    if key in root.processed_data:
                        child.processed_data[key] = root.processed_data[key][start:stop].copy()
            child.analysis_results.clear()
            child.metadata.pop("averaging_revision", None)
        bridge = definition.get("bridge")
        if bridge is not None:
            if changed:
                child.metadata["plot_type"] = definition.get("mode", "rho_t")
            for number, setting in child.metadata.get("bridge_settings", {}).items():
                setting["visible"] = int(number) == int(bridge)
                if changed and int(number) == int(bridge):
                    stored = setting.get("style")
                    if isinstance(stored, dict):
                        child.plot_style = PlotStyle.from_dict(stored)
                        child.plot_style.legend_text = (
                            f"{root.display_name} · Bridge {bridge} · {definition['name']}"
                        )
                        setting["style"] = child.plot_style.to_dict()
        children.append(child)
    state.datasets = [
        item
        for item in state.datasets
        if item.metadata.get("measurement_parent") != root.dataset_id
    ]
    position = next(index for index, item in enumerate(state.datasets) if item is root) + 1
    state.datasets[position:position] = children
    root.metadata["measurement_container"] = True
    root.metadata["branch_definitions"] = copy.deepcopy(definitions)
    for order, item in enumerate(state.datasets):
        item.plot_order = order
    state.modified = True


def ensure_hierarchies(state: ProjectState, module: ModuleType, kind: str | None = None) -> None:
    for dataset in tuple(state.datasets):
        if (
            dataset.module_type != module
            or dataset.metadata.get("measurement_parent")
            or dataset.metadata.get("measurement_container")
            or dataset.metadata.get("fit_model")
        ):
            continue
        if kind is not None and dataset.metadata.get("ppms_kind") != kind:
            continue
        if "temperature_k" in dataset.raw_data and "field_oe" in dataset.raw_data:
            apply_branches(state, dataset, automatic_branches(dataset))


# Both interfaces persist these controls in measurement child metadata.
BRANCH_FIELDS = {
    "mpms": (
        "fit_t_min", "fit_t_max", "mu_eff", "chi0", "fix_c",
        "fix_chi0",
    ),
    "heat_capacity": (
        "low_min", "low_max", "low_weighted", "fix_low_gamma", "de_min",
        "de_max", "excluded_ranges", "entropy_min", "entropy_max", "einstein_terms",
        "theta_d", "theta_e1", "theta_e2", "weight_d", "weight_e1",
        "weight_e2", "gamma", "fix_gamma", "fix_theta_d", "fix_theta_e1",
        "fix_theta_e2", "fix_weight_d", "fix_weight_e1", "fix_weight_e2", "constrain_atoms",
        "de_weighted",
    ),
    "resistivity": (
        "fit_min", "fit_max", "vrh_dimension", "fit_weighted",
    ),
    "generic": (
        "fit_min", "fit_max", "fit_formula",
    ),
}


def branch_controls(widget: Any, kind: str) -> dict[str, Any]:
    return {name: getattr(widget, name) for name in BRANCH_FIELDS[kind]}


def duplicate_measurements(state: ProjectState, selected: list[Dataset]) -> None:
    """Duplicate a complete file or individual branches with their private results."""
    root_ids = {
        dataset.dataset_id
        for dataset in selected
        if dataset.metadata.get("measurement_container")
    }
    for dataset in selected:
        parent_id = dataset.metadata.get("measurement_parent")
        if parent_id in root_ids:
            continue
        if parent_id:
            root = root_dataset(state, dataset)
            definition = copy.deepcopy(dataset.metadata["measurement_branch"])
            definition.update(id=str(uuid.uuid4()), name=dataset.display_name + " copy")
            apply_branches(state, root, [*root.metadata["branch_definitions"], definition])
            child = next(
                item
                for item in state.datasets
                if item.metadata.get("measurement_branch", {}).get("id") == definition["id"]
            )
            child.plot_style = copy.deepcopy(dataset.plot_style)
            child.plot_style.legend_text = definition["name"]
            child.metadata = copy.deepcopy(dataset.metadata)
            child.metadata.update(
                measurement_parent=root.dataset_id, measurement_branch=definition
            )
            child.analysis_results = copy.deepcopy(dataset.analysis_results)
            child.processed_data = {
                key: value.copy() for key, value in dataset.processed_data.items()
            }
        else:
            duplicate = dataset.duplicate()
            state.add_dataset(duplicate)
            definitions = copy.deepcopy(dataset.metadata.get("branch_definitions", []))
            originals = {
                item.metadata["measurement_branch"]["id"]: item
                for item in state.datasets
                if item.metadata.get("measurement_parent") == dataset.dataset_id
            }
            mapping = {}
            for definition in definitions:
                original = originals.get(definition["id"])
                definition["id"] = str(uuid.uuid4())
                mapping[definition["id"]] = original
            apply_branches(state, duplicate, definitions)
            for child in state.datasets:
                if child.metadata.get("measurement_parent") == duplicate.dataset_id:
                    original = mapping.get(child.metadata["measurement_branch"]["id"])
                    if original is not None:
                        definition = child.metadata["measurement_branch"]
                        child.metadata = copy.deepcopy(original.metadata)
                        child.metadata.update(
                            measurement_parent=duplicate.dataset_id,
                            measurement_branch=definition,
                        )
                        child.plot_style = copy.deepcopy(original.plot_style)
                        child.analysis_results = copy.deepcopy(original.analysis_results)
                        child.processed_data = {
                            key: value.copy() for key, value in original.processed_data.items()
                        }
                        child.visible = original.visible
                        if "branch_analysis_controls" in original.metadata:
                            child.metadata["branch_analysis_controls"] = copy.deepcopy(
                                original.metadata["branch_analysis_controls"]
                            )

def rename_measurement(state: ProjectState, dataset: Dataset, name: str) -> None:
    old_name = dataset.display_name
    dataset.display_name = name.strip() or dataset.display_name
    if dataset.plot_style.legend_text.endswith(" · " + old_name):
        dataset.plot_style.legend_text = (
            dataset.plot_style.legend_text[: -len(old_name)] + dataset.display_name
        )
    definition = dataset.metadata.get("measurement_branch")
    if definition:
        definition["name"] = dataset.display_name
        root = root_dataset(state, dataset)
        for stored in root.metadata.get("branch_definitions", []):
            if stored["id"] == definition["id"]:
                stored["name"] = dataset.display_name

def remove_measurements(state: ProjectState, selected: list[Dataset]) -> None:
    for dataset in selected:
        if not any(value is dataset for value in state.datasets):
            continue
        root = root_dataset(state, dataset)
        if dataset is root:
            state.datasets = [
                item
                for item in state.datasets
                if item is not root
                and item.metadata.get("measurement_parent") != root.dataset_id
            ]
        else:
            definitions = [
                value
                for value in root.metadata["branch_definitions"]
                if value["id"] != dataset.metadata["measurement_branch"]["id"]
            ]
            apply_branches(state, root, definitions)
    state.modified = True
