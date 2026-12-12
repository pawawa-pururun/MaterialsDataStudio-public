"""Bounded command history for non-widget clients."""
from typing import Any


class EditHistory:
    def __init__(self) -> None:
        self.limit = 20
        self.clear()

    def clear(self) -> None:
        self.edits: list[Any] = []
        self.position = self.clean = 0

    def setUndoLimit(self, limit: int) -> None:
        self.limit = limit

    def command(self, index: int) -> Any:
        return self.edits[index]

    def push(self, edit: Any) -> None:
        if self.clean > self.position:
            self.resetClean()
        self.edits[self.position:] = [edit]
        if len(self.edits) > self.limit:
            self.edits.pop(0)
            self.clean -= 1
        self.position = len(self.edits)
        edit.redo()

    def count(self) -> int:
        return len(self.edits)

    def canUndo(self) -> bool:
        return self.position > 0

    def canRedo(self) -> bool:
        return self.position < len(self.edits)

    def undo(self) -> None:
        if self.canUndo():
            self.position -= 1
            self.edits[self.position].undo()

    def redo(self) -> None:
        if self.canRedo():
            edit = self.edits[self.position]
            self.position += 1
            edit.redo()

    def setClean(self) -> None:
        self.clean = self.position

    def resetClean(self) -> None:
        self.clean = -1

    def isClean(self) -> bool:
        return self.clean == self.position
