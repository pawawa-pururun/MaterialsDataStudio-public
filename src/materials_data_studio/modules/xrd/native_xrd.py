"""Optional compiled XRD kernels with the existing Python calculation as fallback."""
from __future__ import annotations

import ctypes
import logging
import math
import sys
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

_POINTER = ctypes.c_void_p
_COUNT = ctypes.c_size_t
_FLOAT = ctypes.c_double
_LOGGER = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def library() -> ctypes.CDLL | None:
    name = "mds_xrd.dll" if sys.platform == "win32" else "libmds_xrd.dylib" if sys.platform == "darwin" else "libmds_xrd.so"
    frozen_mac = sys.platform == "darwin" and getattr(sys, "frozen", False)
    paths = [Path(__file__).resolve().with_name(name)]
    if frozen_mac:
        # The SwiftUI launcher runs the PyInstaller executable as an auxiliary
        # process. Locate the physical Mach-O even if its virtual module path
        # differs from the bundle's Frameworks directory.
        contents = Path(sys.executable).resolve().parent.parent
        bundled = contents / "Frameworks" / "materials_data_studio" / "modules" / "xrd" / name
        if bundled not in paths:
            paths.append(bundled)
    for path in paths:
        try:
            result = ctypes.CDLL(str(path))
            result.mds_diffraction.argtypes = [_COUNT, _POINTER, _POINTER, _COUNT, _COUNT, _POINTER, _FLOAT, _POINTER, _POINTER]
            result.mds_diffraction.restype = None
            result.mds_peak_score.argtypes = [_COUNT, _POINTER, _POINTER, _COUNT, _POINTER, _POINTER, *([_FLOAT] * 7)]
            result.mds_peak_score.restype = _FLOAT
        except (OSError, AttributeError) as error:
            if frozen_mac:
                _LOGGER.warning("Could not load the bundled Rust XRD library from %s: %s", path, error.__cause__ or error)
        else:
            return result
    return None


@lru_cache(maxsize=1)
def _peak_pairs_kernel():
    compiled = library()
    if compiled is None:
        return None
    kernel = getattr(compiled, "mds_peak_pairs", None)
    if kernel is not None:
        kernel.argtypes = [_COUNT, _POINTER, _POINTER, _COUNT, _POINTER, _POINTER, _FLOAT, _POINTER]
        kernel.restype = ctypes.c_bool
    return kernel


def peak_pairs(x, observed, centers, predicted, tolerance):
    if len(x) * len(centers) < 4096:
        return None
    kernel = _peak_pairs_kernel()
    if kernel is None or not np.isfinite(predicted).all() or not np.isfinite(centers).all() or np.any(centers[:-1] > centers[1:]):
        return None
    pairs = np.empty(len(x), dtype=np.int32)
    if not kernel(len(x), x.ctypes.data, observed.ctypes.data, len(centers), centers.ctypes.data,
                  predicted.ctypes.data, tolerance, pairs.ctypes.data):
        return None
    return [(row, col) for row, col in enumerate(pairs.tolist()) if col >= 0]


@lru_cache(maxsize=1)
def _group_reflections_kernel():
    compiled = library()
    kernel = None if compiled is None else getattr(compiled, "mds_group_reflections", None)
    if kernel is not None:
        kernel.argtypes = [_COUNT, _POINTER, _POINTER, _FLOAT, _POINTER, _POINTER]
        kernel.restype = _COUNT
    return kernel


def _miller_families(rows: list[list[int]], hexagonal: bool) -> list[dict]:
    # The first appearance of each absolute permutation determines its order;
    # its lexicographically largest signed index is the representative.
    families: dict[tuple[int, ...], tuple[tuple[int, ...], int]] = {}
    for h, k, ell in rows:
        index = (h, k, -h-k, ell) if hexagonal else (h, k, ell)
        key = tuple(sorted(map(abs, index)))
        representative, count = families.get(key, (index, 0))
        families[key] = (max(representative, index), count + 1)
    return [{"hkl": index, "multiplicity": count} for index, count in families.values()]


def _grouped_pattern(angles, intensities, lengths, hkl, tolerance, threshold, hexagonal):
    kernel = _group_reflections_kernel()
    if kernel is None:
        return None
    starts = np.empty(len(angles) + 1, dtype=np.uintp)
    summed = np.empty_like(angles)
    count = kernel(len(angles), angles.ctypes.data, intensities.ctypes.data,
                   tolerance, starts.ctypes.data, summed.ctypes.data)
    if not count:
        return None
    weights = summed[:count]
    maximum = float(weights.max())
    if not math.isfinite(maximum) or maximum <= 0:
        return None
    weights = weights / maximum * 100
    selected = np.flatnonzero(weights > threshold)
    starts[count] = len(angles)
    hkl_rows = hkl.astype(np.int64)
    first_rows = starts[selected]
    last_rows = starts[selected + 1]
    miller = [
        _miller_families(hkl_rows[first:last].tolist(), hexagonal)
        for first, last in zip(first_rows, last_rows, strict=True)
    ]
    return angles[first_rows], weights[selected], miller, 1 / lengths[first_rows]


def diffraction(structure: Any, wavelength: float, angular_range: tuple[float, float]) -> Any:
    compiled = library()
    if compiled is None:
        return None
    from pymatgen.analysis.diffraction.core import (
        AbstractDiffractionPatternCalculator,
        DiffractionPattern,
        get_unique_families,
    )
    from pymatgen.analysis.diffraction.xrd import ATOMIC_SCATTERING_PARAMS

    lower, upper = (2 * math.sin(math.radians(angle / 2)) / wavelength for angle in angular_range)
    hkl, lengths, _, _ = structure.lattice.reciprocal_lattice_crystallographic.get_points_in_sphere(
        [[0, 0, 0]], [0, 0, 0], upper, zip_results=False,
    )
    valid = (lengths >= lower) & (lengths > 0)
    hkl, lengths = hkl[valid], lengths[valid]
    if not len(lengths) or np.any(wavelength * lengths / 2 > 1):
        return None
    indices = np.lexsort((-hkl[:, 2], -hkl[:, 1], -hkl[:, 0], lengths))
    lengths = np.ascontiguousarray(lengths[indices], dtype=np.float64)
    hkl = np.ascontiguousarray(np.rint(hkl[indices]), dtype=np.float64)
    atoms = []
    for site in structure:
        for species, occupancy in site.species.items():
            coefficients = ATOMIC_SCATTERING_PARAMS.get(species.symbol)
            if coefficients is None:
                return None
            atoms.append([species.Z, *site.frac_coords, occupancy, *(v for pair in coefficients for v in pair)])
    if not atoms:
        return None
    parameters = np.ascontiguousarray(atoms, dtype=np.float64)
    angles = np.empty_like(lengths)
    intensities = np.empty_like(lengths)
    compiled.mds_diffraction(
        len(lengths), hkl.ctypes.data, lengths.ctypes.data, len(parameters), parameters.shape[1],
        parameters.ctypes.data, wavelength, angles.ctypes.data, intensities.ctypes.data,
    )
    if not np.isfinite(intensities).all():
        return None
    # Match the reference's first peak within tolerance and preserve family
    # ordering, including four-index hexagonal reflections.
    tolerance = AbstractDiffractionPatternCalculator.TWO_THETA_TOL
    threshold = AbstractDiffractionPatternCalculator.SCALED_INTENSITY_TOL
    hexagonal = structure.lattice.is_hexagonal()
    if len(lengths) >= 1024:
        grouped = _grouped_pattern(angles, intensities, lengths, hkl, tolerance, threshold, hexagonal)
        if grouped is not None:
            return DiffractionPattern(*grouped)
    positions: list[float] = []
    grouped_intensity: list[float] = []
    ds: list[float] = []
    families: list[list[tuple[int, ...]]] = []
    for angle, intensity, length, (h, k, ell) in zip(
        angles.tolist(), intensities.tolist(), lengths.tolist(), hkl.astype(np.int64).tolist(), strict=True,
    ):
        indices_hkl = (h, k, -h-k, ell) if hexagonal else (h, k, ell)
        group = bisect_left(positions, angle - tolerance)
        if group and abs(abs(positions[group - 1] - angle) - tolerance) < 1e-11:
            return None
        if group < len(positions) and abs(abs(positions[group] - angle) - tolerance) < 1e-11:
            return None
        if group < len(positions) and abs(positions[group] - angle) < tolerance:
            grouped_intensity[group] += intensity
            families[group].append(indices_hkl)
        else:
            positions.append(angle)
            grouped_intensity.append(intensity)
            ds.append(1 / length)
            families.append([indices_hkl])
    maximum = max(grouped_intensity, default=0.)
    if maximum <= 0:
        return None
    x, y, miller, spacing = [], [], [], []
    for position, intensity, family, d in zip(positions, grouped_intensity, families, ds, strict=True):
        normalized = intensity / maximum * 100
        if normalized > threshold:
            x.append(position)
            y.append(normalized)
            miller.append([{"hkl": key, "multiplicity": count} for key, count in get_unique_families(family).items()])
            spacing.append(d)
    return DiffractionPattern(x, y, miller, spacing)
