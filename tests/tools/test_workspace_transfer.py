"""Graph Editor receives collision-free snapshots in one undoable operation."""
from __future__ import annotations

import numpy as np
import pytest

from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.tools.graph_history import GraphEditorController
from materials_data_studio.tools.graph_workflows import from_plot_spec
from materials_data_studio.tools.workspace_transfer import merge_plot


@pytest.mark.parametrize("mode", ["waves", "graph", "traces"])
def test_plot_transfer_is_undoable_and_preserves_target(mode, qapp):
    x = np.array([1., 2., 3.])
    incoming = from_plot_spec(PlotSpec("X (K)", "Y (A)", [CurveSpec(x, x + 1, "Synthetic", error_y=x * 0.1)]))
    target = from_plot_spec(PlotSpec("X (K)", "Y (A)", [CurveSpec(x, x * 2, "Synthetic")]))
    before = target.current
    after = merge_plot(target, incoming, mode=mode, graph_name="MDS_Plot")
    assert len(after.waves or ()) == 5
    assert target.current is before
    editor = GraphEditorController(target, saved=True)
    editor.commit(before, after, "Synthetic transfer")
    assert editor.dirty and editor.history.count() == 1
    assert len(target.current.graphs) == (2 if mode == "graph" else 1)
    if mode == "traces":
        assert len(target.current.graphs[0].traces) == 2
        assert target.current.graphs[0].traces[0].name != target.current.graphs[0].traces[1].name
        assert target.current.graphs[0].axes == before.graphs[0].axes
        reference = target.current.graphs[0].traces[1].error_high
        assert reference is not None
        error = target.render_source().wave(reference)
        assert error is not None
        np.testing.assert_allclose(error.data, x * .1)
    editor.history.undo()
    assert not editor.dirty and target.current == before
    editor.history.redo()
    assert editor.dirty
