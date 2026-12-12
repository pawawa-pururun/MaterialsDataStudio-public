"""Conversions between CSS plot colors, Qt, and Igor's 16-bit channels."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtGui import QColor


def qt_color(value: str) -> QColor:
    """Qt reads eight-digit hex as ARGB, while plot styles store RGBA."""
    if len(value) == 9 and value.startswith("#"):
        value = "#" + value[7:] + value[1:7]
    from PySide6.QtGui import QColor
    return QColor(value)


def rgb_channels(color: QColor) -> tuple[int, int, int]:
    return color.red(), color.green(), color.blue()


def color_code(color: QColor) -> str:
    rgb = color.name()
    return rgb if color.alpha() == 255 else f"{rgb}{color.alpha():02x}"


def igor_color(value: str) -> tuple[int, ...]:
    """Keep existing RGB tuples for opaque colors and include alpha when needed."""
    from matplotlib.colors import to_rgba

    rgba = to_rgba(value)
    return tuple(round(channel * 65535) for channel in (rgba[:3] if rgba[3] == 1 else rgba))
