import AppKit
import SwiftUI

struct WorkspaceView: View {
    @ObservedObject var model: WorkspaceModel
    @Binding var showInspector: Bool
    #if DEBUG
    @Environment(\.openSettings) private var openSettings
    #endif
    @Binding var showSidebar: Bool
    @State private var filter = ""
    @State private var tableIsWave: Bool?
    @State private var showCreateGraph = false
    @State private var showPlotExport = false
    @State private var showGraphImport = false
    @State private var showPhaseSearch = false
    @State private var showPeakFit = false
    @State private var showSequence = false
    @State private var showCif = false
    @State private var showMeasurement = false
    @State private var properties: WorkspaceItem?
    @State private var removal: WorkspaceItem?
    @State private var graphRemoval: WorkspaceItem?
    @State private var editedName = ""
    @State private var editedTags = ""
    @Environment(\.openWindow) private var openWindow
    @State private var sections: Set<String> = []
    @State private var showWorkbench = false
    @State private var showRecovery = false
    @State private var dataset: WorkspaceItem?
    @State private var zoom = 1.0
    @State private var paper = 0
    @State private var cvd = 0
    @State private var tab = 0
    @State private var focusedAxis: String?
    @State private var dropTargeted = false
    @State private var showProgress = false

    private var state: WorkspaceState { model.workspace }
    private var isGraph: Bool { state.kind == "graph" }
    private var isWelcome: Bool { state.kind == "welcome" }
    private var items: [WorkspaceItem] { state.items ?? [] }

    var body: some View {
        trackedLayout
            .background {
                DocumentEditedIndicator(isEdited: !isWelcome && state.dirty == true)
                    .frame(width: 0, height: 0)
                    .allowsHitTesting(false)
            }
            .sheet(isPresented: $model.showingActions) { actions }
            .sheet(isPresented: $model.showingTemplateGallery) { TemplateGallerySheet(model: model) }
            .sheet(isPresented: $model.showingPaletteEditor) { CustomPaletteEditor(model: model) }
            .sheet(item: $model.template) { FigureInputEditor(model: model, template: $0) }
            .sheet(isPresented: $model.showPanelEditor) { PanelEditor(model: model) }
            .onReceive(NotificationCenter.default.publisher(for: WorkspaceModel.recentsChanged)) { note in
                if let paths = note.object as? [String] {
                    model.workspace.recents = paths
                    model.workspace.pinnedPaths = note.userInfo?["pins"] as? [String]
                }
            }
            .task(id: shouldPollAnalysis) { await pollAnalysis() }
            .alert("Materials Data Studio", isPresented: errorPresented) {
                if let recovery = errorRecoveryAction {
                    Button(recovery.title) {
                        model.error = nil
                        recovery.action()
                    }
                }
                Button("OK", role: .cancel) { model.error = nil }
            } message: {
                Text(model.error ?? "")
            }
            #if DEBUG
            .onAppear {
                if ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_HIDE_PANELS"] == "1" {
                    showSidebar = false
                    showInspector = false
                }
            }
            .onChange(of: model.preview != nil) { _, ready in
                if ready && ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_TOOL"] == "preferences" {
                    if ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_UPDATE"] == "1" {
                        model.requestedUpdateCheck = true
                    }
                    openSettings()
                }
            }
            #endif
    }

    private var actions: some View {
        var commands: [WorkspaceAction] = [
            WorkspaceAction("Open…") { model.openDocument() },
            WorkspaceAction("Recovery Center…") { model.run("recovery_list") },
            WorkspaceAction("Materials Analysis") { model.openWorkspace("analysis") },
            WorkspaceAction("Graph Editor") { model.openWorkspace("graph") },
            WorkspaceAction("New Window") { openWindow(id: "workspace", value: UUID()) },
            WorkspaceAction("Import Data") { model.importData() }
        ]
        if !isWelcome {
            commands.append(WorkspaceAction("Save") { model.save() })
            if state.exportOptions != nil {
                commands.append(WorkspaceAction("Export…") { showPlotExport = true })
                commands.append(WorkspaceAction("Copy PDF") { model.copyFigure("pdf") })
                commands.append(WorkspaceAction("Copy PNG") { model.copyFigure("png") })
            }
        }
        if isGraph {
            commands.append(WorkspaceAction("Graph Commands…") { model.showGraphCommands = true })
            commands.append(WorkspaceAction("Load Waves…") { model.importData() })
            if state.waves?.isEmpty == false {
                commands.append(WorkspaceAction("Analysis and Statistics…") { model.showGraphAnalysis = true })
            }
            if !items.isEmpty {
                commands.append(WorkspaceAction("Arrange panels…") { model.showPanelEditor = true })
            }
            commands.append(WorkspaceAction("Template Gallery…") { model.showingTemplateGallery = true })
            commands.append(WorkspaceAction("Custom Palette Editor…") { model.showingPaletteEditor = true })
            for recipe in state.workflowRecipes ?? [] {
                commands.append(WorkspaceAction("Recipe: " + recipe.name) {
                    model.run("workflow_recipe_apply", ["name": recipe.id]) { ok in
                        if ok { model.showToast(String(localized: "Recipe applied")) }
                    }
                })
            }
            for item in (state.standardTemplates ?? []) + (state.graphTemplates ?? []) {
                commands.append(WorkspaceAction(item.preset == nil ? (item.title ?? item.id) : item.id) { model.template = item })
            }
            if state.selected?.isEmpty == false {
                commands.append(WorkspaceAction("Auto-Polish Figure") {
                    model.run("auto_polish") { ok in
                        if ok { model.showToast(String(localized: "Figure polished")) }
                    }
                })
                commands.append(WorkspaceAction("Copy Style") { model.copyStyle() })
                if state.hasCopiedStyle == true {
                    commands.append(WorkspaceAction("Paste Style") { model.pasteStyle() })
                }
                if state.preflightIssues?.contains(where: \.fixable) == true {
                    commands.append(WorkspaceAction("Fix Figure Preflight") {
                        model.run("preflight_fix") { ok in
                            if ok { model.showToast(String(localized: "Preflight issues fixed")) }
                        }
                    })
                }
            }
            if state.traces?.isEmpty == false {
                for item in state.figurePalettes ?? [] {
                    commands.append(WorkspaceAction(item.name) { applyPalette(item) })
                }
            }
        } else if !isWelcome {
            commands.append(WorkspaceAction("Analysis Workbench…") { model.run("workbench_open") })
            if state.series?.isEmpty == false {
                commands.append(WorkspaceAction("Send to Graph Editor") { model.pendingTransfer = TransferRequest() })
            }
            if state.module == "xrd" && !items.isEmpty {
                commands.append(WorkspaceAction("Peak Fitting") { model.run("peak_fit_open") })
                commands.append(WorkspaceAction("Phase Search–Match") { model.run("phase_open") })
                commands.append(WorkspaceAction("Sequential Le Bail") { model.run("sequence_open") })
            }
        }
        return WorkspaceActions(model: model, commands: commands)
    }

    private func applyPalette(_ item: WorkspaceItem) {
        model.run("recolor", ["graph": state.selected ?? "", "palette": item.id])
    }

    private var shouldPollAnalysis: Bool { state.analysisJobBusy == true && model.error == nil }

    private var errorPresented: Binding<Bool> {
        Binding(get: { model.error != nil }, set: { if !$0 { model.error = nil } })
    }

    private var errorRecoveryAction: (title: LocalizedStringKey, action: () -> Void)? {
        guard let message = model.error?.lowercased() else { return nil }
        if isGraph {
            if message.contains("copy a figure style") {
                return ("Copy Style", { model.copyStyle() })
            }
            if message.contains("traces") || message.contains("select a graph") {
                return ("Template Gallery…", { model.showingTemplateGallery = true })
            }
            if message.contains("rectangle") || message.contains("axis") || message.contains("range") || message.contains("limit") {
                return ("Fit Axes to Data", { model.run("fit_all_axes") })
            }
            if message.contains("font") || message.contains("unit") || message.contains("label") {
                return ("Fix Figure Preflight", {
                    model.run("preflight_fix") { ok in
                        if ok { model.showToast(String(localized: "Preflight issues fixed")) }
                    }
                })
            }
        } else if message.contains("import") || message.contains("dataset") || message.contains("measurement") {
            return ("Import Data…", { model.importData() })
        }
        return nil
    }

    @MainActor
    private func pollAnalysis() async {
        while !Task.isCancelled && shouldPollAnalysis {
            try? await Task.sleep(for: .milliseconds(350))
            if !Task.isCancelled { model.run("analysis_poll") }
        }
    }

    @ViewBuilder
    private var workspaceLayout: some View {
        if isWelcome {
            WorkspaceWelcome(model: model)
                .dropDestination(for: URL.self) { urls, _ in model.acceptDrop(urls) }
                .navigationTitle("Materials Data Studio")
        } else {
            workspaceDetail
                .navigationTitle(model.name)
                .modifier(OptionalNavigationDocument(path: state.path))
                .toolbar { workspaceToolbar }
        }
    }

    private var workspaceDetail: some View {
        // One split owns all three minimum widths, even on a small screen.
        HSplitView {
            if showSidebar {
                navigator.frame(minWidth: 192, idealWidth: 224, maxWidth: 320, maxHeight: .infinity)
            }
            canvas.frame(minWidth: 318, maxWidth: .infinity, maxHeight: .infinity)
                .layoutPriority(1)
            if showInspector {
                GeometryReader { space in
                    inspector(width: space.size.width)
                }.frame(minWidth: 264, idealWidth: 306, maxWidth: 420)
            }
        }
        // Keep the AppKit split dividers inside the content safe area.
        .clipped()
        .padding(.top, 1)
        .contentShape(Rectangle())
        .dropDestination(for: URL.self) { urls, _ in
            model.acceptDrop(urls)
        } isTargeted: { targeted in
            dropTargeted = targeted
        }
        .overlay {
            if dropTargeted && model.canImportFiles {
                Text("Open documents or import data here")
                    .padding(10).background(.regularMaterial, in: Capsule()).allowsHitTesting(false)
                RoundedRectangle(cornerRadius: 10)
                    .strokeBorder(Color.accentColor, lineWidth: 3)
                    .padding(4).allowsHitTesting(false)
            }
        }
    }

    private var documentSheets: some View {
        workspaceLayout
            .sheet(item: Binding(get: { state.importPreview }, set: { preview in
                if preview == nil, state.importPreview != nil { model.run("cancel_import") }
            }), onDismiss: model.continueImports) { mapping in
                ImportMappingEditor(mapping: mapping, model: model).interactiveDismissDisabled()
            }
            .sheet(isPresented: $showCif, onDismiss: model.continueImports) {
                if let structure = state.cifStructure {
                    CifStructureEditor(structure: structure, model: model).interactiveDismissDisabled()
                }
            }
            .sheet(isPresented: $showMeasurement) {
                if let id = state.analysisSelected, let page = state.measurement {
                    MeasurementEditor(model: model, dataset: id, page: page)
                        .interactiveDismissDisabled()
                }
            }
            .sheet(isPresented: $showCreateGraph) { GraphCreationEditor(model: model) }
            .sheet(isPresented: $model.showGraphCommands) { GraphCommands(model: model) }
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
            .sheet(isPresented: $showGraphImport, onDismiss: model.continueImports) {
                if let mapping = state.graphImport {
                    GraphTextImportEditor(model: model, mapping: mapping).interactiveDismissDisabled()
                }
            }
            .sheet(isPresented: $showPhaseSearch) { PhaseSearchEditor(model: model).interactiveDismissDisabled() }
            .sheet(isPresented: $showPeakFit, onDismiss: {
                if model.reopenSequence {
                    model.reopenSequence = false
                    model.run("sequence_open")
                }
            }) { PeakFitEditor(model: model).interactiveDismissDisabled() }
            .sheet(isPresented: $showSequence, onDismiss: {
                if model.workspace.fit != nil { showPeakFit = true }
            }) { SequenceEditor(model: model).interactiveDismissDisabled() }
            .sheet(item: $model.pendingTransfer) { request in TransferEditor(model: model, request: request) }
            .sheet(item: $model.addition) { operation in
                GraphAdditionEditor(operation: operation, waves: model.availableWaves, model: model)
            }
            .sheet(isPresented: $model.showGraphAnalysis) {
                GraphAnalysisEditor(model: model, initialTrace: model.traceName)
            }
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
            .onChange(of: state.fit != nil) { _, opened in if state.fit?.sequenceFit != true { showPeakFit = opened } }
            .onChange(of: state.sequence != nil) { _, opened in showSequence = opened }
            .onChange(of: state.cifStructure != nil) { _, opened in showCif = opened }
            .onChange(of: state.workbench != nil) { _, opened in showWorkbench = opened }
            .onChange(of: state.recovery != nil) { _, opened in showRecovery = opened }
            .onChange(of: state.graphImport != nil) { _, opened in showGraphImport = opened }
    }

    private func resetSelection() {
        syncSelectedDataset()
        filter = ""
        tableIsWave = nil
        zoom = 1
    }

    private func syncSelectedDataset() {
        dataset = items.first { $0.id == state.analysisSelected }
    }

    @ToolbarContentBuilder
    private var workspaceToolbar: some ToolbarContent {
        ToolbarItemGroup(placement: .navigation) {
            toolButton("Sidebar", "sidebar.leading") { showSidebar.toggle() }
            Menu { WorkspaceSwitches(model: model) } label: {
                Label("Workspaces", systemImage: "rectangle.grid.2x2")
            }.disabled(model.busy || model.toolIsBusy).help("Workspaces")
        }
        ToolbarItemGroup(placement: .automatic) {
            if state.analysisJobBusy == true {
                ProgressView().controlSize(.small).accessibilityLabel("Running Analysis")
                toolButton("Stop Analysis", "stop.circle") { model.run("analysis_stop") }
            } else {
                if !isGraph {
                    toolButton("Import Data", "plus") { model.importData() }
                    toolButton("Edit Plot in Graph Editor", "chart.xyaxis.line") {
                        model.pendingTransfer = TransferRequest()
                    }
                    .disabled(model.preview == nil)
                    if state.module == "xrd" {
                        toolButton("Phase Search–Match", "waveform.path.ecg.magnifyingglass") {
                            let values = dataset.map { ["id": $0.id] } ?? [:]
                            model.run("phase_open", values)
                        }
                        .disabled(items.isEmpty)
                        toolButton("Sequential Le Bail", "chart.line.uptrend.xyaxis") {
                            model.run("sequence_open")
                        }
                        .disabled(items.isEmpty)
                        toolButton("Peak Fitting", "waveform.path.ecg.rectangle") {
                            model.run("peak_fit_open")
                        }
                        .disabled(items.isEmpty)
                    }
                }
            }
        }
        if state.analysisJobBusy != true {
            if isGraph {
                toolbarMenu("Add to Graph Document", symbol: "plus", disabled: model.busy) {
                    Button("Create from Template…") { model.showingTemplateGallery = true }
                    Divider()
                    Button("Load Waves…") { model.importData() }
                    Button("Create Graph or Table") { showCreateGraph = true }
                        .disabled(state.waves?.isEmpty != false)
                    Button("Arrange panels…") { model.showPanelEditor = true }.disabled(items.isEmpty)
                    if state.selected?.isEmpty == false && state.layoutPanels?.isEmpty != false {
                        Divider()
                        GraphAdditions(model: model)
                    }
                }
            }
            toolbarMenu("Save and Export", symbol: "square.and.arrow.up", disabled: model.busy) {
                Button("Save Document") { model.save() }
                Button("Save Document As…") { model.save(asNew: true) }
                Divider()
                Button(isGraph ? "Export Graph…" : "Export Analysis Plot…") { showPlotExport = true }
                    .disabled(state.exportOptions == nil)
                Button("Copy PDF") { model.copyFigure("pdf") }.disabled(model.preview == nil)
                Button("Copy PNG") { model.copyFigure("png") }.disabled(model.preview == nil)
                Button("Send to Igor Pro…") { model.run("send_to_igor") }
                    .disabled(model.preview == nil)
            }
        }
        ToolbarItem(placement: .primaryAction) {
            Button("Inspector", systemImage: "sidebar.trailing") { showInspector.toggle() }
                .help("Show or hide the inspector (Control-Command-I)")
        }
    }

    @ToolbarContentBuilder
    private func toolbarMenu<Items: View>(
        _ title: LocalizedStringKey, symbol: String, disabled: Bool = false, @ViewBuilder items: () -> Items
    ) -> some ToolbarContent {
        let item = ToolbarItem(placement: .automatic) {
            ToolbarPullDown(title: title, symbol: symbol, items: items())
                .disabled(disabled)
        }
        // The pull-down tracks and draws its own entire surface.
        if #available(macOS 26.0, *) {
            item.sharedBackgroundVisibility(.hidden)
        } else {
            item
        }
    }

    private func toolButton(_ title: String, _ icon: String, action: @escaping () -> Void) -> some View {
        Button(action: action) { Label(LocalizedStringKey(title), systemImage: icon) }
            .help(Text(LocalizedStringKey(title)))
            .disabled(model.busy)
    }

    private enum NavigatorSelection: Hashable {
        case graph(String)
        case dataset(String)
        case table(String, wave: Bool)
    }

    private var currentNavigatorSelection: NavigatorSelection? {
        if !isGraph { return dataset.map { .dataset($0.id) } }
        if let table = state.table {
            let isWave = tableIsWave ?? (state.waves?.contains { $0.id == table.name } == true)
            return .table(table.name, wave: isWave)
        }
        return state.selected.flatMap { $0.isEmpty ? nil : .graph($0) }
    }

    private var navigatorSelection: Binding<NavigatorSelection?> {
        Binding(get: { currentNavigatorSelection }, set: { selection in
            guard let selection, selection != currentNavigatorSelection, !model.busy else { return }
            switch selection {
            case let .graph(id):
                model.run("select", ["value": id])
            case let .dataset(id):
                dataset = items.first { $0.id == id }
                model.run("dataset", ["id": id])
            case let .table(id, wave):
                model.run("table", ["value": id, "wave": wave]) { success in
                    if success { tableIsWave = wave }
                }
            }
        })
    }

    private var navigator: some View {
        List(selection: navigatorSelection) {
            Section(LocalizedStringKey(isGraph ? "Graphs" : "Datasets")) {
                ForEach(filtered(items)) { item in
                    if isGraph {
                        navigatorLabel(item.name)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(Rectangle())
                            .tag(NavigatorSelection.graph(item.id))
                            .contextMenu {
                                Button("Duplicate Graph", systemImage: "plus.square.on.square") {
                                    model.run("graph_duplicate", ["id": item.id])
                                }.disabled(model.busy)
                                Divider()
                                Button(role: .destructive) {
                                    graphRemoval = item
                                } label: {
                                    Label("Delete Graph…", systemImage: "trash")
                                }.disabled(model.busy)
                            }
                    } else {
                        datasetRow(item)
                            .padding(.leading, item.parent == nil ? 0 : 16)
                            .tag(NavigatorSelection.dataset(item.id))
                            .contextMenu {
                                Button("Name and Tags…") {
                                    editedName = item.name
                                    editedTags = item.tags ?? ""
                                    properties = item
                                }
                                Button("Duplicate") {
                                    model.run("dataset_edit", ["id": item.id, "operation": "duplicate"])
                                }
                                Button("Remove", role: .destructive) { removal = item }
                                Divider()
                                Button("Move Up") { model.run("move_dataset", ["id": item.id, "direction": -1]) }
                                    .disabled(items.first?.id == item.id)
                                Button("Move Down") { model.run("move_dataset", ["id": item.id, "direction": 1]) }
                                    .disabled(items.last?.id == item.id)
                            }
                    }
                }
                if items.isEmpty {
                    Text(isGraph ? "No graphs in this document" : "Import measurements to get started")
                        .foregroundStyle(.secondary)
                }
            }
            if isGraph {
                inventory("Waves", state.waves ?? [], wave: true)
                inventory("Tables", state.tables ?? [], wave: false)
            }
        }
        .listStyle(.sidebar)
        .alert("Name and Tags", isPresented: Binding(get: { properties != nil }, set: { if !$0 { properties = nil } }),
               presenting: properties) { item in
            TextField("Name", text: $editedName, prompt: Text("Series A"))
            TextField("Tags separated by commas", text: $editedTags, prompt: Text("A, B"))
            Button("Save") {
                model.run("dataset_edit", ["id": item.id, "operation": "properties", "name": editedName, "tags": editedTags])
            }.disabled(editedName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            Button("Cancel", role: .cancel) {}
        }
        .confirmationDialog("Delete graph?", isPresented: Binding(
            get: { graphRemoval != nil }, set: { if !$0 { graphRemoval = nil } }), presenting: graphRemoval
        ) { item in
            Button("Delete Graph", role: .destructive) {
                model.run("graph_delete", ["id": item.id])
            }
            Button("Cancel", role: .cancel) {}
        } message: { item in
            Text("Delete “\(item.name)”? The source data will be kept.")
        }
        .confirmationDialog("Remove from this session?", isPresented: Binding(
            get: { removal != nil }, set: { if !$0 { removal = nil } }), presenting: removal
        ) { item in
            Button("Remove", role: .destructive) {
                model.run("dataset_edit", ["id": item.id, "operation": "remove"])
            }
        } message: { item in
            Text(item.name)
        }
        .safeAreaInset(edge: .top, spacing: 0) {
            VStack(spacing: 8) {
                TextField(isGraph ? "Filter experiment" : "Filter datasets", text: $filter, prompt: Text("Search"))
                    .textFieldStyle(.roundedBorder)
                    .overlay(alignment: .trailing) {
                        if !filter.isEmpty {
                            Button("Clear", systemImage: "xmark.circle.fill") { filter = "" }
                                .labelStyle(.iconOnly).buttonStyle(.plain)
                                .foregroundStyle(.secondary).padding(.trailing, 5)
                        }
                    }
                if !isGraph {
                    HStack(spacing: 4) {
                        analysisModules
                        Menu {
                            Button("Show All Datasets") { model.run("visibility_all", ["visible": true]) }
                            Button("Hide All Datasets") { model.run("visibility_all", ["visible": false]) }
                            Menu("Apply Palette") {
                                ForEach(state.palettes ?? [], id: \.self) { name in
                                    Button(name) { model.run("palette", ["name": name]) }
                                }
                            }
                        } label: { Image(systemName: "ellipsis.circle") }
                        .menuStyle(.borderlessButton).fixedSize()
                        .accessibilityLabel("Dataset Actions")
                        .disabled(items.isEmpty)
                    }
                }
            }
            .padding(10)
        }
        .overlay {
            if !filter.isEmpty && filtered(items).isEmpty
                && (!isGraph || (filtered(state.waves ?? []).isEmpty && filtered(state.tables ?? []).isEmpty)) {
                Text("No matches").foregroundStyle(.secondary)
            }
        }
        .disabled(model.busy)
    }

    private var analysisModules: some View {
        Picker("Analysis Module", selection: Binding(get: { state.module ?? "xrd" }, set: {
            model.run("module", ["value": $0])
        })) {
            Text("XRD").tag("xrd")
            Text("MPMS").tag("mpms")
            Text("PPMS").tag("ppms")
        }
        .labelsHidden()
        .pickerStyle(.segmented)
    }

    private func datasetRow(_ item: WorkspaceItem) -> some View {
        HStack(spacing: 8) {
            navigatorLabel(item.name)
            Spacer(minLength: 0)
            Button {
                model.run("visibility", ["id": item.id, "visible": item.visible != true])
            } label: {
                Image(systemName: item.visible == true ? "eye" : "eye.slash")
                    .frame(width: 24, height: 20)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.borderless)
            .help(item.visible == true ? "Hide \(item.name)" : "Show \(item.name)")
            .accessibilityLabel(item.visible == true ? "Hide \(item.name)" : "Show \(item.name)")
        }
    }

    private func filtered(_ values: [WorkspaceItem]) -> [WorkspaceItem] {
        filter.isEmpty ? values : values.filter {
            $0.name.localizedStandardContains(filter) || $0.id.localizedStandardContains(filter) || $0.tags?.localizedStandardContains(filter) == true
        }
    }

    @ViewBuilder
    private func inventory(_ title: String, _ values: [WorkspaceItem], wave: Bool) -> some View {
        let matches = filtered(values)
        if !matches.isEmpty {
            Section(LocalizedStringKey(title)) {
                ForEach(matches) { item in
                    navigatorLabel(item.name, detail: item.detail)
                        .tag(NavigatorSelection.table(item.id, wave: wave))
                }
            }
        }
    }

    private func navigatorLabel(_ name: String, detail: String? = nil) -> some View {
        HStack(spacing: 8) {
            Text(name).lineLimit(1).truncationMode(.middle)
                .layoutPriority(1)
            if let detail, !detail.isEmpty {
                Spacer(minLength: 0)
                Text(detail).font(.caption).foregroundStyle(.secondary).lineLimit(1).fixedSize()
            }
        }
        .help(name)
    }

    private var canvas: some View {
        VStack(spacing: 0) {
            if let title = state.table?.name ?? (isGraph ? state.selected : nil), !title.isEmpty {
                Text(title)
                    .font(.headline).lineLimit(1)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 8)
                    .accessibilityAddTraits(.isHeader)
            }
            if let table = state.table {
                DataTable(page: table, model: model).id("\(table.name):\(table.start):\(table.firstColumn ?? 0)")
            } else {
                plotCanvas
            }
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .overlay(alignment: .top) {
            if showProgress {
                TaskStatus(model: model)
            }
        }
        .task(id: model.busy) {
            showProgress = false
            guard model.busy else { return }
            try? await Task.sleep(for: .milliseconds(300))
            if !Task.isCancelled { showProgress = true }
        }
    }

    private var plotCanvas: some View {
            ZStack(alignment: .bottom) {
                GeometryReader { geometry in
                    if !isGraph, let image = model.preview, let info = state.plotInfo {
                        AnalysisPreview(model: model, image: image, info: info,
                                        setRange: state.canSetRange == true ? { low, high in
                            model.run("analysis_range", ["token": info.token, "bounds": [low, high]])
                        } : nil)
                            .padding(8)
                    } else if let image = model.preview {
                        FigureCanvas(model: model, image: image, space: geometry.size, zoom: $zoom, paper: paper, cvd: cvd) { kind, targetID in
                            showInspector = true
                            model.formatTarget = kind + ":" + targetID
                            if kind == "trace" {
                                model.selectedTrace = state.traces?.first { $0.id == targetID }?.selectionKey ?? ""
                                tab = 0
                            } else if kind == "axis" {
                                focusedAxis = targetID
                                tab = 1
                            } else if kind == "legend" || kind == "annotation" {
                                tab = 2
                            } else {
                                if kind == "plot" { model.formatTarget = "geometry:" + (state.selected ?? "") }
                                tab = 0
                            }
                        }
                    } else {
                        ContentUnavailableView {
                            Label(isGraph ? "Select a Graph" : "No Measurements", systemImage: "chart.xyaxis.line")
                        } description: {
                            Text(isGraph ? "Create a figure from a template, open an experiment, or send an analysis plot to Graph Editor."
                                 : "Import a dataset or open a saved session.")
                        } actions: {
                            if isGraph {
                                HStack(spacing: 10) {
                                    Button("Create from Template…") {
                                        model.showingTemplateGallery = true
                                    }
                                    .buttonStyle(.borderedProminent)
                                    .disabled(model.busy)
                                    Button("Open Document…") {
                                        model.openDocument()
                                    }
                                    .disabled(model.busy)
                                }
                            } else {
                                Button("Import Data…") {
                                    model.importData()
                                }
                                .buttonStyle(.borderedProminent)
                                .disabled(model.busy)
                            }
                        }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                }
                VStack(spacing: 8) {
                    if let toast = model.toast {
                        Label(toast, systemImage: "checkmark.circle.fill")
                            .font(.callout.weight(.medium))
                            .padding(.horizontal, 12)
                            .padding(.vertical, 6)
                            .background(.regularMaterial, in: Capsule())
                            .overlay(Capsule().strokeBorder(.primary.opacity(0.12), lineWidth: 0.5))
                            .shadow(color: .black.opacity(0.12), radius: 8, y: 2)
                            .transition(.opacity.combined(with: .move(edge: .bottom)))
                    }
                    if isGraph && model.preview != nil {
                        zoomBar
                    }
                }
                .padding(.bottom, 16)
                .animation(.easeInOut(duration: 0.2), value: model.toast)
            }
            .background(Color(nsColor: .underPageBackgroundColor))
    }

    private var zoomBar: some View {
        HStack(spacing: 6) {
            ControlGroup {
                Menu {
                    Button("Zoom In") { zoom = min(6, zoom + 0.25) }.keyboardShortcut("=")
                    Divider()
                    Picker("Preview background", selection: $paper) {
                        Text("White paper").tag(0)
                        Text("Checkerboard").tag(1)
                        Text("System").tag(2)
                    }
                    Divider()
                    Picker("Color vision preview", selection: $cvd) {
                        Text("Normal vision").tag(0)
                        Text("Deuteranopia").tag(1)
                        Text("Protanopia").tag(2)
                        Text("Grayscale").tag(3)
                    }
                } label: { Label("Preview background", systemImage: cvd == 0 ? "checkerboard.rectangle" : "eye") }
                Button("Zoom Out", systemImage: "minus") { zoom = max(0.25, zoom - 0.25) }
                    .keyboardShortcut("-")
                    .disabled(zoom <= 0.25)
                    .help("Zoom Out")
                Button { zoom = 1 } label: { Text("\(Int(zoom * 100))%").monospacedDigit() }
                    .keyboardShortcut("0")
                    .accessibilityLabel("Reset zoom")
                    .help("Reset zoom")
                Button("Zoom In", systemImage: "plus") { zoom = min(6, zoom + 0.25) }
                    .keyboardShortcut("+")
                    .disabled(zoom >= 6)
                    .help("Zoom In")
            }
            .labelStyle(.iconOnly)
            .fixedSize()
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 5)
        .background(.regularMaterial, in: Capsule())
        .overlay(Capsule().strokeBorder(.primary.opacity(0.12), lineWidth: 0.5))
        .shadow(color: .black.opacity(0.12), radius: 10, y: 3)
    }

    private func inspector(width: CGFloat) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if let table = state.table {
                    Text("\(table.total) rows · \(table.columnCount) columns")
                        .font(.callout).foregroundStyle(.secondary)
                    if table.columnCount > table.columns.count {
                        let first = table.firstColumn ?? 0
                        HStack {
                            Button("Previous columns", systemImage: "chevron.left") {
                                model.run("table_page", ["start": table.start, "firstColumn": first - 64])
                            }.disabled(first == 0)
                            Text("\(first + 1)–\(first + table.columns.count)")
                            Button("Next columns", systemImage: "chevron.right") {
                                model.run("table_page", ["start": table.start, "firstColumn": first + 64])
                            }.disabled(first + table.columns.count >= table.columnCount)
                        }.labelStyle(.iconOnly)
                    }
                } else if isGraph {
                    graphInspector(width: width)
                } else {
                    analysisInspector
                }
                if let series = state.series, !series.isEmpty {
                    DisclosureGroup("Series") {
                        ForEach(Array(series.enumerated()), id: \.offset) { _, label in
                            Text(label).font(.callout).lineLimit(2)
                        }
                    }
                }
            }
            .frame(width: max(140, width - 42), alignment: .leading)
            .padding(.vertical, 16)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .disabled(model.busy || state.analysisJobBusy == true)
        .id(isGraph ? tab : -1)
    }

    @ViewBuilder private var analysisInspector: some View {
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
        if let dataset {
            Text(dataset.name).font(.headline).lineLimit(2).help(dataset.name)
        }
        if let options = state.options, !options.isEmpty {
            XRDSettings(model: model, options: options, dataset: dataset, count: items.count)
        }
        if let samples = state.provisionalSamples, !samples.isEmpty {
            Text("Provisional molar mass (1 g/mol). Check the sample before interpreting molar values.")
                .font(.callout).foregroundStyle(.orange)
            Text(samples.joined(separator: ", ")).font(.caption).textSelection(.enabled)
            Button("Edit sample information") { sections.insert("Sample") }
        }
        if let selected = state.analysisSelected, let fields = state.styleFields {
            DisclosureGroup("Dataset style") {
                ForEach(fields) { field in
                    AnalysisOptionEditor(option: field) {
                        model.run("analysis_style", ["dataset": selected, "id": field.id, "value": $0])
                    }
                }
                Button("Reset Style") {
                    model.run("analysis_style", ["dataset": selected, "id": "reset"])
                }
            }
        }
        if let feedback = state.analysisFeedback, !feedback.isEmpty {
            Text(feedback).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
        }
        ForEach(state.analysisControls ?? []) { section in
            DisclosureGroup(LocalizedStringKey(section.id), isExpanded: Binding(
                get: { sections.contains(section.id) }, set: { on in
                    if on { sections.insert(section.id) } else { sections.remove(section.id) }
                }
            )) {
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
                    if let rows = section.rows, !rows.isEmpty {
                        FitResultsGrid(rows: rows)
                        Button("Plot with results") {
                            let note = rows.filter { $0.count >= 2 }.map { row in
                                let unit = row.count > 3 ? row[3] : ""
                                return row[0] + " = " + row[1] + " " + unit
                            }.joined(separator: "\n")
                            model.pendingTransfer = TransferRequest(note: note)
                        }.disabled(model.preview == nil)
                    } else {
                        ForEach(Array(section.results.enumerated()), id: \.offset) { _, result in
                            Text(result).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                        }
                    }
                }
                .padding(.top, 8)
            }
        }
        if let dataset {
            VStack(alignment: .leading, spacing: 8) {
                Divider()
                Button("Data and Branches…") {
                    model.run("measurement", ["id": dataset.id, "includeBranches": true]) { success in
                        showMeasurement = success
                    }
                }
                Menu("Analysis Recipes") {
                    Button("Edit and Preview…") { model.openRecipeTab = true; model.run("workbench_open") }
                    Button("Apply Analysis Recipe…") { model.applyRecipe(to: dataset) }
                }
            }
        }
    }

    private var traceBinding: Binding<String> {
        Binding(get: { model.traceName }, set: { name in
            if let trace = state.traces?.first(where: { $0.id == name }) {
                model.selectedTrace = trace.selectionKey
            }
        })
    }

    @ViewBuilder private func graphInspector(width: CGFloat) -> some View {
        Picker("Inspector", selection: $tab) {
            Text("Appearance").tag(0)
            Text("Axes").tag(1)
            Text("Fit & notes").tag(2)
            Text("Finishing").tag(3)
        }.labelsHidden().pickerStyle(.menu).frame(maxWidth: .infinity, alignment: .leading)
        FigureTemplateControls(model: model)
        if tab == 3 {
            if state.selected?.isEmpty == false {
                VStack(alignment: .leading, spacing: 8) {
                    StyleKitControls(model: model)
                    WorkflowRecipeControls(model: model)
                    Button {
                        model.run("auto_polish") { ok in
                            if ok { model.showToast(String(localized: "Figure polished")) }
                        }
                    } label: {
                        Label("Auto-Polish", systemImage: "wand.and.stars")
                    }
                    .disabled(model.busy)
                    .help("Apply publication ticks, typography, box frame and non-overlapping legend")
                }
                if let issues = state.preflightIssues {
                    PreflightSection(issues: issues, model: model)
                }
            }
            if let traces = state.traces, !traces.isEmpty {
                Menu("Color palette") {
                    ForEach(state.figurePalettes ?? []) { item in
                        Button { applyPalette(item) } label: {
                            HStack {
                                Text(verbatim: item.name)
                                if let colors = item.colors, !colors.isEmpty {
                                    PaletteSwatch(colors: colors)
                                }
                            }
                        }
                    }
                    Divider()
                    Button("Custom Palette Editor…") { model.showingPaletteEditor = true }
                    let customItems = (state.figurePalettes ?? []).filter { $0.detail == "custom" }
                    if !customItems.isEmpty {
                        Menu("Delete Custom Palette…") {
                            ForEach(customItems) { item in
                                Button(item.name, role: .destructive) {
                                    model.run("custom_palette_delete", ["name": item.name])
                                }
                            }
                        }
                    }
                }
            }
        } else if tab == 0 {
            if let traces = state.traces, !traces.isEmpty {
                TraceAppearanceEditor(traces: traces, model: model).id(state.selected)
            }
            if let panels = state.layoutPanels, !panels.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Layout Panels").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                    ForEach(panels) { panel in
                        Button {
                            model.run("select", ["value": panel.id])
                        } label: {
                            HStack {
                                Text(panel.name).lineLimit(1)
                                Spacer()
                                if let detail = panel.detail, !detail.isEmpty {
                                    Text(detail).font(.caption).foregroundStyle(.secondary)
                                }
                                Image(systemName: "chevron.right").font(.caption2).foregroundStyle(.tertiary)
                            }
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.vertical, 4)
            }
            if let annotations = state.annotations, !annotations.isEmpty, state.layoutPanels?.isEmpty == false {
                AnnotationListEditor(annotations: annotations, model: model).id(state.selected)
            }
            if let targets = state.formatting, !targets.isEmpty {
                FormattingInspector(model: model, targets: targets).id(state.selected)
            }
        } else if tab == 1 {
            Button("Fit Axes to Data") { model.run("fit_all_axes") }
                .disabled(state.axes?.isEmpty != false)
            ForEach(state.axes ?? []) { axis in
                AxisEditor(
                    axis: axis,
                    initiallyExpanded: focusedAxis == axis.id || (state.axes?.count == 1),
                    inLayout: state.inLayout == true
                ) { values in
                    model.run("axis", values)
                }.id("\(axis.id)-\(focusedAxis == axis.id)-\(state.selected ?? "")")
            }
        } else if state.selected?.isEmpty == false {
            if state.layoutPanels?.isEmpty != false {
                Button("Add Annotation…") { model.addition = .annotation }
                Menu("Legend") {
                    Button("Show Legend") { model.run("graph_command", ["source": "Legend"]) }
                    Button("Hide Legend") { model.run("graph_command", ["source": "Legend/K"]) }
                }
            }
            Button("Analysis and Statistics…") { model.showGraphAnalysis = true }
                .disabled(state.waves?.isEmpty != false)
            if let annotations = state.annotations, !annotations.isEmpty {
                AnnotationListEditor(annotations: annotations, model: model).id(state.selected)
            }
            if let series = state.series, !series.isEmpty {
                QuickFitEditor(series: series, models: state.graphFitModels ?? ["line"], summary: state.graphFitSummary,
                               apply: { model.run("fit", $0) }, trace: traceBinding).id(state.selected)
            }
        } else { Text("Select a graph to inspect its axes.") }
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
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

private struct ToolbarPullDown<Items: View>: View {
    let title: LocalizedStringKey
    let symbol: String
    let items: Items
    @Environment(\.isEnabled) private var enabled
    @State private var hovering = false

    var body: some View {
        Menu {
            items
        } label: {
            Label(title, systemImage: symbol)
                .labelStyle(.iconOnly)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .contentShape(Circle())
        }
        .menuIndicator(.hidden)
        .menuStyle(.borderlessButton)
        .buttonStyle(.plain)
        .frame(width: 30, height: 30)
        .background(
            .primary.opacity(enabled && hovering ? 0.11 : 0),
            in: Circle()
        )
        .contentShape(Circle())
        .onHover { hovering = $0 }
        .help(Text(title))
        .accessibilityLabel(Text(title))
        #if DEBUG
        .background {
            if symbol == "plus", ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_TOOLBAR_HOVER"] == "1" {
                ToolbarHoverProbe().allowsHitTesting(false)
            }
        }
        #endif
    }
}

#if DEBUG
struct ToolbarHoverProbe: NSViewRepresentable {
    @MainActor private(set) static weak var view: NSView?

    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        Self.view = view
        return view
    }

    func updateNSView(_ view: NSView, context: Context) {}
}
#endif

private struct DocumentEditedIndicator: NSViewRepresentable {
    let isEdited: Bool

    final class WindowView: NSView {
        var isEdited = false {
            didSet { if oldValue != isEdited { updateWindow() } }
        }

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            updateWindow()
        }

        private func updateWindow() {
            Task { @MainActor [weak self] in
                guard let self, let window, window.isDocumentEdited != isEdited else { return }
                window.isDocumentEdited = isEdited
            }
        }
    }

    func makeNSView(context: Context) -> WindowView { WindowView() }

    func updateNSView(_ view: WindowView, context: Context) {
        view.isEdited = isEdited
    }
}

private struct OptionalNavigationDocument: ViewModifier {
    let path: String?
    @ViewBuilder
    func body(content: Content) -> some View {
        if let path, !path.isEmpty {
            content.navigationDocument(URL(fileURLWithPath: path))
        } else {
            content
        }
    }
}

private struct StyleKitControls: View {
    @ObservedObject var model: WorkspaceModel
    @State private var saving = false
    @State private var name = ""

    private var kits: [WorkspaceItem] { model.workspace.styleKits ?? [] }
    private var trimmed: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        Menu("Style Kit") {
            Button("Copy Style") { model.copyStyle() }
            Button("Paste Style") { model.pasteStyle() }
                .disabled(model.workspace.hasCopiedStyle != true)
            Divider()
            Button("Save Style Kit…") {
                name = model.workspace.selected ?? ""
                saving = true
            }
            if !kits.isEmpty {
                Divider()
                ForEach(kits) { kit in
                    Button {
                        model.run("style_kit_apply", ["name": kit.id]) { ok in
                            if ok { model.showToast(String(localized: "Style applied")) }
                        }
                    } label: {
                        HStack {
                            Text(verbatim: kit.name)
                            if let colors = kit.colors, !colors.isEmpty {
                                PaletteSwatch(colors: colors)
                            }
                        }
                    }
                }
                Menu("Delete Style Kit…") {
                    ForEach(kits) { kit in
                        Button(kit.name, role: .destructive) {
                            model.run("style_kit_delete", ["name": kit.id])
                        }
                    }
                }
            }
            Divider()
            Button("Export Style Kit (.mdsstyle)…") { model.exportStyleKit() }
            Button("Import Style Kit (.mdsstyle)…") { model.importStyleKit() }
        }
        .disabled(model.busy)
        .alert("Save Style Kit…", isPresented: $saving) {
            TextField("Style Kit Name", text: $name, prompt: Text("Journal Style"))
            Button("Cancel", role: .cancel) {}
            Button("Save") {
                model.run("style_kit_save", ["name": trimmed]) { ok in
                    if ok { model.showToast(String(localized: "Style Kit saved")) }
                }
            }.disabled(trimmed.isEmpty)
        }
    }
}

private struct PreflightSection: View {
    let issues: [PreflightIssue]
    @ObservedObject var model: WorkspaceModel
    @State private var expanded = false

    private var fixable: Bool { issues.contains(where: \.fixable) }

    var body: some View {
        DisclosureGroup(isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: 6) {
                if issues.isEmpty {
                    Label("No preflight issues found.", systemImage: "checkmark.circle.fill")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                } else {
                    ForEach(issues) { issue in
                        HStack(alignment: .top, spacing: 6) {
                            Image(systemName: issue.severity == "warning" ? "exclamationmark.triangle.fill" : "info.circle")
                                .foregroundStyle(issue.severity == "warning" ? .orange : .secondary)
                                .font(.caption)
                            Text(issue.message)
                                .font(.caption)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    if fixable {
                        Button("Auto-Fix") {
                            model.run("preflight_fix") { ok in
                                if ok { model.showToast(String(localized: "Preflight issues fixed")) }
                            }
                        }
                        .controlSize(.small)
                        .disabled(model.busy)
                    }
                }
            }
            .padding(.top, 4)
        } label: {
            HStack(spacing: 6) {
                Text("Figure Preflight")
                Spacer()
                if issues.isEmpty {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
                } else {
                    Text("\(issues.count)")
                        .font(.caption2.monospacedDigit())
                        .padding(.horizontal, 6)
                        .padding(.vertical, 1)
                        .background(Color.orange.opacity(0.18), in: Capsule())
                        .foregroundStyle(.orange)
                }
            }
        }
        .font(.callout)
    }
}

private func formatScientificTypography(_ raw: String) -> String {
    guard !raw.isEmpty, !raw.contains("\\") else { return raw }
    var text = raw
    let pairs: [(String, String)] = [
        (#"\b2-?[Tt][Hh][Ee][Tt][Aa]\b"#, "2θ"),
        (#"\btheta\b"#, "θ"),
        (#"\bmu_?B\b"#, "μ_B"),
        (#"\bchi\b"#, "χ"),
        (#"\bOmega\b"#, "Ω"),
        (#"\bDelta\b"#, "Δ"),
        (#"\balpha\b"#, "α"),
        (#"\bbeta\b"#, "β"),
        (#"\bgamma\b"#, "γ"),
        (#"\blambda\b"#, "λ"),
        (#"\bsigma\b"#, "σ"),
        (#"\brho\b"#, "ρ"),
        (#"\bkappa\b"#, "κ"),
        (#"\+/-"#, "±")
    ]
    for (pattern, replacement) in pairs {
        text = text.replacingOccurrences(of: pattern, with: replacement, options: .regularExpression)
    }
    let superMap: [Character: Character] = [
        "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
        "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
        "+": "⁺", "-": "⁻"
    ]
    if let regex = try? NSRegularExpression(pattern: #"\^([+-]?\d+)"#) {
        let ns = text as NSString
        let matches = regex.matches(in: text, range: NSRange(location: 0, length: ns.length))
        for match in matches.reversed() {
            let digits = ns.substring(with: match.range(at: 1))
            let mapped = String(digits.map { superMap[$0] ?? $0 })
            text = (text as NSString).replacingCharacters(in: match.range, with: mapped)
        }
    }
    text = text.replacingOccurrences(of: #"(^|[\s(,=])-(?=\d)"#, with: "$1−", options: .regularExpression)
    return text
}

private struct WorkflowRecipeControls: View {
    @ObservedObject var model: WorkspaceModel
    @State private var saving = false
    @State private var name = ""
    @State private var includeAutoPolish = true
    @State private var includePreflightFix = true

    private var recipes: [WorkspaceItem] { model.workspace.workflowRecipes ?? [] }
    private var trimmed: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        Menu("Finishing Recipes") {
            Button("Save Current as Recipe…") {
                name = model.workspace.selected ?? ""
                saving = true
            }
            if !recipes.isEmpty {
                Divider()
                ForEach(recipes) { recipe in
                    Button {
                        model.run("workflow_recipe_apply", ["name": recipe.id]) { ok in
                            if ok { model.showToast(String(localized: "Recipe applied")) }
                        }
                    } label: {
                        HStack {
                            Text(verbatim: recipe.name)
                            if let colors = recipe.colors, !colors.isEmpty {
                                PaletteSwatch(colors: colors)
                            }
                        }
                    }
                }
                Menu("Delete Recipe…") {
                    ForEach(recipes) { recipe in
                        Button(recipe.name, role: .destructive) {
                            model.run("workflow_recipe_delete", ["name": recipe.id])
                        }
                    }
                }
            }
        }
        .disabled(model.busy)
        .sheet(isPresented: $saving) {
            VStack(spacing: 0) {
                Form {
                    Section("Save Workflow Recipe") {
                        TextField("Recipe Name", text: $name, prompt: Text("Publication Polish"))
                        Toggle("Include Auto-Polish", isOn: $includeAutoPolish)
                        Toggle("Include Preflight Auto-Fix", isOn: $includePreflightFix)
                    }
                }
                .formStyle(.grouped)
                Divider()
                HStack {
                    Spacer()
                    Button("Cancel", role: .cancel) { saving = false }.keyboardShortcut(.cancelAction)
                    Button("Save") {
                        model.run("workflow_recipe_save", [
                            "name": trimmed,
                            "autoPolish": includeAutoPolish,
                            "preflightFix": includePreflightFix,
                        ]) { ok in
                            if ok {
                                model.showToast(String(localized: "Recipe saved"))
                                saving = false
                            }
                        }
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(trimmed.isEmpty || model.busy)
                }
                .padding(14)
            }
            .frame(width: 380, height: 220)
        }
    }
}

private struct CustomPaletteEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var stops: [Color] = [
        Color(hex: "#000000") ?? .black,
        Color(hex: "#0072b2") ?? .blue,
        Color(hex: "#d55e00") ?? .orange,
        Color(hex: "#009e73") ?? .green,
        Color(hex: "#cc79a7") ?? .pink,
    ]
    @State private var applyNow = true
    @State private var previewDark = false

    private var trimmed: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section("Custom Color Palette") {
                    TextField("Palette Name", text: $name, prompt: Text("Lab High Contrast"))
                    Toggle("Apply to current graph on save", isOn: $applyNow)
                }
                Section("Color Stops") {
                    ForEach(stops.indices, id: \.self) { index in
                        HStack(spacing: 10) {
                            ColorPicker("Color \(index + 1)", selection: Binding(
                                get: { stops[index] },
                                set: { stops[index] = $0 }
                            ), supportsOpacity: false)
                            Text(stops[index].hexString.uppercased())
                                .font(.caption.monospacedDigit())
                                .foregroundStyle(.secondary)
                            Spacer()
                            Button(role: .destructive) {
                                if stops.count > 1 { stops.remove(at: index) }
                            } label: {
                                Image(systemName: "minus.circle")
                            }
                            .buttonStyle(.borderless)
                            .disabled(stops.count <= 1)
                        }
                    }
                    Button("Add Color Stop", systemImage: "plus") {
                        stops.append(Color(hex: "#56b4e9") ?? .cyan)
                    }
                    .disabled(stops.count >= 12)
                }
                Section("Color Vision Preview") {
                    Toggle("Dark background preview", isOn: $previewDark)
                    previewRow(title: "Normal vision", mode: 0)
                    previewRow(title: "Deuteranopia", mode: 1)
                    previewRow(title: "Protanopia", mode: 2)
                    previewRow(title: "Grayscale", mode: 3)
                }
            }
            .formStyle(.grouped)
            Divider()
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Save Palette") {
                    model.run("custom_palette_save", [
                        "name": trimmed,
                        "colors": stops.map(\.hexString),
                        "apply": applyNow,
                    ]) { ok in
                        if ok {
                            model.showToast(String(localized: "Palette saved"))
                            dismiss()
                        }
                    }
                }
                .buttonStyle(.borderedProminent)
                .disabled(trimmed.isEmpty || stops.isEmpty || model.busy)
            }
            .padding(14)
        }
        .frame(width: 470, height: 520)
    }

    @ViewBuilder
    private func previewRow(title: LocalizedStringKey, mode: Int) -> some View {
        LabeledContent(title) {
            HStack(spacing: 4) {
                ForEach(stops.indices, id: \.self) { idx in
                    RoundedRectangle(cornerRadius: 3)
                        .fill(stops[idx].cvdSimulated(mode))
                        .frame(width: 22, height: 14)
                }
            }
            .padding(4)
            .background(previewDark ? Color(white: 0.14) : Color.white, in: RoundedRectangle(cornerRadius: 5))
            .overlay(RoundedRectangle(cornerRadius: 5).strokeBorder(.primary.opacity(0.12), lineWidth: 0.5))
        }
    }
}

private struct AnnotationListEditor: View {
    let annotations: [GraphAnnotationItem]
    @ObservedObject var model: WorkspaceModel
    @State private var expanded = true
    @State private var drafts: [String: String] = [:]

    private var multiGraph: Bool { Set(annotations.map(\.graph)).count > 1 }

    private func draftBinding(_ item: GraphAnnotationItem) -> Binding<String> {
        Binding(
            get: { drafts[item.id] ?? item.text },
            set: { drafts[item.id] = $0 }
        )
    }

    private func displayTitle(_ item: GraphAnnotationItem) -> String {
        let base = item.name == "phase_label" ? String(localized: "Phase label") : item.name
        return multiGraph ? "\(item.graph) · \(base)" : base
    }

    private func commit(_ item: GraphAnnotationItem) {
        let text = drafts[item.id] ?? item.text
        model.run("graph_annotation_edit", ["graph": item.graph, "name": item.name, "text": text]) { ok in
            if ok { model.showToast(String(localized: "Annotation updated")) }
        }
    }

    var body: some View {
        DisclosureGroup("Annotations", isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: 8) {
                ForEach(annotations) { item in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(displayTitle(item))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        HStack(spacing: 6) {
                            TextField("Annotation Text", text: draftBinding(item))
                                .textFieldStyle(.roundedBorder)
                                .onSubmit { commit(item) }
                            Button("Apply") { commit(item) }
                                .controlSize(.small)
                                .disabled((drafts[item.id] ?? item.text) == item.text || model.busy)
                        }
                    }
                }
            }
            .padding(.top, 8)
        }
        .font(.callout)
        .padding(.vertical, 2)
        .onChange(of: annotations) { _, items in
            for item in items {
                drafts[item.id] = item.text
            }
        }
    }
}

private struct AxisEditor: View {
    let axis: GraphAxis
    let inLayout: Bool
    let apply: ([String: Any]) -> Void
    @State private var expanded: Bool
    @State private var label: String
    @State private var minimum: String
    @State private var maximum: String
    @State private var synchronize: Bool

    init(axis: GraphAxis, initiallyExpanded: Bool = false, inLayout: Bool = false, apply: @escaping ([String: Any]) -> Void) {
        self.axis = axis
        self.inLayout = inLayout
        self.apply = apply
        _expanded = State(initialValue: initiallyExpanded)
        _synchronize = State(initialValue: axis.synchronized == true)
        _label = State(initialValue: axis.label)
        _minimum = State(initialValue: axis.limits?.first.map { String($0) } ?? "")
        _maximum = State(initialValue: axis.limits?.last.map { String($0) } ?? "")
    }

    private var formattedPreview: String { formatScientificTypography(label) }

    var body: some View {
        DisclosureGroup(axis.id.capitalized, isExpanded: $expanded) {
            VStack(alignment: .leading, spacing: 7) {
                TextField("Axis label", text: $label, prompt: Text("Temperature (K)"))
                if formattedPreview != label {
                    HStack(spacing: 6) {
                        Text(formattedPreview)
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .lineLimit(1)
                        Spacer()
                        Button("Format Typography") { label = formattedPreview }
                            .controlSize(.mini)
                    }
                }
                HStack {
                    TextField("Minimum", text: $minimum, prompt: Text("0")).monospacedDigit()
                    TextField("Maximum", text: $maximum, prompt: Text("100")).monospacedDigit()
                }
                if inLayout && axis.synchronized != nil {
                    let caption: LocalizedStringKey = axis.id == "bottom" ? "Sync X-axis across layout" : "Sync Y-axis across layout"
                    Toggle(caption, isOn: $synchronize).font(.caption)
                    if let name = axis.primary {
                        Text("Editing panel: \(name)").font(.caption).foregroundStyle(.secondary)
                    }
                }
                Button("Apply") {
                    var values: [String: Any] = ["axis": axis.id, "label": label]
                    if let lo = Double(minimum), let hi = Double(maximum) {
                        values["limits"] = [lo, hi]
                    }
                    if inLayout && axis.synchronized != nil {
                        values[axis.id == "bottom" ? "syncLayoutX" : "syncLayoutY"] = synchronize
                    }
                    apply(values)
                }
                .disabled(!(minimum.isEmpty && maximum.isEmpty)
                          && (Double(minimum)?.isFinite != true || Double(maximum)?.isFinite != true))
            }
            .padding(.top, 8)
        }
        .onChange(of: axis) { _, next in
            minimum = next.limits?.first.map { String($0) } ?? ""
            maximum = next.limits?.last.map { String($0) } ?? ""
            synchronize = next.synchronized == true
            label = next.label
        }
        .font(.callout)
        .padding(.vertical, 2)
    }
}
