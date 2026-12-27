"""Desktop XRD inspector interactions with synthetic patterns."""
import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QTableWidget
from tests.gui.test_xrd_peak_fitting_window import _state

from materials_data_studio.modules.xrd import gsas, le_bail_phases
from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow
from materials_data_studio.modules.xrd.peak_fitting.optimizer import fit_pattern
from materials_data_studio.modules.xrd.sequential import Strategy
from materials_data_studio.modules.xrd.sequential_dialogs import StrategyDialog


@pytest.mark.parametrize("backend", ["GSAS-II", "FullProf"])
def test_external_strategy(qtbot, backend):
    options = gsas.defaults()
    if backend == "FullProf":
        options["backend"] = backend
    strategy = Strategy(gsas=options)
    dialog = StrategyDialog(strategy, None)
    qtbot.addWidget(dialog)
    dialog.show()
    editor = dialog.external
    assert editor and editor.backend == backend
    assert not dialog.matrix.isVisible() and editor.tabs.isVisible()
    editor.checks["Zero"].setChecked(True)
    editor.checks["b"].setChecked(False)
    dialog.external_cycles.setValue(15)
    saved = dialog.read()
    assert "Zero" in saved.gsas["refine"] and "b" not in saved.gsas["refine"]
    assert sum(s.cycles for s in saved.stages if s.enabled) == 15
    assert strategy.gsas["refine"] == ["Cell"]


def test_history_with_missing_data_and_score(qtbot):
    w = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None)
    qtbot.addWidget(w)
    w._fit_finished(fit_pattern(w._configuration()))
    w._history.extend([{"last_result": None}, dict(w._history[0], selected_dataset_id="missing")])
    expected = w._result.statistics.r_wp
    w._result = None

    def check():
        popup = QApplication.activeModalWidget()
        assert isinstance(popup, QDialog)
        grid = popup.findChild(QTableWidget)
        assert grid and grid.currentRow() == 0
        assert not grid.item(1, 0).flags() & Qt.ItemFlag.ItemIsEnabled
        popup.accept()

    QTimer.singleShot(5, check)
    w.history_button.click()
    assert w._result and w._result.statistics.r_wp == expected


def test_exclusions_and_background(qtbot):
    w = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    w.draw_button.click()
    qtbot.keyClick(w.draw_button, Qt.Key.Key_Escape)
    assert not w.draw_button.isChecked()
    w.draw_button.click()
    viewport = w.main_plot.viewport()
    center = viewport.rect().center()
    qtbot.mousePress(viewport, Qt.MouseButton.LeftButton, pos=center)
    qtbot.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=center + QPoint(60, 0))
    assert not w.draw_button.isChecked() and len(w._excluded_ranges()) == 1
    original = w.exclusions.text()
    assert "°" in w.chips.itemAt(0).widget().text()
    w.chips.itemAt(0).widget().click()
    assert not w._excluded_ranges() and not w.restore_range.isHidden()
    w.restore_range.click()
    assert w.exclusions.text() == original and w.restore_range.isHidden()
    w.exclusions.setText("invalid")
    assert w.exclusions.property("inputError") and not w.exclusion_hint.isHidden()
    w.exclusions.clear()
    assert w.exclusion_hint.isHidden() and not w.exclusions.accessibleDescription()
    w.background_mode.setCurrentIndex(1)
    w.smooth_slider.setValue(600)
    assert w.arpls_smoothness.value() == 1e6
    w.arpls_smoothness.setValue(1000)
    assert w.smooth_slider.value() == 300


def test_phase_checks_separate_from_selection(qtbot, monkeypatch):
    w = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None)
    qtbot.addWidget(w)
    models = [le_bail_phases.geometry(name, "P m -3 m", [a, a, a, 90, 90, 90]) for name, a in (("A", 4), ("B", 5))]
    monkeypatch.setattr(le_bail_phases, "edit_phases", lambda *args: models)
    w.phase_edit.click()
    w.phase_list.setCurrentRow(1)
    assert len(w.models) == 2
    w.phase_list.item(0).setCheckState(Qt.CheckState.Unchecked)
    assert w.models == models[1:]
    w.phase_list.item(1).setCheckState(Qt.CheckState.Unchecked)
    assert not w.run_button.isEnabled()
    w.phase_list.item(0).setCheckState(Qt.CheckState.Checked)
    assert w.run_button.isEnabled() and w.models == models[:1]
    qtbot.waitUntil(lambda: not w._preview_active, timeout=10000)


def test_keyboard_and_engine_state(qtbot):
    w = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    qtbot.keyClick(w.methods[1], Qt.Key.Key_Space)
    assert w.intensity_mode.currentData() == "cif_ratio"
    w.engine.engine.setCurrentIndex(2)
    assert w.methods[0].isChecked() and not w.methods[1].isEnabled()
    assert w.background_mode.isHidden()
    w._set_fitting(True)
    assert not w.draw_button.isEnabled() and not w.history_button.isEnabled()
    w._set_fitting(False)
    w.engine.engine.setCurrentIndex(0)
    assert w.methods[1].isEnabled()
    w.resize(854, 480)
    qtbot.waitUntil(lambda: not w.results_drawer.toggle.isChecked())
    assert w.settings_scroll.horizontalScrollBar().maximum() == 0


@pytest.mark.parametrize(("sizes", "width"), [([430, 890], 320), ([900, 360], 360)])
def test_initial_inspector_width(qtbot, sizes, width):
    window = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None, saved_state={"splitter_sizes": sizes})
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    left, plot = window.splitter.sizes()
    assert left == max(width, window.steps.minimumSizeHint().width()) and plot > left
    window.splitter.setSizes([390, 900])
    window.hide()
    window.show()
    assert window.splitter.sizes()[0] == 390


def test_reflection_tooltip_does_not_change_auto_range(qtbot):
    w = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    view = w.main_plot.getViewBox()
    bounds = view.childrenBounds()[1]
    assert bounds is not None
    w.reflection_hover.setText("110")
    w.reflection_hover.show()
    for y in (-1e9, 1e9):
        w.reflection_hover.setPos(30, y)
        assert view.childrenBounds()[1] == bounds
