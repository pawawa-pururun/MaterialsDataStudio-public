"""Area-normalized symmetric pseudo-Voigt peak profiles."""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray

from materials_data_studio.core.exceptions import AnalysisError


def gaussian_profile(
    x: ArrayLike, center_deg: float, fwhm_deg: float
) -> NDArray[np.float64]:
    """Return an area-normalized Gaussian expressed by its FWHM."""
    if not np.isfinite(fwhm_deg) or fwhm_deg <= 0:
        raise AnalysisError("Peak FWHM must be positive and finite.")
    values = np.asarray(x, dtype=float)
    coefficient = 2.0 * np.sqrt(np.log(2.0)) / (fwhm_deg * np.sqrt(np.pi))
    return coefficient * np.exp(
        -4.0 * np.log(2.0) * ((values - center_deg) / fwhm_deg) ** 2
    )


def lorentzian_profile(
    x: ArrayLike, center_deg: float, fwhm_deg: float
) -> NDArray[np.float64]:
    """Return an area-normalized Lorentzian expressed by its FWHM."""
    if not np.isfinite(fwhm_deg) or fwhm_deg <= 0:
        raise AnalysisError("Peak FWHM must be positive and finite.")
    values = np.asarray(x, dtype=float)
    return 2.0 / (np.pi * fwhm_deg) / (
        1.0 + 4.0 * ((values - center_deg) / fwhm_deg) ** 2
    )


def pseudo_voigt_profile(
    x: ArrayLike,
    center_deg: float,
    fwhm_deg: float,
    eta: float,
    *,
    sorted_axis: bool = False,
) -> NDArray[np.float64]:
    """Return an area-normalized symmetric pseudo-Voigt profile."""
    if not np.isfinite(eta) or not 0 <= eta <= 1:
        raise AnalysisError("Pseudo-Voigt eta must be between 0 and 1.")
    if not np.isfinite(fwhm_deg) or fwhm_deg <= 0:
        raise AnalysisError("Peak FWHM must be positive and finite.")
    values = np.asarray(x, dtype=float)
    squared = ((values - center_deg) / fwhm_deg) ** 2
    gaussian_scale = 2.0 * np.sqrt(np.log(2.0)) / (fwhm_deg * np.sqrt(np.pi))
    lorentzian = 2.0 / (np.pi * fwhm_deg) / (1.0 + 4.0 * squared)
    if sorted_axis and np.isfinite(center_deg) and np.isfinite(gaussian_scale):
        # Beyond 17 FWHM, the Gaussian exponential rounds to zero in float64.
        # The Lorentzian still contributes over the entire measurement.
        left, right = values.searchsorted((center_deg - 17*fwhm_deg, center_deg + 17*fwhm_deg))
        result = eta * lorentzian
        result[left:right] += (1.0 - eta) * (gaussian_scale * np.exp(-4.0 * np.log(2.0) * squared[left:right]))
        return result
    exponent = -4.0 * np.log(2.0) * squared
    gaussian = np.zeros_like(exponent)
    np.exp(exponent, out=gaussian, where=~(exponent <= -746.0))
    return (1.0 - eta) * (gaussian_scale * gaussian) + eta * lorentzian
