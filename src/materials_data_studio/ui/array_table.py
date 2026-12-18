"""Virtual array editing: no per-cell widgets or eager string conversions."""

from __future__ import annotations

from typing import Any

import numpy as np
from PySide6.QtCore import QAbstractTableModel, Qt

from materials_data_studio.core.array_edits import convert_value, edited_array


class ArrayTableModel(QAbstractTableModel):
    def __init__(self, values: np.ndarray, parent: Any = None) -> None:
        super().__init__(parent)
        self.values = values
        self.edits: dict[tuple[int, int], Any] = {}

    def rowCount(self, parent: Any = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.values)

    def columnCount(self, parent: Any = None) -> int:
        return (
            0
            if parent is not None and parent.isValid()
            else (self.values.shape[1] if self.values.ndim == 2 else 1)
        )

    def data(self, index: Any, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or role not in {
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.EditRole,
        }:
            return None
        position = (index.row(), index.column())
        value = self.edits.get(
            position, self.values[position] if self.values.ndim == 2 else self.values[index.row()]
        )
        return str(value)

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role == Qt.ItemDataRole.DisplayRole:
            return (
                str(section)
                if orientation == Qt.Orientation.Vertical
                else "Value"
                if self.values.ndim == 1
                else f"Column {section}"
            )
        return None

    def flags(self, index: Any) -> Qt.ItemFlag:
        return super().flags(index) | Qt.ItemFlag.ItemIsEditable

    def setData(self, index: Any, value: Any, role: int = Qt.ItemDataRole.EditRole) -> bool:
        if not index.isValid() or role != Qt.ItemDataRole.EditRole:
            return False
        try:
            converted = convert_value(self.values, value)
        except (ValueError, TypeError):
            return False
        self.edits[index.row(), index.column()] = converted
        self.dataChanged.emit(index, index, [role, Qt.ItemDataRole.DisplayRole])
        return True

    def result(self) -> np.ndarray:
        return edited_array(self.values, self.edits)
