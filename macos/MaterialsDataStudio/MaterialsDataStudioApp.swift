import AppKit
import CoreGraphics
import Darwin
import SwiftUI

@MainActor
final class ApplicationDelegate: NSObject, NSApplicationDelegate, ObservableObject {
    @Published var active = WorkspaceModel()
    var started = false
    var models: NSHashTable<WorkspaceModel> { WorkspaceModel.instances }

    // Launch Services can deliver documents before SwiftUI creates the first
    // workspace. Never send those events to the placeholder menu model.
    private var pendingFiles: [URL] = []

    func application(_ application: NSApplication, open urls: [URL]) {
        receiveFiles(urls)
    }

    func application(_ sender: NSApplication, openFiles filenames: [String]) {
        receiveFiles(filenames.map { URL(fileURLWithPath: $0) })
        sender.reply(toOpenOrPrint: .success)
    }

    func receiveFiles(_ urls: [URL], in preferred: WorkspaceModel? = nil) {
        pendingFiles.append(contentsOf: urls.filter { $0.isFileURL })
        let available = models.allObjects.filter { $0.createWindow != nil }
        guard let target = preferred ?? available.first(where: { $0 === active }) ?? available.first,
              target.createWindow != nil else { return }
        _ = deliverPendingFiles(to: target)
    }

    func deliverPendingFiles(to target: WorkspaceModel) -> Bool {
        guard !pendingFiles.isEmpty else { return false }
        let files = pendingFiles
        pendingFiles.removeAll()
        target.window?.makeKeyAndOrderFront(nil)
        var openedDocument = false
        for url in files {
            let isDocument = target.isDocument(url)
            if isDocument && openedDocument {
                target.inNewWindow { $0.open(url) }
            } else {
                target.open(url)
            }
            openedDocument = openedDocument || isDocument
        }
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        let documents = models.allObjects
        guard !documents.contains(where: { $0.busy || $0.toolIsBusy }) else { return .terminateCancel }
        let pending = documents.filter { $0.workspace.hasUnsaved }
        guard !pending.isEmpty else { return .terminateNow }
        DispatchQueue.main.async { self.confirmTermination(pending[...]) }
        return .terminateLater
    }

    private func confirmTermination(_ pending: ArraySlice<WorkspaceModel>) {
        guard let model = pending.first else { NSApp.reply(toApplicationShouldTerminate: true); return }
        model.window?.makeKeyAndOrderFront(nil)
        model.confirmReplacement { ok in
            if ok { self.confirmTermination(pending.dropFirst()) }
            else { NSApp.reply(toApplicationShouldTerminate: false) }
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@main
struct MaterialsDataStudioApp: App {
    @NSApplicationDelegateAdaptor(ApplicationDelegate.self) private var delegate

    var body: some Scene {
        WindowGroup("Materials Data Studio", id: "workspace", for: UUID.self) { id in
            WorkspaceHost(delegate: delegate, requestID: id.wrappedValue)
        }
        .handlesExternalEvents(matching: ["*"])
        .defaultSize(width: 1260, height: 800)
        .windowToolbarStyle(.unified)
        .commands { WorkspaceMenus(delegate: delegate) }
        WindowGroup("Tools", id: "utility", for: UtilityKind.self) { kind in
            if let value = kind.wrappedValue {
                UtilityHost(kind: value)
            }
        }
        .windowResizability(.contentSize)
        Settings {
            SettingsHost(delegate: delegate)
        }
    }
}

private struct UtilityHost: View {
    let kind: UtilityKind
    @StateObject private var model = WorkspaceModel()
    var body: some View {
        UtilityEditor(kind: kind, model: model)
            .navigationTitle(kind.title)
    }
}

private struct SettingsHost: View {
    @ObservedObject var delegate: ApplicationDelegate

    var body: some View {
        WorkspacePreferences(model: delegate.active)
            .id(ObjectIdentifier(delegate.active))
            .preferredColorScheme(delegate.active.colorScheme)
    }
}

private struct WorkspaceMenus: Commands {
    @ObservedObject var delegate: ApplicationDelegate

    var body: some Commands {
        ActiveWorkspaceMenus(model: delegate.active)
    }
}

private struct ActiveWorkspaceMenus: Commands {
    @Environment(\.openWindow) private var openWindow
    @ObservedObject var model: WorkspaceModel
    private func openManual(_ name: String) {
        let repository = "https://github.com/pawawa-pururun/MaterialsDataStudio-public"
        if let url = URL(string: repository + "/blob/main/docs/" + name) {
            NSWorkspace.shared.open(url)
        }
    }


    var body: some Commands {
            UpdateCommands(model: model)
            ToolbarCommands()
            CommandGroup(replacing: .sidebar) {
                Button(model.showSidebar ? "Hide Sidebar" : "Show Sidebar") { model.showSidebar.toggle() }
                    .keyboardShortcut("s", modifiers: [.control, .command])
                    .disabled(model.workspace.kind == "welcome")
                Button(model.showInspector ? "Hide Inspector" : "Show Inspector") { model.showInspector.toggle() }
                    .keyboardShortcut("i", modifiers: [.control, .command])
                    .disabled(model.workspace.kind == "welcome")
            }
            CommandGroup(replacing: .newItem) {
                Button("New Window") { openWindow(id: "workspace", value: UUID()) }
                    .keyboardShortcut("n", modifiers: [.command, .option])
                Button("New Analysis") { model.replacing("analysis") { model.run("analysis") } }
                    .keyboardShortcut("n")
                Button("New Graph Document") { model.replacing("graph") { model.run("graph") } }
                    .keyboardShortcut("n", modifiers: [.command, .shift])
                Button("Open…") { model.openDocument() }.keyboardShortcut("o")
                Divider()
                Menu("Open Recent") {
                    ForEach(model.workspace.recents, id: \.self) { path in
                        Button(URL(fileURLWithPath: path).lastPathComponent) { model.open(URL(fileURLWithPath: path)) }
                            .help(path)
                    }
                }
                Button("Command Palette…") { model.showingActions = true }.keyboardShortcut("k")
                    .disabled(model.busy || model.toolIsOpen)
                Button("Copy PDF") { model.copyFigure("pdf") }
                    .keyboardShortcut("c", modifiers: [.command, .shift])
                    .disabled(model.busy || model.preview == nil)
                Button("Copy PNG") { model.copyFigure("png") }
                    .keyboardShortcut("c", modifiers: [.command, .option, .shift])
                    .disabled(model.busy || model.preview == nil)
                Button("Save") { model.save() }.keyboardShortcut("s")
                    .disabled(model.workspace.kind == "welcome" || model.busy)
                Button("Save As…") { model.save(asNew: true) }
                    .keyboardShortcut("s", modifiers: [.command, .shift])
                    .disabled(model.workspace.kind == "welcome" || model.busy)
                Button("Workspaces") { model.run("welcome") }
                    .disabled(model.workspace.kind == "welcome" || model.busy || model.toolIsBusy || model.toolIsOpen)
            }
            CommandMenu("Workspaces") {
                WorkspaceSwitches(model: model)
                Divider()
                Button("Import Data") { model.importData() }
                Button("Recovery Center…") { model.run("recovery_list") }
                Divider()
                ForEach(UtilityKind.allCases) { kind in
                    Button(kind.title) { openWindow(id: "utility", value: kind) }
                }
            }
            CommandMenu("Analysis") {
                if model.workspace.kind == "graph" {
                    Button("Analysis and Statistics…") { model.showGraphAnalysis = true }
                        .disabled(model.workspace.waves?.isEmpty != false)
                    Button("Graph Commands…") { model.showGraphCommands = true }
                        .keyboardShortcut("k", modifiers: [.command, .shift])
                    Button("Arrange panels…") { model.showPanelEditor = true }
                        .disabled(model.workspace.items?.isEmpty != false)
                } else {
                    Button("Analysis Workbench…") { model.run("workbench_open") }
                        .keyboardShortcut("a", modifiers: [.command, .shift])
                        .disabled(model.workspace.kind != "analysis")
                    Button("Send to Graph Editor") { model.pendingTransfer = TransferRequest() }
                        .disabled(model.workspace.series?.isEmpty != false)
                }
            }
            CommandGroup(replacing: .undoRedo) {
                Button(String(localized: "Undo") + (model.workspace.undoName.map { " " + NSLocalizedString($0, comment: "") } ?? "")) { model.run("undo") }.keyboardShortcut("z")
                    .disabled(model.workspace.canUndo != true || model.busy)
                Button(String(localized: "Redo") + (model.workspace.redoName.map { " " + NSLocalizedString($0, comment: "") } ?? "")) { model.run("redo") }
                    .keyboardShortcut("z", modifiers: [.command, .shift])
                    .disabled(model.workspace.canRedo != true || model.busy)
                Divider()
                Button("Copy Style") { model.copyStyle() }
                    .keyboardShortcut("c", modifiers: [.command, .option])
                    .disabled(model.busy || model.workspace.kind != "graph" || model.workspace.selected?.isEmpty != false)
                Button("Paste Style") { model.pasteStyle() }
                    .keyboardShortcut("v", modifiers: [.command, .option])
                    .disabled(model.busy || model.workspace.kind != "graph" || model.workspace.selected?.isEmpty != false || model.workspace.hasCopiedStyle != true)
                Button("Auto-Polish Figure") {
                    model.run("auto_polish") { ok in
                        if ok { model.showToast(String(localized: "Figure polished")) }
                    }
                }
                .disabled(model.busy || model.workspace.kind != "graph" || model.workspace.selected?.isEmpty != false)
            }
            CommandGroup(replacing: .help) {
                Button("User Manual (English)") { openManual("user_manual_en.md") }
                Button("User Manual (Japanese)") { openManual("user_manual.md") }
                Divider()
                Button("Graph Editor Manual (English)") { openManual("graph_viewer_manual_en.md") }
                Button("Graph Editor Manual (Japanese)") { openManual("graph_viewer_manual.md") }
            }
    }
}

private struct WorkspaceHost: View {
    let delegate: ApplicationDelegate
    let requestID: UUID?
    @Environment(\.openWindow) private var openWindow
    @StateObject private var model = WorkspaceModel()
    @State private var started = false
    @Environment(\.controlActiveState) private var activity

    #if DEBUG
    private func recordFinderOpen() {
        guard let directory = ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_FINDER"],
              let path = model.workspace.path, model.preview != nil else { return }
        let kind = model.workspace.kind
        guard kind == "analysis" || kind == "graph" else { return }
        let marker = URL(fileURLWithPath: directory).appendingPathComponent(kind + ".opened")
        do {
            try "\(getpid())\n\(path)".write(to: marker, atomically: true, encoding: .utf8)
        } catch {
            failTestCapture(error.localizedDescription)
        }
        if kind == "analysis" { exit(EXIT_SUCCESS) }
    }

    private func verifyReplies(_ path: String) -> Never {
        var command = ""
        var count = 0
        do {
            let input = try Data(contentsOf: URL(fileURLWithPath: path), options: .mappedIfSafe)
            for line in input.split(separator: 10) {
                try autoreleasepool {
                    let data = Data(line)
                    let envelope = try JSONSerialization.jsonObject(with: data) as? [String: Any]
                    command = envelope?["command"] as? String ?? ""
                    _ = try JSONDecoder().decode(EngineResponse.self, from: data)
                }
                count += 1
            }
        } catch {
            failTestCapture("Reply #\(count + 1) (\(command)): \(error)")
        }
        let saved = FigureInputPreset.Field(file: 1, heading: "signal", unit: "", rows: "", legend: "", fileKey: nil)
        let keyed = FigureInputPreset.Field(file: 0, heading: "signal", unit: "", rows: "", legend: "", fileKey: "b")
        let first = WorkspaceItem(id: "@file:0:1", name: "A", heading: "signal")
        let moved = WorkspaceItem(id: "@file:1:3", name: "B", heading: "signal", fileKey: "b")
        let duplicate = WorkspaceItem(id: "@file:1:4", name: "C", heading: "signal")
        guard keyed.match(in: [first, moved]) == moved.id,
              saved.match(in: [first, moved]) == moved.id,
              saved.match(in: [first]) == nil,
              saved.match(in: [moved, duplicate]) == nil else {
            failTestCapture("Invalid saved column assignment")
        }
        if count == 0 { failTestCapture("No worker replies captured.") }
        print("Decoded \(count) workspace responses")
        exit(EXIT_SUCCESS)
    }

    private func captureTestWindow(success: Bool) {
        let options = ProcessInfo.processInfo.environment
        guard let output = options["MDS_SWIFTUI_TEST_CAPTURE"] else { return }
        let expectsWelcome = options["MDS_SWIFTUI_TEST_WELCOME"] == "1"
        let ready = expectsWelcome ? model.workspace.kind == "welcome"
            : model.workspace.kind != "welcome" && model.preview != nil
        guard success, ready else {
            failTestCapture(model.error ?? "The workspace did not render a scientific preview.")
        }
        Task { @MainActor in
            NSApp.activate()
            try? await Task.sleep(for: .milliseconds(650))
            let tool = options["MDS_SWIFTUI_TEST_TOOL"]
            let expectsSettings = tool == "preferences"
            let expectsSheet = tool?.isEmpty == false && !expectsSettings
            var sheet = NSApp.windows.compactMap(\.attachedSheet).first(where: \.isVisible)
            for _ in 0..<8 where expectsSheet && sheet == nil {
                try? await Task.sleep(for: .milliseconds(250))
                sheet = NSApp.windows.compactMap(\.attachedSheet).first(where: \.isVisible)
            }
            let active = NSApp.keyWindow ?? NSApp.windows.first(where: { $0.isVisible && $0.canBecomeKey })
            guard let window = expectsSheet ? sheet : active,
                  let content = window.contentView else {
                failTestCapture("The SwiftUI workspace window is unavailable.")
            }
            if options["MDS_SWIFTUI_TEST_NARROW"] == "1" {
                window.setContentSize(NSSize(width: 820, height: 560))
                try? await Task.sleep(for: .milliseconds(300))
                guard abs(window.contentLayoutRect.width - 820) < 2 else {
                    failTestCapture("The workspace did not fit its supported minimum width.")
                }
            }
            let view = content.superview ?? content
            if options["MDS_SWIFTUI_TEST_TOOLBAR_HOVER"] == "1" {
                await moveTestPointerToGraphMenu(in: window, captureView: view, output: output)
            }
            writeTestCapture(of: view, to: output)
            exit(EXIT_SUCCESS)
        }
    }

    private func writeTestCapture(of view: NSView, to output: String) {
        view.displayIfNeeded()
        guard let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) else {
            failTestCapture("AppKit could not capture the workspace window.")
        }
        view.cacheDisplay(in: view.bounds, to: bitmap)
        guard let data = bitmap.representation(using: .png, properties: [:]) else {
            failTestCapture("AppKit could not encode the workspace capture.")
        }
        do {
            try data.write(to: URL(fileURLWithPath: output), options: .atomic)
        } catch {
            failTestCapture(error.localizedDescription)
        }
    }

    @MainActor
    private func moveTestPointerToGraphMenu(in window: NSWindow, captureView: NSView, output: String) async {
        window.makeKeyAndOrderFront(nil)
        try? await Task.sleep(for: .milliseconds(200))
        guard let button = ToolbarHoverProbe.view, button.window === window, button.bounds.width > 1,
              let screenTop = NSScreen.screens.first?.frame.maxY else {
            failTestCapture("Could not locate the Add to Graph Document toolbar control.")
        }
        window.acceptsMouseMovedEvents = true
        func move(to location: NSPoint) -> NSPoint {
            let location = window.convertPoint(toScreen: location)
            let point = CGPoint(x: location.x, y: screenTop - location.y)
            guard CGWarpMouseCursorPosition(point) == .success else {
                failTestCapture("Could not move the pointer during the toolbar hover check.")
            }
            // A warp alone does not deliver tracking events. Send the movement
            // through the window server so AppKit updates the native controls.
            CGEvent(mouseEventSource: nil, mouseType: .mouseMoved, mouseCursorPosition: point, mouseButton: .left)?
                .post(tap: .cghidEventTap)
            return location
        }
        _ = move(to: captureView.convert(NSPoint(x: captureView.bounds.midX, y: captureView.bounds.midY), to: nil))
        try? await Task.sleep(for: .milliseconds(300))
        let idle = URL(fileURLWithPath: output).deletingPathExtension().path + "-idle.png"
        writeTestCapture(of: captureView, to: idle)
        // Use the trailing part of the control, away from the plus icon.
        let point = NSPoint(x: button.bounds.minX + button.bounds.width * 0.72, y: button.bounds.midY)
        let target = move(to: button.convert(point, to: nil))
        try? await Task.sleep(for: .milliseconds(450))
        let actual = NSEvent.mouseLocation
        guard hypot(actual.x - target.x, actual.y - target.y) < 2 else {
            failTestCapture("The pointer did not reach the trailing part of the graph menu control.")
        }
    }

    private func failTestCapture(_ reason: String) -> Never {
        FileHandle.standardError.write(Data((reason + "\n").utf8))
        exit(EXIT_FAILURE)
    }

    private func openTestDocument(_ path: String) {
        model.run("open", ["path": path]) { success in
            let tool = ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_TOOL"]
            if success, let paths = ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_IMPORTS"] {
                let urls = paths.components(separatedBy: "\n").map { URL(fileURLWithPath: $0) }
                let graph = model.workspace.kind == "graph"
                @MainActor func count() -> Int {
                    (graph ? model.workspace.waves : model.workspace.items)?.count ?? 0
                }
                let expected = count() + urls.count
                guard model.importFiles(urls) else { failTestCapture("Batch import was rejected.") }
                Task { @MainActor in
                    for _ in 0..<600 {
                        if !model.importingFiles { break }
                        try? await Task.sleep(for: .milliseconds(100))
                    }
                    captureTestWindow(success: !model.importingFiles && model.error == nil && count() == expected)
                }
                return
            }
            if success && tool == "preferences" { return }
            if success, let tool {
                switch tool {
                case "gallery": model.showingTemplateGallery = true
                case "panels": model.showPanelEditor = true
                case "analysis": model.showGraphAnalysis = true
                case "transfer": model.pendingTransfer = TransferRequest()
                case "recipe":
                    model.openRecipeTab = true
                    model.run("workbench_open", completion: captureTestWindow)
                    return
                default: break
                }
                if ["gallery", "panels", "analysis", "transfer"].contains(tool) {
                    captureTestWindow(success: true)
                    return
                }
            }
            if success && tool == "template" {
                model.template = model.workspace.standardTemplates?.first { $0.id == "xrd_parent" }
                captureTestWindow(success: model.template != nil)
                return
            }
            if success, let tool, !tool.isEmpty {
                let path = ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_WAVES"]
                model.run(tool, tool == "graph_import_open" ? ["path": path ?? ""] : [:]) { opened in
                    let ready = model.phasePreview != nil || model.fitPreview != nil
                        || model.workspace.workbench != nil || model.workspace.recovery != nil
                        || model.workspace.graphImport != nil || model.workspace.sequence != nil
                    captureTestWindow(success: opened && ready)
                }
            } else {
                captureTestWindow(success: success)
            }
        }
    }
    #endif

    @MainActor
    private func autosaveWhileDirty() async {
        while !Task.isCancelled && model.workspace.hasUnsaved {
            try? await Task.sleep(for: .seconds(60))
            if !Task.isCancelled && !model.toolIsOpen && !model.toolIsBusy {
                model.run("autosave")
            }
        }
    }

    @MainActor
    private func pollUpdate() async {
        while !Task.isCancelled && model.workspace.update?.inProgress == true {
            try? await Task.sleep(for: .milliseconds(450))
            if !Task.isCancelled { await model.pollUpdate() }
        }
    }


    var body: some View {
            WorkspaceView(model: model, showInspector: $model.showInspector, showSidebar: $model.showSidebar)
                .frame(minWidth: 820, minHeight: 520)
                .controlSize(model.interfaceSize)
                .tint(Color(red: 37 / 255.0, green: 99 / 255.0, blue: 235 / 255.0))
                .preferredColorScheme(model.colorScheme)
                .handlesExternalEvents(preferring: ["*"], allowing: ["*"])
                .onOpenURL { delegate.receiveFiles([$0], in: model) }
                .task(id: model.workspace.update?.inProgress) { await pollUpdate() }
                .task(id: model.workspace.hasUnsaved) { await autosaveWhileDirty() }
                .task {
                    guard !started else { return }
                    started = true
                    model.createWindow = { openWindow(id: "workspace", value: $0) }
                    if let requestID, let action = WorkspaceModel.incomingWindows.removeValue(forKey: requestID) {
                        action(model)
                        return
                    }
                    let first = !delegate.started
                    delegate.started = true
                    // A requested file takes precedence over welcome/restore.
                    if delegate.deliverPendingFiles(to: model) { return }
                    if !first {
                        model.run("welcome")
                        return
                    }
                    #if DEBUG
                    if let path = ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_DECODE"] {
                        verifyReplies(path)
                    }
                    if ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_DARK"] == "1" {
                        NSApp.appearance = NSAppearance(named: .darkAqua)
                    }
                    if let path = ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_DOCUMENT"] {
                        openTestDocument(path)
                    } else if ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_WELCOME"] == "1" {
                        model.run("welcome", completion: captureTestWindow)
                    } else {
                        model.run("startup")
                    }
                    #else
                    model.run("startup")
                    #endif
                }
            .onAppear {
                delegate.models.add(model)
                delegate.active = model
            }
            .onChange(of: activity) { _, value in
                if value != .inactive { delegate.active = model }
            }
            .onDisappear { delegate.models.remove(model) }
            .background(WindowCloseGuard(model: model))
            #if DEBUG
            .onChange(of: model.workspace.path) { _, _ in recordFinderOpen() }
            .onChange(of: model.workspace.preferences != nil) { _, ready in
                let env = ProcessInfo.processInfo.environment
                if ready && env["MDS_SWIFTUI_TEST_TOOL"] == "preferences" && env["MDS_SWIFTUI_TEST_UPDATE"] != "1" {
                    captureTestWindow(success: true)
                }
            }
            .onChange(of: model.workspace.update?.status) { _, status in
                if ProcessInfo.processInfo.environment["MDS_SWIFTUI_TEST_UPDATE"] == "1", status == "unsupported" {
                    captureTestWindow(success: true)
                }
            }
            #endif
    }
}

// Keep SwiftUI's window delegate for normal window management and state restoration.
private struct WindowCloseGuard: NSViewRepresentable {
    let model: WorkspaceModel
    final class GuardView: NSView, NSWindowDelegate {
        weak var model: WorkspaceModel?
        weak var previous: NSWindowDelegate?
        private var confirmed = false
        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            guard let window, window.delegate !== self else { return }
            model?.window = window
            previous = window.delegate
            window.delegate = self
        }
        override func responds(to selector: Selector!) -> Bool {
            super.responds(to: selector) || previous?.responds(to: selector) == true
        }
        override func forwardingTarget(for selector: Selector!) -> Any? {
            if previous?.responds(to: selector) == true { return previous }
            return super.forwardingTarget(for: selector)
        }
        func windowShouldClose(_ sender: NSWindow) -> Bool {
            if let model {
                if model.busy || model.toolIsBusy { return false }
                if !confirmed && model.workspace.hasUnsaved {
                    model.confirmReplacement { [weak self, weak sender] ok in
                        guard ok, let self, let sender else { return }
                        DispatchQueue.main.async {
                            self.confirmed = true
                            sender.performClose(nil)
                            self.confirmed = false
                        }
                    }
                    return false
                }
            }
            return previous?.windowShouldClose?(sender) ?? true
        }
    }
    func makeNSView(context: Context) -> GuardView {
        let view = GuardView()
        view.model = model
        return view
    }
    func updateNSView(_ view: GuardView, context: Context) {}
    static func dismantleNSView(_ view: GuardView, coordinator: ()) {
        if view.window?.delegate === view { view.window?.delegate = view.previous }
    }
}

private struct UpdateCommands: Commands {
    @Environment(\.openSettings) private var openSettings
    @ObservedObject var model: WorkspaceModel

    var body: some Commands {
        CommandGroup(after: .appSettings) {
            Button("Check for Updates…") {
                model.requestedUpdateCheck = true
                openSettings()
            }
            .disabled(model.busy || model.toolIsOpen || model.toolIsBusy)
        }
    }
}
