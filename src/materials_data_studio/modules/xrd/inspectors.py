"""Shared, keyboard-accessible controls for the desktop diffraction inspectors."""
from PySide6.QtCore import QEvent, QObject, QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.ui.localization import tr


def phase_color(index):
    from materials_data_studio.ui.theme import current_theme, resolve_theme
    colors = ("#82b5ff", "#ffb473", "#66dcc4", "#ccb2ff") if resolve_theme(current_theme()) == "dark" else (
        "#205fc6", "#bc6223", "#008576", "#804bc0")
    return colors[index % len(colors)]


def heading(title):
    label = summary()
    label.setText(tr(title))
    label.setStyleSheet("font-weight:600;padding-top:6px;padding-bottom:3px")
    return label


def summary():
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


def row(*widgets):
    host = QWidget()
    layout = QHBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    for widget in widgets:
        layout.addWidget(widget)
    return host


def footer(body, *actions):
    host = QWidget()
    host.setProperty("sidebarPanel", True)
    host.setProperty("xrdInspector", True)
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(body, 1)
    for action in actions:
        layout.addWidget(action)
    return host


def compact(form):
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setVerticalSpacing(7)


def inspector(pane, scroll_class=QScrollArea):
    pane.setProperty("sidebarPanel", True)
    pane.setProperty("xrdInspector", True)
    for control in [*pane.findChildren(QComboBox), *pane.findChildren(QAbstractSpinBox)]:
        control.setMinimumWidth(74)
        control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        if isinstance(control, QComboBox):
            control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            control.setMinimumContentsLength(6)
            control.currentTextChanged.connect(control.setToolTip)
            control.setToolTip(control.currentText())
    scroll = scroll_class()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setWidget(pane)
    if scroll_class is QScrollArea:
        scroll.setMinimumWidth(260)
    scroll.setProperty("sidebarPanel", True)
    return scroll


def style_panels(container, theme):
    """Keep the inspector and selected segment readable across theme changes."""
    from materials_data_studio.ui.theme import DARK, LIGHT

    tokens = DARK if theme == "dark" else LIGHT
    for panel in container.findChildren(QWidget):
        if panel.property("xrdInspector"):
            panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            panel.setStyleSheet(
                f"QWidget[xrdInspector=true] {{background:{tokens.background};color:{tokens.text};}}"
                f"QListWidget::item:selected {{background:{tokens.selection};color:{tokens.text};}}"
            )


class RangeDraw(QObject):
    """Intercept left drags only during explicit exclusion picking."""
    def __init__(self, plot, button, append):
        super().__init__(button)
        from PySide6.QtGui import QShortcut
        self.button = button
        self.plot = plot
        self.append = append
        self.start = None
        self.origin = 0
        self.band = QWidget(plot.viewport())
        self.band.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.band.setStyleSheet("background:rgba(190,70,70,45);border:1px solid #ba6666")
        self.band.hide()
        button.setCheckable(True)
        button.toggled.connect(self.mode)
        self.escape = QShortcut(Qt.Key.Key_Escape, button)
        self.escape.activated.connect(lambda: button.setChecked(False))
        self.escape.setEnabled(False)
        button.installEventFilter(self)
        plot.viewport().installEventFilter(self)

    def mode(self, enabled):
        self.escape.setEnabled(enabled)
        self.band.hide()
        self.start = None
        if enabled:
            self.plot.viewport().setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.plot.viewport().unsetCursor()

    def eventFilter(self, obj, event):
        if not self.button.isChecked():
            return False
        kind = event.type()
        if kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.button.setChecked(False)
            return True
        if obj is self.button:
            return False
        if kind == QEvent.Type.MouseMove and self.start is not None:
            edge = event.position().toPoint().x()
            rect = self.plot.getViewBox().sceneBoundingRect()
            self.band.setGeometry(min(self.origin, edge), round(rect.top()), abs(edge-self.origin), round(rect.height()))
            self.band.show()
            return True
        if kind not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease) or event.button() != Qt.MouseButton.LeftButton:
            return False
        box = self.plot.getViewBox()
        point = self.plot.mapToScene(event.position().toPoint())
        x = box.mapSceneToView(point).x()
        if kind == QEvent.Type.MouseButtonPress:
            if not box.sceneBoundingRect().contains(point):
                return False
            self.origin = event.position().toPoint().x()
            self.start = x
        elif self.start is not None:
            low, high = sorted((self.start, x))
            self.button.setChecked(False)
            if high > low:
                self.append(low, high)
        return True


def log_slider(field):
    import math

    from PySide6.QtWidgets import QSlider
    slider = QSlider(Qt.Orientation.Horizontal)
    slider.setAccessibleName(tr("Smoothness λ"))
    slider.setRange(round(100 * math.log10(field.minimum())), round(100 * math.log10(field.maximum())))

    def reflect(value):
        with QSignalBlocker(slider):
            slider.setValue(round(100 * math.log10(value)))

    reflect(field.value())
    field.valueChanged.connect(reflect)
    slider.valueChanged.connect(lambda value: field.setValue(10 ** (value / 100)))
    return slider
