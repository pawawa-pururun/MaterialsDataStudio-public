"""Value bindings for the standard-I/O analysis service. No window or event loop."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import Any

_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="analysis")


class Completion:
    def __init__(self) -> None:
        self.callbacks: list[Any] = []

    def connect(self, callback) -> None:
        self.callbacks.append(callback)


class Task:
    """Publish results only on the request thread, after the worker is done."""

    def __init__(self, work: Callable[[], Any], accept, *, cancelled=None, on_error=None) -> None:
        self.cancelled = cancelled or Event()
        self.finished = Completion()
        self.accept = accept
        self.on_error = on_error
        self.future = _POOL.submit(work)
        self.delivered = False

    def poll(self) -> None:
        if self.delivered or not self.future.done():
            return
        self.delivered = True
        try:
            if not self.cancelled.is_set():
                self.accept(self.future.result())
        except Exception as error:
            if not self.on_error:
                raise
            self.on_error(str(error))
        finally:
            for callback in self.finished.callbacks:
                callback()


def run_task(owner, title, work, accept, *, cancelled=None, on_error=None, **options) -> Task:
    return Task(work, accept, cancelled=cancelled, on_error=on_error)


class Field:
    enabled = True

    def isEnabled(self) -> bool:
        return self.enabled

    def setEnabled(self, value: bool) -> None:
        self.enabled = value


class Scalar(Field):
    def __init__(self, value: float, low: float, high: float, precision: int = 0):
        self.low, self.high, self.precision = low, high, precision
        self.setValue(value)

    def value(self) -> float:
        return self.number

    def setValue(self, value: float) -> None:
        self.number = min(self.high, max(self.low, round(value, self.precision)))

    def decimals(self) -> int:
        return self.precision

    def minimum(self) -> float:
        return self.low

    def maximum(self) -> float:
        return self.high


class Integer(Scalar):
    def value(self) -> int:
        return int(self.number)


class Flag(Field):
    def __init__(self, checked: bool):
        self.checked = checked

    def isChecked(self) -> bool:
        return self.checked

    def setChecked(self, value: bool) -> None:
        self.checked = value


class ResultTable:
    def __init__(self) -> None:
        self.rows: list[list[str]] = []

    def toPlainText(self) -> str:
        return "\n".join("\t".join(row) for row in self.rows)

    def set_rows(self, rows) -> None:
        from materials_data_studio.core.fit_results import _display

        self.rows = [[row.parameter, _display(row.value, 8), _display(row.error, 4), row.unit, row.state]
                     for row in rows]

    def clear(self) -> None:
        self.rows.clear()


class Text(Field):
    def __init__(self, text: str = ""):
        self.content = text

    def text(self) -> str:
        return self.content

    def setText(self, text: str) -> None:
        self.content = text

    def appendPlainText(self, text: str) -> None:
        self.content += "\n" + text

    def clear(self) -> None:
        self.content = ""

    toPlainText = text
    setPlainText = setText


class Choice(Field):
    def __init__(self, items=(), index=0):
        self.items: list[tuple[str, Any]] = [(v, None) if isinstance(v, str) else v for v in items]
        self.index = index if self.items else -1

    def count(self) -> int:
        return len(self.items)

    def clear(self) -> None:
        self.items.clear()
        self.index = -1

    def addItem(self, label: str, value: Any) -> None:
        self.items.append((label, value))
        if self.index < 0:
            self.index = 0

    def itemText(self, index: int) -> str:
        return self.items[index][0]

    tabText = itemText

    def itemData(self, index: int) -> Any:
        return self.items[index][1]

    def currentIndex(self) -> int:
        return self.index

    def currentText(self) -> str:
        return self.itemText(self.index) if self.index >= 0 else ""

    def currentData(self) -> Any:
        return self.itemData(self.index) if self.index >= 0 else None

    def setCurrentIndex(self, index: int) -> None:
        if 0 <= index < self.count():
            self.index = index

    def setCurrentText(self, text: str) -> None:
        self.setCurrentIndex(next((i for i, item in enumerate(self.items) if item[0] == text), -1))

    def findData(self, value: Any) -> int:
        return next((i for i, item in enumerate(self.items) if item[1] == value), -1)


class SavedLayout:
    """Preserve the desktop layout fields when a native client saves a session."""

    def __init__(self) -> None:
        self.values: list[int] = []

    def setSizes(self, values: list[int]) -> None:
        self.values = values

    def sizes(self) -> list[int]:
        return self.values

    def session_sizes(self) -> list[int]:
        return self.values

    def restore_session_sizes(self, sizes) -> None:
        if isinstance(sizes, list):
            self.setSizes([int(value) for value in sizes])
