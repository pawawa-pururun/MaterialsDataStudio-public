"""Geometry-only models shared by the three Le Bail engines."""

import math
from dataclasses import astuple, replace
from uuid import uuid4

import numpy as np

from materials_data_studio.core.models import Dataset, ModuleType

from .cif_backend import UnitCell, extract_cell, extract_cif_symmetry
from .peak_fitting.configuration import initial_parameters, phase_document
from .peak_fitting.models import PeakReflection

AXES = ("a", "b", "c", "alpha", "beta", "gamma")


def geometry(name, group, values, identifier="") -> dict:
    import gemmi

    sg = gemmi.find_spacegroup_by_name(group)
    if not sg and group.isdigit() and 1 <= int(group) <= 230:
        sg = gemmi.find_spacegroup_by_number(int(group))
    if not sg:
        raise ValueError("Unknown space group")
    cell = gemmi.UnitCell(*values)
    if (
        not name.strip()
        or not all(map(math.isfinite, values))
        or min(values) <= 0
        or max(values[3:]) >= 180
        or not cell.volume > 0
        or not cell.is_compatible_with_spacegroup(sg)
    ):
        raise ValueError("Check the phase name, cell and symmetry.")
    return dict(
        name=name,
        group=sg.xhm(),
        cell=list(values),
        id=identifier or uuid4().hex,
        system=sg.crystal_system_str(),
    )


def from_dataset(phase):
    doc = phase_document(phase)
    return geometry(
        phase.display_name,
        extract_cif_symmetry(doc).name,
        astuple(extract_cell(doc)),
        phase.dataset_id,
    )


def model_dataset(model):
    m = geometry(model["name"], model["group"], model["cell"], model["id"])
    tags = [
        "_cell_" + ("length_" if i < 3 else "angle_") + key + " " + str(value)
        for i, (key, value) in enumerate(zip(AXES, m["cell"], strict=True))
    ]
    text = "data_model\n_space_group_name_H-M_alt '" + m["group"] + "'\n" + "\n".join(tags) + "\n"
    return Dataset(
        m["name"],
        ModuleType.XRD,
        {},
        dataset_id=m["id"],
        metadata={"edited_cif": text, "geometry_only": True, "is_simulated_phase": True},
    )


def reflections(models, wavelength, maximum):
    import gemmi

    result = []
    limit = wavelength / (2 * math.sin(math.radians(min(maximum + 4, 179.9) / 2)))
    for model in models:
        sg = gemmi.SpaceGroup(model["group"])
        cell = gemmi.UnitCell(*model["cell"])
        if not limit > 0 or cell.volume / limit**3 > 150000:
            raise ValueError("Check cell size, wavelength and fit range.")
        hkls = gemmi.make_miller_array(cell, sg, limit, unique=True)
        for hkl, d in zip(hkls, cell.calculate_d_array(hkls), strict=True):
            h = (int(hkl[0]), int(hkl[1]), int(hkl[2]))
            result.append(
                PeakReflection(
                    model["id"],
                    model["name"],
                    h,
                    (h,),
                    math.degrees(2 * math.asin(wavelength / (2 * d))),
                    float(d),
                    1.0,
                )
            )
    return tuple(result)


def extra_parameters(models):
    out = {}
    for i, m in enumerate(models[1:], 2):
        ds = model_dataset(m)
        params = initial_parameters(
            ds, UnitCell(*m["cell"]), extract_cif_symmetry(phase_document(ds)), 1.0, np.ones(1)
        )
        for key, p in params.items():
            if key in AXES:
                name = f"P{i}.{key}"
                out[name] = replace(p, name=name)
    return out


def current_models(config, values):
    from .peak_fitting.optimizer import constrained_fit_cell

    models: list[dict] = config.models or [
        dict(
            name=config.phase_name,
            id=config.phase_id,
            group=config.space_group,
            system=config.crystal_system,
            cell=astuple(config.initial_cell),
        )
    ]
    out = []
    for i, m in enumerate(models, 1):
        prefix = f"P{i}." if i > 1 else ""
        params = {key: values[prefix + key] for key in AXES if prefix + key in values}
        cell = constrained_fit_cell(UnitCell(*m["cell"]), params, m["system"])
        out.append(dict(m, cell=list(astuple(cell))))
    return out


def edit_phases(parent, models, available, current):
    from PySide6.QtWidgets import (
        QComboBox,
        QDialog,
        QDialogButtonBox,
        QHBoxLayout,
        QLabel,
        QMessageBox,
        QPushButton,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
    )

    from materials_data_studio.ui.localization import tr

    dialog = QDialog(parent)
    from PySide6.QtCore import Qt
    dialog.setWindowTitle(tr("Le Bail phases"))
    dialog.resize(840, 380)
    layout = QVBoxLayout(dialog)
    layout.addWidget(
        QLabel(
            tr(
                "Enter a space group and starting cell, or copy geometry from a CIF. Lengths in Å, angles in degrees."
            )
        )
    )
    table = QTableWidget(0, 8)
    table.setHorizontalHeaderLabels([tr("Phase"), tr("Space group"), "a", "b", "c", "α", "β", "γ"])
    layout.addWidget(table)

    def add(model=None):
        row = table.rowCount()
        table.insertRow(row)
        for j, value in enumerate(
            [model["name"], model["group"], *model["cell"]]
            if model
            else [f"P{row + 1}", "", "", "", "", "90", "90", "90"]
        ):
            table.setItem(row, j, QTableWidgetItem(str(value)))
        if model and model in models and (name_item := table.item(row, 0)):
            name_item.setData(Qt.ItemDataRole.UserRole, model["id"])
        table.setCurrentCell(row, 1)

    for m in models:
        add(m)
    phase_list = getattr(parent, "phase_list", None)
    selected = phase_list.currentRow() if phase_list is not None else -1
    if 0 <= selected < table.rowCount():
        table.setCurrentCell(selected, 0)
    if not models and current:
        try:
            add(from_dataset(current))
        except (ValueError, RuntimeError) as exc:
            QMessageBox.warning(parent, tr("Le Bail phases"), str(exc))
    bar = QHBoxLayout()
    layout.addLayout(bar)
    choices = QComboBox()
    for ds in available:
        choices.addItem(ds.display_name)
    bar.addWidget(choices)
    for label, fn in [
        ("Add CIF", lambda: add(from_dataset(available[choices.currentIndex()]))),
        ("Add phase", add),
        ("Remove", lambda: table.removeRow(table.currentRow())),
    ]:
        button = QPushButton(tr(label))
        button.setEnabled(label != "Add CIF" or bool(available))

        def invoke(checked=False, fn=fn):
            try:
                fn()
            except (ValueError, RuntimeError) as exc:
                QMessageBox.warning(dialog, tr("Le Bail phases"), str(exc))

        button.clicked.connect(invoke)
        bar.addWidget(button)
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    layout.addWidget(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    while dialog.exec():
        try:
            output = []
            for row in range(table.rowCount()):
                name, group, *values = [
                    (table.item(row, j) or QTableWidgetItem()).text().strip() for j in range(8)
                ]
                key = table.item(row, 0)
                identifier = key.data(Qt.ItemDataRole.UserRole) if key else ""
                output.append(geometry(name, group, list(map(float, values)), identifier))
            return output
        except (ValueError, RuntimeError) as exc:
            QMessageBox.warning(parent, tr("Le Bail phases"), str(exc))
    return None
