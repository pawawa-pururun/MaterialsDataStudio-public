"""GSAS-II integration contracts without a mandatory external installation."""

from threading import Event

import numpy as np
import pytest
from tests.gui.test_xrd_peak_fitting_window import _state

from materials_data_studio.modules.xrd import gsas, sequential
from materials_data_studio.modules.xrd.peak_fitting.export import export_fit_data
from materials_data_studio.modules.xrd.peak_fitting.optimizer import FitCancelledError


def test_discovery_and_cancellation(tmp_path):
    import os

    python = tmp_path / ("python.exe" if os.name == "nt" else "bin/python")
    python.parent.mkdir(exist_ok=True)
    python.touch()
    source = tmp_path / "GSAS-II"
    (source / "GSASII").mkdir(parents=True)
    (source / "GSASII/GSASIIscriptable.py").touch()
    assert gsas.installation(tmp_path) == (python, tmp_path, str(source))
    assert gsas.installation("", tmp_path, source)[0] == python
    with pytest.raises(ValueError):
        gsas.installation()
    cancel = Event()
    cancel.set()
    with pytest.raises(FitCancelledError):
        gsas.execute([], {}, [], [], [], cancel)


def test_sequence_uses_only_geometry_and_records_gsas(tmp_path, monkeypatch):
    dataset, phase = _state().datasets
    phase.metadata["edited_cif"] = phase.metadata["edited_cif"].split("loop_")[0]
    options = sequential.Strategy(
        gsas=gsas.defaults(),
        phase_id=phase.dataset_id,
        radiation="Cu Kα1/2",
        background="No background",
        excluded=((23.0, 24.0),),
    )
    options.gsas["refine"] += ["Lam", "I(L2)/I(L1)"]
    monkeypatch.setattr(
        sequential, "simulate_cif", lambda *a, **kw: pytest.fail("Unexpected structure factors")
    )

    def execute(paths, payload, x, y, weights, cancel, progress=None):
        assert payload["group"] == "P m -3 m"
        assert payload["cell"] == (4.0, 4.0, 4.0, 90.0, 90.0, 90.0)
        assert "Lam" not in payload["options"]["refine"]
        assert payload["doublet"] and payload["lam2"] > payload["lam"]
        assert "cif" not in str(payload).lower()
        summary = dict(
            version="GSAS-II test",
            message="",
            converged=True,
            cell=payload["cell"],
            params={"I(L2)/I(L1)": 0.45},
            count=2,
            cycles=2,
        )
        return summary, dict(
            y=y.copy(),
            bg=np.zeros_like(y),
            refs=np.array([[1, 0, 0, 6, 4, 22, 1, 1, 42, 42]]),
            widths=[0.1],
        )

    monkeypatch.setattr(gsas, "execute", execute)
    record = sequential.refine_pattern(
        dataset,
        phase,
        options,
        sequential.Pattern(dataset.dataset_id),
        [],
        Event(),
        lambda *_: None,
        {},
    )
    fit = sequential.read_fit(record)
    assert fit and fit.groups[0].fitted_area == 42
    assert fit.statistics.r_wp == 0 and fit.excluded_mask.any()
    assert "GSAS-II test" in record["log"][0]
    assert fit.parameters["I(L2)/I(L1)"].refine
    assert "b" not in fit.parameters
    files = export_fit_data(tmp_path / "profile.csv", fit, metadata=[])
    assert "Fobs_squared" in files[-1].read_text(encoding="utf-8")


def test_engine_selection_and_session(qtbot):
    from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow

    window = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None)
    qtbot.addWidget(window)
    assert not window.engine.value()
    window.engine.engine.setCurrentIndex(1)
    assert not window._configuration().reflections
    saved = window.serialize_state()
    assert "python" not in saved["gsas"]
    window.engine.engine.setCurrentIndex(0)
    assert window._configuration().reflections
    window.restore_state(saved)
    assert window.engine.value() == saved["gsas"]
