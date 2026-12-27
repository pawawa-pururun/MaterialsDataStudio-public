"""Compact settings and peak-selection controls for the phase-search window."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QWidget,
)

from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
from materials_data_studio.modules.xrd.search_options import SearchOptions
from materials_data_studio.ui.action_layout import set_result_table_density
from materials_data_studio.ui.icons import section_icon
from materials_data_studio.ui.numeric_inputs import FlexibleDoubleSpinBox


def table(headers: list[str]) -> QTableWidget:
    result = QTableWidget(0, len(headers))
    result.setHorizontalHeaderLabels(headers)
    result.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    result.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    result.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    result.verticalHeader().hide()
    result.horizontalHeader().setStretchLastSection(True)
    set_result_table_density(result)
    return result


class ResultItem(QTableWidgetItem):
    def __lt__(self, other):
        try:
            return float(self.text().rstrip("%")) < float(other.text().rstrip("%"))
        except ValueError:
            return self.text().casefold() < other.text().casefold()


def fill_table(target: QTableWidget, rows: list[list[Any]]) -> None:
    blocked, updates = target.blockSignals(True), target.updatesEnabled()
    target.setUpdatesEnabled(False)
    try:
        target.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, value in enumerate(row):
                item = target.item(i, j)
                text = str(value)
                if item is None:
                    target.setItem(i, j, ResultItem(text))
                elif item.text() != text:
                    item.setText(text)
        target.resizeColumnsToContents()
    finally:
        target.blockSignals(blocked)
        target.setUpdatesEnabled(updates)


class SearchForm(QWidget, SearchOptions):
    def __init__(self, wavelength: float):
        super().__init__()
        form = QFormLayout(self)
        advanced_search = QWidget()
        search_form = QFormLayout(advanced_search)
        search_form.setContentsMargins(0, 0, 0, 0)
        self.source = QComboBox()
        self.source.setProperty("mdsTranslateItems", True)
        self.source.addItems(["COD + MP + User CIF", "COD", "MP", "User CIF"])
        self.source.setCurrentIndex(0)
        form.addRow("Database", self.source)
        self.fields: dict[str, QLineEdit] = {}
        for key, label, hint in (("required", "Required elements", "All must be present: Na Cl"),
                                 ("allowed", "Allowed elements", "Subsets allowed: Na Ca Cl O"),
                                 ("excluded", "Excluded elements", "C H"), ("formula", "Formula", "NaCl"),
                                 ("cod_ids", "COD IDs", "Exact seven-digit IDs, separated by commas"),
                                 ("space_group", "Space group", "H-M symbol or IT number")):
            field = QLineEdit()
            field.setPlaceholderText(hint)
            field.setMaxLength(240)
            self.fields[key] = field
            (search_form if key in {"cod_ids", "space_group"} else form).addRow(label, field)
        self.crystal_system = QComboBox()
        self.crystal_system.addItems(["", "triclinic", "monoclinic", "orthorhombic", "tetragonal", "trigonal", "hexagonal", "cubic"])
        search_form.addRow("Crystal system", self.crystal_system)
        self.observation = QWidget()
        observed_form = QFormLayout(self.observation)
        advanced = QWidget()
        advanced_form = QFormLayout(advanced)
        advanced.setVisible(False)
        toggle = QToolButton()
        toggle.setText("Advanced…")
        toggle.setCheckable(True)
        toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        toggle.setIconSize(QSize(34, 16))
        toggle.setIcon(section_icon("Advanced", False))
        toggle.toggled.connect(lambda expanded: toggle.setIcon(section_icon("Advanced", expanded)))
        toggle.toggled.connect(advanced.setVisible)
        self.numeric: dict[str, FlexibleDoubleSpinBox] = {}
        for key, label, lower, upper, value, decimals in (
            ("volume_min", "Minimum volume (Å³; 0 = any)", 0, 1e7, 0, 2),
            ("volume_max", "Maximum volume (Å³; 0 = any)", 0, 1e7, 0, 2),
            ("wavelength", "Wavelength (Å)", 0.05, 5, wavelength, 6),
            ("lower", "2θ minimum (deg)", 0.01, 179.9, 5, 3),
            ("upper", "2θ maximum (deg)", 0.02, 179.99, 90, 3),
            ("tolerance", "Peak tolerance (deg)", 0.001, 1, 0.15, 3),
            ("resolution", "Reflection grouping (deg)", 0, 0.5, 0.08, 3),
            ("zero_shift", "Fixed zero shift (deg)", -0.5, 0.5, 0, 3),
            ("prominence", "Detection prominence (fraction)", 0.0001, 1, 0.02, 4),
            ("smoothing_sigma", "Smoothing σ (deg)", 0, 1, .02, 3),
            ("noise_sigma", "Noise σ (0 = estimate)", 0, 1e12, 0, 4),
            ("snr", "Minimum signal / noise", 1, 100, 5, 1),
            ("min_fwhm", "Minimum FWHM (deg)", .001, 10, .04, 3),
            ("max_fwhm", "Maximum FWHM (deg)", .002, 10, 1.5, 3),
            ("peak_sigma", "Peak σ (deg; 0 = fitted)", 0, 3, 0, 4),
            ("background_smoothness", "Automatic background smoothness", 1, 1e12, 1e6, 0),
            ("alpha2_ratio", "Cu Kα2 / Kα1 intensity", 0, 1, .5, 3),
            ("min_score", "Minimum match score", 0, 100, 50, 1)):
            field = FlexibleDoubleSpinBox()
            field.setRange(lower, upper)
            field.setDecimals(decimals)
            field.setValue(value)
            self.numeric[key] = field
            if key == "wavelength":
                self.radiation = QComboBox()
                self.radiation.addItems(list(WAVELENGTH_PRESETS_A))
                self.radiation.setCurrentText("Cu Kα1/2" if wavelength == 1.540598 else next((n for n, v in WAVELENGTH_PRESETS_A.items() if v == wavelength), "Custom"))
                observed_form.addRow("Radiation", self.radiation)
            if key in {"volume_min", "volume_max", "tolerance", "resolution", "zero_shift", "min_score"}:
                target = form if key in {"tolerance", "min_score"} else search_form
            elif key in {"smoothing_sigma", "noise_sigma", "min_fwhm", "max_fwhm", "peak_sigma", "background_smoothness", "alpha2_ratio"}:
                target = advanced_form
            else:
                target = observed_form
            target.addRow(label, field)
        self.mp_scale = FlexibleDoubleSpinBox()
        self.mp_scale.setRange(0, 3)
        self.mp_scale.setDecimals(2)
        self.mp_scale.setValue(1)
        search_form.addRow("MP isotropic lattice range (±%)", self.mp_scale)
        observed_form.addRow(toggle)
        observed_form.addRow(advanced)
        for key, label, lower, upper, value in (("candidate_limit", "Retrieval candidates per database", 50, 5000, 1000),
                                                 ("result_limit", "Number of ranked results", 1, 500, 100)):
            field = FlexibleDoubleSpinBox()
            field.setRange(lower, upper)
            field.setDecimals(0)
            field.setValue(value)
            self.numeric[key] = field
            (search_form if key == "candidate_limit" else form).addRow(label, field)
        self.advanced_search = QToolButton()
        self.advanced_search.setText("Advanced…")
        self.advanced_search.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced_search.setCheckable(True)
        self.advanced_search.setIconSize(QSize(34, 16))
        self.advanced_search.setIcon(section_icon("Advanced", False))
        advanced_search.hide()
        self.advanced_search.toggled.connect(advanced_search.setVisible)
        self.advanced_search.toggled.connect(lambda expanded: self.advanced_search.setIcon(section_icon("Advanced", expanded)))
        form.addRow(self.advanced_search)
        form.addRow(advanced_search)
        self.radiation.currentTextChanged.connect(self._radiation)
        self.numeric["wavelength"].valueChanged.connect(self._wavelength)


def fill_peaks(target: QTableWidget, peaks: list[dict[str, Any]]) -> None:
    target.blockSignals(True)
    fill_table(target, [["", f"{p['position']:.5f}", f"{p['intensity']:.5g}", f"{p.get('width', 0):.4g}", p.get("origin", "saved")] for p in peaks])
    for i, peak in enumerate(peaks):
        item = target.item(i, 0)
        assert item is not None
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if peak.get("included", True) else Qt.CheckState.Unchecked)
    target.blockSignals(False)
