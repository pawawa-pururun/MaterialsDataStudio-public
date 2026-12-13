import AppKit
import SwiftUI
import UniformTypeIdentifiers

@MainActor
final class WorkspaceModel: ObservableObject {
    var reopenSequence = false
    @Published var workspace = WorkspaceState()
    @Published var preview: NSImage?
    @Published var phasePreview: NSImage?
    @Published var fitPreview: NSImage?
    @Published var workbenchPreview: NSImage?
    @Published var busy = false
    @Published var requestedUpdateCheck = false
    @Published var error: String?
    private let engine = WorkspaceEngine()
    private var queuedOpen: URL?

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
        busy = true
        Task {
            var succeeded = false
            defer {
                busy = false
                completion?(succeeded)
                if workspace.update?.status != "restarting" && !toolIsOpen && !toolIsBusy, let url = queuedOpen {
                    queuedOpen = nil
                    open(url)
                }
            }
            do {
                var result = try await engine.send(command, values: request)
                if result.previewUnchanged {
                    result.preview = workspace.preview
                } else if result.preview != workspace.preview {
                    preview = result.preview.flatMap { NSImage(data: $0) }
                }
                if let phase = result.phase {
                    if !phase.previewUnchanged { phasePreview = phase.preview.flatMap { NSImage(data: $0) } }
                } else {
                    phasePreview = nil
                }
                if let fit = result.fit {
                    if !fit.previewUnchanged { fitPreview = fit.preview.flatMap { NSImage(data: $0) } }
                } else {
                    fitPreview = nil
                }
                if let workbench = result.workbench {
                    if !workbench.previewUnchanged { workbenchPreview = workbench.preview.flatMap { NSImage(data: $0) } }
                } else {
                    workbenchPreview = nil
                }
                workspace = result
                succeeded = true
            } catch {
                self.error = error.localizedDescription
            }
        }
    }

    private func choose(_ types: [UTType]) -> URL? {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = types
        panel.canChooseDirectories = false
        return panel.runModal() == .OK ? panel.url : nil
    }

    func openDocument() {
        guard !busy else { return }
        let types = ["mdss", "mdsession", "mdsg", "pxp", "h5xp"].compactMap { UTType(filenameExtension: $0) }
        if let url = choose(types) { open(url) }
    }

    func open(_ url: URL) {
        guard url.isFileURL else { return }
        if busy || toolIsOpen || toolIsBusy {
            queuedOpen = url
            return
        }
        if mayReplace() { run("open", ["path": url.path]) }
    }

    func openWorkspace(_ kind: String) {
        let exists = kind == "graph" ? workspace.hasGraph : workspace.hasAnalysis
        run(exists ? "resume" : kind, exists ? ["value": kind] : [:])
    }

    func mayReplace() -> Bool {
        guard workspace.hasUnsaved else { return true }
        let alert = NSAlert()
        alert.messageText = NSLocalizedString("Discard unsaved changes?", comment: "Unsaved document confirmation")
        alert.informativeText = NSLocalizedString("Save the working documents before opening a replacement or closing the window.", comment: "Unsaved document confirmation")
        alert.addButton(withTitle: NSLocalizedString("Keep Working", comment: "Unsaved document confirmation"))
        alert.addButton(withTitle: NSLocalizedString("Continue", comment: "Unsaved document confirmation"))
        return alert.runModal() == .alertSecondButtonReturn
    }

    func importData() {
        if let url = choose([.data]) { run("import", ["path": url.path]) }
    }

    func importGraphData() {
        if let url = choose([.data]) { run("graph_import_open", ["path": url.path]) }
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

    func destination(suffix: String) -> String? {
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        if let kind = UTType(filenameExtension: suffix) { panel.allowedContentTypes = [kind] }
        let stem = (name as NSString).deletingPathExtension
        panel.nameFieldStringValue = "\(stem).\(suffix)"
        guard panel.runModal() == .OK, let url = panel.url else { return nil }
        return url.pathExtension.isEmpty ? url.appendingPathExtension(suffix).path : url.path
    }
}
