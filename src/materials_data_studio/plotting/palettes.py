"""Shared series, role and gradient colors for graph templates and analysis views."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
from matplotlib.colors import to_rgba

from materials_data_studio.core.models import Dataset

PaletteId = Literal[
    "journal_classic", "nature_muted", "cvd_safe", "monochrome_accent",
    "high_contrast_slide", "thermal_blue_red", "sequential_ink",
]


@dataclass(frozen=True, slots=True)
class FigurePalette:
    label: str
    series: tuple[str, ...]
    single: str = "#1A1A1A"
    observed: str = "#2B2B2B"
    fit: str = "#C43E2F"
    background: str = "#6E7781"
    residual: str = "#4A5568"
    guide: str = "#9AA3AD"
    ordered: bool = False


FIGURE_PALETTES: dict[str, FigurePalette] = {
    "journal_classic": FigurePalette(
        "Journal Classic", ("#1A1A1A", "#1F5A99", "#C43E2F", "#1B7A5C", "#7A428A", "#B87D14")),
    "nature_muted": FigurePalette(
        "Nature Muted", ("#264653", "#C8553D", "#2A9D8F", "#D4A03D", "#6D597A", "#577590"),
        observed="#333F4F", fit="#C8553D", background="#7A848E", residual="#4C566A", guide="#9EA7B0"),
    "cvd_safe": FigurePalette(
        "CVD Safe (Okabe-Ito)", ("#1A1A1A", "#0072B2", "#D55E00", "#009E73", "#AA3377", "#CC8800"),
        fit="#D55E00"),
    "monochrome_accent": FigurePalette(
        "Monochrome + Accent", ("#1A1A1A", "#C43E2F", "#59626B", "#8C959F", "#1F5A99", "#B4BCC4"),
        background="#7A828A", residual="#59626B", guide="#A0A8B0"),
    "high_contrast_slide": FigurePalette(
        "High Contrast (Slide)", ("#111111", "#3366BB", "#DD4433", "#118855", "#993377", "#CC8800"),
        single="#111111", observed="#222222", fit="#DD4433", background="#666666", residual="#444444", guide="#999999"),
    "thermal_blue_red": FigurePalette(
        "Thermal (Blue–Red)", ("#1D3557", "#3A6EA5", "#6C757D", "#D46A3A", "#B22222"),
        fit="#B22222", background="#6C757D", ordered=True),
    "sequential_ink": FigurePalette(
        "Sequential Ink", ("#1B263B", "#274C77", "#3D73A8", "#6096BA", "#8AB4D0"),
        observed="#1B263B", fit="#274C77", background="#7A828A", ordered=True),
}
CLASSIC = FIGURE_PALETTES["journal_classic"]
PALETTE_IDS = {p.label: key for key, p in FIGURE_PALETTES.items()}


def series_colors(palette_id: str, count: int) -> list[str]:
    palette = FIGURE_PALETTES[palette_id]
    if count < 0:
        raise ValueError("Color count must not be negative.")
    if count == 1:
        return [palette.single]
    if palette.ordered:
        return gradient_colors(palette.series, count)
    return [palette.series[i % len(palette.series)] for i in range(count)]


PALETTE_STOPS: dict[str, tuple[str, ...]] = {
    **{p.label: p.series for p in FIGURE_PALETTES.values()},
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


def comparison_colors(source: str | tuple[str, ...], count: int, *, reverse: bool = False) -> list[str]:
    if isinstance(source, str) and source in PALETTE_IDS:
        colors = series_colors(PALETTE_IDS[source], count)
    else:
        stops = PALETTE_STOPS[source] if isinstance(source, str) else source
        colors = gradient_colors(stops, count)
    return colors[::-1] if reverse else colors


def apply_palette(datasets: list[Dataset], stops: str | tuple[str, ...], *, reverse: bool = False) -> None:
    colors = comparison_colors(stops, len(datasets), reverse=reverse)
    for dataset, color in zip(datasets, colors, strict=True):
        dataset.plot_style.color = color
        dataset.plot_style.marker_edge_color = None
        for branch in ("zfc_style", "fc_style"):
            stored = dataset.metadata.get(branch)
            if isinstance(stored, dict):
                stored["color"] = color
                stored["marker_edge_color"] = None
