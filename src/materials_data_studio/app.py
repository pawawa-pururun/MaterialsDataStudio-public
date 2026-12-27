"""Qt application bootstrap."""

from __future__ import annotations

import logging
import sys
import traceback
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer
from PySide6.QtGui import QFileOpenEvent, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from materials_data_studio.config import APP_NAME, ORGANIZATION_NAME
from materials_data_studio.core.logging_config import configure_logging
from materials_data_studio.core.resources import resource_root
from materials_data_studio.core.settings import create_settings
from materials_data_studio.ui.input_wheel_guard import install_input_wheel_guard
from materials_data_studio.ui.theme import apply_application_theme

LOGGER = logging.getLogger(__name__)


class DocumentOpenHandler(QObject):
    """Queue Finder document events until the main window can accept imports."""

    def __init__(self, application: QObject) -> None:
        super().__init__(application)
        self._pending: list[Path] = []
        self._opener: Callable[[list[Path]], None] | None = None
        self._scheduled = False
        from materials_data_studio.ui.application_events import listen
        listen(application, self, QEvent.Type.FileOpen)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.FileOpen and isinstance(event, QFileOpenEvent):
            filename = event.file() or event.url().toLocalFile()
            if filename:
                self.open_paths([Path(filename)])
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def bind(self, opener: Callable[[list[Path]], None]) -> None:
        self._opener = opener
        self._schedule()

    def open_paths(self, paths: list[Path]) -> None:
        self._pending.extend(paths)
        self._schedule()

    def _schedule(self) -> None:
        if self._opener is not None and self._pending and not self._scheduled:
            self._scheduled = True
            QTimer.singleShot(0, self._flush)

    def _flush(self) -> None:
        self._scheduled = False
        if self._opener is not None and self._pending:
            paths, self._pending = list(dict.fromkeys(self._pending)), []
            self._opener(paths)


def register_files_safely() -> None:
    from materials_data_studio.integrations.windows_files import register_document_types
    try:
        register_document_types()
    except OSError:
        LOGGER.exception("Could not register MDS document types")


def install_exception_hook() -> None:
    """Log uncaught GUI exceptions and give users an actionable recovery path."""
    original_hook = sys.excepthook

    def handle_exception(exc_type, exc_value, exc_traceback) -> None:  # type: ignore[no-untyped-def]
        if issubclass(exc_type, KeyboardInterrupt):
            original_hook(exc_type, exc_value, exc_traceback)
            return
        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        LOGGER.critical("Uncaught application exception\n%s", formatted)
        try:
            QMessageBox.critical(
                None,
                "Unexpected Error",
                "Materials Data Studio encountered an unexpected error. Your current "
                "work will be offered for recovery after an abnormal exit. Use "
                "Help > Create Diagnostic Bundle before reporting the problem.\n\n"
                f"{exc_type.__name__}: {exc_value}",
            )
        except Exception:
            original_hook(exc_type, exc_value, exc_traceback)

    sys.excepthook = handle_exception


def main() -> int:
    """Start Materials Data Studio and return its process exit code."""
    smoke_flag = "--packaging-smoke-test"
    if smoke_flag in sys.argv:
        flag_index = sys.argv.index(smoke_flag)
        if flag_index + 1 >= len(sys.argv):
            return 2
        from materials_data_studio.core.packaging_smoke import run_packaging_smoke_test

        return 0 if run_packaging_smoke_test(Path(sys.argv[flag_index + 1])) else 1
    gui_smoke_flag = "--native-gui-smoke-test"
    if gui_smoke_flag in sys.argv:
        flag_index = sys.argv.index(gui_smoke_flag)
        if flag_index + 1 >= len(sys.argv):
            return 2
        from materials_data_studio.core.gui_smoke import run_gui_smoke_test

        return 0 if run_gui_smoke_test(Path(sys.argv[flag_index + 1])) else 1
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setOrganizationName(ORGANIZATION_NAME)
    log_path = configure_logging()
    logging.getLogger(__name__).info("Starting %s; log=%s", APP_NAME, log_path)
    instance = QApplication.instance()
    application = instance if isinstance(instance, QApplication) else QApplication(sys.argv)
    file_opens = DocumentOpenHandler(application)
    install_input_wheel_guard()
    install_exception_hook()
    application.setApplicationDisplayName(APP_NAME)
    application.setStyle("Fusion")
    theme = str(create_settings().value("appearance/theme", "light"))
    apply_application_theme(application, theme)
    icon_path = resource_root() / "resources" / "icons" / "materials-data-studio.ico"
    if icon_path.is_file():
        application.setWindowIcon(QIcon(str(icon_path)))
    from materials_data_studio.core.startup_routing import StartupRequest, parse_startup
    from materials_data_studio.integrations.document_open import (
        DocumentOpenServer,
        runtime_path,
        workspace_request,
    )
    from materials_data_studio.ui.localization import set_language
    from materials_data_studio.ui.workspace_controller import WorkspaceController

    settings = create_settings()
    language = str(settings.value("appearance/language", "en"))
    set_language(language if language in {"en", "ja"} else "en")
    request = parse_startup(sys.argv[1:])
    manager = WorkspaceController(application)

    def system_theme_changed(_scheme) -> None:
        if create_settings().value("appearance/theme") == "system":
            apply_application_theme(application, "system")
            for window in manager.live("analysis"):
                refresh = getattr(window, "apply_theme", None)
                if callable(refresh):
                    refresh("system")

    application.styleHints().colorSchemeChanged.connect(system_theme_changed)
    if not request.new_instance:
        server = DocumentOpenServer(runtime_path(), manager.deliver, manager, parse=workspace_request)
        application.aboutToQuit.connect(server.close)
    file_opens.bind(lambda paths: manager.deliver(StartupRequest(paths=tuple(paths))))
    manager.deliver(request)
    if not request.paths and request.workspace is None and not request.new_instance:
        def offer_recovery() -> None:
            # Explicit file launches and normal workspace restore stay separate.
            from materials_data_studio.core.recovery import (
                find_graph_recovery_paths,
                find_recovery_candidates,
            )
            parent = next(iter(manager.live()), None)
            if parent is not None and (find_recovery_candidates() or find_graph_recovery_paths()):
                from materials_data_studio.ui.localization import tr
                if QMessageBox.question(parent, tr("Recovery Center"), tr("Open Recovery Center for work retained after an interruption?")) == QMessageBox.StandardButton.Yes:
                    manager.recovery(parent)
        QTimer.singleShot(0, manager, offer_recovery)

    if sys.platform in {"win32", "darwin"} and getattr(sys, "frozen", False):
        from materials_data_studio.ui.updates import controller
        QTimer.singleShot(1500, manager, lambda: controller().check(application.activeWindow(), automatic=True))
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        QTimer.singleShot(3000, manager, register_files_safely)
        manager.refresh_shell(delay=3000)
    return application.exec()
