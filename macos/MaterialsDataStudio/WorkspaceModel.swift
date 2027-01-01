import AppKit
import SwiftUI
import UniformTypeIdentifiers

@MainActor
final class WorkspaceModel: ObservableObject {
    static let instances = NSHashTable<WorkspaceModel>.weakObjects()
    static var incomingWindows: [UUID: (WorkspaceModel) -> Void] = [:]
    let windowID = UUID()
    weak var window: NSWindow?
    var createWindow: ((UUID) -> Void)?
    @Published var showGraphCommands = false
    @Published var showGraphAnalysis = false
    @Published var showPanelEditor = false
    @Published var pendingTransfer: TransferRequest?
    @Published var selectedTrace = ""
    @Published var formatTarget = ""
    var traceName: String {
        workspace.traces?.first { $0.selectionKey == selectedTrace }?.id ?? workspace.series?.first ?? ""
    }
    @Published var addition: GraphAddition?
    static let recentsChanged = Notification.Name("MDSRecentsChanged")
    @Published var showInspector = true
    @Published var showSidebar = true
    var reopenSequence = false
    var openRecipeTab = false
    @Published var workspace = WorkspaceState()
    @Published var preview: NSImage?
    @Published var phasePreview: NSImage?
    @Published var fitPreview: NSImage?
    @Published var phasePlotInfo: PlotInfo?
    @Published var fitPlotInfo: PlotInfo?
    @Published var workbenchPlotInfo: PlotInfo?
    @Published var workbenchPreview: NSImage?
    @Published var busy = false
    @Published var template: FigureTemplate?
    @Published var showingActions = false
    @Published var showingTemplateGallery = false
    @Published var showingPaletteEditor = false
    @Published var operation = ""
    @Published var cancelFile: URL?
    @Published var stopping = false
    @Published var toast: String?
    private var toastTask: Task<Void, Never>?

    func showToast(_ message: String) {
        toastTask?.cancel()
        toast = message
        toastTask = Task {
            try? await Task.sleep(for: .seconds(2.4))
            if !Task.isCancelled { toast = nil }
        }
    }

    func copyStyle() {
        guard workspace.kind == "graph", workspace.selected?.isEmpty == false else { return }
        run("style_copy") { ok in
            if ok { self.showToast(String(localized: "Style copied")) }
        }
    }

    func pasteStyle() {
        guard workspace.kind == "graph", workspace.selected?.isEmpty == false, workspace.hasCopiedStyle == true else { return }
        run("style_paste") { ok in
            if ok { self.showToast(String(localized: "Style applied")) }
        }
    }

    func exportStyleKit() {
        guard workspace.kind == "graph", workspace.selected?.isEmpty == false else { return }
        if let path = destination(suffix: "mdsstyle") {
            let kitName = (URL(fileURLWithPath: path).deletingPathExtension().lastPathComponent)
            run("style_kit_export", ["path": path, "name": kitName]) { ok in
                if ok { self.showToast(String(localized: "Style Kit exported")) }
            }
        }
    }

    func importStyleKit() {
        guard workspace.kind == "graph" else { return }
        let types = [UTType(filenameExtension: "mdsstyle") ?? .json, .json]
        if let url = choose(types) {
            run("style_kit_import", ["path": url.path]) { ok in
                if ok { self.showToast(String(localized: "Style Kit imported")) }
            }
        }
    }

    func stop() {
        guard let marker = cancelFile else { return }
        do {
            try Data().write(to: marker, options: .atomic)
            pendingImports = []
            stopping = true
        } catch { self.error = error.localizedDescription }
    }

    private let documentTypes = ["mdss", "mdsession", "mdsg", "pxp", "h5xp"]

    func isDocument(_ url: URL) -> Bool {
        documentTypes.contains(url.pathExtension.lowercased())
    }

    func inNewWindow(_ action: @escaping (WorkspaceModel) -> Void) {
        guard let createWindow else { error = String(localized: "Open a workspace first."); return }
        let id = UUID()
        Self.incomingWindows[id] = action
        createWindow(id)
    }

    func acceptDrop(_ urls: [URL]) -> Bool {
        guard !urls.isEmpty, urls.allSatisfy({ $0.isFileURL }), !busy, !importingFiles else { return false }
        let documents = urls.filter { isDocument($0) }
        let measurements = urls.filter { !isDocument($0) }
        if !documents.isEmpty && !measurements.isEmpty {
            let alert = NSAlert()
            alert.messageText = String(localized: "Open documents separately and import the other files here?")
            alert.addButton(withTitle: String(localized: "Continue"))
            alert.addButton(withTitle: String(localized: "Cancel"))
            guard alert.runModal() == .alertFirstButtonReturn else { return false }
        }
        for url in documents {
            let graph = !["mdss", "mdsession"].contains(url.pathExtension.lowercased())
            let path = graph ? workspace.graphPath : workspace.analysisPath
            if path == url.path {
                openWorkspace(graph ? "graph" : "analysis")
            } else if documents.count > 1 || !measurements.isEmpty || (graph ? workspace.hasGraph : workspace.hasAnalysis) {
                inNewWindow { $0.open(url) }
            } else {
                open(url)
            }
        }
        guard !measurements.isEmpty else { return true }
        if workspace.kind != "graph" && measurements.allSatisfy({ xrdExtensions.contains($0.pathExtension.lowercased()) }) {
            for url in measurements { open(url) }
        } else if workspace.kind == "welcome" {
            run(workspace.hasAnalysis ? "resume" : "analysis", ["value": "analysis"]) { ok in
                if ok { _ = self.importFiles(measurements) }
            }
        } else {
            return importFiles(measurements)
        }
        return true
    }

    func copyFigure(_ suffix: String) {
        guard !busy, preview != nil else { return }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString).appendingPathExtension(suffix)
        run("export", ["path": file.path, "options": ["dpi": 600]]) { ok in
            defer { try? FileManager.default.removeItem(at: file) }
            guard ok else { return }
            do {
                let data = try Data(contentsOf: file)
                let board = NSPasteboard.general
                board.clearContents()
                if !board.setData(data, forType: suffix == "pdf" ? .pdf : .png) {
                    self.error = String(localized: "Could not copy figure.")
                } else {
                    self.showToast(suffix == "pdf" ? String(localized: "Copied PDF") : String(localized: "Copied PNG"))
                }
            } catch { self.error = error.localizedDescription }
        }
    }
    @Published var requestedUpdateCheck = false
    @Published var error: String?
    private let engine = WorkspaceEngine()
    private let xrdExtensions = ["xy", "ras", "rasx"]
    private var queuedOpen: [URL] = []
    private var pendingImports: ArraySlice<URL> = []
    private var importFailures: [String] = []
    private(set) var importingFiles = false

    var toolIsOpen: Bool {
        workspace.sequence != nil || workspace.phase != nil || workspace.fit != nil || workspace.cifStructure != nil
            || workspace.workbench != nil || workspace.recovery != nil || workspace.graphImport != nil
    }
    var toolIsBusy: Bool { workspace.sequence?.busy == true || workspace.phase?.busy == true || workspace.fit?.busy == true || workspace.analysisJobBusy == true || workspace.workbench?.busy == true }

    var colorScheme: ColorScheme? {
        switch workspace.appearance {
        case "light": .light
        case "dark": .dark
        default: nil
        }
    }

    var interfaceSize: ControlSize {
        switch workspace.density {
        case "compact": .small
        case "comfortable": .large
        default: .regular
        }
    }

    var name: String {
        if let path = workspace.path {
            return URL(fileURLWithPath: path).lastPathComponent
        }
        return workspace.kind == "graph"
            ? (workspace.title ?? String(localized: "Untitled Graph")) : String(localized: "Untitled Analysis")
    }

    // Poll on the existing serial pipe without disabling controls or replacing
    // the document underneath an edit in progress.
    func pollUpdate() async {
        guard !busy, !toolIsOpen, !toolIsBusy, workspace.update?.inProgress == true else { return }
        do {
            let response = try await engine.send("update_poll", values: [:])
            if workspace.update?.inProgress == true, let update = response.update, workspace.update != update {
                workspace.update = update
            }
        } catch {
            workspace.update?.status = "failed"
            self.error = error.localizedDescription
        }
    }

    func run(_ command: String, _ values: [String: Any] = [:],
             completion: ((Bool) -> Void)? = nil) {
        guard !busy else { return }
        guard workspace.analysisJobBusy != true || ["analysis_poll", "analysis_stop"].contains(command) else { return }
        guard workspace.phase == nil || command.hasPrefix("phase_") else { return }
        guard workspace.sequence == nil || command.hasPrefix("sequence_") else { return }
        guard workspace.fit == nil || command.hasPrefix("peak_fit_") else { return }
        guard workspace.cifStructure == nil || command.hasPrefix("cif_edit_") else { return }
        guard workspace.workbench == nil || command.hasPrefix("workbench_") else { return }
        guard workspace.recovery == nil || command.hasPrefix("recovery_") else { return }
        guard workspace.graphImport == nil || command.hasPrefix("graph_import_") else { return }
        var request = values
        let appearance = NSApp.effectiveAppearance.bestMatch(from: [.darkAqua, .aqua])
        request["systemTheme"] = appearance == .darkAqua ? "dark" : "light"
        switch command {
        case "template_files", "import", "graph_import_open": operation = String(localized: "Reading data…")
        case "graph_template_standard", "graph_template_apply": operation = String(localized: "Building figure…")
        case "cif_edit_apply", "cif_edit_preview": operation = String(localized: "Calculating CIF…")
        case "export": operation = String(localized: "Exporting figure…")
        default: operation = String(localized: "Processing")
        }
        let formats = ["png", "pdf", "svg", "jpg", "jpeg", "tiff"]
        let graphical = command == "export" && formats.contains(((values["path"] as? String ?? "") as NSString).pathExtension.lowercased())
        if graphical || ["template_files", "import", "graph_import_open", "cif_edit_apply", "cif_edit_preview", "template_preview", "graph_analysis", "graph_template_standard", "graph_template_apply"].contains(command) {
            cancelFile = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            request["cancelFile"] = cancelFile?.path
        }
        busy = true
        Task {
            var succeeded = false
            defer {
                if let marker = cancelFile { try? FileManager.default.removeItem(at: marker) }
                cancelFile = nil
                stopping = false
                busy = false
                completion?(succeeded)
                openQueuedDocumentIfReady()
            }
            do {
                var result = try await engine.send(command, values: request)
                if result.previewUnchanged {
                    result.preview = workspace.preview
                    result.plotInfo = workspace.plotInfo
                    result.geometry = workspace.geometry
                } else if result.preview != workspace.preview {
                    preview = result.preview.flatMap { NSImage(data: $0) }
                }
                if let phase = result.phase {
                    if !phase.previewUnchanged {
                        phasePreview = phase.preview.flatMap { NSImage(data: $0) }
                        phasePlotInfo = phase.plotInfo
                    }
                } else {
                    phasePreview = nil
                    phasePlotInfo = nil
                }
                if let fit = result.fit {
                    if !fit.previewUnchanged {
                        fitPreview = fit.preview.flatMap { NSImage(data: $0) }
                        fitPlotInfo = fit.plotInfo
                    }
                } else {
                    fitPreview = nil
                    fitPlotInfo = nil
                }
                if let workbench = result.workbench {
                    if !workbench.previewUnchanged {
                        workbenchPreview = workbench.preview.flatMap { NSImage(data: $0) }
                        workbenchPlotInfo = workbench.plotInfo
                    }
                } else {
                    workbenchPreview = nil
                    workbenchPlotInfo = nil
                }
                if ["open", "save"].contains(command), let path = result.path {
                    NSDocumentController.shared.noteNewRecentDocumentURL(URL(fileURLWithPath: path))
                }
                if workspace.selected != result.selected || workspace.kind != result.kind ||
                    result.traces?.contains(where: { $0.selectionKey == selectedTrace }) != true {
                    selectedTrace = result.traces?.first?.selectionKey ?? ""
                    formatTarget = ""
                }
                workspace = result
                if ["open", "save", "recent_remove", "recent_pin"].contains(command) {
                    NotificationCenter.default.post(name: Self.recentsChanged, object: result.recents, userInfo: ["pins": result.pinnedPaths ?? []])
                }
                succeeded = true
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    // Plot requests share the serial service connection, but never replace
    // the session snapshot or block the stop button during a running fit.
    func pickGraph(_ name: String, u: CGFloat, v: CGFloat) async -> WorkspaceItem? {
        let response = try? await engine.send("graph_pick", values: ["graph": name, "u": u, "v": v])
        return response?.picked
    }

    func cursorReading(token: String, axis: Int, x: Double, y: Double,
                       tolerance: Double, radiation: Bool) async throws -> PlotReading? {
        let result = try await engine.send("plot_cursor", values: [
            "token": token, "axis": axis, "x": x, "y": y, "tolerance": tolerance, "radiation": radiation
        ])
        return result.cursor
    }

    func redraw(token: String, ranges: [[Double]], grid: [Bool], legend: Bool, fitY: Bool = false) async throws -> WorkspaceState {
        try await engine.send("plot_redraw", values: [
            "token": token, "ranges": ranges, "grid": grid, "legend": legend, "fitY": fitY
        ])
    }

    private func choose(_ types: [UTType]) -> URL? {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = types
        panel.canChooseDirectories = false
        return panel.runModal() == .OK ? panel.url : nil
    }

    func openDocument() {
        guard !busy else { return }
        let types = (documentTypes + xrdExtensions).compactMap { UTType(filenameExtension: $0) }
        if let url = choose(types) { open(url) }
    }

    func open(_ url: URL) {
        guard url.isFileURL else { return }
        if busy || importingFiles || toolIsOpen || toolIsBusy || workspace.importPreview != nil {
            queuedOpen.append(url)
            return
        }
        if xrdExtensions.contains(url.pathExtension.lowercased()) {
            run("open", ["path": url.path])
            return
        }
        let kind = ["mdss", "mdsession"].contains(url.pathExtension.lowercased()) ? "analysis" : "graph"
        if (kind == "graph" ? workspace.graphPath : workspace.analysisPath) == url.path {
            openWorkspace(kind)
            return
        }
        confirmReplacement(kind) { ok in
            if ok { self.run("open", ["path": url.path]) }
            else { self.openQueuedDocumentIfReady() }
        }
    }

    func openWorkspace(_ kind: String) {
        let exists = kind == "graph" ? workspace.hasGraph : workspace.hasAnalysis
        run(exists ? "resume" : kind, exists ? ["value": kind] : [:])
    }

    func documentName(_ kind: String, mark: Bool = true) -> String {
        let graph = kind == "graph"
        let path = graph ? workspace.graphPath : workspace.analysisPath
        let title = path.map { URL(fileURLWithPath: $0).lastPathComponent }
            ?? (graph ? String(localized: "Untitled Graph") : String(localized: "Untitled Analysis"))
        let dirty = graph ? workspace.graphDirty : workspace.analysisDirty
        return (mark && dirty == true ? "● " : "") + title
    }

    func replacing(_ kind: String, perform: @escaping () -> Void) {
        confirmReplacement(kind) { if $0 { perform() } }
    }

    func confirmReplacement(_ kind: String? = nil, completion: @escaping (Bool) -> Void) {
        guard !busy, !toolIsBusy else { completion(false); return }
        let pending = ["analysis", "graph"].filter {
            (kind == nil || $0 == kind) && ($0 == "graph" ? workspace.graphDirty : workspace.analysisDirty) == true
        }
        guard !pending.isEmpty else { completion(true); return }
        let alert = NSAlert()
        alert.messageText = String(localized: "Save changes before closing?")
        alert.informativeText = pending.map { documentName($0, mark: false) }.joined(separator: "\n")
        alert.addButton(withTitle: pending.count == 1 ? String(localized: "Save") : String(localized: "Save All"))
        alert.addButton(withTitle: String(localized: "Cancel")).keyEquivalent = "\u{1b}"
        alert.addButton(withTitle: String(localized: "Don’t Save")).hasDestructiveAction = true
        switch alert.runModal() {
        case .alertThirdButtonReturn: completion(true)
        case .alertFirstButtonReturn: savePending(pending[...], completion: completion)
        default: completion(false)
        }
    }

    // Saving a hidden document must not change the selected workspace or dismiss a tool sheet.
    private func savePending(_ kinds: ArraySlice<String>, completion: @escaping (Bool) -> Void) {
        guard let kind = kinds.first else { completion(true); return }
        let suffix = kind == "graph" ? "mdsg" : "mdss"
        let existing = kind == "graph" ? workspace.graphPath : workspace.analysisPath
        let current = existing.flatMap { ($0 as NSString).pathExtension.lowercased() == suffix ? $0 : nil }
        guard let path = current ?? destination(suffix: suffix, suggested: documentName(kind, mark: false)) else {
            completion(false)
            return
        }
        busy = true
        Task {
            do {
                let saved = try await engine.send("save_document", values: ["kind": kind, "path": path])
                workspace.graphPath = saved.graphPath
                workspace.analysisPath = saved.analysisPath
                workspace.graphDirty = saved.graphDirty
                workspace.analysisDirty = saved.analysisDirty
                workspace.hasUnsaved = saved.hasUnsaved
                workspace.dirty = saved.dirty
                workspace.path = saved.path
                workspace.recents = saved.recents
                NSDocumentController.shared.noteNewRecentDocumentURL(URL(fileURLWithPath: path))
                busy = false
                savePending(kinds.dropFirst(), completion: completion)
            } catch {
                busy = false
                self.error = error.localizedDescription
                completion(false)
            }
        }
    }

    private func openQueuedDocumentIfReady() {
        guard !busy, !importingFiles, !toolIsOpen, !toolIsBusy,
              workspace.update?.status != "restarting", workspace.importPreview == nil,
              !queuedOpen.isEmpty else { return }
        open(queuedOpen.removeFirst())
    }

    var canImportFiles: Bool {
        !busy && !importingFiles && !toolIsBusy && !toolIsOpen && workspace.importPreview == nil
            && (workspace.kind == "analysis" || workspace.kind == "graph")
    }

    func importData() {
        guard canImportFiles || workspace.kind == "welcome" else { return }
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.data]
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = true
        if panel.runModal() == .OK { _ = acceptDrop(panel.urls) }
    }

    @discardableResult
    func importFiles(_ urls: [URL]) -> Bool {
        guard canImportFiles, !urls.isEmpty, urls.allSatisfy({ $0.isFileURL }) else { return false }
        pendingImports = urls[...]
        importingFiles = true
        continueImports()
        return true
    }

    // Column mapping and CIF editors resume the queue only after the sheet closes.
    func continueImports() {
        guard importingFiles, !busy, !toolIsOpen, workspace.importPreview == nil else { return }
        guard let url = pendingImports.popFirst() else {
            importingFiles = false
            if !importFailures.isEmpty {
                error = importFailures.joined(separator: "\n")
                importFailures.removeAll()
            }
            openQueuedDocumentIfReady()
            return
        }
        let graph = workspace.kind == "graph"
        run(graph ? "graph_import_open" : "import", ["path": url.path]) { success in
            if !success {
                self.importFailures.append(url.lastPathComponent + " — " + (self.error ?? String(localized: "Import failed")))
                self.error = nil
                // A failed preview may leave a wave mapping active in the worker.
                if graph {
                    self.run("graph_import_cancel") { _ in self.continueImports() }
                    return
                }
            }
            self.continueImports()
        }
    }

    func applyRecipe(to item: WorkspaceItem) {
        if let url = choose([.json]) { run("recipe", ["path": url.path, "id": item.id]) }
    }

    func save(asNew: Bool = false) {
        guard !busy, workspace.kind != "welcome" else { return }
        let suffix = workspace.kind == "graph" ? "mdsg" : "mdss"
        if !asNew, let path = workspace.path, URL(fileURLWithPath: path).pathExtension.lowercased() == suffix {
            run("save", ["path": path])
            return
        }
        if let path = destination(suffix: suffix) { run("save", ["path": path]) }
    }

    func destination(suffix: String, suggested: String? = nil) -> String? {
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        if let kind = UTType(filenameExtension: suffix) { panel.allowedContentTypes = [kind] }
        let stem = ((suggested ?? name) as NSString).deletingPathExtension
        panel.nameFieldStringValue = "\(stem).\(suffix)"
        guard panel.runModal() == .OK, let url = panel.url else { return nil }
        return url.pathExtension.isEmpty ? url.appendingPathExtension(suffix).path : url.path
    }
}
