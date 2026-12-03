import AppKit
import SwiftUI

struct WorkspaceView: View {
    @ObservedObject var model: WorkspaceModel
    #if DEBUG
    @Environment(\.openSettings) private var openSettings
    #endif
    @State private var showNavigator = true
    @State private var showInspector = true
    @State private var filter = ""
    @State private var showCommands = false
    @State private var showCreateGraph = false
    @State private var showPlotExport = false
    @State private var showGraphImport = false
    @State private var showPhaseSearch = false
    @State private var showPeakFit = false
    @State private var showCif = false
    @State private var utility: UtilityKind?
    @State private var showWorkbench = false
    @State private var showRecovery = false
    @State private var dataset: WorkspaceItem?
    @State private var zoom = 1.0

    private var state: WorkspaceState { model.workspace }
    private var isGraph: Bool { state.kind == "graph" }
    private var isWelcome: Bool { state.kind == "welcome" }
    private var items: [WorkspaceItem] { state.items ?? [] }

    var body: some View {
        trackedLayout
            .task(id: shouldPollAnalysis) { await pollAnalysis() }
            .alert("Materials Data Studio", isPresented: errorPresented) {
                Button("OK", role: .cancel) { model.error = nil }
            } message: {
                Text(model.error ?? "")
            }
            #if DEBUG
            .onChange(of: model.preview != nil) { _, ready in
                if ready && ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_TOOL"] == "preferences" {
                    openSettings()
                }
            }
            #endif
    }

    private var shouldPollAnalysis: Bool { state.analysisJobBusy == true && model.error == nil }

    private var errorPresented: Binding<Bool> {
        Binding(get: { model.error != nil }, set: { if !$0 { model.error = nil } })
    }

    @MainActor
    private func pollAnalysis() async {
        while !Task.isCancelled && shouldPollAnalysis {
            try? await Task.sleep(for: .milliseconds(350))
            if !Task.isCancelled { model.run("analysis_poll") }
        }
    }

    private var workspaceLayout: some View {
        Group {
            if isWelcome {
                welcome
            } else {
                HSplitView {
                    if showNavigator {
                        navigator.frame(minWidth: 176, idealWidth: 218, maxWidth: 310)
                    }
                    canvas.frame(minWidth: 350, maxWidth: .infinity, maxHeight: .infinity)
                        .layoutPriority(1)
                    if showInspector {
                        inspector.frame(minWidth: 222, idealWidth: 270, maxWidth: 350)
                    }
                }
            }
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .toolbar { toolbar }
        .navigationTitle(isWelcome ? "Materials Data Studio" : model.name)
        .navigationSubtitle(isWelcome ? "" : (isGraph ? "Graph Editor" : "Materials Analysis"))
    }

    private var documentSheets: some View {
        workspaceLayout
            .sheet(item: Binding(get: { state.importPreview }, set: { preview in
                if preview == nil, state.importPreview != nil { model.run("cancel_import") }
            })) { mapping in
                ImportMappingEditor(mapping: mapping, model: model)
            }
            .sheet(isPresented: $showCif) {
                if let structure = state.cifStructure {
                    CifStructureEditor(structure: structure, model: model).interactiveDismissDisabled()
                }
            }
            .sheet(isPresented: $showCreateGraph) { GraphCreationEditor(model: model) }
            .sheet(isPresented: $showCommands) { GraphCommands(model: model) }
            .sheet(isPresented: $showPlotExport) {
                if let options = state.exportOptions {
                    PlotExportEditor(model: model, options: options, series: exportSeries, isGraph: isGraph)
                }
            }
    }

    private var exportSeries: [WorkspaceItem] {
        if isGraph { return state.graphExportSeries ?? [] }
        return (state.series ?? []).enumerated().map { WorkspaceItem(id: String($0.offset), name: $0.element) }
    }

    private var analysisSheets: some View {
        documentSheets
            .sheet(isPresented: $showGraphImport) {
                if let mapping = state.graphImport {
                    GraphTextImportEditor(model: model, mapping: mapping).interactiveDismissDisabled()
                }
            }
            .sheet(isPresented: $showPhaseSearch) { PhaseSearchEditor(model: model).interactiveDismissDisabled() }
            .sheet(isPresented: $showPeakFit) { PeakFitEditor(model: model).interactiveDismissDisabled() }
            .sheet(item: $utility) { kind in UtilityEditor(kind: kind, model: model) }
            .sheet(isPresented: $showWorkbench) { WorkbenchEditor(model: model).interactiveDismissDisabled() }
            .sheet(isPresented: $showRecovery) { RecoveryEditor(model: model).interactiveDismissDisabled() }
    }

    private var selectionTracking: some View {
        analysisSheets
            .onChange(of: state.path) { _, _ in resetSelection() }
            .onChange(of: state.kind) { _, _ in resetSelection() }
            .onChange(of: state.module) { _, _ in syncSelectedDataset() }
            .onChange(of: state.analysisSelected) { _, _ in syncSelectedDataset() }
            .onChange(of: state.selected) { _, _ in zoom = 1 }
    }

    private var trackedLayout: some View {
        selectionTracking
            .onChange(of: state.phase != nil) { _, opened in showPhaseSearch = opened }
            .onChange(of: state.fit != nil) { _, opened in showPeakFit = opened }
            .onChange(of: state.cifStructure != nil) { _, opened in showCif = opened }
            .onChange(of: state.workbench != nil) { _, opened in showWorkbench = opened }
            .onChange(of: state.recovery != nil) { _, opened in showRecovery = opened }
            .onChange(of: state.graphImport != nil) { _, opened in showGraphImport = opened }
    }

    private func resetSelection() {
        syncSelectedDataset()
        filter = ""
        zoom = 1
    }

    private func syncSelectedDataset() {
        dataset = items.first { $0.id == state.analysisSelected }
    }

    @ToolbarContentBuilder
    private var toolbar: some ToolbarContent {
        ToolbarItemGroup(placement: .navigation) {
            if !isWelcome {
                toolButton("Workspaces", "square.grid.2x2") { model.run("welcome") }
                toolButton("Toggle Navigator", "sidebar.left") { showNavigator.toggle() }
            }
        }
        ToolbarItemGroup(placement: .primaryAction) {
            if state.analysisJobBusy == true {
                ProgressView().controlSize(.small).accessibilityLabel("Running Analysis")
                toolButton("Stop Analysis", "stop.circle") { model.run("analysis_stop") }
            } else if isWelcome {
                toolButton("Open Document", "folder") { model.openDocument() }
            } else {
                if isGraph {
                    Menu {
                        Button("Load Waves…") { model.importGraphData() }
                        Button("Create Graph or Table") { showCreateGraph = true }
                            .disabled(state.waves?.isEmpty != false)
                    } label: {
                        Label("Add to Graph Document", systemImage: "plus")
                    }
                    .help("Add to Graph Document")
                    .disabled(model.busy)
                } else {
                    toolButton("Import Data", "plus") { model.importData() }
                    toolButton("Edit Plot in Graph Editor", "chart.xyaxis.line") {
                        if !state.hasGraph || model.mayReplace() { model.run("transfer") }
                    }
                    .disabled(model.preview == nil)
                    if state.module == "xrd" {
                        toolButton("Phase Search–Match", "waveform.path.ecg.magnifyingglass") {
                            let values = dataset.map { ["id": $0.id] } ?? [:]
                            model.run("phase_open", values)
                        }
                        .disabled(items.isEmpty)
                        toolButton("Peak Fitting", "waveform.path.ecg.rectangle") {
                            model.run("peak_fit_open")
                        }
                        .disabled(items.isEmpty)
                    }
                }
                toolButton("Undo", "arrow.uturn.backward") { model.run("undo") }
                    .disabled(state.canUndo != true)
                toolButton("Redo", "arrow.uturn.forward") { model.run("redo") }
                    .disabled(state.canRedo != true)
                Menu {
                    Button("Save Document") { model.save() }
                    Button("Save Document As…") { model.save(asNew: true) }
                    Divider()
                    Button(isGraph ? "Export Graph…" : "Export Analysis Plot…") { showPlotExport = true }
                        .disabled(state.exportOptions == nil)
                    Button("Send to Igor Pro…") { model.run("send_to_igor") }
                        .disabled(model.preview == nil)
                } label: {
                    Label("Save and Export", systemImage: "square.and.arrow.up")
                }
                .help("Save and export")
                .disabled(model.busy)
                toolButton("Toggle Inspector", "sidebar.right") { showInspector.toggle() }
            }
            Menu {
                if isGraph {
                    Button("Graph Commands…") { showCommands = true }
                        .keyboardShortcut("k")
                } else if !isWelcome {
                    Button("Analysis Workbench…") { model.run("workbench_open") }
                        .keyboardShortcut("a", modifiers: [.command, .shift])
                        .disabled(model.busy || model.toolIsBusy)
                }
                ForEach(UtilityKind.allCases) { kind in
                    Button(kind.title) { utility = kind }
                        .disabled(model.busy || model.toolIsBusy)
                }
                Divider()
                Button("Recovery Center…") { model.run("recovery_list") }
                    .disabled(model.busy || model.toolIsBusy)
                Button("Open Existing Desktop Tools") { model.openDesktopTools() }
            } label: {
                Label("More", systemImage: "ellipsis.circle")
            }
            .help("More")
        }
    }

    private func toolButton(_ title: String, _ icon: String, action: @escaping () -> Void) -> some View {
        Button(action: action) { Label(LocalizedStringKey(title), systemImage: icon) }
            .help(Text(LocalizedStringKey(title)))
            .disabled(model.busy)
    }

    private var welcome: some View {
        HSplitView {
            VStack(alignment: .leading, spacing: 28) {
                VStack(alignment: .leading, spacing: 15) {
                    Image(systemName: "waveform.path")
                        .font(.system(size: 31, weight: .medium))
                        .foregroundStyle(.teal)
                        .frame(width: 66, height: 66)
                        .background(.teal.opacity(0.10), in: RoundedRectangle(cornerRadius: 17))
                        .accessibilityHidden(true)
                    Text("Materials\nData Studio")
                        .font(.system(size: 37, weight: .semibold))
                        .tracking(-1.6)
                        .fixedSize(horizontal: false, vertical: true)
                    Text("Analyze measurements and prepare scientific figures.")
                        .font(.callout)
                        .foregroundStyle(.secondary)
                }
                VStack(alignment: .leading, spacing: 6) {
                    welcomeAction("Materials Analysis", "waveform.path") { model.openWorkspace("analysis") }
                    welcomeAction("Graph Editor", "chart.xyaxis.line") { model.openWorkspace("graph") }
                    Divider().padding(.vertical, 5)
                    welcomeAction("Open Document…", "folder") { model.openDocument() }
                }
                Spacer(minLength: 16)
                if model.busy { ProgressView().controlSize(.small).accessibilityLabel("Opening workspace") }
            }
            .padding(32)
            .frame(minWidth: 282, idealWidth: 326, maxWidth: 380, maxHeight: .infinity, alignment: .topLeading)
            .background(Color(nsColor: .controlBackgroundColor))

            VStack(alignment: .leading, spacing: 18) {
                Text("Recent Documents").font(.title2.weight(.semibold))
                if state.recents.isEmpty {
                    ContentUnavailableView("No Recent Documents", systemImage: "clock",
                                           description: Text("Open an MDS session or an Igor experiment to get started."))
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    ScrollView {
                        LazyVStack(spacing: 2) {
                            ForEach(state.recents, id: \.self) { path in
                                let url = URL(fileURLWithPath: path)
                                row(url.lastPathComponent, icon: "doc", detail: url.deletingLastPathComponent().lastPathComponent) {
                                    model.open(url)
                                }
                                Divider().padding(.leading, 34)
                            }
                        }
                    }
                }
                Spacer(minLength: 0)
            }
            .padding(32)
            .frame(minWidth: 340, maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
    }

    private func welcomeAction(_ title: String, _ icon: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 11) {
                Image(systemName: icon).foregroundStyle(.teal).frame(width: 20)
                Text(LocalizedStringKey(title)).fontWeight(.medium)
                Spacer()
                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .background(.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 8))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(model.busy)
    }

    private var navigator: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Image(systemName: isGraph ? "chart.xyaxis.line" : "waveform.path")
                    .foregroundStyle(.teal)
                Text(model.name).font(.callout.weight(.semibold)).lineLimit(1).help(model.name)
                Spacer(minLength: 0)
                if state.dirty == true { Circle().fill(.teal).frame(width: 5, height: 5).accessibilityLabel("Unsaved changes") }
            }
            .padding(.horizontal, 14)
            .padding(.top, 13)

            if !isGraph {
                HStack(spacing: 6) {
                    ForEach(["xrd", "mpms", "ppms"], id: \.self) { module in
                        Button(module.uppercased()) { model.run("module", ["value": module]) }
                            .font(.caption.weight(.semibold))
                            .buttonStyle(.borderless)
                            .padding(.vertical, 5)
                            .padding(.horizontal, 7)
                            .foregroundStyle(state.module == module ? Color.teal : Color.secondary)
                            .background(state.module == module ? Color.teal.opacity(0.13) : .clear,
                                        in: RoundedRectangle(cornerRadius: 5))
                            .accessibilityAddTraits(state.module == module ? .isSelected : [])
                    }
                }
                .padding(.horizontal, 12)
            }

            HStack(spacing: 7) {
                Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                TextField(isGraph ? "Filter experiment" : "Filter datasets", text: $filter)
                    .textFieldStyle(.plain)
                    .accessibilityIdentifier("navigator-search")
                if !filter.isEmpty {
                    Button("Clear", systemImage: "xmark.circle.fill") { filter = "" }
                        .labelStyle(.iconOnly).buttonStyle(.plain)
                }
            }
            .font(.callout)
            .padding(7)
            .background(.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 6))
            .padding(.horizontal, 12)

            ScrollView {
                LazyVStack(alignment: .leading, spacing: 3) {
                    sectionLabel(isGraph ? "Graphs" : "Datasets")
                    ForEach(filtered(items)) { item in
                        if isGraph {
                            row(item.name, icon: "chart.xyaxis.line", selected: item.id == state.selected) {
                                model.run("select", ["value": item.id])
                            }
                        } else {
                            HStack(spacing: 2) {
                                Button {
                                    model.run("visibility", ["id": item.id, "visible": item.visible != true])
                                } label: {
                                    Image(systemName: item.visible == true ? "eye" : "eye.slash")
                                        .frame(width: 19).foregroundStyle(.secondary)
                                }
                                .buttonStyle(.plain)
                                .accessibilityLabel(item.visible == true ? "Hide \(item.name)" : "Show \(item.name)")
                                row(item.name, icon: "waveform", selected: dataset?.id == item.id) {
                                    dataset = item
                                    model.run("dataset", ["id": item.id])
                                }
                            }
                        }
                    }
                    if items.isEmpty {
                        Text(isGraph ? "No graphs in this document" : "Import measurements to get started")
                            .font(.callout).foregroundStyle(.secondary).padding(8)
                    }
                    if isGraph {
                        inventory("Waves", state.waves ?? [], "waveform.path", wave: true)
                        inventory("Tables", state.tables ?? [], "tablecells", wave: false)
                    }
                }
                .padding(.horizontal, 10)
            }
            .disabled(model.busy)
        }
        .frame(maxHeight: .infinity, alignment: .topLeading)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private func filtered(_ values: [WorkspaceItem]) -> [WorkspaceItem] {
        filter.isEmpty ? values : values.filter {
            $0.name.localizedStandardContains(filter) || $0.id.localizedStandardContains(filter)
        }
    }

    @ViewBuilder
    private func inventory(_ title: String, _ values: [WorkspaceItem], _ icon: String, wave: Bool) -> some View {
        if !filtered(values).isEmpty {
            DisclosureGroup {
                ForEach(filtered(values)) { item in
                    row(item.name, icon: icon, detail: item.detail, selected: state.table?.name == item.id) {
                        model.run("table", ["value": item.id, "wave": wave])
                    }
                }
            } label: {
                Text(LocalizedStringKey(title)).font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            }
            .padding(.horizontal, 8)
            .padding(.top, 9)
        }
    }

    private func sectionLabel(_ title: String) -> some View {
        Text(LocalizedStringKey(title)).font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            .padding(.horizontal, 8).padding(.vertical, 5)
    }

    private func row(_ name: String, icon: String, detail: String? = nil, selected: Bool = false,
                     action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 8) {
                Image(systemName: icon).foregroundStyle(selected ? Color.teal : Color.secondary).frame(width: 17)
                Text(name).lineLimit(1).fontWeight(selected ? .semibold : .regular)
                Spacer(minLength: 2)
                if let detail { Text(detail).foregroundStyle(.secondary).lineLimit(1) }
            }
            .font(.callout)
            .padding(.horizontal, 8).padding(.vertical, 6)
            .background(selected ? Color.teal.opacity(0.13) : .clear, in: RoundedRectangle(cornerRadius: 6))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(name)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private var canvas: some View {
        VStack(spacing: 0) {
            HStack {
                Text(state.table?.name ?? (isGraph ? (state.selected?.isEmpty == false ? state.selected ?? "" : "Graph Editor")
                     : (state.module ?? "xrd").uppercased()))
                    .font(.headline).lineLimit(1)
                Spacer()
                if model.busy { ProgressView().controlSize(.small).accessibilityLabel("Processing") }
            }
            .padding(.horizontal, 18)
            .padding(.vertical, 12)
            Divider()
            if let table = state.table {
                DataTable(page: table, model: model).id(table.name)
            } else {
                plotCanvas
            }
        }
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private var plotCanvas: some View {
            ZStack(alignment: .bottom) {
                GeometryReader { geometry in
                    if let image = model.preview {
                        ScrollView([.horizontal, .vertical]) {
                            Image(nsImage: image)
                                .resizable()
                                .scaledToFit()
                                .frame(width: max(1, (geometry.size.width - 56) * zoom),
                                       height: max(1, (geometry.size.height - 82) * zoom))
                                .shadow(color: .black.opacity(0.10), radius: 8, y: 3)
                                .padding(.horizontal, 28).padding(.top, 24).padding(.bottom, 58)
                                .accessibilityLabel("Scientific figure")
                        }
                    } else {
                        ContentUnavailableView {
                            Label(isGraph ? "Select a Graph" : "No Measurements", systemImage: "chart.xyaxis.line")
                        } description: {
                            Text(isGraph ? "Open an experiment or send an analysis plot to Graph Editor."
                                 : "Import a dataset or open a saved session.")
                        } actions: {
                            Button(isGraph ? "Open Document…" : "Import Data…") {
                                if isGraph { model.openDocument() } else { model.importData() }
                            }
                            .disabled(model.busy)
                        }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                }
                if model.preview != nil {
                    zoomBar.padding(.bottom, 16)
                }
            }
            .background(Color(nsColor: .windowBackgroundColor))
    }

    private var zoomBar: some View {
        let controls = HStack(spacing: 11) {
            Button("Zoom Out", systemImage: "minus") { zoom = max(1, zoom - 0.25) }
                .disabled(zoom <= 1)
            Button { zoom = 1 } label: { Text("\(Int(zoom * 100))%").monospacedDigit() }
                .accessibilityLabel("Reset zoom")
            Button("Zoom In", systemImage: "plus") { zoom = min(4, zoom + 0.25) }
                .disabled(zoom >= 4)
        }
        .labelStyle(.iconOnly)
        .buttonStyle(.borderless)
        .padding(.horizontal, 13).padding(.vertical, 6)
        return Group {
            if #available(macOS 26.0, *) {
                controls.glassEffect(.regular.interactive(), in: .capsule)
            } else {
                controls.background(.regularMaterial, in: Capsule())
            }
        }
    }

    private var inspector: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 15) {
                HStack {
                    Text("Inspector").font(.headline)
                    Spacer()
                    Image(systemName: "slider.horizontal.3").foregroundStyle(.secondary)
                        .accessibilityHidden(true)
                }
                Divider()
                if let table = state.table {
                    Text("\(table.total) rows · \(table.columnCount) columns")
                        .font(.callout).foregroundStyle(.secondary)
                    if table.columnCount > table.columns.count {
                        Text("Showing the first \(table.columns.count) columns.")
                            .font(.caption).foregroundStyle(.secondary)
                    }
                } else if isGraph {
                    if state.selected?.isEmpty == false {
                        GraphEditingControls(model: model).id(state.selected)
                    }
                    if let axes = state.axes, !axes.isEmpty {
                        if let traces = state.traces, !traces.isEmpty {
                            TraceAppearanceEditor(traces: traces, model: model).id(state.selected)
                        }
                        ForEach(axes) { axis in
                            AxisEditor(axis: axis) { values in model.run("axis", values) }
                                .id(axis)
                        }
                        if let series = state.series, !series.isEmpty {
                            QuickFitEditor(series: series, models: state.graphFitModels ?? ["line"], summary: state.graphFitSummary) {
                                model.run("fit", $0)
                            }
                                .id(state.selected)
                        }
                    } else {
                        Text("Select a graph to inspect its axes.")
                            .font(.callout).foregroundStyle(.secondary)
                    }
                } else {
                    tabSelector("Workspace", group: "workspace")
                    tabSelector("View", group: "plot")
                    if state.hasResidual == true {
                        Picker("Plot", selection: Binding(get: { state.analysisView ?? "main" }, set: {
                            model.run("analysis_view", ["value": $0])
                        })) {
                            Text("Data").tag("main")
                            Text("Residuals").tag("residual")
                        }
                        .pickerStyle(.segmented)
                    }
                    ForEach(state.options ?? []) { option in
                        AnalysisOptionEditor(option: option) {
                            model.run("xrd_option", ["id": option.id, "value": $0])
                        }
                        .id("\(option.id)-\(option.number ?? 0)")
                    }
                    if let feedback = state.analysisFeedback, !feedback.isEmpty {
                        Text(feedback).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                    }
                    ForEach(state.analysisControls ?? []) { section in
                        DisclosureGroup(LocalizedStringKey(section.id)) {
                            VStack(alignment: .leading, spacing: 8) {
                                ForEach(section.options) { option in
                                    AnalysisOptionEditor(option: option) {
                                        model.run("analysis_setting", ["id": option.id, "value": $0])
                                    }
                                    .id("\(option.id)-\(option.number ?? 0)")
                                }
                                ForEach(section.buttons) { button in
                                    Button(LocalizedStringKey(button.name)) { model.run("analysis_run", ["id": button.id]) }
                                }
                                ForEach(Array(section.results.enumerated()), id: \.offset) { _, result in
                                    Text(result).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                                }
                            }
                            .padding(.top, 8)
                        }
                    }
                    if let dataset {
                        VStack(alignment: .leading, spacing: 9) {
                            Text("Dataset").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                            Text(dataset.name).font(.callout.weight(.medium)).textSelection(.enabled)
                            if state.module == "xrd" {
                                if items.first(where: { $0.id == dataset.id })?.canEditStructure == true {
                                    Button("Edit CIF Structure…") { model.run("cif_edit_open", ["id": dataset.id]) }
                                } else {
                                    Button("Apply arPLS Background") {
                                        model.run("background", ["id": dataset.id])
                                    }
                                    Button("Clear Background") {
                                        model.run("clear_background", ["id": dataset.id])
                                    }
                                }
                            }
                            Button("Apply Analysis Recipe…") { model.applyRecipe(to: dataset) }
                        }
                    }
                }
                if let series = state.series, !series.isEmpty {
                    Divider()
                    Text("Series").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                    ForEach(Array(series.enumerated()), id: \.offset) { _, label in
                        Label(label, systemImage: "waveform").font(.callout).lineLimit(2)
                    }
                }
            }
            .padding(15)
        }
        .frame(maxHeight: .infinity, alignment: .topLeading)
        .background(Color(nsColor: .controlBackgroundColor))
        .disabled(model.busy || state.analysisJobBusy == true)
    }

    @ViewBuilder
    private func tabSelector(_ title: String, group: String) -> some View {
        if let tabs = state.tabs?[group], !tabs.labels.isEmpty {
            Picker(LocalizedStringKey(title), selection: Binding(get: { tabs.index }, set: {
                model.run("tab", ["group": group, "index": $0])
            })) {
                ForEach(Array(tabs.labels.enumerated()), id: \.offset) { index, label in
                    Text(label).tag(index)
                }
            }
            .pickerStyle(.menu)
        }
    }
}

private struct AxisEditor: View {
    let axis: GraphAxis
    let apply: ([String: Any]) -> Void
    @State private var label: String
    @State private var minimum: String
    @State private var maximum: String

    init(axis: GraphAxis, apply: @escaping ([String: Any]) -> Void) {
        self.axis = axis
        self.apply = apply
        _label = State(initialValue: axis.label)
        _minimum = State(initialValue: axis.limits?.first.map { String($0) } ?? "")
        _maximum = State(initialValue: axis.limits?.last.map { String($0) } ?? "")
    }

    var body: some View {
        DisclosureGroup(axis.id.capitalized) {
            VStack(alignment: .leading, spacing: 7) {
                TextField("Axis label", text: $label)
                HStack {
                    TextField("Minimum", text: $minimum)
                    TextField("Maximum", text: $maximum)
                }
                Button("Apply") {
                    var values: [String: Any] = ["axis": axis.id, "label": label]
                    if let lo = Double(minimum), let hi = Double(maximum) {
                        values["limits"] = [lo, hi]
                    }
                    apply(values)
                }
                .disabled(!(minimum.isEmpty && maximum.isEmpty)
                          && (Double(minimum)?.isFinite != true || Double(maximum)?.isFinite != true))
            }
            .padding(.top, 8)
        }
        .font(.callout)
        .padding(.vertical, 2)
    }
}
