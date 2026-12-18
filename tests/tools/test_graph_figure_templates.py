"""Round-trip user-designed figures without persisting source data."""
import json
from threading import Event

import numpy as np
import pytest
from PySide6.QtWidgets import QInputDialog

from materials_data_studio.core.settings import create_settings
from materials_data_studio.tools.graph_figure_templates import (
    PRESETS,
    capture_figure,
    create_figure,
    save_figure,
)
from materials_data_studio.tools.graph_template_dialog import GraphTemplateDialog
from materials_data_studio.tools.graph_templates import Binding, InputColumn
from materials_data_studio.tools.graph_waves import empty_document, make_wave, put_waves
from materials_data_studio.tools.graph_window import GraphEditorWindow
from materials_data_studio.tools.pxp_model import (
    PxpAnnotation,
    PxpAxis,
    PxpGraph,
    PxpImage,
    PxpLayoutItem,
    PxpTrace,
)


def test_custom_graph_from_new_file(qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("My comparison", True))
    window = GraphEditorWindow()
    qtbot.addWidget(window)
    window._discard_approved = True
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave(name, [394749, 2]) for name in ("time", "a", "b", "err", "unused")])
    graph = PxpGraph("Dual", (
        PxpTrace("one", "a", "time", error_low="err", error_high="err", line_width=3),
        PxpTrace("two", "b", "time", axis="right", mode=3)),
        (PxpAxis("left", "A"), PxpAxis("right", "B"), PxpAxis("bottom", "Time")),
        annotations=(PxpAnnotation("title", "Custom title"),))
    doc.current.graphs = (graph,)
    window.bind_graph_document(doc)
    save_figure(window)
    payload = str(create_settings().value(PRESETS))
    assert "394749" not in payload and "unused" not in payload
    dialog = GraphTemplateDialog(doc, window)
    qtbot.addWidget(dialog)
    dialog.preset.setCurrentIndex(dialog.preset.findData("My comparison"))
    assert len(dialog.controls) == 4
    path = tmp_path / "replacement.csv"
    path.write_text("b,err,time,a\n10,1,0,2\n20,1,1,4\n30,1,2,8\n")
    dialog.load_files([path])
    dialog.make_graph()
    assert dialog.result_edit, dialog.status.text()
    name, after = dialog.result_edit
    assert name != "Dual"
    before = doc.current
    window.editor.commit(before, after, "Create Graph from Template")
    result = doc.graph(name)
    assert result.annotations == graph.annotations and result.axes == graph.axes
    first, second = result.traces
    assert first.x_wave == second.x_wave and first.line_width == 3 and second.axis == "right"
    assert first.error_high == first.error_low
    np.testing.assert_array_equal(doc.render_source().wave(first.y_wave).data, [2, 4, 8])
    np.testing.assert_array_equal(doc.render_source().wave("a").data, [394749, 2])
    window.undo_action.trigger()
    assert doc.current == before


def test_layout_with_image_and_inset():
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("matrix", [[1, 2], [3, 4]])])
    panel = PxpGraph("Map", images=(PxpImage("matrix", color_table="viridis"),))
    inset = PxpGraph("Detail", images=panel.images, host="Map", host_rect=(0, 0, 0.3, 0.3))
    layout = PxpGraph("Sheet", layout_items=(PxpLayoutItem("Map", (0, 0, 1, 1)),), window_kind="Layout")
    doc.current.graphs = (panel, inset, layout)
    doc.current.layout["Map"] = {"colorbars": {"matrix": {"x": 0.4}}}
    figure = json.loads(json.dumps(capture_figure(doc, layout)))
    binding = Binding(InputColumn("new", "", make_wave("new", np.ones((3, 5)))), "1")
    name, after = create_figure(doc, figure, {"root:matrix": binding}, Event())
    new_layout, new_panel, new_inset = after.graphs[-3:]
    assert new_layout.name == name != layout.name
    assert new_layout.layout_items[0].graph == new_panel.name == new_inset.host != "Map"
    assert new_panel.images == new_inset.images
    ref = new_panel.images[0].wave
    assert after.layout[new_panel.name]["colorbars"][ref]["x"] == 0.4
    assert after.waves is not None
    assert after.waves[-1].shape == (3, 5)
    wrong = Binding(InputColumn("bad", "", make_wave("bad", [1, 2])), "1")
    with pytest.raises(ValueError, match="dimension"):
        create_figure(doc, figure, {"root:matrix": wrong}, Event())


def test_custom_assignment_saved_for_next_document(qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Mapped", True))
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("volts", [1, 2])])
    graph = PxpGraph("Voltage", (PxpTrace("v", "volts"),))
    doc.current.graphs = (graph,)
    recipe = {"figure": capture_figure(doc, graph), "fields": {}}
    create_settings().setValue(PRESETS, json.dumps({"Design": recipe}))
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)
    dialog.preset.setCurrentIndex(dialog.preset.findData("Design"))
    first = tmp_path / "first.csv"
    first.write_text("t,Voltage\n1,11\n2,12\n")
    dialog.load_files([first])
    row = dialog.controls["root:volts"]
    assert row.column.currentIndex() == 0
    row.column.setCurrentIndex(2)
    row.unit.setText("V")
    dialog.save_preset()
    new = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(new)
    new.preset.setCurrentIndex(new.preset.findData("Mapped"))
    second = tmp_path / "second.csv"
    second.write_text("Voltage,t\n21,1\n22,2\n")
    new.load_files([second])
    assert new.controls["root:volts"].column.currentIndex() == 1
    new.make_graph()
    assert new.result_edit, new.status.text()
    assert new.result_edit[1].waves is not None
    wave = new.result_edit[1].waves[0]
    assert wave.data_units == "V"
    np.testing.assert_array_equal(wave.data, [21, 22])
    new.kind.setCurrentIndex(new.kind.findData("scatter"))
    assert new.figure is None and "scan_1" in new.controls
