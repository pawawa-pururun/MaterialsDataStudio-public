"""Persistent, independently styled snapshots of calculated fit curves."""

from dataclasses import replace
from typing import Any

import numpy as np

from materials_data_studio.core.measurement_branches import root_dataset
from materials_data_studio.core.models import Dataset
from materials_data_studio.core.project_state import ProjectState


def save_fit_curve(
    state: ProjectState, source: Dataset, model: str, caption: str,
    arrays: dict[str, np.ndarray], metadata: dict[str, Any],
) -> Dataset:
    parent = root_dataset(state, source)
    subject = parent.display_name
    if parent is not source:
        subject = f"{subject} · {source.display_name}"
    name = f"{subject} — {caption}"
    names = {dataset.display_name for dataset in state.datasets}
    unique_name = name
    suffix = 2
    while unique_name in names:
        unique_name = f"{name} ({suffix})"
        suffix += 1
    dataset = Dataset(
        unique_name, source.module_type, arrays, source_hash=source.source_hash,
        metadata={**metadata, "fit_model": model, "fit_source": source.dataset_id},
        plot_style=replace(source.plot_style, line_width=1.5, line_style="--", marker="none", legend_text=""),
    )
    state.add_dataset(dataset)
    source.metadata.setdefault("saved_fit_models", {})[model] = dataset.dataset_id
    return dataset


def is_saved_fit(source: Dataset, model: str) -> bool:
    """Avoid drawing a second legacy overlay for a fit saved under Datasets."""
    return model in source.metadata.get("saved_fit_models", {})
