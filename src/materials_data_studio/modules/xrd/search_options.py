"""Shared searchoptions operations for desktop and native clients."""

from __future__ import annotations

from typing import Any

from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
from materials_data_studio.modules.xrd.phase_models import CalculationSettings, SearchQuery


class SearchOptions:
    def _radiation(self: Any, name: str) -> None:
        value = 1.540598 if name == "Cu Kα1/2" else WAVELENGTH_PRESETS_A[name]
        if value is not None:
            self.numeric["wavelength"].setValue(value)


    def _wavelength(self: Any, value: float) -> None:
        if (1.540598 if self.radiation.currentText() == "Cu Kα1/2" else WAVELENGTH_PRESETS_A[self.radiation.currentText()]) != value:
            self.radiation.setCurrentText("Custom")


    def query(self: Any) -> SearchQuery:
        query = SearchQuery(**{k: v.text().strip() for k, v in self.fields.items()}, crystal_system=self.crystal_system.currentText(),
                            volume_min=self.numeric["volume_min"].value(), volume_max=self.numeric["volume_max"].value())
        query.validate()
        return query


    def settings(self: Any) -> CalculationSettings:
        settings = CalculationSettings(**{k: self.numeric[k].value() for k in ("wavelength", "lower", "upper", "tolerance", "resolution", "zero_shift")}, radiation=self.radiation.currentText(), alpha2_ratio=self.numeric["alpha2_ratio"].value())
        settings.validate()
        return settings


    def state(self: Any) -> dict[str, Any]:
        return {"mp_scale_percent": self.mp_scale.value(), "source": self.source.currentIndex(), "source_format": "combined-v2", "limits": {k: self.numeric[k].value() for k in ("candidate_limit", "result_limit")}, "query": {**{k: v.text() for k, v in self.fields.items()},
                    "crystal_system": self.crystal_system.currentText(), "volume_min": self.numeric["volume_min"].value(), "volume_max": self.numeric["volume_max"].value()},
                "settings": {**{k: self.numeric[k].value() for k in ("wavelength", "lower", "upper", "tolerance", "resolution", "zero_shift")}, "radiation": self.radiation.currentText(), "alpha2_ratio": self.numeric["alpha2_ratio"].value()}, "detection": self.detection_values(), "min_score": self.numeric["min_score"].value(), "prominence": self.numeric["prominence"].value()}


    def detection_values(self: Any) -> dict[str, float]:
        return {k: self.numeric[k].value() for k in ("prominence", "smoothing_sigma", "noise_sigma", "snr", "min_fwhm", "max_fwhm", "peak_sigma", "background_smoothness", "alpha2_ratio")}


    def restore(self: Any, state: dict[str, Any]) -> None:
        self.mp_scale.setValue(float(state.get("mp_scale_percent", 1)))
        for key, value in state.get("query", {}).items():
            if key in self.fields:
                self.fields[key].setText(str(value))
            elif key in self.numeric:
                self.numeric[key].setValue(float(value))
        self.crystal_system.setCurrentText(state.get("query", {}).get("crystal_system", ""))
        for key, value in state.get("settings", {}).items():
            if key in self.numeric:
                self.numeric[key].setValue(float(value))
        if state.get("settings"):
            self.radiation.setCurrentText(state["settings"].get("radiation", "Custom"))
        self.numeric["prominence"].setValue(float(state.get("prominence", 0.02)))
        source = int(state.get("source", 0))
        if state.get("source_format") == "combined-v2":
            self.source.setCurrentIndex(max(0, min(source, 3)))
        elif state:
            # Migrate old explicit local-only/COD selections; combined now includes MP.
            self.source.setCurrentIndex({0: 3, 1: 1, 2: 0, 3: 0}.get(source, 0))
        for key, value in state.get("limits", {}).items():
            if key in self.numeric:
                self.numeric[key].setValue(float(value))
        for key, value in state.get("detection", {}).items():
            if key in self.numeric:
                self.numeric[key].setValue(float(value))
        self.numeric["min_score"].setValue(float(state.get("min_score", 50)))
