"""Compact action groups, readable diagnostics and consistent button roles."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QFont, QFontMetrics, QPainter, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.ui.icons import interface_icon, section_icon
from materials_data_studio.ui.localization import tr

if TYPE_CHECKING:
    from materials_data_studio.core.models import Dataset


def dataset_density(parent: QWidget) -> QComboBox:
    combo = QComboBox(parent)
    combo.addItem(tr("Compact"))
    combo.addItem(tr("Detailed"))
    combo.setAccessibleName(tr("Dataset display"))
    return combo



def action_row(buttons: list[QWidget]) -> QWidget:
    host = QWidget()
    row = QHBoxLayout(host)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(4)
    for button in buttons:
        row.addWidget(button)
    row.addStretch()
    return host


def icon_action(label, icon, callback) -> QPushButton:
    button = QPushButton(label)
    compact_action(button, icon)
    button.clicked.connect(callback)
    return button


def dataset_toolbar(density, set_visible, move, search: QLineEdit) -> QWidget:
    mode = QToolButton()
    mode.setProperty("sectionToggle", True)
    mode.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    menu = QMenu(mode)
    for index, (label, icon) in enumerate((("Compact", "compact"), ("Detailed", "detailed"))):
        action = menu.addAction(interface_icon(icon), label)
        action.setCheckable(True)
        action.triggered.connect(lambda _checked=False, value=index: density.setCurrentIndex(value))
    mode.setMenu(menu)
    mode.setAccessibleName("Dataset display")
    mode.setToolTip("Dataset display")

    def sync(index):
        mode.setIcon(interface_icon("detailed" if index == 1 else "compact"))
        for i, action in enumerate(menu.actions()):
            action.setChecked(i == index)

    density.currentIndexChanged.connect(sync)
    density.hide()
    sync(density.currentIndex())
    return action_row([
        icon_action("Show all datasets", "eye", lambda: set_visible(True)),
        icon_action("Hide all datasets", "eye_off", lambda: set_visible(False)),
        icon_action("Move up", "up", lambda: move(-1)),
        icon_action("Move down", "down", lambda: move(1)), mode,
        search_button(search, "Search datasets"),
    ])


def search_button(search: QLineEdit, label: str) -> QPushButton:
    search.setProperty("historyObserved", True)
    search.hide()
    search_toggle = QPushButton(label)
    dataset_action(search_toggle, "search")
    search_toggle.setCheckable(True)
    search_toggle.setProperty("historyObserved", True)

    def toggle_search(shown: bool) -> None:
        search.setVisible(shown)
        if shown:
            search.setFocus()
        else:
            search.clear()

    search_toggle.toggled.connect(toggle_search)
    return search_toggle


DATASET_SUBTITLE = Qt.ItemDataRole.UserRole + 1


def dataset_subtitle(dataset: Dataset, detailed: bool) -> tuple[str, str] | None:
    parts = []
    tags = ", ".join(dataset.metadata.get("tags", [])) if detailed else ""
    branch = dataset.metadata.get("measurement_branch", {})
    if not isinstance(branch, dict):
        branch = {}
    for name, unit in (("pressure_gpa", "GPa"), ("temperature_k", "K"), ("field_oe", "Oe")):
        value = dataset.metadata.get(name, branch.get(name))
        if isinstance(value, (float, int)) and abs(value) < float("inf"):
            parts.append(f"{value:g} {unit}")
    if dataset.metadata.get("is_simulated_phase"):
        parts.append(tr("CIF calculation"))
    if not detailed:
        return ("", " · ".join(parts)) if parts else None
    wavelength = dataset.metadata.get("wavelength_a")
    if isinstance(wavelength, (int, float)) and 0 < wavelength < float("inf"):
        parts.append(f"λ {wavelength:g} Å")
    first = next(iter(dataset.raw_data.values()), None)
    if first is not None and first.ndim:
        parts.append(tr("{count:,} points").format(count=first.shape[0]))
    return (tags, " · ".join(parts)) if tags or parts else None


class DatasetRowDelegate(QStyledItemDelegate):
    """Paint a subtitle without changing the native item name or check state."""

    @staticmethod
    def _subtitle_font(font: QFont) -> QFont:
        smaller = QFont(font)
        if font.pointSizeF() > 0:
            smaller.setPointSizeF(font.pointSizeF() * .85)
        else:
            smaller.setPixelSize(max(1, round(font.pixelSize() * .85)))
        return smaller

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        if index.data(DATASET_SUBTITLE):
            size.setHeight(max(size.height(), option.fontMetrics.height()) +
                           QFontMetrics(self._subtitle_font(option.font)).height())
        return size

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex) -> None:
        subtitle = index.data(DATASET_SUBTITLE)
        if not subtitle:
            super().paint(painter, option, index)
            return

        row = QStyleOptionViewItem(option)
        self.initStyleOption(row, index)
        style = row.widget.style() if row.widget is not None else QApplication.style()
        text_rect = style.subElementRect(QStyle.SubElement.SE_ItemViewItemText, row, row.widget)
        title, row.text = row.text, ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, row, painter, row.widget)
        if text_rect.width() < 8:
            return
        small_font = self._subtitle_font(row.font)
        main_metrics, small_metrics = QFontMetrics(row.font), QFontMetrics(small_font)
        left, width = text_rect.left() + 3, text_rect.width() - 6
        top = row.rect.center().y() - (main_metrics.height() + small_metrics.height()) // 2
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        selected = bool(row.state & QStyle.StateFlag.State_Selected)
        main_role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        small_role = main_role if selected else QPalette.ColorRole.PlaceholderText

        painter.save()
        painter.setClipRect(text_rect, Qt.ClipOperation.IntersectClip)
        painter.setFont(row.font)
        painter.setPen(row.palette.color(main_role))
        painter.drawText(QRect(left, top, width, main_metrics.height()), align,
                         main_metrics.elidedText(title, Qt.TextElideMode.ElideRight, width))
        painter.setFont(small_font)
        painter.setPen(row.palette.color(small_role))
        tags, measurements = subtitle
        separator = " · "
        if measurements and tags:
            tag_width = width - small_metrics.horizontalAdvance(separator + measurements)
            tags = small_metrics.elidedText(tags, Qt.TextElideMode.ElideRight, max(0, tag_width))
        summary = separator.join(filter(None, (tags, measurements)))
        painter.drawText(QRect(left, top + main_metrics.height(), width, small_metrics.height()), align,
                         small_metrics.elidedText(summary, Qt.TextElideMode.ElideRight, width))
        painter.restore()


def dataset_detail_text(dataset: Dataset) -> str:
    details = [dataset.source_filename, dataset.module_type.value]
    first = next(iter(dataset.raw_data.values()), None)
    if first is not None and first.ndim:
        details.append(tr("{count:,} points").format(count=first.shape[0]))
    branch = dataset.metadata.get("measurement_branch", {})
    metadata = {**branch, **dataset.metadata} if isinstance(branch, dict) else dataset.metadata
    for key, label in (
        ("sample_id", "Sample ID"), ("field_oe", "Field (Oe)"),
        ("temperature_k", "Temperature (K)"), ("pressure_gpa", "Pressure (GPa)"),
        ("wavelength_a", "Wavelength (Å)"), ("bridge", "Bridge"),
    ):
        value = metadata.get(key)
        if isinstance(value, (str, int, float)) and value != "":
            details.append(f"{tr(label)} {value}")
    return " · ".join(filter(None, details))


def button_role(button: QPushButton, role: str, *, action: str = "") -> None:
    from PySide6.QtGui import QIcon

    action = action or {"stop": "stop", "delete": "delete", "destructive": "delete"}.get(role, "")
    button.setProperty("actionKind", action)
    owned = button.property("actionIconKey") == str(button.icon().cacheKey())
    if owned or button.icon().isNull():
        name = {"run": "run", "stop": "stop", "delete": "remove", "save": "save",
                "search": "search"}.get(action)
        tone = "on_primary" if role == "primary" else "danger" if action in ("stop", "delete") else "text"
        button.setIcon(interface_icon(name, tone=tone) if name else QIcon())
        if name:
            button.setIconSize(QSize(16, 16))
        button.setProperty("actionIconKey", str(button.icon().cacheKey()) if name else None)
    button.setProperty("buttonRole", role)
    button.setProperty("primary", role == "primary")
    button.setProperty("destructive", role == "destructive")
    button.setMinimumHeight(0)
    button.setAutoDefault(False)
    style = button.style()
    style.unpolish(button)
    style.polish(button)



def compact_action(button: QPushButton, name: str, *, role: str = "tertiary") -> None:
    """Use the shared line icon while retaining the action's localized name."""
    label = button.text()
    button.setIcon(interface_icon(name, tone="danger" if role == "stop" else "text_muted"))
    button.setIconSize(QSize(16, 16))
    button.setProperty("sidebarIcon", True)
    button.setToolTip(label)
    button.setAccessibleName(label)
    button.setText("")
    button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    button_role(button, role)


def dataset_action(button: QPushButton, name: str) -> None:
    compact_action(button, name)
    if name == "remove":
        button.setProperty("removeDataset", True)



def set_result_table_density(table: QTableView) -> None:
    from materials_data_studio.ui.theme import DENSITIES, interface_density

    table.setProperty("mdsDensityTable", True)
    table.verticalHeader().setDefaultSectionSize(DENSITIES[interface_density()][0])


def set_feedback(label: QLabel, text: str, level: str = "information") -> None:
    label.setText(text)
    if label.property("feedbackLevel") != level:
        label.setProperty("feedbackLevel", level)
        style = label.style()
        style.unpolish(label)
        style.polish(label)


class ActionBar(QWidget):
    """Wrap complete semantic groups instead of mixing unrelated actions."""
    def __init__(self, groups: list[list[QWidget]], parent: QWidget | None = None):
        super().__init__(parent)
        self.box = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(12)
        self.box.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.groups: list[tuple[QWidget, QBoxLayout]] = []
        for widgets in groups:
            group = QWidget(self)
            row = QBoxLayout(QBoxLayout.Direction.LeftToRight, group)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            row.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            group.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
            for widget in widgets:
                row.addWidget(widget)
            self.box.addWidget(group)
            self.groups.append((group, row))
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    def minimumSizeHint(self):
        return QSize(0, self.box.minimumSize().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = self.width()
        natural = []
        for _group, row in self.groups:
            widgets = [(item.widget() if item is not None else None) for item in (row.itemAt(i) for i in range(row.count()))]
            total = sum(widget.sizeHint().width() for widget in widgets if widget is not None) + 4 * max(0, row.count()-1)
            row.setDirection(QBoxLayout.Direction.TopToBottom if total > width else QBoxLayout.Direction.LeftToRight)
            natural.append(total)
        self.box.setDirection(QBoxLayout.Direction.TopToBottom if sum(natural) + 12 * max(0, len(natural)-1) > width else QBoxLayout.Direction.LeftToRight)
        height = self.box.sizeHint().height()
        if self.minimumHeight() != height:
            self.setMinimumHeight(height)
            self.updateGeometry()


class DiagnosticLabel(QLabel):
    """Keep the list height stable while retaining the complete diagnostic text."""
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.full_text = text
        self.setProperty("mdsLiteralData", True)
        self.setMaximumHeight(38)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setText(text)

    def setText(self, text: str) -> None:
        self.hint_source = text if text in {"Import or drop measurement files to begin.", "Select a branch to style or analyze."} else ""
        if self.hint_source:
            text = tr(self.hint_source)
        self.full_text = text
        self.setToolTip(text)
        self._render()

    def translate_hint(self, language: str) -> None:
        if self.hint_source:
            from materials_data_studio.ui.localization import JA
            self.full_text = JA.get(self.hint_source, self.hint_source) if language == "ja" else self.hint_source
            self.setToolTip(self.full_text)
            self._render()

    def _render(self):
        text = " · ".join(self.full_text.splitlines())
        super().setText(self.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, max(50, self.width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()


def show_details(parent: QWidget, text: str) -> None:
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Details"))
    dialog.resize(620, 420)
    layout = QVBoxLayout(dialog)
    view = QTextEdit()
    view.setReadOnly(True)
    view.setPlainText(text)
    layout.addWidget(view)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.exec()
    dialog.deleteLater()


def diagnostic_row(label: DiagnosticLabel, owner: QWidget, actions: list[QPushButton]) -> QWidget:
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(label, 1)
    layout.setSpacing(2)
    details = QPushButton("Details…")
    dataset_action(details, "info")
    # Dataset refresh may add a filename/warnings tooltip. Retain the complete
    # primary diagnostic as well, even when its on-screen label is elided.
    details.clicked.connect(lambda: show_details(owner, "\n".join(dict.fromkeys(filter(None, (label.full_text, label.toolTip()))))))
    layout.addWidget(details)
    for action in actions:
        layout.addWidget(action)
    return row


def disclosure_heading(title: str) -> QToolButton:
    button = QToolButton()
    button.setText(title)
    button.setProperty("disclosureHeading", True)
    button.setIconSize(QSize(34, 16))
    button.setCheckable(True)
    button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    button.setIcon(section_icon(title, False))
    button.toggled.connect(lambda opened: button.setIcon(section_icon(title, opened)))
    return button


def sidebar_disclosure(title: str, body: QWidget, key: str) -> QWidget:
    """Keep optional tools accessible below the dataset list."""
    from materials_data_studio.core.settings import create_settings
    host = QWidget()
    host.setProperty("sidebarSeparator", True)
    layout = QVBoxLayout(host)
    layout.setContentsMargins(0, 4, 0, 0)
    layout.setSpacing(4)
    toggle = disclosure_heading(title)
    toggle.setProperty("historyObserved", True)

    def expand(shown):
        body.setVisible(shown)
        create_settings().setValue(f"ui/disclosures/{key}", shown)
    toggle.toggled.connect(expand)
    layout.addWidget(toggle, alignment=Qt.AlignmentFlag.AlignLeft)
    layout.addWidget(body)
    settings = create_settings()
    previous = settings.value(f"ui/datasetColors/{key}", "false")
    shown = str(settings.value(f"ui/disclosures/{key}", previous)).lower() == "true"
    toggle.setChecked(shown)
    expand(shown)
    return host


def palette_section(combo: QWidget, buttons: list[QWidget], key: str) -> QWidget:
    body = QWidget()
    fields = QVBoxLayout(body)
    fields.setContentsMargins(0, 0, 0, 0)
    fields.setSpacing(4)
    fields.addWidget(combo)
    fields.addWidget(ActionBar([buttons]))
    return sidebar_disclosure("Series colors", body, key)


def install_dataset_import(toolbar: QWidget, button: QPushButton) -> None:
    dataset_action(button, "add")
    layout = toolbar.layout()
    assert isinstance(layout, QHBoxLayout)
    layout.insertWidget(0, button)
