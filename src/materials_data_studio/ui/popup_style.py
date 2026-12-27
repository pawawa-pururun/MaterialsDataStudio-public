"""Theme-native popup styling shared by Qt choice controls."""

from __future__ import annotations

from PySide6.QtCore import (
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QGraphicsEffect,
    QLineEdit,
    QMenu,
    QPushButton,
    QSpinBox,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
    QWidgetAction,
)


def _side_field(control: QWidget) -> bool:
    if isinstance(control, QPushButton) and (
        control.property("primary") or control.property("sidebarIcon")
        or control.property("segment") or control.property("rangeChip")
        or control.property("buttonRole") not in (None, "secondary")
    ):
        return False
    node = control.parentWidget()
    while node is not None:
        if isinstance(node, (QAbstractItemView, QMenu, QComboBox, QSpinBox, QDoubleSpinBox)):
            return False
        if node.property("sidebarPanel"):
            return True
        if node.isWindow():
            break
        node = node.parentWidget()
    return False


class _ChoiceDelegate(QStyledItemDelegate):
    def __init__(self, combo: QComboBox, view: QAbstractItemView) -> None:
        super().__init__(view)
        self.combo = combo

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        return QSize(size.width() + 24, size.height())

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> None:
        from materials_data_studio.ui.theme import DARK, LIGHT, current_theme

        state = QStyle.StateFlag
        selected = bool(option.state & (state.State_Selected | state.State_MouseOver))
        enabled = bool(option.state & state.State_Enabled)
        tokens = DARK if current_theme() == "dark" else LIGHT
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if selected and enabled:
            painter.setBrush(QColor(tokens.selection))
            painter.drawRoundedRect(QRectF(option.rect.adjusted(2, 1, -2, -1)), 5, 5)
        if index.row() == self.combo.currentIndex() and index.parent() == self.combo.rootModelIndex():
            painter.setBrush(QColor(tokens.text_muted))
            painter.drawEllipse(QRectF(option.rect.left() + 9, option.rect.center().y() - 2, 4, 4))
        painter.restore()
        text = QStyleOptionViewItem(option)
        text.state &= ~(state.State_Selected | state.State_MouseOver | state.State_HasFocus)
        text.rect.adjust(19, 0, -3, 0)
        super().paint(painter, text, index)


class _FrostedPopup(QGraphicsEffect):
    """Draw the backdrop separately from the menu items and keyboard highlight."""

    def __init__(self, frame: QWidget) -> None:
        super().__init__(frame)
        self.backdrop = QImage()
        self.backdrop_rect = QRectF()

    def capture(self) -> None:
        frame = self.parent()
        if not isinstance(frame, QWidget) or not frame.isVisible():
            return
        parent = frame.parentWidget() or QApplication.activeWindow()
        while parent is not None and parent.window().windowType() == Qt.WindowType.Popup:
            parent = parent.window().parentWidget()
        if parent is None:
            return
        window = parent.window()
        area = QRect(window.mapFromGlobal(frame.mapToGlobal(QPoint())), frame.size())
        # Capture only the app underneath the popup, with padding for the blur.
        # The downsampled blur has a 7 px radius, approximately 14 logical pixels.
        region = area.adjusted(-36, -36, 36, 36).intersected(window.rect())
        if not window.isVisible() or region.isEmpty():
            return

        from PIL import Image, ImageFilter

        reduced = window.grab(region).toImage().scaled(
            max(1, region.width() // 2), max(1, region.height() // 2),
            Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation,
        ).convertToFormat(QImage.Format.Format_RGBA8888)
        if reduced.isNull():
            return
        width, height = reduced.width(), reduced.height()
        blurred = Image.frombytes("RGBA", (width, height), bytes(reduced.constBits())).filter(ImageFilter.GaussianBlur(7))
        self.backdrop = QImage(blurred.tobytes(), width, height, QImage.Format.Format_RGBA8888).copy()
        self.backdrop_rect = QRectF(region.translated(-area.topLeft()))
        self.update()

    def draw(self, painter: QPainter) -> None:
        from materials_data_studio.ui.theme import DARK, LIGHT, POPUP_ALPHA, current_theme

        tokens = DARK if current_theme() == "dark" else LIGHT
        outline = QPainterPath()
        outline.addRoundedRect(self.sourceBoundingRect().adjusted(.5, .5, -.5, -.5), 9, 9)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(tokens.control_fill)
        fill.setAlpha(POPUP_ALPHA)
        painter.fillPath(outline, fill)
        if not self.backdrop.isNull():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setClipPath(outline)
            painter.setOpacity(.24)
            painter.drawImage(self.backdrop_rect, self.backdrop)
            painter.restore()
        painter.strokePath(outline, QPen(QColor(tokens.border), 1))
        painter.restore()
        self.drawSource(painter)


def _prepare_popup(frame: QWidget) -> None:
    # Windows needs a frameless HWND for per-pixel alpha. The native popup
    # shadow otherwise fills the rounded corners with a rectangular backing.
    if frame.property("mdsFrostedFrame"):
        return
    frame.setProperty("mdsFrostedFrame", True)
    frame.setWindowFlags(frame.windowFlags() | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.NoDropShadowWindowHint)
    frame.setAutoFillBackground(False)
    frame.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    if QApplication.platformName() == "windows":
        # Keep the initial native surface transparent until Qt has painted it.
        frame.setWindowOpacity(0.)


def prepare_menu_tree(menu: QMenu) -> None:
    """Prepare menus already polished by a widget library before MDS applied its theme."""
    _prepare_popup(menu)
    for action in menu.actions():
        if isinstance(action, QWidgetAction):
            form = action.defaultWidget()
            layout = form.layout() if form is not None else None
            if layout is not None:
                # The stock plot forms have zero gaps. Reserve their final
                # geometry before the first popup, including nested submenus.
                layout.setSpacing(6)
                layout.setContentsMargins(6, 6, 6, 6)
        submenu = action.menu()
        if isinstance(submenu, QMenu):
            prepare_menu_tree(submenu)


class _PopupStyle(QObject):
    """Apply alpha-capable frames before Qt creates their native popup windows."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() not in {QEvent.Type.Polish, QEvent.Type.Show, QEvent.Type.Hide} or not isinstance(watched, QWidget):
            return False
        if event.type() != QEvent.Type.Hide and isinstance(watched, (QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPushButton)):
            side = _side_field(watched)
            if bool(watched.property("sideField")) != side:
                watched.setProperty("sideField", side)
                if event.type() == QEvent.Type.Show:
                    watched.style().unpolish(watched)
                    watched.style().polish(watched)
        if event.type() == QEvent.Type.Polish and isinstance(watched, QLineEdit):
            if watched.placeholderText().startswith(("Filter ", "Search ", "Find ", "検索", "絞り込", "フィルタ")):
                from materials_data_studio.ui.controls import search_field

                search_field(watched)
            return False
        if event.type() == QEvent.Type.Polish and isinstance(watched, QSpinBox | QDoubleSpinBox):
            if watched.alignment() & Qt.AlignmentFlag.AlignLeft:
                watched.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return False
        if isinstance(watched, QMenu):
            if event.type() == QEvent.Type.Polish:
                _prepare_popup(watched)
            if event.type() == QEvent.Type.Show:
                for action in watched.actions():
                    form = action.defaultWidget() if isinstance(action, QWidgetAction) else None
                    if form is None or form.property("popupForm"):
                        continue
                    form.setProperty("popupForm", True)
                    form.setAutoFillBackground(False)
                    form.style().unpolish(form)
                    form.style().polish(form)
                    layout = form.layout()
                    if layout is not None:
                        layout.setContentsMargins(6, 6, 6, 6)
                self._show_backdrop(watched)
            elif event.type() == QEvent.Type.Hide:
                self._reset_backdrop(watched)
            return False
        if watched.metaObject().className() != "QComboBoxPrivateContainer":
            return False
        if event.type() == QEvent.Type.Hide:
            self._reset_backdrop(watched)
            return False
        combo = watched.parentWidget()
        view = watched.findChild(QAbstractItemView)
        if not isinstance(combo, QComboBox) or view is None:
            return False
        if not watched.property("mdsChoicePopup"):
            watched.setProperty("mdsChoicePopup", True)
            _prepare_popup(watched)
            viewport = view.viewport()
            view.setAutoFillBackground(False)
            viewport.setAutoFillBackground(False)
            palette = view.palette()
            palette.setColor(QPalette.ColorRole.Base, Qt.GlobalColor.transparent)
            palette.setColor(QPalette.ColorRole.Window, Qt.GlobalColor.transparent)
            view.setPalette(palette)
            viewport.setPalette(palette)
            layout = watched.layout()
            if layout is not None:
                layout.setContentsMargins(5, 5, 5, 5)
            delegate = view.itemDelegate()
            if delegate is not None and delegate.metaObject().className() in {"QComboBoxDelegate", "QComboMenuDelegate"}:
                view.setItemDelegate(_ChoiceDelegate(combo, view))
                view.setMouseTracking(True)
        if event.type() == QEvent.Type.Show:
            self._show_backdrop(watched, combo, view)
        return False

    def _show_backdrop(
        self, frame: QWidget, combo: QComboBox | None = None, view: QAbstractItemView | None = None,
    ) -> None:
        native = QApplication.platformName() == "windows"
        if native and frame.windowOpacity() != 0.:
            frame.setWindowOpacity(0.)
        if frame.graphicsEffect() is None:
            frame.setGraphicsEffect(_FrostedPopup(frame))

        def present() -> None:
            if not frame.isVisible():
                return
            if combo is not None and view is not None:
                self._fit_contents(frame, combo, view)
            effect = frame.graphicsEffect()
            if isinstance(effect, _FrostedPopup):
                effect.capture()
            if native:
                frame.repaint()
                frame.setWindowOpacity(1.)

        QTimer.singleShot(0, frame, present)

    @staticmethod
    def _reset_backdrop(frame: QWidget) -> None:
        if isinstance(frame.graphicsEffect(), _FrostedPopup):
            if QApplication.platformName() == "windows":
                frame.setWindowOpacity(0.)
            # Release the effect and captured window pixels before a later style change.
            frame.setGraphicsEffect(None)  # pyright: ignore[reportArgumentType]

    @staticmethod
    def _fit_contents(frame: QWidget, combo: QComboBox, view: QAbstractItemView) -> None:
        if not frame.isVisible():
            return
        viewport = view.viewport()
        visible_rows = min(combo.count(), combo.maxVisibleItems())
        required_height = frame.height() - viewport.height() + sum(
            max(0, view.sizeHintForRow(row)) for row in range(visible_rows)
        )
        required_width = frame.width() - viewport.width() + view.sizeHintForColumn(combo.modelColumn())
        screen = frame.screen()
        if screen is None:
            return
        available = screen.availableGeometry()
        width = min(max(frame.width(), required_width), available.width())
        height = min(max(frame.height(), required_height), available.height())
        if (width, height) == (frame.width(), frame.height()):
            return
        x = max(available.left(), min(frame.x(), available.right() + 1 - width))
        y = max(available.top(), min(frame.y(), available.bottom() + 1 - height))
        frame.setGeometry(x, y, width, height)


def install_popup_style(app: QApplication) -> None:
    if app.findChild(_PopupStyle, "MdsPopupStyle") is None:
        for effect in (Qt.UIEffect.UI_AnimateCombo, Qt.UIEffect.UI_AnimateMenu, Qt.UIEffect.UI_FadeMenu):
            app.setEffectEnabled(effect, False)
        style = _PopupStyle(app)
        style.setObjectName("MdsPopupStyle")
        from materials_data_studio.ui.application_events import listen
        listen(app, style, QEvent.Type.Polish, QEvent.Type.Show, QEvent.Type.Hide)
