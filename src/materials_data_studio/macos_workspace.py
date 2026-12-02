"""Local stdio adapter for the native Mac workspace.

Document state and figure rendering are owned by the existing desktop code.
This process runs with the offscreen Qt platform and never presents a window.
"""

from __future__ import annotations

import base64
import json
import math
import sys
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Any

from matplotlib.figure import Figure
from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtWidgets import QApplication

from materials_data_studio.config import APP_NAME, ORGANIZATION_NAME
from materials_data_studio.core.models import ModuleType
from materials_data_studio.core.recent_documents import recent_documents, remember_document
from materials_data_studio.core.session import load_session, save_session
from materials_data_studio.macos_fit_workspace import FitWorkspace
from materials_data_studio.macos_phase_workspace import PhaseWorkspace
from materials_data_studio.modules.xrd.peak_fitting.export import build_fit_figure
from materials_data_studio.modules.xrd.peak_fitting.models import PeakFitResult
from materials_data_studio.modules.xrd.widget import XrdWidget
from materials_data_studio.plotting.matplotlib_backend import build_figure, export_figure
from materials_data_studio.plotting.plot_spec import PlotSpec
from materials_data_studio.tools.command_engine import CommandEngine, execute_document_command
from materials_data_studio.tools.command_services import DocumentServices
from materials_data_studio.tools.graph_document import EditableGraphDocument, load_graph_document
from materials_data_studio.tools.graph_export import GraphicsSettings, save_graphics
from materials_data_studio.tools.graph_history import GraphEditorController
from materials_data_studio.tools.graph_render import IgorMatplotlibRenderer
from materials_data_studio.ui.main_window import MainWindow


def render_preview(figure: Figure) -> str:
    buffer = BytesIO()
    figure.savefig(buffer, format="png", dpi=figure.dpi)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


class Workspace:
    def __init__(self) -> None:
        self.analysis: MainWindow | None = None
        self.editor: GraphEditorController | None = None
        self.selection = ""
        self.table_name = ""
        self.table_start = 0
        self.commands: CommandEngine | None = None
        self.command_output: list[str] = []
        self.table_is_wave = False
        self.kind = "welcome"
        self.import_preview: dict[str, Any] | None = None
        self.cif_preview: dict[str, Any] | None = None
        self.phase: PhaseWorkspace | None = None
        self.phase_plot: PlotSpec | None = None
        self.fit: FitWorkspace | None = None
        self.fit_plot: PlotSpec | PeakFitResult | None = None

    def phase_action(self, action: str, request: dict[str, Any]) -> dict[str, Any]:
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        assert self.analysis is not None
        if action == "open":
            widget = self.analysis.active_widget()
            if not isinstance(widget, XrdWidget):
                raise ValueError("Phase Search–Match is available in the XRD workspace.")
            self.phase = PhaseWorkspace(widget, request.get("id"))
        if self.phase is None:
            raise ValueError("Open Phase Search–Match first.")
        if action == "close":
            if self.phase.window._busy:
                raise ValueError("Stop the current calculation before closing Phase Search–Match.")
            self.phase.window.close()
            self.phase = None
            self.phase_plot = None
            return self.snapshot()
        if action != "open":
            self.phase.act(action, request)
        QCoreApplication.processEvents()
        phase = self.phase.snapshot()
        if self.phase.pending_checkpoint and not phase["busy"]:
            self.analysis.undo_history.checkpoint()
            self.phase.pending_checkpoint = False
        spec = getattr(self.phase.window.plot, "_materials_plot_spec", None)
        phase["previewUnchanged"] = spec is self.phase_plot
        if spec is not self.phase_plot:
            self.phase_plot = spec
            if spec and spec.curves:
                figure = build_figure(spec)
                figure.set_dpi(145)
                FigureCanvasAgg(figure)
                phase["preview"] = render_preview(figure)
        return {**self.snapshot(include_preview=False), "phase": phase}

    def fit_action(self, action: str, request: dict[str, Any]) -> dict[str, Any]:
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        assert self.analysis is not None
        if action == "open":
            widget = self.analysis.active_widget()
            if not isinstance(widget, XrdWidget):
                raise ValueError("Peak Fitting is available in the XRD workspace.")
            self.fit = FitWorkspace(widget)
        if self.fit is None:
            raise ValueError("Open Peak Fitting first.")
        if action == "close":
            if self.fit.busy:
                raise ValueError("Wait for the current calculation before closing Peak Fitting.")
            self.fit.window.close()
            self.fit = None
            self.fit_plot = None
            return self.snapshot()
        if action != "open":
            self.fit.act(action, request)
        QCoreApplication.processEvents()
        fit = self.fit.snapshot()
        if self.fit.pending_checkpoint and not fit["busy"]:
            self.analysis.undo_history.checkpoint()
            self.fit.pending_checkpoint = False
        window = self.fit.window
        plot = window._result or getattr(window.main_plot, "_materials_plot_spec", None)
        fit["previewUnchanged"] = plot is self.fit_plot
        if plot is not self.fit_plot:
            self.fit_plot = plot
            if isinstance(plot, PeakFitResult) or (plot is not None and plot.curves):
                figure = build_fit_figure(plot) if isinstance(plot, PeakFitResult) else build_figure(plot)
                figure.set_dpi(145)
                FigureCanvasAgg(figure)
                fit["preview"] = render_preview(figure)
        return {**self.snapshot(include_preview=False), "fit": fit}

    def start_analysis(self, path: Path | None = None) -> None:
        from materials_data_studio.core.project_state import ProjectState

        state = load_session(path) if path else ProjectState()
        # A session may contain legacy auxiliary viewers. Keep their state for
        # round trips without opening their Qt windows inside the helper.
        views, state.pxp_documents = state.pxp_documents, {}
        try:
            window = MainWindow(state, defer_initial_module=True)
        finally:
            state.pxp_documents = views
        for module in window.registry.modules():
            module.restore_state(state.module_states.get(module.module_id, {}))
        window.active_widget()
        window.undo_history.reset(clean=True)
        if self.analysis is not None:
            self.phase = None
            self.phase_plot = None
            self.fit = None
            self.fit_plot = None
            self.analysis.deleteLater()
        self.analysis = window
        self.kind = "analysis"

    def start_graph(self, path: Path | None = None) -> None:
        from materials_data_studio.tools.graph_h5xp import load_h5xp
        from materials_data_studio.tools.graph_waves import empty_document
        from materials_data_studio.tools.pxp_backend import Igor2Backend

        suffix = path.suffix.lower() if path else ""
        if path is None:
            document = empty_document()
        elif suffix == ".mdsg":
            document = load_graph_document(path)
        elif suffix == ".h5xp":
            document = load_h5xp(path)
        else:
            document = EditableGraphDocument.from_pxp(Igor2Backend().open(path))
        self.table_name = ""
        self.editor = GraphEditorController(document, saved=suffix == ".mdsg")
        self.editor.path = path if suffix == ".mdsg" else None
        self.selection = document.current.graphs[0].name if document.current.graphs else ""
        self.commands = CommandEngine(DocumentServices(document))
        self.command_output.clear()
        self.kind = "graph"

    def open(self, path: Path) -> None:
        match path.suffix.lower():
            case ".mdss" | ".mdsession":
                self.start_analysis(path)
            case ".mdsg" | ".h5xp" | ".pxp":
                self.start_graph(path)
            case _:
                raise ValueError("Choose an MDS session, graph document, or Igor experiment.")
        remember_document(path)

    def import_data(self, path: Path, options: dict[str, Any] | None = None) -> None:
        from materials_data_studio.core.source_io import import_source
        from materials_data_studio.modules.mpms.parser import parse_mpms_dc
        from materials_data_studio.modules.ppms.widget import _parse_source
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
                if source.result.ambiguous and path.suffix.lower() != ".rasx":
                    from materials_data_studio.tools.graph_waves import (
                        column_names,
                        detect_start,
                        text_rows,
                    )
                    from materials_data_studio.ui.import_preview import parse_mapped_xrd_rows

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
                widget._finish_import(path, import_source(path, parse_mpms_dc))
            case ModuleType.PPMS:
                source = import_source(path, _parse_source)
                kind, parsed = source.result
                target = {"heat_capacity": widget.heat_capacity, "resistivity": widget.resistivity,
                          "generic": widget.generic}[kind]
                target._add_result(path, parsed, source)
                widget.tabs.setCurrentWidget(target)
        window.undo_history.checkpoint()

    def simulate_cif(self, path: Path, options: dict[str, Any] | None) -> None:
        from materials_data_studio.modules.xrd.cif_backend import load_cif
        from materials_data_studio.modules.xrd.constants import WAVELENGTH_PRESETS_A
        from materials_data_studio.modules.xrd.simulation import simulate_cif

        assert self.analysis is not None
        window = self.analysis
        widget: Any = window.active_widget()
        document = load_cif(path)
        if options is None:
            self.cif_preview = {"path": str(path), "radiation": widget.wavelength_preset.currentText(),
                                "wavelength": widget.wavelength.value(), "presets": WAVELENGTH_PRESETS_A}
            return
        limits = (float(options["minimum"]), float(options["maximum"]))
        wavelength = float(options["wavelength"])
        width = float(options["width"]) if options["broadened"] else None
        if not 0 <= limits[0] < limits[1] <= 180:
            raise ValueError("Choose an increasing 2θ range between 0 and 180 degrees.")
        if not 0.01 <= wavelength <= 10 or (width is not None and not 0.001 <= width <= 20):
            raise ValueError("Choose a valid wavelength and profile width.")
        settings = {
            "wavelength_a": wavelength, "radiation": options["radiation"],
            "two_theta_range": limits, "fwhm_deg": width, "profile_step_deg": 0.01,
            "relative_scale": 1., "vertical_offset": 0., "target_dataset_id": None,
        }
        result = simulate_cif(document, wavelength_a=wavelength, two_theta_range=limits,
                              fwhm_deg=width, radiation=settings["radiation"])
        widget._finish_cif_import(path, document, settings, result)
        window.undo_history.checkpoint()
        self.cif_preview = None

    def analysis_plot(self) -> PlotSpec | None:
        assert self.analysis is not None
        _, _, plot = self.analysis._active_interactive_plot()
        return getattr(plot, "_materials_plot_spec", None)

    def analysis_fields(self) -> dict[str, Any]:
        assert self.analysis is not None
        _, widget, _ = self.analysis._active_interactive_plot()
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
            index = next(i for i, item in enumerate(window.registry.modules()) if item.module_id == module.value)
            window.module_tabs.setCurrentIndex(index)
        elif action == "tab":
            widget, workspace, _ = window._active_interactive_plot()
            tabs = {"workspace": getattr(widget, "tabs", None),
                    "plot": getattr(workspace, "plot_tabs", None)}[request["group"]]
            if tabs is None or not 0 <= request["index"] < tabs.count():
                raise ValueError("Analysis view is unavailable.")
            tabs.setCurrentIndex(request["index"])
        elif action == "visibility":
            dataset = next(d for d in window.state.datasets if d.dataset_id == request["id"])
            dataset.visible = request["visible"] is True
            window.state.modified = True
            window.refresh_analysis_modules()
        elif action == "dataset":
            _, workspace, _ = window._active_interactive_plot()
            data_list = getattr(workspace, "dataset_list", None)
            if data_list is None:
                raise ValueError("No dataset navigator is available in this view.")
            from PySide6.QtWidgets import QTreeWidget, QTreeWidgetItemIterator

            view = data_list.list_widget
            if isinstance(view, QTreeWidget):
                iterator = QTreeWidgetItemIterator(view)
                while (node := iterator.value()) is not None:
                    if node.data(0, Qt.ItemDataRole.UserRole) == request["id"]:
                        view.setCurrentItem(node)
                        return
                    iterator += 1
            else:
                for index in range(view.count()):
                    item = view.item(index)
                    if item.data(Qt.ItemDataRole.UserRole) == request["id"]:
                        view.setCurrentItem(item)
                        return
            raise ValueError("This dataset is unavailable in the selected view.")
        elif action == "xrd_option":
            from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox

            if window.state.active_module != ModuleType.XRD:
                raise ValueError("Switch to XRD to edit a diffraction setting.")
            widget = window.active_widget()
            name = request["id"]
            supported = {"display_axis", "log_y_axis", "normalization", "stacking",
                         "stacking_offset", "scale", "offset", "wavelength"}
            if name not in supported:
                raise ValueError("Unknown diffraction setting.")
            control = getattr(widget, name)
            if not control.isEnabled():
                raise ValueError("This setting is disabled for the selected dataset.")
            value = request["value"]
            if isinstance(control, QComboBox) and type(value) is int and 0 <= value < control.count():
                control.setCurrentIndex(value)
            elif isinstance(control, QCheckBox) and isinstance(value, bool):
                control.setChecked(value)
            elif (isinstance(control, QDoubleSpinBox) and type(value) in {int, float}
                  and control.minimum() <= value <= control.maximum()):
                control.setValue(value)
            else:
                raise ValueError("Enter a value within the supported range.")
        elif action in {"recipe", "background", "clear_background"}:
            from materials_data_studio.core.analysis_workflows import read_recipe, run_recipe

            dataset = next(d for d in window.state.datasets if d.dataset_id == request["id"])
            recipe = read_recipe(Path(request["path"])) if action == "recipe" else {
                "format": "mds-analysis-recipe", "version": 1, "module": dataset.module_type.value,
                "name": "XRD Background", "steps": [{"operation": action}],
            }
            result = run_recipe(dataset, recipe)
            window.accept_recipe(dataset, result)
        else:
            raise ValueError(f"Unknown analysis command: {action}")
        window.undo_history.checkpoint()

    def xrd_options(self) -> list[dict[str, Any]]:
        from PySide6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox

        assert self.analysis is not None
        if self.analysis.state.active_module != ModuleType.XRD:
            return []
        widget = self.analysis.active_widget()
        result = []
        for name, label in (
            ("display_axis", "Display axis"), ("log_y_axis", "Logarithmic intensity"),
            ("stacking", "Stacking"), ("stacking_offset", "Stack offset"),
            ("normalization", "Normalization"), ("scale", "Scale"),
            ("offset", "Offset"), ("wavelength", "Wavelength (Å)"),
        ):
            control = getattr(widget, name)
            if not control.isEnabled() or control.isHidden():
                continue
            field: dict[str, Any] = {"id": name, "label": label}
            if isinstance(control, QComboBox):
                field.update(index=control.currentIndex(),
                             choices=[control.itemText(i) for i in range(control.count())])
            elif isinstance(control, QCheckBox):
                field["enabled"] = control.isChecked()
            elif isinstance(control, QDoubleSpinBox):
                field.update(number=control.value(), minimum=control.minimum(),
                             maximum=control.maximum())
            result.append(field)
        return result

    def graph_fit(self, request: dict[str, Any]) -> None:
        from materials_data_studio.tools.graph_fit import quick_fit, trace_values
        from materials_data_studio.tools.graph_fit_dialog import fit_state

        assert self.editor is not None
        doc = self.editor.document
        x, y, sigma = trace_values(doc, self.selection, request["trace"])
        model = request["model"]
        lo, hi = request.get("limits", (None, None))
        result = quick_fit(x, y, model, lo, hi, sigma)
        after = fit_state(doc, self.selection, request["trace"], result, False)
        self.editor.commit(doc.current, after, f"Quick Fit {model}")

    def table_model(self) -> Any:
        from materials_data_studio.tools.graph_tables import TableModel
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
        return TableModel(document, table, editable=True)

    def table_data(self) -> dict[str, Any]:
        model = self.table_model()
        columns = min(64, model.columnCount())
        count = model.rowCount()
        start = max(0, min(self.table_start, max(0, (count - 1) // 50) * 50))
        return {
            "name": self.table_name, "start": start, "total": count,
            "columnCount": model.columnCount(),
            "columns": [model.headerData(i, Qt.Orientation.Horizontal) for i in range(columns)],
            "rows": [[str(model.data(model.index(row, col))) for col in range(columns)]
                     for row in range(start, min(start + 50, count))],
        }

    def edit_cell(self, request: dict[str, Any]) -> None:
        from materials_data_studio.tools.graph_waves import put_waves

        model = self.table_model()
        if not model.setData(model.index(request["row"], request["column"]), request["value"]):
            raise ValueError("This cell is read-only or the value is invalid.")
        assert self.editor is not None
        doc = self.editor.document
        self.editor.commit(doc.current, put_waves(doc, model.changes(), overwrite=True), "Edit Table Cell")

    def transfer_plot(self) -> None:
        from materials_data_studio.plotting.igor_export import GraphExportState
        from materials_data_studio.tools.graph_workflows import from_plot_spec

        assert self.analysis is not None
        widget, workspace, _ = self.analysis._active_interactive_plot()
        spec = self.analysis_plot()
        if spec is None or not spec.curves:
            raise ValueError("Import or select a dataset first.")
        state = GraphExportState("MDS", "", "", "", [])
        self.analysis._add_checked_waves(state, widget, workspace)
        document = from_plot_spec(spec, extra_waves=state.waves)
        self.table_name = ""
        self.editor = GraphEditorController(document)
        self.commands = CommandEngine(DocumentServices(document))
        self.command_output.clear()
        self.selection = document.current.graphs[0].name
        self.kind = "graph"

    def graph_command(self, source: str) -> None:
        assert self.editor is not None and self.commands is not None
        services = self.commands.services
        if self.selection:
            services.context.update(graph=self.selection, selected_kind="graph")
        else:
            services.context.pop("graph", None)
        output = execute_document_command(self.editor, self.commands, source)
        self.command_output.extend(line[:12_000] for line in ["> " + source, output.message or "OK", *output.warnings])
        self.command_output = self.command_output[-60:]
        self.table_name = ""
        self.validate_selection()

    def validate_selection(self) -> None:
        if self.editor is None:
            return
        graphs = self.editor.document.current.graphs
        if self.selection not in {graph.name for graph in graphs}:
            self.selection = graphs[0].name if graphs else ""

    def graph_axis(self, request: dict[str, Any]) -> None:
        assert self.editor is not None
        graph = self.editor.document.graph(self.selection)
        name = request["axis"]
        limits = request.get("limits")
        if limits is not None:
            if len(limits) != 2 or not all(math.isfinite(value) for value in limits) or limits[0] == limits[1]:
                raise ValueError("Enter two different, finite axis limits.")
            limits = tuple(limits)
        if name not in {axis.name for axis in graph.axes}:
            raise ValueError("Axis is unavailable.")
        axes = tuple(replace(axis, label_raw=request["label"], limits=limits)
                     if axis.name == name else axis for axis in graph.axes)
        self.editor.edit_graph(replace(graph, axes=axes), "Edit Axis")

    def save(self, path: Path) -> None:
        if self.kind == "analysis" and path.suffix.lower() == ".mdss":
            assert self.analysis is not None
            window = self.analysis
            window.state.module_states = {module.module_id: module.serialize_state()
                                          for module in window.registry.modules()}
            save_session(window.state, path)
            window.undo_history.mark_clean()
        elif self.kind == "graph" and path.suffix.lower() == ".mdsg":
            assert self.editor is not None
            self.editor.save(path)
        else:
            raise ValueError("Choose .mdss for an analysis session or .mdsg for a graph document.")
        remember_document(path)

    def export(self, path: Path) -> None:
        if self.kind == "analysis":
            from materials_data_studio.plotting.interactive_export import export_plot_curves

            spec = self.analysis_plot()
            if spec is None or not spec.curves:
                raise ValueError("There is no analysis plot to export.")
            if path.suffix.lower() in {".csv", ".tsv"}:
                export_plot_curves(path, spec, list(range(len(spec.curves))))
            else:
                export_figure(path, spec)
        elif self.kind == "graph" and self.selection:
            assert self.editor is not None
            save_graphics(path, self.editor.document, self.selection,
                          GraphicsSettings(format=path.suffix.lower().removeprefix(".")))
        else:
            raise ValueError("Select a graph to export.")

    def preview(self) -> str | None:
        from matplotlib.backends.backend_agg import FigureCanvasAgg

        if self.kind == "analysis":
            spec = self.analysis_plot()
            if spec is None or not spec.curves:
                return None
            figure = build_figure(spec)
            figure.set_dpi(145)
            FigureCanvasAgg(figure)
        elif self.kind == "graph" and self.selection:
            assert self.editor is not None
            document = self.editor.document
            graph = document.graph(self.selection)
            width, height = IgorMatplotlibRenderer.export_size(graph)
            dpi = min(145, 1700 / max(width, height))
            figure = Figure(figsize=(width, height), dpi=dpi)
            FigureCanvasAgg(figure)
            IgorMatplotlibRenderer().render(figure, document, self.selection)
        else:
            return None
        return render_preview(figure)

    def snapshot(self, *, include_preview: bool = True) -> dict[str, Any]:
        result: dict[str, Any] = {
            "kind": self.kind,
            "importPreview": self.import_preview,
            "cifPreview": self.cif_preview,
            "recents": [item.path for item in recent_documents()],
            "hasAnalysis": self.analysis is not None,
            "hasGraph": self.editor is not None,
            "hasUnsaved": bool((self.analysis and self.analysis.state.modified)
                               or (self.editor and self.editor.dirty and self.editor.history.count())),
            "previewUnchanged": not include_preview,
            "preview": self.preview() if include_preview and not (self.kind == "graph" and self.table_name) else None,
        }
        if self.kind == "analysis":
            assert self.analysis is not None
            window = self.analysis
            state = window.state
            spec = self.analysis_plot()
            result.update(
                path=str(state.path) if state.path else None,
                module=state.active_module.value, dirty=state.modified,
                canUndo=window.undo_stack.canUndo(), canRedo=window.undo_stack.canRedo(),
                tabs=self.analysis_fields(), options=self.xrd_options(),
                items=[{"id": d.dataset_id, "name": d.display_name, "visible": d.visible,
                        "detail": str(d.metadata.get("sample_name", ""))}
                       for d in state.datasets if d.module_type == state.active_module
                       and not d.metadata.get("measurement_container")],
                series=[curve.label for curve in spec.curves] if spec else [],
            )
        if self.kind == "graph":
            assert self.editor is not None
            editor = self.editor
            document = editor.document
            graph = document.graph(self.selection) if self.selection else None
            result.update(
                path=str(editor.path) if editor.path else None,
                title=document.source.basename,
                dirty=editor.dirty, canUndo=editor.history.canUndo(), canRedo=editor.history.canRedo(),
                items=[{"id": item.name, "name": item.name} for item in document.current.graphs],
                selected=self.selection, table=self.table_data() if self.table_name else None,
                commandOutput=self.command_output,
                axes=[{"id": axis.name, "label": axis.label_raw, "limits": axis.limits}
                      for axis in graph.axes] if graph else [],
                series=[trace.name for trace in graph.traces] if graph else [],
                waves=[{"id": wave.igor_path, "name": wave.name,
                        "detail": " × ".join(map(str, wave.shape))}
                       for wave in (document.current.waves if document.current.waves is not None
                                    else document.source.waves)],
                tables=[{"id": table.name, "name": table.name, "detail": str(len(table.columns))}
                        for table in document.render_source().table_definitions],
            )
        return result

    def dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        action = request["command"]
        if action.startswith("phase_") and self.kind == "analysis":
            return self.phase_action(action.removeprefix("phase_"), request)
        if action.startswith("peak_fit_") and self.kind == "analysis":
            return self.fit_action(action.removeprefix("peak_fit_"), request)
        if action == "open":
            self.open(Path(request["path"]))
        elif action == "welcome":
            self.kind = "welcome"
        elif action == "analysis":
            self.start_analysis()
        elif action == "graph":
            self.start_graph()
        elif action == "transfer" and self.kind == "analysis":
            self.transfer_plot()
        elif action == "resume" and request["value"] in {"analysis", "graph"}:
            if ((request["value"] == "analysis" and self.analysis is None)
                    or (request["value"] == "graph" and self.editor is None)):
                raise ValueError("This workspace has no open document.")
            self.kind = request["value"]
        elif action == "import" and self.kind == "analysis":
            self.import_data(Path(request["path"]), request.get("options"))
        elif action == "cancel_import":
            self.import_preview = None
            self.cif_preview = None
        elif action in {"module", "tab", "visibility", "recipe", "dataset", "xrd_option", "background", "clear_background"} and self.kind == "analysis":
            self.analysis_action(action, request)
        elif action == "select" and self.kind == "graph" and self.editor is not None:
            self.editor.document.graph(request["value"])
            self.selection = request["value"]
            self.table_name = ""
        elif action == "table" and self.kind == "graph" and self.editor is not None:
            previous = self.table_name, self.table_is_wave, self.table_start
            self.table_name, self.table_is_wave, self.table_start = request["value"], request["wave"], 0
            try:
                self.table_model()
            except Exception:
                self.table_name, self.table_is_wave, self.table_start = previous
                raise
        elif action == "table_page" and self.table_name:
            self.table_start = max(0, request["start"])
        elif action == "cell" and self.table_name:
            self.edit_cell(request)
        elif action == "graph_command" and self.kind == "graph":
            self.graph_command(request["source"])
        elif action == "fit" and self.kind == "graph":
            self.graph_fit(request)
        elif action == "axis" and self.kind == "graph":
            self.graph_axis(request)
        elif action == "save":
            self.save(Path(request["path"]))
        elif action == "export":
            self.export(Path(request["path"]))
        elif action in {"undo", "redo"} and self.kind in {"analysis", "graph"}:
            if self.kind == "graph":
                assert self.editor is not None
                history = self.editor.history
            else:
                assert self.analysis is not None
                history = self.analysis.undo_stack
            (history.undo if action == "undo" else history.redo)()
            self.validate_selection()
        elif action != "refresh":
            raise ValueError("That action is unavailable in this workspace.")
        QCoreApplication.processEvents()
        return self.snapshot()


def main() -> int:
    QCoreApplication.setApplicationName(APP_NAME)
    QCoreApplication.setOrganizationName(ORGANIZATION_NAME)
    application = QApplication([])
    application.setStyle("Fusion")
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
    return 0
