from __future__ import annotations

import base64
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops

from materials_data_studio.core.session import load_session
from materials_data_studio.macos_workspace import Workspace
from materials_data_studio.modules.xrd.peak_fitting.export import export_fit_figure
from materials_data_studio.modules.xrd.peak_fitting.optimizer import fit_pattern
from materials_data_studio.modules.xrd.phase_detection import (
    DOUBLET,
    DetectionSettings,
    analyze_peaks,
)
from materials_data_studio.modules.xrd.phase_search import experimental_data
from materials_data_studio.plotting.matplotlib_backend import export_figure
from materials_data_studio.tools.graph_document import load_graph_document
from materials_data_studio.tools.graph_export import GraphicsSettings, save_graphics

DEMO = Path(__file__).resolve().parents[2] / "docs" / "demo_data"


def assert_same_pixels(actual: Path, expected: Path) -> None:
    with Image.open(actual) as first, Image.open(expected) as second:
        assert first.size == second.size
        assert ImageChops.difference(first.convert("RGB"), second.convert("RGB")).getbbox() is None


def test_analysis_workspace_saves_and_exports_same_figure(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    snapshot = workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    assert str(snapshot["series"][0]) == "xrd_observed"
    assert base64.b64decode(snapshot["preview"]).startswith(b"\x89PNG")
    identity = snapshot["items"][0]["id"]
    workspace.dispatch({"command": "dataset", "id": identity})
    workspace.dispatch({"command": "xrd_option", "id": "scale", "value": 2.0})
    analysis = workspace.analysis
    assert analysis is not None
    widget = analysis.active_widget()
    assert widget is not None
    spec = workspace.analysis_plot()
    assert spec is not None and spec.curves
    expected = tmp_path / "qt.png"
    actual = tmp_path / "swift.png"
    export_figure(expected, spec)
    workspace.dispatch({"command": "export", "path": str(actual)})
    assert_same_pixels(actual, expected)

    file = tmp_path / "測定 copy.mdss"
    workspace.dispatch({"command": "save", "path": str(file)})
    saved = load_session(file)
    assert saved.datasets[0].metadata["scale"] == 2.0
    assert len(saved.datasets[0].raw_data["x"]) == len(spec.curves[0].x)
    workspace.dispatch({"command": "open", "path": str(file)})
    assert workspace.analysis is not None and workspace.analysis.state.path == file


def test_native_phase_search_reuses_detection_and_persists_peaks(qapp, qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    monkeypatch.setattr("materials_data_studio.modules.xrd.phase_window.user_data_directory", lambda: tmp_path)
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    imported = workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    opened = workspace.dispatch({"command": "phase_open", "id": imported["items"][0]["id"]})
    assert base64.b64decode(opened["phase"]["preview"]).startswith(b"\x89PNG")
    adapter = workspace.phase
    assert adapter is not None
    window = adapter.window
    assert not window.isVisible() and not window.show_progress

    workspace.dispatch({"command": "phase_detect"})
    qtbot.waitUntil(lambda: not workspace.dispatch({"command": "phase_poll"})["phase"]["busy"], timeout=30_000)
    phase = workspace.dispatch({"command": "phase_poll"})["phase"]
    settings = DetectionSettings(**window.form.detection_values(), doublet=window.form.radiation.currentText() == DOUBLET)
    expected = analyze_peaks(*experimental_data(window.dataset(), window.form.settings().wavelength), settings)
    assert phase["canSearch"]
    assert [{key: value for key, value in peak.items() if key != "id"} for peak in phase["peaks"]] == expected["peaks"]
    assert phase["previewUnchanged"] and "preview" not in phase

    searches = []

    def search(peaks, query, settings, **sources):
        searches.append((peaks, query, settings, sources))
        return [], [], []

    monkeypatch.setattr(window.engine, "search", search)
    phase = workspace.dispatch({"command": "phase_peak", "row": 0, "included": False})["phase"]
    assert not phase["peaks"][0]["included"]
    workspace.dispatch({"command": "phase_choice", "key": "source", "value": "3"})
    workspace.dispatch({"command": "phase_search"})
    qtbot.waitUntil(lambda: not workspace.dispatch({"command": "phase_poll"})["phase"]["busy"], timeout=30_000)
    assert len(searches) == 1
    peaks, _, _, sources = searches[0]
    assert not peaks[0]["included"]
    assert sources["user"] and not sources["mp"] and not sources["cod"]

    assert workspace.dispatch({"command": "phase_close"})["preview"]
    path = tmp_path / "phase.mdss"
    workspace.dispatch({"command": "save", "path": str(path)})
    workspace.dispatch({"command": "open", "path": str(path)})
    saved = workspace.dispatch({"command": "phase_open"})["phase"]
    assert saved["peaks"] and not saved["peaks"][0]["included"]

def test_graph_transfer_fit_table_edit_and_export(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    state = workspace.dispatch({"command": "transfer"})
    editor = workspace.editor
    assert editor is not None and state["series"]
    graph = editor.document.graph(state["selected"])
    command = workspace.dispatch({"command": "graph_command", "source": "Make /D /N=5 SwiftWave"})
    assert any(wave["name"] == "SwiftWave" for wave in command["waves"])
    assert all(wave["name"] != "SwiftWave" for wave in workspace.dispatch({"command": "undo"})["waves"])
    axis = graph.axes[0]
    workspace.dispatch({"command": "axis", "axis": axis.name, "label": "New axis"})
    modified_axis = editor.document.graph(graph.name).axes[0]
    assert modified_axis == replace(axis, label_raw="New axis", limits=None)
    workspace.dispatch({"command": "undo"})
    assert editor.document.graph(graph.name) == graph
    workspace.dispatch({"command": "fit", "trace": graph.traces[0].name, "model": "line"})
    assert len(editor.document.graph(graph.name).traces) == len(graph.traces) + 1

    wave = editor.document.render_source().waves[0]
    page = workspace.dispatch({"command": "table", "value": wave.igor_path, "wave": True})["table"]
    previous = page["rows"][0][0]
    workspace.dispatch({"command": "cell", "row": 0, "column": 0, "value": "123"})
    assert editor.document.render_source().waves[0].data[0] == 123
    assert workspace.dispatch({"command": "undo"})["table"]["rows"][0][0] == previous

    saved = tmp_path / "graph.mdsg"
    workspace.dispatch({"command": "save", "path": str(saved)})
    loaded = load_graph_document(saved)
    assert loaded.graph(graph.name) == editor.document.graph(graph.name)
    workspace.dispatch({"command": "select", "value": graph.name})
    expected = tmp_path / "qt-graph.png"
    actual = tmp_path / "swift-graph.png"
    save_graphics(expected, loaded, graph.name, GraphicsSettings(format="png"))
    workspace.dispatch({"command": "export", "path": str(actual)})
    assert_same_pixels(actual, expected)


def test_native_peak_fitting_preserves_shared_result_and_figure(qapp, qtbot, tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    source = next(DEMO.glob("*.cif"))
    workspace.dispatch({"command": "import", "path": str(source), "options": {
        "minimum": 6, "maximum": 95, "wavelength": 1.540598, "radiation": "Custom", "broadened": True, "width": 0.12,
    }})
    initial = workspace.dispatch({"command": "peak_fit_open"})["fit"]
    assert initial["choices"]["phase"]["items"] and initial["parameters"]
    adapter = workspace.fit
    assert adapter is not None and not adapter.window.isVisible()
    workspace.dispatch({"command": "peak_fit_background"})
    qtbot.waitUntil(lambda: not workspace.dispatch({"command": "peak_fit_poll"})["fit"]["busy"], timeout=30_000)
    assert workspace.dispatch({"command": "peak_fit_poll"})["fit"]["backgroundReady"]
    workspace.dispatch({"command": "peak_fit_choose", "key": "intensity_mode", "value": "cif_ratio"})
    workspace.dispatch({"command": "peak_fit_settings", "numeric": {"le_bail_cycles": 2}})
    configuration = adapter.window._configuration()
    expected = fit_pattern(configuration)
    workspace.dispatch({"command": "peak_fit_run", "confirmed": True})
    qtbot.waitUntil(lambda: not workspace.dispatch({"command": "peak_fit_poll"})["fit"]["busy"], timeout=45_000)
    snapshot = workspace.dispatch({"command": "peak_fit_poll"})["fit"]
    assert snapshot["hasResult"]
    json.dumps(snapshot, allow_nan=False)
    fit = adapter.window._result
    assert fit is not None and fit.statistics == expected.statistics
    np.testing.assert_array_equal(fit.calculated, expected.calculated)
    np.testing.assert_array_equal(fit.residual, expected.residual)

    actual_file, expected_file = tmp_path / "native-fit.png", tmp_path / "shared-fit.png"
    workspace.dispatch({"command": "peak_fit_figure", "path": str(actual_file)})
    export_fit_figure(expected_file, expected)
    assert_same_pixels(actual_file, expected_file)
    data = tmp_path / "fit.csv"
    workspace.dispatch({"command": "peak_fit_data", "path": str(data)})
    assert data.is_file() and all(file.is_file() for file in adapter.window.fit_data_companions(data))
    workspace.dispatch({"command": "peak_fit_close"})
