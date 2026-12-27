"""Bounded workspace snapshots backing the application Undo/Redo actions."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QUndoCommand, QUndoStack

from materials_data_studio.core.workspace_snapshot import (
    WorkspaceFingerprinter as WorkspaceFingerprinter,
)
from materials_data_studio.core.workspace_snapshot import WorkspaceSnapshot as WorkspaceSnapshot
from materials_data_studio.core.workspace_snapshot import _json_default as _json_default
from materials_data_studio.core.workspace_snapshot import (
    _without_layout_state as _without_layout_state,
)
from materials_data_studio.core.workspace_snapshot import _workspace_digest as _workspace_digest
from materials_data_studio.core.workspace_snapshot import clone_dataset as clone_dataset
from materials_data_studio.core.workspace_snapshot import restore_snapshot as restore_snapshot


class _WorkspaceCommand(QUndoCommand):
    def __init__(
        self,
        controller: WorkspaceUndoController,
        before: WorkspaceSnapshot,
        after: WorkspaceSnapshot,
        text: str,
    ) -> None:
        super().__init__(text)
        self._controller = controller
        self._before = before
        self._after = after
        self._first_redo = True

    def undo(self) -> None:
        self._controller.restore(self._before, "Undo")

    def redo(self) -> None:
        if self._first_redo:
            self._first_redo = False
            return
        self._controller.restore(self._after, "Redo")


class WorkspaceUndoController(QObject):
    """Detect settled workspace changes and record bounded undo commands."""
    historyTrimmed = Signal(str)

    def __init__(
        self,
        stack: QUndoStack,
        capture: Callable[[], WorkspaceSnapshot],
        fingerprint: Callable[[], str],
        apply: Callable[[WorkspaceSnapshot, str], None],
        set_modified: Callable[[bool], None],
        parent: QObject | None = None,
        *,
        prepare: Callable[[], tuple[str, Callable[[], WorkspaceSnapshot]]] | None = None,
        change_token: Callable[[], int] | None = None,
        memory_limit_bytes: int = 256 * 1024**2,
    ) -> None:
        super().__init__(parent)
        self.stack = stack
        self._prepare = prepare
        self._capture = capture
        self._fingerprint = fingerprint
        self._apply = apply
        self._set_modified = set_modified
        self._restoring = False
        self._change_token = change_token
        self._last_token = change_token() if change_token else None
        self.memory_limit_bytes = memory_limit_bytes
        self.stack.setUndoLimit(20)
        self._last = self._capture()
        self._timer = QTimer(self)
        self._timer.setInterval(350)
        self._timer.timeout.connect(lambda: self.checkpoint(force=False))
        self._timer.start()
        self.stack.indexChanged.connect(self._index_changed)

    @property
    def restoring(self) -> bool:
        return self._restoring

    def checkpoint(self, *, force: bool = True) -> None:
        """Record one command after a group of UI signals has settled."""
        if self._restoring:
            return
        token = self._change_token() if self._change_token else None
        if not force and self._change_token is not None and token == self._last_token:
            return
        self._last_token = token
        digest, capture = self._prepare() if self._prepare else (self._fingerprint(), self._capture)
        if digest == self._last.digest:
            self._set_modified(not self.stack.isClean())
            return
        current = capture()
        text = self._describe_change(self._last, current)
        command = _WorkspaceCommand(self, self._last, current, text)
        self._last = current
        self.stack.push(command)
        self._bound_memory()

    def _bound_memory(self) -> None:
        from materials_data_studio.core.memory import retained_bytes

        snapshots = []
        for index in range(self.stack.count()):
            command = self.stack.command(index)
            if isinstance(command, _WorkspaceCommand):
                snapshots.extend((command._before, command._after))
        self.retained_memory_bytes = retained_bytes(self._last, snapshots)
        if self.retained_memory_bytes > self.memory_limit_bytes:
            self.stack.clear()
            self.stack.resetClean()
            self._set_modified(True)
            self.retained_memory_bytes = 0
            self.historyTrimmed.emit("Older Undo history was cleared to respect the memory limit; current data is unchanged.")

    def restore(self, snapshot: WorkspaceSnapshot, direction: str) -> None:
        self._restoring = True
        try:
            self._apply(snapshot, direction)
            self._last = snapshot
        finally:
            self._restoring = False

    def reset(self, *, clean: bool = True) -> None:
        """Discard history after New/Open Session and establish a new baseline."""
        self._restoring = True
        try:
            self.stack.clear()
            self._last = self._capture()
            self._last_token = self._change_token() if self._change_token else None
            if clean:
                self.stack.setClean()
                self._set_modified(False)
        finally:
            self._restoring = False

    def mark_clean(self) -> None:
        """Mark the current history index as the last successfully saved state."""
        self.checkpoint()
        self.stack.setClean()
        self._set_modified(False)

    def _index_changed(self, _index: int) -> None:
        try:
            modified = not self.stack.isClean()
        except RuntimeError:
            # QMainWindow teardown can destroy the C++ QUndoStack before queued
            # indexChanged delivery reaches this Python-owned controller.
            return
        self._set_modified(modified)

    @staticmethod
    def _describe_change(before: WorkspaceSnapshot, after: WorkspaceSnapshot) -> str:
        before_ids = {dataset.dataset_id for dataset in before.datasets}
        after_ids = {dataset.dataset_id for dataset in after.datasets}
        if len(after_ids - before_ids) == 1 and not before_ids - after_ids:
            return "Import or Duplicate Dataset"
        if len(before_ids - after_ids) == 1 and not after_ids - before_ids:
            return "Remove Dataset"
        if before.active_module != after.active_module:
            return "Switch Module"
        return "Edit Workspace"
