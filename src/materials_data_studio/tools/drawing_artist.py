"""Shared drawing transforms and Matplotlib artist."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
from matplotlib.artist import Artist
from matplotlib.patches import Arc, Ellipse, FancyArrowPatch, FancyBboxPatch, PathPatch, Rectangle
from matplotlib.path import Path as MplPath
from matplotlib.text import Text
from matplotlib.transforms import Affine2D, Bbox, IdentityTransform, blended_transform_factory

from materials_data_studio.tools.pxp_model import PxpDrawing
from materials_data_studio.tools.pxp_style import igor_rgb
from materials_data_studio.tools.pxp_text import IgorText


def drawing_transform(ax: Any, drawing: PxpDrawing) -> Any:
    def coordinate(name: str, horizontal: bool) -> Any:
        if name == "abs":
            # Igor absolute drawing coordinates are points from the window's top left.
            return Affine2D().scale(ax.figure.dpi / 72, -ax.figure.dpi / 72).translate(0, ax.figure.bbox.height)
        if name in {"prel", "axrel"}:
            return ax.transAxes if horizontal else Affine2D().scale(1, -1).translate(0, 1) + ax.transAxes
        matching = next((a for a in ax.figure.axes if name in getattr(a,"_mds_axis_names",()) or a.get_gid() == "plotaxis:" + name), ax)
        return matching.transData
    return blended_transform_factory(coordinate(drawing.xcoord, True), coordinate(drawing.ycoord, False))


def moved_drawing(ax: Any, drawing: PxpDrawing, delta: tuple[float, float]) -> PxpDrawing:
    transform = drawing_transform(ax, drawing)
    count = 4 if drawing.kind == "DrawArc" else len(drawing.coordinates)
    points = np.asarray(drawing.coordinates[:count]).reshape(-1, 2)
    translated = transform.inverted().transform(transform.transform(points) + delta)
    return replace(drawing, coordinates=tuple(float(v) for v in translated.ravel()) + drawing.coordinates[count:])


class DrawingArtist(Artist):
    """One blitted artist with a display translation; no scene rebuild on motion."""

    def __init__(self, ax: Any, drawing: PxpDrawing, scale: float, index: int) -> None:
        super().__init__()
        self.drawing = drawing
        self.base_transform = drawing_transform(ax, drawing)
        self.position = (0.0, 0.0)
        self.set_figure(ax.figure)
        # The wrapper's position is a DISPLAY-pixel translation, not data.
        # Explicit identity prevents Axes.add_artist from installing transData.
        self.set_transform(IdentityTransform())
        self.set_gid(f"drawing:{index}")
        self.set_clip_on(False)
        self.set_zorder({"ProgBack": 0.2, "UserBack": 0.3, "ProgAxes": 1, "UserAxes": 1.5,
                        "ProgFront": 7, "UserFront": 9, "ProgTop": 12, "UserTop": 13, "Overlay": 20}.get(drawing.layer, 9))
        color = igor_rgb(drawing.color)
        coords = drawing.coordinates
        child: Any
        if drawing.kind == "DrawText":
            anchor = drawing.anchor
            original = Text(*coords[:2], transform=self.base_transform,
                            fontsize=drawing.font_size * scale, fontfamily=drawing.font_family,
                            color=color, rotation=drawing.rotation,
                            ha="left" if anchor.startswith("L") else "right" if anchor.startswith("R") else "center",
                            va="top" if anchor.endswith("T") else "bottom" if anchor.endswith("B") else "center")
            child = IgorText(original, drawing.text, drawing.font_style)
            child.font_scale = scale
        elif drawing.kind == "DrawLine":
            shape = {0: "-", 1: "-|>", 2: "<|-", 3: "<|-|>"}.get(drawing.arrow, "-")
            if drawing.arrow:
                shape += f",head_length=1,head_width={drawing.arrow_fat / 2}"
            child = FancyArrowPatch((coords[0], coords[1]), (coords[2], coords[3]), arrowstyle=shape,
                                    mutation_scale=drawing.arrow_length * scale, shrinkA=0, shrinkB=0)
        elif drawing.kind in {"DrawPoly", "DrawBezier"}:
            points = np.asarray(coords).reshape(-1, 2)
            codes = [MplPath.MOVETO] + [MplPath.CURVE4 if drawing.kind == "DrawBezier" else MplPath.LINETO] * (len(points) - 1)
            child = PathPatch(MplPath(points, codes))
        else:
            x0, y0, x1, y1 = coords[:4]
            x, y, width, height = min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)
            if drawing.kind == "DrawOval":
                child = Ellipse((x + width / 2, y + height / 2), width, height)
            elif drawing.kind == "DrawArc":
                start, stop = (coords[4], coords[5]) if len(coords) > 4 else (0, 180)
                if width == 0 or height == 0:
                    path = MplPath.arc(start, stop).transformed(
                        Affine2D().scale(width / 2, height / 2).translate(x + width / 2, y + height / 2)
                    )
                    child = PathPatch(path)
                else:
                    child = Arc((x + width / 2, y + height / 2), width, height, theta1=start, theta2=stop)
            elif drawing.kind == "DrawRRect":
                child = FancyBboxPatch((x, y), width, height, boxstyle=f"round,pad=0,rounding_size={min(width, height) * drawing.round_radius}")
            else:
                child = Rectangle((x, y), width, height)
        child.set_figure(ax.figure)
        child.set_clip_on(False)
        if drawing.kind != "DrawText":
            child.set_edgecolor(color)
            child.set_facecolor(color if drawing.kind == "DrawLine" and drawing.arrow else
                                igor_rgb(drawing.fill_color) if drawing.fill_mode and drawing.kind != "DrawLine" else "none")
            child.set_linewidth(drawing.line_width * scale)
            child.set_capstyle({0: "butt", 1: "round", 2: "projecting"}.get(drawing.line_cap, "butt"))
            child.set_joinstyle({0: "miter", 1: "round", 2: "bevel"}.get(drawing.line_join, "miter"))
            if drawing.line_style:
                from materials_data_studio.tools.pxp_render import _DASH_PATTERNS
                width = max(drawing.line_width, .01)
                child.set_linestyle((0, tuple(v / width for v in _DASH_PATTERNS.get(drawing.line_style, (4, 4)))))
        self.child = child
        self.set_position((0, 0))

    def get_position(self) -> tuple[float, float]:
        return self.position

    def set_position(self, point: Any) -> None:
        self.position = float(point[0]), float(point[1])
        self.child.set_transform(self.base_transform + Affine2D().translate(*self.position))
        self.stale = True

    def get_window_extent(self, renderer: Any = None) -> Bbox:
        return self.child.get_window_extent(renderer).padded(3)

    def contains(self, mouseevent: Any) -> tuple[bool, dict[str, Any]]:
        if self.drawing.kind in {"DrawText", "DrawRect", "DrawRRect", "DrawOval", "DrawArc"}:
            return self.get_window_extent().contains(mouseevent.x, mouseevent.y), {}
        path = self.child.get_path().transformed(self.child.get_transform())
        points = np.array([vertices[-2:] for vertices, _code in path.iter_segments(curves=False)])
        if len(points) < 2:
            return False, {}
        a, b = points[:-1], points[1:]
        delta = b - a
        fraction = np.clip(np.sum((np.array([mouseevent.x, mouseevent.y]) - a) * delta, axis=1) /
                           np.maximum(np.sum(delta * delta, axis=1), 1e-12), 0, 1)
        distance = np.linalg.norm(a + fraction[:, None] * delta - [mouseevent.x, mouseevent.y], axis=1)
        return bool(np.any(distance < 6)), {}

    def draw(self, renderer: Any) -> None:
        if self.get_visible():
            self.child.draw(renderer)
        self.stale = False
