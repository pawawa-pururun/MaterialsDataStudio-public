"""Bridge to an independently installed GSAS-II, using numeric files only."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import astuple, replace
from pathlib import Path
from threading import Event
from time import monotonic

import numpy as np

from .gsas_worker import SCRIPT
from .peak_fitting.models import (
    FitParameter,
    FitStatistics,
    PeakFitResult,
    PeakReflection,
    ReflectionGroup,
)
from .radiation import CU_ALPHA1, CU_ALPHA2, DOUBLET

CELL = ("a", "b", "c", "alpha", "beta", "gamma")
DEFAULTS = {
    "Radius": 200.0,
    "Shift": 0.0,
    "Transparency": 0.0,
    "DisplaceX": 0.0,
    "DisplaceY": 0.0,
    "U": 1.0,
    "V": 0.0,
    "W": 20.0,
    "X": 0.0,
    "Y": 0.0,
    "Z": 0.0,
    "SH/L": 0.002,
}


def defaults():
    return {
        "geometry": "Debye-Scherrer",
        "values": dict(DEFAULTS),
        "refine": ["Cell"],
        "Background": [0.0],
        "peaks": [],
        "Size model": "isotropic",
        "Size": [10.0],
        "Mustrain model": "isotropic",
        "Mustrain": [1.0],
        "Size axis": [0, 0, 1],
        "Mustrain axis": [0, 0, 1],
        "HStrain": [],
    }


def installation(root="", python="", source=""):
    # Executables and module paths come only from local settings, never from a session.
    if not (python or root):
        raise ValueError("Select a GSAS-II installation or Python environment.")
    base = Path(python or root).expanduser().resolve()
    if base.is_file():
        executable = base
        base = base.parent.parent if base.parent.name in ("bin", "Scripts") else base.parent
    else:
        executable = base / ("python.exe" if os.name == "nt" else "bin/python")
    if not executable.is_file():
        raise ValueError("Python executable not found in the selected environment.")
    folder = Path(source or root or base).resolve()
    for parent in (
        folder,
        folder / "GSAS-II",
        folder.parent if folder.name == "GSASII" else folder,
    ):
        if (parent / "GSASII/GSASIIscriptable.py").is_file():
            return executable, base, str(parent)
    if source:
        raise ValueError("Select the folder containing the GSASII package.")
    return executable, base, ""


_native_paths: list[str] | None = None


def local_paths():
    if _native_paths is not None:
        return list(_native_paths)
    from PySide6.QtCore import QSettings

    settings = QSettings("MaterialsDataStudio", "GSASII")
    return [str(settings.value(key, "")) for key in ("installation", "python", "source")]


def check_installation(options):
    """Resolve the selected engine only from local settings."""
    backend = options.get("backend", "GSAS-II")
    if backend == "FullProf":
        from . import fullprof
        fullprof.installation(*fullprof.local_paths())
    elif backend == "GSAS-II":
        installation(*local_paths())
    else:
        raise ValueError("Unknown refinement engine.")


def write_measurement(path, x, y, weights, *, header="", fmt="%.17g"):
    """Stream the external engines' whitespace-delimited, float64 input."""
    from materials_data_studio.core.native_numeric_text import write_rows

    with path.open("w", encoding="ascii") as stream:
        if header:
            stream.write(header + "\n")
        for start in range(0, len(x), 32768):
            rows = slice(start, start+32768)
            matrix = np.column_stack((x[rows], y[rows], 1 / np.sqrt(weights[rows]))).astype(float, copy=False)
            if not write_rows(stream, matrix, " "):
                np.savetxt(stream, matrix, fmt=fmt)


def execute(paths, payload, x, y, weights, cancel, timeout=3600, progress=None):
    from .peak_fitting.optimizer import FitCancelledError

    if cancel.is_set():
        raise FitCancelledError("Fit cancelled by user.")
    python, base, package = installation(*paths)
    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONPATH", None)
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
    elif "_PYI_APPLICATION_HOME_DIR" in env:
        env.pop("LD_LIBRARY_PATH", None)
    env["CONDA_PREFIX"] = str(base)
    env["PATH"] = os.pathsep.join(
        [str(base / part) for part in (".", "Library/bin", "Scripts", "bin")]
        + [env.get("PATH", "")]
    )
    with tempfile.TemporaryDirectory(prefix="mds-gsas-") as tmp:
        folder = Path(tmp)
        (folder / "input.json").write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
        (folder / "fit.py").write_text(SCRIPT, encoding="utf-8")
        write_measurement(folder / "data.xye", x, y, weights)
        deadline = monotonic() + timeout
        with (
            (folder / "log").open("wb") as log,
            subprocess.Popen(
                [str(python), "-I", "-X", "utf8", "fit.py", package],
                cwd=tmp,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as process,
        ):
            from .engine_monitor import EngineMonitor

            monitor = EngineMonitor("GSAS-II", payload["cycles"], progress,
                                    outer=bool(payload.get("free_axes")), refine=bool(payload["options"]["refine"]))
            monitor.attach(folder / "cycles.jsonl")
            while process.poll() is None:
                monitor.poll(process)
                if cancel.wait(0.1) or monotonic() > deadline:
                    process.kill()
                    if cancel.is_set():
                        raise FitCancelledError("Fit cancelled by user.")
                    raise TimeoutError("GSAS-II timed out.")
        monitor.poll()
        if process.returncode:
            raise ValueError(
                "GSAS-II: " + (folder / "log").read_text(encoding="utf-8", errors="replace")[-1300:]
            )
        summary = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        from .engine_monitor import correlations
        summary["warnings"] = correlations(summary.pop("cov_names", []), summary.pop("covariance", None))
        summary["trace"] = monitor.log()
        with np.load(folder / "result.npz", allow_pickle=False) as output:
            arrays = dict(output)
        if not np.allclose(arrays["x"], x, atol=1e-8, rtol=0) or not all(
            np.isfinite(a).all() for a in arrays.values()
        ):
            raise ValueError("GSAS-II returned invalid data or a different angular grid.")
        return summary, arrays


def probe(paths):
    x = np.linspace(10, 60, 2501)
    y = 100 * np.exp(-(((x - 22.21) / 0.07) ** 2))
    options = defaults()
    options["refine"] = []
    summary, arrays = execute(
        paths,
        dict(
            options=options,
            zero=0.0,
            lam=CU_ALPHA1,
            doublet=False,
            group="P m -3 m",
            cell=[4.0, 4.0, 4.0, 90.0, 90.0, 90.0],
            range=[10.0, 60.0],
            excluded=[],
            cycles=4,
        ),
        x,
        y,
        np.ones_like(y),
        Event(),
        120,
    )
    if not arrays["refs"].size or arrays["y"].max() <= 0:
        raise ValueError("GSAS-II did not calculate a diffraction peak.")
    return summary["version"]


def expanded_flags(flags):
    return (set(flags) - {"Cell"}) | (set(CELL) if "Cell" in flags else set())


def refinement_key(name):
    return name.split(".")[-1] if flag_for(name) == "Cell" else flag_for(name)


def flag_for(name: str) -> str:
    if name.startswith("P") and "." in name:
        name = name.split(".", 1)[1]
    if name in CELL:
        return "Cell"
    if name.startswith("D") and name[1:].isdigit():
        return "HStrain"
    if name.startswith("Peak "):
        return "Peaks"
    return {"zero_shift": "Zero", "wavelength": "Lam"}.get(name, name.split("[")[0])


def seed(options, parameters):
    from copy import deepcopy

    options = deepcopy(options)
    seen = set()
    options["phase_seeds"] = {}
    for key, item in parameters.items():
        if key.startswith("P") and "." in key:
            prefix, label = key.split(".", 1)
            group = flag_for(label)
            if group in ("Size", "Mustrain", "HStrain") or label == "eA":
                options["phase_seeds"].setdefault(prefix, {}).setdefault(
                    "HStrain" if label == "eA" else group, []
                ).append(item.value)
    for key, item in parameters.items():
        value = item.value
        group = flag_for(key)
        if key in options["values"]:
            options["values"][key] = value
        elif group in ("Size", "Mustrain", "Background", "HStrain") and not key.startswith("P"):
            if group not in seen:
                options[group] = []
                seen.add(group)
            options[group].append(value)
        elif key.startswith("Peak "):
            _, i, k = key.split()
            if int(i) <= len(options["peaks"]):
                options["peaks"][int(i) - 1][
                    ["position", "intensity", "sigma²", "gamma"].index(k)
                ] = value
    if options.get("backend") != "FullProf" and "eA" in parameters and options["HStrain"]:
        options["HStrain"].append(parameters["eA"].value)
    return options


def fit(config, cancel, progress=None):
    from .peak_fitting.optimizer import _fit_masks, _weights, constrained_fit_cell

    mask, excluded = _fit_masks(config)
    if mask.sum() < 4 or not np.all(np.diff(config.x) > 0) or not np.isfinite(config.y).all():
        raise ValueError("GSAS-II requires finite data and increasing 2θ.")
    weights = np.ones_like(config.x, dtype=float)
    weights[mask] = _weights(config.y, config, mask)
    p = config.parameters
    cell = constrained_fit_cell(
        config.initial_cell, {k: v.value for k, v in p.items() if k in CELL}, config.crystal_system
    )
    doublet = config.radiation == DOUBLET
    options = config.gsas
    flags = set(options["refine"])
    if doublet:
        flags.discard("Lam")
    else:
        flags.discard("I(L2)/I(L1)")
    incompatible = (
        ("Shift", "Transparency")
        if options["geometry"] == "Debye-Scherrer"
        else ("DisplaceX", "DisplaceY")
    )
    flags.difference_update(incompatible)
    options = {**options, "refine": sorted(flags)}
    if expanded_flags(flags).intersection(CELL) and "HStrain" in flags:
        raise ValueError("Refine Cell and HStrain separately for a single histogram.")
    baseline = (
        np.zeros_like(config.y) if config.current_background is None else config.current_background
    )
    payload: dict = dict(
        options=options,
        group=config.space_group,
        cell=astuple(cell),
        range=config.fit_range,
        excluded=config.excluded_ranges,
        cycles=config.le_bail_cycles,
        doublet=doublet,
        lam=CU_ALPHA1 if doublet else p["wavelength"].value,
        lam2=CU_ALPHA2,
        ratio=config.alpha2_ratio,
        zero=p["zero_shift"].value,
    )
    from .le_bail_phases import current_models

    models = current_models(config, {key: item.value for key, item in p.items()})
    payload["models"] = [{k: m[k] for k in ("group", "system", "cell")} for m in models]
    fullprof = options.get("backend") == "FullProf"
    axes = set(CELL).intersection(flags)
    independent = {k.split(".")[-1] for k in p if k.split(".")[-1] in CELL}
    if axes and independent and independent <= axes:
        payload["options"] = {**options, "refine": sorted((flags - axes) | {"Cell"})}
        axes = set()
    if axes and not fullprof:
        # GSAS-II's native Cell switch refines every independent component.
        # Vary only selected direct-cell parameters outside its profile fit.
        free = []
        for i, model in enumerate(models):
            prefix = f"P{i+1}." if i else ""
            for j, axis in enumerate(CELL):
                if axis in axes and prefix + axis in p:
                    linked = [j]
                    if axis == "a" and model["system"] in ("hexagonal", "tetragonal", "trigonal", "cubic", "rhombohedral"):
                        linked = [0, 1, 2] if model["system"] in ("cubic", "rhombohedral") or prefix+"alpha" in p else [0, 1]
                    if axis == "alpha" and prefix+"beta" not in p and model["system"] in ("trigonal", "rhombohedral"):
                        linked = [3, 4, 5]
                    free.append((i, linked))
        payload["free_axes"] = free
        payload["options"] = {**options, "refine": sorted(flags - axes)}

    if fullprof:
        from .fullprof import execute as run
        from .fullprof import local_paths as paths
    else:
        run, paths = execute, local_paths
    kwargs = {"progress": progress} if progress else {}
    summary, data = run(
        paths(), payload, config.x, config.y - baseline, weights, cancel or Event(), **kwargs
    )
    params = {
        k: replace(v, refine=False, standard_error=None, status="Fixed")
        for k, v in p.items()
        if k in (*CELL, "wavelength", "zero_shift") or (k.startswith("P") and "." in k)
    }
    values = summary["params"]
    for key, value in zip(CELL, summary["cell"], strict=True):
        if key in params:
            params[key].value = value
            params[key].refine = key in expanded_flags(flags)
            if params[key].refine:
                params[key].standard_error = summary.get("cell_errors", {}).get(key)
    for name, value in values.items():
        key = str({"Zero": "zero_shift", "Lam": "wavelength", "Lam1": "wavelength"}.get(name, name))
        if (
            key.startswith("P")
            and "." in key
            and key.split(".", 1)[1] in CELL
            and key not in params
        ):
            continue
        if key not in params:
            params[key] = FitParameter(key, value, -1e15, 1e15)
        item = params[key]
        item.value = value
        if name.split(".")[-1].startswith("Size["):
            item.unit = "µm"
        item.refine = (
            refinement_key(name) in expanded_flags(flags)
            or (name.startswith("D") and name[1:].isdigit() and "HStrain" in flags)
            or (name.startswith("Peak ") and "Peaks" in flags)
        )
    for item in params.values():
        if item.refine:
            item.status = "Refined"
    groups = []
    for i, (row, width) in enumerate(zip(data["refs"], data["widths"], strict=True), 1):
        hkl = (int(row[0]), int(row[1]), int(row[2]))
        d, pos, intensity = map(float, row[[4, 5, 8]])
        model = models[int(data["phase_indices"][i - 1])] if "phase_indices" in data else models[0]
        reflection = PeakReflection(model["id"], model["name"], hkl, (hkl,), pos, d, intensity)
        groups.append(
            ReflectionGroup(
                i,
                model["id"],
                model["name"],
                (reflection,),
                pos,
                d,
                intensity,
                pos,
                d,
                intensity,
                float(width),
                status="FullProf intensity" if fullprof else "GSAS-II Fobs²",
            )
        )
    calculated = data["y"] + baseline
    if not np.isfinite(calculated[mask]).all():
        raise ValueError("Incomplete calculated intensities inside fit range")
    outside = ~(mask | excluded)
    calculated[outside] = np.nan
    residual = config.y - calculated
    weighted = residual * np.sqrt(weights)
    denom = np.linalg.norm(config.y[mask] * np.sqrt(weights[mask]))
    if not denom:
        raise ValueError("No observed intensity in range.")
    info = ", ".join(f"{k}={v:.7g}" for k, v in values.items())
    accounting = (f"FullProf cycles {summary['cycles'] or 'unavailable'} · Evaluations {summary.get('evaluations', 1)}"
                  if fullprof else f"Le Bail {summary.get('extracted', config.le_bail_cycles)}")
    if not fullprof and summary.get("refined"):
        accounting += f" · Refinement {summary['cycles'] or 'unavailable'}"
    message = f"{summary['version']} · {accounting} · {summary['message']}\n{info}"
    trace = summary.get("trace", "")
    if trace:
        message += "\n" + trace
    stats = FitStatistics(
        summary["converged"],
        message,
        int(mask.sum()),
        summary["count"],
        len(groups),
        len(groups),
        int(excluded.sum()),
        float(np.sum(residual[mask] ** 2)),
        float(np.sqrt(np.mean(residual[mask] ** 2))),
        float(np.abs(residual[mask]).sum() / np.abs(config.y[mask]).sum()),
        float(np.linalg.norm(weighted[mask]) / denom),
        None,
        summary.get("evaluations", summary["cycles"]),
        summary["cycles"],
    )
    return PeakFitResult(
        params,
        groups,
        config.x,
        config.y,
        calculated,
        data["bg"] + baseline,
        residual,
        weighted,
        mask,
        excluded,
        stats,
        warnings=summary.get("warnings", []),
    )
