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
    if kind == "mpms_zfc_fc":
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
