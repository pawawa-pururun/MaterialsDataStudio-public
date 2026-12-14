from pathlib import Path
from typing import Any, cast

import numpy as np
from PySide6.QtWidgets import QPushButton

from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.core.session import load_session, save_session
from materials_data_studio.modules.ppms.heat_capacity_widget import HeatCapacityWidget
from materials_data_studio.ui.analysis_canvas import ResultsDrawer
from materials_data_studio.ui.file_dialogs import QFileDialog


def test_heat_fit_curve_survives_clear_and_tracks_units(qtbot: Any, tmp_path: Path, monkeypatch: Any):
    temperature = np.linspace(2., 20., 72)
    cp = temperature * (0.07 + 0.003 * temperature**2)
    source = Dataset("Synthetic heat capacity", ModuleType.PPMS, {
        "temperature_k": temperature, "field_oe": np.zeros_like(temperature),
        "cp_raw_uj_k": cp * 100., "cp_raw_error_uj_k": np.ones_like(temperature),
    }, metadata={"ppms_kind": "heat_capacity", "sample_mass_mg": 10., "molar_mass_g_mol": 100.})
    state = ProjectState([source])
    widget = HeatCapacityWidget(state)
    qtbot.addWidget(widget)
    widget.resize(1140, 670)
    widget.show()
    source = widget.dataset_list.current_dataset()
    assert source is not None
    widget.low_min.setValue(3.)
    widget.low_max.setValue(15.)
    widget.show_low_residual.setChecked(True)
    widget.unit.setCurrentIndex(1)
    widget._run_low_fit()
    saved = next(dataset for dataset in state.datasets if dataset.metadata.get("fit_model") == "low_temperature")
    assert widget.dataset_list.current_dataset() is source
    t = np.asarray(saved.array("temperature_k"), dtype=float)
    expected = t * (0.07 + 0.003 * t**2)
    assert min(t) >= 3. and max(t) <= 15.
    for mode, x, y in (("cp_t", t, expected), ("cp_over_t", t**2, expected/t),
                       ("cp_over_t_linear", t, expected/t)):
        fit = next(curve for curve in widget.build_plot_spec(mode).curves if curve.label == saved.display_name)
        np.testing.assert_allclose(fit.x, x)
        np.testing.assert_allclose(fit.y, y, atol=3.e-4)

    widget.plot_tabs.setCurrentIndex(1)
    drawer = widget.findChild(ResultsDrawer)
    assert drawer is not None and drawer.toggle.isChecked()
    table = widget.low_result.table
    assert table.horizontalHeaderItem(2).text() == "Std. error"
    assert table.item(0, 0).text() == "γ"
    assert float(table.item(0, 1).text()) == 0.07
    assert table.item(0, 3).text() == "J mol⁻¹ K⁻²"
    widget.ct_plot.setXRange(20., 175., padding=0)
    qtbot.waitUntil(lambda: widget.residual_widget.isVisible())
    widget.resize(1060, 610)
    qtbot.waitUntil(lambda: widget.residual_widget.getViewBox().height() >= 70.)
    upper, lower = widget.ct_plot.getViewBox(), widget.residual_widget.getViewBox()
    np.testing.assert_allclose(upper.viewRange()[0], lower.viewRange()[0])
    widget.residual_widget.setXRange(0., 300., padding=0)
    np.testing.assert_allclose(upper.viewRange()[0], lower.viewRange()[0])
    np.testing.assert_allclose(
        [upper.sceneBoundingRect().left(), upper.sceneBoundingRect().width()],
        [lower.sceneBoundingRect().left(), lower.sceneBoundingRect().width()], atol=1.,
    )

    log_path = tmp_path / "analysis.log"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(log_path), ""))
    for index in range(drawer.header.count()):
        button = drawer.header.itemAt(index).widget()
        if isinstance(button, QPushButton) and button.accessibleName() == "Export Analysis Log":
            button.click()
            break
    assert "[low_temperature]" in log_path.read_text(encoding="utf-8")

    widget._clear_fit("low_temperature", "low_t_fit")
    assert "low_temperature" not in source.analysis_results
    assert widget.low_result.table.rowCount() == 0
    assert not widget.residual_widget.isVisible()
    assert any(curve.label == saved.display_name for curve in widget.build_plot_spec().curves)
    path = tmp_path / "fit.mdss"
    save_session(state, path)
    restored = next(dataset for dataset in load_session(path).datasets if dataset.dataset_id == saved.dataset_id)
    np.testing.assert_array_equal(restored.array("temperature_k"), t)


def test_transport_fit_keeps_physical_units_when_plot_mode_changes(qtbot: Any, tmp_path: Path):
    from materials_data_studio.modules.ppms.resistivity_widget import ResistivityWidget

    path = tmp_path / "synthetic-transport.dat"
    t = np.linspace(20., 100., 40)
    values = np.exp(1.6 + 28. / t)
    rows = "\n".join(f"{i},{temp},{0},{value:.12g}" for i, (temp, value) in enumerate(zip(t, values, strict=True)))
    path.write_text(
        "[Header]\nINFO,Ohm,Sample1 Units\n"
        "[Data]\nTime Stamp (sec),Temperature (K),Magnetic Field (Oe),Bridge 1 Resistance (Ohms)\n" + rows,
        encoding="utf-8",
    )
    state = ProjectState()
    widget = ResistivityWidget(state)
    qtbot.addWidget(widget)
    widget.import_files([path])
    widget.display_mode.setCurrentIndex(widget.display_mode.findData("arrhenius"))
    widget.arrhenius_x.setCurrentIndex(widget.arrhenius_x.findData("thousand"))
    widget._run_fit()

    fit_dataset = next(dataset for dataset in state.datasets if dataset.metadata.get("fit_model"))
    fit_t = np.asarray(fit_dataset.array("temperature_k"), dtype=float)
    residual = cast(Any, widget.residual_widget)._materials_plot_spec
    assert residual.x_label == widget.build_plot_spec().x_label == "1000/T (K⁻¹)"
    np.testing.assert_allclose(residual.curves[0].x, 1000. / t)
    fit = next(curve for curve in widget.build_plot_spec().curves if curve.label == fit_dataset.display_name)
    np.testing.assert_allclose(fit.y, 1.6 + 28. / fit_t)
    table = widget.fit_result.table
    assert table.item(0, 0).text() == "Activation energy"
    assert table.item(0, 3).text() == "eV"
    assert table.item(2, 3).text() == "Ω"
    assert table.item(3, 3).text() == "K"
    widget._reset_fit()
    assert fit_dataset in state.datasets
    widget.display_mode.setCurrentIndex(widget.display_mode.findData("normal"))
    fit = next(curve for curve in widget.build_plot_spec().curves if curve.label == fit_dataset.display_name)
    np.testing.assert_allclose(fit.y, np.exp(1.6 + 28. / fit_t))
    widget.plot_tabs.setCurrentIndex(1)
    assert all(curve.label != fit_dataset.display_name for curve in widget.build_plot_spec().curves)


def test_mpms_chi_times_temperature_plot(qtbot: Any) -> None:
    from materials_data_studio.modules.mpms.widget import MpmsWidget

    temperature = np.linspace(10., 100., 24)
    moment = np.full_like(temperature, 0.02)
    field = np.full_like(temperature, 100.)
    source = Dataset("Synthetic magnetic data", ModuleType.MPMS, {
        "temperature_k": temperature, "moment_emu": moment, "field_oe": field,
    }, metadata={"sample_weight_mg": 10., "molar_mass_g_mol": 100.})
    widget = MpmsWidget(ProjectState([source]))
    qtbot.addWidget(widget)
    assert [widget.mt_mode.itemData(i) for i in range(widget.mt_mode.count())] == [
        "moment", "chi", "chi_t", "chi_inverse",
    ]
    assert widget.mt_mode.currentData() == "chi_inverse"
    widget.mt_mode.setCurrentIndex(widget.mt_mode.findData("chi_t"))
    spec = widget._mt_spec()
    assert spec.y_label == "χT (emu·K/mol/Oe)"
    np.testing.assert_allclose(spec.curves[0].y, moment * temperature / (field * 0.0001))


def test_send_empty_plot_to_igor_shows_status(qtbot: Any, monkeypatch: Any) -> None:
    from materials_data_studio.integrations.igor import IgorTransferService
    from materials_data_studio.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)

    def unexpected_send(*args: object, **kwargs: object) -> None:
        raise AssertionError("An empty graph should not launch Igor Pro.")

    monkeypatch.setattr(IgorTransferService, "send", unexpected_send)
    window.send_to_igor_action.trigger()
    assert "no interactive plot" in window.statusBar().currentMessage()
