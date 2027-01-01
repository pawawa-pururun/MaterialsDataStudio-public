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
        dimension_scaling=((0.0, 1.0),),
        dimension_units=("",),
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


def _layout_controller() -> GraphController:
    from materials_data_studio.tools.pxp_model import PxpAnnotation, PxpLayoutItem

    x = np.linspace(10.0, 80.0, 15)
    y_exp = np.linspace(0.0, 100.0, 15)
    y_sim = np.linspace(0.0, 50.0, 15)
    exp_graph = PxpGraph(
        name="xrd_stack",
        axes=(
            PxpAxis(name="bottom", label_raw="2\theta (deg)", limits=(10.0, 80.0)),
            PxpAxis(name="left", label_raw="Intensity", limits=(0.0, 100.0)),
        ),
        traces=(PxpTrace(name="exp_trace", y_wave="root:y_exp", x_wave="root:x", axis="left", color_igor=(0, 0, 0)),),
        style=PxpGraphStyle(width_points=240.0, height_points=140.0),
    )
    sim_graph = PxpGraph(
        name="reference_1",
        axes=(
            PxpAxis(name="bottom", label_raw="", limits=(10.0, 80.0)),
            PxpAxis(name="left", label_raw="", limits=(0.0, 50.0)),
        ),
        traces=(PxpTrace(name="sim_trace", y_wave="root:y_sim", x_wave="root:x", axis="left", color_igor=(65535, 0, 0)),),
        annotations=(PxpAnnotation(name="phase_label", raw="ParentPhase · sim.", kind="TextBox"),),
        style=PxpGraphStyle(width_points=240.0, height_points=60.0),
    )
    layout = PxpGraph(
        name="xrd_parent",
        window_kind="Layout",
        layout_items=(
            PxpLayoutItem(graph="xrd_stack", rect=(0.0, 0.0, 240.0, 140.0)),
            PxpLayoutItem(graph="reference_1", rect=(0.0, 140.0, 240.0, 200.0)),
        ),
        style=PxpGraphStyle(width_points=240.0, height_points=200.0),
    )
    waves = (
        _make_wave("x", x.tolist()),
        _make_wave("y_exp", y_exp.tolist()),
        _make_wave("y_sim", y_sim.tolist()),
    )
    graphs = (exp_graph, sim_graph, layout)
    source = PxpDocument(
        source_id="layout_sample",
        basename="layout_sample.pxp",
        sha256="0" * 64,
        size=0,
        igor_version="test",
        backend="test",
        backend_version="1.0",
        waves=waves,
        graphs=graphs,
    )
    doc = EditableGraphDocument(source=source, current=GraphState(graphs=graphs, waves=waves))
    return GraphController(doc)


def test_layout_sibling_names_and_zoom_sync() -> None:
    from materials_data_studio.macos_figure_actions import layout_sibling_names

    editor = _layout_controller()
    assert layout_sibling_names(editor.document, "xrd_parent") == ["xrd_stack", "reference_1"]
    assert layout_sibling_names(editor.document, "xrd_stack") == ["xrd_stack", "reference_1"]
    assert layout_sibling_names(editor.document, "reference_1") == ["xrd_stack", "reference_1"]

    graph_edit(
        editor,
        "xrd_stack",
        {"command": "graph_zoom", "graph": "xrd_stack", "bounds": {"bottom": [20.0, 50.0], "left": [0.0, 80.0]}},
    )
    exp_bottom = next(a for a in editor.document.graph("xrd_stack").axes if a.name == "bottom")
    sim_bottom = next(a for a in editor.document.graph("reference_1").axes if a.name == "bottom")
    assert exp_bottom.limits == (20.0, 50.0)
    assert sim_bottom.limits == (20.0, 50.0)

    editor.history.undo()
    assert next(a for a in editor.document.graph("xrd_stack").axes if a.name == "bottom").limits == (10.0, 80.0)
    assert next(a for a in editor.document.graph("reference_1").axes if a.name == "bottom").limits == (10.0, 80.0)


def test_layout_recolor_updates_all_child_panels() -> None:
    editor = _layout_controller()
    graph_edit(
        editor,
        "xrd_parent",
        {"command": "recolor", "graph": "xrd_parent", "palette": "custom:Two"},
        custom_palettes={"Two": ["#112233", "#445566"]},
    )
    c1 = editor.document.graph("xrd_stack").traces[0].color_igor
    c2 = editor.document.graph("reference_1").traces[0].color_igor
    assert c1 != c2
    assert c1 != (0, 0, 0)


def test_workspace_layout_axis_sync_annotation_edit_and_trace_edit() -> None:
    from materials_data_studio.macos_workspace import Workspace

    editor = _layout_controller()
    ws = Workspace()
    ws.kind = "graph"
    ws.editor = editor
    ws.selection = "xrd_parent"

    # 1. Edit X-axis from Layout view syncs both child panels
    ws.graph_axis({"axis": "bottom", "label": "2θ (deg)", "limits": [15.0, 65.0], "syncLayoutX": True})
    assert next(a for a in editor.document.graph("xrd_stack").axes if a.name == "bottom").limits == (15.0, 65.0)
    assert next(a for a in editor.document.graph("reference_1").axes if a.name == "bottom").limits == (15.0, 65.0)

    # 2. Edit X-axis from child panel with syncLayoutX=False only updates that panel
    ws.selection = "xrd_stack"
    ws.graph_axis({"axis": "bottom", "label": "2θ (deg)", "limits": [25.0, 45.0], "syncLayoutX": False})
    assert next(a for a in editor.document.graph("xrd_stack").axes if a.name == "bottom").limits == (25.0, 45.0)
    assert next(a for a in editor.document.graph("reference_1").axes if a.name == "bottom").limits == (15.0, 65.0)

    # 3. Edit child annotation (phase_label) from Layout view and undo
    ws.selection = "xrd_parent"
    ws.graph_annotation_edit({"graph": "reference_1", "name": "phase_label", "text": "Reference A · sim."})
    assert editor.document.graph("reference_1").annotations[0].raw == "Reference A · sim."
    editor.history.undo()
    assert editor.document.graph("reference_1").annotations[0].raw == "ParentPhase · sim."


def test_full_style_kit_roundtrip_and_legacy_compatibility(tmp_path: Path) -> None:
    from dataclasses import replace

    editor = _sample_controller()
    target = editor.document.graph("Graph0")
    canvas = replace(target.style, width_points=320, height_points=210, plot_background=(65535, 62000, 60000),
                     margins=(("left", 32), ("bottom", 24)), dash_patterns=((3, (4.0, 2.0)),))
    trace = replace(target.traces[0], marker=8, line_style=3, line_join=1, line_cap=2,
                    marker_fill_igor=(50000, 0, 0), marker_stroke_igor=(0, 30000, 0),
                    marker_thickness=1.25, opaque=True, use_marker_stroke=True)
    style = extract_style(replace(target, style=canvas, traces=(trace,)))
    path = tmp_path / "paper.mdsstyle"
    save_style_file(path, "Paper", style)
    _, loaded = load_style_file(path)
    apply_style(editor, target.name, loaded)
    result = editor.document.graph(target.name)
    assert result.style.margins == canvas.margins and result.style.plot_background == canvas.plot_background
    assert result.style.dash_patterns == canvas.dash_patterns
    assert (result.style.width_points, result.style.height_points) == (320, 210)
    assert result.traces[0] == trace
    assert result.traces[1].marker == trace.marker and result.traces[1].name == target.traces[1].name
    apply_style(editor, target.name, {"traces": [{"lineWidth": 2.5}]})
    legacy = editor.document.graph(target.name)
    assert legacy.traces[0].line_width == 2.5 and legacy.traces[0].line_style == 3
    assert legacy.style.margins == canvas.margins


def test_native_advanced_fit_preview_and_commit() -> None:
    from materials_data_studio.macos_graph_analysis import prepare_analysis

    editor = _sample_controller()
    doc = editor.document
    original = doc.current
    change = prepare_analysis(doc, "Graph0", {
        "operation": "fit", "trace": "y_data", "model": "line",
        "initial": ["0.2", "0.1"], "held": [0], "mask": "root:x_data",
        "limits": ["0", "4"], "extent": ["-1", "5"], "report": True,
    })
    assert doc.current is original
    assert change.preview["coefficients"][0] == 0.2
    assert change.preview["residualX"] == [1.0, 2.0, 3.0, 4.0]
    assert len(change.preview["residualY"]) == 4
    editor.commit(original, change.state, change.title)
    assert len(doc.graph("Graph0").traces) == 3
    assert len(doc.graph("Graph0").annotations) == 1
    editor.history.undo()
    assert len(doc.graph("Graph0").traces) == 2


def test_native_analysis_forms_preview_working_copy() -> None:
    from materials_data_studio.macos_graph_analysis import prepare_analysis

    editor = _sample_controller()
    doc = editor.document
    original = doc.current
    for operation in ("ttest", "interpolate", "summary", "smooth"):
        change = prepare_analysis(doc, "", {
            "operation": operation, "inputs": ["root:y_data"],
            "destination": "W_preview", "count": 3,
        })
        assert doc.current is original
        assert "root:" in change.preview["summary"]
        assert change.state.environment["command_recipe"][-1]["source"] == change.preview["command"]
        assert change.state != original
    np.testing.assert_array_equal(doc.render_source().waves[1].data, [0.1, 0.2, 0.3, 0.8, 1.0])


def test_native_analysis_rejects_overwrite_and_bad_mask() -> None:
    import pytest

    from materials_data_studio.macos_graph_analysis import prepare_analysis

    doc = _sample_controller().document
    with pytest.raises(ValueError, match="already exists"):
        prepare_analysis(doc, "", {"operation": "summary", "inputs": ["root:x_data"], "destination": "y_data"})
    with pytest.raises(ValueError, match="mask"):
        prepare_analysis(doc, "Graph0", {"operation": "fit", "trace": "y_data", "model": "line", "mask": "missing"})


def test_panel_grid_preserves_blank_slots_and_y_sharing() -> None:
    from materials_data_studio.macos_figure_actions import panel_grid, panel_settings, update_axes

    editor = _layout_controller()
    names = ["reference_1", "", "xrd_stack", "reference_1", "xrd_stack", "reference_1"]
    doc, page = panel_grid(editor.document, names, 3, updating="xrd_parent", sharing="y")
    assert panel_settings(doc, doc.graph(page)) == {"names": names, "columns": 3, "sharing": "y"}
    assert len(doc.graph(page).layout_items) == 5
    editor.commit(editor.document.current, doc.current, "Arrange Panels")
    update_axes(editor, "xrd_stack", {"bottom": (30, 40), "left": (10, 20)})
    sibling = {a.name: a.limits for a in editor.document.graph("reference_1").axes}
    assert sibling["bottom"] == (10, 80) and sibling["left"] == (10, 20)
    update_axes(editor, "xrd_stack", {"left": (3, 4)}, sync=False)
    assert next(a.limits for a in editor.document.graph("reference_1").axes if a.name == "left") == (10, 20)


def test_mac_derived_values_follow_explicit_time_column() -> None:
    import pytest

    from materials_data_studio.macos_graph_analysis import prepare_analysis

    doc = _sample_controller().document
    y = _make_wave("y_data", [0., 4., 8.])
    doc.current.waves = (_make_wave("x_data", [0., 2., 4.]), y)
    for operation, expected in (("differentiate", [2., 2., 2.]), ("integrate", [0., 4., 16.])):
        change = prepare_analysis(doc, "Graph0", {
            "operation": operation, "inputs": ["root:y_data"], "destination": "derived",
        })
        assert change.state.waves is not None
        output = next(w for w in change.state.waves if w.igor_path == "root:derived")
        np.testing.assert_allclose(output.data, expected)
        assert output.dimension_scaling == ((0., 2.),)
        assert doc.render_source().wave("root:derived") is None
    change = prepare_analysis(doc, "", {"operation": "differentiate", "inputs": ["root:y_data"],
                                        "axisWave": "root:x_data", "destination": "slope"})
    assert change.state.waves is not None
    slope = next(w for w in change.state.waves if w.igor_path == "root:slope")
    np.testing.assert_allclose(slope.data, [2., 2., 2.])
    doc.current.waves = (_make_wave("x_data", [0., 2., 5.]), y)
    with pytest.raises(ValueError, match="uniform"):
        prepare_analysis(doc, "Graph0", {"operation": "fft", "inputs": ["root:y_data"], "destination": "freq"})


def test_template_unit_conversion_is_numeric_and_dimension_checked() -> None:
    from threading import Event

    import pytest

    from materials_data_studio.macos_standard_figures import bind_column
    from materials_data_studio.tools.graph_templates import InputColumn

    wave = _make_wave("signal", [250., 500.])
    column = InputColumn("Signal", "mV", wave)
    request = {"units": {"y": "V"}, "convertUnits": True}
    values, note = bind_column(request, "y", column, "").read("y", allow_gaps=False, cancelled=Event())
    np.testing.assert_allclose(values, [.25, .5])
    assert note["unit"] == "V"
    with pytest.raises(ValueError, match="cannot convert"):
        bind_column(request, "y", InputColumn("Signal", "K", wave), "")


def test_mac_multipage_export_keeps_document_unchanged(tmp_path: Path) -> None:
    from materials_data_studio.macos_graph_io import panel_pdf

    doc = _sample_controller().document
    before = doc.current
    path = tmp_path / "panels.pdf"
    panel_pdf(path, doc, {"panels": ["Graph0"] * 3, "rowsPerPage": 1, "columns": 2})
    assert path.read_bytes().count(b"/Type /Page ") == 2
    assert doc.current is before


def test_native_engine_options_presets_are_numeric_and_path_free():
    import pytest

    from materials_data_studio.macos_engine_options import controls, parse_options
    from materials_data_studio.modules.xrd.gsas import defaults

    for engine in ("FullProf", "GSAS-II"):
        original = dict(defaults(), backend=engine, python="/ignored", phase_seeds=[{}])
        state = controls(original)
        assert state is not None
        assert "python" not in state["fields"] and "phase_seeds" not in state["fields"]
        parsed = parse_options(original, state)
        assert parsed.get("backend", "GSAS-II") == engine and "python" not in parsed
        assert parsed["phase_seeds"] == [{}] and parsed["refine"] == ["Cell"]
        state["fields"]["Size"] = "12"
        assert "phase_seeds" not in parse_options(original, state)
        for key, invalid in [("Radius", "0"), ("W", "nan"), ("peaks", "1 2 3"), ("Size axis", "0 0 0")]:
            with pytest.raises(ValueError):
                parse_options(original, dict(state, fields={**state["fields"], key: invalid}))


def test_native_template_affine_and_compound_units():
    import pytest

    from materials_data_studio.macos_standard_figures import conversion

    assert conversion("°C", "K") == (1., 273.15)
    assert conversion("K", "°C") == (1., -273.15)
    assert conversion("µΩ cm", "Ω m") == pytest.approx((1e-8, 0.))
    assert conversion("kbar", "MPa") == (100., 0.)
    assert conversion("µJ/K", "mJ/K") == pytest.approx((.001, 0.))
    with pytest.raises(ValueError):
        conversion("J/K", "J/mol/K")


def test_graph_sidebar_duplicates_independent_panels_and_protects_references():
    import pytest

    from materials_data_studio.macos_figure_actions import delete_graph, duplicate_graph

    editor = _layout_controller()
    doc = editor.document
    doc.current.layout["xrd_stack"] = {"view": {"traces": {"exp_trace": {"visible": True}}}}
    name = duplicate_graph(editor, "xrd_parent")
    assert [item.graph for item in doc.graph(name).layout_items] == ["xrd_stack_copy", "reference_1_copy"]
    assert doc.graph("xrd_stack_copy").traces == doc.graph("xrd_stack").traces
    assert doc.current.layout["xrd_stack_copy"] == doc.current.layout["xrd_stack"]
    assert doc.current.layout["xrd_stack_copy"]["view"] is not doc.current.layout["xrd_stack"]["view"]
    with pytest.raises(ValueError, match="xrd_parent_copy"):
        delete_graph(editor, "xrd_stack_copy")
    editor.history.undo()
    assert doc.current.graphs == doc.source.graphs
    editor.history.redo()
    delete_graph(editor, name)
    delete_graph(editor, "xrd_stack_copy")
    assert "xrd_stack_copy" not in doc.current.layout
    assert doc.graph("xrd_parent").layout_items[0].graph == "xrd_stack"
