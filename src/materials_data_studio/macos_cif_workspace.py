"""Local CIF editing and exact resimulation for the native XRD workspace."""

from __future__ import annotations

import math
from dataclasses import asdict
from pathlib import Path
from typing import Any

from materials_data_studio.core.models import Dataset
from materials_data_studio.macos_analysis import Diffraction
from materials_data_studio.modules.xrd.cif_backend import (
    AtomSite,
    CifDocument,
    UnitCell,
    cif_editor_tables,
    constrain_unit_cell,
    load_cif,
    resolve_space_group,
    save_cif_as,
    update_cif_tables,
)
from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
from materials_data_studio.modules.xrd.simulation import simulate_cif


class CifWorkspace:
    def __init__(self, dataset: Dataset | None, path: Path | None, radiation: str, wavelength: float) -> None:
        if dataset is None:
            if path is None:
                raise ValueError("Select a CIF structure.")
            self.document = load_cif(path)
        else:
            edited = str(dataset.metadata.get("edited_cif", ""))
            if not dataset.metadata.get("is_simulated_phase") or not edited:
                raise ValueError("Select a simulated phase with a CIF structure.")
            original = dataset.source_bytes.decode("utf-8", errors="replace") if dataset.source_bytes is not None else edited
            self.document = CifDocument(Path(dataset.source_filename), original, edited, dataset.source_bytes)
        self.dataset_id = dataset.dataset_id if dataset else None
        metadata = dataset.metadata if dataset else {}
        lower, upper = metadata.get("two_theta_range", (1.0, 90.0))
        self.settings = {"minimum": lower, "maximum": upper, "radiation": metadata.get("radiation", radiation),
                         "wavelength": metadata.get("wavelength_a", wavelength), "width": metadata.get("fwhm_deg", 0.15),
                         "step": metadata.get("profile_step_deg", 0.01), "scale": metadata.get("scale", 1.0),
                         "offset": metadata.get("offset", 0.0)}

    def snapshot(self) -> dict[str, Any]:
        cell, sites, warnings, symmetry = cif_editor_tables(self.document)
        return {"name": self.document.source_path.name, "cell": asdict(constrain_unit_cell(cell, symmetry)),
                "sites": [asdict(site) for site in sites], "warnings": warnings, "symmetry": asdict(symmetry),
                "editable": list(symmetry.independent_parameters()), "settings": self.settings, "presets": WAVELENGTH_PRESETS_A}

    def edited_document(self, request: dict[str, Any]) -> CifDocument:
        cell = UnitCell(**{key: float(request["cell"][key]) for key in ("a", "b", "c", "alpha", "beta", "gamma")})
        symmetry = resolve_space_group(request["spaceGroup"], alpha=cell.alpha, gamma=cell.gamma)
        cell = constrain_unit_cell(cell, symmetry, changed_parameter=request.get("changed", "a"))
        sites = [AtomSite(**site) for site in request["sites"]]
        document = CifDocument(self.document.source_path, self.document.original_text, self.document.edited_text, self.document.source_bytes)
        update_cif_tables(document, cell, sites, symmetry)
        return document

    def apply(self, widget: Diffraction, request: dict[str, Any], stop: Any = None) -> None:
        values = request["settings"]
        lower, upper, wavelength, step, scale, offset = map(float, (values["minimum"], values["maximum"], values["wavelength"],
                                                                  values["step"], values["scale"], values["offset"]))
        width = None if values["width"] is None else float(values["width"])
        radiation = values["radiation"]
        if (not 0 <= lower < upper <= 180 or not 0.01 <= wavelength <= 10 or not 0.001 <= step <= 0.1
                or not 0 <= scale <= 1e6 or not math.isfinite(offset)
                or (width is not None and not 0.001 <= width <= 20) or radiation not in WAVELENGTH_PRESETS_A):
            raise ValueError("Check the diffraction range, wavelength, profile width, scale and step.")
        settings = {"wavelength_a": wavelength, "radiation": radiation, "two_theta_range": (lower, upper),
                    "fwhm_deg": width, "profile_step_deg": step, "relative_scale": scale, "vertical_offset": offset,
                    "target_dataset_id": self.dataset_id}
        document = self.edited_document(request) if "cell" in request else self.document
        pattern = simulate_cif(document, wavelength_a=wavelength, two_theta_range=(lower, upper), fwhm_deg=width,
                               profile_step_deg=step, radiation=radiation)
        if stop is not None:
            stop.check()
        widget._finish_cif_import(document.source_path, document, settings, pattern)

    def save_as(self, request: dict[str, Any]) -> None:
        document = self.edited_document(request)
        path = Path(request["path"])
        if path.resolve() == document.source_path.resolve():
            raise ValueError("Choose a different path for the edited CIF structure.")
        save_cif_as(document, path)
