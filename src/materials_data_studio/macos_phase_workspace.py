"""Expose the shared XRD phase workflow through the native workspace protocol."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import QComboBox

from materials_data_studio.modules.xrd.mp_database import NOTICES as MP_NOTICES
from materials_data_studio.modules.xrd.mp_database import MPDatabaseManager
from materials_data_studio.modules.xrd.phase_overlays import phase_key
from materials_data_studio.modules.xrd.qualx_database import DATABASE_NOTICES, RECORD_URL
from materials_data_studio.modules.xrd.widget import XrdWidget

OBSERVATION = {
    "wavelength": "Wavelength (Å)", "lower": "2θ minimum (deg)", "upper": "2θ maximum (deg)",
    "prominence": "Detection prominence", "snr": "Minimum signal / noise",
}
DETECTION = {
    "smoothing_sigma": "Smoothing σ (deg)", "noise_sigma": "Noise σ (0 = estimate)",
    "min_fwhm": "Minimum FWHM (deg)", "max_fwhm": "Maximum FWHM (deg)",
    "peak_sigma": "Peak σ (deg; 0 = fitted)", "background_smoothness": "Background smoothness",
    "alpha2_ratio": "Doublet intensity ratio",
}
FILTERS = {
    "required": "Required elements", "allowed": "Allowed elements", "excluded": "Excluded elements",
    "formula": "Formula", "cod_ids": "COD IDs", "space_group": "Space group",
}
SEARCH = {
    "volume_min": "Minimum volume (Å³)", "volume_max": "Maximum volume (Å³)",
    "tolerance": "Peak tolerance (deg)", "resolution": "Reflection grouping (deg)",
    "zero_shift": "Fixed zero shift (deg)", "min_score": "Minimum match score",
    "candidate_limit": "Candidate limit", "result_limit": "Result limit", "mp_scale": "MP lattice range (±%)",
}


def choices(box: QComboBox) -> list[dict[str, str]]:
    return [{"id": str(index), "name": box.itemText(index)} for index in range(box.count())]


class PhaseWorkspace:
    def __init__(self, widget: XrdWidget, dataset_id: str | None) -> None:
        self.window = widget.phase_search_window(show_progress=False, selected_dataset_id=dataset_id)
        if not self.window.dataset_combo.count():
            raise ValueError("Import a measured XRD pattern before opening phase search.")
        self.window.begin_workflow()
        self.window.queue_preview()
        self.inputs = {**self.window.form.numeric, "mp_scale": self.window.form.mp_scale}
        self.choices = {name: getattr(self.window.form, name) for name in ("radiation", "source", "crystal_system")}
        self.pending_checkpoint = False
        self.mp = MPDatabaseManager(self.window.service.store)
        self.cif_text: str | None = None

    def database_action(self, request: dict[str, Any]) -> None:
        source = request["source"]
        cod = self.window.reference_manager
        if source not in {"cod", "mp"}:
            raise ValueError("Unknown reference database.")
        manager = self.mp if source == "mp" else cod
        operation = request["operation"]
        if operation == "remove":
            if request.get("confirmed") is not True:
                raise ValueError("Confirm removing the reference database registration.")
            manager.remove()
            self.window.status.setText("Reference database registration removed.")
            return
        if operation == "verify":
            self.window._job("Verify reference database", lambda stop: manager.verify(stop, self.window.progress.emit),
                             lambda _: self.window.status.setText("Reference database verified."))
            return
        if operation != "register":
            raise ValueError("Unknown reference database operation.")
        path = Path(request["path"])
        if path.suffix.lower() == ".zip":
            register = self.mp.import_archive if source == "mp" else cod.import_zip
        else:
            register = manager.register
        self.window._job("Register reference database", lambda stop: register(path, stop, self.window.progress.emit),
                         lambda _: self.window.status.setText("Reference database ready."))

    def capture_cif(self, result: dict[str, Any]) -> None:
        self.cif_text = result["cif"]

    def fields(self, labels: dict[str, str]) -> list[dict[str, Any]]:
        values: list[dict[str, Any]] = []
        for key, label in labels.items():
            field = self.inputs.get(key)
            values.append({"id": key, "label": label, "value": field.value() if field is not None else None,
                           "text": self.window.form.fields[key].text() if field is None else None})
        return values

    def set_fields(self, request: dict[str, Any]) -> None:
        numeric = {key: float(value) for key, value in request.get("numeric", {}).items()}
        text = [(self.window.form.fields[key], str(value)) for key, value in request.get("text", {}).items()]
        for key, value in numeric.items():
            field = self.inputs[key]
            if not math.isfinite(value) or not field.minimum() <= value <= field.maximum():
                label = (OBSERVATION | DETECTION | SEARCH)[key]
                raise ValueError(f"{label}: enter a value between {field.minimum():g} and {field.maximum():g}.")
        for key, value in numeric.items():
            self.inputs[key].setValue(value)
        for field, value in text:
            if field.text() != value:
                field.setText(value)
                self.window.changed()

    def act(self, action: str, request: dict[str, Any]) -> None:
        window = self.window
        if action == "poll":
            return
        if action == "stop":
            window.cancel()
            return
        if window._busy:
            raise ValueError("Wait for the phase calculation or stop it before editing.")

        if action == "dataset":
            index = window.dataset_combo.findData(request["value"])
            if index < 0:
                raise ValueError("The experimental dataset is no longer available.")
            window.dataset_combo.setCurrentIndex(index)
        elif action == "choice":
            box = self.choices[request["key"]]
            index = int(request["value"])
            if not 0 <= index < box.count():
                raise ValueError("The chosen setting is no longer available.")
            self.set_fields(request)
            box.setCurrentIndex(index)
        elif action in {"peak", "candidate"}:
            table = window.peak_table if action == "peak" else window.candidate_table
            row = int(request["row"])
            item = table.item(row, 0)
            if item is None:
                raise ValueError("The selected result is no longer available.")
            table.setCurrentCell(row, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            item.setCheckState(Qt.CheckState.Checked if request["included"] else Qt.CheckState.Unchecked)
            self.cif_text = None
        elif action == "register":
            window.register([Path(name) for name in request["paths"]])
        elif action == "remove":
            window.service.store.remove({request["id"]})
            window.refresh_library()
        elif action == "database":
            self.database_action(request)
        elif action == "view_cif":
            self.cif_text = None
            window.view_cif(present=self.capture_cif)
        elif action == "save_cif" and self.cif_text is not None:
            Path(request["path"]).write_text(self.cif_text, encoding="utf-8")
        elif action == "close_cif":
            self.cif_text = None
        else:
            handlers = {
                "detect": window.detect, "use_fit": window.use_fitted, "search": window.search,
                "recalculate": window.calculate, "range": window.use_measured_range,
                "overlay": window.add_overlay, "markers": lambda: window.add_annotations("matched"),
                "ticks": lambda: window.add_annotations("ticks"), "apply": lambda: None,
            }
            if action not in handlers:
                raise ValueError("Unknown phase search action.")
            self.set_fields(request)
            handlers[action]()
        self.pending_checkpoint = True

    def snapshot(self) -> dict[str, Any]:
        window = self.window
        if window._preview_timer.isActive():
            window.preview()
        candidates = []
        for index, candidate in enumerate(window.display_candidates):
            result = window._result_for_row(index)
            if result is not None:
                match = result["match"]
                candidates.append({"id": phase_key(result), "row": index, "name": candidate.formula,
                                   "source": candidate.source, "spaceGroup": candidate.space_group,
                                   "score": match["score"], "included": phase_key(result) in window._checked_phases,
                                   "matches": len(match["assignments"])})
        database_details = []
        for name, manager in (("cod", window.reference_manager), ("mp", self.mp)):
            info = manager.configuration()
            database_details.append({"id": name, "path": info.get("path"), "snapshot": info.get("snapshot"),
                                     "count": info.get("phase_count"), "license": info.get("license")})
        return {
            "busy": window._busy, "status": window.status.text(), "details": window.details.toPlainText(),
            "canSearch": window.search_button.isEnabled(), "canAdopt": window.add_button.isEnabled(),
            "canRecalculate": bool(window.results), "selectedDataset": window.dataset_combo.currentData(),
            "datasets": [{"id": window.dataset_combo.itemData(i), "name": window.dataset_combo.itemText(i)}
                         for i in range(window.dataset_combo.count())],
            "choices": {name: {"items": choices(box), "selected": str(box.currentIndex())}
                        for name, box in self.choices.items()},
            "observation": self.fields(OBSERVATION), "detection": self.fields(DETECTION),
            "filters": self.fields(FILTERS), "search": self.fields(SEARCH),
            "peaks": [{**peak, "id": i, "included": peak.get("included", True)} for i, peak in enumerate(window.peaks)],
            "candidates": candidates,
            "library": [{"id": c.identity, "name": Path(c.filename).name, "detail": c.space_group} for c in window.library],
            "databases": database_details, "codDownload": RECORD_URL, "databaseNotices": DATABASE_NOTICES + "\n\n" + MP_NOTICES,
            "canViewCif": window.cif_button.isEnabled(), "cifText": self.cif_text, "sourceLink": window.source_link(),
        }
