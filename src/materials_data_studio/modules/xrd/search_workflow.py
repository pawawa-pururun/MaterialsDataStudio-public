"""Shared search operations for desktop and native clients."""

from __future__ import annotations

import copy
import json
import math
from contextlib import suppress
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import numpy as np

from materials_data_studio.core.exceptions import InvalidAxisConversionError
from materials_data_studio.core.models import Dataset, PlotStyle
from materials_data_studio.modules.xrd.mp_database import MaterialsProjectBackend, MPDatabaseManager
from materials_data_studio.modules.xrd.phase_detection import (
    DOUBLET,
    DetectionSettings,
    analyze_peaks,
)
from materials_data_studio.modules.xrd.phase_models import CalculationSettings, Candidate
from materials_data_studio.modules.xrd.phase_overlays import (
    above_peaks,
    annotation_dataset,
    peak_owners,
    phase_color,
    phase_key,
    phase_label,
    prepare_annotation_parent,
    reflections,
)
from materials_data_studio.modules.xrd.phase_search import (
    experimental_data,
    experimental_signature,
    overlay_dataset,
    stick_segments,
)
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec


class SearchWorkflow:
    def dataset(self: Any) -> Dataset:
        return next(d for d in self.state.datasets if d.dataset_id == self.dataset_combo.currentData())

    def _measured_range(self: Any, dataset: Dataset, wavelength: float) -> tuple[float, float]:
        x, _y = experimental_data(dataset, wavelength, subtract_background=False)
        finite = x[np.isfinite(x)]
        if not finite.size:
            raise ValueError(self._translate("No finite measured 2θ range is available."))
        return float(finite.min()), float(finite.max())

    def _editable_range(self: Any, measured: tuple[float, float]) -> tuple[float, float]:
        lower_field, upper_field = self.form.numeric["lower"], self.form.numeric["upper"]
        lower_scale, upper_scale = 10 ** lower_field.decimals(), 10 ** upper_field.decimals()
        # Round toward the inside so the spin boxes do not extend past the scan.
        lower = max(lower_field.minimum(), math.ceil(measured[0] * lower_scale - 1e-9) / lower_scale)
        upper = min(upper_field.maximum(), math.floor(measured[1] * upper_scale + 1e-9) / upper_scale)
        if lower >= upper or lower > lower_field.maximum() or upper < upper_field.minimum():
            raise ValueError(self._translate("No usable measured 2θ interval is available."))
        return lower, upper

    def use_measured_range(self: Any) -> None:
        try:
            measured = self._measured_range(self.dataset(), self.form.numeric["wavelength"].value())
            lower, upper = self._editable_range(measured)
            self.form.numeric["lower"].setValue(lower)
            self.form.numeric["upper"].setValue(upper)
        except (ValueError, StopIteration, InvalidAxisConversionError):
            pass  # Missing TOF calibration is explained when detection is requested.

    def current_results(self: Any, signature: str | None = None) -> bool:
        try:
            return bool(self.results) and self.detection_current(signature) and self.matched_peaks == self.peaks and asdict(CalculationSettings(**self.results[0]["settings"])) == asdict(self.form.settings()) and self.matched_signature == (signature if signature is not None else experimental_signature(self.dataset()))
        except (ValueError, StopIteration):
            return False

    def detection_current(self: Any, signature: str | None = None) -> bool:
        if not self.analysis:
            return True  # Imported/manual fitted peaks have no detector settings.
        settings = DetectionSettings(**self.form.detection_values(), doublet=self.form.radiation.currentText() == DOUBLET)
        return self.analysis.get("settings") == asdict(settings) and self.analysis.get("wavelength") == self.form.numeric["wavelength"].value() and self.analysis.get("signature") == (signature if signature is not None else experimental_signature(self.dataset()))

    def detect(self: Any) -> None:
        try:
            dataset = self.dataset()
            x, y = experimental_data(dataset, self.form.settings().wavelength)
            settings = DetectionSettings(**self.form.detection_values(), doublet=self.form.radiation.currentText() == DOUBLET)
            signature = experimental_signature(dataset)
            wavelength = self.form.settings().wavelength
            from materials_data_studio.core.immutable_json import prepare_revision, thaw
            def analyze(stop):
                analysis = analyze_peaks(x, y, settings, stop=stop)
                return prepare_revision({**analysis, "signature": signature, "wavelength": wavelength})
            def accept(analysis):
                self.analysis = analysis
                self._peaks_ready(thaw(analysis["peaks"]))
            self._job("Background subtraction and peak fitting", analyze, accept, dataset=dataset)
        except Exception as exc:
            self.status.setText(str(exc))

    def _peaks_ready(self: Any, peaks) -> None:
        self.peaks = peaks
        self._step1_ready = any(p.get("included", True) for p in peaks)
        self._show_peaks(peaks)
        self._show_observations()
        self.status.setText(f"{len(peaks)} fitted reflections after automatic background subtraction. Check peak selection, then go to Step 2 and Search candidates.")
        self.queue_preview()
        self.changed()

    def use_fitted(self: Any) -> None:
        try:
            saved = self._saved_fit()
            if saved.get("selected_dataset_id") != self.dataset().dataset_id:
                raise ValueError(self._translate("No saved fit for this experimental dataset. Use Detect peaks."))
            groups = (saved.get("last_result") or {}).get("groups", [])
            peaks = [{"position": float(g["fitted_two_theta_deg"]), "intensity": float(g["fitted_area"]),
                      "width": float(g["fwhm_deg"]), "included": bool(g.get("enabled", True)), "origin": "fitted"}
                     for g in groups if np.isfinite(g.get("fitted_two_theta_deg", np.nan)) and g.get("fitted_area", 0) > 0]
            if not peaks:
                raise ValueError(self._translate("No usable fitted groups. Use Detect peaks."))
            self.analysis = {}
            self._peaks_ready(peaks)
        except Exception as exc:
            self.status.setText(str(exc))

    def register(self: Any, paths: list[Path]) -> None:
        if paths:
            self._job("Register local CIF library", lambda stop: self.service.store.register(paths, stop), self._registered)

    def _registered(self: Any, outcome) -> None:
        self.refresh_library()
        self.status.setText(f"{len(outcome[0])} local CIFs registered. " + "\n".join(outcome[1]))

    def _request(self: Any):
        dataset, settings = self.dataset(), self.form.settings()
        if not self._step1_ready:
            raise ValueError("Complete Step 1 with Detect peaks or Use fitted peaks before searching.")
        if not any(p.get("included", True) for p in self.peaks):
            raise ValueError("Step 1: detect/select observed peaks before searching.")
        if not self.detection_current():
            raise ValueError("Radiation, input data or detection settings changed. Run Detect peaks again in Step 1.")
        measured = self._measured_range(dataset, settings.wavelength)
        measured_lower, measured_upper = self._editable_range(measured)
        lower, upper = max(settings.lower, measured_lower), min(settings.upper, measured_upper)
        # Accept endpoints rounded to the nearest digit by older sessions.
        lower_tolerance = .5 * 10 ** -self.form.numeric["lower"].decimals() + 1e-9
        upper_tolerance = .5 * 10 ** -self.form.numeric["upper"].decimals() + 1e-9
        if lower >= upper or settings.lower < measured[0] - lower_tolerance or settings.upper > measured[1] + upper_tolerance:
            raise ValueError(self._translate("Set the calculation range within the measured 2θ range ({lower:g}–{upper:g}°).").format(
                lower=measured_lower, upper=measured_upper))
        if (lower, upper) != (settings.lower, settings.upper):
            self.form.numeric["lower"].setValue(lower)
            self.form.numeric["upper"].setValue(upper)
            settings = self.form.settings()
        return dataset, settings

    def search(self: Any, *, materials_project=False) -> None:
        try:
            dataset, settings = self._request()
            query, source = self.form.query(), self.form.source.currentIndex()
            peaks, conditions = copy.deepcopy(self.peaks), self.form.state()
            signature = experimental_signature(dataset)
            def work(stop):
                return self.engine.search(
                    peaks, query, settings,
                    cod=not materials_project and source in {0, 1},
                    user=not materials_project and source in {0, 3},
                    mp=materials_project or source in {0, 2},
                    mp_scale_limit=conditions["mp_scale_percent"] / 100,
                    candidate_limit=int(conditions["limits"]["candidate_limit"]),
                    result_limit=int(conditions["limits"]["result_limit"]),
                    stop=stop, report=self._report_progress)
            self._job("Search, calculate and rank phases", work,
                      lambda outcome: self._ranked(outcome, peaks, conditions, signature), dataset=dataset)
        except Exception as exc:
            self.status.setText(str(exc))

    def calculate(self: Any) -> None:
        """Re-evaluate retained candidates without another metadata request."""
        if any(r.get("database") and not r.get("cif") for r in self.results):
            self.search()
            return
        try:
            dataset, settings = self._request()
            selected = copy.deepcopy(self.candidates)
            peaks, conditions = copy.deepcopy(self.peaks), self.form.state()
            signature = experimental_signature(dataset)
            snapshots = {r["candidate"]["content_hash"]: r["cif"] for r in self.results}
            def work(stop):
                results, errors = self.service.calculate(selected, peaks, settings, stop, self._report_progress, snapshots=snapshots)
                return selected, results, errors
            self._job("Recalculate retained phase matches", work,
                      lambda outcome: self._ranked(outcome, peaks, conditions, signature), dataset=dataset)
        except Exception as exc:
            self.status.setText(str(exc))

    def _ranked(self: Any, outcome, peaks, conditions, signature):
        self.candidates, self.results, errors = outcome
        self.matched_peaks, self.matched_signature, self.search_conditions = peaks, signature, conditions
        self.engine_metrics = copy.deepcopy(self.engine.last_metrics) if any(r.get("database") for r in self.results) else {}
        threshold = self.form.numeric["min_score"]
        eligible = sorted((r["match"]["score"] for r in self.results if r["match"]["assignments"] and r["match"]["score"] > 0), reverse=True)
        target = min(10, len(eligible))
        old_threshold = threshold.value()
        if target and sum(score >= old_threshold for score in eligible) < target:
            # Lower only the display cutoff; never change scores or chemical filters.
            threshold.setValue(float(np.floor(eligible[target - 1] * 10) / 10))
        self.refilter()
        adjustment = f"Minimum match score automatically relaxed: {old_threshold:g} → {threshold.value():g}. " if threshold.value() < old_threshold else ""
        self.status.setText(adjustment + f"Scored {self.engine_metrics.get('scored', len(self.results))}/{len(self.candidates)} candidates; {len(self.display_candidates)} matched above threshold. " + "\n".join(errors))
        self.changed()

    def result_color(self: Any, result) -> str:
        key = phase_key(result)
        return phase_color(next((i for i, value in enumerate(self.results) if phase_key(value) == key), 0))

    def _result_for_row(self: Any, row):
        if not 0 <= row < len(self.display_candidates):
            return None
        c = self.display_candidates[row]
        return next((result for result in self.results if result["candidate"]["source"] == c.source and result["candidate"]["identity"] == c.identity), None)

    def selected_results(self: Any) -> list[dict[str, Any]]:
        visible = {c.source + ":" + c.identity for c in self.display_candidates}
        return [result for result in self.results if phase_key(result) in self._checked_phases & visible]

    def preview(self: Any) -> None:
        self._begin_preview()
        signature = None
        try:
            dataset = self.dataset()
            signature = experimental_signature(dataset)
            wavelength = self.form.settings().wavelength
            main_background = bool(dataset.metadata.get("background_enabled") and "background" in dataset.processed_data)
            analysis_current = bool(self.analysis and self.analysis.get("signature") == signature)
            cache_key = (signature, wavelength, id(self.analysis), analysis_current)
            if self._preview_cache is None or self._preview_cache[0] != cache_key:
                x, y = experimental_data(dataset, wavelength)
                raw = experimental_data(dataset, wavelength, subtract_background=False)[1] if main_background else y
                if analysis_current:
                    y = y - np.interp(x, self.analysis["baseline_x"], self.analysis["baseline"])
                maximum = float(np.max(np.abs(y))) or 1.0
                y = y * 100 / maximum
                raw = raw * 100 / maximum if main_background or analysis_current else y
                for values in (x, y, raw):
                    values.setflags(write=False)
                self._preview_cache = (cache_key, x, y, raw)
            _, x, y, raw = self._preview_cache
            spec = PlotSpec("2θ (deg)", self._translate("Relative intensity"), [])
            if analysis_current or main_background:
                spec.curves.append(CurveSpec(x, raw, self._translate("Before automatic background"), PlotStyle(color="#aab3c2", marker="none", line_width=1.2)))
            spec.curves.append(CurveSpec(x, y, self._translate("Observed"), PlotStyle(color="#e2e8f0" if getattr(self, "_theme", "light") == "dark" else "#334155", marker="none", line_width=1.2)))
            results = self.selected_results() if self.current_results(signature) else []
            result = results[0] if results else None
            owners = peak_owners(results)
            markers = [("Matched" if len(results) == 1 else self._translate("Matched") + " · " + phase_label(item),
                        self.result_color(item), [peak for peak, owner in owners.items() if owner == index])
                       for index, item in enumerate(results)]
            peak_conditions = tuple((peak["position"], peak.get("width", 0.)) for peak in self.peaks)
            cached_heights = getattr(self, "_height_cache", None)
            if cached_heights is None or cached_heights[0] is not x or cached_heights[1] is not y or cached_heights[2] != peak_conditions:
                peak_heights = above_peaks(x, y, np.array([p[0] for p in peak_conditions]), widths=[p[1] for p in peak_conditions], reference=prepare_annotation_parent(x, y))
                self._height_cache = (x, y, peak_conditions, peak_heights)
            else:
                peak_heights = cached_heights[3]
            for label, color, mask in [*markers,
                                       ("Unexplained", "#dc2626", [i for i, p in enumerate(self.peaks) if p.get("included", True) and i not in owners]),
                                       ("Excluded", "#94a3b8", [i for i, p in enumerate(self.peaks) if not p.get("included", True)])]:
                if mask:
                    px = np.array([self.peaks[i]["position"] for i in mask])
                    py = peak_heights[mask]
                    spec.curves.append(CurveSpec(px, py, self._translate(label), PlotStyle(color=color, line_style="none", marker="o", marker_fill_color=color, marker_edge_color=color)))
            for item in results:
                positions, intensities = reflections(item)
                maximum = max(item["pattern"]["intensities"], default=0) or 1
                px, py = stick_segments(positions, intensities * (100 / maximum) * self.stick_scale)
                label = self._translate("Calculated sticks") + (" · " + phase_label(item) if len(results) > 1 else "")
                spec.curves.append(CurveSpec(px, py, label, PlotStyle(color=self.result_color(item), marker="none")))
            if result:
                s = result["settings"]
                m = result["match"]
                if len(results) == 1 and m["missing"]:
                    missing_x = np.array([m["groups"][i]["position"] for i in m["missing"]])
                    spec.curves.append(CurveSpec(missing_x, np.full(len(missing_x), -4.), self._translate("Predicted not observed"), PlotStyle(color="#9333ea", line_style="none", marker="^")))
                database = result.get("database", {})
                provenance = f"Reference: {database.get('source', 'CIF calculation')}; version {database.get('snapshot', '')}; identity {database.get('content_hash', '')[:12]}\n"
                self.details.setPlainText(self._translate("MDS Match Score {score}; matched {matched}; unexplained {unexplained}; predicted not observed {missing}; fixed shift {shift}°").format(score=f"{m['score']:.2f}", matched=len(m["assignments"]), unexplained=len(m["unmatched"]), missing=len(m["missing"]), shift=f"{s['zero_shift']:+.4f}") + "\n" + provenance + json.dumps(m["components"], indent=2) + "\n" + result["candidate"].get("title", ""))
                if len(results) > 1:
                    combined = self._translate("Selected phases: {count}; matched observed peaks: {matched}; unexplained: {unexplained}. Scores remain per phase.").format(count=len(results), matched=len(owners), unexplained=sum(p.get("included", True) and i not in owners for i, p in enumerate(self.peaks)))
                    self.details.setPlainText(combined + "\n" + "\n".join(f"{phase_label(item)}: {item['match']['score']:.2f}" for item in results))
            else:
                c = self.selected_candidate()
                self.details.setPlainText(json.dumps(c.to_dict(), ensure_ascii=False, indent=2) if c else self._translate("Detect peaks, then Search candidates to calculate and rank all retrieved phases. Only matches above Minimum match score are listed."))
            self._set_preview(spec)
        except (StopIteration, ValueError, KeyError, InvalidAxisConversionError) as exc:
            self.details.setPlainText(str(exc))
        self._buttons(signature)

    def add_overlay(self: Any) -> None:
        selected = self.selected_results()
        if not selected or not self.current_results():
            return
        from materials_data_studio.core.immutable_json import thaw
        results = thaw(selected)
        colors = [self.result_color(result) for result in selected]
        def work(stop):
            from materials_data_studio.modules.xrd.cif_backend import (
                CifDocument,
                extract_cif_tables,
                update_cif_tables,
            )
            from materials_data_studio.modules.xrd.simulation import simulate_cif
            overlays = []
            for result, color in zip(results, colors, strict=True):
                if stop.is_set():
                    raise InterruptedError("Calculation stopped")
                candidate = Candidate(**result["candidate"])
                if not result.get("cif"):
                    if candidate.source == "Materials Project":
                        info = MPDatabaseManager(self.service.store).configuration()
                        reference = result.get("database", {})
                        if not info or info.get("snapshot") != candidate.revision or info.get("content_hash") != reference.get("content_hash"):
                            raise ValueError("Install the original MP index to simulate this saved structure")
                        backend = MaterialsProjectBackend(info, stop)
                        try:
                            text = backend.cif(candidate.identity)
                        finally:
                            backend.close()
                    else:
                        text = self.service.cod.cif(candidate, stop)
                    settings = result["settings"]
                    document = CifDocument(Path("phase.cif"), text, text)
                    scale = result.get("lattice_scale", 1.)
                    if scale != 1:
                        cell, sites, _warnings = extract_cif_tables(document)
                        update_cif_tables(document, replace(cell, a=cell.a * scale, b=cell.b * scale, c=cell.c * scale), sites)
                    calculated = simulate_cif(document, wavelength_a=settings["wavelength"],
                                               two_theta_range=(settings["lower"], settings["upper"]), occupancy_preview=False)
                    positions = calculated.two_theta_deg
                    result["cif"] = document.edited_text
                    result["pattern"] = {"positions": positions.tolist(), "intensities": calculated.intensity.tolist(),
                                         "d": calculated.d_spacing_a.tolist() if calculated.d_spacing_a is not None else [],
                                         "hkl": calculated.hkl_labels or []}
                dataset = overlay_dataset(result)
                dataset.plot_style.color = color
                overlays.append(dataset)
            if stop.is_set():
                raise InterruptedError("Calculation stopped")
            return overlays
        def accept(overlays):
            for dataset in overlays:
                self.state.add_dataset(dataset)
            self.refresh_callback()
            self.status.setText("Calculated phase added to XRD as a separate dataset. Use its checkbox to show/hide it.")
            self.changed()
        self._job("Simulate selected phase profiles", work, accept, dataset=self.dataset())

    def add_annotations(self: Any, kind: str) -> None:
        results = self.selected_results()
        if not results or not self.current_results():
            return
        parent = self.dataset()
        for index, result in enumerate(results):
            assignments = result["match"]["assignments"]
            maximum = max(result["pattern"]["intensities"], default=0) or 1
            positions = [self.peaks[item["observed"]]["position"] for item in assignments]
            strengths = [result["match"]["groups"][item["predicted"]]["intensity"] * 100 / maximum for item in assignments]
            from materials_data_studio.modules.xrd.phase_labels import assigned_indices
            child = annotation_dataset(parent, result, self.result_color(result), kind, positions=positions, strengths=strengths,
                                       widths=[self.peaks[item["observed"]].get("width", 0.) for item in assignments], indices=assigned_indices(result), row=index)
            child.display_name = phase_label(result) + " · " + self._translate("Matched" if kind == "matched" else "Phase ticks")
            # Reapply without duplicating children or discarding custom styling.
            existing = next((item for item in self.state.datasets if item.metadata.get("phase_parent") == parent.dataset_id
                             and item.metadata.get("phase_annotation") == kind
                             and item.metadata.get("phase_identity") == phase_key(result)), None)
            if existing is None:
                self.state.add_dataset(child)
            else:
                existing.raw_data = child.raw_data
                for key in ("phase_indices", "phase_index_ordering", "phase_formula", "label_reference"):
                    existing.metadata[key] = child.metadata[key]
                existing.metadata.pop("phase_indices_resolved", None)
                existing.visible = True
        self.state.modified = True
        self.refresh_callback()
        self.status.setText("Phase annotations added below the measured dataset. Select each child to adjust its style and position.")
        self.changed()

    def source_link(self: Any) -> str | None:
        c = self.selected_candidate()
        if c is not None and c.source == "COD" and c.identity.isdigit() and len(c.identity) == 7:
            return f"https://www.crystallography.net/cod/{c.identity}.html"
        elif c is not None and c.source == "Materials Project" and c.identity.startswith("mp-"):
            return "https://materialsproject.org/materials/" + c.identity
        return None

    def view_cif(self: Any, *, present=None) -> None:
        result = self.selected_result()
        if result is None:
            return
        display = present or self._show_cif
        if not result.get("cif"):
            candidate = Candidate(**result["candidate"])
            if candidate.source == "Materials Project":
                def read_structure(stop):
                    info = MPDatabaseManager(self.service.store).configuration()
                    if not info or info.get("snapshot") != candidate.revision or info.get("content_hash") != result.get("database", {}).get("content_hash"):
                        raise ValueError("Install the original MP index to view this saved structure")
                    backend = MaterialsProjectBackend(info, stop)
                    try:
                        return backend.cif(candidate.identity)
                    finally:
                        backend.close()
                def show_mp(text):
                    # Preserve the reference hash; CIF rendering is a separate representation.
                    display({**result, "cif": text})
                self._job("Read selected MP structure", read_structure, show_mp, dataset=self.dataset())
                return
            def accept(text):
                updated = {**result, "cif": text,
                    "cif_provenance": {"source": "COD selected CIF", "content_hash": candidate.content_hash, "retrieved_at": candidate.retrieved_at}}
                self.results = [updated if row is result else row for row in self.results]
                self.changed()
                display(updated)
            self._job("Fetch selected CIF from COD", lambda stop: self.service.cod.cif(candidate, stop), accept, dataset=self.dataset())
            return
        display(result)

    def serialize_state(self: Any) -> dict[str, Any]:
        try:
            dataset = self.dataset()
            identity = {"dataset_id": dataset.dataset_id, "source_hash": dataset.source_hash}
        except StopIteration:
            identity = {}
        from materials_data_studio.core.immutable_json import freeze
        # Keep UI rows editable, sharing only immutable snapshots. Check nested
        # candidate fields too (tags, aliases and peak inclusion can change).
        if getattr(self, "_saved_peaks", None) != self.peaks:
            self._saved_peaks = freeze(self.peaks)
        previous = getattr(self, "_saved_candidates", ())
        if len(previous) != len(self.candidates) or any(
            row != vars(candidate) for row, candidate in zip(previous, self.candidates, strict=True)
        ):
            self._saved_candidates = freeze([c.to_dict() for c in self.candidates])
        return {**identity, "form": self.form.state(), "peaks": self._saved_peaks, "matched_peaks": copy.deepcopy(self.matched_peaks), "matched_signature": self.matched_signature,
                "checked_phases": sorted(self._checked_phases),
                "analysis": copy.deepcopy(self.analysis), "engine_metrics": copy.deepcopy(self.engine_metrics), "stick_scale": self.stick_scale, "candidates": getattr(self, "_saved_candidates", []), "results": copy.deepcopy(self.results), "search_conditions": copy.deepcopy(self.search_conditions)}

    def restore(self: Any, saved: dict[str, Any]) -> None:
        try:
            if saved.get("form"):
                self.form.restore(saved["form"])
            index = self.dataset_combo.findData(saved.get("dataset_id"))
            if index >= 0:
                self.dataset_combo.setCurrentIndex(index)
            elif not saved:
                with suppress(StopIteration):
                    self.form.numeric["wavelength"].setValue(float(self.dataset().metadata.get("wavelength_a", 1.540598)))
                    self.use_measured_range()
            self.analysis = copy.deepcopy(saved.get("analysis", {}))
            self.engine_metrics = copy.deepcopy(saved.get("engine_metrics", {}))
            self.stick_scale = float(saved.get("stick_scale", .6))
            from materials_data_studio.core.immutable_json import thaw
            self.peaks = thaw(saved.get("peaks", []))
            self.matched_peaks = copy.deepcopy(saved.get("matched_peaks", []))
            self.matched_signature = saved.get("matched_signature", "")
            self.candidates = [Candidate(**thaw(r)) for r in saved.get("candidates", [])]
            self.results = copy.deepcopy(saved.get("results", []))
            self._checked_phases = set(saved.get("checked_phases", []))
            self.search_conditions = copy.deepcopy(saved.get("search_conditions", {}))
            self._show_peaks(self.peaks)
            self.refilter()
            self.queue_preview()
            if any(r.get("database", {}).get("source", "").startswith("QualX COD") for r in self.results):
                installed = self.reference_manager.configuration()
                if not installed or not Path(installed["path"]).is_file():
                    self.status.setText("Saved reference sticks/results are available. The reference database is unavailable; import it to search again. Complete Step 1 before Step 2.")
        except Exception as exc:
            self._report_error("Restore phase search", str(exc))
