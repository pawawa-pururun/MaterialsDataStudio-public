"""Shared Materials Analysis plot controls and optional fit review."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

import pyqtgraph as pg
from pyqtgraph.graphicsItems.ViewBox.ViewBox import ViewBox
from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.ui.fit_results import FitResultTable
from materials_data_studio.ui.icons import disclosure_icon, interface_icon, section_icon


def action_button(action: QAction | None = None, *, icon_only: bool = False) -> QToolButton:
    button = QToolButton()
    button.setAutoRaise(True)
    button.setProperty("historyObserved", True)
    button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if icon_only else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    if action is not None:
        button.setDefaultAction(action)
    return button


def _disclosure_button(text: str) -> QToolButton:
    button = QToolButton()
    button.setProperty("disclosureHeading", True)
    button.setProperty("historyObserved", True)
    button.setText(text)
    button.setCheckable(True)
    def icon(expanded):
        return disclosure_icon(expanded) if text in ("Results", "結果") else section_icon(text, expanded)

    button.setIcon(icon(False))
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    button.setIconSize(QSize(14 if text in ("Results", "結果") else 34, 16))
    button.toggled.connect(lambda checked: button.setIcon(icon(checked)))
    return button


class PlotRadioChoices(QWidget):
    def __init__(self, labels: list[str], index: int, name: str) -> None:
        super().__init__()
        self.setAccessibleName(name)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.buttons = QButtonGroup(self)
        for i, text in enumerate(labels):
            button = QRadioButton(text)
            button.setProperty("historyObserved", True)
            self.buttons.addButton(button, i)
            layout.addWidget(button)
        self.select(index)

    def select(self, index: int) -> None:
        button = self.buttons.button(index)
        if button is not None:
            button.setChecked(True)


class PlotNavigation:
    """Shared navigation; follow the active plot and its native mouse menu."""
    def __init__(self, parent: QWidget) -> None:
        self.view: Any = None
        self.zoom = QAction(interface_icon("zoom_rect"), "Rectangle zoom", parent)
        self.zoom.setCheckable(True)
        self.zoom.triggered.connect(self.set_zoom)
        self.auto = QAction(interface_icon("range_xy"), "Auto range", parent)
        self.auto.triggered.connect(self.reset)
        self.vertical = QAction(interface_icon("range_y"), "Autoscale Y", parent)
        self.vertical.triggered.connect(self.scale_y)

    def bind(self, plot):
        view = plot.getViewBox()
        if self.view is not view:
            if self.view is not None:
                self.view.sigStateChanged.disconnect(self.sync)
            self.view = view
            view.sigStateChanged.connect(self.sync)
        self.sync()

    def sync(self, *_):
        if self.view is not None:
            self.zoom.setChecked(self.view.state["mouseMode"] == ViewBox.RectMode)

    def set_zoom(self, checked):
        if self.view is not None:
            self.view.setMouseMode(ViewBox.RectMode if checked else ViewBox.PanMode)

    def reset(self):
        if self.view is not None:
            self.view.enableAutoRange()

    def scale_y(self):
        if self.view is None:
            return
        x_range = self.view.viewRange()[0]
        bounds = self.view.childrenBounds(orthoRange=(None, x_range))[1]
        if bounds is not None:
            self.view.setYRange(*bounds, padding=0.05)


class PlotNavigationBar(QWidget):
    """Compact version for plots without a full diffraction header."""

    def __init__(self, plot: pg.PlotWidget):
        super().__init__()
        self.navigation = PlotNavigation(self)
        self.navigation.bind(plot)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch()
        for action in (self.navigation.zoom, self.navigation.auto, self.navigation.vertical):
            button = action_button(action, icon_only=True)
            button.setProperty("plotToolbar", True)
            row.addWidget(button)


class AnalysisCanvas(QWidget):
    def __init__(self, previous: QWidget, focus: QAction) -> None:
        super().__init__()
        self.setProperty("analysisCanvas", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setProperty("viewActions", previous.property("viewActions"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.results_drawer: ResultsDrawer | None = None
        self.plot_header = QWidget()
        self.plot_header.setProperty("plotHeader", True)
        self.plot_header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.plot_header.installEventFilter(self)
        self.header = QVBoxLayout(self.plot_header)
        self.header.setContentsMargins(10, 2, 10, 7)
        self.header.setSpacing(2)
        self.controls = QHBoxLayout()
        heading = QLabel("Interactive plot")
        heading.setProperty("inspectorHeader", True)
        self.controls.addWidget(heading)
        self.controls.addStretch()
        self.navigation = PlotNavigation(self)
        self.zoom_button = action_button(self.navigation.zoom, icon_only=True)
        self.controls.addWidget(self.zoom_button)
        self.auto_range = self.navigation.auto
        self.range_button = action_button(self.auto_range, icon_only=True)
        self.controls.addWidget(self.range_button)
        self.y_button = action_button(self.navigation.vertical, icon_only=True)
        self.controls.addWidget(self.y_button)
        self.legend_button = action_button(icon_only=True)
        self.legend_button.setProperty("historyObserved", False)
        self.legend_button.hide()
        self.controls.addWidget(self.legend_button)
        self.cursor_button = action_button(icon_only=True)
        self.cursor_button.hide()
        self.controls.addWidget(self.cursor_button)
        self.export_buttons = tuple(action_button(icon_only=True) for _ in range(2))
        for button in self.export_buttons:
            button.hide()
            self.controls.addWidget(button)
        focus.setIcon(interface_icon("focus"))
        self.focus_button = action_button(focus, icon_only=True)
        self.controls.addWidget(self.focus_button)
        for button in (self.zoom_button, self.range_button, self.y_button, self.legend_button, self.cursor_button, *self.export_buttons, self.focus_button):
            button.setProperty("plotToolbar", True)
        self.header.addLayout(self.controls)
        layout.addWidget(self.plot_header)
        self.body = QSplitter(Qt.Orientation.Vertical)
        self.body.setChildrenCollapsible(False)
        plot_pane = QWidget()
        self.plot_layout = QVBoxLayout(plot_pane)
        self.plot_layout.setContentsMargins(7, 4, 7, 0)
        self.plot_layout.setSpacing(2)
        self.plot_layout.addWidget(previous, 1)
        self.body.addWidget(plot_pane)
        self.body.setStretchFactor(0, 1)
        layout.addWidget(self.body, 1)
        self.plot = None

    def eventFilter(self, watched, event) -> bool:
        if (watched is self.plot_header or watched is self.results_drawer) and event.type() in {
            QEvent.Type.Move, QEvent.Type.Resize,
        }:
            splitter = self.parentWidget()
            if isinstance(splitter, QSplitter):
                for index in range(1, splitter.count()):
                    splitter.handle(index).update()
        return False

    def set_plot_mode(self, tabs: QTabWidget) -> None:
        selector = QComboBox()
        selector.setAccessibleName("Plot mode")
        selector.setProperty("mdsTranslateItems", True)
        selector.setProperty("historyObserved", True)
        selector.addItems([tabs.tabText(i).split(" / ")[0] for i in range(tabs.count())])
        selector.setCurrentIndex(tabs.currentIndex())
        selector.currentIndexChanged.connect(tabs.setCurrentIndex)
        tabs.currentChanged.connect(selector.setCurrentIndex)
        tabs.tabBar().hide()
        self.controls.insertWidget(1, selector)

    def add_plot_settings(
        self, *cards: QWidget, visible_when: dict[QWidget, Callable[[], bool]] | None = None,
        choices: dict[QComboBox, tuple[str, ...] | None] | None = None,
    ) -> PlotSettingsRow:
        from materials_data_studio.ui.panels import compact_forms

        groups: list[tuple[QWidget, Callable[[], bool] | None]] = []
        for card in cards:
            compact_forms(card)
            form = card.layout()
            assert isinstance(form, QFormLayout)
            while form.rowCount():
                row = form.takeRow(0)
                label = row.labelItem.widget() if row.labelItem else None
                field = row.fieldItem.widget() if row.fieldItem else None
                if field is None:
                    continue
                predicate = (visible_when or {}).get(field)
                if isinstance(field, QComboBox) and choices is not None and field in choices:
                    full_labels = [field.itemText(i) for i in range(field.count())]
                    radio = PlotRadioChoices(list(choices[field] or full_labels), field.currentIndex(),
                                             label.text() if isinstance(label, QLabel) else "Plot option")
                    for index, text in enumerate(full_labels):
                        radio.buttons.button(index).setToolTip(text)
                    radio.buttons.idClicked.connect(field.setCurrentIndex)
                    field.currentIndexChanged.connect(radio.select)
                    field.setParent(radio)
                    field.hide()
                    field = radio
                if label is not None:
                    item = QWidget()
                    layout = QHBoxLayout(item)
                    layout.setContentsMargins(0, 0, 0, 0)
                    layout.setSpacing(5)
                    layout.addWidget(label)
                    layout.addWidget(field)
                    groups.append((item, predicate))
                else:
                    groups.append((field, predicate))
            card.deleteLater()
        settings = PlotSettingsRow(groups)
        self.header.addWidget(settings)
        return settings

    def set_legend(self, toggle: QCheckBox) -> None:
        action = QAction(interface_icon("legend"), "Show legend", self)
        action.setCheckable(True)
        action.setChecked(toggle.isChecked())
        action.toggled.connect(toggle.setChecked)
        toggle.toggled.connect(action.setChecked)
        self.legend_button.setDefaultAction(action)
        self.legend_button.show()
        toggle.setParent(self)
        toggle.hide()

    def add_results(self, entries: list[tuple[str, QWidget]]) -> ResultsDrawer:
        deck = QTabWidget()
        deck.tabBar().setExpanding(False)
        for label, output in entries:
            output.setProperty("plotReviewPage", True)
            output.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
            if isinstance(output, QLabel):
                output.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                scroll = QScrollArea()
                scroll.setWidgetResizable(True)
                scroll.setFrameShape(QScrollArea.Shape.NoFrame)
                scroll.viewport().setProperty("plotReviewPage", True)
                scroll.viewport().setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
                output.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                scroll.setWidget(output)
                deck.addTab(scroll, label)
            else:
                deck.addTab(output, label)
        fit_tables = any(isinstance(output, FitResultTable) for _, output in entries)
        drawer = ResultsDrawer(deck, self.body, expanded_fraction=1 / 3 if fit_tables else 1 / 4)
        drawer_layout = drawer.layout()
        assert drawer_layout is not None
        drawer_layout.setContentsMargins(7, 0, 7, 0)
        self.results_drawer = drawer
        drawer.installEventFilter(self)
        self.body.addWidget(drawer)
        self.body.setStretchFactor(1, 0)
        return drawer

    def bind_plot(self, plot, exports: tuple[QAction, QAction]) -> None:
        self.plot = plot
        self.navigation.bind(plot)
        action = getattr(getattr(plot, "_materials_cursor", None), "action", None)
        if action is not None:
            action.setIcon(interface_icon("cursor"))
            self.cursor_button.setDefaultAction(action)
        self.cursor_button.setVisible(action is not None)
        for button, export in zip(self.export_buttons, exports, strict=True):
            if button.defaultAction() != export:
                button.setDefaultAction(export)
            button.show()


class DiffractionPlotHeader(QWidget):
    """Live plot actions for the XRD analysis windows."""
    def __init__(self, plot: pg.PlotWidget, focus: QAction) -> None:
        super().__init__()
        from materials_data_studio.plotting.pyqtgraph_backend import (
            export_interactive_plot,
            install_legend_toggle,
            set_plot_legend_visible,
        )
        from materials_data_studio.ui.icons import toolbar_icon
        from materials_data_studio.ui.theme import current_theme

        self.setProperty("plotHeader", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 2, 10, 7)
        heading = QLabel("Diffraction pattern")
        heading.setProperty("inspectorHeader", True)
        row.addWidget(heading)
        row.addStretch()
        self.navigation = PlotNavigation(self)
        self.navigation.bind(plot)
        legend = install_legend_toggle(plot, lambda shown: set_plot_legend_visible(plot, shown))
        self.legend_action = legend
        legend.setText("Show legend")
        legend.setIcon(interface_icon("legend"))
        cursor = cast(Any, plot)._materials_cursor.action
        cursor.setIcon(interface_icon("cursor"))
        theme = current_theme()
        data = QAction(toolbar_icon("export_data", theme), "Export Data", self)
        data.triggered.connect(lambda: export_interactive_plot(plot))
        figure = QAction(toolbar_icon("export_figure", theme), "Export Figure", self)
        figure.triggered.connect(lambda: export_interactive_plot(plot, default_kind="vector"))
        focus.setIcon(interface_icon("focus"))
        self.focus_action = focus
        for action in (self.navigation.zoom, self.navigation.auto, self.navigation.vertical, legend, cursor, data, figure, focus):
            button = action_button(action, icon_only=True)
            button.setProperty("plotToolbar", True)
            row.addWidget(button)


class ResultsDrawer(QWidget):
    """Let the user open review details without refitting or disturbing plot state."""

    def __init__(self, content: QWidget, splitter: QSplitter, *, expanded_fraction: float = 1 / 4) -> None:
        super().__init__()
        self.setObjectName("AnalysisResultsDrawer")
        self.setProperty("plotReview", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        row = QHBoxLayout()
        self.toggle = _disclosure_button("Results")
        row.addWidget(self.toggle)
        self.summary = QLabel()
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        self.summary.setProperty("mdsLiteralData", True)
        row.addWidget(self.summary, 1)
        self.header = row
        self.content = content
        layout.addLayout(row)
        layout.addWidget(content, 1)
        content.hide()
        expanded_height = self.maximumHeight()
        self.setFixedHeight(row.sizeHint().height())

        def toggle_result(visible: bool) -> None:
            content.setVisible(visible)
            if visible:
                self.setMinimumHeight(0)
                self.setMaximumHeight(expanded_height)
            else:
                self.setFixedHeight(row.sizeHint().height())
            splitter.setStretchFactor(0, 1)
            splitter.setStretchFactor(1, 0)
            target = int(splitter.height() * expanded_fraction)
            limit = 250 if expanded_fraction > 1 / 4 else 220
            height = min(limit, max(110, target)) if visible else self.maximumHeight()
            splitter.setSizes([max(0, splitter.height() - height), height])

        self.toggle.toggled.connect(toggle_result)

    def add_header_action(self, action: QWidget) -> None:
        self.header.addWidget(action)
        if not self.toggle.isChecked():
            self.setFixedHeight(self.header.sizeHint().height())


def add_ppms_log_action(canvas: AnalysisCanvas, dataset_list, title: str) -> None:
    from pathlib import Path

    from materials_data_studio.ui.action_layout import icon_action
    from materials_data_studio.ui.dialogs import show_error, show_warning
    from materials_data_studio.ui.file_dialogs import QFileDialog
    from materials_data_studio.ui.localization import tr

    def export_log() -> None:
        dataset = dataset_list.current_dataset()
        if dataset is None:
            show_warning(canvas, "Analysis Log", "Select a PPMS dataset first.")
            return
        filename, _ = QFileDialog.getSaveFileName(
            canvas, tr("Export Analysis Log"), f"{dataset.display_name}.log", tr("Analysis log (*.log *.txt)"),
        )
        if not filename:
            return
        lines = [
            f"=== Materials Data Studio PPMS {title} Analysis Log ===",
            f"Dataset: {dataset.display_name}",
            f"Source: {dataset.source_filename}",
            f"Source SHA-256: {dataset.source_hash}",
            "", "[Warnings]", *(dataset.warnings or ["None"]),
        ]
        for name, result in dataset.analysis_results.items():
            if not isinstance(result, dict):
                continue
            lines.extend(("", f"[{name}]"))
            lines.extend(f"{key}: {value}" for key, value in result.items() if key not in {"x", "y_fit"})
        if not dataset.analysis_results:
            lines.extend(("", "No analysis results."))
        try:
            Path(filename).write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError as exc:
            show_error(canvas, "Analysis Log", str(exc))

    drawer = canvas.findChild(ResultsDrawer)
    if drawer is not None:
        drawer.add_header_action(icon_action("Export Analysis Log", "export", export_log))


def set_result_summary(owner: QWidget, dataset) -> None:
    from materials_data_studio.ui.localization import tr

    drawer = owner.findChild(ResultsDrawer)
    if drawer is not None:
        drawer.summary.setText(tr("Results available") if dataset and dataset.analysis_results else tr("No fit result"))


def reveal_results(owner: QWidget, index: int = 0) -> None:
    """Open the appropriate result after a user-triggered analysis completes."""
    drawer = owner.findChild(ResultsDrawer)
    if drawer is not None:
        if isinstance(drawer.content, QTabWidget):
            drawer.content.setCurrentIndex(index)
        drawer.toggle.setChecked(True)


class PlotSettingsRow(QWidget):
    """Keep plot controls together and wrap them within the available canvas width."""

    def __init__(self, fields: list[tuple[QWidget, Callable[[], bool] | None]]) -> None:
        super().__init__()
        self.fields = fields
        self.visible_fields: list[QWidget] = []
        self.rows: list[QHBoxLayout] = []
        self.arrangement: tuple[int, ...] = ()
        self.layout_rows = QVBoxLayout(self)
        self.layout_rows.setContentsMargins(0, 0, 0, 0)
        self.layout_rows.setSpacing(2)
        for field, _predicate in fields:
            field.setParent(self)
        self.setVisible(bool(fields))
        self.refresh()

    def refresh(self) -> None:
        visible = [field for field, predicate in self.fields if predicate is None or predicate()]
        if self.visible_fields == visible:
            return
        self.visible_fields = visible
        self.arrangement = ()
        for field, _predicate in self.fields:
            field.setVisible(field in visible)
        self.setVisible(bool(visible))
        self.reflow()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.reflow()

    def reflow(self) -> None:
        fields = self.visible_fields
        if not fields:
            return
        counts = [0]
        used_width = 0
        for field in fields:
            width = field.minimumSizeHint().width()
            if counts[-1] and used_width + width + 12 > self.width():
                counts.append(0)
                used_width = 0
            counts[-1] += 1
            used_width += width + 12
        if self.arrangement == tuple(counts):
            return
        self.arrangement = tuple(counts)
        for row in self.rows:
            while row.count():
                row.takeAt(0)
        while len(self.rows) < len(counts):
            row = QHBoxLayout()
            row.setSpacing(12)
            self.rows.append(row)
            self.layout_rows.addLayout(row)
        start = 0
        for row, count in zip(self.rows, counts, strict=False):
            for field in fields[start:start + count]:
                row.addWidget(field)
            row.addStretch()
            start += count
