from __future__ import annotations

from materials_data_studio.plotting.palettes import PALETTE_STOPS, gradient_colors


def test_gradient_assigns_endpoints_in_dataset_order() -> None:
    colors = gradient_colors(("#000000", "#FFFFFF"), 5)
    assert colors == ["#000000", "#404040", "#808080", "#bfbfbf", "#ffffff"]


def test_gradient_handles_empty_and_single_dataset() -> None:
    assert gradient_colors(("#123456", "#FFFFFF"), 0) == []
    assert gradient_colors(("#123456", "#FFFFFF"), 1) == ["#123456"]


def test_background_specific_presets_are_not_exposed() -> None:
    assert not any(name.startswith(("Light —", "Dark —")) for name in PALETTE_STOPS)


def test_figure_palette_catalogue_and_order():
    from typing import get_args

    from materials_data_studio.plotting.palettes import (
        FIGURE_PALETTES,
        PaletteId,
        comparison_colors,
        series_colors,
    )

    assert len(FIGURE_PALETTES) == 7
    assert set(get_args(PaletteId)) == FIGURE_PALETTES.keys()
    for key, palette in FIGURE_PALETTES.items():
        assert series_colors(key, 0) == []
        assert series_colors(key, 1) == [palette.single]
        expected = series_colors(key, 8)
        assert comparison_colors(palette.label, 8, reverse=True) == expected[::-1]
        if palette.ordered:
            assert expected == gradient_colors(palette.series, 8)
        else:
            assert expected == list(palette.series) + list(palette.series[:2])
