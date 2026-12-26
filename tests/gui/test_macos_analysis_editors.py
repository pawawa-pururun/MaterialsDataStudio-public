"""Exercise native editor actions through the same command boundary as SwiftUI."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from materials_data_studio.macos_workspace import Workspace

DEMO = Path(__file__).resolve().parents[2] / "docs" / "demo_data"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    worker = Workspace()
    worker.dispatch({"command": "analysis"})
    return worker


def test_cif_preview_keeps_source_and_draft_until_apply(workspace):
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    source = next(DEMO.glob("*.cif"))
    initial = workspace.dispatch({"command": "import", "path": str(source)})
    structure = initial["cifStructure"]
    cell = dict(structure["cell"])
    cell["a"] *= 1.01
    edits = {"cell": cell, "sites": structure["sites"], "spaceGroup": structure["symmetry"]["name"],
             "settings": structure["settings"]}
    preview = workspace.dispatch({"command": "cif_edit_preview", **edits})
    assert base64.b64decode(preview["cifPreview"]["image"]).startswith(b"\x89PNG")
    assert preview["cifPreview"]["cell"]["a"] == pytest.approx(cell["a"])
    assert preview["cifStructure"]["cell"] == structure["cell"]
    assert len(preview["items"]) == len(initial["items"]) == 1
    applied = workspace.dispatch({"command": "cif_edit_apply", **edits})
    assert applied["cifStructure"] is None and len(applied["items"]) == 2


def test_visual_recipe_operations_round_trip_in_order(workspace, tmp_path):
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    state = workspace.dispatch({"command": "workbench_open"})["workbench"]
    defaults = json.loads(state["stepDefaults"])
    assert {"x", "intensity"} <= set(state["numericKeys"])
    assert defaults["background"]["max_iterations"] == 50
    assert "debye_einstein" not in defaults
    steps = [{"operation": key, "parameters": defaults[key]} for key in ("background", "settings", "clear_background")]
    recipe = {"format": "mds-analysis-recipe", "version": 1, "name": "Steps", "module": "xrd", "steps": steps}
    path = str(tmp_path / "steps.mdsr")
    workspace.dispatch({"command": "workbench_save", "recipe": json.dumps(recipe), "path": path})
    loaded = workspace.dispatch({"command": "workbench_load", "path": path})["workbench"]
    assert json.loads(loaded["recipe"]) == recipe
    empty = workspace.dispatch({"command": "workbench_scope", "ids": []})["workbench"]
    assert not json.loads(empty["stepDefaults"]) and not empty["numericKeys"]


def test_heat_capacity_drag_exclusions_preserve_fit_bounds(workspace):
    workspace.dispatch({"command": "module", "value": "ppms"})
    imported = workspace.dispatch({"command": "import", "path": str(DEMO / "ppms_heat_capacity_demo.dat")})
    workspace.dispatch({"command": "dataset", "id": imported["items"][0]["id"]})
    state = workspace.dispatch({"command": "tab", "group": "plot", "index": 0})
    widget = workspace.analysis.active_analysis()
    limits = (widget.de_min.value(), widget.de_max.value())
    for bounds in ([4, 8], [12, 15]):
        state = workspace.dispatch({"command": "analysis_range", "token": state["plotInfo"]["token"],
                                    "bounds": bounds, "exclude": True})
    assert [list(row) for row in state["excludedTemperatures"]] == [[4, 8], [12, 15]]
    assert (widget.de_min.value(), widget.de_max.value()) == limits
    cleared = workspace.dispatch({"command": "analysis_setting", "id": "excluded_ranges", "value": ""})
    assert not cleared["excludedTemperatures"]
    squared = workspace.dispatch({"command": "tab", "group": "plot", "index": 1})
    assert squared["excludedTemperatures"] is None
    with pytest.raises(ValueError, match="Cp–T"):
        workspace.dispatch({"command": "analysis_range", "token": squared["plotInfo"]["token"],
                            "bounds": [16, 64], "exclude": True})
