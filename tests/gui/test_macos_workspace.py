from __future__ import annotations

import base64
import json
import os
import time
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageChops
from pymatgen.core import Element

from materials_data_studio.core.recovery import create_recovery_path, save_recovery_snapshot
from materials_data_studio.core.session import load_session
from materials_data_studio.macos_workspace import Workspace
from materials_data_studio.modules.mpms.formula import calculate_molar_mass
from materials_data_studio.modules.ppms.heat_capacity import fit_low_temperature
from materials_data_studio.modules.xrd.cif_backend import load_cif
from materials_data_studio.modules.xrd.peak_fitting.export import export_fit_figure
from materials_data_studio.modules.xrd.peak_fitting.optimizer import fit_pattern
from materials_data_studio.modules.xrd.phase_detection import (
    DOUBLET,
    DetectionSettings,
    analyze_peaks,
)
from materials_data_studio.modules.xrd.phase_search import experimental_data
from materials_data_studio.modules.xrd.simulation import display_pattern_data, simulate_cif
from materials_data_studio.plotting.appearance import load_plot_appearance
from materials_data_studio.plotting.figure_export import (
    export_plot_curves,
    figure_export_spec,
)
from materials_data_studio.plotting.matplotlib_backend import export_figure
from materials_data_studio.tools.graph_document import load_graph_document
from materials_data_studio.tools.graph_export_core import (
    GraphicsSettings,
    data_columns,
    save_data,
    save_graphics,
)
from materials_data_studio.tools.rasx_converter import convert_rasx_file
from materials_data_studio.tools.shannon import shannon_radii_for_element

DEMO = Path(__file__).resolve().parents[2] / "docs" / "demo_data"


@pytest.fixture(autouse=True)
def capture_workspace_responses(monkeypatch):
    """Replay real worker replies through Swift Decodable on the macOS CI runner."""
    directory = os.getenv("MDS_TEST_WORKSPACE_RESPONSES")
    if not directory:
        return
    root = Path(directory)
    root.mkdir(exist_ok=True, parents=True)
    original = Workspace.dispatch

    def dispatch(self, request):
        reply = original(self, request)
        with (root / "responses.jsonl").open("a", encoding="utf8") as stream:
            stream.write(json.dumps({"command": request["command"], "workspace": reply}, allow_nan=False) + "\n")
        return reply

    monkeypatch.setattr(Workspace, "dispatch", dispatch)


def wait_until(done, *, timeout: int) -> None:
    deadline = time.monotonic() + timeout / 1000
    while not done():
        if time.monotonic() >= deadline:
            pytest.fail("Timed out waiting for the analysis worker")
        time.sleep(0.01)


def assert_same_pixels(actual: Path, expected: Path) -> None:
    with Image.open(actual) as first, Image.open(expected) as second:
        assert first.size == second.size
        assert ImageChops.difference(first.convert("RGB"), second.convert("RGB")).getbbox() is None


def test_native_graph_text_import_and_exports_match_shared_graph_io(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    workspace = Workspace()
    workspace.dispatch({"command": "graph"})
    file = tmp_path / "Synthetic example.csv"
    file.write_text("Index,Signal\n" + "".join(f"{i},{i ** 2}\n" for i in range(6)), encoding="utf8")
    mapping = workspace.dispatch({"command": "graph_import_open", "path": str(file)})["graphImport"]
    assert mapping["start"] == 2
    assert [col["name"] for col in mapping["columns"]] == ["Index", "Signal"]
    values = {"command": "graph_import_apply", "names": ["axis_x", "signal"], "kinds": ["Number", "Number"]}
    imported = workspace.dispatch(values)
    assert not imported.get("graphImport")
    assert {item["id"] for item in imported["waves"]} == {"root:axis_x", "root:signal"}
    workspace.dispatch({"command": "graph_import_open", "path": str(file)})
    with pytest.raises(ValueError, match="already exists"):
        workspace.dispatch(values)
    workspace.dispatch({"command": "graph_import_cancel"})

    graph = workspace.dispatch({"command": "graph_command", "source": "Display /N=Example signal vs axis_x"})
    assert graph["selected"] == "Example"
    selected = [item["id"] for item in graph["graphExportSeries"]]
    editor = workspace.editor
    assert editor is not None
    actual = tmp_path / "exported.tsv"
    expected = tmp_path / "expected.tsv"
    workspace.dispatch({"command": "export", "path": str(actual),
                        "options": {"series": selected, "displayed": False}})
    save_data(expected, data_columns(editor.document, "Example", selected, displayed=False), "\t")
    assert expected.read_bytes() == actual.read_bytes()

    actual_figure = tmp_path / "exported.png"
    expected_figure = tmp_path / "expected.png"
    workspace.dispatch({"command": "export", "path": str(actual_figure),
                        "options": {"customSize": True, "width": 10.16, "height": 7.62,
                                    "color": False, "dpi": 150}})
    save_graphics(expected_figure, editor.document, "Example",
                  GraphicsSettings(format="png", size_inches=(4, 3), dpi=150, color=False))
    assert_same_pixels(actual_figure, expected_figure)


def test_native_preferences_and_export_reuse_shared_appearance(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    before = workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})

    preferences = workspace.dispatch({"command": "preferences"})["preferences"]
    assert preferences["theme"] == "system"
    preferences.update(theme="dark", density="compact", startup="restore")
    preferences["plot"]["light"]["grid"] = "#A1B2C3"
    preferences["plot"]["show_axis_labels"] = False
    after = workspace.dispatch({"command": "preferences_save", "preferences": preferences})
    assert after["preferences"] == preferences
    assert after["preview"] != before["preview"]
    assert load_plot_appearance().light.grid == "#A1B2C3"
    assert load_plot_appearance().show_axis_labels is False
    output_after = tmp_path / "after.png"
    workspace.dispatch({"command": "export", "path": str(output_after),
                        "options": {"width": 10.0, "height": 8.0, "dpi": 200, "transparent": False}})
    spec = workspace.analysis_plot()
    assert spec is not None
    expected = tmp_path / "expected.png"
    view_range = workspace.plots["main"].widgets[0].getViewBox().viewRange()
    export_figure(expected, figure_export_spec(spec, 10.0, 8.0, 200, False, view_range=view_range),
                  appearance=load_plot_appearance(), theme="dark")
    assert_same_pixels(expected, output_after)
    expected_data = tmp_path / "expected.csv"
    output_data = tmp_path / "actual.csv"
    export_plot_curves(expected_data, spec, [0])
    workspace.dispatch({"command": "export", "path": str(output_data), "options": {"curves": [0]}})
    assert expected_data.read_bytes() == output_data.read_bytes()

    preferences["plot"]["grid_width"] = -1
    with pytest.raises(ValueError, match="valid values"):
        workspace.dispatch({"command": "preferences_save", "preferences": preferences})
    assert load_plot_appearance().grid_width == after["preferences"]["plot"]["grid_width"]

    session = tmp_path / "Synthetic session.mdss"
    workspace.dispatch({"command": "save", "path": str(session)})
    reopened = Workspace()
    restored = reopened.dispatch({"command": "startup"})
    assert restored["path"] == str(session)
    assert restored["density"] == "compact"
    reset = reopened.dispatch({"command": "preferences_reset"})
    assert reset["appearance"] == "system"
    assert reset["preferences"]["startup"] == "welcome"
    assert load_plot_appearance().show_axis_labels is True


def test_analysis_workspace_saves_and_exports_same_figure(tmp_path, monkeypatch):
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
    view_range = workspace.plots["main"].widgets[0].getViewBox().viewRange()
    export_figure(expected, figure_export_spec(spec, spec.figure_width_cm, spec.figure_height_cm,
                                              spec.dpi, spec.transparent, view_range=view_range),
                  appearance=load_plot_appearance())
    workspace.dispatch({"command": "export", "path": str(actual)})
    assert_same_pixels(actual, expected)

    file = tmp_path / "測定 copy.mdss"
    workspace.dispatch({"command": "save", "path": str(file)})
    saved = load_session(file)
    assert saved.datasets[0].metadata["scale"] == 2.0
    assert len(saved.datasets[0].raw_data["x"]) == len(spec.curves[0].x)
    workspace.dispatch({"command": "open", "path": str(file)})
    assert workspace.analysis is not None and workspace.analysis.state.path == file


def test_native_phase_search_reuses_detection_and_persists_peaks(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    monkeypatch.setattr("materials_data_studio.macos_phase_workspace.user_data_directory", lambda: tmp_path)
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    imported = workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    opened = workspace.dispatch({"command": "phase_open", "id": imported["items"][0]["id"]})
    assert base64.b64decode(opened["phase"]["preview"]).startswith(b"\x89PNG")
    adapter = workspace.phase
    assert adapter is not None
    window = adapter.window
    assert window.plot is not None and window.plot.curves

    original_scale = window.stick_scale
    workspace.dispatch({"command": "phase_scale", "factor": 1.5})
    assert window.stick_scale == pytest.approx(1.5 * original_scale)
    workspace.dispatch({"command": "phase_detect"})
    wait_until(lambda: not workspace.dispatch({"command": "phase_poll"})["phase"]["busy"], timeout=30_000)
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
    wait_until(lambda: not workspace.dispatch({"command": "phase_poll"})["phase"]["busy"], timeout=30_000)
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

def test_graph_transfer_fit_table_edit_and_export(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    state = workspace.dispatch({"command": "transfer"})
    editor = workspace.editor
    assert editor is not None and state["series"]
    graph = editor.document.graph(state["selected"])
    assert {"gauss", "lor", "Voigt", "poly:10"} <= set(state["graphFitModels"])
    command = workspace.dispatch({"command": "graph_command", "source": "Make /D /N=5 SwiftWave"})
    assert any(wave["name"] == "SwiftWave" for wave in command["waves"])
    assert all(wave["name"] != "SwiftWave" for wave in workspace.dispatch({"command": "undo"})["waves"])
    axis = graph.axes[0]
    workspace.dispatch({"command": "axis", "axis": axis.name, "label": "New axis"})
    modified_axis = editor.document.graph(graph.name).axes[0]
    assert modified_axis == replace(axis, label_raw="New axis", limits=None)
    workspace.dispatch({"command": "undo"})
    assert editor.document.graph(graph.name) == graph
    trace = graph.traces[0]
    colored = workspace.dispatch({"command": "graph_trace", "trace": trace.name, "field": "color", "value": "#0077bb80"})
    assert colored["traces"][0]["color"].lower() == "#0077bb80"
    workspace.dispatch({"command": "undo"})
    workspace.dispatch({"command": "graph_trace", "trace": trace.name, "field": "line_width", "value": 2.0})
    styled = editor.document.graph(graph.name).traces[0]
    assert styled == replace(trace, line_width=2.0)
    workspace.dispatch({"command": "undo"})
    assert editor.document.graph(graph.name).traces[0] == trace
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


def test_native_peak_fitting_preserves_shared_result_and_figure(tmp_path, monkeypatch):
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
    assert len(initial["plotInfo"]["axes"]) == 2 and initial["preview"]
    assert initial["plotInfo"]["home"][0][:2] == initial["plotInfo"]["home"][1][:2]
    assert initial["choices"]["phase"]["items"] and initial["parameters"]
    adapter = workspace.fit
    assert adapter is not None and adapter.window.main_plot is not None
    group = adapter.window._preview_groups[0]
    hover = workspace.dispatch({"command": "plot_cursor", "token": initial["plotInfo"]["token"],
                                "axis": 0, "x": group.calculated_two_theta_deg, "y": 0., "tolerance": .1})
    assert initial["plotInfo"]["hover"] and "hkl:" in hover["cursor"]["hover"]
    workspace.dispatch({"command": "peak_fit_background"})
    wait_until(lambda: not workspace.dispatch({"command": "peak_fit_poll"})["fit"]["busy"], timeout=30_000)
    assert workspace.dispatch({"command": "peak_fit_poll"})["fit"]["backgroundReady"]
    workspace.dispatch({"command": "peak_fit_choose", "key": "intensity_mode", "value": "cif_ratio"})
    workspace.dispatch({"command": "peak_fit_settings", "numeric": {"le_bail_cycles": 2}})
    configuration = adapter.window._configuration()
    expected = fit_pattern(configuration)
    workspace.dispatch({"command": "peak_fit_run", "confirmed": True})
    wait_until(lambda: not workspace.dispatch({"command": "peak_fit_poll"})["fit"]["busy"], timeout=45_000)
    snapshot = workspace.dispatch({"command": "peak_fit_poll"})["fit"]
    assert snapshot["hasResult"]
    assert "max parameter Δ" in snapshot["progressDetails"]
    assert "max area Δ" in snapshot["progressDetails"]
    assert snapshot["progressDetails"].count("Cycle ") == expected.statistics.cycles
    json.dumps(snapshot, allow_nan=False)
    fit = adapter.window._result
    assert fit is not None and fit.statistics == expected.statistics
    np.testing.assert_array_equal(fit.calculated, expected.calculated)
    np.testing.assert_array_equal(fit.residual, expected.residual)

    assert snapshot["revisions"] and "Rwp" in snapshot["revisions"][-1]
    workspace.dispatch({"command": "peak_fit_settings", "numeric": {"le_bail_cycles": 3}})
    restored = workspace.dispatch({"command": "peak_fit_restore", "index": len(snapshot["revisions"]) - 1})
    assert restored["fit"]["hasResult"]
    np.testing.assert_array_equal(adapter.window._result.calculated, expected.calculated)

    actual_file, expected_file = tmp_path / "native-fit.png", tmp_path / "shared-fit.png"
    workspace.dispatch({"command": "peak_fit_figure", "path": str(actual_file)})
    export_fit_figure(expected_file, expected)
    assert_same_pixels(actual_file, expected_file)
    data = tmp_path / "fit.csv"
    workspace.dispatch({"command": "peak_fit_data", "path": str(data)})
    assert data.is_file() and all(file.is_file() for file in adapter.window.fit_data_companions(data))
    workspace.dispatch({"command": "peak_fit_template", "fitted": True, "name": "From fitted values"})
    seq = workspace.dispatch({"command": "sequence_open"})["sequence"]
    assert seq["name"] == "From fitted values" and seq["rows"][0]["reference"]
    assert seq["strategy"]["values"]["wavelength"] == fit.parameters["wavelength"].value
    workspace.dispatch({"command": "sequence_close"})


def test_native_cif_editor_keeps_original_and_uses_exact_simulation(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    source = next(DEMO.glob("*.cif"))
    original = source.read_bytes()
    structure = workspace.dispatch({"command": "import", "path": str(source)})["cifStructure"]
    cell = structure["cell"]
    cell["a"] *= 1.01
    edits = {"cell": cell, "sites": structure["sites"], "spaceGroup": structure["symmetry"]["name"], "settings": structure["settings"]}
    path = tmp_path / "edited.cif"
    workspace.dispatch({"command": "cif_edit_save", "path": str(path), **edits})
    assert original == source.read_bytes() and path.read_bytes() != original
    applied = workspace.dispatch({"command": "cif_edit_apply", **edits})
    assert applied["cifStructure"] is None and applied["items"][0]["canEditStructure"]
    assert workspace.analysis is not None
    dataset = workspace.analysis.state.datasets[0]
    settings = structure["settings"]
    result = simulate_cif(load_cif(path), wavelength_a=settings["wavelength"], radiation=settings["radiation"],
                          two_theta_range=(settings["minimum"], settings["maximum"]),
                          fwhm_deg=settings["width"], profile_step_deg=settings["step"])
    x, y = display_pattern_data(result, settings["radiation"])
    np.testing.assert_array_equal(dataset.array("x"), x)
    np.testing.assert_array_equal(dataset.array("intensity"), y)
    assert dataset.source_bytes == original
    reopened = workspace.dispatch({"command": "cif_edit_open", "id": dataset.dataset_id})["cifStructure"]
    assert reopened["cell"]["a"] == cell["a"]
    restored = workspace.dispatch({"command": "cif_edit_revert"})["cifStructure"]
    assert restored["cell"]["a"] != cell["a"]


def test_native_heat_capacity_fit_reuses_numerics_and_updates_the_plot(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "module", "value": "ppms"})
    imported = workspace.dispatch({"command": "import", "path": str(DEMO / "ppms_heat_capacity_demo.dat")})
    workspace.dispatch({"command": "dataset", "id": imported["items"][0]["id"]})
    assert any(section["id"] == "Low-Temperature Fit" for section in imported["analysisControls"])
    assert workspace.analysis is not None
    widget = workspace.analysis.active_analysis()
    dataset = widget.dataset_list.current_dataset()
    assert dataset is not None
    segment, _ = widget._current_segment(dataset)
    indices = segment.indices
    temperature = widget._data_array(dataset, "temperature_k")[indices]
    lower, upper = map(float, np.quantile(temperature, (0.05, 0.25)))
    for key, value in (("low_min", lower), ("low_max", upper), ("low_weighted", False), ("fix_low_gamma", False)):
        workspace.dispatch({"command": "analysis_setting", "id": key, "value": value})
    capacity, _ = widget._molar_arrays(dataset)
    expected = fit_low_temperature(temperature, capacity[indices], minimum_k=widget.low_min.value(),
                                   maximum_k=widget.low_max.value(),
                                   atoms_per_formula_unit=float(dataset.metadata.get("atoms_per_formula_unit", 0)) or None)
    result = workspace.dispatch({"command": "analysis_run", "id": "_run_low_fit"})
    assert not result["analysisJobBusy"] and result["preview"]
    np.testing.assert_array_equal(dataset.processed_data["low_t_fit"][indices], expected.fitted_values)
    # Fixed synthetic reference for Windows and Apple Silicon runners, independent of
    # the local solver comparison above. Allow small floating-point library differences.
    assert (widget.low_min.value(), widget.low_max.value()) == (3.4345, 9.1724)
    np.testing.assert_allclose(dataset.processed_data["low_t_fit"][[0, 2, -1]],
                               [.00654317645390223, .007139313551900036, 1.961432309450608], rtol=1e-10)
    linked = workspace.dispatch({"command": "analysis_setting", "id": "show_low_residual", "value": True})
    assert len(linked["plotInfo"]["axes"]) == 2
    squared = workspace.dispatch({"command": "tab", "group": "plot", "index": 1})
    import pyqtgraph as pg

    items = workspace.plots["main"].widgets[1].getPlotItem().items
    regions = [item.getRegion() for item in items if isinstance(item, pg.LinearRegionItem)]
    assert regions == [(widget.entropy_min.value() ** 2, widget.entropy_max.value() ** 2)]
    workspace.dispatch({"command": "analysis_range", "token": squared["plotInfo"]["token"], "bounds": [4, 81]})
    assert (widget.low_min.value(), widget.low_max.value()) == (2, 9)


def test_native_mpms_worker_returns_curie_weiss_result(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "module", "value": "mpms"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "mpms_mt_demo.dc.dat")})
    assert workspace.analysis is not None
    widget = workspace.analysis.active_widget()
    dataset = widget.dataset_list.current_dataset()
    assert dataset is not None
    workspace.dispatch({"command": "analysis_run", "id": "_apply_sample_information"})
    workspace.dispatch({"command": "analysis_run", "id": "_run_fit"})
    wait_until(lambda: not workspace.dispatch({"command": "analysis_poll"})["analysisJobBusy"], timeout=30_000)
    assert "curie_weiss_fit" in dataset.analysis_results
    result = workspace.dispatch({"command": "analysis_poll"})
    section = next(value for value in result["analysisControls"] if value["id"] == "M–T / Curie–Weiss")
    assert section["results"] == [widget.fit_result.toPlainText()]
    assert section["rows"][0][0] == "C" and len(section["rows"][0]) == 5
    assert any(d.metadata.get("fit_model") == "curie_weiss_fit" for d in widget.dataset_list.datasets())
    for key, value in (("mt_mode", widget.mt_mode.findData("chi_t")), ("stack_mode", 1), ("stack_step", 1.5)):
        snapshot = workspace.dispatch({"command": "analysis_setting", "id": key, "value": value})
        assert snapshot["preview"]
    assert widget.plot_stacking.serialize() == {"mode": "constant", "offset": 1.5}
    assert "χT" in widget.current_spec.y_label and not snapshot["hasResidual"]
    workspace.dispatch({"command": "analysis_setting", "id": "mt_mode", "value": widget.mt_mode.findData("chi_inverse")})
    residual = workspace.dispatch({"command": "analysis_view", "value": "residual"})
    assert residual["hasResidual"] and residual["analysisView"] == "residual"
    assert workspace.analysis_plot() is widget.residual


def test_native_desktop_utilities_reuse_the_shared_services(tmp_path):
    workspace = Workspace()
    elements = workspace.dispatch({"command": "utility_elements"})["utility"]["elements"]
    assert len(elements) == len({(e["row"], e["column"]) for e in elements}) == 118
    assert elements[25]["symbol"] == "Fe" and elements[25]["values"][2] == pytest.approx(1.83)

    element = Element.from_Z(26).symbol
    utility = workspace.dispatch({"command": "utility_molar", "formula": element})["utility"]
    assert utility["molarMass"] == calculate_molar_mass(element)
    radii = workspace.dispatch({"command": "utility_radii", "symbol": element})["utility"]["radii"]
    assert [row["ionic_radius_a"] for row in radii] == [row.ionic_radius_a for row in shannon_radii_for_element(element)]
    expected_dir = tmp_path / "reference"
    expected_dir.mkdir()
    source = DEMO / "xrd_rasx_demo.rasx"
    expected = convert_rasx_file(source, output_format="xy", output_directory=expected_dir)
    result = workspace.dispatch({"command": "utility_rasx", "paths": [str(source), str(tmp_path / "missing.rasx")],
                                 "format": "xy", "directory": str(tmp_path)})["utility"]["conversions"]
    assert result[0]["points"] == expected.point_count
    assert Path(result[0]["destination"]).read_bytes() == expected.destination.read_bytes()
    assert result[1]["error"]


def test_native_workbench_previews_and_applies_the_same_recipe(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    from materials_data_studio.core.analysis_workflows import run_recipe

    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    workbook = workspace.dispatch({"command": "workbench_open"})["workbench"]
    assert len(workbook["selected"]) == 1 and workspace.analysis is not None
    dataset = workspace.analysis.state.datasets[0]
    recipe = {"format": "mds-analysis-recipe", "version": 1, "module": "xrd", "name": "Profile settings",
              "steps": [{"operation": "settings", "parameters": {"scale": 2.0}}]}
    pending = workspace.dispatch({"command": "workbench_preview", "recipe": json.dumps(recipe)})["workbench"]
    displayed = [pending]

    def finished():
        displayed.append(workspace.dispatch({"command": "workbench_poll"})["workbench"])
        return not displayed[-1]["busy"]

    wait_until(finished, timeout=20_000)
    assert any(base64.b64decode(reply["preview"]).startswith(b"\x89PNG") for reply in displayed if "preview" in reply)
    from materials_data_studio.tools.graph_templates import TEMPLATE_NAMES

    template = "★ " + TEMPLATE_NAMES["xy"]
    linked = workspace.dispatch({"command": "workbench_link", "template": template})["workbench"]
    assert {slot["id"] for slot in linked["slots"]} == {"x", "y", "sigma"}
    bindings = {"x": "0/raw/x", "y": "0/raw/intensity"}
    path = str(tmp_path / "linked.mdsr")
    workspace.dispatch({"command": "workbench_save", "path": path, "recipe": json.dumps(recipe), "bindings": bindings})
    workspace.dispatch({"command": "workbench_link", "template": ""})
    restored = workspace.dispatch({"command": "workbench_load", "path": path})["workbench"]
    assert restored["linked"] == template
    assert restored["linkedBindings"] == {**bindings, "sigma": ""}
    workspace.dispatch({"command": "workbench_preview", "recipe": restored["recipe"]})
    wait_until(finished, timeout=20_000)
    assert workspace.workbench is not None
    doc, graph = workspace.workbench.linked_document(
        {"recipe": restored["recipe"], "bindings": restored["linkedBindings"]}, workspace.stop)
    assert doc.graph(graph).traces
    scatter = "★ " + TEMPLATE_NAMES["scatter"]
    workspace.dispatch({"command": "workbench_link", "template": scatter})
    expanded = workspace.dispatch({"command": "workbench_series", "add": True})["workbench"]
    assert {s["id"] for s in expanded["slots"]} == {"x", "scan_1", "scan_2", "sigma_x", "sigma_y_1", "sigma_y_2"}
    scatter_bindings = {"x": "0/raw/x", "scan_1": "0/raw/intensity", "scan_2": "0/raw/x",
                        "sigma_x": "0/raw/x", "sigma_y_1": "0/raw/x", "sigma_y_2": "0/raw/intensity"}
    workspace.dispatch({"command": "workbench_save", "path": path, "recipe": restored["recipe"],
                        "bindings": scatter_bindings})
    scatter_state = workspace.dispatch({"command": "workbench_load", "path": path})["workbench"]
    assert scatter_state["linkedBindings"] == scatter_bindings
    assert scatter_state["slots"] == expanded["slots"]
    workspace.dispatch({"command": "workbench_link", "template": "★ " + TEMPLATE_NAMES["xrd_rietveld"]})
    for _ in range(16):
        workspace.workbench.act("series", {"add": True})
    assert workspace.workbench.slots()[-1].key == "phase_17_angle"
    reduced = workspace.dispatch({"command": "workbench_series", "add": False})["workbench"]
    assert reduced["phaseRows"] and reduced["slots"][-1]["id"] == "phase_16_angle"
    workspace.dispatch({"command": "workbench_link", "template": ""})
    expected = run_recipe(dataset, recipe)
    assert dataset.metadata["scale"] != expected.metadata["scale"]
    workspace.dispatch({"command": "workbench_apply", "recipe": json.dumps(recipe)})
    wait_until(finished, timeout=20_000)
    assert dataset.metadata["scale"] == expected.metadata["scale"]
    from materials_data_studio.core.sample_registry import SAMPLE_FIELDS

    sample = dict.fromkeys(SAMPLE_FIELDS, "")
    sample["id"] = "Example sample"
    workspace.dispatch({"command": "workbench_save_samples", "samples": [sample], "sample": sample["id"]})
    assert dataset.metadata["sample_id"] == sample["id"] and dataset.metadata["scale"] == expected.metadata["scale"]
    assert workspace.dispatch({"command": "workbench_close"})["preview"]


def test_native_recovery_keeps_source_and_reopens_an_unsaved_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    assert workspace.analysis is not None
    recovery = create_recovery_path(process_id=2**31 - 1)
    save_recovery_snapshot(workspace.analysis.state, recovery)
    workspace.dispatch({"command": "welcome"})
    candidates = workspace.dispatch({"command": "recovery_list"})["recovery"]
    assert [entry["id"] for entry in candidates] == [str(recovery)]
    recovered = workspace.dispatch({"command": "recovery_restore", "id": str(recovery)})
    assert recovered["kind"] == "analysis" and recovered["path"] is None
    assert recovered["hasUnsaved"] and recovery.is_file()
    workspace.dispatch({"command": "transfer"})
    workspace.dispatch({"command": "graph_command", "source": "Make /D /N=3 ScratchWave"})
    workspace.dispatch({"command": "autosave"})
    graph_copy = workspace.graph_recovery_path
    assert graph_copy is not None and graph_copy.is_file()
    assert load_graph_document(graph_copy).render_source().wave("root:ScratchWave") is not None


def test_native_sequence_uses_shared_controller(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    workspace.dispatch({"command": "import", "path": str(next(DEMO.glob("*.cif"))), "options": {
        "minimum": 6, "maximum": 95, "wavelength": 1.540598, "radiation": "Custom", "broadened": True, "width": 0.12,
    }})

    def send(action, **values):
        return workspace.dispatch({"command": "sequence_" + action, **values})["sequence"]

    initial = send("open")
    key = initial["rows"][0]["id"]
    assert send("labels", name="Heating", variable="Temperature", unit="K")["variable"] == "Temperature"
    send("pattern", id=key, enabled=True, condition="2.5", branch="Heating", segment="First")
    state = send("inspect", target="segment", id="First")
    assert state["segments"] == ["First"]
    strategy = state["editing"]
    with pytest.raises(ValueError):
        send("strategy", target="sequence", strategy=strategy | {"stages": []})
    send("strategy", target="segment", id="First", strategy=strategy | {"max_rwp": 0.33})
    assert send("inspect", target="pattern", id=key)["editing"]["max_rwp"] == 0.33
    send("strategy", target="pattern", id=key, strategy=strategy)
    send("inherit", id=key)
    assert send("preflight", minimum="16", maximum="50")["busy"]
    wait_until(lambda: not send("poll")["busy"], timeout=30000)
    assert send("poll")["message"]
    send("duplicate")
    send("bulk", enabled=False)
    assert not send("poll")["rows"][0]["enabled"]
    send("remove", id=key)
    send("sequences_box", index=0)
    with pytest.raises(ValueError):
        send("run", minimum="50", maximum="10")
    send("run", minimum="16", maximum="50")
    wait_until(lambda: not send("poll")["busy"], timeout=60000)
    state = send("poll")
    assert state["rows"][0]["fitted"], state["rows"][0]
    assert state["limits"] == (16, 50)
    assert base64.b64decode(send("preview", id=key)["preview"]).startswith(b"\x89PNG")
    assert send("reference", id=key)["rows"][0]["reference"]
    manual = workspace.dispatch({"command": "sequence_fit", "id": key})["fit"]
    assert manual["hasResult"] and manual["sequenceFit"]
    workspace.dispatch({"command": "peak_fit_return", "apply": True})
    assert send("open")["rows"][0]["fitted"]
    output = tmp_path / "summary.csv"
    send("export", path=str(output))
    assert "Rwp" in output.read_text(encoding="utf-8-sig")
    send("details", path=str(tmp_path))
    assert list(tmp_path.glob("pattern_*.csv"))
    send("Accepted", id=key)
    send("cif", id=key, path=str(tmp_path / "refined.cif"))
    assert (tmp_path / "refined.cif").is_file()

    workspace.dispatch({"command": "sequence_close"})
    path = tmp_path / "sequence.mdss"
    workspace.dispatch({"command": "save", "path": str(path)})
    workspace.dispatch({"command": "open", "path": str(path)})
    saved = send("open")["rows"][0]
    assert saved["condition"] == "2.5" and saved["fitted"] and saved["reference"]
    assert not send("new")["rows"][0]["enabled"]
    assert send("sequences_box", index=0)["rows"][0]["fitted"]
    for options in ({"kind": "pattern", "id": key}, {"kind": "trend", "metric": "Rwp", "compare": True, "review": False},
                    {"kind": "map", "axis": "2θ (deg)", "field": "Observed", "order": False,
                     "branch": "Heating", "step": "1", "hkl": ""},
                    {"kind": "map", "axis": "2θ (deg)", "field": "Observed", "order": True, "hkl": "1 1 0"}):
        graph = workspace.dispatch({"command": "sequence_graph", **options})
        assert graph["kind"] == "graph" and graph["preview"]
        workspace.dispatch({"command": "open", "path": str(path)})
        send("open")


def test_native_dataset_actions_use_shared_order_and_colors(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    for name in ("first.xy", "second.xy"):
        path = tmp_path / name
        path.write_bytes((DEMO / "xrd_observed.xy").read_bytes())
        workspace.dispatch({"command": "import", "path": str(path)})
    hidden = workspace.dispatch({"command": "visibility_all", "visible": False})
    assert len(hidden["items"]) == 2 and not any(item["visible"] for item in hidden["items"])
    first, second = hidden["items"]
    shown = workspace.dispatch({"command": "visibility_all", "visible": True})
    assert all(item["visible"] for item in shown["items"])
    moved = workspace.dispatch({"command": "move_dataset", "id": second["id"], "direction": -1})
    assert moved["items"] == [second | {"visible": True}, first | {"visible": True}]
    workspace.dispatch({"command": "palette", "name": "Viridis"})
    assert workspace.analysis is not None
    assert [d.plot_style.color for d in workspace.analysis.state.datasets] == ["#440154", "#fde725"]


def test_native_custom_figure_template(tmp_path, monkeypatch):
    from materials_data_studio.tools.graph_waves import empty_document, make_wave, put_waves
    from materials_data_studio.tools.pxp_model import PxpGraph, PxpTrace

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("old", [1, 2]), make_wave("new", [3, 4, 5])])
    doc.current.graphs = (PxpGraph("Example", (PxpTrace("signal", "old", line_width=3),)),)
    workspace = Workspace()
    workspace.open_graph_document(doc)
    request = {"command": "graph_template_save", "name": "Comparison"}
    saved = workspace.dispatch(request)
    assert saved["graphTemplates"][0]["inputs"][0]["id"] == "root:old"
    applied = workspace.dispatch(dict(request, command="graph_template_apply", bindings={"root:old": "root:new"}))
    trace = doc.graph(applied["selected"]).traces[0]
    assert trace.line_width == 3 and applied["selected"] != "Example"
    np.testing.assert_array_equal(doc.render_source().wave(trace.y_wave).data, [3, 4, 5])
    workspace.dispatch({"command": "undo"})
    assert len(doc.current.graphs) == 1
    path = tmp_path / "imported.csv"
    path.write_text("x,y\n1,5\n2,6\n3,7\n", encoding="utf8")
    inputs = workspace.dispatch({"command": "template_files", "paths": [str(path)]})["fileColumns"]
    recorded = workspace.dispatch(dict(request, command="graph_template_save_inputs", source="Comparison",
                                       overwrite=True, bindings={"root:old": inputs[1]["id"]},
                                       rows={"root:old": "2:3"}, units={"root:old": "K"}))
    assert recorded["previewUnchanged"]
    field = recorded["graphTemplates"][0]["preset"]["fields"]["root:old"]
    expected_key = sha256(path.name.casefold().encode("utf-8")).hexdigest()
    assert inputs[1]["fileKey"] == expected_key
    assert field == {"file": 0, "fileKey": expected_key, "heading": "y", "unit": "K", "rows": "2:3", "legend": ""}
    applied = workspace.dispatch(dict(request, command="graph_template_apply", bindings={"root:old": inputs[1]["id"]},
                                      rows={"root:old": "2:3"}, units={"root:old": "K"}))
    trace = doc.graph(applied["selected"]).traces[0]
    restored = doc.render_source().wave(trace.y_wave)
    assert restored is not None and restored.data_units == "K"
    np.testing.assert_array_equal(restored.data, [6, 7])
    assert not workspace.dispatch(dict(request, command="graph_template_delete"))["graphTemplates"]


def test_shared_graph_formatting_inspector(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    state = workspace.dispatch({"command": "transfer"})
    editor = workspace.editor
    assert editor is not None
    graph = editor.document.graph(state["selected"])
    targets = {item["kind"]: item for item in state["formatting"]}
    assert {"geometry", "axis", "trace", "annotation"} <= targets.keys()
    for item in state["formatting"]:
        keys = [field["id"] for field in item["fields"]]
        assert len(keys) == len(set(keys))
    axis = targets["axis"]["name"]
    trace = targets["trace"]["name"]

    def change(kind, **values):
        return workspace.dispatch({"command": "graph_format", "target": targets[kind]["id"], "changes": values})

    change("axis", grid="1", font_size="13", tick_rotation="30", axis_color="#123456")
    updated = editor.document.graph(graph.name)
    style = next(a.style for a in updated.axes if a.name == axis)
    assert (style.grid, style.font_size, style.tick_rotation) == (1, 13, 30)
    change("trace", marker="8", line_style="2", marker_size="4", visible="True")
    changed = next(t for t in editor.document.graph(graph.name).traces if t.name == trace)
    assert (changed.marker, changed.line_style, changed.marker_size) == (8, 2, 4)
    workspace.dispatch({"command": "undo"})
    assert editor.document.graph(graph.name) == updated
    with pytest.raises(ValueError):
        change("axis", font_size="-2")
    assert editor.document.graph(graph.name) == updated
    change("geometry", width_points="360", height_points="250")
    doc = tmp_path / "formatted.mdsg"
    workspace.dispatch({"command": "save", "path": str(doc)})
    assert load_graph_document(doc).graph(graph.name).style.width_points == 360
    second = replace(graph.traces[0], name="Second trace")
    editor.edit_graph(replace(graph, traces=(graph.traces[0], second)), "Add second trace")
    moved = workspace.dispatch({"command": "graph_trace", "trace": second.name, "field": "move", "value": -1})
    assert moved["series"] == [second.name, graph.traces[0].name]
    assert workspace.dispatch({"command": "undo"})["series"] == [graph.traces[0].name, second.name]


def test_interactive_plot_redraw_and_export(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    state = workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    info = state["plotInfo"]
    assert info["hasLegend"] and len(info["axes"][0]) == 8
    reading = workspace.dispatch({"command": "plot_cursor", "token": info["token"], "axis": 0,
                                  "x": 30., "y": 10., "tolerance": .1, "radiation": True})["cursor"]
    assert "2θ = 30°" in reading["label"] and len(reading["guides"]) == 2
    assert len(reading["values"]) == 1
    ranges = [[25., 45., *info["home"][0][2:]]]
    request = dict(command="plot_redraw", token=info["token"], ranges=ranges, grid=[True, False], legend=False)
    zoom = workspace.dispatch(request)
    assert zoom["preview"] != state["preview"]
    assert zoom["plotInfo"]["axes"][0][4:] == ranges[0]
    assert zoom["plotInfo"]["home"] == info["home"]
    assert zoom["plotInfo"]["grid"] == [True, False]
    assert not workspace.plots["main"].legends[0].isVisible()
    with pytest.raises(ValueError):
        workspace.dispatch({**request, "ranges": [[0, 0, 1, 2]]})
    assert workspace.plots["main"].limits() == ranges
    actual, expected = tmp_path / "zoom.png", tmp_path / "expected.png"
    workspace.dispatch({"command": "export", "path": str(actual)})
    spec = workspace.analysis_plot()
    assert spec is not None
    export_figure(expected, figure_export_spec(spec, spec.figure_width_cm, spec.figure_height_cm,
                                              spec.dpi, spec.transparent, view_range=[ranges[0][:2], ranges[0][2:]]),
                  appearance=load_plot_appearance())
    assert_same_pixels(actual, expected)
    reset = workspace.dispatch({**request, "ranges": info["home"], "grid": info["grid"], "legend": True})
    assert reset["preview"] == state["preview"]
    log = workspace.dispatch({"command": "xrd_option", "id": "log_y_axis", "value": True})
    assert log["plotInfo"]["logs"] == [[False, True]]
    with pytest.raises(ValueError, match="changed"):
        workspace.dispatch(request)
    log_zoom = workspace.dispatch({**request, "token": log["plotInfo"]["token"], "ranges": [[25., 45., 1., 3.]]})
    assert log_zoom["plotInfo"]["axes"][0][4:] == [25., 45., 1., 3.]
    assert workspace.plots["main"].widgets[0].getViewBox().viewRange()[1] == [1, 3]


def test_xrd_radiation_and_arpls_controls(tmp_path, monkeypatch):
    from materials_data_studio.modules.xrd.background import arpls_background

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    state = workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    controls = {opt["id"]: opt for opt in state["options"]}
    index = controls["wavelength_preset"]["choices"].index("Mo Kα1")
    for key, value in [("wavelength_preset", index), ("arpls_smoothness", 3333),
                       ("arpls_ratio", .003), ("arpls_iterations", 3)]:
        workspace.dispatch({"command": "xrd_option", "id": key, "value": value})
    workspace.dispatch({"command": "background", "id": state["items"][0]["id"]})
    assert workspace.analysis is not None
    dataset = workspace.analysis.state.datasets[0]
    assert dataset.metadata["wavelength_a"] == pytest.approx(.709317)
    expected = arpls_background(dataset.raw_data["intensity"], smoothness=3333,
                                convergence_ratio=.003, max_iterations=3)
    np.testing.assert_array_equal(dataset.processed_data["background"], expected)


def test_dataset_style_controls_are_scoped_and_undoable(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    state = workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    request = {"command": "analysis_style", "dataset": state["analysisSelected"], "id": "color", "value": "#34ab5f"}
    updated = workspace.dispatch(request)
    assert updated["preview"] != state["preview"]
    assert next(f for f in updated["styleFields"] if f["id"] == "color")["text"] == "#34ab5f"
    with pytest.raises(ValueError):
        workspace.dispatch({**request, "dataset": "stale selection"})
    assert workspace.dispatch({"command": "undo"})["preview"] == state["preview"]


@pytest.fixture
def measurement_worker(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    worker = Workspace()
    worker.dispatch({"command": "analysis"})
    return worker


def test_branch_rows_settings_and_undo(measurement_worker):
    worker = measurement_worker
    worker.dispatch({"command": "module", "value": "mpms"})
    state = worker.dispatch({"command": "import", "path": str(DEMO / "mpms_mt_demo.dc.dat")})
    first, second = state["items"][:2]
    worker.dispatch({"command": "dataset", "id": first["id"]})
    worker.dispatch({"command": "analysis_setting", "id": "fit_t_min", "value": 73})
    assert worker.analysis is not None
    view = worker.analysis.active_analysis()
    worker.dispatch({"command": "dataset", "id": second["id"]})
    assert view.fit_t_min.value() != 73
    worker.dispatch({"command": "dataset", "id": first["id"]})
    assert view.fit_t_min.value() == 73
    request = {"command": "measurement", "id": first["id"], "includeBranches": True, "source": "original"}
    page = worker.dispatch(request)["measurement"]
    assert len(page["rows"]) == min(100, page["count"])
    rows = page["branches"]
    rows[0]["name"] = "Adjusted"
    rows[0]["start"] += 1
    result = worker.dispatch({**request, "operation": "apply", "branches": rows})
    assert result["items"][0]["name"] == "Adjusted"
    restored = worker.dispatch({"command": "undo"})
    assert restored["items"][0]["name"] == first["name"]
    with pytest.raises(ValueError, match="bounds"):
        worker.dispatch({**request, "operation": "apply", "branches": [{**rows[0], "start": -1}]})


def test_custom_columns_and_immutable_raw_rows(measurement_worker):
    worker = measurement_worker
    worker.dispatch({"command": "module", "value": "ppms"})
    state = worker.dispatch({"command": "import", "path": str(DEMO / "ppms_custom_demo.dat")})
    request = {"command": "measurement", "id": state["analysisSelected"], "source": "columns"}
    page = worker.dispatch(request)["measurement"]
    key = page["columns"][1]["id"]
    copied = worker.dispatch({**request, "column": key, "operation": "duplicate"})["measurement"]
    assert copied["rows"][0][-1] == page["rows"][0][1]
    edited = worker.dispatch({**request, "column": key, "operation": "edit", "changes": {"0": "123.45"}})
    assert float(edited["measurement"]["rows"][0][1]) == pytest.approx(123.45)
    raw = worker.dispatch({**request, "source": "raw"})["measurement"]
    index = next(i for i, col in enumerate(raw["columns"]) if col["id"] == key)
    assert raw["rows"][0][index] == page["rows"][0][1]
    removed = worker.dispatch({**request, "operation": "delete", "column": copied["columns"][-1]["id"]})
    assert removed["measurement"]["columns"] == page["columns"]


def test_background_preview_toggle_clear(measurement_worker):
    worker = measurement_worker
    initial = worker.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    key = initial["analysisSelected"]
    worker.dispatch({"command": "estimate_background", "id": key})
    wait_until(lambda: not worker.dispatch({"command": "analysis_poll"})["analysisJobBusy"], timeout=10000)
    assert worker.analysis is not None
    view = worker.analysis.active_analysis()
    data = view.dataset_list.current_dataset()
    assert data.metadata["background_preview"] and not data.metadata["background_enabled"]
    assert len(view.current_spec.curves) == 2
    worker.dispatch({"command": "xrd_option", "id": "background_enabled", "value": True})
    np.testing.assert_array_equal(view.current_spec.curves[0].y,
                                  data.array("intensity") - data.processed_data["background"])
    worker.dispatch({"command": "clear_background", "id": key})
    assert "background" not in data.processed_data
    np.testing.assert_array_equal(view.current_spec.curves[0].y, data.array("intensity"))


def test_cif_profile_controls(measurement_worker):
    worker = measurement_worker
    state = worker.dispatch({"command": "import", "path": str(DEMO / "demo_phase.cif"), "options": {
        "minimum": 6, "maximum": 95, "wavelength": 1.540598, "radiation": "Custom", "broadened": True, "width": 0.12,
    }})
    assert "particle_size" in {field["id"] for field in state["options"]}
    assert worker.analysis is not None
    view = worker.analysis.active_analysis()
    dataset = view.dataset_list.current_dataset()
    original = dataset.array("intensity").copy()
    for name, value in [("particle_size", 75), ("isotropic_strain", .1), ("orientation_enabled", True),
                        ("orientation_alignment", .75)]:
        worker.dispatch({"command": "xrd_option", "id": name, "value": value})
    corrected = dataset.array("intensity").copy()
    assert not np.array_equal(original, corrected)
    view._recalculate_cif_dataset(dataset, show_progress=False)
    np.testing.assert_allclose(dataset.array("intensity"), corrected, atol=1e-12)


@pytest.mark.parametrize(("module", "file"), [("mpms", "mpms_mt_demo.dc.dat"), ("xrd", "xrd_observed.xy")])
def test_dataset_actions_and_tags(measurement_worker, module, file):
    worker = measurement_worker
    worker.dispatch({"command": "module", "value": module})
    state = worker.dispatch({"command": "import", "path": str(DEMO / file)})
    original = state["analysisSelected"]
    copy = worker.dispatch({"command": "dataset_edit", "operation": "duplicate", "id": original})
    assert len(copy["items"]) == len(state["items"]) + 1
    key = next(item["id"] for item in copy["items"] if item["name"].endswith(" copy"))
    renamed = worker.dispatch({"command": "dataset_edit", "operation": "properties", "id": key,
                               "name": "Comparison", "tags": "one,two"})
    assert any(item["name"] == "Comparison" and item["tags"] == "one, two" for item in renamed["items"])
    if module == "xrd":
        worker.dispatch({"command": "xrd_option", "id": "normalization", "value": 1})
        worker.dispatch({"command": "xrd_all", "id": "normalization"})
        assert worker.analysis is not None
        assert all(d.metadata["normalization"] == "max_1" for d in worker.analysis.state.datasets)
    result = worker.dispatch({"command": "dataset_edit", "operation": "remove", "id": key})
    assert [item["id"] for item in result["items"]] == [item["id"] for item in state["items"]]


def test_heat_branch_preview_and_linear_axis(measurement_worker):
    worker = measurement_worker
    worker.dispatch({"command": "module", "value": "ppms"})
    state = worker.dispatch({"command": "import", "path": str(DEMO / "ppms_heat_capacity_demo.dat")})
    request = {"command": "measurement", "id": state["analysisSelected"], "includeBranches": True}
    page = worker.dispatch(request)["measurement"]
    preview = worker.dispatch({**request, "operation": "preview", "branch": page["branches"][0],
                               "signal": "cp_raw_uj_k"})["measurement"]
    assert base64.b64decode(preview["plot"]).startswith(b"\x89PNG")
    plot = worker.dispatch({"command": "tab", "group": "plot", "index": 2})
    worker.dispatch({"command": "analysis_range", "token": plot["plotInfo"]["token"], "bounds": [4, 81]})
    assert worker.analysis is not None
    view = worker.analysis.active_analysis()
    assert (view.low_min.value(), view.low_max.value()) == (4, 81)


def test_native_standard_template_from_fresh_workspace(tmp_path, monkeypatch):
    from materials_data_studio.tools.graph_waves import empty_document, make_wave, put_waves

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    doc = empty_document()
    doc.current = put_waves(doc, [make_wave("h", [-1, 0, 1]), make_wave("r", [110, 100, 110])])
    workspace = Workspace()
    workspace.open_graph_document(doc)
    initial = workspace.snapshot()
    assert not initial["graphTemplates"]
    assert any(t["id"] == "mr" for t in initial["standardTemplates"])
    assert len(initial["figurePalettes"]) == 7
    result = workspace.dispatch({"command": "graph_template_standard", "name": "mr", "palette": "high_contrast_slide",
                                 "bindings": {"field": "root:h", "resistance": "root:r"}})
    trace = doc.graph(result["selected"]).traces[0]
    assert trace.color_igor == (0x1111,) * 3
    np.testing.assert_allclose(doc.render_source().wave(trace.y_wave).data, [10, 0, 10])
    workspace.dispatch({"command": "undo"})
    assert not doc.current.graphs


def test_mac_figure_workflow(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    workspace = Workspace()
    workspace.dispatch({"command": "graph"})
    path = tmp_path / "series.csv"
    path.write_text("angle,a,b,c\n10,1,2,3\n20,2,3,4\n30,4,5,6\n40,5,6,7\n", encoding="utf8")
    staged = workspace.dispatch({"command": "template_files", "paths": [str(path)]})
    assert not staged["waves"]
    slots = ["shift", "intensity", "intensity2", "intensity3"]
    bindings = dict(zip(slots, [item["id"] for item in staged["fileColumns"]], strict=True))
    result = workspace.dispatch({"command": "graph_template_standard", "name": "raman",
                                 "bindings": bindings, "rows": dict.fromkeys(slots, "2:4"),
                                 "units": {"shift": "cm⁻¹"}})
    name = result["selected"]
    assert len(result["traces"]) == 3
    assert result["geometry"]["name"] == name
    assert result["undoName"] == "Create Graph from Template"
    colored = workspace.dispatch({"command": "recolor", "graph": name, "palette": "nature_muted"})
    assert colored["undoName"] == "Apply Palette"
    assert len({trace["color"] for trace in colored["traces"]}) == 3
    geometry = result["geometry"]
    workspace.dispatch({"command": "graph_zoom", "graph": name,
                        "bounds": {geometry["x"]: [25, 35], geometry["y"]: [1, 5]}})
    assert workspace.dispatch({"command": "undo"})["redoName"] == "Zoom Axes"
    output = tmp_path / "panels.svg"
    export = {"command": "export", "path": str(output), "options": {"panels": [name] * 4, "columns": 2}}
    workspace.dispatch(export)
    assert "<svg" in output.read_text(encoding="utf8")
    marker = tmp_path / "stop"
    marker.touch()
    output.write_bytes(b"previous")
    with pytest.raises(InterruptedError):
        workspace.dispatch({**export, "cancelFile": str(marker)})
    assert output.read_bytes() == b"previous"
    table = workspace.dispatch({"command": "table", "wave": True, "value": result["traces"][0]["wave"]})["table"]
    assert table["total"] == 3
    masked = workspace.dispatch({"command": "mask", "column": 0, "start": 0, "end": 1})
    assert "NaN 2" in masked["table"]["stats"][0]
    assert "NaN 0" in workspace.dispatch({"command": "undo"})["table"]["stats"][0]


def test_mac_scan_map_and_transfer_annotation(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    workspace = Workspace()
    workspace.dispatch({"command": "graph"})
    path = tmp_path / "grid.csv"
    path.write_text("angle,a,b,t\n10,1,2,100\n20,2,3,200\n30,4,5,300\n", encoding="utf8")
    staged = workspace.dispatch({"command": "template_files", "paths": [str(path)]})
    keys = ["angle", "scan_1", "scan_2", "condition"]
    bindings = dict(zip(keys, [item["id"] for item in staged["fileColumns"]], strict=True))
    result = workspace.dispatch({"command": "graph_template_standard", "name": "xrd_map",
                                 "bindings": bindings, "mapScans": True, "rows": {"condition": "1:2"},
                                 "units": {"condition": "K"}})
    assert result["preview"]
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    transferred = workspace.dispatch({"command": "transfer", "note": "Fit result"})
    assert workspace.editor is not None
    graph = workspace.editor.document.graph(transferred["selected"])
    assert graph.annotations[-1].raw == "Fit result"
    assert any(target["id"] == graph.annotations[-1].name for target in transferred["geometry"]["targets"])
    moved = workspace.dispatch({"command": "move_annotation", "target": graph.annotations[-1].name,
                                "graph": graph.name, "dx": 0.1, "dy": -0.1})
    assert moved["undoName"] == "Move Annotation"


def test_native_wide_table_mask_isolated_from_other_columns(tmp_path, monkeypatch):
    from materials_data_studio.tools.graph_waves import empty_document, make_wave, put_waves

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    workspace = Workspace()
    doc = empty_document()
    matrix = np.arange(65 * 4, dtype=float).reshape(4, 65)
    doc.current = put_waves(doc, [make_wave("wide", matrix)])
    workspace.open_graph_document(doc)
    first = workspace.dispatch({"command": "table", "wave": True, "value": "root:wide"})["table"]
    assert len(first["columns"]) == 64 and first["columnCount"] == 65
    page = workspace.dispatch({"command": "table_page", "firstColumn": 64, "start": 0})["table"]
    assert page["firstColumn"] == 64 and page["rows"][0] == ["64"]
    workspace.dispatch({"command": "mask", "column": 64, "start": 1, "end": 2})
    wave = doc.render_source().wave("root:wide")
    assert wave is not None
    assert np.isnan(wave.data[1:3, 64]).all()
    np.testing.assert_array_equal(wave.data[:, :64], matrix[:, :64])


def test_native_panel_choices_and_annotation_names(tmp_path, monkeypatch):
    from materials_data_studio.macos_figure_actions import annotated, panels
    from materials_data_studio.tools.graph_waves import empty_document
    from materials_data_studio.tools.pxp_model import PxpAnnotation, PxpGraph

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    workspace = Workspace()
    doc = empty_document()
    graph = PxpGraph("Single", annotations=(PxpAnnotation("Result1", "Original"),))
    doc.current.graphs = (annotated(graph, "Second"), PxpGraph("Page", window_kind="Layout"))
    assert {a.name for a in doc.graph("Single").annotations} == {"Result0", "Result1"}
    workspace.open_graph_document(doc)
    items = workspace.snapshot(include_preview=False)["items"]
    assert [item["id"] for item in items if item["canPanel"]] == ["Single"]
    with pytest.raises(ValueError, match="individual graphs"):
        panels(doc, ["Single", "Single", "Page"], 3)


@pytest.mark.parametrize("span", ["abc", "10", "x:5", "1:2:3", "0:4", "5:2"])
def test_native_invalid_ranges_are_actionable(span):
    from materials_data_studio.macos_standard_figures import bind_column
    from materials_data_studio.tools.graph_templates import InputColumn
    from materials_data_studio.tools.graph_waves import make_wave

    column = InputColumn("x", "K", make_wave("x", [1, 2]))
    with pytest.raises(ValueError, match="one-based range"):
        bind_column({"rows": {"x": span}}, "x", column, "1")


def test_finder_xrd_open_keeps_graph_and_appends_measurements(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "graph"})
    graph = workspace.editor
    ras = tmp_path / "profile.RAS"
    ras.write_text("*RAS_INT_START\n10 21\n11 34\n12 17\n*RAS_INT_END\n")
    for count, source in enumerate((ras, DEMO / "xrd_observed.xy", DEMO / "xrd_rasx_demo.rasx"), start=1):
        result = workspace.dispatch({"command": "open", "path": str(source)})
        assert result["kind"] == "analysis" and result["module"] == "xrd"
        assert result["hasGraph"] and workspace.editor is graph
        assert len(result["items"]) == count
    columns = tmp_path / "columns.xy"
    columns.write_text("10 12 3\n11 11 2\n12 15 3\n")
    preview = workspace.dispatch({"command": "open", "path": str(columns)})
    assert preview["importPreview"]["path"] == str(columns)
    assert len(workspace.dispatch({"command": "cancel_import"})["items"]) == 3


def test_mac_saved_inputs_survive_new_workspace_without_measurement_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    workspace = Workspace()
    workspace.dispatch({"command": "graph"})
    source = tmp_path / "First-Measurement.csv"
    source.write_text("angle,signal\n10,1234567\n20,12\n30,10\n", encoding="utf8")
    columns = workspace.dispatch({"command": "template_files", "paths": [str(source)]})["fileColumns"]
    request = dict(command="graph_template_save_inputs", kind="xrd_stack", name="Stack",
                   palette="high_contrast_slide", normalize=True, rows={"scan_1": "2:3"},
                   units={"angle": "degree"}, legends={"scan_1": "Series A"},
                   bindings={"angle": columns[0]["id"], "scan_1": columns[1]["id"]},
                   referenceCount=2, mass="987.65", wavelength="1.23456", cif="ignored.cif")
    workspace.dispatch(request)
    with pytest.raises(ValueError, match="already exists"):
        workspace.dispatch(request)
    source.unlink()
    reopened = Workspace()
    template = reopened.dispatch({"command": "graph"})["graphTemplates"][0]
    assert template["kind"] == "xrd_stack" and template["id"] == "Stack"
    preset = template["preset"]
    assert preset["referenceCount"] == 2
    assert preset["normalize"] and preset["palette"] == "high_contrast_slide"
    assert preset["fields"]["angle"]["unit"] == "degree"
    expected_key = sha256(source.name.casefold().encode("utf-8")).hexdigest()
    assert preset["fields"]["angle"]["fileKey"] == expected_key
    assert preset["fields"]["scan_1"] == dict(file=0, fileKey=expected_key, heading="signal", unit="",
                                             rows="2:3", legend="Series A")
    assert not any(value in json.dumps(template) for value in (source.name, source.name.casefold(), "1234567", "987.65", "1.23456", "ignored.cif"))
    assert not reopened.dispatch({"command": "graph_template_delete", "name": "Stack"})["graphTemplates"]


def test_mac_transfer_between_windows_preserves_source_and_undo(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    source, destination = Workspace(), Workspace()
    source.dispatch({"command": "analysis"})
    source.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    staged = str(tmp_path / "plot.mdsg")
    posted = source.dispatch({"command": "transfer_stage", "path": staged})
    assert posted["kind"] == "analysis" and not posted["hasGraph"]
    receive = {"command": "transfer_receive", "path": staged}
    created = destination.dispatch({**receive, "mode": "new"})
    assert created["graphDirty"] and not created["hasAnalysis"]
    assert destination.editor is not None
    doc = destination.editor.document
    name = created["selected"]
    first = doc.graph(name)
    updated = destination.dispatch({**receive, "mode": "traces", "target": name, "note": "Comparison"})
    assert updated["selected"] == name
    assert doc.graph(name).annotations[-1].raw == "Comparison"
    assert len(doc.graph(name).traces) == 2 * len(first.traces)
    assert doc.graph(name).axes == first.axes
    destination.dispatch({"command": "undo"})
    assert doc.graph(name) == first
    count = len(doc.render_source().waves)
    destination.dispatch({**receive, "mode": "waves"})
    assert len(doc.render_source().waves) > count
    assert doc.graph(name) == first
    destination.dispatch({"command": "undo"})
    assert len(doc.render_source().waves) == count
    other = destination.dispatch({**receive, "mode": "graph"})
    assert other["selected"] != name
    assert {g["id"] for g in other["graphTargets"]} == {name, other["selected"]}


def test_mac_save_inactive_document_and_fit_axes(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    graph = workspace.dispatch({"command": "transfer"})
    assert graph["analysisDirty"] and graph["graphDirty"]
    session = str(tmp_path / "analysis.mdss")
    save = {"command": "save_document", "kind": "analysis", "path": session}
    result = workspace.dispatch(save)
    assert result["kind"] == "graph" and result["analysisPath"] == session
    assert not result["analysisDirty"] and result["graphDirty"]
    assert load_session(Path(session)).datasets
    workspace.dispatch({"command": "axis", "axis": "bottom", "label": "X", "limits": [15, 32]})
    workspace.dispatch({"command": "fit_all_axes"})
    assert workspace.editor is not None
    doc = workspace.editor.document
    assert all(a.limits is None for a in doc.graph(graph["selected"]).axes)
    workspace.dispatch({"command": "undo"})
    assert any(a.limits == (15, 32) for a in doc.graph(graph["selected"]).axes)
    workspace.dispatch({"command": "resume", "value": "analysis"})
    path = str(tmp_path / "graph.mdsg")
    result = workspace.dispatch({**save, "kind": "graph", "path": path})
    assert result["graphPath"] == path and not result["hasUnsaved"]
    assert result["kind"] == "analysis" and result["path"] == session



def test_workbench_atomic_apply_discards_successes_on_later_error(tmp_path, monkeypatch):
    from copy import deepcopy

    from materials_data_studio import macos_workbench

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    workspace = Workspace()
    workspace.dispatch({"command": "analysis"})
    workspace.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    first = workspace.analysis.state.datasets[0]
    second = deepcopy(first)
    second.dataset_id = "second"
    workspace.analysis.state.datasets.append(second)
    workspace.dispatch({"command": "workbench_open"})
    ids = [first.dataset_id, second.dataset_id]
    workspace.dispatch({"command": "workbench_scope", "ids": ids})
    calls = []
    original = macos_workbench.run_recipe

    def fail_second(dataset, recipe, stop):
        calls.append(dataset.dataset_id)
        if dataset.dataset_id == "second":
            raise ValueError("Missing test column")
        return original(dataset, recipe, stop)

    monkeypatch.setattr(macos_workbench, "run_recipe", fail_second)
    recipe = {"format": "mds-analysis-recipe", "version": 1, "module": "xrd", "name": "Scale",
              "steps": [{"operation": "settings", "parameters": {"scale": 2.0}}]}
    previous = first.metadata["scale"]
    workspace.dispatch({"command": "workbench_apply", "recipe": json.dumps(recipe), "allOrNothing": True})
    wait_until(lambda: not workspace.dispatch({"command": "workbench_poll"})["workbench"]["busy"], timeout=20_000)
    assert calls == ids
    assert first.metadata["scale"] == previous
    assert any("Missing test column" in line for line in workspace.workbench.messages)


def test_graph_sidebar_actions_target_clicked_row_and_keep_waves(tmp_path, monkeypatch):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    workspace = Workspace()
    workspace.dispatch({"command": "graph"})
    workspace.dispatch({"command": "graph_command", "source": "Make/N=5 signal"})
    for name in ("First", "Second"):
        workspace.dispatch({"command": "graph_command", "source": f"Display /N={name} signal"})
    workspace.dispatch({"command": "select", "value": "Second"})
    copied = workspace.dispatch({"command": "graph_duplicate", "id": "First"})
    assert copied["selected"] == "First_copy"
    again = workspace.dispatch({"command": "graph_duplicate", "id": "First"})
    assert again["selected"] == "First_copy_2"
    removed = workspace.dispatch({"command": "graph_delete", "id": "First"})
    assert removed["selected"] == "First_copy_2"
    assert [item["id"] for item in removed["items"]] == ["Second", "First_copy", "First_copy_2"]
    restored = workspace.dispatch({"command": "undo"})
    assert restored["items"] == again["items"]
    assert workspace.dispatch({"command": "redo"})["items"] == removed["items"]
    empty = removed
    for item in removed["items"]:
        empty = workspace.dispatch({"command": "graph_delete", "id": item["id"]})
    assert not empty["selected"] and not empty["items"] and empty["preview"] is None
    assert empty["waves"] == copied["waves"]
    assert workspace.dispatch({"command": "undo"})["selected"] == "First_copy_2"
