"""Lazy Gemmi-backed CIF document loading, validation, and save-as."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from materials_data_studio.core.exceptions import CifValidationError, DataImportError

_CIF_NUMBER_WITH_ESD = re.compile(
    r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+))(?:\(\d+\))?([Ee][+-]?\d+)?$"
)
_CELL_UNCERTAINTY = re.compile(
    r"^([ \t]*_cell_(?:length_[abc]|angle_(?:alpha|beta|gamma))[ \t]+"
    r"[+-]?(?:\d+(?:\.\d*)?|\.\d+))[ \t]+(\(\d+\))"
    r"([Ee][+-]?\d+)?([ \t]*(?:#.*)?)(\r?\n)?$",
    re.IGNORECASE,
)
_CELL_TAGS = (
    "_cell_length_a", "_cell_length_b", "_cell_length_c",
    "_cell_angle_alpha", "_cell_angle_beta", "_cell_angle_gamma",
)
_CHEMICAL_NAME_TOKEN = re.compile(
    r"^([ \t]*_chemical_name_[A-Za-z0-9_]+[ \t]+)"
    r"([^ \t\r\n'\";#][^ \t\r\n'\";]*)([ \t]*(?:#.*)?)(\r?\n)?$",
    re.IGNORECASE,
)


def parse_cif_number(value: str) -> float:
    """Parse a CIF number while accepting a parenthesized standard uncertainty.

    CIF values such as ``2.38(4)`` represent 2.38 with an estimated standard
    uncertainty of 0.04.  Numerical simulation needs the central value, while
    the unmodified source text remains available in :class:`CifDocument`.
    """
    cleaned = value.strip().strip("'\"")
    match = _CIF_NUMBER_WITH_ESD.fullmatch(cleaned)
    if match is None:
        raise ValueError(f"'{value}' is not a valid CIF number.")
    exponent = match.group(2) or ""
    return float(match.group(1) + exponent)


@dataclass(slots=True)
class CifDocument:
    """Original and independently editable CIF text."""

    source_path: Path
    original_text: str
    edited_text: str
    source_bytes: bytes | None = None

    def revert(self) -> None:
        """Discard edits without modifying the source file."""
        self.edited_text = self.original_text


@dataclass(slots=True)
class UnitCell:
    """Editable unit-cell parameters."""

    a: float
    b: float
    c: float
    alpha: float
    beta: float
    gamma: float


@dataclass(slots=True)
class SpaceGroupInfo:
    """Explicit CIF symmetry identity and its crystal-system constraints."""

    name: str
    number: int
    crystal_system: str

    @property
    def rhombohedral_axes(self) -> bool:
        return self.crystal_system == "trigonal" and self.name.upper().endswith(":R")

    def independent_parameters(self) -> tuple[str, ...]:
        return independent_cell_parameters(self.crystal_system, rhombohedral_axes=self.rhombohedral_axes)


def independent_cell_parameters(system: str, *, rhombohedral_axes: bool = False) -> tuple[str, ...]:
    """Return the independent parameters in the selected cell setting."""
    if rhombohedral_axes:
        return ("a", "alpha")
    return {
        "cubic": ("a",),
        "tetragonal": ("a", "c"),
        "orthorhombic": ("a", "b", "c"),
        "trigonal": ("a", "c"),
        "hexagonal": ("a", "c"),
        "monoclinic": ("a", "b", "c", "beta"),
    }.get(system.lower(), ("a", "b", "c", "alpha", "beta", "gamma"))


@dataclass(slots=True)
class AtomSite:
    """Editable atom-site fields without implicit symmetry operations."""

    label: str
    species: str
    fract_x: float
    fract_y: float
    fract_z: float
    occupancy: float = 1.0
    displacement: float | None = None


def _gemmi():  # type: ignore[no-untyped-def]
    """Import Gemmi only when CIF functionality is requested."""
    try:
        import gemmi
    except ImportError as exc:
        raise DataImportError(
            "CIF support requires Gemmi. Synchronize the project environment first."
        ) from exc
    return gemmi


def _read_cif(text: str):  # type: ignore[no-untyped-def]
    """Parse CIF, tolerating legacy cell and chemical-name token spellings."""
    try:
        return _gemmi().cif.read_string(text)
    except (RuntimeError, ValueError):
        # Repair only the known malformed scalar spelling after strict parsing
        # failed. Quoted values and semicolon text remain untouched.
        lines = []
        in_text = False
        for line in text.splitlines(keepends=True):
            if line.startswith(";"):
                in_text = not in_text
            if not in_text:
                line = _CELL_UNCERTAINTY.sub(r"\1\2\3\4\5", line)
                name = _CHEMICAL_NAME_TOKEN.fullmatch(line)
                if name is not None and not name[2].isascii():
                    line = name[1] + _gemmi().cif.quote(name[2]) + name[3] + (name[4] or "")
            lines.append(line)
        repaired = "".join(lines)
        if repaired == text:
            raise
        return _gemmi().cif.read_string(repaired)


def read_cif_structure(text: str) -> tuple[Any, Any]:
    """Return the document and its unique structure block, retaining metadata."""
    parsed = _read_cif(text)
    if len(parsed) == 1:
        return parsed, parsed[0]
    cells = [block for block in parsed if all(block.find_value(tag) for tag in _CELL_TAGS)]
    structures = [block for block in cells if all(block.find_loop(tag) for tag in (
        "_atom_site_label", "_atom_site_fract_x", "_atom_site_fract_y", "_atom_site_fract_z",
    ))]
    candidates = structures or cells
    if len(candidates) != 1:
        raise ValueError("CIF must contain one unambiguous structural data block")
    return parsed, candidates[0]


def load_cif(path: Path) -> CifDocument:
    """Load and validate a CIF while retaining its exact original text."""
    try:
        source_bytes = path.read_bytes()
        text = source_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        document = _read_cif(text)
        if len(document) == 0:
            raise ValueError("The CIF has no data block.")
    except (OSError, RuntimeError, ValueError) as exc:
        raise DataImportError(f"Could not parse CIF '{path.name}': {exc}") from exc
    return CifDocument(path, text, text, source_bytes)


def resolve_space_group(
    name: str = "", number: int = 0, *, alpha: float = 0.0, gamma: float = 0.0, setting: str = "",
) -> SpaceGroupInfo:
    """Resolve an H-M symbol or International Tables number with Gemmi."""
    gemmi = _gemmi()
    cleaned_name = name.strip().strip("'\"")
    preference = setting if setting in {"R", "H"} else ""
    if preference:
        alpha = gamma = 0.0
    group = gemmi.find_spacegroup_by_name(cleaned_name, alpha, gamma, preference) if cleaned_name else None
    if group is None and number:
        group = gemmi.find_spacegroup_by_number(number)
        if group is not None and group.ext in {"H", "R"}:
            group = gemmi.find_spacegroup_by_name(group.hm, alpha, gamma, preference)
    if group is None:
        raise CifValidationError(
            "The space-group symbol or International Tables number is not recognized."
        )
    return SpaceGroupInfo(
        str(group.xhm()),
        int(group.number),
        str(group.crystal_system_str()).lower(),
    )


_SPACE_GROUP_NAME_TAGS = (
    "_space_group_name_H-M_alt",
    "_space_group.name_H-M_alt",
    "_symmetry_space_group_name_H-M",
    "_symmetry_space_group_name_H_M",
)
_SPACE_GROUP_NUMBER_TAGS = (
    "_space_group_IT_number",
    "_space_group.IT_number",
    "_symmetry_Int_Tables_number",
)
_SPACE_GROUP_HALL_TAGS = (
    "_space_group_name_Hall",
    "_space_group.name_Hall",
    "_symmetry_space_group_name_Hall",
)
_SYMMETRY_OPERATION_TAGS = (
    "_space_group_symop_operation_xyz",
    "_space_group_symop.operation_xyz",
    "_symmetry_equiv_pos_as_xyz",
    "_space_group_symop_operation_xyz_",
    "_symmetry_equiv_pos_as_xyz_",
)


def _first_value(block: Any, tags: tuple[str, ...]) -> str:
    for tag in tags:
        value = str(block.find_value(tag) or "").strip().strip("'\"")
        if value and value not in {"?", "."}:
            return value
    return ""


def _symmetry_from_block(block: Any) -> SpaceGroupInfo:
    name = _first_value(block, _SPACE_GROUP_NAME_TAGS)
    number_text = _first_value(block, _SPACE_GROUP_NUMBER_TAGS)
    number = int(parse_cif_number(number_text)) if number_text else 0
    hall = _first_value(block, _SPACE_GROUP_HALL_TAGS)
    if hall and ":" not in name:
        group = next((group for group in _gemmi().spacegroup_table() if group.hall == hall), None)
        if group is not None:
            name = group.xhm()
    if not name and not number:
        for tag in _SYMMETRY_OPERATION_TAGS:
            operations = block.find_values(tag)
            if operations:
                gemmi = _gemmi()
                try:
                    group = gemmi.find_spacegroup_by_ops(
                        gemmi.GroupOps([gemmi.Op(gemmi.cif.as_string(op)) for op in operations])
                    )
                except (ValueError, RuntimeError):
                    continue
                if group is not None:
                    name = group.xhm()
                    break
    setting = _first_value(block, (
        "_space_group_IT_coordinate_system_code", "_space_group.IT_coordinate_system_code",
    )).upper()
    alpha = parse_cif_number(_first_value(block, ("_cell_angle_alpha",)) or "0")
    gamma = parse_cif_number(_first_value(block, ("_cell_angle_gamma",)) or "0")
    return resolve_space_group(name or ("" if number else "P 1"), number, alpha=alpha, gamma=gamma, setting=setting)


def extract_cif_symmetry(document: CifDocument, *, block: Any = None) -> SpaceGroupInfo:
    """Read the supplied space group in the coordinate setting of the CIF."""
    try:
        if block is None:
            _parsed, block = read_cif_structure(document.edited_text)
        return _symmetry_from_block(block)
    except (RuntimeError, ValueError, TypeError) as exc:
        if isinstance(exc, CifValidationError):
            raise
        raise CifValidationError(f"Could not read CIF space-group symmetry: {exc}") from exc


def complete_trigonal_operations(block: Any) -> None:
    """Give the simulator operations in the same axes as the CIF cell."""
    if any(block.find_values(tag) for tag in _SYMMETRY_OPERATION_TAGS if "." not in tag):
        return
    dotted_ops = block.find_values("_space_group_symop.operation_xyz")
    if dotted_ops:
        triplets = list(dotted_ops)
    else:
        try:
            symmetry = _symmetry_from_block(block)
        except (CifValidationError, ValueError):
            return
        if symmetry.crystal_system != "trigonal":
            return
        gemmi = _gemmi()
        group = gemmi.find_spacegroup_by_name(symmetry.name)
        triplets = [gemmi.cif.quote(op.triplet()) for op in group.operations()]
    loop = block.init_loop("_space_group_symop_", ["operation_xyz"])
    for triplet in triplets:
        loop.add_row([triplet])


def constrain_unit_cell(
    cell: UnitCell,
    symmetry: SpaceGroupInfo,
    *,
    changed_parameter: str = "a",
) -> UnitCell:
    """Apply conventional crystal-system metric constraints to a unit cell."""
    values = {
        "a": cell.a,
        "b": cell.b,
        "c": cell.c,
        "alpha": cell.alpha,
        "beta": cell.beta,
        "gamma": cell.gamma,
    }
    system = symmetry.crystal_system
    if system == "cubic":
        length = values[changed_parameter] if changed_parameter in {"a", "b", "c"} else cell.a
        values.update(a=length, b=length, c=length, alpha=90.0, beta=90.0, gamma=90.0)
    elif system == "tetragonal":
        length = values[changed_parameter] if changed_parameter in {"a", "b"} else cell.a
        values.update(a=length, b=length, alpha=90.0, beta=90.0, gamma=90.0)
    elif system == "orthorhombic":
        values.update(alpha=90.0, beta=90.0, gamma=90.0)
    elif system == "hexagonal" or (system == "trigonal" and not symmetry.rhombohedral_axes):
        length = values[changed_parameter] if changed_parameter in {"a", "b"} else cell.a
        values.update(a=length, b=length, alpha=90.0, beta=90.0, gamma=120.0)
    elif system == "trigonal":
        length = values[changed_parameter] if changed_parameter in {"a", "b", "c"} else cell.a
        angle = (
            values[changed_parameter]
            if changed_parameter in {"alpha", "beta", "gamma"}
            else cell.alpha
        )
        values.update(
            a=length,
            b=length,
            c=length,
            alpha=angle,
            beta=angle,
            gamma=angle,
        )
    elif system == "monoclinic":
        values.update(alpha=90.0, gamma=90.0)
    return UnitCell(**values)


def validate_cif_text(text: str, *, block: Any = None) -> None:
    """Validate edited CIF syntax and basic cell geometry."""
    try:
        if block is None:
            _document, block = read_cif_structure(text)
        lengths = [
            parse_cif_number(block.find_value(tag))
            for tag in ("_cell_length_a", "_cell_length_b", "_cell_length_c")
        ]
        angles = [
            parse_cif_number(block.find_value(tag))
            for tag in ("_cell_angle_alpha", "_cell_angle_beta", "_cell_angle_gamma")
        ]
    except (RuntimeError, ValueError, TypeError) as exc:
        raise CifValidationError(f"The edited CIF is invalid: {exc}") from exc
    if any(length <= 0 for length in lengths):
        raise CifValidationError("Unit-cell lengths must be positive.")
    if any(not 0 < angle < 180 for angle in angles):
        raise CifValidationError("Unit-cell angles must be between 0 and 180 degrees.")


def extract_cell(document: CifDocument, *, block: Any = None) -> UnitCell:
    """Read cell constants independently of atomic positions and occupancies."""
    if block is None:
        _parsed, block = read_cif_structure(document.edited_text)
    return UnitCell(*(parse_cif_number(block.find_value(tag)) for tag in _CELL_TAGS))


def extract_cif_tables(document: CifDocument, *, block: Any = None) -> tuple[UnitCell, list[AtomSite], list[str]]:
    """Extract editable cell/site tables while reporting partial occupancy."""
    try:
        if block is None:
            _parsed, block = read_cif_structure(document.edited_text)
        cell = UnitCell(
            *[
                parse_cif_number(block.find_value(tag))
                for tag in (
                    "_cell_length_a",
                    "_cell_length_b",
                    "_cell_length_c",
                    "_cell_angle_alpha",
                    "_cell_angle_beta",
                    "_cell_angle_gamma",
                )
            ]
        )
        label_column = block.find_loop("_atom_site_label")
        if not label_column:
            raise ValueError("The CIF has no atom-site loop.")
        loop = label_column.get_loop()
        tags = list(loop.tags)
        required = {
            "label": "_atom_site_label",
            "fract_x": "_atom_site_fract_x",
            "fract_y": "_atom_site_fract_y",
            "fract_z": "_atom_site_fract_z",
        }
        indices = {name: tags.index(tag) for name, tag in required.items()}
        species_index = tags.index("_atom_site_type_symbol") if "_atom_site_type_symbol" in tags else None
        occupancy_index = (
            tags.index("_atom_site_occupancy") if "_atom_site_occupancy" in tags else None
        )
        displacement_tag = next(
            (
                tag
                for tag in ("_atom_site_U_iso_or_equiv", "_atom_site_B_iso_or_equiv")
                if tag in tags
            ),
            None,
        )
        displacement_index = tags.index(displacement_tag) if displacement_tag else None
        values = loop.values
        width = loop.width()
        gemmi = _gemmi()
        sites = []
        warnings = []
        for start in range(0, len(values), width):
            row = values[start : start + width]
            label = str(gemmi.cif.as_string(row[indices["label"]]))
            if species_index is None:
                # CIF permits atom labels to supply the element when type_symbol
                # is absent (common in older COD entries). Do not alter source.
                match = re.match(r"([A-Z][a-z]?)", label)
                species = match.group(1) if match else ""
                if not species or gemmi.Element(species).atomic_number < 1:
                    raise ValueError(f"Cannot infer the element from atom label '{label}'.")
            else:
                species = str(gemmi.cif.as_string(row[species_index]))
            occupancy = (
                parse_cif_number(row[occupancy_index])
                if occupancy_index is not None and row[occupancy_index] not in {"?", "."}
                else 1.0
            )
            displacement = (
                parse_cif_number(row[displacement_index])
                if displacement_index is not None and row[displacement_index] not in {"?", "."}
                else None
            )
            site = AtomSite(
                label=label,
                species=species,
                fract_x=parse_cif_number(row[indices["fract_x"]]),
                fract_y=parse_cif_number(row[indices["fract_y"]]),
                fract_z=parse_cif_number(row[indices["fract_z"]]),
                occupancy=occupancy,
                displacement=displacement,
            )
            sites.append(site)
            if occupancy < 1.0:
                warnings.append(
                    f"Site {site.label} is partially occupied ({occupancy:g}); "
                    "disorder is preserved without symmetry expansion."
                )
        return cell, sites, warnings
    except (RuntimeError, ValueError, TypeError) as exc:
        raise CifValidationError(f"Could not extract editable CIF tables: {exc}") from exc


def _validate_tables(cell: UnitCell, sites: list[AtomSite]) -> None:
    values = dataclass_values = (
        cell.a,
        cell.b,
        cell.c,
        cell.alpha,
        cell.beta,
        cell.gamma,
    )
    if any(not math.isfinite(value) for value in values):
        raise CifValidationError("Unit-cell values must be finite.")
    if any(length <= 0 for length in dataclass_values[:3]):
        raise CifValidationError("Unit-cell lengths must be positive.")
    if any(not 0 < angle < 180 for angle in dataclass_values[3:]):
        raise CifValidationError("Unit-cell angles must be between 0 and 180 degrees.")
    for site in sites:
        if not site.label.strip() or not site.species.strip():
            raise CifValidationError("Every atom site requires a label and species.")
        numeric = (site.fract_x, site.fract_y, site.fract_z, site.occupancy)
        if any(not math.isfinite(value) for value in numeric):
            raise CifValidationError(f"Site {site.label} contains a non-finite value.")
        if not 0 <= site.occupancy <= 1:
            raise CifValidationError(f"Site {site.label} occupancy must be between 0 and 1.")
        if site.displacement is not None and not math.isfinite(site.displacement):
            raise CifValidationError(f"Site {site.label} displacement parameter must be finite.")


def update_cif_tables(
    document: CifDocument,
    cell: UnitCell,
    sites: list[AtomSite],
    symmetry: SpaceGroupInfo | None = None,
) -> list[str]:
    """Apply table edits while preserving unrelated tags and the supplied space group."""
    if symmetry is not None:
        symmetry = resolve_space_group(symmetry.name, symmetry.number)
        cell = constrain_unit_cell(cell, symmetry)
    _validate_tables(cell, sites)
    try:
        parsed, block = read_cif_structure(document.edited_text)
        if symmetry is not None:
            name_tags = _SPACE_GROUP_NAME_TAGS
            number_tags = _SPACE_GROUP_NUMBER_TAGS
            existing_name_tags = [tag for tag in name_tags if block.find_value(tag)]
            existing_number_tags = [tag for tag in number_tags if block.find_value(tag)]
            for tag in existing_name_tags or [name_tags[0]]:
                block.set_pair(tag, _gemmi().cif.quote(symmetry.name))
            for tag in existing_number_tags or [number_tags[0]]:
                block.set_pair(tag, str(symmetry.number))
        for tag, value in zip(
            (
                "_cell_length_a",
                "_cell_length_b",
                "_cell_length_c",
                "_cell_angle_alpha",
                "_cell_angle_beta",
                "_cell_angle_gamma",
            ),
            (cell.a, cell.b, cell.c, cell.alpha, cell.beta, cell.gamma),
            strict=True,
        ):
            block.set_pair(tag, f"{value:.12g}")
        loop = block.find_loop("_atom_site_label").get_loop()
        tags = list(loop.tags)
        if "_atom_site_type_symbol" not in tags:
            loop.add_columns(["_atom_site_type_symbol"], "?")
            tags = list(loop.tags)
        required_tags = (
            "_atom_site_label",
            "_atom_site_type_symbol",
            "_atom_site_fract_x",
            "_atom_site_fract_y",
            "_atom_site_fract_z",
        )
        for tag in required_tags:
            if tag not in tags:
                raise ValueError(f"Required atom-site tag {tag} is missing.")
        if "_atom_site_occupancy" not in tags:
            loop.add_columns(["_atom_site_occupancy"], "1")
            tags = list(loop.tags)
        displacement_tag = next(
            (
                tag
                for tag in ("_atom_site_U_iso_or_equiv", "_atom_site_B_iso_or_equiv")
                if tag in tags
            ),
            None,
        )
        if displacement_tag is None and any(site.displacement is not None for site in sites):
            displacement_tag = "_atom_site_U_iso_or_equiv"
            loop.add_columns([displacement_tag], "?")
            tags = list(loop.tags)

        # Gemmi materializes loop.values as a Python list on every access.
        # Read it once, even for CIFs with thousands of sites.
        old_values = loop.values
        width = loop.width()
        tag_indices = {tag: index for index, tag in enumerate(tags)}
        new_rows: list[list[str]] = []
        for row_index, site in enumerate(sites):
            start = row_index * width
            row = old_values[start : start + width] if start < len(old_values) else ["?"] * width
            replacements: dict[str, Any] = {
                "_atom_site_label": site.label.strip(),
                "_atom_site_type_symbol": site.species.strip(),
                "_atom_site_fract_x": site.fract_x,
                "_atom_site_fract_y": site.fract_y,
                "_atom_site_fract_z": site.fract_z,
                "_atom_site_occupancy": site.occupancy,
            }
            if displacement_tag is not None:
                replacements[displacement_tag] = (
                    "?" if site.displacement is None else site.displacement
                )
            for tag, value in replacements.items():
                row[tag_indices[tag]] = str(value)
            new_rows.append(row)
        columns = [[row[column] for row in new_rows] for column in range(len(tags))]
        loop.set_all_values(columns)
        document.edited_text = parsed.as_string()
        validate_cif_text(document.edited_text)
    except (RuntimeError, ValueError, TypeError) as exc:
        if isinstance(exc, CifValidationError):
            raise
        raise CifValidationError(f"Could not apply CIF table edits: {exc}") from exc
    return [
        f"Site {site.label} remains partially occupied ({site.occupancy:g})."
        for site in sites
        if site.occupancy < 1
    ]


def save_cif_as(document: CifDocument, path: Path) -> None:
    """Validate and save edited CIF text to a new path."""
    validate_cif_text(document.edited_text)
    if path.resolve() == document.source_path.resolve():
        raise CifValidationError("Use a new filename; the original CIF is never overwritten.")
    path.write_text(document.edited_text, encoding="utf-8")


def cif_editor_tables(document: CifDocument) -> tuple[UnitCell, list[AtomSite], list[str], SpaceGroupInfo]:
    """Read both editor tabs from the same structural block."""
    _parsed, block = read_cif_structure(document.edited_text)
    return (*extract_cif_tables(document, block=block), extract_cif_symmetry(document, block=block))
