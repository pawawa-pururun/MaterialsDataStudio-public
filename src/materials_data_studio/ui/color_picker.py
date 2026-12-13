"""Shared, themed palette, channel and opacity controls for plot colors."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, QRegularExpression, QSignalBlocker, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QRegularExpressionValidator,
)
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.plotting.colors import rgb_channels
from materials_data_studio.ui.localization import tr

_HUES = (0, 18, 33, 47, 62, 82, 112, 142, 168, 193, 217, 245, 272, 307, 331)
_LEVELS = (95, 83, 71, 60, 49, 38, 27, 16)


class _ColorSurface(QWidget):
    """Keep color-dependent painting inside the palette and preview surfaces."""

    picked = Signal(float, float)

    def __init__(self, name: str, width: int, height: int, *, interactive: bool = True) -> None:
        super().__init__()
        self.setMinimumSize(width, height)
        self.setAccessibleName(tr(name))
        self.cursor_position = (.0, .0)
        if interactive:
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setCursor(Qt.CursorShape.CrossCursor)

    def _pick(self, x: float, y: float) -> None:
        self.picked.emit(min(1., max(0., x)), min(1., max(0., y)))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.focusPolicy() != Qt.FocusPolicy.NoFocus:
            self._pick_at(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._pick_at(event)

    def _pick_at(self, event: QMouseEvent) -> None:
        self._pick(event.position().x() / max(1, self.width() - 1),
                   event.position().y() / max(1, self.height() - 1))

    def keyPressEvent(self, event: QKeyEvent) -> None:
        directions = {Qt.Key.Key_Left.value: (-1, 0), Qt.Key.Key_Right.value: (1, 0),
                      Qt.Key.Key_Up.value: (0, -1), Qt.Key.Key_Down.value: (0, 1)}
        direction = directions.get(event.key())
        if direction is not None:
            x, y = self.cursor_position
            dx, dy = direction
            sx, sy = self.keyboard_step()
            self._pick(x + sx * dx, y + sy * dy)
            event.accept()
        else:
            super().keyPressEvent(event)

    def keyboard_step(self) -> tuple[float, float]:
        return .02, .02


def _draw_indicator(painter: QPainter, rect: QRectF) -> None:
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for color, width in (("#172033", 3), ("#FFFFFF", 1)):
        painter.setPen(QPen(QColor(color), width))
        painter.drawRect(rect)


class _StandardPalette(_ColorSurface):
    def __init__(self) -> None:
        super().__init__("Standard colors", 330, 154)
        self.colors = tuple(
            tuple([QColor.fromHsl(0, 0, round(255 * (1 - row / (len(_LEVELS) - 1))))] +
                  [QColor.fromHsl(hue, 229, round(level * 255 / 100)) for hue in _HUES])
            for row, level in enumerate(_LEVELS)
        )
        self.selected: tuple[int, int] | None = None
        self.cursor_position = (.5 / len(self.colors[0]), .5 / len(self.colors))

    def keyboard_step(self) -> tuple[float, float]:
        return 1 / len(self.colors[0]), 1 / len(self.colors)

    def position_index(self, x: float, y: float) -> tuple[int, int]:
        rows, columns = len(self.colors), len(self.colors[0])
        return min(rows - 1, int(y * rows)), min(columns - 1, int(x * columns))

    def select_color(self, color: QColor) -> None:
        self.selected = next(((r, c) for r, row in enumerate(self.colors)
                              for c, sample in enumerate(row) if sample.rgb() == color.rgb()), None)
        if self.selected is not None:
            r, c = self.selected
            self.cursor_position = ((c + .5) / len(self.colors[0]), (r + .5) / len(self.colors))
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        dx, dy = self.width() / len(self.colors[0]), self.height() / len(self.colors)
        for r, row in enumerate(self.colors):
            for c, shade in enumerate(row):
                cell = QRectF(c * dx + 1, r * dy + 1, dx - 2, dy - 2)
                painter.fillRect(cell, shade)
                if self.selected == (r, c):
                    _draw_indicator(painter, cell.adjusted(2, 2, -2, -2))
        if self.hasFocus() and self.selected is None:
            r, c = self.position_index(*self.cursor_position)
            _draw_indicator(painter, QRectF(c * dx + 3, r * dy + 3, dx - 6, dy - 6))


class _HuePalette(_ColorSurface):
    def __init__(self) -> None:
        super().__init__("Hue and saturation", 306, 145)
        self.lightness = .5

    def set_hsl(self, hue: float, saturation: float, lightness: float) -> None:
        self.cursor_position = hue, 1 - saturation
        self.lightness = lightness
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        hue = QLinearGradient(0., 0., float(self.width()), 0.)
        for i in range(7):
            hue.setColorAt(i / 6, QColor.fromHslF((i % 6) / 6, 1., self.lightness))
        painter.fillRect(self.rect(), hue)
        saturation = QLinearGradient(0., 0., 0., float(self.height()))
        saturation.setColorAt(0, QColor(0, 0, 0, 0))
        saturation.setColorAt(1, QColor.fromHslF(0., 0., self.lightness))
        painter.fillRect(self.rect(), saturation)
        x, y = self.cursor_position
        x = min(self.width() - 6, max(6., x * self.width()))
        y = min(self.height() - 6, max(6., y * self.height()))
        _draw_indicator(painter, QRectF(x - 4, y - 4, 8, 8))


class _LightnessRamp(_ColorSurface):
    def __init__(self) -> None:
        super().__init__("Lightness", 24, 145)
        self.middle = QColor("#808080")

    def set_hsl(self, hue: float, saturation: float, lightness: float) -> None:
        self.middle = QColor.fromHslF(hue, saturation, .5)
        self.cursor_position = .5, 1 - lightness
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        ramp = QLinearGradient(0., 0., 0., float(self.height()))
        ramp.setColorAt(0, QColor("#FFFFFF"))
        ramp.setColorAt(.5, self.middle)
        ramp.setColorAt(1, QColor("#000000"))
        painter.fillRect(self.rect(), ramp)
        y = min(self.height() - 3, max(3., self.cursor_position[1] * self.height()))
        _draw_indicator(painter, QRectF(2, y - 2, self.width() - 4, 4))


class _ColorPreview(QWidget):
    def __init__(self, color: QColor) -> None:
        super().__init__()
        self.setMinimumHeight(34)
        self.color = QColor(color)

    def set_color(self, color: QColor) -> None:
        self.color = color
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        palette = self.palette()
        tile = 7
        for y in range(0, self.height(), tile):
            for x in range(0, self.width(), tile):
                shade = palette.color(QPalette.ColorRole.Base if (x + y) // tile % 2 else QPalette.ColorRole.Mid)
                painter.fillRect(x, y, tile, tile, shade)
        painter.fillRect(self.rect(), self.color)
        painter.setPen(palette.color(QPalette.ColorRole.Mid))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))


class PlotColorDialog(QDialog):
    """Edit one color across a discrete palette, HSL plane, and numeric fields."""

    def __init__(self, initial: QColor, parent: QWidget, title: str) -> None:
        owner = parent.window()
        # A swatch's local stylesheet must never cascade into its color dialog.
        super().__init__(None if isinstance(owner, QPushButton) else owner)
        self.setObjectName("PlotColorDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle(tr(title))
        initial = initial if initial.isValid() else QColor("#000000")
        self.selection: str | None = None
        self._rgb = QColor(initial)
        self._hsl = (0., 0., .0)

        body = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self._tab_max_height = self.tabs.maximumHeight()
        self.standard = _StandardPalette()
        self.standard.picked.connect(self._choose_preset)
        standard = QWidget()
        standard_layout = QVBoxLayout(standard)
        standard_layout.addWidget(self.standard)
        standard_layout.addStretch(1)
        self.tabs.addTab(standard, tr("Standard"))

        custom = QWidget()
        custom_layout = QVBoxLayout(custom)
        spectrum = QHBoxLayout()
        self.hues = _HuePalette()
        self.lightness = _LightnessRamp()
        self.lightness.setFixedWidth(24)
        self.hues.picked.connect(lambda hue, y: self._set_hsl(hue, 1 - y, self._hsl[2]))
        self.lightness.picked.connect(lambda _x, y: self._set_hsl(*self._hsl[:2], 1 - y))
        spectrum.addWidget(self.hues, 1)
        spectrum.addWidget(self.lightness)
        custom_layout.addLayout(spectrum)

        form = QFormLayout()
        self.model = QComboBox()
        self.model.addItems(("RGB", "HSL"))
        self.model.currentIndexChanged.connect(self._refresh_channels)
        form.addRow(tr("Color model"), self.model)
        self.channels: list[tuple[QLabel, QSpinBox]] = []
        for _ in range(3):
            label = QLabel()
            field = QSpinBox()
            label.setBuddy(field)
            field.valueChanged.connect(self._channels_edited)
            form.addRow(label, field)
            self.channels.append((label, field))
        self.hex_edit = QLineEdit()
        self.hex_edit.setProperty("mdsLiteralData", True)
        self.hex_edit.setValidator(QRegularExpressionValidator(QRegularExpression("#?[0-9A-Fa-f]{6}"), self.hex_edit))
        self.hex_edit.textEdited.connect(self._hex_edited)
        form.addRow(tr("Hex color"), self.hex_edit)
        custom_layout.addLayout(form)
        self.tabs.addTab(custom, tr("Custom color"))
        self.tabs.currentChanged.connect(self._sync_tab)
        body.addWidget(self.tabs)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(0, 1000)
        self.opacity_slider.setPageStep(100)
        self.opacity_slider.setAccessibleName(tr("Opacity"))
        self.opacity = QDoubleSpinBox()
        self.opacity.setRange(0, 100)
        self.opacity.setDecimals(1)
        self.opacity.setSuffix(" %")
        self.opacity.setValue(initial.alphaF() * 100)
        self.opacity_slider.setValue(round(self.opacity.value() * 10))
        self.opacity_slider.valueChanged.connect(lambda value: self.opacity.setValue(value / 10))
        self.opacity.valueChanged.connect(self._sync_opacity)
        opacity = QHBoxLayout()
        label = QLabel(tr("Opacity"))
        label.setBuddy(self.opacity)
        opacity.addWidget(label)
        opacity.addWidget(self.opacity_slider, 1)
        opacity.addWidget(self.opacity)
        body.addLayout(opacity)

        previews = QHBoxLayout()
        self.previous = _ColorPreview(initial)
        self.proposed = _ColorPreview(initial)
        for caption, panel in (("Current color", self.previous), ("New color", self.proposed)):
            column = QVBoxLayout()
            text = QLabel(tr(caption))
            text.setBuddy(panel)
            column.addWidget(text)
            column.addWidget(panel)
            previews.addLayout(column, 1)
        body.addLayout(previews)

        self.footer = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.footer.accepted.connect(self.accept)
        self.footer.rejected.connect(self.reject)
        body.addWidget(self.footer)
        self.set_rgb(initial)
        self._sync_tab()

    def add_alternative(self, caption: str, callback: Callable[[], None]) -> None:
        button = self.footer.addButton(tr(caption), QDialogButtonBox.ButtonRole.ResetRole)
        button.clicked.connect(lambda _checked=False: callback())

    def _sync_tab(self) -> None:
        active = self.tabs.currentIndex()
        if active == 0:
            self.tabs.setFixedHeight(self.standard.minimumHeight() + self.tabs.tabBar().sizeHint().height() + 24)
        else:
            self.tabs.setMinimumHeight(0)
            self.tabs.setMaximumHeight(self._tab_max_height)
        self.tabs.updateGeometry()
        self.adjustSize()
        if active == 0 and not self.hex_edit.hasAcceptableInput():
            self.hex_edit.setText(self._rgb.name().upper())
            self.footer.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)

    def _choose_preset(self, x: float, y: float) -> None:
        row, column = self.standard.position_index(x, y)
        self.set_rgb(self.standard.colors[row][column])

    def _sync_opacity(self, value: float) -> None:
        with QSignalBlocker(self.opacity_slider):
            self.opacity_slider.setValue(round(value * 10))
        self.proposed.set_color(self.current_color())

    def _set_hsl(self, hue: float, saturation: float, lightness: float) -> None:
        self._hsl = min(hue, .999999), saturation, lightness
        self._rgb = QColor(*rgb_channels(QColor.fromHslF(*self._hsl)))
        self._refresh_color()

    def set_rgb(self, color: QColor) -> None:
        self._rgb = QColor(*rgb_channels(color))
        hue = color.hslHueF()
        # Preserve the user's hue when a neutral value has no defined hue.
        self._hsl = (hue if hue >= 0 else self._hsl[0], color.hslSaturationF(), color.lightnessF())
        self._refresh_color()

    def _refresh_color(self) -> None:
        self.hues.set_hsl(*self._hsl)
        self.lightness.set_hsl(*self._hsl)
        self.standard.select_color(self._rgb)
        self.hex_edit.setText(self._rgb.name().upper())
        self.footer.button(QDialogButtonBox.StandardButton.Ok).setEnabled(True)
        self._refresh_channels()
        self.proposed.set_color(self.current_color())

    def _refresh_channels(self) -> None:
        if self.model.currentIndex() == 0:
            names, maxima = ("Red", "Green", "Blue"), (255, 255, 255)
            values = rgb_channels(self._rgb)
        else:
            names, maxima = ("Hue", "Saturation", "Lightness"), (359, 100, 100)
            hue, saturation, lightness = self._hsl
            values = (min(359, round(hue * 360)), round(saturation * 100), round(lightness * 100))
        for (label, field), name, maximum, value in zip(self.channels, names, maxima, values, strict=True):
            label.setText(tr(name))
            field.setAccessibleName(tr(name))
            with QSignalBlocker(field):
                field.setRange(0, maximum)
                field.setSuffix(("°" if maximum == 359 else " %") if self.model.currentIndex() else "")
                field.setValue(value)

    def _hex_edited(self, text: str) -> None:
        valid = self.hex_edit.hasAcceptableInput()
        self.footer.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)
        if valid:
            cursor = self.hex_edit.cursorPosition()
            self.set_rgb(QColor("#" + text.removeprefix("#")))
            self.hex_edit.setCursorPosition(cursor)

    def _channels_edited(self) -> None:
        a, b, c = (field.value() for _, field in self.channels)
        if self.model.currentIndex() == 0:
            self.set_rgb(QColor(a, b, c))
        else:
            self._set_hsl(a / 360, b / 100, c / 100)

    def current_color(self) -> QColor:
        color = QColor(self._rgb)
        color.setAlpha(round(self.opacity.value() * 255 / 100))
        return color

    def accept(self) -> None:
        if self.selection is not None or self.hex_edit.hasAcceptableInput():
            super().accept()
