"""Read local-environment Shannon radii from pymatgen's element dataset."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ShannonRadius:
    """One oxidation-state, coordination, and spin-specific radius entry."""

    oxidation_state: int
    coordination: str
    spin: str
    ionic_radius_a: float
    crystal_radius_a: float


def roman_numeral_value(value: str) -> int:
    """Convert pymatgen's Roman-numeral coordination label to a sort value."""
    numerals = {"I": 1, "V": 5, "X": 10}
    total = 0
    previous = 0
    for character in reversed(value.rstrip("SQ")):
        current = numerals.get(character, 0)
        total += -current if current < previous else current
        previous = max(previous, current)
    return total


def shannon_radii_for_element(symbol: str) -> list[ShannonRadius]:
    """Return all Shannon-radius rows for an element, sourced from pymatgen."""
    from pymatgen.core import Element

    raw: Any = Element(symbol).data.get("Shannon radii", {})
    rows: list[ShannonRadius] = []
    if not isinstance(raw, dict):
        return rows
    for oxidation_text, coordinations in raw.items():
        if not isinstance(coordinations, dict):
            continue
        for coordination, spin_states in coordinations.items():
            if not isinstance(spin_states, dict):
                continue
            for spin, radii in spin_states.items():
                if not isinstance(radii, dict):
                    continue
                ionic = radii.get("ionic_radius")
                crystal = radii.get("crystal_radius")
                if not isinstance(ionic, (int, float)) or not isinstance(
                    crystal, (int, float)
                ):
                    continue
                rows.append(
                    ShannonRadius(
                        oxidation_state=int(oxidation_text),
                        coordination=str(coordination),
                        spin=str(spin) or "—",
                        ionic_radius_a=float(ionic),
                        crystal_radius_a=float(crystal),
                    )
                )
    return sorted(
        rows,
        key=lambda row: (
            row.oxidation_state,
            roman_numeral_value(row.coordination),
            row.coordination,
            row.spin,
        ),
    )


def element_values(element):
    from pymatgen.analysis.molecule_structure_comparator import CovalentRadius

    values = (element.atomic_radius, CovalentRadius.radius.get(element.symbol), element.data.get("X"))
    return tuple(float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None
                 for value in values)

def element_position(element):
    atomic_number = element.Z
    if 57 <= atomic_number <= 71:
        row, column = 8, atomic_number - 54
    elif 89 <= atomic_number <= 103:
        row, column = 9, atomic_number - 86
    else:
        group = element.group
        if group is None:
            raise ValueError("Unknown element group.")
        row, column = int(element.row), int(group)
    block = (
        "f"
        if 57 <= atomic_number <= 71 or 89 <= atomic_number <= 103
        else "s"
        if atomic_number == 2
        else str(element.block)
    )
    return row, column, block
