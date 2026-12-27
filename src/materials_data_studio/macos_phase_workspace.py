"""Expose the shared XRD phase workflow through the native workspace protocol."""

from __future__ import annotations

import math
from pathlib import Path
from threading import Event
from typing import Any

from materials_data_studio.core.logging_config import user_data_directory
from materials_data_studio.macos_analysis import Diffraction
from materials_data_studio.macos_fields import Choice, Scalar, Task, Text
from materials_data_studio.modules.xrd.mp_database import NOTICES as MP_NOTICES
from materials_data_studio.modules.xrd.mp_database import MPDatabaseManager
from materials_data_studio.modules.xrd.phase_models import Candidate
from materials_data_studio.modules.xrd.phase_overlays import phase_key
from materials_data_studio.modules.xrd.phase_reference import ReferenceSearchEngine
from materials_data_studio.modules.xrd.phase_search import PhaseSearchService
from materials_data_studio.modules.xrd.phase_store import PhaseStore
from materials_data_studio.modules.xrd.qualx_database import (
    DATABASE_NOTICES,
    RECORD_URL,
    ReferenceDatabaseManager,
)
from materials_data_studio.modules.xrd.search_options import SearchOptions
from materials_data_studio.modules.xrd.search_workflow import SearchWorkflow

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


def choices(box: Choice) -> list[dict[str, str]]:
    return [{"id": str(index), "name": box.itemText(index)} for index in range(box.count())]


class PhaseSettings(SearchOptions):
    def __init__(self):
        self.fields = {key: Text() for key in FILTERS}
        self.crystal_system = Choice(['', 'triclinic', 'monoclinic', 'orthorhombic', 'tetragonal', 'trigonal', 'hexagonal', 'cubic'])
        self.mp_scale = Scalar(1.0, 0.0, 3.0, 2)
        self.radiation = Choice(['Cu Kα1/2', 'Cu Kα1', 'Cu Kα average', 'Mo Kα1', 'Co Kα1', 'Fe Kα1', 'Cr Kα1', 'Ag Kα1', 'Custom'])
        self.source = Choice(['COD + MP + User CIF', 'COD', 'MP', 'User CIF'])
        self.numeric = {
            "volume_min": Scalar(0.0, 0.0, 10000000.0, 2),
            "volume_max": Scalar(0.0, 0.0, 10000000.0, 2),
            "wavelength": Scalar(1.540598, 0.05, 5.0, 6),
            "lower": Scalar(1.0, 0.01, 179.9, 3),
            "upper": Scalar(90.0, 0.02, 179.99, 3),
            "tolerance": Scalar(0.15, 0.001, 1.0, 3),
            "resolution": Scalar(0.08, 0.0, 0.5, 3),
            "zero_shift": Scalar(0.0, -0.5, 0.5, 3),
            "prominence": Scalar(0.02, 0.0001, 1.0, 4),
            "smoothing_sigma": Scalar(0.02, 0.0, 1.0, 3),
            "noise_sigma": Scalar(0.0, 0.0, 1000000000000.0, 4),
            "snr": Scalar(5.0, 1.0, 100.0, 1),
            "min_fwhm": Scalar(0.04, 0.001, 10.0, 3),
            "max_fwhm": Scalar(1.5, 0.002, 10.0, 3),
            "peak_sigma": Scalar(0.0, 0.0, 3.0, 4),
            "background_smoothness": Scalar(1000000.0, 1.0, 1000000000000.0, 0),
            "alpha2_ratio": Scalar(0.5, 0.0, 1.0, 3),
            "min_score": Scalar(50.0, 0.0, 100.0, 1),
            "candidate_limit": Scalar(1000.0, 50.0, 5000.0, 0),
            "result_limit": Scalar(100.0, 1.0, 500.0, 0),
        }


class PhaseAnalysis(SearchWorkflow):
    def __init__(self, xrd: Diffraction, selected: str | None):
        self.xrd, self.state, self.refresh_callback = xrd, xrd.state, xrd.refresh
        self.service = PhaseSearchService(PhaseStore(user_data_directory() / "phase_search"))
        self.engine = ReferenceSearchEngine(self.service)
        self.reference_manager = ReferenceDatabaseManager(self.service.store)
        self.form = PhaseSettings()
        self.status, self.details = Text(), Text()
        self.job: Task | None = None
        self._theme = "light"
        self.plot = None
        self._preview_cache = None
        self.preview_pending = True
        self.dataset_combo = Choice([(d.display_name, d.dataset_id) for d in xrd.dataset_list.datasets()
                                     if not d.metadata.get("is_simulated_phase") and not d.metadata.get("phase_annotation")])
        if not self.dataset_combo.count():
            raise ValueError("Import a measured XRD pattern before opening phase search.")
        self._step1_ready = False
        self.row = -1
        self.refresh_library()
        self.search_cache = dict(xrd.search_settings.get("other_searches", {}))
        self.restore(xrd.search_settings)
        index = self.dataset_combo.findData(selected)
        if index >= 0 and index != self.dataset_combo.currentIndex():
            self.choose_dataset(index)

    def choose_dataset(self, index: int):
        previous = self.dataset_combo.currentData()
        if previous == self.dataset_combo.itemData(index):
            return
        if previous:
            self.search_cache[previous] = self.serialize_state()
        self.dataset_combo.setCurrentIndex(index)
        self._step1_ready = False
        self._preview_cache = None
        saved = self.search_cache.pop(self.dataset_combo.currentData(), {})
        if saved and saved.get("source_hash") != self.dataset().source_hash:
            saved = {}
            self.status.setText("Measurement changed. Repeat the phase search.")
        self.restore(saved)

    def _translate(self, text):
        return text

    def _report_error(self, title, message):
        raise ValueError(message)

    def _show_peaks(self, peaks):
        self.queue_preview()

    def _show_observations(self):
        self._step1_ready = any(p.get("included", True) for p in self.peaks)

    def _saved_fit(self):
        return self.xrd.peak_fitting_state()

    def refresh_library(self):
        self.library = self.service.store.library()

    def refilter(self):
        minimum = self.form.numeric["min_score"].value()
        self.display_candidates = [Candidate(**r["candidate"]) for r in self.results
                                   if r["match"]["score"] >= minimum and r["match"]["assignments"]]
        self.row = 0 if self.display_candidates else -1
        if not self.selected_results() and (result := self.selected_result()):
            self._checked_phases.add(phase_key(result))
        self.queue_preview()

    def selected_result(self):
        return self._result_for_row(self.row)

    def selected_candidate(self):
        return self.display_candidates[self.row] if 0 <= self.row < len(self.display_candidates) else None

    def _begin_preview(self):
        self.preview_pending = False

    def _set_preview(self, spec):
        self.plot = spec

    def queue_preview(self):
        self.preview_pending = True

    def changed(self):
        self.state.modified = True
        self.queue_preview()

    def _buttons(self, signature=None):
        self.can_adopt = self._step1_ready and self.current_results(signature) and bool(self.selected_results())

    @property
    def _busy(self):
        return self.job is not None

    def _report_progress(self, value):
        self.status.setText(str(value))

    def _job(self, title, work, accept, *, dataset=None):
        self.status.setText(title)
        stop = Event()
        self.job = Task(lambda: work(stop), accept, cancelled=stop, on_error=self.status.setText)

    def cancel(self):
        if self.job:
            self.job.cancelled.set()
            self.status.setText("Stopped by user")


class PhaseWorkspace:
    def save(self) -> None:
        self.window.xrd.search_settings = {**self.window.serialize_state(), "other_searches": dict(self.window.search_cache)}

    def __init__(self, widget: Diffraction, dataset_id: str | None) -> None:
        self.window = PhaseAnalysis(widget, dataset_id)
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
            self.window._job("Verify reference database", lambda stop: manager.verify(stop, self.window._report_progress),
                             lambda _: self.window.status.setText("Reference database verified."))
            return
        if operation != "register":
            raise ValueError("Unknown reference database operation.")
        path = Path(request["path"])
        if path.suffix.lower() == ".zip":
            register = self.mp.import_archive if source == "mp" else cod.import_zip
        else:
            register = manager.register
        self.window._job("Register reference database", lambda stop: register(path, stop, self.window._report_progress),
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
            if self.inputs[key].value() != value:
                self.inputs[key].setValue(value)
                if key == "wavelength":
                    self.window.form._wavelength(value)
                if key == "min_score":
                    self.window.refilter()
                self.window.changed()
        for field, value in text:
            if field.text() != value:
                field.setText(value)
                self.window.changed()

    def act(self, action: str, request: dict[str, Any]) -> None:
        window = self.window
        if action == "poll":
            if window.job:
                window.job.poll()
                if window.job.delivered:
                    window.job = None
            return
        if action == "stop":
            window.cancel()
            return
        if window._busy:
            raise ValueError("Wait for the phase calculation or stop it before editing.")

        if action == "scale":
            factor = float(request["factor"])
            if not math.isfinite(factor) or factor <= 0:
                raise ValueError("Choose a positive stick height.")
            window.stick_scale = min(1000., max(.001, window.stick_scale * factor))
            window.changed()
        elif action == "dataset":
            index = window.dataset_combo.findData(request["value"])
            if index < 0:
                raise ValueError("The experimental dataset is no longer available.")
            window.choose_dataset(index)
        elif action == "choice":
            box = self.choices[request["key"]]
            index = int(request["value"])
            if not 0 <= index < box.count():
                raise ValueError("The chosen setting is no longer available.")
            self.set_fields(request)
            box.setCurrentIndex(index)
            if request["key"] == "radiation":
                window.form._radiation(box.currentText())
            window.changed()
        elif action in {"peak", "candidate"}:
            row = int(request["row"])
            if action == "peak" and 0 <= row < len(window.peaks):
                window.peaks[row]["included"] = bool(request["included"])
            elif action == "candidate" and (result := window._result_for_row(row)):
                window.row = row
                operation = window._checked_phases.add if request["included"] else window._checked_phases.discard
                operation(phase_key(result))
            else:
                raise ValueError("The selected result is no longer available.")
            window.changed()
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
        if window.preview_pending:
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
            "canSearch": not window._busy and window._step1_ready and any(p.get("included", True) for p in window.peaks), "canAdopt": not window._busy and window.can_adopt,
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
            "canViewCif": not window._busy and window.selected_result() is not None, "cifText": self.cif_text, "sourceLink": window.source_link(),
        }
