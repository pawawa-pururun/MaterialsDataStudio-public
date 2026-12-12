"""Shared wave editing, virtual columns and display labels."""

from dataclasses import replace
from typing import Any

import numpy as np

from materials_data_studio.tools.graph_document import EditableGraphDocument
from materials_data_studio.tools.graph_waves import make_wave
from materials_data_studio.tools.pxp_model import PxpTable, PxpWave


def parse_wave_value(wave: PxpWave, value: str) -> Any:
    kind = wave.data.dtype.kind
    if kind in "SU":
        return value
    if kind == "c":
        return complex(value)
    if kind in "biu":
        number = int(value)
        if kind != "b" and not np.iinfo(wave.data.dtype.str).min <= number <= np.iinfo(wave.data.dtype.str).max:
            raise ValueError("Integer outside wave dtype range.")
        if kind == "b" and number not in {0, 1}:
            raise ValueError("Boolean values must be 0 or 1.")
        return number
    return float(value) if value.strip() else np.nan

def edited_wave(wave: PxpWave, edits: dict[tuple[int, ...], Any]) -> PxpWave:
    dtype: Any = wave.data.dtype
    if dtype.kind in "SU":
        maximum = max([dtype.itemsize // (4 if dtype.kind == "U" else 1),
                       *(len(str(v)) for v in edits.values())])
        dtype = f"U{maximum}"
    if wave.data.size * np.dtype(dtype).itemsize > 512 * 1024**2:
        raise ValueError("Edited wave exceeds the 512 MiB memory safety limit")
    data = np.array(wave.data, dtype=dtype, copy=True)
    for point, value in edits.items():
        data[point] = value
    return make_wave(wave.igor_path, data, wave)


def table_waves(document: EditableGraphDocument, table: PxpTable):
    for reference in table.columns:
        mode = reference[-2:] if reference.endswith((".i", ".l", ".d")) else ""
        wave = document.render_source().wave(reference[:-2] if mode else reference)
        if wave is None or wave.data.ndim not in {1, 2}:
            continue
        if mode in {".i", ".l"}:
            if mode == ".i":
                data = wave.coordinate(0)
            else:
                labels = wave.dimension_labels[0] if wave.dimension_labels else ()
                data = np.asarray([labels[i] if i < len(labels) else "" for i in range(wave.shape[0])])
            wave = replace(wave, igor_path=reference, name=wave.name+mode, data=data, shape=data.shape, dtype=str(data.dtype), data_units=wave.dimension_units[0] if mode == ".i" else "")
        yield wave, bool(mode)


def column_title(table: PxpTable, wave: PxpWave, column: int) -> str:
    from materials_data_studio.tools.igor_wave_ops import dimension_label
    label = dimension_label(wave, 1, column) if wave.data.ndim > 1 else ""
    from materials_data_studio.tools.igor_graph_extensions import table_styles
    unit = f" ({wave.data_units})" if table_styles(table, wave.igor_path).get("showunits") and wave.data_units else ""
    return table_styles(table, wave.igor_path).get("title", wave.name) + (f"[{label or column}]" if wave.data.ndim > 1 and wave.shape[1] > 1 else "") + unit

class DocumentTable:
    def __init__(self, document: EditableGraphDocument, table: PxpTable) -> None:
        self.table = table
        self.columns = [(wave, col, readonly) for wave, readonly in table_waves(document, table)
                        for col in range(wave.shape[1] if wave.data.ndim == 2 else 1)]
        self.rows = max((wave.shape[0] for wave, _, _ in self.columns), default=0)

    def value(self, row: int, column: int) -> str:
        from materials_data_studio.tools.igor_graph_extensions import format_cell, table_styles

        wave, index, _ = self.columns[column]
        if row >= wave.shape[0]:
            return ""
        value = wave.data[row] if wave.data.ndim == 1 else wave.data[row, index]
        styles = table_styles(self.table, wave.igor_path)
        if styles:
            return format_cell(value, styles)
        return format(float(value), ".8g") if wave.data.dtype.kind == "f" else str(value)

    def edit(self, row: int, column: int, value: str) -> PxpWave:
        if not 0 <= column < len(self.columns):
            raise ValueError("Column outside table.")
        wave, index, readonly = self.columns[column]
        if readonly or not 0 <= row < wave.shape[0]:
            raise ValueError("This cell is read-only.")
        point = (row,) if wave.data.ndim == 1 else (row, index)
        return edited_wave(wave, {point: parse_wave_value(wave, value)})
