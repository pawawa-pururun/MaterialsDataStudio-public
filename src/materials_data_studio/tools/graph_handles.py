"""Editing-only selection outlines and cubic Bezier control-point gestures."""

from __future__ import annotations

from dataclasses import replace
from itertools import cycle, pairwise
from typing import Any, cast

import numpy as np
from matplotlib.axis import Axis
from matplotlib.collections import LineCollection, PathCollection, PolyCollection
from matplotlib.lines import Line2D
from matplotlib.markers import MarkerStyle
from matplotlib.patches import Patch
from matplotlib.path import Path
from matplotlib.spines import Spine
from matplotlib.text import Text
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QInputEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from materials_data_studio.tools.graph_drawing import DrawingArtist, drawing_transform


def drawing_corners(artist: Any) -> np.ndarray:
    drawing = artist.drawing
    count = 4 if drawing.kind == "DrawArc" else len(drawing.coordinates)
    points = artist.base_transform.transform(np.asarray(drawing.coordinates[:count]).reshape(-1, 2))
    points += artist.get_position()
    low, high = points.min(axis=0), points.max(axis=0)
    return np.array([(low[0], low[1]), (low[0], high[1]), (high[0], low[1]), (high[0], high[1])])


def begin_resize(window: Any, event: Any) -> bool:
    index = window.drawing_selected
    artist = next((a for a, target in window.artist_targets.items() if target == ("drawing", str(index))), None)
    if artist is None or artist.drawing.kind == "DrawText":
        return False
    corners = drawing_corners(artist)
    distances = np.linalg.norm(corners - [event.x, event.y], axis=1)
    corner = int(np.argmin(distances))
    if distances[corner] > 7 * window.canvas.device_pixel_ratio:
        return False
    artist.set_visible(False)
    window.canvas.draw()
    window.canvas._draw_pending = False
    artist.set_visible(True)
    drawing = artist.drawing
    count = 4 if drawing.kind == "DrawArc" else len(drawing.coordinates)
    transform = drawing_transform(artist.axes, drawing).frozen()
    pixels = transform.transform(np.asarray(drawing.coordinates[:count]).reshape(-1, 2))
    window._bezier_drag = dict(index=index, drawing=drawing, ax=artist.axes, pixels=pixels,
                              corner=corner, corners=corners, transform=transform,
                              start=np.array([event.x, event.y], dtype=float),
                              background=window.canvas.copy_from_bbox(window.figure.bbox), draft=drawing)
    return True


def modifier(event: Any, name: str) -> bool:
    flag = Qt.KeyboardModifier.ShiftModifier if name == "shift" else Qt.KeyboardModifier.AltModifier
    # The native event captures the keys held when this mouse action occurred.
    # Matplotlib's legacy event.key instead reflects the last keyboard event.
    native_event = getattr(event, "guiEvent", None)
    if isinstance(native_event, QInputEvent):
        return bool(native_event.modifiers() & flag)
    modifiers = getattr(event, "modifiers", None)
    if modifiers is not None:
        return name in modifiers
    return name in str(getattr(event, "key", "")).lower() or bool(
        QApplication.keyboardModifiers() & flag
    )


def guided(window: Any, event: Any, start: Any) -> np.ndarray:
    point = np.array([event.x, event.y], dtype=float)
    delta = point - start
    if modifier(event, "shift"):
        delta = point - start
        point[1 if abs(delta[0]) >= abs(delta[1]) else 0] = start[
            1 if abs(delta[0]) >= abs(delta[1]) else 0
        ]
    if window.drawing_snap and not modifier(event, "alt"):
        point = np.round(point / 10) * 10
        if modifier(event, "shift"):
            point[1 if abs(delta[0]) >= abs(delta[1]) else 0] = start[
                1 if abs(delta[0]) >= abs(delta[1]) else 0
            ]
    return point


def axis_parts(artist: Any):
    """Yield only the spine or tick artists currently drawn by Matplotlib."""
    if isinstance(artist, Axis):
        # The locator can change after zoom or resize without recreating the axis.
        for tick in cast(Any, artist)._update_ticks():
            for part in (tick.label1, tick.label2, tick.tick1line, tick.tick2line):
                if part.get_visible() and (
                    part.get_text() if isinstance(part, Text) else part.get_markersize() > 0
                ):
                    yield part
    else:
        yield artist


def axis_hit(artist: Any, event: Any, renderer: Any, ratio: float) -> bool:
    for part in axis_parts(artist):
        if isinstance(part, Spine):
            path = part.get_transform().transform_path(part.get_path())
            margin = 4 * ratio
            vertices = np.asarray(path.vertices, dtype=float)
            for start, stop in pairwise(vertices):
                delta = stop - start
                length_squared = np.dot(delta, delta)
                if length_squared > 0:
                    point = np.array([event.x, event.y]) - start
                    position = np.clip(np.dot(point, delta) / length_squared, 0, 1)
                    if np.linalg.norm(point - position * delta) <= margin:
                        return True
        elif part.get_window_extent(renderer).padded(3 * ratio).contains(event.x, event.y):
            return True
    return False


class DrawingSelectionOverlay(QWidget):
    def __init__(self, window: Any) -> None:
        super().__init__(window.canvas)
        self._graph_window: Any = window
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        window.canvas.installEventFilter(self)
        window.canvas.mpl_connect("draw_event", lambda _event: self.update())
        self.setGeometry(window.canvas.rect())

    def eventFilter(self, watched: Any, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(watched.rect())
        return False

    def paintEvent(self, _event: Any) -> None:
        window = self._graph_window
        insertion = window._insert_drag
        if insertion and insertion["mode"] == "Bezier":
            self.paint_insertion(insertion)
            return
        index = window.drawing_selected
        if index is None:
            self.paint_property_selection()
            return
        artist = next(
            (a for a, target in window.artist_targets.items() if target == ("drawing", str(index))),
            None,
        )
        if artist is None or window.graph() is None:
            return
        painter = QPainter(self)
        painter.setPen(QPen(QColor("#246bff"), 1))
        painter.setBrush(QColor("#ffffff"))
        ratio = window.canvas.device_pixel_ratio
        height = window.figure.bbox.height

        def point(xy: Any) -> QPointF:
            return QPointF(float(xy[0]) / ratio, (height - float(xy[1])) / ratio)

        drawing = getattr(artist, "drawing", None)
        if drawing and drawing.kind != "DrawText":
            corners = drawing_corners(artist)
            rectangle = QRectF(point(corners[1]), point(corners[2]))
        else:
            box = artist.get_window_extent(window.canvas.get_renderer())
            rectangle = QRectF(point((box.x0, box.y1)), point((box.x1, box.y0)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rectangle)
        painter.setBrush(QColor("#ffffff"))
        for corner in (() if drawing and drawing.kind == "DrawText" else (
            rectangle.topLeft(),
            rectangle.topRight(),
            rectangle.bottomLeft(),
            rectangle.bottomRight(),
        )):
            painter.drawRect(QRectF(corner.x() - 2, corner.y() - 2, 4, 4))
        drawing = getattr(artist, "drawing", None)
        if window.mode == "Bezier" and drawing and drawing.kind == "DrawBezier":
            vertices = artist.base_transform.transform(
                np.asarray(drawing.coordinates).reshape(-1, 2)
            )
            for i in range(0, len(vertices), 3):
                for j in (i - 1, i + 1):
                    if 0 <= j < len(vertices):
                        painter.drawLine(point(vertices[i]), point(vertices[j]))
            for i, xy in enumerate(vertices):
                p = point(xy)
                painter.setBrush(QColor("#ffffff" if i % 3 == 0 else "#e9416a"))
                painter.drawRect(QRectF(p.x() - 3, p.y() - 3, 6, 6))
        painter.end()

    def paint_property_selection(self) -> None:
        window = self._graph_window
        page = window.properties.currentWidget()
        if page is None or not window.options.isVisible() or not window.artist_targets:
            return
        kind = page.property("graph_property_kind")
        if kind not in ("axis", "trace"):
            return
        selected = window.property_widgets.get(kind, {}).get("selected", ())
        targets = [(artist, identifier) for artist, (key, identifier) in window.artist_targets.items()
                   if key == kind and identifier in selected]
        if not targets:
            return
        ratio, height = window.canvas.device_pixel_ratio, window.figure.bbox.height
        pixels_per_point = window.figure.dpi / (72 * ratio)
        shapes: list[tuple[QPainterPath, float, bool, QRectF | None]] = []

        def point(xy: Any) -> QPointF:
            return QPointF(xy[0] / ratio, (height - xy[1]) / ratio)

        def rectangle(box: Any) -> QRectF:
            return QRectF(point((box.x0, box.y1)), point((box.x1, box.y0)))

        def outline(path: Any, width: float, *, filled: bool = False, box: Any = None) -> None:
            result = QPainterPath()
            for xy, code in path.iter_segments(remove_nans=True, curves=False, clip=None if box is None else tuple(box.extents)):
                if code == Path.MOVETO:
                    result.moveTo(point(xy))
                elif code == Path.LINETO:
                    result.lineTo(point(xy))
                elif code == Path.CLOSEPOLY:
                    result.closeSubpath()
            if not result.isEmpty():
                shapes.append((result, width * pixels_per_point, filled, None if box is None else rectangle(box)))

        def marker_outlines(centers: Any, radii: Any, box: Any) -> None:
            visible = np.isfinite(centers).all(axis=1)
            visible &= (box.x0 <= centers[:, 0]) & (centers[:, 0] <= box.x1)
            visible &= (box.y0 <= centers[:, 1]) & (centers[:, 1] <= box.y1)
            indices = np.flatnonzero(visible)
            if len(indices) > 2048:
                # Overlapping dense markers need at most one outline per screen pixel.
                pixels = np.rint(centers[indices] / ratio).astype(np.int32)
                _, unique = np.unique(pixels, axis=0, return_index=True)
                indices = indices[unique]
            outlines = QPainterPath()
            outlines.setFillRule(Qt.FillRule.WindingFill)
            for index in indices:
                radius = float(radii[index % len(radii)])
                outlines.addEllipse(point(centers[index]), radius, radius)
            if not outlines.isEmpty():
                shapes.append((outlines, 0., True, rectangle(box)))

        renderer = window.canvas.get_renderer()
        for artist, _identifier in targets:
            if not artist.get_visible():
                continue
            if kind == "axis":
                for part in axis_parts(artist):
                    if isinstance(part, Spine):
                        outline(part.get_transform().transform_path(part.get_path()), part.get_linewidth())
                    else:
                        bounds = rectangle(part.get_window_extent(renderer))
                        path = QPainterPath()
                        path.addRect(bounds)
                        shapes.append((path, 0., True, None))
                continue
            if artist.axes is None:
                continue
            box = artist.axes.bbox
            if isinstance(artist, Line2D):
                path = artist.get_transform().transform_path(artist.get_path())
                if artist.get_linestyle() not in {"None", "none", "", " "}:
                    outline(path, artist.get_linewidth(), box=box)
                symbol = artist.get_marker()
                if symbol is not None and (not isinstance(symbol, str) or symbol not in {"None", "none", "", " "}):
                    marker = MarkerStyle(symbol, fillstyle=artist.get_fillstyle())
                    vertices = marker.get_transform().transform(marker.get_path().vertices)
                    if len(vertices):
                        extent = np.max(np.linalg.norm(vertices, axis=1))
                        radius = (artist.get_markersize() * extent + artist.get_markeredgewidth() / 2) * pixels_per_point
                        marker_outlines(path.vertices, (radius,), box)
            elif isinstance(artist, (LineCollection, PolyCollection)):
                transform = artist.get_transform()
                widths = cycle(np.atleast_1d(artist.get_linewidth()))
                for path, width in zip(artist.get_paths(), widths, strict=False):
                    outline(transform.transform_path(path), width, filled=isinstance(artist, PolyCollection), box=box)
            elif isinstance(artist, PathCollection) and len(artist.get_sizes()) and artist.get_paths():
                centers = artist.get_offset_transform().transform(np.ma.filled(artist.get_offsets(), np.nan))
                extent = max(np.max(np.linalg.norm(path.vertices, axis=1)) for path in artist.get_paths())
                edges = np.resize(artist.get_linewidth(), len(artist.get_sizes()))
                radii = (np.sqrt(artist.get_sizes()) * extent + edges / 2) * pixels_per_point
                marker_outlines(centers, radii, box)
            elif isinstance(artist, Patch):
                outline(artist.get_transform().transform_path(artist.get_path()), artist.get_linewidth(),
                        filled=bool(artist.get_fill()), box=box)

        if not shapes:
            return
        # Cut the original artwork out of the highlight on a separate raster layer.
        # Clearing every interior after drawing all outlines also preserves overlaps
        # between markers, lines, and the axes in a multiple selection.
        device_ratio = self.devicePixelRatioF()
        layer = QImage(self.size() * device_ratio, QImage.Format.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(device_ratio)
        layer.fill(Qt.GlobalColor.transparent)
        outline_painter = QPainter(layer)
        outline_painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = self.palette().link().color()
        accent.setAlpha(190)
        for erase in (False, True):
            color = QColor(Qt.GlobalColor.black) if erase else accent
            if erase:
                outline_painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
            for path, width, filled, clip in shapes:
                if clip is None:
                    outline_painter.setClipping(False)
                else:
                    outline_painter.setClipRect(clip)
                pen = QPen(color, width + (2.5 if erase else 5.5))
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                outline_painter.setPen(pen)
                outline_painter.setBrush(color if erase and filled else Qt.BrushStyle.NoBrush)
                outline_painter.drawPath(path)
        if kind == "trace":
            outline_painter.setClipping(False)
            for axis in window.figure.axes:
                legend = axis.get_legend()
                if legend is not None and legend.get_visible():
                    outline_painter.fillRect(rectangle(legend.get_window_extent(renderer)), Qt.GlobalColor.black)
        outline_painter.end()
        painter = QPainter(self)
        painter.drawImage(0, 0, layer)
        painter.end()

    def insertion_geometry(self, drag: Any) -> tuple[np.ndarray, np.ndarray]:
        transform = drawing_transform(drag["ax"], drag["defaults"])
        nodes = np.asarray(drag["points"])
        vectors = np.asarray(drag["vectors"])
        return transform.transform(nodes), transform.transform(
            np.stack((nodes - vectors, nodes + vectors), axis=1).reshape(-1, 2)
        ).reshape(-1, 2, 2)

    def paint_insertion(self, drag: Any) -> None:
        window = self._graph_window
        nodes, handles = self.insertion_geometry(drag)
        ratio, height = window.canvas.device_pixel_ratio, window.figure.bbox.height
        def point(xy: Any) -> QPointF:
            return QPointF(float(xy[0]) / ratio, (height - float(xy[1])) / ratio)
        painter = QPainter(self)
        painter.setPen(QPen(QColor("#246bff"), 1))
        for node, pair in zip(nodes, handles, strict=True):
            for handle in pair:
                if np.linalg.norm(handle - node) < .5:
                    continue
                painter.drawLine(point(node), point(handle))
                painter.setBrush(QColor("#e9416a"))
                p = point(handle)
                painter.drawRect(QRectF(p.x() - 3, p.y() - 3, 6, 6))
            painter.setBrush(QColor("#ffffff"))
            p = point(node)
            painter.drawRect(QRectF(p.x() - 3, p.y() - 3, 6, 6))
        painter.end()


def begin_edit(window: Any, event: Any) -> bool:
    """Try handles, then the curve; a blank click starts a new drawing."""
    graph = window.graph()
    if graph is None:
        return False
    index = window.drawing_selected
    if index is not None and index < len(graph.drawings):
        drawing = graph.drawings[index]
        if drawing.kind == "DrawBezier":
            ax = window.figure.axes[0]
            pixels = drawing_transform(ax, drawing).transform(
                np.asarray(drawing.coordinates).reshape(-1, 2)
            )
            distances = np.linalg.norm(pixels - [event.x, event.y], axis=1)
            handle = int(np.argmin(distances))
            if distances[handle] <= 9 * window.canvas.device_pixel_ratio:
                artist = next(
                    a
                    for a, target in window.artist_targets.items()
                    if target == ("drawing", str(index))
                )
                artist.set_visible(False)
                window.canvas.draw()
                window.canvas._draw_pending = False
                artist.set_visible(True)
                window._bezier_drag = dict(
                    index=index,
                    handle=handle,
                    drawing=drawing,
                    ax=ax,
                    pixels=pixels,
                    start=np.array([event.x, event.y]),
                    background=window.canvas.copy_from_bbox(window.figure.bbox),
                    draft=drawing,
                )
                return True
    for artist, target in window.artist_targets.items():
        if (
            target[0] == "drawing"
            and artist.drawing.kind == "DrawBezier"
            and artist.contains(event)[0]
        ):
            window.drawing_selected = int(target[1])
            window.select_target(*target)
            return True
    return False


def move_edit(window: Any, event: Any) -> None:
    drag = window._bezier_drag
    original = drag["pixels"]
    if "corner" in drag:
        delta = np.array([event.x, event.y], dtype=float) - drag["start"]
        if not np.any(delta):
            drag["draft"] = drag["drawing"]
            if not window.drag_paint_timer.isActive():
                window.drag_paint_timer.start()
            return
        point = drag["corners"][drag["corner"]] + delta
        if (window.drawing_snap or modifier(event, "shift")) and not modifier(event, "alt"):
            grid = 10 * window.canvas.device_pixel_ratio
            point[0] = round(point[0] / grid) * grid
            point[1] = window.figure.bbox.height - round((window.figure.bbox.height - point[1]) / grid) * grid
        low, high = drag["corners"][0], drag["corners"][3]
        extent = high - low
        fractions = np.divide(original - low, extent, out=np.zeros_like(original), where=extent != 0)
        fractions[:, extent == 0] = np.linspace(0, 1, len(original))[:, None]
        fixed = drag["corners"][3 - drag["corner"]]
        moving_low = np.array([drag["corner"] < 2, drag["corner"] % 2 == 0])
        new_low, new_high = np.where(moving_low, point, fixed), np.where(moving_low, fixed, point)
        native = drag["transform"].inverted().transform(new_low + fractions * (new_high - new_low))
        count = len(native) * 2
        drag["draft"] = replace(drag["drawing"], coordinates=tuple(float(v) for v in native.ravel()) + drag["drawing"].coordinates[count:])
        if not window.drag_paint_timer.isActive():
            window.drag_paint_timer.start()
        return
    index = drag["handle"]
    position = guided(window, event, original[index])
    points = original.copy()
    delta = position - original[index]
    points[index] = position
    if index % 3 == 0:
        for neighbor in (index - 1, index + 1):
            if 0 <= neighbor < len(points):
                points[neighbor] += delta
    else:
        node = index - 1 if index % 3 == 1 else index + 1
        opposite = 2 * node - index
        if 0 <= opposite < len(points) and not modifier(event, "alt"):
            points[opposite] = 2 * points[node] - position
    native = drawing_transform(drag["ax"], drag["drawing"]).inverted().transform(points)
    drag["draft"] = replace(drag["drawing"], coordinates=tuple(float(v) for v in native.ravel()))
    if not window.drag_paint_timer.isActive():
        window.drag_paint_timer.start()


def paint_edit(window: Any) -> None:
    drag = window._bezier_drag
    window.canvas.restore_region(drag["background"])
    from materials_data_studio.tools.pxp_render import _visual_scale

    artist = DrawingArtist(
        drag["ax"], drag["draft"], _visual_scale(window.figure, window.graph()), drag["index"]
    )
    window.figure.draw_artist(artist)
    original = next(
        a
        for a, target in window.artist_targets.items()
        if target == ("drawing", str(drag["index"]))
    )
    original.drawing = drag["draft"]
    original.child = artist.child
    window.canvas.blit(window.figure.bbox)
    window.drawing_selection_overlay.update()


def finish_edit(window: Any) -> None:
    drag = window._bezier_drag
    window.drag_paint_timer.stop()
    if drag["draft"] == drag["drawing"]:
        paint_edit(window)
        window._bezier_drag = None
        return
    window._bezier_drag = None
    graph = window.graph()
    drawings = tuple(
        drag["draft"] if i == drag["index"] else d for i, d in enumerate(graph.drawings)
    )
    title = "Resize drawing" if "corner" in drag else "Edit Bezier node / tangent"
    window.editor.edit_graph(replace(graph, drawings=drawings), title)
    window.drawing_selected = drag["index"]
    window.select_target("drawing", str(drag["index"]))
