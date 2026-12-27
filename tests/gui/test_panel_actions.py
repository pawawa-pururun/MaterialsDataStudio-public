"""Panel state, action scope and bilingual interaction regressions."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.settings import create_settings
from materials_data_studio.ui.action_layout import ActionBar, DiagnosticLabel, button_role
from materials_data_studio.ui.localization import JA, set_language, translate_tree
from materials_data_studio.ui.panels import CardCollapse, install_settings_panel
from materials_data_studio.ui.settings_actions import ExecutionFooter
from materials_data_studio.ui.workspace_layout import (
    WorkspaceSplitter,
    install_workspace,
    set_residual_available,
    with_residual_controls,
)


def test_fold_preserves_conditionally_hidden_rows_and_keyboard_state(qtbot: Any):
    card = QGroupBox("Analysis")
    card.setProperty("settingsKey", "fold-test")
    card.setProperty("sectionSource", "Analysis")
    form = QFormLayout(card)
    kept, conditional = QPushButton("Run Fit"), QPushButton("Internal")
    form.addRow(kept)
    form.addRow(conditional)
    form.setRowVisible(conditional, False)
    control = CardCollapse(card)
    qtbot.addWidget(card)
    card.show()
    qtbot.wait(10)
    assert kept.isVisible() and conditional.isHidden()
    caption = control.toggle.mapTo(card, QPoint(54, control.toggle.height() // 2))
    assert card.childAt(caption) is control.toggle
    from PySide6.QtTest import QTest
    handle = card.windowHandle()
    assert handle is not None
    QTest.mouseClick(handle, Qt.MouseButton.LeftButton, pos=caption)
    assert control.closed and not kept.isVisible()
    qtbot.mouseClick(control.toggle, Qt.MouseButton.LeftButton)
    assert not control.closed and kept.isVisible()
    translate_tree(card, "ja")
    QTest.mouseClick(handle, Qt.MouseButton.RightButton, pos=caption)
    assert not control.closed
    QTest.mouseClick(handle, Qt.MouseButton.LeftButton, pos=caption)
    assert control.closed
    QTest.mouseClick(handle, Qt.MouseButton.LeftButton, pos=caption)
    assert kept.isVisible() and conditional.isHidden()
    translate_tree(card, "en")
    control.toggle.setFocus()
    qtbot.keyClick(control.toggle, Qt.Key.Key_Space)
    assert not kept.isVisible() and control.closed
    qtbot.keyClick(control.toggle, Qt.Key.Key_Space)
    assert kept.isVisible() and conditional.isHidden()
    control.toggle.click()
    another = QGroupBox("Analysis")
    qtbot.addWidget(another)
    another.setProperty("settingsKey", "fold-test")
    another.setProperty("sectionSource", "Analysis")
    QVBoxLayout(another).addWidget(QLabel("Preserved"))
    assert CardCollapse(another).closed
    translate_tree(card, "ja")
    assert control.toggle.accessibleName() == JA["Expand or collapse section"]


def test_settings_tabs_stay_fixed_and_export_hidden_rows_stay_hidden(qtbot: Any):
    from PySide6.QtWidgets import QSpinBox
    root = QWidget()
    QVBoxLayout(root)
    export = QGroupBox("Figure Export", root)
    form = QFormLayout(export)
    old = QSpinBox()
    form.addRow("Old width", old)
    scroll = QScrollArea()
    qtbot.addWidget(scroll)
    install_settings_panel(scroll, root, "test")
    scroll.resize(340, 250)
    scroll.show()
    tabs = scroll.findChild(QTabWidget, "SettingsNavigation")
    assert tabs is not None
    tabs.setCurrentIndex(3)
    qtbot.wait(10)
    assert scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert scroll.findChild(QLabel, "SettingsTarget").isVisible()
    assert tabs.tabBar().isVisible()
    control = export.property("sectionController")
    control.toggle.click()
    control.toggle.click()
    assert old.isHidden()
    assert len(tabs.currentWidget().findChildren(QScrollArea)) == 1


def test_center_absorbs_resize_and_focus_is_reversible(qtbot: Any):
    window = QWidget()
    qtbot.addWidget(window)
    layout = QVBoxLayout(window)
    splitter = WorkspaceSplitter(Qt.Orientation.Horizontal)
    for _ in range(3):
        panel = QWidget()
        panel.setMinimumSize(50, 50)
        splitter.addWidget(panel)
    splitter.setSizes([270, 500, 340])
    install_workspace(layout, splitter, "test")
    window.resize(1200, 600)
    window.show()
    qtbot.wait(10)
    first = splitter.sizes()
    window.resize(1500, 600)
    qtbot.wait(10)
    second = splitter.sizes()
    assert abs(second[0]-first[0]) < 3 and abs(second[2]-first[2]) < 3
    assert second[1] > first[1] + 250
    focus = next(a for a in splitter.view_actions if a.text() == "Focus plot")
    focus.trigger()
    assert splitter.widget(0).isHidden() and splitter.widget(2).isHidden()
    assert not splitter.widget(1).isHidden()
    focus.trigger()
    qtbot.wait(10)
    assert all(not splitter.widget(i).isHidden() for i in range(3))
    qtbot.mouseDClick(splitter.handle(1), Qt.MouseButton.LeftButton)
    assert splitter.sizes()[0] > 100 and splitter.sizes()[2] > 100


def test_narrow_workspace_restores_saved_sides_without_changing_selection(qtbot: Any):
    window = QWidget()
    qtbot.addWidget(window)
    layout = QVBoxLayout(window)
    splitter = WorkspaceSplitter()
    for _ in range(3):
        splitter.addWidget(QWidget())
    install_workspace(layout, splitter, "narrow-test")
    window.resize(1280, 600)
    window.show()
    qtbot.wait(10)
    splitter.panel_actions[0].setChecked(False)
    qtbot.wait(10)
    original = splitter.sizes()
    splitter.focus_action.trigger()
    qtbot.wait(10)
    assert splitter.sizes()[1] > original[1]
    splitter.focus_action.trigger()
    qtbot.wait(10)
    assert splitter.sizes() == original

    window.resize(940, 600)
    qtbot.wait(10)
    splitter.panel_actions[0].trigger()
    assert not splitter.widget(0).isHidden()
    splitter.panel_actions[1].trigger()
    assert splitter.widget(0).isHidden() and not splitter.widget(2).isHidden()
    assert splitter.widget(1).minimumWidth() >= 560
    window.resize(1280, 600)
    qtbot.wait(10)
    assert splitter.widget(0).isHidden() and not splitter.widget(2).isHidden()


def test_sticky_execution_uses_focused_section_and_respects_disabled_parent(qtbot: Any):
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    cards, calls = [], []
    for title in ("Curie-Weiss Fit", "Other Fit"):
        card = QGroupBox(title)
        row = QVBoxLayout(card)
        button = QPushButton("Run Fit")
        button_role(button, "primary", action="run")
        button.clicked.connect(lambda _checked=False, name=title: calls.append(name))
        row.addWidget(button)
        result = QPlainTextEdit()
        result.setReadOnly(True)
        row.addWidget(result)
        cards.append(card)
        layout.addWidget(card)
    footer = ExecutionFooter(cards, host)
    layout.addWidget(footer)
    host.show()
    cards[1].findChild(QPlainTextEdit).setFocus()
    qtbot.wait(10)
    assert calls == []
    footer.execute.click()
    assert calls == ["Other Fit"]
    cards[1].findChild(QPlainTextEdit).setPlainText("Asynchronous result: 42")
    assert "42" in footer.result_text
    cards[1].setEnabled(False)
    qtbot.wait(10)
    assert not footer.execute.isEnabled()
    footer.run()
    assert calls == ["Other Fit"]
    set_language("ja")
    assert footer.execute.text() == JA["Run Fit"]
    assert footer.context.text().startswith(JA["Active analysis"])
    set_language("en")


def test_residual_hidden_by_user_stays_hidden_after_refresh(qtbot: Any):
    from types import SimpleNamespace

    from PySide6.QtWidgets import QSplitter
    residual = QWidget()
    residual._materials_plot_spec = SimpleNamespace(curves=[1])
    splitter = QSplitter(Qt.Orientation.Vertical)
    splitter.addWidget(QWidget())
    splitter.addWidget(residual)
    host = with_residual_controls(splitter, residual, "test")
    qtbot.addWidget(host)
    host.resize(500, 600)
    host.show()
    toggle = residual.property("mdsResidualToggle")
    toggle.trigger()
    set_residual_available(residual, True)
    assert residual.isHidden()
    toggle.trigger()
    assert not residual.isHidden()
    set_residual_available(residual, False)
    assert residual.isHidden() and not toggle.isEnabled()


def test_diagnostics_translate_hints_but_preserve_dataset_names(qtbot: Any):
    label = DiagnosticLabel("Import or drop measurement files to begin.")
    qtbot.addWidget(label)
    translate_tree(label, "ja")
    assert label.full_text == JA["Import or drop measurement files to begin."]
    label.setText("Data")  # A user's filename, not a UI label.
    translate_tree(label, "ja")
    assert label.full_text == "Data"
    translate_tree(label, "en")
    assert label.full_text == "Data"


def test_main_window_pinned_actions_remain_inside_small_viewport(qtbot: Any):
    from materials_data_studio.ui.main_window import MainWindow
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(940, 490)
    window.show()
    mpms = window._ensure_module_widget(1)
    window.module_tabs.setCurrentIndex(1)
    mpms.splitter.panel_actions[1].setChecked(True)
    tabs = mpms.findChild(QTabWidget, "SettingsNavigation")
    tabs.setCurrentIndex(2)
    qtbot.wait(30)
    footer = mpms.findChild(ExecutionFooter)
    viewport = mpms.findChild(QScrollArea, "SettingsPanel").viewport()
    assert footer is not None and footer.isVisible()
    assert viewport.rect().contains(footer.mapTo(viewport, footer.rect().bottomRight()))
    assert viewport.rect().contains(footer.mapTo(viewport, footer.rect().topLeft()))
    window.undo_history.reset(clean=True)


def test_analyze_menu_and_empty_canvas_keep_existing_routes(qtbot: Any):
    from materials_data_studio.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    xrd = window.active_widget()
    assert xrd.findChild(QTabWidget, "InspectorScope") is None
    from materials_data_studio.ui.analysis_canvas import AnalysisCanvas

    assert xrd.splitter.findChild(AnalysisCanvas) is not None
    assert xrd.display_axis.isEnabled()
    clicked = []
    xrd.open_phase_search_button.clicked.disconnect()
    xrd.open_phase_search_button.clicked.connect(lambda: clicked.append(True))
    window._analysis_commands()
    next(action for action in window.analyze_menu.actions() if action.text() == "Search–Match…").trigger()
    assert clicked == [True]


def test_action_groups_wrap_without_changing_order_or_callbacks(qtbot: Any):
    first, second, remove = [QPushButton(text) for text in ("Edit selected column", "Duplicate", "Delete")]
    calls = []
    for button in (first, second, remove):
        name = button.text()
        button.clicked.connect(lambda _checked=False, name=name: calls.append(name))
    bar = ActionBar([[first, second], [remove]])
    qtbot.addWidget(bar)
    bar.resize(180, 200)
    bar.show()
    qtbot.wait(10)
    assert bar.width() == 180
    assert first.parent() is second.parent() and remove.parent() is not first.parent()
    first.click()
    remove.click()
    assert calls == ["Edit selected column", "Delete"]
    assert first.geometry().bottom() < second.geometry().top()


def test_graph_focus_preserves_procedure_and_restores_docks(qtbot: Any):
    from materials_data_studio.tools.graph_window import GraphEditorWindow
    graph = GraphEditorWindow()
    graph.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    qtbot.addWidget(graph)
    graph._discard_approved = True
    graph.show()
    workspace = graph.command_workspace
    workspace.procedure_dock.show()
    workspace.code.setPlainText("# synthetic unexecuted procedure\nvalue = 42")
    qtbot.wait(20)
    next(a for a in graph.view_menu.actions() if a.text() == "Focus graph").trigger()
    assert workspace.console_dock.isHidden() and workspace.procedure_dock.isHidden()
    next(a for a in graph.view_menu.actions() if a.text() == "Restore panels").trigger()
    qtbot.wait(20)
    assert not workspace.console_dock.isHidden() and not workspace.procedure_dock.isHidden()
    assert workspace.code.toPlainText().endswith("value = 42")
    workspace.procedure_dock.hide()
    graph.close()
    assert create_settings().value("ui/graphDockState") is not None
    reopened = GraphEditorWindow()
    qtbot.addWidget(reopened)
    reopened._discard_approved = True
    assert reopened.command_workspace.procedure_dock.isHidden()


def test_diagnostic_details_keep_primary_message_and_extended_tooltip(qtbot: Any, monkeypatch: Any):
    from materials_data_studio.ui.action_layout import diagnostic_row
    host = QWidget()
    qtbot.addWidget(host)
    label = DiagnosticLabel('Full primary diagnostic that is longer than the visible label')
    actions = [QPushButton(name) for name in ("Duplicate", "Rename", "Remove")]
    row = diagnostic_row(label, host, actions)
    details, *selected_actions = row.findChildren(QPushButton)
    assert details.accessibleName() == "Details…"
    assert selected_actions == actions
    QVBoxLayout(host).addWidget(row)
    label.setToolTip('synthetic.dat\nAdditional parser warning')
    captured = []
    monkeypatch.setattr('materials_data_studio.ui.action_layout.show_details', lambda _owner, text: captured.append(text))
    details.click()
    assert label.full_text in captured[0]
    assert 'synthetic.dat' in captured[0] and 'Additional parser warning' in captured[0]


def test_view_menu_routes_to_active_tab_and_localizes_without_header_buttons(qtbot: Any):
    from shiboken6 import isValid

    from materials_data_studio.ui.main_window import MainWindow
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    titles = [action.text() for action in window.menuBar().actions()]
    assert titles[-2:] == ['View', 'Help']
    forbidden = {'Datasets panel','Settings panel','Focus plot','Focus graph','Reset layout','Restore panels','Residual panel','Restore plot height','Show Command Window','Show Procedure Window'}
    assert not any(button.text() in forbidden for button in window.findChildren(QPushButton))
    xrd = window.active_widget()
    window.refresh_view_menu()
    action = window.view_menu.actions()[0]
    assert action.isCheckable() and action.isChecked()
    action.trigger()
    assert xrd.splitter.widget(0).isHidden()
    window.module_tabs.setCurrentIndex(1)
    window.refresh_view_menu()
    assert isValid(action) and window.view_menu.actions()[0] is not action
    assert window.view_menu.actions()[0].isChecked()
    window.module_tabs.setCurrentIndex(2)
    ppms = window.active_widget()
    window.refresh_view_menu()
    assert any(a.text() == 'Residual panel' for a in window.view_menu.actions())
    ppms.tabs.setCurrentIndex(2)
    window.refresh_view_menu()
    assert not any(a.text() == 'Residual panel' for a in window.view_menu.actions())
    window.module_tabs.setCurrentIndex(0)
    window.refresh_view_menu()
    assert window.view_menu.actions()[0] is action and not action.isChecked()
    set_language('ja')
    window.refresh_view_menu()
    assert window.view_menu.title() == '表示'
    assert window.view_menu.actions()[0].text() == 'データセット欄'
    set_language('en')
    window.refresh_view_menu()
    assert action.text() == 'Datasets panel'
    window.undo_history.reset(clean=True)


def test_graph_has_single_view_before_help_with_native_dock_actions(qtbot: Any):
    from materials_data_studio.tools.graph_window import GraphEditorWindow
    graph = GraphEditorWindow()
    qtbot.addWidget(graph)
    graph._discard_approved = True
    titles = [action.text() for action in graph.menuBar().actions()]
    assert titles.count('View') == 1 and titles[-2:] == ['View','Help']
    assert not any(b.text() in {'Datasets panel','Settings panel','Focus graph','Reset layout','Restore panels','Show Command Window','Show Procedure Window'} for b in graph.findChildren(QPushButton))
    assert graph.command_workspace.console_dock.toggleViewAction() in graph.view_menu.actions()
    assert graph.command_workspace.procedure_dock.toggleViewAction() in graph.view_menu.actions()
    set_language('ja')
    assert graph.view_menu.title() == '表示'
    assert graph.command_workspace.procedure_dock.toggleViewAction().text() == 'プロシージャウインドウ'
    set_language('en')


def test_detailed_dataset_rows_keep_names_and_visibility(qtbot: Any):
    import numpy as np
    from PySide6.QtCore import Qt

    from materials_data_studio.core.models import Dataset, ModuleType
    from materials_data_studio.core.project_state import ProjectState
    from materials_data_studio.modules.xrd.dataset_tree import XrdDatasetTree
    from materials_data_studio.ui.action_layout import DATASET_SUBTITLE
    from materials_data_studio.ui.dataset_list import DatasetList

    datasets = [
        Dataset(name, ModuleType.XRD, {"x": np.arange(count)}, metadata={"tags": [tag], "wavelength_a": 1.540598})
        for name, count, tag in (("First", 5, "reference"), ("Second", 9, "repeat"))
    ]
    state = ProjectState(datasets)
    for panel in (DatasetList(state, ModuleType.XRD), XrdDatasetTree(state, ModuleType.XRD)):
        qtbot.addWidget(panel)
        panel.refresh()
        panel.show()
        model = panel.list_widget.model()
        indexes = [model.index(row, 0) for row in range(2)]
        compact_height = panel.list_widget.visualRect(indexes[0]).height()
        assert all(not index.data(DATASET_SUBTITLE) for index in indexes)
        panel.density.setCurrentIndex(1)
        qtbot.waitUntil(lambda view=panel.list_widget, index=indexes[0], height=compact_height: view.visualRect(index).height() > height)
        assert indexes[0].data(DATASET_SUBTITLE) == ("reference", "λ 1.5406 Å · 5 points")
        assert indexes[1].data(DATASET_SUBTITLE) == ("repeat", "λ 1.5406 Å · 9 points")
        assert indexes[0].data() == "First"
        assert indexes[0].data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        panel.density.setCurrentIndex(0)
        assert all(not index.data(DATASET_SUBTITLE) for index in indexes)


def test_command_collapse_keeps_draft_and_reopens(qtbot: Any, monkeypatch: Any, tmp_path: Any):
    from materials_data_studio.tools.graph_window import GraphEditorWindow
    from materials_data_studio.ui.theme import style_sheet

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    graph = GraphEditorWindow()
    graph.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    qtbot.addWidget(graph)
    graph.show()
    console = graph.command_workspace
    assert not console.console_expanded
    assert console.input.isHidden() or not console.input.isVisible()
    heading = console.console_expand
    assert heading.text() and heading.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    qtbot.mouseClick(heading, Qt.MouseButton.LeftButton, pos=QPoint(heading.width() - 10, heading.height() // 2))
    assert console.console_expanded
    console.input.setText("Display draft")
    console.console_expand.click()
    assert console.input.text() == "Display draft"
    console.console_expand.click()
    graph.close()
    restored = GraphEditorWindow()
    qtbot.addWidget(restored)
    assert restored.command_workspace.console_expanded
    assert style_sheet("light", "compact") != style_sheet("light", "comfortable")


def test_results_drawer_returns_space_to_plot_and_opens_completed_result(qtbot: Any):
    from PySide6.QtWidgets import QSplitter

    from materials_data_studio.ui.analysis_canvas import ResultsDrawer, reveal_results

    splitter = QSplitter(Qt.Orientation.Vertical)
    qtbot.addWidget(splitter)
    chart = QWidget()
    splitter.addWidget(chart)
    result = QTabWidget()
    result.addTab(QLabel("First calculated result"), "First")
    result.addTab(QLabel("Second calculated result"), "Second")
    drawer = ResultsDrawer(result, splitter)
    splitter.addWidget(drawer)
    splitter.resize(640, 420)
    splitter.show()
    qtbot.wait(10)
    collapsed_height = chart.height()
    reveal_results(splitter, 1)
    qtbot.wait(10)
    assert result.currentIndex() == 1 and result.isVisible()
    assert chart.height() < collapsed_height
    drawer.toggle.click()
    qtbot.wait(10)
    assert result.isHidden()
    assert chart.height() == collapsed_height


def test_dataset_toolbar_search_and_palette_swatch(qtbot: Any):
    from materials_data_studio.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    datasets = window.active_widget().dataset_list
    toolbar = datasets.toolbar
    row = toolbar.layout()
    assert isinstance(row, QHBoxLayout)
    buttons = [row.itemAt(i).widget() for i in range(row.count()) if row.itemAt(i).widget()]
    assert buttons[0].accessibleName() == "Import XRD Data"
    assert buttons[1].accessibleName() == "Show all datasets"
    assert datasets.search.isHidden()
    buttons[-1].click()
    assert not datasets.search.isHidden()
    datasets.search.setText("synthetic")
    buttons[-1].click()
    assert datasets.search.isHidden() and datasets.search.text() == ""
    assert not window.state.modified
    assert all(not datasets.palette_combo.itemIcon(i).isNull() for i in range(datasets.palette_combo.count()))

def test_canvas_controls_follow_plot_mode_and_selection(qtbot: Any, monkeypatch):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QComboBox, QMessageBox

    from materials_data_studio.ui.analysis_canvas import (
        AnalysisCanvas,
        PlotSettingsRow,
        ResultsDrawer,
    )
    from materials_data_studio.ui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Discard)
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1320, 700)
    window.show()
    canvas = window.active_widget().findChild(AnalysisCanvas)
    assert canvas.legend_button.text() == "Show legend"
    assert canvas.legend_button.isChecked()
    canvas.legend_button.click()
    assert not canvas.legend_button.isChecked()
    canvas.cursor_button.click()
    assert canvas.cursor_button.isChecked()
    canvas.focus_button.click()
    assert canvas.focus_button.isChecked()

    window._select_module(1)
    mpms = window.active_widget()
    options = mpms.findChild(PlotSettingsRow)
    drawer = mpms.findChild(ResultsDrawer)
    assert options is not None and drawer is not None
    assert options.isVisible()
    assert not mpms.mt_mode.isVisible()
    assert options.mapToGlobal(QPoint()).y() < mpms.tabs.mapToGlobal(QPoint()).y()
    canvas = mpms.findChild(AnalysisCanvas)
    assert canvas is not None
    assert canvas.plot_header.pos() == QPoint(0, 0)
    assert canvas.plot_header.width() == canvas.width()
    assert canvas.mapTo(window, QPoint()).y() == window.main_toolbar.geometry().bottom() + 1
    for expanded in (True, False):
        drawer.toggle.setChecked(expanded)
        assert drawer.mapTo(canvas, QPoint()).x() == 0
        assert drawer.width() == canvas.width()
        assert drawer.mapTo(window, QPoint(0, drawer.height())).y() == window.statusBar().y()
    assert mpms.mt_mode.parentWidget().isVisible() and not mpms.field_unit.parentWidget().isVisible()
    mode = canvas.controls.itemAt(1).widget()
    assert isinstance(mode, QComboBox)
    mode.setCurrentIndex(1)
    assert mpms.tabs.currentIndex() == 1
    assert not mpms.mt_mode.parentWidget().isVisible() and mpms.field_unit.parentWidget().isVisible()

    window._select_module(2, 1)
    resistivity = window.active_widget().active_workspace
    options = resistivity.findChild(PlotSettingsRow)
    assert options is not None and options.isVisible()
    assert resistivity.display_mode.parentWidget().isVisible() and not resistivity.field_unit.parentWidget().isVisible()
    resistivity.display_mode.parentWidget().buttons.button(1).click()
    assert resistivity.display_mode.currentData() == "arrhenius"
    assert resistivity.arrhenius_x.parentWidget().isVisible() and resistivity.log_y.isHidden()
    resistivity.plot_tabs.setCurrentIndex(1)
    assert not resistivity.arrhenius_x.parentWidget().isVisible() and resistivity.field_unit.parentWidget().isVisible()



def test_clear_fit_sits_at_right_of_run(qtbot: Any):
    host = QWidget()
    qtbot.addWidget(host)
    layout = QVBoxLayout(host)
    card = QGroupBox("Fit")
    card_layout = QVBoxLayout(card)
    run = QPushButton("Run Fit")
    button_role(run, "primary", action="run")
    clear = QPushButton("Clear fit result")
    card_layout.addWidget(run)
    card_layout.addWidget(clear)
    layout.addWidget(card)
    footer = ExecutionFooter([card], host)
    layout.addWidget(footer)
    host.show()
    qtbot.wait(10)
    assert not footer.execute.icon().isNull()
    assert clear.parentWidget() is footer
    assert clear.x() > footer.execute.x()


def test_lattice_controls_fit_the_narrowest_inspector(qtbot):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QScrollArea, QTabWidget
    from tests.xrd.test_sequential_le_bail import synthetic_series

    from materials_data_studio.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1100, 795)
    phase, _scans, _sequence = synthetic_series()
    window.state.add_dataset(phase)
    window.show()
    xrd = window._ensure_module_widget(0)
    xrd.refresh()
    xrd.splitter.setSizes([230, 610, 1])
    items = xrd.dataset_list.list_widget
    items.setCurrentItem(items.topLevelItem(0))
    xrd.findChild(QTabWidget, "SettingsNavigation").setCurrentIndex(2)
    qtbot.waitUntil(xrd.lattice_card.isVisible)
    viewport = xrd.findChild(QScrollArea, "SettingsPanel").viewport()
    fields = [*xrd.lattice_fields.values(), xrd.lattice_relative_scale, xrd.lattice_fwhm, xrd.occupancy_value]
    sliders = [*xrd.lattice_sliders.values(), xrd.lattice_relative_scale_slider,
               xrd.lattice_fwhm_slider, xrd.occupancy_slider]
    assert len({field.width() for field in fields}) == 1
    for control in (*fields, *sliders):
        x = control.mapTo(viewport, QPoint()).x()
        assert x >= 0 and x + control.width() <= viewport.width()
    window.undo_history.reset(clean=True)


def test_recovery_center_defaults_to_recover(qtbot: Any):
    from materials_data_studio.ui.recovery_center import RecoveryCenter

    center = RecoveryCenter(None)
    qtbot.addWidget(center)
    center.show()
    recover = next(button for button in center.findChildren(QPushButton) if button.text() == "Recover selected")
    delete = next(button for button in center.findChildren(QPushButton) if button.text() == "Delete selected…")
    assert recover.isDefault()
    assert delete.property("buttonRole") == "delete"
