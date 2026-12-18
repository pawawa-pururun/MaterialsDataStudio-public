"""Qt integration for the shared Graph Editor history."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtGui import QUndoCommand, QUndoStack
from shiboken6 import isValid

from materials_data_studio.tools.graph_controller import GraphController, GraphEdit
from materials_data_studio.tools.graph_document import GraphState


class _EditCommand(QUndoCommand):
    def __init__(self, edit: GraphEdit) -> None:
        super().__init__(edit.title)
        self.edit = edit
        self.before, self.after = edit.before, edit.after

    def undo(self) -> None:
        self.edit.undo()

    def redo(self) -> None:
        self.edit.redo()


class GraphEditorController(GraphController):
    def make_history(self) -> QUndoStack:
        return QUndoStack()

    def make_command(self, before: GraphState, after: GraphState, title: str) -> QUndoCommand:
        return _EditCommand(GraphEdit(self, before, after, title))

    @property
    def dirty(self) -> bool:
        return not self.saved or (isValid(self.history) and not self.history.isClean())

    def can_schedule(self) -> bool:
        return QCoreApplication.instance() is not None

    def schedule_verification(self) -> None:
        if self._verification_timer is None:
            self._verification_timer = QTimer()
            self._verification_timer.setInterval(50)
            self._verification_timer.timeout.connect(lambda: self.finish_verifications(wait=False))
        self._verification_timer.start()
