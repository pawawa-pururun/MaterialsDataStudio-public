"""Lightweight entry point for the two independent MDS workspaces."""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer, QUrl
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
from materials_data_studio.ui.theme import DARK, LIGHT, current_theme
from materials_data_studio.ui.workspace_preferences import show_preferences, startup_choices
from materials_data_studio.version import __version__

if TYPE_CHECKING:
    from materials_data_studio.ui.workspace_controller import WorkspaceController

_PATH = Qt.ItemDataRole.UserRole
_PINNED = _PATH + 1
_DATE = _PATH + 2
_KIND = _PATH + 3
_ASSETS = resource_root() / "resources/icons"


class _RecentDocumentDelegate(QStyledItemDelegate):
    """Filename, document type, and actual last-open time in fixed column roles."""

    def sizeHint(self, option, index) -> QSize:
        return QSize(0, max(30, option.fontMetrics.height() + 10))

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
        height = rect.height()
        x = rect.left() + 44
        width = max(0, rect.right() - x - 10)
        date = str(index.data(_DATE) or "")
        name_width = width // 2
        kind_width = width // 5
        date_width = width - name_width - kind_width
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.setFont(option.font)
        painter.setPen(QColor(tokens.text))
        painter.drawText(QRect(x, rect.y(), name_width, height), align,
                         metrics.elidedText(str(index.data()), Qt.TextElideMode.ElideMiddle, name_width - 8))
        painter.setPen(QColor(tokens.text_muted))
        painter.drawText(QRect(x + name_width, rect.y(), kind_width, height), align,
                         metrics.elidedText(str(index.data(_KIND) or ""), Qt.TextElideMode.ElideRight, kind_width - 4))
        painter.drawText(QRect(x + name_width + kind_width, rect.y(), date_width, height),
                         Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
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
        self.resize(830, 420)
        self.setMinimumSize(620, 330)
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
        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction("Open files…", self._browse, QKeySequence.StandardKey.Open)
        file_menu.addAction("New Analysis Session", lambda: self._new("analysis"))
        file_menu.addAction("New Graph Document", lambda: self._new("graph"))
        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction("Documentation", self._documentation)
        help_menu.addAction("Recovery Center", lambda: manager.recovery(self))
        help_menu.addAction("Check for updates…", self._check_updates)

        body = QHBoxLayout()
        body.setSpacing(12)
        launch = QWidget()
        launch.setProperty("sidebarPanel", True)
        actions = QVBoxLayout(launch)
        actions.setContentsMargins(8, 6, 8, 6)
        actions.addWidget(_label("Start", "section"))
        for title, handler, icon in (
            ("Open files…", self._browse, "open"),
            ("New Analysis Session", lambda: self._new("analysis"), "new"),
            ("New Graph Document", lambda: self._new("graph"), "new"),
            ("Example Data", self._examples, "examples"),
        ):
            button = _button(title, handler, primary=icon == "open", quiet=icon != "open")
            self._icons.append((button, icon))
            actions.addWidget(button)
        actions.addStretch(1)
        body.addWidget(launch, 0)
        recent = QVBoxLayout()
        recent.addWidget(_label("Recent Files", "section"))
        header = QHBoxLayout()
        header.setContentsMargins(44, 0, 10, 0)
        for label, stretch in (("Name", 5), ("Type", 2), ("Last opened", 3)):
            text = _label(label, "muted")
            if label == "Last opened":
                text.setAlignment(Qt.AlignmentFlag.AlignRight)
            header.addWidget(text, stretch)
        self.recent_header = QWidget()
        self.recent_header.setLayout(header)
        recent.addWidget(self.recent_header)
        recent.addWidget(self._recent_panel(), 1)
        body.addLayout(recent, 1)
        content.addLayout(body, 1)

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
        row.addWidget(_label(APP_NAME, "product"))
        row.addStretch()
        row.addWidget(_label(f"v{__version__}", "version"))
        return row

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
            item.setData(_KIND, kind)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, ", ".join(filter(None, (title, kind, str(path.parent), accessed))))
            item.setToolTip(entry.path)
            self.recent.addItem(item)
            if entry.path == selected_path:
                self.recent.setCurrentItem(item)
        self.recent_header.setVisible(bool(self.recent.count()))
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
