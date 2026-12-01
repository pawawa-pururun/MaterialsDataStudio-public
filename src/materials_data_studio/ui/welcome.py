"""Lightweight entry point for the two independent MDS workspaces."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.config import APP_NAME
from materials_data_studio.core.recent_documents import change_recent, recent_documents
from materials_data_studio.core.settings import create_settings
from materials_data_studio.core.startup_routing import (
    STARTUP_SETTING,
    StartupRequest,
    startup_mode,
    workspace_for,
)
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.icons import resource_root, toolbar_icon
from materials_data_studio.ui.localization import tr
from materials_data_studio.ui.theme import DARK, LIGHT, ThemeTokens, current_theme
from materials_data_studio.ui.workspace_preferences import show_preferences, startup_choices
from materials_data_studio.version import __version__

if TYPE_CHECKING:
    from materials_data_studio.ui.workspace_controller import WorkspaceController

_PATH = Qt.ItemDataRole.UserRole
_PINNED = _PATH + 1
_DATE = _PATH + 2
_ASSETS = resource_root() / "resources/icons"


class _WorkspacePreview(QWidget):
    """Paint distinct synthetic previews at a shared, fixed aspect ratio."""

    def __init__(self, kind: str) -> None:
        super().__init__()
        self.kind = kind
        self.setFixedHeight(74)

    def paintEvent(self, event) -> None:
        tokens = DARK if current_theme() == "dark" else LIGHT
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = 172, 66
        scale = min((self.width() - 20) / width, (self.height() - 8) / height)
        painter.translate((self.width() - width * scale) / 2, (self.height() - height * scale) / 2)
        painter.scale(scale, scale)
        if self.kind == "analysis":
            self._diffraction(painter, tokens)
        else:
            self._fit(painter, tokens)

    @staticmethod
    def _diffraction(painter: QPainter, tokens: ThemeTokens) -> None:
        peaks = [(0, 0), (18, 0), (24, 2), (29, 14), (33, 1), (53, 0), (57, 2),
                 (62, 9), (66, 1), (85, 0), (92, 2), (97, 17), (101, 2),
                 (111, 0), (123, 0), (130, 7), (133, 1), (151, 0), (156, 5),
                 (160, 0), (168, 0)]
        for baseline, amplitude, color in (
            (18, .8, tokens.text_muted), (36, .74, tokens.text_muted), (54, 1., tokens.primary),
        ):
            path = QPainterPath()
            path.moveTo(2, baseline)
            for x, y in peaks[1:]:
                path.lineTo(2 + x, baseline - amplitude * y)
            painter.setPen(QPen(QColor(color), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        painter.setPen(QPen(QColor(tokens.primary), 1))
        for x in (31, 64, 99, 132, 158):
            painter.drawLine(x, 59, x, 65)

    @staticmethod
    def _fit(painter: QPainter, tokens: ThemeTokens) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(tokens.text_muted), 1))
        painter.drawLine(9, 4, 9, 60)
        painter.drawLine(9, 60, 169, 60)
        for x in (41, 73, 105, 137):
            painter.drawLine(x, 60, x, 63)
        for y in (16, 32, 48):
            painter.drawLine(6, y, 9, y)

        curve = QPainterPath()
        curve.moveTo(15, 53)
        curve.cubicTo(63, 55, 66, 39, 84, 30)
        curve.cubicTo(103, 19, 115, 13, 159, 11)
        painter.setPen(QPen(QColor(tokens.primary), 2))
        painter.drawPath(curve)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.text_muted))
        for x, y in ((19, 56), (40, 48), (56, 51), (67, 36), (100, 27),
                     (114, 15), (129, 18), (146, 9), (157, 14)):
            painter.drawEllipse(QPointF(x, y), 2.4, 2.4)
        selected_x, selected_y = 84, 30
        guide = QPen(QColor(tokens.text_muted), 1, Qt.PenStyle.DashLine)
        painter.setPen(guide)
        painter.drawLine(9, selected_y, selected_x - 5, selected_y)
        painter.drawLine(selected_x, selected_y + 5, selected_x, 60)
        painter.setPen(QPen(QColor(tokens.primary), 1.5))
        painter.setBrush(QColor(tokens.surface))
        painter.drawRect(QRect(selected_x - 4, selected_y - 4, 8, 8))


class _RecentDocumentDelegate(QStyledItemDelegate):
    """Two text levels with a separate timestamp and middle elision."""

    def sizeHint(self, option, index) -> QSize:
        return QSize(0, max(44, option.fontMetrics.height() * 2 + 10))

    def paint(self, painter, option, index) -> None:
        tokens = DARK if current_theme() == "dark" else LIGHT
        rect = option.rect
        painter.save()
        painter.setClipRect(rect)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(rect, QColor(tokens.selection))
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(rect, QColor(tokens.hover))
        painter.setPen(QColor(tokens.border))
        painter.drawLine(rect.left() + 10, rect.bottom(), rect.right() - 10, rect.bottom())
        if option.state & QStyle.StateFlag.State_HasFocus:
            pen = QPen(QColor(tokens.primary), 1, Qt.PenStyle.DotLine)
            painter.setPen(pen)
            painter.drawRect(rect.adjusted(1, 1, -2, -2))

        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(icon, QIcon):
            icon.paint(painter, QRect(rect.left() + 10, rect.center().y() - 12, 24, 24))
        metrics = option.fontMetrics
        height = metrics.height()
        top = rect.center().y() - height + 1
        x = rect.left() + 44
        width = max(0, rect.right() - x - 10)
        date = str(index.data(_DATE) or "")
        date_width = min(metrics.horizontalAdvance(date), width // 3)
        name_width = max(0, width - date_width - 14)
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setFont(option.font)
        painter.setPen(QColor(tokens.text))
        painter.drawText(QRect(x, top, name_width, height), align,
                         metrics.elidedText(str(index.data()), Qt.TextElideMode.ElideMiddle, name_width))
        painter.setPen(QColor(tokens.text_muted))
        directory = str(Path(str(index.data(_PATH))).parent)
        painter.drawText(QRect(x, top + height, width, height), align,
                         metrics.elidedText(directory, Qt.TextElideMode.ElideMiddle, width))
        painter.drawText(QRect(x + width - date_width, top, date_width, height), align,
                         metrics.elidedText(date, Qt.TextElideMode.ElideRight, date_width))
        painter.restore()


def _label(text: str, role: str) -> QLabel:
    label = QLabel(text)
    label.setProperty("welcomeRole", role)
    return label


def _button(text: str, callback: Callable[[], None], *, primary: bool = False, quiet: bool = False) -> QPushButton:
    button = QPushButton(text)
    if primary:
        button.setProperty("primary", True)
    if quiet:
        button.setProperty("welcomeQuiet", True)
    button.clicked.connect(lambda _checked=False: callback())
    return button


def _footer_icon(name: str, color: str, ratio: float) -> QIcon:
    shapes = {
        "documentation": [[(3, 2), (9, 2), (13, 6), (13, 14), (3, 14), (3, 2)],
                          [(9, 2), (9, 6), (13, 6)], [(5, 9), (11, 9)], [(5, 11), (11, 11)]],
        "examples": [[(2, 13), (2, 3)], [(2, 13), (14, 13)], [(4, 10), (7, 6), (10, 9), (14, 4)]],
        "recovery": [[(2, 8), (3, 5), (6, 2.5), (10, 2.5), (13, 5), (14, 8),
                      (13, 11), (10, 14), (6, 14), (4, 12)], [(2, 4), (2, 8), (6, 8)]],
        "updates": [[(13, 6), (11, 3), (7, 2), (4, 4), (3, 6)],
                    [(10, 6), (13, 6), (13, 3)], [(3, 10), (5, 13), (9, 14), (12, 12), (13, 10)],
                    [(6, 10), (3, 10), (3, 13)]],
        "preferences": [[(2, 4), (14, 4)], [(2, 8), (14, 8)], [(2, 12), (14, 12)],
                         [(6, 2), (6, 6)], [(10, 6), (10, 10)], [(5, 10), (5, 14)]],
    }
    pixmap = QPixmap(round(16 * ratio), round(16 * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.25)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    for points in shapes[name]:
        path = QPainterPath()
        path.moveTo(*points[0])
        for x, y in points[1:]:
            path.lineTo(x, y)
        painter.drawPath(path)
    painter.end()
    return QIcon(pixmap)


class WelcomeWindow(QMainWindow):
    def __init__(self, manager: WorkspaceController) -> None:
        super().__init__()
        self.manager = manager
        self.setWindowTitle("Welcome Screen")
        self.setAcceptDrops(True)
        self.resize(780, 562)
        self.setMinimumSize(570, 340)
        self._icons: list[tuple[QPushButton, str]] = []
        scroll = QScrollArea()
        scroll.setObjectName("WelcomeScroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root = QWidget()
        root.setObjectName("WelcomeContent")
        scroll.setWidget(root)
        self.setCentralWidget(scroll)
        content = QVBoxLayout(root)
        content.setContentsMargins(20, 12, 20, 8)
        content.setSpacing(8)
        content.addLayout(self._header())
        content.addSpacing(4)

        cards = QHBoxLayout()
        cards.setSpacing(12)
        cards.addWidget(self._card("analysis", "Materials Analysis",
                                  "Analyze XRD, magnetism, heat capacity, and electrical transport data.",
                                  "New Analysis Session", "Open Analysis Session…"), 1)
        cards.addWidget(self._card("graph", "Graph Editor",
                                  "Create scientific plots, process waves, and prepare publication figures.",
                                  "New Graph Document", "Open Graph Document…"), 1)
        content.addLayout(cards)

        recent_heading = QHBoxLayout()
        recent_heading.addWidget(_label("Recent Files", "section"))
        recent_heading.addStretch()
        browse = _button("Browse…", lambda: self._browse(), quiet=True)
        self._icons.append((browse, "open"))
        self.recent_browse = browse
        recent_heading.addWidget(browse)
        content.addLayout(recent_heading)
        content.addWidget(self._recent_panel(), 1)

        separator = QFrame()
        separator.setObjectName("WelcomeSeparator")
        separator.setFixedHeight(1)
        content.addWidget(separator)
        startup = QHBoxLayout()
        startup.addWidget(QLabel("On startup"))
        self.startup = startup_choices()
        self.startup.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.startup.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.startup.setAccessibleName(tr("On startup"))
        self.startup.currentIndexChanged.connect(lambda: create_settings().setValue(STARTUP_SETTING, self.startup.currentData()))
        startup.addWidget(self.startup)
        startup.addStretch()
        preferences = _button("Preferences", lambda: show_preferences(self), quiet=True)
        self._icons.append((preferences, "preferences"))
        startup.addWidget(preferences)
        content.addLayout(startup)

        footer = QHBoxLayout()
        footer.setSpacing(4)
        for title, callback, icon in (
            ("Documentation", self._documentation, "documentation"),
            ("Example Data", self._examples, "examples"),
            ("Recovery Center", lambda: manager.recovery(self), "recovery"),
        ):
            button = _button(title, callback, quiet=True)
            self._icons.append((button, icon))
            footer.addWidget(button)
        footer.addStretch()
        self.check_updates = _button("Check for updates…", self._check_updates, quiet=True)
        self._icons.append((self.check_updates, "updates"))
        footer.addWidget(self.check_updates)
        content.addLayout(footer)
        self.refresh_language()

    def _check_updates(self) -> None:
        from materials_data_studio.ui.updates import controller

        controller().check(self)

    def _header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        icon = QLabel()
        icon.setFixedSize(44, 44)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo = self.windowIcon()
        if logo.isNull():
            logo = QIcon(str(_ASSETS / "materials-data-studio.ico"))
        icon.setPixmap(logo.pixmap(QSize(44, 44), self.devicePixelRatioF()))
        row.addWidget(icon)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        titles.addWidget(_label(APP_NAME, "product"))
        titles.addWidget(_label("Scientific data analysis and visualization", "muted"))
        row.addLayout(titles, 1)
        row.addWidget(_label(f"v{__version__}", "version"), alignment=Qt.AlignmentFlag.AlignTop)
        return row

    def _card(self, kind: str, title: str, description: str, new: str, opened: str) -> QFrame:
        panel = QFrame()
        panel.setObjectName("WelcomeWorkspace")
        actions = QVBoxLayout(panel)
        actions.setContentsMargins(12, 10, 12, 10)
        actions.setSpacing(5)
        actions.addWidget(_WorkspacePreview(kind))
        heading = _label(title, "workspace")
        heading.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        actions.addWidget(heading)
        label = _label(description, "muted")
        label.setWordWrap(True)
        label.setMinimumHeight(max(36, label.fontMetrics().height() * 2))
        actions.addWidget(label)
        actions.addStretch()
        primary = _button(new, lambda: self._new(kind), primary=True)
        secondary = _button(opened, lambda: self._browse(kind))
        self._icons.extend(((primary, "new"), (secondary, "open")))
        for button in (primary, secondary):
            button.setMinimumHeight(29)
            actions.addWidget(button)
        return panel

    def _recent_panel(self) -> QStackedWidget:
        self.recent_pages = QStackedWidget()
        self.recent_pages.setObjectName("WelcomeRecent")
        self.recent_pages.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.recent_pages.setMinimumHeight(102)
        self.recent = QListWidget()
        self.recent.setObjectName("WelcomeRecentList")
        self.recent.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.recent.setItemDelegate(_RecentDocumentDelegate(self.recent))
        self.recent.setUniformItemSizes(True)
        self.recent.setMouseTracking(True)
        self.recent.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._recent_menu)
        self.recent.itemActivated.connect(self._open_recent)
        self.recent.installEventFilter(self)
        context = QAction(self.recent)
        context.setShortcuts([QKeySequence("Shift+F10"), QKeySequence(Qt.Key.Key_Menu)])
        context.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        context.triggered.connect(lambda: self._show_recent_actions(self.recent.currentItem()))
        self.recent.addAction(context)
        self.recent_pages.addWidget(self.recent)

        empty = QWidget()
        empty.setObjectName("WelcomeRecentEmpty")
        layout = QVBoxLayout(empty)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)
        layout.addStretch()
        headline = _label("No recent documents", "section")
        headline.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(headline)
        hint = _label("Create a new session or drop files here.", "muted")
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(_button("Browse files…", lambda: self._browse(), quiet=True))
        actions.addWidget(_button("Explore example data", self._examples, quiet=True))
        actions.addStretch()
        layout.addLayout(actions)
        layout.addStretch()
        self.recent_pages.addWidget(empty)
        return self.recent_pages

    def _refresh_icons(self) -> None:
        theme = current_theme()
        key = getattr(self, "_icon_theme", None)
        if key == theme:
            return
        self._icon_theme = theme
        tokens = DARK if theme == "dark" else LIGHT
        for button, name in self._icons:
            icon = (toolbar_icon(name, theme) if name in {"new", "open"}
                    else _footer_icon(name, tokens.text_muted, self.devicePixelRatioF()))
            if button.property("primary"):
                pixmap = icon.pixmap(QSize(16, 16), self.devicePixelRatioF())
                painter = QPainter(pixmap)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                painter.fillRect(pixmap.rect(), QColor(tokens.on_primary))
                painter.end()
                icon = QIcon(pixmap)
            button.setIcon(icon)
            button.setIconSize(QSize(16, 16))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange and hasattr(self, "_icons"):
            self._refresh_icons()

    def sync_startup(self) -> None:
        self.startup.setCurrentIndex(self.startup.findData(startup_mode()))

    def refresh_language(self) -> None:
        self.startup.setAccessibleName(tr("On startup"))
        self.recent.setAccessibleName(tr("Recent Files"))
        current = self.recent.currentItem()
        selected_path = current.data(_PATH) if current else None
        self.recent.clear()
        for entry in recent_documents():
            path = Path(entry.path)
            analysis = workspace_for(path) == "analysis"
            kind = tr("Analysis Session" if analysis else "Graph Document")
            title = path.name + (f"  · {tr('Pinned')}" if entry.pinned else "")
            try:
                accessed = datetime.fromisoformat(entry.accessed).astimezone().strftime("%Y-%m-%d %H:%M")
            except ValueError:
                accessed = ""
            item = QListWidgetItem(QIcon(str(_ASSETS / ("mdss.png" if analysis else "mdsg.png"))), title)
            item.setData(_PATH, entry.path)
            item.setData(_PINNED, entry.pinned)
            item.setData(_DATE, accessed)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, ", ".join(filter(None, (title, kind, str(path.parent), accessed))))
            item.setToolTip(entry.path)
            self.recent.addItem(item)
            if entry.path == selected_path:
                self.recent.setCurrentItem(item)
        self.recent_browse.setVisible(bool(self.recent.count()))
        self.recent_pages.setCurrentIndex(0 if self.recent.count() else 1)
        if self.recent.hasFocus() and self.recent.currentRow() < 0 and self.recent.count():
            self.recent.setCurrentRow(0)
        self._refresh_icons()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        from materials_data_studio.core.startup_metrics import mark
        mark("first_paint")

    def showEvent(self, event) -> None:
        self.sync_startup()
        self.refresh_language()
        super().showEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # Qt treats Return as an edit shortcut in item views on macOS.
        if (watched is self.recent and isinstance(event, QKeyEvent)
                and event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and event.modifiers() in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier)):
            item = self.recent.currentItem()
            if item is not None:
                event.accept()
                self._open_recent(item)
                return True
        return super().eventFilter(watched, event)

    def _open_recent(self, item: QListWidgetItem) -> None:
        self.manager.deliver(StartupRequest((Path(item.data(_PATH)),)))

    def _recent_menu(self, point) -> None:
        self._show_recent_actions(self.recent.itemAt(point))

    def _show_recent_actions(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        self.recent.setCurrentItem(item)
        path = Path(item.data(_PATH))
        pinned = bool(item.data(_PINNED))

        def update_pin(value: bool | None) -> None:
            change_recent(path, pinned=value)
            self.refresh_language()

        menu = QMenu(self)
        menu.addAction(tr("Open"), lambda: self.manager.deliver(StartupRequest((path,))))
        menu.addAction(tr("Open containing folder"), lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))))
        menu.addAction(tr("Copy file path"), lambda: QApplication.clipboard().setText(str(path)))
        menu.addSeparator()
        menu.addAction(tr("Unpin" if pinned else "Pin"), lambda: update_pin(not pinned))
        menu.addAction(tr("Remove from Recent Files"), lambda: update_pin(None))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.recent.viewport().mapToGlobal(self.recent.visualItemRect(item).bottomLeft()))


    def _new(self, kind: str) -> None:
        self.manager.deliver(StartupRequest(workspace=kind, new_instance=True))

    def _browse(self, kind: str | None = None) -> None:
        filters = {
            "analysis": "Analysis sessions (*.mdss *.mdsession)",
            "graph": "Graph documents and Igor experiments (*.mdsg *.pxp *.h5xp)",
            None: "Supported data and documents (*.mdss *.mdsession *.mdsg *.pxp *.h5xp *.csv *.tsv *.txt *.dat *.xy *.cif *.ras *.rasx *.xrdml *.itx *.ipf);;All files (*)",
        }
        filenames, _ = QFileDialog.getOpenFileNames(self, tr("Open File"), "", filters[kind])
        if filenames:
            self.manager.deliver(StartupRequest(tuple(map(Path, filenames)), kind))

    def _documentation(self) -> None:
        from materials_data_studio.ui.manual import UserManualDialog, resolve_user_manual_path

        dialog = UserManualDialog(resolve_user_manual_path(str(create_settings().value('appearance/language', 'en'))), self)
        dialog.exec()
        dialog.deleteLater()

    def _examples(self) -> None:
        QDesktopServices.openUrl(QUrl("https://github.com/tanabe0719/MaterialsDataStudio-public/tree/main/docs/demo_data"))

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        urls = event.mimeData().urls()
        if urls and all(url.isLocalFile() for url in urls):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        if not urls or not all(url.isLocalFile() for url in urls):
            event.ignore()
            return
        event.acceptProposedAction()
        paths = tuple(Path(url.toLocalFile()) for url in urls)
        QTimer.singleShot(0, self, lambda: self.manager.deliver(StartupRequest(paths)))
