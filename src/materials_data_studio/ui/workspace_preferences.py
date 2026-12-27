"""Shared Preferences entry point for workspaces and the Welcome Screen."""
from __future__ import annotations

from PySide6.QtWidgets import QApplication, QDialog, QFormLayout, QTableView, QWidget

from materials_data_studio.core.settings import create_settings
from materials_data_studio.core.startup_routing import STARTUP_MODES, STARTUP_SETTING, startup_mode
from materials_data_studio.ui.localization import set_language
from materials_data_studio.ui.theme import (
    DENSITIES,
    DENSITY_SETTING,
    PLOT_THEME_SETTING,
    apply_application_theme,
)


def startup_choices():
    from PySide6.QtWidgets import QComboBox

    choices = QComboBox()
    choices.setProperty("mdsTranslateItems", True)
    for value, title in STARTUP_MODES.items():
        choices.addItem(title, value)
    choices.setCurrentIndex(choices.findData(startup_mode()))
    return choices


def show_preferences(parent: QWidget) -> None:
    from materials_data_studio.integrations.igor import IGOR_EXECUTABLE_SETTING
    from materials_data_studio.plotting.appearance import (
        active_plot_appearance,
        reset_plot_appearance,
        save_plot_appearance,
    )
    from materials_data_studio.ui.preferences import PreferencesDialog
    from materials_data_studio.ui.workspace_controller import workspace_controller

    settings = create_settings()
    dialog = PreferencesDialog(
        str(settings.value("appearance/theme", "light")), active_plot_appearance(), parent,
        igor_executable=str(settings.value(IGOR_EXECUTABLE_SETTING, "")),
    )

    def apply_appearance_preferences() -> None:
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            return
        density = str(settings.value(DENSITY_SETTING, "standard"))
        old_density = app.property("materialsDensity")
        app.setProperty("materialsDensity", density)
        app.setProperty("materialsPlotTheme", str(settings.value(PLOT_THEME_SETTING, "application")))
        if old_density != density:
            from materials_data_studio.ui.action_layout import set_result_table_density

            for window in app.topLevelWidgets():
                for form in window.findChildren(QFormLayout):
                    if form.property("mdsDensityForm"):
                        form.setVerticalSpacing(DENSITIES[density][1])
                for table in window.findChildren(QTableView):
                    if table.property("mdsDensityTable"):
                        set_result_table_density(table)

    def apply_theme(theme: str) -> None:
        apply_appearance_preferences()
        settings.setValue("appearance/theme", theme)
        application = QApplication.instance()
        if isinstance(application, QApplication):
            apply_application_theme(application, theme)
        manager = workspace_controller()
        windows = manager.live() if manager is not None else [parent]
        for window in windows:
            refresh = getattr(window, "apply_theme", None)
            if callable(refresh):
                refresh(theme)
            sync_startup = getattr(window, "sync_startup", None)
            if callable(sync_startup):
                sync_startup()

        refresh_shell = getattr(manager, "refresh_shell", None)
        if callable(refresh_shell):
            refresh_shell()

    def reset_defaults() -> None:
        set_language("en")
        settings.remove("appearance/theme")
        settings.remove(IGOR_EXECUTABLE_SETTING)
        settings.remove(STARTUP_SETTING)
        settings.remove(DENSITY_SETTING)
        settings.remove(PLOT_THEME_SETTING)
        reset_plot_appearance(settings)
        apply_theme("light")

    def apply_preferences() -> None:
        from materials_data_studio.ui.updates import set_startup_enabled
        settings.setValue(DENSITY_SETTING, dialog.density.currentData())
        settings.setValue(PLOT_THEME_SETTING, dialog.plot_theme.currentData())
        if dialog.render_engine.currentData():
            settings.setValue("plot/renderEngine", dialog.render_engine.currentData())
        set_startup_enabled(dialog.startup_updates.isChecked())
        settings.setValue(STARTUP_SETTING, dialog.startup.currentData())
        settings.setValue("documents/reuse_instance", dialog.reuse_instance.isChecked())
        set_language(str(dialog.language.currentData()))
        save_plot_appearance(dialog.plot_appearance(), settings)
        executable = dialog.igor_executable_path()
        if executable:
            settings.setValue(IGOR_EXECUTABLE_SETTING, executable)
        else:
            settings.remove(IGOR_EXECUTABLE_SETTING)
        apply_theme(dialog.selected_theme())

    dialog.defaultsReset.connect(reset_defaults)
    dialog.applyRequested.connect(apply_preferences)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        apply_preferences()
    dialog.deleteLater()
