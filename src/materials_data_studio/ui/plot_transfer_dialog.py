"""Select a destination only when transferring to an existing Graph Editor."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QWidget

from materials_data_studio.ui.localization import translate_tree

if TYPE_CHECKING:
    from materials_data_studio.tools.graph_window import GraphEditorWindow


class PlotTransferDialog(QDialog):
    def __init__(
        self, targets: list[GraphEditorWindow], parent: QWidget, *, has_graph: bool = True, has_traces: bool = True
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Send to Graph Editor")
        self.targets = targets
        form = QFormLayout(self)
        self.mode = QComboBox()
        self.mode.setProperty("mdsTranslateItems", True)
        self.mode.addItem("New Graph Document", "new")
        if has_graph:
            self.mode.addItem("Add graph and waves to document", "graph")
        if has_traces:
            self.mode.addItem("Append traces to existing graph", "traces")
        self.mode.addItem("Add waves only", "waves")
        form.addRow("Destination", self.mode)
        self.target = QComboBox()
        for window in targets:
            self.target.addItem(window.windowTitle())
        form.addRow("Graph Document", self.target)
        self.graph = QComboBox()
        form.addRow("Graph", self.graph)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        form.addRow(self.buttons)
        self.mode.currentIndexChanged.connect(self._sync)
        self.target.currentIndexChanged.connect(self._sync)
        self._sync()
        translate_tree(self)

    def _sync(self) -> None:
        mode = self.mode.currentData()
        self.target.setEnabled(mode != "new")
        self.graph.setEnabled(mode == "traces")
        self.graph.clear()
        window = self.targets[self.target.currentIndex()]
        if window.editor is not None:
            self.graph.addItems([graph.name for graph in window.editor.document.current.graphs
                                 if graph.window_kind == "Graph" and not graph.swap_xy])
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(mode != "traces" or self.graph.count() > 0)
