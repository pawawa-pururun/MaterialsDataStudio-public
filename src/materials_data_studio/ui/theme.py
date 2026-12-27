"""Centralized light and dark application themes."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from materials_data_studio.config import DENSITIES as DENSITIES
from materials_data_studio.config import DENSITY_SETTING as DENSITY_SETTING
from materials_data_studio.config import PLOT_THEME_SETTING as PLOT_THEME_SETTING
from materials_data_studio.ui.icons import resource_root


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """Reusable visual constants for an application theme."""

    background: str
    surface: str
    control_fill: str
    surface_muted: str
    text: str
    text_muted: str
    border: str
    primary: str
    accent_text: str
    primary_hover: str
    on_primary: str
    danger: str
    selection: str
    hover: str
    success: str
    warning: str
    information: str
    radius: int = 5
    combo_arrow_width: int = 32
    focus_width: int = 2
    spacing: int = 8
    font_pt: int = 10
    control_padding: int = 4
    icon_size: int = 15


BRAND_BLUE = "#2563EB"

LIGHT = ThemeTokens(
    background="#F2F2F2",
    surface="#FFFFFF",
    control_fill="#F9F9F9",
    surface_muted="#F7F9FA",
    text="#18262E",
    text_muted="#57647A",
    border="#D8E0EA",
    primary=BRAND_BLUE,
    accent_text=BRAND_BLUE,
    primary_hover="#1D4ED8",
    on_primary="#FFFFFF",
    danger="#C2413B",
    selection="#DEDEDE",
    hover="#E8E8E8",
    success="#1C6847",
    warning="#7C4D00",
    information="#275D8C",
)
DARK = ThemeTokens(
    background="#1B1F24",
    surface="#22272E",
    control_fill="#272D35",
    surface_muted="#292F37",
    text="#E5E7EB",
    text_muted="#A8B3C7",
    border="#3C4653",
    primary=BRAND_BLUE,
    accent_text="#93B9FF",
    primary_hover="#1D4ED8",
    on_primary="#FFFFFF",
    danger="#B83E3E",
    selection="#101010",
    hover="#171717",
    success="#87D6B0",
    warning="#EDC681",
    information="#9CC9F1",
)


POPUP_ALPHA = 244

def interface_density() -> str:
    app = QApplication.instance()
    value = app.property("materialsDensity") if app is not None else None
    return value if value in DENSITIES else "standard"


def interactive_plot_theme(application_theme: str) -> str:
    app = QApplication.instance()
    value = app.property("materialsPlotTheme") if app is not None else None
    return value if value in {"light", "dark"} else application_theme


def current_theme() -> str:
    app = QApplication.instance()
    return "dark" if app is not None and app.property("materialsTheme") == "dark" else "light"


def resolve_theme(theme: str) -> str:
    if theme == "system":
        return "dark" if QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark else "light"
    return theme if theme in {"light", "dark"} else "light"


def apply_application_theme(app: QApplication, theme: str) -> None:
    """Update native widget roles and QSS only when a theme is requested."""
    from materials_data_studio.core.settings import create_settings
    from materials_data_studio.ui.popup_style import install_popup_style

    install_popup_style(app)
    theme = resolve_theme(theme)
    density = app.property("materialsDensity")
    if density not in DENSITIES:
        settings = create_settings()
        density = str(settings.value(DENSITY_SETTING, "standard"))
        if density not in DENSITIES:
            density = "standard"
        app.setProperty("materialsDensity", density)
        app.setProperty("materialsPlotTheme", str(settings.value(PLOT_THEME_SETTING, "application")))
    stylesheet = style_sheet(theme, density)
    if app.property("materialsTheme") == theme and app.styleSheet() == stylesheet:
        return
    tokens = DARK if theme == "dark" else LIGHT
    palette = QPalette(app.palette())
    for role, color in (
        (QPalette.ColorRole.Window, tokens.background), (QPalette.ColorRole.Base, tokens.surface),
        (QPalette.ColorRole.AlternateBase, tokens.surface_muted), (QPalette.ColorRole.Button, tokens.control_fill),
        (QPalette.ColorRole.WindowText, tokens.text), (QPalette.ColorRole.Text, tokens.text),
        (QPalette.ColorRole.ButtonText, tokens.text), (QPalette.ColorRole.Highlight, tokens.selection),
        (QPalette.ColorRole.HighlightedText, tokens.text), (QPalette.ColorRole.ToolTipBase, tokens.surface),
        (QPalette.ColorRole.ToolTipText, tokens.text), (QPalette.ColorRole.Link, tokens.accent_text),
    ):
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(tokens.text_muted))
    app.setPalette(palette)
    app.setProperty("materialsTheme", theme)
    app.setStyleSheet(stylesheet)


@lru_cache(maxsize=6)
def style_sheet(theme: str, density: str = "standard") -> str:
    """Return the complete QSS for ``light`` or ``dark`` mode."""
    if theme not in {"light", "dark"}:
        raise ValueError("Theme must be 'light' or 'dark'.")
    return theme_style_sheet(DARK if theme == "dark" else LIGHT, density)


def light_style_sheet(tokens: ThemeTokens = LIGHT) -> str:
    """Return the light QSS for backward-compatible callers."""
    return theme_style_sheet(tokens)


def theme_style_sheet(tokens: ThemeTokens, density: str = "standard") -> str:
    """Build the application QSS from centralized tokens."""
    control_height, gap, section_gap = DENSITIES[density]
    height = {"compact": 26, "standard": 32, "comfortable": 36}[density]
    frame = QColor(tokens.border)
    muted = QColor(tokens.text_muted)
    frame.setRgb(
        round(.58 * frame.red() + .42 * muted.red()),
        round(.58 * frame.green() + .42 * muted.green()),
        round(.58 * frame.blue() + .42 * muted.blue()),
    )
    edge = frame.name()

    def mix(foreground: str, fraction: float) -> str:
        base = QColor(tokens.background)
        ink = QColor(foreground)

        def channel(a: int, b: int) -> int:
            return round(a + (b - a) * fraction)

        return QColor(channel(base.red(), ink.red()), channel(base.green(), ink.green()),
                      channel(base.blue(), ink.blue())).name()

    side_input = mix(tokens.surface, .35)
    tray = mix(tokens.text, .05)
    side_edge = mix(tokens.text_muted, .34)
    error = tokens.danger if tokens != DARK else "#FF9A96"
    cursor_icons = resource_root() / "resources/icons/controls"
    mode = "dark" if tokens == DARK else "light"
    chevron = (cursor_icons / f"chevron_{mode}.svg").as_posix()
    up = (cursor_icons / f"chevron_up_{mode}.svg").as_posix()
    down = (cursor_icons / f"chevron_down_{mode}.svg").as_posix()
    check_icon = (cursor_icons / "check_light.svg").as_posix()
    mixed_icon = (cursor_icons / "check_mixed_light.svg").as_posix()
    if tokens == DARK:
        block_colors = {
            "s": ("#1E3A5F", "#DBEAFE", "#3B82F6"),
            "p": ("#174A34", "#DCFCE7", "#22C55E"),
            "d": ("#5A4315", "#FEF3C7", "#F59E0B"),
            "f": ("#5B2347", "#FCE7F3", "#EC4899"),
        }
    else:
        block_colors = {
            "s": ("#DBEAFE", "#1E3A8A", "#93C5FD"),
            "p": ("#DCFCE7", "#14532D", "#86EFAC"),
            "d": ("#FEF3C7", "#78350F", "#FCD34D"),
            "f": ("#FCE7F3", "#831843", "#F9A8D4"),
        }
    block_rules = "\n".join(
        f"""
        QPushButton[elementBlock="{block}"], QLabel[elementBlock="{block}"] {{
            background: {background};
            color: {foreground};
            border: 1px solid {border};
            border-radius: 5px;
            font-weight: 600;
        }}
        """
        for block, (background, foreground, border) in block_colors.items()
    )
    font_rule = 'font-family: "Segoe UI Variable", "Segoe UI";' if sys.platform == "win32" else ""
    return f"""
    * {{
        {font_rule}
        font-size: {tokens.font_pt}pt;
        color: {tokens.text};
    }}
    QMainWindow, QDialog, QWidget#WelcomeContent {{
        background: {tokens.background};
    }}
    QLabel, QCheckBox, QRadioButton {{
        background: transparent;
    }}
    QCheckBox, QRadioButton {{ spacing: 7px; }}
    QCheckBox::indicator, QAbstractItemView::indicator, QGroupBox::indicator, QMenu::indicator:non-exclusive {{
        width: 15px; height: 15px;
        border: 1px solid {tokens.text_muted};
        background: {tokens.control_fill};
        border-radius: 4px;
    }}
    QCheckBox::indicator:hover, QAbstractItemView::indicator:hover, QGroupBox::indicator:hover {{
        border-color: {edge};
    }}
    QCheckBox::indicator:checked, QAbstractItemView::indicator:checked,
    QGroupBox::indicator:checked, QMenu::indicator:non-exclusive:checked {{
        background: {tokens.primary}; border-color: {tokens.primary}; image: url("{check_icon}");
    }}
    QCheckBox::indicator:indeterminate, QAbstractItemView::indicator:indeterminate {{
        background: {tokens.primary}; border-color: {tokens.primary}; image: url("{mixed_icon}");
    }}
    QCheckBox::indicator:disabled:unchecked, QAbstractItemView::indicator:disabled:unchecked,
    QGroupBox::indicator:disabled:unchecked {{
        border-color: {tokens.border}; background: {tokens.surface_muted};
    }}
    QRadioButton::indicator {{
        width: 15px; height: 15px;
        border: 1px solid {tokens.text_muted}; background: {tokens.surface}; border-radius: 8px;
    }}
    QRadioButton::indicator:checked {{
        width: 13px; height: 13px; border: 2px solid {tokens.accent_text};
        background: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0.61 {tokens.accent_text}, stop:0.74 {tokens.surface});
    }}
    QRadioButton::indicator:disabled:unchecked {{ border-color: {tokens.border}; background: {tokens.surface_muted}; }}
    QFrame[card="true"], QGroupBox {{
        background: {tokens.surface};
        border: 1px solid {tokens.border};
        border-radius: {tokens.radius}px;
    }}
    QGroupBox {{
        margin-top: 11px;
        padding: 10px 8px 8px 8px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 26px;
        padding: 0 4px;
    }}
    QToolButton[sectionToggle="true"] {{ border: none; padding: 0; min-height: 16px; background: transparent; }}
    QPushButton[removeDataset="true"]:hover {{ border-color: {tokens.danger}; }}
    QPushButton[panelToggle="true"]:checked {{ background: {tokens.selection}; border-color: {edge}; }}
    QPushButton[destructive="true"] {{ color: {error}; background: transparent; border-color: {error}; }}
    QPushButton[supportAction="true"] {{ margin-top: 8px; }}
    QGroupBox[panelFrame="true"] {{ border: none; background: {tokens.surface}; padding: 4px; }}
    QGroupBox[panelFrame="true"][sidebarPanel="true"] {{
        background: {tokens.background}; padding: 4px;
    }}
    QGroupBox[sidebarPanel="true"]::title {{ left: 4px; padding: 0; }}
    QLabel[sectionHeading="true"] {{
        color: {tokens.accent_text};
        font-weight: 650;
        padding-top: 5px;
    }}
    QLabel[scopeBadge="true"] {{
        color: {tokens.text_muted};
        font-size: 9pt;
        font-weight: 400;
        padding-bottom: 3px;
    }}
    QGroupBox[settingsPage], QGroupBox[flatSection="true"] {{
        background: transparent;
        border: none;
        border-bottom: 1px solid {tokens.border};
        border-radius: 0;
        margin-top: 14px;
        padding: {gap}px 4px {section_gap // 2}px 4px;
    }}
    QGroupBox[settingsPage] {{ margin-top: 0; padding-top: 0; }}
    QGroupBox[stackingControls="true"] {{ margin-top: 0; padding: 0 2px 2px; }}
    QGroupBox[flatSection="true"]::title {{ left: 4px; padding: 0; }}
    QWidget[analysisCanvas="true"] {{ background: {tokens.surface}; }}
    QWidget[figureDesk="true"] {{ background: {tokens.background}; border: 1px solid {tokens.border}; }}
    QWidget[propertySection="true"], QWidget#AnalysisResultsDrawer {{
        border-top: 1px solid {tokens.border};
    }}
    QWidget#AnalysisResultsDrawer QToolButton {{ color: {tokens.accent_text}; }}
    QLabel[inspectorHeader="true"] {{ font-weight: 600; padding: 4px 0; }}
    QFrame[panelSurface="true"], QWidget[panelSurface="true"] {{ background: {tokens.surface}; }}
    QFrame[toolbarSurface="true"] {{ background: {tokens.background}; border: none; }}
    QDockWidget::title {{
        background: {tokens.surface_muted};
        padding: 5px 8px;
        font-weight: 600;
    }}
    QLabel[dropHint="true"] {{
        color: {tokens.text_muted};
        background: {tokens.surface_muted};
        border: 1px dashed {tokens.border};
        border-radius: 4px;
        padding: 8px;
    }}
    QPushButton, QToolButton {{
        background: {tokens.control_fill};
        border: 1px solid {edge};
        border-radius: {tokens.radius}px;
        padding: 3px 7px;
        min-height: 18px;
    }}
    QPushButton:hover, QToolButton:hover {{
        border-color: {edge};
        background: {tokens.hover};
    }}
    QToolButton[statusIcon="true"] {{
        background: transparent; border-color: transparent; padding: 1px 3px;
    }}
    QToolButton[statusIcon="true"]:hover {{ background: {tokens.hover}; }}
    QToolButton[statusIcon="true"]:focus {{ border-color: {edge}; }}
    QPushButton:focus, QToolButton:focus, QLineEdit:focus, QComboBox:focus,
    QSpinBox:focus, QDoubleSpinBox:focus, QListWidget:focus,
    QPlainTextEdit:focus, QTextEdit:focus, QTreeView:focus, QTableView:focus {{
        border-color: {edge};
    }}
    QPushButton:default {{ border: 2px solid {edge}; padding: 3px 8px; }}
    QPushButton:disabled, QToolButton:disabled {{
        color: {tokens.text_muted};
        background: {tokens.surface_muted};
        border-color: {tokens.border};
    }}
    QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {{
        color: {tokens.text_muted}; background: {tokens.surface_muted};
    }}
    QPushButton[primary="true"] {{
        background: {tokens.primary};
        border-color: {tokens.primary};
        color: {tokens.on_primary};
        font-weight: 600;
    }}
    QPushButton[primary="true"]:hover {{
        background: {tokens.primary_hover};
        color: {tokens.on_primary};
    }}
    #WelcomeContent QLabel[welcomeRole="product"] {{
        font-size: 19pt; font-weight: 600;
    }}
    #WelcomeContent QLabel[welcomeRole="workspace"] {{
        font-size: 13pt; font-weight: 600;
    }}
    #WelcomeContent QLabel[welcomeRole="section"] {{
        font-size: 11pt; font-weight: 600;
    }}
    #WelcomeContent QLabel[welcomeRole="muted"],
    #WelcomeContent QLabel[welcomeRole="version"] {{
        color: {tokens.text_muted};
    }}
    #WelcomeContent QLabel[welcomeRole="version"] {{
        font-size: 9pt; padding-top: 3px;
    }}
    QFrame#WelcomeWorkspace, QStackedWidget#WelcomeRecent {{
        background: {tokens.surface};
        border: 1px solid {tokens.border};
        border-radius: 5px;
    }}
    QWidget#WelcomeRecentEmpty {{ background: transparent; }}
    QListWidget#WelcomeRecentList {{
        background: transparent;
        border: none;
        border-radius: 5px;
    }}
    #WelcomeContent QPushButton[welcomeQuiet="true"] {{
        background: transparent; border-color: transparent;
    }}
    #WelcomeContent QPushButton[welcomeQuiet="true"]:hover {{
        background: {tokens.hover}; border-color: {tokens.border};
    }}
    #WelcomeContent QPushButton[welcomeQuiet="true"]:focus {{
        border-color: {edge};
    }}
    #WelcomeContent QPushButton:pressed {{
        background: {tokens.selection};
    }}
    #WelcomeContent QPushButton[primary="true"]:pressed {{
        background: {tokens.primary_hover}; border-color: {tokens.text};
    }}
    #WelcomeContent QPushButton[primary="true"]:focus {{
        border-color: {tokens.on_primary};
    }}
    #WelcomeContent QPushButton:disabled {{
        background: {tokens.surface_muted};
        color: {tokens.text_muted};
        border-color: {tokens.border};
    }}
    QPushButton[buttonRole="tertiary"], QToolButton[workspaceButton="true"] {{
        background: transparent; border-color: transparent;
    }}
    QPushButton[buttonRole="tertiary"]:hover, QToolButton[workspaceButton="true"]:hover {{
        background: {tokens.hover}; border-color: {tokens.border};
    }}
    QPushButton[buttonRole="tertiary"]:focus, QToolButton[workspaceButton="true"]:focus {{
        border-color: {edge};
    }}

    QPushButton[buttonRole="link"] {{
        background: transparent; border-color: transparent; color: {tokens.accent_text};
        padding-left: 0; text-align: left;
    }}
    QPushButton[buttonRole="link"]:hover {{ background: {tokens.hover}; }}
    QPushButton[buttonRole="link"]:focus {{ border-color: {edge}; }}
    QPushButton[buttonRole="link"]:disabled {{ color: {tokens.text_muted}; }}
    QPushButton[sidebarIcon="true"][buttonRole="stop"] {{ padding: 2px; min-width: 18px; }}
    QTabWidget[flatTabs="true"]::pane {{ background: {tokens.background}; border: none; }}
    QLabel[feedbackLevel="success"] {{ color: {tokens.success}; }}
    QLabel[feedbackLevel="warning"] {{ color: {tokens.warning}; }}
    QLabel[feedbackLevel="error"] {{ color: {error}; }}
    QLabel[feedbackLevel="information"] {{ color: {tokens.information}; }}
    QLabel[feedbackLevel="empty"] {{ color: {tokens.text_muted}; }}
    QAbstractItemView {{ selection-color: {tokens.text}; selection-background-color: {tokens.selection}; }}
    QTableView::item:selected, QTreeView::item:selected, QListView::item:selected {{
        background: {tokens.selection}; color: {tokens.text};
    }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget, QTableView,
    QPlainTextEdit, QTextEdit, QTreeView {{
        background: {tokens.surface};
        border: 1px solid {tokens.border};
        border-radius: 4px;
        padding: 4px;
        selection-background-color: {tokens.selection};
        selection-color: {tokens.text};
    }}
    QLineEdit, QComboBox, QAbstractSpinBox, QPlainTextEdit, QTextEdit {{
        background: {tokens.control_fill};
    }}
    /* Text ranges must remain distinct from the focused field's gray fill. */
    QLineEdit, QAbstractSpinBox, QComboBox:editable, QPlainTextEdit, QTextEdit {{
        selection-background-color: {tokens.accent_text};
        selection-color: {tokens.background if mode == "dark" else tokens.on_primary};
    }}
    QComboBox {{ combobox-popup: 0; }}
    QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{
        min-height: {height - 8}px; border: 1px solid {edge};
        background: {tokens.surface}; border-radius: {tokens.radius}px; padding: 3px 7px;
    }}
    QComboBox {{ padding-right: {tokens.combo_arrow_width + 5}px; }}
    QSpinBox, QDoubleSpinBox {{ padding: 2px 25px 2px 7px; min-height: {height - 9}px; }}
    QAbstractSpinBox QLineEdit, QComboBox QLineEdit, QAbstractItemView QLineEdit {{
        min-height: 0; padding: 0; background: transparent; border: none;
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding; subcontrol-position: center right; width: {tokens.combo_arrow_width - 1}px;
        border-left: 1px solid {tokens.border}; background: {tokens.surface_muted};
        border-top-right-radius: 4px; border-bottom-right-radius: 4px;
    }}
    QComboBox::down-arrow {{ image: url("{chevron}"); width: 12px; height: 8px; }}
    QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
        subcontrol-origin: padding; width: 21px; border: none;
        border-left: 1px solid {tokens.border}; background: {tokens.surface_muted};
    }}
    QAbstractSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 4px; }}
    QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 4px; }}
    QAbstractSpinBox::up-arrow {{ image: url("{up}"); width: 10px; height: 6px; }}
    QAbstractSpinBox::down-arrow {{ image: url("{down}"); width: 10px; height: 6px; }}
    QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover,
    QComboBox::drop-down:hover {{ background: {tokens.hover}; }}
    QPushButton {{ min-height: {height - 8}px; }}
    QPushButton:default {{ padding: 2px 8px; }}
    QLineEdit[sideField="true"], QComboBox[sideField="true"], QAbstractSpinBox[sideField="true"] {{
        background: {side_input};
    }}
    QComboBox[sideField="true"]::drop-down, QAbstractSpinBox[sideField="true"]::up-button,
    QAbstractSpinBox[sideField="true"]::down-button {{ background: {tray}; }}
    QPushButton[sideField="true"] {{ background: {tray}; border-color: {side_edge}; }}
    QLineEdit:hover:enabled, QAbstractSpinBox:hover:enabled, QComboBox:hover:enabled {{ background: {tokens.hover}; }}
    QTabBar QToolButton {{ padding: 2px 4px; min-height: 16px; }}
    QToolButton[disclosureHeading="true"] {{
        background: transparent; border: 1px solid transparent;
        color: {tokens.text}; font-weight: 650; padding: 3px 4px;
    }}
    QToolButton[disclosureHeading="true"]:hover {{ background: {tokens.hover}; }}

    QTabWidget[plotModeTabs="true"]::pane, QTabWidget[analysisWorkspaceTabs="true"]::pane {{ border: 0; margin: 0; padding: 0; }}
    QWidget[plotHeader="true"], QWidget[plotReview="true"],
    QWidget[plotReview="true"] QTabWidget::pane, QWidget[plotReview="true"] QTabBar,
    QWidget[plotReview="true"] QPlainTextEdit, QWidget[plotReviewPage="true"] {{
        background: {tokens.control_fill};
    }}
    QDialog#InteractiveExportDialog, QDialog#InteractiveExportDialog QTabWidget::pane,
    QDialog#InteractiveExportDialog QTabBar, QDialog#InteractiveExportDialog QListWidget {{
        background: {tokens.background};
    }}
    QToolButton[plotToolbar="true"]::menu-indicator {{ image: none; width: 0; height: 0; }}
    QToolButton[plotToolbar="true"], QToolButton[plotToolbar="true"]:disabled {{
        background: transparent; border: 1px solid transparent; min-height: 19px; padding: 2px 4px;
    }}
    QToolButton[plotToolbar="true"]:hover {{ background: {tokens.hover}; }}
    QToolButton[plotToolbar="true"]:checked {{ background: {tokens.selection}; }}
    QToolButton[plotToolbar="true"]:focus {{ border-color: {edge}; }}
    QToolButton[panelToggle="true"]:checked {{
        background: {tokens.selection}; border-color: {edge};
    }}
    QToolButton[panelToggle="true"]::menu-indicator {{ image: none; width: 0; }}
    QToolButton[modeSelector="true"]::menu-indicator {{
        image: url("{chevron}"); width: 12px; height: 8px;
        subcontrol-origin: padding; subcontrol-position: right center; right: 5px;
    }}
    QToolButton[menuOnly="true"]::menu-indicator, QToolButton[workspaceButton="true"]::menu-indicator {{
        image: none; width: 0;
    }}
    QToolButton[sectionToggle="true"]::menu-indicator {{ image: none; }}
    QTreeView::item {{ min-height: {control_height - 4}px; padding: 1px 3px; }}
    QTableView::item {{ padding: {gap // 2}px 5px; }}
    QHeaderView::section:vertical {{ min-height: {control_height - 4}px; }}
    QTabBar[navigation="inspector"]::tab {{ padding: 5px 7px; }}
    QListWidget[preferenceNavigation="true"] {{ border: none; }}
    QToolButton[themePreview="true"] {{ min-height: 58px; }}
    QToolButton[themePreview="true"]:checked {{ border: 2px solid {edge}; background: {tokens.selection}; }}
    QTextBrowser#CommandOutput, QLineEdit#CommandInput {{ font-family: Consolas, monospace; }}
    QTreeView::item:selected {{ background: {tokens.selection}; color: {tokens.text}; }}
    QTreeView::item:hover:!selected {{ background: {tokens.hover}; }}
    QTableView::item:selected {{ background: {tokens.selection}; color: {tokens.text}; }}
    QMenu {{
        background: transparent; color: {tokens.text};
        border: 1px solid transparent; padding: 5px;
    }}
    QWidget[mdsChoicePopup="true"] QAbstractItemView, QComboBox QAbstractItemView {{
        background: transparent; color: {tokens.text};
        border: none; padding: 0; outline: 0;
        selection-color: {tokens.text}; selection-background-color: {tokens.selection};
    }}
    QComboBox QAbstractItemView::item {{
        background: transparent; border-radius: 5px; padding: 4px 7px; min-height: 19px;
    }}
    QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover {{
        background: {tokens.selection}; color: {tokens.text};
    }}
    QDialog#PlotColorDialog, QDialog#PlotColorDialog QTabWidget::pane {{
        background: {tokens.background}; color: {tokens.text}; border: none;
    }}
    QDialog#PlotColorDialog QTabBar,
    QDialog#PlotColorDialog QTabBar::tab,
    QDialog#PlotColorDialog QTabBar::tab:selected,
    QDialog#PlotColorDialog QTabBar::tab:hover:!selected {{
        background: {tokens.background};
    }}
    QWidget[popupForm="true"], QWidget[popupForm="true"] QFrame {{
        background: transparent; border: none;
    }}
    QGroupBox[popupForm="true"] {{ padding: 0; }}
    QWidget[popupForm="true"] QLineEdit, QWidget[popupForm="true"] QComboBox,
    QWidget[popupForm="true"] QAbstractSpinBox {{
        min-height: 20px; padding: 1px 4px;
    }}
    QWidget[popupForm="true"] QAbstractSpinBox QLineEdit,
    QWidget[popupForm="true"] QComboBox QLineEdit {{ padding: 0; min-height: 0; }}
    QMenu[modeChoices="true"]::indicator:non-exclusive {{
        width: 6px; height: 6px; border: none; border-radius: 3px;
        background: transparent; image: none;
    }}
    QMenu[modeChoices="true"]::indicator:non-exclusive:checked {{ background: {tokens.text_muted}; }}
    QMenu::item {{ border-radius: 5px; padding: 5px 22px 5px 12px; }}
    QMenu::item:disabled {{ color: {tokens.text_muted}; }}
    QMenu::separator {{ height: 1px; background: {tokens.border}; margin: 4px 8px; }}
    QProgressBar {{ background: {tokens.surface_muted}; border: 1px solid {tokens.border}; border-radius: 3px; text-align: center; }}
    QProgressBar::chunk {{ background: {tokens.primary}; }}
    QTableView {{
        alternate-background-color: {tokens.surface_muted};
        gridline-color: {tokens.border};
    }}
    QListWidget::item {{
        border-radius: 3px;
        padding: 4px 5px;
    }}
    QListWidget::item:hover {{
        background: {tokens.hover};
    }}
    QListWidget::item:selected {{
        background: {tokens.selection};
        color: {tokens.text};
    }}
    QHeaderView::section {{
        background: {tokens.surface_muted};
        color: {tokens.text};
        border: none;
        border-right: 1px solid {tokens.border};
        border-bottom: 1px solid {tokens.border};
        padding: 6px;
        font-weight: 600;
    }}
    QTableWidget[fitResultTable="true"] QHeaderView::section {{ padding: 4px 5px; }}
    QScrollArea, QAbstractScrollArea {{
        background: {tokens.surface};
        color: {tokens.text};
    }}
    QWidget[sidebarPanel="true"], QScrollArea[sidebarPanel="true"],
    QWidget[sidebarPanel="true"] QScrollArea, QWidget[sidebarPanel="true"] QTabBar,
    QTabWidget[sidebarPanel="true"]::pane, QWidget[sidebarPanel="true"] QTabWidget::pane,
    QTreeView[sidebarNavigation="true"], QListWidget[sidebarNavigation="true"] {{
        background: {tokens.background};
    }}
    QTreeView[sidebarNavigation="true"], QListWidget[sidebarNavigation="true"] {{
        border: none; padding: 0;
    }}
    QPushButton[sidebarIcon="true"][buttonRole="tertiary"] {{
        padding: 2px; min-width: 18px;
    }}
    QWidget[sidebarSeparator="true"] {{ border-top: 1px solid {tokens.border}; }}
    QMenuBar {{ background: {tokens.background}; color: {tokens.text}; border: none; }}
    QMenuBar::item {{
        padding: 5px 9px;
        border-radius: 3px;
    }}
    QMenuBar::item:selected {{
        background: {tokens.hover};
    }}
    QMenu::item:selected {{
        background: {tokens.selection};
    }}
    QToolTip {{
        background: {tokens.surface_muted};
        color: {tokens.text};
        border: 1px solid {tokens.border};
    }}
    QTabWidget::pane {{
        border: none;
        background: {tokens.surface};
    }}
    QTabBar {{
        background: {tokens.surface};
        border-bottom: 1px solid {tokens.border};
        qproperty-drawBase: 0;
    }}
    QTabBar::tab {{
        background: transparent;
        padding: 7px 12px;
        margin-right: 3px;
        border: none;
        border-bottom: 2px solid transparent;
        color: {tokens.text_muted};
    }}
    QTabBar::tab:selected {{
        background: transparent;
        color: {tokens.accent_text};
        font-weight: 600;
        border-bottom-color: {tokens.primary};
    }}
    QTabBar::tab:hover:!selected {{
        background: {tokens.hover};
        color: {tokens.text};
    }}
    QTabBar[navigation="primary"]::tab {{
        padding: 11px 26px 9px 26px;
        border-bottom-width: 3px;
        font-size: 10.5pt;
    }}
    QTabBar[navigation="mode"]::tab,
    QTabBar[navigation="plot"]::tab {{
        background: {tokens.surface_muted};
        border: 1px solid {tokens.border};
        border-radius: 5px;
        padding: 6px 15px;
        margin: 4px 3px 5px 0;
    }}
    QTabBar[navigation="mode"]::tab:selected,
    QTabBar[navigation="plot"]::tab:selected {{
        background: {tokens.primary};
        border-color: {tokens.primary};
        color: {tokens.on_primary};
    }}
    QTabBar[navigation="dialog"]::tab {{
        padding: 7px 16px;
    }}
    QToolBar {{
        background: {tokens.background};
        border: none;
        spacing: 3px;
        padding: 2px 5px;
    }}
    QToolBar#DrawingToolbar {{ border-right: 1px solid {tokens.border}; }}
    QToolBar#DrawingToolbar QToolButton:checked {{
        background: {tokens.selection}; border: 1px solid {edge}; padding: 0;
    }}
    QToolBar QToolButton {{
        background: transparent;
        border: none;
        padding: 1px;
        margin: 0 1px;
        border-radius: 4px;
    }}
    QToolBar QToolButton:hover {{
        background: {tokens.hover};
        border: none;
    }}
    QToolBar QToolButton:pressed {{
        background: {tokens.selection};
        border: none;
    }}
    QToolBar QToolButton:focus {{
        background: {tokens.selection}; border: 1px solid {edge}; padding: 0;
    }}
    QPushButton[primary="true"]:disabled, QPushButton[danger="true"]:disabled {{
        color: {tokens.text_muted}; background: {tokens.surface_muted}; border-color: {tokens.border};
    }}
    QToolBar QToolButton[modeSelector="true"] {{ padding: 3px 22px 3px 7px; }}
    QToolBar QToolButton[modeSelector="true"] {{
        background: {tokens.selection}; border: 1px solid {edge};
        color: {tokens.text}; font-weight: 650;
    }}
    QToolBar QToolButton[menuOnly="true"] {{ padding: 3px 7px; }}
    QToolBar QToolButton[modeSelector="true"]:hover {{ background: {tokens.hover}; }}
    QToolBar QToolButton:disabled {{
        background: transparent;
        border: none;
    }}
    QStatusBar {{ background: {tokens.background}; border: none; }}
    QStatusBar::item {{ border: none; }}
    QStatusBar#MaterialsAnalysisStatus {{ max-height: 20px; }}
    QSplitter[diffractionResults="true"] QWidget#AnalysisResultsDrawer QTabWidget::pane,
    QSplitter[diffractionResults="true"] QWidget#AnalysisResultsDrawer QTabBar,
    QSplitter[diffractionResults="true"] QWidget#AnalysisResultsDrawer QTabBar::tab,
    QSplitter[diffractionResults="true"] QWidget#AnalysisResultsDrawer QStackedWidget,
    QSplitter[diffractionResults="true"] QWidget#AnalysisResultsDrawer QTableWidget,
    QSplitter[diffractionResults="true"] QWidget#AnalysisResultsDrawer QPlainTextEdit {{
        background: {tokens.control_fill};
    }}
    QSplitter[diffractionResults="true"]::handle:vertical {{
        background: {tokens.control_fill};
    }}
    QSplitter::handle {{
        background: transparent;
        width: 7px;
        height: 7px;
    }}
    QSlider::groove:horizontal {{
        height: 4px;
        background: {tokens.border};
        border-radius: 2px;
    }}
    QSlider::sub-page:horizontal {{
        background: {tokens.primary};
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        width: 14px;
        margin: -5px 0;
        background: {tokens.surface};
        border: 2px solid {edge};
        border-radius: 7px;
    }}
    QScrollBar:vertical {{
        width: 10px;
        background: transparent;
        margin: 1px;
    }}
    QScrollBar::handle:vertical {{
        min-height: 28px;
        background: {tokens.border};
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {tokens.text_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QScrollBar:horizontal {{
        height: 10px;
        background: transparent;
        margin: 1px;
    }}
    QScrollBar::handle:horizontal {{
        min-width: 28px;
        background: {tokens.border};
        border-radius: 4px;
    }}
    QScrollBar::handle:horizontal:hover {{
        background: {tokens.text_muted};
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0;
    }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: transparent;
    }}
    QPushButton:pressed:enabled, QToolButton:pressed:enabled {{ background: {tokens.selection}; color: {tokens.text}; }}
    QPushButton[primary="true"]:pressed:enabled {{ background: {tokens.primary_hover}; color: white; }}
    QPushButton[primary="true"]:disabled, QToolButton:disabled, QAbstractSpinBox:disabled,
    QComboBox:disabled, QLineEdit:disabled {{
        background: {tokens.surface_muted}; color: {tokens.text_muted}; border-color: {tokens.border};
    }}
    QCheckBox:disabled, QRadioButton:disabled {{ color: {tokens.text_muted}; }}
    QCheckBox::indicator:disabled:checked, QCheckBox::indicator:disabled:indeterminate,
    QAbstractItemView::indicator:disabled:checked {{ background: {tokens.text_muted}; border-color: {tokens.text_muted}; }}
    QRadioButton::indicator:checked:disabled {{ background: {tokens.text_muted}; border-color: {tokens.text_muted}; }}
    QCheckBox::indicator:focus, QRadioButton::indicator:focus, QRadioButton::indicator:hover {{
        border: 2px solid {edge};
    }}
    QLineEdit:focus:enabled, QComboBox:focus:enabled, QAbstractSpinBox:focus:enabled {{
        background: {tokens.selection}; border-color: {tokens.text_muted};
    }}
    QAbstractSpinBox QLineEdit:focus:enabled, QAbstractSpinBox QLineEdit:hover:enabled,
    QComboBox QLineEdit:focus:enabled, QComboBox QLineEdit:hover:enabled {{ background: transparent; }}
    QPushButton:focus:enabled, QToolButton:focus:enabled {{ background: {tokens.hover}; }}
    QPushButton[primary="true"]:focus:enabled {{ background: {tokens.primary_hover}; }}
    QPushButton[sideField="true"]:hover:enabled:!pressed {{
        background: {mix(tokens.surface, .65) if tokens == LIGHT else mix(tokens.text, .12)};
    }}
    QPushButton[sideField="true"]:disabled {{ background: {tokens.surface_muted}; border-color: {tokens.border}; }}
    QComboBox[sideField="true"]::drop-down:hover, QAbstractSpinBox[sideField="true"]::up-button:hover,
    QAbstractSpinBox[sideField="true"]::down-button:hover {{ background: {tokens.selection}; }}
    QDialogButtonBox QPushButton, QMessageBox QPushButton {{ min-width: 60px; }}
    QAbstractItemView[datasetVisibility="true"]::indicator:checked,
    QAbstractItemView[datasetVisibility="true"]::indicator:unchecked {{
        width: 18px; height: 18px; border: none; background: transparent;
        image: url("{(cursor_icons / f'eye_off_{mode}.svg').as_posix()}");
    }}
    QAbstractItemView[datasetVisibility="true"]::indicator:checked {{
        image: url("{(cursor_icons / f'eye_{mode}.svg').as_posix()}");
    }}
    QToolButton[disclosureHeading="true"]:focus {{ border-color: transparent; background: {tokens.selection}; }}
    QLineEdit[inputError="true"]:enabled, QAbstractSpinBox[inputError="true"]:enabled, QComboBox[inputError="true"]:enabled {{
        border-color: {error};
    }}
    QPushButton[buttonRole="stop"]:enabled, QPushButton[buttonRole="delete"]:enabled,
    QPushButton[danger="true"]:enabled, QPushButton[removeDataset="true"]:enabled {{
        background: transparent; color: {error}; border-color: {error};
    }}
    QPushButton[buttonRole="stop"]:hover:enabled, QPushButton[buttonRole="delete"]:hover:enabled,
    QPushButton[danger="true"]:hover:enabled, QPushButton[removeDataset="true"]:hover:enabled {{
        background: {tokens.hover};
    }}
    QPushButton::menu-indicator {{ image: url("{chevron}"); width: 11px; height: 8px;
        subcontrol-position: center right; right: 6px; }}
    QToolButton[splitAction="true"] {{ padding: 3px 38px 3px 9px; min-height: {height - 8}px; }}
    QToolButton[splitAction="true"]::menu-button {{
        width: 30px; border-left: 1px solid {tokens.border}; subcontrol-position: center right;
    }}
    QToolButton[splitAction="true"]::menu-arrow {{ image: url("{chevron}"); width: 11px; height: 8px; }}
    QToolButton[splitAction="true"]::menu-button:hover {{ background: {tokens.hover}; }}
    QWidget[segmented="true"] {{ border: 1px solid {tokens.border}; border-radius: 6px; background: {tokens.surface_muted}; }}
    QPushButton[segment="true"] {{
        min-height: {height - 12}px; padding: 3px 6px; color: {tokens.text_muted};
        background: transparent; border: 1px solid transparent;
    }}
    QPushButton[segment="true"]:checked {{ border-bottom: 2px solid {tokens.text_muted}; background: {tokens.selection}; color: {tokens.text}; font-weight: 600; }}
    QPushButton[segment="true"]:hover:enabled {{ background: {tokens.hover}; }}
    QPushButton[segment="true"]:disabled {{ color: {tokens.text_muted}; background: {tokens.background}; }}
    QPushButton[segment="true"]:focus {{ background: {tokens.selection}; }}
    QPushButton[rangeChip="true"] {{ min-height: 18px; padding: 2px 6px; background: {tokens.surface_muted}; }}
    QPushButton[rangeChip="true"]:hover {{ color: {error}; border-color: {error}; }}
    QProgressBar {{ border-radius: 5px; background: {tokens.surface_muted}; }}
    QProgressBar::chunk {{ border-radius: 4px; }}
    QMessageBox {{ background: {tokens.surface}; }}
    QMessageBox QLabel {{ padding: 4px; }}
    QToolBar::separator {{ width: 1px; background: {tokens.border}; margin: 5px 3px; }}
    QToolBar QToolButton:checked {{ background: {tokens.selection}; border-color: {edge}; }}
    QPushButton[sidebarIcon="true"][buttonRole="stop"]:enabled {{
        color: {error}; background: transparent; border-color: {error};
    }}
    QCheckBox::indicator:focus:unchecked {{ width: 13px; height: 13px; }}
    QRadioButton::indicator:focus:unchecked {{ width: 13px; height: 13px; }}
    {block_rules}
    QPushButton[elementBlock]:checked {{
        border: 3px solid {tokens.primary};
        padding: 4px 8px;
    }}
    """
