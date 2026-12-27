"""Editable local presets contain numeric refinement controls only."""

from math import isfinite

from materials_data_studio.modules.xrd.gsas import CELL, DEFAULTS, defaults, expanded_flags

CHOICES = {
    "geometry": ("Debye-Scherrer", "Bragg-Brentano"),
    "Size model": ("isotropic", "uniaxial", "ellipsoidal"),
    "Mustrain model": ("isotropic", "uniaxial", "generalized"),
}
FLAGS = (*CELL, "Zero", "Lam", "I(L2)/I(L1)", *(key for key in DEFAULTS if key != "Radius"),
         "Size", "Mustrain", "HStrain", "Background", "Peaks")


def controls(options) -> dict | None:
    if not options:
        return None
    data = {**defaults(), **options}
    fields = {k: str(v) for k, v in {**DEFAULTS, **data["values"]}.items() if k in DEFAULTS}
    for key in defaults():
        if key in CHOICES:
            fields[key] = data[key]
        elif key == "peaks":
            fields[key] = "; ".join(", ".join(map(str, row)) for row in data[key])
        elif key not in ("values", "refine"):
            fields[key] = ", ".join(map(str, data[key]))
    return dict(backend=data.get("backend", "GSAS-II"), fields=fields, choices=CHOICES,
                flags=FLAGS, selected=sorted(expanded_flags(data["refine"])))


def parse_options(current, request):
    if not current:
        raise ValueError("Select an external engine first.")
    fields = request["fields"]
    selected = set(request["selected"])
    if not selected.issubset(FLAGS):
        raise ValueError("Unknown refinement flag.")
    result = defaults()
    if current.get("backend") == "FullProf":
        result["backend"] = "FullProf"
    if set(CELL) <= selected:
        selected = (selected - set(CELL)) | {"Cell"}
    result["refine"] = sorted(selected)

    def vector(text, key, count=None):
        try:
            values = [float(s) for s in text.replace(",", " ").split()]
        except ValueError as exc:
            raise ValueError(key) from exc
        if (count is not None and len(values) != count) or not all(map(isfinite, values)):
            raise ValueError(key)
        return values

    for key, choices in CHOICES.items():
        if fields[key] not in choices:
            raise ValueError(key)
        result[key] = fields[key]
    for key in DEFAULTS:
        result["values"][key] = vector(fields[key], key, 1)[0]
    if result["values"]["Radius"] <= 0:
        raise ValueError("Radius")
    for key in ("Size axis", "Mustrain axis"):
        axis = vector(fields[key], key, 3)
        if not any(axis) or not all(v.is_integer() for v in axis):
            raise ValueError(key)
        result[key] = list(map(int, axis))
    for key in ("Size", "Mustrain", "Background", "HStrain"):
        values = vector(fields[key], key)
        if not values and key != "HStrain" and not (key == "Mustrain" and result["Mustrain model"] == "generalized"):
            raise ValueError(key)
        result[key] = values
    result["peaks"] = [vector(row, "Peaks", 4) for row in fields["peaks"].split(";") if row.strip()]
    if "Peaks" in selected and not result["peaks"]:
        raise ValueError("Peaks")
    if current.get("phase_seeds") and all(result[k] == current.get(k) for k in
                                          ("Size", "Mustrain", "HStrain", "Size model", "Mustrain model")):
        result["phase_seeds"] = current["phase_seeds"]
    return result
