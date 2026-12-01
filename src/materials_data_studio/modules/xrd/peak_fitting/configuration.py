"""CIF and initial parameters shared by peak and sequence refinement."""

from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from materials_data_studio.core.models import Dataset
from materials_data_studio.modules.xrd.cif_backend import CifDocument, SpaceGroupInfo, UnitCell
from materials_data_studio.modules.xrd.peak_fitting.models import FitParameter


def initial_parameters(phase: Dataset, cell: UnitCell, symmetry: SpaceGroupInfo,
                       wavelength: float, y: NDArray[np.float64]) -> dict[str, FitParameter]:
    parameters = {}
    for name in symmetry.independent_parameters():
        value = float(getattr(cell, name))
        if name in {"a", "b", "c"}:
            lower, upper, unit = value * 0.9, value * 1.1, "Å"
        else:
            lower, upper, unit = max(0.1, value - 10), min(179.9, value + 10), "deg"
        parameters[name] = FitParameter(
            name, value, lower, upper, unit, False
        )
    fwhm_value = phase.metadata.get("fwhm_deg", 0.15)
    fwhm = 0.15 if fwhm_value is None else float(fwhm_value)
    phase_scale = max(float(np.nanmax(y) - np.nanmin(y)) * fwhm, 1.0)
    parameters.update(
        {
            "wavelength": FitParameter(
                "wavelength",
                wavelength,
                wavelength * 0.5,
                wavelength * 1.5,
                "Å",
                False,
            ),
            "zero_shift": FitParameter(
                "zero_shift",
                float(phase.metadata.get("simulation_zero_shift_deg", 0.0)),
                -1.0,
                1.0,
                "deg 2θ",
                True,
            ),
            "displacement": FitParameter(
                "displacement", 0.0, -1.0, 1.0, "deg", False
            ),
            "fwhm": FitParameter(
                "fwhm", fwhm, 0.001, 5.0, "deg", True
            ),
            "eta": FitParameter("eta", 0.3, 0.0, 1.0, "", False),
            "phase_scale": FitParameter(
                "phase_scale",
                phase_scale,
                0.0,
                max(phase_scale * 1000, 1.0e6),
                "intensity·deg",
                True,
            ),
        }
    )
    return parameters



def phase_document(phase: Dataset) -> CifDocument:
    original = (
        phase.source_bytes.decode("utf-8", errors="replace")
        if phase.source_bytes is not None
        else str(phase.metadata.get("edited_cif", ""))
    )
    return CifDocument(
        Path(phase.source_filename or f"{phase.display_name}.cif"),
        original,
        str(phase.metadata.get("edited_cif", original)),
    )
