"""Normal Graph Editor actions create editable figures from files or working waves."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog

from materials_data_studio.tools.graph_template_dialog import GraphTemplateDialog
from materials_data_studio.tools.graph_waves import empty_document, make_wave, put_waves
from materials_data_studio.tools.graph_window import GraphEditorWindow


def test_graph_editor_template_loads_two_scans_and_undoes_one_edit(qtbot, monkeypatch, tmp_path: Path):
    first, second = tmp_path / "scan_a.csv", tmp_path / "scan_b.csv"
    first.write_bytes(b"2theta (deg),Intensity (count)\r\n10,10\r\n20,50\r\n30,20\r\n")
    second.write_bytes(b"Intensity (count),2theta (deg)\n20,10\n90,20\n40,30\n")
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_a, **_k: ([str(first), str(second)], ""))
    window = GraphEditorWindow()
    qtbot.addWidget(window)
    window._discard_approved = True
    window.show()

    def complete() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, GraphTemplateDialog)
        try:
            dialog.add_files.click()
            dialog.kind.setCurrentIndex(dialog.kind.findData("xrd_stack"))
            assert dialog.scan_count.value() == 2
            assert dialog.preview.rowCount() == 3
            dialog.create_button.click()
            assert dialog.result_edit is not None, dialog.status.text()
        finally:
            if dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(0, complete)
    window.template_action.trigger()
    assert window.editor is not None
    graph = window.graph()
    assert graph is not None and len(graph.traces) == 2
    source = window.editor.document.render_source()
    trace = graph.traces[1]
    assert trace.x_wave is not None
    x, y = source.wave(trace.x_wave), source.wave(trace.y_wave)
    assert x is not None and y is not None
    np.testing.assert_array_equal(x.data, [10, 20, 30])
    np.testing.assert_array_equal(y.data, [20, 90, 40])
    assert window.editor.history.count() == 1
    window.undo_action.trigger()
    assert not window.editor.document.current.graphs
    assert not window.editor.document.render_source().waves
    window.redo_action.trigger()
    assert window.graph() is not None


def test_template_uses_existing_waves_and_keeps_them_after_undo(qtbot, tmp_path: Path):
    window = GraphEditorWindow()
    qtbot.addWidget(window)
    window._discard_approved = True
    document = empty_document()
    x, y = make_wave("time", [1, 2, 3]), make_wave("signal", [10, 20, 30])
    document.current = put_waves(document, [x, y])
    window.bind_graph_document(document)
    window.show()

    def complete() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, GraphTemplateDialog)
        try:
            assert not dialog.tables
            dialog.controls["y"].rows.setText("2:9")
            dialog.create_button.click()
            assert dialog.result_edit is None and "row range" in dialog.status.text()
            assert not document.current.graphs
            dialog.controls["y"].rows.clear()
            dialog.create_button.click()
            assert dialog.result_edit is not None, dialog.status.text()
        finally:
            if dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(0, complete)
    window.template_action.trigger()
    assert window.editor is not None and window.graph() is not None
    assert document.render_source().wave("root:time") is x
    window.undo_action.trigger()
    assert not document.current.graphs and document.render_source().waves == (x, y)

    path = tmp_path / "measurement.dat"
    path.write_bytes(b"[Header]\nINFO,TEST\n[Data]\nTime (s),Signal (V)\n1,50\n2,60\n3,70\n")

    def import_new_measurement() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, GraphTemplateDialog)
        try:
            dialog.load_files([path])
            assert dialog.controls["y"].unit.text() == "V"
            dialog.create_button.click()
            assert dialog.result_edit is not None, dialog.status.text()
        finally:
            if dialog.isVisible():
                dialog.reject()

    QTimer.singleShot(0, import_new_measurement)
    window.template_action.trigger()
    graph = window.graph()
    assert graph is not None
    result = document.render_source().wave(graph.traces[0].y_wave)
    assert result is not None
    np.testing.assert_array_equal(result.data, [50, 60, 70])


def test_user_style_template_round_trip(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from materials_data_studio.core.settings import create_settings
    from materials_data_studio.tools.graph_style_templates import KEY, manage_style
    from materials_data_studio.tools.pxp_model import PxpAxis, PxpGraph, PxpTrace

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    window = GraphEditorWindow()
    qtbot.addWidget(window)
    window._discard_approved = True
    document = empty_document()
    document.current = put_waves(document, [make_wave("signal", [1, 2, 3])])
    graph = PxpGraph("Sample", (PxpTrace("signal", "root:signal", color_igor=(500, 0, 0)),),
                     (PxpAxis("left", "Signal", (0, 5)),))
    document.current.graphs = (graph,)
    window.bind_graph_document(document)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: (" 図１ ", True))
    monkeypatch.setattr(QInputDialog, "getItem", lambda *args: (args[3][0], True))
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Yes)
    manage_style(window, "save")
    assert "signal" not in str(create_settings().value(KEY))
    changed = replace(graph, traces=(replace(graph.traces[0], color_igor=None),),
                      axes=(PxpAxis("left", "New", (0, 10)),))
    window.editor.edit_graph(changed, "Edit")
    manage_style(window, "apply")
    assert window.graph() == replace(changed, traces=graph.traces)
    window.undo_action.trigger()
    assert window.graph() == changed
    manage_style(window, "save")
    manage_style(window, "delete")
    assert create_settings().value(KEY) == "{}"


def test_saved_series_template_matches_reordered_columns(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    from materials_data_studio.core.settings import create_settings
    from materials_data_studio.tools.graph_template_dialog import PRESETS

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Compare", True))
    first, second = tmp_path / "original.csv", tmp_path / "new.csv"
    first.write_text("time,A,B\n1,2,3\n2,4,5\n")
    second.write_text("B,time,A\n6,1,7\n8,2,9\n")
    for kind in ("lines", "scatter", "sticks"):
        dialog = GraphTemplateDialog(empty_document(), None)
        qtbot.addWidget(dialog)
        dialog.kind.setCurrentIndex(dialog.kind.findData(kind))
        dialog.load_files([first])
        assert dialog.scan_count.value() == 2
        dialog.controls["scan_1"].legend.setText("Alpha")
        if kind == "lines":
            dialog.palette_combo.setCurrentIndex(dialog.palette_combo.findData("nature_muted"))
            dialog.save_preset()
            assert first.name not in create_settings().value(PRESETS)
        dialog.make_graph()
        assert dialog.result_edit, dialog.status.text()
        assert len(dialog.result_edit[1].graphs[0].traces) == 2
    other = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(other)
    other.preset.setCurrentIndex(1)
    other.load_files([second])
    request = other.request()
    assert request.kind == "lines"
    assert request.palette == "nature_muted"
    assert request.scan_labels == ("Alpha", "B")
    assert [request.bindings[k].column.index for k in ("x", "scan_1", "scan_2")] == [1, 2, 0]
    other.make_graph()
    assert other.result_edit, other.status.text()


def test_stacked_scans_and_parent_cif_in_one_drop(qtbot, tmp_path):
    from materials_data_studio.core.packaging_smoke import _SMOKE_CIF

    scans = [tmp_path / f"sample{i}.xy" for i in (1, 2)]
    for scan in scans:
        scan.write_text("10 20\n40 40\n80 30\n")
    parent = tmp_path / "parent.cif"
    parent.write_text(_SMOKE_CIF)
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)
    dialog.kind.setCurrentIndex(dialog.kind.findData("xrd_stack"))
    dialog.load_files([*scans, parent])
    assert dialog.scan_count.value() == 2, dialog.status.text()
    assert dialog.phase_count.value() == 1
    dialog.phase_rows[0].wavelength.setText("1.540598")
    assert dialog.request().scan_labels == ("sample1", "sample2")
    dialog.make_graph()
    assert dialog.result_edit, dialog.status.text()
    assert any(graph.name == "reference_1" for graph in dialog.result_edit[1].graphs)


def test_saved_cif_template_prompts_for_new_measurement(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Parent", True))
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)
    dialog.kind.setCurrentIndex(dialog.kind.findData("xrd_stack"))
    dialog.load_files([tmp_path / "original.cif"])
    dialog.phase_rows[0].wavelength.setText("1.54")
    dialog.normalize.setChecked(True)
    dialog.save_preset()
    dialog.kind.setCurrentIndex(dialog.kind.findData("xy"))
    dialog.preset.setCurrentIndex(1)
    assert dialog.normalize.isChecked()
    assert dialog.phase_rows[0].expect_cif
    assert dialog.phase_rows[0].wavelength.text() == "1.54"
    assert dialog.phase_rows[0].cif is None
    dialog.load_files([tmp_path / "new.cif"])
    assert len(dialog.phase_rows) == 1
    assert dialog.phase_rows[0].cif == tmp_path / "new.cif"
    assert dialog.phase_rows[0].label.text() == "new"


def test_saved_mass_and_legacy_defaults(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QInputDialog

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **kw: ("Heat", True))
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)
    dialog.kind.setCurrentIndex(dialog.kind.findData("ppms_cp"))
    dialog.mass.setText("10")
    dialog.molar.setText("50")
    dialog.save_preset()
    dialog.mass.clear()
    dialog.molar.clear()
    dialog.load_preset(1)
    assert (dialog.mass.text(), dialog.molar.text()) == ("10", "50")
    for key in ("mass", "molar", "phase_labels", "phase_wavelengths"):
        dialog.saved["Heat"].pop(key)
    dialog.load_preset(1)
    assert not dialog.mass.text() and not dialog.molar.text()


def test_gallery_selects_template(qtbot, tmp_path, monkeypatch):
    from materials_data_studio.tools.graph_template_gallery import TemplateGallery
    from materials_data_studio.tools.graph_templates import TEMPLATE_NAMES

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    dialog = GraphTemplateDialog(empty_document(), None)
    qtbot.addWidget(dialog)

    def choose():
        gallery = QApplication.activeModalWidget()
        assert isinstance(gallery, TemplateGallery)
        try:
            assert gallery.grid.count() == len(TEMPLATE_NAMES)
            gallery.search.setText("xrd_map")
            assert gallery.grid.count() == 1
            gallery.star.click()
            gallery.search.clear()
            gallery.collection.setCurrentIndex(2)
            assert gallery.grid.count() == 1
            gallery.ok.click()
        finally:
            if gallery.isVisible():
                gallery.reject()

    QTimer.singleShot(50, choose)
    dialog.gallery_button.click()
    assert dialog.current_kind() == "xrd_map"
    assert not dialog.palette_combo.isEnabled()
    again = TemplateGallery(dialog, {}, "xy")
    again.collection.setCurrentIndex(1)
    assert again.choice == "xrd_map"
    assert "xrd_map" in again.favorites


def test_inverse_picker_ranks_compatible_waves_by_sample(qtbot):
    doc = empty_document()
    names = ["Raw_moment_emu", "Derived_ChiInv_mol_Oe_emu", "Raw_field_oe",
             "Derived_Chi_emu_mol_Oe", "Raw_temperature_k"]
    doc.current = put_waves(doc, [make_wave(f"root:{sample}:{name}", [1., 2.])
                                  for sample in ("A", "B") for name in names])
    dialog = GraphTemplateDialog(doc, None)
    qtbot.addWidget(dialog)
    for kind, roles in [("inverse_chi", {"chi": names[3]}),
                        ("inverse_chi_raw", {"moment": names[0], "field": names[2]})]:
        dialog.kind.setCurrentIndex(dialog.kind.findData(kind))
        temp = dialog.controls["temperature"].column
        assert temp.itemData(1).title == names[4]
        temp.setCurrentIndex(2)
        for key, title in roles.items():
            combo = dialog.controls[key].column
            assert combo.itemText(1).startswith("★")
            assert combo.itemData(1).source.igor_path == f"root:B:{title}"
            assert not combo.itemText(3).startswith("★")
            combo.setCurrentIndex(1)
        temp.setCurrentIndex(1)
        for key, title in roles.items():
            combo = dialog.controls[key].column
            assert combo.itemData(1).source.igor_path == f"root:A:{title}"
            assert combo.currentData().source.igor_path == f"root:B:{title}"
