"""Native graph analysis forms backed by the desktop fit and command services."""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from materials_data_studio.tools.command_engine import CommandEngine
from materials_data_studio.tools.command_services import DocumentServices
from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_fit import MODELS, quick_fit, trace_values
from materials_data_studio.tools.graph_fit_result import fit_state
from materials_data_studio.tools.graph_signal_analysis import PROCESSING
from materials_data_studio.tools.graph_statistics import STATISTICS

# Use the same method order as the corresponding desktop forms.
_OPERATIONS = {
    "ttest": ("T-Test", ("One sample", "Independent samples", "Paired samples")),
    **STATISTICS,
    "smooth": ("Smooth", ("Binomial", "Boxcar", "Savitzky-Golay order 2", "Savitzky-Golay order 4")),
    "differentiate": ("Differentiate", ("Gradient",)),
    "integrate": ("Integrate", ("Cumulative trapezoid",)),
    "fft": ("FFT", ("Complex", "Real part", "Magnitude", "Magnitude squared", "Phase")),
    **PROCESSING,
}
_PARAMETERS = {
    "line": "c0 c1",
    "gauss": "baseline amplitude center width",
    "lor": "baseline amplitude center width",
    "Voigt": "baseline area center sigma gamma",
    "exp": "baseline amplitude tau",
    "dblexp": "baseline amplitude1 tau1 amplitude2 tau2",
    "dblexp_peak": "baseline amplitude decay_tau rise_tau onset",
    "sin": "baseline amplitude angular_frequency phase",
    "HillEquation": "baseline amplitude half_maximum hill_exponent",
    "Sigmoid": "baseline amplitude center width",
    "Power": "baseline amplitude power",
    "LogNormal": "baseline amplitude center log_width",
    "Log": "baseline amplitude",
}


def parameters(model: str) -> list[str]:
    if match := re.fullmatch(r"poly(?:_XOffset)?:(10|[2-9])", model):
        return [f"c{i}" for i in range(int(match[1]) + 1)]
    if model not in MODELS:
        raise ValueError("Unknown Quick Fit model.")
    return _PARAMETERS[model.removesuffix("_XOffset")].split()


def catalogue() -> dict[str, Any]:
    return {
        "operations": [
            {"id": key, "title": title, "methods": list(methods), "statistics": key in STATISTICS or key == "ttest"}
            for key, (title, methods) in _OPERATIONS.items()
        ],
        "parameters": {model: parameters(model) for model in MODELS},
    }


@dataclass
class AnalysisChange:
    state: GraphState
    title: str
    preview: dict[str, Any]


def _finite(value: Any) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Enter a finite value.")
    return result


def _range(request: dict[str, Any], key: str) -> tuple[float, float] | None:
    bounds = request.get(key)
    if not bounds:
        return None
    low, high = (_finite(value) for value in bounds)
    if low >= high:
        raise ValueError("Minimum must be less than maximum.")
    return low, high


def _fit(doc: EditableGraphDocument, graph: str, request: dict[str, Any],
         cancel: Callable[[], bool] | None) -> AnalysisChange:
    trace, model = request["trace"], request["model"]
    expected = parameters(model)
    if not graph or not any(t.name == trace for t in doc.graph(graph).traces):
        raise ValueError("Select a trace in an individual graph.")
    x, y, sigma = trace_values(doc, graph, trace)
    if request.get("weighted") and sigma is None:
        raise ValueError("Choose a trace with Y-error bars to use uncertainty weights.")
    mask = None
    if path := request.get("mask"):
        wave = doc.render_source().wave(path)
        if wave is None:
            raise ValueError("Select a valid mask wave.")
        mask = wave.data
    lo, hi = _range(request, "limits") or (None, None)
    initial = [_finite(value) for value in request.get("initial", [])]
    held = tuple(request.get("held", []))
    if held and not initial:
        raise ValueError("Enter initial coefficients to hold a parameter fixed.")
    result = quick_fit(x, y, model, lo, hi, sigma if request.get("weighted") else None, cancel,
                       initial_values=initial or None, held=held, selected=mask, curve_range=_range(request, "extent"))
    if list(result.parameters) != expected:
        raise ValueError("The model parameter order has changed.")
    if not np.isfinite(result.residual).all():
        raise ValueError("The fitted residuals must be finite.")
    after = fit_state(doc, graph, trace, result, request.get("report") is True)
    # Only the preview is thinned. The committed residual waves retain every selected point.
    points = np.linspace(0, result.count - 1, min(result.count, 1200), dtype=int)
    return AnalysisChange(after, f"Curve Fitting: {model}", {
        "summary": result.summary(), "coefficients": list(result.values),
        "residualX": result.data_x[points].tolist(), "residualY": result.residual[points].tolist(),
        "residualCount": result.count,
    })


def _command(doc: EditableGraphDocument, request: dict[str, Any]) -> tuple[str, str]:
    kind = request["operation"]
    method = int(request.get("method", 0))
    if kind not in _OPERATIONS or not 0 <= method < len(_OPERATIONS[kind][1]):
        raise ValueError("Choose an operation and method.")
    source = doc.render_source()
    waves = {wave.igor_path for wave in source.waves}
    names = request["inputs"]
    if not names or any(name not in waves or any(c in name for c in "'\r\n;") for name in names):
        raise ValueError("Select input waves with valid names.")
    args = ",".join(":".join(part if re.fullmatch(r"[A-Za-z_]\w*", part) else f"'{part}'"
                            for part in path.split(":")) for path in names)
    count = int(request.get("count", 2000 if kind == "resample" else 201))
    if not 1 <= count <= 1_000_000:
        raise ValueError("Choose a valid point count.")
    if kind in {"smooth", "integrate", "differentiate", "fft"} and len(names) != 1:
        raise ValueError("Select one input wave.")
    if kind == "smooth":
        end = int(request.get("endpoint", 0))
        if not 0 <= end <= 3 or count > 32767:
            raise ValueError("Choose valid smoothing settings.")
        options = ("", "/B", "/S=2", "/S=4")[method]
        return f"Smooth{options}/E={end} {count},{args}", names[0]
    dest = request["destination"].strip()
    if not re.fullmatch(r"[A-Za-z_]\w*", dest):
        raise ValueError("Use a wave name starting with a letter or underscore.")
    dest = "root:" + dest
    suffixes = {"average": ("", "_sd", "_sem"), "poly2d": ("", "_residual", "_coef"),
                "gauss2d": ("", "_residual", "_coef")}.get(kind, ("",))
    if any(dest + suffix in waves for suffix in suffixes):
        raise ValueError("The output wave already exists. Choose another name.")
    if kind in {"integrate", "differentiate"}:
        return f"{kind.title()}/D={dest} {args}", dest
    if kind == "fft":
        return f"FFT/DEST={dest}/OUT={method + 1} {args}", dest
    flags = f"/KIND={kind}/METH={method}/DEST={dest}/N={count}"
    if kind in PROCESSING:
        remove_dc = "/NODC" if kind == "correlate" and request.get("removeDC") else ""
        return f"MDSProcess{flags}{remove_dc} {args}", dest
    alpha = _finite(request.get("alpha", 0.05))
    tail = int(request.get("tail", 4))
    if not 0 < alpha < 1 or tail not in {1, 2, 4}:
        raise ValueError("Choose a significance level between 0 and 1.")
    stats = f"/ALPH={alpha}/TAIL={tail}"
    if request.get("table", True):
        if any(t.name == dest.rsplit(":", 1)[-1] + "Table" for t in source.table_definitions):
            raise ValueError("The output table already exists. Choose another name.")
        stats += "/T"
    if kind == "ttest":
        if len(names) != (1 if method == 0 else 2):
            raise ValueError("Select one wave for a one-sample test or two waves for a two-sample test.")
        if method == 0:
            stats += f"/MEAN={_finite(request.get('mean', 0))}/CI"
        elif method == 1:
            stats += f"/DFM={int(request.get('dfMethod', 0))}"
        else:
            stats += "/PAIR"
        return f"StatsTTest{stats}/DEST={dest} {args}", dest
    seed = int(request.get("seed", 0))
    return f"MDSStatistics{flags}{stats}/SEED={seed} {args}", dest


def prepare_analysis(doc: EditableGraphDocument, graph: str, request: dict[str, Any],
                     cancel: Callable[[], bool] | None = None) -> AnalysisChange:
    """Evaluate the form without touching the live document or its undo stack."""
    if request["operation"] == "fit":
        return _fit(doc, graph, request, cancel)
    command, destination = _command(doc, request)
    working = replace(doc, current=doc.current.clone())
    engine = CommandEngine(DocumentServices(working))
    axis = None
    x = delta = None
    if request["operation"] in {"differentiate", "integrate", "fft"} and not request.get("pointAxis"):
        source = doc.render_source()
        y_wave = source.wave(request["inputs"][0])
        explicit = request.get("axisWave")
        refs = {t.x_wave for t in doc.graph(graph).traces if source.wave(t.y_wave) is y_wave} if graph else set()
        if explicit:
            refs = {explicit}
        if len(refs) > 1:
            raise ValueError("Multiple X axes for this wave. Choose an unambiguous series.")
        ref = next(iter(refs), None)
        if ref:
            axis = source.wave(ref)
            if axis is None or y_wave is None or axis.data.shape != y_wave.data.shape or axis.data.ndim != 1:
                raise ValueError("Check paired X/Y wave lengths.")
            if axis.data.dtype.kind not in "iuf":
                raise ValueError("Select a real numeric X wave.")
            x = np.asarray(axis.data, dtype=float)
            delta = np.diff(x)
            if not len(delta) or not np.all(np.isfinite(x)) or not (np.all(delta > 0) or np.all(delta < 0)):
                raise ValueError("X must be finite and strictly monotonic.")
            if request["operation"] == "fft" and (delta[0] <= 0 or not np.allclose(delta, delta[0], atol=0, rtol=1e-6)):
                raise ValueError("FFT requires uniform increasing X. Resample onto a regular grid first.")
            engine.analysis_x = x
    result = engine.execute(command)
    if not result.success:
        raise ValueError(result.message)
    history = list(doc.current.environment.get("command_recipe", []))
    history.append({"source": command, "replayable": axis is None, "interpreter": "MDS command subset"})
    working.current.environment["command_recipe"] = history
    details = [result.message, *result.warnings]
    if axis is not None and x is not None and delta is not None:
        details.insert(0, f"X = {axis.igor_path} [{axis.data_units}] · ΔX {delta.min():g} … {delta.max():g}")
        if request["operation"] != "fft":
            current = working.render_source()
            uniform = np.allclose(delta, delta[0], atol=0, rtol=1e-6)
            if not uniform:
                details.append("Nonuniform X: plot the output against the original X wave.")
            working.current.waves = tuple(
                replace(w, wave_note=f"X: {axis.igor_path}",
                        dimension_scaling=((float(x[0]), float(delta[0])),) if uniform else ((0., 1.),),
                        dimension_units=(axis.data_units if uniform else "",))
                if w.igor_path == destination else w for w in current.waves)
    output = working.render_source().wave(destination)
    if output is not None:
        sample = np.array2string(output.data.ravel()[:16], precision=6, threshold=16)
        details.append(f"{destination} {output.shape}\n{sample}")
    title = _OPERATIONS[request["operation"]][0]
    return AnalysisChange(working.current, title, {"summary": "\n".join(details), "command": command})
