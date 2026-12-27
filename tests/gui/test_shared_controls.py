"""Shared native actions and indicators, without application-wide style changes."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QToolButton

from materials_data_studio.ui.controls import (
    input_error,
    range_chip,
    search_field,
    segments,
    split_action,
)
from materials_data_studio.ui.theme import DARK, LIGHT, theme_style_sheet


def test_selection_and_split_actions(qtbot):
    selected = []
    group, buttons = segments(("Pattern", "Results"), selected.append)
    qtbot.addWidget(group)
    group.show()
    buttons[0].setChecked(True)
    qtbot.keyClick(buttons[1], Qt.Key.Key_Space)
    assert selected == [1] and not buttons[0].isChecked()
    run = split_action("Apply", lambda: selected.append(2), [("More", lambda: selected.append(3))])
    qtbot.addWidget(run)
    assert run.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
    run.click()
    run.menu().actions()[0].trigger()
    assert selected == [1, 2, 3]


def test_search_error_and_chip(qtbot):
    field = QLineEdit()
    qtbot.addWidget(field)
    search_field(field)
    search_field(field)
    assert field.isClearButtonEnabled() and len(field.actions()) == 1
    field.setText("test")
    input_error(field, "Invalid")
    assert field.accessibleDescription() == "Invalid" and field.property("inputError")
    input_error(field)
    assert field.text() == "test" and not field.property("inputError")
    chip = range_chip("1–2°")
    qtbot.addWidget(chip)
    assert "1–2°" in chip.accessibleName()
    chip.clicked.connect(chip.hide)
    chip.show()
    qtbot.keyClick(chip, Qt.Key.Key_Space)
    assert chip.isHidden()


def test_component_tokens():
    for tokens in (LIGHT, DARK):
        for density in ("standard", "compact"):
            style = theme_style_sheet(tokens, density)
            assert tokens.radius == 5 and tokens.combo_arrow_width == 32 and tokens.focus_width == 2
            assert 'QPushButton[segment="true"]:checked' in style
            assert 'QToolButton[splitAction="true"]::menu-button' in style


def test_semantic_actions(qtbot):
    from PySide6.QtWidgets import QPushButton

    from materials_data_studio.ui.action_layout import button_role, disclosure_heading
    from materials_data_studio.ui.icons import interface_icon

    button = QPushButton("Apply")
    qtbot.addWidget(button)
    button_role(button, "primary", action="apply")
    assert button.icon().isNull()
    button_role(button, "primary", action="run")
    assert not button.icon().isNull()
    button_role(button, "secondary")
    assert button.icon().isNull()
    custom = interface_icon("folder")
    button.setIcon(custom)
    button_role(button, "primary", action="run")
    assert button.icon().cacheKey() == custom.cacheKey()
    heading = disclosure_heading("Series colors")
    qtbot.addWidget(heading)
    heading.show()
    qtbot.keyClick(heading, Qt.Key.Key_Space)
    assert heading.isChecked() and not heading.icon().isNull()
    calls = []
    tool = split_action("Run", lambda: calls.append(1), [("From", lambda: calls.append(2))], icon="run")
    qtbot.addWidget(tool)
    assert tool.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    tool.click()
    tool.menu().actions()[0].trigger()
    assert calls == [1, 2]


def test_plot_navigation_and_axis_form(qtbot):
    from pyqtgraph.graphicsItems.ViewBox.ViewBox import ViewBox

    from materials_data_studio.plotting.pyqtgraph_backend import (
        create_plot_widget,
        link_residual_plot,
    )
    from materials_data_studio.ui.analysis_canvas import PlotNavigation

    plot = create_plot_widget()
    residual = create_plot_widget()
    qtbot.addWidget(plot)
    qtbot.addWidget(residual)
    plot.plot([0, 1, 2, 3], [1, 2, 4, 1000])
    view = plot.getViewBox()
    link_residual_plot(plot, residual)
    navigation = PlotNavigation(plot)
    navigation.bind(plot)
    navigation.zoom.trigger()
    assert view.state["mouseMode"] == ViewBox.RectMode
    view.setMouseMode(ViewBox.PanMode)
    assert not navigation.zoom.isChecked()
    view.setRange(xRange=(0, 2), yRange=(0, 2000), padding=0)
    navigation.vertical.trigger()
    x, y = view.viewRange()
    assert x == [0, 2] and y[0] <= 1 and 4 <= y[1] < 10
    view.invertX(True)
    assert residual.getViewBox().xInverted()
    for ctrl in view.getMenu(None).ctrl:
        form = ctrl.invertCheck.parentWidget()
        form.resize(form.minimumSize())
        form.layout().activate()
        assert ctrl.minText.geometry().right() < ctrl.maxText.geometry().left()
        assert form.rect().contains(ctrl.maxText.geometry())


def test_focused_text_selection_is_distinct_from_field(qtbot):
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit

    for tokens in (LIGHT, DARK):
        style = theme_style_sheet(tokens)
        combo = QComboBox()
        combo.setEditable(True)
        for field in (QLineEdit(), QDoubleSpinBox(), combo, QPlainTextEdit(), QTextEdit()):
            qtbot.addWidget(field)
            field.setStyleSheet(style)
            field.show()
            field.setFocus()
            editor = field.findChild(QLineEdit) or field
            palette = editor.palette()
            highlight = palette.color(QPalette.ColorRole.Highlight)
            assert highlight == QColor(tokens.accent_text)
            assert highlight not in (QColor(tokens.selection), QColor(tokens.hover))
            assert highlight != palette.color(QPalette.ColorRole.HighlightedText)
