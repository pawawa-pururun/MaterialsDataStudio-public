"""XRD module registration adapter."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QWidget

from materials_data_studio.core.project_state import ProjectState

if TYPE_CHECKING:
    from materials_data_studio.modules.xrd.widget import XrdWidget


from materials_data_studio.modules.xrd.xrd_workflow import XrdModuleState


class XrdModule(XrdModuleState):
    """Registered XRD analysis module."""

    module_id = "xrd"
    display_name = "XRD"

    def __init__(self, state: ProjectState) -> None:
        self.state = state
        self.widget: XrdWidget | None = None
        self._state: dict[str, Any] = {
            "display_axis": "two_theta",
            "y_log_scale": False,
            "stacking": "none",
            "stacking_offset": 100.0,
        }

    def create_widget(self, parent: QWidget | None = None) -> QWidget:
        from materials_data_studio.modules.xrd.widget import XrdWidget

        self.widget = XrdWidget(self.state, parent)
        return self.widget

    def supported_extensions(self) -> tuple[str, ...]:
        return (".xy", ".dat", ".txt", ".csv", ".rasx", ".cif")
