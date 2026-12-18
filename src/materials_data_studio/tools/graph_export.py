"""Igor-style graphics saving and scientific CSV/TSV export for graph documents."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.tools.graph_document import EditableGraphDocument
from materials_data_studio.tools.graph_export_core import FORMATS as FORMATS
from materials_data_studio.tools.graph_export_core import RASTER as RASTER
from materials_data_studio.tools.graph_export_core import UNITS as UNITS
from materials_data_studio.tools.graph_export_core import GraphicsSettings as GraphicsSettings
from materials_data_studio.tools.graph_export_core import _monochrome as _monochrome
from materials_data_studio.tools.graph_export_core import data_columns as data_columns
from materials_data_studio.tools.graph_export_core import save_data as save_data
from materials_data_studio.tools.graph_export_core import save_graphics as save_graphics
from materials_data_studio.tools.graph_render import IgorMatplotlibRenderer
from materials_data_studio.ui.file_dialogs import QFileDialog


class SaveGraphicsDialog(QDialog):
    """Reproduce Save Graphics File's size/format/file workflow, without Igor execution."""

    def __init__(self, parent: QWidget, document: EditableGraphDocument, name: str) -> None:
        super().__init__(parent)
        self.document, self.name = document, name
        self.setWindowTitle("Save Graphics File")
        self.setObjectName("SaveGraphicsDialog")
        self.resize(670, 660)
        outer = QVBoxLayout(self)
        size_box = QGroupBox("Size")
        size_form = QFormLayout(size_box)
        self.same = QRadioButton("Same (original graph size)")
        self.custom = QRadioButton("Custom")
        self.same.setChecked(True)
        size_form.addRow(self.same)
        row = QHBoxLayout()
        self.width_input, self.height_input = QLineEdit(), QLineEdit()
        self.units = QComboBox()
        self.units.addItems(list(UNITS))
        native = IgorMatplotlibRenderer().export_size(document.graph(name))
        self.width_input.setText(f"{native[0] * 2.54:.5g}")
        self.height_input.setText(f"{native[1] * 2.54:.5g}")
        row.addWidget(self.custom)
        for title, widget in (("Width", self.width_input), ("Height", self.height_input)):
            row.addWidget(QLabel(title))
            row.addWidget(widget)
        row.addWidget(self.units)
        size_form.addRow(row)
        outer.addWidget(size_box)
        format_box = QGroupBox("Format")
        format_layout = QVBoxLayout(format_box)
        self.recommended = QCheckBox("Show only recommended formats")
        self.recommended.setChecked(True)
        format_layout.addWidget(self.recommended)
        format_row = QHBoxLayout()
        self.formats = QListWidget()
        for title, extension in FORMATS.items():
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, extension)
            self.formats.addItem(item)
            if extension == "emf":
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
                item.setToolTip("EMF is unavailable in this renderer. SVG/PDF preserve vectors.")
        format_row.addWidget(self.formats, 1)
        options = QFormLayout()
        self.color = QCheckBox("Color")
        self.color.setChecked(True)
        self.transparent = QCheckBox("Transparent background")
        self.dpi = QLineEdit("300")
        options.addRow(self.color)
        options.addRow(self.transparent)
        options.addRow("Raster DPI", self.dpi)
        format_row.addLayout(options)
        format_layout.addLayout(format_row)
        outer.addWidget(format_box)
        file_box = QGroupBox("File")
        file_form = QFormLayout(file_box)
        self.filename = QLineEdit(f"{name}.svg")
        self.directory = QLineEdit()
        self.directory.setPlaceholderText("_Use Dialog_ — choose destination after Do It")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self.choose_directory)
        path_row = QHBoxLayout()
        path_row.addWidget(self.directory, 1)
        path_row.addWidget(browse)
        self.overwrite = QCheckBox("Force Overwrite")
        file_form.addRow("Name", self.filename)
        file_form.addRow("Path", path_row)
        file_form.addRow(self.overwrite)
        outer.addWidget(file_box)
        outer.addWidget(QLabel("Export summary (MDS rendering; no Igor commands are executed)"))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(70)
        outer.addWidget(self.preview)
        buttons = QHBoxLayout()
        self.save_button = QPushButton("Do It")
        self.save_button.clicked.connect(self.save)
        command_button = QPushButton("To Cmd Line")
        command_button.setEnabled(False)
        command_button.setToolTip("MDS does not have an Igor command line and never executes imported Igor commands.")
        copy_button = QPushButton("To Clip")
        copy_button.setToolTip("Copy the export settings summary, as in Igor's To Clip command.")
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(self.preview.toPlainText()))
        help_button = QPushButton("Help")
        help_button.clicked.connect(lambda: QMessageBox.information(self, "Save Graphics", "Same keeps the imported graph's native size. Custom sets physical width/height.\nSVG/PDF/EPS are vector formats; images remain raster. DPI controls bitmap/image resolution.\nEMF and Igor command-line execution are unavailable. To Clip copies this export summary.\nSource PXP files and waves are never overwritten by this operation."))
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        for button in (self.save_button, command_button, copy_button):
            buttons.addWidget(button)
        buttons.addStretch()
        buttons.addWidget(help_button)
        buttons.addWidget(cancel)
        outer.addLayout(buttons)
        self.formats.currentRowChanged.connect(self.format_changed)
        self.recommended.toggled.connect(self.filter_formats)
        self.custom.toggled.connect(self.update_summary)
        for entry in (self.width_input, self.height_input, self.dpi, self.filename, self.directory):
            entry.textChanged.connect(self.update_summary)
        self.units.currentTextChanged.connect(self.update_summary)
        self.color.toggled.connect(self.update_summary)
        self.transparent.toggled.connect(self.update_summary)
        self.formats.setCurrentRow(7)
        self.filter_formats()

    def filter_formats(self) -> None:
        for index in range(self.formats.count()):
            item = self.formats.item(index)
            item.setHidden(self.recommended.isChecked() and item.data(Qt.ItemDataRole.UserRole) in {"bmp", "eps", "emf"})
        if self.formats.currentItem().isHidden():
            self.formats.setCurrentRow(7)

    def format_changed(self) -> None:
        extension = self.formats.currentItem().data(Qt.ItemDataRole.UserRole)
        path = Path(self.filename.text())
        self.filename.setText(str(path.with_suffix("." + extension)))
        self.dpi.setEnabled(extension in RASTER)
        self.transparent.setEnabled(extension not in {"bmp", "jpg", "eps", "emf"})
        if not self.transparent.isEnabled():
            self.transparent.setChecked(False)
        self.update_summary()

    def update_summary(self) -> None:
        for widget in (self.width_input, self.height_input, self.units):
            widget.setEnabled(self.custom.isChecked())
        extension = self.formats.currentItem().data(Qt.ItemDataRole.UserRole) if self.formats.currentItem() else "svg"
        size = f"{self.width_input.text()} × {self.height_input.text()} {self.units.currentText()}" if self.custom.isChecked() else "original graph size"
        self.preview.setPlainText(f"{self.filename.text()} | {extension.upper()} | {size}\nColor: {self.color.isChecked()} | Transparent: {self.transparent.isChecked()} | Raster DPI: {self.dpi.text()}")
        self.preview.appendPlainText(self.document.compatibility(self.name).summary)

    def choose_directory(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "Export Directory", self.directory.text())
        if directory:
            self.directory.setText(directory)

    def settings(self) -> GraphicsSettings:
        size = (float(self.width_input.text()) * UNITS[self.units.currentText()], float(self.height_input.text()) * UNITS[self.units.currentText()]) if self.custom.isChecked() else None
        return GraphicsSettings(self.formats.currentItem().data(Qt.ItemDataRole.UserRole), size, float(self.dpi.text()), self.color.isChecked(), self.transparent.isChecked())

    def save(self) -> None:
        try:
            settings = self.settings()
            name = self.filename.text().strip()
            if not name or Path(name).name != name:
                raise ValueError("Name must be a filename only; select its directory using Path.")
            path = Path(self.directory.text().strip()) / name if self.directory.text().strip() else None
            if path is None:
                filename, _ = QFileDialog.getSaveFileName(self, "Save Graphics File", name, f"{settings.format.upper()} (*.{settings.format})", options=QFileDialog.Option.DontConfirmOverwrite)
                if not filename:
                    return
                path = Path(filename)
            path = path.with_suffix("." + settings.format)
            if path.exists() and not self.overwrite.isChecked() and QMessageBox.question(self, "Overwrite Graphics", f"Replace {path.name}?") != QMessageBox.StandardButton.Yes:
                return
            from materials_data_studio.ui.tasks import blocking_task
            blocking_task(self, "Export graph figure", lambda: save_graphics(path, self.document, self.name, settings), allow_cancel=False)
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "Graphics Export Error", str(exc))


class GraphDataDialog(QDialog):
    def __init__(self, parent: QWidget, document: EditableGraphDocument, name: str) -> None:
        super().__init__(parent)
        self.document, self.name = document, name
        self.setWindowTitle("Export Graph Data")
        self.resize(530, 450)
        outer = QVBoxLayout(self)
        outer.addWidget(QLabel("Select traces/images. Each trace exports its own X/Y columns.\nImages export X/Y/value columns; different lengths are padded with empty cells."))
        self.items = QListWidget()
        graph = document.graph(name)
        view = document.current.layout.get(name, {}).get("view", {})
        for identifier, label, checked in [("trace:" + t.name, t.name, view.get("traces", {}).get(t.name, {}).get("visible", True)) for t in graph.traces] + [("image:" + i.wave, "Image: " + i.wave, view.get("images", {}).get(i.wave, {}).get("visible", not i.hidden)) for i in graph.images]:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, identifier)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            self.items.addItem(item)
        outer.addWidget(self.items)
        self.displayed = QCheckBox("Displayed coordinates (include offsets, multipliers and Swap X/Y)")
        self.displayed.setChecked(True)
        outer.addWidget(self.displayed)
        self.format = QComboBox()
        self.format.addItems(["CSV (*.csv)", "TSV (*.tsv)"])
        outer.addWidget(self.format)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)

    def save(self) -> None:
        try:
            selected = [self.items.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.items.count()) if self.items.item(i).checkState() == Qt.CheckState.Checked]
            columns = data_columns(self.document, self.name, selected, self.displayed.isChecked())
            if not columns:
                raise ValueError("Select at least one trace/image.")
            filename, _ = QFileDialog.getSaveFileName(self, "Export Graph Data", self.name, self.format.currentText(), options=QFileDialog.Option.DontConfirmOverwrite)
            if filename:
                extension = ".csv" if self.format.currentIndex() == 0 else ".tsv"
                path = Path(filename).with_suffix(extension)
                if path.exists() and QMessageBox.question(self, "Overwrite Data", f"Replace {path.name}?") != QMessageBox.StandardButton.Yes:
                    return
                from materials_data_studio.ui.tasks import blocking_task
                blocking_task(self, "Export graph data", lambda: save_data(path, columns, "," if extension == ".csv" else "\t"), allow_cancel=False)
                self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "Data Export Error", str(exc))
