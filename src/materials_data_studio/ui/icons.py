"""Theme-aware application icon resources."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QIconEngine, QPainter, QPainterPath, QPen, QPixmap

from materials_data_studio.core.resources import resource_root

TOOLBAR_ICON_NAMES = (
    "new",
    "open",
    "save",
    "import",
    "export_data",
    "export_figure",
    "undo",
    "redo",
    "send_to_igor",
    "edit_graph",
)


def toolbar_icon_path(name: str, theme: str) -> Path:
    """Resolve one generated toolbar icon and reject unknown names."""
    if name not in TOOLBAR_ICON_NAMES:
        raise ValueError(f"Unknown toolbar icon: {name}")
    normalized_theme = theme if theme in {"light", "dark"} else "light"
    directory = (
        resource_root()
        / "resources"
        / "icons"
        / "toolbar"
        / normalized_theme
    )
    return directory / f"{name}.png"


@lru_cache(maxsize=40)
def toolbar_icon(name: str, theme: str) -> QIcon:
    """Load one generated toolbar icon from the active theme set."""
    path = toolbar_icon_path(name, theme)
    if not path.is_file():
        raise FileNotFoundError(f"Toolbar icon resource was not found: {path}")
    return QIcon(str(path))


class _LineIcon(QIconEngine):
    def __init__(self, paths: tuple[tuple[tuple[float, float], ...], ...], tone: str) -> None:
        super().__init__()
        self.paths = paths
        self.tone = tone

    def clone(self):
        return _LineIcon(self.paths, self.tone)

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        from materials_data_studio.ui.theme import DARK, LIGHT, current_theme

        tokens = DARK if current_theme() == "dark" else LIGHT
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(rect.topLeft())
        scale = min(rect.width(), rect.height()) / 16
        painter.scale(scale, scale)
        color = QColor(getattr(tokens, self.tone))
        if mode == QIcon.Mode.Disabled:
            color.setAlphaF(.45)
        pen = QPen(color, 1.35)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        for points in self.paths:
            outline = QPainterPath()
            outline.moveTo(*points[0])
            for point in points[1:]:
                outline.lineTo(*point)
            painter.drawPath(outline)
        painter.restore()

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        image = QPixmap(size)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        self.paint(painter, image.rect(), mode, state)
        painter.end()
        return image


_INTERFACE_ICONS = {
    "info": (((8, 1.5), (11.3, 2.4), (13.6, 4.7), (14.5, 8), (13.6, 11.3),
              (11.3, 13.6), (8, 14.5), (4.7, 13.6), (2.4, 11.3), (1.5, 8),
              (2.4, 4.7), (4.7, 2.4), (8, 1.5)), ((8, 7.5), (8, 11.5)), ((8, 4.6), (8, 4.9))),
    "palette": (((6, 13), (3.4, 11.8), (2, 9.4), (2, 6.4), (4.2, 3.4), (7.7, 2),
                 (11.5, 2.8), (14, 5.7), (13.8, 8.1), (11.5, 9.1), (9, 9.1), (8, 10.5), (8.4, 12.4), (6, 13)),
                ((4.6, 7.5), (4.6, 7.8)), ((6.7, 5.2), (6.7, 5.5)), ((10.3, 5.4), (10.3, 5.7))),
    "status_circle": (((8, 4), (10.8, 5.2), (12, 8), (10.8, 10.8),
                       (8, 12), (5.2, 10.8), (4, 8), (5.2, 5.2), (8, 4)),),
    "status_check": (((2.5, 8.5), (6, 12), (13.5, 4.5)),),
    "status_warning": (((8, 2.5), (14, 13), (2, 13), (8, 2.5)), ((8, 6), (8, 8.5)), ((8, 10.5), (8, 10.8))),
    "status_cross": (((4, 4), (12, 12)), ((4, 12), (12, 4))),
    "status_running": (((5, 3), (13, 8), (5, 13), (5, 3)),),
    "status_cancelled": (((4, 4), (12, 4), (12, 12), (4, 12), (4, 4)),),
    "status_skipped": (((3, 4), (10, 8), (3, 12), (3, 4)), ((13, 4), (13, 12))),
    "status_stale": (((12, 5), (10, 3.5), (6, 3.5), (3, 6), (3, 10), (6, 12.5), (10, 12.5), (13, 10)),
                     ((12, 2), (12, 6), (8, 6))),
    "collapse": (((3, 10), (8, 5), (13, 10)),),
    "expand": (((3, 6), (8, 11), (13, 6)),),
    "document": (((4, 2), (9, 2), (13, 6), (13, 14), (4, 14), (4, 2)), ((9, 2), (9, 6), (13, 6))),
    "folder": (((2, 13), (2, 4), (7, 4), (9, 6), (14, 6), (14, 13), (2, 13)),),
    "wave": (((1.5, 9), (4, 5), (6, 5), (10, 11), (12, 11), (14.5, 7)),),
    "graph": (((2, 2), (2, 14), (14, 14)), ((4, 10), (7, 6), (10, 8), (14, 3))),
    "table": (((2, 3), (14, 3), (14, 13), (2, 13), (2, 3)), ((2, 6.5), (14, 6.5)), ((8, 3), (8, 13))),
    "procedure": (((5, 4), (1.8, 8), (5, 12)), ((11, 4), (14.2, 8), (11, 12)), ((9.2, 4), (6.8, 12))),
    "duplicate": (((6, 6), (14, 6), (14, 14), (6, 14), (6, 6)), ((2, 10), (2, 2), (10, 2), (10, 4))),
    "rename": (((3, 10), (11, 2), (14, 5), (6, 13), (2, 14), (3, 10)), ((9, 4), (12, 7))),
    "remove": (((2, 4), (14, 4)), ((5, 4), (5, 2), (11, 2), (11, 4)), ((4, 6), (5, 14), (11, 14), (12, 6))),
}


@lru_cache(maxsize=len(_INTERFACE_ICONS))
def interface_icon(name: str, *, tone: str = "text_muted") -> QIcon:
    """Theme-aware line icons for compact interface actions."""
    return QIcon(_LineIcon(_INTERFACE_ICONS[name], tone))
