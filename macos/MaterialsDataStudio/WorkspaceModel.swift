import AppKit
import SwiftUI
import UniformTypeIdentifiers

@MainActor
final class WorkspaceModel: ObservableObject {
    @Published var workspace = WorkspaceState()
    @Published var preview: NSImage?
    @Published var busy = false
    @Published var error: String?
    private let engine = WorkspaceEngine()
    private var queuedOpen: URL?

    var name: String {
        if let path = workspace.path {
            return URL(fileURLWithPath: path).lastPathComponent
        }
        return workspace.kind == "graph" ? (workspace.title ?? "Untitled Graph") : "Untitled Analysis"
    }

    func run(_ command: String, _ values: [String: Any] = [:],
             completion: ((Bool) -> Void)? = nil) {
        guard !busy else { return }
        busy = true
        Task {
            var succeeded = false
            defer {
                busy = false
                completion?(succeeded)
                if let url = queuedOpen {
                    queuedOpen = nil
                    open(url)
                }
            }
            do {
                let result = try await engine.send(command, values: values)
                if result.preview != workspace.preview {
                    preview = result.preview.flatMap { NSImage(data: $0) }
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
        if busy {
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

    func export(format: String) {
        if let path = destination(suffix: format) { run("export", ["path": path]) }
    }

    private func destination(suffix: String) -> String? {
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        if let kind = UTType(filenameExtension: suffix) { panel.allowedContentTypes = [kind] }
        let stem = (name as NSString).deletingPathExtension
        panel.nameFieldStringValue = "\(stem).\(suffix)"
        guard panel.runModal() == .OK, let url = panel.url else { return nil }
        return url.pathExtension.isEmpty ? url.appendingPathExtension(suffix).path : url.path
    }

    func openDesktopTools() {
        do {
            let (executable, arguments) = try WorkspaceEngine.executable()
            let child = Process()
            child.executableURL = executable
            child.arguments = arguments + ["--new-instance"] + (workspace.path.map { [$0] } ?? [])
            try child.run()
        } catch {
            self.error = error.localizedDescription
        }
    }
}
