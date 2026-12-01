"""Import, inspect and verify separately installed reference data."""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from threading import Event

from PySide6.QtCore import QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from materials_data_studio.modules.xrd.mp_database import NOTICES, MPDatabaseManager
from materials_data_studio.modules.xrd.qualx_database import (
    DATABASE_NOTICES,
    RECORD_URL,
    ReferenceDatabaseManager,
)
from materials_data_studio.ui.action_layout import ActionBar
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.localization import StatusLabel, tr, translate_tree
from materials_data_studio.ui.tasks import run_task
from materials_data_studio.ui.theme import current_theme, interface_density, style_sheet


class ReferenceDatabaseDialog(QDialog):
    progress = Signal(str)

    def __init__(self, manager: ReferenceDatabaseManager, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.mp_manager = MPDatabaseManager(manager.store)
        self.stop = Event()
        self.busy = False
        self.setWindowTitle("Reference Databases")
        self.resize(820, 660)
        layout = QVBoxLayout(self)
        self.controls: list[QPushButton] = []
        self.status = StatusLabel()
        self.mp_status = StatusLabel()
        cod = self._source_section(layout, "COD Inorganic", self.status)
        intro = QLabel("Import the official COD Inorganic ZIP, or use an existing QualX database without copying it.")
        intro.setWordWrap(True)
        cod.addWidget(intro)
        cod.addWidget(ActionBar([
            [self._button("Install / Import ZIP…", self.import_zip, "primary"),
             self._button("Open official download page", lambda: QDesktopServices.openUrl(QUrl(RECORD_URL)))],
            [self._button("Use existing .sq database…", self.import_file),
             self._button("Use database folder…", self.import_folder)],
        ]))
        cod.addWidget(ActionBar([
            [self._button("Verify", self.verify), self._button("Open Database Folder", self.open_folder)],
            [self._button("Remove registration", self.remove, "danger")],
        ]))
        mp = self._source_section(layout, "Materials Project", self.mp_status)
        mp.addWidget(ActionBar([
            [self._button("Import MP Index…", self.import_mp),
             self._button("Verify MP", self.verify_mp),
             self._button("MP index build guide", lambda: QDesktopServices.openUrl(QUrl(
                 "https://github.com/tanabe0719/MaterialsDataStudio-public/blob/main/docs/phase_search/materials_project.md")))],
            [self._button("Remove MP registration", self.remove_mp, "danger")],
        ]))
        notices = self._source_section(layout, "Database details and attribution", stretch=1)
        self.information = QPlainTextEdit()
        self.information.setReadOnly(True)
        self.information.setMinimumHeight(100)
        notices.addWidget(self.information, 1)
        tip = QLabel("User CIFs are managed in the Phase Search > Local library tab. Remove registration keeps database files on disk.")
        tip.setWordWrap(True)
        notices.addWidget(tip)
        footer = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        footer.rejected.connect(self.reject)
        self.cancel_button = QPushButton("Stop")
        self.cancel_button.setProperty("danger", False)
        self.cancel_button.clicked.connect(self.stop.set)
        self.cancel_button.setEnabled(False)
        footer.addButton(self.cancel_button, QDialogButtonBox.ButtonRole.ActionRole)
        self.operation_status = StatusLabel()
        self.operation_status.setWordWrap(True)
        self.operation_status.hide()
        layout.addWidget(self.operation_status)
        layout.addWidget(footer)
        self.rejected.connect(lambda: self.stop.set())
        self.setStyleSheet(style_sheet(current_theme(), interface_density()))
        translate_tree(self)
        self.progress.connect(self.message)
        self.refresh()

    @staticmethod
    def _source_section(layout: QVBoxLayout, title: str, status: StatusLabel | None = None,
                        *, stretch: int = 0) -> QVBoxLayout:
        group = QGroupBox(title)
        group.setProperty("flatSection", True)
        section = QVBoxLayout(group)
        section.setContentsMargins(0, 0, 0, 4)
        if status is not None:
            status.setWordWrap(True)
            section.addWidget(status)
        layout.addWidget(group, stretch)
        return section

    def _button(self, label: str, action: Callable[[], object], role: str = "") -> QPushButton:
        button = QPushButton(label)
        button.setAutoDefault(False)
        if role:
            button.setProperty(role, True)
        if role == "danger":
            button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        button.clicked.connect(action)
        self.controls.append(button)
        return button

    @Slot(str)
    def message(self, value: str) -> None:
        self.operation_status.setText(value)
        self.operation_status.setVisible(bool(value))

    def refresh(self) -> None:
        info = self.manager.configuration()
        if not info:
            self.status.setText("COD Inorganic — Not installed")
        elif not Path(info["path"]).is_file() or not Path(info["index_path"]).is_file():
            self.status.setText("COD Inorganic — Error: database/index missing; import or verify again")
        else:
            self.status.setText(f"COD Inorganic — Ready: {info['phase_count']:,} records, {info.get('searchable_phase_count', 0):,} with reference peaks; snapshot {info['snapshot']}")
        summary = ""
        if info:
            summary = (f"Database location: {Path(info['path']).parent}\n"
                       f"Snapshot: {info['snapshot']}\nRecords: {info['phase_count']:,}\n"
                       f"With reference peaks: {info.get('searchable_phase_count', 0):,}\n"
                       f"IDs without stored peaks: {', '.join(info.get('unsearchable_phase_ids', [])) or 'None'}\n"
                       f"Content SHA-256: {info['content_hash']}\n"
                       f"Official ZIP checksum verified: {'Yes' if info.get('official_archive_verified') else 'Folder/custom import; use Verify'}\n\n")
        self.information.setPlainText(summary + DATABASE_NOTICES)
        mp = self.mp_manager.configuration()
        self.mp_status.setText(f"Materials Project — {mp['phase_count']:,} DFT structures; {mp['snapshot']}; {mp['license']}\n{mp['path']}" if mp else "Materials Project — Not installed")
        self.information.appendPlainText("\n" + NOTICES)

    def import_mp(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Materials Project index", "", "MP reference index (*.sqlite *.zip)")
        if path:
            self.job(lambda stop, report: self.mp_manager.import_archive(Path(path), stop, report) if Path(path).suffix.lower() == ".zip" else self.mp_manager.register(Path(path), stop, report))

    def verify_mp(self) -> None:
        self.job(self.mp_manager.verify)

    def remove_mp(self) -> None:
        if self._confirm_remove("Materials Project"):
            self.mp_manager.remove()
            self.refresh()

    def job(self, action) -> None:
        if self.busy:
            return
        self.busy = True
        self.message("")
        self.stop = Event()
        self.cancel_button.clicked.disconnect()
        self.cancel_button.clicked.connect(self.stop.set)
        for control in self.controls:
            control.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self._stop_style(True)
        task = run_task(self, "Reference database", lambda: action(self.stop, self.progress.emit), self._job_succeeded,
                        cancelled=self.stop, on_error=self.message)
        task.finished.connect(self.finished_job)

    def _job_succeeded(self, _result) -> None:
        self.message("")
        self.refresh()

    def finished_job(self) -> None:
        self.busy = False
        for control in self.controls:
            control.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self._stop_style(False)
        if self.stop.is_set():
            self.message("Stopped; the previous database registration was retained.")

    def _stop_style(self, active):
        self.cancel_button.setProperty("danger", active)
        self.cancel_button.style().unpolish(self.cancel_button)
        self.cancel_button.style().polish(self.cancel_button)

    def import_zip(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import QualX reference database", "", "ZIP (*.zip)")
        if path:
            self.job(lambda stop, report: self.manager.import_zip(Path(path), stop, report))

    def import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Use existing QualX database", str(Path.home() / "QualXDB"), "QualX (*.sq)")
        if path:
            self.job(lambda stop, report: self.manager.register(Path(path), stop, report))

    def import_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Use QualX database folder", str(Path.home() / "QualXDB"))
        if path:
            self.job(lambda stop, report: self.manager.register(Path(path), stop, report))

    def verify(self) -> None:
        self.job(self.manager.verify)

    def open_folder(self) -> None:
        info = self.manager.configuration()
        if info:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(info["path"]).parent)))

    def remove(self) -> None:
        if self._confirm_remove("COD"):
            self.manager.remove()
            self.refresh()

    def _confirm_remove(self, source: str) -> bool:
        return QMessageBox.question(self, tr("Remove registration"),
                                    tr("Remove the {source} registration? Database files will remain on disk.").format(source=source),
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def closeEvent(self, event) -> None:
        self.stop.set()
        super().closeEvent(event)
