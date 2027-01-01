"""From the repository root run python docs/template_gallery/render.py with the app installed."""
from pathlib import Path
from threading import Event

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from materials_data_studio.tools.graph_render import IgorMatplotlibRenderer
from materials_data_studio.tools.graph_templates import (
    TEMPLATE_NAMES,
    Binding,
    InputColumn,
    Phase,
    TemplateRequest,
    add_template,
    template_slots,
)
from materials_data_studio.tools.graph_waves import empty_document, make_wave


def peak(x, center, width):
    return np.exp(-0.5 * ((x - center) / width) ** 2)


def examples():
    rng = np.random.default_rng(42)
    x = np.linspace(0, 10, 24)
    yield "xy", dict(x=x, y=1 - np.exp(-x / 3), sigma=0.03 + x * 0.004)
    yield "lines", dict(x=x, scan_1=np.exp(-x / 2), scan_2=np.exp(-x / 5))
    yield "scatter", dict(x=x, scan_1=np.sin(x) + rng.normal(0, 0.1, len(x)), scan_2=np.cos(x),
                          sigma_x=np.full_like(x, .13), sigma_y_1=np.full_like(x, .09),
                          sigma_y_2=np.full_like(x, .07))
    peaks = np.array([17, 23, 29, 33, 39, 44, 51, 57, 61, 67, 72])
    heights = np.array([21, 45, 100, 18, 32, 72, 42, 15, 31, 25, 14])
    yield "sticks", dict(x=peaks, scan_1=heights)

    angle = np.linspace(10, 80, 1401)

    def scan(shift):
        return 3 + sum(h * peak(angle, a + shift, 0.26) for a, h in zip(peaks, heights, strict=True))

    scans = dict(angle=angle, scan_1=scan(0), scan_2=scan(0.6), scan_3=scan(1.2))
    yield "xrd_stack", scans
    yield "xrd_parent", dict(**scans, phase_1_angle=peaks, phase_1_intensity=heights)
    temp = np.linspace(100, 300, 61)
    yield "xrd_map", dict(angle=np.tile(angle, len(temp)), condition=np.repeat(temp, len(angle)),
                          intensity=np.concatenate([scan(2 * np.sin(t / 70)) for t in temp]))
    yield "xrd_rietveld", dict(angle=angle, observed=scan(0.04) + rng.normal(0, 0.9, len(angle)),
                               calculated=scan(0), phase_1_angle=peaks[::2], phase_2_angle=peaks[1::2])

    t = np.linspace(2, 300, 100)
    fc = 0.001 + 0.02 / (1 + np.exp((t - 105) / 15))
    yield "mpms_zfc_fc", dict(temperature=t, field=np.full_like(t, 100),
                              zfc=fc * np.minimum(1, 0.3 + t / 120), fc=fc)
    t0 = np.linspace(1, 8, 18)
    model = 5 + 0.25 * t0**2
    yield "ppms_cp", dict(temperature=t0, capacity=0.2 * t0 * (model + rng.normal(0, 0.3, len(t0))),
                          sigma=0.12 * t0, model=model)
    yield "inverse_chi_raw", dict(temperature=t, field=np.full_like(t, 100), moment=0.04 / (t + 24), fit=(t + 24) / 2)
    yield "inverse_chi", dict(temperature=t, chi=2 / (t + 24 + 25 * np.exp(-t / 25)), fit=(t + 24) / 2)
    field = np.linspace(-5, 5, 401)
    sweep = np.r_[field, field[::-1]]
    yield "mh", dict(field=sweep, moment=2 * np.tanh((sweep - np.repeat([0.12, -0.12], len(field))) / 0.2))
    yield "rho_t", dict(temperature=t, rho=0.01 + 0.3 * (t / 300)**1.6, rho2=0.04 + 0.18 * t / 300)
    cp = 25 / (1 + (80 / t)**3)
    yield "cp_t", dict(temperature=t, cp=cp + 9 * peak(t, 125, 8), cp2=cp + 5 * peak(t, 135, 14))
    yield "mr", dict(field=field, resistance=3 + 0.018 * field**2)
    yield "hall", dict(field=field, opposite=-field, raw=field * 0.6 + 0.02 * field**2,
                       other=-field * 0.6 + 0.02 * field**2)
    warm = np.linspace(80, 300, 40)
    yield "arrhenius", dict(temperature=warm, rho=0.01 * np.exp(550 / warm))
    yield "vrh", dict(temperature=warm, rho=0.001 * np.exp(35 * warm**-0.25))
    yield "carrier", dict(temperature=warm, density=1e20 * np.exp(-900 / warm))
    yield "mobility", dict(temperature=t, mobility=500 / (1 + (t / 100)**1.5))
    k = np.linspace(0, 4, 300)
    e = np.linspace(-3, 3, 200)
    band = 1.4 + np.cos(np.pi * k) + 0.25 * np.sin(1.5 * np.pi * k)
    yield "bands", dict(kpath=k, band=band, band2=-band, energy_dos=e,
                        dos=peak(abs(e), 1, 0.3) + 1.5 * peak(abs(e), 2, 0.4))
    yield "phonon", dict(kpath=k, frequency=3 * abs(np.sin(k * np.pi / 2)),
                          frequency2=5 + np.cos(np.pi * k))
    w = np.logspace(-2, 2, 52)
    yield "nyquist", dict(real=5 + 80 / (1 + w**2), imag=-80 * w / (1 + w**2))
    shift = np.linspace(100, 800, 800)
    spectrum = peak(shift, 250, 12) + 0.7 * peak(shift, 420, 18) + 0.3 * peak(shift, 650, 20)
    yield "raman", dict(shift=shift, intensity=100 * spectrum, intensity2=80 * np.roll(spectrum, 15))
    energy = np.linspace(20, 40, 180)
    background = 15 + 0.6 * (energy - 20)
    component = 50 * peak(energy, 32, 1.4)
    model = background + component + 75 * peak(energy, 28, 1.3)
    yield "xps", dict(energy=energy, intensity=model + rng.normal(0, 1.5, len(model)),
                      background=background, component=component, model=model)
    energy = np.linspace(1, 4, 100)
    for kind, exponent in (("tauc", 0.5), ("tauc_indirect", 2)):
        yield kind, dict(energy=energy, alpha=100 * np.maximum(energy - 2.1, 0)**exponent / energy)


def render(kind, values):
    count = sum(key.startswith("scan_") for key in values)
    phases = (Phase("Reference"),) if "phase_1_angle" in values else ()
    if "phase_2_angle" in values:
        phases = (Phase("Phase A"), Phase("Phase B"))
    slots = template_slots(kind, count, tuple(range(1, len(phases) + 1)))
    bindings = {}
    for slot in slots:
        if slot.key in values:
            title = {"x": "Time", "y": "Signal", "condition": "Temperature"}.get(slot.key, slot.label)
            unit = slot.unit or {"x": "s", "condition": "K"}.get(slot.key, "1")
            if kind == "sticks":
                title, unit = ("Angle", "deg") if slot.key == "x" else ("Intensity", "count")
            if slot.key == "sigma_x":
                unit = "s"
            wave = make_wave(slot.key, values[slot.key])
            bindings[slot.key] = Binding(InputColumn(title, unit, wave), unit)
    request = TemplateRequest(kind, bindings, ("A", "B", "C")[:count], phases,
                              sample_mass_mg=10, molar_mass_g_mol=50)
    doc = empty_document()
    name, doc.current = add_template(doc, request, Event())
    renderer = IgorMatplotlibRenderer()
    figure = Figure(figsize=renderer.export_size(doc.graph(name)), dpi=180)
    canvas = FigureCanvasAgg(figure)
    renderer.render(figure, doc, name)
    canvas.print_png(Path(__file__).with_name(f"{kind}.png"), metadata={"Software": "Materials Data Studio"})


if __name__ == "__main__":
    cases = dict(examples())
    if cases.keys() != TEMPLATE_NAMES.keys():
        raise ValueError("Update the gallery to match the template catalogue")
    for kind, values in cases.items():
        render(kind, values)
