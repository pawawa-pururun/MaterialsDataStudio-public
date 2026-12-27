"""Optional D3D11 curve layer. Qt still owns axes, input and annotations."""
from __future__ import annotations

import ctypes as ct
import logging
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QRhi,
    QRhiBuffer,
    QRhiDepthStencilClearValue,
    QRhiDriverInfo,
    QRhiGraphicsPipeline,
    QRhiScissor,
    QRhiShaderStage,
    QRhiVertexInputAttribute,
    QRhiVertexInputBinding,
    QRhiVertexInputLayout,
    QRhiViewport,
    QShader,
)
from PySide6.QtWidgets import QRhiWidget, QStackedLayout, QWidget

LOG = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[3] / ".test-tmp/rhi"


def library():
    lib = ct.CDLL(str(ROOT / "plot_core.dll"))
    ptr = ct.c_void_p
    lib.plot_create.argtypes = [ptr, ptr, ct.c_int]
    lib.plot_create.restype = ptr
    lib.plot_delete.argtypes = [ptr]
    lib.plot_delete.restype = None
    lib.plot_vertices.argtypes = [ptr, ptr, ct.c_int, ct.POINTER(ptr)]
    lib.plot_nearest.argtypes = [ptr, ct.c_double]
    lib.plot_ticks.argtypes = [ct.c_double, ct.c_double, ct.c_double, ptr, ct.c_int]
    return lib


class Series:
    def __init__(self, lib, curve):
        self.lib = lib
        self.source = curve.x, curve.y
        self.x, self.y = (np.require(a, dtype=np.float64, requirements=["C", "A"]) for a in self.source)
        if self.x.ndim != 1 or self.x.shape != self.y.shape or not 0 < len(self.x) < 10**9:
            raise ValueError("Invalid plot array size")
        self.handle = lib.plot_create(self.x.ctypes.data, self.y.ctypes.data, len(self.x))
        if not self.handle:
            raise MemoryError("Cannot allocate display cache")

    def __del__(self):
        if getattr(self, "handle", None):
            self.lib.plot_delete(self.handle)

    def vertices(self, view, flags):
        ptr = ct.c_void_p()
        n = self.lib.plot_vertices(self.handle, (ct.c_double * 9)(*view), flags, ct.byref(ptr))
        if n < 0:
            raise MemoryError("Display geometry limit")
        return n, ptr.value


class CurveLayer(QRhiWidget):
    def __init__(self, plot, automatic):
        super().__init__()
        self.lib = library()
        self.automatic = automatic
        self.plot = plot
        self.setApi(QRhiWidget.Api.Direct3D11)
        self.setSampleCount(4)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.pipeline = self.buffer = self.bindings = None
        self.curves = []
        self.failed = False
        self.flags = 0
        self.active = False
        self.background = QColor("white")
        self.settle = QTimer(self, singleShot=True, interval=120)
        self.settle.timeout.connect(self.update)
        self.renderFailed.connect(self.fallback)
        vb = plot.getViewBox()
        # Inversion emits only the individual axis signal in PyQtGraph.
        vb.sigXRangeChanged.connect(self.moved)
        vb.sigYRangeChanged.connect(self.moved)
        vb.sigResized.connect(self.moved)
        if plot.getPlotItem().reverse_order_action is not None:
            plot.getPlotItem().reverse_order_action.toggled.connect(self.update_order)
        ctrl = plot.getPlotItem().ctrl
        ctrl.downsampleSpin.valueChanged.connect(self.sync)
        ctrl.peakRadio.toggled.connect(self.sync)
        ctrl.logXCheck.toggled.connect(self.sync)
        ctrl.logYCheck.toggled.connect(self.sync)
        ctrl.downsampleCheck.toggled.connect(self.sync)
        ctrl.autoDownsampleCheck.toggled.connect(self.sync)

    def update_order(self, *_):
        self.update()

    def moved(self, *_):
        if self.curves:
            self.settle.start()
            self.update()

    def fallback(self):
        self.failed = True
        self.curves.clear()
        self.show_original()
        self.hide()

    def show_original(self):
        for item in getattr(self.plot, "_materials_curve_items", []):
            item.setOpacity(1.)
        self.plot.setBackground(self.background)
        self.plot.getViewBox().setBackgroundColor(self.background)
        self.active = False

    def sync(self, *_):
        if self.failed:
            return
        spec = getattr(self.plot, "_materials_plot_spec", None)
        items = getattr(self.plot, "_materials_curve_items", [])
        pi = self.plot.getPlotItem()
        self.show_original()
        old, self.curves = self.curves, []
        if not spec or not items or len(items) != len(spec.curves):
            return
        if self.automatic and sum(len(c.x) for c in spec.curves) < 1_500_000:
            return
        ds, auto, method = pi.downsampleMode()
        if not auto or ds != 1 or method != "peak":
            return
        try:
            for i, curve in enumerate(spec.curves):
                style = curve.style
                tick = style.marker == "|" and style.line_style.lower() == "none"
                mode = 4 if tick else {"-": 0, "solid": 0, "--": 16, "dash": 16, "dot": 32, ":": 32}.get(style.line_style)
                stroke = style.marker_edge_width if tick else style.line_width
                if (mode is None or (not tick and style.marker not in ("none", ""))
                        or curve.marker_sizes is not None or stroke <= 0 or not len(curve.x)):
                    return
                from materials_data_studio.plotting.pyqtgraph_backend import qt_color
                c = qt_color(style.marker_edge_color or style.color) if tick else items[i].opts["pen"].color()
                if c.alpha() != 255:
                    return
                color = c.red() | c.green() << 8 | c.blue() << 16 | 0xff000000
                cached = old[i][0] if i < len(old) else None
                if (cached is None or cached.source[0] is not curve.x or cached.source[1] is not curve.y
                        or curve.x.flags.writeable or curve.y.flags.writeable):
                    cached = Series(self.lib, curve)
                if not items[i].property("mdsRhiVisibility"):
                    items[i].visibleChanged.connect(self.update_order)
                    items[i].setProperty("mdsRhiVisibility", True)
                self.curves.append((cached, stroke, color, items[i], mode, style.marker_size))
        except Exception:
            LOG.exception("Falling back to the compatibility renderer")
            self.fallback()
            return
        finally:
            if len(self.curves) != len(items):
                self.curves.clear()
        self.flags = int(pi.ctrl.logXCheck.isChecked()) | (int(pi.ctrl.logYCheck.isChecked()) << 1)
        self.update()

    def initialize(self, cb):
        if self.failed:
            return
        try:
            self.releaseResources()
            rhi = self.rhi()
            if rhi.backend() != QRhi.Implementation.D3D11 or 4 not in rhi.supportedSampleCounts():
                raise RuntimeError("D3D11 with 4x MSAA unavailable")
            if rhi.driverInfo().deviceType == QRhiDriverInfo.DeviceType.CpuDevice.value:
                raise RuntimeError("Software D3D device")
            self.bindings = rhi.newShaderResourceBindings()
            if not self.bindings.create():
                raise RuntimeError("Cannot create bindings")
            self.pipeline = pipe = rhi.newGraphicsPipeline()
            layout = QRhiVertexInputLayout()
            layout.setBindings([QRhiVertexInputBinding(12)])
            attr = QRhiVertexInputAttribute
            layout.setAttributes([attr(0, 0, attr.Format.Float2, 0), attr(0, 1, attr.Format.UNormByte4, 8)])
            pipe.setFlags(QRhiGraphicsPipeline.Flag.UsesScissor)
            pipe.setVertexInputLayout(layout)
            stages = []
            for ext, kind in (("vert", QRhiShaderStage.Type.Vertex), ("frag", QRhiShaderStage.Type.Fragment)):
                shader = QShader.fromSerialized((ROOT / f"plot.{ext}.qsb").read_bytes())
                if not shader.isValid():
                    raise ValueError("Invalid shader")
                stages.append(QRhiShaderStage(kind, shader))
            pipe.setShaderStages(stages)
            pipe.setSampleCount(self.sampleCount())
            pipe.setShaderResourceBindings(self.bindings)
            pipe.setRenderPassDescriptor(self.renderTarget().renderPassDescriptor())
            if not pipe.create():
                raise RuntimeError("Cannot create pipeline")
        except Exception:
            LOG.exception("D3D11 plot initialization failed")
            self.failed = True
            QTimer.singleShot(0, self, self.fallback)

    def releaseResources(self):
        for obj in (self.pipeline, self.buffer, self.bindings):
            if obj is not None:
                obj.destroy()
        self.pipeline = self.buffer = self.bindings = None

    def render(self, cb):
        if self.failed or self.pipeline is None:
            return
        begun = False
        try:
            view = self.plot.getViewBox()
            rect = view.mapRectToScene(view.rect())
            bounds = self.plot.viewRange()
            if view.xInverted():
                bounds[0] = bounds[0][::-1]
            if view.yInverted():
                bounds[1] = bounds[1][::-1]
            dpr = self.devicePixelRatioF()
            w, h = rect.width()*dpr, rect.height()*dpr
            if min(w, h) <= 0:
                return
            chunks = []
            flags = self.flags | (8 if self.settle.isActive() else 0)
            size = 0
            for series, width, color, item, mode, marker_size in sorted(self.curves, key=lambda row: row[3].zValue()):
                if not item.isVisible():
                    continue
                n, ptr = series.vertices([*bounds[0], *bounds[1], w, h, width*dpr, marker_size*dpr, color], flags | mode)
                if n:
                    size += n * 12
                    if size > 64 * 1024**2:
                        raise MemoryError("Combined display geometry limit")
                    chunks.append((n, ptr))
            rhi = self.rhi()
            batch = None
            if size:
                if self.buffer is None or self.buffer.size() < size:
                    if self.buffer is not None:
                        self.buffer.destroy()
                    self.buffer = rhi.newBuffer(QRhiBuffer.Type.Dynamic, QRhiBuffer.UsageFlag.VertexBuffer, size*2)
                    if not self.buffer.create():
                        raise MemoryError("Cannot create vertex buffer")
                batch = rhi.nextResourceUpdateBatch()
                offset = 0
                for n, ptr in chunks:
                    batch.updateDynamicBuffer(self.buffer, offset, QByteArray(ct.string_at(ptr, n*12)))
                    offset += n*12
            cb.beginPass(self.renderTarget(), self.background, QRhiDepthStencilClearValue(1, 0), batch)
            begun = True
            if size:
                cb.setGraphicsPipeline(self.pipeline)
                cb.setViewport(QRhiViewport(rect.left()*dpr, self.height()*dpr-rect.bottom()*dpr, w, h))
                cb.setScissor(QRhiScissor(round(rect.left()*dpr), round(self.height()*dpr-rect.bottom()*dpr), round(w), round(h)))
                cb.setShaderResources()
                cb.setVertexInput(0, [(self.buffer, 0)])
                cb.draw(size//12)
            cb.endPass()
            begun = False
            if self.curves and not self.active:
                for _, _, _, item, _, _ in self.curves:
                    item.setOpacity(0.)
                self.plot.setBackground(None)
                self.plot.getViewBox().setBackgroundColor(None)
                self.active = True
        except Exception:
            if begun:
                cb.endPass()
            LOG.exception("D3D11 plot failed")
            self.failed = True
            QTimer.singleShot(0, self, self.fallback)


def wrap(plot, automatic=False):
    layer = CurveLayer(plot, automatic)
    plot.setStyleSheet("QGraphicsView {background: transparent; border: none;}")
    plot.viewport().setAutoFillBackground(False)
    panel = QWidget()
    layout = QStackedLayout(panel)
    layout.setStackingMode(QStackedLayout.StackingMode.StackAll)
    layout.addWidget(layer)
    layout.addWidget(plot)
    layout.setCurrentWidget(plot)
    setattr(panel, "interactivePlot", plot)  # noqa: B010
    plot._rhi_layer = layer
    return panel
