"""Shared compact settings navigation and responsive form layout."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


def section_title(card: QGroupBox) -> str:
    controller = card.property("sectionController")
    return controller.toggle.text() if controller else card.title()


class CardCollapse(QObject):
    """Fold a body container; conditional visibility inside is left untouched."""
    def __init__(self, card: QGroupBox) -> None:
        super().__init__(card)
        self.card, self.closed = card, False
        self.body = QWidget(card)
        old = card.layout()
        if old is not None:
            self.body.setLayout(old)
            old.setContentsMargins(4, 4, 4, 4)
        outer = QVBoxLayout(card)
        outer.setContentsMargins(0, 0, 0, 0)
        from materials_data_studio.ui.action_layout import disclosure_heading

        self.title = card.title()
        card.setTitle("")
        self.toggle = disclosure_heading(self.title)
        self.toggle.setProperty("historyObserved", True)
        self.toggle.setChecked(True)
        outer.setSpacing(0)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop)
        outer.addWidget(self.toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        outer.addWidget(self.body)
        self.toggle.setAccessibleName("Expand or collapse section")
        self.toggle.setToolTip("Expand or collapse section")
        self.toggle.toggled.connect(self.set_expanded)
        self.key = f"ui/sections/{card.property('settingsKey')}/{card.property('sectionSource')}"
        from materials_data_studio.core.settings import create_settings
        expanded = str(create_settings().value(self.key, "true")).lower() != "false"
        self.toggle.setChecked(expanded)
        card.setProperty("sectionController", self)

    def set_expanded(self, expanded: bool) -> None:
        self.closed = not expanded
        self.body.setVisible(expanded)
        self.card.updateGeometry()
        from materials_data_studio.core.settings import create_settings
        create_settings().setValue(self.key, expanded)


def matches_ui_text(query: str, *captions: str) -> bool:
    """Search source and Japanese captions, independent of display language."""
    from materials_data_studio.ui.localization import JA

    text = " ".join(f"{caption} {JA.get(caption, '')}" for caption in captions).casefold()
    return all(word in text for word in query.casefold().split())


def fit_combo_contents(combo: QComboBox, length: int = 8) -> None:
    """Long item names should fit the popup without widening the inspector."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    if combo.minimumContentsLength() == 0:
        combo.setMinimumContentsLength(length)


def compact_forms(root: QWidget) -> None:
    from materials_data_studio.ui.theme import DENSITIES, interface_density

    gap = DENSITIES[interface_density()][1]
    for label in root.findChildren(QLabel):
        label.setWordWrap(True)
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    for combo in root.findChildren(QComboBox):
        fit_combo_contents(combo)
    for slider in root.findChildren(QSlider):
        slider.setMinimumWidth(0)
        slider.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    for form in root.findChildren(QFormLayout):
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        wrap = (QFormLayout.RowWrapPolicy.WrapAllRows if form.property("wrapInspectorRows")
                else QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setRowWrapPolicy(wrap)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(gap)
        form.setProperty("mdsDensityForm", True)
    for layout in root.findChildren(QLayout):
        layout.setSizeConstraint(QLayout.SizeConstraint.SetDefaultConstraint)


def settings_tabs(
    root: QWidget, key: str, sample_scope: str,
    sections: dict[QGroupBox, str] | None = None,
) -> QTabWidget:
    """Move existing cards without changing their controls, signals or state."""
    from materials_data_studio.ui.action_layout import button_role, compact_action

    compact_forms(root)
    icons = {
        "Reset Style": "status_stale", "Reset Branch Style": "status_stale",
        "Clear fit result": "status_cross", "Clear Background": "status_cross",
        "Duplicate": "duplicate", "Edit data…": "rename", "Edit CIF": "rename",
        "Export Analysis Log": "export",
    }
    tabs = QTabWidget()
    tabs.setObjectName("SettingsNavigation")
    tabs.setProperty("historyObserved", True)
    tabs.tabBar().setProperty("navigation", "dialog")
    tabs.tabBar().setExpanding(False)
    tabs.setMinimumWidth(0)
    tabs.setUsesScrollButtons(True)
    layouts: dict[str, QVBoxLayout] = {}
    searches: dict[str, QLineEdit] = {}
    for title in ("Data", "Style", "Analysis", "Export"):
        page = QWidget()
        page.setProperty("sidebarPanel", True)
        page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 4, 4)
        search = QLineEdit()
        search.setPlaceholderText("Find a setting in this category…")
        layout.addWidget(search)
        searches[title] = search
        scroll = QScrollArea()
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(page)
        page_host = QWidget()
        page_host.setProperty("sidebarPanel", True)
        host_layout = QVBoxLayout(page_host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.addWidget(scroll, 1)
        tabs.addTab(page_host, title)
        layouts[title] = layout
    for card in root.findChildren(QGroupBox, options=Qt.FindChildOption.FindDirectChildrenOnly):
        category = (sections or {}).get(card)
        if category is None:
            category = "Export" if card.title() == "Figure Export" else "Data"
        layouts[category].addWidget(card)
        card.setProperty("settingsPage", list(layouts).index(category))
        card.setProperty("settingsKey", key)
        card.setProperty("plotWide", category == "Export")
        card.setProperty("sectionSource", card.title().replace("&&", "&"))
        scope = ("Plot-wide" if category == "Export" else sample_scope if card.property("sampleScope")
                 else "Selected dataset / branch")
        card.setToolTip(scope)
        badge = QLabel(scope)
        badge.setWordWrap(True)
        badge.setProperty("scopeBadge", True)
        card_layout = card.layout()
        if category == "Export" and isinstance(card_layout, QFormLayout):
            # Keep compatibility controls alive for session restoration, but
            # expose one authoritative image-settings dialog rather than two.
            for field in card.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
                if isinstance(field, QAbstractSpinBox) or (isinstance(field, QCheckBox) and field.text() != "Show legend"):
                    card_layout.setRowVisible(field, False)
            description = QLabel("Image size, DPI, transparency and reusable templates are configured in the unified Export dialog.")
            description.setWordWrap(True)
            card_layout.addRow(description)
            configure = QPushButton("Configure / export figure…")
            def open_export(_checked=False, target=card):
                window = target.window()
                callback = getattr(window, "export_figure", None)
                if callable(callback):
                    callback()
            configure.clicked.connect(open_export)
            card_layout.addRow(configure)
        if isinstance(card_layout, QFormLayout):
            card_layout.insertRow(0, badge)
        elif isinstance(card_layout, QVBoxLayout):
            card_layout.insertWidget(0, badge)
        for action in card.findChildren(QPushButton):
            icon = icons.get(action.text())
            if icon:
                compact_action(action, icon, role="stop" if icon == "status_cross" else "tertiary")
            elif action.text().startswith("Apply ") and action.text().endswith(" to All"):
                button_role(action, "link")
        CardCollapse(card)
        searches[category].textChanged.connect(lambda text, target=card: target.setVisible(
            target.property("settingsAvailable") is not False
            and matches_ui_text(text, str(target.property("sectionSource")), section_title(target),
                                *(str(label.property("mdsCaptionSource") or label.text()) for label in target.findChildren(QLabel)))
        ))
    for layout in layouts.values():
        layout.addStretch(1)
    for index, layout in enumerate(layouts.values()):
        is_in_canvas = index == 3 and sections is not None
        tabs.setTabVisible(index, layout.count() > 2 and not is_in_canvas)
    root.deleteLater()
    from materials_data_studio.ui.settings_actions import ExecutionFooter
    for index in range(tabs.count()):
        host = tabs.widget(index)
        if host is None:
            continue
        cards = [card for card in host.findChildren(QGroupBox) if card.property("settingsPage") == index]
        if index == 2:
            footer = ExecutionFooter(cards, host)
            if footer.entries:
                host_layout = host.layout()
                if isinstance(host_layout, QVBoxLayout):
                    host_layout.addWidget(footer)
    return tabs


def install_settings_panel(
    scroll: QScrollArea, root: QWidget, key: str = "workspace", sample_scope: str = "Selected dataset",
    *, sections: dict[QGroupBox, str] | None = None,
) -> None:
    """Keep category navigation reachable while the central plot absorbs resizing."""
    host = QWidget()
    host.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
    layout = QVBoxLayout(host)
    layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
    layout.setContentsMargins(0, 0, 0, 0)
    host.setProperty("sidebarPanel", True)
    heading = QLabel("Inspector")
    heading.setProperty("inspectorHeader", True)
    layout.addWidget(heading)
    selection = QWidget()
    selection.setProperty("sidebarPanel", True)
    selected_layout = QVBoxLayout(selection)
    selected_layout.setContentsMargins(8, 4, 8, 4)
    scope = QLabel("Editing target")
    scope.setProperty("scopeBadge", True)
    selected_layout.addWidget(scope)
    target = QLabel("Select a dataset or branch")
    target.setObjectName("SettingsTarget")
    target.setWordWrap(True)
    target.setTextFormat(Qt.TextFormat.PlainText)
    target.setProperty("mdsLiteralData", True)
    selected_layout.addWidget(target)
    notice = QLabel()
    notice.setObjectName("InspectorSelectionNotice")
    notice.setWordWrap(True)
    notice.setProperty("mdsLiteralData", True)
    notice.hide()
    selected_layout.addWidget(notice)
    layout.addWidget(selection, 1)
    tabs = settings_tabs(root, key, sample_scope, sections)
    tabs.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
    selected_layout.addWidget(tabs, 1)
    # The existing outer shell is a fixed viewport. Only category pages scroll;
    # QScrollArea's widget size-hint negotiation would clip the pinned footer.
    viewport_layout = QVBoxLayout(scroll.viewport())
    viewport_layout.setContentsMargins(0, 0, 0, 0)
    viewport_layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
    viewport_layout.addWidget(host)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    scroll.setMinimumWidth(300)
    scroll.setObjectName("SettingsPanel")


def dataset_context(root: QWidget, enabled) -> None:
    from materials_data_studio.core.models import Dataset
    from materials_data_studio.ui.localization import tr
    dataset = enabled if isinstance(enabled, Dataset) else None
    for label in root.findChildren(QLabel, "SettingsTarget"):
        if dataset is None:
            label.setProperty("mdsLiteralData", False)
            label.setText(tr("Select a dataset or branch"))
            label.setProperty("mdsCaptionSource", "Select a dataset or branch")
            label.setProperty("mdsCaptionRendered", tr("Select a dataset or branch"))
            label.setToolTip("")
        else:
            from pathlib import Path

            from materials_data_studio.ui.action_layout import dataset_subtitle

            label.setProperty("mdsLiteralData", True)
            state = getattr(root, "state", None)
            from materials_data_studio.core.measurement_branches import root_dataset
            parent = root_dataset(state, dataset) if state else dataset
            filename = Path(parent.source_filename).name
            branch = dataset.metadata.get("measurement_branch", {})
            bridge = f"{tr('Bridge')} {branch['bridge']}" if branch.get("bridge") else ""
            detail = " · ".join(dataset_subtitle(dataset, True) or ())
            names = (parent.display_name, filename, bridge, dataset.display_name if dataset is not parent else "", detail)
            text = "\n".join(dict.fromkeys(filter(None, names)))
            label.setText(text)
            label.setToolTip(text)
    for button in root.findChildren(QPushButton):
        source = str(button.property("mdsCaptionSource") or button.text())
        if source.startswith("Import "):
            from materials_data_studio.ui.action_layout import button_role
            button.setProperty("mdsImportAction", True)
            if button.property("buttonRole") != "primary":
                button_role(button, "primary")
    for card in root.findChildren(QGroupBox):
        if card.property("settingsPage") is not None:
            card.setEnabled(bool(enabled) or card.property("plotWide") is True)
    from materials_data_studio.ui.analysis_canvas import set_result_summary
    set_result_summary(root, dataset)


def update_selection_scope(root: QWidget, count: int) -> None:
    from materials_data_studio.ui.localization import tr

    notice = root.findChild(QLabel, "InspectorSelectionNotice")
    settings = root.findChild(QTabWidget, "SettingsNavigation")
    if notice is not None and settings is not None:
        notice.setText(tr("{count} selected. Select one dataset to edit its settings.").format(count=count) if count > 1 else "")
        notice.setVisible(count > 1)
        settings.setEnabled(count <= 1)


def reveal_settings(card: QGroupBox) -> None:
    parent = card.parentWidget()
    while parent is not None:
        if isinstance(parent, QTabWidget) and parent.objectName() == "SettingsNavigation":
            parent.setCurrentIndex(int(card.property("settingsPage") or 0))
            return
        parent = parent.parentWidget()
