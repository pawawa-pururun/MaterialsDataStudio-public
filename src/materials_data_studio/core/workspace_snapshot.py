"""Shared document operations for desktop and native clients."""

from __future__ import annotations

import copy
import hashlib
import json
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

import numpy as np

from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.tools.pxp_model import PxpDocument


def clone_dataset(dataset: Dataset) -> Dataset:
    """Share immutable array revisions; independently own mutable metadata."""
    result = copy.copy(dataset)
    result.raw_data = dict(dataset.raw_data)
    result.processed_data = dict(dataset.processed_data)
    for values in result.processed_data.values():
        values.setflags(write=False)
    result.metadata = copy.deepcopy(dataset.metadata)
    result.analysis_results = copy.deepcopy(dataset.analysis_results)
    result.plot_style = copy.copy(dataset.plot_style)
    result.warnings = list(dataset.warnings)
    return result


def _json_default(value: object) -> object:
    if isinstance(value, np.ndarray):
        contiguous = np.ascontiguousarray(value)
        return {
            "dtype": contiguous.dtype.str,
            "shape": contiguous.shape,
            "sha256": hashlib.sha256(contiguous.tobytes()).hexdigest(),
        }
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, bytes):
        return hashlib.sha256(value).hexdigest()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, set):
        return sorted(value)
    raise TypeError(f"Cannot fingerprint {type(value).__name__}.")


def _without_layout_state(value: Any) -> Any:
    """Exclude geometry-only values that change when Qt first lays out a window."""
    from materials_data_studio.core.immutable_json import FrozenDict, FrozenList
    if isinstance(value, (FrozenDict, FrozenList)):
        return value
    if isinstance(value, dict):
        return {
            key: _without_layout_state(item)
            for key, item in value.items()
            if key != "splitter_sizes"
        }
    if isinstance(value, list):
        return [_without_layout_state(item) for item in value]
    return value


@dataclass(frozen=True, slots=True)
class WorkspaceSnapshot:
    """One immutable-by-convention workspace state."""

    datasets: tuple[Dataset, ...]
    active_module: ModuleType
    module_states: dict[str, dict[str, Any]]
    axis_settings: dict[str, Any]
    pxp_documents: dict[str, PxpDocument]
    pxp_view_states: dict[str, dict[str, Any]]
    digest: str

    @classmethod
    def capture(
        cls,
        state: ProjectState,
        module_states: dict[str, dict[str, Any]],
        *,
        digest: str | None = None,
    ) -> WorkspaceSnapshot:
        snapshot_digest = digest or _workspace_digest(
            state.datasets,
            state.active_module,
            module_states,
            state.axis_settings,
            state.pxp_documents,
            state.pxp_view_states,
            lambda values: hashlib.sha256(np.ascontiguousarray(values).tobytes()).digest(),
        )
        datasets = tuple(clone_dataset(dataset) for dataset in state.datasets)
        copied_modules = copy.deepcopy(module_states)
        copied_axes = copy.deepcopy(state.axis_settings)
        return cls(
            datasets=datasets,
            active_module=state.active_module,
            module_states=copied_modules,
            axis_settings=copied_axes,
            pxp_documents=dict(state.pxp_documents),
            pxp_view_states=copy.deepcopy(state.pxp_view_states),
            digest=snapshot_digest,
        )


def _workspace_digest(
    datasets: list[Dataset] | tuple[Dataset, ...],
    active_module: ModuleType,
    module_states: dict[str, dict[str, Any]],
    axis_settings: dict[str, Any],
    pxp_documents: dict[str, PxpDocument],
    pxp_view_states: dict[str, dict[str, Any]],
    array_digest: Callable[[np.ndarray[Any, Any]], bytes],
    source_digest: Callable[[bytes], bytes] = lambda value: hashlib.sha256(value).digest(),
) -> str:
    from materials_data_studio.core.immutable_json import fingerprint
    digest = hashlib.sha256()
    digest.update(active_module.value.encode())
    digest.update(
        json.dumps(
            {
                "module_states": fingerprint(module_states),
                "axis_settings": axis_settings,
                "pxp_documents": {key: value.sha256 for key, value in pxp_documents.items()},
                "pxp_view_states": {
                    source_id: {key: value for key, value in view.items() if key != "selected"}
                    for source_id, view in pxp_view_states.items()
                },
            },
            sort_keys=True,
            ensure_ascii=False,
            default=_json_default,
        ).encode()
    )
    for dataset in datasets:
        digest.update(
            json.dumps(
                fingerprint(dataset.to_manifest()),
                sort_keys=True,
                ensure_ascii=False,
                default=_json_default,
            ).encode()
        )
        for kind, arrays in (
            ("raw", dataset.raw_data),
            ("processed", dataset.processed_data),
        ):
            for name, values in sorted(arrays.items()):
                contiguous = np.ascontiguousarray(values)
                digest.update(kind.encode())
                digest.update(name.encode())
                digest.update(contiguous.dtype.str.encode())
                digest.update(repr(contiguous.shape).encode())
                digest.update(array_digest(contiguous))
        if dataset.source_bytes is not None:
            digest.update(source_digest(dataset.source_bytes))
    return digest.hexdigest()


class WorkspaceFingerprinter:
    """Hash immutable source arrays once while still checking derived arrays."""

    def __init__(self) -> None:
        self._immutable_arrays: dict[
            int, tuple[weakref.ReferenceType[np.ndarray[Any, Any]], bytes]
        ] = {}
        self._source_hashes: dict[tuple[int, int, int], bytes] = {}

    def digest(
        self,
        state: ProjectState,
        module_states: dict[str, dict[str, Any]],
    ) -> str:
        # Immutable original bytes are hashed once, not every idle checkpoint.
        result = _workspace_digest(
            state.datasets,
            state.active_module,
            _without_layout_state(module_states),
            state.axis_settings,
            state.pxp_documents,
            state.pxp_view_states,
            self._array_digest,
            self._source_digest,
        )
        return result

    def _source_digest(self, value: bytes) -> bytes:
        key = (id(value), len(value), hash(value))
        if key not in self._source_hashes:
            if len(self._source_hashes) >= 1024:
                self._source_hashes.clear()
            self._source_hashes[key] = hashlib.sha256(value).digest()
        return self._source_hashes[key]

    def _array_digest(self, values: np.ndarray[Any, Any]) -> bytes:
        if values.flags.writeable:
            return hashlib.sha256(values.tobytes()).digest()
        key = id(values)
        cached = self._immutable_arrays.get(key)
        if cached is not None and cached[0]() is values:
            return cached[1]
        result = hashlib.sha256(values.tobytes()).digest()
        self._immutable_arrays[key] = (
            weakref.ref(values, lambda _ref: self._immutable_arrays.pop(key, None)),
            result,
        )
        return result


def restore_snapshot(state: ProjectState, snapshot: WorkspaceSnapshot) -> None:
    """Replace serializable project content from a snapshot."""
    state.datasets = [clone_dataset(dataset) for dataset in snapshot.datasets]
    state.active_module = snapshot.active_module
    state.module_states = copy.deepcopy(snapshot.module_states)
    state.axis_settings = copy.deepcopy(snapshot.axis_settings)
    state.pxp_documents = dict(snapshot.pxp_documents)
    state.pxp_view_states = copy.deepcopy(snapshot.pxp_view_states)
