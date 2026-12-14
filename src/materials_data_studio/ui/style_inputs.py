"""Editable system-font, palette-color and color-map controls."""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontDatabase,
    QGuiApplication,
    QIcon,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QPushButton,
    QWidget,
)

from materials_data_studio.plotting.colors import color_code, qt_color, rgb_channels
from materials_data_studio.ui.color_picker import PlotColorDialog as PlotColorDialog
from materials_data_studio.ui.preview_assets import pixels_icon, preview_icon


@lru_cache(maxsize=1)
def _font_families() -> tuple[str, ...]:
    families = QFontDatabase.families()
    if not families:
        from matplotlib.font_manager import fontManager
        families = sorted({font.name for font in fontManager.ttflist})
    return tuple(families)


class FontEdit(QComboBox):
    textChanged = Signal(str)

    def __init__(self, value: str = "", parent: Any = None) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setMaxVisibleItems(12)
        self.setStyleSheet("QComboBox { combobox-popup: 0; }")
        self.setMinimumContentsLength(8)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication) and not app.property("mdsFontCacheObserved"):
            app.fontDatabaseChanged.connect(_font_families.cache_clear)
            app.setProperty("mdsFontCacheObserved", True)
        self.addItems(_font_families())
        self.setCurrentText(value)
        self.currentTextChanged.connect(self.textChanged)

    def text(self) -> str:
        return self.currentText()

    def setText(self, value: str) -> None:
        self.setCurrentText(value)


def color_swatch_style(color: QColor, background: QColor) -> str:
    if not color.isValid():
        return "text-align: center;"
    alpha = color.alphaF()
    channels = (
        (sample * alpha + base * (1 - alpha)) / 255
        for sample, base in zip(rgb_channels(color), rgb_channels(background), strict=True)
    )
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    luminance = sum(c * w for c, w in zip(linear, (0.2126, 0.7152, 0.0722), strict=True))
    foreground = "#FFFFFF" if luminance < 0.179 else "#111827"
    background_format = QColor.NameFormat.HexRgb if color.alpha() == 255 else QColor.NameFormat.HexArgb
    return f"background-color: {color.name(background_format)}; color: {foreground}; font-weight: 600; text-align: center;"


def choose_plot_color(
    initial: QColor, parent: QWidget, title: str = "Choose color", *,
    alternatives: tuple[tuple[str, str], ...] = (),
) -> str | None:
    dialog = PlotColorDialog(initial, parent, title)

    def choose_special(selection: str) -> None:
        dialog.selection = selection
        dialog.accept()

    for caption, selection in alternatives:
        dialog.add_alternative(caption, lambda selected=selection: choose_special(selected))
    try:
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return color_code(dialog.current_color()) if dialog.selection is None else dialog.selection
    finally:
        dialog.deleteLater()


def get_plot_color(initial: QColor, parent: QWidget, title: str = "Choose color") -> QColor:
    selected = choose_plot_color(initial, parent, title)
    return qt_color(selected) if selected is not None else QColor()


class ColorButton(QPushButton):
    """One centered hexadecimal value on the selected color."""

    def __init__(self, color: str, parent: QWidget | None = None, *, choose: bool = True) -> None:
        super().__init__(parent)
        self.setProperty("mdsLiteralData", True)
        self.setProperty("colorPicker", True)
        self.setAccessibleName("Choose color")
        self.set_color(color)
        if choose:
            self.clicked.connect(self._choose_color)

    def color(self) -> str:
        return self.text()

    def set_color(self, color: str) -> None:
        selected = qt_color(color)
        self.setText(color_code(selected).upper() if selected.isValid() else color)
        self.setStyleSheet(color_swatch_style(selected, self.palette().window().color()))

    def _choose_color(self) -> None:
        selected = choose_plot_color(qt_color(self.color()), self)
        if selected is not None:
            self.set_color(selected)


class ColorEdit(ColorButton):
    """Color selector with value signals for property and marker controls."""

    textChanged = Signal(str)
    editingFinished = Signal()
    colorChosen = Signal()

    def __init__(self, value: str = "", parent: QWidget | None = None, *, allow_none: bool = False,
                 allow_automatic: bool = True) -> None:
        self._value = ""
        self.allow_automatic = allow_automatic
        self._placeholder = ""
        self.allow_none = allow_none or value.casefold() == "none"
        super().__init__("", parent, choose=False)
        self.setText(value)
        self.clicked.connect(self.choose)

    def text(self) -> str:
        return self._value

    def set_color(self, color: str) -> None:
        self.setText(color)

    def setText(self, value: str) -> None:
        from materials_data_studio.ui.localization import tr

        changed = value != self._value
        self._value = value
        self.allow_none |= value.casefold() == "none"
        selected = qt_color(value)
        caption = (color_code(selected).upper() if selected.isValid()
                   else tr("No fill") if value.casefold() == "none" else value or self._placeholder or tr("Automatic"))
        if super().text() != caption:
            super().setText(caption)
        style = color_swatch_style(selected, self.palette().window().color())
        if self.styleSheet() != style:
            self.setStyleSheet(style)
        if changed:
            self.textChanged.emit(value)

    def setPlaceholderText(self, value: str) -> None:
        self._placeholder = value
        self.setText(self._value)

    def refresh_language(self) -> None:
        self.setText(self._value)

    def choose(self) -> None:
        alternatives = (("Automatic", ""),) if self.allow_automatic else ()
        if self.allow_none:
            alternatives += (("No fill", "none"),)
        selected = choose_plot_color(qt_color(self.text()), self, alternatives=alternatives)
        if selected is not None:
            self.setText(selected)
            self.editingFinished.emit()
            self.colorChosen.emit()


def colormap_swatches(combo: QComboBox) -> None:
    combo.setIconSize(QSize(90, 16))
    combo.setMaxVisibleItems(12)
    combo.setStyleSheet("QComboBox { combobox-popup: 0; }")
    for index in range(combo.count()):
        name = combo.itemText(index)
        icon = preview_icon("colormap:" + name)
        if icon is None:
            from materials_data_studio.tools.preview_render import colormap_pixels

            icon = pixels_icon(colormap_pixels(name))
        combo.setItemIcon(index, icon)


class StyleCombo(QComboBox):
    """Keep stable style codes while showing a visual example beside each."""

    def __init__(self, kind: str, parent: Any = None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.setIconSize(QSize(36, 18))

    def addItems(self, texts: Sequence[str]) -> None:
        super().addItems(texts)
        self.refresh_icons()

    def changeEvent(self, event: Any) -> None:
        super().changeEvent(event)
        if hasattr(self, "kind") and event.type() in {
            QEvent.Type.PaletteChange,
            QEvent.Type.StyleChange,
        }:
            self.refresh_icons()

    def refresh_icons(self) -> None:
        from PySide6.QtGui import QFont, QPen

        patterns = {
            "-": Qt.PenStyle.SolidLine,
            "--": Qt.PenStyle.DashLine,
            ":": Qt.PenStyle.DotLine,
            "-.": Qt.PenStyle.DashDotLine,
        }
        glyphs = {"o": "●", "s": "■", "^": "▲", "v": "▼", "d": "◆", "D": "◆", "x": "×", "+": "+", "|": "│", "dagger": "†"}
        for index in range(self.count()):
            value = self.itemText(index)
            pixmap = QPixmap(36, 18)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setPen(self.palette().text().color())
            if self.kind == "line" and value in patterns:
                painter.setPen(QPen(self.palette().text().color(), 1.6, patterns[value]))
                painter.drawLine(2, 9, 34, 9)
            elif self.kind == "marker" and value in glyphs:
                font = QFont()
                font.setPointSize(12)
                painter.setFont(font)
                painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, glyphs[value])
            painter.end()
            self.setItemIcon(index, QIcon(pixmap))
