"""Application-wide identity and file-format configuration."""

APP_NAME = "Materials Data Studio"
ORGANIZATION_NAME = "Kageyama Lab"
SESSION_EXTENSION = ".mdss"
LEGACY_SESSION_EXTENSIONS = (".mdsession",)
SESSION_SCHEMA_VERSION = 3


DENSITIES = {"compact": (24, 4, 8), "standard": (28, 6, 12), "comfortable": (32, 8, 16)}


DENSITY_SETTING = "appearance/interface_density"


PLOT_THEME_SETTING = "appearance/interactive_plot_theme"
