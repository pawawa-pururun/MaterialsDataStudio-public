"""Render real MDS widgets with synthetic inputs for development review.

Use --source to compare the archived previous implementation. This is a Qt
test harness, not automation of another application's Windows controls.
"""
from __future__ import annotations

# ruff: noqa: E402 -- source and display scale must be selected before Qt imports.
import argparse
import json
import os
import sys
from pathlib import Path
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--source", type=Path, default=ROOT / "src")
parser.add_argument("--output", type=Path, required=True)
parser.add_argument("--scale", default="1")
parser.add_argument("--hold", action="store_true")
parser.add_argument("--portfolio", action="store_true")
parser.add_argument("--width", type=int, default=1440)
parser.add_argument("--height", type=int, default=900)
parser.add_argument("--language", choices=("en", "ja"), default="en")
args = parser.parse_args()
sys.path.insert(0, str(args.source.resolve()))
args.output.mkdir(parents=True, exist_ok=True)
os.environ["QT_SCALE_FACTOR"] = args.scale
os.environ["MDS_SETTINGS_DIRECTORY"] = str(args.output / "settings")
os.environ["MDS_RECOVERY_DIRECTORY"] = str(args.output / "recovery")

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication, QTabWidget, QWidget

from materials_data_studio.core.measurement_branches import apply_branches
from materials_data_studio.core.models import Dataset, ModuleType
from materials_data_studio.modules.mpms.parser import parse_mpms_dc
from materials_data_studio.modules.ppms.generic import parse_generic_ppms_text
from materials_data_studio.modules.ppms.heat_capacity_parser import parse_heat_capacity_text
from materials_data_studio.modules.ppms.resistivity_parser import parse_resistivity_text
from materials_data_studio.modules.xrd.cif_backend import load_cif
from materials_data_studio.modules.xrd.cif_editor import CifEditorDialog
from materials_data_studio.modules.xrd.parser import parse_xrd_text
from materials_data_studio.modules.xrd.peak_fitting.fitting_window import XrdPeakFittingWindow
from materials_data_studio.modules.xrd.phase_store import PhaseStore
from materials_data_studio.modules.xrd.phase_window import PhaseSearchWindow
from materials_data_studio.modules.xrd.reference_dialog import ReferenceDatabaseDialog
from materials_data_studio.modules.xrd.simulation import simulate_cif
from materials_data_studio.plotting.appearance import active_plot_appearance
from materials_data_studio.tools.graph_fit_dialog import QuickFitDialog
from materials_data_studio.tools.graph_workflows import from_plot_spec
from materials_data_studio.tools.windows import MolarMassWindow
from materials_data_studio.ui.analysis_workbench import AnalysisWorkbench
from materials_data_studio.ui.branch_editor import BranchEditor
from materials_data_studio.ui.localization import set_language
from materials_data_studio.ui.preferences import PreferencesDialog
from materials_data_studio.ui.workspace_controller import WorkspaceController

app = QApplication([])
from manual_fonts import configure_capture_fonts

configure_capture_fonts(app)
app.setStyle("Fusion")
set_language(args.language)
manager = WorkspaceController(app)
welcome = manager.open_workspace("welcome")
welcome.hide()
window = manager.open_workspace("analysis")
window.setWindowTitle("MDS UI review - synthetic data")
window.resize(args.width, args.height)
window.show()
demo = ROOT / "docs/demo_data"
xrd = window._ensure_module_widget(0)
ppms = window._ensure_module_widget(2)
mpms = window._ensure_module_widget(1)
mpms._finish_import(demo / "mpms_mt_demo.dc.dat", parse_mpms_dc(demo / "mpms_mt_demo.dc.dat"))
parsed = parse_xrd_text(demo / "xrd_observed.xy")
observed = Dataset("Synthetic diffraction", ModuleType.XRD, {"x": parsed.x, "intensity": parsed.intensity},
                   metadata={"wavelength_a": 1.540598, "tags": ["demo"]})
window.state.add_dataset(observed)
xrd.refresh()
for widget, filename, parse in (
    (ppms.heat_capacity, "ppms_heat_capacity_demo.dat", parse_heat_capacity_text),
    (ppms.resistivity, "ppms_resistivity_demo.dat", parse_resistivity_text),
    (ppms.generic, "ppms_custom_demo.dat", parse_generic_ppms_text),
):
    path = demo / filename
    widget._add_result(path, parse(path.read_text()))

def settle():
    loop = QEventLoop()
    QTimer.singleShot(150, loop.quit)
    loop.exec()

inventory = []
def capture(widget, name):
    widget.show()
    settle()
    image = widget.grab()
    image.save(str(args.output / (name + ".png")))
    inventory.append({"name": name, "logical_size": [widget.width(), widget.height()],
                      "pixels": [image.width(), image.height()], "scale": args.scale,
                      "visible_widgets": sum(child.isVisible() for child in widget.findChildren(QWidget)),
                      "tabs": [[tabs.tabText(i) for i in range(tabs.count())] for tabs in widget.findChildren(QTabWidget)]})

phase = PhaseSearchWindow(window.state, xrd, store=PhaseStore(args.output / "phase"), selected_dataset_id=observed.dataset_id)
graph = window.open_native_graph(from_plot_spec(xrd.build_plot_spec()))
graph.hide()
observed.analysis_results["Peak fit"] = {"parameters": {"center": 30.92, "area": 120.38},
                                          "standard_errors": {"center": .004, "area": .21}, "point_count": 121}
workbench = AnalysisWorkbench(window)
for index in range(workbench.datasets.count()):
    item = workbench.datasets.item(index)
    item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole) == observed.dataset_id
                       else Qt.CheckState.Unchecked)
workbench.capture()
if graph.editor is None or graph.graph() is None:
    raise RuntimeError("The synthetic diffraction graph could not be opened")
quick_fit = QuickFitDialog(graph, graph.editor.document, graph.graph().name)
cif_path = demo / "demo_phase.cif"
cif_document = load_cif(cif_path)
cif_editor = CifEditorDialog(cif_document, window)
cif_settings = {"wavelength_a": 1.540598, "radiation": "Cu Kα1", "two_theta_range": (15, 85),
                "fwhm_deg": .18, "profile_step_deg": .01, "relative_scale": 1,
                "vertical_offset": 0, "target_dataset_id": None}
cif_pattern = simulate_cif(cif_document, wavelength_a=1.540598, two_theta_range=(15, 85),
                           fwhm_deg=.18, profile_step_deg=.01)
xrd._finish_cif_import(cif_path, cif_document, cif_settings, cif_pattern)
fitting = XrdPeakFittingWindow(window.state, apply_callback=lambda *_: None, parent=window)
calculator = MolarMassWindow(window)
for theme in ("light", "dark"):
    window.apply_theme(theme)
    window.module_tabs.setCurrentIndex(0)
    capture(welcome, "welcome_" + theme)
    welcome.hide()
    capture(window, "main_" + theme)
    xrd.dataset_list.density.setCurrentIndex(1)
    capture(window, "main_detailed_" + theme)
    xrd.dataset_list.density.setCurrentIndex(0)
    window.module_tabs.setCurrentIndex(1)
    capture(window, "mpms_" + theme)
    settings = mpms.findChild(QTabWidget, "SettingsNavigation")
    settings.setCurrentIndex(2)
    capture(window, "mpms_analysis_" + theme)
    settings.setCurrentIndex(0)
    for index, name in enumerate(("heat_capacity", "resistivity", "custom_plot")):
        window.module_tabs.setCurrentIndex(2)
        ppms.tabs.setCurrentIndex(index)
        capture(window, name + "_" + theme)
        settings = ppms.tabs.widget(index).findChild(QTabWidget, "SettingsNavigation")
        settings.setCurrentIndex(2)
        capture(window, name + "_analysis_" + theme)
        settings.setCurrentIndex(0)
    if hasattr(phase, "apply_theme"):
        phase.apply_theme(theme)
    capture(phase, "search_match_" + theme)
    if not phase._step1_ready:
        phase._peaks_ready([{"position": 32.0, "intensity": 100.0, "width": .15,
                            "included": True, "origin": "synthetic"}])
    phase.tabs.setCurrentIndex(1)
    capture(phase, "search_match_settings_" + theme)
    if hasattr(phase.form, "advanced_search"):
        phase.form.advanced_search.setChecked(True)
        capture(phase, "search_match_advanced_" + theme)
        phase.form.advanced_search.setChecked(False)
    phase.tabs.setCurrentIndex(0)
    phase.hide()
    references = ReferenceDatabaseDialog(phase.reference_manager, phase)
    capture(references, "reference_databases_" + theme)
    references.hide()
    for widget, name in ((graph, "graph_editor"), (fitting, "peak_fitting"), (calculator, "calculator")):
        if hasattr(widget, "apply_theme"):
            widget.apply_theme(theme)
        capture(widget, name + "_" + theme)
        widget.hide()
    fitting.steps.setTabEnabled(1, True)
    fitting.steps.setCurrentIndex(1)
    capture(fitting, "peak_fitting_settings_" + theme)
    fitting.steps.setCurrentIndex(0)
    fitting.steps.setTabEnabled(1, False)
    fitting.hide()
    if hasattr(graph, "property_search"):
        graph.property_search.setText("major length")
        capture(graph, "graph_property_search_" + theme)
        graph.property_search.clear()
        graph.hide()
    capture(cif_editor, "cif_editor_" + theme)
    cif_editor.hide()
    capture(quick_fit, "graph_quick_fit_" + theme)
    quick_fit.hide()
    for index, name in ((0, "workbench_results"), (1, "workbench_recipes")):
        workbench.tabs.setCurrentIndex(index)
        capture(workbench, name + "_" + theme)
    workbench.hide()
    preferences = PreferencesDialog(theme, active_plot_appearance(), window)
    capture(preferences, "preferences_" + theme)
    preferences.hide()
window.apply_theme("light")
fitting.show()
fitting._apply_arpls()
deadline = monotonic() + 30
while fitting._background_busy and monotonic() < deadline:
    settle()
if not fitting._background_ready:
    raise RuntimeError("Could not apply the demo background")
fitting.le_bail_cycles.setValue(5)
fitting._run_fit()
deadline = monotonic() + 60
while fitting._fit_worker is not None and monotonic() < deadline:
    settle()
if fitting._fit_worker is not None or fitting._result is None:
    raise RuntimeError("Could not complete the demo fit")
for tabs in fitting.findChildren(QTabWidget):
    if tabs is not fitting.steps and tabs.count() == 3:
        tabs.setCurrentIndex(2)
        break
fitting.apply_theme("light")
capture(fitting, "peak_fitting_log_light")
for tabs in fitting.findChildren(QTabWidget):
    if tabs is not fitting.steps and tabs.count() == 3:
        tabs.setCurrentIndex(1)
        break
capture(fitting, "peak_fitting_parameters_light")
fitting.hide()

root = ppms.generic.dataset_list.datasets()[0]
if hasattr(ppms.generic.dataset_list, "edit_branches"):
    rows = len(next(iter(root.raw_data.values())))
    apply_branches(window.state, root, [{"id": "synthetic-branch", "name": "Selected rows", "start": 0, "stop": min(rows-1, 29), "mode": "generic"}])
    ppms.generic.refresh()
    editor = BranchEditor(window.state, root, window)
    capture(editor, "custom_branches_dark")
    editor.hide()
if args.portfolio:
    from dataclasses import replace

    import numpy as np

    from materials_data_studio.core.models import PlotStyle
    from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
    from materials_data_studio.tools.graph_waves import make_wave
    from materials_data_studio.tools.pxp_model import (
        PxpAnnotationStyle,
        PxpAxis,
        PxpGraph,
        PxpGraphStyle,
        PxpImage,
        PxpLayoutItem,
    )

    window.apply_theme("light")
    window.module_tabs.setCurrentIndex(0)
    comparison = parse_xrd_text(demo / "xrd_comparison.xy")
    for name, values, color in (("Comparison scan", comparison, "#08A28D"),
                                 ("Reference scan", parsed, "#D87B19")):
        state = Dataset(name, ModuleType.XRD, {"x": values.x, "intensity": values.intensity},
                        plot_style=PlotStyle(color=color, legend_text=name),
                        metadata={"wavelength_a": 1.540598, "tags": ["demo"]})
        window.state.add_dataset(state)
    xrd.refresh()
    for dataset in xrd.dataset_list.datasets():
        dataset.metadata["normalization"] = "max_100"
    xrd.normalization.setCurrentIndex(xrd.normalization.findData("max_100"))
    xrd.stacking_offset.setValue(125)
    xrd.stacking.setCurrentIndex(xrd.stacking.findData("constant"))
    capture(window, "portfolio_diffraction")

    temperature = np.linspace(20, 300, 26)
    response = 0.15 + 0.75 * np.exp(-temperature / 80)
    spec = PlotSpec("Temperature (K)", "Response (a.u.)", [
        CurveSpec(temperature, response, "Cooling", PlotStyle(color="#008B99", marker="o", marker_size=2.5)),
        CurveSpec(temperature, response + 0.09, "Warming", PlotStyle(color="#C34167", marker="s", marker_size=2.5)),
    ])
    graph_document = from_plot_spec(spec)
    chart_style = PxpGraphStyle(margins=(("left", 55), ("bottom", 42), ("top", 20), ("right", 12)),
                                font_size=9, font_family="Arial")
    legend = PxpAnnotationStyle(anchor="RT", x_percent=-4, y_percent=-4, font_size=8, frame=0)
    response_graph = graph_document.current.graphs[0]
    graph_document.current.graphs = (replace(response_graph, name="Response", style=chart_style, legend_style=legend),)
    graph_document.current.layout["Response"] = graph_document.current.layout.pop(response_graph.name)

    for name, plot in (
        ("Diffraction", PlotSpec("2θ (deg)", "Intensity (a.u.)", [
            CurveSpec(parsed.x, parsed.intensity, "Observed", PlotStyle(color="#2563EB")),
            CurveSpec(comparison.x, comparison.intensity, "Comparison", PlotStyle(color="#DF7D25")),
        ])),
        ("Transition", PlotSpec("Temperature (K)", "Signal (a.u.)", [
            CurveSpec(temperature, np.tanh((temperature - 100) / 27), "Signal", PlotStyle(color="#7652A7", marker="o", marker_size=2.5)),
        ])),
    ):
        document = from_plot_spec(plot)
        wave_paths = {}
        for wave in document.current.waves:
            renamed = make_wave(f"{name}_{wave.name}", wave.data)
            wave_paths[wave.igor_path] = renamed.igor_path
            graph_document.current.waves += (renamed,)
        chart = document.current.graphs[0]
        traces = tuple(replace(trace, x_wave=wave_paths.get(trace.x_wave, trace.x_wave),
                               y_wave=wave_paths[trace.y_wave]) for trace in chart.traces)
        graph_document.current.graphs += (replace(chart, name=name, traces=traces, style=chart_style,
                                                   legend_style=legend,
                                                   legend_raw=chart.legend_raw if len(traces) > 1 else ""),)

    x, y = np.meshgrid(np.linspace(-3, 3, 128), np.linspace(-3, 3, 100), indexing="ij")
    signal = np.exp(-((x - 1)**2 + (y + .6)**2)) + .7 * np.exp(-((x + 1.1)**2 + (y - 1.1)**2))
    image_wave = make_wave("Mapping_signal", signal)
    image_style = replace(chart_style, margins=(("left", 53), ("bottom", 42), ("top", 20), ("right", 61)))
    image = PxpGraph("Mapping", style=image_style, axes=(PxpAxis("bottom", "Scan X"), PxpAxis("left", "Scan Y")),
                     images=(PxpImage(image_wave.igor_path, color_table="Turbo", colorbar_visible=True,
                                      colorbar_style=PxpAnnotationStyle(anchor="LC", x_percent=104, width=10, font_size=8)),))
    page = PxpGraph("Figure", window_kind="Layout", style=PxpGraphStyle(window_size=(840, 720)),
                    layout_items=(PxpLayoutItem("Response", (0, 4, 410, 352)),
                                  PxpLayoutItem("Diffraction", (420, 4, 835, 352)),
                                  PxpLayoutItem("Transition", (0, 352, 410, 704)),
                                  PxpLayoutItem("Mapping", (420, 352, 835, 704))))
    graph_document.current.waves += (image_wave,)
    graph_document.current.graphs += (image, page)
    portfolio = window.open_native_graph(graph_document)
    portfolio.resize(1500, 900)
    for category in portfolio.tree.findItems("Figure", Qt.MatchFlag.MatchExactly | Qt.MatchFlag.MatchRecursive):
        portfolio.tree.setCurrentItem(category)
    geometry = portfolio.property_selector.findText("Geometry")
    if geometry >= 0:
        portfolio.property_selector.setCurrentIndex(geometry)
    capture(portfolio, "portfolio_figure")
    portfolio.hide()

(args.output / "inventory.json").write_text(json.dumps(inventory, indent=2), encoding="utf-8")
if args.hold:
    window.module_tabs.setCurrentIndex(0)
    window.show()
    app.exec()
else:
    phase.hide()
    window.hide()
    print(f"Captured {len(inventory)} synthetic UI views at Qt scale {args.scale}")
