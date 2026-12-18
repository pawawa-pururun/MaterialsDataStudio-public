"""MPMS module registration adapter."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QWidget

from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.modules.mpms.mpms_workflow import MpmsModuleState

if TYPE_CHECKING:
    from materials_data_studio.modules.mpms.widget import MpmsWidget


class MpmsModule(MpmsModuleState):
    """Registered MPMS analysis module."""

    module_id = "mpms"
    display_name = "MPMS"

    def __init__(self, state: ProjectState) -> None:
        self.state = state
        self.widget: MpmsWidget | None = None
        self._state: dict[str, Any] = {"active_sub_tab": 0}

    def create_widget(self, parent: QWidget | None = None) -> QWidget:
        from materials_data_studio.modules.mpms.widget import MpmsWidget

        self.widget = MpmsWidget(self.state, parent)
        return self.widget

    def supported_extensions(self) -> tuple[str, ...]:
        return (".dat",)
