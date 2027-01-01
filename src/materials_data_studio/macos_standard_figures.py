"""Native Graph Editor adapters for the shared scientific plot definitions."""
from __future__ import annotations

from dataclasses import replace
from itertools import cycle
from pathlib import Path
from threading import Event
from typing import Any, TypeGuard

from materials_data_studio.graph_mcp.inputs import MAX_CELLS
from materials_data_studio.plotting.colors import igor_color
from materials_data_studio.plotting.palettes import FIGURE_PALETTES, PaletteId
from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_templates import (
    SERIES_STYLES,
    TEMPLATE_NAMES,
    VARIABLE_SERIES,
    Binding,
    InputColumn,
    Phase,
    Slot,
    TemplateKind,
    TemplateRequest,
    add_template,
    bound_series_slots,
    clean_label,
    heading_parts,
    input_hints,
    parse_chi0,
    parse_wavelength,
    read_template_table,
    scatter_error_key,
    series_columns,
    series_slots,
    template_slots,
)
from materials_data_studio.tools.pxp_model import PxpWave

_CIF_KINDS = {"xrd_stack", "xrd_parent", "xrd_rietveld"}


def inputs(kind: TemplateKind, count: int = 1) -> list[Slot]:
    if kind == "xrd_rietveld":
        return list(template_slots(kind, 1, tuple(range(1, count + 1))))
    return list(template_slots(kind, count, (1,) if kind == "xrd_parent" else ()))


def extra_slots(kind: TemplateKind) -> tuple[Slot, ...]:
    """Send a single repeatable group to SwiftUI, not a preallocated list."""
    if kind == "xrd_map":
        return template_slots("xrd_stack", 2)[1:]
    if kind == "scatter":
        return template_slots(kind, 2)[4:]
    if kind in {"xrd_parent", "xrd_stack"} or kind in SERIES_STYLES:
        return template_slots(kind, 2)[2:]
    if kind in VARIABLE_SERIES:
        return series_slots(kind, 2 if kind == "xps" else 3)[len(inputs(kind)):]
    return ()


def file_key(column: InputColumn) -> str:
    from hashlib import sha256

    from materials_data_studio.tools.graph_templates import LoadedTable

    if not isinstance(column.source, LoadedTable):
        return ""
    return sha256(column.source.path.name.casefold().encode()).hexdigest()


def file_columns(paths: list[str], stop: Event) -> dict[str, InputColumn]:
    columns = {}
    cells = 0
    for i, path in enumerate(paths):
        if stop.is_set():
            raise InterruptedError("Cancelled")
        table = read_template_table(Path(path), stop)
        cells += table.cells
        if cells > MAX_CELLS:
            raise ValueError("Select fewer measurement files.")
        for j, header in enumerate(table.table.headings):
            name, unit = heading_parts(header)
            columns[f"@file:{i}:{j}"] = InputColumn(name or str(j + 1), unit, table, j)
    return columns


def column_details(columns: dict[str, InputColumn]) -> list[dict]:
    """Suggest role IDs and attach only the first five data rows to the sheet."""
    from materials_data_studio.tools.graph_templates import LoadedTable

    groups: dict[str, list[str]] = {}
    for key in columns:
        groups.setdefault(key.rsplit(":", 1)[0], []).append(key)
    result = []
    for group, keys in groups.items():
        source = columns[keys[0]].source
        assert isinstance(source, LoadedTable)
        samples = source.table.preview([columns[k].index for k in keys], 0, 5)
        candidates = [(i, columns[key]) for i, key in enumerate(keys, 1)]
        roles: dict[int, list[str]] = {i: [] for i, _ in candidates}
        if len(groups) == 1:
            for i, index in enumerate(series_columns(candidates)):
                roles[index].append(f"scan_{i}" if i else "x")
            plain = [(i, c) for i, c in candidates if not scatter_error_key(c.title)]
            if len(plain) != len(candidates):
                for i, index in enumerate(series_columns(plain)):
                    roles[index].append(f"scatter:scan_{i}" if i else "scatter:x")
                for i, c in candidates:
                    if key := scatter_error_key(c.title):
                        roles[i].append("scatter:" + key)
        if len(keys) == 2:
            scan = int(group.split(":")[1]) + 1
            for i, index in enumerate(series_columns(candidates, diffraction=True)):
                role = f"scan_{scan}" if i else ("angle" if scan == 1 else f"angle_{scan}")
                roles[index].append("xrd:" + role)
        for i, column in candidates:
            result.append(dict(id=keys[i-1], name=column.display, fileKey=file_key(column), detail=column.unit, heading=column.title,
                               suggestedRoles=roles[i],
                               sampleValues=["" if row[i-1] is None else str(row[i-1]) for row in samples]))
    return result


def catalogue() -> list[dict]:
    return [dict(id=kind, title=title, mass=kind in {"mpms_zfc_fc", "ppms_cp", "inverse_chi_raw"},
                 inputs=[dict(id=s.key, name=s.label, detail=s.unit, required=s.required, hints=input_hints(s)) for s in inputs(kind)],
                 extra=[dict(id=s.key, name=s.label, detail=s.unit, required=s.required, hints=input_hints(s)) for s in extra_slots(kind)])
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


def bind_column(request: dict[str, Any], key: str, column: InputColumn, default_unit: str) -> Binding:
    unit = request.get("units", {}).get(key, "").strip() or column.unit or default_unit or "1"
    rows = None
    span = request.get("rows", {}).get(key, "").strip()
    if span:
        try:
            first, last = map(int, span.split(":"))
        except ValueError as error:
            raise ValueError("Use a one-based range such as 1:50.") from error
        if not 1 <= first <= last:
            raise ValueError("Use a one-based range such as 1:50.")
        rows = (first - 1, last)
    factor, offset = 1., 0.
    if request.get("convertUnits") and column.unit and unit != column.unit:
        factor, offset = conversion(column.unit, unit)
    return Binding(column, unit, rows, factor, offset)


def conversion(source: str, target: str) -> tuple[float, float]:
    """Affine conversion of supported physical quantities without sample assumptions."""
    def quantity(raw: str) -> tuple[str, float, float]:
        unit = raw.strip().replace("μ", "µ").replace("Ω", "Ω").replace("Ohm", "Ω").replace("ohm", "Ω")
        unit = unit.replace("·", "").replace(" ", "").replace("Å^-1", "1/Å").replace("Å⁻¹", "1/Å")
        special = {"°C": ("K", 1., 273.15), "degC": ("K", 1., 273.15),
                   "Å": ("m", 1e-10, 0.), "1/Å": ("1/m", 1e10, 0.),
                   "nm⁻¹": ("1/m", 1e9, 0.), "1/nm": ("1/m", 1e9, 0.),
                   "min": ("s", 60., 0.), "h": ("s", 3600., 0.),
                   "bar": ("Pa", 1e5, 0.), "kbar": ("Pa", 1e8, 0.),
                   "degree": ("deg", 1., 0.), "°": ("deg", 1., 0.), "rad": ("deg", 57.29577951308232, 0.),
                   "Oe": ("T", 1e-4, 0.), "kOe": ("T", .1, 0.)}
        if unit in special:
            return special[unit]
        scales = {"": 1., "k": 1e3, "M": 1e6, "G": 1e9, "c": .01, "m": 1e-3, "µ": 1e-6,
                  "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}
        for base in ("Ωcm", "Ωm", "J/K", "J/(molK²)", "emu/mol", "emu/g", "emu", "J/mol/K", "J/molK", "J/(molK)",
                     "V", "A", "T", "s", "g", "K", "Ω", "Hz", "W", "J", "m", "F", "Pa", "eV", "deg", "mol"):
            if unit.endswith(base) and (prefix := unit.removesuffix(base)) in scales:
                if base == "Ωcm":
                    return "Ωm", scales[prefix] * .01, 0.
                return ("J/mol/K" if base in {"J/mol/K", "J/molK", "J/(molK)"} else base), scales[prefix], 0.
        raise ValueError(f"Unsupported unit {raw}. Use input units.")

    a, scale, zero = quantity(source)
    b, dest, origin = quantity(target)
    if a != b:
        raise ValueError(f"cannot convert {source} to {target}. Use input units.")
    return scale / dest, (zero - origin) / dest


def _is_standard_palette(name: str) -> TypeGuard[PaletteId]:
    return name in FIGURE_PALETTES


def build(document: EditableGraphDocument, request: dict[str, Any],
          files: dict[str, InputColumn] | None = None, cancelled: Event | None = None) -> tuple[str, GraphState]:
    kind: TemplateKind = request["name"]
    if kind not in TEMPLATE_NAMES:
        raise ValueError("Unknown standard template.")
    source = document.render_source()
    bindings: dict[str, Binding] = {}
    scan_waves: list[PxpWave] = []
    scan_names: list[str] = []
    cifs = _cif_entries(kind, request)
    selected = request["bindings"]
    scan_count = sum(1 for key, path in selected.items() if key.startswith("scan_") and path)
    if any(not selected.get(f"scan_{i}") for i in range(1, scan_count + 1)):
        raise ValueError("Assign scans in order without gaps.")
    if kind == "xrd_map" and request.get("mapScans"):
        slots = inputs(kind)[:2] + list(template_slots("xrd_stack", max(2, scan_count))[1:])
    elif kind in VARIABLE_SERIES:
        slots = list(bound_series_slots(kind, selected))
    else:
        slots = inputs(kind, max(1, scan_count))
    if kind == "xrd_rietveld" and not cifs:
        count = sum(bool(path) for key, path in selected.items() if key.startswith("phase_"))
        slots = inputs(kind, max(1, count))
    if kind == "xrd_stack" and "phase_1_angle" in selected and not cifs:
        slots.extend(template_slots("xrd_stack", 0, (1,))[1:])
    for slot in slots:
        if cifs and slot.key.startswith("phase_"):
            continue
        path = request["bindings"].get(slot.key)
        if not path and not slot.required:
            continue
        column = (files or {}).get(path)
        if column is None:
            wave = source.wave(path) if path else None
            if wave is None:
                raise ValueError(f"Select a wave for {slot.label}.")
            column = InputColumn(wave.name, wave.data_units or "", wave)
        bindings[slot.key] = bind_column(request, slot.key, column, slot.unit)
        if slot.key.startswith("scan_"):
            if slot.key != f"scan_{len(scan_names) + 1}":
                raise ValueError("Assign scans in order without gaps.")
            if isinstance(column.source, PxpWave):
                scan_waves.append(column.source)
                scan_names.append(column.title)
            elif kind in SERIES_STYLES:
                scan_names.append(column.title or column.source.path.stem)
            else:
                scan_names.append(column.source.path.stem)
    if len(scan_waves) == len(scan_names):
        scan_names = list(_scan_labels(scan_waves))

    legends = request.get("legends", {})
    for index, name in enumerate(scan_names):
        scan_names[index] = legends.get(f"scan_{index + 1}", "").strip() or name
    phases: tuple[Phase, ...] = ()
    if cifs:
        wavelength = parse_wavelength(request.get("wavelength"))
        labels = _deduplicate([label for _, label in cifs])
        phases = tuple(Phase(label, path, wavelength) for (path, _), label in zip(cifs, labels, strict=True))
    elif "phase_1_angle" in bindings:
        count = sum(key.startswith("phase_") and key.endswith("_angle") for key in bindings)
        phases = tuple(Phase(f"Phase {i}" if count > 1 else "Reference") for i in range(1, count + 1))
    mass = molar = None
    if kind in {"mpms_zfc_fc", "ppms_cp", "inverse_chi_raw"}:
        mass, molar = float(request["mass"]), float(request["molar"])
    normalize = bool(request.get("normalize", False)) if kind in {"xrd_stack", "xrd_parent", "xrd_map"} else False
    palette = str(request.get("palette") or "journal_classic")
    custom = None
    if palette.startswith("custom:"):
        from materials_data_studio.macos_workspace import Workspace

        custom = Workspace.custom_palettes().get(palette.removeprefix("custom:"))
        if not custom:
            raise ValueError("Unknown figure palette.")
        palette = "journal_classic"
    if not _is_standard_palette(palette):
        raise ValueError("Unknown figure palette.")
    selected_graph, result = add_template(
        document,
        TemplateRequest(
            kind,
            bindings,
            _deduplicate(scan_names),
            phases,
            normalize=normalize,
            sample_mass_mg=mass,
            molar_mass_g_mol=molar,
            palette=palette,
            chi0=parse_chi0(request.get("chi0", "")) if kind in {"inverse_chi", "inverse_chi_raw"} else 0.,
        ),
        cancelled or Event(),
    )
    if custom:
        # Apply local colors only to new traces. Preview and creation share this
        # path and the real editor commits the finished graph as one undo step.
        colors = cycle(igor_color(color) for color in custom)
        start = len(document.current.graphs)
        result.graphs = result.graphs[:start] + tuple(
            replace(graph, traces=tuple(replace(t, color_igor=next(colors)) for t in graph.traces))
            for graph in result.graphs[start:]
        )
    return selected_graph, result


def build_saved(document: EditableGraphDocument, request: dict[str, Any],
                files: dict[str, InputColumn], figure: dict, cancelled: Event) -> tuple[str, GraphState]:
    from materials_data_studio.tools.graph_figure_templates import create_figure

    source = document.render_source()
    bindings = {}
    for key, spec in figure["inputs"].items():
        path = request["bindings"].get(key, "")
        column = files.get(path)
        if column is None:
            wave = source.wave(path)
            if wave is None:
                raise ValueError(f"Select a wave for {key}.")
            column = InputColumn(wave.name, wave.data_units or "", wave)
        bindings[key] = bind_column(request, key, column, spec["unit"])
    return create_figure(document, figure, bindings, cancelled)


def preview_template(document: EditableGraphDocument, request: dict[str, Any],
                     files: dict[str, InputColumn], cancelled: Event) -> str:
    """Render a temporary document without adding undo history or consuming inputs."""
    import json

    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from materials_data_studio.core.settings import create_settings
    from materials_data_studio.macos_plot import render_preview
    from materials_data_studio.tools.graph_figure_templates import PRESETS
    from materials_data_studio.tools.graph_render import IgorMatplotlibRenderer

    if request.get("savedFigure"):
        saved = json.loads(str(create_settings().value(PRESETS, "{}")))
        figure = saved.get(request["name"], {}).get("figure")
        if figure is None:
            raise ValueError("Template no longer available.")
        selected, state = build_saved(document, request, files, figure, cancelled)
    else:
        selected, state = build(document, request, files, cancelled)
    staged = replace(document, current=state)
    width, height = IgorMatplotlibRenderer.export_size(staged.graph(selected))
    canvas = Figure(figsize=(width, height), dpi=min(130, 1400 / max(width, height)))
    FigureCanvasAgg(canvas)
    IgorMatplotlibRenderer().render(canvas, staged, selected)
    return render_preview(canvas)


def input_recipe(document: EditableGraphDocument, request: dict[str, Any],
                 files: dict[str, InputColumn], saved: dict) -> dict:
    """Use the desktop field format. Never persist measurement paths or arrays."""
    kind = request.get("kind")
    recipe: dict[str, Any]
    if kind is None:
        figure = saved.get(request["source"], {}).get("figure")
        if figure is None:
            raise ValueError("Template no longer available.")
        recipe = {"figure": figure}
    else:
        if kind not in TEMPLATE_NAMES:
            raise ValueError("Unknown standard template.")
        added = int(request.get("added", 0))
        if added < 0:
            raise ValueError("Invalid series count.")
        references = int(request.get("referenceCount", 0))
        if references < 0 or (references and kind not in _CIF_KINDS):
            raise ValueError("Invalid reference count.")
        recipe = dict(kind=kind, palette=request.get("palette", "journal_classic"),
                      normalize=bool(request.get("normalize")), added=added,
                      mapScans=kind == "xrd_map" and bool(request.get("mapScans")),
                      count=1, phases=[True] * references or ([False] if kind in {"xrd_parent", "xrd_rietveld"} else []))
    if kind in {"inverse_chi", "inverse_chi_raw"}:
        recipe["chi0"] = parse_chi0(request.get("chi0", ""))
    fields: dict[str, Any] = {}
    keys = {}
    source = document.render_source()
    for key, path in request["bindings"].items():
        if not path:
            fields[key] = None
            continue
        column = files.get(path)
        if column is not None:
            index, heading = int(path.split(":")[1]), column.title
            keys[key] = file_key(column)
        else:
            wave = source.wave(path)
            if wave is None:
                raise ValueError(f"Select a wave for {key}.")
            index, heading = -1, wave.igor_path
            column = InputColumn(wave.name, wave.data_units or "", wave)
        bind_column(request, key, column, "")
        fields[key] = [index, heading, request.get("units", {}).get(key, "").strip(),
                       request.get("rows", {}).get(key, "").strip(), request.get("legends", {}).get(key, "").strip()]
    if kind is not None:
        if kind in VARIABLE_SERIES:
            recipe["count"] = recipe["added"] + (1 if kind == "xps" else 2)
        else:
            recipe["count"] = max(1, sum(bool(v) for k, v in fields.items() if k.startswith("scan_")))
    return {**recipe, "fields": fields, **({"fileKeys": keys} if keys else {})}


def saved_templates(saved: dict) -> list[dict]:
    from materials_data_studio.tools.graph_figure_templates import figure_slots

    if not saved:
        return []
    standard = {item["id"]: item for item in catalogue()}
    items = []
    for name, recipe in sorted(saved.items()):
        try:
            kind = recipe.get("kind")
            if "figure" in recipe:
                item = {"inputs": [dict(id=s.key, name=s.label, detail=s.unit)
                                   for s in figure_slots(recipe["figure"])]}
            else:
                item = dict(standard[recipe["kind"]], kind=kind)
                if kind == "xrd_stack" and "phase_1_angle" in recipe.get("fields", {}):
                    item["inputs"] = standard["xrd_parent"]["inputs"]
            fields = {}
            for key, value in recipe.get("fields", {}).items():
                index, heading, unit, rows, label = value or (-1, "", "", "", "")
                fields[key] = dict(file=int(index), heading=str(heading), fileKey=recipe.get("fileKeys", {}).get(key), unit=str(unit),
                                   rows=str(rows), legend=str(label))
            added = int(recipe.get("added", 0))
            if "figure" not in recipe:
                base = 2 if recipe.get("mapScans") or (kind in VARIABLE_SERIES and kind != "xps") else 1
                added = max(added, int(recipe.get("count", 1)) - base)
            preset = dict(fields=fields, chi0=str(recipe.get("chi0", "")), referenceCount=sum(bool(v) for v in recipe.get("phases", [])),
                          added=max(0, added),
                          palette=str(recipe.get("palette", "journal_classic")),
                          normalize=bool(recipe.get("normalize")), mapScans=bool(recipe.get("mapScans")))
            items.append(dict(item, id=name, preset=preset))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return items
