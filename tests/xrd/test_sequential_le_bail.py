"""Numerical, provenance and session checks for sequential Le Bail."""

from dataclasses import replace
from pathlib import Path
from threading import Event

import numpy as np
import pytest

from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.core.session import load_session, save_session
from materials_data_studio.modules.xrd.peak_fitting.optimizer import fit_pattern
from materials_data_studio.modules.xrd.peak_fitting.profile import pseudo_voigt_profile
from materials_data_studio.modules.xrd.sequential import (
    Pattern,
    Sequence,
    Stage,
    Strategy,
    assemble_result,
    cell_volume,
    condition_from_filename,
    configuration,
    derived,
    execution_order,
    previous_records,
    read_fit,
    refine_pattern,
    seeded_value,
)
from materials_data_studio.modules.xrd.sequential_results import (
    diffraction_map,
    graph_snapshot,
    parse_hkl_overlays,
    pattern_snapshot,
    reflection_tracks,
    series_rows,
)

DEMO_CIF = Path(__file__).resolve().parents[2] / "docs/demo_data/demo_phase.cif"


def synthetic_series():
    phase = Dataset("Synthetic cubic phase", ModuleType.XRD, {"x": np.array([])},
                    metadata={"edited_cif": DEMO_CIF.read_text(encoding="utf-8"), "is_simulated_phase": True, "fwhm_deg": .20})
    x = np.linspace(15, 75, 1100)
    datasets = []
    for i, lattice in enumerate((4.10, 4.092, 4.075)):
        y = 5. + .35 * np.sin(7.7 * x + i)
        for h2, area in ((1, 25), (2, 110), (3, 45), (4, 75), (5, 30), (6, 45), (8, 60), (9, 22), (10, 35)):
            position = np.rad2deg(2 * np.arcsin(1.540598 * np.sqrt(h2) / (2 * lattice)))
            y += area * pseudo_voigt_profile(x, position, .20, .3)
        datasets.append(Dataset(f"Synthetic scan {i+1}", ModuleType.XRD, {"x": x, "intensity": y},
                                processed_data={"background": np.full_like(x, 5.)}, metadata={"wavelength_a": 1.540598}))
    strategy = Strategy(phase_id=phase.dataset_id, background="Use existing background", require_converged=False,
                        stages=[Stage("Lattice", ("a", "fwhm"), 20)])
    sequence = Sequence(patterns=[Pattern(ds.dataset_id, condition) for ds, condition in zip(datasets, (0., 2., 7.), strict=True)],
                        strategy=strategy, reference_id=datasets[0].dataset_id)
    return phase, datasets, sequence


def test_sequence_matches_optimizer_and_recovers_lattice(tmp_path):
    phase, datasets, sequence = synthetic_series()
    cancel = Event()
    cache: dict[tuple, tuple] = {}
    for row, dataset, expected in zip(sequence.patterns, datasets, (4.10, 4.092, 4.075), strict=True):
        before = dataset.raw_data["intensity"].copy()
        options = sequence.effective(row)
        previous = previous_records(sequence, row, sequence.results)
        result = refine_pattern(dataset, phase, options, row, previous, cancel, lambda *_: None, cache)
        sequence.commit(row.dataset_id, result)
        fit = read_fit(result)
        assert fit is not None
        assert fit.parameters["a"].value == pytest.approx(expected, abs=.003)
        assert fit.statistics.r_wp < .10
        np.testing.assert_array_equal(before, dataset.raw_data["intensity"])
        config, _ = configuration(dataset, phase, options, row, previous, cancel, cache)
        parameters = {name: replace(p, refine=name in options.stages[0].refine) for name, p in config.parameters.items()}
        direct = fit_pattern(replace(config, parameters=parameters, le_bail_cycles=20, max_evaluations=50))
        np.testing.assert_allclose(fit.calculated, direct.calculated)
        np.testing.assert_allclose(fit.residual, direct.residual)
        assert fit.parameters["a"].standard_error == direct.parameters["a"].standard_error
        assert [g.fitted_area for g in fit.groups] == pytest.approx([g.fitted_area for g in direct.groups])
    assert len(cache) == 1
    state = ProjectState(datasets=[phase, *datasets], module_states={"xrd": {"sequential_le_bail": {"sequences": [sequence.state()]}}})
    path = tmp_path / "synthetic.mdss"
    save_session(state, path)
    restored = Sequence.restore(load_session(path).module_states["xrd"]["sequential_le_bail"]["sequences"][0])
    assert restored.sequence_id == sequence.sequence_id
    produced = read_fit(restored.results[datasets[-1].dataset_id])
    assert produced is not None and produced.x.size == 1100
    by_id = {ds.dataset_id: ds for ds in datasets}
    grid, conditions, matrix = diffraction_map(restored, by_id, "Observed", "")
    assert conditions.tolist() == [0., 2., 7.]
    assert matrix.shape == (3, len(grid))
    for field in ("Calculated", "Residual", "Background"):
        fitted_grid, fitted_conditions, fitted_matrix = diffraction_map(restored, by_id, field, "")
        np.testing.assert_array_equal(fitted_conditions, conditions)
        for row, pattern in zip(fitted_matrix, restored.patterns, strict=True):
            fit = read_fit(restored.results[pattern.dataset_id])
            assert fit is not None
            expected = np.interp(fitted_grid, fit.x, np.where(fit.fit_mask, getattr(fit, field.lower()), np.nan))
            np.testing.assert_array_equal(row, expected)
    assert restored.results[datasets[0].dataset_id]["values"]["Volume"] == pytest.approx(4.1**3, rel=1e-3)
    assert restored.results[datasets[0].dataset_id]["values"]["b"] == pytest.approx(4.1, rel=1e-3)
    d, sampled, interpolated = diffraction_map(restored, by_id, "Observed", "", axis="d (Å)", condition_step=1.0)
    assert d[0] < d[-1] and sampled.tolist() == list(range(8))
    assert interpolated.shape == (8, len(d))
    restored.patterns[-1].branch = "Return"
    with pytest.raises(ValueError, match="one branch"):
        diffraction_map(restored, by_id, "Observed", "", axis="d (Å)", condition_step=1.0)
    hkls = parse_hkl_overlays("1 0 0; (1, 1, 0); 1 0 0")
    assert hkls == [(1, 0, 0), (1, 1, 0)]
    with pytest.raises(ValueError, match="0 0 0"):
        parse_hkl_overlays("0 0 0")
    tracks = reflection_tracks(hkls, [(row, float(row.condition or 0)) for row in restored.patterns],
                               restored.results, "d (Å)")
    assert [track.label for track in tracks] == ["(1 0 0)", "(1 1 0)"]
    assert tracks[0].style.color != tracks[1].style.color
    assert np.isnan(tracks[0].x).sum() == 2  # two branches must remain disconnected
    graph = graph_snapshot(restored, series_rows(restored, by_id))
    assert graph.current.waves is not None and graph.current.tables
    snapshot = pattern_snapshot(produced)
    (pattern,) = snapshot.current.graphs
    assert len({trace.color_igor for trace in pattern.traces}) == 4
    observed, calculated, background, difference = pattern.traces
    assert observed.mode == 3 and observed.line_width == 0  # markers only
    for trace in (calculated, background, difference):
        assert trace.mode == 0 and trace.line_style == 0  # solid lines
    assert calculated.line_width == 1.5
    assert all(trace.offset == (0, 0) for trace in pattern.traces[:-1])
    assert snapshot.current.waves is not None
    residual = pattern.traces[-1]
    values = next(wave.data for wave in snapshot.current.waves if wave.igor_path == residual.y_wave)
    np.testing.assert_allclose(values, np.where(produced.fit_mask, produced.residual, np.nan))
    assert residual.offset[1] < 0
    assert np.nanmax(values) + residual.offset[1] < min(
        np.nanmin(produced.observed), np.nanmin(produced.calculated), np.nanmin(produced.background),
    )


def test_reference_paths_and_revisions_stay_within_branch():
    sequence = Sequence(patterns=[Pattern("a", 0), Pattern("b", 1), Pattern("c", 2), Pattern("d", 3, branch="return")],
                        strategy=Strategy(mode="Reference-centered"), reference_id="b")
    assert [row.dataset_id for row in execution_order(sequence)] == ["b", "a", "c", "d"]
    sequence.results = {
        "b": {"revision": "r0", "status": "Accepted", "condition": 1., "values": {"a": 3.9}},
        "a": {"revision": "r1", "status": "Accepted", "dependencies": ["r0"]},
        "c": {"revision": "r2", "status": "Review required", "dependencies": ["r0"]},
        "d": {"revision": "r3", "status": "Accepted", "dependencies": []},
    }
    assert previous_records(sequence, sequence.patterns[0], sequence.results)[0]["revision"] == "r0"
    assert not previous_records(sequence, sequence.patterns[-1], sequence.results)
    sequence.commit("b", {"revision": "new", "status": "Rejected"})
    assert [sequence.results[key]["status"] for key in ("a", "c", "d")] == ["Stale", "Stale", "Accepted"]


def test_extrapolation_conditions_and_derived_values():
    cases = [{"revision": "near", "condition": 2., "values": {"a": 4.}},
             {"revision": "far", "condition": 0., "values": {"a": 4.2}}]
    assert seeded_value("a", "Extrapolate", 4.1, (3., 5.), Pattern("test", 3.), cases)[0] == pytest.approx(3.9)
    assert seeded_value("a", "Extrapolate", 4.1, (3., 5.), Pattern("test", 40.), cases) == (4., ("near",))
    value, branch = condition_from_filename("run_-3p4_loading.xy", r"(?P<value>-?\d+p\d+)_(?P<branch>loading)", .1)
    assert value == pytest.approx(-.34) and branch == "loading"
    cell = {"a": 4., "b": 5., "c": 6., "alpha": 90., "beta": 90., "gamma": 90.}
    assert cell_volume(cell) == pytest.approx(120.)
    values, errors = derived(cell, dict.fromkeys(cell, .01))
    assert values["Orthorhombic strain"] == pytest.approx(1 / 9)
    assert errors["Volume"] == pytest.approx(.01 * np.linalg.norm([30., 24., 20.]), rel=1e-4)

def test_sequence_window_runs_and_keeps_session_results(qtbot, monkeypatch):
    from materials_data_studio.modules.xrd.module import XrdModule
    from materials_data_studio.modules.xrd.peak_fitting.configuration import phase_document
    from materials_data_studio.modules.xrd.simulation import simulate_cif
    from materials_data_studio.modules.xrd.widget import XrdWidget

    phase, datasets, sequence = synthetic_series()
    simulation = simulate_cif(phase_document(phase), wavelength_a=1.540598, occupancy_preview=False)
    phase.metadata.update({
        "stick_two_theta_deg": simulation.two_theta_deg.tolist(),
        "stick_intensity": simulation.intensity.tolist(),
        "stick_hkl_labels": simulation.hkl_labels,
        "stick_d_spacing_a": simulation.d_spacing_a.tolist(),
    })
    session = ProjectState(datasets=[phase, *datasets])
    module = XrdModule(session)
    widget = module.create_widget()
    assert isinstance(widget, XrdWidget)
    qtbot.addWidget(widget)
    widget.restore_sequence_state({"sequences": [sequence.state()]})
    window = widget.open_sequence()
    qtbot.addWidget(window)
    assert widget.open_sequence() is window
    primary, residual = window.pattern_plot.getViewBox(), window.residual_plot.getViewBox()
    qtbot.waitUntil(lambda: primary.viewRange()[0][1] > 60.)
    np.testing.assert_allclose(residual.viewRange()[0], primary.viewRange()[0])
    window.run()
    qtbot.waitUntil(lambda: window.task is None and not window.queue, timeout=30000)
    assert len(window.sequence.results) == 3
    fit = window.selected_result()
    assert fit is not None
    for index in (1, 2, 3, 0):
        window.tabs.setCurrentIndex(index)
        qtbot.wait(10)
    assert window.map_data is not None
    assert not window.review_drawer.toggle.isChecked()
    review_key = window.selected()
    review_record = window.sequence.results[review_key]
    original = review_record.copy()
    review_record.update(status="Review required", warnings=["Rwp 25.00% exceeds the quality threshold of 10.00%."])
    window.draw_pattern()
    assert not window.pattern_review_reason.isHidden()
    assert "25.00%" in window.pattern_review_reason.text()
    assert "10.00%" in window.pattern_review_reason.text()
    review_record.update(original)
    window.draw_pattern()
    assert window.pattern_review_reason.isHidden()
    revisions = {key: record["revision"] for key, record in window.sequence.results.items()}
    window.review_drawer.toggle.setChecked(True)
    window.review_results.setCurrentCell(1, 0)
    assert window.selected() == datasets[1].dataset_id
    window.select_key(datasets[2].dataset_id)
    assert window.review_results.currentRow() == 2
    assert {key: record["revision"] for key, record in window.sequence.results.items()} == revisions
    window.tabs.setCurrentIndex(1)
    assert window.trend_spec.curves
    assert all(curve.style.marker_size == 5 for curve in window.trend_spec.curves)
    assert all(item.opts["symbolSize"] == 8 for item in window.trend_plot.listDataItems())
    from matplotlib.figure import Figure

    from materials_data_studio.tools.pxp_render import render_graph

    documents = []
    def transfer(document, *, parent):
        assert parent is window
        documents.append(document)

    monkeypatch.setattr(widget, "send_plot_document", transfer, raising=False)
    window.tabs.setCurrentIndex(3)
    window.send_graph()
    source = documents[0].render_source()
    graph = source.graphs[0]
    image = graph.images[0]
    assert source.wave(image.y_wave).data.tolist() == [-1., 1., 4.5, 9.5]
    assert source.wave("root:Condition").data.tolist() == [0., 2., 7.]
    figure = Figure()
    render_graph(figure, source, graph)
    assert figure.axes[0].collections[0].get_array().shape == (3, 2048)
    colorbar = next(axis for axis in figure.axes if axis.get_gid() == f"colorbar:{image.wave}")
    assert figure.axes[0].get_position().x1 < colorbar.get_position().x0 < colorbar.get_position().x1 < 1
    window.tabs.setCurrentIndex(0)
    window.open_in_peak_fitting()
    manual = widget._sequence_peak_window
    assert manual is not None and manual.apply_button.text() == "Apply to Sequence"
    before = window.sequence.results[window.selected()]["revision"]
    manual._apply_result()
    assert window.sequence.results[window.selected()]["revision"] != before, manual.status.toPlainText()
    assert "manual_fit" in window.sequence.results[window.selected()]
    manual.close()
    assert module.serialize_state()["sequential_le_bail"]["sequences"][0]["results"]

    import pyqtgraph as pg

    window.fit_range.measured.setChecked(False)
    window.fit_range.minimum.setValue(25.1)
    window.fit_range.maximum.setValue(66.0)
    assert window.sequence.strategy.fit_range == (25.1, 66.0)
    assert all(record["status"] == "Stale" for record in window.sequence.results.values())
    region = next(item for item in window.pattern_plot.items() if isinstance(item, pg.LinearRegionItem))
    region.setRegion((26., 64.))
    assert window.sequence.strategy.fit_range == (26.0, 64.0)
    window.exclusions.setText("35-36, 50.5-51")
    window.exclusions.editingFinished.emit()
    assert window.sequence.strategy.excluded == ((35., 36.), (50.5, 51.))
    for plot in (window.pattern_plot, window.residual_plot):
        regions = [tuple(item.getRegion()) for item in plot.items() if isinstance(item, pg.LinearRegionItem)]
        assert (35., 36.) in regions and (50.5, 51.) in regions
    window.exclusions.setText("36-35")
    assert not window.strategy_changed()
    assert window.sequence.strategy.excluded == ((35., 36.), (50.5, 51.))
    window.exclusions.setText("35-36, 50.5-51")
    serialized = module.serialize_state()["sequential_le_bail"]["sequences"][0]
    restored = Sequence.restore(serialized)
    assert restored.strategy.fit_range == (26.0, 64.0)
    limited, _ = configuration(datasets[2], phase, restored.strategy, restored.patterns[2], [], Event(), {})
    assert limited.fit_range == (26.0, 64.0)
    assert limited.excluded_ranges == ((35., 36.), (50.5, 51.))
    window.fit_range.measured.setChecked(True)
    assert window.sequence.strategy.fit_range is None


def test_quality_uses_structured_le_bail_convergence_and_measured_rwp():
    phase, datasets, sequence = synthetic_series()
    row = sequence.patterns[0]
    options = replace(sequence.strategy, require_converged=True, max_rwp=.25)
    dataset = datasets[0]
    config, _ = configuration(dataset, phase, options, row, [], Event())
    result = fit_pattern(replace(config, le_bail_cycles=1))
    assert result.statistics.le_bail_converged is False
    result.statistics.success = True
    result.statistics.le_bail_converged = True
    result.statistics.message = "`ftol` termination condition is satisfied."
    result.statistics.r_wp = .249

    def assess():
        return assemble_result(result, options, row, [], set(), 0., "", [],
                               initial_cell=config.initial_cell, crystal_system=config.crystal_system)

    assert assess()["status"] == "Accepted"
    result.statistics.r_wp = .254933
    assert assess()["warnings"] == ["Rwp 25.49% exceeds the quality threshold of 25.00%."]
    result.statistics.le_bail_converged = False
    assessment = assess()
    assert assessment["status"] == "Review required"
    assert assessment["warnings"] == [
        f"Le Bail did not stabilize within {result.statistics.cycles} cycles.",
        "Rwp 25.49% exceeds the quality threshold of 25.00%.",
    ]
    assert read_fit(assessment).statistics.le_bail_converged is False
    old_fit = assessment["fit"]["statistics"]
    old_fit.pop("le_bail_converged")
    assert read_fit(assessment).statistics.le_bail_converged is None


def test_quality_pause_can_continue_without_accepting_results(qtbot):
    from materials_data_studio.modules.xrd.module import XrdModule
    from materials_data_studio.modules.xrd.widget import XrdWidget

    phase, datasets, sequence = synthetic_series()
    sequence.strategy.max_rwp = 0.
    module = XrdModule(ProjectState(datasets=[phase, *datasets]))
    widget = module.create_widget()
    assert isinstance(widget, XrdWidget)
    qtbot.addWidget(widget)
    widget.restore_sequence_state({"sequences": [sequence.state()]})
    window = widget.open_sequence()
    qtbot.addWidget(window)
    try:
        window.run()
        qtbot.waitUntil(lambda: window.task is None and window.continue_button.isVisible(), timeout=30000)
        assert window.paused and len(window.queue) == 2
        assert window.statusBar().currentMessage()
        window.continue_button.click()
        qtbot.waitUntil(lambda: window.task is None and not window.queue, timeout=30000)
        results = list(window.sequence.results.values())
        assert len(results) == 3 and all(item["status"] == "Review required" for item in results)
        assert all(not item["dependencies"] for item in results)
        assert not window.paused and not window.continue_button.isVisible()
    finally:
        window.stop()
        qtbot.waitUntil(lambda: window.task is None, timeout=30000)


def test_filename_condition_decimal_formats_and_anchors(qtbot):
    from materials_data_studio.modules.xrd.sequential_dialogs import FilenameConditionDialog

    assert condition_from_filename("scan3_condition10p3_step4.dat") == (10.3, "")
    assert condition_from_filename("scan3_condition10_3_step4.dat") == (10.3, "")
    assert condition_from_filename("scan3_condition10.3_step4.dat") == (10.3, "")
    assert condition_from_filename("scan_27_0004-2K.dat", suffix="K") == (4.2, "")
    assert condition_from_filename("scan_-10-3K.dat", suffix="K") == (-10.3, "")
    assert condition_from_filename("scan_10-3K.dat", r"(?P<value>\d+-\d+)K") == (10.3, "")
    assert condition_from_filename("scan3_condition-10_3_step4.dat") == (-10.3, "")
    assert condition_from_filename("scan_10_3_27.dat") == (None, "")
    assert condition_from_filename("scan_10_3_27.dat", prefix="scan_", factor=.1) == (pytest.approx(1.03), "")
    assert condition_from_filename("scan_10_3_27.dat", suffix="_27") == (10.3, "")
    dialog = FilenameConditionDialog(["scan_10_3_27.dat"], (None, 1., "", ""), None)
    qtbot.addWidget(dialog)
    assert "10.3" not in dialog.preview.text()
    dialog.prefix.setText("scan_")
    assert "10.3" in dialog.preview.text()
    dialog.advanced.setChecked(True)
    dialog.expression.setText("(")
    assert not dialog.apply_button.isEnabled()


def test_sequence_pattern_bulk_selection_preserves_conditions(qtbot, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog

    from materials_data_studio.modules.xrd.module import XrdModule
    from materials_data_studio.modules.xrd.sequential_dialogs import ConditionsDialog

    phase, datasets, sequence = synthetic_series()
    widget = XrdModule(ProjectState(datasets=[phase, *datasets])).create_widget()
    qtbot.addWidget(widget)
    widget.restore_sequence_state({"sequences": [sequence.state()]})
    window = widget.open_sequence()
    qtbot.addWidget(window)
    first = window.patterns.item(0)
    assert not first.icon().isNull()
    assert "Pending" in first.data(Qt.ItemDataRole.AccessibleTextRole)
    assert "Pending" not in first.text()
    window.uncheck_all.click()
    qtbot.waitUntil(lambda: all(window.patterns.item(i).checkState() == Qt.CheckState.Unchecked for i in range(3)))
    assert not window.run_button.isEnabled()
    window.check_all.click()
    qtbot.waitUntil(lambda: all(window.patterns.item(i).checkState() == Qt.CheckState.Checked for i in range(3)))

    def uncheck(dialog):
        dialog.set_checked(False)
        assert all(dialog.grid.item(i, 0).checkState() == Qt.CheckState.Unchecked for i in range(3))
        dialog.read()
        return QDialog.DialogCode.Accepted

    enter_dialog = ConditionsDialog(sequence, window.datasets, window.phases.values(), window)
    qtbot.addWidget(enter_dialog)
    enter_dialog.show()
    qtbot.keyClick(enter_dialog.variable, Qt.Key.Key_Return)
    assert enter_dialog.result() == QDialog.DialogCode.Accepted

    monkeypatch.setattr(ConditionsDialog, "exec", uncheck)
    window.edit_conditions()
    assert len(window.sequence.patterns) == 3
    assert [row.condition for row in window.sequence.patterns] == [0., 2., 7.]
    assert not any(row.enabled for row in window.sequence.patterns)

def test_condition_map_preserves_knots_gaps_and_new_values():
    from materials_data_studio.modules.xrd.sequential_results import _condition_map

    coords = np.array([0., .5, 1.75, 3.])
    matrix = np.array([[0., np.nan], [1., 7.], [np.nan, 8.], [4., 3.]])
    for delta in (0., 1.):
        values = matrix + delta
        samples, grid = _condition_map(values, coords, .25, 14)
        expected = np.column_stack([np.interp(samples, coords, col, right=np.nan) for col in values.T])
        np.testing.assert_allclose(grid, expected, equal_nan=True)
        samples[0] = -2.
        assert _condition_map(values, coords, .25, 14)[0][0] == 0.


def test_native_and_reference_series_lattice_and_rwp(monkeypatch):
    from materials_data_studio.modules.xrd import native_xrd

    def run():
        phase, datasets, sequence = synthetic_series()
        output = []
        cache: dict[tuple, tuple] = {}
        for row, data in zip(sequence.patterns, datasets, strict=True):
            prev = previous_records(sequence, row, sequence.results)
            rec = refine_pattern(data, phase, sequence.effective(row), row, prev, Event(), lambda *_: None, cache)
            sequence.commit(row.dataset_id, rec)
            result = read_fit(rec)
            assert result is not None
            output.append([result.parameters["a"].value, result.statistics.r_wp])
        return output

    measured = run()
    monkeypatch.setattr(native_xrd, "profile_matrix", lambda *_: None)
    np.testing.assert_allclose(measured, run(), rtol=1e-8, atol=1e-10)

def test_prefetched_baseline_requires_identical_data_and_settings(monkeypatch):
    from concurrent.futures import Future

    from materials_data_studio.modules.xrd import sequential

    phase, datasets, sequence = synthetic_series()
    row = sequence.patterns[0]
    options = replace(sequence.effective(row), background=sequential.BACKGROUNDS[0])
    cancel = Event()
    dataset = datasets[0]
    observed = dataset.raw_data["intensity"]
    monkeypatch.setattr(sequential, "arpls_background", lambda y, **kwargs: np.full_like(y, 3.))
    prepared: Future = Future()
    prepared.set_result(sequential.prepare_background(observed, options, cancel))
    monkeypatch.setattr(sequential, "arpls_background", lambda y, **kwargs: np.full_like(y, 5.))

    def background(strategy):
        config, _ = configuration(dataset, phase, strategy, row, [], cancel, prepared_background=prepared)
        return config.current_background

    np.testing.assert_array_equal(background(options), 3.)
    np.testing.assert_array_equal(background(replace(options, smoothness=options.smoothness * 2)), 5.)
    dataset = replace(dataset, raw_data={**dataset.raw_data, "intensity": observed + 1.})
    np.testing.assert_array_equal(background(options), 5.)
