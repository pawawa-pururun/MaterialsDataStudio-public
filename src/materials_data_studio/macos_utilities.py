"""Run the desktop utility services for the native Mac sheets."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from materials_data_studio.core.exceptions import DataImportError
from materials_data_studio.modules.mpms.formula import calculate_molar_mass
from materials_data_studio.tools.rasx_converter import convert_rasx_file
from materials_data_studio.tools.shannon import shannon_radii_for_element


def run_utility(command: str, request: dict[str, Any]) -> dict[str, Any]:
    if command == "utility_molar":
        formula = request["formula"].strip()
        return {"molarMass": calculate_molar_mass(formula)}
    if command == "utility_elements":
        from pymatgen.core import Element

        from materials_data_studio.tools.shannon import element_position, element_values

        elements = []
        for number in range(1, 119):
            element = Element.from_Z(number)
            row, column, block = element_position(element)
            elements.append(dict(id=number, symbol=element.symbol, row=row, column=column, block=block,
                                 values=element_values(element)))
        return {"elements": elements}
    if command == "utility_radii":
        return {"radii": [{"id": index, **asdict(row)} for index, row in enumerate(shannon_radii_for_element(request["symbol"].strip()))]}
    if command != "utility_rasx":
        raise ValueError("Unknown desktop utility.")
    directory = Path(request["directory"]) if request.get("directory") else None
    outputs = []
    for name in request["paths"]:
        source = Path(name)
        try:
            if source.suffix.lower() != ".rasx":
                raise ValueError("Choose a RASX source file.")
            result = convert_rasx_file(source, output_format=request["format"], output_directory=directory,
                                       overwrite=request.get("overwrite") is True)
        except (DataImportError, OSError, ValueError) as exc:
            outputs.append({"id": name, "name": source.name, "error": str(exc)})
        else:
            outputs.append({"id": name, "name": source.name, "destination": str(result.destination), "points": result.point_count})
    return {"conversions": outputs}
