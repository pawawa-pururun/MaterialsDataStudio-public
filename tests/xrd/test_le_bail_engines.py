"""Exercise synthetic, atom-free profiles without installing external engines."""

from threading import Event

import numpy as np
import pytest
from tests.gui.test_xrd_peak_fitting_window import _state

from materials_data_studio.modules.xrd import (
    fullprof,
    gsas,
)
from materials_data_studio.modules.xrd import (
    le_bail_phases as phases,
)
from materials_data_studio.modules.xrd import (
    sequential as seq,
)
from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow


def models():
    return [
        phases.geometry("A", "P m -3 m", [4.0, 4.0, 4.0, 90.0, 90.0, 90.0]),
        phases.geometry("B", "I m -3 m", [5.0, 5.0, 5.0, 90.0, 90.0, 90.0]),
    ]


def test_geometry_only_and_phase_identity():
    with pytest.raises(ValueError):
        phases.geometry("bad", "P m -3 m", [4, 5, 6, 90, 90, 90])
    models_ = models()
    dataset = _state().datasets[0]
    phase = phases.model_dataset(models_[0])
    strategy = seq.Strategy(
        models=models_,
        phase_id=phase.dataset_id,
        background="No background",
        stages=[seq.Stage("Areas", (), 3)],
    )
    record = seq.refine_pattern(
        dataset, phase, strategy, seq.Pattern(dataset.dataset_id), [], Event(), lambda *_: None, {}
    )
    fit = seq.read_fit(record)
    assert fit and {group.phase_name for group in fit.groups} == {"A", "B"}
    assert fit.parameters["P2.a"].value == 5.0
    assert all(len({r.phase_id for r in g.reflections}) == 1 for g in fit.groups)
    with pytest.raises(ValueError, match=r"P2\.a"):
        seq.configuration(dataset, phase, strategy, seq.Pattern(dataset.dataset_id),
                          [{"values": {"P2.a": None}, "revision": "invalid"}], Event(), {})
    sequence = seq.Sequence(strategy=strategy)
    sequence.commit(dataset.dataset_id, record)
    sequence.commit(dataset.dataset_id, dict(record, revision="next"))
    restored = seq.Sequence.restore(sequence.state())
    assert restored.history[dataset.dataset_id][0]["revision"] == record["revision"]


def test_fp_batch_and_flags(tmp_path, monkeypatch):
    exe = tmp_path / "fp2k"
    exe.touch()
    assert fullprof.installation(tmp_path) == exe
    with pytest.raises(ValueError):
        fullprof.installation("")
    options = gsas.defaults()
    options.update(backend="FullProf", refine=[], geometry="Bragg-Brentano")
    x = np.linspace(10, 55, 451)
    y = np.ones_like(x)
    cfg = dict(
        models=models(),
        options=options,
        lam=1.540598,
        lam2=1.544426,
        doublet=True,
        ratio=0.5,
        zero=0.0,
        range=[10, 55],
        excluded=[],
        cycles=3,
    )

    def batch(folder, exe, cfg, p, x, y, weights, cancel, deadline):
        assert "Shift" in p and "DisplaceX" not in p and "Lam" not in p
        assert p["I(L2)/I(L1)"] == 0.5
        assert p["P2.a"] == 5.0
        return "FullProf", [m["cell"] for m in cfg["models"]], dict(y=y), True

    monkeypatch.setattr(fullprof, "batch", batch)
    reports = []
    result, _ = fullprof.execute(
        [tmp_path], cfg, x, y, y, Event(), lambda *event: reports.append(event)
    )
    assert reports and result["converged"]
    assert (
        fullprof.corrected_cell(
            cfg["models"][0], {**fullprof.coefficients(cfg), "HStrain[0]": 0.01}, 0
        )[0].a
        < 4
    )


def test_manual_model_session_and_fullprof(qtbot, monkeypatch):
    state = _state()
    state.datasets.pop()
    window = XrdPeakFittingWindow(state, apply_callback=lambda *_: None)
    qtbot.addWidget(window)
    monkeypatch.setattr(phases, "edit_phases", lambda *_: models())
    window.phase_edit.click()
    assert window.run_button.isEnabled()
    assert len(window._configuration().models) == 2
    window.engine.engine.setCurrentIndex(2)
    saved = window.serialize_state()
    assert saved["gsas"]["backend"] == "FullProf"
    window.engine.engine.setCurrentIndex(0)
    window.restore_state(saved)
    assert window.engine.engine.currentText() == "FullProf"
    assert window._configuration().parameters["P2.a"].value == 5.0
    box = window.parameter_table.cellWidget(window._parameter_rows["a"], 0)
    assert box is not None
    box.click()
    assert "Cell" not in window.engine.value()["refine"]


def test_preset_roundtrip_without_installation(qtbot, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMessageBox

    from materials_data_studio.modules.xrd import gsas_controls

    class Store:
        def __init__(self):
            self.data = {}

        def value(self, k, default):
            return self.data.get(k, default)

        def setValue(self, k, value):
            self.data[k] = value

    settings = Store()
    monkeypatch.setattr(gsas_controls, "QSettings", lambda *_: settings)
    monkeypatch.setattr(QInputDialog, "getText", lambda *_: ("Profile", True))
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    dialog = gsas_controls.EngineDialog(dict(gsas.defaults(), backend="FullProf"), None)
    qtbot.addWidget(dialog)
    dialog.paths[0].setText("local-folder")
    dialog.entries["W"].setText("88")
    dialog.save_preset()
    dialog.entries["W"].setText("44")
    dialog.overwrite()
    dialog.entries["W"].setText("99")
    dialog.load_preset()
    assert float(dialog.entries["W"].text()) == 44
    assert "local-folder" not in settings.data["presets"]
    dialog.delete_preset()
    assert settings.data["presets"] == "{}"


@pytest.mark.parametrize("index", [0, 1, 2])
def test_template_round_trip_without_cif(qtbot, monkeypatch, index):
    from types import SimpleNamespace
    from typing import Any

    from materials_data_studio.macos_fit_workspace import PeakAnalysis
    from materials_data_studio.macos_sequence import SequenceWorkspace
    from materials_data_studio.modules.xrd.sequential_actions import (
        pattern_settings,
        template_strategy,
    )

    state = _state()
    state.datasets.pop()
    window = XrdPeakFittingWindow(state, apply_callback=lambda *_: None)
    qtbot.addWidget(window)
    monkeypatch.setattr(phases, "edit_phases", lambda *_: models())
    window.phase_edit.click()
    window.engine.engine.setCurrentIndex(index)
    config = window._configuration()
    config.parameters["P2.a"].value = 5.1
    options = template_strategy(config, None, (1e5, 0.01, 50))
    assert options.values["P2.a"] == 5.1
    assert options.gsas == config.gsas and options.gsas is not config.gsas
    assert options.models == config.models and options.models is not config.models
    row = seq.Pattern(config.dataset_id)
    sequence = seq.Sequence(patterns=[row], strategy=options)
    saved = pattern_settings(config.dataset_id, config.phase_id, options, None)
    xrd: Any = SimpleNamespace(state=state, peak_settings=saved,
                               sequence_state=lambda: {"sequences": [sequence.state()]})
    native = SequenceWorkspace(xrd)
    assert native.inputs(row)[1].dataset_id == config.phase_id
    peak = PeakAnalysis(xrd)
    assert peak.serialize_state()["gsas"] == options.gsas
    assert peak._configuration().models == config.models
    if index:
        with pytest.raises(ValueError, match="Connect the engine"):
            native.run_scope("all")
        with pytest.raises(ValueError, match="Connect the engine"):
            peak._run_fit(lambda *_: True)
    else:
        assert peak._configuration().reflections


def test_missing_external_engine_keeps_results(qtbot, monkeypatch):
    from materials_data_studio.modules.xrd.peak_fitting import fitting_window

    window = XrdPeakFittingWindow(_state(), apply_callback=lambda *_: None)
    qtbot.addWidget(window)
    window.engine.engine.setCurrentIndex(1)
    monkeypatch.setattr(gsas, "local_paths", lambda: ("", "", ""))
    errors = []
    monkeypatch.setattr(fitting_window, "show_error", lambda *_args: errors.append(_args[-1]))
    window._run_fit()
    assert errors and "GSAS-II" in errors[0]
    assert window._fit_worker is None and window.engine.value()
