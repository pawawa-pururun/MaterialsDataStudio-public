import AppKit
import SwiftUI

struct RecoveryEditor: View {
    @ObservedObject var model: WorkspaceModel
    @State private var selected: String?
    @State private var deleting: RecoveryEntry?

    var body: some View {
        if let entries = model.workspace.recovery {
            VStack(alignment: .leading, spacing: 0) {
                HStack {
                    Label("Recovery Center", systemImage: "clock.arrow.circlepath").font(.headline)
                    Spacer()
                    if model.busy { ProgressView().controlSize(.small) }
                    Button("Done") { model.run("recovery_close") }.disabled(model.busy)
                }
                .padding(14).background(.bar)
                Divider()
                if entries.isEmpty {
                    ContentUnavailableView("No Recovery Copies", systemImage: "clock.arrow.circlepath")
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    Table(entries, selection: $selected) {
                        TableColumn("Type") { item in Text(item.kind == "graph" ? "Graph" : "Session") }
                        TableColumn("Modified") {
                            Text(Date(timeIntervalSince1970: $0.modified), format: .dateTime.year().month().day().hour().minute())
                        }
                        TableColumn("Size") {
                            Text(ByteCountFormatter.string(fromByteCount: $0.bytes, countStyle: .file))
                        }
                        TableColumn("Contents", value: \.summary)
                        TableColumn("File", value: \.name)
                    }
                }
                Divider()
                HStack {
                    Button("Refresh") { model.run("recovery_list") }
                    Spacer()
                    if let entry = entries.first(where: { $0.id == selected }) {
                        Button("Delete Copy…", role: .destructive) { deleting = entry }
                        Button("Recover Copy") {
                            if model.mayReplace() { model.run("recovery_restore", ["id": entry.id]) }
                        }
                        .buttonStyle(.borderedProminent)
                    }
                }
                .padding(14).disabled(model.busy)
            }
            .frame(minWidth: 760, idealWidth: 905, minHeight: 420, idealHeight: 525)
            .background(Color(nsColor: .windowBackgroundColor))
            .confirmationDialog("Delete Recovery Copy?", isPresented: Binding(
                get: { deleting != nil }, set: { if !$0 { deleting = nil } }
            ), presenting: deleting) { entry in
                Button("Delete Copy", role: .destructive) {
                    model.run("recovery_delete", ["id": entry.id, "confirmed": true])
                    selected = nil
                }
            } message: { entry in Text(entry.name) }
            .alert("Recovery Center", isPresented: Binding(
                get: { model.error != nil }, set: { if !$0 { model.error = nil } }
            )) { Button("OK", role: .cancel) { model.error = nil } } message: { Text(model.error ?? "") }
        }
    }
}
