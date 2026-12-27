from __future__ import annotations

import importlib.util

import numpy as np
import pytest

from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.modules.xrd.cif_backend import UnitCell
from materials_data_studio.modules.xrd.peak_fitting.profile import (
    pseudo_voigt_profile,
)
from materials_data_studio.modules.xrd.peak_fitting.reflections import (
    d_spacing,
    shifted_two_theta,
)

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("pyqtgraph") is None,
    reason="Qt GUI dependencies are not installed",
)

CIF_TEXT = """data_phase
_symmetry_space_group_name_H-M 'P m -3 m'
_cell_length_a 4
_cell_length_b 4
_cell_length_c 4
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
X1 Na 0 0 0
"""


def _state() -> ProjectState:
    cell = UnitCell(4, 4, 4, 90, 90, 90)
    wavelength = 1.540598
    hkls = ((1, 1, 0), (1, 1, 1), (2, 0, 0))
    spacings = [d_spacing(hkl, cell) for hkl in hkls]
    positions = [shifted_two_theta(value, wavelength) for value in spacings]
    intensities = [100.0, 60.0, 30.0]
    x = np.linspace(20, 70, 1800)
    y = np.full_like(x, 8.0)
    for position, area in zip(positions, (700.0, 400.0, 200.0), strict=True):
        y += area * pseudo_voigt_profile(x, position + 0.08, 0.28, 0.3)
    state = ProjectState()
    state.add_dataset(
        Dataset(
            "Observed",
            ModuleType.XRD,
            {"x": x, "intensity": y},
            metadata={
                "source_axis": "two_theta",
                "wavelength_a": wavelength,
                "normalization": "none",
                "scale": 1.0,
                "offset": 0.0,
                "background_enabled": False,
            },
        )
    )
    state.add_dataset(
        Dataset(
            "Phase",
            ModuleType.XRD,
            {"x": np.asarray(positions), "intensity": np.asarray(intensities)},
            source_filename="phase.cif",
            source_bytes=CIF_TEXT.encode(),
            metadata={
                "source_axis": "two_theta",
                "wavelength_a": wavelength,
                "normalization": "none",
                "scale": 1.0,
                "offset": 0.0,
                "background_enabled": False,
                "is_simulated_phase": True,
                "edited_cif": CIF_TEXT,
                "fwhm_deg": 0.2,
                "profile_step_deg": 0.01,
                "two_theta_range": [20.0, 70.0],
                "stick_two_theta_deg": positions,
                "stick_intensity": intensities,
                "stick_hkl_labels": [
                    "(1 1 0)",
                    "(1 1 1)",
                    "(2 0 0)",
                ],
                "stick_d_spacing_a": spacings,
            },
        )
    )
    return state


def test_saved_configuration_is_previewed_once_after_restore(qtbot, monkeypatch):
    import materials_data_studio.modules.xrd.peak_fitting.fitting_window as module

    state = _state()
    original = state.datasets[0].array("intensity").copy()
    first = module.XrdPeakFittingWindow(state, apply_callback=lambda *args: None)
    qtbot.addWidget(first)
    saved = first.serialize_state()
    saved.update(fit_range=[25., 60.], excluded_ranges=[[30., 31.]],
                 grouping_factor=1.2, le_bail_cycles=12, weighting="poisson", alpha2_ratio=.4)
    saved["parameters"]["zero_shift"]["value"] = .12
    calls = []
    preview = module.preview_pattern
    def tracked(configuration):
        calls.append(configuration)
        return preview(configuration)
    monkeypatch.setattr(module, "preview_pattern", tracked)
    window = module.XrdPeakFittingWindow(state, apply_callback=lambda *args: None, saved_state=saved)
    qtbot.addWidget(window)
    assert len(calls) == 1
    assert (window.fit_min.value(), window.fit_max.value()) == (25., 60.)
    assert window._excluded_ranges() == ((30., 31.),)
    assert window._current_table_parameters()["zero_shift"].value == pytest.approx(.12)
    qtbot.wait(160)
    assert len(calls) == 1
    calls.clear()
    window.restore_state(saved)
    assert len(calls) == 1
    assert not window._restoring and not window._updating_range
    window.full_range.click()
    assert len(calls) == 2
    assert (window.fit_min.value(), window.fit_max.value()) == (20., 70.)
    np.testing.assert_array_equal(state.datasets[0].array("intensity"), original)


def test_malformed_saved_range_releases_restore_guards(qtbot):
    from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow

    window = XrdPeakFittingWindow(_state(), apply_callback=lambda *args: None)
    qtbot.addWidget(window)
    window.restore_state({"fit_range": ["invalid", 60.]})
    assert not window._restoring and not window._updating_range
    window.fit_min.setValue(25.)
    assert window._configuration().fit_range[0] == 25.


def test_restore_different_dataset_resets_background_and_old_result(qtbot):
    from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow
    from materials_data_studio.modules.xrd.peak_fitting.optimizer import fit_pattern

    state = _state()
    observed = state.datasets[0]
    observed.processed_data["background"] = np.zeros_like(observed.array("intensity"))
    observed.metadata["background_enabled"] = True
    window = XrdPeakFittingWindow(state, apply_callback=lambda *args: None)
    qtbot.addWidget(window)
    window._result = fit_pattern(window._configuration())
    saved = window.serialize_state()
    saved["last_result"] = None
    other = Dataset("Other generated observation", ModuleType.XRD, dict(observed.raw_data),
                    processed_data=dict(observed.processed_data), metadata=dict(observed.metadata))
    state.datasets.append(other)
    window._populate_datasets()
    saved["selected_dataset_id"] = other.dataset_id
    window.restore_state(saved)
    assert window._result is None
    assert window._dataset() is other
    assert window.run_button.isEnabled()


def test_peak_fitting_entry_window_worker_repeat_and_state(
    qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    import materials_data_studio.modules.xrd.peak_fitting.fitting_window as fitting_module
    from materials_data_studio.modules.xrd.widget import XrdWidget

    state = _state()
    widget = XrdWidget(state)
    qtbot.addWidget(widget)
    assert widget.open_peak_fitting_button.isEnabled()
    widget.open_peak_fitting_button.click()
    window = widget._peak_fitting_window
    assert window is not None
    qtbot.addWidget(window)
    assert window.isVisible()
    assert window.dataset_combo.count() == 1
    assert window.phase_combo.count() == 1
    assert "zero_shift" in window._parameter_rows
    assert window.background_mode.count() == 2
    assert window.background_mode.currentData() == "current"
    assert window.reflection_table.rowCount() == 3
    area_row = window._parameter_rows["area_1"]
    assert window.parameter_table.cellWidget(area_row, 0) is None
    assert window.parameter_table.item(area_row, 0).text() == "Reflection Groups"
    area_checkbox = window.reflection_table.cellWidget(0, 0)
    assert area_checkbox is not None
    area_checkbox.setChecked(False)
    assert not window._configuration().parameters["area_1"].refine
    area_checkbox.setChecked(True)
    first_window = window
    widget.open_peak_fitting_button.click()
    assert widget._peak_fitting_window is first_window

    class CapturingPool:
        def __init__(self) -> None:
            self.started = []

        def start(self, worker) -> None:  # type: ignore[no-untyped-def]
            self.started.append(worker)

    assert window.run_button.isEnabled()
    original_raw = window._dataset().array("intensity").copy()
    window.background_mode.setCurrentIndex(1)
    assert np.any(window._configuration().current_background)
    assert window.run_button.isEnabled()
    assert window.splitter.widget(0) is window.steps
    assert window.reset_button.x() < window.save_button.x() < window.figure_button.x()
    assert window.serialize_state()["splitter_sizes"] == window.splitter.sizes()[::-1]
    assert not window._dataset().metadata["background_enabled"]
    assert np.array_equal(window._dataset().array("intensity"), original_raw)
    dataset_ids = [dataset.dataset_id for dataset in state.datasets]
    pool = CapturingPool()
    monkeypatch.setattr(
        fitting_module.QThreadPool,
        "globalInstance",
        staticmethod(lambda: pool),
    )
    window._run_fit()
    assert len(pool.started) == 1
    assert window.run_button.isEnabled()
    assert window.run_button.text() == "Stop Fit"
    assert not window.run_button.icon().isNull()
    assert window.run_button.property("buttonRole") == "stop"
    assert window.run_button.property("primary") is False
    assert window.parameter_table.isVisible()
    assert window.parameter_table.columnWidth(1) > window.parameter_table.columnWidth(0)
    assert (
        window.parameter_table.horizontalHeaderItem(3).text()
        == "Standard error"
    )
    pool.started[0].run()
    assert window._result is not None
    assert window._result.statistics.success
    assert [dataset.dataset_id for dataset in state.datasets] == dataset_ids
    assert window.run_button.isEnabled()
    assert window.run_button.property("actionKind") == "run" and not window.run_button.icon().isNull()
    assert window.run_button.text() == "Run Fit"
    assert window.run_button.property("buttonRole") == "primary"
    assert window.run_button.property("primary") is True
    assert window.apply_button.isEnabled()
    assert window.undo_fit_button.isEnabled()
    assert window.reflection_table.rowCount() == 3
    assert "Cycle" in window.progress_details.toPlainText()
    zero_row = window._parameter_rows["zero_shift"]
    assert window.parameter_table.item(zero_row, 3).text() != "—"

    previous_position = window._preview_groups[0].fitted_two_theta_deg
    window.parameter_table.item(zero_row, 2).setText("0.25")
    window._refresh_plots()
    assert window._preview_groups[0].fitted_two_theta_deg == pytest.approx(
        previous_position + 0.17
    )
    assert not window.apply_button.isEnabled()

    window._run_fit()
    assert len(pool.started) == 2
    pool.started[1].run()
    assert window._result is not None
    assert [dataset.dataset_id for dataset in state.datasets] == dataset_ids
    window.undo_fit_button.click()
    assert window._result is None
    assert float(window.parameter_table.item(zero_row, 2).text()) == pytest.approx(
        0.25
    )
    assert not window.undo_fit_button.isEnabled()
    saved = window.serialize_state()
    assert saved["selected_dataset_id"] == state.datasets[0].dataset_id
    assert saved["last_result"] is None
    assert saved["le_bail_cycles"] == 20


def test_peak_fitting_reflections_follow_fit_and_excluded_ranges_immediately(
    qtbot,
) -> None:  # type: ignore[no-untyped-def]
    from materials_data_studio.modules.xrd.widget import XrdWidget

    state = _state()
    widget = XrdWidget(state)
    qtbot.addWidget(widget)
    widget.open_peak_fitting_button.click()
    window = widget._peak_fitting_window
    assert window is not None
    qtbot.addWidget(window)
    positions = state.datasets[1].metadata["stick_two_theta_deg"]

    window.fit_min.setValue(float(positions[1] - 0.01))
    assert window.reflection_table.rowCount() == 2
    window.exclusions.setText(
        f"{float(positions[1] - 0.02):.8g}-{float(positions[1] + 0.02):.8g}"
    )
    assert window.reflection_table.rowCount() == 1
    assert "2 0 0" in window.reflection_table.item(0, 3).text()


def test_peak_fitting_reset_requires_confirmation(
    qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWidgets import QMessageBox

    from materials_data_studio.modules.xrd.widget import XrdWidget

    widget = XrdWidget(_state())
    qtbot.addWidget(widget)
    widget.open_peak_fitting_button.click()
    window = widget._peak_fitting_window
    assert window is not None
    qtbot.addWidget(window)
    window.exclusions.setText("30-31")

    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.No),
    )
    window._reset_initial()
    assert window.exclusions.text() == "30-31"

    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *args, **kwargs: QMessageBox.StandardButton.Yes),
    )
    window._reset_initial()
    assert window.exclusions.text() == ""


def test_peak_fitting_stop_requests_cooperative_cancellation(
    qtbot, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    import materials_data_studio.modules.xrd.peak_fitting.fitting_window as fitting_module
    from materials_data_studio.modules.xrd.widget import XrdWidget

    widget = XrdWidget(_state())
    qtbot.addWidget(widget)
    widget.open_peak_fitting_button.click()
    window = widget._peak_fitting_window
    assert window is not None
    qtbot.addWidget(window)

    class CapturingPool:
        def __init__(self) -> None:
            self.started = []

        def start(self, worker) -> None:  # type: ignore[no-untyped-def]
            self.started.append(worker)

    assert window.run_button.isEnabled()
    original_raw = window._dataset().array("intensity").copy()
    window.background_mode.setCurrentIndex(1)
    assert np.any(window._configuration().current_background)
    assert window.run_button.isEnabled()
    assert not window._dataset().metadata["background_enabled"]
    assert np.array_equal(window._dataset().array("intensity"), original_raw)
    pool = CapturingPool()
    monkeypatch.setattr(
        fitting_module.QThreadPool,
        "globalInstance",
        staticmethod(lambda: pool),
    )
    window._run_fit()
    window._run_or_stop_fit()
    assert window.run_button.text() == "Stopping…"
    assert not window.run_button.icon().isNull()
    assert window.run_button.property("buttonRole") == "stop"
    assert not window.run_button.isEnabled()
    pool.started[0].run()
    assert window._result is None
    assert window.run_button.property("actionKind") == "run" and not window.run_button.icon().isNull()
    assert window.run_button.text() == "Run Fit"
    assert "cancelled" in window.status.toPlainText()


def test_peak_fitting_button_explains_missing_phase(qtbot) -> None:  # type: ignore[no-untyped-def]
    from materials_data_studio.modules.xrd.widget import XrdWidget

    state = _state()
    state.datasets.pop()
    widget = XrdWidget(state)
    qtbot.addWidget(widget)
    assert widget.open_peak_fitting_button.isEnabled()
    assert "space group" in widget.peak_fitting_availability.text()



def test_peak_fit_plot_header_and_narrow_settings(qtbot):
    from PySide6.QtWidgets import QScrollArea

    from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow

    window = XrdPeakFittingWindow(_state(), apply_callback=lambda *args: None)
    qtbot.addWidget(window)
    window.show()
    window.splitter.setSizes([1, 1000])
    qtbot.wait(10)
    scroll = window.steps.findChild(QScrollArea)
    assert scroll is not None
    assert scroll.horizontalScrollBar().maximum() == 0
    assert window.steps.isAncestorOf(window.background_fields)
    assert window.steps.isAncestorOf(window.phase_combo)
    before = tuple(window.main_plot.getPlotItem().items)
    legend = window.plot_header.legend_action
    legend.trigger()
    assert not window.main_plot.getPlotItem().legend.isVisible()
    assert tuple(window.main_plot.getPlotItem().items) == before
    legend.trigger()
    assert window.main_plot.getPlotItem().legend.isVisible()
    focus = window.plot_header.focus_action
    focus.trigger()
    assert window.steps.isHidden()
    focus.trigger()
    assert not window.steps.isHidden()


def test_peak_fit_uses_raw_counts_before_main_background(qtbot):
    from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow

    state = _state()
    observed = state.datasets[0]
    raw = observed.array("intensity").copy()
    observed.processed_data["background"] = np.full_like(raw, 4.)
    observed.metadata["background_enabled"] = True
    window = XrdPeakFittingWindow(state, apply_callback=lambda *args: None)
    qtbot.addWidget(window)
    config = window._configuration()
    np.testing.assert_array_equal(config.y, raw)
    assert not np.any(config.current_background)
    assert observed.metadata["background_enabled"]


def test_fit_snapshot_progress_and_restore(qtbot):
    from materials_data_studio.modules.xrd.peak_fitting.export import FIT_ARRAY_FIELDS
    from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow
    from materials_data_studio.modules.xrd.peak_fitting.optimizer import fit_pattern

    window = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None)
    qtbot.addWidget(window)
    expected = fit_pattern(window._configuration())
    window._run_fit()
    assert window.progress_bar.maximum() == 0
    qtbot.waitUntil(lambda: window._fit_worker is None, timeout=30000)
    assert window.progress_bar.value() == 100
    assert "Generating reflections" in window.progress_details.toPlainText()
    saved = window.serialize_state()
    assert saved["last_result"] is window.serialize_state()["last_result"]
    assert saved["last_result"] is window._history[-1]["last_result"]
    window.restore_state(saved)
    actual = window._result
    assert actual is not None
    for name in FIT_ARRAY_FIELDS:
        np.testing.assert_array_equal(getattr(actual, name), getattr(expected, name))
    assert actual.statistics.r_wp == expected.statistics.r_wp
    assert {k: v.value for k, v in actual.parameters.items()} == {
        k: v.value for k, v in expected.parameters.items()
    }


def test_history_notification_does_not_reschedule_itself(qtbot):
    from materials_data_studio.ui.main_window import MainWindow

    state = _state()
    main = MainWindow(state)
    qtbot.addWidget(main)
    history = main.undo_history
    for offset in (1.0, 2.0):
        state.datasets[0].metadata["offset"] = offset
        state.modified = True
        token = state.change_token
        history.checkpoint(force=False)
        history.checkpoint(force=False)
        assert state.modified and state.change_token == token
    assert main.undo_stack.count() == 2
    main.undo_stack.undo()
    assert state.datasets[0].metadata["offset"] == 1.0
    main.undo_stack.redo()
    assert state.datasets[0].metadata["offset"] == 2.0
    history.mark_clean()
    assert not state.modified
