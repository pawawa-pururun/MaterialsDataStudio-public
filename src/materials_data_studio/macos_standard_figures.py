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
    clean_label,
    parse_wavelength,
    template_slots,
)
from materials_data_studio.tools.pxp_model import PxpWave

_CIF_KINDS = {"xrd_stack", "xrd_parent", "xrd_rietveld"}


def inputs(kind: TemplateKind) -> list[Slot]:
    slots = template_slots(kind, 8 if kind in {"xrd_stack", "xrd_parent"} or kind in SERIES_STYLES else 1,
                           (1,) if kind in {"xrd_parent", "xrd_rietveld"} else ())
    return [replace(s, required=False) if s.key.startswith("scan_") and s.key != "scan_1" else s for s in slots]


def catalogue() -> list[dict]:
    return [dict(id=kind, title=title, mass=kind in {"mpms_zfc_fc", "ppms_cp"},
                 inputs=[dict(id=s.key, name=s.label, detail=s.unit, required=s.required) for s in inputs(kind)])
            for kind, title in TEMPLATE_NAMES.items()]


def _deduplicate(labels: list[str]) -> tuple[str, ...]:
    unique: list[str] = []
    for raw in labels:
        base = clean_label(raw) or "Series"
        label = base
        count = 1
        while label in unique:
            count += 1
            suffix = f" ({count})"
            label = base[:120 - len(suffix)] + suffix
        unique.append(label)
    return tuple(unique)


def _scan_labels(waves: list[PxpWave]) -> tuple[str, ...]:
    names = [wave.name for wave in waves]
    if len(set(names)) == len(names):
        return _deduplicate(names)
    resolved: list[str] = []
    for wave in waves:
        if names.count(wave.name) > 1:
            parts = [part for part in wave.igor_path.split(":") if part and part != "root"]
            folder = parts[-2] if len(parts) >= 2 else ""
            resolved.append(folder or wave.name)
        else:
            resolved.append(wave.name)
    return _deduplicate(resolved)


def _cif_entries(kind: TemplateKind, request: dict[str, Any]) -> list[tuple[Path, str]]:
    if kind not in _CIF_KINDS:
        return []
    raw_items = request.get("cifs")
    if not raw_items and request.get("cif"):
        raw_items = [request["cif"]]
    if not raw_items:
        return []
    if not isinstance(raw_items, list):
        raise ValueError("Select CIF files.")
    max_phases = 6 if kind == "xrd_rietveld" else 5
    if len(raw_items) > max_phases:
        raise ValueError(f"Select at most {max_phases} reference CIF files.")
    entries: list[tuple[Path, str]] = []
    for item in raw_items:
        if isinstance(item, dict):
            raw_path = item.get("path", "")
            custom_label = str(item.get("label", "")).strip()
        else:
            raw_path = item
            custom_label = ""
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError("Select a CIF file.")
        path = Path(raw_path).resolve(strict=True)
        if not path.is_file() or path.suffix.lower() != ".cif":
            raise ValueError("Select a CIF file.")
        entries.append((path, custom_label or path.stem))
    return entries


def build(document: EditableGraphDocument, request: dict[str, Any]) -> tuple[str, GraphState]:
    kind: TemplateKind = request["name"]
    if kind not in TEMPLATE_NAMES:
        raise ValueError("Unknown standard template.")
    source = document.render_source()
    bindings: dict[str, Binding] = {}
    scan_waves: list[PxpWave] = []
    cifs = _cif_entries(kind, request)
    for slot in inputs(kind):
        if cifs and slot.key.startswith("phase_"):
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
            if slot.key != f"scan_{len(scan_waves) + 1}":
                raise ValueError("Assign scans in order without gaps.")
            scan_waves.append(wave)
    phases: tuple[Phase, ...] = ()
    if cifs:
        wavelength = parse_wavelength(request.get("wavelength"))
        labels = _deduplicate([label for _, label in cifs])
        phases = tuple(Phase(label, path, wavelength) for (path, _), label in zip(cifs, labels, strict=True))
    elif "phase_1_angle" in bindings:
        phases = (Phase("Reference"),)
    mass = molar = None
    if kind in {"mpms_zfc_fc", "ppms_cp"}:
        mass, molar = float(request["mass"]), float(request["molar"])
    normalize = bool(request.get("normalize", False)) if kind in {"xrd_stack", "xrd_parent", "xrd_map"} else False
    palette = request.get("palette") or "journal_classic"
    return add_template(
        document,
        TemplateRequest(
            kind,
            bindings,
            _scan_labels(scan_waves),
            phases,
            normalize=normalize,
            sample_mass_mg=mass,
            molar_mass_g_mol=molar,
            palette=palette,
        ),
        Event(),
    )
