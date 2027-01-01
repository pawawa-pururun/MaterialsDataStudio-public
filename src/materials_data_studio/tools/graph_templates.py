"""Bind locally selected measurements to the Graph Editor's shared plot recipes."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event
from typing import Any, Literal

import numpy as np

from materials_data_studio.graph_mcp.data import Data, derive
from materials_data_studio.graph_mcp.graphs import padded
from materials_data_studio.graph_mcp.inputs import (
    MAX_INPUT_BYTES,
    Array,
    PlotError,
    Table,
    Workspace,
    finite,
    load_table,
)
from materials_data_studio.graph_mcp.schema import (
    XY,
    Antisymmetrize,
    Axis,
    Binary,
    CifReference,
    Column,
    ConditionScan,
    FigurePlot,
    Guide,
    Inset,
    Log,
    Magnetoresistance,
    MapLongTable,
    MapScans,
    MolarCp,
    MolarSusceptibility,
    Panel,
    PeakTable,
    Power,
    Scale,
    Scan,
    Source,
    Trace,
    XrdMap,
    XrdRietveld,
    XrdStack,
    XYPlot,
)
from materials_data_studio.graph_mcp.service import build_document
from materials_data_studio.plotting.igor_names import unique_igor_name
from materials_data_studio.plotting.palettes import FIGURE_PALETTES, PaletteId
from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_waves import put_waves, validate_references
from materials_data_studio.tools.pxp_model import PxpAxis, PxpWave

TemplateKind = Literal["xy", "lines", "scatter", "sticks", "xrd_stack", "xrd_parent", "xrd_map", "xrd_rietveld", "mpms_zfc_fc", "ppms_cp",
    "inverse_chi", "inverse_chi_raw", "mh", "rho_t", "cp_t", "mr", "hall", "arrhenius", "vrh", "carrier", "mobility",
    "bands", "phonon", "nyquist", "raman", "xps", "tauc", "tauc_indirect"]

SERIES_STYLES: dict[str, Literal["line", "points", "sticks"]] = {"lines": "line", "scatter": "points", "sticks": "sticks"}

TEMPLATE_NAMES: dict[TemplateKind, str] = {
    "xy": "XY plot",
    "lines": "Line comparison",
    "scatter": "Scatter plot",
    "sticks": "Stick spectrum",
    "xrd_stack": "XRD stacked scans",
    "xrd_parent": "XRD · Parent structure comparison",
    "xrd_map": "XRD condition map",
    "xrd_rietveld": "XRD Rietveld display",
    "mpms_zfc_fc": "MPMS ZFC / FC molar susceptibility",
    "ppms_cp": "PPMS Cp/T versus T²",
}


@dataclass(frozen=True, slots=True)
class Slot:
    key: str
    label: str
    unit: str = ""
    hints: tuple[str, ...] = ()
    required: bool = True


ANGLE = Slot("angle", "2θ", "degree", ("2theta", "two_theta", "2θ", "angle"))
INTENSITY = Slot("intensity", "Intensity", "count", ("intensity", "counts", "count"))
TEMPERATURE = Slot("temperature", "Temperature", "K", ("temperature", "temp", "t"))
FIELD = Slot("field", "Field", "Oe", ("magnetic_field", "field", "field_oe"))


def quantity(key: str, label: str, unit: str, *aliases: str, optional: bool = False) -> Slot:
    return Slot(key, label, unit, (key, *aliases), not optional)


H = quantity("field", "Magnetic field", "T", "H", "B")
RHO = quantity("rho", "Resistivity", "Ω cm", "resistivity")
KPATH = quantity("kpath", "Path coordinate", "1", "k", "q")
STANDARD: dict[TemplateKind, tuple[str, tuple[Slot, ...]]] = {
    "inverse_chi_raw": ("MPMS · Curie–Weiss (raw moment)", (
        TEMPERATURE, quantity("moment", "Raw moment", "emu", "moment_emu"), FIELD,
        quantity("fit", "Curie–Weiss fit", "Oe mol/emu", optional=True))),
    "inverse_chi": ("MPMS · Curie–Weiss", (TEMPERATURE, quantity("chi", "χ", "emu/(Oe mol)", "chi_corrected", "chi_emu_mol_oe", "derived_chi_emu_mol_oe", "susceptibility"),
                                          quantity("fit", "Curie–Weiss fit", "Oe mol/emu", optional=True))),
    "mh": ("MPMS · M–H", (H, quantity("moment", "Magnetization", "μB/f.u.", "M", "magnetization"))),
    "rho_t": ("PPMS · ρ–T", (TEMPERATURE, RHO, quantity("rho2", "ρ₂", "Ω cm", optional=True))),
    "cp_t": ("PPMS · Cp–T", (TEMPERATURE, quantity("cp", "Molar heat capacity", "J/(mol K)"),
                               quantity("cp2", "Cp₂", "J/(mol K)", optional=True))),
    "mr": ("Magnetoresistance", (H, quantity("resistance", "Resistance", "Ω", "R"))),
    "hall": ("Hall · ±H", (H, quantity("raw", "Hall (+H)", "Ω", "hall"),
                          quantity("opposite", "−H", "T"), quantity("other", "Hall (−H)", "Ω"))),
    "arrhenius": ("Arrhenius", (TEMPERATURE, RHO)),
    "vrh": ("3D Mott VRH", (TEMPERATURE, RHO)),
    "carrier": ("Carrier density", (TEMPERATURE, quantity("density", "Carrier density", "cm⁻³", "n"))),
    "mobility": ("Carrier mobility", (TEMPERATURE, quantity("mobility", "Carrier mobility", "cm²/(V s)"))),
    "bands": ("Bands + DOS", (KPATH, quantity("band", "E − EF", "eV", "energy"),
                             quantity("band2", "E₂ − EF", "eV", optional=True),
                             quantity("dos", "DOS", "states/eV"), quantity("energy_dos", "DOS · E − EF", "eV"))),
    "phonon": ("Phonon dispersion", (KPATH, quantity("frequency", "Frequency", "THz"),
                                     quantity("frequency2", "Frequency 2", "THz", optional=True))),
    "nyquist": ("Nyquist", (quantity("real", "Re Z", "Ω", "zreal"), quantity("imag", "Im Z", "Ω", "zimag"))),
    "raman": ("Raman", (quantity("shift", "Raman shift", "cm⁻¹"), INTENSITY,
                        quantity("intensity2", "Intensity 2", "count", optional=True))),
    "xps": ("XPS", (quantity("energy", "Binding energy", "eV"), INTENSITY,
                    quantity("model", "Total model", "count"), quantity("background", "Background", "count", optional=True),
                    quantity("component", "Component", "count", optional=True))),
    "tauc": ("Tauc · direct", (quantity("energy", "Photon energy", "eV"), quantity("alpha", "α", "cm⁻¹"))),
    "tauc_indirect": ("Tauc · indirect", (quantity("energy", "Photon energy", "eV"), quantity("alpha", "α", "cm⁻¹"))),
}
TEMPLATE_NAMES.update({key: title for key, (title, _) in STANDARD.items()})


VARIABLE_SERIES = {"bands": "band", "phonon": "frequency", "xps": "component",
                   "rho_t": "rho", "cp_t": "cp", "raman": "intensity"}


def series_slots(kind: TemplateKind, count: int) -> tuple[Slot, ...]:
    return _series_slots(kind, range(2 if kind == "xps" else 3, count + 1))


def _series_slots(kind: TemplateKind, indices: Iterable[int]) -> tuple[Slot, ...]:
    slots = STANDARD[kind][1]
    if kind not in VARIABLE_SERIES:
        return slots
    prefix = VARIABLE_SERIES[kind]
    base = next(s for s in slots if s.key == prefix)
    return slots + tuple(replace(base, key=f"{prefix}{i}", label=f"{base.label} {i}",
                                 hints=(f"{prefix}{i}", f"{prefix}_{i}"), required=False)
                         for i in indices)


def bound_series_slots(kind: TemplateKind, keys: Iterable[str]) -> tuple[Slot, ...]:
    """Build only requested roles, even if an optional series has a sparse index."""
    if kind not in VARIABLE_SERIES:
        return STANDARD[kind][1]
    prefix = VARIABLE_SERIES[kind]
    first = 2 if kind == "xps" else 3
    indices = sorted(int(key[len(prefix):]) for key in keys
                     if key.startswith(prefix) and key[len(prefix):].isdecimal())
    return _series_slots(kind, (i for i in indices if i >= first))


def _curve_style(count: int) -> Literal["line", "line_points"]:
    return "line" if count > 80 else "line_points"


def _impedance_bounds(values: Array) -> tuple[float, float]:
    lo, hi = float(values.min()), float(values.max())
    low, high = padded((min(0., lo), max(0., hi)))
    return (0. if lo >= 0 else low, 0. if hi <= 0 and lo < 0 else high)


def parse_chi0(value: object) -> float:
    text = str(value).strip().replace("−", "-")
    try:
        chi0 = float(text or "0")
    except ValueError as error:
        raise ValueError("Enter a finite χ₀ in emu/(Oe mol).") from error
    if not np.isfinite(chi0):
        raise ValueError("Enter a finite χ₀ in emu/(Oe mol).")
    return chi0


def standard_plot(kind: TemplateKind, data: Data, palette: PaletteId = "journal_classic", *,
                  chi0: float = 0.0) -> XYPlot:
    colors = FIGURE_PALETTES[palette]
    slots = bound_series_slots(kind, data.waves)
    x, y = slots[0].key, slots[1].key
    xlabel, ylabel = slots[0].label, slots[1].label
    guides = []
    extras = []
    if kind in {"arrhenius", "vrh", "carrier", "mobility", "inverse_chi", "cp_t", "rho_t"}:
        data.require_unit(x, {"K"}, "K")
    if kind in {"arrhenius", "vrh"}:
        if np.any(data.numeric(x) <= 0):
            raise ValueError("Temperature values must be above zero kelvin.")
        data.require_unit(y, {"ohmcm"}, "Ω cm")
        exponent = -1 if kind == "arrhenius" else -0.25
        derive(data, Power(op="power", name="inverse_t", wave=x, exponent=exponent, unit="K⁻¹" if exponent == -1 else "K^(−1/4)"))
        derive(data, Log(op="ln", name="log_rho", wave=y, reference=1))
        x, y = "inverse_t", "log_rho"
        if kind == "arrhenius":
            derive(data, Scale(op="scale", name="scaled_inverse_t", wave=x, factor=1000, unit="K⁻¹"))
            x = "scaled_inverse_t"
        xlabel, ylabel = ("1000/T" if exponent == -1 else "T^(−1/4)"), "ln[ρ/(1 Ω cm)]"
    elif kind == "inverse_chi":
        data.require_unit(y, {"emu/(Oemol)"}, "emu/(Oe mol)")
        if chi0:
            derive(data, Scale(op="scale", name="chi_corrected", wave=y, factor=1,
                               offset=-chi0, unit=data.unit(y)))
            y = "chi_corrected"
        if np.any(data.numeric(y) == 0):
            raise ValueError("χ − χ₀ is zero. Check the susceptibility column and χ₀.")
        derive(data, Power(op="power", name="inverse", wave=y, exponent=-1, unit="Oe mol/emu"))
        y, ylabel = "inverse", "1/(χ − χ₀)" if chi0 else "1/χ"
        extras = ["fit"]
    elif kind == "mr":
        field_values = data.numeric(x)
        tol = float(np.max(np.abs(field_values), initial=0.0)) * 5e-3
        nearest = float(np.min(np.abs(field_values), initial=tol))
        derive(data, Magnetoresistance(op="magnetoresistance", name="mr", field=x, wave=y,
                                      zero_tolerance=nearest, average_zero=True))
        y, ylabel = "mr", "MR"
    elif kind == "hall":
        field_values = data.numeric(x)
        tol = float(np.max(np.abs(field_values), initial=0.0)) * 5e-3
        derive(data, Antisymmetrize(op="hall_antisymmetrize", name="hall", field=x, wave=y,
                                    opposite_field="opposite", other="other", tolerance=tol))
        y, ylabel = "hall", "Rxy"
    elif kind.startswith("tauc"):
        data.require_unit(x, {"eV"}, "eV")
        data.require_unit(y, {"cm⁻¹"}, "cm⁻¹")
        derive(data, Binary(op="multiply", wave=x, other=y, name="product", unit="eV/cm"))
        direct = kind == "tauc"
        derive(data, Power(op="power", name="tauc", wave="product", exponent=2 if direct else 0.5,
                           unit="eV² cm⁻²" if direct else "eV^0.5 cm^−0.5"))
        y, ylabel = "tauc", "(αhν)²" if direct else "√(αhν)"
    elif kind == "nyquist":
        derive(data, Scale(op="scale", wave=y, name="negative_imag", factor=-1, unit=data.unit(y)))
        y, ylabel = "negative_imag", "−Im Z"
    elif kind == "xps":
        extras = [slot.key for slot in slots[2:]]
        data.same_units(y, "model", "model")
        derive(data, Binary(op="subtract", wave=y, other="model", name="residual", unit=data.unit(y)))
    else:
        extras = [slot.key for slot in slots[2:] if slot.key not in {"dos", "energy_dos"}]
        if kind in {"bands", "phonon"}:
            guides.append(Guide(axis="y", value=0))

    def axis(label: str, wave: str, reverse: bool = False) -> Axis:
        unit = data.unit(wave)
        unit = {"J/(mol K)": "J mol⁻¹ K⁻¹", "cm²/(V s)": "cm² V⁻¹ s⁻¹"}.get(unit, unit)
        if "(" in unit:
            return Axis(label=f"{label} [{unit}]", reverse=reverse)
        return Axis(label=label if unit == "1" else f"{label} ({unit})", reverse=reverse)

    if kind in {"mh", "hall", "mr"}:
        guides.extend([Guide(axis="x", value=0), Guide(axis="y", value=0)])
    keys = [y, *(key for key in extras if key in data.waves)]
    labels = {slot.key: slot.label for slot in slots}
    labels.update(inverse="Inverse susceptibility", intensity="Observed" if kind == "xps" else "Intensity 1")
    traces = []
    branches = kind in {"bands", "phonon"}
    offset = 0.0
    for i, key in enumerate(keys):
        if i and kind in VARIABLE_SERIES:
            data.same_units(y, key, key)
        trace = Trace(name=key, x=x, y=key)
        if len(keys) > 1 and not branches:
            trace.label = labels[key]
        if branches:
            trace.color = colors.single
            trace.line_width_pt = 1.1
        elif key in {"model", "fit"}:
            trace.color = colors.fit
            trace.line_width_pt = 1.3
        elif key == "background":
            trace.color = colors.background
            trace.dash = "dashed"
            trace.line_width_pt = 0.95
        elif key.startswith("component"):
            components = [c for c in colors.series[1:] if c != colors.fit]
            trace.color = components[(int(key[9:] or "1") - 1) % len(components)]
            trace.line_width_pt = 1.0
        elif kind in {"nyquist", "xps", "inverse_chi"}:
            trace.color = colors.observed if len(keys) > 1 else colors.single
            trace.style = "points"
        elif kind != "raman":
            trace.style = _curve_style(data.numeric(key).size)
        if kind == "raman" and i:
            offset += float(np.max(data.numeric(keys[i - 1])) - np.min(data.numeric(key)) + 0.1 * np.ptp(data.numeric(y)))
            trace.offset_y = offset
        traces.append(trace)
    panel = Panel(name="main_plot", x=axis(xlabel, x, kind == "xps"), y=axis(ylabel, y),
                  traces=traces, guides=guides, equal_units=kind == "nyquist")
    if x == "temperature" and data.numeric(x).min() >= 0:
        low_x, high_x = padded((float(data.numeric(x).min()), float(data.numeric(x).max())))
        panel.x.limits = max(0., low_x), high_x
    if kind.startswith("tauc"):
        values = data.numeric(y)
        panel.y.limits = 0., padded((0., float(values.max())))[1]
    if kind in {"carrier", "mobility", "rho_t"}:
        low = min(float(data.numeric(key).min()) for key in keys)
        high = max(float(data.numeric(key).max()) for key in keys)
        if low > 0 and high / low >= 1000:
            panel.y.scale = "log"
    if kind == "nyquist":
        # Include the origin and expand only the shorter axis for extreme aspect ratios.
        xl, xh = _impedance_bounds(data.numeric(x))
        yl, yh = _impedance_bounds(data.numeric(y))
        panel.x.limits = xl, max(xh, xl + (yh - yl) / 2)
        panel.y.limits = yl, max(yh, yl + (xh - xl) / 4)


    def shared_bounds(*keys: str) -> tuple[float, float]:
        return padded((min(float(data.numeric(key).min()) for key in keys),
                       max(float(data.numeric(key).max()) for key in keys)))

    if kind == "mh":
        field = data.numeric(x)
        radius = float(np.max(np.abs(field))) / 10
        near = np.abs(field) <= radius
        if radius > 0 and np.unique(field[near]).size >= 2:
            values = data.numeric(y)[near]
            detail = Panel(name="near_zero", x=Axis(label="H", limits=(-radius, radius)),
                           y=Axis(label="M", limits=padded((float(values.min()), float(values.max())))),
                           traces=traces, guides=guides)
            return XYPlot(palette=palette, kind="xy", panels=[panel],
                          insets=[Inset(host=panel.name, rect=(0.035, 0.55, 0.43, 0.965), panel=detail)])
    if kind == "bands":
        panel.y.limits = shared_bounds(y, "energy_dos", *(key for key in extras if key in data.waves))
        panel.plot_width_pt = 360
        dos = Panel(name="density", plot_width_pt=120, x=axis("DOS", "dos"), y=panel.y, guides=guides,
                    traces=[Trace(name="dos", x="dos", y="energy_dos", color=colors.single, line_width_pt=1.1)])
        if data.numeric("dos").min() >= 0:
            dos.x.limits = 0., padded((0., float(data.numeric("dos").max())))[1]
        return XYPlot(palette=palette, kind="xy", panels=[panel, dos], layout="horizontal", share_axis="y")
    if kind == "xps":
        panel.x.limits = shared_bounds(x)
        residual = Panel(name="difference", plot_height_pt=86, guides=[Guide(axis="y", value=0)], x=panel.x, y=axis("Residual", "residual"),
                         traces=[Trace(name="residual", x=x, y="residual", color=colors.residual, line_width_pt=1.05)])
        return XYPlot(palette=palette, kind="xy", panels=[panel, residual], share_axis="x")
    return XYPlot(palette=palette, kind="xy", panels=[panel])


def template_slots(
    kind: TemplateKind, scan_count: int = 1, peak_phases: tuple[int, ...] = (),
) -> tuple[Slot, ...]:
    if kind in STANDARD:
        return series_slots(kind, scan_count)
    if kind == "scatter":
        return (template_slots("xy")[0],
                Slot("sigma_x", "X uncertainty", hints=("sigma_x", "x_error"), required=False),
                *(slot for i in range(1, scan_count + 1) for slot in (
                    Slot(f"scan_{i}", f"Y {i}"),
                    Slot(f"sigma_y_{i}", f"Y {i} uncertainty",
                         hints=(f"sigma_y_{i}", f"y_error_{i}"), required=False))))
    if kind in SERIES_STYLES:
        return (template_slots("xy")[0], *(Slot(f"scan_{i}", f"Y {i}") for i in range(1, scan_count + 1)))
    if kind == "xy":
        return (
            Slot("x", "X", hints=("x", "time", "temperature", "field")),
            Slot("y", "Y", hints=("y", "signal", "intensity", "value")),
            Slot("sigma", "Y uncertainty", hints=("sigma", "uncertainty", "error"), required=False),
        )
    if kind == "xrd_map":
        return (
            ANGLE,
            Slot("condition", "Condition", hints=("condition", "temperature", "pressure")),
            INTENSITY,
        )
    if kind == "mpms_zfc_fc":
        return (
            replace(TEMPERATURE, label="ZFC temperature"),
            replace(FIELD, label="ZFC field"),
            Slot("zfc", "ZFC moment", "emu", ("moment_zfc", "zfc_moment", "zfc")),
            replace(TEMPERATURE, key="fc_temperature", label="FC temperature (default: ZFC)",
                    hints=("temperature_fc", "fc_temperature"), required=False),
            replace(FIELD, key="fc_field", label="FC field (default: ZFC)",
                    hints=("field_fc", "fc_field"), required=False),
            Slot("fc", "FC moment", "emu", ("moment_fc", "fc_moment", "fc")),
        )
    if kind == "ppms_cp":
        return (
            TEMPERATURE,
            Slot("capacity", "Heat capacity", "µJ/K", ("heat_capacity", "cp", "cp_uj_k", "capacity")),
            Slot("sigma", "Heat-capacity uncertainty", "µJ/K",
                 ("cp_error_uj_k", "cp_uncertainty", "cp_error", "sigma"), False),
            Slot("model", "Supplied Cp/T model", "mJ/(mol K²)",
                 ("cp_over_t_model", "reference"), False),
        )
    if kind == "xrd_rietveld":
        scans = [
            ANGLE,
            Slot("observed", "Observed intensity", "count", ("observed", "obs", "observed_intensity")),
            Slot("calculated_angle", "Calculated 2θ (default: observed)", "degree",
                 ("calculated_angle", "calc_2theta"), False),
            Slot("calculated", "Calculated intensity", "count",
                 ("calculated", "calculated_intensity", "calc", "ycalc")),
        ]
    else:
        scans = [ANGLE]
        for i in range(1, scan_count + 1):
            if i > 1:
                scans.append(Slot(f"angle_{i}", f"Scan {i} 2θ (default: first scan)", "degree",
                               (f"2theta_{i}", f"two_theta_{i}"), False))
            scans.append(Slot(f"scan_{i}", f"Scan {i} intensity", "count",
                           (f"counts{i - 1}", f"scan{i}", f"scan_{i}", *INTENSITY.hints)
                           if i == 1 else (f"counts{i - 1}", f"scan{i}", f"scan_{i}")))
    for i in peak_phases:
        scans.append(Slot(f"phase_{i}_angle", f"Phase {i} Bragg positions", "degree",
                       (f"phase_{i}_2theta", f"phase_{i}_bragg", f"bragg_{i}", "bragg_positions")))
        if kind in {"xrd_stack", "xrd_parent"}:
            scans.append(Slot(f"phase_{i}_intensity", f"Phase {i} relative intensity", "relative",
                           (f"phase_{i}_intensity", f"relative_intensity_{i}", "relative_intensity")))
    return tuple(scans)


def parse_wavelength(raw: object) -> float:
    text = str(raw or "").strip()
    if text.endswith(("Å", "A")):
        text = text[:-1].strip()
    try:
        value = float(text)
    except ValueError as error:
        raise ValueError("Enter the measured X-ray wavelength in Å.") from error
    if not (np.isfinite(value) and value > 0):
        raise ValueError("Enter the measured X-ray wavelength in Å.")
    return value


def clean_label(text: str) -> str:
    return re.sub(r"[\\\x00-\x1f\x7f]", " ", text).strip()[:120]


def heading_parts(heading: str) -> tuple[str, str]:
    match = re.fullmatch(r"(.*?)\s*(?:\[([^\[\]]+)\]|\((.+)\))", heading)
    if match and match[1]:
        return clean_label(match[1]), clean_label(match[2] or match[3])[:80]
    return clean_label(heading), ""


@dataclass(frozen=True, slots=True)
class LoadedTable:
    path: Path
    table: Table
    count: int
    cells: int


def read_template_table(path: Path, cancelled: Event) -> LoadedTable:
    path = path.resolve(strict=True)
    scope = Workspace(path.parent)
    source = Source(path=path.name, kind="rasx" if path.suffix.lower() == ".rasx" else "table")
    table = load_table(scope, source, infer_start=True, cancelled=cancelled)
    count = table.row_count
    if not table.headings or not count:
        raise ValueError("The selected file has no measurement columns.")
    cells = table.numeric_data.size if table.numeric_data is not None else sum(map(len, table.rows))
    return LoadedTable(path, table, count, cells)


@dataclass(frozen=True, slots=True)
class InputColumn:
    title: str
    unit: str
    source: LoadedTable | PxpWave
    index: int = 0

    @property
    def display(self) -> str:
        if isinstance(self.source, PxpWave):
            description = self.source.igor_path
        else:
            description = f"{self.source.path.name} · {self.index + 1}"
            if self.title:
                description += f" · {self.title}"
        return f"{description} ({self.unit})" if self.unit else description


def heading_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.casefold().replace("θ", "theta")).strip("_")


def input_hints(slot: Slot) -> tuple[str, ...]:
    """Exact column aliases, in preference order, shared by native and Qt pickers."""
    preferred = {
        ("temperature", "K"): ("Raw_temperature_k", "temperature_k", "temperature (k)"),
        ("field", "Oe"): ("Raw_field_oe", "field_oe", "magnetic field (oe)"),
        ("moment", "emu"): ("Raw_moment_emu", "moment_emu", "moment (emu)"),
        ("chi", "emu/(Oe mol)"): ("Derived_Chi_emu_mol_Oe", "χ", "χₘ", "chi_m", "chi_zfc", "chi_fc"),
        ("fit", "Oe mol/emu"): ("inverse_fit", "chi_inverse_fit"),
        ("angle", "degree"): ("Raw_two_theta_deg", "two_theta_deg"),
        ("intensity", "count"): ("Raw_intensity",),
        ("capacity", "µJ/K"): ("Raw_cp_uj_k",),
    }.get((slot.key, slot.unit), ())
    return tuple(dict.fromkeys((*preferred, *slot.hints, slot.key, slot.label)))


def recommended_columns(slot: Slot, candidates: list[tuple[int, InputColumn]]) -> list[int]:
    aliases = {hint.casefold(): i for i, hint in reversed(list(enumerate(input_hints(slot))))}
    ranked = []
    for i, column in candidates:
        name = column.title.strip().casefold()
        if name not in aliases:
            continue
        if column.unit and slot.unit and column.unit.replace(" ", "") != slot.unit.replace(" ", ""):
            continue
        ranked.append((aliases[name], i))
    return [i for _, i in sorted(ranked)]


def match_column(slot: Slot, candidates: list[tuple[int, InputColumn]]) -> int:
    if slot.key == "chi" or (slot.key, slot.unit) in {("moment", "emu"), ("fit", "Oe mol/emu")}:
        # Suffix matching would also accept inverse_chi.
        matches = recommended_columns(slot, candidates)
        return matches[0] if len(matches) == 1 else 0
    names = [(i, heading_key(column.title)) for i, column in candidates]
    for hint in map(heading_key, slot.hints):
        exact = [i for i, name in names if name == hint]
        matches = exact or [i for i, name in names if name.endswith("_" + hint)]
        if matches:
            return matches[0] if len(matches) == 1 else 0
    return 0


def scatter_error_key(title: str) -> str:
    key = heading_key(title)
    if key in {"sigma_x", "x_error"}:
        return "sigma_x"
    match = re.fullmatch(r"(?:sigma_y|y_error)(?:_([1-9][0-9]*))?", key)
    return f"sigma_y_{match[1] or '1'}" if match else ""


def series_columns(candidates: list[tuple[int, InputColumn]], *, diffraction: bool = False) -> list[int]:
    """Shared Qt and SwiftUI ordering for an X column followed by all Y columns.

    A table without recognized headers retains its input order. When the best
    matching header occurs more than once, require an explicit assignment.
    """
    if not candidates:
        return []
    slot = ANGLE if diffraction else template_slots("xy")[0]
    x = match_column(slot, candidates)
    if not x:
        hints = [heading_key(hint) for hint in slot.hints]
        for _, column in candidates:
            name = heading_key(column.title)
            if name in hints or any(name.endswith("_" + hint) for hint in hints):
                return []
        x = candidates[0][0]
    return [x, *(i for i, _ in candidates if i != x)]


@dataclass(frozen=True, slots=True)
class Binding:
    column: InputColumn
    unit: str
    rows: tuple[int, int] | None = None
    factor: float = 1.0
    offset: float = 0.0

    def read(self, name: str, *, allow_gaps: bool, cancelled: Event) -> tuple[Array, dict]:
        if cancelled.is_set():
            raise InterruptedError("Stopped reading template data")
        note: dict[str, Any]
        source = self.column.source
        if isinstance(source, LoadedTable):
            binding = Column(source="input", column=self.column.index, unit=self.unit,
                             rows=self.rows, missing="gap" if allow_gaps else "error")
            values = source.table.numeric(binding, name, cancelled=cancelled)
            note = {"file": source.path.name, "column": self.column.index,
                    "header": self.column.title, "first_data_record": source.table.first_record}
        else:
            if len(source.shape) != 1 or np.dtype(source.dtype).kind not in "biuf":
                raise ValueError("Select a real one-dimensional wave.")
            values = np.asarray(source.data, dtype=float)
            if self.rows:
                first, stop = self.rows
                if not 0 <= first < stop <= len(values):
                    raise ValueError("Select a nonempty row range inside the wave.")
                values = values[first:stop]
            note = {"wave": source.igor_path}
        if self.factor != 1.0 or self.offset:
            values = values * self.factor + self.offset
            note.update(input_unit=self.column.unit, conversion_factor=self.factor, conversion_offset=self.offset)
        if np.isinf(values).any() or not len(values):
            raise ValueError("Select nonempty measurement data without infinite values.")
        if not allow_gaps:
            finite(values, name)
        return values, {**note, "rows": self.rows, "unit": self.unit}


@dataclass(frozen=True, slots=True)
class Phase:
    label: str
    cif: Path | None = None
    wavelength: float | None = None


@dataclass(frozen=True, slots=True)
class TemplateRequest:
    kind: TemplateKind
    bindings: Mapping[str, Binding]
    scan_labels: tuple[str, ...] = ("",)
    phases: tuple[Phase, ...] = ()
    normalize: bool = False
    sample_mass_mg: float | None = None
    molar_mass_g_mol: float | None = None
    palette: PaletteId = "journal_classic"
    chi0: float = 0.0


@dataclass(frozen=True, slots=True)
class SelectedCifs:
    files: Mapping[str, Path]

    def path(self, value: str, *, max_bytes: int = MAX_INPUT_BYTES) -> Path:
        if value not in self.files:
            raise PlotError("missing_file", value, "Select a reference CIF file.")
        selected = self.files[value]
        return Workspace(selected.parent).path(selected.name, max_bytes=max_bytes)


def _references(request: TemplateRequest) -> tuple[SelectedCifs, list[PeakTable | CifReference]]:
    files: dict[str, Path] = {}
    refs: list[PeakTable | CifReference] = []
    for i, phase in enumerate(request.phases, 1):
        if phase.cif is not None:
            if phase.wavelength is None:
                raise ValueError(f"Phase {i}: enter the measured X-ray wavelength in Å.")
            # A local alias retains the selected basename without serializing an absolute path.
            key = f"{i}-{phase.cif.name}"
            files[key] = phase.cif
            refs.append(CifReference(kind="cif", label=phase.label, path=key,
                                     wavelength_angstrom=phase.wavelength))
        else:
            refs.append(PeakTable(kind="peaks", label=phase.label, angles=f"phase_{i}_angle",
                                  intensity=f"phase_{i}_intensity" if request.kind in {"xrd_stack", "xrd_parent"} else None))
    return SelectedCifs(files), refs


def _axis_label(request: TemplateRequest, key: str, default: str) -> str:
    binding = request.bindings[key]
    title = binding.column.title or default
    return f"{title} ({binding.unit})" if binding.unit != "1" else title


def _scan_angle(request: TemplateRequest, angle: str, intensity: str) -> str:
    if angle in request.bindings:
        return angle
    first = request.bindings["angle"].column.source
    scan = request.bindings[intensity].column.source
    if isinstance(first, LoadedTable) and isinstance(scan, LoadedTable) and first.path != scan.path:
        raise ValueError("Select a 2θ column for each scan from a different file.")
    return "angle"


def _plot(request: TemplateRequest, data: Data, refs: list[PeakTable | CifReference]) -> FigurePlot:
    if request.kind == "inverse_chi_raw":
        mass, molar = request.sample_mass_mg, request.molar_mass_g_mol
        if mass is None or molar is None:
            raise ValueError("Enter the sample mass in mg and molar mass in g/mol.")
        if np.any(data.numeric("field") == 0):
            raise ValueError("Select a nonzero magnetic field in Oe.")
        derive(data, MolarSusceptibility(op="molar_susceptibility", name="chi", wave="moment",
                                        field="field", sample_mass_mg=mass, molar_mass_g_mol=molar))
        return standard_plot("inverse_chi", data, request.palette, chi0=request.chi0)
    if request.kind in STANDARD:
        return standard_plot(request.kind, data, request.palette, chi0=request.chi0)
    if request.kind in {"xrd_stack", "xrd_parent"}:
        return XrdStack(palette=request.palette, kind="xrd_stack", scans=[
            Scan(x=_scan_angle(request, f"angle_{i}", f"scan_{i}"), y=f"scan_{i}", label=label)
            for i, label in enumerate(request.scan_labels, 1)
        ], normalization="peak100" if request.normalize else "none", references=refs)
    if request.kind == "xrd_map":
        source: MapLongTable | MapScans
        if "scan_1" in request.bindings:
            conditions = data.numeric("condition")
            if len(conditions) != len(request.scan_labels):
                raise ValueError("Provide one condition per scan.")
            source = MapScans(kind="scans", scans=[
                ConditionScan(x=_scan_angle(request, f"angle_{i}", f"scan_{i}"), y=f"scan_{i}", condition=float(value))
                for i, value in enumerate(conditions, 1)])
        else:
            source = MapLongTable(kind="long_table", x="angle", condition="condition", intensity="intensity")
        return XrdMap(kind="xrd_map", data=source,
                      condition_label=_axis_label(request, "condition", "Condition"),
                      condition_unit=data.unit("condition"),
                      normalization="global_max" if request.normalize else "none")
    if request.kind == "xrd_rietveld":
        return XrdRietveld(palette=request.palette, kind="xrd_rietveld", residual_scale="adaptive", observed=XY(x="angle", y="observed"),
                          calculated=XY(x=_scan_angle(request, "calculated_angle", "calculated"),
                                        y="calculated"), phases=refs)
    if request.kind in SERIES_STYLES:
        keys = [f"scan_{i}" for i in range(1, len(request.scan_labels) + 1)]
        unit = data.unit(keys[0])
        if any(data.unit(key) != unit for key in keys):
            raise ValueError("Use the same unit for all Y series.")
        titles = {request.bindings[k].column.title for k in keys}
        ylabel = _axis_label(request, keys[0], "Y") if len(titles) == 1 else ("Y" if unit == "1" else f"Y ({unit})")
        return XYPlot(palette=request.palette, kind="xy", panels=[
            Panel(name="comparison", x=Axis(label=_axis_label(request, "x", "X")), y=Axis(label=ylabel),
                  traces=[Trace(name=key, label=label if len(keys) > 1 else None, x="x", y=key, style=SERIES_STYLES[request.kind],
                                error_x="sigma_x" if "sigma_x" in data.waves else None,
                                error_y=err if (err := key.replace("scan_", "sigma_y_")) in data.waves else None)
                          for key, label in zip(keys, request.scan_labels, strict=True)])
        ])
    if request.kind == "xy":
        return XYPlot(palette=request.palette, kind="xy", panels=[
            Panel(name="xy_plot", x=Axis(label=_axis_label(request, "x", "X")),
                  y=Axis(label=_axis_label(request, "y", "Y")),
                  traces=[Trace(name="data", x="x", y="y", style=_curve_style(data.numeric("y").size),
                                error_y="sigma" if "sigma" in data.waves else None)])
        ])
    mass, molar = request.sample_mass_mg, request.molar_mass_g_mol
    if mass is None or molar is None:
        raise ValueError("Enter the sample mass in mg and molar mass in g/mol.")
    for name in ("temperature", "fc_temperature"):
        if name in data.waves:
            data.require_unit(name, {"K"}, "K")
            if (data.numeric(name) <= 0).any():
                raise ValueError("Temperature values must be above zero kelvin.")
    if request.kind == "mpms_zfc_fc":
        t_fc = "fc_temperature" if "fc_temperature" in data.waves else "temperature"
        h_fc = "fc_field" if "fc_field" in data.waves else "field"
        for raw, field in (("zfc", "field"), ("fc", h_fc)):
            derive(data, MolarSusceptibility(op="molar_susceptibility", name=f"chi_{raw}", wave=raw,
                                            field=field, sample_mass_mg=mass, molar_mass_g_mol=molar))

        def field_label(branch: str, key: str) -> str:
            field_values = data.numeric(key)
            if np.all(field_values == field_values[0]):
                return f"{branch}, H = {field_values[0]:g} {data.unit(key)}"
            return branch

        traces = [Trace(name="ZFC", x="temperature", y="chi_zfc", label=field_label("ZFC", "field"),
                        style=_curve_style(data.numeric("zfc").size)),
                  Trace(name="FC", x=t_fc, y="chi_fc", label=field_label("FC", h_fc),
                        style=_curve_style(data.numeric("fc").size))]
        return XYPlot(palette=request.palette, kind="xy", panels=[Panel(name="susceptibility", x=Axis(label="Temperature (K)"),
                                              y=Axis(label="χₘ (emu Oe⁻¹ mol⁻¹)"),
                                              traces=traces)])
    unit = "mJ/(mol K²)"
    derive(data, Power(op="power", wave="temperature", name="temperature_sq", exponent=2, unit="K²"))
    error = "sigma_display" if "sigma" in data.waves else None
    for raw, name in (("capacity", "cp"), ("sigma", "sigma")):
        if raw in data.waves:
            derive(data, MolarCp(op="molar_cp", name=f"molar_{name}", wave=raw,
                                 sample_mass_mg=mass, molar_mass_g_mol=molar))
            derive(data, Binary(op="divide", name=f"{name}_per_t", wave=f"molar_{name}",
                                other="temperature", unit="J/(mol K²)"))
            derive(data, Scale(op="scale", name=f"{name}_display", wave=f"{name}_per_t",
                               factor=1000, unit=unit))
    colors = FIGURE_PALETTES[request.palette]
    traces = [Trace(name="data", x="temperature_sq", y="cp_display", label="Observations" if "model" in data.waves else None,
                    style="points", error_y=error, color=colors.observed if "model" in data.waves else colors.single)]
    if "model" in data.waves:
        traces.insert(0, Trace(name="model", x="temperature_sq", y="model", label="Supplied model", color=colors.fit, line_width_pt=1.3))
    return XYPlot(palette=request.palette, kind="xy", panels=[Panel(name="heat_capacity", x=Axis(label="T² (K²)"),
                                          y=Axis(label="Cₚ/T (mJ mol⁻¹ K⁻²)"), traces=traces)])


# Keep markup out of input labels, column names and the MCP request schema.
_SCIENTIFIC_LABELS = {
    "χₘ (emu Oe⁻¹ mol⁻¹)": r"χ (emu Oe\S-1\M mol\S-1\M)",
    "Magnetization (μB/f.u.)": r"Magnetization (μ\BB\M/f.u.)",
    "Molar heat capacity (J mol⁻¹ K⁻¹)": r"\f02C\f00\Bp\M (J mol\S-1\M K\S-1\M)",
    "T^(−1/4) [K^(−1/4)]": r"\f02T\f00\S−1/4\M (K\S−1/4\M)",
    "1000/T (K⁻¹)": r"1000/\f02T\f00 (K\S−1\M)",
    "ln[ρ/(1 Ω cm)]": r"ln[\f02ρ\f00/(1 Ω cm)]",
    "√(αhν) (eV^0.5 cm^−0.5)": r"√(\f02αhν\f00) (eV\S1/2\M cm\S−1/2\M)",
    "(αhν)² (eV² cm⁻²)": r"(\f02αhν\f00)\S2\M (eV\S2\M cm\S−2\M)",
    "E − EF (eV)": r"\f02E\f00 − \f02E\f00\BF\M (eV)",
    "Rxy (Ω)": r"\f02R\f00\Bxy\M (Ω)",
    "T² (K²)": r"\f02T\f00\S2\M (K\S2\M)",
    "Cₚ/T (mJ mol⁻¹ K⁻²)": r"\f02C\f00\Bp\M/\f02T\f00 (mJ mol\S−1\M K\S−2\M)",
}


def _scientific_axis(axis: PxpAxis, *, inset: bool, stacked: bool) -> PxpAxis:
    if inset:
        return replace(axis, label_raw=r"\f02" + axis.label_raw + r"\f00")
    if stacked and axis.name == "left":
        return replace(axis, label_raw=r"\Z12Intensity (arb. units)", style=replace(axis.style, no_label=1))
    label = axis.label_raw
    return replace(axis, label_raw=r"\Z12" + _SCIENTIFIC_LABELS.get(label, label)) if label else axis


def add_template(
    document: EditableGraphDocument, request: TemplateRequest, cancelled: Event,
) -> tuple[str, GraphState]:
    """Return one validated edit that preserves all existing graphs and waves."""
    if request.palette not in FIGURE_PALETTES:
        raise ValueError("Unknown figure palette.")
    projection = document.render_source()
    paths = {item.casefold() for item in (*projection.folders, *(wave.igor_path for wave in projection.waves))}
    i = 1
    while any(path == f"root:templates:figure_{i}" or path.startswith(f"root:templates:figure_{i}:") for path in paths):
        i += 1
    data = Data(folder=f"root:Templates:Figure_{i}")
    peak_phases = tuple(i for i, phase in enumerate(request.phases, 1) if phase.cif is None)
    slots = template_slots(request.kind, len(request.scan_labels), peak_phases)
    if request.kind in VARIABLE_SERIES:
        slots = bound_series_slots(request.kind, request.bindings)
    if request.kind == "xrd_map" and "scan_1" in request.bindings:
        slots = (slots[1], *template_slots("xrd_stack", len(request.scan_labels)))
    for slot in slots:
        binding = request.bindings.get(slot.key)
        if binding is None:
            if slot.required:
                raise ValueError(f"Select a column or wave for {slot.label}.")
            continue
        if request.kind in {"inverse_chi", "inverse_chi_raw"}:
            # Exported dataset waves can carry a physical quantity only in their name.
            title = heading_key(binding.column.title)
            if slot.key == "chi" and (
                re.search(r"(?:^|_)(?:moment(?:_emu)?|field(?:_oe)?|chiinv_mol_oe_emu|inverse_chi)(?:_\d+)?$", title)
                or binding.column.unit.strip().casefold() in {"emu", "oe", "t", "oe mol/emu"}
            ):
                raise ValueError("Select molar χ (Derived_Chi_emu_mol_Oe) or use the raw moment template.")
            if request.kind == "inverse_chi_raw":
                expected = {"raw_moment_emu": "moment", "raw_temperature_k": "temperature",
                            "raw_field_oe": "field", "derived_chi_emu_mol_oe": "chi",
                            "derived_chiinv_mol_oe_emu": "inverse"}.get(title)
                if expected and expected != slot.key:
                    raise ValueError(f"{slot.label}: check the selected MPMS column ({binding.column.title}).")
                if slot.key == "moment" and (
                    {"chi", "chiinv", "field"} & set(title.split("_"))
                    or binding.column.title.strip().startswith("χ")
                    or binding.column.unit.strip().casefold() in {"oe", "t", "emu/(oe mol)", "oe mol/emu"}
                ):
                    raise ValueError("Select Raw_moment_emu for the raw moment template.")
        if not binding.unit.strip() or len(binding.unit) > 80:
            raise ValueError(f"Enter a unit for {slot.label}. Use 1 for dimensionless values.")
        try:
            values, note = binding.read(slot.key, allow_gaps=request.kind == "xy" or request.kind in SERIES_STYLES, cancelled=cancelled)
            data.store(slot.key, values, binding.unit, note)
        except ValueError as error:
            raise ValueError(f"{slot.label}: {error}") from error
    workspace, refs = _references(request)
    graph_name, generated = build_document(workspace, data, _plot(request, data, refs), inline_phases=True)
    if cancelled.is_set():
        raise InterruptedError("Stopped creating the template graph")
    used = {name.casefold() for name in (*projection.tables, *(graph.name for graph in projection.graphs))}
    names = {graph.name: unique_igor_name(graph.name, used, fallback="Graph") for graph in generated.current.graphs}
    points = request.kind in {"mpms_zfc_fc", "mh", "rho_t", "cp_t", "mr", "mobility", "tauc", "tauc_indirect"}
    graphs = tuple(
        replace(graph,
                traces=tuple(replace(trace, mode=3, marker=8, marker_size=1.65,
                                     marker_thickness=0.55, opaque=True,
                                     marker_fill_igor=(65535, 65535, 65535))
                             for trace in graph.traces) if points else graph.traces,
                name=names[graph.name], host=names[graph.host] if graph.host else "",
                axes=tuple(_scientific_axis(axis, inset=bool(graph.host), stacked=request.kind == "raman" and len(graph.traces) > 1)
                           for axis in graph.axes)
                if request.kind in {*STANDARD, "ppms_cp", "mpms_zfc_fc"} else
                tuple(replace(a, style=replace(a.style, tick=0, mirror=1, minor_enabled=True))
                      for a in graph.axes) if request.kind == "xrd_map" else graph.axes,
                layout_items=tuple(replace(item, graph=names[item.graph]) for item in graph.layout_items))
        for graph in generated.current.graphs
    )
    after = put_waves(document, list(generated.render_source().waves))
    after.graphs = (*after.graphs, *graphs)
    after.layout.update({names[key]: value for key, value in generated.current.layout.items() if key in names})
    validate_references(document, after)
    return names[graph_name], after
