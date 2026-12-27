"""FullProf.2k profile matching in an isolated batch directory.

FullProf extracts integrated intensities (Jbt=2) for each trial. MDS varies
the physical parameters outside the program to support coupled constraints
and terms without a one-to-one PCR codeword.
"""

import subprocess
import tempfile
import time
from pathlib import Path
from threading import Event
from typing import Any, cast

import numpy as np

from .gsas import defaults, expanded_flags, flag_for, refinement_key, write_measurement
from .le_bail_phases import AXES

_native_paths: list[str] | None = None


def local_paths():
    if _native_paths is not None:
        return list(_native_paths)
    from PySide6.QtCore import QSettings

    return [str(QSettings("MaterialsDataStudio", "FullProf").value("installation", ""))]


def installation(folder):
    if not folder:
        raise ValueError("Select the FullProf Suite installation folder.")
    path = Path(folder).expanduser()
    for name in ("fp2k.exe", "fp2k"):
        if (path / name).is_file():
            return (path / name).resolve()
    raise ValueError("fp2k not found in the selected folder.")


def probe(paths):
    x = np.linspace(10.0, 60.0, 2501)
    options = defaults()
    options["refine"] = []
    cfg = dict(
        options=options,
        lam=1.540598,
        zero=0.0,
        doublet=False,
        cycles=5,
        range=[10.0, 60.0],
        excluded=[],
        models=[dict(cell=[4.0, 4.0, 4.0, 90.0, 90.0, 90.0], group="P m -3 m", system="cubic")],
    )
    info, result = execute(
        paths, cfg, x, 100 * np.exp(-(((x - 22.21) / 0.07) ** 2)), np.ones_like(x), Event()
    )
    if result["y"].max() <= 0:
        raise ValueError("No calculated intensity")
    return info["version"]


def coefficients(cfg):
    import gemmi

    opt = cfg["options"]
    vals = opt["values"]
    if not isinstance(cfg["cycles"], int) or cfg["cycles"] < 1 or not vals["Radius"] > 0:
        raise ValueError("Invalid FullProf cycle count or radius")
    keys = (
        ("Shift", "Transparency")
        if opt["geometry"] == "Bragg-Brentano"
        else ("DisplaceX", "DisplaceY")
    )
    p = {key: vals[key] for key in (*keys, "U", "V", "W", "X", "Y", "Z", "SH/L")}
    p["Zero"] = cfg["zero"]
    if cfg["doublet"]:
        p["I(L2)/I(L1)"] = cfg["ratio"]
    else:
        p["Lam"] = cfg["lam"]
    for i, m in enumerate(cfg["models"]):
        sg = gemmi.SpaceGroup(m["group"])
        for k, v in zip(AXES, m["cell"], strict=True):
            if (
                sg.crystal_system_str() == "triclinic"
                or k == "a"
                or (k == "b" and m["system"] in ("monoclinic", "orthorhombic"))
                or (k == "c" and m["system"] != "cubic" and sg.ext != "R")
                or (k == "beta" and m["system"] == "monoclinic")
                or (k == "alpha" and sg.ext == "R")
            ):
                p[f"P{i + 1}.{k}"] = v
    for key in ("Background", "Size", "Mustrain", "HStrain"):
        vector = opt[key]
        if key == "HStrain":
            vector = vector or [0.0] * 6
            if len(vector) != 6:
                raise ValueError("FullProf HStrain: D11,D22,D33,D12,D13,D23")
        if key in ("Size", "Mustrain"):
            count = {"isotropic": 1, "uniaxial": 2, "ellipsoidal": 6, "generalized": 15}[
                opt[key + " model"]
            ]
            if key == "Mustrain" and count == 15 and not vector:
                vector = [1.0, 1.0, 1.0] + [0.0] * 12
            if len(vector) != count:
                raise ValueError(f"{key}: {count} components required")
        for j, value in enumerate(vector):
            p[f"{key}[{j}]"] = value
    for i, peak in enumerate(opt["peaks"], 1):
        p.update(
            {
                f"Peak {i} {k}": v
                for k, v in zip(("position", "intensity", "sigma²", "gamma"), peak, strict=True)
            }
        )
    if any(not isinstance(v, (float, int, np.number)) or not np.isfinite(v) for v in p.values()):
        raise ValueError("FullProf requires finite numeric parameters")
    return p


def corrected_cell(model, p, i):
    from dataclasses import astuple

    import gemmi

    from .cif_backend import UnitCell
    from .peak_fitting.optimizer import constrained_fit_cell

    values = {k: p[f"P{i + 1}.{k}"] for k in AXES if f"P{i + 1}.{k}" in p}
    cell = astuple(constrained_fit_cell(UnitCell(*model["cell"]), values, model["system"]))
    base = gemmi.UnitCell(*cell)
    d = [p[f"HStrain[{j}]"] for j in range(6)]
    if not any(d):
        return base, cell
    g = np.asarray(base.reciprocal_metric_tensor().as_mat33())
    a, b, c, u, v, w = d
    metric = g + np.array([[a, u / 2, v / 2], [u / 2, b, w / 2], [v / 2, w / 2, c]])
    symmetry = gemmi.SpaceGroup(model["group"]).operations()
    rotations = [np.array(op.rot) / op.DEN for op in symmetry.sym_ops]
    metric = np.mean([r @ metric @ r.T for r in rotations], axis=0)
    direct = np.linalg.inv(metric)
    lengths = np.sqrt(np.diag(direct))
    angles = [
        np.degrees(np.arccos(direct[j, k] / lengths[j] / lengths[k]))
        for j, k in ((1, 2), (0, 2), (0, 1))
    ]
    return gemmi.UnitCell(*lengths, *angles), cell


def width(key, p, options, cell, hkl):
    model = options[key + " model"]
    v = [value for name, value in p.items() if name.startswith(key + "[")]
    if model == "isotropic":
        return v[0]
    basis = np.asarray(cell.frac.mat).T
    n = basis @ hkl
    n /= np.linalg.norm(n)
    if model == "uniaxial":
        axis = basis @ options[key + " axis"]
        cos2 = (n @ axis) ** 2 / (axis @ axis)
        return (
            1 / np.sqrt((1 - cos2) / v[0] ** 2 + cos2 / v[1] ** 2)
            if key == "Size"
            else np.sqrt((1 - cos2) * v[0] ** 2 + cos2 * v[1] ** 2)
        )
    if model == "ellipsoidal":
        a, b, c, u, t, w = v
        return np.linalg.norm(np.array([[a, u, t], [u, b, w], [t, w, c]]) @ n)
    h, k, ell = n
    terms = [
        h**4,
        k**4,
        ell**4,
        h * h * k * k,
        h * h * ell * ell,
        k * k * ell * ell,
        h**3 * k,
        h**3 * ell,
        k**3 * h,
        k**3 * ell,
        ell**3 * h,
        ell**3 * k,
        h * h * k * ell,
        h * k * k * ell,
        h * k * ell * ell,
    ]
    return np.sqrt(max(0.0, np.dot(v, terms)))


def background(p, x, limits):
    coeff = [v for k, v in p.items() if k.startswith("Background[")]
    lo, hi = limits
    bg = np.polynomial.chebyshev.chebval(2 * (x - lo) / (hi - lo) - 1, coeff)
    for key in p:
        if key.endswith(" position"):
            from scipy.special import voigt_profile

            prefix = key.removesuffix("position")
            bg += p[prefix + "intensity"] * voigt_profile(
                x - p[key], np.sqrt(p[prefix + "sigma²"]) / 100, p[prefix + "gamma"] / 200
            )
    return bg


def batch(folder, exe, cfg, p, x, y, weights, cancel, deadline):
    import gemmi

    opt = cfg["options"]
    lam = p.get("Lam", cfg["lam"])
    ratio = p.get("I(L2)/I(L1)", 0.0)
    lam2 = cfg["lam2"] if cfg["doublet"] else lam
    const = 0.09 / (np.pi * opt["values"]["Radius"])

    def shift(xx):
        angle = np.radians(xx)
        if "Shift" in p:
            return p["Zero"] - const * (
                4 * p["Shift"] * np.cos(angle / 2) + 100 * p["Transparency"] * np.sin(angle)
            )
        return p["Zero"] - 2 * const * (
            p["DisplaceX"] * np.cos(angle) + p["DisplaceY"] * np.sin(angle)
        )

    grid = x - shift(x)
    if np.any(np.diff(grid) <= 0):
        raise ValueError("Invalid FullProf angular grid")
    bg = background(p, x, cfg["range"])
    write_measurement(
        folder / "fit.dat", grid, y - bg, weights, fmt="%.18e",
        header="XYDATA\nINTER 1 1 0 0\n!\n!\n!\n!",
    )
    lo, hi = np.interp(cfg["range"], x, grid)
    split = bool(
        p["Z"]
        or "Z" in opt["refine"]
        or opt["Size model"] != "isotropic"
        or opt["Mustrain model"] != "isotropic"
    )
    parts = []
    cells = []
    lines = []
    for i, m in enumerate(cfg["models"]):
        cell, base = corrected_cell(m, p, i)
        cells.append(base)
        sg = gemmi.SpaceGroup(m["group"])
        limit = lam / (2 * np.sin(np.radians(hi / 2)))
        if not limit > 0 or cell.volume / limit**3 > 150000:
            raise ValueError("Check cell size and fit range")
        indices = gemmi.make_miller_array(cell, sg, limit, unique=True) if split else [(1, 0, 0)]
        for hkl in indices:
            theta = np.arcsin(lam / (2 * cell.calculate_d(hkl))) if split else 0.0
            if split and np.degrees(2 * theta) < lo - 1:
                continue
            parts.append(i)
            n = len(parts)
            if split:
                (folder / f"fit{n}.hkl").write_text(
                    "MDS\n 1 0 0\n" + " ".join(map(str, hkl)) + " 1 1.0\n", encoding="ascii"
                )
            size = width("Size", p, opt, cell, hkl)
            strain = width("Mustrain", p, opt, cell, hkl)
            if size <= 0 or strain < 0:
                raise ValueError("Check size and strain")
            u, v, w = [p[k] * 8 * np.log(2) / 10000 for k in "UVW"]
            lx = p["Y"] / 100 + np.degrees(4 * strain * 1e-6)
            ly = (p["X"] + p["Z"] * np.cos(theta)) / 100 + np.degrees(0.9 * lam / (size * 10000))
            sh = p["SH/L"] / 2
            lines.extend(
                [
                    f"Phase{n}",
                    f"0 0 0 0 0 1 2 {2 if split else 0} 0 0 0 0 0 7 0",
                    sg.hm,
                    "1 0 0 0 0 0 0",
                    "0 0 0 0 0 0",
                    f"{u} {v} {w} {lx} {ly} 0 0 0",
                    "0 0 0 0 0 0 0",
                    " ".join(map(str, cell.parameters)),
                    "0 0 0 0 0 0",
                    f"0 0 0 0 0 0 {sh} {sh}",
                    "0 0 0 0 0 0 0 0",
                ]
            )
    if not parts or len(parts) > 99:
        raise ValueError(
            "FullProf requires 1–99 profile blocks. Narrow the range for directional widths or Z."
        )
    exclusions = [" ".join(map(str, np.interp(interval, x, grid))) for interval in cfg["excluded"]]
    header = [
        "COMM MDS",
        f"0 7 {len(parts)} 0 {len(exclusions)} 0 0 1 0 0 1 0 0 0 0 0 0 0 0",
        "0 0 1 0 2 0 4 0 0 1 10 1 1 2 0 0 0",
        f"{lam} {lam2} {ratio} 35 15 0.9 0 90 0",
        f"{cfg['cycles']} 0.01 1 1 1 1 {lo} {np.median(np.diff(grid))} {hi} 0 0",
        *exclusions,
        "0",
        "0 0 0 0 0 0 0 0 0",
        "0 0 0 0 0 0",
        "0 0 0 0 0 0",
    ]
    (folder / "fit.pcr").write_text("\n".join(header + lines) + "\n", encoding="ascii")
    monitor = cfg.get("_monitor")
    if monitor:
        monitor.attach(folder / "fit.log")
    with (
        (folder / "console").open("wb") as log,
        subprocess.Popen(
            [str(exe), "fit", "fit", "y"],
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc,
    ):
        while proc.poll() is None:
            if monitor:
                monitor.poll(proc)
            if cancel.wait(0.04) or time.monotonic() > deadline:
                proc.kill()
                if cancel.is_set():
                    from .peak_fitting.optimizer import FitCancelledError

                    raise FitCancelledError("Fit cancelled by user.")
                raise TimeoutError("FullProf batch timeout")
    if monitor:
        monitor.poll()
    console = (folder / "console").read_text(errors="replace")
    log = (
        (folder / "fit.log").read_text(errors="replace")
        if (folder / "fit.log").exists()
        else console
    )
    if proc.returncode or "Normal end" not in log:
        raise ValueError("FullProf: " + log[-650:])
    version = next(
        (line.strip(" *=>") for line in console.splitlines() if "Version" in line), "FullProf"
    )
    profile = (folder / "fit.prf").read_text(errors="replace").splitlines()
    start = next(j for j, line in enumerate(profile) if "Yobs" in line) + 1
    points = np.array(
        [
            line.split()[:3]
            for line in profile[start:]
            if len(line.split()) >= 3 and "(" not in line[:20]
        ],
        float,
    )
    idx = np.searchsorted(grid, points[:, 0] - 0.0001)
    if (
        idx.max() >= len(x)
        or len(set(idx)) != len(idx)
        or not np.allclose(grid[idx], points[:, 0], atol=0.00011, rtol=0)
    ):
        raise ValueError("FullProf changed the 2θ grid")
    calculated = np.full_like(x, np.nan, dtype=float)
    calculated[idx] = points[:, 2] + bg[idx]
    refs = []
    widths = []
    ids = []
    for j, i in enumerate(parts, 1):
        rows = (folder / f"fit{j}.hkl").read_text().splitlines()[2:]
        for line in rows:
            if not line.strip():
                continue
            h, k, ell, mult, area, err, pos, w = map(float, line.split()[:8])
            d = lam / (2 * np.sin(np.radians(pos / 2)))
            refs.append([h, k, ell, mult, d, pos + shift(pos), 0, 0, area, err])
            widths.append(w)
            ids.append(i)
    if set(ids) != set(range(len(cells))):
        raise ValueError("No FullProf reflections for one or more phases")
    return (
        version,
        cells,
        dict(y=calculated, bg=bg, refs=np.array(refs), widths=widths, phase_indices=ids,
             batch_cycles=monitor.cycle if monitor else 0, evaluation=monitor.trial if monitor else 0),
        "Convergence reached" in log,
    )


def execute(paths, cfg, x, y, weights, cancel, progress=None) -> tuple[dict, dict]:
    from scipy.optimize import least_squares

    from .engine_monitor import EngineMonitor, correlations

    exe = installation(*paths)
    p = coefficients(cfg)
    flags = cfg["options"]["refine"]
    names = [key for key in p if refinement_key(key) in expanded_flags(flags)]
    mask = (x >= cfg["range"][0]) & (x <= cfg["range"][1])
    for lo, hi in cfg["excluded"]:
        mask &= (x < lo) | (x > hi)
    deadline = time.monotonic() + 3600
    count = 0
    monitor = EngineMonitor("FullProf", cfg["cycles"], progress, outer=bool(names))
    cfg = {**cfg, "_monitor": monitor}
    cache = {}

    def evaluate(vector):
        nonlocal count
        p.update(zip(names, vector, strict=True))
        key = vector.tobytes()
        if key in cache:
            return cache[key]
        count += 1
        monitor.trial = count
        monitor.report("Starting batch")
        with tempfile.TemporaryDirectory(prefix="mds-fp-") as tmp:
            result = batch(Path(tmp), exe, cfg, p, x, y, weights, cancel, deadline)
        # Keep the base evaluation throughout finite differencing. The final
        # accepted vector often matches it, saving one entire process launch.
        if len(cache) >= 2:
            cache.pop(next(reversed(cache)))
        cache[key] = result
        return result

    observed, root_weights = y[mask], np.sqrt(weights[mask])

    def residual(vector):
        diff = evaluate(vector)[2]["y"][mask] - observed
        if not np.isfinite(diff).all():
            raise ValueError("FullProf did not return the measured points in range")
        return diff * root_weights

    initial = np.array([p[key] for key in names], float)

    def jac(vector):
        base = residual(vector)
        accepted = cache[vector.tobytes()]
        cache.clear()
        cache[vector.tobytes()] = accepted
        changes = []
        for i, key in enumerate(names):
            trial = vector.copy()
            step = max(
                abs(trial[i]) * 1e-4,
                {
                    "Zero": 0.001,
                    "Shift": 1,
                    "DisplaceX": 1,
                    "DisplaceY": 1,
                    "Transparency": 0.01,
                    "Mustrain": 1,
                    "HStrain": 1e-6,
                    "SH/L": 0.0001,
                }.get(flag_for(key), 0.001),
            )
            if flag_for(key) in ("Cell", "Lam"):
                step = max(abs(trial[i]) * 1e-5, 1e-5)
            trial[i] += step
            changes.append((residual(trial) - base) / step)
        return np.column_stack(changes)

    solution = None
    if names:
        lower = [
            1e-10
            if key in ("Lam", "W", "SH/L", "I(L2)/I(L1)")
            or key.endswith(("sigma²", "gamma"))
            or (key.startswith("Size[") and key[5] in "012")
            else -np.inf
            for key in names
        ]
        solution = least_squares(
            residual,
            initial,
            jac=cast(Any, jac),
            bounds=(lower, np.inf),
            x_scale="jac",
            max_nfev=max(4, cfg["cycles"]),
            ftol=1e-5,
            xtol=1e-6,
        )
    version, cells, data, ok = evaluate(solution.x if solution is not None else initial)
    output = {k: v for k, v in p.items() if not k.startswith("P1.")}
    warnings = []
    if solution is not None and len(names) > 1:
        try:
            # Use the already evaluated weighted Jacobian, never rerun the fit.
            _, singular, vt = np.linalg.svd(solution.jac, full_matrices=False)
            if len(singular) == len(names) and singular[-1] > singular[0] * max(solution.jac.shape) * np.finfo(float).eps:
                basis = vt.T / singular
                warnings = correlations(names, basis @ basis.T)
            else:
                warnings = ["Parameter correlations unavailable: rank-deficient Jacobian."]
        except np.linalg.LinAlgError:
            warnings = ["Parameter correlations unavailable: Jacobian decomposition failed."]
    converged = ok and (solution is None or solution.success)
    monitor.trial = data.get("evaluation", count)
    monitor.report("Converged" if converged else "Not converged")
    return dict(
        version="FullProf · " + version,
        cell=cells[0],
        params=output,
        count=len(names),
        cycles=data.get("batch_cycles", 0),
        evaluations=count,
        trace=monitor.log(),
        warnings=warnings,
        message="Jbt=2 · " + (solution.message if solution is not None else "intensity extraction"),
        converged=converged,
    ), data
