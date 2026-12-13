"""Pinned object selection and semantic sections for the graph inspector."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QListWidget,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.ui.icons import disclosure_icon


class PropertySections(QScrollArea):
    """One vertical inspector whose sections can be opened independently."""

    def __init__(self) -> None:
        super().__init__()
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setProperty("sidebarPanel", True)
        self.content = QWidget()
        self.content.setProperty("sidebarPanel", True)
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(0, 2, 2, 2)
        self.body.addStretch(1)
        self.setWidget(self.content)
        self.sections: dict[str, tuple[QWidget, QToolButton, QWidget]] = {}

    def clear(self) -> None:
        for panel, _button, _fields in self.sections.values():
            self.body.removeWidget(panel)
            panel.hide()
            panel.deleteLater()
        self.sections.clear()

    def add_section(self, title: str, expanded: bool) -> QFormLayout:
        panel = QWidget()
        panel.setProperty("propertySection", True)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 2, 0, 4)
        layout.setSpacing(3)
        button = QToolButton()
        button.setText(title)
        button.setProperty("disclosureHeading", True)
        button.setIconSize(QSize(14, 14))
        button.setCheckable(True)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignLeft)
        controls = QWidget()
        form = QFormLayout(controls)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addWidget(controls)

        def toggle(opened: bool) -> None:
            button.setIcon(disclosure_icon(opened))
            controls.setVisible(opened)

        button.setChecked(expanded)
        toggle(expanded)
        button.toggled.connect(toggle)
        self.sections[title] = panel, button, controls
        self.body.insertWidget(self.body.count() - 1, panel)
        return form

    def focus_property(self, section: str, control: QWidget) -> None:
        self.sections[section][1].setChecked(True)
        self.ensureWidgetVisible(control, 6, 14)
        control.setFocus(Qt.FocusReason.OtherFocusReason)


class AxisSelector(QComboBox):
    axesChanged = Signal(tuple)

    def __init__(self, names, horizontal, parent=None):
        super().__init__(parent)
        self.setMinimumContentsLength(10)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.names, self.horizontal = tuple(names), set(horizontal)
        self.selected_axes = (names[0],) if names else ()
        self.addItems(names)
        self.addItems(["Multiple Selection…", "Select All Axes", "Select Horizontal Axes", "Select Vertical Axes"])
        self.currentIndexChanged.connect(self._single)
        self.activated.connect(self._action)

    def refresh_language(self):
        from materials_data_studio.core.settings import create_settings
        from materials_data_studio.ui.localization import JA
        japanese = create_settings().value("appearance/language", "en") == "ja"
        for i, text in enumerate(("Multiple Selection…", "Select All Axes", "Select Horizontal Axes", "Select Vertical Axes"), len(self.names)):
            self.setItemText(i, JA.get(text, text) if japanese else text)

    def _single(self, index):
        if 0 <= index < len(self.names):
            self.selected_axes = (self.names[index],)
            self.axesChanged.emit(self.selected_axes)

    def select_axes(self, names):
        selected = tuple(name for name in self.names if name in names)
        if not selected:
            return
        self.selected_axes = selected
        self.blockSignals(True)
        self.setCurrentIndex(self.names.index(selected[0]) if len(selected) == 1 else len(self.names))
        self.blockSignals(False)
        self.axesChanged.emit(selected)

    def _action(self, index):
        action = index - len(self.names)
        if action < 0:
            return
        if action:
            self.select_axes([n for n in self.names if action == 1 or (n in self.horizontal) == (action == 2)])
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Multiple Axis Selection")
        layout = QHBoxLayout(dialog)
        axes = QListWidget()
        axes.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        axes.addItems(self.names)
        for i in range(axes.count()):
            axes.item(i).setSelected(axes.item(i).text() in self.selected_axes)
        layout.addWidget(axes)
        right = QVBoxLayout()
        for caption, mode in (("Select All Axes", 0), ("Select Vertical Axes", 1), ("Select Horizontal Axes", 2)):
            button = QPushButton(caption)
            def select(_checked=False, mode=mode):
                for i in range(axes.count()):
                    name = axes.item(i).text()
                    axes.item(i).setSelected(mode == 0 or (name in self.horizontal) == (mode == 2))
            button.clicked.connect(select)
            right.addWidget(button)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        right.addWidget(buttons)
        layout.addLayout(right)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.select_axes([item.text() for item in axes.selectedItems()])
        else:
            self.select_axes(self.selected_axes)
        dialog.deleteLater()


def property_section(kind: str, key: str) -> str:
    if kind == "axis":
        if key.startswith("grid"):
            return "Grid"
        if key in {"no_label", "label_rotation", "tick_rotation", "label_position_mode", "label_position",
                   "label_lateral_position", "label_margin", "offset_points", "lateral", "tick_label_offset"}:
            return "Label Options"
        if key in {"low_trip", "high_trip", "notation", "prescale_exponent"}:
            return "Ticks and Grids"
        if key in {"tick_thousands", "zero_is_zero", "trim_trailing_zero", "trim_leading_zero",
                   "tick_prefix_exponent", "tick_unit", "tick_units_every", "tick_zap_text", "tick_enable_min", "tick_enable_max"}:
            return "Tick Options"
        if key in {"minimum", "maximum"}:
            return "Axis Range"
        if key in {"tick_mode", "tick_locations", "tick_labels", "canonical_tick", "manual_exponent", "manual_digits", "major_interval", "minor_count", "minor_emphasis", "tick_count"}:
            return "Auto / Man Ticks"
        if key.startswith("label_") or key in {"label", "font", "font_family", "font_size"}:
            return "Axis Label"
        if "tick" in key or key.startswith(("major_", "minor_", "medium_", "subminor_")):
            return "Ticks and Grids"
        return "Axis"
    if kind == "trace":
        if key.startswith("z_") or key in {"log_z_color", "color_scale"}:
            return "Set as f(z)"
        if "offset" in key or "multiplier" in key:
            return "Offsets"
        if "error" in key:
            return "Error Bars"
        if key in {"axis", "x_axis"} or "wave" in key:
            return "Data and Axes"
        if "marker" in key:
            return "Symbol"
        return "Line"
    if kind == "geometry":
        return "Margins" if key.startswith("margin_") else "Fonts" if "font" in key or "marker" in key else "Size"
    if key in {"x", "y", "rotation", "anchor", "x_mode", "y_mode"}:
        return "Position"
    if "font" in key or "size" in key:
        return "Fonts"
    return "Appearance"


def property_group(kind: str, key: str) -> str:
    if kind != "axis":
        return ""
    if key in {"low_trip", "high_trip", "notation", "prescale_exponent"}:
        return "Exponential Labels"
    if key.startswith("grid"):
        return "Grid"
    if key.startswith("zero_line"):
        return "Zero Line"
    if key in {"tick_thousands", "zero_is_zero", "trim_trailing_zero", "trim_leading_zero",
               "tick_prefix_exponent", "tick_unit", "tick_units_every"}:
        return "Tick Label Tweaks"
    if key in {"tick_zap_text", "tick_enable_min", "tick_enable_max"}:
        return "Enable / Inhibit"
    if key in {"canonical_tick", "manual_exponent", "manual_digits", "major_interval"}:
        return "Major Ticks"
    if key in {"minor_count", "minor_emphasis"}:
        return "Minor Ticks"
    if key in {"tick_locations", "tick_labels"}:
        return "User Ticks from Waves"
    if property_section(kind, key) == "Ticks and Grids":
        return "Tick Dimensions"
    return ""
