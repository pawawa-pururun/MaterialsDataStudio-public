"""Color buttons use a single centered caption and open the themed picker."""

import pytest
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLineEdit, QPushButton, QWidget

from materials_data_studio.ui.style_inputs import ColorEdit, PlotColorDialog
from materials_data_studio.ui.theme import DARK, LIGHT, apply_application_theme


@pytest.mark.parametrize("theme,tokens", [("light", LIGHT), ("dark", DARK)])
def test_color_button_opens_picker_and_retains_marker_fill_modes(qapp, qtbot, monkeypatch, theme, tokens):
    dialog_calls = []

    def select(dialog):
        dialog_calls.append(dialog)
        assert dialog.palette().window().color() == QColor(tokens.background)
        assert dialog.current_color() == QColor("#ffffff")
        footer = dialog.findChild(QDialogButtonBox)
        next(button for button in footer.buttons() if button.text() == "No fill").click()
        return QDialog.DialogCode.Accepted

    initial = qapp.styleSheet()
    palette = qapp.palette()
    previous = qapp.property("materialsTheme")
    try:
        apply_application_theme(qapp, theme)
        parent = QWidget()
        qtbot.addWidget(parent)
        picker = ColorEdit("#ffffff", parent, allow_none=True)
        assert not picker.findChildren(QLineEdit)
        assert QPushButton.text(picker) == "#FFFFFF"
        assert "#ffffff" in picker.styleSheet().lower()
        monkeypatch.setattr(PlotColorDialog, "exec", select)
        with qtbot.waitSignal(picker.editingFinished):
            picker.click()
        assert len(dialog_calls) == 1
        assert picker.text() == "none"
        assert QPushButton.text(picker) == "No fill"
    finally:
        qapp.setPalette(palette)
        qapp.setProperty("materialsTheme", previous)
        qapp.setStyleSheet(initial)


def test_cancelling_a_color_selection_keeps_the_code(qtbot, monkeypatch):
    picker = ColorEdit("#123456")
    qtbot.addWidget(picker)
    monkeypatch.setattr(PlotColorDialog, "exec", lambda _dialog: QDialog.DialogCode.Rejected)
    picker.click()
    assert picker.text() == "#123456"


def test_opacity_is_preserved_without_recoloring_the_picker(qtbot, monkeypatch):
    from materials_data_studio.plotting.colors import qt_color

    picker = ColorEdit("#123456")
    qtbot.addWidget(picker)

    def select(dialog):
        assert dialog.opacity.value() == 100
        palette = dialog.palette()
        input_palette = dialog.hex_edit.palette()
        dialog.set_rgb(QColor("#b45123"))
        dialog.opacity.setValue(50)
        assert dialog.palette() == palette
        assert dialog.hex_edit.palette() == input_palette
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PlotColorDialog, "exec", select)
    picker.click()
    assert picker.text() == "#b4512380"
    assert qt_color(picker.text()).getRgb() == (180, 81, 35, 128)
    dialog = PlotColorDialog(qt_color(picker.text()), picker, "Choose color")
    qtbot.addWidget(dialog)
    assert dialog.current_color().getRgb() == (180, 81, 35, 128)


def test_custom_hsl_palette_hex_and_shared_opacity(qtbot):
    from PySide6.QtCore import QPoint, Qt

    button = ColorEdit("#225588")
    qtbot.addWidget(button)
    dialog = PlotColorDialog(QColor("#225588"), button, "Choose color")
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.tabs.count() == 2
    qtbot.mouseClick(dialog.standard, Qt.MouseButton.LeftButton, pos=QPoint(52, 35))
    assert dialog.current_color() != QColor("#225588")
    assert dialog.previous.color == QColor("#225588")
    dialog.opacity_slider.setValue(625)
    assert dialog.opacity.value() == 62.5
    dialog.tabs.setCurrentIndex(1)
    dialog.model.setCurrentText("HSL")
    for (_, field), value in zip(dialog.channels, (120, 100, 50), strict=True):
        field.setValue(value)
    assert dialog.hex_edit.text() == "#00FF00"
    assert dialog.proposed.color == QColor(0, 255, 0, 159)
    dialog.lightness.picked.emit(.5, .75)
    assert dialog.channels[2][1].value() == 25
    assert dialog.hex_edit.text() == "#008000"
    dialog.hex_edit.selectAll()
    qtbot.keyClicks(dialog.hex_edit, "336699")
    dialog.model.setCurrentText("RGB")
    assert [field.value() for _, field in dialog.channels] == [51, 102, 153]
    dialog.tabs.setCurrentIndex(0)
    assert dialog.opacity_slider.value() == 625
    assert dialog.current_color() == QColor(51, 102, 153, 159)


def test_rgba_stays_visible_as_selected_in_the_plot_and_saved_graph(qtbot, tmp_path, monkeypatch):
    from dataclasses import replace

    import numpy as np

    from materials_data_studio.core.models import PlotStyle
    from materials_data_studio.plotting.appearance import DEFAULT_PLOT_APPEARANCE
    from materials_data_studio.plotting.igor_export import point_texts
    from materials_data_studio.plotting.igor_h5xp import IgorStyleMapper
    from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
    from materials_data_studio.plotting.pyqtgraph_backend import create_plot_widget, render_plot
    from materials_data_studio.tools.graph_document import load_graph_document, save_graph_document
    from materials_data_studio.tools.graph_workflows import from_plot_spec

    style = PlotStyle(color="#b4512380", marker="o", marker_fill_color="#1267bc40")
    spec = PlotSpec("X", "Y", [CurveSpec(np.arange(3.), np.arange(3.), "Test", style,
                                         point_labels=("001", "", ""), label_color="#22664380")])
    assert point_texts(spec)[0].color == "#22664380"
    appearance = DEFAULT_PLOT_APPEARANCE
    colors = replace(appearance.light, axis_label="#1267bc40")
    monkeypatch.setattr("materials_data_studio.plotting.pyqtgraph_backend.active_plot_appearance",
                        lambda: replace(appearance, light=colors, dark=colors))
    plot = create_plot_widget()
    qtbot.addWidget(plot)
    render_plot(plot, spec)
    axis = plot.getAxis("left")
    label_format = axis.label.document().firstBlock().begin().fragment().charFormat()
    assert label_format.foreground().color() == QColor(18, 103, 188, 64)
    curve = plot.listDataItems()[0]
    assert curve.opts["pen"].color() == QColor(180, 81, 35, 128)
    assert curve.opts["symbolBrush"].color() == QColor(18, 103, 188, 64)

    path = tmp_path / "alpha.mdsg"
    document = from_plot_spec(spec)
    save_graph_document(path, document)
    restored = load_graph_document(path).render_source().graphs[0].traces[0]
    assert restored.color_igor == (46260, 20817, 8995, 32896)
    assert restored.marker_fill_igor == (4626, 26471, 48316, 16448)
    commands = IgorStyleMapper.commands("Trace", style, [])
    assert "rgb(Trace)=(46260,20817,8995,32896)" in commands[0]
    assert "mrkFillRGB(Trace)=(4626,26471,48316,16448)" in commands[0]


def test_themed_choice_popup_keeps_all_short_list_rows_accessible(qapp, qtbot):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox

    palette, stylesheet = qapp.palette(), qapp.styleSheet()
    previous = qapp.property("materialsTheme")
    try:
        apply_application_theme(qapp, "dark")
        combo = QComboBox()
        qtbot.addWidget(combo)
        combo.addItems([f"Choice {i}" for i in range(9)])
        combo.setCurrentIndex(1)
        combo.show()
        combo.showPopup()
        view = combo.view()
        assert view.window().property("mdsChoicePopup")
        qtbot.waitUntil(lambda: view.verticalScrollBar().maximum() == 0)
        qtbot.keyClick(view, Qt.Key.Key_End)
        qtbot.keyClick(view, Qt.Key.Key_Return)
        assert combo.currentIndex() == 8
    finally:
        qapp.setPalette(palette)
        qapp.setProperty("materialsTheme", previous)
        qapp.setStyleSheet(stylesheet)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_menus_and_choice_popups_have_transparent_corners_with_translucent_fill(qapp, qtbot, theme):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QComboBox, QMenu

    from materials_data_studio.ui.theme import POPUP_ALPHA

    palette, stylesheet = qapp.palette(), qapp.styleSheet()
    previous = qapp.property("materialsTheme")

    def verify(popup):
        assert popup.windowFlags() & Qt.WindowType.FramelessWindowHint
        assert popup.windowFlags() & Qt.WindowType.NoDropShadowWindowHint
        assert popup.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        pixels = popup.grab().toImage()
        w, h = pixels.width(), pixels.height()
        assert all(pixels.pixelColor(x, y).alpha() == 0 for x, y in ((0, 0), (w-1, 0), (0, h-1), (w-1, h-1)))
        assert pixels.pixelColor(w // 2, h - round(4 * pixels.devicePixelRatio())).alpha() == POPUP_ALPHA

    try:
        apply_application_theme(qapp, theme)
        combo = QComboBox()
        combo.resize(96, 30)
        combo.addItems(["Choice one", "A longer option shown in full", "Choice three"])
        qtbot.addWidget(combo)
        combo.show()
        combo.showPopup()
        view = combo.view()
        popup = view.window()
        qtbot.waitUntil(lambda: view.viewport().width() >= view.sizeHintForColumn(combo.modelColumn()))
        assert popup.isVisible() and popup.width() > combo.width()
        verify(popup)
        combo.hidePopup()

        menu = QMenu(combo)
        menu.addAction("First action")
        menu.addAction("Second action")
        menu.addMenu("More actions").addAction("Nested action")
        menu.popup(QPoint(35, 35))
        qtbot.waitUntil(menu.isVisible)
        verify(menu)
        menu.close()
    finally:
        qapp.setPalette(palette)
        qapp.setProperty("materialsTheme", previous)
        qapp.setStyleSheet(stylesheet)

def test_menu_blurs_the_mds_backdrop_instead_of_showing_a_sharp_edge(qapp, qtbot):
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QMenu, QWidget

    from materials_data_studio.ui.theme import POPUP_ALPHA

    palette, stylesheet = qapp.palette(), qapp.styleSheet()
    previous = qapp.property("materialsTheme")
    try:
        apply_application_theme(qapp, "dark")
        window = QWidget()
        qtbot.addWidget(window)
        window.resize(440, 260)
        window.setObjectName("BlurTestBackdrop")
        window.setStyleSheet("QWidget#BlurTestBackdrop { background-color: white; }")
        block = QWidget(window)
        block.setObjectName("BlurTestEdge")
        block.setStyleSheet("QWidget#BlurTestEdge { background-color: black; }")
        block.setGeometry(0, 0, 100, window.height())
        window.show()

        menu = QMenu(window)
        menu.addAction("A menu option with enough room")
        menu.addAction("Second option")
        menu.popup(window.mapToGlobal(QPoint(35, 40)))
        def backdrop_ready():
            pixels = menu.grab().toImage()
            scale = pixels.devicePixelRatio()
            return pixels.pixelColor(round(20 * scale), pixels.height() - round(4 * scale)).alpha() > POPUP_ALPHA

        qtbot.waitUntil(backdrop_ready)
        pixels = menu.grab().toImage()
        scale = pixels.devicePixelRatio()
        y = pixels.height() - round(4 * scale)
        edge = menu.mapFromGlobal(window.mapToGlobal(QPoint(100, 0))).x()
        black, near_black, near_white, white = [
            pixels.pixelColor(round((edge + shift) * scale), y).red() for shift in (-22, -3, 3, 22)
        ]
        assert black < near_black < near_white < white
        assert pixels.pixelColor(round(edge * scale), y).alpha() < 255
        menu.close()
    finally:
        qapp.setPalette(palette)
        qapp.setProperty("materialsTheme", previous)
        qapp.setStyleSheet(stylesheet)


def test_logo_blue_and_neutral_interaction_fills():
    for theme in (LIGHT, DARK):
        assert theme.primary == "#2563EB"
        assert theme.on_primary == "#FFFFFF"
        assert theme.selection != theme.hover
        for fill in (theme.selection, theme.hover):
            channels = bytes.fromhex(fill[1:])
            assert len(set(channels)) == 1
            assert channels[0] < min(bytes.fromhex(theme.background[1:]))
