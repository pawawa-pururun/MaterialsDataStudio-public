"""Application and interactive-plot appearance preferences."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from materials_data_studio.plotting.appearance import (
    DEFAULT_PLOT_APPEARANCE,
    PlotAppearance,
    PlotThemeColors,
)
from materials_data_studio.ui.action_layout import button_role, compact_action
from materials_data_studio.ui.file_dialogs import QFileDialog
from materials_data_studio.ui.numeric_inputs import FlexibleDoubleSpinBox
from materials_data_studio.ui.panels import compact_forms
from materials_data_studio.ui.style_inputs import ColorButton
from materials_data_studio.ui.theme import DARK, DENSITY_SETTING, LIGHT, PLOT_THEME_SETTING


class PreferencesDialog(QDialog):
    """Edit persistent theme and the complete interactive-plot appearance."""

    defaultsReset = Signal()
    applyRequested = Signal()

    def __init__(
        self,
        theme: str,
        appearance: PlotAppearance,
        parent: QWidget | None = None,
        *,
        igor_executable: str = "",
        confirm_reset: Callable[[], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Preferences")
        self.resize(700, 680)
        self.setMinimumSize(620, 560)
        self._confirm_reset = confirm_reset or self._ask_reset

        layout = QVBoxLayout(self)
        navigation = QHBoxLayout()
        layout.addLayout(navigation, 1)
        sidebar = QWidget()
        sidebar.setProperty("panelSurface", True)
        sidebar.setFixedWidth(192)
        sidebar_layout = QVBoxLayout(sidebar)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search settings…")
        self.search.setClearButtonEnabled(True)
        sidebar_layout.addWidget(self.search)
        self.categories = QListWidget()
        self.categories.setProperty("preferenceNavigation", True)
        sidebar_layout.addWidget(self.categories, 1)
        navigation.addWidget(sidebar)
        self.plot_tabs = QTabWidget()
        self.plot_tabs.setProperty("sidebarPanel", True)
        self.plot_tabs.tabBar().hide()
        navigation.addWidget(self.plot_tabs, 1)

        from materials_data_studio.core.settings import create_settings
        settings = create_settings()
        appearance_page = QWidget()
        page_layout = QVBoxLayout(appearance_page)
        page_layout.addWidget(QLabel("Application color theme"))
        previews = QHBoxLayout()
        self.theme = QComboBox(appearance_page)
        self.theme.hide()
        theme_buttons = QButtonGroup(appearance_page)
        for title, value in (("Follow system", "system"), ("Light", "light"), ("Dark", "dark")):
            self.theme.addItem(title, value)
            preview = QToolButton()
            preview.setText(title)
            preview.setIcon(self._theme_preview(value))
            preview.setIconSize(QSize(82, 42))
            preview.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            preview.setCheckable(True)
            preview.setProperty("themePreview", True)
            theme_buttons.addButton(preview, self.theme.count() - 1)
            previews.addWidget(preview, 1)
        self.theme.currentIndexChanged.connect(lambda index: theme_buttons.button(index).setChecked(True) if index >= 0 else None)
        theme_buttons.idClicked.connect(self.theme.setCurrentIndex)
        self.theme.setCurrentIndex(self.theme.findData(theme) if self.theme.findData(theme) >= 0 else 1)
        theme_buttons.button(self.theme.currentIndex()).setChecked(True)
        page_layout.addLayout(previews)
        options = QFormLayout()
        self.density = QComboBox()
        self.render_engine = QComboBox()
        self.plot_theme = QComboBox()
        for control, key, choices in (
            (self.density, DENSITY_SETTING, (("Standard", "standard"), ("Compact", "compact"), ("Comfortable", "comfortable"))),
            (self.plot_theme, PLOT_THEME_SETTING, (("Follow application", "application"), ("Light", "light"), ("Dark", "dark"))),
        ):
            control.setProperty("mdsTranslateItems", True)
            for caption, value in choices:
                control.addItem(caption, value)
            control.setCurrentIndex(max(0, control.findData(settings.value(key, choices[0][1]))))
        options.addRow("Interface density", self.density)
        options.addRow("Interactive plot theme", self.plot_theme)
        import sys
        if sys.platform == "win32":
            self.render_engine.setProperty("mdsTranslateItems", True)
            self.render_engine.addItem("Automatic", "auto")
            self.render_engine.addItem("Hardware Accelerated (Direct3D 11)", "d3d11")
            self.render_engine.addItem("Compatibility (PyQtGraph)", "compat")
            index = self.render_engine.findData(settings.value("plot/renderEngine", "d3d11"))
            self.render_engine.setCurrentIndex(index if index >= 0 else 1)
            options.addRow("Rendering Engine", self.render_engine)
            options.addRow(QLabel("Experimental preview · Restart to apply"))
        page_layout.addLayout(options)
        page_layout.addStretch()
        self._add_page("Appearance", appearance_page)

        language_page = QWidget()
        language_form = QFormLayout(language_page)
        self.language = QComboBox()
        self.language.addItem("English", "en")
        self.language.addItem("日本語", "ja")
        self.language.setCurrentIndex(max(0, self.language.findData(str(settings.value("appearance/language", "en")))))
        language_form.addRow("UI language", self.language)
        self._add_page("Language", language_page)
        self._add_elements_tab(appearance)
        self._add_ticks_tab(appearance)
        self._add_text_lines_tab(appearance)

        self._color_buttons: dict[str, dict[str, ColorButton]] = {}
        self._add_color_tab("light", "Light colors", appearance.light)
        self._add_color_tab("dark", "Dark colors", appearance.dark)
        self._add_applications_tab(igor_executable)
        from materials_data_studio.ui.workspace_preferences import startup_choices
        startup_page = QWidget()
        startup_form = QFormLayout(startup_page)
        self.startup = startup_choices()
        startup_form.addRow("On startup", self.startup)
        self._add_page("Startup", startup_page)
        from materials_data_studio.ui.updates import startup_enabled
        update_page = QWidget()
        update_layout = QVBoxLayout(update_page)
        self.startup_updates = QCheckBox("Check for updates at startup")
        self.startup_updates.setChecked(startup_enabled())
        update_layout.addWidget(self.startup_updates)
        check_updates = QPushButton("Check for updates…")
        check_updates.clicked.connect(self._check_updates)
        update_layout.addWidget(check_updates, 0, Qt.AlignmentFlag.AlignLeft)
        update_layout.addStretch()
        self._add_page("Updates", update_page)
        self._setup_categories()

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Reset
            | QDialogButtonBox.StandardButton.Apply
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Ok
        )
        reset_button = self.buttons.button(QDialogButtonBox.StandardButton.Reset)
        if reset_button is not None:
            reset_button.setText("Reset to Defaults")
            reset_button.clicked.connect(self._reset)
        apply_button = self.buttons.button(QDialogButtonBox.StandardButton.Apply)
        if apply_button is not None:
            apply_button.clicked.connect(self.applyRequested.emit)
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            button_role(ok, "primary")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    @staticmethod
    def _theme_preview(value: str) -> QIcon:
        pixmap = QPixmap(164, 84)
        pixmap.setDevicePixelRatio(2)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        tokens = DARK if value == "dark" else LIGHT
        header = DARK if value == "system" else tokens
        painter.fillRect(0, 0, 82, 42, QColor(tokens.background))
        painter.fillRect(0, 0, 82, 7, QColor(header.text if value != "system" else header.background))
        painter.fillRect(21, 10, 58, 29, QColor(tokens.surface))
        painter.fillRect(3, 10, 15, 29, QColor(header.background))
        curve = QPainterPath()
        curve.moveTo(26, 34)
        curve.cubicTo(37, 35, 39, 12, 51, 15)
        curve.cubicTo(62, 17, 64, 30, 74, 30)
        painter.setPen(QPen(QColor(tokens.primary), 1.5))
        painter.drawPath(curve)
        painter.end()
        return QIcon(pixmap)

    def _check_updates(self) -> None:
        from materials_data_studio.ui.updates import controller

        controller().check(self)

    def _setup_categories(self) -> None:
        from materials_data_studio.ui.localization import tr
        from materials_data_studio.ui.panels import matches_ui_text

        self._category_search: list[tuple[QListWidgetItem, tuple[str, ...]]] = []
        groups = (("Application", ("Appearance", "Language", "Startup", "Applications", "Updates")),
                  ("Plotting", ("Elements", "Ticks", "Text & lines", "Light colors", "Dark colors")))
        for group, titles in groups:
            heading = QListWidgetItem(tr(group))
            heading.setFlags(Qt.ItemFlag.NoItemFlags)
            font = heading.font()
            font.setBold(True)
            heading.setFont(font)
            self.categories.addItem(heading)
            for title in titles:
                index = next((i for i in range(self.plot_tabs.count()) if self.plot_tabs.tabText(i).casefold() == title.casefold()), -1)
                if index < 0:
                    continue
                page = self.plot_tabs.widget(index)
                if page is None:
                    continue
                item = QListWidgetItem(tr(title))
                item.setData(Qt.ItemDataRole.UserRole, index)
                self.categories.addItem(item)
                captions = tuple(label.text() for label in page.findChildren(QLabel)) + tuple(
                    control.text() for control in page.findChildren(QCheckBox))
                self._category_search.append((item, (title, *captions)))
        def activate(item: QListWidgetItem | None) -> None:
            if item is not None and isinstance(index := item.data(Qt.ItemDataRole.UserRole), int):
                self.plot_tabs.setCurrentIndex(index)
        def filter_categories(query: str) -> None:
            first = None
            for item, captions in self._category_search:
                matches = matches_ui_text(query, *captions)
                item.setHidden(not matches)
                if matches and first is None:
                    first = item
            current = self.categories.currentItem()
            if first is not None and (current is None or current.isHidden()):
                self.categories.setCurrentItem(first)
        self.categories.currentItemChanged.connect(lambda item, _previous: activate(item))
        self.search.textChanged.connect(filter_categories)
        self.search.returnPressed.connect(lambda: self.categories.setFocus())
        self.categories.setCurrentRow(1)

    def _add_page(self, title: str, content: QWidget) -> None:
        page = QWidget()
        page.setProperty("sidebarPanel", True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 8, 12, 8)
        heading = QLabel(title)
        heading.setProperty("inspectorHeader", True)
        layout.addWidget(heading)
        body = content.layout()
        if body is not None:
            body.setContentsMargins(0, 0, 0, 0)
        for section in content.findChildren(QGroupBox):
            section.setProperty("flatSection", True)
        compact_forms(content)
        layout.addWidget(content)
        layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(page)
        self.plot_tabs.addTab(scroll, title)

    @staticmethod
    def _checked(text: str, value: bool) -> QCheckBox:
        control = QCheckBox(text)
        control.setChecked(value)
        return control

    def _add_elements_tab(self, appearance: PlotAppearance) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        content = QGroupBox("Visible plot elements")
        form = QFormLayout(content)
        self.show_title = self._checked("Show plot title", appearance.show_title)
        self.show_axis_labels = self._checked("Show axis labels", appearance.show_axis_labels)
        self.show_tick_labels = self._checked("Show tick labels", appearance.show_tick_labels)
        self.show_legend = self._checked("Allow legend when enabled", appearance.show_legend)
        self.show_grid = self._checked("Allow grid when enabled", appearance.show_grid)
        self.show_left_axis = self._checked("Show left frame", appearance.show_left_axis)
        self.show_bottom_axis = self._checked("Show bottom frame", appearance.show_bottom_axis)
        self.show_top_axis = self._checked("Show top frame", appearance.show_top_axis)
        self.show_right_axis = self._checked("Show right frame", appearance.show_right_axis)
        for control in (
            self.show_title,
            self.show_axis_labels,
            self.show_tick_labels,
            self.show_legend,
            self.show_grid,
            self.show_left_axis,
            self.show_bottom_axis,
            self.show_top_axis,
            self.show_right_axis,
        ):
            form.addRow(control)
        layout.addWidget(content)
        layout.addStretch(1)
        self._add_page("Elements", page)

    def _add_ticks_tab(self, appearance: PlotAppearance) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        visibility = QGroupBox("Tick visibility")
        visibility_form = QFormLayout(visibility)
        self.show_major_ticks = self._checked("Show major ticks", appearance.show_major_ticks)
        self.show_minor_ticks = self._checked("Show minor ticks", appearance.show_minor_ticks)
        visibility_form.addRow(self.show_major_ticks)
        visibility_form.addRow(self.show_minor_ticks)
        layout.addWidget(visibility)

        spacing = QGroupBox("Fixed spacing (0 = automatic)")
        spacing_form = QFormLayout(spacing)
        self.x_major_tick_interval = self._interval_control(appearance.x_major_tick_interval)
        self.x_minor_tick_interval = self._interval_control(appearance.x_minor_tick_interval)
        self.y_major_tick_interval = self._interval_control(appearance.y_major_tick_interval)
        self.y_minor_tick_interval = self._interval_control(appearance.y_minor_tick_interval)
        spacing_form.addRow("X major interval", self.x_major_tick_interval)
        spacing_form.addRow("X minor interval", self.x_minor_tick_interval)
        spacing_form.addRow("Y major interval", self.y_major_tick_interval)
        spacing_form.addRow("Y minor interval", self.y_minor_tick_interval)
        layout.addWidget(spacing)
        note = QLabel(
            "Automatic spacing adapts to zoom. Fixed intervals use the displayed linear axis units; "
            "logarithmic axes retain automatic spacing."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        self._add_page("Ticks", page)

    def _add_text_lines_tab(self, appearance: PlotAppearance) -> None:
        page = QWidget()
        form = QFormLayout(page)
        from PySide6.QtGui import QFontDatabase

        families = QFontDatabase.families()
        self.axis_label_font = QComboBox()
        self.tick_label_font = QComboBox()
        for box, family in ((self.axis_label_font, appearance.axis_label_font),
                            (self.tick_label_font, appearance.tick_label_font)):
            box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(10)
            box.setProperty("mdsLiteralData", True)
            box.addItems(sorted(set(families) | {family, "Arial"}, key=str.casefold))
            box.setCurrentText(family)
        self.axis_label_font_size = self._integer_control(6, 32, appearance.axis_label_font_size)
        self.title_font_size = self._integer_control(6, 32, appearance.title_font_size)
        self.tick_label_font_size = self._integer_control(6, 32, appearance.tick_label_font_size)
        self.legend_font_size = self._integer_control(6, 32, appearance.legend_font_size)
        self.frame_width = self._decimal_control(0.25, 6.0, appearance.frame_width, " pt")
        self.tick_width = self._decimal_control(0.25, 6.0, appearance.tick_width, " pt")
        self.tick_length = self._decimal_control(0.0, 30.0, appearance.tick_length, " px")
        self.minor_tick_length = self._decimal_control(
            0.0, 30.0, appearance.minor_tick_length, " px"
        )
        self.grid_width = self._decimal_control(0.1, 6.0, appearance.grid_width, " pt")
        self.grid_opacity = self._decimal_control(0.0, 1.0, appearance.grid_opacity, "")
        form.addRow("Title size", self.title_font_size)
        form.addRow("Axis-label font", self.axis_label_font)
        form.addRow("Axis-label size", self.axis_label_font_size)
        form.addRow("Tick-label font", self.tick_label_font)
        form.addRow("Tick-label size", self.tick_label_font_size)
        form.addRow("Legend size", self.legend_font_size)
        form.addRow("Frame width", self.frame_width)
        form.addRow("Tick width", self.tick_width)
        form.addRow("Major-tick length", self.tick_length)
        form.addRow("Minor-tick length", self.minor_tick_length)
        form.addRow("Grid width", self.grid_width)
        form.addRow("Grid opacity", self.grid_opacity)
        self._add_page("Text & lines", page)

    @staticmethod
    def _integer_control(minimum: int, maximum: int, value: int) -> QSpinBox:
        control = QSpinBox()
        control.setRange(minimum, maximum)
        control.setSuffix(" pt")
        control.setValue(value)
        return control

    @staticmethod
    def _decimal_control(
        minimum: float, maximum: float, value: float, suffix: str
    ) -> FlexibleDoubleSpinBox:
        control = FlexibleDoubleSpinBox()
        control.setRange(minimum, maximum)
        control.setDecimals(2)
        control.setSingleStep(0.25)
        control.setSuffix(suffix)
        control.setValue(value)
        return control

    @staticmethod
    def _interval_control(value: float) -> FlexibleDoubleSpinBox:
        control = FlexibleDoubleSpinBox()
        control.setRange(0.0, 1.0e12)
        control.setDecimals(6)
        control.setSingleStep(0.1)
        control.setSpecialValueText("Automatic")
        control.setValue(value)
        return control

    def _add_color_tab(self, key: str, title: str, colors: PlotThemeColors) -> None:
        page = QWidget()
        form = QFormLayout(page)
        buttons = {
            "background": ColorButton(colors.background),
            "title": ColorButton(colors.title),
            "axis_label": ColorButton(colors.axis_label),
            "tick_label": ColorButton(colors.tick_label),
            "legend_text": ColorButton(colors.legend_text),
            "frame": ColorButton(colors.frame),
            "tick": ColorButton(colors.tick),
            "grid": ColorButton(colors.grid),
            "legend_background": ColorButton(colors.legend_background),
            "legend_border": ColorButton(colors.legend_border),
        }
        labels = {
            "background": "Plot background",
            "title": "Title",
            "axis_label": "Axis labels",
            "tick_label": "Tick labels",
            "legend_text": "Legend text",
            "frame": "Frame",
            "tick": "Ticks",
            "grid": "Grid",
            "legend_background": "Legend background",
            "legend_border": "Legend border",
        }
        for field_name, button in buttons.items():
            form.addRow(labels[field_name], button)
        self._color_buttons[key] = buttons
        self._add_page(title, page)

    def _add_applications_tab(self, igor_executable: str) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        group = QGroupBox("Igor Pro 10")
        form = QFormLayout(group)
        executable_row = QHBoxLayout()
        self.igor_executable = QLineEdit(igor_executable)
        self.igor_executable.setPlaceholderText(
            "Not configured — use the system .h5xp file association"
        )
        self.igor_executable.setClearButtonEnabled(True)
        browse = QPushButton("Browse…")
        compact_action(browse, "folder")
        browse.clicked.connect(self._browse_igor_executable)
        executable_row.addWidget(self.igor_executable, 1)
        executable_row.addWidget(browse)
        form.addRow("Igor executable", executable_row)
        note = QLabel(
            "Select the Igor Pro executable, or its .app bundle on macOS. "
            "If left empty, Send to Igor Pro uses the Windows or macOS .h5xp "
            "association. On Linux, configure a compatible launcher explicitly; "
            "H5XP export remains available without Igor Pro."
        )
        note.setWordWrap(True)
        form.addRow(note)
        layout.addWidget(group)
        from materials_data_studio.core.settings import create_settings
        documents = QGroupBox("MDS document files (.mdss / .mdsg)")
        file_layout = QVBoxLayout(documents)
        self.reuse_instance = self._checked("Open documents in the running MDS",
            bool(create_settings().value("documents/reuse_instance", True, type=bool)))
        file_layout.addWidget(self.reuse_instance)
        restart_note = QLabel("This setting takes effect after restarting MDS.")
        restart_note.setWordWrap(True)
        file_layout.addWidget(restart_note)
        layout.addWidget(documents)
        import sys
        if sys.platform == "win32":
            from materials_data_studio.integrations.windows_files import (
                open_default_apps_settings,
                register_document_types,
            )
            register = QPushButton("Register MDS / open Windows Default Apps")
            def register_files() -> None:
                try:
                    register_document_types()
                    open_default_apps_settings()
                except OSError as exc:
                    QMessageBox.warning(self, "File associations", str(exc))
            register.clicked.connect(register_files)
            file_layout.addWidget(register)
            note = QLabel("Select Materials Data Studio as the default for .mdss, .mdsg, .xy, .ras or .rasx in Windows Settings. Each document type has its own icon.")
            note.setWordWrap(True)
            file_layout.addWidget(note)
        elif sys.platform.startswith("linux"):
            from materials_data_studio.integrations.linux_files import register_document_types
            register = QPushButton("Register MDS document types")
            def register_linux_files() -> None:
                try:
                    register_document_types()
                    QMessageBox.information(self, "File associations", "MDS is registered. Choose it in your file manager's Open With menu.")
                except (OSError, ValueError) as exc:
                    QMessageBox.warning(self, "File associations", str(exc))
            register.clicked.connect(register_linux_files)
            file_layout.addWidget(register)
        layout.addStretch(1)
        self._add_page("Applications", page)

    def _browse_igor_executable(self) -> None:
        import sys
        if sys.platform == "darwin":
            name = QFileDialog.getExistingDirectory(
                self, "Select Igor Pro .app bundle", self.igor_executable.text() or "/Applications",
                QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontUseNativeDialog,
            )
            if name:
                self.igor_executable.setText(name)
            return
        name, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Select Igor Pro Executable",
            self.igor_executable.text(),
            "Igor Pro (Igor64.exe Igor.exe);;Applications (*.exe);;All files (*)"
            if sys.platform == "win32" else "All files (*)",
        )
        if name:
            self.igor_executable.setText(name)

    def selected_theme(self) -> str:
        return str(self.theme.currentData())

    def igor_executable_path(self) -> str:
        return self.igor_executable.text().strip()

    def plot_appearance(self) -> PlotAppearance:
        return PlotAppearance(
            axis_label_font=self.axis_label_font.currentText(),
            tick_label_font=self.tick_label_font.currentText(),
            axis_label_font_size=self.axis_label_font_size.value(),
            title_font_size=self.title_font_size.value(),
            tick_label_font_size=self.tick_label_font_size.value(),
            legend_font_size=self.legend_font_size.value(),
            frame_width=self.frame_width.value(),
            tick_width=self.tick_width.value(),
            tick_length=self.tick_length.value(),
            minor_tick_length=self.minor_tick_length.value(),
            grid_width=self.grid_width.value(),
            grid_opacity=self.grid_opacity.value(),
            show_title=self.show_title.isChecked(),
            show_axis_labels=self.show_axis_labels.isChecked(),
            show_tick_labels=self.show_tick_labels.isChecked(),
            show_legend=self.show_legend.isChecked(),
            show_grid=self.show_grid.isChecked(),
            show_left_axis=self.show_left_axis.isChecked(),
            show_bottom_axis=self.show_bottom_axis.isChecked(),
            show_top_axis=self.show_top_axis.isChecked(),
            show_right_axis=self.show_right_axis.isChecked(),
            show_major_ticks=self.show_major_ticks.isChecked(),
            show_minor_ticks=self.show_minor_ticks.isChecked(),
            x_major_tick_interval=self.x_major_tick_interval.value(),
            x_minor_tick_interval=self.x_minor_tick_interval.value(),
            y_major_tick_interval=self.y_major_tick_interval.value(),
            y_minor_tick_interval=self.y_minor_tick_interval.value(),
            light=self._theme_colors("light"),
            dark=self._theme_colors("dark"),
        )

    def _theme_colors(self, theme: str) -> PlotThemeColors:
        buttons = self._color_buttons[theme]
        return PlotThemeColors(**{name: button.color() for name, button in buttons.items()})

    def _set_controls(self, appearance: PlotAppearance) -> None:
        for field_name in (
            "show_title",
            "show_axis_labels",
            "show_tick_labels",
            "show_legend",
            "show_grid",
            "show_left_axis",
            "show_bottom_axis",
            "show_top_axis",
            "show_right_axis",
            "show_major_ticks",
            "show_minor_ticks",
        ):
            getattr(self, field_name).setChecked(getattr(appearance, field_name))
        for field_name in (
            "axis_label_font_size",
            "title_font_size",
            "tick_label_font_size",
            "legend_font_size",
            "frame_width",
            "tick_width",
            "tick_length",
            "minor_tick_length",
            "grid_width",
            "grid_opacity",
            "x_major_tick_interval",
            "x_minor_tick_interval",
            "y_major_tick_interval",
            "y_minor_tick_interval",
        ):
            getattr(self, field_name).setValue(getattr(appearance, field_name))
        self.axis_label_font.setCurrentText(appearance.axis_label_font)
        self.tick_label_font.setCurrentText(appearance.tick_label_font)
        for theme, colors in (("light", appearance.light), ("dark", appearance.dark)):
            for field_name, button in self._color_buttons[theme].items():
                button.set_color(getattr(colors, field_name))

    def _reset(self) -> None:
        if not self._confirm_reset():
            return
        self.theme.setCurrentIndex(self.theme.findData("light"))
        self.language.setCurrentIndex(self.language.findData("en"))
        self.density.setCurrentIndex(self.density.findData("standard"))
        self.render_engine.setCurrentIndex(self.render_engine.findData("d3d11"))
        self.plot_theme.setCurrentIndex(self.plot_theme.findData("application"))
        self._set_controls(DEFAULT_PLOT_APPEARANCE)
        self.igor_executable.clear()
        self.startup.setCurrentIndex(self.startup.findData("welcome"))
        self.defaultsReset.emit()

    def _ask_reset(self) -> bool:
        return (
            QMessageBox.question(
                self,
                "Reset Preferences",
                "Reset the application theme, plot settings, and external application paths "
                "to defaults?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        )
