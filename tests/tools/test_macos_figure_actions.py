"""Unit tests for scientific typography, Style Kits, Figure Preflight, and Auto-Polish."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from materials_data_studio.macos_figure_actions import (
    STYLE_SCHEMA,
    apply_style,
    auto_polish,
    extract_style,
    format_scientific_label,
    graph_edit,
    load_style_file,
    preflight,
    preflight_fix,
    save_style_file,
)
from materials_data_studio.tools.graph_controller import GraphController
from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.pxp_model import (
    PxpAnnotationStyle,
    PxpAxis,
    PxpAxisStyle,
    PxpDocument,
    PxpGraph,
    PxpGraphStyle,
    PxpTrace,
    PxpWave,
)


def _make_wave(name: str, values: list[float]) -> PxpWave:
    arr = np.array(values, dtype=float)
    return PxpWave(
        id=name,
        name=name,
        igor_path=f"root:{name}",
        dtype=str(arr.dtype),
        shape=arr.shape,
        data=arr,
        dimension_scaling=(),
        dimension_units=(),
        data_units="",
        wave_note="",
    )


def _sample_controller() -> GraphController:
    x_wave = _make_wave("x_data", [0.0, 1.0, 2.0, 3.0, 4.0])
    y_wave = _make_wave("y_data", [0.1, 0.2, 0.3, 0.8, 1.0])
    graph = PxpGraph(
        name="Graph0",
        axes=(
            PxpAxis(name="bottom", label_raw="2theta (deg)", style=PxpAxisStyle(font_size=6.0)),
            PxpAxis(name="left", label_raw="chi^-1 (10^-3 cm^-1)", style=PxpAxisStyle(font_size=6.0)),
        ),
        traces=(
            PxpTrace(name="y_data", y_wave="root:y_data", x_wave="root:x_data", color_igor=(0, 0, 0), line_width=1.5),
            PxpTrace(name="y_data#1", y_wave="root:y_data", x_wave="root:x_data", color_igor=(0, 0, 0), line_width=1.5),
        ),
        legend_raw="\\s(y_data) Series A",
        legend_style=PxpAnnotationStyle(anchor="RT", frame=2, transparent=False),
        style=PxpGraphStyle(font_family="Helvetica", font_size=6.0),
    )
    source = PxpDocument(
        source_id="sample",
        basename="sample.pxp",
        sha256="0" * 64,
        size=0,
        igor_version="test",
        backend="test",
        backend_version="1.0",
        waves=(x_wave, y_wave),
        graphs=(graph,),
    )
    doc = EditableGraphDocument(source=source, current=GraphState(graphs=(graph,), waves=(x_wave, y_wave)))
    return GraphController(doc)


def test_format_scientific_label() -> None:
    assert format_scientific_label("2theta (deg)") == "2θ (deg)"
    assert format_scientific_label("Raman shift (cm^-1)") == "Raman shift (cm⁻¹)"
    assert format_scientific_label("chi^-1 (10^-3 emu^-1)") == "χ⁻¹ (10⁻³ emu⁻¹)"
    assert format_scientific_label("M (mu_B/f.u.)") == "M (μ_B/f.u.)"
    assert format_scientific_label("T = -5 +/- 1 K") == "T = −5 ± 1 K"
    # Preserve raw Igor escape codes untouched
    assert format_scientific_label("\\Z12\\F'Arial'2theta") == "\\Z12\\F'Arial'2theta"


def test_extract_apply_and_roundtrip_style_file(tmp_path: Path) -> None:
    editor = _sample_controller()
    graph = editor.document.graph("Graph0")
    style = extract_style(graph)
    assert style["schema"] == STYLE_SCHEMA
    assert style["fontFamily"] == "Helvetica"
    assert style["traces"][0]["color"] == "#000000"

    style["fontFamily"] = "Arial"
    style["fontSize"] = 11.0
    style["axis"]["tick"] = 2
    style["axis"]["mirror"] = 1
    style["traces"] = [{"color": "#1f77b4", "lineWidth": 2.0, "markerSize": 4.0, "mode": 0}]

    kit_path = tmp_path / "journal.mdsstyle"
    save_style_file(kit_path, "Journal Classic", style)
    loaded_name, loaded_style = load_style_file(kit_path)
    assert loaded_name == "Journal Classic"

    apply_style(editor, "Graph0", loaded_style, "Apply Style Kit")
    updated = editor.document.graph("Graph0")
    assert updated.style.font_family == "Arial"
    assert updated.style.font_size == 11.0
    assert updated.axes[0].style.tick == 2
    assert updated.axes[0].style.mirror == 1
    assert updated.traces[0].line_width == 2.0
    assert updated.traces[1].line_width == 2.0


def test_preflight_and_autofix() -> None:
    editor = _sample_controller()
    issues = preflight(editor.document.graph("Graph0"))
    by_id = {issue["id"]: issue for issue in issues}
    assert {"small_font", "ascii_notation", "duplicate_colors"} <= set(by_id)
    assert by_id["duplicate_colors"]["severity"] == "info"
    assert by_id["duplicate_colors"]["fixable"] is False

    preflight_fix(editor, "Graph0")
    fixed_graph = editor.document.graph("Graph0")
    assert fixed_graph.style.font_size == 9.0
    assert fixed_graph.axes[0].label_raw == "2θ (deg)"
    assert fixed_graph.axes[1].label_raw == "χ⁻¹ (10⁻³ cm⁻¹)"
    # Auto-Fix must preserve intentional trace colors instead of recoloring.
    assert fixed_graph.traces[0].color_igor == (0, 0, 0)
    assert fixed_graph.traces[1].color_igor == (0, 0, 0)
    remaining = [i for i in preflight(fixed_graph) if i["fixable"]]
    assert remaining == []


def test_preflight_ignores_monochrome_branches_without_legend() -> None:
    editor = _sample_controller()
    graph = editor.document.graph("Graph0")
    monochrome = PxpGraph(
        name=graph.name,
        axes=graph.axes,
        traces=graph.traces,
        legend_raw="",
        style=graph.style,
    )
    editor.edit_graph(monochrome, "Clear Legend")
    issues = preflight(editor.document.graph("Graph0"))
    assert "duplicate_colors" not in {issue["id"] for issue in issues}


def test_auto_polish_places_legend_in_sparse_quadrant() -> None:
    editor = _sample_controller()
    auto_polish(editor, "Graph0")
    polished = editor.document.graph("Graph0")
    assert polished.axes[0].label_raw == "2θ (deg)"
    assert polished.axes[0].style.tick == 2
    assert polished.axes[0].style.mirror == 1
    assert polished.axes[0].style.minor_enabled is True
    assert polished.legend_style.frame == 0
    assert polished.legend_style.transparent is True
    # Data lies along diagonal (LB and RT), so LT or RB has 0 points
    assert polished.legend_style.anchor in {"LT", "RB"}


def test_preflight_detects_and_fixes_legend_overlap() -> None:
    editor = _sample_controller()
    # In _sample_controller, points lie in LB and RT, and legend is at RT
    issues = preflight(editor.document.graph("Graph0"), editor.document)
    ids = {issue["id"] for issue in issues}
    assert "legend_overlap" in ids

    preflight_fix(editor, "Graph0")
    fixed = editor.document.graph("Graph0")
    assert fixed.legend_style.anchor in {"LT", "RB"}


def test_custom_palette_recolor() -> None:
    editor = _sample_controller()
    custom = {"Lab Accent": ["#112233", "#445566"]}
    graph_edit(
        editor,
        "Graph0",
        {"command": "recolor", "graph": "Graph0", "palette": "custom:Lab Accent"},
        custom_palettes=custom,
    )
    updated = editor.document.graph("Graph0")
    assert updated.traces[0].color_igor != updated.traces[1].color_igor
