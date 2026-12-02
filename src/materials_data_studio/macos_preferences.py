"""Read and update persistent preferences from native macOS controls."""

from dataclasses import asdict
from typing import Any

from materials_data_studio.core.settings import create_settings
from materials_data_studio.core.startup_routing import STARTUP_MODES, STARTUP_SETTING
from materials_data_studio.integrations.igor import IGOR_EXECUTABLE_SETTING
from materials_data_studio.plotting.appearance import (
    load_plot_appearance,
    reset_plot_appearance,
    save_plot_appearance,
)
from materials_data_studio.ui.theme import DENSITIES, DENSITY_SETTING, PLOT_THEME_SETTING

THEME_SETTING = "appearance/theme"


def read_preferences() -> dict[str, Any]:
    settings = create_settings()
    theme = str(settings.value(THEME_SETTING, "system"))
    density = str(settings.value(DENSITY_SETTING, "standard"))
    plot_theme = str(settings.value(PLOT_THEME_SETTING, "application"))
    startup = str(settings.value(STARTUP_SETTING, "welcome"))
    return {
        "theme": theme if theme in {"system", "light", "dark"} else "system",
        "density": density if density in DENSITIES else "standard",
        "plotTheme": plot_theme if plot_theme in {"application", "light", "dark"} else "application",
        "startup": startup if startup in STARTUP_MODES else "welcome",
        "igor": str(settings.value(IGOR_EXECUTABLE_SETTING, "")),
        "plot": asdict(load_plot_appearance(settings)),
    }


class PlotPreferenceValues:
    """Provide the shared appearance loader with pending values before saving."""

    def __init__(self, values: dict[str, Any]) -> None:
        self.values = values

    def value(self, key: str) -> Any:
        value: Any = self.values
        for part in key.removeprefix("appearance/plot/").split("/"):
            if not isinstance(value, dict):
                return None
            value = value.get(part)
        return value


def save_preferences(values: dict[str, Any]) -> dict[str, Any]:
    settings = create_settings()
    options = (
        ("theme", THEME_SETTING, {"system", "light", "dark"}),
        ("density", DENSITY_SETTING, DENSITIES),
        ("plotTheme", PLOT_THEME_SETTING, {"application", "light", "dark"}),
        ("startup", STARTUP_SETTING, STARTUP_MODES),
    )
    for field, _, choices in options:
        if not isinstance(values.get(field), str) or values[field] not in choices:
            raise ValueError("Choose a supported setting.")
    igor = values.get("igor")
    plot_values = values.get("plot")
    if not isinstance(igor, str) or not isinstance(plot_values, dict):
        raise ValueError("The settings are incomplete.")
    plot = load_plot_appearance(PlotPreferenceValues(plot_values))
    if asdict(plot) != plot_values:
        raise ValueError("Enter valid values for the plot settings.")
    for field, key, _ in options:
        settings.setValue(key, values[field])
    if igor.strip():
        settings.setValue(IGOR_EXECUTABLE_SETTING, igor.strip())
    else:
        settings.remove(IGOR_EXECUTABLE_SETTING)
    save_plot_appearance(plot, settings)
    return read_preferences()


def reset_preferences() -> dict[str, Any]:
    settings = create_settings()
    for key in (THEME_SETTING, DENSITY_SETTING, PLOT_THEME_SETTING, STARTUP_SETTING,
                IGOR_EXECUTABLE_SETTING):
        settings.remove(key)
    reset_plot_appearance(settings)
    return read_preferences()
