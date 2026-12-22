"""Optional compiled XRD kernels with the existing Python calculation as fallback."""
from __future__ import annotations

import ctypes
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


@lru_cache(maxsize=1)
def library() -> ctypes.CDLL | None:
    name = "mds_xrd.dll" if sys.platform == "win32" else "libmds_xrd.dylib" if sys.platform == "darwin" else "libmds_xrd.so"
    try:
        result = ctypes.CDLL(str(Path(__file__).resolve().with_name(name)))
        result.mds_diffraction.argtypes = [_COUNT, _POINTER, _POINTER, _COUNT, _COUNT, _POINTER, _FLOAT, _POINTER, _POINTER]
        result.mds_diffraction.restype = None
        result.mds_peak_score.argtypes = [_COUNT, _POINTER, _POINTER, _COUNT, _POINTER, _POINTER, *([_FLOAT] * 7)]
        result.mds_peak_score.restype = _FLOAT
    except (OSError, AttributeError):
        return None
    return result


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

@lru_cache(maxsize=4)
def _kernel(name, args):
    fn = getattr(library(), name, None)
    if fn is not None:
        fn.argtypes = args
        fn.restype = None
    return fn


def profile_matrix(x, centers, secondary, ratio, width, eta):
    if (x.ndim != 1 or centers.ndim != 1 or x.size * centers.size < 2048 or
            not 0 < width < np.inf or not 0 <= eta <= 1 or not np.isfinite(centers).all()):
        return None
    fn = _kernel("mds_profiles", (_COUNT, _POINTER, _COUNT, _POINTER, _POINTER, _FLOAT, _FLOAT, _FLOAT, _POINTER))
    if fn is None:
        return None
    axis, a, b = (np.require(v, dtype=np.float64, requirements=["C", "A"]) for v in (x, centers, secondary))
    if a.shape != b.shape:
        return None
    result = np.empty((a.size, axis.size))
    fn(axis.size, axis.ctypes.data, a.size, a.ctypes.data, b.ctypes.data, ratio, width, eta, result.ctypes.data)
    return result


def broaden(x, centers, intensity, widths, out):
    if (not len(centers) or not x.size or out.shape != x.shape or x.ndim != 1 or x[-1] < x[0]
            or any(v.dtype != np.float64 or not v.flags.c_contiguous or not v.flags.aligned for v in (x, out))
            or not out.flags.writeable):
        return False
    fn = _kernel("mds_broaden", (_COUNT, _POINTER, _COUNT, _POINTER, _POINTER, _POINTER, _POINTER))
    if fn is None:
        return False
    a, y, w = (np.require(v, dtype=np.float64, requirements=["C", "A"]) for v in (centers, intensity, widths))
    if a.ndim != 1 or a.shape != y.shape or a.shape != w.shape or not np.isfinite(a).all() or not np.isfinite(w).all():
        return False
    if any(np.shares_memory(out, source) for source in (x, a, y, w)):
        return False
    fn(x.size, x.ctypes.data, a.size, a.ctypes.data, y.ctypes.data, w.ctypes.data, out.ctypes.data)
    return True


def scale_grid(scorer, cards, settings, grid):
    fn = _kernel("mds_scale_grid", (_COUNT, _POINTER, _POINTER, _COUNT, _POINTER, _POINTER,
                                   *([_FLOAT] * 6), _POINTER, _COUNT, _POINTER, _COUNT, _POINTER))
    if (fn is None or not cards or not grid.size or scorer.x.shape != scorer.intensity.shape
            or any(v.dtype != np.float64 or v.ndim != 1 or not v.flags.c_contiguous or not v.flags.aligned
                   for v in (grid, scorer.x, scorer.intensity))):
        return None
    offsets = np.cumsum([0, *(len(d) for d, _ in cards)], dtype=np.uintp)
    ds = np.concatenate([d for d, _ in cards], dtype=np.float64)
    intensity = np.concatenate([y for _, y in cards], dtype=np.float64)
    if any(d.shape != y.shape or d.ndim != 1 for d, y in cards):
        return None
    values = np.empty((len(cards), grid.size))
    fn(len(scorer.x), scorer.x.ctypes.data, scorer.intensity.ctypes.data,
       len(ds), ds.ctypes.data, intensity.ctypes.data, settings.wavelength, settings.lower, settings.upper,
       settings.zero_shift, settings.resolution, settings.tolerance, grid.ctypes.data, grid.size,
       offsets.ctypes.data, len(cards), values.ctypes.data)
    return values

@lru_cache(maxsize=1)
def _residual_kernel():
    fn = getattr(library(), "mds_residual", None)
    if fn is not None:
        fn.argtypes = [_COUNT, _POINTER, _POINTER, _COUNT, _POINTER, _POINTER, _POINTER]
        fn.restype = ctypes.c_bool
    return fn


def weighted_residual(calculated, mask, observed, root_weights):
    if (calculated.size >= 32768 and calculated.shape == mask.shape and mask.dtype == np.bool_
            and mask.flags.c_contiguous and observed.shape == root_weights.shape
            and all(v.dtype == np.float64 and v.flags.c_contiguous and v.flags.aligned
                    for v in (calculated, observed, root_weights))):
        fn = _residual_kernel()
        if fn is not None:
            result = np.empty_like(observed)
            if fn(mask.size, calculated.ctypes.data, mask.ctypes.data, observed.size, observed.ctypes.data,
                  root_weights.ctypes.data, result.ctypes.data):
                return result
    residual = calculated[mask]
    residual -= observed
    residual *= root_weights
    return residual
