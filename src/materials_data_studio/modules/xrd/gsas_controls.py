"""Shared GSAS-II settings for single-pattern and sequential Le Bail."""

from __future__ import annotations

import json
from copy import deepcopy
from math import isfinite

from PySide6.QtCore import QSettings, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.workers import Worker
from materials_data_studio.ui.localization import tr

from .gsas import CELL, DEFAULTS, defaults, expanded_flags, local_paths, probe


class EngineSelector(QWidget):
    changed = Signal()

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.engine = QComboBox()
        self.engine.addItems(["MDS", "GSAS-II", "FullProf"])
        self.settings = QPushButton(tr("GSAS-II settings…"))
        self.settings.clicked.connect(self.configure)
        self.settings.hide()
        layout.addWidget(self.engine)
        layout.addWidget(self.settings)
        self.options = defaults()
        self.engine.currentIndexChanged.connect(self.switch)

    def switch(self, index):
        self.options = defaults()
        if index == 2:
            self.options["backend"] = "FullProf"
        self.settings.setText(tr("FullProf settings…" if index == 2 else "GSAS-II settings…"))
        self.settings.setVisible(bool(index))
        self.changed.emit()

    def value(self):
        return deepcopy(self.options) if self.engine.currentIndex() else {}

    def restore(self, options):
        index = 2 if options and options.get("backend") == "FullProf" else int(bool(options))
        previous = self.engine.blockSignals(True)
        self.engine.setCurrentIndex(index)
        self.switch(index)
        self.engine.blockSignals(previous)
        self.options = deepcopy(options or defaults())

    def configure(self):
        dialog = EngineDialog(self.options, self)
        if dialog.exec():
            self.options = dialog.options
            self.changed.emit()


class EngineDialog(QDialog):
    def __init__(self, options, parent):
        super().__init__(parent)
        self.options = deepcopy(options)
        self.backend = options.get("backend", "GSAS-II")
        self.fp = self.backend == "FullProf"
        self.storage = QSettings("MaterialsDataStudio", self.backend if self.fp else "GSASII")
        self.setWindowTitle(tr("FullProf settings…" if self.fp else "GSAS-II settings…"))
        self.resize(610, 720)
        layout = QVBoxLayout(self)
        presets = QHBoxLayout()
        self.preset = QComboBox()
        self.presets = json.loads(str(self.storage.value("presets", "{}")))
        self.preset.addItems(sorted(self.presets))
        presets.addWidget(self.preset, 1)
        for label, fn in [
            ("Load", self.load_preset),
            ("Save as…", self.save_preset),
            ("Overwrite", self.overwrite),
            ("Delete", self.delete_preset),
        ]:
            button = QPushButton(tr(label))
            button.clicked.connect(fn)
            presets.addWidget(button)
        layout.addLayout(presets)
        self.tabs = QTabWidget()
        self.tabs.setProperty("sidebarPanel", True)
        layout.addWidget(self.tabs)
        paths = self.page("Connection")
        self.paths = []
        for label, value in zip(
            ("Installation folder", "Python environment", "GSASII package parent"),
            [str(self.storage.value("installation", "")), "", ""] if self.fp else local_paths(),
            strict=True,
        ):
            if len(self.paths) == 1:
                self.advanced = QCheckBox(tr("Advanced settings"))
                paths.addRow(self.advanced)
            field = QLineEdit(value)
            row = QHBoxLayout()
            row.addWidget(field)
            browse = QPushButton("…")
            browse.setAccessibleName(tr(label))
            browse.clicked.connect(lambda checked=False, entry=field: self.browse(entry))
            row.addWidget(browse)
            paths.addRow(tr(label), row)
            self.paths.append(field)

        def show_advanced(visible):
            for row_index in (2, 3):
                paths.setRowVisible(row_index, visible)

        self.advanced.toggled.connect(show_advanced)
        self.advanced.setChecked(True)
        self.advanced.setChecked(any(field.text() for field in self.paths[1:]))
        self.advanced.setVisible(not self.fp)
        self.test = QPushButton(tr("Test connection"))
        self.test.clicked.connect(self.check)
        paths.addRow(self.test)
        self.feedback = QLabel()
        self.feedback.setWordWrap(True)
        paths.addRow(self.feedback)
        self.checks = {}
        self.entries = {}
        self.choices = {}
        form = self.page("Instrument")
        note = QLabel(
            tr(
                "Le Bail extracts Fobs². Use Cell or HStrain independently. Lam applies to single wavelengths and the ratio to doublets."
            )
        )
        if self.fp:
            note.setText(tr("FullProf extracts integrated intensities. Refine Cell and HStrain separately."))
        note.setWordWrap(True)
        form.addRow(note)
        self.choice(form, "geometry", ["Debye-Scherrer", "Bragg-Brentano"])
        for key, label in zip(CELL, ("a", "b", "c", "α", "β", "γ"), strict=True):
            self.row(form, key, None, label)
        for key in ("Zero", "Lam", "I(L2)/I(L1)"):
            self.row(form, key, None)
        for key in DEFAULTS:
            self.row(form, key, [options["values"][key]], "Radius (mm)" if key == "Radius" else key)
        self.choices["geometry"].currentTextChanged.connect(self.update_geometry)
        self.update_geometry(self.choices["geometry"].currentText())
        form = self.page("Broadening")
        for key, model in (("Size", "ellipsoidal"), ("Mustrain", "generalized")):
            self.choice(form, key + " model", ["isotropic", "uniaxial", model])
            self.row(form, key, options[key], "Size (µm)" if key == "Size" else key)
            self.row(form, key + " axis", options[key + " axis"])
        for key in ("Size", "Mustrain"):
            self.choices[key + " model"].currentTextChanged.connect(
                lambda model, name=key: self.set_model(name, model)
            )
            self.entries[key + " axis"].setEnabled(options[key + " model"] == "uniaxial")
        self.row(form, "HStrain", options["HStrain"], "HStrain (Dij)")
        note = QLabel(
            tr("Comma-separated components in GSAS-II order. Leave HStrain blank for zeros.")
        )
        note.setWordWrap(True)
        if self.fp:
            note.setText(
                tr(
                    "FullProf · HStrain: D11, D22, D33, D12, D13, D23. Generalized microstrain uses 15 quartic coefficients."
                )
            )
        form.addRow(note)
        form = self.page("Background")
        self.row(form, "Background", options["Background"], "Chebyshev")
        self.row(form, "Peaks", [], tr("Background peaks"))
        self.entries["Peaks"].setText(
            "; ".join(", ".join(map(str, row)) for row in options["peaks"])
        )
        note = QLabel(
            tr("Enter position, intensity, σ², γ per peak. Separate peaks with semicolons.")
        )
        note.setWordWrap(True)
        form.addRow(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def store_presets(self):
        self.storage.setValue("presets", json.dumps(self.presets))

    def save_preset(self):
        name, ok = QInputDialog.getText(self, tr("Save as…"), tr("Preset"))
        name = name.strip()
        if ok and name and name not in self.presets and self.collect():
            self.presets[name] = self.options
            self.preset.addItem(name)
            self.preset.setCurrentText(name)
            self.store_presets()

    def overwrite(self):
        name = self.preset.currentText()
        if (
            name
            and QMessageBox.question(self, tr("Overwrite"), name + "?")
            == QMessageBox.StandardButton.Yes
            and self.collect()
        ):
            self.presets[name] = self.options
            self.store_presets()

    def delete_preset(self):
        name = self.preset.currentText()
        if (
            name
            and QMessageBox.question(self, tr("Delete"), name + "?")
            == QMessageBox.StandardButton.Yes
        ):
            self.presets.pop(name)
            self.preset.removeItem(self.preset.currentIndex())
            self.store_presets()

    def load_preset(self):
        opt = self.presets.get(self.preset.currentText())
        if not opt:
            return
        for key, choice in self.choices.items():
            choice.setCurrentText(opt[key])
        for key, check in self.checks.items():
            check.setChecked(key in expanded_flags(opt["refine"]))
        for key, field in self.entries.items():
            if key == "Peaks":
                field.setText("; ".join(", ".join(map(str, row)) for row in opt["peaks"]))
            elif key in DEFAULTS:
                field.setText(str(opt["values"][key]))
            else:
                field.setText(", ".join(map(str, opt[key])))

    def update_geometry(self, geometry):
        for key in ("Shift", "Transparency", "DisplaceX", "DisplaceY"):
            active = (geometry == "Bragg-Brentano") == (key in ("Shift", "Transparency"))
            self.entries[key].setEnabled(active)
            self.checks[key].setEnabled(active)

    def set_model(self, key, model):
        self.entries[key + " axis"].setEnabled(model == "uniaxial")
        entry = self.entries[key]
        value = entry.text().split(",")[0]
        if model == "ellipsoidal":
            entry.setText(", ".join([value] * 3 + ["0"] * 3))
        elif model == "generalized":
            entry.clear()
            entry.setPlaceholderText(tr("Automatic by symmetry"))
        elif model == "uniaxial":
            entry.setText(f"{value}, {value}")
        else:
            entry.setText(value)

    def page(self, title):
        panel = QWidget()
        panel.setProperty("sidebarPanel", True)
        form = QFormLayout(panel)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(panel)
        self.tabs.addTab(scroll, tr(title))
        return form

    def choice(self, form, key, choices):
        combo = QComboBox()
        combo.addItems(choices)
        combo.setCurrentText(self.options[key])
        self.choices[key] = combo
        form.addRow(tr(key), combo)

    def row(self, form, key, values, label=None):
        layout = QHBoxLayout()
        if values is not None:
            field = QLineEdit(", ".join(map(str, values)))
            layout.addWidget(field)
            self.entries[key] = field
        if key != "Radius" and not key.endswith(" axis"):
            check = QCheckBox(tr("Refine"))
            check.setChecked(key in expanded_flags(self.options["refine"]))
            layout.addWidget(check)
            self.checks[key] = check
        form.addRow(label or key, layout)

    def browse(self, entry):
        path = QFileDialog.getExistingDirectory(self, tr("Select folder"), entry.text())
        if path:
            entry.setText(path)

    def selected_paths(self):
        paths = [field.text().strip() for field in self.paths]
        return paths if self.advanced.isChecked() else [paths[0], "", ""]

    def check(self):
        self.test.setEnabled(False)
        self.feedback.setText(tr("Running"))
        if self.fp:
            from .fullprof import probe as fp_probe

            self.worker = Worker(fp_probe, self.selected_paths()[:1])
        else:
            self.worker = Worker(probe, self.selected_paths())
        self.worker.signals.result.connect(self.report)
        self.worker.signals.error.connect(self.report)
        QThreadPool.globalInstance().start(self.worker)

    def report(self, message, *_):
        self.feedback.setText(str(message))
        self.test.setEnabled(True)

    def collect(self):
        def numbers(text):
            values = [float(v) for v in text.split(",")] if text.strip() else []
            if not all(map(isfinite, values)):
                raise ValueError(text)
            return values

        try:
            options = defaults()
            if self.fp:
                options["backend"] = "FullProf"
            options["refine"] = [
                key for key, check in self.checks.items() if check.isEnabled() and check.isChecked()
            ]
            if set(CELL).issubset(options["refine"]):
                options["refine"] = [k for k in options["refine"] if k not in CELL] + ["Cell"]
            for key, combo in self.choices.items():
                options[key] = combo.currentText()
            for key, entry in self.entries.items():
                if key == "Peaks":
                    peaks = [numbers(row) for row in entry.text().split(";") if row.strip()]
                    if any(len(row) != 4 for row in peaks):
                        raise ValueError(key)
                    if not peaks and "Peaks" in options["refine"]:
                        raise ValueError("Peaks")
                    options["peaks"] = peaks
                    continue
                vector = numbers(entry.text())
                if key in DEFAULTS:
                    if len(vector) != 1 or (key == "Radius" and vector[0] <= 0):
                        raise ValueError(key)
                    options["values"][key] = vector[0]
                elif key.endswith(" axis"):
                    if (
                        len(vector) != 3
                        or not any(vector)
                        or not all(v.is_integer() for v in vector)
                    ):
                        raise ValueError(key)
                    options[key] = list(map(int, vector))
                elif (
                    key == "HStrain"
                    or vector
                    or (key == "Mustrain" and options["Mustrain model"] == "generalized")
                ):
                    options[key] = vector
                else:
                    raise ValueError(key)
        except ValueError as exc:
            QMessageBox.warning(self, self.backend, str(exc))
            return False
        if self.options.get("phase_seeds") and all(
            options[key] == self.options[key]
            for key in ("Size", "Mustrain", "HStrain", "Size model", "Mustrain model")
        ):
            options["phase_seeds"] = deepcopy(self.options["phase_seeds"])
        self.options = options
        return True

    def accept(self):
        if not self.collect():
            return
        if self.fp:
            self.storage.setValue("installation", self.selected_paths()[0])
        else:
            for key, value in zip(
                ("installation", "python", "source"), self.selected_paths(), strict=True
            ):
                self.storage.setValue(key, value)
        super().accept()
