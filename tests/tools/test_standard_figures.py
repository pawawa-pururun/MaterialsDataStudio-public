"""The stock catalogue must work without any saved preferences or user figures."""
from __future__ import annotations

import numpy as np
import pytest

from materials_data_studio.macos_standard_figures import build, catalogue, inputs
from materials_data_studio.tools.graph_template_dialog import GraphTemplateDialog
from materials_data_studio.tools.graph_templates import TEMPLATE_NAMES, TemplateKind
from materials_data_studio.tools.graph_waves import empty_document, make_wave, put_waves


def test_stock_templates_are_available_on_first_launch(qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)
    assert dialog.preset.count() == 1
    assert [dialog.kind.itemData(i) for i in range(dialog.kind.count())] == [t["id"] for t in catalogue()]
    for kind in TEMPLATE_NAMES:
        dialog.kind.setCurrentIndex(dialog.kind.findData(kind))
        assert dialog.controls
        if kind == "xrd_parent":
            assert len(dialog.phase_rows) == 1


@pytest.mark.parametrize("kind", list(TEMPLATE_NAMES))
def test_native_standard_figure(kind: TemplateKind):
    doc = empty_document()
    data = {
        "field": [-1, 0, 1], "opposite": [1, 0, -1], "other": [3, 2, 1],
        "resistance": [2, 1, 3], "model": [1, 1, 2], "angle": [10, 20, 30],
        "phase_1_angle": [15, 25], "phase_1_intensity": [100, 50],
    }
    if kind in {"mpms_zfc_fc", "inverse_chi_raw"}:
        data["field"] = [100, 100, 100]
    if kind == "xrd_map":
        data.update(angle=[10, 20, 10, 20], condition=[1, 1, 2, 2], intensity=[1, 3, 4, 5])
    waves = [make_wave(slot.key, data.get(slot.key, [1, 2, 3])) for slot in inputs(kind) if slot.required]
    doc.current = put_waves(doc, waves)
    name, state = build(doc, {"name": kind, "mass": "10", "molar": "50",
                              "bindings": {w.name: w.igor_path for w in waves}})
    assert not doc.current.graphs
    doc.current = state
    assert doc.graph(name)
    for graph in state.graphs:
        assert all(trace.line_style == 0 for trace in graph.traces if trace.name != "background")
        assert all(guide.kind == "DrawLine" and guide.line_style == 3 and guide.layer == "UserBack" for guide in graph.drawings)
    if kind in {"bands", "xps"}:
        assert len(doc.graph(name).layout_items) == 2
    if kind == "bands":
        bands, dos = (doc.graph(item.graph) for item in doc.graph(name).layout_items)
        assert bands.style.width_points == 360 and dos.style.width_points == 120
        assert bands.axes[1].limits == dos.axes[1].limits and dos.axes[1].style.no_label == 2
        assert bands.traces[0].mode == 0
    if kind == "xps":
        main, residual = (doc.graph(item.graph) for item in doc.graph(name).layout_items)
        assert main.style.height_points == 280 and residual.style.height_points == 86
        assert main.axes[0].style.reverse and residual.drawings
        assert "Total model" in main.annotations[0].raw
        assert main.traces[0].mode == 3 and main.traces[1].mode == 0
        assert main.traces[1].line_width == 1.3
        assert residual.traces[0].line_width == 1.05
    if kind in {"mr", "hall", "mh"}:
        assert len(doc.graph(name).drawings) == 2
    if kind == "arrhenius":
        xwave = doc.graph(name).traces[0].x_wave
        assert xwave
        np.testing.assert_allclose(doc.render_source().wave(xwave).data, [1000, 500, 1000 / 3])
    if kind in {"xy", "mh", "hall", "mr", "vrh", "tauc", "arrhenius", "mobility", "nyquist"}:
        assert doc.graph(name).traces[0].color_igor == (0x1A1A,) * 3
        assert not doc.graph(name).annotations
    if kind == "sticks":
        bounds = doc.graph(name).axes[1].limits
        assert bounds and bounds[0] == 0
    expected = {
        "mr": [100, 0, 200], "hall": [-1, 0, 1], "nyquist": [-1, -2, -3],
        "tauc": [1, 16, 81], "tauc_indirect": [1, 2, 3], "inverse_chi": [1, 0.5, 1 / 3],
    }
    if kind in expected:
        np.testing.assert_allclose(doc.render_source().wave(doc.graph(name).traces[0].y_wave).data, expected[kind])


def test_native_reference_cif_and_low_field_inset(tmp_path):
    from materials_data_studio.core.packaging_smoke import _SMOKE_CIF

    path = tmp_path / "parent.cif"
    path.write_text(_SMOKE_CIF, encoding="utf-8")
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("angles", [10, 40, 80]), make_wave("counts", [5, 6, 7]),
                                  make_wave("field", [-10, -1, 0, 1, 10]), make_wave("m", [-2, -1, 0, 1, 2])])
    _, state = build(doc, {"name": "xrd_parent", "cif": str(path), "wavelength": "1.540598",
                           "bindings": {"angle": "angles", "scan_1": "counts"}})
    assert any(g.name == "reference_1" for g in state.graphs)
    name, state = build(doc, {"name": "mh", "bindings": {"field": "field", "moment": "m"}})
    assert any(g.host == name for g in state.graphs)


@pytest.mark.parametrize("kind", ["bands", "phonon", "raman", "xps"])
def test_optional_series_roles(kind: TemplateKind):
    doc = empty_document()
    waves = [make_wave(slot.key, [1, 2, 3]) for slot in inputs(kind)]
    doc.current = put_waves(doc, waves)
    _, doc.current = build(doc, {"name": kind, "palette": "nature_muted",
                                 "bindings": {w.name: w.igor_path for w in waves}})
    graph = doc.graph("main_plot")
    if kind in {"bands", "phonon"}:
        assert not graph.annotations
        assert all(t.color_igor == (0x1A1A,) * 3 for g in doc.current.graphs for t in g.traces)
    elif kind == "raman":
        assert graph.axes[1].style.no_label == 1 and "arb. units" in graph.axes[1].label_raw
    else:
        assert graph.traces[1].color_igor == (0xC8C8, 0x5555, 0x3D3D)
        assert [t.line_style for t in graph.traces] == [0, 0, 3, 0]


def test_native_multiple_cifs_and_xrd_stack_cifs(tmp_path):
    from materials_data_studio.core.packaging_smoke import _SMOKE_CIF

    main_cif = tmp_path / "main_phase.cif"
    secondary_cif = tmp_path / "impurity_phase.cif"
    main_cif.write_text(_SMOKE_CIF, encoding="utf-8")
    secondary_cif.write_text(_SMOKE_CIF, encoding="utf-8")
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("angles", [10, 40, 80]), make_wave("counts", [5, 6, 7])])
    for kind in ("xrd_parent", "xrd_stack"):
        _, state = build(
            doc,
            {
                "name": kind,
                "cifs": [str(main_cif), str(secondary_cif)],
                "wavelength": "1.5406 Å",
                "normalize": True,
                "bindings": {"angle": "angles", "scan_1": "counts"},
            },
        )
        ref_names = [g.name for g in state.graphs if g.name.startswith("reference_")]
        assert ref_names == ["reference_1", "reference_2"]


def test_native_duplicate_wave_names_and_normalize_across_units():
    from dataclasses import replace

    doc = empty_document()
    w1_x = replace(make_wave("root:ScanA:two_theta", [10, 20, 30]), data_units="deg.")
    w1_y = replace(make_wave("root:ScanA:intensity", [10, 50, 20]), data_units="counts")
    w2_x = replace(make_wave("root:ScanB:two_theta", [10, 20, 30]), data_units="deg")
    w2_y = replace(make_wave("root:ScanB:intensity", [2, 8, 4]), data_units="cps")
    doc.current = put_waves(doc, [w1_x, w1_y, w2_x, w2_y])
    name, state = build(
        doc,
        {
            "name": "xrd_stack",
            "normalize": True,
            "bindings": {
                "angle": "root:ScanA:two_theta",
                "scan_1": "root:ScanA:intensity",
                "angle_2": "root:ScanB:two_theta",
                "scan_2": "root:ScanB:intensity",
            },
        },
    )
    assert any(g.name == name for g in state.graphs)


def test_mr_full_loop_and_hall_field_jitter_and_kelvin_unit():
    from dataclasses import replace

    doc = empty_document()
    h_loop = np.concatenate([np.linspace(-5, 5, 21), np.linspace(5, -5, 21)])
    r_loop = 10.0 + 0.1 * h_loop**2
    doc.current = put_waves(
        doc,
        [
            replace(make_wave("h_loop", h_loop), data_units="T"),
            replace(make_wave("r_loop", r_loop), data_units="Ω"),
            replace(make_wave("hp", [0.0, 1.0001, 2.0002, 3.0]), data_units="T"),
            replace(make_wave("rp", [0.0, 1.0, 2.0, 3.0]), data_units="Ω"),
            replace(make_wave("hn", [0.0, -0.9999, -2.0001, -3.0]), data_units="T"),
            replace(make_wave("rn", [0.0, -1.0, -2.0, -3.0]), data_units="Ω"),
            replace(make_wave("t_kelvin", [2.0, 4.0, 6.0]), data_units="Kelvin"),
            replace(make_wave("cp_uj", [10.0, 20.0, 30.0]), data_units="uJ/K"),
        ],
    )
    mr_name, mr_state = build(doc, {"name": "mr", "bindings": {"field": "h_loop", "resistance": "r_loop"}})
    assert any(g.name == mr_name for g in mr_state.graphs)
    hall_name, hall_state = build(
        doc, {"name": "hall", "bindings": {"field": "hp", "raw": "rp", "opposite": "hn", "other": "rn"}}
    )
    assert any(g.name == hall_name for g in hall_state.graphs)
    cp_name, cp_state = build(
        doc, {"name": "ppms_cp", "mass": "10", "molar": "50", "bindings": {"temperature": "t_kelvin", "capacity": "cp_uj"}}
    )
    assert any(g.name == cp_name for g in cp_state.graphs)


@pytest.mark.parametrize("fields", [[0, 0, 0.002, 1], [-0.001, 0.001, 0.002, 1]])
def test_mr_uses_only_closest_zero_readings(fields):
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("h", fields), make_wave("r", [9, 11, 12, 15])])
    name, doc.current = build(doc, {"name": "mr", "bindings": {"field": "h", "resistance": "r"}})
    wave = doc.render_source().wave(doc.graph(name).traces[0].y_wave)
    assert wave is not None
    np.testing.assert_allclose(wave.data, [-10, 10, 20, 50])


def test_transport_rejects_excessive_field_offsets():
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("h", [0.01, 1]), make_wave("r", [10, 11]), make_wave("hn", [0, -1])])
    with pytest.raises(ValueError, match=r"R[(]0[)]"):
        build(doc, {"name": "mr", "bindings": {"field": "h", "resistance": "r"}})
    with pytest.raises(ValueError, match="row by row"):
        build(doc, {"name": "hall", "bindings": {"field": "h", "raw": "r", "opposite": "hn", "other": "r"}})


def test_native_input_preset_keeps_wave_paths_and_extra_series():
    from materials_data_studio.macos_standard_figures import input_recipe, saved_templates

    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("Signal", [3, 4, 5])])
    request = {"kind": "raman", "added": 33, "bindings": {"intensity35": "root:Signal"}}
    recipe = input_recipe(doc, request, {}, {})
    preset = saved_templates({"Many spectra": recipe})[0]["preset"]
    assert preset["added"] == 33
    assert preset["fields"]["intensity35"]["heading"] == "root:Signal"
    assert preset["fields"]["intensity35"]["file"] == -1


@pytest.mark.parametrize("kind", ["xrd_stack", "lines", "raman"])
def test_repeatable_series_beyond_old_limits(kind: TemplateKind):
    doc = empty_document()
    waves = [make_wave(slot.key, [10, 20, 30]) for slot in inputs(kind, 35) if not slot.key.startswith("angle_")]
    doc.current = put_waves(doc, waves)
    name, doc.current = build(doc, {"name": kind, "bindings": {w.name: w.igor_path for w in waves}})
    assert len(doc.graph(name).traces) == 35


def test_many_measurement_files_and_references(qtbot, tmp_path):
    scans = [tmp_path / f"sample{i}.xy" for i in range(12)]
    for scan in scans:
        scan.write_text("10 20\n40 40\n80 30\n")
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)
    dialog.kind.setCurrentIndex(dialog.kind.findData("xrd_stack"))
    dialog.load_files(scans)
    assert dialog.scan_count.value() == 12
    assert dialog.request().scan_labels == tuple(path.stem for path in scans)
    dialog.phase_count.setValue(7)
    assert len(dialog.phase_rows) == 7
    dialog.kind.setCurrentIndex(dialog.kind.findData("raman"))
    dialog.scan_count.setValue(35)
    assert "intensity35" in dialog.controls


def test_map_with_many_scans():
    doc = empty_document()
    waves = [make_wave("angle", [10, 20, 30]), make_wave("condition", list(range(12)))]
    waves.extend(make_wave(f"scan_{i}", [i, i + 1, i + 2]) for i in range(1, 13))
    doc.current = put_waves(doc, waves)
    name, doc.current = build(doc, {"name": "xrd_map", "mapScans": True, "units": {"condition": "K"},
                                    "bindings": {w.name: w.igor_path for w in waves}})
    assert doc.graph(name).images


@pytest.mark.parametrize("kind", ["lines", "scatter", "sticks"])
def test_native_and_qt_select_the_same_shared_x(qtbot, tmp_path, kind):
    from threading import Event

    from materials_data_studio.macos_standard_figures import column_details, file_columns

    path = tmp_path / "columns.csv"
    path.write_text("A,Temperature (K),B\n1,100,3\n2,200,4\n3,300,5\n4,400,6\n5,500,7\n6,600,8\n")
    staged = file_columns([str(path)], Event())
    details = column_details(staged)
    assert [item["suggestedRoles"] for item in details] == [["scan_1"], ["x"], ["scan_2"]]
    assert details[1]["detail"] == "K"
    assert [float(value) for value in details[1]["sampleValues"]] == [100, 200, 300, 400, 500]
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)
    dialog.kind.setCurrentIndex(dialog.kind.findData(kind))
    dialog.load_files([path])
    bindings = dialog.request().bindings
    for item in details:
        role = item["suggestedRoles"][0]
        assert bindings[role].column.index == staged[item["id"]].index


def test_ambiguous_temperature_columns_require_selection():
    from materials_data_studio.tools.graph_templates import InputColumn, series_columns

    wave = make_wave("values", [1, 2, 3])
    assert not series_columns([(1, InputColumn("A", "", wave)), (2, InputColumn("temperature", "K", wave)),
                               (3, InputColumn("Temperature", "K", wave))])


def test_stacked_file_hints_are_paired_past_eight_scans(tmp_path):
    from threading import Event

    from materials_data_studio.macos_standard_figures import column_details, file_columns

    paths = [tmp_path / f"scan{i}.csv" for i in range(12)]
    for path in paths:
        path.write_text("Intensity,angle\n10,20\n30,21\n20,22\n")
    details = column_details(file_columns([str(path) for path in paths], Event()))
    assert [item["suggestedRoles"] for item in details[:2]] == [["xrd:scan_1"], ["xrd:angle"]]
    assert [item["suggestedRoles"] for item in details[-2:]] == [["xrd:scan_12"], ["xrd:angle_12"]]


def test_template_preview_leaves_document_and_staged_files_untouched(qtbot, tmp_path, monkeypatch):
    import base64

    from materials_data_studio.macos_workspace import Workspace

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    workspace = Workspace()
    workspace.dispatch({"command": "graph"})
    workspace.dispatch({"command": "custom_palette_save", "name": "Pair", "colors": ["#112233", "#445566"]})
    path = tmp_path / "columns.csv"
    path.write_text("A,Temperature,B\n1,100,4\n2,200,3\n3,300,2\n")
    staged = workspace.dispatch({"command": "template_files", "paths": [str(path)]})
    bindings = {item["suggestedRoles"][0]: item["id"] for item in staged["fileColumns"]}
    request = dict(name="lines", bindings=bindings, palette="custom:Pair")
    for unknown in ("missing", "custom:missing"):
        with pytest.raises(ValueError, match="Unknown figure palette"):
            workspace.dispatch(dict(request, command="graph_template_standard", palette=unknown))
    preview = workspace.dispatch(dict(request, command="template_preview"))
    assert base64.b64decode(preview["templatePreview"]).startswith(b"\x89PNG")
    assert preview["previewUnchanged"] and not preview["items"] and not preview["canUndo"]
    result = workspace.dispatch(dict(request, command="graph_template_standard"))
    assert result["canUndo"] and len(result["traces"]) == 2
    assert workspace.editor is not None
    assert [t.color_igor for t in workspace.editor.document.graph(result["selected"]).traces] == [
        (0x1111, 0x2222, 0x3333), (0x4444, 0x5555, 0x6666),
    ]
    name = "Comparison"
    workspace.dispatch({"command": "graph_template_save", "name": name})
    saved = workspace.graph_template_list()[0]
    assert saved["id"] == name
    preview = workspace.dispatch({"command": "template_preview", "savedFigure": True, "name": name,
                                  "bindings": {slot["id"]: slot["id"] for slot in saved["inputs"]}})
    assert base64.b64decode(preview["templatePreview"]).startswith(b"\x89PNG")
    assert len(preview["items"]) == len(result["items"])
    assert not workspace.dispatch({"command": "undo"})["items"]


def test_stacked_peak_columns_persist_with_input_settings():
    from materials_data_studio.macos_standard_figures import input_recipe, saved_templates

    doc = empty_document()
    waves = [make_wave("angle", [10, 20, 30]), make_wave("scan", [1, 4, 2]),
             make_wave("bragg", [15, 25]), make_wave("relative", [100, 50])]
    doc.current = put_waves(doc, waves)
    bindings = {"angle": "root:angle", "scan_1": "root:scan",
                "phase_1_angle": "root:bragg", "phase_1_intensity": "root:relative"}
    recipe = input_recipe(doc, {"kind": "xrd_stack", "bindings": bindings}, {}, {})
    saved = saved_templates({"Stack": recipe})[0]
    assert {slot["id"] for slot in saved["inputs"]} == set(bindings)
    name, doc.current = build(doc, {"name": saved["kind"], "bindings": bindings})
    assert len(doc.graph(name).layout_items) == 2
    assert doc.current.layout[name]["shareAxes"] == "x"


def test_scatter_error_columns(qtbot, tmp_path):
    path = tmp_path / "scatter.csv"
    path.write_text("x,sigma_x,A,sigma_y_1,B,sigma_y_2\n1,.1,2,.2,3,.3\n2,.1,4,.2,5,.3\n")
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)
    dialog.kind.setCurrentIndex(dialog.kind.findData("scatter"))
    dialog.load_files([path])
    assert dialog.scan_count.value() == 2
    dialog.make_graph()
    assert dialog.result_edit, dialog.status.text()
    traces = dialog.result_edit[1].graphs[0].traces
    assert all(t.x_error_low and t.error_low and t.mode == 3 for t in traces)
    assert traces[0].error_low != traces[1].error_low


@pytest.mark.parametrize("count", [2, 17])
def test_native_multiple_bragg_tables(count):
    doc = empty_document()
    values = dict(angle=[10, 20, 30], observed=[1, 5, 2], calculated=[2, 4, 2])
    values.update({f"phase_{i}_angle": [11 + i / 3, 20 + i / 3] for i in range(1, count + 1)})
    waves = [make_wave(k, v) for k, v in values.items()]
    doc.current = put_waves(doc, waves)
    _, state = build(doc, {"name": "xrd_rietveld", "bindings": {w.name: w.igor_path for w in waves}})
    graph, = state.graphs
    assert len(graph.traces) == count + 3
    assert np.all(np.diff([trace.offset[1] for trace in graph.traces[2:]]) < 0)
    assert "Residual" in graph.annotations[0].raw


@pytest.mark.parametrize("chi0", ["", "0.01", "−0.01"])
def test_inverse_molar_susceptibility_from_raw_and_derived(chi0):
    doc = empty_document()
    chi = np.array([0.1, 0.2, 0.4])
    field = np.array([500., 1000., 1500.])
    moment = chi * field * (10 / 1000) / 500
    waves = [make_wave("Raw_temperature_k", [10, 20, 30]), make_wave("Raw_moment_emu", moment),
             make_wave("Raw_field_oe", field), make_wave("Derived_Chi_emu_mol_Oe", chi)]
    doc.current = put_waves(doc, waves)
    for kind, columns in [
        ("inverse_chi", {"chi": waves[3].igor_path}),
        ("inverse_chi_raw", {"moment": waves[1].igor_path, "field": waves[2].igor_path}),
    ]:
        name, doc.current = build(doc, {"name": kind, "mass": "10", "molar": "500", "chi0": chi0,
                                        "bindings": {"temperature": waves[0].igor_path, **columns}})
        y = doc.render_source().wave(doc.graph(name).traces[0].y_wave)
        np.testing.assert_allclose(y.data, 1 / (chi - float(chi0.replace("−", "-") or 0)))
        np.testing.assert_allclose(doc.render_source().wave(waves[3].igor_path).data, chi)


@pytest.mark.parametrize("column", ["Raw_moment_emu", "Raw_field_oe", "Derived_ChiInv_mol_Oe_emu"])
def test_inverse_chi_rejects_mislabeled_wave(column):
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("temperature", [10, 20]), make_wave(column, [0.1, 0.2])])
    with pytest.raises(ValueError, match="Derived_Chi"):
        build(doc, {"name": "inverse_chi", "units": {"chi": "emu/(Oe mol)"},
                    "bindings": {"temperature": "root:temperature", "chi": "root:" + column}})


@pytest.mark.parametrize("chi0", ["nan", "inf", "abc", "0.1"])
def test_invalid_chi0_or_singular_inverse(chi0):
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("temperature", [10, 20]), make_wave("chi", [0.1, 0.2])])
    with pytest.raises(ValueError, match="χ₀"):
        build(doc, {"name": "inverse_chi", "chi0": chi0,
                    "bindings": {"temperature": "root:temperature", "chi": "root:chi"}})
