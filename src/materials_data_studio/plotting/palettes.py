"""Ordered color-gradient palettes for dataset comparison plots."""

from __future__ import annotations

import numpy as np
from matplotlib.colors import to_rgba

from materials_data_studio.core.models import Dataset

PALETTE_STOPS: dict[str, tuple[str, ...]] = {
    "Viridis": ("#440154", "#3B528B", "#21918C", "#5EC962", "#FDE725"),
    "Plasma": ("#0D0887", "#7E03A8", "#CC4778", "#F89540", "#F0F921"),
    "Ocean": ("#081D58", "#225EA8", "#1D91C0", "#41B6C4", "#C7E9B4"),
    "Blue–Red": ("#2166AC", "#67A9CF", "#F7F7F7", "#EF8A62", "#B2182B"),
    "Warm": ("#7F0000", "#D7301F", "#FC8D59", "#FEC44F", "#FFF7BC"),
}


def gradient_colors(stops: tuple[str, ...], count: int) -> list[str]:
    """Interpolate RGBA stops into exactly ``count`` ordered colors."""
    if count < 0:
        raise ValueError("Color count must not be negative.")
    if count == 0:
        return []
    if not stops:
        raise ValueError("At least one gradient stop is required.")
    positions = np.linspace(0.0, len(stops) - 1, count)
    result: list[str] = []
    colors = [tuple(round(channel * 255) for channel in to_rgba(value)) for value in stops]
    for position in positions:
        lower = min(int(position), len(colors) - 1)
        upper = min(lower + 1, len(colors) - 1)
        fraction = position - lower
        red, green, blue, alpha = (
            round(start * (1 - fraction) + end * fraction)
            for start, end in zip(colors[lower], colors[upper], strict=True)
        )
        result.append(f"#{red:02x}{green:02x}{blue:02x}" + (f"{alpha:02x}" if alpha != 255 else ""))
    return result


def apply_palette(datasets: list[Dataset], stops: tuple[str, ...]) -> None:
    for dataset, color in zip(datasets, gradient_colors(stops, len(datasets)), strict=True):
        dataset.plot_style.color = color
        dataset.plot_style.marker_edge_color = None
        for branch in ("zfc_style", "fc_style"):
            stored = dataset.metadata.get(branch)
            if isinstance(stored, dict):
                stored["color"] = color
                stored["marker_edge_color"] = None
