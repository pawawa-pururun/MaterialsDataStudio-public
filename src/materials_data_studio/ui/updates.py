"""Shared, nonblocking update UI for the main window and Graph Editor."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from packaging.version import Version
from PySide6.QtCore import QObject, QProcess, QSignalBlocker, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from materials_data_studio.core.settings import create_settings
from materials_data_studio.integrations import macos_release, updates
from materials_data_studio.ui.localization import StatusLabel, tr, translate_tree

MACOS_REPOSITORY_SETTING = "updates/macos_repository"


def startup_enabled() -> bool:
    return bool(create_settings().value(updates.STARTUP_SETTING, True, type=bool))


def set_startup_enabled(enabled: bool) -> None:
    create_settings().setValue(updates.STARTUP_SETTING, enabled)
    current = getattr(QApplication.instance(), "_mds_update_controller", None)
    if current is not None and current.dialog is not None and isValid(current.dialog):
        current.dialog.sync_startup()


def macos_repository_override() -> str | None:
    value = create_settings().value(MACOS_REPOSITORY_SETTING)
    return value if isinstance(value, str) and value in macos_release.UPDATE_REPOSITORIES else None


class NotesBrowser(QTextBrowser):
    def loadResource(self, _kind: int, _name: QUrl | str) -> Any:
        # Release Markdown must not load images/local files as side effects.
        return None


class UpdateDialog(QDialog):
    def __init__(self, controller: UpdateController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setWindowTitle("Software updates")
        self.resize(750, 580)
        layout = QVBoxLayout(self)
        self.status = StatusLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.version_label = QLabel()
        self.version_label.setProperty("mdsLiteralData", True)
        layout.addWidget(self.version_label)
        self.sources: QComboBox | None = None
        self.versions: QComboBox | None = None
        if controller.macos:
            self.sources = QComboBox()
            self.sources.setAccessibleName("Update source")
            self.sources.addItem("")
            for repository in macos_release.UPDATE_REPOSITORIES:
                self.sources.addItem(repository.split("/", 1)[0], repository)
            source_label = QLabel("Update source")
            source_label.setBuddy(self.sources)
            source_row = QHBoxLayout()
            source_row.addWidget(source_label)
            source_row.addWidget(self.sources, 1)
            layout.addLayout(source_row)
            if len(macos_release.UPDATE_REPOSITORIES) == 1:
                source_label.hide()
                self.sources.hide()
            self.sources.currentIndexChanged.connect(controller.select_macos_source)
            self.versions = QComboBox()
            self.versions.setAccessibleName("Version to install")
            self.versions.setPlaceholderText(tr("Select a version"))
            self.versions.currentIndexChanged.connect(controller.select_macos_version)
            self.versions.hide()
            layout.addWidget(self.versions)
        self.notes = NotesBrowser()
        self.notes.setOpenLinks(False)
        self.notes.anchorClicked.connect(self.open_link)
        layout.addWidget(self.notes, 1)
        self.progress = QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)
        self.disable_startup = QCheckBox("Do not check for updates at startup")
        self.disable_startup.setChecked(not startup_enabled())
        self.disable_startup.toggled.connect(lambda value: set_startup_enabled(not value))
        layout.addWidget(self.disable_startup)
        row = QHBoxLayout()
        self.release_notes = QPushButton("Release notes on GitHub")
        self.release_notes.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(controller.release_url())))
        row.addWidget(self.release_notes)
        self.recheck = QPushButton("Check again")
        self.recheck.clicked.connect(controller.recheck)
        self.recheck.hide()
        row.addWidget(self.recheck)
        row.addStretch(1)
        self.action = QPushButton("Check again")
        self.action.setProperty("primary", True)
        self.action.clicked.connect(controller.activate)
        row.addWidget(self.action)
        self.close_button = QPushButton("Later")
        self.close_button.setDefault(True)
        self.close_button.clicked.connect(self.reject)
        row.addWidget(self.close_button)
        layout.addLayout(row)

    def sync_startup(self) -> None:
        previous = self.disable_startup.blockSignals(True)
        self.disable_startup.setChecked(not startup_enabled())
        self.disable_startup.blockSignals(previous)

    def sync_sources(self) -> None:
        if self.sources is None:
            return
        override = self.controller.mac_source_override
        default_owner = self.controller.mac_default_repository.split("/", 1)[0]
        with QSignalBlocker(self.sources):
            self.sources.setItemText(0, tr("App default ({owner})").format(owner=default_owner))
            self.sources.setCurrentIndex(self.sources.findData(override) if override else 0)
        self.sources.setEnabled(self.controller.process is None)

    @staticmethod
    def open_link(url: QUrl) -> None:
        if url.scheme() == "https" and not url.userInfo():
            QDesktopServices.openUrl(url)

    def reject(self) -> None:
        if self.controller.process is not None:
            self.controller.cancel()
        super().reject()

    def closeEvent(self, event: Any) -> None:
        self.reject()
        event.accept()


class UpdateController(QObject):
    def __init__(self, application: QApplication) -> None:
        super().__init__(application)
        self.process: QProcess | None = None
        self.dialog: UpdateDialog | None = None
        self.owner: QWidget | None = None
        self.plan: dict[str, Any] | None = None
        self.macos = sys.platform == "darwin"
        self.mac_default_repository = macos_release.application_update_repository()
        self.mac_source_override = macos_repository_override() if self.macos else None
        self.mac_plans: list[dict[str, Any]] = []
        self.mac_download: Path | None = None
        self.ready = False
        self.automatic = False
        self.operation = ""
        self.buffer = bytearray()
        self.received: dict[str, Any] | None = None
        self.protocol_error = False
        self.manual_used = False
        application.aboutToQuit.connect(self.cancel)

    @property
    def mac_repository(self) -> str:
        return self.mac_source_override or self.mac_default_repository

    def release_url(self) -> str:
        if self.macos:
            repository = self.plan["repository"] if self.plan else self.mac_repository
            url = f"https://github.com/{repository}/releases"
            return url + "/tag/" + self.plan["release_tag"] if self.plan else url
        return updates.REPOSITORY + "/releases/tag/v" + self.plan["version"] if self.plan else updates.RELEASES

    def show(self, parent: QWidget | None = None) -> UpdateDialog:
        self.remember_owner(parent)
        if self.dialog is not None and not isValid(self.dialog):
            self.dialog = None
        if self.dialog is None:
            dialog = UpdateDialog(self, self.owner)
            self.dialog = dialog
            dialog.destroyed.connect(lambda: self.dialog_destroyed(dialog))
        self.dialog.sync_startup()
        self.dialog.sync_sources()
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
        return self.dialog

    def remember_owner(self, parent: QWidget | None) -> None:
        if self.owner is not None and isValid(self.owner):
            return
        self.owner = None
        if parent is None:
            return
        owners = [w for w in QApplication.topLevelWidgets() if hasattr(w, "tool_manager") and hasattr(w, "state")]
        self.owner = owners[0] if owners else parent
        self.owner.destroyed.connect(self.owner_destroyed)

    def owner_destroyed(self) -> None:
        self.owner = None
        self.cancel(reset=False)

    def dialog_destroyed(self, dialog: UpdateDialog) -> None:
        if self.dialog is dialog:
            self.dialog = None

    def check(self, parent: QWidget | None = None, *, automatic: bool = False, force: bool = False) -> None:
        self.remember_owner(parent)
        if automatic and self.manual_used:
            return
        if not automatic:
            self.manual_used = True
        if self.process is not None:
            if not automatic:
                dialog = self.show(parent)
                if self.operation == "check":
                    self.automatic = False
                    dialog.status.setText("Checking for updates…")
            return
        if automatic and not startup_enabled():
            return
        if self.macos:
            self.mac_source_override = macos_repository_override()
        if (not automatic and self.ready and self.plan and not force
                and (not self.macos or self.plan["repository"] == self.mac_repository)):
            dialog = self.show(parent)
            dialog.status.setText("Update downloaded. Save your work and restart to install it.")
            dialog.notes.setMarkdown(self.plan.get("notes") or tr("Read the release notes on GitHub before updating."))
            self.reset_controls()
            return
        self.automatic = automatic
        self.discard_mac_download()
        self.mac_plans = []
        self.plan = None
        self.ready = False
        if not automatic:
            dialog = self.show(parent)
            dialog.status.setText("Checking for updates…")
            dialog.notes.clear()
        self.start("check")

    def recheck(self) -> None:
        if self.macos and self.automatic and self.mac_plans:
            self.automatic = False
            self.manual_used = True
            self.discard_mac_download()
            self.offer_macos({"supported": True, "plans": self.mac_plans})
        else:
            self.check(force=True)

    def start(self, operation: str) -> None:
        self.operation = operation
        self.buffer.clear()
        self.received = None
        self.protocol_error = False
        process = QProcess(self)
        self.process = process
        if getattr(sys, "frozen", False):
            arguments = ["--mds-update-worker", operation]
        else:
            arguments = ["-m", "materials_data_studio", "--mds-update-worker", operation]
        if self.macos and operation == "check":
            arguments.append(self.mac_repository)
        process.setProgram(sys.executable)
        process.setArguments(arguments)
        process.readyReadStandardOutput.connect(self.read_output)
        process.readyReadStandardError.connect(lambda: process.readAllStandardError())
        process.finished.connect(lambda code, status: self.finished(process, code if status == QProcess.ExitStatus.NormalExit else 1))
        process.errorOccurred.connect(lambda error: self.failed_start(process, error))
        process.started.connect(lambda: self.write_request(process, operation))
        if self.dialog:
            if self.dialog.sources is not None:
                self.dialog.sources.setEnabled(False)
            if self.dialog.versions is not None:
                self.dialog.versions.setEnabled(False)
                if operation == "check":
                    self.dialog.versions.hide()
            self.dialog.version_label.setVisible(self.plan is not None)
            self.dialog.action.setEnabled(False)
            self.dialog.recheck.setEnabled(False)
            self.dialog.close_button.setText("Cancel download" if operation == "download" else "Cancel")
            translate_tree(self.dialog)
            self.dialog.progress.setRange(0, 0)
            self.dialog.progress.show()
        # Windows may emit FailedToStart synchronously inside start().
        # Establish busy controls first so its error handler can restore them.
        process.start()

    def write_request(self, process: QProcess, operation: str) -> None:
        if operation == "download":
            request = self.plan
            if self.mac_download is not None and request is not None:
                request = {**request, "folder": str(self.mac_download)}
            process.write(json.dumps(request).encode("utf-8"))
        process.closeWriteChannel()

    def failed_start(self, process: QProcess, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.finished(process, 1)

    def read_output(self) -> None:
        if self.process is None:
            return
        self.buffer.extend(self.process.readAllStandardOutput().data())
        if len(self.buffer) > updates.MAX_MESSAGE:
            self.protocol_error = True
            self.process.kill()
            return
        while b"\n" in self.buffer:
            raw, _, rest = self.buffer.partition(b"\n")
            self.buffer = bytearray(rest)
            try:
                event = json.loads(raw)
                if event["event"] == "result" and isinstance(event["value"], dict):
                    self.received = event["value"]
                elif event["event"] == "progress" and self.dialog:
                    self.dialog.progress.setRange(0, 100)
                    self.dialog.progress.setValue(max(0, min(100, int(event["value"]))))
                elif event["event"] == "error":
                    self.protocol_error = True
            except (ValueError, KeyError, TypeError):
                self.protocol_error = True

    def finished(self, process: QProcess, code: int) -> None:
        if process is not self.process:
            return
        self.read_output()
        self.process = None
        process.deleteLater()
        result = self.received
        if code or self.protocol_error or self.buffer.strip() or result is None:
            if self.operation == "download":
                self.discard_mac_download()
            if not self.automatic or self.operation == "download":
                self.show().status.setText("Update operation failed. Please check your connection and try again.")
                self.reset_controls()
            return
        if self.operation == "check":
            if self.macos:
                self.offer_macos(result)
                return
            candidate = result.get("plan")
            try:
                self.plan = updates.validate_plan(candidate) if candidate is not None else None
            except (ValueError, TypeError, AttributeError):
                self.plan = None
                if not self.automatic:
                    self.show().status.setText("The update information is invalid. Please try again later.")
                    self.reset_controls()
                return
            if self.automatic and (self.plan is None or not startup_enabled()):
                return
            self.offer(bool(result.get("supported")))
        elif result.get("ready") is True:
            self.ready = True
            if not self.macos:
                self.automatic = False
            self.show().status.setText("Update downloaded. Save your work and restart to install it.")
            self.reset_controls()
        else:
            self.discard_mac_download()
            self.show().status.setText("Update operation failed. Please check your connection and try again.")
            self.reset_controls()

    def offer(self, supported: bool) -> None:
        if self.automatic and (self.plan is None or not startup_enabled()):
            return
        if self.automatic and QApplication.activeModalWidget() is not None:
            QTimer.singleShot(500, lambda: self.offer(supported) if self.plan else None)
            return
        dialog = self.show()
        if self.plan:
            dialog.status.setText("An update is available:")
            dialog.notes.setMarkdown(self.plan.get("notes") or tr("Read the release notes on GitHub before updating."))
        elif supported:
            dialog.status.setText("You are using the latest available version.")
            dialog.notes.setPlainText(tr("Read the release notes on GitHub before updating."))
        else:
            dialog.status.setText("Install MDS with Setup to use in-app updates. Source and portable copies can open the release page below.")
            dialog.notes.setPlainText(tr("Read the release notes on GitHub before updating."))
        self.reset_controls()

    def offer_macos(self, result: dict[str, Any]) -> None:
        from materials_data_studio.integrations.macos_updates import validate_plan

        try:
            plans = [validate_plan(plan) for plan in result["plans"]]
            if any(plan["repository"] != self.mac_repository for plan in plans):
                raise ValueError("macOS release list is from a different repository")
        except (ValueError, TypeError, AttributeError, KeyError):
            self.mac_plans = []
            self.plan = None
            if not self.automatic:
                self.show().status.setText("The update information is invalid. Please try again later.")
                self.reset_controls()
            return
        self.mac_plans = [plan for plan in plans if Version(plan["version"]) > Version(updates.__version__)]
        self.plan = next((plan for plan in self.mac_plans if "-dev." not in plan["version"]), None)
        if self.automatic:
            if self.plan is None or not startup_enabled():
                return
            installed = Version(updates.__version__)
            target = Version(self.plan["version"])
            if installed == target or (not installed.is_devrelease and target < installed):
                return
            if QApplication.activeModalWidget() is not None:
                QTimer.singleShot(500, lambda: self.offer_macos(result) if self.automatic and self.process is None else None)
                return
        dialog = self.show()
        versions = dialog.versions
        if versions is not None:
            with QSignalBlocker(versions):
                versions.clear()
                if not self.automatic:
                    for plan in self.mac_plans:
                        versions.addItem(plan["version"])
                    versions.setCurrentIndex(self.mac_plans.index(self.plan) if self.plan is not None else -1)
            versions.setVisible(not self.automatic and bool(self.mac_plans))
        if result.get("supported"):
            self.describe_mac_version()
        else:
            dialog.status.setText("Open MDS from a writable Applications folder to use in-app updates.")
            dialog.notes.setPlainText(tr("Read the release notes on GitHub before updating."))
        self.reset_controls()

    def select_macos_source(self, index: int) -> None:
        if self.process is not None or self.dialog is None or self.dialog.sources is None or index < 0:
            return
        settings = create_settings()
        if index == 0:
            settings.remove(MACOS_REPOSITORY_SETTING)
        else:
            repository = macos_release.update_repository(self.dialog.sources.itemData(index))
            settings.setValue(MACOS_REPOSITORY_SETTING, repository)
        self.check(force=True)

    def select_macos_version(self, index: int) -> None:
        if self.process is not None or self.automatic or self.dialog is None:
            return
        self.discard_mac_download()
        self.plan = self.mac_plans[index] if 0 <= index < len(self.mac_plans) else None
        self.describe_mac_version()
        self.reset_controls()

    def describe_mac_version(self) -> None:
        if self.dialog is None:
            return
        if self.plan is None:
            self.dialog.status.setText("Choose a version to install." if self.mac_plans else "You are using the latest available version.")
        elif not self.can_install_mac_version():
            self.dialog.status.setText("The selected version is already installed.")
        elif self.automatic:
            self.dialog.status.setText("The latest stable version is available to install.")
        else:
            self.dialog.status.setText("Review the selected version before downloading.")
        notes = self.plan.get("notes") if self.plan else None
        self.dialog.notes.setMarkdown(notes or tr("Read the release notes on GitHub before updating."))

    def can_install_mac_version(self) -> bool:
        return self.plan is not None and (
            self.plan["version"] != updates.__version__ or self.plan["repository"] != self.mac_default_repository
        )

    def discard_mac_download(self) -> None:
        if self.mac_download is not None:
            shutil.rmtree(self.mac_download, ignore_errors=True)
            self.mac_download = None
            self.ready = False

    def reset_controls(self) -> None:
        if self.dialog:
            self.dialog.version_label.setText(self.plan["version"] if self.plan else "")
            self.dialog.version_label.setVisible(self.plan is not None)
            if self.macos:
                self.dialog.sync_sources()
                version = tr("Installed version: {version}").format(version=updates.__version__)
                if self.automatic and self.plan is not None:
                    version += "   ·   " + tr("Latest stable: {version}").format(version=self.plan["version"])
                self.dialog.version_label.setText(version)
                self.dialog.version_label.show()
                if self.dialog.versions is not None:
                    self.dialog.versions.setEnabled(True)
            self.dialog.progress.hide()
            self.dialog.action.setEnabled(True)
            self.dialog.recheck.setVisible(self.plan is not None)
            self.dialog.recheck.setEnabled(True)
            text = "Restart and update" if self.ready else "Download update" if self.plan else "Check again"
            if self.macos:
                self.dialog.recheck.setVisible(self.plan is not None or bool(self.mac_plans))
                if self.automatic:
                    self.dialog.recheck.setText("Choose version…")
                else:
                    self.dialog.recheck.setText("Check again")
                if not self.can_install_mac_version() and self.mac_plans:
                    self.dialog.action.setEnabled(False)
                    text = "Download update"
                elif self.can_install_mac_version() and self.plan is not None:
                    if Version(self.plan["version"]) < Version(updates.__version__):
                        text = "Restart and downgrade" if self.ready else "Download older version"
            self.dialog.action.setText(text)
            self.dialog.close_button.setText("Later")
            translate_tree(self.dialog)

    def activate(self) -> None:
        if self.process:
            return
        if self.ready and self.plan:
            self.restart()
        elif self.plan:
            if self.macos:
                if not self.can_install_mac_version():
                    return
                from materials_data_studio.integrations.macos_updates import DOWNLOAD_PREFIX

                try:
                    self.mac_download = Path(tempfile.mkdtemp(prefix=DOWNLOAD_PREFIX))
                except OSError:
                    self.show().status.setText("Could not prepare the update download. Please try again.")
                    return
            else:
                self.automatic = False
            self.show().status.setText("Downloading update… You can cancel and retry later.")
            self.start("download")
        else:
            self.check()

    def cancel(self, *, reset: bool = True) -> None:
        process, self.process = self.process, None
        if process:
            process.kill()
            process.waitForFinished(1500)
            process.deleteLater()
        self.discard_mac_download()
        if process and self.macos and self.operation == "download":
            self.describe_mac_version()
        if reset and self.dialog is not None and isValid(self.dialog):
            self.reset_controls()

    def restart(self) -> None:
        if self.plan is None:
            return
        from materials_data_studio.ui.tasks import has_active_tasks
        from materials_data_studio.ui.workspace_controller import workspace_controller
        manager = workspace_controller()
        candidates = manager.live() if manager is not None else QApplication.topLevelWidgets()
        windows: list[Any] = [w for w in candidates if hasattr(w, "confirm_update_shutdown")]

        def busy() -> bool:
            return has_active_tasks() or any(
                getattr(w, "_recovery_worker", None) is not None
                or (getattr(w, "command_workspace", None) is not None and w.command_workspace.is_running())
                for w in windows
            )

        if busy():
            QMessageBox.information(self.dialog, tr("Software updates"), tr("Wait for running analyses or procedures to finish, then retry."))
            return
        if not all(w.confirm_update_shutdown() for w in windows):
            return
        if busy():
            QMessageBox.information(self.dialog, tr("Software updates"), tr("Wait for running analyses or procedures to finish, then retry."))
            return
        from materials_data_studio.integrations import macos_updates

        try:
            backend = macos_updates if self.macos else updates
            if backend.other_instances_running():
                QMessageBox.information(self.dialog, tr("Software updates"), tr("Close other running MDS instances before updating."))
                return
            args = manager.prepare_restart() if manager is not None else []
            if self.macos:
                if self.mac_download is None:
                    raise ValueError("The macOS update is missing")
                macos_updates.arm_restart(self.plan, args, self.mac_download)
                self.mac_download = None
            else:
                updates.arm_restart(self.plan, args)
            if manager is not None:
                manager.finish_restart()
        except Exception:
            QMessageBox.warning(self.dialog, tr("Software updates"), tr("Could not start the update. Your work remains open. Please try again."))
            return
        for window in windows:
            window._update_shutdown_approved = True
            if hasattr(window, "_discard_approved"):
                window._discard_approved = True
        QApplication.closeAllWindows()
        QApplication.quit()


def controller() -> UpdateController:
    application = QApplication.instance()
    if not isinstance(application, QApplication):
        raise RuntimeError("Qt application is required")
    result = getattr(application, "_mds_update_controller", None)
    if result is None:
        result = UpdateController(application)
        application._mds_update_controller = result  # type: ignore[attr-defined]
    return result


def add_update_actions(menu: QMenu, parent: QWidget) -> None:
    action = QAction("Check for updates…", parent)
    action.triggered.connect(lambda: controller().check(parent))
    menu.addAction(action)
    startup = QAction("Check for updates at startup", parent)
    startup.setCheckable(True)
    startup.setChecked(startup_enabled())
    startup.toggled.connect(set_startup_enabled)
    menu.addAction(startup)
    def synchronize() -> None:
        startup.blockSignals(True)
        startup.setChecked(startup_enabled())
        startup.blockSignals(False)
    menu.aboutToShow.connect(synchronize)
