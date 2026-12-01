"""Application-owned routing and lifetime for independent workspace windows."""
from __future__ import annotations

import json
import logging
from contextlib import suppress
from pathlib import Path
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QSessionManager
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QMessageBox, QToolButton, QWidget
from shiboken6 import isValid

from materials_data_studio.core.recent_documents import path_key
from materials_data_studio.core.settings import create_settings
from materials_data_studio.core.startup_metrics import mark
from materials_data_studio.core.startup_routing import (
    ANALYSIS_IMPORTS,
    ANALYSIS_SUFFIXES,
    DOCUMENT_SUFFIXES,
    GRAPH_SUFFIXES,
    LAST_SETTING,
    RESTORE_SETTING,
    SHARED_SUFFIXES,
    WORKSPACES,
    StartupRequest,
    startup_mode,
    workspace_for,
)
from materials_data_studio.ui.localization import tr

NAMES = {"analysis": "Materials Analysis", "graph": "Graph Editor", "welcome": "Welcome Screen"}
LOGGER = logging.getLogger(__name__)


def workspace_controller() -> WorkspaceController | None:
    return getattr(QApplication.instance(), "_mds_workspaces", None)


class WorkspaceController(QObject):
    def __init__(self, application: QApplication) -> None:
        super().__init__(application)
        self.application = application
        application._mds_workspaces = self  # type: ignore[attr-defined]
        application.setQuitOnLastWindowClosed(False)
        application.commitDataRequest.connect(self._system_shutdown)
        self.windows: dict[QMainWindow, str] = {}
        self.order: list[QMainWindow] = []
        self._pending: list[StartupRequest] = []
        self._routing = False
        self._restoring = False
        self._updating = False

    def install_window(self, window: QMainWindow, kind: str) -> None:
        self.windows[window] = kind
        self.order.append(window)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        window.installEventFilter(self)
        window.destroyed.connect(lambda _object=None, key=window: self._forget(key))
        geometry = create_settings().value(f"workspaces/geometry/{kind}")
        if isinstance(geometry, QByteArray):
            window.restoreGeometry(geometry)
        if kind in WORKSPACES:
            button = QToolButton(window)
            button.setText("Workspace")
            button.setProperty("workspaceButton", True)
            button.setObjectName("WorkspaceMenuButton")
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            menu = QMenu(button)
            button.setMenu(menu)
            menu.aboutToShow.connect(lambda: self.populate_menu(menu, window))
            window.menuBar().setCornerWidget(button, Qt.Corner.TopRightCorner)
            window.windowTitleChanged.connect(self.record_previous)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if isinstance(watched, QMainWindow) and watched in self.windows:
            if event.type() == QEvent.Type.WindowActivate:
                self.order.remove(watched)
                self.order.append(watched)
                kind = self.windows[watched]
                if kind in WORKSPACES and not self._restoring:
                    create_settings().setValue(LAST_SETTING, kind)
            elif event.type() == QEvent.Type.Close:
                create_settings().setValue(f"workspaces/geometry/{self.windows[watched]}", watched.saveGeometry())
                self.record_previous()
        return super().eventFilter(watched, event)

    def _forget(self, window: QMainWindow) -> None:
        if self.windows.pop(window, None) is None:
            return
        self.order.remove(window)
        if not self.windows:
            if not self._routing:
                QTimer.singleShot(0, self._quit_if_empty)
        else:
            self.record_previous()

    def _quit_if_empty(self) -> None:
        if not self.windows and not self._routing and not self._pending:
            self.application.quit()

    def live(self, kind: str | None = None) -> list[QMainWindow]:
        return [window for window in reversed(self.order)
                if isValid(window) and window.isVisible() and (kind is None or self.windows[window] == kind)]

    @staticmethod
    def bring_forward(window: QMainWindow) -> None:
        if not isValid(window):
            return
        if window.isMinimized():
            window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    def open_workspace(self, kind: str, *, new: bool = False, defer: bool = False) -> Any:
        existing = self.live(kind)
        if existing and not new:
            self.bring_forward(existing[0])
            return existing[0]
        if kind == "analysis":
            from materials_data_studio.ui.main_window import MainWindow
            window: QMainWindow = MainWindow(defer_initial_module=defer)
            mark("main_constructed")
        elif kind == "graph":
            from materials_data_studio.tools.graph_window import GraphEditorWindow
            window = GraphEditorWindow()
        elif kind == "welcome":
            from materials_data_studio.ui.welcome import WelcomeWindow
            window = WelcomeWindow(self)
        else:
            raise ValueError("Unknown workspace")
        self.install_window(window, kind)
        self.bring_forward(window)
        if kind in WORKSPACES:
            if not self._restoring:
                create_settings().setValue(LAST_SETTING, kind)
            self.record_previous()
        return window

    def create_workspace(self, kind: str) -> Any:
        window = self.open_workspace(kind, new=True)
        if kind == "graph":
            from materials_data_studio.tools.graph_waves import empty_document
            window.bind_graph_document(empty_document())
            window.editor.saved = True
            window._title()
        return window

    def _document_path(self, window: Any) -> Path | None:
        if self.windows[window] == "analysis":
            return window.state.path
        if self.windows[window] == "graph":
            return window.editor.path if window.editor is not None and window.editor.path is not None else window.opened_path
        return None

    def record_previous(self, *_args: object) -> None:
        if self._restoring or self._updating or self._routing:
            return
        entries = []
        for window in reversed(self.live()):
            kind = self.windows[window]
            if kind in WORKSPACES:
                path = self._document_path(window)
                entries.append({
                    "kind": kind,
                    "path": str(path.absolute()) if path and path.suffix.lower() in DOCUMENT_SUFFIXES else "",
                    "geometry": bytes(window.saveGeometry().toBase64().data()).decode("ascii"),
                })
        if entries:
            settings = create_settings()
            data = json.dumps(entries)
            if settings.value(RESTORE_SETTING) != data:
                settings.setValue(RESTORE_SETTING, data)

    def restore_previous(self) -> bool:
        try:
            entries = json.loads(str(create_settings().value(RESTORE_SETTING, "[]")))
        except ValueError:
            return False
        if not isinstance(entries, list):
            return False
        self._restoring = True
        restored = False
        try:
            for entry in entries[:30]:
                if not isinstance(entry, dict) or entry.get("kind") not in WORKSPACES:
                    continue
                name = entry.get("path")
                window = None
                if name:
                    if not isinstance(name, str):
                        continue
                    path = Path(name)
                    if (path.is_absolute() and path.suffix.lower() in DOCUMENT_SUFFIXES
                            and workspace_for(path) == entry["kind"] and self.open_file(path, quiet=True)):
                        window = next(iter(self.live(entry["kind"])), None)
                else:
                    window = self.open_workspace(entry["kind"], new=True)
                if window is not None:
                    restored = True
                    geometry = entry.get("geometry")
                    if isinstance(geometry, str) and geometry.isascii() and len(geometry) <= 1024:
                        window.restoreGeometry(QByteArray.fromBase64(geometry.encode("ascii")))
        finally:
            self._restoring = False
        return restored

    def _default(self) -> None:
        mode = startup_mode()
        if mode == "restore" and self.restore_previous():
            return
        if mode == "last":
            mode = str(create_settings().value(LAST_SETTING, "welcome"))
        self.open_workspace(mode if mode in WORKSPACES else "welcome")

    def deliver(self, request: StartupRequest) -> None:
        # Imports can enter a nested Qt loop. Queue subsequent IPC deliveries
        # until all files in the current request have been handled.
        self._pending.append(request)
        if self._routing:
            return
        self._routing = True
        try:
            while self._pending:
                current = self._pending.pop(0)
                if current.paths:
                    opened = False
                    parent = next(iter(self.live('welcome')), None)
                    for path in current.paths:
                        opened = self.open_file(path, preferred=current.workspace, parent=parent) or opened
                    if not self.live():
                        self.open_workspace("welcome")
                    elif opened:
                        self.close_welcome()
                elif current.workspace == "activate":
                    active = self.live()
                    if active:
                        self.bring_forward(active[0])
                    else:
                        self._default()
                elif current.workspace == 'restore':
                    if not self.restore_previous():
                        self._default()
                elif current.workspace is not None:
                    self.create_workspace(current.workspace) if current.new_instance else self.open_workspace(current.workspace)
                    if current.workspace != "welcome":
                        self.close_welcome()
                else:
                    self._default()
        except Exception:
            LOGGER.exception("Workspace launch failed")
            parent = next(iter(self.live()), None) or self.open_workspace("welcome")
            QMessageBox.warning(parent, tr("Open File"), tr("Could not open the workspace."))
        finally:
            self._routing = False
            self.record_previous()

    def close_welcome(self) -> None:
        for welcome in self.live("welcome"):
            welcome.close()

    def open_file(self, path: Path, *, preferred: str | None = None, quiet: bool = False, parent: QWidget | None = None) -> bool:
        path = path.absolute()
        try:
            exists = path.is_file()
        except OSError:
            exists = False
        if not exists:
            if not quiet:
                QMessageBox.warning(parent, tr("Open File"), f"{tr('File is unavailable.')}\n{path}")
            return False
        kind = workspace_for(path)
        suffix = path.suffix.lower()
        if kind is None and suffix in SHARED_SUFFIXES:
            if preferred in WORKSPACES:
                kind = preferred
            else:
                prompt = QMessageBox(QMessageBox.Icon.Question, tr("Open File"), path.name, parent=parent)
                analysis = prompt.addButton(tr("Materials Analysis"), QMessageBox.ButtonRole.ActionRole)
                graph = prompt.addButton(tr("Graph Editor"), QMessageBox.ButtonRole.ActionRole)
                prompt.addButton(QMessageBox.StandardButton.Cancel)
                prompt.exec()
                clicked = prompt.clickedButton()
                kind = "analysis" if clicked is analysis else "graph" if clicked is graph else None
                if kind is None:
                    return False
        if kind is None:
            if not quiet:
                QMessageBox.warning(parent, tr("Open File"), tr("This file type cannot be opened from the Welcome Screen."))
            return False
        if suffix in DOCUMENT_SUFFIXES:
            with suppress(OSError, RuntimeError):
                path = path.resolve()
            key = path_key(path)
            for window in self.live(kind):
                opened = self._document_path(window)
                if opened is not None and path_key(opened) == key:
                    self.bring_forward(window)
                    return True
        try:
            window = self.open_workspace(kind, new=suffix in DOCUMENT_SUFFIXES, defer=suffix in ANALYSIS_SUFFIXES)
        except Exception:
            LOGGER.exception("Workspace creation failed")
            if not quiet:
                QMessageBox.warning(parent, tr("Open File"), tr("Could not open the workspace."))
            return False
        if suffix in ANALYSIS_SUFFIXES:
            success = window.open_session(path, quiet=quiet)
        elif suffix in GRAPH_SUFFIXES:
            success = window.open_path(path, quiet=quiet)
        else:
            if kind == "graph":
                window.file_drop_filter.enqueue([path])
            else:
                if suffix in ANALYSIS_IMPORTS:
                    window.module_tabs.setCurrentIndex(0)  # XRD is the first analysis tab.
                window._import_dropped_paths([path])
            success = True
        if not success:
            window.close()
        self.record_previous()
        return success

    def populate_menu(self, menu: QMenu, current: QMainWindow) -> None:
        menu.clear()
        for kind in WORKSPACES:
            menu.addAction(tr(f"Open {NAMES[kind]}"), lambda _checked=False, value=kind: self.open_workspace(value))
        menu.addSeparator()
        for kind, title in (("analysis", "New Analysis Session / Window"), ("graph", "New Graph Document / Window")):
            menu.addAction(tr(title), lambda _checked=False, value=kind: self.create_workspace(value))
        entries = menu.findChild(QMenu, "WorkspaceOpenWindows")
        if entries is None:
            entries = QMenu(menu)
            entries.setObjectName("WorkspaceOpenWindows")
        entries.setTitle(tr("Open Windows"))
        entries.clear()
        menu.addMenu(entries)
        for window in self.live():
            action = entries.addAction(window.windowTitle(), lambda _checked=False, target=window: self.bring_forward(target))
            action.setCheckable(True)
            action.setChecked(window is current)
        menu.addSeparator()
        menu.addAction(tr("Show Welcome Screen"), lambda: self.open_workspace("welcome"))
        from materials_data_studio.ui.workspace_preferences import show_preferences
        menu.addAction(tr("Preferences"), lambda: show_preferences(current))

    def open_recovered_session(self, state: Any) -> None:
        from materials_data_studio.ui.main_window import MainWindow

        window = MainWindow(state)
        self.install_window(window, "analysis")
        self.bring_forward(window)
        self.record_previous()

    def recovery(self, parent: QWidget) -> None:
        from materials_data_studio.ui.recovery_center import RecoveryCenter
        dialog = RecoveryCenter(parent)
        dialog.exec()
        dialog.deleteLater()

    def _system_shutdown(self, manager: QSessionManager) -> None:
        if self._updating:
            return
        windows = [window for window in self.live() if self.windows[window] in WORKSPACES]
        if not windows:
            return
        from materials_data_studio.ui.tasks import has_active_tasks
        if has_active_tasks() or any(
            getattr(window, "command_workspace", None) is not None and window.command_workspace.is_running()  # type: ignore[attr-defined]
            for window in windows
        ):
            manager.cancel()
            return
        interactive = manager.allowsInteraction()
        if interactive:
            approved = all(window.confirm_update_shutdown() for window in windows)  # type: ignore[attr-defined]
        else:
            approved = all(not self._possibly_dirty(window) for window in windows)
        if not approved:
            manager.cancel()
            return
        self.record_previous()
        self._updating = True
        for window in windows:
            window._update_shutdown_approved = True  # type: ignore[attr-defined]
        if interactive:
            manager.release()

    def _possibly_dirty(self, window: Any) -> bool:
        if self.windows[window] == "analysis":
            return window.state.modified
        return window.editor is not None and window.editor.dirty

    def refresh_shell(self, delay: int = 0) -> None:
        import sys

        if sys.platform == "win32" and getattr(sys, "frozen", False):
            from materials_data_studio.integrations.windows_jump_list import register_jump_list
            QTimer.singleShot(delay, self, register_jump_list)

    def finish_restart(self) -> None:
        self._updating = True

    def prepare_restart(self) -> list[str]:
        self.record_previous()
        last = next((self.windows[window] for window in self.live() if self.windows[window] in WORKSPACES), "welcome")
        return ["--restore-workspaces"] if last != "welcome" else ["--welcome"]
