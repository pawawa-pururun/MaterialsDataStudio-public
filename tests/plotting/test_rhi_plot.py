"""No GPU required: check the same Windows library used by QRhiWidget."""
from __future__ import annotations

import ctypes as ct
import os
import sys

import numpy as np
import pytest
from PySide6.QtGui import QShader

from materials_data_studio.plotting.plot_spec import CurveSpec
from materials_data_studio.plotting.rhi_plot import ROOT, Series, library


@pytest.fixture
def native():
    if sys.platform != "win32" or not (ROOT / "plot_core.dll").is_file():
        if os.getenv("MDS_REQUIRE_RHI"):
            pytest.fail("Missing Windows plot library")
        pytest.skip("Windows C++ plot backend is optional")
    return library()


def test_shaders_and_search(native):
    for ext in ("vert", "frag"):
        assert QShader.fromSerialized((ROOT / f"plot.{ext}.qsb").read_bytes()).isValid()
    series = Series(native, CurveSpec(np.array([3., 1., 2.]), np.arange(3.), "loop"))
    assert native.plot_nearest(series.handle, 1.9) == 2
    ticks = np.empty(5)
    assert native.plot_ticks(-.5, .5, .25, ticks.ctypes.data, 5) == 5
    np.testing.assert_allclose(ticks, np.linspace(-.5, .5, 5))


def test_ordered_extrema_and_zoom(native):
    x = np.arange(100000, dtype=float)
    y = np.zeros_like(x)
    y[1201], y[1202], y[45000] = .25, -.5, .005
    series = Series(native, CurveSpec(x, y, "extrema"))
    view = [0., 100000., -1., 1., 600., 1000., .1, 1., 255]
    for flags in [0, 8, 0]:
        n, ptr = series.vertices(view, flags)
        assert 0 < n < 30000
        data = np.frombuffer(ct.string_at(ptr, n*12), dtype=np.float32).reshape(-1, 3)
        assert np.argmax(data[:, 1]) < np.argmin(data[:, 1])
        for value in (.25, -.5, .005):
            assert np.any(np.isclose(data[:, 1], value, atol=.0005))
    n, _ = series.vertices([100., 110., *view[2:]], 0)
    assert n == 12 * 6
    assert series.vertices([110., 100., *view[2:]], 0)[0] == n
    assert np.count_nonzero(y) == 3


def test_nonmonotonic_gaps_log_and_ticks(native):
    x = np.array([3., 2., 1., 2., 3.])
    series = Series(native, CurveSpec(x, np.array([1., 2., np.nan, 2., 1.]), "loop"))
    view = [0., 4., 0., 4., 100., 100., 1., 10., 255]
    assert series.vertices(view, 0)[0] == 12
    assert series.vertices(view, 4)[0] == 24
    series = Series(native, CurveSpec(x, np.array([1., 10., 0., 10., 1.]), "log"))
    assert series.vertices(view, 2)[0] == 12
    assert series.vertices(view, 18)[0] > 12


def test_missing_backend_keeps_original_plot(qapp, monkeypatch, tmp_path):
    import sys

    from PySide6.QtGui import QGuiApplication

    from materials_data_studio.core.settings import create_settings
    from materials_data_studio.plotting import rhi_plot
    from materials_data_studio.plotting.pyqtgraph_backend import interactive_surface

    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))

    # Exercise the desktop branch even when CI runs Qt offscreen.
    settings = create_settings()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(QGuiApplication, "platformName", lambda: "windows")
    monkeypatch.setattr("materials_data_studio.core.settings.create_settings", lambda: settings)
    plot = object()
    monkeypatch.setattr(rhi_plot, "wrap", lambda widget, automatic: (widget, automatic))
    assert interactive_surface(plot) == (plot, False)
    settings.setValue("plot/renderEngine", "compat")
    assert interactive_surface(plot) is plot
    settings.setValue("plot/renderEngine", "d3d11")
    monkeypatch.setattr(rhi_plot, "wrap", lambda *args, **kwargs: (_ for _ in ()).throw(OSError()))
    assert interactive_surface(plot) is plot
