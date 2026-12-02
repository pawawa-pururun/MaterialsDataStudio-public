from __future__ import annotations

import base64
from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageChops

from materials_data_studio.core.session import load_session
from materials_data_studio.macos_workspace import Workspace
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
