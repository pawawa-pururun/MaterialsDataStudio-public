import AppKit
import SwiftUI

struct UpdateState: Decodable, Equatable {
    var status: String
    let current: String
    let version: String?
    let size: Int64?
    let progress: Int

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
                    Button("Download Update") { model.run("update_download", ["confirmed": true]) }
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
                    if update.status == "current" {
                        Text("No newer compatible version is available.").foregroundStyle(.secondary)
                    } else if update.status == "unsupported" {
                        Text("Move the app to a writable Applications folder and open it there to update.")
                            .foregroundStyle(.secondary)
                    } else if update.status == "failed" {
                        Text("Couldn’t check or verify the update. Check your connection and try again.")
                    }
                    Button("Check for Updates…") { model.run("update_check") }
                }
            }
        }
    }
}
