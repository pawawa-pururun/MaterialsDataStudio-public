"""Choose a figure recipe and bind it to data inside Graph Editor."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import cast

import numpy as np
from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QSettings, QSortFilterProxyModel, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from materials_data_studio.core.settings import create_settings
from materials_data_studio.graph_mcp.inputs import MAX_CELLS
from materials_data_studio.plotting.palettes import FIGURE_PALETTES
from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_figure_templates import PRESETS, create_figure, figure_slots
from materials_data_studio.tools.graph_template_gallery import TemplateGallery
from materials_data_studio.tools.graph_templates import (
    SERIES_STYLES,
    STANDARD,
    TEMPLATE_NAMES,
    VARIABLE_SERIES,
    Binding,
    InputColumn,
    LoadedTable,
    Phase,
    Slot,
    TemplateKind,
    TemplateRequest,
    add_template,
    clean_label,
    heading_key,
    heading_parts,
    input_hints,
    match_column,
    parse_chi0,
    parse_wavelength,
    read_template_table,
    recommended_columns,
    scatter_error_key,
    series_columns,
    template_slots,
)
from materials_data_studio.tools.pxp_model import PxpWave
from materials_data_studio.ui.localization import tr, translate_tree
from materials_data_studio.ui.tasks import blocking_task

SERIES_HELP = "Choose a shared X and one Y per series. Check the units and legend labels."
DATA_FILES = "Measurement files (*.csv *.tsv *.txt *.dat *.xy *.rasx);;All files (*)"
DESCRIPTIONS: dict[TemplateKind, str] = {
    **dict.fromkeys(STANDARD, "Check the listed quantities and units before plotting."),
    "inverse_chi": "Use molar χ (Derived_Chi_emu_mol_Oe). Leave χ₀ at zero for 1/χ or for already corrected data.",
    "inverse_chi_raw": "Use Raw_moment_emu and Raw_field_oe. Enter both masses to calculate molar χ before inversion.",
    "mr": "MR averages positive readings at zero field. If absent, the closest readings within 0.5% of peak field are used.",
    "hall": "Pair H and −H values row by row. Use the same units for each pair.",
    "nyquist": "Enter Im Z with its original sign. The vertical axis displays −Im Z.",
    "arrhenius": "Enter T in K and resistivity in Ω cm. The logarithm uses 1 Ω cm as reference.",
    "vrh": "Enter T in K and resistivity in Ω cm. The logarithm uses 1 Ω cm as reference.",
    "lines": SERIES_HELP,
    "scatter": SERIES_HELP,
    "sticks": SERIES_HELP,
    "xy": "Select X and Y. Blank values can appear as gaps.",
    "xrd_stack": "Add scans from bottom to top. For comparison, drop a parent CIF and enter the measured wavelength (Å).",
    "xrd_parent": "Add scans and a parent CIF with wavelength, or assign reference peak positions and intensities.",
    "xrd_map": "Use a long table with angle, condition and intensity columns on a common angle grid.",
    "xrd_rietveld": "Use supplied calculations and at least one phase. The template plots the residual.",
    "mpms_zfc_fc": "Enter the sample conditions. For separate sweeps, select the FC temperature and field too.",
    "ppms_cp": "Enter the sample conditions. Uncertainty and a supplied model are optional.",
}


@dataclass
class ColumnControls:
    slot: Slot
    column: QComboBox
    unit: QLineEdit
    rows: QLineEdit
    legend: QLineEdit | None = None
    edited: bool = False

    def mark_edited(self, *_args) -> None:
        self.edited = True


class PhaseControls(QWidget):
    def __init__(self, number: int, changed: Callable[[], None], parent: QWidget) -> None:
        super().__init__(parent)
        self.expect_cif = False
        self.cif: Path | None = None
        self.default_label = f"Phase {number}"
        self.label = QLineEdit(self.default_label)
        self.label.setPlaceholderText(tr("Phase label"))
        self.wavelength = QLineEdit()
        self.wavelength.setPlaceholderText(tr("Wavelength (Å)"))
        self.wavelength.setMaximumWidth(120)
        self.wavelength.hide()
        self.choose = QPushButton(tr("Select CIF…"))
        self.clear = QPushButton(tr("Use peak columns"))
        self.clear.hide()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        for control in (self.label, self.choose, self.wavelength, self.clear):
            row.addWidget(control)
        self.choose.clicked.connect(self.choose_cif)
        self.clear.clicked.connect(lambda: self.set_cif(None))
        self.changed = changed

    def choose_cif(self) -> None:
        name, _filter = QFileDialog.getOpenFileName(self, tr("Select reference CIF"), "", "CIF (*.cif *.CIF)")
        if name:
            self.set_cif(Path(name).resolve())

    def set_cif(self, path: Path | None) -> None:
        if path and (self.label.text() == self.default_label or (self.cif and self.label.text() == clean_label(self.cif.stem))):
            self.label.setText(clean_label(path.stem))
        self.expect_cif = False
        self.cif = path
        self.choose.setText(path.name if path else tr("Select CIF…"))
        self.wavelength.setVisible(path is not None)
        self.clear.setVisible(path is not None)
        self.changed()

    def value(self) -> Phase:
        if self.expect_cif:
            raise ValueError(tr("Select reference CIF"))
        wave = self.wavelength.text().strip()
        wavelength = None
        if self.cif is not None:
            try:
                wavelength = parse_wavelength(wave)
            except ValueError as error:
                raise ValueError(tr("Enter the measured X-ray wavelength in Å.")) from error
        return Phase(self.label.text().strip(), self.cif, wavelength)


def _key(column: InputColumn) -> tuple[Path | str, int]:
    source = column.source
    return (source.id if isinstance(source, PxpWave) else source.path, column.index)


class RankedInputs(QSortFilterProxyModel):
    """Keep original column identities for presets while promoting matching series."""

    def __init__(self, combo: QComboBox, source: QStandardItemModel, matches: list[int]):
        super().__init__(combo)
        self.matches = matches
        self.ranks = {i: rank for rank, i in enumerate(matches, 1)}
        self.setSourceModel(source)
        self.sort(0)

    def prefer_sample(self, columns: list[InputColumn], anchor: InputColumn) -> None:
        def group(c: InputColumn) -> str:
            if isinstance(c.source, PxpWave):
                return c.source.igor_path.rsplit(":", 1)[0]
            return str(c.source.path)

        ordered = sorted(self.matches, key=lambda i: group(columns[i - 1]) != group(anchor))
        self.ranks = {i: rank for rank, i in enumerate(ordered, 1)}
        self.invalidate()

    def lessThan(self, left: QModelIndex | QPersistentModelIndex, right: QModelIndex | QPersistentModelIndex) -> bool:
        def rank(i: int) -> int:
            return self.ranks.get(i, len(self.matches) + 1) if i else 0
        return rank(left.row()) < rank(right.row())

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        value = super().data(index, role)
        if role == Qt.ItemDataRole.DisplayRole and 1 <= index.row() <= len(self.matches):
            return "★ " + str(value)
        return value


def select_source(combo: QComboBox, index: int) -> None:
    model = combo.model()
    if isinstance(model, RankedInputs):
        index = model.mapFromSource(model.sourceModel().index(index, 0)).row()
    combo.setCurrentIndex(index)


class GraphTemplateDialog(QDialog):
    def __init__(self, document: EditableGraphDocument, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.document = document
        self.figure: dict | None = None
        self.tables: list[LoadedTable] = []
        self.columns: list[InputColumn] = []
        self.controls: dict[str, ColumnControls] = {}
        self.phase_rows: list[PhaseControls] = []
        self.result_edit: tuple[str, GraphState] | None = None
        self.busy = False
        self.custom_scan_count = False
        self.setWindowTitle(tr("Create Graph from Template"))
        self.setAcceptDrops(True)
        self.resize(1010, 695)

        layout = QVBoxLayout(self)
        filters = QFormLayout()
        self.kind = QComboBox()
        for key, title in TEMPLATE_NAMES.items():
            self.kind.addItem(tr(title), key)
        picker = QHBoxLayout()
        picker.addWidget(self.kind, 1)
        self.gallery_button = QPushButton(tr("Template gallery…"))
        self.gallery_button.clicked.connect(self.open_gallery)
        picker.addWidget(self.gallery_button)
        filters.addRow(tr("Graph template"), picker)
        self.palette_combo = QComboBox()
        self.palette_combo.setProperty("mdsLiteralData", True)
        for key, palette in FIGURE_PALETTES.items():
            self.palette_combo.addItem(palette.label, key)
        filters.addRow(tr("Color palette"), self.palette_combo)
        self.kind.currentIndexChanged.connect(
            lambda index: self.palette_combo.setEnabled(index >= 0 and self.current_kind() != "xrd_map")
        )
        layout.addLayout(filters)
        self.install_presets(layout)
        self.description = QLabel()
        self.description.setWordWrap(True)
        layout.addWidget(self.description)

        inputs = QHBoxLayout()
        self.add_files = QPushButton(tr("Add data files…"))
        self.source = QComboBox()
        self.source.setMinimumContentsLength(16)
        self.source.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.remove_file = QPushButton(tr("Remove file"))
        inputs.addWidget(self.add_files)
        inputs.addWidget(self.source, 1)
        inputs.addWidget(self.remove_file)
        layout.addLayout(inputs)

        self.preview = QTableWidget()
        self.preview.setProperty("mdsLiteralData", True)
        self.preview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.preview.setMaximumHeight(163)
        self.preview.horizontalHeader().setMaximumSectionSize(320)
        self.preview.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.preview)
        self.preview_caption = QLabel()
        layout.addWidget(self.preview_caption)

        options = QHBoxLayout()
        self.scans_label, self.phases_label = QLabel(tr("Scans")), QLabel(tr("Reference phases"))
        self.scan_count, self.phase_count = QSpinBox(), QSpinBox()
        for counter in (self.scan_count, self.phase_count):
            counter.setMaximum(2**31 - 1)  # QSpinBox uses a signed C++ int.
            counter.setKeyboardTracking(False)
        self.scan_count.setMinimum(1)
        self.normalize = QCheckBox()
        self.mass_label = QLabel(tr("Sample mass (mg)"))
        self.molar_label = QLabel(tr("Molar mass (g/mol)"))
        self.chi0_label = QLabel("χ₀ (emu/(Oe mol))")
        self.chi0 = QLineEdit()
        self.chi0.setPlaceholderText("0")
        self.mass, self.molar = QLineEdit(), QLineEdit()
        for widget in (self.scans_label, self.scan_count, self.phases_label, self.phase_count,
                       self.normalize, self.mass_label, self.mass, self.molar_label, self.molar, self.chi0_label, self.chi0):
            options.addWidget(widget)
        self.add_cif = QPushButton(tr("Add reference CIF…"))
        self.add_cif.clicked.connect(self.choose_cifs)
        options.addWidget(self.add_cif)
        options.addStretch()
        layout.addLayout(options)

        self.phase_panel = QWidget()
        self.phase_layout = QVBoxLayout(self.phase_panel)
        self.phase_layout.setContentsMargins(0, 0, 0, 0)
        self.phase_scroll = QScrollArea()
        self.phase_scroll.setWidgetResizable(True)
        self.phase_scroll.setWidget(self.phase_panel)
        self.phase_scroll.setMaximumHeight(155)
        layout.addWidget(self.phase_scroll)

        self.binding_table = QTableWidget(0, 5)
        self.binding_table.setHorizontalHeaderLabels([tr(text) for text in (
            "Role in figure", "Input column / wave", "Unit", "Data rows", "Legend label",
        )])
        self.binding_table.verticalHeader().hide()
        self.binding_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.binding_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        header = self.binding_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.binding_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.binding_table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        self.binding_table.setColumnWidth(2, 110)
        self.binding_table.setColumnWidth(3, 120)
        self.binding_table.setColumnWidth(4, 140)
        rows_header = self.binding_table.horizontalHeaderItem(3)
        if rows_header is not None:
            rows_header.setToolTip(tr("Optional range of measurement rows, starting at 1, e.g. 1:50."))
        layout.addWidget(self.binding_table, 1)

        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        footer = QHBoxLayout()
        self.guide = QLabel()
        self.guide.setWordWrap(True)
        footer.addWidget(self.guide, 1)
        footer.addWidget(self.buttons)
        layout.addLayout(footer)
        self.mass.textChanged.connect(self.update_guide)
        self.chi0.textChanged.connect(self.update_guide)
        self.molar.textChanged.connect(self.update_guide)
        self.create_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.create_button.setText(tr("Create Graph"))
        self.create_button.setProperty("primary", True)
        self.buttons.accepted.connect(self.make_graph)
        self.buttons.rejected.connect(self.reject)

        self.input_model = QStandardItemModel(self)
        self.source.currentIndexChanged.connect(self.show_preview)
        self.add_files.clicked.connect(self.choose_files)
        self.remove_file.clicked.connect(self.remove_selected_file)
        self.kind.currentIndexChanged.connect(self.change_template)
        self.scan_count.valueChanged.connect(self.count_changed)
        self.phase_count.valueChanged.connect(self.resize_phases)
        self.refresh_sources()
        self.change_template()
        translate_tree(self)

    def open_gallery(self) -> None:
        current = ("saved/" + self.preset.currentText()
                   if self.preset.currentIndex() > 0 else self.current_kind())
        gallery = TemplateGallery(self, self.saved, current)
        try:
            if gallery.exec() != QDialog.DialogCode.Accepted:
                return
            key = gallery.choice
            if key.startswith("saved/"):
                self.preset.setCurrentIndex(self.preset.findData(key[6:]))
            else:
                self.preset.setCurrentIndex(0)
                self.kind.setCurrentIndex(self.kind.findData(key))
        finally:
            gallery.deleteLater()

    def install_presets(self, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.setProperty("mdsLiteralData", True)
        self.preset.addItem(tr("My templates"))
        self.preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setMinimumContentsLength(16)
        self.saved = {}
        try:
            saved = json.loads(str(create_settings().value(PRESETS, "{}")))
            if isinstance(saved, dict):
                self.saved = saved
        except (TypeError, ValueError):
            pass
        for name in sorted(self.saved):
            self.preset.addItem(name, name)
        self.preset.currentIndexChanged.connect(self.load_preset)
        row.addWidget(self.preset, 1)
        save = QPushButton(tr("Save template…"))
        save.clicked.connect(self.save_preset)
        row.addWidget(save)
        self.delete = QPushButton(tr("Delete template"))
        self.delete.setEnabled(False)
        self.delete.clicked.connect(self.delete_preset)
        row.addWidget(self.delete)
        layout.addLayout(row)

    def input_key(self, column: InputColumn) -> tuple[int, str]:
        source = column.source
        if isinstance(source, PxpWave):
            return -1, source.igor_path
        return next(i for i, table in enumerate(self.tables) if table is source), column.title

    def store_presets(self, values: dict) -> bool:
        settings = create_settings()
        settings.setValue(PRESETS, json.dumps(values, ensure_ascii=False))
        settings.sync()
        if isinstance(settings, QSettings) and settings.status() != QSettings.Status.NoError:
            self.status.setText(tr("Could not save templates."))
            return False
        self.saved = values
        return True

    def save_preset(self) -> None:
        name, ok = QInputDialog.getText(self, tr("Save template…"), tr("Template name"),
                                        text=self.preset.currentText() if self.preset.currentIndex() else "")
        name = name.strip()
        if not ok or not name:
            return
        if name in self.saved and QMessageBox.question(
            self, name, tr("Overwrite this template?"), defaultButton=QMessageBox.StandardButton.No
        ) != QMessageBox.StandardButton.Yes:
            return
        fields = {}
        for key, row in self.controls.items():
            column = row.column.currentData()
            if isinstance(column, InputColumn):
                fields[key] = [*self.input_key(column), row.unit.text(), row.rows.text(),
                               row.legend.text() if row.legend else ""]
            elif not row.slot.required:
                fields[key] = None
        recipe = dict(kind=self.current_kind(), palette=self.palette_combo.currentData(), count=self.scan_count.value(), normalize=self.normalize.isChecked(),
                      phases=[bool(row.cif or row.expect_cif) for row in self.phase_rows],
                      phase_labels=["" if row.cif and row.label.text() == clean_label(row.cif.stem)
                                    else row.label.text().strip() for row in self.phase_rows],
                      phase_wavelengths=[row.wavelength.text().strip() for row in self.phase_rows],
                      mass=self.mass.text().strip(), molar=self.molar.text().strip(), fields=fields)
        if self.current_kind() in {"inverse_chi", "inverse_chi_raw"}:
            try:
                recipe["chi0"] = parse_chi0(self.chi0.text())
            except ValueError as error:
                self.status.setText(tr(str(error)))
                return
        if self.figure is not None:
            recipe = dict(figure=self.figure, fields=fields)
        if not self.store_presets({**self.saved, name: recipe}):
            return
        self.preset.blockSignals(True)
        if self.preset.findData(name) < 0:
            self.preset.addItem(name, name)
        self.preset.setCurrentIndex(self.preset.findData(name))
        self.preset.blockSignals(False)
        self.delete.setEnabled(True)

    def delete_preset(self) -> None:
        name = self.preset.currentText()
        if QMessageBox.question(self, name, tr("Delete this template?"),
                                defaultButton=QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if self.store_presets({k: v for k, v in self.saved.items() if k != name}):
            index = self.preset.currentIndex()
            self.preset.setCurrentIndex(0)
            self.preset.removeItem(index)

    def load_preset(self, index: int) -> None:
        self.delete.setEnabled(index > 0)
        if not index:
            if self.figure is not None:
                self.figure = None
                self.kind.setCurrentIndex(0)
                self.refresh_sources()
            return
        recipe = self.saved[self.preset.currentText()]
        self.preset.blockSignals(True)
        try:
            previous = self.figure
            self.figure = None
            if "figure" in recipe:
                self.kind.blockSignals(True)
                self.kind.setCurrentIndex(0)
                self.kind.blockSignals(False)
                self.change_template()
                self.figure = recipe["figure"]
                self.kind.setPlaceholderText(tr("Saved figure"))
                self.kind.blockSignals(True)
                self.kind.setCurrentIndex(-1)
                self.palette_combo.setEnabled(False)
                self.kind.blockSignals(False)
                self.preset.setCurrentIndex(index)
                self.description.setText(tr("Assign each input once. For matrices and text, select a document wave."))
                self.controls.clear()
                self.refresh_sources()
                return
            if previous is not None:
                self.preset.setCurrentIndex(0)
                self.controls.clear()
                self.refresh_sources()
            kind = self.kind.findData(recipe["kind"])
            if kind < 0:
                raise ValueError
            self.kind.blockSignals(True)
            self.kind.setCurrentIndex(kind)
            self.palette_combo.setCurrentIndex(max(0, self.palette_combo.findData(recipe.get("palette", "journal_classic"))))
            self.palette_combo.setEnabled(self.current_kind() != "xrd_map")
            self.kind.blockSignals(False)
            self.preset.setCurrentIndex(0)
            self.phase_count.setValue(self.phase_count.minimum())
            self.change_template()
            self.mass.setText(str(recipe.get("mass", "")))
            self.molar.setText(str(recipe.get("molar", "")))
            self.chi0.setText(str(recipe.get("chi0", "")))
            self.custom_scan_count = True
            self.scan_count.setValue(recipe["count"])
            self.normalize.setChecked(recipe["normalize"])
            self.phase_count.setValue(len(recipe["phases"]))
            saved_labels = recipe.get("phase_labels", [])
            saved_wavelengths = recipe.get("phase_wavelengths", [])
            for i, phase in enumerate(self.phase_rows):
                phase.set_cif(None)
                label = saved_labels[i] if i < len(saved_labels) and saved_labels[i] else f"Phase {i+1}"
                phase.label.setText(label)
                phase.wavelength.setText(saved_wavelengths[i] if i < len(saved_wavelengths) else "")
                phase.expect_cif = recipe["phases"][i]
                if phase.expect_cif:
                    phase.choose.setText(tr("Select reference CIF"))
            self.preset.setCurrentIndex(index)
            self.controls.clear()
            self.rebuild_bindings()
        except (KeyError, IndexError, TypeError, ValueError):
            self.preset.setCurrentIndex(0)
            self.delete.setEnabled(False)
            self.figure = None
            self.kind.setCurrentIndex(0)
            self.refresh_sources()
            self.status.setText(tr("Could not load template."))
        finally:
            self.preset.blockSignals(False)

    def restore_fields(self) -> None:
        fields = self.saved[self.preset.currentText()]["fields"]
        matches = {}
        for i, column in enumerate(self.columns, 1):
            matches.setdefault(self.input_key(column), []).append(i)
        for key, row in self.controls.items():
            if row.edited or key not in fields:
                continue
            field = fields[key]
            row.column.setCurrentIndex(0)
            if field is None:
                continue
            source, heading, unit, span, label = field
            indices = matches.get((source, heading), [])
            if self.figure is not None and source == -1 and self.tables:
                spec = self.figure["inputs"][key]
                if spec["ndim"] == 1 and not spec["text"]:
                    suggested = self.suggested_index(row.slot)
                    indices = [suggested] if suggested else []
            if len(indices) == 1:
                select_source(row.column, indices[0])
                row.unit.setText(self.columns[indices[0]-1].unit or unit)
            row.rows.setText(span)
            if row.legend:
                row.legend.setText(label)

    def current_kind(self) -> TemplateKind:
        return cast(TemplateKind, self.kind.currentData() or "xy")

    def choose_cifs(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, tr("Select reference CIF"), "", "CIF (*.cif *.CIF)")
        if names:
            self.load_files([Path(name) for name in names])

    def choose_files(self) -> None:
        names, _filter = QFileDialog.getOpenFileNames(self, tr("Select measurement files"), "", DATA_FILES)
        if names:
            self.load_files([Path(name) for name in names])

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if not self.busy and event.mimeData().hasUrls() and all(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        if self.busy or not event.mimeData().hasUrls() or not all(url.isLocalFile() for url in event.mimeData().urls()):
            event.ignore()
            return
        event.acceptProposedAction()
        self.load_files([Path(url.toLocalFile()) for url in event.mimeData().urls()])

    def load_files(self, paths: list[Path]) -> None:
        if self.busy:
            return
        cifs = [path.resolve() for path in paths if path.suffix.lower() == ".cif"]
        paths = [path for path in paths if path.suffix.lower() != ".cif"]
        if cifs and self.current_kind() not in {"xrd_stack", "xrd_parent", "xrd_rietveld"}:
            self.status.setText(tr("Choose XRD stacked scans or Rietveld before adding CIF files."))
            return
        available = [row for row in self.phase_rows if row.expect_cif]
        for i, row in enumerate(self.phase_rows, 1):
            if row.cif or row.expect_cif:
                continue
            if not any(key.startswith(f"phase_{i}_") and control.column.currentIndex() > 0
                       for key, control in self.controls.items()):
                available.append(row)
        extra = max(0, len(cifs) - len(available))
        if len(self.phase_rows) + extra > self.phase_count.maximum():
            self.status.setText(tr("Too many reference phases."))
            return
        self.busy = True
        self.status.clear()
        self.create_button.setEnabled(False)
        stop = Event()
        existing = {item.path for item in self.tables}
        cells = sum(table.cells for table in self.tables)

        def read() -> list[LoadedTable]:
            total = cells
            items: list[LoadedTable] = []
            seen = set(existing)
            for path in paths:
                resolved = path.resolve()
                if resolved in seen:
                    continue
                item = read_template_table(resolved, stop)
                total += item.cells
                if total > MAX_CELLS:
                    raise ValueError("Select fewer data files. The combined tables exceed eight million cells.")
                items.append(item)
                seen.add(resolved)
            return items

        try:
            if paths:
                self.tables.extend(blocking_task(self, tr("Read template data"), read, cancelled=stop))
                self.refresh_sources(select_last=True)
            if extra:
                self.phase_count.setValue(len(self.phase_rows) + extra)
                available.extend(self.phase_rows[-extra:])
            for row, path in zip(available, cifs, strict=False):
                row.set_cif(path)
        except InterruptedError:
            pass
        except (OSError, RuntimeError, ValueError) as error:
            self.status.setText(str(error))
        finally:
            self.busy = False
            if isValid(self):
                self.create_button.setEnabled(self.has_inputs())

    def remove_selected_file(self) -> None:
        if self.busy:
            return
        source = self.source.currentData()
        if isinstance(source, LoadedTable):
            self.tables = [item for item in self.tables if item.path != source.path]
            self.refresh_sources()

    def refresh_sources(self, *, select_last: bool = False) -> None:
        self.source.blockSignals(True)
        self.source.clear()
        self.columns.clear()
        waves = [wave for wave in self.document.render_source().waves
                 if self.figure is not None or (len(wave.shape) == 1 and np.dtype(wave.dtype).kind in "biuf")]
        if waves:
            self.source.addItem(tr("Waves in this document"))
            self.columns.extend(
                InputColumn(clean_label(wave.name), wave.data_units, wave) for wave in waves
            )
        for item in self.tables:
            self.source.addItem(item.path.name, item)
            for i, heading in enumerate(item.table.headings):
                name, unit = heading_parts(heading)
                if i == 0 and not unit:
                    unit = item.table.metadata.get("two_theta_unit", "")
                self.columns.append(InputColumn(name, unit, item, i))
        if not self.columns:
            self.source.addItem(tr("No data loaded"))
        if select_last:
            self.source.setCurrentIndex(self.source.count() - 1)
        self.source.blockSignals(False)
        self.show_preview()
        self.set_scan_defaults()
        self.rebuild_bindings(prefer_files=select_last)

    def show_preview(self, *_args) -> None:
        source = self.source.currentData()
        selected = isinstance(source, LoadedTable)
        self.remove_file.setEnabled(selected)
        self.preview.setVisible(selected)
        self.preview_caption.setVisible(selected)
        if not selected:
            return
        headings = source.table.headings[:12]
        values = source.table.preview(list(range(len(headings))), 0, 5)
        self.preview.clear()
        self.preview.setColumnCount(len(headings))
        self.preview.setRowCount(len(values))
        self.preview.setHorizontalHeaderLabels([name or str(i) for i, name in enumerate(headings, 1)])
        for row, cells in enumerate(values):
            for col, cell in enumerate(cells):
                self.preview.setItem(row, col, QTableWidgetItem("" if cell is None else str(cell)))
        self.preview_caption.setText(tr("{rows} data rows · {columns} columns").format(
            rows=source.count, columns=len(source.table.headings)
        ))

    def change_template(self, *_args) -> None:
        if self.figure is not None:
            self.figure = None
            self.preset.setCurrentIndex(0)
            self.refresh_sources()
        kind = self.current_kind()
        stacked, rietveld = kind in {"xrd_stack", "xrd_parent"}, kind == "xrd_rietveld"
        self.preset.setCurrentIndex(0)
        self.add_cif.setVisible(stacked or rietveld)
        self.scans_label.setText(tr("Series" if kind in SERIES_STYLES or kind in VARIABLE_SERIES else "Scans"))
        for widget in (self.scans_label, self.scan_count):
            widget.setVisible(stacked or kind in SERIES_STYLES or kind in VARIABLE_SERIES)
        for widget in (self.phases_label, self.phase_count):
            widget.setVisible(stacked or rietveld)
        for widget in (self.mass_label, self.mass, self.molar_label, self.molar):
            widget.setVisible(kind in {"mpms_zfc_fc", "ppms_cp", "inverse_chi_raw"})
        self.chi0.clear()
        for widget in (self.chi0_label, self.chi0):
            widget.setVisible(kind in {"inverse_chi", "inverse_chi_raw"})
        self.normalize.setVisible(stacked or kind == "xrd_map")
        self.normalize.setText(tr("Normalize each scan to 100" if stacked else "Normalize to global maximum"))
        self.normalize.setChecked(False)
        self.phase_count.blockSignals(True)
        self.phase_count.setMinimum(1 if rietveld or kind == "xrd_parent" else 0)
        self.phase_count.setValue(1 if rietveld or kind == "xrd_parent" else 0)
        self.phase_count.blockSignals(False)
        self.description.setText(tr(DESCRIPTIONS[kind]))
        self.status.clear()
        self.controls.clear()
        self.custom_scan_count = False
        self.scan_count.blockSignals(True)
        self.scan_count.setMinimum(2 if kind in VARIABLE_SERIES and kind != "xps" else 1)
        self.scan_count.setValue(self.scan_count.minimum())
        self.scan_count.blockSignals(False)
        self.set_scan_defaults()
        self.resize_phases()

    def uses_separate_scans(self) -> bool:
        return len(self.tables) > 1 and all(len(item.table.headings) == 2 for item in self.tables)

    def set_scan_defaults(self) -> None:
        if self.current_kind() in SERIES_STYLES and not self.custom_scan_count:
            self.scan_count.blockSignals(True)
            headings = self.tables[0].table.headings if len(self.tables) == 1 else []
            count = sum(not scatter_error_key(heading_parts(h)[0]) for h in headings) if self.current_kind() == "scatter" else len(headings)
            self.scan_count.setValue(max(1, count - 1))
            self.scan_count.blockSignals(False)
            return
        if self.current_kind() not in {"xrd_stack", "xrd_parent"} or self.custom_scan_count:
            return
        count = 1
        if self.uses_separate_scans():
            count = len(self.tables)
        elif self.tables:
            titles = [heading_key(column.title) for column in self.columns if column.source is self.tables[0]]
            # Numbered scan headers in the baseline table have an explicit
            # ordering. Other columns can be assigned by increasing Scans.
            for index in range(1, len(titles) + 1):
                if not any(re.search(rf"(?:^|_)(?:counts{index - 1}|scan_?{index})$", title) for title in titles):
                    break
                count = index
        self.scan_count.blockSignals(True)
        self.scan_count.setValue(count)
        self.scan_count.blockSignals(False)

    def count_changed(self, *_args) -> None:
        self.custom_scan_count = True
        self.rebuild_bindings()

    def resize_phases(self, *_args) -> None:
        count = self.phase_count.value()
        while len(self.phase_rows) > count:
            row = self.phase_rows.pop()
            self.phase_layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        while len(self.phase_rows) < count:
            row = PhaseControls(len(self.phase_rows) + 1, self.rebuild_bindings, self.phase_panel)
            row.wavelength.textChanged.connect(self.update_guide)
            self.phase_rows.append(row)
            self.phase_layout.addWidget(row)
        self.phase_scroll.setVisible(bool(count))
        self.rebuild_bindings()

    def suggested_index(self, slot: Slot) -> int:
        if self.figure is not None:
            spec = self.figure["inputs"][slot.key]
            matches = []
            for i, column in enumerate(self.columns, 1):
                source = column.source
                if isinstance(source, LoadedTable):
                    if spec["ndim"] != 1 or spec["text"]:
                        continue
                else:
                    if len(source.shape) != spec["ndim"] or (np.dtype(source.dtype).kind in "SU") != spec["text"]:
                        continue
                    if self.tables and spec["ndim"] == 1 and not spec["text"]:
                        continue
                    if source.igor_path == slot.key:
                        return i
                if column.title.casefold() == spec["name"].casefold():
                    matches.append(i)
            return matches[0] if len(matches) == 1 else 0
        candidates = list(enumerate(self.columns, 1))
        if self.tables:
            candidates = [(i, source) for i, source in candidates if isinstance(source.source, LoadedTable)]
        if self.current_kind() in SERIES_STYLES:
            if len(self.tables) > 1 or not candidates:
                return 0
            if self.current_kind() == "scatter":
                if slot.key.startswith("sigma_"):
                    matches = [i for i, c in candidates if scatter_error_key(c.title) == slot.key]
                    return matches[0] if len(matches) == 1 else 0
                candidates = [(i, c) for i, c in candidates if not scatter_error_key(c.title)]
            order = series_columns(candidates)
            index = 0 if slot.key == "x" else int(slot.key.split("_")[1])
            return order[index] if index < len(order) else 0
        if self.current_kind() in {"xrd_stack", "xrd_parent"} and self.uses_separate_scans():
            scan = re.fullmatch(r"(angle|scan)_([1-9][0-9]*)", slot.key)
            if slot.key == "angle" or scan is not None:
                index = int(scan[2]) - 1 if scan else 0
                if index < len(self.tables):
                    selected = [(i, column) for i, column in candidates if column.source is self.tables[index]]
                    is_angle = scan is None or scan[1] == "angle"
                    order = series_columns(selected, diffraction=True)
                    return order[int(not is_angle)] if order else 0
        chosen = match_column(slot, candidates)
        if chosen:
            return chosen
        if len(candidates) == 2:
            (first, x), (second, y) = candidates
            if self.current_kind() == "xy" or x.source is y.source:
                return {"x": first, "y": second, "angle": first, "scan_1": second}.get(slot.key, 0)
        return 0

    def rebuild_bindings(self, *, prefer_files: bool = False) -> None:
        retained = {}
        for key, row in self.controls.items():
            chosen = row.column.currentData()
            if isinstance(chosen, InputColumn):
                if prefer_files and not row.edited and isinstance(chosen.source, PxpWave):
                    continue
                retained[key] = (_key(chosen), row.unit.text(), row.rows.text(),
                                 row.legend.text() if row.legend else "", row.edited)
        self.controls.clear()
        self.binding_table.setRowCount(0)
        self.input_model.clear()
        self.input_model.appendRow(QStandardItem(tr("Select column or wave…")))
        indices = {}
        for i, choice in enumerate(self.columns, 1):
            item = QStandardItem(choice.display)
            item.setData(choice, Qt.ItemDataRole.UserRole)
            self.input_model.appendRow(item)
            indices[_key(choice)] = i
        kind = self.current_kind()
        slots = figure_slots(self.figure) if self.figure is not None else template_slots(kind, self.scan_count.value(),
                               tuple(i for i, phase in enumerate(self.phase_rows, 1) if phase.cif is None and not phase.expect_cif))
        self.binding_table.setColumnHidden(4, kind not in {"xrd_stack", "xrd_parent"} and kind not in SERIES_STYLES)
        self.binding_table.setRowCount(len(slots))
        for index, slot in enumerate(slots):
            combo = QComboBox()
            suggested = self.suggested_index(slot)
            ranked = recommended_columns(slot, list(enumerate(self.columns, 1)))
            if self.figure is not None or kind in SERIES_STYLES or slot.key.startswith(("scan_", "angle_")):
                ranked = [suggested] if suggested else []
            if kind in {"inverse_chi", "inverse_chi_raw"} and self.figure is None:
                eligible = [i for i in ranked if not self.tables or isinstance(self.columns[i - 1].source, LoadedTable)]
                if self.tables:
                    ranked = eligible + [i for i in ranked if i not in eligible]
                suggested = eligible[0] if len(eligible) == 1 else 0
            elif suggested in ranked:
                ranked.remove(suggested)
                ranked.insert(0, suggested)
            if ranked:
                combo.setModel(RankedInputs(combo, self.input_model, ranked))
                combo.setToolTip(tr("★ Recommended series. Check the sample and units."))
            else:
                combo.setModel(self.input_model)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(24)
            role = tr(slot.label)
            if not slot.required:
                role += " " + tr("(optional)")
            hint = input_hints(slot)[0]
            if slot.unit:
                role += f" ({slot.unit})"
            item = QTableWidgetItem(role)
            item.setToolTip(tr("Suggested column") + " · " + hint)
            self.binding_table.setItem(index, 0, item)
            unit, rows = QLineEdit(), QLineEdit()
            unit.setPlaceholderText(tr("Unit"))
            rows.setPlaceholderText(tr("All / 1:50"))
            self.binding_table.setCellWidget(index, 1, combo)
            self.binding_table.setCellWidget(index, 2, unit)
            self.binding_table.setCellWidget(index, 3, rows)
            legend = None
            if slot.key.startswith("scan_"):
                legend = QLineEdit()
                legend.setPlaceholderText(tr("From input"))
                self.binding_table.setCellWidget(index, 4, legend)
            controls = ColumnControls(slot, combo, unit, rows, legend)
            self.controls[slot.key] = controls
            previous = retained.get(slot.key)
            if previous and previous[0] in indices:
                select_source(combo, indices[previous[0]])
                unit.setText(previous[1])
                rows.setText(previous[2])
                if legend:
                    legend.setText(previous[3])
                controls.edited = previous[4]
            else:
                select_source(combo, suggested)
                self.set_default_unit(controls)
            combo.currentIndexChanged.connect(lambda _index, row=controls: self.set_default_unit(row))
            combo.activated.connect(controls.mark_edited)
            if not ranked:
                combo.currentTextChanged.connect(combo.setToolTip)
                combo.setToolTip(combo.currentText())
            for field in (unit, rows, legend):
                if field is not None:
                    field.textEdited.connect(controls.mark_edited)
        if self.preset.currentIndex() > 0:
            self.restore_fields()
        for row in self.controls.values():
            row.column.currentIndexChanged.connect(self.update_guide)
            row.unit.textChanged.connect(self.update_guide)
        if kind in {"inverse_chi", "inverse_chi_raw"} and "temperature" in self.controls:
            self.controls["temperature"].column.currentIndexChanged.connect(self.rank_sample)
            self.rank_sample()
        self.update_guide()
        self.create_button.setEnabled(self.has_inputs() and not self.busy)

    def has_inputs(self) -> bool:
        return bool(self.columns) or (self.figure is not None and not self.controls)

    def rank_sample(self, *_args) -> None:
        temperature = self.controls.get("temperature")
        if temperature is None:
            return
        anchor = temperature.column.currentData()
        if not isinstance(anchor, InputColumn):
            return
        for row in self.controls.values():
            model = row.column.model()
            if row is not temperature and isinstance(model, RankedInputs):
                model.prefer_sample(self.columns, anchor)

    def update_guide(self, *_args) -> None:
        role = ""
        for row in self.controls.values():
            if row.slot.required and row.column.currentIndex() <= 0:
                role = tr(row.slot.label)
                break
            if row.column.currentIndex() > 0 and not row.unit.text().strip():
                role = f"{tr(row.slot.label)} · {tr('Unit')}"
                break
        if not role and self.current_kind() in {"mpms_zfc_fc", "ppms_cp", "inverse_chi_raw"}:
            if not self.mass.text().strip():
                role = tr("Sample mass (mg)")
            elif not self.molar.text().strip():
                role = tr("Molar mass (g/mol)")
        for phase in self.phase_rows:
            if role:
                break
            if phase.expect_cif:
                role = tr("Select reference CIF")
            elif phase.cif and not phase.wavelength.text().strip():
                role = tr("Wavelength (Å)")
        self.guide.setText(tr("Next input: {role}").format(role=role) if role else
                           tr("Review the assignments, then create the graph."))

    def set_default_unit(self, controls: ColumnControls) -> None:
        # Rebuilding the shared model can notify combos pending deletion.
        if self.controls.get(controls.slot.key) is not controls:
            return
        chosen = controls.column.currentData()
        if not isinstance(chosen, InputColumn):
            controls.unit.clear()
            return
        unit = chosen.unit or controls.slot.unit
        if not unit and (self.current_kind() == "xy" or self.current_kind() in SERIES_STYLES):
            unit = self.controls["y"].unit.text() if controls.slot.key == "sigma" else "1"
        controls.unit.setText(unit)

    def request(self) -> TemplateRequest:
        bindings: dict[str, Binding] = {}
        labels: list[str] = []
        for key, row in self.controls.items():
            chosen = row.column.currentData()
            if not isinstance(chosen, InputColumn):
                if row.slot.required:
                    raise ValueError(tr("Select a column or wave for {role}.").format(role=tr(row.slot.label)))
                continue
            unit = row.unit.text().strip()
            if not unit:
                raise ValueError(tr("Enter a unit for {role}. Use 1 for dimensionless values.").format(role=tr(row.slot.label)))
            rows = None
            if span := row.rows.text().strip():
                match = re.fullmatch(r"([1-9][0-9]{0,8})\s*:\s*([1-9][0-9]{0,8})", span)
                if not match or int(match[1]) > int(match[2]):
                    raise ValueError(tr("Use a row range such as 1:50 for {role}.").format(role=tr(row.slot.label)))
                rows = int(match[1]) - 1, int(match[2])
            bindings[key] = Binding(chosen, unit, rows)
            if row.legend is not None:
                title = chosen.source.path.stem if self.current_kind() in {"xrd_stack", "xrd_parent"} and self.uses_separate_scans() and isinstance(chosen.source, LoadedTable) else chosen.title
                if not title and isinstance(chosen.source, LoadedTable):
                    title = chosen.source.path.stem
                if title in labels and isinstance(chosen.source, LoadedTable):
                    title = chosen.source.path.stem
                if title in labels or not title:
                    title = f"Scan {len(labels) + 1}"
                labels.append(row.legend.text().strip() or clean_label(title))
        mass = molar = None
        if self.current_kind() in {"mpms_zfc_fc", "ppms_cp", "inverse_chi_raw"}:
            try:
                mass, molar = float(self.mass.text()), float(self.molar.text())
            except ValueError as error:
                raise ValueError(tr("Enter the sample mass in mg and molar mass in g/mol.")) from error
            if not (np.isfinite(mass) and mass > 0 and np.isfinite(molar) and molar > 0):
                raise ValueError(tr("Enter positive sample and molar masses."))
        return TemplateRequest(self.current_kind(), bindings, tuple(labels),
                               tuple(phase.value() for phase in self.phase_rows),
                               self.normalize.isChecked(), mass, molar, palette=self.palette_combo.currentData(),
                               chi0=parse_chi0(self.chi0.text()) if self.current_kind() in {"inverse_chi", "inverse_chi_raw"} else 0.)

    def make_graph(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.status.clear()
        self.create_button.setEnabled(False)
        try:
            request = self.request()
            stop = Event()
            figure = self.figure

            def build():
                if figure is not None:
                    return create_figure(self.document, figure, dict(request.bindings), stop)
                return add_template(self.document, request, stop)

            self.result_edit = blocking_task(self, tr("Create template figure"), build, cancelled=stop)
        except InterruptedError:
            return
        except (ValueError, RuntimeError, KeyError, TypeError, IndexError) as error:
            self.status.setText(tr(str(error)))
            return
        finally:
            self.busy = False
            if isValid(self):
                self.create_button.setEnabled(self.has_inputs())
        self.accept()
