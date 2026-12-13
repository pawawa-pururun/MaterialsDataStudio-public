"""Read-only parameter and diagnostic tables for Materials Analysis results."""

from __future__ import annotations

from collections.abc import Iterable
from math import isfinite
from typing import NamedTuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QStackedLayout,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from materials_data_studio.ui.localization import tr


class ResultRow(NamedTuple):
    parameter: str
    value: str | float | None
    error: float | None = None
    unit: str = ""
    state: str = ""


def _display(value: str | float | None, digits: int) -> str:
    if isinstance(value, str):
        return value
    return format(value, f".{digits}g") if value is not None and isfinite(value) else "—"


class FitResultTable(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.empty = QLabel(tr("No fit result"))
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table = QTableWidget(0, 5)
        self.table.setProperty("fitResultTable", True)
        self.table.setHorizontalHeaderLabels([tr(name) for name in ("Parameter", "Value", "Std. error", "Unit", "State")])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate((132, 109, 90, 136, 78)):
            self.table.setColumnWidth(column, width)
        self.stack = QStackedLayout(self)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.table)

    def clear(self) -> None:
        self.set_rows(())

    def set_rows(self, rows: Iterable[ResultRow]) -> None:
        rows = tuple(rows)
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            values = (tr(row.parameter), _display(row.value, 8), _display(row.error, 4), row.unit, row.state)
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if value:
                    item.setToolTip(value)
                if column == 2 or (column == 1 and not isinstance(row.value, str)):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(index, column, item)
        self.stack.setCurrentWidget(self.table if rows else self.empty)
