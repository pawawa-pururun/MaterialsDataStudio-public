"""Native Graph Editor adapters for the shared scientific plot definitions."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from threading import Event
from typing import Any

from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_templates import (
    SERIES_STYLES,
    TEMPLATE_NAMES,
    Binding,
    InputColumn,
    Phase,
    Slot,
    TemplateKind,
    TemplateRequest,
    add_template,
    template_slots,
)


def inputs(kind: TemplateKind) -> list[Slot]:
    slots = template_slots(kind, 8 if kind in {"xrd_stack", "xrd_parent"} or kind in SERIES_STYLES else 1,
                           (1,) if kind in {"xrd_parent", "xrd_rietveld"} else ())
    return [replace(s, required=False) if s.key.startswith("scan_") and s.key != "scan_1" else s for s in slots]


def catalogue() -> list[dict]:
    return [dict(id=kind, title=title, mass=kind in {"mpms_zfc_fc", "ppms_cp"},
                 inputs=[dict(id=s.key, name=s.label, detail=s.unit, required=s.required) for s in inputs(kind)])
            for kind, title in TEMPLATE_NAMES.items()]


def build(document: EditableGraphDocument, request: dict[str, Any]) -> tuple[str, GraphState]:
    kind: TemplateKind = request["name"]
    if kind not in TEMPLATE_NAMES:
        raise ValueError("Unknown standard template.")
    source = document.render_source()
    bindings = {}
    labels = []
    cif = request.get("cif") if kind in {"xrd_parent", "xrd_rietveld"} else None
    for slot in inputs(kind):
        if cif and slot.key.startswith("phase_"):
            continue
        path = request["bindings"].get(slot.key)
        if not path and not slot.required:
            continue
        wave = source.wave(path) if path else None
        if wave is None:
            raise ValueError(f"Select a wave for {slot.label}.")
        unit = wave.data_units or slot.unit or "1"
        bindings[slot.key] = Binding(InputColumn(wave.name, unit, wave), unit)
        if slot.key.startswith("scan_"):
            if slot.key != f"scan_{len(labels)+1}":
                raise ValueError("Assign scans in order without gaps.")
            labels.append(wave.name)
    phases = ()
    if cif:
        path = Path(cif).resolve(strict=True)
        if path.suffix.lower() != ".cif":
            raise ValueError("Select a CIF file.")
        phases = (Phase(path.stem, path, float(request["wavelength"])),)
    elif "phase_1_angle" in bindings:
        phases = (Phase("Reference"),)
    mass = molar = None
    if kind in {"mpms_zfc_fc", "ppms_cp"}:
        mass, molar = float(request["mass"]), float(request["molar"])
    return add_template(document, TemplateRequest(kind, bindings, tuple(labels), phases,
                                                  sample_mass_mg=mass, molar_mass_g_mol=molar,
                                                  palette=request.get("palette", "journal_classic")), Event())
