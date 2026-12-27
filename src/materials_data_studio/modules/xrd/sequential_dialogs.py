"""Editors for measured conditions and reusable sequence strategies."""

from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.models import Dataset
from materials_data_studio.modules.xrd.sequential import (
    BACKGROUNDS,
    FAILURES,
    PARAMETERS,
    POLICIES,
    PRESETS,
    Pattern,
    Sequence,
    Stage,
    Strategy,
    apply_preset,
    condition_from_filename,
)
from materials_data_studio.modules.xrd.sequential_actions import parse_range
from materials_data_studio.ui.action_layout import (
    action_row,
    button_role,
    compact_action,
    set_result_table_density,
)
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.localization import tr, translate_tree
from materials_data_studio.ui.numeric_inputs import FlexibleDoubleSpinBox
from materials_data_studio.ui.panels import fit_combo_contents


def button(text, callback, role="secondary", *, icon=None, action=""):
    control = QPushButton(text)
    if icon is None:
        button_role(control, role, action=action)
    else:
        compact_action(control, icon)
    control.clicked.connect(callback)
    return control


def choice(values, current=""):
    control = QComboBox()
    control.setProperty("mdsTranslateItems", True)
    for title in values:
        control.addItem(title, title)
    control.setCurrentIndex(max(0, control.findData(current)))
    return control


def table(headers):
    control = QTableWidget(0, len(headers))
    control.setHorizontalHeaderLabels(headers)
    control.setAlternatingRowColors(True)
    control.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    control.verticalHeader().setVisible(False)
    control.horizontalHeader().setStretchLastSection(True)
    set_result_table_density(control)
    return control


def cell(control, row, column, value, *, editable=True, numeric=False):
    item = QTableWidgetItem("" if value is None else str(value))
    if not editable:
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if numeric:
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    control.setItem(row, column, item)
    return item


def text(control, row, col):
    item = control.item(row, col)
    return item.text().strip() if item is not None else ""


class PhaseDelegate(QStyledItemDelegate):
    """Allocate a CIF selector only while its cell is being edited."""

    def __init__(self, phases, parent):
        super().__init__(parent)
        self.phases = phases

    def createEditor(self, parent, _option, _index):
        control = QComboBox(parent)
        control.addItem("", "")
        for key, name in self.phases.items():
            control.addItem(name, key)
        return control

    def setEditorData(self, editor, index):
        editor.setCurrentIndex(max(0, editor.findData(index.data(Qt.ItemDataRole.UserRole))))

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentText(), Qt.ItemDataRole.DisplayRole)
        model.setData(index, editor.currentData(), Qt.ItemDataRole.UserRole)


class FilenameConditionDialog(QDialog):
    def __init__(self, filenames: list[str], settings: tuple[str | None, float, str, str], parent: QWidget | None):
        super().__init__(parent)
        self.setWindowTitle("Extract conditions…")
        self.resize(650, 320)
        expression, factor, prefix, suffix = settings
        self.filenames = filenames
        form = QFormLayout(self)
        hint = QLabel("Decimals such as 10p3, 10_3, 10-3 and 10.3 are recognized anywhere in the filename. "
                      "Enter text immediately before or after the value if the preview is ambiguous.")
        hint.setWordWrap(True)
        form.addRow(hint)
        self.prefix = QLineEdit(prefix)
        self.suffix = QLineEdit(suffix)
        form.addRow("Text before value", self.prefix)
        form.addRow("Text after value", self.suffix)
        self.advanced = QCheckBox("Use regular expression")
        self.advanced.setChecked(expression is not None)
        form.addRow(self.advanced)
        self.expression = QLineEdit(expression if expression is not None else r"(?P<value>-?\d+(?:[pP._-]\d+)?)")
        form.addRow("Regular expression with value and optional branch groups", self.expression)
        self.factor = QDoubleSpinBox()
        self.factor.setDecimals(9)
        self.factor.setRange(1e-9, 1e9)
        self.factor.setValue(factor)
        form.addRow("Unit conversion factor", self.factor)
        self.preview = QLabel()
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setWordWrap(True)
        form.addRow(self.preview)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = self.buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.apply_button.clicked.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.advanced.toggled.connect(self.refresh)
        for field in (self.prefix, self.suffix, self.expression):
            field.textChanged.connect(self.refresh)
        self.factor.valueChanged.connect(self.refresh)
        translate_tree(self)
        self.refresh()

    def settings(self) -> tuple[str | None, float, str, str]:
        expression = self.expression.text() if self.advanced.isChecked() else None
        return expression, self.factor.value(), self.prefix.text(), self.suffix.text()

    def refresh(self):
        expression, factor, prefix, suffix = self.settings()
        self.expression.setEnabled(expression is not None)
        self.prefix.setEnabled(expression is None)
        self.suffix.setEnabled(expression is None)
        try:
            if expression is not None:
                re.compile(expression)
        except re.error as exc:
            self.preview.setText(str(exc))
            self.apply_button.setEnabled(False)
            return
        preview = []
        for filename in self.filenames[:4]:
            value, _branch = condition_from_filename(filename, expression, factor, prefix=prefix, suffix=suffix)
            preview.append(f"{filename}  →  {value:g}" if value is not None
                           else f"{filename}  →  {tr('No unique condition')}")
        self.preview.setText("\n".join(preview))
        self.apply_button.setEnabled(True)


class ConditionsDialog(QDialog):
    def __init__(self, sequence: Sequence, datasets: dict[str, Dataset], phases: list[Dataset], parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle("Sequence datasets")
        self.resize(850, 510)
        self.data = datasets
        self.filename_settings: tuple[str | None, float, str, str] = (None, 1., "", "")
        self.phases = {dataset.dataset_id: dataset.display_name for dataset in phases}
        self.rows = []
        current = {row.dataset_id: row for row in sequence.patterns}
        for key in dict.fromkeys([*current, *datasets]):
            saved = current.get(key)
            metadata = datasets[key].metadata if key in datasets else {}
            condition = metadata.get(sequence.variable.lower())
            self.rows.append(replace(saved) if saved else Pattern(
                key, condition if isinstance(condition, (float, int)) else None,
                branch=str(metadata.get("branch", "")), enabled=False))
        layout = QVBoxLayout(self)
        self.variable = QLineEdit(sequence.variable)
        self.unit = QLineEdit(sequence.unit)
        form = QFormLayout()
        form.addRow("Independent variable", self.variable)
        form.addRow("Unit", self.unit)
        layout.addLayout(form)
        self.grid = table(("Use", "Dataset", "Condition", "Branch", "Segment", "Phase / CIF"))
        self.grid.setItemDelegateForColumn(5, PhaseDelegate(self.phases, self.grid))
        self.grid.setColumnWidth(0, 55)
        self.grid.setColumnWidth(1, 230)
        self.grid.setColumnWidth(2, 100)
        layout.addWidget(action_row([
            button("Check all", lambda: self.set_checked(True), icon="check_all"),
            button("Uncheck all", lambda: self.set_checked(False), icon="uncheck_all"),
            button("Move up", lambda: self.move_row(-1), icon="up"),
            button("Move down", lambda: self.move_row(1), icon="down"),
            button("Import CSV…", self.import_csv, icon="import"),
            button("Extract conditions…", self.extract), button("Paste conditions", self.paste_conditions),
            button("Reorder…", self.order),
        ]))
        layout.addWidget(self.grid, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        footer = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        apply = footer.button(QDialogButtonBox.StandardButton.Apply)
        cancel = footer.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.setAutoDefault(False)
        apply.setDefault(True)
        apply.clicked.connect(self.save)
        footer.rejected.connect(self.reject)
        layout.addWidget(footer)
        self.refresh_table()
        translate_tree(self)

    def refresh_table(self):
        self.grid.setRowCount(len(self.rows))
        for i, row in enumerate(self.rows):
            ds = self.data.get(row.dataset_id)
            item = cell(self.grid, i, 0, "", editable=False)
            item.setCheckState(Qt.CheckState.Checked if row.enabled else Qt.CheckState.Unchecked)
            cell(self.grid, i, 1, ds.display_name if ds is not None else row.dataset_id, editable=False)
            cell(self.grid, i, 2, row.condition, numeric=True)
            cell(self.grid, i, 3, row.branch)
            cell(self.grid, i, 4, row.segment)
            phase = cell(self.grid, i, 5, self.phases.get(row.phase_id, row.phase_id))
            phase.setData(Qt.ItemDataRole.UserRole, row.phase_id)

    def set_checked(self, enabled: bool) -> None:
        state = Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked
        for i in range(self.grid.rowCount()):
            item = self.grid.item(i, 0)
            if item is not None:
                item.setCheckState(state)

    def read(self):
        for i, row in enumerate(self.rows):
            check = self.grid.item(i, 0)
            phase = self.grid.item(i, 5)
            number = text(self.grid, i, 2)
            value = float(number) if number else None
            if value is not None and not math.isfinite(value):
                raise ValueError("Measurement conditions must be finite.")
            row.condition, row.branch, row.segment = value, text(self.grid, i, 3), text(self.grid, i, 4)
            row.enabled = check is not None and check.checkState() == Qt.CheckState.Checked
            if phase is not None:
                row.phase_id = str(phase.data(Qt.ItemDataRole.UserRole) or "")

    def save(self):
        try:
            self.read()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.accept()

    def move_row(self, delta):
        i = self.grid.currentRow()
        j = i + delta
        if min(i, j) < 0 or max(i, j) >= len(self.rows):
            return
        try:
            self.read()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
        self.refresh_table()
        self.grid.selectRow(j)

    def order(self):
        options = ("Acquisition order", "Filename order", "Ascending condition", "Descending condition", "Branch / condition")
        action, ok = QInputDialog.getItem(self, tr("Reorder…"), tr("Analysis order"), [tr(value) for value in options], editable=False)
        if not ok:
            return
        try:
            self.read()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        value = options[[tr(option) for option in options].index(action)]
        acquisition = {key: i for i, key in enumerate(self.data)}
        def key(row):
            condition = row.condition
            ds = self.data.get(row.dataset_id)
            if value == options[0]:
                return (acquisition.get(row.dataset_id, len(acquisition)),)
            if value == options[1]:
                return ((ds.source_filename or ds.display_name).casefold() if ds else "",)
            return (row.branch.casefold() if value == options[4] else "", condition is None,
                    (condition or 0) * (-1 if value == options[3] else 1))
        self.rows.sort(key=key)
        self.refresh_table()

    def extract(self):
        try:
            self.read()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        filenames = [(i, ds.source_filename or ds.display_name)
                     for i, row in enumerate(self.rows) if (ds := self.data.get(row.dataset_id))]
        dialog = FilenameConditionDialog([name for _, name in filenames], self.filename_settings, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self.filename_settings = dialog.settings()
        expression, factor, prefix, suffix = self.filename_settings
        values = [(i, *condition_from_filename(name, expression, factor, prefix=prefix, suffix=suffix))
                  for i, name in filenames]
        for i, value, branch in values:
            if value is not None:
                self.rows[i].condition = value
                self.rows[i].branch = branch or self.rows[i].branch
        self.refresh_table()
        missing = [i for i, value, _ in values if value is None]
        for i in missing:
            item = self.grid.item(i, 2)
            if item is not None:
                item.setToolTip(tr("No unique condition"))
        self.status.setText(tr("Review extracted conditions before applying.") + f" · {len(missing)} " + tr("unmatched"))

    def paste_conditions(self):
        data = QApplication.clipboard().text().splitlines()
        start = max(0, self.grid.currentRow())
        try:
            self.read()
            values = [None if not line.partition("\t")[0].strip() else float(line.partition("\t")[0]) for line in data]
            if len(values) > len(self.rows) - start or any(value is not None and not math.isfinite(value) for value in values):
                raise ValueError("Paste one finite condition per row within the table.")
            for row, number in zip(self.rows[start:], values, strict=False):
                row.condition = number
            self.refresh_table()
        except ValueError as exc:
            self.status.setText(tr(str(exc)))

    def import_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Import CSV…"), "", "CSV (*.csv)")
        if not path:
            return
        try:
            self.read()
            with Path(path).open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                reader.fieldnames = [name.casefold() for name in (reader.fieldnames or [])]
                if not {"dataset_id", "condition"}.issubset(reader.fieldnames):
                    raise ValueError("CSV requires dataset_id and condition columns.")
                records = {row["dataset_id"]: row for row in reader}
            updates = []
            for row in self.rows:
                if row.dataset_id in records:
                    fields = records[row.dataset_id]
                    value = float(fields["condition"]) if fields["condition"] else None
                    if value is not None and not math.isfinite(value):
                        raise ValueError("Measurement conditions must be finite.")
                    updates.append((row, value, fields.get("branch", row.branch), fields.get("segment", row.segment)))
            for row, value, branch, segment in updates:
                row.condition, row.branch, row.segment, row.enabled = value, branch, segment, True
            self.refresh_table()
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))


class FitRangeInput(QWidget):
    """Editable 2θ endpoints with the existing automatic measured-range option."""

    changed = Signal()

    def __init__(self, value: tuple[float, float] | None = None) -> None:
        super().__init__()
        self.measured = QCheckBox("Use measured limits")
        self.minimum = self._endpoint("Minimum 2θ")
        self.maximum = self._endpoint("Maximum 2θ")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        fields = QHBoxLayout()
        fields.setSpacing(4)
        fields.addWidget(self.minimum)
        fields.addWidget(QLabel("to"))
        fields.addWidget(self.maximum)
        layout.addLayout(fields)
        layout.addWidget(self.measured)
        self.measured.toggled.connect(self._automatic_changed)
        for endpoint in (self.minimum, self.maximum):
            endpoint.valueChanged.connect(self.changed)
        self.set_range(value)

    @staticmethod
    def _endpoint(label: str) -> FlexibleDoubleSpinBox:
        field = FlexibleDoubleSpinBox()
        field.setRange(-1.0e9, 1.0e9)
        field.setDecimals(8)
        field.setSingleStep(0.1)
        field.setMinimumWidth(70)
        field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        field.setAccessibleName(label)
        return field

    def set_range(self, value: tuple[float, float] | None,
                  measured: tuple[float, float] | None = None) -> None:
        lower, upper = value if value is not None else measured or (1.0, 90.0)
        with QSignalBlocker(self.measured), QSignalBlocker(self.minimum), QSignalBlocker(self.maximum):
            self.measured.setChecked(value is None)
            self.minimum.setValue(lower)
            self.maximum.setValue(upper)
            self.minimum.setEnabled(value is not None)
            self.maximum.setEnabled(value is not None)

    def _automatic_changed(self, automatic: bool) -> None:
        self.minimum.setEnabled(not automatic)
        self.maximum.setEnabled(not automatic)
        self.changed.emit()

    def fitted_range(self) -> tuple[float, float] | None:
        if self.measured.isChecked():
            return None
        lower, upper = self.minimum.value(), self.maximum.value()
        if lower >= upper:
            raise ValueError(tr("The fit minimum must be below the fit maximum."))
        return lower, upper


class StrategyDialog(QDialog):
    def __init__(self, strategy: Strategy, parent: QWidget, *, measured: tuple[float, float] | None = None):
        super().__init__(parent)
        self.setWindowTitle("Refinement strategy")
        self.resize(820, 565)
        self.strategy = Strategy.restore(asdict(strategy))
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.setProperty("flatTabs", True)
        tabs.setProperty("sidebarPanel", True)
        root.addWidget(tabs)
        parameter_page = QWidget()
        layout = QVBoxLayout(parameter_page)
        form = QFormLayout()
        self.preset = choice(PRESETS, strategy.preset)
        self.preset.currentIndexChanged.connect(self.change_preset)
        form.addRow("Preset", self.preset)
        layout.addLayout(form)
        self.parameters = table(("Parameter", "Reference value", "Initialization", "Lower bound", "Upper bound"))
        self.parameters.setColumnWidth(2, 170)
        header = self.parameters.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.parameters)
        tabs.addTab(parameter_page, "Parameters")
        stage_page = QWidget()
        stages = QVBoxLayout(stage_page)
        self.stage_settings = table(("Stage", "Cycles", "Evaluations", "Tolerance"))
        self.stage_settings.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.stage_settings.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.matrix = table(("Parameter",))
        self.matrix.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.matrix.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        stages.addWidget(action_row([
            button("Add stage", lambda: self.update_stages("add"), icon="add"),
            button("Duplicate", lambda: self.update_stages("duplicate"), icon="duplicate"),
            button("Move up", lambda: self.update_stages("up"), icon="up"),
            button("Move down", lambda: self.update_stages("down"), icon="down"),
            button("Remove", lambda: self.update_stages("remove"), icon="remove"),
        ]))
        stages.addWidget(self.stage_settings, 2)
        stages.addWidget(QLabel("Refinement matrix"))
        stages.addWidget(self.matrix, 3)
        self.stage_settings.itemChanged.connect(self.update_stage_header)
        tabs.addTab(stage_page, "Stages")
        settings_page = QWidget()
        settings = QFormLayout(settings_page)
        self.fit_range = FitRangeInput()
        self.fit_range.set_range(strategy.fit_range, measured)
        self.excluded = QLineEdit("; ".join(map(self._pair, strategy.excluded)))
        self.excluded.setPlaceholderText("min,max; min,max")
        self.background = choice(BACKGROUNDS, strategy.background)
        settings.addRow("Background", self.background)
        self.smoothness = self._field(settings, "Smoothness λ", strategy.smoothness)
        self.ratio = self._field(settings, "Convergence ratio", strategy.background_ratio)
        self.iterations = QSpinBox()
        self.iterations.setRange(1, 10000)
        self.iterations.setValue(strategy.background_iterations)
        settings.addRow("Maximum iterations", self.iterations)
        settings.addRow("Fit range (2θ deg)", self.fit_range)
        settings.addRow("Excluded ranges (2θ)", self.excluded)
        self.grouping = self._field(settings, "Grouping factor", strategy.peak_grouping)
        self.weighting = choice(("uniform", "poisson", "custom"), strategy.weighting)
        self.loss = choice(("linear", "soft_l1", "huber", "cauchy", "arctan"), strategy.loss)
        settings.addRow("Weighting", self.weighting)
        settings.addRow("Robust loss", self.loss)
        self.carry = QCheckBox("Carry intensity for identical HKL groups")
        self.carry.setChecked(strategy.carry_intensities)
        settings.addRow(self.carry)
        tabs.addTab(settings_page, "Background")
        quality_page = QWidget()
        quality = QFormLayout(quality_page)
        self.rwp = self._field(quality, "Maximum Rwp (fraction)", strategy.max_rwp)
        self.jump = self._field(quality, "Maximum cell change (fraction)", strategy.max_cell_change)
        self.converged = QCheckBox("Require Le Bail stabilization")
        self.converged.setChecked(strategy.require_converged)
        quality.addRow(self.converged)
        self.failure = choice(FAILURES, strategy.failure)
        quality.addRow("On failure", self.failure)
        tabs.addTab(quality_page, "Quality")
        self.status = QLabel()
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        footer = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        footer.accepted.connect(self.save)
        footer.rejected.connect(self.reject)
        from PySide6.QtWidgets import QHBoxLayout

        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("Copy strategy", self.copy, icon="duplicate"))
        footer.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        actions.addWidget(footer)
        root.addLayout(actions)
        self.refresh_table()
        self.external = None
        if strategy.gsas:
            from .gsas_controls import EngineDialog

            # Reuse the engine's live widgets and validation. Installation paths
            # remain local to Settings and are never written into a strategy.
            self.external = EngineDialog(strategy.gsas, self)
            self.external.tabs.removeTab(0)
            self.external.tabs.setCurrentIndex(0)
            tabs.insertTab(0, self.external.tabs, self.external.backend)
            tabs.setCurrentIndex(0)
            tabs.setTabVisible(tabs.indexOf(stage_page), False)
            tabs.setTabText(tabs.indexOf(settings_page), tr("Analysis limits"))
            tabs.setTabText(tabs.indexOf(parameter_page), tr("Initial values"))
            form.setRowVisible(self.preset, False)
            self.external_cycles = QSpinBox()
            self.external_cycles.setRange(1, max(500, sum(s.cycles for s in strategy.stages)))
            self.external_cycles.setValue(sum(s.cycles for s in strategy.stages if s.enabled))
            form.addRow(tr("Le Bail cycles"), self.external_cycles)
            for i, key in enumerate(PARAMETERS):
                self.parameters.setRowHidden(i, key not in ("a", "b", "c", "alpha", "beta", "gamma", "zero_shift", "wavelength"))
            for control in (self.grouping, self.loss, self.carry):
                settings.setRowVisible(control, False)
            quality.setRowVisible(self.converged, False)
        translate_tree(self)

    @staticmethod
    def _field(layout, label, value):
        field = QLineEdit(f"{value:g}")
        layout.addRow(label, field)
        return field

    @staticmethod
    def _pair(value):
        return ",".join(map(str, value)) if value else ""

    def change_preset(self):
        self.strategy = apply_preset(self.strategy, str(self.preset.currentData()))
        self.refresh_table()

    def refresh_table(self):
        self.parameters.setRowCount(len(PARAMETERS))
        for i, name in enumerate(PARAMETERS):
            cell(self.parameters, i, 0, name, editable=False)
            value = self.strategy.values.get(name)
            cell(self.parameters, i, 1, value, numeric=True)
            initialization = choice(POLICIES, self.strategy.policies.get(
                name, POLICIES[1] if name in PARAMETERS[:-3] else POLICIES[0]))
            fit_combo_contents(initialization, 4)
            self.parameters.setCellWidget(i, 2, initialization)
            self.parameters.setRowHeight(i, max(self.parameters.rowHeight(i), initialization.sizeHint().height() + 2))
            lower, upper = self.strategy.bounds.get(name, (None, None))
            cell(self.parameters, i, 3, lower, numeric=True)
            cell(self.parameters, i, 4, upper, numeric=True)
        self.render_stages()

    def update_stage_header(self, item):
        if item.column() == 0 and item.row() + 1 < self.matrix.columnCount():
            header = self.matrix.horizontalHeaderItem(item.row() + 1)
            if header is not None:
                header.setText(item.text())
                header.setToolTip(item.text())

    def render_stages(self):
        self.stage_settings.setRowCount(len(self.strategy.stages))
        self.matrix.setRowCount(len(PARAMETERS))
        self.matrix.setColumnCount(len(self.strategy.stages) + 1)
        self.matrix.setHorizontalHeaderLabels([tr("Parameter"), *(stage.name for stage in self.strategy.stages)])
        for i, name in enumerate(PARAMETERS):
            cell(self.matrix, i, 0, name, editable=False)
        for i, stage in enumerate(self.strategy.stages):
            flag = cell(self.stage_settings, i, 0, stage.name)
            flag.setCheckState(Qt.CheckState.Checked if stage.enabled else Qt.CheckState.Unchecked)
            for j, value in enumerate((stage.cycles, stage.max_evaluations, stage.tolerance), 1):
                cell(self.stage_settings, i, j, value, numeric=True)
            for j, name in enumerate(PARAMETERS):
                flag = cell(self.matrix, j, i + 1, "", editable=False)
                flag.setCheckState(Qt.CheckState.Checked if name in stage.refine else Qt.CheckState.Unchecked)

    def read_stages(self):
        stages = []
        for i in range(self.stage_settings.rowCount()):
            name = self.stage_settings.item(i, 0)
            if name is None:
                continue
            flags = [self.matrix.item(j, i + 1) for j in range(len(PARAMETERS))]
            refined = tuple(key for key, flag in zip(PARAMETERS, flags, strict=True)
                            if flag is not None and flag.checkState() == Qt.CheckState.Checked)
            stages.append(Stage(name.text(), refined, int(text(self.stage_settings, i, 1)),
                                int(text(self.stage_settings, i, 2)), float(text(self.stage_settings, i, 3)),
                                name.checkState() == Qt.CheckState.Checked))
        if any(stage.cycles < 1 or stage.max_evaluations < 1 or not math.isfinite(stage.tolerance) or stage.tolerance <= 0 for stage in stages):
            raise ValueError("Refinement limits must be positive.")
        return stages

    def update_stages(self, action):
        i = self.stage_settings.currentRow()
        try:
            stages = self.read_stages()
            if action == "add":
                stages.append(Stage(tr("New stage")))
                i = len(stages) - 1
            elif 0 <= i < len(stages):
                if action == "duplicate":
                    stages.insert(i + 1, replace(stages[i]))
                    i += 1
                elif action == "remove":
                    stages.pop(i)
                else:
                    j = i + (-1 if action == "up" else 1)
                    if 0 <= j < len(stages):
                        stages[i], stages[j] = stages[j], stages[i]
                        i = j
            self.strategy.stages = stages
            self.render_stages()
            self.stage_settings.selectRow(i)
        except ValueError as exc:
            self.status.setText(str(exc))

    def read(self) -> Strategy:
        # Preserve secondary-phase parameters not represented by the native table.
        values = {k: v for k, v in self.strategy.values.items() if k not in PARAMETERS}
        policies = {k: v for k, v in self.strategy.policies.items() if k not in PARAMETERS}
        bounds = {k: v for k, v in self.strategy.bounds.items() if k not in PARAMETERS}
        for i, name in enumerate(PARAMETERS):
            value = text(self.parameters, i, 1)
            if value:
                values[name] = float(value)
                if not math.isfinite(values[name]):
                    raise ValueError("Reference values must be finite.")
            selector = self.parameters.cellWidget(i, 2)
            if isinstance(selector, QComboBox):
                policies[name] = str(selector.currentData())
            lo, hi = text(self.parameters, i, 3), text(self.parameters, i, 4)
            if lo or hi:
                bound = parse_range(lo + "," + hi)
                if bound is not None:
                    bounds[name] = bound
        stages = self.read_stages() if self.external is None else list(self.strategy.stages)
        if not any(stage.enabled for stage in stages):
            raise ValueError("Enable at least one refinement stage.")
        ranges = tuple(pair for part in self.excluded.text().split(";") if (pair := parse_range(part)) is not None)
        numbers: dict[str, Any] = {}
        for field, key in ((self.smoothness, "smoothness"), (self.ratio, "background_ratio"),
                           (self.grouping, "peak_grouping"), (self.rwp, "max_rwp"), (self.jump, "max_cell_change")):
            value = float(field.text())
            if not math.isfinite(value) or value <= 0 or (key == "background_ratio" and value >= 1):
                raise ValueError("Background, grouping and quality limits must be valid positive numbers.")
            numbers[key] = value
        engine = self.strategy.gsas
        if self.external is not None:
            if not self.external.collect():
                raise ValueError(tr("Check the engine parameters."))
            engine = self.external.options
            if self.external_cycles.value() != sum(s.cycles for s in stages if s.enabled):
                # Only the sum is consumed by external engines. Preserve every
                # active native stage whenever the new cycle budget permits it.
                remaining = self.external_cycles.value()
                active = [i for i, stage in enumerate(stages) if stage.enabled]
                for pos, index in enumerate(active):
                    stage = stages[index]
                    later = len(active) - pos - 1
                    cycles = min(stage.cycles, max(1, remaining - later)) if later else remaining
                    stages[index] = replace(stage, cycles=max(1, cycles), enabled=remaining > 0)
                    remaining = max(0, remaining - cycles)
        return replace(self.strategy, gsas=engine, values=values, policies=policies, bounds=bounds, stages=stages,
                       fit_range=self.fit_range.fitted_range(), excluded=ranges, background=str(self.background.currentData()),
                       background_iterations=self.iterations.value(), weighting=str(self.weighting.currentData()),
                       loss=str(self.loss.currentData()), carry_intensities=self.carry.isChecked(),
                       require_converged=self.converged.isChecked(), failure=str(self.failure.currentData()), **numbers)

    def copy(self):
        try:
            QApplication.clipboard().setText(json.dumps(asdict(self.read()), indent=2))
        except ValueError as exc:
            self.status.setText(str(exc))

    def save(self):
        try:
            self.strategy = self.read()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.accept()
