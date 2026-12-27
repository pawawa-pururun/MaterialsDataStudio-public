import SwiftUI

struct MeasurementBranch: Decodable, Identifiable, Equatable {
    let id: String
    var name: String
    var start: Int
    var stop: Int
    var average: Bool
    var mode: String
    var bridge: Int
    var protocolSource: String? = nil
    var protocolName: String? = nil

    var payload: [String: Any] {
        ["id": id, "name": name, "start": start, "stop": stop,
         "average": average, "mode": mode, "bridge": bridge, "manual": protocolSource == "manual", "protocol": protocolName ?? ""]
    }
}

struct MeasurementPage: Decodable {
    let name: String
    let start: Int
    let total: Int
    let columns: [WorkspaceItem]
    let rows: [[String]]
    let source: String
    let kind: String
    let custom: Bool
    let plot: Data?
    let signals: [String]?
    let branches: [MeasurementBranch]?
    let count: Int?
    let bridges: [Int]?
}

struct MeasurementEditor: View {
    @ObservedObject var model: WorkspaceModel
    let dataset: String
    let page: MeasurementPage
    @Environment(\.dismiss) private var dismiss
    @State private var signal = ""
    @State private var signals: [String] = []
    @State private var showingPlot = false
    @State private var branches: [MeasurementBranch] = []
    @State private var count = 0
    @State private var bridges: [Int] = []
    @State private var column = ""
    @State private var changes: [String: String] = [:]
    @State private var deleting = false
    @State private var first = 0

    private func request(_ operation: String = "read", source: String? = nil, start: Int = 0) {
        let values: [String: Any] = [
            "id": dataset, "operation": operation, "column": column,
            "changes": changes, "source": source ?? page.source, "start": start,
            "includeBranches": operation == "automatic", "branches": operation == "apply" ? branches.map(\.payload) : []
        ]
        model.run("measurement", values) { success in
            guard success else { return }
            if operation == "apply" { dismiss(); return }
            guard let result = model.workspace.measurement else { return }
            if let rows = result.branches { branches = rows }
            if !result.columns.contains(where: { $0.id == column }) {
                column = result.columns.first?.id ?? ""
            }
            first = result.start
            changes.removeAll()
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(page.name).font(.headline).lineLimit(1)
                Spacer()
                Button("Close") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            navigation
            if page.source == "columns" { columnControls }
            if showingPlot, let data = page.plot, let image = NSImage(data: data) {
                Image(nsImage: image).resizable().scaledToFit()
                    .accessibilityLabel(Text(signal)).frame(minHeight: 140)
            } else {
                dataGrid
            }
            if count > 0 { branchControls.disabled(!changes.isEmpty) }
            if let message = model.error {
                Text(message).foregroundStyle(.red).textSelection(.enabled)
            }
        }
        .onChange(of: branches) { _, _ in showingPlot = false }
        .onChange(of: signal) { _, _ in showingPlot = false }
        .disabled(model.busy)
        .padding(20)
        .frame(minWidth: 800, idealWidth: 960, minHeight: 570, idealHeight: 700)
        .onAppear {
            signals = page.signals ?? []
            signal = ["moment_emu", "cp_raw_uj_k", "bridge_1_resistance"].first(where: signals.contains)
                ?? signals.first ?? ""
            branches = page.branches ?? []
            bridges = page.bridges ?? []
            count = page.count ?? 0
            column = page.columns.first?.id ?? ""
        }
    }

    private var navigation: some View {
        HStack {
            Picker("Data", selection: Binding(get: { page.source }, set: { request(source: $0) })) {
                Text("Raw").tag("raw")
                Text("Processed").tag("processed")
                if count > 0 { Text("Original measurement").tag("original") }
                if page.custom { Text("Edit columns").tag("columns") }
            }.frame(maxWidth: 300)
            Spacer()
            Text("Rows").foregroundStyle(.secondary)
            TextField("First row", value: $first, format: .number.grouping(.never), prompt: Text("0"))
                .frame(width: 80).onSubmit { request(start: first) }
            Text("– \(max(0, page.start + page.rows.count - 1))  /  \(page.total)")
            Button("Previous") { request(start: page.start - 100) }.disabled(page.start == 0)
            Button("Next") { request(start: page.start + 100) }.disabled(page.start + 100 >= page.total)
        }.disabled(!changes.isEmpty)
    }

    private var columnControls: some View {
        HStack {
            Picker("Column", selection: $column) {
                ForEach(page.columns) { item in Text(item.name).tag(item.id) }
            }.disabled(!changes.isEmpty)
            Button("Duplicate") { request("duplicate") }.disabled(!changes.isEmpty)
            Button("Delete", role: .destructive) { deleting = true }
                .disabled(!changes.isEmpty)
                .confirmationDialog("Delete selected column?", isPresented: $deleting) {
                    Button("Delete", role: .destructive) { request("delete") }
                }
            Button("Discard edits") { changes.removeAll() }.disabled(changes.isEmpty)
            Button("Save edits") { request("edit", start: page.start) }.disabled(changes.isEmpty)
        }.disabled(page.columns.isEmpty)
    }

    private var dataGrid: some View {
        ScrollView([.horizontal, .vertical]) {
            LazyVStack(alignment: .leading, pinnedViews: [.sectionHeaders]) {
                Section {
                    ForEach(page.rows.indices, id: \.self) { row in
                        HStack {
                            let index = String(page.start + row)
                            Text(index).frame(width: 70, alignment: .trailing).foregroundStyle(.secondary)
                            ForEach(page.columns.indices, id: \.self) { col in
                                let value = page.rows[row][col]
                                if page.source == "columns" && page.columns[col].id == column {
                                    TextField(page.columns[col].name, text: Binding(
                                        get: { changes[index] ?? value }, set: { changes[index] = $0 }
                                    ), prompt: Text("Enter value")).frame(width: 165)
                                } else {
                                    Text(value).textSelection(.enabled).frame(width: 165, alignment: .trailing)
                                }
                            }
                        }
                    }
                } header: {
                    HStack {
                        Text("#").frame(width: 70)
                        ForEach(page.columns) { Text($0.name).frame(width: 165) }
                    }.font(.headline).padding(.vertical, 4).background(.background)
                }
            }.monospacedDigit()
        }.id("\(page.source)-\(page.start)").frame(minHeight: 140)
    }

    private var branchControls: some View {
        VStack(alignment: .leading) {
            Divider()
            Text("Branches · inclusive original rows").font(.headline)
            Text("Changing a range or measurement mode clears affected fits. Row numbers start at zero.")
                .font(.caption).foregroundStyle(.secondary)
            ScrollView {
                LazyVStack {
                    ForEach($branches) { $row in
                        HStack {
                            TextField("Name", text: $row.name, prompt: Text("Series A"))
                            TextField("Start", value: $row.start, format: .number.grouping(.never), prompt: Text("0")).frame(width: 80)
                            Text("–")
                            TextField("End", value: $row.stop, format: .number.grouping(.never), prompt: Text("0")).frame(width: 80)
                            if page.kind == "heat_capacity" {
                                Toggle("Average pairs", isOn: $row.average)
                            } else if page.kind == "resistivity" {
                                Picker("Bridge", selection: $row.bridge) {
                                    ForEach(bridges, id: \.self) { Text(String($0)).tag($0) }
                                }.frame(width: 120)
                                Picker("Mode", selection: $row.mode) {
                                    Text("R–T").tag("rho_t")
                                    Text("R–H").tag("rho_h")
                                }.frame(width: 125)
                            } else if page.kind == "mpms" {
                                Picker("Mode", selection: $row.mode) {
                                    Text("M–T").tag("mt")
                                    Text("M–H").tag("mh")
                                }.frame(width: 125)
                                if row.mode == "mt" {
                                    Picker("M–T", selection: $row.protocolName) {
                                        Text("—").tag(Optional<String>.none)
                                        Text("Unknown").tag(Optional("unknown"))
                                        ForEach(["ZFCW", "FCC", "FCW", "ZFCC"], id: \.self) {
                                            Text($0).tag(Optional($0))
                                        }
                                    }.frame(width: 130)
                                    .onChange(of: row.protocolName) { _, _ in row.protocolSource = "manual" }
                                    Text(row.protocolSource ?? "inferred").font(.caption)
                                }
                            }
                            Button("Preview") {
                                model.run("measurement", [
                                    "operation": "preview", "id": dataset, "signal": signal,
                                    "branch": row.payload, "start": page.start, "source": page.source
                                ]) { success in showingPlot = success }
                            }.disabled(signal.isEmpty)
                            Button("Remove") {
                                let key = row.id
                                branches.removeAll { $0.id == key }
                            }.disabled(branches.count < 2)
                        }
                    }
                }
            }.frame(height: 125)
            HStack {
                Picker("Signal", selection: $signal) {
                    ForEach(signals, id: \.self) { Text($0).tag($0) }
                }.frame(maxWidth: 240)
                if showingPlot && page.plot != nil {
                    Button("Rows") { showingPlot = false }
                }
                Button("Add branch") {
                    branches.append(MeasurementBranch(id: UUID().uuidString, name: "Branch \(branches.count + 1)",
                        start: 0, stop: count - 1, average: true, mode: page.kind == "resistivity" ? "rho_t" : "mt",
                        bridge: bridges.first ?? 1))
                }
                Button("Automatic split") { request("automatic", source: "original") }
                Spacer()
                Button("Apply branches") { request("apply") }.disabled(branches.isEmpty)
            }
        }
    }
}
