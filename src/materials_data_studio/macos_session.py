"""Project lifecycle, selection and history for the native analysis service."""

from __future__ import annotations

from typing import Any

from materials_data_studio.core.edit_history import EditHistory
from materials_data_studio.core.memory import retained_bytes
from materials_data_studio.core.models import ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.core.recovery import (
    create_recovery_path,
    discard_recovery,
    save_recovery_snapshot,
)
from materials_data_studio.core.workspace_snapshot import (
    WorkspaceFingerprinter,
    WorkspaceSnapshot,
    restore_snapshot,
)
from materials_data_studio.macos_analysis import PPMS, Diffraction, Magnetization
from materials_data_studio.plotting.igor_export import (
    add_checked_dataset_waves,
    snapshot_transfer_context,
)


class Revision:
    def __init__(self, session: AnalysisSession, before: WorkspaceSnapshot, after: WorkspaceSnapshot):
        self.session, self.before, self.after = session, before, after
        self.title = session.operation

    def undo(self) -> None:
        self.session.restore(self.before)

    def redo(self) -> None:
        if self.session.last is not self.after:
            self.session.restore(self.after)


class AnalysisSession:
    def __init__(self, state: ProjectState):
        self.state = state
        self.modules: dict[ModuleType, Any] = {}
        self.history = EditHistory()
        self.operation = "Edit Analysis"
        self.fingerprinter = WorkspaceFingerprinter()
        self.recovery_path = None
        self.reset()

    def active_widget(self) -> Any:
        module = self.state.active_module
        if module not in self.modules:
            controller = {ModuleType.XRD: Diffraction, ModuleType.MPMS: Magnetization, ModuleType.PPMS: PPMS}[module](self.state)
            controller.restore_state(self.state.module_states.get(module.value, {}))
            self.modules[module] = controller
        return self.modules[module]

    def active_analysis(self) -> Any:
        controller = self.active_widget()
        return controller.active_workspace if isinstance(controller, PPMS) else controller

    def update_state(self) -> None:
        self.state.module_states.update({key.value: module.serialize_state() for key, module in self.modules.items()})

    def snapshot(self) -> WorkspaceSnapshot:
        self.update_state()
        digest = self.fingerprinter.digest(self.state, self.state.module_states)
        return WorkspaceSnapshot.capture(self.state, self.state.module_states, digest=digest)

    def reset(self, *, clean=True) -> None:
        self.active_widget()
        self.history.clear()
        if not clean:
            self.history.resetClean()
        self.last = self.snapshot()
        self.state.modified = not clean

    def checkpoint(self, *, force=True) -> None:
        self.update_state()
        if self.fingerprinter.digest(self.state, self.state.module_states) != self.last.digest:
            previous, self.last = self.last, self.snapshot()
            self.history.push(Revision(self, previous, self.last))
            snapshots = [(edit.before, edit.after) for edit in self.history.edits]
            if retained_bytes(self.last, snapshots) > 256 * 1024**2:
                self.history.clear()
                self.history.resetClean()
        self.state.modified = not self.history.isClean()

    def restore(self, snapshot: WorkspaceSnapshot) -> None:
        restore_snapshot(self.state, snapshot)
        self.modules.clear()
        self.active_widget()
        self.last = snapshot
        self.state.modified = not self.history.isClean()

    def mark_clean(self) -> None:
        self.checkpoint()
        self.history.setClean()
        self.state.modified = False
        discard_recovery(self.recovery_path)
        discard_recovery(self.state.recovery_source)
        self.state.recovery_source = None
        self.recovery_path = None

    def save_recovery(self) -> None:
        if self.state.modified:
            self.update_state()
            self.recovery_path = self.recovery_path or create_recovery_path()
            save_recovery_snapshot(self.state, self.recovery_path)

    def refresh_analysis_modules(self) -> None:
        for module in self.modules.values():
            module.refresh()

    def accept_recipe(self, dataset, result, *, checkpoint=True) -> None:
        if dataset.module_type == ModuleType.MPMS or dataset.metadata.get("ppms_kind") == "heat_capacity":
            from materials_data_studio.core.measurement_branches import SAMPLE_KEYS, share_sample
            dataset.metadata.update({key: result.metadata[key] for key in SAMPLE_KEYS if key in result.metadata})
            share_sample(self.state, dataset)
        dataset.metadata, dataset.processed_data, dataset.analysis_results = result.metadata, result.processed_data, result.analysis_results
        self.state.modified = True
        if checkpoint:
            self.refresh_analysis_modules()
            self.checkpoint()

    def add_waves(self, state) -> None:
        workspace = self.active_analysis()
        datasets, context = snapshot_transfer_context(workspace, workspace.dataset_list.datasets())
        add_checked_dataset_waves(state, datasets, context)

    def module_name(self) -> str:
        return {"heat_capacity": "HeatCapacity", "resistivity": "Resistivity"}.get(
            self.active_analysis().kind, self.state.active_module.value.upper())
