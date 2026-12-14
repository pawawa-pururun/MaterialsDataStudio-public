"""Compare Windows desktop and Swift service plot inputs for identical measurements."""

from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pytest

from materials_data_studio.macos_workspace import Workspace
from materials_data_studio.modules.mpms.widget import MpmsWidget
from materials_data_studio.modules.ppms.generic_widget import GenericPpmsWidget
from materials_data_studio.modules.ppms.heat_capacity_widget import HeatCapacityWidget
from materials_data_studio.modules.ppms.resistivity_widget import ResistivityWidget
from materials_data_studio.modules.xrd.widget import XrdWidget

DEMO = Path(__file__).resolve().parents[2] / "docs" / "demo_data"


def assert_plot_equal(left, right):
    assert replace(left, curves=[]) == replace(right, curves=[])
    assert left.curves
    for actual, expected in zip(left.curves, right.curves, strict=True):
        for key, value in asdict(expected).items():
            np.testing.assert_equal(asdict(actual)[key], value, err_msg=key)


@pytest.mark.parametrize(("filename", "desktop"), [
    ("mpms_mt_demo.dc.dat", MpmsWidget),
    ("mpms_mh_demo.dc.dat", MpmsWidget),
    ("ppms_heat_capacity_demo.dat", HeatCapacityWidget),
    ("ppms_resistivity_demo.dat", ResistivityWidget),
    ("ppms_custom_demo.dat", GenericPpmsWidget),
    ("xrd_observed.xy", XrdWidget),
])
def test_plot_inputs_match(qtbot, tmp_path, monkeypatch, filename, desktop):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    worker = Workspace()
    worker.dispatch({"command": "analysis"})
    worker.dispatch({"command": "module", "value": filename.split("_")[0]})
    worker.dispatch({"command": "import", "path": str(DEMO / filename)})
    assert worker.analysis is not None
    mac = worker.analysis.active_analysis()
    qt = desktop(deepcopy(worker.analysis.state))
    qtbot.addWidget(qt)
    qt.refresh()
    mac.refresh()
    if desktop is MpmsWidget:
        for view in (mac, qt):
            view.tabs.setCurrentIndex(int("_mh_" in filename))
            view.refresh_plot()
        assert_plot_equal(mac.current_spec, qt.current_spec)
    elif desktop is HeatCapacityWidget:
        assert mac.plot_tabs.count() == qt.plot_tabs.count()
        for index in range(mac.plot_tabs.count()):
            for view in (mac, qt):
                view.plot_tabs.setCurrentIndex(index)
                view.refresh_plot()
            assert_plot_equal(mac.current_spec, qt.build_plot_spec())
    else:
        assert_plot_equal(mac.current_spec, qt.build_plot_spec())


def test_peak_fit_inputs_match(qtbot, tmp_path, monkeypatch):
    from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    worker = Workspace()
    worker.dispatch({"command": "analysis"})
    worker.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    worker.dispatch({"command": "import", "path": str(DEMO / "demo_phase.cif"), "options": {
        "minimum": 6, "maximum": 95, "wavelength": 1.540598, "radiation": "Custom", "broadened": True, "width": 0.12,
    }})
    assert worker.analysis is not None
    qt = XrdPeakFittingWindow(deepcopy(worker.analysis.state), apply_callback=lambda *_: None)
    qtbot.addWidget(qt)
    worker.dispatch({"command": "peak_fit_open"})
    assert worker.fit is not None
    mac = worker.fit.window
    for view in (qt, mac):
        view.le_bail_cycles.setValue(2)
        view._background_ready = True
        view.exclusions.setText("25-27")
    actual = asdict(mac._configuration())
    for key, value in asdict(qt._configuration()).items():
        np.testing.assert_equal(actual[key], value, err_msg=key)

    from materials_data_studio.modules.xrd.peak_fitting.optimizer import fit_pattern

    left, right = fit_pattern(mac._configuration()), fit_pattern(qt._configuration())
    np.testing.assert_array_equal(left.calculated, right.calculated)
    np.testing.assert_array_equal(left.residual, right.residual)
    assert left.statistics == right.statistics
    assert left.parameters == right.parameters
    for view, result in ((mac, left), (qt, right)):
        view._result = result
        view._refresh_plots()
    np.testing.assert_array_equal(mac.main_plot.curves[1].y, right.calculated)
    np.testing.assert_array_equal(mac.residual_plot.curves[0].y, right.observed - right.calculated)
    assert mac._preview_groups and len(mac._preview_groups) == qt.reflection_table.rowCount()
    for row, group in enumerate(mac._preview_groups):
        assert tuple(qt.reflection_table.item(row, col).text() for col in range(1, 12)) == mac._reflection_values(group)
    mac._reset_initial()
    qt._reset_fit_inputs()
    reset = asdict(mac._configuration())
    for key, value in asdict(qt._configuration()).items():
        np.testing.assert_equal(reset[key], value, err_msg=key)


def test_zoomed_analysis_pixels_match_desktop(qtbot, tmp_path, monkeypatch):
    import base64

    from PySide6.QtGui import QImage

    from materials_data_studio.plotting.pyqtgraph_backend import create_plot_widget, render_plot

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    worker = Workspace()
    worker.dispatch({"command": "analysis"})
    state = worker.dispatch({"command": "import", "path": str(DEMO / "xrd_observed.xy")})
    info = state["plotInfo"]
    assert info["renderer"] == "pyqtgraph"
    bounds = [22., 42., -50., 4400.]
    zoom = worker.dispatch({"command": "plot_redraw", "token": info["token"],
                            "ranges": [bounds], "legend": True, "grid": [True, False]})
    assert zoom["plotInfo"]["axes"][0][4:] == bounds
    assert worker.analysis is not None
    desktop = XrdWidget(deepcopy(worker.analysis.state))
    qtbot.addWidget(desktop)
    desktop.refresh()
    reference = create_plot_widget(cursor=False, analysis_legend=True)
    qtbot.addWidget(reference)
    reference.resize(1000, 710)
    reference.show()
    render_plot(reference, desktop.build_plot_spec())
    reference.getViewBox().setRange(xRange=bounds[:2], yRange=bounds[2:], padding=0)
    reference.showGrid(x=True, y=False)
    reference.grab()
    reference.getPlotItem().layout.activate()
    image = QImage.fromData(base64.b64decode(zoom["preview"]))
    assert image == reference.grab().toImage().convertToFormat(image.format())
