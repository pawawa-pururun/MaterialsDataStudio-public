"""Non-modal MDS Graph Editor; Igor files remain immutable import sources."""

from __future__ import annotations

import copy
import math
import uuid
from contextlib import suppress
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from threading import Event
from typing import Any, cast

import numpy as np
from matplotlib.backends.backend_qt import NavigationToolbar2QT
from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QCloseEvent,
    QColor,
    QCursor,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QMenu,
    QMessageBox,
    QPushButton,
    QRubberBand,
    QScrollArea,
    QSizePolicy,
    QTabWidget,
    QToolButton,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from materials_data_studio.plotting.colors import igor_color, qt_color
from materials_data_studio.tools.graph_actions import (
    edit_annotation,
    import_itx,
    import_text,
    install_menus,
    run_quick_fit,
    wave_action,
)
from materials_data_studio.tools.graph_document import (
    EditableGraphDocument,
    load_graph_document,
    save_graph_document,
)
from materials_data_studio.tools.graph_drawing import (
    KINDS,
    drawing_operation,
    drawing_transform,
    edit_drawing,
    install_drawing_toolbar,
    moved_drawing,
)
from materials_data_studio.tools.graph_handles import DrawingSelectionOverlay, axis_hit, modifier
from materials_data_studio.tools.graph_history import GraphEditorController
from materials_data_studio.tools.graph_menus import graph_context_menu, zoom_region
from materials_data_studio.tools.graph_property_panels import AxisSelector, PropertySections
from materials_data_studio.tools.graph_render import (
    IgorMatplotlibRenderer,
    explicit_font,
    label_position,
)
from materials_data_studio.tools.graph_symbols import visual_choices, visual_combo
from materials_data_studio.tools.pxp_model import (
    PxpAxis,
    PxpAxisStyle,
    PxpDocument,
    PxpDrawing,
    PxpGraph,
)
from materials_data_studio.tools.pxp_render import (
    _annotation_anchor,
    _AnnotationFrame,
    _graph_margins,
    _style,
    _visual_scale,
    annotation_offsets,
)
from materials_data_studio.tools.pxp_style import COLORMAPS
from materials_data_studio.tools.pxp_window import PxpViewerWindow
from materials_data_studio.ui.action_layout import compact_action
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.icons import toolbar_icon
from materials_data_studio.ui.panels import compact_forms, fit_combo_contents
from materials_data_studio.ui.style_inputs import ColorEdit, FontEdit, colormap_swatches
from materials_data_studio.ui.tasks import blocking_task, run_task


class GraphSelectionBand(QRubberBand):
    """Igor-like dashed outline: the selected data remains unobscured."""

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        color = QColor("#334155")
        painter.setPen(QPen(color, 1, Qt.PenStyle.DashLine))
        box = self.rect().adjusted(2, 2, -3, -3)
        painter.drawRect(box)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        for point in (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()):
            painter.drawRect(QRect(point - QPoint(2, 2), QSize(4, 4)))
        painter.end()


class DrawingGridOverlay(QWidget):
    """Editing-only grid; never enters a graph's figure/export or history."""

    def __init__(self, canvas: QWidget) -> None:
        super().__init__(canvas)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        canvas.installEventFilter(self)
        self.hide()

    def eventFilter(self, watched: Any, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(watched.rect())
        return False

    def paintEvent(self, _event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setPen(QPen(QColor(128, 128, 128, 60), .5))
        for x in range(0, self.width(), 10):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 10):
            painter.drawLine(0, y, self.width(), y)
        painter.end()


class GraphEditorWindow(PxpViewerWindow):
    """Independent documents/history: never add newly opened PXP files to MDSS."""

    activated = Signal()
    analysis_menu: QMenu
    statistics_menu: QMenu
    data_menu: QMenu

    def __init__(self, parent: QWidget | None = None, **kwargs: Any) -> None:
        self.editor: GraphEditorController | None = None
        self.opened_path: Path | None = None
        self._local_view: dict[str, Any] = {}
        self._property_target = ("axis", "bottom")
        self._selected_property_axes: tuple[str, ...] = ()
        self._drag: dict[str, Any] | None = None
        self._region_drag: dict[str, Any] | None = None
        self.region: dict[str, Any] | None = None
        self._discard_approved = False
        self._text_import_in_progress = False
        self._recovery_instance = uuid.uuid4().hex
        self.artist_targets: dict[Any, tuple[str, str]] = {}
        self.renderer = IgorMatplotlibRenderer()
        self.mode = "Pointer"
        self.drawing_actions: dict[str, QAction] = {}
        self.drawing_defaults = PxpDrawing("DrawLine", (0, 0, .2, .2))
        self.drawing_selected: int | None = None
        self._selected_object: tuple[str, str] | None = None
        self.drawing_grid = False
        self.drawing_snap = False
        self._bezier_drag: dict[str, Any] | None = None
        super().__init__(parent, **kwargs)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(40)
        self._resize_timer.timeout.connect(self._refresh_geometry)
        from materials_data_studio.ui.input_wheel_guard import install_input_wheel_guard
        install_input_wheel_guard()
        self.setWindowTitle("Graph Editor")
        self.setAcceptDrops(True)
        self.open_button.hide()
        self.source_label.hide()
        self.compatibility.setWordWrap(False)
        self.compatibility.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.resize(1500, 880)
        # Reserve guidance space before any graph is rendered. Creating it on
        # the first press resizes the canvas and invalidates the blit background
        # and Axes held by an in-progress drawing.
        self.statusBar()
        center = self.splitter.widget(1)
        center_layout = center.layout() if center is not None else None
        if isinstance(center_layout, QVBoxLayout):
            center_layout.removeWidget(self.compatibility)
        self.statusBar().addWidget(self.compatibility, 1)
        self.navigation = NavigationToolbar2QT(self.canvas, self)
        self.navigation.hide()
        self.canvas.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.properties = QTabWidget()
        self.properties.setObjectName("GraphProperties")
        self.properties.setProperty("sidebarPanel", True)
        self.properties.tabBar().hide()
        self.option_layout.insertWidget(1, self.properties, 1)
        self.property_selector = QComboBox()
        self.property_selector.setProperty("mdsTranslateItems", True)
        self.property_selector.setAccessibleName("Property category")
        self.option_layout.insertWidget(1, self.property_selector)
        self.property_selector.currentIndexChanged.connect(self.properties.setCurrentIndex)
        self.properties.currentChanged.connect(self.property_selector.setCurrentIndex)
        self.properties.currentChanged.connect(self._property_category_changed)
        self.property_breadcrumb = QLabel()
        self.property_breadcrumb.setWordWrap(True)
        self.property_breadcrumb.setTextFormat(Qt.TextFormat.PlainText)
        self.property_breadcrumb.setProperty("mdsLiteralData", True)
        self.property_breadcrumb.setProperty("inspectorHeader", True)
        self.option_layout.insertWidget(1, self.property_breadcrumb)
        self.property_search = QLineEdit()
        self.property_search.setPlaceholderText("Search current properties…")
        self.property_search.setClearButtonEnabled(True)
        self.option_layout.insertWidget(3, self.property_search)
        self._property_hits: list[tuple[PropertySections, str, QWidget]] = []
        self.property_matches = QListWidget()
        self.property_matches.setMaximumHeight(106)
        self.property_matches.hide()
        self.option_layout.insertWidget(4, self.property_matches)
        self.property_search.textChanged.connect(self._refresh_property_search)
        self.property_search.returnPressed.connect(self._jump_to_property)
        for key, step in ((Qt.Key.Key_Down, 1), (Qt.Key.Key_Up, -1)):
            shortcut = QShortcut(QKeySequence(key), self.property_search)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda delta=step: self.property_matches.setCurrentRow(
                max(0, min(len(self._property_hits) - 1, self.property_matches.currentRow() + delta))))
        self.property_matches.itemActivated.connect(lambda _item: self._jump_to_property())
        self.property_matches.itemClicked.connect(lambda _item: self._jump_to_property())
        self.option_layout.takeAt(self.option_layout.count() - 1)
        self.options.setMinimumWidth(300)
        self.property_widgets: dict[str, dict[str, Any]] = {}
        heading_item = self.option_layout.itemAt(0)
        heading = heading_item.widget() if heading_item is not None else None
        if heading is not None:
            heading.setProperty("text", "Properties")
        self.file_menu = self.menuBar().addMenu("File")
        self.open_action = self._action("Open experiment / graph (.pxp / .mdsg / .h5xp)…", self.choose_file, "Ctrl+O")
        self._action("Open Graph Document (.mdsg / .h5xp)…", self.choose_graph, "Ctrl+Shift+O")
        self.save_action = self._action("Save Graph Document", self.save_document, "Ctrl+S")
        self._action("Save Graph Document As…", self.save_document_as, "Ctrl+Shift+S")
        self.import_action = self._action("Load General Text…", lambda: import_text(self), "Ctrl+I")
        self._action("Load Igor Text Waves…", lambda: import_itx(self))
        self.template_action = self._action("Create Graph from Template…", self.create_graph_from_template)
        self.export_figure_action = self._action("Export Figure…", self.export_graph, "Ctrl+Shift+E")
        self.export_data_action = self._action("Export Data…", self.export_data, "Ctrl+E")
        self.send_to_igor_action = self._action("Send to Igor Pro", self.send_to_igor)
        self.send_to_igor_action.setEnabled(False)
        self.export_figure_action.setEnabled(False)
        self.export_data_action.setEnabled(False)
        self._action("Recover Graph Document…", self.recover_document)
        from materials_data_studio.ui.graph_workflow_dialogs import (
            compatibility_dialog,
            history_dialog,
            roi_dialog,
            share_graphs,
        )
        self._action("Create reviewed sharing copy…", lambda: share_graphs(self))
        self._action("Image ROI / line profiles…", lambda: roi_dialog(self))
        compatibility_action = self._action("Compatibility report…", lambda: compatibility_dialog(self))
        from materials_data_studio.ui.analysis_canvas import action_button
        from materials_data_studio.ui.icons import interface_icon
        compatibility_action.setIcon(interface_icon("info"))
        compatibility_button = action_button(compatibility_action, icon_only=True)
        compatibility_button.setProperty("statusIcon", True)
        self.statusBar().addWidget(compatibility_button)
        self._action("Processing history / command recipe…", lambda: history_dialog(self))
        self.edit_menu = self.menuBar().addMenu("Edit")
        self.quick_toolbar = self.addToolBar("Graph Quick Actions")
        self.quick_toolbar.setObjectName("QuickActionsToolbar")
        self.quick_toolbar.setIconSize(QSize(15, 15))
        self.quick_toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.quick_toolbar.setMovable(False)
        self.quick_toolbar.setFloatable(False)
        self.undo_action = QAction("Undo", self)
        self.redo_action = QAction("Redo", self)
        self.undo_action.setEnabled(False)
        self.redo_action.setEnabled(False)
        for action in (self.open_action, self.save_action, self.undo_action, self.redo_action, self.import_action):
            self.quick_toolbar.addAction(action)
        self.quick_toolbar.addSeparator()
        self.quick_toolbar.addAction(self.export_data_action)
        self.quick_toolbar.addAction(self.export_figure_action)
        self.quick_toolbar.addSeparator()
        fit_page = QAction(interface_icon("graph"), "Fit page", self)
        self.page_zoom = QComboBox()
        self.page_zoom.setAccessibleName("Page zoom")
        self.page_zoom.setProperty("mdsTranslateItems", True)
        self.page_zoom.addItem("Fit page", 1.0)
        for percentage in (90, 75, 60):
            self.page_zoom.addItem(f"{percentage}%", percentage / 100)
        self.page_zoom.currentIndexChanged.connect(lambda _value: self.paper.set_scale(self.page_zoom.currentData()))
        fit_page.triggered.connect(lambda: self.page_zoom.setCurrentIndex(0))
        self.quick_toolbar.addWidget(self.page_zoom)
        self.quick_toolbar.addAction(fit_page)
        self.quick_toolbar.addAction(self.send_to_igor_action)
        send_button = self.quick_toolbar.widgetForAction(self.send_to_igor_action)
        if isinstance(send_button, QToolButton):
            send_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        from materials_data_studio.ui.workspace_layout import panel_button

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.quick_toolbar.addWidget(spacer)
        self.pane_controls = QWidget()
        row = QHBoxLayout(self.pane_controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        for action in self.splitter.panel_actions:
            row.addWidget(panel_button(action))
        self.quick_toolbar.addWidget(self.pane_controls)
        self.update_icons()
        self.drawing_grid_overlay = DrawingGridOverlay(self.canvas)
        self.drawing_selection_overlay = DrawingSelectionOverlay(self)
        self.drawing_selection_overlay.show()
        self.tree.itemExpanded.connect(self._expand_graph_targets)
        install_drawing_toolbar(self)
        self._insert_drag: dict[str, Any] | None = None
        self.rubber_band = GraphSelectionBand(QRubberBand.Shape.Rectangle, self.canvas)
        self.drag_paint_timer = QTimer(self)
        self.drag_paint_timer.setSingleShot(True)
        self.drag_paint_timer.setInterval(16)
        self.drag_paint_timer.timeout.connect(self._paint_drag)
        self.mode_actions: dict[str, QAction] = {}
        install_menus(self)
        from materials_data_studio.tools.graph_tables import install_tables
        install_tables(self)
        from materials_data_studio.tools.graph_file_drop import install_file_drops
        self.file_drop_filter = install_file_drops(self)
        self.reset_action = QAction("Reset to Igor Original…", self)
        self.reset_action.triggered.connect(self.reset_original)
        self.edit_menu.addAction(self.reset_action)
        self.install_paste_action()
        for event, handler in (("button_press_event", self.pointer_press),
                               ("motion_notify_event", self.pointer_move),
                               ("button_release_event", self.pointer_release)):
            self.canvas.mpl_connect(event, handler)  # type: ignore[arg-type, call-overload]
        self.autosave_timer = QTimer(self)
        self.autosave_timer.setInterval(120000)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start()
        self.recovery_path: Path | None = None
        self.canvas.mpl_connect("key_press_event", self.pointer_key)
        from materials_data_studio.tools.command_window import CommandWorkspace
        self.command_workspace = CommandWorkspace(self)
        self.menuBar().removeAction(self.view_menu.menuAction())
        self.view_menu.deleteLater()
        self.view_menu = self.command_workspace.view_menu
        from materials_data_studio.ui.workspace_layout import populate_view_menu
        populate_view_menu(self.command_workspace.view_menu, self.splitter, prepend=True)
        from materials_data_studio.ui.workspace_layout import restore_graph_panels
        restore_graph_panels(self)
        self.help_menu = self.menuBar().addMenu("Help")
        from materials_data_studio.ui.updates import add_update_actions
        add_update_actions(self.help_menu, self)
        self.help_menu.addSeparator()
        self.graph_manual_dialogs: dict[str, Any] = {}
        self.graph_manual_action = self.help_menu.addAction("Graph Editor Manual (English)")
        self.graph_manual_action.setShortcut("F1")
        self.graph_manual_action.triggered.connect(lambda: self.show_graph_manual("en"))
        self.japanese_graph_manual_action = self.help_menu.addAction("Graph Editor マニュアル (日本語)")
        self.japanese_graph_manual_action.triggered.connect(lambda: self.show_graph_manual("ja"))
        from materials_data_studio.ui.licenses import show_licenses
        self.english_license_action = self.help_menu.addAction("Licenses and Source (English)", lambda: show_licenses(self, "en"))
        self.japanese_license_action = self.help_menu.addAction("ライセンス・対応ソース (日本語)", lambda: show_licenses(self, "ja"))
        self.help_menu.addSeparator()
        self.python_help_action = self.help_menu.addAction("Python / mds Help…")
        self.python_help_action.triggered.connect(self.command_workspace.show_procedure_help)
        self.history_memory = QLabel()
        self.history_memory.setProperty("mdsLiteralData", True)
        self.statusBar().addPermanentWidget(self.history_memory)

        from materials_data_studio.tools.graph_actions import graph_action
        self.start_panel = QWidget()
        row = QHBoxLayout(self.start_panel)
        for title, callback in (
            ("Open experiment / graph", self.choose_file),
            ("Import general text", lambda: import_text(self)),
            ("Create Graph from Template…", self.create_graph_from_template),
            ("New graph", lambda: graph_action(self, "new")),
        ):
            button = QPushButton(title)
            button.clicked.connect(callback)
            row.addWidget(button)
        central = self.centralWidget()
        central_layout = central.layout() if central is not None else None
        if isinstance(central_layout, QVBoxLayout):
            central_layout.insertWidget(0, self.start_panel)

    def pointer_key(self, event: Any) -> None:
        if event.key in {"delete", "backspace"}:
            self.delete_selected()
            return
        if event.key in {"enter", "return"} and self._insert_drag:
            from materials_data_studio.tools.graph_insertion import finish
            finish(self)
            return
        if event.key == "escape":
            self._insert_drag = None
            self._bezier_drag = None
            self.drag_paint_timer.stop()
            self._drag = None
            self.clear_region()
            graph = self.graph()
            if graph is not None:
                self._draw_graph(graph)

    @property
    def view_state(self) -> dict[str, Any]:
        return self._local_view

    def _action(self, title: str, callback: Any, shortcut: str | QKeySequence.StandardKey = "") -> QAction:
        action = self.file_menu.addAction(title)
        action.triggered.connect(callback)
        if shortcut:
            action.setShortcut(shortcut)
        return action

    def open_path(self, path: Path, *, quiet: bool = False) -> bool:
        if path.suffix.lower() in {".h5xp", ".mdsg"}:
            return self.open_graph_path(path, quiet=quiet)
        if not self.confirm_close():
            return False
        try:
            pxp = blocking_task(self, f"Open {path.name}", lambda: self.backend.open(path))
            self.bind_graph_document(EditableGraphDocument.from_pxp(pxp), path)
            return True
        except Exception as exc:
            if not quiet:
                QMessageBox.warning(self, "PXP Open Error", str(exc))
            return False

    def create_graph_from_template(self) -> None:
        if not self.confirm_property_edits():
            return
        from PySide6.QtWidgets import QDialog
        from shiboken6 import isValid

        from materials_data_studio.tools.graph_template_dialog import GraphTemplateDialog
        from materials_data_studio.tools.graph_waves import empty_document
        from materials_data_studio.ui.localization import tr

        editor = self.editor
        if editor is None:
            snapshot = empty_document()
        else:
            editor.finish_verifications()
            snapshot = replace(editor.document, current=editor.document.current.clone())
        dialog = GraphTemplateDialog(snapshot, self)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_edit is None or not isValid(self):
                return
            if self.editor is not editor or (editor is not None and editor.document.current != snapshot.current):
                QMessageBox.warning(self, tr("Create Graph from Template"),
                                    tr("The graph document changed. Open the template again to use the current data."))
                return
            name, after = dialog.result_edit
            if self.editor is None:
                self.bind_graph_document(snapshot)
            assert self.editor is not None
            self._selection = "graph", name
            self._property_selection = self._selection
            self.view_state["selected"] = self._selection
            self.editor.commit(self.editor.document.current, after, "Create Graph from Template")
        finally:
            if isValid(dialog):
                dialog.deleteLater()

    def bind_document(self, document: PxpDocument) -> None:
        self.bind_graph_document(EditableGraphDocument.from_pxp(document))

    def bind_graph_document(self, document: EditableGraphDocument, path: Path | None = None) -> None:
        if self.editor is not None:
            self.editor.finish_verifications()
        self._rendered_state = None
        self.property_widgets.clear()
        self._property_selection = None
        self.start_panel.hide()
        central = self.centralWidget()
        central_layout = central.layout() if central is not None else None
        if central_layout is not None:
            central_layout.activate()
        self.opened_path = path
        if path is not None:
            from materials_data_studio.core.recent_documents import remember_document
            remember_document(path)
        self._remove_recovery()
        # Undo actions are also owned internally by their stack. Detach them
        # before replacing that stack, not after its C++ actions are destroyed.
        for old in (self.undo_action, self.redo_action):
            self.quick_toolbar.removeAction(old)
            self.edit_menu.removeAction(old)
            old.deleteLater()
        self._local_view = {}
        editable_path = path if path is not None and path.suffix.lower() == ".mdsg" else None
        self.editor = GraphEditorController(document, saved=editable_path is not None)
        self.editor.path = editable_path
        self.edit_menu.clear()
        for title, shortcut, method, attribute in (("Undo", QKeySequence.StandardKey.Undo, self.editor.history.createUndoAction, "undo_action"),
                                        ("Redo", QKeySequence.StandardKey.Redo, self.editor.history.createRedoAction, "redo_action")):
            action = method(self, title)
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            setattr(self, attribute, action)
            self.edit_menu.addAction(action)
            self.quick_toolbar.insertAction(self.import_action, action)
        self.update_icons()
        self.edit_menu.addAction(self.reset_action)
        self.install_paste_action()
        self.editor.history.indexChanged.connect(self._state_changed)
        self.editor.history.indexChanged.connect(lambda _index: QTimer.singleShot(0, self._update_history_memory))
        self.editor.history.cleanChanged.connect(self._title)
        import os

        from materials_data_studio.core.recovery import recovery_directory
        self.recovery_path = recovery_directory() / f"graph-recovery-{os.getpid()}-{self._recovery_instance}.mdsg"
        # The inherited explorer stays read-only; its renderer gets a current
        # immutable graph projection, never a mutable original import.
        super().bind_document(document.render_source())
        self.command_workspace.bind()
        self._title()
        from materials_data_studio.core.startup_metrics import mark
        mark("graph_ready")

    def install_paste_action(self) -> None:
        self.duplicate_graph_action = self.edit_menu.addAction("Duplicate Graph")
        self.duplicate_graph_action.setShortcut("Ctrl+D")
        self.duplicate_graph_action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
        self.duplicate_graph_action.setEnabled(self.graph() is not None)
        self.duplicate_graph_action.triggered.connect(lambda: self.duplicate_graph())
        action = self.edit_menu.addAction("Paste Drawing")
        action.triggered.connect(self.paste_drawing)

    def duplicate_graph(self, graph_name: str | None = None) -> None:
        graph = self.editor.document.graph(graph_name) if graph_name and self.editor else self.graph()
        if self.editor is None or graph is None:
            return
        if not self.confirm_property_edits():
            return
        from materials_data_studio.tools.graph_trace_dialogs import unique_name
        before = self.editor.document.current.clone()
        originals, names = [graph], {graph.name}
        for parent in originals:
            for child in before.graphs:
                if child.host == parent.name and child.name not in names:
                    originals.append(child)
                    names.add(child.name)
        used = [g.name for g in before.graphs]
        renamed = {}
        for original in originals:
            renamed[original.name] = unique_name(original.name + "_copy", used)
            used.append(renamed[original.name])
        copies = tuple(replace(g, name=renamed[g.name], host=renamed.get(g.host, ""),
                               host_rect=None if g is graph else g.host_rect) for g in originals)
        after = before.clone()
        after.graphs += copies
        for original in originals:
            if original.name in before.layout:
                after.layout[renamed[original.name]] = copy.deepcopy(before.layout[original.name])
        self._selection = "graph", copies[0].name
        self._property_selection = self._selection
        self.view_state["selected"] = self._selection
        self.editor.commit(before, after, "Duplicate Graph")

    def paste_drawing(self) -> None:
        graph = self.graph()
        if graph is None or self.editor is None:
            return
        payload = QApplication.clipboard().text()
        try:
            import json

            from materials_data_studio.tools.pxp_snapshot import _tuple_values
            if len(payload) > 1024 * 1024:
                raise ValueError("Drawing clipboard is too large")
            record = json.loads(payload)
            if not isinstance(record, dict) or record.get("mds_drawing") != 1:
                return
            drawing = PxpDrawing(**_tuple_values(record["drawing"]))
            if drawing.kind not in KINDS.values() or not all(math.isfinite(v) for v in drawing.coordinates):
                raise ValueError("Invalid drawing clipboard")
            count = len(drawing.coordinates)
            valid = (
                count == 2 if drawing.kind == "DrawText"
                else count in {4, 6} if drawing.kind == "DrawArc"
                else count >= 8 and not (count // 2 - 1) % 3 if drawing.kind == "DrawBezier"
                else count >= 4 if drawing.kind == "DrawPoly"
                else count == 4
            )
            if count % 2 or not valid:
                raise ValueError("Invalid drawing coordinates")
            drawing = moved_drawing(self.figure.axes[0], drawing, (12, -12))
            self.editor.edit_graph(replace(graph, drawings=(*graph.drawings, drawing)), "Paste drawing")
            self.select_target("drawing", str(len(graph.drawings)))
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            QMessageBox.warning(self, "Paste Drawing", str(exc))

    def choose_graph(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Open Graph Document", "", "Graph Documents (*.mdsg *.h5xp)")
        if filename:
            self.open_graph_path(Path(filename))

    def send_to_igor(self, _checked: bool = False) -> None:
        if self.editor is None:
            return
        from materials_data_studio.core.settings import create_settings
        from materials_data_studio.integrations.igor import (
            IGOR_EXECUTABLE_SETTING,
            IgorLaunchError,
            IgorTransferService,
        )

        self.command_workspace.flush()
        document = replace(self.editor.document, current=self.editor.document.current.clone())
        executable = str(create_settings().value(IGOR_EXECUTABLE_SETTING, ""))
        try:
            result = blocking_task(
                self, "Send to Igor Pro",
                lambda: IgorTransferService().send_document(document, executable),
                allow_cancel=False,
            )
        except IgorLaunchError as exc:
            QMessageBox.warning(self, "Send to Igor Pro", f"{exc}\n\nThe experiment was retained at:\n{exc.experiment_path}")
            return
        except Exception as exc:
            QMessageBox.warning(self, "Send to Igor Pro", str(exc))
            return
        self.statusBar().showMessage(f"Sent document to Igor Pro: {result.destination}", 8000)

    def open_graph_path(self, path: Path, *, quiet: bool = False) -> bool:
        if not self.confirm_close():
            return False
        try:
            from materials_data_studio.tools.graph_h5xp import load_h5xp
            document = blocking_task(self, f"Open {path.name}", lambda: load_h5xp(path) if path.suffix.lower() == ".h5xp" else load_graph_document(path))
            self.bind_graph_document(document, path)
            return True
        except Exception as exc:
            if not quiet:
                QMessageBox.warning(self, "Graph Document Open Error", str(exc))
            return False

    def save_document(self, _checked: bool = False) -> bool:
        if self.editor is None:
            return False
        if self.editor.path is None:
            return self.save_document_as()
        return self._save(self.editor.path)

    def save_document_as(self, _checked: bool = False) -> bool:
        if self.editor is None:
            return False
        suggested = (self.editor.path or Path(self.editor.document.source.basename)).with_suffix(".mdsg")
        filename, selected = QFileDialog.getSaveFileName(self, "Save Graph Document", str(suggested), "MDS Graph Document (*.mdsg);;Igor HDF5 Experiment (*.h5xp)")
        if not filename:
            return False
        path = Path(filename)
        if not path.suffix or ("*.h5xp" in selected and path.suffix.lower() == ".mdsg"):
            path = path.with_suffix(".h5xp" if "*.h5xp" in selected else ".mdsg")
        return self._save(path)

    def _save(self, path: Path) -> bool:
        assert self.editor is not None
        self.command_workspace.flush()
        try:
            if path.suffix.lower() == ".h5xp":
                from materials_data_studio.tools.graph_h5xp import save_h5xp
                if path.exists():
                    raise FileExistsError("H5XP export cannot overwrite an existing file. Choose a new filename; use MDSG for editable saves.")
                if QMessageBox.question(self, "Export Igor Experiment", "Export all working waves, graphs (including annotations and drawings), and tables? User procedures are excluded. H5XP is export-only; save MDSG to preserve the editable document and original import.") != QMessageBox.StandardButton.Yes:
                    return False
                document = replace(self.editor.document, current=self.editor.document.current.clone())
                blocking_task(self, "Export H5XP", lambda: save_h5xp(path, document), allow_cancel=False)
                self.statusBar().showMessage("Exported entire document as H5XP; editable save remains MDSG", 5000)
                return True
            elif path.suffix.lower() == ".mdsg":
                document = replace(self.editor.document, current=self.editor.document.current.clone())
                blocking_task(self, "Save graph document", lambda: save_graph_document(path, document), allow_cancel=False)
                self.editor.path, self.editor.saved = path, True
                self.editor.history.setClean()
            else:
                raise ValueError("Choose .mdsg or .h5xp; original .pxp files are never overwritten.")
        except Exception as exc:
            QMessageBox.warning(self, "Graph Document Save Error", str(exc))
            return False
        self.opened_path = path
        from materials_data_studio.core.recent_documents import remember_document
        remember_document(path)
        self._remove_recovery()
        self._title()
        from materials_data_studio.ui.workspace_controller import workspace_controller
        manager = workspace_controller()
        if manager is not None:
            manager.record_previous()
        return True

    def _update_history_memory(self) -> None:
        from shiboken6 import isValid
        if self.editor is not None and isValid(self.history_memory):
            self.history_memory.setToolTip(f"Undo: {self.editor.retained_memory_bytes / 1024**2:.1f} MiB")

    def _title(self, *_args: Any) -> None:
        from shiboken6 import isValid
        if not isValid(self) or (self.editor is not None and not isValid(self.editor.history)):
            return
        from materials_data_studio.ui.localization import tr

        title = tr("Graph Editor")
        if self.editor is None:
            self.setWindowTitle(title)
            return
        name = self.editor.path.name if self.editor.path else self.editor.document.source.basename
        graph = self._selection[1] if self._selection[0] == "graph" else ""
        modified = f" [{tr('Modified')}]" if self.editor.dirty else ""
        self.setWindowTitle(" — ".join(part for part in (title, graph, name) if part) + modified)
        self.history_memory.setText(tr("Unsaved changes") if self.editor.dirty else tr("Saved") if self.editor.path else tr("Ready"))
        if not self.history_memory.toolTip():
            self._update_history_memory()

    def refresh_language(self) -> None:
        self._title()
        if hasattr(self, "property_matches"):
            self._refresh_property_search()
            self._describe_property_target()

    def _state_changed(self, *_args: Any) -> None:
        from shiboken6 import isValid
        if not isValid(self) or (self.editor is not None and not isValid(self.editor.history)):
            return
        if self.editor is not None:
            projection = self.editor.document.render_source()
            def structure(d):
                return (tuple((w.id, w.igor_path, w.shape) for w in d.waves), tuple(g.name for g in d.graphs), d.table_definitions, d.folders) if d else None
            if structure(self.document) != structure(projection):
                super().bind_document(projection)
                if not projection.waves and not projection.graphs and not projection.tables:
                    self._selection = ("", "")
                    self.figure.clear()
                    self.canvas.draw_idle()
            else:
                self.document = projection
                self._show_selection()
            self._title()
            self.command_workspace.sync_source()

    def _draw_graph(self, graph: PxpGraph) -> None:
        if self.editor is None:
            return
        self._resize_timer.stop()
        self.paper.set_page(*self.renderer.export_size(graph))
        self._drag = None
        self.clear_region()
        previous = getattr(self, "_rendered_state", None)
        geometry = (*self.figure.get_size_inches(), self.figure.dpi)
        if geometry != getattr(self, "_rendered_geometry", None):
            previous = None
        layout = self.graph_layout()
        waves = self.editor.document.render_source().waves
        moved_tags = previous is not None and self.renderer.update_tag_positions(self.figure, previous, graph, layout, self.editor.document.render_source())
        if not moved_tags and (previous is None or not self.renderer.update_trace_styles(self.figure, previous, graph, layout, waves)):
            self.artist_targets = self.renderer.render(self.figure, self.editor.document, graph.name)
        self._rendered_state = (graph, layout, waves)
        self._rendered_geometry = geometry
        self.canvas.draw_idle()
        source = self.editor.document.source
        issues = [*source.issues, *graph.issues]
        from materials_data_studio.tools.graph_fidelity import assess_graph
        if source.backend == "MDS" and not issues:
            summary = (f"{len(graph.layout_items)} panels" if graph.window_kind.casefold() == "layout"
                       else f"{len(waves)} waves · {len(graph.traces)} traces")
            self.compatibility.setText(f"{graph.name} · {summary}")
            self.compatibility.setToolTip("")
            return
        report = assess_graph(graph, self.editor.document.render_source())
        detail = report.detail + "\n" + "; ".join(f"{item.scope}: {item.message}" for item in source.issues)
        self.source_label.setText(f"PXP source · Read-only · {source.basename}    Igor Fidelity: {self.editor.document.fidelity(graph.name)}")
        self.compatibility.setText(f"{graph.name} · Igor")
        from html import escape
        self.compatibility.setToolTip("<pre>" + escape(detail) + "</pre>")
        self.compatibility.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if issues or report.diagnostics:
            self.compatibility.setText(f"{graph.name} · Igor · {len(report.diagnostics)+len(source.issues)} compatibility notes")

    def _canvas_resized(self, _event: Any) -> None:
        if self.editor is None or self.graph() is None or self._building:
            return
        if (*self.figure.get_size_inches(), self.figure.dpi) == getattr(self, "_rendered_geometry", None):
            return
        self._drag = self._bezier_drag = self._insert_drag = None
        self.drag_paint_timer.stop()
        self._resize_timer.start()

    def _refresh_geometry(self) -> None:
        graph = self.graph()
        if graph is None or self.editor is None:
            return
        if (*self.figure.get_size_inches(), self.figure.dpi) == getattr(self, "_rendered_geometry", None):
            return
        previous = getattr(self, "_rendered_state", None)
        source = self.editor.document.render_source()
        same_graph = previous is not None and previous[0] == graph and previous[1] == self.graph_layout()
        same_waves = previous is not None and same_graph and len(previous[2]) == len(source.waves) and all(a is b for a, b in zip(previous[2], source.waves, strict=True))
        views = [(a.get_xlim(), a.get_ylim(), a.get_autoscalex_on(), a.get_autoscaley_on()) for a in self.figure.axes] if same_waves else []
        self._rendered_state = None
        self._draw_graph(graph)
        for ax, (xlim, ylim, auto_x, auto_y) in zip(self.figure.axes, views, strict=False):
            ax.set_xlim(xlim, auto=auto_x)
            ax.set_ylim(ylim, auto=auto_y)

    def confirm_property_edits(self) -> bool:
        if not any(self._property_record_dirty(record) for record in self.property_widgets.values()):
            return True
        from materials_data_studio.ui.localization import tr

        return QMessageBox.question(
            self, tr("Unapplied property edits"),
            tr("Discard pending property edits before changing the graph or wave selection? Choose No to stay and complete the input."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def _expand_graph_targets(self, item: QTreeWidgetItem) -> None:
        if self.document is None or item.childCount():
            return
        value = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(value, tuple) or value[0] != "graph":
            return
        graph = next((candidate for candidate in self.document.graphs if candidate.name == value[1]), None)
        if graph is None:
            return
        from materials_data_studio.ui.localization import tr

        for kind, caption, names in (
            ("axis", "Axes", [axis.name for axis in graph.axes]),
            ("trace", "Traces", [trace.name for trace in graph.traces]),
        ):
            if names:
                container = QTreeWidgetItem(item, [tr(caption)])
                for name in names:
                    child = QTreeWidgetItem(container, [name])
                    child.setData(0, Qt.ItemDataRole.UserRole, (kind, name, graph.name))

    def _selected(self, item: QTreeWidgetItem | None, old: QTreeWidgetItem | None) -> None:
        value = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        if isinstance(value, tuple) and len(value) == 3:
            kind, identifier, name = value
            category = item.parent() if item is not None else None
            graph_item = category.parent() if category is not None else None
            if self._selection != ("graph", name):
                super()._selected(graph_item, old)
            if self._selection == ("graph", name):
                self.select_target(kind, identifier)
            return
        super()._selected(item, old)
        if item is not None and isinstance(value, tuple) and value[0] == "graph":
            self._expand_graph_targets(item)

    def _show_selection(self) -> None:
        graph = self.graph()
        if hasattr(self, "duplicate_graph_action"):
            self.duplicate_graph_action.setEnabled(graph is not None)
        if graph is None:
            self._rendered_state = None
            self.artist_targets = {}
            if self._selection[0] in {"table", "procedure", "", "folder"}:
                self.figure.clear()
        signature = None if graph is None else (graph.name, tuple(a.name for a in graph.axes),
            tuple(t.name for t in graph.traces), tuple(a.name for a in graph.annotations),
            tuple(i.wave for i in graph.images), bool(graph.legend_raw),
            tuple(w.igor_path for w in self.editor.document.render_source().waves) if self.editor else ())
        if (graph is not None and signature is not None and signature == getattr(self, "_property_structure", None)
                and getattr(self, "_property_selection", None) == self._selection and self.property_widgets):
            for record in self.property_widgets.values():
                record["populate"](record["selected"])
            self._draw_graph(graph)
            self._title()
            return
        previous_selection = getattr(self, "_property_selection", self._selection)
        if previous_selection != self._selection and not self.confirm_property_edits():
            self._selection = previous_selection
            return
        self._property_selection = self._selection
        self._property_structure = signature
        self._selected_object = None
        self.drawing_selected = None
        self._bezier_drag = None
        self.drawing_selection_overlay.update()
        self._drag = None
        self.clear_region()
        # Forms belong to the selected graph, not to the document. Non-graph
        # selections do not call _graph_controls(), so clear the Python registry
        # here, BEFORE deleteLater destroys its C++ controls on the next event.
        self.property_widgets.clear()
        while self.properties.count():
            widget = self.properties.widget(0)
            self.properties.removeTab(0)
            if widget is not None:
                widget.deleteLater()
        self.options.setEnabled(True)
        super()._show_selection()
        self._refresh_property_search()
        self._describe_property_target()
        self.send_to_igor_action.setEnabled(self.editor is not None)
        if self.editor is not None and self._selection[0] == "table":
            from materials_data_studio.tools.graph_tables import show_table
            show_table(self, self._selection[1])
        for action in (self.export_figure_action, self.export_data_action):
            action.setEnabled(self.graph() is not None)
        if self.editor is not None and self._selection[0] == "folder":
            from materials_data_studio.ui.localization import tr

            current = self.editor.document.current.environment.get("current_folder", "root")
            self.text_preview.appendPlainText(f"\n{tr('Current data folder')}: {current}")
        if self.editor is not None and self._selection[0] == "wave":
            wave = next((w for w in self.document.waves if w.id == self._selection[1]), None) if self.document else None
            if wave:
                button = QPushButton("Edit working wave…")
                compact_action(button, "rename")
                button.clicked.connect(lambda _checked=False, path=wave.igor_path: wave_action(self, "edit", path))
                self.option_form.addRow(button)
                self.compatibility.setText(f"{wave.igor_path} · {wave.dtype} · {wave.shape} · Working wave (original PXP preserved)")
        self._title()

        self.property_selector.blockSignals(True)
        self.property_selector.clear()
        self.property_selector.addItems([self.properties.tabText(i) for i in range(self.properties.count())])
        self.property_selector.setCurrentIndex(self.properties.currentIndex())
        self.property_selector.blockSignals(False)
        compact_forms(self.properties)
        from materials_data_studio.ui.localization import translate_tree
        translate_tree(self.properties)
        translate_tree(self.property_selector)
        for index in range(self.properties.count()):
            scroll = self.properties.widget(index)
            page = scroll.widget() if isinstance(scroll, QScrollArea) else None
            layout = page.layout() if page is not None else None
            if layout is not None:
                layout.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)

    def show_graph_manual(self, language: str = "en") -> None:
        """Open lazily, without blocking editing or changing document history."""
        from materials_data_studio.ui.manual import UserManualDialog, resolve_graph_manual_path
        dialog = self.graph_manual_dialogs.get(language)
        if dialog is None:
            try:
                dialog = UserManualDialog(resolve_graph_manual_path(language), self)
            except (OSError, UnicodeError) as exc:
                QMessageBox.warning(self, "Graph Editor Manual", str(exc))
                return
            self.graph_manual_dialogs[language] = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def update_icons(self) -> None:
        from materials_data_studio.ui.theme import current_theme

        theme = current_theme()
        for action, name in ((self.open_action, "open"), (self.save_action, "save"), (self.import_action, "import"),
                             (self.export_data_action, "export_data"), (self.export_figure_action, "export_figure"),
                             (self.send_to_igor_action, "send_to_igor"),
                             (self.undo_action, "undo"), (self.redo_action, "redo")):
            action.setIcon(toolbar_icon(name, theme))
            action.setToolTip(action.text().replace("&", ""))

    def graph(self) -> PxpGraph | None:
        if self.editor is not None and self._selection[0] == "graph":
            return next((g for g in self.editor.document.current.graphs if g.name == self._selection[1]), None)
        return None

    def _property_style(self):
        graph = self.graph()
        assert graph is not None
        return graph.style

    def graph_layout(self) -> dict[str, Any]:
        graph = self.graph()
        return copy.deepcopy(self.editor.document.current.layout.get(graph.name, {})) if self.editor and graph else {}

    def _graph_controls(self, graph: PxpGraph) -> None:
        self.property_widgets = {}
        axes = list(dict.fromkeys([*(a.name for a in graph.axes), "bottom", *(t.axis for t in graph.traces), *(t.x_axis for t in graph.traces)]))
        if not graph.traces:
            axes = list(dict.fromkeys([*axes, "left"]))
        self._tab("Axes", "axis", axes, self._axis_fields)
        if graph.traces:
            self._tab("Traces", "trace", [t.name for t in graph.traces], self._trace_fields)
        annotations = [a.name for a in graph.annotations]
        if graph.legend_raw and not annotations:
            annotations = ["legend"]
        if annotations:
            self._tab("Text / Legend", "annotation", annotations, self._annotation_fields)
        if graph.images:
            self._tab("Images", "image", [i.wave for i in graph.images], self._image_fields)
            self._tab("ColorScale", "colorbar", [i.wave for i in graph.images], self._colorbar_fields)
        self._tab("Geometry", "geometry", [graph.name], self._geometry_fields)

    def _geometry_fields(self, _identifier):
        graph = self.graph()
        assert graph is not None
        unit = self.graph_layout().get("dimension_unit", "pt")
        factor = {"pt": 1, "in": 72, "cm": 72 / 2.54}.get(unit, 1)
        def display(value):
            return None if value is None else value / factor
        return [
            ("dimension_unit", "Units", unit, [("Points", "pt"), ("Inches", "in"), ("Centimeters", "cm")]),
            ("width_points", "Plot width", display(graph.style.width_points), float),
            ("height_points", "Plot height", display(graph.style.height_points), float),
            ("width_aspect", "Width / height aspect", self._property_style().width_aspect, float),
            ("height_aspect", "Height / width aspect", self._property_style().height_aspect, float),
            ("font_family", "Graph default font", self._property_style().font_family, str),
            ("font_size", "Graph default size (pt; 0 = auto)", self._property_style().font_size, float),
            ("relative_font_size", "Relative font size (%)", self._property_style().relative_font_size, float),
            ("font_multiplier", "Font / marker multiplier (%)", self._property_style().font_multiplier, float),
            ("marker_size", "Graph default marker size", self._property_style().marker_size, float),
            *[(f"margin_{side}", f"{side.title()} margin", display(dict(graph.style.margins).get(side)), float)
              for side in ("left", "right", "bottom", "top")]]

    def _property_category_changed(self, *_args) -> None:
        if hasattr(self, "property_search"):
            self.property_search.clear()
            self._describe_property_target()

    def _describe_property_target(self) -> None:
        from materials_data_studio.ui.localization import tr

        active = self.properties.currentWidget()
        name = str(active.property("graph_property_kind")) if active is not None else ""
        record = self.property_widgets.get(name, {})
        graph = self.graph()
        if graph is not None and record:
            targets = ", ".join(record.get("selected", ()))
            title = tr(record["title"])
            self.property_breadcrumb.setText(f"{graph.name} › {title}" + (f" ({targets})" if targets else ""))
            self.property_search.setToolTip(tr("Search only the current property category."))
        else:
            self.property_breadcrumb.clear()
        if hasattr(self, "drawing_selection_overlay"):
            self.drawing_selection_overlay.update()

    def _refresh_property_search(self) -> None:
        from materials_data_studio.ui.localization import tr
        from materials_data_studio.ui.panels import matches_ui_text

        self.property_matches.clear()
        self._property_hits.clear()
        query = self.property_search.text().strip()
        self.property_matches.setVisible(bool(query))
        if not query:
            return
        active = self.properties.currentWidget()
        name = str(active.property("graph_property_kind")) if active is not None else ""
        record = self.property_widgets.get(name, {})
        for key, caption, section, group, control in record.get("search_fields", ()):
            if control.isEnabled() and matches_ui_text(query, key.replace("_", " "), caption, section, group, record["title"]):
                self._property_hits.append((record["sections"], section, control))
                self.property_matches.addItem(f"{tr(caption)}\n{tr(section)}")
        if self._property_hits:
            self.property_matches.setCurrentRow(0)
        else:
            self.property_matches.addItem(tr("No matching properties"))

    def _jump_to_property(self) -> None:
        row = self.property_matches.currentRow()
        if not 0 <= row < len(self._property_hits):
            return
        sections, section, control = self._property_hits[row]
        if not control.isEnabled():
            self._refresh_property_search()
            return
        self.property_search.clear()
        sections.focus_property(section, control)

    def _tab(self, title: str, kind: str, identifiers: list[str], fields: Any) -> None:
        page = QWidget()
        page.setProperty("graph_property_kind", kind)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        header = QFormLayout()
        header.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        header.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        if kind == "axis":
            graph = self.graph()
            horizontal = {"bottom", "top", *(t.x_axis for t in graph.traces)} if graph else {"bottom", "top"}
            selector = AxisSelector(identifiers, horizontal)
        else:
            selector = QComboBox()
            selector.addItems(identifiers)
        header.addRow("Selected object", selector)
        outer.addLayout(header)
        sections = PropertySections()
        outer.addWidget(sections, 1)
        index = self.properties.addTab(page, title)
        record: dict[str, Any] = {"selector": selector, "page": page, "sections": sections, "title": title,
                                  "widgets": {}, "initial": {}}
        self.property_widgets[kind] = record

        def populate(selection) -> None:
            if self.property_widgets.get(kind) is not record or not isValid(page) or record.get("restoring"):
                return
            selected = tuple(selection) if isinstance(selection, (tuple, list)) else (selection,)
            if not selected or selected[0] not in identifiers:
                return
            identifier = selected[0]
            incoming = fields(identifier)
            if record.get("selected") == selected and {key for key, *_ in incoming} == set(record["widgets"]):
                self._sync_property_values(record, incoming, fields, selected)
                self._describe_property_target()
                return
            if kind == "axis":
                self._selected_property_axes = selected
            previous = record.get("identifier")
            if previous and record.get("selected") != selected and self._property_record_dirty(record):
                response = QMessageBox.question(self, "Unapplied property edits", "Apply the pending input before switching objects? No discards the pending input.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
                if response == QMessageBox.StandardButton.Cancel:
                    record["restoring"] = True
                    if isinstance(selector, AxisSelector):
                        selector.select_axes(record["selected"])
                        self._selected_property_axes = record["selected"]
                    else:
                        selector.blockSignals(True)
                        selector.setCurrentText(previous)
                        selector.blockSignals(False)
                    record["restoring"] = False
                    return
                if response == QMessageBox.StandardButton.Yes:
                    apply_fields(previous)
                    return
            record["identifier"], record["selected"] = identifier, selected
            self._describe_property_target()
            record["widgets"], record["initial"] = {}, {}
            previous_sections = {name for name, (_, toggle, _) in sections.sections.items() if toggle.isChecked()}
            initial = not sections.sections
            sections.clear()
            forms: dict[str, QFormLayout] = {}
            record["search_fields"] = []
            groups = {}
            other_fields = [{k: v for k, _caption, v, _parser in fields(name)} for name in selected[1:]]
            from materials_data_studio.tools.graph_property_panels import (
                property_group,
                property_section,
            )
            primary_sections = {"axis": ("Axis Range", "Auto / Man Ticks", "Axis Label", "Grid"),
                                "trace": ("Line", "Symbol", "Error Bars"),
                                "geometry": ("Size", "Margins", "Fonts")}.get(kind, ())
            order = {name: index for index, name in enumerate(primary_sections)}
            ordered_fields = sorted(incoming, key=lambda entry: order.get(property_section(kind, entry[0]), len(order)))
            for key, caption, value, parser in ordered_fields:
                section = property_section(kind, key)
                if section not in forms:
                    expanded = section in previous_sections or (initial and len(forms) < 2)
                    forms[section] = sections.add_section(section, expanded)
                form = forms[section]
                group = property_group(kind, key)
                if group:
                    if group not in groups:
                        box = QGroupBox(group)
                        box.setProperty("flatSection", True)
                        group_form = QFormLayout(box)
                        group_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
                        group_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
                        form.addRow(box)
                        groups[group] = group_form
                    form = groups[group]
                mixed = any(values.get(key) != value for values in other_fields)
                if isinstance(parser, list):
                    if key in {"marker", "line_style"}:
                        graph = self.graph()
                        widget = visual_combo("marker" if key == "marker" else "line", value,
                                              self.palette().window().color().lightness() < 128,
                                              graph.style.dash_patterns if graph else ())
                    else:
                        widget = QComboBox()
                        for text, data in parser:
                            widget.addItem(text, data)
                        if key == "color_table":
                            colormap_swatches(widget)
                        widget.setCurrentIndex(max(0, widget.findData(value)))
                    fit_combo_contents(widget)
                    value = widget.currentData()
                elif parser is bool:
                    widget = QCheckBox()
                    widget.setChecked(bool(value))
                    value = bool(value)
                else:
                    control = FontEdit if key in {"font", "font_family"} else ColorEdit if key in {"color", "marker_fill", "marker_edge"} or key.endswith("_color") else QLineEdit
                    color_value = "" if value is None else str(value)
                    widget = ColorEdit(color_value, allow_none=True) if key == "marker_fill" else control(color_value)
                    if parser in {float, int}:
                        widget.setPlaceholderText("Auto / inherited")
                    value = widget.text()
                # Many axis fields must scroll, not squeeze below their text
                # metrics when the containing window is shorter than the form.
                if isinstance(parser, list) and key not in {"tick_locations", "tick_labels", "marker", "line_style", "color_table"}:
                    widget.setProperty("mdsTranslateItems", True)
                widget.setMinimumHeight(max(widget.sizeHint().height(), widget.fontMetrics().height() + 8))
                if mixed:
                    if isinstance(widget, QComboBox):
                        widget.setCurrentIndex(-1)
                        widget.setPlaceholderText("Mixed values")
                        value = None
                    elif isinstance(widget, QCheckBox):
                        widget.setTristate(True)
                        widget.setCheckState(Qt.CheckState.PartiallyChecked)
                        value = None
                    else:
                        widget.setText("")
                        widget.setPlaceholderText("Mixed values")
                        value = ""
                caption_label = QLabel(caption)
                caption_label.setWordWrap(True)
                form.addRow(caption_label, widget)
                record["search_fields"].append((key, caption, section, group or "", widget))
                record["widgets"][key] = (widget, parser)
                record["initial"][key] = value
                def commit_value(*_args, field=key, control=widget):
                    current = record["widgets"].get(field)
                    if current is not None and current[0] is control:
                        apply_fields(record["identifier"], field)
                if isinstance(widget, FontEdit):
                    widget.activated.connect(commit_value)
                    line_edit = widget.lineEdit()
                    if line_edit is not None:
                        line_edit.editingFinished.connect(commit_value)
                elif isinstance(widget, QComboBox):
                    widget.currentIndexChanged.connect(commit_value)
                elif isinstance(widget, QCheckBox):
                    widget.stateChanged.connect(commit_value)
                else:
                    widget.editingFinished.connect(commit_value)
            record["form"] = next(iter(forms.values()), None)
            if kind == "axis":
                button = QPushButton("New From Auto Ticks")
                forms["Auto / Man Ticks"].addRow(button)
                auto = QPushButton("Set to auto values")
                compact_action(auto, "status_stale")
                forms["Auto / Man Ticks"].addRow(auto)
                auto.clicked.connect(lambda: self.manual_tick_defaults(record["selected"]))
                button.clicked.connect(lambda: self.create_user_ticks(record["selected"]))
                colors = QPushButton("Set all to axis color")
                forms["Axis"].addRow(colors)
                def match_axis_colors():
                    graph = self.graph()
                    if graph is not None:
                        for name in record["selected"]:
                            axis_color = _style(graph, name).axis_color or (0, 0, 0)
                            self.apply_properties("axis", name, {"label_color": axis_color, "tick_label_color": axis_color})
                colors.clicked.connect(match_axis_colors)
                def tick_mode_changed():
                    mode = record["widgets"]["tick_mode"][0].currentData()
                    for key in ("tick_locations", "tick_labels"):
                        record["widgets"][key][0].setEnabled(mode == "waves")
                    for key in ("canonical_tick", "major_interval", "manual_exponent", "manual_digits",
                                "minor_count", "minor_emphasis"):
                        record["widgets"][key][0].setEnabled(mode == "manual")
                    record["widgets"]["tick_count"][0].setEnabled(mode == "auto")
                    button.setEnabled(mode == "waves")
                    auto.setEnabled(mode == "manual")
                record["widgets"]["tick_mode"][0].currentIndexChanged.connect(tick_mode_changed)
                record["tick_mode_changed"] = tick_mode_changed
                tick_mode_changed()
            if kind == "trace":
                error_form = forms["Error Bars"]
                options = QPushButton("Options…")
                compact_action(options, "settings")
                error_form.addRow(options)
                options.clicked.connect(lambda: self.edit_error_options(record["identifier"]))
                z_button = QPushButton("Set as f(z)…")
                forms["Set as f(z)"].addRow(z_button)
                z_button.clicked.connect(lambda: self.edit_z_options(record["identifier"]))
            compact_forms(page)
            from materials_data_studio.ui.localization import translate_tree
            translate_tree(page)
            self._refresh_property_search()

        def apply_fields(identifier: str, field: str | None = None) -> None:
            if (self.property_widgets.get(kind) is not record or record.get("applying")
                or any(not isValid(widget) for widget, _parser in record["widgets"].values())):
                return
            tick_fields = {"tick_mode", "tick_locations", "tick_labels"}
            range_fields = {"minimum", "maximum"}
            selected_fields = tick_fields if field in tick_fields else range_fields if field in range_fields else {field}
            changes: dict[str, Any] = {}
            record["applying"] = True
            try:
                for key, (widget, parser) in record["widgets"].items():
                    if field is not None and key not in selected_fields:
                        continue
                    value = widget.text() if isinstance(widget, FontEdit) else widget.currentData() if isinstance(widget, QComboBox) else widget.isChecked() if isinstance(widget, QCheckBox) else widget.text()
                    if isinstance(widget, QCheckBox) and widget.checkState() == Qt.CheckState.PartiallyChecked:
                        continue
                    if value != record["initial"][key]:
                        changes[key] = value if isinstance(parser, list) or parser is bool else (None if value == "" and parser in {float, int} else parser(value))
                if field in tick_fields:
                    mode = record["widgets"]["tick_mode"][0].currentData()
                    if mode == "waves" and not all(record["widgets"][key][0].currentData() for key in ("tick_locations", "tick_labels")):
                        record["tick_mode_changed"]()
                        return
                    if mode != "waves":
                        changes.pop("tick_locations", None)
                        changes.pop("tick_labels", None)
                if field in range_fields:
                    values = [record["widgets"][key][0].text() for key in ("minimum", "maximum")]
                    if bool(values[0]) != bool(values[1]):
                        return
                if changes.get("error_enabled"):
                    self.edit_error_options(identifier)
                    self._sync_property_values(record, fields(identifier), fields, (identifier,))
                    return
                self.apply_properties(kind, record.get("selected", (identifier,)), changes)
            except (ValueError, TypeError) as exc:
                QMessageBox.warning(self, "Invalid Graph Property", str(exc))
            finally:
                record["applying"] = False

        if isinstance(selector, AxisSelector):
            selector.axesChanged.connect(populate)
        else:
            selector.currentTextChanged.connect(populate)
        record["apply"] = lambda: apply_fields(record["identifier"])
        record["populate"] = populate
        preferred_kind, preferred_id = self._property_target
        if kind == preferred_kind and preferred_id in identifiers:
            selector.blockSignals(True)
            selector.setCurrentText(preferred_id)
            if isinstance(selector, AxisSelector):
                selector.selected_axes = (preferred_id,)
            selector.blockSignals(False)
            self.properties.setCurrentIndex(index)
        preferred_axes = tuple(n for n in self._selected_property_axes if n in identifiers) if kind == "axis" else ()
        if isinstance(selector, AxisSelector) and len(preferred_axes) > 1:
            selector.select_axes(preferred_axes)
        else:
            populate((selector.currentText(),))

    def _sync_property_values(self, record, incoming, fields, selected):
        """Update model values in place, retaining focus, scrolling and pending edits."""
        others = [{k: v for k, _label, v, _parser in fields(name)} for name in selected[1:]]
        for key, _caption, value, parser in incoming:
            widget, _old_parser = record["widgets"][key]
            current = widget.text() if isinstance(widget, FontEdit) else widget.currentData() if isinstance(widget, QComboBox) else widget.isChecked() if isinstance(widget, QCheckBox) else widget.text()
            partial = isinstance(widget, QCheckBox) and widget.checkState() == Qt.CheckState.PartiallyChecked
            if key != "error_enabled" and key not in getattr(self, "_applying_properties", ()) and not partial and current != record["initial"].get(key):
                continue
            mixed = any(item.get(key) != value for item in others)
            blocked = widget.blockSignals(True)
            try:
                if isinstance(widget, QComboBox) and not isinstance(widget, FontEdit):
                    if key not in {"marker", "line_style"} and isinstance(parser, list) and [(widget.itemText(i), widget.itemData(i)) for i in range(widget.count())] != parser:
                        widget.clear()
                        for text, data in parser:
                            widget.addItem(text, data)
                    widget.setCurrentIndex(-1 if mixed else widget.findData(value))
                    current = widget.currentData()
                elif isinstance(widget, QCheckBox):
                    widget.setTristate(mixed)
                    widget.setCheckState(Qt.CheckState.PartiallyChecked if mixed else Qt.CheckState.Checked if value else Qt.CheckState.Unchecked)
                    current = None if mixed else bool(value)
                else:
                    current = "" if mixed or value is None else str(value)
                    widget.setText(current)
                record["initial"][key] = current
            finally:
                widget.blockSignals(blocked)
        if "tick_mode_changed" in record:
            record["tick_mode_changed"]()

    @staticmethod
    def _property_record_dirty(record: dict[str, Any]) -> bool:
        if any(not isValid(widget) for widget, _parser in record["widgets"].values()):
            return False  # A disposed form cannot have pending editable values.
        for key, (widget, _parser) in record["widgets"].items():
            value = widget.text() if isinstance(widget, FontEdit) else widget.currentData() if isinstance(widget, QComboBox) else widget.isChecked() if isinstance(widget, QCheckBox) else widget.text()
            if isinstance(widget, QCheckBox) and widget.checkState() == Qt.CheckState.PartiallyChecked:
                continue
            if value != record["initial"].get(key):
                return True
        return False

    def create_user_ticks(self, identifiers: tuple[str, ...]) -> None:
        """Snapshot the first selected axis, like Igor's New From Auto Ticks."""
        if self.editor is None or not identifiers:
            return
        from materials_data_studio.tools.graph_waves import put_waves
        from materials_data_studio.tools.igor_tick_waves import tick_waves

        graph = self.graph()
        if graph is None:
            return
        name = identifiers[0]
        document = self.editor.document
        source = document.render_source()
        used = {wave.name for wave in source.waves}
        def unused(suffix):
            base = f"{graph.name}_{name}_{suffix}"
            candidate, number = base, 1
            while candidate in used:
                number += 1
                candidate = f"{base}_{number}"
            used.add(candidate)
            return candidate
        try:
            positions, labels = tick_waves(
                source, graph, name, unused("values"), unused("labels"),
                figsize=(self.figure.get_figwidth(), self.figure.get_figheight()), dpi=self.figure.dpi,
                view=self.graph_layout().get("view"),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "User Ticks from Waves", str(exc))
            return
        before = document.current.clone()
        after = put_waves(document, [positions, labels])
        selected = set(identifiers)
        updated = tuple(replace(a, style=replace(a.style, user_ticks=(positions.igor_path, labels.igor_path), manual_ticks=None)) if a.name in selected else a for a in graph.axes)
        missing = selected - {a.name for a in graph.axes}
        updated += tuple(PxpAxis(a, style=PxpAxisStyle(user_ticks=(positions.igor_path, labels.igor_path))) for a in identifiers if a in missing)
        after.graphs = tuple(replace(g, axes=updated) if g.name == graph.name else g for g in after.graphs)
        self.editor.commit(before, after, "New From Auto Ticks")

    def manual_tick_defaults(self, identifiers: tuple[str, ...]) -> None:
        from materials_data_studio.tools.igor_ticks import IgorLinearLocator

        graph = self.graph()
        if graph is None or not identifiers:
            return
        name = identifiers[0]
        horizontal = name in {"bottom", "top", *(trace.x_axis for trace in graph.traces)}
        axes = next((a for a in self.figure.axes if name in getattr(a, "_mds_axis_names", ())), None)
        if axes is None:
            return
        axis = axes.xaxis if horizontal != graph.swap_xy else axes.yaxis
        style = _style(graph, name)
        ticks = IgorLinearLocator(style.tick_count or 5).tick_values(*axis.get_view_interval())
        if len(ticks) < 2:
            return
        step = float(f"{ticks[1] - ticks[0]:.12g}")
        digits = min(15, max(0, -int(Decimal(str(step)).normalize().as_tuple().exponent)))
        self.apply_properties("axis", identifiers, {
            "canonical_tick": float(ticks[np.argmin(abs(ticks))]),
            "major_interval": step, "manual_exponent": 0, "manual_digits": digits,
            "minor_count": 4, "minor_emphasis": 5,
        })

    def _axis_fields(self, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        axis = next((a for a in graph.axes if a.name == identifier), PxpAxis(identifier))
        style = _style(graph, identifier)
        position = self.graph_layout().get("labels", {}).get(identifier, {})
        document = self.editor.document.render_source() if self.editor else None
        waves = document.waves if document else ()
        locations = [("None", ""), *((w.igor_path, w.igor_path) for w in waves if len(w.shape) == 1 and np.dtype(w.dtype).kind in "iuf")]
        labels = [("None", ""), *((w.igor_path, w.igor_path) for w in waves if len(w.shape) in {1, 2} and np.dtype(w.dtype).kind in "US")]
        ticks = style.user_ticks or ("", "")
        def canonical(ref):
            wave = document.wave(ref) if document else None
            return wave.igor_path if wave is not None else ref
        return [
            ("tick_mode", "Tick mode", "waves" if style.user_ticks else "manual" if style.manual_ticks else "auto",
             [("Auto Ticks", "auto"), ("Computed Manual Ticks", "manual"), ("User Ticks from Waves", "waves")]),
            ("tick_locations", "Locations (numeric wave)", canonical(ticks[0]), locations),
            ("tick_labels", "Labels (text wave)", canonical(ticks[1]), labels),
            ("minimum", "Range minimum", axis.limits[0] if axis.limits else None, float),
            ("maximum", "Range maximum", axis.limits[1] if axis.limits else None, float),
            ("log", "Scale", "date" if style.date_info else style.log or 0,
             [("Linear", 0), ("Log 10", 1), ("Log 2", 2), ("Date/Time", "date")]),
            ("log_linear", "LogLin", bool(style.log_linear), bool),
            ("canonical_tick", "Canonic tick", style.manual_ticks[0] if style.manual_ticks else None, float),
            ("major_interval", "Tick increment", style.manual_ticks[1] if style.manual_ticks else None, float),
            ("manual_exponent", "Common power of ten", style.manual_ticks[2] if style.manual_ticks else None, int),
            ("manual_digits", "Digits after decimal point", style.manual_ticks[3] if style.manual_ticks else None, int),
            ("minor_count", "Number per major tick", style.manual_minor[0] if style.manual_minor else None, int),
            ("minor_emphasis", "Emphasize every", style.manual_minor[1] if style.manual_minor else None, int),
            ("tick_thousands", "Thousands separator", bool(style.tick_thousands), bool),
            ("zero_is_zero", "Zero is '0'", bool(style.zero_is_zero), bool),
            ("trim_trailing_zero", "No trailing zeros", bool(style.trim_trailing_zero), bool),
            ("trim_leading_zero", "No leading zero", bool(style.trim_leading_zero), bool),
            ("tick_prefix_exponent", "Tick unit prefix is exponent", bool(style.tick_prefix_exponent), bool),
            ("tick_unit", "No units in tick labels", bool(style.tick_unit), bool),
            ("tick_units_every", "Units in every tick label", bool(style.tick_units_every), bool),
            ("tick_count", "Approximate major tick count (auto subset)", style.tick_count, int),
            ("low_trip", "Switch to exponential below", style.low_trip, float),
            ("high_trip", "Switch to exponential above", style.high_trip, float),
            ("notation", "Exponential notation", style.notation, [("Automatic", None), ("Engineering", 0), ("Scientific", 1)]),
            ("prescale_exponent", "Exponent prescale", style.prescale_exponent, int),
            ("grid_from", "Draw from (%)", 100 * (style.grid_extent or (0, 1))[0], float),
            ("grid_to", "Draw to (%)", 100 * (style.grid_extent or (0, 1))[1], float),
            ("grid", "Grid lines", style.grid or 0, [("Off", 0), ("On", 1), ("Major Only", 2)]),
            ("grid_color", "Grid color", self._hex(style.grid_color) if style.grid_color is not None else "", str),
            ("grid_hair", "Grid thickness", style.grid_hair, [("Automatic", None), ("Normal", 0), ("Half", 1), ("Quarter", 2), ("Eighth", 3)]),
            ("zero_line", "Zero line style", style.zero_line or 0, [("Off", 0), ("Solid", 1), *((str(i - 1), i) for i in range(2, 19))]),
            ("zero_thickness", "Zero line thickness (pt)", style.zero_thickness, float),
            ("grid_style", "Grid style", style.grid_style or 0, [("Automatic", 0), ("Dotted / dashed", 1), ("All dotted", 2), ("Solid / dotted", 3), ("Solid / tiny dotted", 4), ("All solid", 5)]),
            ("tick_separation", "Minimum log minor separation (px)", style.tick_separation, float),
            ("tick_zap_text", "Hide tick labels at values (comma-separated)", ",".join(map(str, style.tick_zap or ())), str),
            ("minor_enabled", "Show minor ticks", style.minor_enabled is not False, bool),
            ("tick", "Tick direction", style.tick or 0, [("Outside", 0), ("Cross", 1), ("Inside", 2), ("None", 3)]),
            ("major_length", "Major tick length (pt)", style.major_length, float),
            ("minor_length", "Minor tick length (pt)", style.minor_length, float),
            ("medium_length", "Emphasized minor tick length (pt)", style.medium_length, float),
            ("medium_thickness", "Emphasized minor tick width (pt)", style.medium_thickness, float),
            ("tick_rotation", "Tick label rotation (deg)", style.tick_rotation, float),
            ("no_label", "Labels", style.no_label or 0, [("On", 0), ("Axis Only", 1), ("Off", 2)]),
            ("major_thickness", "Major tick width (pt)", style.major_thickness, float),
            ("minor_thickness", "Minor tick width (pt)", style.minor_thickness, float),
            ("subminor_length", "Log subminor tick length (pt)", style.subminor_length, float),
            ("subminor_thickness", "Log subminor tick width (pt)", style.subminor_thickness, float),
            ("standoff", "Axis stand-off", bool(style.standoff), bool),
            ("axis_offset", "Axis offset (character widths)", style.axis_offset, float),
            *(([("free_position_text", "Free position (points or value,axis)", ",".join(map(str, axis.free_position))
                 if isinstance(axis.free_position, tuple) else axis.free_position, str)])
              if identifier not in {"left", "right", "bottom", "top"} else []),
            ("axis_from", "Draw axis from (%)", 100 * (axis.enable or (0, 1))[0], float),
            ("axis_to", "Draw axis to (%)", 100 * (axis.enable or (0, 1))[1], float),
            ("axis_on_top", "Draw on top of traces", bool(style.axis_on_top), bool),
            ("category_gap_pct", "Category gap (%)", None if style.category_gap is None else style.category_gap * 100, float),
            ("bar_gap_pct", "Bar gap (%)", None if style.bar_gap is None else style.bar_gap * 100, float),
            ("font_style", "Font style", style.font_style or 0,
             [(label, (value & 7) | ((value & 8) << 1)) for value, label in enumerate(("Plain", "Bold", "Italic", "Bold + italic",
              "Underline", "Bold + underline", "Italic + underline", "Bold + italic + underline",
              "Strikethrough", "Bold + strikethrough", "Italic + strikethrough",
              "Bold + italic + strikethrough", "Underline + strikethrough", "Bold + underline + strikethrough",
              "Italic + underline + strikethrough", "Bold + italic + underline + strikethrough"))]),
            ("label_line_spacing", "Label extra line spacing (pt)", style.label_line_spacing, float),
            ("thickness", "Axis width (pt)", style.thickness, float),
            ("axis_color", "Axis line color (#RRGGBB)", self._hex(style.axis_color) if style.axis_color is not None else "", str),
            ("label_color", "Axis label color (#RRGGBB)", self._hex(style.label_color) if style.label_color is not None else "", str),
            ("major_tick_color", "Major tick color (blank inherits)", self._hex(style.major_tick_color) if style.major_tick_color is not None else "", str),
            ("minor_tick_color", "Minor tick color (blank inherits)", self._hex(style.minor_tick_color) if style.minor_tick_color is not None else "", str),
            ("tick_label_color", "Tick label color (#RRGGBB)", self._hex(style.tick_label_color) if style.tick_label_color is not None else "", str),
            ("tick_enable_min", "Tick / label lower bound (-inf = unbounded)", (style.tick_enable or (-math.inf, math.inf))[0], float),
            ("tick_enable_max", "Tick / label upper bound (inf = unbounded)", (style.tick_enable or (-math.inf, math.inf))[1], float),
            ("mirror", "Mirror / frame", style.mirror or 0, [("None", 0), ("Ticks", 1), ("Frame", 2), ("Ticks + labels", 3)]),
            ("label", "Label (Igor formatting allowed)", axis.label_raw, str),
            ("font_family", "Label / tick font", style.font_family, str),
            ("font_size", "Label / tick size (pt; 0 = graph default)", axis.style.font_size, float),
            ("label_rotation", "Label rotation offset (deg)", style.label_rotation, float),
            ("tick_label_offset", "Tick label offset (pt)", style.tick_label_offset, float),
            ("label_margin", "Axis label margin (pt)", style.label_margin, float),
            ("offset_points", "Label perpendicular offset (pt)", position.get("offset_points"), float),
            ("lateral", "Label lateral position (0–1)", position.get("lateral"), float),
            ("label_position_mode", "Native label coordinate mode", style.label_position_mode or 0, [("Compatibility", 0), ("Window absolute", 1), ("Window font-scaled", 2), ("Axis absolute", 3), ("Axis font-scaled", 4)]),
            ("label_position", "Native perpendicular position (pt)", axis.style.label_position, float),
            ("label_lateral_position", "Native lateral offset (pt; vertical positive down)", axis.style.label_lateral_position, float),
        ]

    def _trace_fields(self, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        trace = next(t for t in graph.traces if t.name == identifier)
        settings = self.graph_layout().get("view", {}).get("traces", {}).get(identifier, {})
        channel_fields = [
            ("z_color_config", "Point color\nwave,min,max,table\n[,reverse[,colorWave]]", ",".join("*" if v is None else str(v) for v in trace.z_color).rstrip(",") if trace.z_color else "", str),
            ("log_z_color", "Logarithmic point colors", trace.log_z_color, bool),
            ("color_scale", "Show point color scale", trace.color_scale, bool),
            ("z_size_config", "Point size\nwave,min,max\nsizeMin,sizeMax[,axis]", ",".join("*" if v is None else str(v) for v in trace.z_size).rstrip(",") if trace.z_size else "", str),
            ("z_marker_config", "Point marker wave", trace.z_marker or "", str),
            ("z_pattern_config", "Pattern number wave", trace.z_pattern or "", str),
        ]
        box_fields = [] if trace.box is None else [
            ("box_notched", "Notched median confidence interval", trace.box.notched, bool),
            ("box_quartile_method", "Quartiles", trace.box.quartile_method, [("Tukey", 0), ("Minitab", 1), ("Moore and McCabe", 2), ("Mendenhall and Sincich", 3)]),
            ("box_whisker_config", "Whisker method[,parameters]", ",".join(map(str, trace.box.whisker_method)), str),
            ("box_outlier_config", "Outlier method[,parameters]", ",".join(map(str, trace.box.outlier_method)), str),
            ("box_show_data", "Show raw points", trace.box.show_data, [(n, n) for n in ["All", "None", "Outliers", "FarOutliers"]]),
            ("box_show_mean", "Show mean", trace.box.show_mean, bool),
            ("box_show_fences", "Show inner/outer fences", trace.box.show_fences, bool),
            ("box_jitter", "Maximum jitter (fraction of box width)", trace.box.jitter, float),
        ]
        violin_fields = [] if trace.violin is None else [
            ("violin_bandwidth", "KDE bandwidth (0=automatic)", trace.violin.bandwidth, float),
            ("violin_bandwidth_method", "Bandwidth method", trace.violin.bandwidth_method, [("Silverman", 0), ("Scott", 1), ("Bowman/Azzalini", 2)]),
            ("violin_kernel", "KDE kernel", trace.violin.kernel, [("Epanechnikov", 1), ("Bi-weight", 2), ("Tri-weight", 3), ("Triangular", 4), ("Gaussian", 5), ("Rectangular", 6)]),
            ("violin_extension", "KDE extension (bandwidths)", trace.violin.extension, float),
            ("violin_max_density", "Shared maximum density (0=auto)", trace.violin.max_density, float),
            ("violin_side", "Violin side", trace.violin.side, [("Both", 0), ("Left", 1), ("Right", 2)]),
            ("violin_show_data", "Show raw data", trace.violin.show_data, bool),
            ("violin_show_mean", "Show mean", trace.violin.show_mean, bool),
            ("violin_show_median", "Show median", trace.violin.show_median, bool),
            ("violin_jitter", "Jitter", trace.violin.jitter, float),
        ]
        return [("visible", "Visible", settings.get("visible", True), bool),
                ("axis", "Y axis", trace.axis, [(name,name) for name in dict.fromkeys(["left","right",*(a.name for a in graph.axes if (a.side or a.name) not in {"bottom", "top"})])]),
                ("x_axis", "X axis", trace.x_axis, [(name,name) for name in dict.fromkeys(["bottom","top",*(a.name for a in graph.axes if (a.side or a.name) in {"bottom", "top"})])]),
                ("color", "Color (#RRGGBB)", settings.get("color", self._hex(trace.color_igor)), str),
                ("line_width", "Line width (pt)", trace.line_width, float),
                ("x_offset", "Offset: X", trace.offset[0], float),
                ("y_offset", "Offset: Y", trace.offset[1], float),
                ("x_multiplier", "Offset: X Multiplier (0 = unchanged)", trace.multiplier[0], float),
                ("y_multiplier", "Offset: Y Multiplier (0 = unchanged)", trace.multiplier[1], float),
                ("point_range_text", "Display points first,last (blank=all)", ",".join(map(str, trace.point_range)) if trace.point_range else "", str),
                ("error_enabled", "Error bars", bool(trace.error_low or trace.error_high or trace.x_error_low or trace.x_error_high or trace.x_error_formula or trace.y_error_formula), bool),
                ("error_width", "Error bar width (pt)", trace.error_width, float),
                ("error_cap", "Error bar cap size (pt)", trace.error_cap, float),
                ("error_cap_thickness", "Error bar cap width (pt)", trace.error_cap_thickness, float),
                ("error_clip", "Clip error bars", trace.error_clip, bool),
                ("line_style", "Line style", trace.line_style, visual_choices("line")),
                ("marker", "Marker", trace.marker or 0, visual_choices("marker")),
                ("mode", "Trace mode", trace.mode or 0, [("Lines", 0), ("Dots", 2), ("Markers", 3), ("Lines + markers", 4), ("Histogram bars", 5), ("Steps", 6)]),
                ("marker_size", "Marker size (Igor diameter, pt)", trace.marker_size, float),
                ("marker_fill", "Marker fill (#RRGGBB / none)", settings.get("marker_fill", ""), str),
                ("marker_edge", "Marker edge (#RRGGBB)", settings.get("marker_edge", ""), str),
                ("marker_thickness", "Marker edge width (pt)", trace.marker_thickness, float),
                *channel_fields, *(box_fields if trace.box else violin_fields)]

    def _trace_options_dialog(self, identifier, title):
        from materials_data_studio.ui.localization import translate_tree

        graph = self.graph()
        if graph is None or self.editor is None:
            return None
        trace = next(item for item in graph.traces if item.name == identifier)
        source = self.editor.document.render_source()
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        form = QFormLayout(dialog)
        def wave_select(caption, current=None, dimensions=(1,)):
            combo = QComboBox()
            combo.addItem("None", "")
            current_wave = source.wave(current) if current else None
            for wave in source.waves:
                if len(wave.shape) in dimensions and np.dtype(wave.dtype).kind in "biuf":
                    combo.addItem(wave.igor_path, wave.igor_path)
            if current_wave is not None:
                combo.setCurrentIndex(max(0, combo.findData(current_wave.igor_path)))
            form.addRow(caption, combo)
            return combo
        def field(caption, value):
            control = QLineEdit("" if value is None else str(value))
            form.addRow(caption, control)
            return control
        def checkbox(caption, checked):
            control = QCheckBox(caption)
            control.setChecked(checked)
            form.addRow(control)
            return control
        def accept_options():
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            form.addRow(buttons)
            translate_tree(dialog)
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            dialog.deleteLater()
            return accepted
        return source, trace, wave_select, field, checkbox, accept_options

    @staticmethod
    def _error_formula_text(formula):
        if not formula:
            return ""
        method, value = formula
        return method if method == "sqrt" else f"{method}={value:g}"

    def edit_error_options(self, identifier):
        options = self._trace_options_dialog(identifier, "Error Bars")
        if options is None:
            return
        source, trace, wave_select, field, checkbox, accept_options = options
        x_low = trace.x_error_low or (trace.error_low if trace.error_axis == "X" else None)
        x_high = trace.x_error_high or (trace.error_high if trace.error_axis == "X" else None)
        controls = {
            "x_error_low": wave_select("X negative wave", x_low),
            "x_error_high": wave_select("X positive wave", x_high),
            "error_low": wave_select("Y negative wave", trace.error_low if trace.error_axis == "Y" else None),
            "error_high": wave_select("Y positive wave", trace.error_high if trace.error_axis == "Y" else None),
        }
        shading = checkbox("Use shading instead of bars", trace.error_display == "shade")
        boxes = checkbox("XY Error Box", trace.error_display == "box")
        fill = field("Error fill (#RRGGBB / blank)", self._hex((trace.error_fill[0], trace.error_fill[1], trace.error_fill[2])) if trace.error_fill else "")
        x_formula = field("X formula (const=, pct=, sqrt)", self._error_formula_text(trace.x_error_formula))
        y_formula = field("Y formula (const=, pct=, sqrt)", self._error_formula_text(trace.y_error_formula))
        width = field("Error bar width (pt)", trace.error_width)
        x_cap = field("X cap size (pt)", trace.error_cap if trace.x_error_cap is None else trace.x_error_cap)
        y_cap = field("Y cap size (pt)", trace.error_cap if trace.y_error_cap is None else trace.y_error_cap)
        thickness = field("Error bar cap width (pt)", trace.error_cap_thickness)
        color = field("Error bar color (#RRGGBB)", self._hex(trace.error_color) if trace.error_color else "")
        clip = checkbox("Clip error bars", trace.error_clip)
        if not accept_options():
            return
        try:
            changes = {key: control.currentData() or None for key, control in controls.items()}
            for low_key, high_key in (("x_error_low", "x_error_high"), ("error_low", "error_high")):
                if bool(changes[low_key]) != bool(changes[high_key]):
                    raise ValueError("Select both error waves, or leave both blank")
            for ref in changes.values():
                error_wave = source.wave(ref) if ref else None
                if error_wave is not None and np.any(np.asarray(error_wave.data, dtype=float) < 0):
                    raise ValueError("Error amplitudes must be nonnegative")
            from materials_data_studio.tools.command_language import Operation, parse
            from materials_data_studio.tools.igor_errors import error_sources

            for direction, control in (("X", x_formula), ("Y", y_formula)):
                formula = control.text().strip()
                formula_key = direction.lower() + "_error_formula"
                changes[formula_key] = None
                if formula:
                    operation = parse(f"ErrorBars trace {direction},{formula}")
                    if len(operation) != 1 or not isinstance(operation[0], Operation):
                        raise ValueError("Enter one error formula")
                    source_changes = error_sources(direction, operation[0].arguments[2:], lambda _path: None)
                    if source_changes[formula_key] is None:
                        raise ValueError("Select wave-based errors in the wave fields")
                    changes[formula_key] = source_changes[formula_key]
                    prefix = "x_error" if direction == "X" else "error"
                    changes[prefix + "_low"] = changes[prefix + "_high"] = None
            rgb = qt_color(color.text()) if color.text() else None
            if rgb is not None and not rgb.isValid():
                raise ValueError("Enter an RGB color or leave the field blank")
            if shading.isChecked() and boxes.isChecked():
                raise ValueError("Select either shading or boxes")
            display = "shade" if shading.isChecked() else "box" if boxes.isChecked() else "bars"
            if display == "shade" and not (changes["error_low"] or changes["y_error_formula"]):
                raise ValueError("Error shading requires a Y error source")
            if display == "box" and not ((changes["error_low"] or changes["y_error_formula"])
                                         and (changes["x_error_low"] or changes["x_error_formula"])):
                raise ValueError("Error boxes require both X and Y error sources")
            fill_rgb = qt_color(fill.text()) if fill.text() else None
            if fill_rgb is not None and not fill_rgb.isValid():
                raise ValueError("Enter an RGB fill color or leave the field blank")
            self.apply_properties("trace", identifier, dict(
                changes, error_axis="Y", error_display=display,
                error_fill=None if fill_rgb is None else igor_color(fill.text()),
                error_width=float(width.text()), x_error_cap=float(x_cap.text()),
                y_error_cap=float(y_cap.text()),
                error_cap_thickness=float(thickness.text()), error_clip=clip.isChecked(),
                error_color=None if rgb is None else igor_color(color.text()),
            ))
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Invalid Graph Property", str(exc))

    def edit_z_options(self, identifier):
        options = self._trace_options_dialog(identifier, "Set as f(z)")
        if options is None:
            return
        _source, trace, wave_select, field, checkbox, accept_options = options
        color = trace.z_color or ("", None, None, "Grays", 0, "")
        size = trace.z_size or ("", None, None, 1, 10, "")
        color_wave = wave_select("Color as f(z)", color[0], (1, 2))
        first = field("First color at z (blank = auto)", color[1])
        last = field("Last color at z (blank = auto)", color[2])
        palette = field("Color table or mode", color[3])
        rgb = wave_select("RGB table wave", color[5], (2,))
        reverse = checkbox("Reverse color table", bool(color[4]))
        log = checkbox("Logarithmic point colors", trace.log_z_color)
        before_color = field("Before first color (blank / transparent / #RRGGBB)",
                             self._hex(trace.z_color_min) if isinstance(trace.z_color_min, tuple) else trace.z_color_min)
        after_color = field("After last color (blank / transparent / #RRGGBB)",
                            self._hex(trace.z_color_max) if isinstance(trace.z_color_max, tuple) else trace.z_color_max)
        size_wave = wave_select("Marker size as f(z)", size[0])
        minimum = field("Size zMin (blank = auto)", size[1])
        maximum = field("Size zMax (blank = auto)", size[2])
        small = field("zMin marker size", size[3])
        large = field("zMax marker size", size[4])
        axis = field("Marker size in axis units", size[5])
        marker = wave_select("Marker number as f(z)", trace.z_marker)
        pattern = wave_select("Pattern number as f(z)", trace.z_pattern)
        if not accept_options():
            return
        try:
            from materials_data_studio.tools.command_recording import name

            def config(wave, *fields):
                return ",".join([name(wave.currentData()), *fields]) if wave.currentData() else ""
            def outside(value):
                value = value.strip()
                if value in {"", "transparent"}:
                    return value or None
                rgb_color = QColor(value)
                if not rgb_color.isValid() or rgb_color.alpha() != 255:
                    raise ValueError("Enter an RGB color or transparent")
                return tuple(channel * 257 for channel in (rgb_color.red(), rgb_color.green(), rgb_color.blue()))
            table = name(rgb.currentData()) if rgb.currentData() else ""
            self.apply_properties("trace", identifier, {
                "z_color_config": config(color_wave, first.text() or "*", last.text() or "*", palette.text(),
                                         str(int(reverse.isChecked())), *([table] if table else [])),
                "z_size_config": config(size_wave, minimum.text() or "*", maximum.text() or "*",
                                        small.text(), large.text(), *([axis.text()] if axis.text() else [])),
                "z_marker_config": name(marker.currentData()) if marker.currentData() else "", "log_z_color": log.isChecked(),
                "z_pattern_config": name(pattern.currentData()) if pattern.currentData() else "",
                "z_color_min": outside(before_color.text()), "z_color_max": outside(after_color.text()),
                "color_scale": bool(trace.color_scale and color_wave.currentData() and palette.text().casefold() != "directrgb"),
            })
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Invalid Graph Property", str(exc))

    @staticmethod
    def _hex(color: tuple[int, ...] | None) -> str:
        return "#" + "".join(f"{round(value / 257):02x}" for value in color) if color else "#000000"

    def _annotation_fields(self, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        annotation = next((a for a in graph.annotations if a.name == identifier), None)
        style = annotation.style if annotation else graph.legend_style
        x, y, _ = _annotation_anchor(style)
        settings = self.graph_layout().get("annotations", {}).get(identifier, {})
        return [("raw", "Text / legend (\\s(trace) symbol)", annotation.raw if annotation else graph.legend_raw, str),
                ("visible", "Visible", settings.get("visible", True), bool),
                ("x", "Position X (axes fraction)", x, float), ("y", "Position Y (axes fraction)", y, float),
                ("font", "Font", settings.get("font", ""), str),
                ("font_size", "Font size (pt)", style.font_size, float),
                ("color", "Text color (#RRGGBB)", self._hex(style.color), str),
                ("rotation", "Rotation (deg)", settings.get("rotation", 0), float),
                ("frame", "Border", style.frame != 0, bool),
                ("transparent", "Transparent background", style.transparent, bool)]

    def _image_fields(self, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        image = next(i for i in graph.images if i.wave == identifier)
        values = image.color_range or (None, None)
        tables = sorted({*COLORMAPS, "viridis", "plasma", "magma", "inferno", "cividis", "gray", image.color_table})
        return [("color_table", "Colormap", image.color_table, [(t, t) for t in tables]),
                ("minimum", "Color minimum", values[0], float), ("maximum", "Color maximum", values[1], float),
                ("log_color", "Log normalization", image.log_color, bool),
                ("reverse", "Reverse colormap", image.reverse, bool),
                ("interpolation", "Bilinear interpolation", image.interpolation, bool),
                ("hidden", "Hide image", image.hidden, bool),
                ("colorbar_visible", "Show ColorScale", image.colorbar_visible, bool)]

    def _colorbar_fields(self, identifier: str) -> list[Any]:
        graph = self.graph()
        assert graph is not None
        image = next(i for i in graph.images if i.wave == identifier)
        style = image.colorbar_style
        settings = self.graph_layout().get("colorbars", {}).get(identifier, {})
        position = settings.get("position", (None, None))
        return [("colorbar_visible", "Visible", image.colorbar_visible, bool),
                ("colorbar_label_raw", "Label", image.colorbar_label_raw, str),
                ("x", "Position X (axes fraction)", position[0], float),
                ("y", "Position Y (axes fraction)", position[1], float),
                ("width", "Bar width (pt)", style.width, float),
                ("height", "Bar height (pt; 0 = relative)", style.height, float),
                ("height_percent", "Relative height (%)", style.height_percent, float),
                ("vertical", "Vertical", style.vertical, bool),
                ("font", "Font", settings.get("font", "Arial"), str),
                ("font_size", "Tick font size (pt)", style.font_size, float),
                ("label_size", "Label font size (pt)", settings.get("label_size", 14), float)]

    def apply_properties(self, kind: str, identifier: str | tuple[str, ...], changes: dict[str, Any]) -> None:
        """Apply edited fields atomically to the selected objects in one Undo step."""
        graph = self.graph()
        if not self.editor or graph is None or not changes:
            return
        identifiers = (identifier,) if isinstance(identifier, str) else identifier
        self._property_target = kind, identifiers[0]
        layout = self.graph_layout()
        for name in identifiers:
            graph, layout = self._updated_properties(kind, name, changes, graph, layout)
        self._applying_properties = set(changes)
        try:
            self.editor.edit_graph(graph, f"Edit {kind}: {', '.join(identifiers)}", layout)
        finally:
            self._applying_properties = set()

    def _updated_properties(self, kind, identifier, changes, graph, layout):
        assert self.editor is not None
        changes = dict(changes)
        for key, value in changes.items():
            if isinstance(value, float) and not math.isfinite(value) and key not in {"tick_enable_min", "tick_enable_max"}:
                raise ValueError(f"{key}: enter a finite number")
            if key == "font_size" and value is not None and value < 0:
                raise ValueError("Font size cannot be negative")
            if key == "font_size" and kind in {"geometry", "axis", "label"} and value is not None and value != 0 and not 3 <= value <= 99:
                raise ValueError("Font size must be 0 (inherited/auto) or 3..99 pt")
            if key in {"label_size", "width_points", "height_points", "width_aspect", "height_aspect", "width", "major_interval"} and value is not None and value <= 0:
                raise ValueError(f"{key}: enter a positive number")
            if key in {"error_width", "error_cap", "x_error_cap", "y_error_cap", "error_cap_thickness", "marker_size", "line_width", "marker_thickness", "minor_count", "height", "thickness", "major_length", "minor_length", "major_thickness", "minor_thickness", "medium_thickness", "medium_length", "subminor_length", "subminor_thickness", "tick_count", "tick_separation"} and value is not None and value < 0:
                raise ValueError(f"{key}: cannot be negative")
            if key in {"color", "marker_fill", "marker_edge"} and value:
                from matplotlib.colors import is_color_like
                if not is_color_like(value):
                    raise ValueError(f"{key}: invalid color")
        if kind in {"axis", "label"}:
            axis = next((a for a in graph.axes if a.name == identifier), PxpAxis(identifier))
            style = axis.style
            if "log" in changes:
                mode = changes.pop("log")
                changes.update(log=0 if mode == "date" else mode,
                               date_info=(style.date_info or (0, 1, 0)) if mode == "date" else None)
            for field in ("category_gap", "bar_gap"):
                key = field + "_pct"
                if key in changes:
                    value = changes.pop(key)
                    if value is not None and not 0 <= value <= 100:
                        raise ValueError("Enter a gap between 0 and 100 percent")
                    changes[field] = None if value is None else value / 100
            tick_mode = changes.pop("tick_mode", None)
            locations = changes.pop("tick_locations", None)
            labels = changes.pop("tick_labels", None)
            if tick_mode in {"auto", "manual"}:
                style = replace(style, user_ticks=None)
                style = replace(style, manual_ticks=None, manual_minor=None) if tick_mode == "auto" else replace(style, manual_ticks=style.manual_ticks or (0., 1., 0, 0))
            elif tick_mode == "waves" or locations is not None or labels is not None:
                locations = locations if locations is not None else (style.user_ticks or ("", ""))[0]
                labels = labels if labels is not None else (style.user_ticks or ("", ""))[1]
                document = self.editor.document.render_source()
                numeric, text = document.wave(locations), document.wave(labels)
                if numeric is None or numeric.data.ndim != 1 or numeric.data.dtype.kind not in "iuf" or not np.isfinite(numeric.data).all():
                    raise ValueError("Select a finite one-dimensional numeric locations wave")
                if text is None or text.data.dtype.kind not in "US" or text.data.ndim not in {1, 2} or len(text.data) != len(numeric.data):
                    raise ValueError("Select a text labels wave with the same number of rows as locations")
                style = replace(style, user_ticks=(numeric.igor_path, text.igor_path), manual_ticks=None)
            for key in ("axis_color", "label_color", "major_tick_color", "minor_tick_color", "tick_label_color", "grid_color"):
                if key not in changes:
                    continue
                value = changes[key]
                if value is None or value == "":
                    changes[key] = None
                elif isinstance(value, (tuple, list)) and len(value) in {3, 4} and all(
                    isinstance(channel, int) and not isinstance(channel, bool) and 0 <= channel <= 65535 for channel in value
                ):
                    changes[key] = tuple(value)
                else:
                    changes[key] = igor_color(str(value))
            if {"tick_enable_min", "tick_enable_max"}.intersection(changes):
                previous = _style(graph, identifier).tick_enable or (-math.inf, math.inf)
                lo = changes.pop("tick_enable_min", previous[0])
                hi = changes.pop("tick_enable_max", previous[1])
                lo, hi = (-math.inf if lo is None else float(lo)), (math.inf if hi is None else float(hi))
                if math.isnan(lo) or math.isnan(hi) or lo > hi:
                    raise ValueError("Tick / label bounds must be ordered numbers; -inf and inf are allowed, NaN is not")
                changes["tick_enable"] = (lo, hi)
            if "tick_zap_text" in changes:
                text = changes.pop("tick_zap_text")
                values = tuple(float(v.strip()) for v in str(text).split(",") if v.strip())
                if len(values) > 3 or not all(math.isfinite(v) for v in values):
                    raise ValueError("TickZap accepts at most three finite values")
                changes["tick_zap"] = values
            if "grid_from" in changes or "grid_to" in changes:
                lo, hi = style.grid_extent or (0, 1)
                start = changes.pop("grid_from", lo * 100)
                end = changes.pop("grid_to", hi * 100)
                start = 0 if start is None else start
                end = 100 if end is None else end
                if not 0 <= start <= end <= 100:
                    raise ValueError("Grid bounds must be ordered percentages between 0 and 100")
                changes["grid_extent"] = (start / 100, end / 100)
            for key, lower, upper in (("low_trip", 1e-38, 1), ("high_trip", 1, 1e38),
                                      ("zero_thickness", 0, 5), ("prescale_exponent", -100, 100)):
                value = changes.get(key)
                if value is not None and not lower <= value <= upper:
                    raise ValueError(f"{key} must be between {lower:g} and {upper:g}")
            limits = axis.limits
            if changes.get("log") and limits is not None and min(limits) <= 0 and not {"minimum", "maximum"}.intersection(changes):
                raise ValueError("Logarithmic limits must be positive; change the range first")
            if "minimum" in changes or "maximum" in changes:
                lo = changes.pop("minimum", limits[0] if limits else None)
                hi = changes.pop("maximum", limits[1] if limits else None)
                if (lo is None) != (hi is None) or (lo is not None and (lo == hi or ((changes.get("log", _style(graph, identifier).log) or 0) and min(lo, hi) <= 0))):
                    raise ValueError("Enter two different range endpoints; logarithmic limits must be positive")
                limits = (lo, hi) if lo is not None else None
            if {"canonical_tick", "major_interval", "manual_exponent", "manual_digits"}.intersection(changes):
                requested = set(changes)
                old_canon, old_step, old_exponent, old_digits = style.manual_ticks or (0., 1., 0, 0)
                canon = changes.pop("canonical_tick", old_canon)
                step = changes.pop("major_interval", old_step)
                exponent = changes.pop("manual_exponent", old_exponent)
                digits = changes.pop("manual_digits", old_digits)
                if step and exponent == 0 and "major_interval" in requested and "manual_digits" not in requested:
                    digits = min(15, max(old_digits, -int(Decimal(str(step)).normalize().as_tuple().exponent)))
                canon, step, exponent, digits = canon or 0., step or 1., exponent or 0, digits or 0
                if not -100 <= exponent <= 100 or not 0 <= digits <= 15:
                    raise ValueError("Tick exponent must be -100..100 and digits must be 0..15")
                if not math.isfinite(canon * 10.**exponent) or not 0 < step * 10.**exponent < math.inf:
                    raise ValueError("The scaled manual tick values must be finite")
                style = replace(style, manual_ticks=(canon, step, exponent, digits), tick_count=6 if graph.style.axis_defaults.tick_count == 0 else style.tick_count)
            if {"minor_count", "minor_emphasis"}.intersection(changes):
                old_count, old_emphasis = style.manual_minor or (4, 5)
                count = changes.pop("minor_count", old_count) or 0
                emphasis = changes.pop("minor_emphasis", old_emphasis) or 0
                if not 0 <= count <= 100 or not 0 <= emphasis <= 100:
                    raise ValueError("Minor tick count and emphasis must be 0..100")
                style = replace(style, manual_minor=(count, emphasis), minor_enabled=count > 0)
            for key in ("tick_unit", "tick_units_every"):
                if key in changes:
                    changes[key] = int(changes[key])
            position_changes = {key: changes.pop(key) for key in ("offset_points", "lateral") if key in changes}
            position: dict[str, Any] = {}
            if position_changes:
                position = self.current_label_position(identifier)
                position.update({key: value for key, value in position_changes.items() if value is not None})
            label = changes.pop("label", axis.label_raw)
            label = explicit_font(label, changes.get("font_size"), changes.get("font_family"))
            free = axis.free_position
            if "free_position_text" in changes:
                raw = str(changes.pop("free_position_text")).strip()
                location, sep, cross = raw.partition(",")
                if not location:
                    free = None
                else:
                    value = float(location)
                    cross = cross.strip()
                    axis_names = {a.name for a in graph.axes} | {"left", "right", "top", "bottom", "kwFraction"}
                    if not math.isfinite(value) or (sep and cross not in axis_names):
                        raise ValueError("Enter a finite free position and an existing crossing axis")
                    free = (value, cross) if sep else value
            enable = axis.enable
            if {"axis_from", "axis_to"}.intersection(changes):
                old_start, old_end = enable or (0., 1.)
                start = changes.pop("axis_from", old_start * 100)
                end = changes.pop("axis_to", old_end * 100)
                if start is None or end is None or not 0 <= start < end <= 100:
                    raise ValueError("Axis bounds must be ordered percentages between 0 and 100")
                enable = (start / 100, end / 100)
            style = replace(style, **changes)
            axis = replace(axis, limits=limits, label_raw=label, style=style, enable=enable, free_position=free)
            graph = replace(graph, axes=tuple(axis if a.name == identifier else a for a in graph.axes) if any(a.name == identifier for a in graph.axes) else (*graph.axes, axis))
            if position_changes:
                graph = self.store_label_position(graph, layout, identifier, position)
            graph = self.reserve_label_margin(graph, layout, identifier)
        elif kind == "trace":
            from materials_data_studio.tools.igor_box import modify_box
            from materials_data_studio.tools.igor_trace_channels import apply_channel
            from materials_data_studio.tools.igor_violin import modify_violin
            traces = list(graph.traces)
            if changes.pop("error_enabled", None) is False:
                changes.update(error_low=None, error_high=None, x_error_low=None, x_error_high=None,
                               x_error_formula=None, y_error_formula=None)
            for key, option in [("z_color_config", "zcolor"), ("z_size_config", "zmrksize"), ("z_marker_config", "zmrknum"), ("z_pattern_config", "zpatnum")]:
                if key in changes:
                    value = str(changes.pop(key)).strip()
                    from materials_data_studio.tools.command_services import DocumentServices
                    service = DocumentServices(self.editor.document)
                    apply_channel(traces, identifier, option, "{" + value + "}" if value else "0", lambda ref, svc=service: svc.wave(ref).igor_path)
            for key, option in [("box_notched", "notched"), ("box_quartile_method", "quartileMethod"), ("box_whisker_config", "whiskerMethod"), ("box_outlier_config", "outlierMethod"), ("box_show_data", "showData"), ("box_show_mean", "showMean"), ("box_show_fences", "showFences"), ("box_jitter", "jitter")]:
                if key in changes:
                    value = changes.pop(key)
                    if isinstance(value, bool):
                        value = int(value)
                    if "config" in key:
                        value = "{" + str(value) + "}"
                    modify_box(traces, f"trace={identifier},{option}={value}")
            for key, option in [("bandwidth", "bandwidth"), ("bandwidth_method", "bandwidthMethod"), ("kernel", "kernel"), ("extension", "curveExtension"), ("max_density", "maxDensity"), ("side", "plotSide"), ("show_data", "showData"), ("show_mean", "showMean"), ("show_median", "showMedian"), ("jitter", "jitter")]:
                if "violin_" + key in changes:
                    value = changes.pop("violin_" + key)
                    modify_violin(traces, f"trace={identifier},{option}={int(value) if isinstance(value, bool) else value}")
            graph = replace(graph, traces=tuple(traces))
            trace = next(item for item in graph.traces if item.name == identifier)
            for key, names in (("offset", ("x_offset", "y_offset")), ("multiplier", ("x_multiplier", "y_multiplier"))):
                if any(name in changes for name in names):
                    old = getattr(trace, key)
                    values = tuple(float(changes.pop(name, old[index])) for index, name in enumerate(names))
                    if not np.isfinite(values).all():
                        raise ValueError("Trace offsets and multipliers must be finite")
                    changes[key] = values
            if "axis" in changes or "x_axis" in changes:
                from materials_data_studio.tools.command_services import assign_trace_axes
                graph = assign_trace_axes(graph,identifier,axis=changes.pop("axis",None),x_axis=changes.pop("x_axis",None))
            if "point_range_text" in changes:
                text = str(changes.pop("point_range_text")).strip()
                values = tuple(int(v.strip()) for v in text.split(",")) if text else None
                source_wave = self.editor.document.render_source().wave(next(t.y_wave for t in graph.traces if t.name == identifier))
                if values is not None and (len(values) != 2 or source_wave is None or not 0 <= values[0] <= values[1] < source_wave.shape[0]):
                    raise ValueError("Point range requires first,last inside the Y wave")
                changes["point_range"] = values
            view = layout.setdefault("view", {}).setdefault("traces", {}).setdefault(identifier, {})
            for key in ("visible", "color", "marker_fill", "marker_edge"):
                if key in changes:
                    value = changes.pop(key)
                    if value == "":
                        view.pop(key, None)
                    else:
                        view[key] = value
            graph = replace(graph, traces=tuple(replace(t, **changes) if t.name == identifier else t for t in graph.traces))
        elif kind in {"image", "colorbar"}:
            image = next(i for i in graph.images if i.wave == identifier)
            if kind == "image":
                if "minimum" in changes or "maximum" in changes:
                    old = image.color_range or (None, None)
                    limits = changes.pop("minimum", old[0]), changes.pop("maximum", old[1])
                    if limits[0] is not None and limits[1] is not None and limits[0] >= limits[1]:
                        raise ValueError("Color minimum must be smaller than maximum")
                    changes["color_range"] = limits
                color_limits = changes.get("color_range", image.color_range)
                if changes.get("log_color", image.log_color) and color_limits and color_limits[0] is not None and color_limits[0] <= 0:
                    raise ValueError("Log color minimum must be positive")
                image = replace(image, **changes)
                if "color_table" in changes:
                    from materials_data_studio.tools.pxp_style import freeze_palette
                    image = freeze_palette(image)
            else:
                settings = layout.setdefault("colorbars", {}).setdefault(identifier, {})
                for key in ("font", "label_size"):
                    if key in changes:
                        settings[key] = changes.pop(key)
                bar_position = settings.get("position", self.current_colorbar_position(identifier))
                if "x" in changes or "y" in changes:
                    settings["position"] = [changes.pop("x", bar_position[0]), changes.pop("y", bar_position[1])]
                direct = {key: changes.pop(key) for key in ("colorbar_visible", "colorbar_label_raw") if key in changes}
                image = replace(image, **direct, colorbar_style=replace(image.colorbar_style, **changes))
            graph = replace(graph, images=tuple(image if i.wave == identifier else i for i in graph.images))
        elif kind == "annotation":
            annotation = next((a for a in graph.annotations if a.name == identifier), None)
            style = annotation.style if annotation else graph.legend_style
            raw = changes.pop("raw", annotation.raw if annotation else graph.legend_raw)
            settings = layout.setdefault("annotations", {}).setdefault(identifier, {})
            for key in ("visible", "font", "rotation"):
                if key in changes:
                    settings[key] = changes.pop(key)
            if annotation is None and "visible" in settings:
                layout.setdefault("view", {})["legend"] = settings["visible"]
            x, y, _ = _annotation_anchor(style)
            if "x" in changes or "y" in changes:
                x, y = changes.pop("x", x), changes.pop("y", y)
                # Keep the original alignment/anchor; store offsets explicitly.
                offset_x, offset_y = annotation_offsets(style, x, y)
                changes.update(x_percent=offset_x, y_percent=offset_y)
            if "color" in changes:
                changes["color"] = igor_color(changes["color"])
            raw = explicit_font(raw, changes.get("font_size"), settings.get("font") if "font" in settings else None)
            if "font_size" in changes:
                changes["inherit_graph_font"] = changes["font_size"] == 0
            if "padding" in changes:
                changes["padding_explicit"] = True
            style = replace(style, **changes)
            if annotation:
                updated = replace(annotation, raw=raw, style=style)
                graph = replace(graph, annotations=tuple(updated if a.name == identifier else a for a in graph.annotations))
            else:
                graph = replace(graph, legend_raw=raw, legend_style=style)
        elif kind == "geometry":
            if "dimension_unit" in changes:
                layout["dimension_unit"] = changes.pop("dimension_unit")
            unit = layout.get("dimension_unit", "pt")
            factor = {"pt": 1, "in": 72, "cm": 72 / 2.54}.get(unit, 1)
            for key, value in changes.items():
                if value is not None and (key in {"width_points", "height_points"} or key.startswith("margin_")):
                    changes[key] = value * factor
            if "font_size" in changes:
                changes["relative_font_size"] = None
            elif "relative_font_size" in changes:
                changes["font_size"] = None
            relative_size = changes.get("relative_font_size")
            if relative_size is not None and not 0 <= relative_size <= 100:
                raise ValueError("Relative font size must be 0..100%")
            if "font_multiplier" in changes and not 25 <= changes["font_multiplier"] <= 400:
                raise ValueError("Font multiplier must be 25..400%")
            if changes.get("width_aspect") is not None:
                changes["height_aspect"] = None
            elif changes.get("height_aspect") is not None:
                changes["width_aspect"] = None
            margins = dict(graph.style.margins)
            for key in list(changes):
                if key.startswith("margin_"):
                    value = changes.pop(key)
                    if value is None:
                        margins.pop(key[7:], None)
                    else:
                        margins[key[7:]] = value
            graph = replace(graph, style=replace(graph.style, margins=tuple(margins.items()), **changes))
        if kind == "trace":
            from materials_data_studio.tools.command_services import replace_graph_state
            from materials_data_studio.tools.graph_waves import validate_references
            validate_references(self.editor.document, replace_graph_state(self.editor.document, graph))
        return graph, layout

    def set_mode(self, mode: str) -> None:
        if self._bezier_drag:
            self._bezier_drag = None
            graph = self.graph()
            if graph is not None:
                self._draw_graph(graph)
        if self._insert_drag and mode != self.mode:
            self._insert_drag = None
            self.drag_paint_timer.stop()
            self.canvas.draw_idle()
        if self.navigation.mode:
            (self.navigation.pan if str(self.navigation.mode) == "pan/zoom" else self.navigation.zoom)()
        self.mode = mode
        for name, action in self.drawing_actions.items():
            action.setChecked(name == mode)
        for name, action in self.mode_actions.items():
            action.setChecked(name == mode)
        if mode == "Pan":
            self.navigation.pan()
        elif mode == "Zoom":
            self.navigation.zoom()
        self.drawing_selection_overlay.update()

    def select_target(self, kind: str, identifier: str) -> None:
        self._selected_object = kind, identifier
        self.drawing_selected = int(identifier) if kind == "drawing" else None
        self.drawing_selection_overlay.update()
        if kind != "drawing":
            self.drawing_selected = None
        kind = "axis" if kind in {"axis", "label"} else "annotation" if kind == "legend" else kind
        self._property_target = kind, identifier
        record = self.property_widgets.get(kind)
        if record:
            selector = record["selector"]
            if isinstance(selector, AxisSelector):
                selector.select_axes((identifier,))
            else:
                selector.setCurrentText(identifier)
            self.properties.setCurrentWidget(record["page"])
            self._describe_property_target()

    def pointer_press(self, event: Any) -> None:
        if not self.editor or self.graph() is None:
            return
        self.canvas.setFocus()
        if event.button == 3:
            if self._insert_drag and self._insert_drag["mode"] == "Polygon":
                from materials_data_studio.tools.graph_insertion import finish
                finish(self)
                return
            if self._drag:
                self.pointer_release(event)
            self.context_menu = graph_context_menu(self, event)
            self.context_menu.popup(QCursor.pos())
            return
        if event.button != 1:
            return
        self.clear_region()
        if self.mode in KINDS:
            if self.mode == "Bezier" and not self._insert_drag:
                from materials_data_studio.tools.graph_handles import begin_edit
                if begin_edit(self, event):
                    return
            if event.inaxes and not str(event.inaxes.get_gid() or "").startswith("colorbar:"):
                transform = drawing_transform(event.inaxes, self.drawing_defaults)
                point = transform.inverted().transform((event.x, event.y))
                if self.drawing_snap and not modifier(event, "alt") and self.drawing_defaults.xcoord == self.drawing_defaults.ycoord == "prel":
                    point = [round(v * 20) / 20 for v in point]
                if self.mode == "Text":
                    edit_drawing(self, new=replace(self.drawing_defaults, kind="DrawText", coordinates=tuple(float(v) for v in point)))
                else:
                    from materials_data_studio.tools.graph_insertion import begin
                    begin(self, event)
            return
        if self.mode != "Pointer":
            return
        from materials_data_studio.tools.graph_handles import begin_resize
        if not event.dblclick and begin_resize(self, event):
            return
        renderer = self.canvas.get_renderer()
        # An axis double-click must also work where a trace meets the axis.
        priority = {"drawing": 0, "label": 0, "annotation": 1, "legend": 1, "colorbar": 2, "trace": 3, "axis": 4, "image": 5}
        if event.dblclick:
            priority["axis"] = 2
        for artist, target in sorted(self.artist_targets.items(), key=lambda item: (priority.get(item[1][0], 9), -item[0].get_zorder())):
            artist: Any = artist
            if not artist.get_visible():
                continue
            kind, identifier = target
            try:
                if kind == "axis":
                    hit = axis_hit(artist, event, renderer, self.canvas.device_pixel_ratio)
                elif kind in {"label", "annotation", "legend", "colorbar"}:
                    hit = artist.get_window_extent(renderer).contains(event.x, event.y)
                else:
                    hit = artist.contains(event)[0]
            except (TypeError, AttributeError):
                hit = False
            if not hit:
                continue
            self.select_target(kind, identifier)
            if kind == "axis" and event.dblclick:
                if self.options.isHidden():
                    self.splitter.toggle_panel(2, True)
                return
            if kind == "trace" and hasattr(artist, "get_xdata") and modifier(event, "shift") and not event.dblclick:
                graph = self.graph()
                assert graph is not None
                trace = next(t for t in graph.traces if t.name == identifier)
                screen_component = 0 if modifier(event, "alt") else 1
                # Swap X/Y changes the screen direction, not the stored wave axis.
                component = 1 - screen_component if graph.swap_xy else screen_component
                ax = artist.axes
                self._drag = {"before": self.editor.document.current.clone(), "target": target,
                              "ax": ax, "start": (event.x, event.y), "anchor": (event.x, event.y),
                              "point": (event.x, event.y), "artist": artist, "text": artist,
                              "component": component, "screen_component": screen_component,
                              "transform": ax.transData.frozen(),
                              "data": (np.asarray(artist.get_xdata()).copy(), np.asarray(artist.get_ydata()).copy()),
                              "offset": trace.offset}
                artist.set_visible(False)
                self.canvas.draw()
                self.canvas._draw_pending = False
                artist.set_visible(True)
                self._drag["background"] = self.canvas.copy_from_bbox(self.figure.bbox)
                return
            if kind == "drawing":
                self.drawing_selected = int(identifier)
                if event.dblclick:
                    edit_drawing(self, int(identifier))
                    return
            if event.dblclick and kind in {"annotation", "legend", "colorbar"}:
                self.edit_annotation(kind, identifier)
                return
            if event.dblclick and kind == "label":
                self.edit_text(kind, identifier)
                return
            if kind in {"label", "annotation", "legend", "colorbar", "drawing"}:
                if kind in {"annotation", "legend"} and not self.graph_layout().get("annotations", {}).get(identifier, {}).get("movable", True):
                    return
                text = artist.text if isinstance(artist, _AnnotationFrame) else artist
                if kind == "legend":
                    box = cast(Any, artist).get_bbox_to_anchor()
                    anchor = box.x0, box.y0
                elif kind == "colorbar":
                    box = cast(Any, artist).get_position()
                    anchor = self.figure.transFigure.transform((box.x0, box.y0))
                elif kind == "drawing":
                    anchor = text.get_position()
                else:
                    anchor = text.get_transform().transform(text.get_position())
                ax: Any = artist.axes if kind != "colorbar" else self.figure.axes[0]
                if kind == "annotation":
                    ax = getattr(artist, "_mds_tag_axes", ax)
                self._drag = {"before": self.editor.document.current.clone(), "target": target,
                              "ax": ax, "start": (event.x, event.y), "anchor": anchor,
                              "artist": artist, "text": text, "point": anchor,
                              "horizontal": kind == "label" and artist is ax.xaxis.label,
                              "box": cast(Any, artist).get_position().frozen() if kind == "colorbar" else None}
                # Render the static scene once. Subsequent frames blit only the
                # moved object; no wave copies, figure.clear or axes rebuilding.
                artist.set_visible(False)
                self.canvas.draw()
                # Freeze the initial coordinate system: never invert an artist's
                # moving transform or mix data units with pixel translations.
                self._drag["transform"] = text.get_transform().frozen()
                # A previously queued idle draw must not repaint all traces
                # while the drag's static background is being reused.
                self.canvas._draw_pending = False
                artist.set_visible(True)
                self._drag["background"] = self.canvas.copy_from_bbox(self.figure.bbox)
                self.figure.draw_artist(artist)
                self.canvas.blit(self.figure.bbox)
                return
            if kind not in {"trace", "image"}:
                return
            break
        if event.inaxes is not None and not str(event.inaxes.get_gid() or "").startswith("colorbar:"):
            self._selected_object = None
            self.drawing_selected = None
            self.drawing_selection_overlay.update()
            self._region_drag = {"start": (event.x, event.y), "ax": event.inaxes}

    def pointer_move(self, event: Any) -> None:
        if self._bezier_drag and event.x is not None and event.y is not None:
            from materials_data_studio.tools.graph_handles import move_edit
            move_edit(self, event)
            return
        if self._insert_drag and event.x is not None and event.y is not None:
            from materials_data_studio.tools.graph_insertion import update
            update(self, event)
            return
        if self._region_drag and event.x is not None and event.y is not None:
            self.region = {**self._region_drag, "end": (event.x, event.y)}
            self._show_region()
            return
        if not self._drag or not self.editor or event.x is None or event.y is None:
            return
        drag = self._drag
        kind, _identifier = drag["target"]
        if kind == "trace":
            screen = drag["screen_component"]
            start = drag["transform"].inverted().transform(drag["start"])
            end = drag["transform"].inverted().transform((event.x, event.y))
            delta = float(end[screen] - start[screen])
            if not np.isfinite(delta):
                return
            data = [drag["data"][0], drag["data"][1]]
            data[screen] = data[screen] + delta
            drag["artist"].set_data(*data)
            drag["delta"] = delta
            drag["point"] = event.x, event.y
            if not self.drag_paint_timer.isActive():
                self.drag_paint_timer.start()
            return
        dx, dy = event.x - drag["start"][0], event.y - drag["start"][1]
        shift = modifier(event, "shift")
        if shift:
            if "lock" not in drag and max(abs(dx), abs(dy)) > 2:
                drag["lock"] = "x" if abs(dx) >= abs(dy) else "y"
            if drag.get("lock") == "x":
                dy = 0
            elif drag.get("lock") == "y":
                dx = 0
        else:
            drag.pop("lock", None)
        x = drag["anchor"][0] + dx
        y = drag["anchor"][1] + dy
        if kind == "drawing" and self.drawing_snap and not modifier(event, "alt"):
            dx, dy = round(dx / 10) * 10, round(dy / 10) * 10
            x, y = drag["anchor"][0] + dx, drag["anchor"][1] + dy
        drag["point"] = x, y
        artist, text = drag["artist"], drag["text"]
        if kind == "colorbar":
            box = drag["box"]
            dx, dy = (x - drag["anchor"][0]) / self.figure.bbox.width, (y - drag["anchor"][1]) / self.figure.bbox.height
            artist.set_position((box.x0 + dx, box.y0 + dy, box.width, box.height))
        elif kind == "legend":
            artist.set_bbox_to_anchor(drag["ax"].transAxes.inverted().transform((x, y)))
        elif kind == "drawing":
            text.set_position((x, y))
        else:
            text.set_position(drag["transform"].inverted().transform((x, y)))
        if not self.drag_paint_timer.isActive():
            self.drag_paint_timer.start()
        self.drawing_selection_overlay.update()

    def _paint_drag(self) -> None:
        if self._bezier_drag:
            from materials_data_studio.tools.graph_handles import paint_edit
            paint_edit(self)
            return
        if self._insert_drag:
            from materials_data_studio.tools.graph_insertion import paint
            paint(self)
            return
        if self._drag:
            self.canvas.restore_region(self._drag["background"])
            self.figure.draw_artist(self._drag["artist"])
            self.canvas.blit(self.figure.bbox)

    def pointer_release(self, _event: Any) -> None:
        if self._bezier_drag:
            from materials_data_studio.tools.graph_handles import finish_edit, move_edit
            if "corner" in self._bezier_drag and getattr(_event, "x", None) is not None and getattr(_event, "y", None) is not None:
                move_edit(self, _event)
            finish_edit(self)
            return
        if self._insert_drag:
            from materials_data_studio.tools.graph_insertion import finish
            finish(self, _event)
            return
        if self._region_drag:
            self._region_drag = None
            if self.region and (abs(self.region["start"][0] - self.region["end"][0]) < 5 or abs(self.region["start"][1] - self.region["end"][1]) < 5):
                self.clear_region()
        if not self._drag or not self.editor:
            return
        self.drag_paint_timer.stop()
        drag, self._drag = self._drag, None
        if tuple(drag["point"]) == tuple(drag["anchor"]):
            self.canvas.draw_idle()
            return
        kind, identifier = drag["target"]
        x, y = drag["point"]
        before = drag["before"]
        graph = self.graph()
        assert graph is not None
        layout = self.graph_layout()
        ax = drag["ax"]
        if kind == "trace":
            component = drag["component"]
            offset = list(drag["offset"])
            offset[component] += drag.get("delta", 0.)
            graph = replace(graph, traces=tuple(replace(t, offset=tuple(offset)) if t.name == identifier else t for t in graph.traces))
        elif kind == "drawing":
            index = int(identifier)
            drawing = moved_drawing(ax, graph.drawings[index], (x - drag["anchor"][0], y - drag["anchor"][1]))
            graph = replace(graph, drawings=tuple(drawing if i == index else d for i, d in enumerate(graph.drawings)))
        elif kind == "label":
            position = label_position(ax, drag["horizontal"], x, y, self.figure.dpi,
                                      _visual_scale(self.figure, graph), identifier)
            graph = self.store_label_position(graph, layout, identifier, position)
            graph = self.reserve_label_margin(graph, layout, identifier)
        else:
            u, v = ax.transAxes.inverted().transform((x, y))
            if kind == "colorbar":
                layout.setdefault("colorbars", {}).setdefault(identifier, {})["position"] = [float(u), float(v)]
            else:
                annotation = next((a for a in graph.annotations if a.name == identifier), None)
                style = annotation.style if annotation else graph.legend_style
                if annotation is not None and annotation.trace and annotation.point is not None:
                    # Tags store an offset from their data point, not from a
                    # plot-frame anchor. Commit exactly the previewed pixel
                    # displacement in the attached trace's axes coordinates.
                    origin = ax.transAxes.inverted().transform(drag["anchor"])
                    offset_x = style.x_percent + (float(u) - origin[0]) * 100
                    offset_y = style.y_percent + (float(v) - origin[1]) * 100
                else:
                    offset_x, offset_y = annotation_offsets(style, float(u), float(v))
                style = replace(style, x_percent=offset_x, y_percent=offset_y)
                graph = replace(graph, annotations=tuple(replace(a, style=style) if a.name == identifier else a for a in graph.annotations)) if annotation else replace(graph, legend_style=style)
        after = before.clone()
        after.graphs = tuple(graph if item.name == graph.name else item for item in after.graphs)
        after.layout[graph.name] = layout
        self.editor.commit(before, after, f"Move {kind}")
        self.select_target(kind, identifier)
        if kind == "drawing":
            self.drawing_selected = int(identifier)

    def clear_region(self) -> None:
        self.region = None
        self._region_drag = None
        if hasattr(self, "rubber_band"):
            self.rubber_band.hide()

    def _show_region(self) -> None:
        if not self.region:
            return
        ratio = self.canvas.device_pixel_ratio
        def point(coordinates: tuple[float, float]) -> QPoint:
            return QPoint(round(coordinates[0] / ratio), round((self.figure.bbox.height - coordinates[1]) / ratio))
        self.rubber_band.setGeometry(QRect(point(self.region["start"]), point(self.region["end"])).normalized())
        self.rubber_band.show()

    def zoom_region(self, direction: str, dimensions: str) -> None:
        zoom_region(self, direction, dimensions)

    def current_label_position(self, identifier: str) -> dict[str, Any]:
        self.canvas.draw()
        graph = self.graph()
        assert graph is not None
        artist = next((a for a, target in self.artist_targets.items() if target == ("label", identifier)), None)
        if artist is None:
            return {"coordinate_system": "axis_label", "offset_points": 34, "lateral": 0.5}
        x, y = artist.get_transform().transform(artist.get_position())
        return label_position(artist.axes, artist is artist.axes.xaxis.label, x, y, self.figure.dpi,
                              _visual_scale(self.figure, graph), identifier)

    def current_colorbar_position(self, identifier: str) -> list[float]:
        artist = next((a for a, target in self.artist_targets.items() if target == ("colorbar", identifier)), None)
        if artist is None:
            return [1.05, 0.1]
        box = artist.get_position()
        x, y = self.figure.transFigure.transform((box.x0, box.y0))
        return [float(v) for v in self.figure.axes[0].transAxes.inverted().transform((x, y))]

    def store_label_position(self, graph: PxpGraph, layout: dict[str, Any], identifier: str, position: dict[str, Any]) -> PxpGraph:
        from materials_data_studio.tools.graph_geometry import set_label_position
        artist = next((a for a, target in self.artist_targets.items() if target == ("label", identifier)), None)
        if artist is None:
            raise ValueError("Render the axis before positioning its label")
        horizontal = artist is artist.axes.xaxis.label
        extent = artist.axes.bbox.width if horizontal else artist.axes.bbox.height
        extent *= 72 / self.figure.dpi / _visual_scale(self.figure, graph)
        layout.get("labels", {}).pop(identifier, None)
        return set_label_position(graph, identifier, position, extent)

    @staticmethod
    def reserve_label_margin(graph: PxpGraph, layout: dict[str, Any], identifier: str) -> PxpGraph:
        """Moved labels reserve explicit saved margins, never auto-layout."""
        position = layout.get("labels", {}).get(identifier)
        if not position:
            return graph
        style = _style(graph, identifier)
        axis = next((a for a in graph.axes if a.name == identifier), None)
        side = axis.side if axis and axis.side else "bottom" if identifier == "bottom" else "top" if identifier == "top" else "right" if identifier == "right" else "left"
        if graph.swap_xy:
            side = {"bottom": "left", "left": "bottom", "top": "right", "right": "top"}[side]
        needed = max(0, position["offset_points"]) + (style.font_size or 16) * 1.8
        if needed <= _graph_margins(graph)[side]:
            return graph
        stored_side = {"bottom": "left", "left": "bottom", "top": "right", "right": "top"}[side] if graph.swap_xy else side
        margins = dict(graph.style.margins)
        margins[stored_side] = needed
        return replace(graph, style=replace(graph.style, margins=tuple(margins.items())))

    def edit_text(self, kind: str, identifier: str) -> None:
        graph = self.graph()
        if graph is None:
            return
        if kind == "label":
            raw = next(a.label_raw for a in graph.axes if a.name == identifier)
        else:
            raw = next((a.raw for a in graph.annotations if a.name == identifier), graph.legend_raw)
        value, accepted = QInputDialog.getMultiLineText(self, "Edit Graph Text", "Text (Igor formatting supported)", raw)
        if accepted:
            self.apply_properties("axis" if kind == "label" else "annotation", identifier,
                                  {"label" if kind == "label" else "raw": value})

    def delete_selected(self) -> None:
        if self._drag or self._insert_drag or self._selected_object is None:
            return
        graph = self.graph()
        if graph is None or self.editor is None:
            return
        kind, identifier = self._selected_object
        if kind == "drawing":
            drawing_operation(self, "delete")
        elif kind == "label":
            self.editor.edit_graph(replace(graph, axes=tuple(replace(a, label_raw="") if a.name == identifier else a for a in graph.axes)), "Delete axis label")
        elif kind in {"annotation", "legend"}:
            updated = replace(graph, annotations=tuple(a for a in graph.annotations if a.name != identifier), legend_raw="")
            self.editor.edit_graph(updated, "Delete annotation")
        self._selected_object = None
        self._property_target = "axis", "bottom"

    def add_text(self, event: Any = None) -> None:
        graph = self.graph()
        if graph is None or self.editor is None:
            return
        from materials_data_studio.tools.graph_annotation_dialog import AnnotationTypeDialog

        position = (50., 50.)
        if getattr(event, "inaxes", None) is not None:
            x, y = event.inaxes.transAxes.inverted().transform((event.x, event.y))
            position = float(x) * 100, float(y) * 100
        dialog = AnnotationTypeDialog(self, self.editor.document, graph.name, position=position)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.editor.edit_graph(dialog.result_graph, "Add annotation", dialog.result_layout)

    def reset_original(self) -> None:
        graph = self.graph()
        if graph is None or self.editor is None:
            return
        if QMessageBox.question(self, "Reset to Igor Original", "Reset this graph's edits to the imported Igor state?") != QMessageBox.StandardButton.Yes:
            return
        original = next((g for g in self.editor.document.source.graphs if g.name == graph.name), None)
        if original is None:
            QMessageBox.information(self, "Reset to Igor Original", "This graph was created in MDS and has no imported Igor original.")
            return
        self.editor.edit_graph(original, "Reset to Igor Original", {})

    def export_graph(self) -> None:
        graph = self.graph()
        if graph is None or self.editor is None:
            return
        from materials_data_studio.tools.graph_export import SaveGraphicsDialog
        dialog = SaveGraphicsDialog(self, self.editor.document, graph.name)
        dialog.exec()
        dialog.deleteLater()

    def choose_file(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Open Igor Experiment", "", "Igor / MDS Experiments (*.pxp *.h5xp *.mdsg)")
        if filename:
            self.open_path(Path(filename))

    def export_data(self) -> None:
        graph = self.graph()
        if graph is not None and self.editor is not None:
            from materials_data_studio.tools.graph_export import GraphDataDialog
            dialog = GraphDataDialog(self, self.editor.document, graph.name)
            dialog.exec()
            dialog.deleteLater()

    def edit_annotation(self, kind: str, identifier: str) -> None:
        edit_annotation(self, kind, identifier)

    def quick_fit(self, trace_name: str = "", model: str = "line") -> None:
        run_quick_fit(self, trace_name, model)

    def dragEnterEvent(self, event: Any) -> None:
        urls = event.mimeData().urls()
        if urls and all(u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in {".dat", ".csv", ".tsv", ".txt", ".xy", ".mdsg", ".h5xp", ".pxp", ".ipf", ".itx"} for u in urls):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: Any) -> None:
        # Revalidate here as child viewports and direct drops can bypass dragEnter.
        self.dragEnterEvent(event)
        if not event.isAccepted():
            return
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls()]
        event.acceptProposedAction()
        self.file_drop_filter.enqueue(paths)

    def _import_dropped_paths(self, paths: list[Path]) -> None:
        """Run serially only after the native drag/drop event has returned."""
        procedures = []
        for path in paths:
            if self.file_drop_filter.closed:
                return
            if path.suffix.lower() == ".ipf":
                procedures.append(path)
            elif path.suffix.lower() in {".mdsg", ".h5xp"}:
                self.open_graph_path(path)
            elif path.suffix.lower() == ".pxp":
                self.open_path(path)
            elif path.suffix.lower() == ".itx":
                import_itx(self, path)
            else:
                import_text(self, path)
            if not isValid(self):
                return
        if procedures:
            # One source-only preview for all IPFs; never parse them as columns.
            self.command_workspace.convert_ipf_paths(procedures)

    def autosave(self) -> None:
        if self.editor is None or not self.editor.dirty or self.recovery_path is None:
            return
        if getattr(self, "_autosave_running", False):
            return
        current_revision = self.editor.document.current
        if getattr(self, "_autosaved_revision", None) is current_revision and self.recovery_path.is_file():
            return
        path = self.recovery_path
        document = replace(self.editor.document, current=self.editor.document.current.clone())
        stop = Event()
        self._autosave_stop = stop
        self._autosave_running = True
        def save() -> None:
            if not stop.is_set():
                path.parent.mkdir(parents=True, exist_ok=True)
                save_graph_document(path, document)
            if stop.is_set():
                path.unlink(missing_ok=True)
        task = run_task(self, "Save graph recovery copy", save, lambda _result: setattr(self, "_autosaved_revision", current_revision), cancelled=stop,
                        on_error=lambda message: self.statusBar().showMessage(f"Graph recovery save failed: {message}", 15000))
        task.dialog.setMinimumDuration(2_000_000_000)
        task.finished.connect(lambda: setattr(self, "_autosave_running", False))

    def recover_document(self) -> None:
        from materials_data_studio.ui.recovery_center import RecoveryCenter
        dialog = RecoveryCenter(self)
        dialog.exec()
        dialog.deleteLater()

    def _remove_recovery(self) -> None:
        stop = getattr(self, "_autosave_stop", None)
        if stop is not None:
            stop.set()
        path = getattr(self, "recovery_path", None)
        if path is not None:
            with suppress(OSError):
                path.unlink(missing_ok=True)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        from materials_data_studio.core.startup_metrics import mark
        mark("first_paint")

    def event(self, event: QEvent) -> bool:
        if event.type() in {QEvent.Type.StyleChange, QEvent.Type.PaletteChange} and hasattr(self, "quick_toolbar"):
            self.update_icons()
        if event.type() == QEvent.Type.WindowActivate:
            self.activated.emit()
        return super().event(event)

    def confirm_close(self) -> bool:
        if self.editor is not None:
            self.editor.finish_verifications()
        self.command_workspace.flush()
        if (any(self._property_record_dirty(record) for record in self.property_widgets.values())
            and QMessageBox.question(self, "Unapplied property edits", "Discard unapplied property form edits before closing or replacing the document? Choose No to return and apply them first.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes):
            return False
        if self.editor is None or not self.editor.dirty:
            return True
        response = QMessageBox.question(self, "Unsaved Graph Document", "Save this graph document before closing/replacing it?",
                                       QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        return response == QMessageBox.StandardButton.Discard or (
            response == QMessageBox.StandardButton.Save
            and self.save_document()
            and not self.editor.dirty
        )

    def confirm_update_shutdown(self) -> bool:
        return self.confirm_close()

    def closeEvent(self, event: QCloseEvent) -> None:
        from materials_data_studio.ui.tasks import window_has_blocking_task
        if window_has_blocking_task(self):
            event.ignore()
            return
        self.command_workspace.flush()
        if self.command_workspace.is_running():
            if QMessageBox.question(self, "Stop Python procedure?", "Stop the running procedure and close this window? Document changes from the run will be discarded.") != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.command_workspace.stop()
            if self.command_workspace.process is not None:
                self.command_workspace.process.waitForFinished(1500)
        if self._discard_approved or getattr(self, "_update_shutdown_approved", False) or self.confirm_close():
            from materials_data_studio.ui.workspace_layout import save_graph_panels
            save_graph_panels(self)
            self.file_drop_filter.cancel()
            self._remove_recovery()
            event.accept()
        else:
            event.ignore()
