import AppKit
import SwiftUI

struct UpdateState: Decodable, Equatable {
    var status: String
    let current: String
    let version: String?
    let size: Int64?
    let progress: Int
    let repositories: [String]
    let repository: String?
    let versions: [String]
    let manual: Bool

    var inProgress: Bool { status == "checking" || status == "downloading" }
}

struct UpdateSection: View {
    @ObservedObject var model: WorkspaceModel
    @State private var confirmInstall = false

    var body: some View {
        if let update = model.workspace.update {
            Section("Software Update") {
                LabeledContent("Installed Version") {
                    Text(update.current).monospacedDigit().textSelection(.enabled)
                }
                Picker("Update Source", selection: Binding(get: { update.repository ?? "" }, set: { source in
                    if !source.isEmpty { model.run("update_check", ["repository": source]) }
                })) {
                    if update.repository == nil { Text("Installed app default").tag("") }
                    ForEach(update.repositories, id: \.self) { source in
                        Text(String(source.prefix { $0 != "/" })).tag(source)
                    }
                }
                .disabled(update.inProgress || update.status == "restarting")
                if let source = update.repository, !update.versions.isEmpty,
                   update.versions.count > 1 || update.version == nil {
                    Picker("Target Version", selection: Binding(get: { update.version ?? "" }, set: { version in
                        if !version.isEmpty {
                            model.run("update_select", ["repository": source, "version": version])
                        }
                    })) {
                        if update.version == nil { Text("Choose a version…").tag("") }
                        ForEach(update.versions, id: \.self) { Text($0).tag($0) }
                    }
                    .disabled(update.inProgress || update.status == "restarting")
                    Text("Older releases may not open newer documents. Keep a backup before switching versions.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if let version = update.version, let size = update.size, update.status != "failed" {
                    LabeledContent("Available Version") {
                        Text("\(version) · \(ByteCountFormatter.string(fromByteCount: size, countStyle: .file))")
                            .monospacedDigit()
                    }
                }
                switch update.status {
                case "checking":
                    ProgressView("Checking for updates…").controlSize(.small)
                case "downloading":
                    ProgressView("Downloading and verifying…", value: Double(update.progress), total: 100)
                case "available":
                    if update.manual {
                        Text("This release requires manual installation. Save the verified DMG, then open it in Finder.")
                        Button("Save DMG…") {
                            let panel = NSOpenPanel()
                            panel.canChooseFiles = false
                            panel.canChooseDirectories = true
                            if panel.runModal() == .OK, let url = panel.url {
                                model.run("update_download", ["confirmed": true, "destination": url.path])
                            }
                        }
                    } else {
                        Button("Download Update") { model.run("update_download", ["confirmed": true]) }
                    }
                case "ready":
                    if model.workspace.hasUnsaved {
                        Text("Save all open documents before restarting.").foregroundStyle(.secondary)
                    }
                    Button("Install and Restart…") { confirmInstall = true }
                        .disabled(model.workspace.hasUnsaved)
                        .confirmationDialog("Install the update and restart Materials Data Studio?",
                                            isPresented: $confirmInstall) {
                            Button("Install and Restart") {
                                model.run("update_install", ["confirmed": true]) { success in
                                    if success && model.workspace.update?.status == "restarting" {
                                        NSApp.terminate(nil)
                                    }
                                }
                            }
                            Button("Cancel", role: .cancel) {}
                        }
                case "restarting":
                    ProgressView("Restarting…")
                default:
                    if update.status == "saved" {
                        Text("Verified DMG saved.")
                    } else if update.status == "current" {
                        Text("No newer compatible version is available.").foregroundStyle(.secondary)
                    } else if update.status == "unsupported" {
                        Text("Move the app to a writable Applications folder and open it there to update.")
                            .foregroundStyle(.secondary)
                    } else if update.status == "failed" {
                        Text("Couldn’t check or verify the update. Check your connection and try again.")
                    }
                    Button("Check for Updates…") {
                        model.run("update_check", update.repository.map { ["repository": $0] } ?? [:])
                    }
                }
            }
        }
    }
}
