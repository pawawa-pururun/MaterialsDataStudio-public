"""Pass synthetic project and graph files through the three native OS runners."""

import os
import sys
from dataclasses import replace
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np

from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.core.session import load_session, save_session
from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
from materials_data_studio.tools.graph_document import load_graph_document, save_graph_document
from materials_data_studio.tools.graph_workflows import from_plot_spec


def main(stage: int) -> None:
    folder = Path("exchange")
    folder.mkdir(exist_ok=True)
    project = folder / "project.mdss"
    figure = folder / "figure.mdsg"
    x = np.linspace(10, 85, 100_000)
    y = np.sin(x) + 1
    if stage == 1:
        state = ProjectState()
        state.add_dataset(Dataset("合成", ModuleType.XRD, {"x": x, "intensity": y}))
        graph = from_plot_spec(PlotSpec("Angle", "Signal", [CurveSpec(x, y, "合成")]))
    else:
        state = load_session(project)
        graph = load_graph_document(figure)
    item = state.datasets[0]
    view = graph.current.graphs[0]
    trace = view.traces[0]
    assert item.display_name == "合成"
    assert state.axis_settings.get("exchange", []) == list(range(1, stage))
    if stage > 1:
        assert trace.line_width == stage - 1
    wave = graph.render_source().wave(trace.y_wave)
    assert wave is not None
    np.testing.assert_allclose(np.asarray(wave.data, dtype=float), y, atol=1e-12)
    np.testing.assert_allclose(np.asarray(item.raw_data["x"], dtype=float), x, atol=1e-12)
    np.testing.assert_allclose(np.asarray(item.raw_data["intensity"], dtype=float), y, atol=1e-12)
    state.axis_settings.setdefault("exchange", []).append(stage)
    graph.current.graphs = (replace(view, traces=(replace(trace, line_width=float(stage)),)),)
    saves, loads = [], []
    for _ in range(3):
        start = perf_counter()
        save_session(state, project)
        save_graph_document(figure, graph)
        saved = perf_counter()
        reopened = load_session(project)
        redraw = load_graph_document(figure)
        loads.append((perf_counter() - saved) * 1000)
        saves.append((saved - start) * 1000)
        assert reopened.axis_settings["exchange"] == list(range(1, stage + 1))
        assert redraw.current.graphs[0].traces[0].line_width == stage
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf8") as summary:
        print(f"{sys.platform} · 100,000 points · project + graph · median of three runs\n\n"
              f"Save {median(saves):.1f} ms · Open {median(loads):.1f} ms", file=summary)


if __name__ == "__main__":
    main(int(sys.argv[1]))
