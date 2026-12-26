import AppKit
import SwiftUI

struct GraphTextImportEditor: View {
    @ObservedObject var model: WorkspaceModel
    @State private var mapping: GraphTextMapping
    @State private var columns: [GraphTextColumn]
    @State private var start: Int
    @State private var delimiter: String
    @State private var header: Bool
    @State private var error: String?
    @State private var confirmOverwrite = false

    init(model: WorkspaceModel, mapping: GraphTextMapping) {
        self.model = model
        _mapping = State(initialValue: mapping)
        _columns = State(initialValue: mapping.columns)
        _start = State(initialValue: mapping.start)
        _delimiter = State(initialValue: mapping.delimiter)
        _header = State(initialValue: mapping.header)
    }

    private var previewChanged: Bool {
        start != mapping.start || delimiter != mapping.delimiter || header != mapping.header
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 4) {
                Text("Load Waves").font(.title2.weight(.semibold))
                Text(mapping.name).font(.callout).foregroundStyle(.secondary)
            }
            controls
            previewTable
            Divider()
            columnEditor
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { run("cancel") }
                    .keyboardShortcut(.cancelAction)
                Menu {
                    Button("Replace Existing Waves…", role: .destructive) { confirmOverwrite = true }
                } label: {
                    Image(systemName: "ellipsis.circle")
                }
                .accessibilityLabel("Import Options")
                .disabled(!canImport)
                Button("Load Waves") { run("apply", importValues(overwrite: false)) }
                    .buttonStyle(.borderedProminent)
                    .disabled(!canImport)
            }
        }
        .padding(20)
        .frame(width: 840, height: 590)
        .disabled(model.busy)
        .alert("Load Waves", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: {
            Text(error ?? "")
        }
        .confirmationDialog("Replace existing working waves?", isPresented: $confirmOverwrite) {
            Button("Replace and Load", role: .destructive) { run("apply", importValues(overwrite: true)) }
            Button("Cancel", role: .cancel) {}
        }
    }

    private var controls: some View {
        HStack(spacing: 14) {
            Picker("Delimiter", selection: $delimiter) {
                ForEach(["Auto", "Comma", "Tab", "Whitespace", "Semicolon"], id: \.self) {
                    Text(LocalizedStringKey($0)).tag($0)
                }
            }
            Text("First Data Row")
            TextField("First Data Row", value: $start, format: .number, prompt: Text("1"))
                .frame(width: 72).monospacedDigit()
            Toggle("Use Header", isOn: $header)
            Spacer()
            Button("Update Preview") { run("preview", ["delimiter": delimiter, "start": start, "header": header]) }
                .disabled(!previewChanged || !(1...mapping.maximum).contains(start))
        }
    }

    private var previewTable: some View {
        ScrollView([.horizontal, .vertical]) {
            LazyVStack(alignment: .leading, spacing: 0) {
                ForEach(mapping.rows.indices, id: \.self) { index in
                    let row = mapping.rows[index]
                    let rowNumber = index + mapping.first
                    HStack(spacing: 6) {
                        Text(rowNumber.formatted()).foregroundStyle(.secondary).frame(width: 48, alignment: .trailing)
                        ForEach(row.indices, id: \.self) { column in
                            Text(row[column]).lineLimit(1).frame(width: 120, alignment: .leading)
                        }
                    }
                    .font(.system(.caption, design: .monospaced))
                    .padding(4)
                    .background(rowNumber == mapping.start ? Color.accentColor.opacity(0.14) : Color.clear)
                }
            }
            .padding(4)
        }
        .background(Color(nsColor: .textBackgroundColor))
        .accessibilityLabel("Text Preview")
    }

    private var columnEditor: some View {
        ScrollView {
            LazyVStack(spacing: 8) {
                ForEach($columns) { $column in
                    HStack {
                        Text((column.id + 1).formatted()).foregroundStyle(.secondary).frame(width: 36)
                        TextField("Wave Name", text: $column.name, prompt: Text("intensity"))
                            .accessibilityLabel("Wave Name")
                        Picker("Format", selection: $column.kind) {
                            Text("Number").tag("Number")
                            Text("Text").tag("Text")
                            Text("Skip").tag("Skip")
                        }
                        .labelsHidden()
                        .frame(width: 140)
                    }
                }
            }
        }
        .frame(height: 144)
    }

    private var canImport: Bool {
        !previewChanged && columns.contains { $0.kind != "Skip" }
            && columns.allSatisfy { $0.kind == "Skip" || !$0.name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    }

    private func importValues(overwrite: Bool) -> [String: Any] {
        ["names": columns.map(\.name), "kinds": columns.map(\.kind), "overwrite": overwrite]
    }

    private func run(_ action: String, _ values: [String: Any] = [:]) {
        model.run("graph_import_\(action)", values) { success in
            if success, let next = model.workspace.graphImport {
                mapping = next
                columns = next.columns
                start = next.start
                delimiter = next.delimiter
                header = next.header
            } else if !success {
                error = model.error
                model.error = nil
            }
        }
    }
}
