"""Local stdio adapter for the native Mac workspace.

Shared workflows own analysis, documents and offscreen rendering.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from matplotlib.figure import Figure

from materials_data_studio import macos_figure_actions as figures
from materials_data_studio.core.models import ModuleType
from materials_data_studio.core.recent_documents import recent_documents, remember_document
from materials_data_studio.core.recovery import (
    discard_recovery,
    find_graph_recovery_paths,
    find_recovery_candidates,
    recovery_directory,
    recovery_summary,
)
from materials_data_studio.core.session import load_session, save_session
from materials_data_studio.core.settings import create_settings
from materials_data_studio.core.startup_routing import LAST_SETTING, WORKSPACES, workspace_for
from materials_data_studio.macos_analysis import (
    Diffraction,
    Heat,
    Magnetization,
    Transport,
)
from materials_data_studio.macos_analysis_controls import (
    REPORT_ERRORS,
    describe,
    fit_fields,
    heat_exclusions,
    option,
    sections,
    set_field,
    set_fit_range,
    set_option,
    set_style,
    style_fields,
)
from materials_data_studio.macos_cif_workspace import CifWorkspace
from materials_data_studio.macos_fields import Task, run_task
from materials_data_studio.macos_fit_workspace import FitWorkspace
from materials_data_studio.macos_graph_format import NativeProperties
from materials_data_studio.macos_graph_io import GraphTextImport, export_graph
from materials_data_studio.macos_phase_workspace import PhaseWorkspace
from materials_data_studio.macos_plot import (
    InteractivePlot,
    render_preview,
)
from materials_data_studio.macos_preferences import (
    read_preferences,
    reset_preferences,
    save_preferences,
)
from materials_data_studio.macos_sequence import SequenceWorkspace
from materials_data_studio.macos_session import AnalysisSession
from materials_data_studio.macos_utilities import run_utility
from materials_data_studio.macos_workbench import Workbench
from materials_data_studio.macos_workspace_updates import WorkspaceUpdates
from materials_data_studio.modules.xrd.peak_fitting.models import PeakFitResult
from materials_data_studio.plotting.appearance import (
    active_plot_appearance,
    load_plot_appearance,
    set_active_plot_appearance,
)
from materials_data_studio.plotting.matplotlib_backend import export_figure
from materials_data_studio.plotting.palettes import FIGURE_PALETTES, PALETTE_STOPS, apply_palette
from materials_data_studio.plotting.plot_spec import PlotSpec
from materials_data_studio.tools.command_engine import CommandEngine, execute_document_command
from materials_data_studio.tools.command_services import DocumentServices
from materials_data_studio.tools.graph_controller import GraphController
from materials_data_studio.tools.graph_document import (
    EditableGraphDocument,
    load_graph_document,
    save_graph_document,
)
from materials_data_studio.tools.graph_render import IgorMatplotlibRenderer

PREVIOUS_NATIVE_DOCUMENT = "workspaces/macos_previous_document"


class Workspace:
    def __init__(self) -> None:
        self.saved_versions: dict[Path, tuple[int, int, int]] = {}
        self.plots: dict[str, InteractivePlot] = {}
        self.reset_view: str | None = None
        self.analysis: AnalysisSession | None = None
        self.editor: GraphController | None = None
        self.graph_hit: tuple[str, Any, dict] | None = None
        self.selection = ""
        self.table_name = ""
        self.table_start = 0
        self.column_start = 0
        self.commands: CommandEngine | None = None
        self.command_output: list[str] = []
        self.table_is_wave = False
        self.kind = "welcome"
        self.stop = figures.StopToken()
        self.template_files: dict[str, Any] = {}
        self.import_preview: dict[str, Any] | None = None
        self.cif_structure: CifWorkspace | None = None
        self.phase: PhaseWorkspace | None = None
        self.phase_plot: PlotSpec | None = None
        self.sequence: SequenceWorkspace | None = None
        self.fit: FitWorkspace | None = None
        self.fit_plot: PlotSpec | PeakFitResult | None = None
        self.analysis_job: Task | None = None
        self.analysis_feedback = ""
        self.analysis_view = "main"
        self.graph_fit_summary: str | None = None
        self.workbench: Workbench | None = None
        self.workbench_preview: PlotSpec | None = None
        self.graph_recovered = False
        self.graph_recovery_path: Path | None = None
        self.graph_recovery_state = None
        self.graph_import: GraphTextImport | None = None
        self.updates = WorkspaceUpdates()
        self.system_theme = "light"
        self.copied_style: dict[str, Any] | None = None
        self.refresh_preferences()

    def refresh_preferences(self) -> None:
        preferences = read_preferences()
        self.theme = preferences["theme"]
        self.density = preferences["density"]
        self.plot_theme = preferences["plotTheme"]
        self.startup_mode = preferences["startup"]
        set_active_plot_appearance(load_plot_appearance())

    @property
    def effective_theme(self) -> str:
        return self.system_theme if self.theme == "system" else self.theme

    @property
    def analysis_plot_theme(self) -> str:
        return self.effective_theme if self.plot_theme == "application" else self.plot_theme

    def open_startup_workspace(self) -> None:
        settings = create_settings()
        previous = str(settings.value(LAST_SETTING, "welcome"))
        mode = self.startup_mode
        if mode == "restore":
            raw_path = str(settings.value(PREVIOUS_NATIVE_DOCUMENT, ""))
            path = Path(raw_path)
            if path.is_absolute() and path.is_file() and workspace_for(path) == previous:
                self.open(path)
                return
        if mode in {"last", "restore"}:
            mode = previous
        if mode == "analysis":
            self.start_analysis()
        elif mode == "graph":
            self.start_graph()

    def phase_action(self, action: str, request: dict[str, Any]) -> dict[str, Any]:

        assert self.analysis is not None
        if action == "open":
            widget = self.analysis.active_widget()
            if not isinstance(widget, Diffraction):
                raise ValueError("Phase Search–Match is available in the XRD workspace.")
            self.phase = PhaseWorkspace(widget, request.get("id"))
        if self.phase is None:
            raise ValueError("Open Phase Search–Match first.")
        if action == "close":
            if self.phase.window._busy:
                raise ValueError("Stop the current calculation before closing Phase Search–Match.")
            self.phase.save()
            self.phase = None
            self.phase_plot = None
            return self.snapshot()
        if action != "open":
            self.phase.act(action, request)
        if self.phase.window._theme != self.analysis_plot_theme:
            self.phase.window._theme = self.analysis_plot_theme
            self.phase.window.queue_preview()
        phase = self.phase.snapshot()
        if self.phase.pending_checkpoint and not phase["busy"]:
            self.phase.save()
            self.analysis.checkpoint()
            self.phase.pending_checkpoint = False
        spec = self.phase.window.plot
        phase["previewUnchanged"] = spec is self.phase_plot
        if spec is not self.phase_plot:
            self.phase_plot = spec
            if spec and spec.curves:
                phase.update(self.register_plot("phase", spec))
        return {**self.snapshot(include_preview=False), "phase": phase}

    def fit_action(self, action: str, request: dict[str, Any]) -> dict[str, Any]:

        assert self.analysis is not None
        if action == "open":
            widget = self.analysis.active_widget()
            if not isinstance(widget, Diffraction):
                raise ValueError("Peak Fitting is available in the XRD workspace.")
            self.fit = FitWorkspace(widget)
        if self.fit is None:
            raise ValueError("Open Peak Fitting first.")
        if action == "transfer":
            from materials_data_studio.tools.graph_workflows import from_plot_spec

            window = self.fit.window
            result = window._result
            if self.fit.busy or window.sequence_apply is not None or result is None or window.main_plot is None:
                raise ValueError("Complete a single fit first.")
            lines = [f"Rwp = {result.statistics.r_wp:.3%}"]
            for key, parameter in result.parameters.items():
                if key in {"a", "b", "c", "alpha", "beta", "gamma"}:
                    lines.append(f"{key} = {parameter.value:.6g} {parameter.unit}")
            doc = from_plot_spec(window.main_plot)
            first, *rest = doc.current.graphs
            doc.current = replace(doc.current, graphs=(figures.annotated(first, "\n".join(lines)), *rest))
            self.fit.save()
            self.fit = None
            self.fit_plot = None
            self.open_graph_document(doc)
            return self.snapshot()
        if action == "return":
            window = self.fit.window
            if self.fit.busy or window.sequence_apply is None:
                raise ValueError("Finish the sequence fit first.")
            if request.get("apply"):
                if window._result is None or not window.sequence_apply(window._result, window._configuration()):
                    raise ValueError("The fit or its input changed. Reopen the pattern.")
                self.analysis.checkpoint()
            self.fit = None
            self.fit_plot = None
            return self.snapshot()
        if action == "template":
            from materials_data_studio.modules.xrd.sequential import Pattern, Sequence
            from materials_data_studio.modules.xrd.sequential_actions import template_strategy

            if self.fit.busy:
                raise ValueError("Wait for peak fitting to finish.")
            self.fit.set_fields(request)
            window = self.fit.window
            config = window._configuration()
            result = window._result if request.get("fitted") else None
            options = template_strategy(config, result, (window.arpls_smoothness.value(), window.arpls_ratio.value(),
                                                         window.arpls_iterations.value()))
            self.fit.save()
            saved = window.xrd.sequence_state()
            sequence = Sequence(name=request.get("name", "").strip() or "Peak Fitting", strategy=options,
                                patterns=[Pattern(config.dataset_id)], reference_id=config.dataset_id)
            window.xrd.restore_sequence_state({"active": sequence.sequence_id,
                "sequences": [*saved.get("sequences", []), sequence.state()]})
            self.analysis.state.modified = True
            self.analysis.checkpoint()
            self.fit = None
            self.fit_plot = None
            return self.snapshot()
        if action == "close":
            if self.fit.busy:
                raise ValueError("Wait for the current calculation before closing Peak Fitting.")
            self.fit.save()
            self.fit = None
            self.fit_plot = None
            return self.snapshot()
        if action not in {"open", "initial"}:
            self.fit.act(action, request)
        fit = self.fit.snapshot()
        if self.fit.pending_checkpoint and not fit["busy"]:
            self.fit.save()
            self.analysis.checkpoint()
            self.fit.pending_checkpoint = False
        window = self.fit.window
        plot = window._result or window.main_plot
        if "fit" in self.plots and self.plots["fit"].theme != self.analysis_plot_theme:
            self.fit_plot = None
        fit["previewUnchanged"] = plot is self.fit_plot
        if plot is not self.fit_plot:
            self.fit_plot = plot
            if window.main_plot is not None and window.main_plot.curves and window.residual_plot is not None:
                fit.update(self.register_plot("fit", window.main_plot, window.residual_plot, fit=window))
        return {**self.snapshot(include_preview=False), "fit": fit}

    def start_analysis(self, path: Path | None = None) -> None:
        from materials_data_studio.core.project_state import ProjectState

        if path:
            self.remember_version(path)
        state = load_session(path) if path else ProjectState()
        window = AnalysisSession(state)
        if self.analysis is not None:
            self.cif_structure = None
            self.phase = None
            self.phase_plot = None
            self.fit = None
            self.fit_plot = None
            self.workbench = None
            self.workbench_preview = None
        self.analysis = window
        self.kind = "analysis"
        self.analysis_view = "main"

    def start_graph(self, path: Path | None = None) -> None:
        from materials_data_studio.tools.graph_h5xp import load_h5xp
        from materials_data_studio.tools.graph_waves import empty_document
        from materials_data_studio.tools.pxp_backend import Igor2Backend

        suffix = path.suffix.lower() if path else ""
        if path is None:
            document = empty_document()
        elif suffix == ".mdsg":
            self.remember_version(path)
            document = load_graph_document(path)
        elif suffix == ".h5xp":
            document = load_h5xp(path)
        else:
            document = EditableGraphDocument.from_pxp(Igor2Backend().open(path))
        self.open_graph_document(document, path if suffix == ".mdsg" else None)

    def open_graph_document(self, document: EditableGraphDocument, path: Path | None = None) -> None:
        self.table_name = ""
        self.graph_import = None
        self.graph_recovered = False
        self.graph_recovery_path = None
        self.graph_recovery_state = None
        self.graph_hit = None
        self.editor = GraphController(document, saved=path is not None)
        self.editor.path = path
        self.selection = document.current.graphs[0].name if document.current.graphs else ""
        self.commands = CommandEngine(DocumentServices(document))
        self.command_output.clear()
        self.graph_fit_summary = None
        self.kind = "graph"

    def open(self, path: Path) -> None:
        match path.suffix.lower():
            case ".mdss" | ".mdsession":
                self.start_analysis(path)
            case ".mdsg" | ".h5xp" | ".pxp":
                self.start_graph(path)
            case ".xy" | ".ras" | ".rasx":
                # Finder opens are additive. Keep any in-progress graph and analysis session.
                previous_kind, previous_view = self.kind, self.analysis_view
                previous = self.analysis
                module = previous.state.active_module if previous is not None else None
                try:
                    if previous is None:
                        self.start_analysis()
                    self.kind = "analysis"
                    self.analysis_action("module", {"value": ModuleType.XRD.value})
                    self.import_data(path)
                except Exception:
                    self.kind, self.analysis_view, self.analysis = previous_kind, previous_view, previous
                    if previous is not None and module is not None:
                        previous.state.active_module = module
                    raise
                return
            case _:
                raise ValueError("Choose an MDS session, graph document, or Igor experiment.")
        remember_document(path)

    def import_data(self, path: Path, options: dict[str, Any] | None = None) -> None:
        from materials_data_studio.core.source_io import import_source
        from materials_data_studio.modules.mpms.parser import parse_mpms_dc
        from materials_data_studio.modules.ppms.io import _parse_source
        from materials_data_studio.modules.xrd.parser import parse_xrd_rasx, parse_xrd_text

        window = self.analysis
        assert window is not None
        widget: Any = window.active_widget()
        assert widget is not None
        match window.state.active_module:
            case ModuleType.XRD:
                if path.suffix.lower() == ".cif":
                    self.simulate_cif(path, options)
                    return
                parser = parse_xrd_rasx if path.suffix.lower() == ".rasx" else parse_xrd_text
                source = import_source(path, parser)
                self.stop.check()
                if source.result.ambiguous and path.suffix.lower() != ".rasx":
                    from materials_data_studio.modules.xrd.parser import parse_mapped_xrd_rows
                    from materials_data_studio.tools.graph_waves import (
                        column_names,
                        detect_start,
                        text_rows,
                    )

                    delimiter = options["delimiter"] if options else "Auto"
                    rows = text_rows(source.data.decode("utf-8-sig", errors="replace"), delimiter)
                    if options is None:
                        start = detect_start(rows)
                        width = max((len(row) for row in rows[start:start + 100]), default=2)
                        names = column_names(rows, start) if start < len(rows) else []
                        self.import_preview = {"path": str(path), "start": start + 1,
                                               "columns": [names[i] if i < len(names) and names[i]
                                                           else f"Column {i + 1}" for i in range(width)],
                                               "rows": rows[start:start + 5]}
                        return
                    parsed = parse_mapped_xrd_rows(rows, options)
                    widget._finish_text_import(path, source, mapped=(parsed, options))
                    self.import_preview = None
                else:
                    widget._finish_text_import(path, source)
            case ModuleType.MPMS:
                source = import_source(path, parse_mpms_dc)
                self.stop.check()
                widget._finish_import(path, source)
            case ModuleType.PPMS:
                source = import_source(path, _parse_source)
                self.stop.check()
                kind, parsed = source.result
                target = {"heat_capacity": widget.heat_capacity, "resistivity": widget.resistivity,
                          "generic": widget.generic}[kind]
                target._add_result(path, parsed, source)
                widget.tabs.setCurrentIndex(widget.views.index(target))
        window.checkpoint()

    def simulate_cif(self, path: Path, options: dict[str, Any] | None) -> None:
        assert self.analysis is not None
        widget = self.analysis.active_widget()
        assert isinstance(widget, Diffraction)
        structure = CifWorkspace(None, path, widget.wavelength_preset.currentText(), widget.wavelength.value())
        if options is None:
            self.cif_structure = structure
            return
        settings = {**structure.settings, **options, "width": options["width"] if options["broadened"] else None}
        structure.apply(widget, {"settings": settings}, self.stop)
        self.analysis.checkpoint()
        self.cif_structure = None

    def cif_action(self, action: str, request: dict[str, Any]) -> None:
        assert self.analysis is not None
        widget = self.analysis.active_widget()
        if not isinstance(widget, Diffraction):
            raise ValueError("Switch to XRD to edit a CIF structure.")
        if action == "open":
            dataset = next(d for d in self.analysis.state.datasets if d.dataset_id == request["id"])
            self.cif_structure = CifWorkspace(dataset, None, widget.wavelength_preset.currentText(), widget.wavelength.value())
        elif action == "close":
            self.cif_structure = None
        elif self.cif_structure is None:
            raise ValueError("Open a CIF structure first.")
        elif action == "revert":
            self.cif_structure.document.revert()
        elif action == "review":
            self.cif_structure.document = self.cif_structure.edited_document(request)
        elif action == "save":
            self.cif_structure.save_as(request)
        elif action == "apply":
            self.cif_structure.apply(widget, request, self.stop)
            self.analysis.checkpoint()
            self.cif_structure = None
        else:
            raise ValueError("Unknown CIF structure action.")

    def analysis_plot(self) -> PlotSpec | None:
        assert self.analysis is not None
        active = self.analysis.active_analysis()
        if self.analysis_view == "residual" and self.residual_plot(active) is not None:
            return active.residual
        return active.current_spec

    @staticmethod
    def residual_plot(active: Any) -> PlotSpec | None:
        if isinstance(active, Magnetization) and (active.tabs.currentIndex() or active.mt_mode.currentData() == "chi_t"):
            return None
        if not active.residual or not active.residual.curves:
            return None
        return active.residual

    def analysis_fields(self) -> dict[str, Any]:
        assert self.analysis is not None
        widget = self.analysis.active_analysis()
        subviews: dict[str, Any] = {}
        for group, tabs in (
            ("workspace", getattr(self.analysis.active_widget(), "tabs", None)),
            ("plot", getattr(widget, "plot_tabs", None)),
        ):
            if tabs is not None:
                subviews[group] = {"labels": [tabs.tabText(i) for i in range(tabs.count())],
                                   "index": tabs.currentIndex()}
        return subviews

    def analysis_action(self, action: str, request: dict[str, Any]) -> None:
        assert self.analysis is not None
        window = self.analysis
        if action == "module":
            module = ModuleType(request["value"])
            window.state.active_module = module
            window.active_widget()
            self.analysis_view = "main"
        elif action == "tab":
            widget, workspace = window.active_widget(), window.active_analysis()
            tabs = {"workspace": getattr(widget, "tabs", None),
                    "plot": getattr(workspace, "plot_tabs", None)}[request["group"]]
            if tabs is None or not 0 <= request["index"] < tabs.count():
                raise ValueError("Analysis view is unavailable.")
            tabs.setCurrentIndex(request["index"])
            window.active_analysis().refresh_plot()
            self.analysis_view = "main"
        elif action == "analysis_view":
            widget = window.active_analysis()
            value = request["value"]
            if value not in {"main", "residual"} or (value == "residual" and self.residual_plot(widget) is None):
                raise ValueError("This plot is unavailable.")
            self.analysis_view = value
        elif action in {"visibility_all", "palette", "move_dataset"}:
            datasets = [d for d in window.active_analysis().dataset_list.datasets()
                        if not d.metadata.get("measurement_container")]
            if action == "visibility_all":
                for dataset in datasets:
                    dataset.visible = request["visible"] is True
            elif action == "palette":
                apply_palette(datasets, request["name"])
                active = window.active_analysis()
                if isinstance(active, Transport):
                    for item in datasets:
                        bridge = item.metadata.get("measurement_branch", {}).get("bridge")
                        if bridge:
                            active._bridge_setting(item, bridge)["style"] = item.plot_style.to_dict()
            else:
                direction = request["direction"]
                if direction not in (-1, 1):
                    raise ValueError("Invalid move direction.")
                if isinstance(window.active_analysis(), Diffraction):
                    parent = next(d.metadata.get("phase_parent") for d in datasets if d.dataset_id == request["id"])
                    datasets = [d for d in datasets if d.metadata.get("phase_parent") == parent]
                if not window.state.move_in_subset([d.dataset_id for d in datasets], request["id"], direction):
                    return
            window.state.modified = True
            window.refresh_analysis_modules()
        elif action == "visibility":
            dataset = next(d for d in window.state.datasets if d.dataset_id == request["id"])
            dataset.visible = request["visible"] is True
            window.state.modified = True
            window.refresh_analysis_modules()
        elif action == "dataset_edit":
            from materials_data_studio.core.measurement_branches import (
                duplicate_measurements,
                remove_measurements,
                rename_measurement,
                root_dataset,
            )

            active = window.active_analysis()
            dataset = next(d for d in active.dataset_list.datasets() if d.dataset_id == request["id"])
            root = root_dataset(window.state, dataset)
            operation = request["operation"]
            if isinstance(active, Diffraction) and operation in {"duplicate", "remove"}:
                from materials_data_studio.modules.xrd.phase_overlays import (
                    duplicate_patterns,
                    remove_patterns,
                )

                selected = [dataset, *(d for d in active.dataset_list.datasets()
                                       if d.metadata.get("phase_parent") == dataset.dataset_id)]
                if operation == "duplicate":
                    duplicate_patterns(window.state, selected)
                else:
                    remove_patterns(window.state, selected)
            elif operation == "duplicate":
                if root is dataset:
                    window.state.add_dataset(dataset.duplicate())
                else:
                    duplicate_measurements(window.state, [dataset])
            elif operation == "remove":
                if root is not dataset and len(root.metadata["branch_definitions"]) == 1:
                    dataset = root
                remove_measurements(window.state, [dataset])
            elif operation == "properties":
                rename_measurement(window.state, dataset, request["name"])
                dataset.metadata["tags"] = [tag.strip() for tag in request["tags"].split(",") if tag.strip()]
            else:
                raise ValueError("Unsupported dataset operation.")
            active.refresh()
            self.analysis_view = "main"
        elif action == "dataset":
            workspace = window.active_analysis()
            workspace.dataset_list.select(request["id"])
            workspace.refresh()
            self.analysis_view = "main"
            return
        elif action == "xrd_all":
            widget = window.active_analysis()
            if not isinstance(widget, Diffraction) or not widget.dataset_list.current_dataset():
                raise ValueError("Select an XRD pattern.")
            if request["id"] == "normalization":
                widget._apply_normalization_to_all()
            elif request["id"] == "wavelength":
                widget._apply_wavelength_to_all()
            else:
                raise ValueError("Unsupported bulk change.")
        elif action == "xrd_option":
            if window.state.active_module != ModuleType.XRD:
                raise ValueError("Switch to XRD to edit a diffraction setting.")
            widget = window.active_widget()
            name = request["id"]
            if name not in {field["id"] for field in self.xrd_options()}:
                raise ValueError("Unknown diffraction setting.")
            if name == "phase_label_color" and not re.fullmatch("#[a-fA-F0-9]{6}", request["value"]):
                raise ValueError("Use #RRGGBB.")
            set_field(widget, name, request["value"])
            dataset = widget.dataset_list.current_dataset()
            if name.startswith("phase_label_") and dataset:
                task = widget._resolve_labels(dataset, run_task, self.set_analysis_feedback)
                if task:
                    self.analysis_job = task
                    task.finished.connect(self.finish_analysis_job)
        elif action in {"estimate_background", "clear_background"}:
            widget = window.active_analysis()
            dataset = widget.dataset_list.current_dataset()
            if not isinstance(widget, Diffraction) or not dataset or dataset.dataset_id != request["id"] or not widget.experimental():
                raise ValueError("Select an experimental XRD pattern.")
            self.analysis_feedback = ""
            if action == "estimate_background":
                self.analysis_job = widget.estimate_background(dataset, self.set_analysis_feedback)
                self.analysis_job.finished.connect(self.finish_analysis_job)
                return
            widget._remove_background(dataset)
            widget.background_enabled.setChecked(False)
        elif action in {"recipe", "background"}:
            from materials_data_studio.core.analysis_workflows import read_recipe, run_recipe

            dataset = next(d for d in window.state.datasets if d.dataset_id == request["id"])
            recipe = read_recipe(Path(request["path"])) if action == "recipe" else {
                "format": "mds-analysis-recipe", "version": 1, "module": dataset.module_type.value,
                "name": "XRD Background", "steps": [{"operation": action}],
            }
            if action == "background":
                widget = window.active_analysis()
                if not isinstance(widget, Diffraction):
                    raise ValueError("Select XRD first.")
                recipe["steps"][0]["parameters"] = {
                    "smoothness": widget.arpls_smoothness.value(),
                    "convergence_ratio": widget.arpls_ratio.value(),
                    "max_iterations": widget.arpls_iterations.value(),
                }
            result = run_recipe(dataset, recipe)
            window.accept_recipe(dataset, result)
        else:
            raise ValueError(f"Unknown analysis command: {action}")
        window.checkpoint()

    def analysis_control_action(self, action: str, request: dict[str, Any]) -> dict[str, Any]:
        assert self.analysis is not None
        window = self.analysis
        widget = window.active_analysis()
        if action == "analysis_stop" and self.analysis_job is not None:
            self.analysis_job.cancelled.set()
        if action == "analysis_run":
            key = request["id"]
            if not any(key == name for section in sections(widget) for name, _ in section.buttons):
                raise ValueError("This analysis operation is unavailable.")
            if widget.dataset_list.current_dataset() is None:
                raise ValueError("Select a dataset in the navigator first.")
            self.analysis_feedback = ""
            operation = getattr(widget, key)
            if key in REPORT_ERRORS:
                task = operation(on_error=self.set_analysis_feedback)
            else:
                task = operation()
            if isinstance(task, Task):
                self.analysis_job = task
                task.finished.connect(self.finish_analysis_job)
            else:
                window.checkpoint()
        elif action == "analysis_style":
            set_style(widget, request)
            window.checkpoint()
        elif action == "analysis_range":
            if self.analysis_view != "main" or self.plots["main"].token != request["token"]:
                raise ValueError("The active plot has changed.")
            set_fit_range(widget, request["bounds"], exclude=request.get("exclude") is True)
            window.checkpoint()
        elif action == "analysis_setting":
            set_option(widget, request["id"], request["value"])
            window.checkpoint()
        was_busy = self.analysis_job is not None
        if self.analysis_job is not None:
            self.analysis_job.poll()
        return self.snapshot(include_preview=(not self.analysis_job and (was_busy or action != "analysis_poll")))

    def set_analysis_feedback(self, text: str) -> None:
        self.analysis_feedback = text

    def finish_analysis_job(self) -> None:
        assert self.analysis is not None and self.analysis_job is not None
        if self.analysis_job.cancelled.is_set():
            self.analysis_feedback = "Analysis stopped."
        self.analysis_job = None
        self.analysis.checkpoint()

    def xrd_options(self) -> list[dict[str, Any]]:
        assert self.analysis is not None
        if self.analysis.state.active_module != ModuleType.XRD:
            return []
        widget = self.analysis.active_widget()
        result = []
        dataset = widget.dataset_list.current_dataset()
        meta = dataset.metadata if dataset else {}
        for name, label in (
            ("display_axis", "Display axis"), ("log_y_axis", "Logarithmic intensity"),
            ("legend_enabled", "Show Legend"), ("stacking", "Stacking"), ("stacking_offset", "Stack offset"),
            ("normalization", "Normalization"), ("scale", "Scale"),
            ("offset", "Offset"), ("wavelength_preset", "Radiation"), ("wavelength", "Wavelength (Å)"),
            ("arpls_smoothness", "Background smoothness"), ("arpls_ratio", "Convergence ratio"),
            ("arpls_iterations", "Maximum iterations"),
            ("background_enabled", "Subtract background"),
            ("particle_size", "Particle size (nm)"), ("isotropic_strain", "Isotropic strain (%)"),
            ("orientation_enabled", "Preferred orientation"), ("orientation_geometry", "Geometry"),
            ("orientation_h", "h"), ("orientation_k", "k"), ("orientation_l", "l"),
            ("orientation_alignment", "Alignment"),
            ("phase_lift", "Above peak (%)"), ("phase_tick_offset", "Below pattern (%)"),
            ("phase_label_enabled", "Reflection labels"), ("phase_label_formula", "Show formula"),
            ("phase_label_all", "Label all peaks"), ("phase_label_font", "Label font"),
            ("phase_label_color", "Label color"), ("phase_label_size", "Label size"),
            ("phase_label_angle", "Label angle"),
            ("difa", "TOF DIFA"), ("difc", "TOF DIFC"), ("tzero", "TOF TZERO"),
        ):
            if name.startswith("arpls_") and not widget.experimental():
                continue
            if name == "background_enabled" and (not dataset or "background" not in dataset.processed_data):
                continue
            if (name.startswith("orientation_") or name in {"particle_size", "isotropic_strain"}) and (
                not meta.get("is_simulated_phase") or not meta.get("edited_cif") or meta.get("is_reference_pattern")
            ):
                continue
            if name.startswith("phase_") and meta.get("phase_annotation") != ("ticks" if name == "phase_tick_offset" else "matched"):
                continue
            if name in {"scale", "offset", "normalization", "wavelength", "wavelength_preset"} and widget.dataset_list.current_dataset() is None:
                continue
            if field := option(widget, name, label):
                result.append(field)
        return result

    def graph_fit(self, request: dict[str, Any]) -> None:
        from materials_data_studio.tools.graph_fit import cursor_limits, quick_fit, trace_values
        from materials_data_studio.tools.graph_fit_result import fit_state

        assert self.editor is not None
        doc = self.editor.document
        x, y, sigma = trace_values(doc, self.selection, request["trace"])
        model = request["model"]
        limits = request.get("limits") or cursor_limits(doc, self.selection, request["trace"])
        lo, hi = limits or (None, None)
        weighted = request.get("weighted") is True
        if weighted and sigma is None:
            raise ValueError("Choose a trace with Y-error bars to use uncertainty weights.")
        result = quick_fit(x, y, model, lo, hi, sigma if weighted else None)
        after = fit_state(doc, self.selection, request["trace"], result, request.get("report") is True)
        self.editor.commit(doc.current, after, f"Quick Fit {model}")
        self.graph_fit_summary = result.summary()

    def table_model(self) -> Any:
        from materials_data_studio.tools.graph_cells import DocumentTable
        from materials_data_studio.tools.pxp_model import PxpTable

        assert self.editor is not None
        document = self.editor.document
        source = document.render_source()
        if self.table_is_wave:
            wave = source.wave(self.table_name)
            if wave is None or len(wave.shape) > 2:
                raise ValueError("The selected wave is unavailable or has more than two dimensions.")
            table = PxpTable(wave.name, (wave.igor_path,))
        else:
            table = next((t for t in source.table_definitions if t.name == self.table_name), None)
            if table is None:
                raise ValueError("The selected table is unavailable.")
        return DocumentTable(document, table)

    def table_data(self) -> dict[str, Any]:
        model = self.table_model()
        from materials_data_studio.tools.graph_cells import column_title
        first = min(self.column_start, max(0, (len(model.columns) - 1) // 64 * 64))
        stop = min(first + 64, len(model.columns))
        count = model.rows
        start = max(0, min(self.table_start, max(0, (count - 1) // 50) * 50))
        return {
            "name": self.table_name, "start": start, "total": count,
            "columnCount": len(model.columns), "firstColumn": first,
            "stats": [figures.stats(model, col) for col in range(first, stop)],
            "columns": [column_title(model.table, wave, col) for wave, col, _ in model.columns[first:stop]],
            "rows": [[model.value(row, col) for col in range(first, stop)]
                     for row in range(start, min(start + 50, count))],
        }

    def edit_cell(self, request: dict[str, Any]) -> None:
        from materials_data_studio.tools.graph_waves import put_waves

        model = self.table_model()
        wave = model.edit(request["row"], request["column"], request["value"])
        assert self.editor is not None
        doc = self.editor.document
        self.editor.commit(doc.current, put_waves(doc, [wave], overwrite=True), "Edit Table Cell")

    def import_graph_data(self, action: str, request: dict[str, Any]) -> dict[str, Any]:
        from materials_data_studio.tools.graph_waves import append_itx_waves
        from materials_data_studio.tools.igor_itx import read_itx

        if self.editor is None:
            raise ValueError("Open a graph document first.")
        editor, document = self.editor, self.editor.document
        if action == "open":
            path = Path(request["path"])
            if path.suffix.lower() == ".itx":
                loaded = append_itx_waves(document, read_itx(path))
                self.stop.check()
                editor.commit(document.current, loaded, "Load Igor Text waves")
                return self.snapshot(include_preview=False)
            mapping = GraphTextImport(path)
            self.stop.check()
            self.graph_import = mapping
        elif action == "apply" and self.graph_import is not None:
            updated = self.graph_import.apply(document, request)
            editor.commit(document.current, updated, "Load general text waves")
            self.graph_import = None
            return self.snapshot()
        elif action == "cancel":
            self.graph_import = None
            return self.snapshot(include_preview=False)
        elif action != "preview":
            raise ValueError("Unknown graph import operation.")
        if self.graph_import is None:
            raise ValueError("Select a text file to preview first.")
        preview = self.graph_import.preview(request)
        return {**self.snapshot(include_preview=False), "graphImport": preview}

    def transfer_plot(self, note: str = "", *, mode: str = "new", target: str = "",
                      staging: Path | None = None) -> None:
        from materials_data_studio.plotting.igor_export import GraphExportState
        from materials_data_studio.tools.graph_workflows import from_plot_spec

        assert self.analysis is not None
        spec = self.analysis_plot()
        if spec is None or not spec.curves:
            raise ValueError("Import or select a dataset first.")
        state = GraphExportState("MDS", "", "", "", [])
        self.analysis.add_waves(state)
        doc = from_plot_spec(spec, extra_waves=state.waves)
        if staging:
            from materials_data_studio.tools.graph_document import save_graph_document

            save_graph_document(staging, doc)
            return
        self.receive_plot(doc, mode, target, note)

    def receive_plot(self, incoming: EditableGraphDocument, mode: str, target: str, note: str) -> None:
        from materials_data_studio.tools.workspace_transfer import merge_plot

        if mode == "new":
            if note.strip() and incoming.current.graphs:
                first, *rest = incoming.current.graphs
                incoming.current = replace(incoming.current, graphs=(figures.annotated(first, note.strip()), *rest))
            self.open_graph_document(incoming)
            return
        if not self.editor:
            raise ValueError("Select a graph document.")
        doc = self.editor.document
        after = merge_plot(doc, incoming, mode=mode, graph_name=target)
        selected = after.graphs[-1].name if mode == "graph" else self.selection if mode == "waves" else target
        if mode != "waves" and note.strip():
            after.graphs = tuple(figures.annotated(g, note.strip()) if g.name == selected else g for g in after.graphs)
        self.editor.commit(doc.current, after, "Transfer Analysis Plot")
        self.kind = "graph"
        self.selection = selected
        self.table_name = ""
        self.graph_fit_summary = None

    def workbench_action(self, action: str, request: dict[str, Any]) -> dict[str, Any]:
        assert self.analysis is not None
        if action == "open":
            self.workbench = Workbench(self.analysis)
        if self.workbench is None:
            raise ValueError("Open Analysis Workbench first.")
        if action == "close":
            if self.workbench.jobs:
                raise ValueError("Stop the current recipe or wait for it to finish before closing.")
            self.workbench = None
            self.workbench_preview = None
            return self.snapshot()
        if action == "linked":
            if self.graph_has_changes:
                raise ValueError("Save the current graph before creating a new one.")
            document, name = self.workbench.linked_document(request, self.stop)
            self.open_graph_document(document)
            self.selection = name
            self.workbench = None
            self.workbench_preview = None
            return self.snapshot()
        plot = self.workbench.act(action, request) if action != "open" else None
        if plot is not None:
            from materials_data_studio.tools.graph_workflows import from_plot_spec

            if self.graph_has_changes:
                raise ValueError("Save the current graph before creating a new one.")
            document = from_plot_spec(plot)
            if style_name := request.get("style"):
                styles = json.loads(str(create_settings().value("macos/style_kits", "{}")))
                if style_name not in styles:
                    raise ValueError("Select an available style kit.")
                controller = GraphController(document, saved=False)
                figures.apply_style(controller, document.current.graphs[0].name, styles[style_name])
            self.workbench = None
            self.workbench_preview = None
            self.open_graph_document(document)
            return self.snapshot()
        workbench = self.workbench.snapshot()
        spec = self.workbench.preview
        workbench["previewUnchanged"] = spec is self.workbench_preview
        if spec is not self.workbench_preview:
            self.workbench_preview = spec
            if spec is not None:
                workbench.update(self.register_plot("workbench", spec))
        return {**self.snapshot(include_preview=False), "workbench": workbench}

    def graph_template(self, request: dict[str, Any]) -> None:
        from materials_data_studio.macos_standard_figures import build_saved
        from materials_data_studio.tools.graph_figure_templates import (
            PRESETS,
            capture_figure,
        )

        assert self.editor is not None
        doc = self.editor.document
        settings = create_settings()
        saved = json.loads(str(settings.value(PRESETS, "{}")))
        name = request["name"].strip()
        if not name:
            raise ValueError("Enter a template name.")
        action = request["command"]
        if action == "graph_template_standard":
            from materials_data_studio.macos_standard_figures import build

            selected, state = build(doc, request, self.template_files, self.stop)
            self.template_files.clear()
            self.editor.commit(doc.current, state, "Create Graph from Template")
            self.selection = selected
            self.graph_fit_summary = None
            self.table_name = ""
            return
        if action == "graph_template_save_inputs":
            from materials_data_studio.macos_standard_figures import input_recipe

            if name in saved and not request.get("overwrite"):
                raise ValueError("This template already exists.")
            saved[name] = input_recipe(doc, request, self.template_files, saved)
        elif action == "graph_template_save":
            if not self.selection:
                raise ValueError("Select a graph first.")
            if name in saved and not request.get("overwrite"):
                raise ValueError("This template already exists.")
            saved[name] = {"figure": capture_figure(doc, doc.graph(self.selection)), "fields": {}}
        elif name not in saved:
            raise ValueError("Template no longer available.")
        elif action == "graph_template_delete":
            del saved[name]
        else:
            selected, state = build_saved(doc, request, self.template_files, saved[name]["figure"], self.stop)
            self.stop.check()
            self.template_files.clear()
            self.editor.commit(doc.current, state, "Create Graph from Template")
            self.selection = selected
            self.graph_fit_summary = None
            self.table_name = ""
            return
        settings.setValue(PRESETS, json.dumps(saved, ensure_ascii=False, allow_nan=False))
        settings.sync()

    @staticmethod
    def graph_template_list() -> list[dict]:
        from materials_data_studio.macos_standard_figures import saved_templates
        from materials_data_studio.tools.graph_figure_templates import PRESETS

        try:
            return saved_templates(json.loads(str(create_settings().value(PRESETS, "{}"))))
        except (KeyError, TypeError, ValueError, AttributeError):
            return []

    @staticmethod
    def style_kit_list() -> list[dict[str, Any]]:
        try:
            saved = json.loads(str(create_settings().value("macos/style_kits", "{}")))
            if not isinstance(saved, dict):
                return []
            items: list[dict[str, Any]] = []
            for name, style in sorted(saved.items()):
                if not isinstance(style, dict):
                    continue
                colors = [
                    str(t["color"]) for t in style.get("traces", [])
                    if isinstance(t, dict) and isinstance(t.get("color"), str)
                ][:6]
                items.append({"id": str(name), "name": str(name), "colors": colors})
            return items
        except (KeyError, TypeError, ValueError, AttributeError):
            return []

    def style_action(self, action: str, request: dict[str, Any]) -> None:
        assert self.editor is not None
        if action == "style_copy":
            graph = self.editor.document.graph(self.selection)
            self.copied_style = figures.extract_style(graph)
            return
        if action == "style_paste":
            if self.copied_style is None:
                raise ValueError("Copy a figure style first.")
            figures.apply_style(self.editor, self.selection, self.copied_style, "Paste Style")
            return
        if action == "style_kit_export":
            graph = self.editor.document.graph(self.selection)
            dest = Path(request["path"])
            name = str(request.get("name") or dest.stem or self.selection).strip() or "Style Kit"
            figures.save_style_file(dest, name, figures.extract_style(graph))
            return
        settings = create_settings()
        try:
            saved = json.loads(str(settings.value("macos/style_kits", "{}")))
            if not isinstance(saved, dict):
                saved = {}
        except (TypeError, ValueError):
            saved = {}
        if action == "style_kit_import":
            name, style = figures.load_style_file(Path(request["path"]))
            saved[name] = style
            settings.setValue("macos/style_kits", json.dumps(saved, ensure_ascii=False, allow_nan=False))
            settings.sync()
            if self.selection:
                figures.apply_style(self.editor, self.selection, style, f"Apply Style Kit: {name}")
            return
        name = str(request.get("name", "")).strip()
        if not name:
            raise ValueError("Enter a style kit name.")
        if action == "style_kit_save":
            graph = self.editor.document.graph(self.selection)
            saved[name] = figures.extract_style(graph)
            settings.setValue("macos/style_kits", json.dumps(saved, ensure_ascii=False, allow_nan=False))
            settings.sync()
            return
        if action == "style_kit_delete":
            saved.pop(name, None)
            settings.setValue("macos/style_kits", json.dumps(saved, ensure_ascii=False, allow_nan=False))
            settings.sync()
            return
        if action == "style_kit_apply":
            style = saved.get(name)
            if not isinstance(style, dict):
                raise ValueError("The style kit is no longer available.")
            figures.apply_style(self.editor, self.selection, style, f"Apply Style Kit: {name}")

    @staticmethod
    def custom_palettes() -> dict[str, list[str]]:
        try:
            raw = json.loads(str(create_settings().value("macos/custom_palettes", "{}")))
            if not isinstance(raw, dict):
                return {}
            result: dict[str, list[str]] = {}
            for name, colors in raw.items():
                if isinstance(name, str) and isinstance(colors, list):
                    valid = [str(c) for c in colors if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)]
                    if valid:
                        result[name] = valid
            return result
        except (TypeError, ValueError, AttributeError):
            return {}

    def custom_palette_action(self, action: str, request: dict[str, Any]) -> None:
        settings = create_settings()
        saved = self.custom_palettes()
        name = str(request.get("name", "")).strip()
        if not name:
            raise ValueError("Enter a palette name.")
        if action == "custom_palette_delete":
            saved.pop(name, None)
        else:
            raw_colors = request.get("colors")
            colors = [
                str(c) for c in (raw_colors if isinstance(raw_colors, list) else [])
                if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)
            ]
            if not colors:
                raise ValueError("Add at least one valid hex color.")
            saved[name] = colors[:12]
        settings.setValue("macos/custom_palettes", json.dumps(saved, ensure_ascii=False, allow_nan=False))
        settings.sync()
        if action == "custom_palette_save" and request.get("apply") is True and self.editor is not None and self.selection:
            figures.graph_edit(
                self.editor,
                self.selection,
                {"command": "recolor", "graph": self.selection, "palette": f"custom:{name}"},
                custom_palettes=saved,
            )

    @staticmethod
    def workflow_recipe_list() -> list[dict[str, Any]]:
        try:
            raw = json.loads(str(create_settings().value("macos/workflow_recipes", "{}")))
            if not isinstance(raw, dict):
                return []
            items: list[dict[str, Any]] = []
            for name, recipe in sorted(raw.items()):
                if not isinstance(recipe, dict):
                    continue
                parts: list[str] = []
                if isinstance(recipe.get("style"), dict):
                    parts.append("Style")
                if recipe.get("autoPolish"):
                    parts.append("Auto-Polish")
                if recipe.get("preflightFix"):
                    parts.append("Preflight")
                style_obj = recipe.get("style")
                traces = style_obj.get("traces", []) if isinstance(style_obj, dict) else []
                colors = [
                    str(tr["color"]) for tr in (traces if isinstance(traces, list) else [])
                    if isinstance(tr, dict) and isinstance(tr.get("color"), str)
                ][:6]
                items.append({
                    "id": str(name),
                    "name": str(name),
                    "detail": " · ".join(parts) if parts else "Recipe",
                    "colors": colors,
                })
            return items
        except (TypeError, ValueError, AttributeError):
            return []

    def workflow_recipe_action(self, action: str, request: dict[str, Any]) -> None:
        assert self.editor is not None
        settings = create_settings()
        try:
            raw = json.loads(str(settings.value("macos/workflow_recipes", "{}")))
            saved: dict[str, Any] = raw if isinstance(raw, dict) else {}
        except (TypeError, ValueError):
            saved = {}
        name = str(request.get("name", "")).strip()
        if not name:
            raise ValueError("Enter a recipe name.")
        if action == "workflow_recipe_delete":
            saved.pop(name, None)
            settings.setValue("macos/workflow_recipes", json.dumps(saved, ensure_ascii=False, allow_nan=False))
            settings.sync()
            return
        if action == "workflow_recipe_save":
            graph = self.editor.document.graph(self.selection)
            saved[name] = {
                "style": figures.extract_style(graph),
                "autoPolish": bool(request.get("autoPolish", True)),
                "preflightFix": bool(request.get("preflightFix", True)),
            }
            settings.setValue("macos/workflow_recipes", json.dumps(saved, ensure_ascii=False, allow_nan=False))
            settings.sync()
            return
        if action == "workflow_recipe_apply":
            recipe = saved.get(name)
            if not isinstance(recipe, dict):
                raise ValueError("The workflow recipe is no longer available.")
            style = recipe.get("style")
            if isinstance(style, dict):
                figures.apply_style(self.editor, self.selection, style, f"Apply Recipe: {name}")
            if recipe.get("autoPolish"):
                figures.auto_polish(self.editor, self.selection)
            if recipe.get("preflightFix"):
                figures.preflight_fix(self.editor, self.selection)

    def graph_command(self, source: str, *, graph_name: str | None = None) -> None:
        assert self.editor is not None and self.commands is not None
        services = self.commands.services
        target = graph_name if graph_name is not None else self.selection
        if target:
            services.context.update(graph=target, selected_kind="graph")
        else:
            services.context.pop("graph", None)
        output = execute_document_command(self.editor, self.commands, source)
        self.command_output.extend(line[:12_000] for line in ["> " + source, output.message or "OK", *output.warnings])
        self.command_output = self.command_output[-60:]
        self.table_name = ""
        self.validate_selection()

    def graph_trace(self, request: dict[str, Any]) -> None:
        assert self.editor is not None
        target_name = str(request.get("graph") or self.selection)
        graph = self.editor.document.graph(target_name)
        index = next((i for i, trace in enumerate(graph.traces) if trace.name == request["trace"]), -1)
        if index < 0:
            raise ValueError("The trace is no longer available.")
        field, value = request["field"], request["value"]
        if field == "move" and type(value) is int and value in {-1, 1}:
            from materials_data_studio.tools.graph_waves import reorder_traces

            names = [trace.name for trace in graph.traces]
            if 0 <= index + value < len(names):
                names.insert(index + value, names.pop(index))
                self.editor.edit_graph(reorder_traces(graph, names), "Reorder traces")
            return
        if field == "visible" and isinstance(value, bool):
            option, argument = "hide", str(int(not value))
        elif field == "color" and isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", value):
            from materials_data_studio.plotting.colors import igor_color

            option, argument = "rgb", "(" + ",".join(map(str, igor_color(value))) + ")"
        elif field == "mode" and type(value) is int and value in {0, 2, 3, 4, 5, 6}:
            option, argument = "mode", str(value)
        elif field in {"line_width", "marker_size"} and isinstance(value, (int, float)) and not isinstance(value, bool) and .01 <= value <= 100:
            option, argument = {"line_width": "lsize", "marker_size": "msize"}[field], str(float(value))
        else:
            raise ValueError("Choose a valid trace appearance setting.")
        self.graph_command(f"ModifyGraph {option}[{index}]={argument}", graph_name=target_name)

    def validate_selection(self) -> None:
        if self.editor is None:
            return
        graphs = self.editor.document.current.graphs
        if self.selection not in {graph.name for graph in graphs}:
            self.selection = graphs[0].name if graphs else ""

    def graph_axis(self, request: dict[str, Any]) -> None:
        assert self.editor is not None
        target_name = str(request.get("graph") or self.selection)
        name = str(request["axis"])
        raw_limits = request.get("limits")
        limits: tuple[float, float] | None = None
        if raw_limits is not None:
            if not isinstance(raw_limits, list) or len(raw_limits) != 2 or not all(math.isfinite(float(v)) for v in raw_limits) or float(raw_limits[0]) == float(raw_limits[1]):
                raise ValueError("Enter two different, finite axis limits.")
            limits = (float(raw_limits[0]), float(raw_limits[1]))
        sync = request.get("syncLayoutX" if name == "bottom" else "syncLayoutY")
        figures.update_axes(self.editor, target_name, {name: limits}, label=str(request["label"]), sync=sync)

    def graph_annotation_edit(self, request: dict[str, Any]) -> None:
        assert self.editor is not None
        doc = self.editor.document
        target_name = str(request.get("graph") or self.selection)
        ann_name = str(request.get("name", ""))
        new_text = str(request.get("text", ""))
        graph = doc.graph(target_name)
        if not any(a.name == ann_name for a in graph.annotations):
            raise ValueError("Annotation is unavailable.")
        updated_annotations = tuple(
            replace(a, raw=new_text) if a.name == ann_name else a
            for a in graph.annotations
        )
        updated_graphs = tuple(
            replace(g, annotations=updated_annotations) if g.name == target_name else g
            for g in doc.current.graphs
        )
        self.editor.commit(doc.current, replace(doc.current, graphs=updated_graphs), "Edit Annotation")

    def autosave(self) -> None:
        if self.analysis is not None:
            self.analysis.save_recovery()
        editor = self.editor
        if editor is None or not self.graph_has_changes:
            return
        state = editor.document.current
        if self.graph_recovery_state is state and self.graph_recovery_path and self.graph_recovery_path.exists():
            return
        if self.graph_recovery_path is None:
            self.graph_recovery_path = recovery_directory() / f"graph-recovery-{os.getpid()}-{uuid4().hex}.mdsg"
        self.graph_recovery_path.parent.mkdir(parents=True, exist_ok=True)
        save_graph_document(self.graph_recovery_path, editor.document)
        self.graph_recovery_state = state

    @property
    def graph_has_changes(self) -> bool:
        return bool(self.editor and self.editor.dirty and (
            self.editor.history.count() or self.graph_recovered or
            (self.editor.path is None and self.editor.document.current.graphs)
        ))

    def recovery_action(self, action: str, request: dict[str, Any]) -> dict[str, Any]:
        if action == "close":
            return self.snapshot(include_preview=False)
        paths = [*(entry.path for entry in find_recovery_candidates()), *find_graph_recovery_paths()]
        if action == "restore" or action == "delete":
            path = next((item for item in paths if str(item) == request["id"]), None)
            if path is None:
                raise ValueError("The selected recovery file is no longer available.")
            if action == "restore":
                if path.suffix.lower() == ".mdss":
                    self.start_analysis(path)
                    assert self.analysis is not None
                    self.analysis.state.path = None
                    self.analysis.state.recovery_source = path
                    self.analysis.state.modified = True
                    self.analysis.reset(clean=False)
                else:
                    self.open_graph_document(load_graph_document(path))
                    self.graph_recovered = True
                return self.snapshot()
            allowed = {recovery_directory().resolve(), (Path(tempfile.gettempdir()) / "MaterialsDataStudio-graph-recovery").resolve()}
            if request.get("confirmed") is not True or path.resolve().parent not in allowed:
                raise ValueError("Confirm deletion of an application-owned recovery file.")
            path.unlink(missing_ok=True)
            paths.remove(path)
        elif action != "list":
            raise ValueError("Unknown recovery operation.")
        entries = []
        for path in paths:
            try:
                info = path.stat()
            except FileNotFoundError:
                continue
            entries.append({"id": str(path), "kind": "analysis" if path.suffix.lower() == ".mdss" else "graph",
                            "name": path.name, "summary": recovery_summary(path), "bytes": info.st_size,
                            "modified": info.st_mtime})
        return {**self.snapshot(include_preview=False), "recovery": entries}

    @staticmethod
    def version_of(path: Path) -> tuple[int, int, int]:
        info = path.stat()
        return info.st_ino, info.st_mtime_ns, info.st_size

    def remember_version(self, path: Path) -> None:
        self.saved_versions[path.resolve()] = self.version_of(path)

    def save(self, path: Path, kind: str | None = None) -> None:
        previous = self.saved_versions.get(path.resolve())
        if previous and (not path.exists() or self.version_of(path) != previous):
            raise ValueError("Document changed on disk. Use Save As to keep both versions.")
        kind = self.kind if kind is None else kind
        if kind == "analysis" and path.suffix.lower() == ".mdss":
            assert self.analysis is not None
            window = self.analysis
            window.update_state()
            save_session(window.state, path)
            window.mark_clean()
        elif kind == "graph" and path.suffix.lower() == ".mdsg":
            assert self.editor is not None
            self.editor.save(path)
            self.graph_recovered = False
            discard_recovery(self.graph_recovery_path)
            self.graph_recovery_state = None
        else:
            raise ValueError("Choose .mdss for an analysis session or .mdsg for a graph document.")
        self.remember_version(path)
        remember_document(path)

    def export(self, path: Path, options: dict[str, Any]) -> None:
        if self.kind == "analysis":
            self.export_analysis(path, options)
        elif self.kind == "graph" and (self.selection or path.suffix.lower() == ".h5xp"):
            assert self.editor is not None
            if "panels" in options and options.get("rowsPerPage") and path.suffix.lower() == ".pdf":
                from materials_data_studio.macos_graph_io import panel_pdf

                panel_pdf(path, self.editor.document, options)
            elif "panels" in options:
                doc, page = figures.panel_grid(
                    self.editor.document, options["panels"], options["columns"], annotate=True,
                    sharing=options.get("sharing", "none"))
                export_graph(path, doc, page, options)
            else:
                export_graph(path, self.editor.document, self.selection, options)
        else:
            raise ValueError("Select a graph to export.")

    def export_analysis(self, path: Path, options: dict[str, Any]) -> None:
        from materials_data_studio.plotting.figure_export import (
            export_plot_curves,
            figure_export_spec,
        )

        spec = self.analysis_plot()
        if spec is None or not spec.curves:
            raise ValueError("There is no analysis plot to export.")
        suffix = path.suffix.lower()
        if suffix in {".csv", ".tsv", ".itx"}:
            indices = options.get("curves", list(range(len(spec.curves))))
            if not isinstance(indices, list) or any(type(i) is not int or not 0 <= i < len(spec.curves) for i in indices):
                raise ValueError("Select valid curves to export.")
            export_plot_curves(path, spec, indices)
        elif suffix == ".h5xp":
            from materials_data_studio.plotting.igor_export import graph_export_state_from_plot_spec
            from materials_data_studio.plotting.igor_h5xp import IgorH5xpExporter

            assert self.analysis is not None
            module = self.analysis.module_name()
            state = graph_export_state_from_plot_spec(spec, module)
            IgorH5xpExporter().export_graph(state, path)
        else:
            width = float(options.get("width", spec.figure_width_cm))
            height = float(options.get("height", spec.figure_height_cm))
            dpi = int(options.get("dpi", spec.dpi))
            transparent = bool(options.get("transparent", spec.transparent)) and suffix not in {".jpg", ".jpeg"}
            if not (2.0 <= width <= 100.0 and 2.0 <= height <= 100.0 and 50 <= dpi <= 2400):
                raise ValueError("Choose dimensions from 2 to 100 cm and a resolution from 50 to 2400 DPI.")
            view = None
            if plot := self.plots.get("main"):
                limits = plot.limits()[0]
                view = [limits[:2], limits[2:]]
            figure = figure_export_spec(spec, width, height, dpi, transparent, view_range=view)
            export_figure(path, figure, appearance=active_plot_appearance(), theme=self.analysis_plot_theme)

    def send_to_igor(self) -> None:
        from materials_data_studio.integrations.igor import (
            IGOR_EXECUTABLE_SETTING,
            IgorLaunchError,
            IgorTransferService,
        )

        executable = str(create_settings().value(IGOR_EXECUTABLE_SETTING, ""))
        service = IgorTransferService()
        try:
            if self.kind == "analysis" and self.analysis is not None:
                from materials_data_studio.plotting.igor_export import (
                    graph_export_state_from_plot_spec,
                )
                spec = self.analysis_plot()
                if spec is None:
                    raise ValueError("There is no interactive plot to send.")
                state = graph_export_state_from_plot_spec(spec, self.analysis.module_name())
                self.analysis.add_waves(state)
                if isinstance(xrd := self.analysis.active_widget(), Diffraction):
                    state.traces.extend(xrd.igor_reflection_traces())
                service.send(state, executable)
            elif self.kind == "graph" and self.editor is not None:
                service.send_document(self.editor.document, executable)
            else:
                raise ValueError("Open a plot or graph document first.")
        except IgorLaunchError as error:
            raise ValueError(f"{error}\n\nThe generated experiment was retained at:\n{error.experiment_path}") from error

    def register_plot(self, name: str, spec: PlotSpec, residual: PlotSpec | None = None, *,
                      fit=None, annotate=None) -> dict[str, Any]:
        plot = InteractivePlot(spec, self.analysis_plot_theme, residual, fit=fit, analysis=name == "main",
                               annotate=annotate)
        if name == "fit" and fit is not None:
            plot.hover = bool(fit._preview_groups)
        elif name == "main" and self.analysis is not None:
            panel = self.analysis.active_analysis()
            if isinstance(panel, Diffraction):
                dataset = panel.dataset_list.current_dataset()
                plot.hover = bool(dataset and dataset.metadata.get("is_simulated_phase"))
        previous = self.plots.get(name) if name != self.reset_view else None
        if (previous is not None and previous.logs == plot.logs and previous.labels == plot.labels
                and name in {"main", "phase", "fit"}):
            settings = previous.settings_for(plot)
            if settings is not None:
                try:
                    result = plot.redraw(settings)
                except ValueError:
                    result = plot.snapshot()
                self.plots[name] = plot
                return result
        result = plot.snapshot()
        self.plots[name] = plot
        return result

    def preview(self) -> dict[str, Any]:
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        if self.kind == "analysis":
            spec = self.analysis_plot()
            if spec is None or not spec.curves:
                return {"preview": None}
            assert self.analysis is not None
            residual = self.residual_plot(self.analysis.active_analysis())
            if residual is spec or (residual is not None and residual.x_label != spec.x_label):
                residual = None
            panel = self.analysis.active_analysis()

            def annotate(main, lower=None):
                from materials_data_studio.plotting.analysis_overlays import (
                    mark_branch_split,
                    mark_entropy_range,
                )

                if isinstance(panel, Magnetization) and not panel.tabs.currentIndex() and spec is not panel.residual:
                    mark_branch_split(panel, main)
                if isinstance(panel, Heat) and (lower is not None or spec is panel.residual):
                    mark_entropy_range(panel, lower if lower is not None else main)

            return self.register_plot("main", spec, residual, annotate=annotate)
        elif self.kind == "graph" and self.selection:
            assert self.editor is not None
            document = self.editor.document
            graph = document.graph(self.selection)
            width, height = IgorMatplotlibRenderer.export_size(graph)
            dpi = min(145, 1700 / max(width, height))
            figure = Figure(figsize=(width, height), dpi=dpi)
            FigureCanvasAgg(figure)
            mapping = IgorMatplotlibRenderer().render(figure, document, self.selection)
            image = render_preview(figure, transparent=True)
            self.graph_hit = self.selection, figure, mapping
            return {"preview": image, "geometry": figures.info(figure, mapping, self.selection)}
        else:
            return {"preview": None}

    def snapshot(self, *, include_preview: bool = True) -> dict[str, Any]:
        history_items = recent_documents()
        result: dict[str, Any] = {
            "kind": self.kind,
            "analysisPath": str(self.analysis.state.path) if self.analysis and self.analysis.state.path else None,
            "graphPath": str(self.editor.path) if self.editor and self.editor.path else None,
            "analysisDirty": bool(self.analysis and self.analysis.state.modified),
            "styleKits": self.style_kit_list(),
            "graphDirty": self.graph_has_changes,
            "graphTargets": [dict(id=g.name, name=g.name, detail=" / ".join(
                a.label_raw for a in g.axes if a.name in {"bottom", "left"} and a.label_raw))
                for g in self.editor.document.current.graphs if g.window_kind == "Graph"] if self.editor else [],
            "pinnedPaths": [item.path for item in history_items if item.pinned],
            "update": self.updates.snapshot(),
            "importPreview": self.import_preview,
            "cifStructure": {**self.cif_structure.snapshot(), "measurements": {
                d.dataset_id: d.display_name for d in self.analysis.state.datasets
                if d.visible and d.module_type.value == "xrd" and not d.metadata.get("is_simulated_phase")
                and not d.metadata.get("phase_annotation") and not d.metadata.get("is_reference_pattern")
                and {"x", "intensity"} <= d.raw_data.keys()
            }} if self.cif_structure and self.analysis else None,
            "recents": [item.path for item in history_items],
            "hasAnalysis": self.analysis is not None,
            "hasGraph": self.editor is not None,
            "hasUnsaved": bool((self.analysis and self.analysis.state.modified)
                               or self.graph_has_changes),
            "appearance": self.theme,
            "density": self.density,
            "previewUnchanged": not include_preview,
            "preview": None,
        }
        current = self.editor if self.kind == "graph" else self.analysis
        if current is not None:
            history = current.history
            if history.canUndo():
                result["undoName"] = getattr(history.command(history.position - 1), "title", "Edit Analysis")
            if history.canRedo():
                result["redoName"] = getattr(history.command(history.position), "title", "Edit Analysis")
        for name in ("phase", "fit", "sequence", "workbench"):
            if getattr(self, name) is None:
                self.plots.pop(name, None)
        if include_preview and not (self.kind == "graph" and self.table_name):
            result.update(self.preview())
            if "plotInfo" not in result:
                self.plots.pop("main", None)
        if self.kind == "analysis":
            assert self.analysis is not None
            window = self.analysis
            state = window.state
            spec = self.analysis_plot()
            active = window.active_analysis()
            navigator = getattr(active, "dataset_list", None)
            visible_datasets = navigator.datasets() if navigator is not None else state.datasets
            selected_dataset = navigator.current_dataset() if navigator is not None else None
            residual = self.residual_plot(active)
            if isinstance(active, Diffraction):
                children: dict[str, list] = {}
                for item in visible_datasets:
                    if parent := item.metadata.get("phase_parent"):
                        children.setdefault(parent, []).append(item)
                ids = {item.dataset_id for item in visible_datasets}
                visible_datasets = [entry for item in visible_datasets if item.metadata.get("phase_parent") not in ids
                                    for entry in (item, *children.get(item.dataset_id, []))]
            result.update(
                path=str(state.path) if state.path else None,
                module=state.active_module.value, dirty=state.modified,
                canUndo=window.history.canUndo(), canRedo=window.history.canRedo(),
                palettes=list(PALETTE_STOPS), tabs=self.analysis_fields(), options=self.xrd_options(),
                styleFields=style_fields(selected_dataset) if selected_dataset else [],
                excludedTemperatures=heat_exclusions(active) if self.analysis_view == "main" else None,
                provisionalSamples=[item.display_name for item in visible_datasets
                                    if item.visible and item.plot_warning and item.plot_warning.startswith("Molar mass is provisional")],
                analysisControls=describe(active), analysisJobBusy=self.analysis_job is not None,
                analysisFeedback="\n".join(dict.fromkeys(filter(None, (
                    self.analysis_feedback, active.compatibility_warning.text() if isinstance(active, Diffraction) else "",
                    *(selected_dataset.warnings if selected_dataset else []),
                    *(f"{item.display_name}: {item.plot_warning}" for item in visible_datasets
                      if item.visible and item.plot_warning and not item.plot_warning.startswith("Molar mass is provisional")))))),
                canSetRange=self.analysis_view == "main" and fit_fields(active) is not None,
                analysisSelected=selected_dataset.dataset_id if selected_dataset else None,
                analysisView="residual" if residual is not None and self.analysis_view == "residual" else "main",
                hasResidual=residual is not None,
                items=[{"id": d.dataset_id, "name": d.display_name, "visible": d.visible,
                        "canEditStructure": bool(d.metadata.get("is_simulated_phase") and d.metadata.get("edited_cif")),
                        "parent": d.metadata.get("phase_parent"),
                        "tags": ", ".join(d.metadata.get("tags", [])),
                        "detail": str(d.metadata.get("sample_name", ""))}
                       for d in visible_datasets if d.module_type == state.active_module
                       and not d.metadata.get("measurement_container")],
                transferAxes=" / ".join(filter(None, (spec.x_label, spec.y_label))) if spec else None,
                series=[curve.label for curve in spec.curves] if spec else [],
                exportOptions={"width": spec.figure_width_cm, "height": spec.figure_height_cm,
                               "dpi": spec.dpi, "transparent": spec.transparent} if spec and spec.curves else None,
            )
        if self.kind == "graph":
            from materials_data_studio.tools.graph_fit import MODELS

            assert self.editor is not None
            editor = self.editor
            document = editor.document
            graph = document.graph(self.selection) if self.selection else None
            appearance = document.current.layout.get(self.selection, {}).get("view", {}).get("traces", {})
            images = document.current.layout.get(self.selection, {}).get("view", {}).get("images", {})
            from materials_data_studio.macos_standard_figures import catalogue

            size = IgorMatplotlibRenderer.export_size(graph) if graph else None
            layout_children = (
                [document.graph(name) for name in figures.layout_sibling_names(document, graph.name)]
                if graph and graph.window_kind == "Layout" else []
            )
            page = figures.parent_layout(document, graph.name) if graph else None
            sharing = figures.shared_axes(document, page)
            in_layout = page is not None and len(page.layout_items) > 1
            snap_axes: list[dict[str, Any]] = []
            if graph:
                if graph.window_kind == "Layout":
                    for key in ("bottom", "left"):
                        primary = figures.axis_target(layout_children, key)
                        if primary:
                            axis = next(a for a in document.graph(primary).axes if a.name == key)
                            snap_axes.append({"id": key, "label": axis.label_raw, "limits": axis.limits,
                                              "primary": primary})
                else:
                    snap_axes = [{"id": axis.name, "label": axis.label_raw, "limits": axis.limits} for axis in graph.axes]
            for entry in snap_axes:
                if entry["id"] in ("bottom", "left"):
                    entry["synchronized"] = ("x" if entry["id"] == "bottom" else "y") in sharing
            trace_sources = layout_children if (graph and graph.window_kind == "Layout") else ([graph] if graph else [])
            snap_traces: list[dict[str, Any]] = []
            for src_graph in trace_sources:
                src_app = document.current.layout.get(src_graph.name, {}).get("view", {}).get("traces", {})
                for trace in src_graph.traces:
                    snap_traces.append({
                        "id": trace.name,
                        "graph": src_graph.name,
                        "mode": trace.mode,
                        "visible": src_app.get(trace.name, {}).get("visible", True),
                        "color": src_app.get(trace.name, {}).get("color") or (
                            "#" + "".join(f"{round(channel / 257):02x}" for channel in trace.color_igor)
                            if trace.color_igor else None
                        ),
                        "lineWidth": trace.line_width,
                        "markerSize": trace.marker_size,
                        "axis": trace.axis,
                        "wave": trace.y_wave,
                    })
            snap_annotations = [
                {"id": f"{src_graph.name}:{ann.name}", "graph": src_graph.name, "name": ann.name,
                 "text": ann.raw, "kind": ann.kind}
                for src_graph in trace_sources
                for ann in src_graph.annotations
                if ann.kind != "Legend"
            ]
            result.update(
                path=str(editor.path) if editor.path else None,
                title=document.source.basename,
                dirty=self.graph_has_changes, canUndo=editor.history.canUndo(), canRedo=editor.history.canRedo(),
                items=[{"id": item.name, "name": item.name, "canPanel": item.window_kind == "Graph"}
                       for item in document.current.graphs],
                selected=self.selection, table=self.table_data() if self.table_name else None,
                commandOutput=self.command_output,
                graphFitModels=[*MODELS, *(f"poly:{i}" for i in range(2, 11)), *(f"poly_XOffset:{i}" for i in range(2, 11))],
                formatting=list(NativeProperties(editor, self.selection).snapshot()) if graph else [],
                graphFitSummary=self.graph_fit_summary, graphTemplates=self.graph_template_list(),
                standardTemplates=catalogue(),
                figurePalettes=(
                    [dict(id=key, name=p.label, colors=list(p.series[:6]))
                     for key, p in FIGURE_PALETTES.items()]
                    + [dict(id=f"custom:{name}", name=name, detail="custom", colors=colors[:6])
                       for name, colors in sorted(self.custom_palettes().items())]
                ),
                workflowRecipes=self.workflow_recipe_list(),
                hasCopiedStyle=self.copied_style is not None,
                preflightIssues=figures.preflight(graph, document) if graph else [],
                inLayout=in_layout,
                panelGrid=figures.panel_settings(document, page) if page and page == graph else None,
                layoutPanels=[{"id": c.name, "name": c.name, "detail": f"{len(c.traces)} traces"} for c in layout_children],
                annotations=snap_annotations,
                axes=snap_axes,
                series=[trace.name for trace in graph.traces] if graph else [],
                exportOptions={"width": size[0] * 2.54, "height": size[1] * 2.54,
                               "dpi": 300, "transparent": False} if size else None,
                graphExportSeries=([
                    {"id": f"trace:{trace.name}", "name": trace.name,
                     "visible": appearance.get(trace.name, {}).get("visible", True)} for trace in graph.traces
                ] + [
                    {"id": f"image:{image.wave}", "name": image.wave,
                     "visible": images.get(image.wave, {}).get("visible", not image.hidden)} for image in graph.images
                ]) if graph else [],
                traces=snap_traces,
                waves=[{"id": wave.igor_path, "name": wave.name, "waveUnit": wave.data_units,
                        "detail": " × ".join(map(str, wave.shape))}
                       for wave in (document.current.waves if document.current.waves is not None
                                    else document.source.waves)],
                tables=[{"id": table.name, "name": table.name, "detail": str(len(table.columns))}
                        for table in document.render_source().table_definitions],
            )
        return result

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        action = request["command"]
        self.stop = figures.StopToken(request.get("cancelFile", ""))
        if self.analysis is not None:
            self.analysis.operation = {
                "import": "Import Data", "palette": "Apply Palette", "analysis_style": "Edit Trace",
                "cif_edit_apply": "Simulate", "analysis_run": "Run Analysis", "analysis_poll": "Run Analysis",
                "peak_fit_poll": "Peak Fitting", "peak_fit_apply": "Peak Fitting", "measurement": "Edit Measurement",
                "analysis_range": "Edit Axis", "dataset_edit": "Edit Dataset",
            }.get(action, "Edit Analysis")
        if action == "graph_pick":
            from matplotlib.backend_bases import MouseEvent

            picked = None
            if self.kind == "graph" and self.graph_hit and self.graph_hit[0] == self.selection == request.get("graph"):
                _, figure, mapping = self.graph_hit
                event = MouseEvent("button_press_event", figure.canvas, request["u"] * figure.bbox.width,
                                   request["v"] * figure.bbox.height)
                # Test on the same artists used for the displayed PNG, including log axes.
                for artist, (kind, key) in reversed(list(mapping.items())):
                    if kind in {"trace", "image", "colorbar"} and artist.get_visible() and artist.contains(event)[0]:
                        picked = {"id": key, "name": kind}
                        break
            return {"kind": "plot", "recents": [], "hasAnalysis": False, "hasGraph": False,
                    "hasUnsaved": False, "previewUnchanged": True, "picked": picked}
        if action in {"plot_redraw", "plot_cursor"}:
            for plot in self.plots.values():
                if plot.token == request["token"]:
                    if action == "plot_cursor":
                        cursor = plot.cursor(request)
                        if plot is self.plots.get("main") and self.analysis is not None:
                            panel = self.analysis.active_analysis()
                            if isinstance(panel, Diffraction):
                                label, guides = panel._cursor_readout(request["x"], request.get("radiation") is True)
                                cursor.update(label=label, guides=[v for _, v in guides])
                        if plot.hover and request["axis"] == 0:
                            x, tolerance = request["x"], request["tolerance"]
                            if plot is self.plots.get("fit") and self.fit is not None:
                                peak = self.fit.window._reflection_at(x, 3 * tolerance)
                                if peak is not None:
                                    cursor["hover"] = peak[1]
                            elif self.analysis is not None and tolerance > 0:
                                panel = self.analysis.active_analysis()
                                dataset = panel.dataset_list.current_dataset()
                                if isinstance(panel, Diffraction) and dataset is not None:
                                    hit = panel._cif_peak_at(dataset, x)
                                    sx, sy = plot.widgets[0].getViewBox().viewPixelSize()
                                    if hit and sy and math.hypot(hit[0] - x, (hit[1] - request["y"]) * sx / sy) <= 4 * tolerance:
                                        cursor["hover"] = hit[2]
                        payload = {"cursor": cursor}
                    else:
                        payload = plot.redraw(request)
                    return {"kind": "plot", "recents": [], "hasAnalysis": False, "hasGraph": False,
                            "hasUnsaved": False, "previewUnchanged": False, **payload}
            raise ValueError("The plot has changed.")
        # Keep the displayed plot usable when a new import or selection fails.
        self.reset_view = None
        if action in {"analysis", "open", "module", "tab", "dataset", "analysis_view", "import", "undo", "redo"}:
            self.reset_view = "main"
        if action in {"phase_dataset", "peak_fit_choose"} and request.get("key", "dataset") == "dataset":
            self.reset_view = "fit" if action.startswith("peak_fit") else "phase"
        system_theme = request.get("systemTheme")
        if system_theme in ("light", "dark"):
            self.system_theme = system_theme
        if action == "save_document":
            if self.analysis_job is not None:
                raise ValueError("Wait for the analysis or stop it before saving.")
            self.save(Path(request["path"]), request["kind"])
            return self.snapshot(include_preview=False)
        if self.sequence is not None and not action.startswith("sequence_"):
            raise ValueError("Close Sequential Le Bail first.")
        if action.startswith("update_"):
            unsaved = bool((self.analysis and self.analysis.state.modified) or self.graph_has_changes)
            if action == "update_install" and (self.analysis_job or self.phase or self.fit or self.workbench
                                               or self.cif_structure or self.graph_import or self.import_preview):
                raise ValueError("Finish editing before updating.")
            self.updates.act(action.removeprefix("update_"), confirmed=request.get("confirmed") is True,
                             unsaved=unsaved, repository=request.get("repository"), version=request.get("version"),
                             destination=request.get("destination"))
            return self.snapshot(include_preview=False)
        if self.analysis_job is not None and action not in {"analysis_poll", "analysis_stop"}:
            raise ValueError("Wait for the analysis or stop it before editing the workspace.")
        if self.graph_import is not None and not action.startswith("graph_import_"):
            raise ValueError("Finish or cancel the active wave import first.")
        if action == "measurement" and self.kind == "analysis":
            from materials_data_studio.macos_measurements import measurement

            data = measurement(self.analysis, request, self.analysis_plot_theme)
            changed = request.get("operation") in {"apply", "duplicate", "edit", "delete"}
            result = self.snapshot(include_preview=changed)
            if data:
                result["measurement"] = data
            return result
        if action in {"analysis_setting", "analysis_style", "analysis_range", "analysis_run", "analysis_poll", "analysis_stop"} and self.kind == "analysis":
            return self.analysis_control_action(action, request)
        if action.startswith("utility_"):
            return {**self.snapshot(include_preview=False), "utility": run_utility(action, request)}
        if action.startswith("graph_import_") and self.kind == "graph":
            return self.import_graph_data(action.removeprefix("graph_import_"), request)
        if action.startswith("workbench_") and self.kind == "analysis":
            return self.workbench_action(action.removeprefix("workbench_"), request)
        if action == "autosave":
            self.autosave()
            return self.snapshot(include_preview=False)
        if action.startswith("recovery_"):
            return self.recovery_action(action.removeprefix("recovery_"), request)
        if action.startswith("phase_") and self.kind == "analysis":
            return self.phase_action(action.removeprefix("phase_"), request)
        if action.startswith("sequence_") and self.kind == "analysis":
            assert self.analysis is not None
            widget = self.analysis.active_widget()
            if not isinstance(widget, Diffraction):
                raise ValueError("Select XRD first.")
            if action == "sequence_inspect" and self.sequence is not None:
                from dataclasses import asdict

                from materials_data_studio.modules.xrd.sequential import Pattern

                seq = self.sequence.sequence
                target, key = request["target"], request["id"]
                pattern = next((r for r in seq.patterns if r.dataset_id == key), Pattern(key))
                options = (seq.effective(pattern) if target == "pattern" else
                           seq.effective(Pattern("", segment=key)) if target == "segment" else seq.strategy)
                return {**self.snapshot(include_preview=False), "sequence": {**self.sequence.snapshot(), "editing": asdict(options)}}
            if action == "sequence_fit" and self.sequence is not None:
                if self.sequence.task or self.sequence.queue:
                    raise ValueError("Stop the sequence first.")
                adapter = FitWorkspace(widget)
                adapter.from_sequence(self.sequence, request["id"])
                self.analysis.checkpoint()
                self.fit = adapter
                self.sequence = None
                return self.fit_action("initial", request)
            if action == "sequence_graph" and self.sequence is not None:
                document = self.sequence.graph(request)
                self.analysis.checkpoint()
                self.open_graph_document(document)
                self.sequence = None
                return self.snapshot()
            if action == "sequence_preview" and self.sequence is not None:

                from materials_data_studio.modules.xrd.sequential import read_fit

                result = read_fit(self.sequence.sequence.results.get(request["id"]))
                if result is None:
                    raise ValueError("No fit available.")
                from functools import partial

                from materials_data_studio.modules.xrd.sequential_results import preview_curves
                from materials_data_studio.plotting.analysis_overlays import mark_sequence

                curves, residuals = preview_curves(result, str)
                annotate = partial(mark_sequence, self.sequence, self.sequence.datasets.get(request["id"]),
                                   show_residual=bool(residuals))
                payload = self.sequence.snapshot()
                payload.update(self.register_plot("sequence", PlotSpec("2θ (deg)", "Intensity", curves),
                                                  PlotSpec("2θ (deg)", "Residual", residuals, legend_enabled=False),
                                                  annotate=annotate))
                return {**self.snapshot(include_preview=False), "sequence": payload}
            if action == "sequence_open" and self.sequence is None:
                self.sequence = SequenceWorkspace(widget)
            elif self.sequence is not None:
                self.sequence.act(action.removeprefix("sequence_"), request)
            else:
                raise ValueError("Open Sequential Le Bail first.")
            if action == "sequence_close":
                self.sequence = None
                self.analysis.checkpoint()
                return self.snapshot()
            return {**self.snapshot(include_preview=False), "sequence": self.sequence.snapshot()}
        if action.startswith("peak_fit_") and self.kind == "analysis":
            return self.fit_action(action.removeprefix("peak_fit_"), request)
        if action == "open":
            self.open(Path(request["path"]))
        elif action == "startup":
            self.open_startup_workspace()
        elif action == "preferences":
            return {**self.snapshot(include_preview=False), "preferences": read_preferences()}
        elif action in {"preferences_save", "preferences_reset"}:
            preferences = (save_preferences(request["preferences"]) if action == "preferences_save"
                           else reset_preferences())
            self.refresh_preferences()
            return {**self.snapshot(), "preferences": preferences}
        elif action in {"recent_remove", "recent_pin"}:
            from materials_data_studio.core.recent_documents import change_recent

            for item in recent_documents():
                if item.path == request.get("path") or (request.get("missing") and not Path(item.path).exists()):
                    change_recent(Path(item.path), pinned=bool(request["pin"]) if action == "recent_pin" else None)
        elif action == "template_files" and self.kind == "graph":
            from materials_data_studio.macos_standard_figures import column_details, file_columns

            columns = file_columns(request["paths"], self.stop)
            self.stop.check()
            self.template_files = columns
            return {**self.snapshot(include_preview=False),
                    "fileColumns": column_details(columns)}
        elif action == "template_preview" and self.kind == "graph":
            from materials_data_studio.macos_standard_figures import preview_template

            assert self.editor is not None
            return {**self.snapshot(include_preview=False),
                    "templatePreview": preview_template(self.editor.document, request, self.template_files, self.stop)}
        elif action in {"recolor", "graph_zoom", "move_annotation"} and self.kind == "graph":
            assert self.editor is not None
            figures.graph_edit(self.editor, self.selection, request, custom_palettes=self.custom_palettes())
        elif action in {"custom_palette_save", "custom_palette_delete"} and self.kind == "graph":
            self.custom_palette_action(action, request)
            if action == "custom_palette_delete" or request.get("apply") is not True:
                return self.snapshot(include_preview=False)
        elif action in {"workflow_recipe_save", "workflow_recipe_apply", "workflow_recipe_delete"} and self.kind == "graph":
            self.workflow_recipe_action(action, request)
            if action != "workflow_recipe_apply":
                return self.snapshot(include_preview=False)
        elif action in {"style_copy", "style_paste", "style_kit_save", "style_kit_apply",
                        "style_kit_delete", "style_kit_export", "style_kit_import"} and self.kind == "graph":
            self.style_action(action, request)
            if action in {"style_copy", "style_kit_save", "style_kit_delete", "style_kit_export"}:
                return self.snapshot(include_preview=False)
        elif action == "preflight_fix" and self.kind == "graph":
            assert self.editor is not None
            figures.preflight_fix(self.editor, self.selection)
        elif action == "auto_polish" and self.kind == "graph":
            assert self.editor is not None
            figures.auto_polish(self.editor, self.selection)
        elif action == "mask" and self.kind == "graph" and self.table_name:
            assert self.editor is not None
            figures.mask(self.editor, self.table_model(), request)
        elif action == "welcome":
            self.kind = "welcome"
        elif action == "analysis":
            self.start_analysis()
        elif action == "graph":
            self.start_graph()
        elif action == "transfer" and self.kind == "analysis":
            self.transfer_plot(request.get("note", ""), mode=request.get("mode", "new"),
                               target=request.get("target", ""))
        elif action == "transfer_stage" and self.kind == "analysis":
            self.transfer_plot(staging=Path(request["path"]))
            return self.snapshot(include_preview=False)
        elif action == "transfer_receive":
            self.receive_plot(load_graph_document(Path(request["path"])), request["mode"],
                              request.get("target", ""), request.get("note", ""))
        elif action == "resume" and request["value"] in {"analysis", "graph"}:
            if ((request["value"] == "analysis" and self.analysis is None)
                    or (request["value"] == "graph" and self.editor is None)):
                raise ValueError("This workspace has no open document.")
            self.kind = request["value"]
        elif action == "import" and self.kind == "analysis":
            self.import_data(Path(request["path"]), request.get("options"))
        elif action == "cancel_import":
            self.import_preview = None
            self.cif_structure = None
        elif action == "cif_edit_preview" and self.kind == "analysis":
            if self.cif_structure is None or self.analysis is None:
                raise ValueError("Open a CIF structure first.")
            preview = self.cif_structure.preview(self.analysis.state.datasets, request, self.stop)
            self.stop.check()
            return {**self.snapshot(include_preview=False), "cifPreview": preview}
        elif action.startswith("cif_edit_") and self.kind == "analysis":
            self.cif_action(action.removeprefix("cif_edit_"), request)
            if self.cif_structure is not None:
                return self.snapshot(include_preview=False)
        elif action in {"module", "tab", "analysis_view", "visibility", "visibility_all", "palette", "move_dataset", "recipe", "dataset", "dataset_edit", "xrd_all", "xrd_option", "estimate_background", "background", "clear_background"} and self.kind == "analysis":
            self.analysis_action(action, request)
        elif action in {"graph_duplicate", "graph_delete"} and self.kind == "graph" and self.editor is not None:
            target = request["id"]
            if action == "graph_duplicate":
                self.selection = figures.duplicate_graph(self.editor, target)
                self.table_name = ""
            else:
                previous = self.editor.document.current.graphs
                figures.delete_graph(self.editor, target)
                if self.selection == target:
                    index = next(i for i, g in enumerate(previous) if g.name == target)
                    remaining = self.editor.document.current.graphs
                    self.selection = remaining[min(index, len(remaining) - 1)].name if remaining else ""
            self.graph_fit_summary = None
            self.graph_hit = None
        elif action == "select" and self.kind == "graph" and self.editor is not None:
            self.editor.document.graph(request["value"])
            self.selection = request["value"]
            self.graph_fit_summary = None
            self.table_name = ""
        elif action == "table" and self.kind == "graph" and self.editor is not None:
            previous = self.table_name, self.table_is_wave, self.table_start
            self.table_name, self.table_is_wave, self.table_start = request["value"], request["wave"], 0
            try:
                self.table_model()
            except Exception:
                self.table_name, self.table_is_wave, self.table_start = previous
                raise
            self.column_start = 0
        elif action == "table_page" and self.table_name:
            self.column_start = max(0, request.get("firstColumn", self.column_start))
            self.table_start = max(0, request["start"])
        elif action == "cell" and self.table_name:
            self.edit_cell(request)
        elif action in {"graph_template_standard", "graph_template_save_inputs", "graph_template_save", "graph_template_delete", "graph_template_apply"} and self.kind == "graph":
            self.graph_template(request)
            if action == "graph_template_save_inputs":
                return self.snapshot(include_preview=False)
        elif action == "graph_command" and self.kind == "graph":
            self.graph_command(request["source"])
        elif action == "graph_format" and self.kind == "graph":
            NativeProperties(self.editor, self.selection).apply(request)
        elif action == "graph_trace" and self.kind == "graph":
            self.graph_trace(request)
        elif action == "fit_all_axes" and self.kind == "graph" and self.editor is not None:
            figures.fit_all_axes(self.editor, self.selection)
        elif action == "arrange_panels" and self.kind == "graph" and self.editor is not None:
            doc, page_name = figures.panel_grid(
                self.editor.document, request["panels"], request["columns"], title=request["title"],
                updating=request.get("updating", ""), sharing=request.get("sharing", "none"))
            self.editor.commit(self.editor.document.current, doc.current, "Arrange Panels")
            self.selection = page_name
            self.table_name = ""
        elif action == "graph_analysis_info" and self.kind == "graph" and self.editor is not None:
            from materials_data_studio.macos_graph_analysis import catalogue

            document = self.editor.document
            env = document.current.environment
            history = [r["source"] for r in env.get("command_recipe", [])
                       if r.get("replayable") and r.get("interpreter") == "MDS command subset"]
            history.extend(r["script"] for r in env.get("operation_history", [])
                           if r.get("replayable") and isinstance(r.get("script"), str))
            issues = [f"{d.code} · {d.property}: {d.message}" for d in
                      document.compatibility(self.selection).diagnostics] if self.selection else []
            return {**self.snapshot(include_preview=False), "graphAnalysisOptions": catalogue(),
                    "scripts": history, "compatibilityNotes": issues}
        elif action == "graph_roi" and self.kind == "graph" and self.editor is not None:
            from materials_data_studio.tools.graph_workflows import image_roi

            document = self.editor.document
            bounds = [float(value) for value in request["bounds"].replace(",", " ").split()]
            if len(bounds) != 4 or not all(map(math.isfinite, bounds)):
                raise ValueError("Enter X min, X max, Y min, Y max.")
            after = image_roi(document, request["wave"], (bounds[0], bounds[1], bounds[2], bounds[3]),
                              request["operation"], request["name"])
            self.editor.commit(document.current, after, "Image ROI")
        elif action == "graph_share" and self.kind == "graph" and self.editor is not None:
            from materials_data_studio.tools.graph_document import save_graph_document
            from materials_data_studio.tools.graph_workflows import sharing_copy

            shared = sharing_copy(self.editor.document, [self.selection])
            summary = [g.name for g in shared.current.graphs] + [w.igor_path for w in shared.render_source().waves]
            if not request.get("path"):
                return {**self.snapshot(include_preview=False), "sharingNames": summary}
            destination = Path(request["path"])
            if self.editor.path and destination.resolve() == self.editor.path.resolve():
                raise ValueError("Choose a separate file for sharing.")
            if request.get("reviewed") != summary:
                raise ValueError("Review the contents of the sharing copy first.")
            save_graph_document(destination, shared)
        elif action == "graph_analysis" and self.kind == "graph" and self.editor is not None:
            from materials_data_studio.macos_graph_analysis import prepare_analysis

            document = self.editor.document
            change = prepare_analysis(document, self.selection, request, self.stop.is_set)
            self.stop.check()
            if request.get("apply") is not True:
                return {**self.snapshot(include_preview=False), "graphAnalysisPreview": change.preview}
            self.editor.commit(document.current, change.state, change.title)
            self.table_name = ""
            if request["operation"] == "fit":
                self.graph_fit_summary = change.preview["summary"]
            else:
                self.command_output.extend(["> " + change.preview["command"], change.preview["summary"][:12_000]])
                self.command_output = self.command_output[-60:]
            self.validate_selection()
        elif action == "fit" and self.kind == "graph":
            self.graph_fit(request)
        elif action == "axis" and self.kind == "graph":
            self.graph_axis(request)
        elif action == "graph_annotation_edit" and self.kind == "graph":
            self.graph_annotation_edit(request)
        elif action == "save":
            self.save(Path(request["path"]))
        elif action == "export":
            path = Path(request["path"])
            options = request.get("options", {})
            self.stop.check()
            if request.get("cancelFile") and path.suffix.lower() in {".png", ".pdf", ".svg", ".jpg", ".jpeg", ".tiff"}:
                from tempfile import TemporaryDirectory

                with TemporaryDirectory(dir=path.parent) as folder:
                    target = Path(folder) / path.name
                    self.export(target, options)
                    self.stop.check()
                    target.replace(path)
            else:
                self.export(path, options)
            return self.snapshot(include_preview=False)
        elif action == "send_to_igor":
            self.send_to_igor()
            return self.snapshot(include_preview=False)
        elif action in {"undo", "redo"} and self.kind in {"analysis", "graph"}:
            if self.kind == "graph":
                assert self.editor is not None
                history = self.editor.history
                self.graph_fit_summary = None
            else:
                assert self.analysis is not None
                history = self.analysis.history
            (history.undo if action == "undo" else history.redo)()
            self.validate_selection()
        elif action != "refresh":
            raise ValueError("That action is unavailable in this workspace.")
        if (action in {"startup", "open", "analysis", "graph", "transfer", "resume", "save"}
                and self.kind in WORKSPACES):
            settings = create_settings()
            path = self.analysis.state.path if self.kind == "analysis" and self.analysis else (
                self.editor.path if self.editor else None
            )
            settings.setValue(LAST_SETTING, self.kind)
            settings.setValue(PREVIOUS_NATIVE_DOCUMENT, str(path) if path else "")
        return self.snapshot()


def main() -> int:
    workspace = Workspace()
    output = sys.stdout
    sys.stdout = sys.stderr
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("Expected a request object.")
            response = {"workspace": workspace.dispatch(request)}
        except Exception as error:
            response = {"error": str(error) or type(error).__name__}
        output.write(json.dumps(response, allow_nan=False) + "\n")
        output.flush()
    workspace.updates.close()
    return 0
