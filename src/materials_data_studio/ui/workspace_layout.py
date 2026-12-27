"""Central-plot-first columns with explicit, reversible panel controls."""
from __future__ import annotations

from contextlib import suppress

from PySide6.QtCore import QByteArray, QPoint, QSignalBlocker, Qt
from PySide6.QtGui import QAction, QColor, QPainter
from PySide6.QtWidgets import (
    QMainWindow,
    QMenu,
    QSplitter,
    QSplitterHandle,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.core.settings import create_settings
from materials_data_studio.ui.icons import interface_icon
from materials_data_studio.ui.localization import tr


class ResizeHandle(QSplitterHandle):
    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setMouseTracking(True)
        self.setToolTip("Drag to resize; double-click to reset column widths")

    def paintEvent(self, event):
        painter = QPainter(self)
        color = self.palette().highlight().color() if self.underMouse() else self.palette().mid().color()
        painter.setPen(QColor(color))
        if self.orientation() == Qt.Orientation.Horizontal:
            canvas = self.splitter().widget(1)
            header = getattr(canvas, "plot_header", None)
            if header is not None:
                painter.fillRect(0, 0, self.width(), header.height(), self.palette().button())
            footer = getattr(canvas, "results_drawer", None)
            if footer is not None and footer.isVisible():
                top = footer.mapTo(self.splitter(), QPoint()).y()
                painter.fillRect(0, top, self.width(), self.height() - top, self.palette().button())
            painter.drawLine(self.width()//2, 2, self.width()//2, self.height()-2)
        else:
            painter.drawLine(2, self.height()//2, self.width()-2, self.height()//2)

    def mouseDoubleClickEvent(self, event):
        parent = self.splitter()
        if isinstance(parent, WorkspaceSplitter):
            parent.reset_columns()
        event.accept()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)


class WorkspaceSplitter(QSplitter):
    panel_actions: list[QAction]
    view_actions: list[QAction]
    focus_action: QAction

    def createHandle(self):
        return ResizeHandle(self.orientation(), self)

    def reset_columns(self) -> None:
        if self.count() != 3:
            return
        self.focus_action.setChecked(False)
        self.panel_preference = [True, True]
        self.narrow_side = None
        self.expanded_sizes = [232, max(560, self.width() - 554), 308]
        self._save_preferences()
        self.update_panels()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not hasattr(self, "panel_preference"):
            return
        narrow = self.width() < 1000
        if self.narrow != narrow:
            self.narrow = narrow
            self.narrow_side = None
            self.update_panels()

    def update_panels(self) -> None:
        visible = ([False, False] if self.focus_action.isChecked()
                   else [self.narrow_side == side for side in (0, 2)] if self.narrow
                   else self.panel_preference)
        for side, shown, action in zip((0, 2), visible, self.panel_actions, strict=True):
            pane = self.widget(side)
            if pane is not None:
                pane.setVisible(shown)
            with QSignalBlocker(action):
                action.setChecked(shown)
            action.setIcon(panel_icon(side, shown))
        widths = list(self.expanded_sizes)
        available = self.width() - self.handleWidth() * sum(visible)
        if available > 0:
            widths[1] = max(560, available - sum(widths[i] for i, shown in zip((0, 2), visible, strict=True) if shown))
        self.setSizes(widths)

    def toggle_panel(self, side: int, shown: bool) -> None:
        self.focus_action.setChecked(False)
        if self.narrow:
            self.narrow_side = side if shown else None
        else:
            self.panel_preference[side // 2] = shown
            self._save_preferences()
        self.update_panels()

    def focus_canvas(self, focused: bool) -> None:
        if focused:
            self._remember()
        window = self.window()
        workspace = getattr(window, "command_workspace", None)
        if isinstance(window, QMainWindow) and workspace is not None:
            saved = window.property("mdsFocusedDockState")
            if focused:
                window.setProperty("mdsFocusedDockState", window.saveState())
                workspace.console_dock.hide()
                workspace.procedure_dock.hide()
            elif isinstance(saved, QByteArray):
                window.restoreState(saved)
                window.setProperty("mdsFocusedDockState", None)
        self.update_panels()

    def _save_preferences(self) -> None:
        settings = create_settings()
        key = self.property("workspaceKey")
        for side, shown in zip((0, 2), self.panel_preference, strict=True):
            settings.setValue(f"ui/panels/{key}/{side}", shown)
        settings.setValue(f"ui/columns/{key}", self.expanded_sizes)

    def _remember(self, *_args) -> None:
        if self.narrow or self.count() != 3:
            return
        self.expanded_sizes = self._visible_sizes()
        self._save_preferences()

    def session_sizes(self) -> list[int]:
        if self.narrow or self.focus_action.isChecked():
            return list(self.expanded_sizes)
        return self._visible_sizes()

    def _visible_sizes(self) -> list[int]:
        return [size if size else remembered
                for size, remembered in zip(self.sizes(), self.expanded_sizes, strict=True)]

    def restore_session_sizes(self, sizes) -> None:
        if not isinstance(sizes, list) or len(sizes) != 3:
            return
        with suppress(TypeError, ValueError):
            self.expanded_sizes = [value if (value := int(size)) > 0 else remembered
                                   for size, remembered in zip(sizes, self.expanded_sizes, strict=True)]
            self.update_panels()


def install_workspace(
    layout: QVBoxLayout, splitter: WorkspaceSplitter, key: str,
    *, results: list[tuple[str, QWidget]] | None = None,
    canvas_controls: bool = True,
) -> None:
    splitter.setProperty("workspaceKey", key)
    splitter.setHandleWidth(7)
    splitter.setChildrenCollapsible(False)
    for index in range(3):
        splitter.setStretchFactor(index, 1 if index == 1 else 0)
    settings = create_settings()
    splitter.narrow = False
    splitter.narrow_side = None
    splitter.panel_preference = [str(settings.value(f"ui/panels/{key}/{side}", "true")).lower() != "false"
                                 for side in (0, 2)]
    saved = settings.value(f"ui/columns/{key}")
    splitter.expanded_sizes = [232, 850, 308]
    if isinstance(saved, list) and len(saved) == 3:
        with suppress(ValueError, TypeError):
            splitter.expanded_sizes = [max(1, int(value)) for value in saved]
    splitter.panel_actions = []
    for title, side in (("Datasets panel", 0), ("Settings panel", 2)):
        action = QAction(title, splitter)
        action.setCheckable(True)
        action.toggled.connect(lambda shown, index=side: splitter.toggle_panel(index, shown))
        splitter.panel_actions.append(action)
    focus = QAction("Focus graph" if key == "graph_editor" else "Focus plot", splitter)
    focus.setCheckable(True)
    focus.toggled.connect(splitter.focus_canvas)
    splitter.focus_action = focus
    reset = QAction("Reset layout", splitter)
    reset.triggered.connect(splitter.reset_columns)
    splitter.view_actions = [*splitter.panel_actions, focus, reset]
    if key == "graph_editor":
        restore = QAction("Restore panels", splitter)
        restore.triggered.connect(lambda: focus.setChecked(False) if focus.isChecked() else splitter.reset_columns())
        splitter.view_actions.append(restore)
    elif canvas_controls:
        center = splitter.widget(1)
        if center is not None:
            from materials_data_studio.ui.analysis_canvas import AnalysisCanvas

            layout.setContentsMargins(0, 0, 0, 0)
            canvas = AnalysisCanvas(center, focus)
            canvas.setMinimumWidth(560)
            if results:
                canvas.add_results(results)
                drawer = canvas.results_drawer
                if drawer is not None:
                    focus.toggled.connect(lambda checked: drawer.toggle.setChecked(False) if checked else None)
            splitter.insertWidget(1, canvas)
            splitter.setStretchFactor(1, 1)
    layout.addWidget(splitter, 1)
    splitter.update_panels()
    splitter.splitterMoved.connect(splitter._remember)
    for index in (0, 1):
        widget = splitter.widget(index)
        if widget is not None:
            widget.setProperty("panelFrame", True)
    for index in (0, 2):
        widget = splitter.widget(index)
        if widget is not None:
            widget.setProperty("sidebarPanel", True)


def with_residual_controls(splitter: QSplitter, residual: QWidget, key: str) -> QWidget:
    """Keep residual visibility independent of curve refresh and remember height."""
    residual.setMinimumHeight(168)
    splitter.setChildrenCollapsible(False)
    splitter.setStretchFactor(0, 3)
    splitter.setStretchFactor(1, 1)
    host = QWidget()
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 0, 0, 0)
    toggle = QAction("Residual panel", host)
    toggle.setCheckable(True)
    toggle.setChecked(str(create_settings().value(f"ui/residualVisible/{key}", "true")).lower() != "false")
    residual.setProperty("mdsPanelHidden", not toggle.isChecked())
    residual.setProperty("mdsResidualToggle", toggle)
    residual.setProperty("mdsResidualSplitter", splitter)
    residual.setProperty("mdsResidualKey", key)
    def update(shown):
        create_settings().setValue(f"ui/residualVisible/{key}", shown)
        if not shown and residual.isVisible():
            create_settings().setValue(f"ui/residualSizes/{key}", splitter.sizes())
        residual.setProperty("mdsPanelHidden", not shown)
        spec = getattr(residual, "_materials_plot_spec", None)
        residual.setVisible(shown and bool(getattr(spec, "curves", [])))
        if shown:
            sizes = create_settings().value(f"ui/residualSizes/{key}", [620, 180])
            if isinstance(sizes, list) and len(sizes) == 2:
                splitter.setSizes([int(v) for v in sizes])
    toggle.toggled.connect(update)
    reset = QAction("Restore plot height", host)
    reset.triggered.connect(lambda: splitter.setSizes([620, 180]))
    host.setProperty("viewActions", [toggle, reset])
    layout.addWidget(splitter, 1)
    def remember(_position, _index):
        if residual.isVisible():
            create_settings().setValue(f"ui/residualSizes/{key}", splitter.sizes())
    splitter.splitterMoved.connect(remember)
    return host


def set_residual_available(residual: QWidget, available: bool) -> None:
    first_available = available and not bool(residual.property("mdsResidualAvailable"))
    residual.setProperty("mdsResidualAvailable", available)
    residual.setVisible(available and not bool(residual.property("mdsPanelHidden")))
    if first_available and not residual.isHidden():
        splitter = residual.property("mdsResidualSplitter")
        key = residual.property("mdsResidualKey")
        sizes = create_settings().value(f"ui/residualSizes/{key}", [620, 180])
        if isinstance(splitter, QSplitter) and isinstance(sizes, list) and len(sizes) == 2:
            splitter.setSizes([int(value) for value in sizes])
    toggle = residual.property("mdsResidualToggle")
    if isinstance(toggle, QAction):
        toggle.setEnabled(available)


def restore_graph_panels(window: QMainWindow) -> None:
    saved = create_settings().value("ui/graphDockState")
    if isinstance(saved, QByteArray):
        window.restoreState(saved)


def save_graph_panels(window: QMainWindow) -> None:
    saved = window.property("mdsFocusedDockState")
    create_settings().setValue("ui/graphDockState", saved if isinstance(saved, QByteArray) else window.saveState())
    workspace = getattr(window, "command_workspace", None)
    if workspace is not None:
        create_settings().setValue("graph/console_expanded", workspace.console_expanded)
        for name in ("console_dock", "procedure_dock"):
            dock = getattr(workspace, name)
            if dock.isVisible() and not dock.isFloating() and (name != "console_dock" or workspace.console_expanded):
                horizontal = window.dockWidgetArea(dock) in {Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea}
                create_settings().setValue(f"ui/dockExtent/{name}", dock.width() if horizontal else dock.height())


def populate_view_menu(menu: QMenu, splitter: WorkspaceSplitter, *, prepend: bool = False) -> None:
    """Use the active workspace's own actions so checks never affect other tabs."""
    actions = list(splitter.view_actions)
    center = splitter.widget(1)
    residual = center.property("viewActions") if center is not None else None
    if isinstance(residual, list):
        actions.extend(action for action in residual if isinstance(action, QAction))
    anchor = menu.actions()[0] if prepend and menu.actions() else None
    if not prepend:
        menu.clear()
    for action in actions:
        source = str(action.property("mdsCaptionSource") or action.text())
        rendered = tr(source)
        action.setProperty("mdsCaptionSource", source)
        action.setProperty("mdsCaptionRendered", rendered)
        action.setText(rendered)
        menu.insertAction(anchor, action) if anchor is not None else menu.addAction(action)
    if anchor is not None:
        menu.insertSeparator(anchor)


def panel_icon(side: int, visible: bool):
    return interface_icon("panel_left" if side == 0 else "panel_right",
                          tone="primary" if visible else "text_muted")


def panel_button(action: QAction):
    from materials_data_studio.ui.analysis_canvas import action_button

    button = action_button(action, icon_only=True)
    button.setProperty("panelToggle", True)
    return button
