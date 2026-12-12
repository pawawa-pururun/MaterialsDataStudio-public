import AppKit
import SwiftUI

struct RefinementState: Decodable {
    struct Choice: Decodable {
        let index: Int
        let items: [String]
    }
    struct Pattern: Decodable, Identifiable {
        let id, name, condition, status, rwp, warnings: String
        let enabled, fitted, reference: Bool
    }
    let choices: [String: Choice]
    let rows: [Pattern]
    let metrics, axes: [String]
    let busy, paused, queued: Bool
    let name, variable, unit, message: String
    let preview: Data?
    let limits: [Double]?
}

struct SequenceEditor: View {
    @ObservedObject var model: WorkspaceModel
    @State private var minimum = ""
    @State private var maximum = ""
    @State private var conditions: [String: String] = [:]

    @State private var editLabels = false
    @State private var name = ""
    @State private var variable = ""
    @State private var unit = ""
    @State private var preview: NSImage?
    @State private var showGraph = false
    @State private var metric = "a"
    @State private var field = "Observed"
    @State private var axis = "2θ (deg)"
    @State private var order = true
    @State private var hkl = ""

    var body: some View {
        if let state = model.workspace.sequence {
            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    Text("Sequential Le Bail").font(.headline)
                    Spacer()
                    if state.busy && !state.paused { ProgressView().controlSize(.small) }
                    Button("Done") { model.run("sequence_close") }.disabled(state.busy || model.busy)
                }
                settings(state)
                HSplitView {
                    List(state.rows) { row in pattern(row) }
                        .frame(minWidth: 520)
                        .disabled(state.busy || model.busy)
                    if let preview {
                        Image(nsImage: preview).resizable().scaledToFit()
                            .frame(minWidth: 170, idealWidth: 320)
                    }
                }
                Text(state.message).foregroundStyle(.secondary).textSelection(.enabled)
                HStack {
                    Button("Export CSV…") { exportCSV() }.disabled(state.busy)
                    Button("Graph Editor…") { showGraph = true }
                        .disabled(state.busy)
                        .popover(isPresented: $showGraph) { graphOptions(state) }
                    Spacer()
                    if state.busy {
                        Button(state.paused ? "Resume" : "Pause") { model.run("sequence_pause") }
                            .disabled(!state.queued)
                        Button("Stop") { model.run("sequence_stop") }
                    } else {
                        Button("Run") {
                            model.run("sequence_run", ["minimum": minimum, "maximum": maximum])
                        }.disabled(!canRun(state))
                        .buttonStyle(.borderedProminent)
                    }
                }.disabled(model.busy)
            }
            .padding(20).frame(minWidth: 750, idealWidth: 860, minHeight: 440, idealHeight: 540)
            .onChange(of: state.choices["sequences_box"]?.index, initial: true) { _, _ in
                minimum = state.limits?.first.map { String($0) } ?? ""
                maximum = state.limits?.last.map { String($0) } ?? ""
                conditions = [:]
            }
            .onChange(of: state.preview) { _, data in
                preview = data.flatMap { NSImage(data: $0) }
            }
            .task(id: state.busy && !state.paused && model.error == nil) {
                while !Task.isCancelled && state.busy && !state.paused && model.error == nil {
                    try? await Task.sleep(for: .milliseconds(500))
                    if !Task.isCancelled && !model.busy { model.run("sequence_poll") }
                }
            }
            .alert("Sequential Le Bail", isPresented: Binding(
                get: { model.error != nil }, set: { if !$0 { model.error = nil } }
            )) { Button("OK") { model.error = nil } } message: { Text(model.error ?? "") }
        }
    }

    private var labelEditor: some View {
        Form {
            TextField("Sequence", text: $name)
            TextField("Condition", text: $variable)
            TextField("Unit", text: $unit)
            Button("Apply") {
                model.run("sequence_labels", ["name": name, "variable": variable, "unit": unit]) { ok in
                    if ok { editLabels = false }
                }
            }.keyboardShortcut(.defaultAction)
        }.padding().frame(width: 300)
    }

    @ViewBuilder private func settings(_ state: RefinementState) -> some View {
        Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 10) {
            GridRow {
                choice("Sequence", "sequences_box", state)
                choice("Phase / CIF", "phase", state)
            }
            GridRow {
                choice("Mode", "mode", state)
                choice("Radiation", "radiation", state)
            }
            GridRow {
                choice("Preset", "preset", state)
                Button("New Sequence") { model.run("sequence_new") }
            }
            GridRow {
                HStack {
                    Text("2θ (°)")
                    TextField("Minimum", text: $minimum)
                    TextField("Maximum", text: $maximum)
                }
                Button("Use measured limits") { minimum = ""; maximum = "" }
            }
        }.disabled(state.busy || model.busy)
        HStack {
            Text("Patterns").font(.headline)
            Spacer()
            Button {
                name = state.name
                variable = state.variable
                unit = state.unit
                editLabels = true
            } label: {
                Label("\(state.variable) (\(state.unit))", systemImage: "pencil")
            }
            .disabled(state.busy || model.busy)
            .popover(isPresented: $editLabels) { labelEditor }
        }
    }

    @ViewBuilder private func choice(_ label: LocalizedStringKey, _ key: String, _ state: RefinementState) -> some View {
        if let box = state.choices[key] {
            Picker(label, selection: Binding(get: { box.index }, set: { model.run("sequence_" + key, ["index": $0]) })) {
                if box.index == -1 { Text("—").tag(-1) }
                ForEach(box.items.indices, id: \.self) { i in Text(box.items[i]).tag(i) }
            }
        }
    }

    private func canRun(_ state: RefinementState) -> Bool {
        state.rows.contains { $0.enabled } && (state.choices["phase"]?.index ?? -1) >= 0
            && !state.rows.contains { row in
                if let draft = conditions[row.id] { return draft != row.condition }
                return false
            }
    }

    private func update(_ row: RefinementState.Pattern, _ enabled: Bool) {
        model.run("sequence_pattern", ["id": row.id, "enabled": enabled,
                                       "condition": conditions[row.id] ?? row.condition]) { success in
            if success { conditions[row.id] = nil }
        }
    }

    private func pattern(_ row: RefinementState.Pattern) -> some View {
        VStack(alignment: .leading) {
            HStack {
                if row.reference { Image(systemName: "star.fill").help("Reference") }
                Toggle(row.name, isOn: Binding(get: { row.enabled }, set: { update(row, $0) }))
                    .lineLimit(1).help(row.name)
                Spacer()
                TextField("Condition", text: Binding(get: { conditions[row.id] ?? row.condition },
                                                     set: { conditions[row.id] = $0 }))
                    .frame(width: 95).onSubmit { update(row, row.enabled) }
                if let draft = conditions[row.id], draft != row.condition {
                    Button { update(row, row.enabled) } label: { Image(systemName: "checkmark.circle") }
                        .help("Apply")
                }
                Text(LocalizedStringKey(row.status)).frame(minWidth: 85)
                Text(row.rwp.isEmpty ? "—" : "Rwp " + row.rwp).monospacedDigit().frame(width: 112)
                Menu {
                    Button("Show Fit") { model.run("sequence_preview", ["id": row.id]) }.disabled(!row.fitted)
                    Button("Edit Fit in Graph Editor") {
                        transfer(["kind": "pattern", "id": row.id])
                    }.disabled(!row.fitted)
                    Button("Set Reference") { model.run("sequence_reference", ["id": row.id]) }
                    Button("Accept") { model.run("sequence_Accepted", ["id": row.id]) }.disabled(!row.fitted)
                    Button("Reject") { model.run("sequence_Rejected", ["id": row.id]) }.disabled(!row.fitted)
                    Button("Skip") { model.run("sequence_Skipped", ["id": row.id]) }
                    Button("Retry") { model.run("sequence_retry", ["id": row.id]) }
                } label: { Image(systemName: "ellipsis.circle") }
                .fixedSize().disabled(!row.enabled)
            }
            if !row.warnings.isEmpty { Text(row.warnings).font(.callout).foregroundStyle(.secondary) }
        }.padding(.vertical, 4)
    }

    private func transfer(_ options: [String: Any]) {
        showGraph = false
        if !model.workspace.hasGraph || model.mayReplace() {
            model.run("sequence_graph", options)
        }
    }

    private func graphOptions(_ state: RefinementState) -> some View {
        Form {
            Section("Trend") {
                Picker("Metric", selection: $metric) {
                    ForEach(state.metrics, id: \.self) { Text($0) }
                }
                Button("Edit Trend in Graph Editor") { transfer(["kind": "trend", "metric": metric]) }
            }
            Section("Diffraction Map") {
                Picker("Intensity", selection: $field) {
                    ForEach(["Observed", "Calculated", "Residual", "Background"], id: \.self) {
                        Text(LocalizedStringKey($0))
                    }
                }
                Picker("Axis", selection: $axis) {
                    ForEach(state.axes, id: \.self) { Text($0) }
                }
                Toggle("Acquisition order", isOn: $order)
                TextField("HKL overlays", text: $hkl, prompt: Text("1 1 0; 2 0 0"))
                Button("Edit Map in Graph Editor") {
                    transfer(["kind": "map", "field": field, "axis": axis, "order": order, "hkl": hkl])
                }
            }
        }.formStyle(.grouped).frame(width: 380, height: 365)
    }

    private func exportCSV() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "sequence.csv"
        if panel.runModal() == .OK, let path = panel.url?.path {
            model.run("sequence_export", ["path": path])
        }
    }
}
