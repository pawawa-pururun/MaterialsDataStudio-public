"""Lazy pymatgen powder-XRD simulation and display-only broadening."""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

from materials_data_studio.core.exceptions import AnalysisError, CifValidationError
from materials_data_studio.modules.xrd.cif_backend import (
    CifDocument,
    UnitCell,
    complete_trigonal_operations,
    extract_cif_tables,
    read_cif_structure,
    validate_cif_text,
)

_HKL_PATTERN = re.compile(
    r"\(\s*([+-]?\d+)\s+([+-]?\d+)(?:\s+[+-]?\d+)?\s+([+-]?\d+)\s*\)"
)
LOGGER = logging.getLogger(__name__)
_OCCUPANCY_MODEL_METADATA = "cif_occupancy_preview_model"
_OCCUPANCY_CONTRIBUTIONS = "__cif_occupancy_contributions"
_OCCUPANCY_PEAK_INDICES = "__cif_occupancy_peak_indices"
_OCCUPANCY_LORENTZ_FACTORS = "__cif_occupancy_lorentz_factors"


@dataclass(slots=True)
class OccupancyPreviewModel:
    """Vectorized structure-factor terms for synchronous occupancy previews."""

    labels: tuple[str, ...]
    baseline_occupancies: NDArray[np.float64]
    contributions: NDArray[np.complex128]
    peak_indices: NDArray[np.int64]
    lorentz_factors: NDArray[np.float64]
    peak_count: int

    def intensities(self, occupancies: dict[str, float]) -> NDArray[np.float64]:
        values = np.asarray(
            [occupancies.get(label, baseline) for label, baseline in zip(
                self.labels, self.baseline_occupancies, strict=True
            )],
            dtype=float,
        )
        structure_factors = self.contributions @ values
        reflection_intensities = (
            np.abs(structure_factors) ** 2 * self.lorentz_factors
        )
        peaks = np.bincount(
            self.peak_indices,
            weights=reflection_intensities,
            minlength=self.peak_count,
        ).astype(float, copy=False)
        maximum = float(np.max(peaks)) if peaks.size else 0.0
        return peaks * (100.0 / maximum) if maximum > 0 else peaks


def store_occupancy_preview_model(
    model: OccupancyPreviewModel | None,
    processed_data: MutableMapping[str, NDArray[np.generic]],
    metadata: MutableMapping[str, Any],
) -> None:
    """Persist a validated preview cache inside the session-safe dataset payload."""
    for key in (
        _OCCUPANCY_CONTRIBUTIONS,
        _OCCUPANCY_PEAK_INDICES,
        _OCCUPANCY_LORENTZ_FACTORS,
    ):
        processed_data.pop(key, None)
    metadata.pop(_OCCUPANCY_MODEL_METADATA, None)
    if model is None:
        return
    metadata[_OCCUPANCY_MODEL_METADATA] = {
        "labels": list(model.labels),
        "baseline_occupancies": model.baseline_occupancies.tolist(),
        "peak_count": model.peak_count,
    }
    processed_data[_OCCUPANCY_CONTRIBUTIONS] = np.asarray(
        model.contributions, dtype=np.complex128
    )
    processed_data[_OCCUPANCY_PEAK_INDICES] = np.asarray(
        model.peak_indices, dtype=np.int64
    )
    processed_data[_OCCUPANCY_LORENTZ_FACTORS] = np.asarray(
        model.lorentz_factors, dtype=float
    )


def restore_occupancy_preview_model(
    processed_data: Mapping[str, NDArray[np.generic]],
    metadata: Mapping[str, Any],
) -> OccupancyPreviewModel | None:
    """Restore a preview cache, rejecting incomplete or inconsistent payloads."""
    manifest = metadata.get(_OCCUPANCY_MODEL_METADATA)
    if not isinstance(manifest, dict):
        return None
    try:
        labels = tuple(str(value) for value in manifest["labels"])
        baseline = np.asarray(manifest["baseline_occupancies"], dtype=float)
        contributions = np.asarray(
            processed_data[_OCCUPANCY_CONTRIBUTIONS], dtype=np.complex128
        )
        peak_indices = np.asarray(
            processed_data[_OCCUPANCY_PEAK_INDICES], dtype=np.int64
        )
        lorentz = np.asarray(
            processed_data[_OCCUPANCY_LORENTZ_FACTORS], dtype=float
        )
        peak_count = int(manifest["peak_count"])
    except (KeyError, TypeError, ValueError):
        return None
    if (
        not labels
        or baseline.shape != (len(labels),)
        or contributions.ndim != 2
        or contributions.shape[1] != len(labels)
        or peak_indices.shape != (contributions.shape[0],)
        or lorentz.shape != (contributions.shape[0],)
        or peak_count < 1
        or np.any(peak_indices < 0)
        or np.any(peak_indices >= peak_count)
        or not np.all(np.isfinite(baseline))
        or not np.all(np.isfinite(contributions))
        or not np.all(np.isfinite(lorentz))
    ):
        return None
    return OccupancyPreviewModel(
        labels,
        baseline,
        contributions,
        peak_indices,
        lorentz,
        peak_count,
    )


@dataclass(slots=True)
class SimulatedPattern:
    """Stick positions/intensities and optional Gaussian profile."""

    two_theta_deg: NDArray[np.float64]
    intensity: NDArray[np.float64]
    profile_x: NDArray[np.float64] | None = None
    profile_y: NDArray[np.float64] | None = None
    hkl_labels: list[str] | None = None
    d_spacing_a: NDArray[np.float64] | None = None
    occupancy_model: OccupancyPreviewModel | None = None


def _build_occupancy_preview_model(
    structure: Any,
    positions: NDArray[np.float64],
    exact_intensities: NDArray[np.float64],
    *,
    wavelength_a: float,
    two_theta_range: tuple[float, float],
    baseline_occupancies: dict[str, float],
) -> OccupancyPreviewModel | None:
    """Cache per-site structure-factor amplitudes used while a slider is moving."""
    if not baseline_occupancies or len(set(baseline_occupancies)) != len(baseline_occupancies):
        return None
    from pymatgen.analysis.diffraction.xrd import ATOMIC_SCATTERING_PARAMS

    labels = tuple(baseline_occupancies)
    label_indices = {label: index for index, label in enumerate(labels)}
    atomic_labels: list[int] = []
    atomic_numbers: list[float] = []
    coefficients: list[Any] = []
    coordinates: list[Any] = []
    unit_occupancies: list[float] = []
    for site in structure:
        label = str(site.label)
        if label not in label_indices:
            return None
        baseline = float(baseline_occupancies[label])
        if baseline <= 0:
            return None
        for species, occupancy in site.species.items():
            atomic_labels.append(label_indices[label])
            atomic_numbers.append(float(species.Z))
            coefficients.append(ATOMIC_SCATTERING_PARAMS[species.symbol])
            coordinates.append(site.frac_coords)
            unit_occupancies.append(float(occupancy) / baseline)
    if not atomic_labels:
        return None
    atom_label_indices = np.asarray(atomic_labels, dtype=np.int64)
    zs = np.asarray(atomic_numbers, dtype=float)
    coeffs = np.asarray(coefficients, dtype=float)
    frac_coords = np.asarray(coordinates, dtype=float)
    unit_occus = np.asarray(unit_occupancies, dtype=float)

    reciprocal = structure.lattice.reciprocal_lattice_crystallographic
    min_r, max_r = [
        2.0 * math.sin(math.radians(value / 2.0)) / wavelength_a
        for value in two_theta_range
    ]
    if not len(positions):
        return None
    hkl, reciprocal_lengths, _, _ = reciprocal.get_points_in_sphere(
        [[0, 0, 0]], [0, 0, 0], max_r, zip_results=False
    )
    sine = wavelength_a * reciprocal_lengths / 2.0
    valid = (reciprocal_lengths >= min_r) & (sine > 0) & (sine < 1)
    theta = np.arcsin(sine[valid])
    angles = np.rad2deg(2 * theta)
    insertion = np.searchsorted(positions, angles)
    right = np.minimum(insertion, len(positions) - 1)
    left = np.maximum(0, insertion - 1)
    peaks = np.where(abs(positions[left] - angles) <= abs(positions[right] - angles), left, right)
    matched = np.abs(positions[peaks] - angles) < 1e-4
    peak_indices = peaks[matched]
    if len(np.unique(peak_indices)) != len(positions):
        return None
    hkl = np.rint(hkl[valid][matched])
    theta = theta[matched]
    lorentz_factors = (1 + np.cos(2 * theta)**2) / (np.sin(theta)**2 * np.cos(theta))
    s2_values = (reciprocal_lengths[valid][matched] / 2.0) ** 2
    contributions = np.zeros((len(hkl), len(labels)), dtype=np.complex128)
    # Limit temporary scattering and phase arrays for large structures.
    batch_size = max(1, min(512, 131072 // len(zs)))
    for start in range(0, len(hkl), batch_size):
        stop = start + batch_size
        s2 = s2_values[start:stop, None]
        scattering = zs - 41.78214 * s2 * np.sum(
            coeffs[:, :, 0] * np.exp(-coeffs[:, :, 1] * s2[:, :, None]), axis=-1
        )
        phases = np.exp(2j * np.pi * np.einsum("ij,kj->ik", hkl[start:stop], frac_coords))
        np.add.at(
            contributions[start:stop],
            (np.arange(len(s2))[:, None], atom_label_indices),
            scattering * unit_occus * phases,
        )
    model = OccupancyPreviewModel(
        labels,
        np.asarray([baseline_occupancies[label] for label in labels], dtype=float),
        contributions,
        np.asarray(peak_indices, dtype=np.int64),
        np.asarray(lorentz_factors, dtype=float),
        len(positions),
    )
    reconstructed = model.intensities(baseline_occupancies)
    if not np.allclose(reconstructed, exact_intensities, rtol=2.0e-6, atol=2.0e-6):
        LOGGER.debug("Occupancy preview model did not reproduce the exact baseline pattern.")
        return None
    return model


@lru_cache(maxsize=1)
def _pymatgen_classes():  # type: ignore[no-untyped-def]
    """Import pymatgen only for structure conversion and simulation."""
    try:
        from pymatgen.analysis.diffraction.xrd import XRDCalculator
        from pymatgen.core import Structure
    except ImportError as exc:
        raise AnalysisError(
            "XRD simulation requires pymatgen. Synchronize the project environment first."
        ) from exc
    return Structure, XRDCalculator


def warm_cif_simulator() -> None:
    """Load the diffraction backend while the CIF editor is open."""
    _pymatgen_classes()


@lru_cache(maxsize=8)
def _parsed_structure(text: str):
    from pymatgen.core import Structure
    try:
        _document, block = read_cif_structure(text)
    except (RuntimeError, ValueError, TypeError) as exc:
        raise CifValidationError(f"The edited CIF is invalid: {exc}") from exc
    validate_cif_text(text, block=block)
    complete_trigonal_operations(block)
    return Structure.from_str(block.as_string(), fmt="cif")


@lru_cache(maxsize=6)
def _stick_pattern(text, wavelength, limits):
    from materials_data_studio.modules.xrd.native_xrd import diffraction

    structure = _parsed_structure(text).copy()
    pattern = diffraction(structure, wavelength, limits)
    if pattern is None:
        calculator = cast(Any, _pymatgen_classes()[1])
        pattern = calculator(wavelength=wavelength).get_pattern(structure, two_theta_range=limits)
    return pattern


def simulate_cif(
    document: CifDocument,
    *,
    wavelength_a: float,
    two_theta_range: tuple[float, float] = (1.0, 90.0),
    fwhm_deg: float | None = None,
    profile_step_deg: float = 0.01,
    profile_points: int | None = None,
    radiation: str = "Custom",
    alpha2_ratio: float = 0.5,
    occupancy_preview: bool = True,
) -> SimulatedPattern:
    """Simulate sticks and an optional Gaussian display profile from edited CIF."""
    try:
        pattern = _stick_pattern(document.edited_text, wavelength_a, tuple(two_theta_range))
    except CifValidationError:
        raise
    except Exception as exc:
        raise AnalysisError(f"Could not simulate the CIF pattern: {exc}") from exc
    positions = np.array(pattern.x, dtype=float, copy=True)
    intensities = np.array(pattern.y, dtype=float, copy=True)
    hkl_labels = [
        ", ".join(
            "(" + " ".join(str(index) for index in reflection["hkl"]) + ")" for reflection in peak
        )
        for peak in pattern.hkls
    ]
    d_spacing = np.array(pattern.d_hkls, dtype=float, copy=True)
    try:
        if not occupancy_preview:
            raise ValueError("Occupancy preview not requested")
        structure = _parsed_structure(document.edited_text).copy()
        _cell, sites, _warnings = extract_cif_tables(document)
        occupancy_model = _build_occupancy_preview_model(
            structure,
            positions,
            intensities,
            wavelength_a=wavelength_a,
            two_theta_range=two_theta_range,
            baseline_occupancies={site.label: site.occupancy for site in sites},
        )
    except Exception as exc:
        LOGGER.debug("Occupancy preview cache was not available: %s", exc)
        occupancy_model = None
    sticks = SimulatedPattern(
        positions,
        intensities,
        hkl_labels=hkl_labels,
        d_spacing_a=d_spacing,
        occupancy_model=occupancy_model,
    )
    if fwhm_deg is None:
        return sticks
    return broaden_pattern(
        sticks,
        two_theta_range=two_theta_range,
        fwhm_deg=fwhm_deg,
        profile_step_deg=profile_step_deg,
        profile_points=profile_points,
        radiation=radiation,
        alpha2_ratio=alpha2_ratio,
    )


def parse_hkl_label(label: str) -> tuple[tuple[int, int, int], ...]:
    """Convert HKL or hexagonal HKIL families to three reciprocal indices."""
    indices = tuple((int(h), int(k), int(last)) for h, k, last in _HKL_PATTERN.findall(label))
    if not indices:
        raise AnalysisError(f"Could not read reflection indices from '{label}'.")
    return indices


def preview_pattern_for_cell(
    pattern: SimulatedPattern,
    *,
    cell: UnitCell,
    wavelength_a: float,
    two_theta_range: tuple[float, float] | None = None,
) -> SimulatedPattern:
    """Shift existing reflections instantly from the current unit-cell metric.

    This geometry-only preview deliberately retains the last exact intensities.
    The background pymatgen calculation replaces it after slider interaction
    settles, including any intensity changes caused by structure or occupancy.
    """
    labels = pattern.hkl_labels or []
    if len(labels) != len(pattern.two_theta_deg):
        raise AnalysisError("Reflection indices are required for a live lattice preview.")
    indices = [parse_hkl_label(label)[0] for label in labels]

    alpha, beta, gamma = np.deg2rad((cell.alpha, cell.beta, cell.gamma))
    metric = np.asarray(
        (
            (cell.a**2, cell.a * cell.b * np.cos(gamma), cell.a * cell.c * np.cos(beta)),
            (cell.a * cell.b * np.cos(gamma), cell.b**2, cell.b * cell.c * np.cos(alpha)),
            (cell.a * cell.c * np.cos(beta), cell.b * cell.c * np.cos(alpha), cell.c**2),
        ),
        dtype=float,
    )
    try:
        reciprocal_metric = np.linalg.inv(metric)
    except np.linalg.LinAlgError as exc:
        raise AnalysisError("The unit-cell metric is singular.") from exc
    hkl = np.asarray(indices, dtype=float)
    inverse_d_squared = np.einsum("ni,ij,nj->n", hkl, reciprocal_metric, hkl)
    valid = np.isfinite(inverse_d_squared) & (inverse_d_squared > 0)
    d_spacing = np.full(len(hkl), np.nan, dtype=float)
    d_spacing[valid] = 1.0 / np.sqrt(inverse_d_squared[valid])
    bragg_ratio = wavelength_a / (2.0 * d_spacing)
    valid &= np.isfinite(bragg_ratio) & (bragg_ratio > 0) & (bragg_ratio <= 1.0)
    two_theta = np.full(len(hkl), np.nan, dtype=float)
    two_theta[valid] = np.rad2deg(2.0 * np.arcsin(bragg_ratio[valid]))
    if two_theta_range is not None:
        valid &= (two_theta >= two_theta_range[0]) & (two_theta <= two_theta_range[1])
    selected = np.flatnonzero(valid)
    selected = selected[np.argsort(two_theta[selected])]
    return SimulatedPattern(
        two_theta[selected],
        np.asarray(pattern.intensity, dtype=float)[selected],
        hkl_labels=[labels[index] for index in selected],
        d_spacing_a=d_spacing[selected],
        occupancy_model=pattern.occupancy_model,
    )


def preview_pattern_for_occupancies(
    pattern: SimulatedPattern,
    occupancies: dict[str, float],
) -> SimulatedPattern:
    """Update relative stick intensities synchronously from cached structure factors."""
    if pattern.occupancy_model is None:
        raise AnalysisError("An occupancy preview model is not available yet.")
    return SimulatedPattern(
        np.asarray(pattern.two_theta_deg, dtype=float),
        pattern.occupancy_model.intensities(occupancies),
        hkl_labels=list(pattern.hkl_labels or []),
        d_spacing_a=(
            None
            if pattern.d_spacing_a is None
            else np.asarray(pattern.d_spacing_a, dtype=float)
        ),
        occupancy_model=pattern.occupancy_model,
    )


def display_pattern_data(pattern: SimulatedPattern, radiation: str = "Custom") -> tuple[np.ndarray, np.ndarray]:
    """Expand display sticks while retaining one physical reflection per hkl."""
    if pattern.profile_x is not None and pattern.profile_y is not None:
        return pattern.profile_x, pattern.profile_y
    positions, intensity = pattern.two_theta_deg, pattern.intensity
    if radiation == "Cu Kα1/2":
        from materials_data_studio.modules.xrd.radiation import CU_ALPHA1, CU_ALPHA2
        argument = np.sin(np.deg2rad(positions / 2)) * CU_ALPHA2 / CU_ALPHA1
        valid = (argument > 0) & (argument < 1)
        positions = np.concatenate([positions, np.rad2deg(2 * np.arcsin(argument[valid]))])
        intensity = np.concatenate([intensity, intensity[valid] * .5])
        order = np.argsort(positions, kind="stable")
        positions, intensity = positions[order], intensity[order]
    return positions, intensity


def broaden_pattern(
    pattern: SimulatedPattern,
    *,
    two_theta_range: tuple[float, float],
    fwhm_deg: float,
    profile_step_deg: float = 0.01,
    profile_points: int | None = None,
    radiation: str = "Custom",
    alpha2_ratio: float = 0.5,
    wavelength_a: float = 1.540598,
    particle_size_nm: float = 0.0,
    strain: float = 0.0,
) -> SimulatedPattern:
    """Create a Gaussian profile from existing sticks without rerunning diffraction."""
    if fwhm_deg <= 0:
        raise AnalysisError("FWHM must be positive.")
    if profile_step_deg <= 0 or not np.isfinite(profile_step_deg):
        raise AnalysisError("Profile step must be positive and finite.")
    if profile_points is None:
        span = two_theta_range[1] - two_theta_range[0]
        profile_points = max(2, int(np.ceil(span / profile_step_deg)) + 1)
    elif profile_points < 2:
        raise AnalysisError("At least two profile points are required.")
    profile_x = np.linspace(*two_theta_range, profile_points)
    sigma = fwhm_deg / (2.0 * np.sqrt(2.0 * np.log(2.0)))
    profile_y = np.zeros_like(profile_x)
    # Gaussian values beyond six sigma are below 1.6e-8 of the peak. Updating
    # only that local window avoids allocating/evaluating the complete profile
    # once per reflection and keeps live lattice previews comfortably interactive.
    positions, intensities = pattern.two_theta_deg, pattern.intensity
    wavelengths = np.full(len(positions), wavelength_a) if particle_size_nm > 0 else None
    if radiation == "Cu Kα1/2":
        from materials_data_studio.modules.xrd.radiation import CU_ALPHA1, CU_ALPHA2
        if not np.isfinite(alpha2_ratio) or not 0 <= alpha2_ratio <= 1:
            raise AnalysisError("Cu Kα2 / Kα1 ratio must be between 0 and 1")
        arguments = np.sin(np.deg2rad(positions / 2)) * CU_ALPHA2 / CU_ALPHA1
        valid = (arguments > 0) & (arguments < 1)
        positions = np.concatenate([positions, np.rad2deg(2 * np.arcsin(arguments[valid]))])
        intensities = np.concatenate([intensities, intensities[valid] * alpha2_ratio])
        if wavelengths is not None:
            wavelengths = np.concatenate([np.full(len(arguments), CU_ALPHA1), np.full(np.count_nonzero(valid), CU_ALPHA2)])
    widths = np.full(len(positions), sigma)
    if particle_size_nm > 0 or strain > 0:
        theta = np.deg2rad(positions / 2)
        cos_theta = np.maximum(np.cos(theta), 1e-6)
        size_width = 0.0 if wavelengths is None else 0.9 * wavelengths / (10 * particle_size_nm * cos_theta)
        strain_width = 4 * strain * np.tan(theta)
        factor = np.rad2deg(1.) / (2 * np.sqrt(2 * np.log(2.)))
        widths = np.sqrt(sigma**2 + (factor * size_width)**2 + (factor * strain_width)**2)
        intensities = intensities * sigma / widths
    from materials_data_studio.modules.xrd.native_xrd import broaden

    if not broaden(profile_x, positions, intensities, widths, profile_y):
        starts = np.searchsorted(profile_x, positions - 6 * widths, side="left")
        stops = np.searchsorted(profile_x, positions + 6 * widths, side="right")
        for position, intensity, width, start, stop in zip(positions, intensities, widths, starts, stops, strict=True):
            if start >= stop:
                continue
            delta = (profile_x[start:stop] - position) / width
            profile_y[start:stop] += intensity * np.exp(-0.5 * delta**2)
    if np.max(profile_y) > 0:
        profile_y *= 100.0 / np.max(profile_y)
    return SimulatedPattern(
        pattern.two_theta_deg,
        pattern.intensity,
        profile_x,
        profile_y,
        pattern.hkl_labels,
        pattern.d_spacing_a,
        pattern.occupancy_model,
    )
