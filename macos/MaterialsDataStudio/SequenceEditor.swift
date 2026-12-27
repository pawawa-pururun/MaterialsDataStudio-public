import AppKit
import SwiftUI

struct RefinementState: Decodable {
    struct Choice: Decodable {
        let index: Int
        let items: [String]
    }
    struct Pattern: Decodable, Identifiable {
        let id, name, condition, status, rwp, warnings: String
        let enabled, fitted, reference, member: Bool
        let branch, segment, log: String
        let revisions: [String]
    }
    let editing: RefinementOptions?
    let strategy: RefinementOptions
    let engineOptions: EngineOptions?
    let phases: [String: String]
    let parameters, policies, backgrounds, failures, segments: [String]
    let choices: [String: Choice]
    let rows: [Pattern]
    let metrics, axes: [String]
    let busy, paused, queued: Bool
    let name, variable, unit, message: String
    let preview: Data?
    let plotInfo: PlotInfo?
    let limits: [Double]?
}

struct SequenceEditor: View {
    @ObservedObject var model: WorkspaceModel
    @State private var strategyDraft: StrategyDraft?
    @State private var assignment: RefinementState.Pattern?
    @State private var branch = ""
    @State private var segment = ""
    @State private var infer = false
    @State private var prefix = ""
    @State private var suffix = ""
    @State private var expression = ""
    @State private var factor = "1"
    @State private var minimum = ""
    @State private var maximum = ""
    @State private var conditions: [String: String] = [:]

    @State private var editLabels = false
    @State private var name = ""
    @State private var variable = ""
    @State private var unit = ""
    @State private var preview: NSImage?
    @State private var plotInfo: PlotInfo?
    @State private var showGraph = false
    @State private var metric = "a"
    @State private var field = "Observed"
    @State private var axis = "2θ (deg)"
    @State private var order = true
    @State private var hkl = ""
    @State private var compare = false
    @State private var review = true
    @State private var mapBranch = ""
    @State private var conditionStep: Double?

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
                    List(state.rows) { row in pattern(row, conditionLabel: conditionLabel(state)) }
                        .frame(minWidth: 520)
                        .disabled(state.busy || model.busy)
                    if let preview {
                        AnalysisPreview(model: model, image: preview, info: plotInfo)
                            .frame(minWidth: 170, idealWidth: 320)
                    }
                }
                if !state.message.isEmpty {
                    ScrollView { Text(state.message).foregroundStyle(.secondary).textSelection(.enabled) }
                        .frame(maxHeight: 75)
                }
                HStack {
                    Button("Export CSV…") { exportCSV() }.disabled(state.busy)
                    Button("Graph Editor…") { mapBranch = ""; showGraph = true }
                        .disabled(state.busy)
                        .popover(isPresented: $showGraph) { graphOptions(state) }
                    Spacer()
                    if state.busy {
                        Button(state.paused ? "Resume" : "Pause") { model.run("sequence_pause") }
                            .disabled(!state.queued)
                        Button("Stop") { model.run("sequence_stop") }
                    } else {
                        if let hint = runHint(state) {
                            Text(hint).font(.callout).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Button("Run") {
                            model.run("sequence_run", ["minimum": minimum, "maximum": maximum])
                        }.disabled(!canRun(state))
                        .buttonStyle(.borderedProminent)
                    }
                }.disabled(model.busy)
            }
            .padding(20).frame(minWidth: 810, idealWidth: 900, minHeight: 540, idealHeight: 620)
            .onChange(of: state.choices["sequences_box"]?.index, initial: true) { _, _ in
                minimum = state.limits?.first.map { String($0) } ?? ""
                maximum = state.limits?.last.map { String($0) } ?? ""
                conditions = [:]
            }
            .sheet(item: $strategyDraft) { draft in
                RefinementOptionsEditor(model: model, state: state, draft: draft)
            }
            .sheet(item: $assignment) { row in assignmentEditor(row) }
            .sheet(isPresented: $infer) { conditionEditor }
            .onChange(of: state.limits) { _, limits in
                minimum = limits?.first.map { String($0) } ?? ""
                maximum = limits?.last.map { String($0) } ?? ""
            }
            .onChange(of: state.preview) { _, data in
                preview = data.flatMap { NSImage(data: $0) }
                plotInfo = state.plotInfo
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
            TextField("Sequence", text: $name, prompt: Text("Series A"))
            TextField("Condition", text: $variable, prompt: Text("Not set"))
            TextField("Unit", text: $unit, prompt: Text("K"))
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
                    TextField("Minimum", text: $minimum, prompt: Text("0"))
                    TextField("Maximum", text: $maximum, prompt: Text("100"))
                }
                Button("Use measured limits") { minimum = ""; maximum = "" }
            }
        }.disabled(state.busy || model.busy)
        HStack {
            Text("Patterns").font(.headline)
            sequenceActions(state)
            if let options = state.engineOptions {
                EngineControls(options: options) { model.run("sequence_options", $0) }
            }
            Button("Preflight Check") { model.run("sequence_preflight", ["minimum": minimum, "maximum": maximum]) }
                .disabled(state.busy || model.busy || !canRun(state))
            Spacer()
            Button {
                name = state.name
                variable = state.variable
                unit = state.unit
                editLabels = true
            } label: {
                Label(conditionLabel(state), systemImage: "pencil").lineLimit(1).help(conditionLabel(state))
            }
            .disabled(state.busy || model.busy)
            .popover(isPresented: $editLabels) { labelEditor }
        }
    }

    @ViewBuilder private func choice(_ label: LocalizedStringKey, _ key: String, _ state: RefinementState) -> some View {
        if let box = state.choices[key] {
            Picker(label, selection: Binding(get: { box.index }, set: { model.run("sequence_" + key, ["index": $0]) })) {
                if box.index == -1 { Text("—").tag(-1) }
                ForEach(box.items.indices, id: \.self) { i in
                    let raw = box.items[i]
                    let userLabel = key == "phase" || (key == "sequences_box" && raw != "New sequence")
                    Text(verbatim: userLabel ? raw : NSLocalizedString(raw, comment: "")).tag(i)
                }
            }
        }
    }

    private func conditionLabel(_ state: RefinementState) -> String {
        let variable = ["Pressure", "Temperature"].contains(state.variable)
            ? NSLocalizedString(state.variable, comment: "") : state.variable
        return state.unit.isEmpty ? variable : "\(variable) (\(state.unit))"
    }

    private func runHint(_ state: RefinementState) -> LocalizedStringKey? {
        if (state.choices["phase"]?.index ?? -1) < 0 { return "Select a phase or import a CIF first." }
        if !state.rows.contains(where: { $0.enabled }) { return "Check at least one measured pattern." }
        for row in state.rows {
            if let draft = conditions[row.id], draft != row.condition { return "Press Return to confirm the edited condition." }
        }
        return nil
    }

    private func canRun(_ state: RefinementState) -> Bool { runHint(state) == nil }

    private func update(_ row: RefinementState.Pattern, _ enabled: Bool) {
        model.run("sequence_pattern", ["id": row.id, "enabled": enabled,
                                       "condition": conditions[row.id] ?? row.condition]) { success in
            if success { conditions[row.id] = nil }
        }
    }

    private func pattern(_ row: RefinementState.Pattern, conditionLabel: String) -> some View {
        VStack(alignment: .leading) {
            HStack {
                if row.reference { Image(systemName: "star.fill").help("Reference") }
                Toggle(row.name, isOn: Binding(get: { row.enabled }, set: { update(row, $0) }))
                    .lineLimit(1).help(row.name)
                Spacer()
                VStack(alignment: .leading, spacing: 2) {
                    Text(conditionLabel).font(.caption).foregroundStyle(.secondary)
                        .lineLimit(1).help(conditionLabel)
                    TextField("Condition", text: Binding(get: { conditions[row.id] ?? row.condition },
                                                         set: { conditions[row.id] = $0 }), prompt: Text("Not set"))
                        .labelsHidden()
                        .accessibilityLabel(Text(conditionLabel))
                        .onSubmit { update(row, row.enabled) }
                }
                .frame(width: 107)
                if let draft = conditions[row.id], draft != row.condition {
                    Button { update(row, row.enabled) } label: { Image(systemName: "checkmark.circle") }
                        .help("Apply")
                }
                Text(LocalizedStringKey(row.status)).frame(minWidth: 85)
                Text(row.rwp.isEmpty ? "—" : "Rwp " + row.rwp).monospacedDigit().frame(width: 112)
                Menu {
                    Button("Branch and Segment…") {
                        branch = row.branch
                        segment = row.segment
                        assignment = row
                    }
                    if row.member {
                        Button("Pattern Overrides…") { inspect("pattern", row.id) }
                        Button("Clear Overrides") { model.run("sequence_inherit", ["id": row.id]) }
                        Button("Move Up") { model.run("sequence_move", ["id": row.id, "direction": -1]) }
                        Button("Move Down") { model.run("sequence_move", ["id": row.id, "direction": 1]) }
                        if row.fitted {
                            Button("Use Fit as Start") { model.run("sequence_seed", ["id": row.id]) }
                        }
                        Menu("Restore…") {
                            ForEach(row.revisions.indices.reversed(), id: \.self) { i in
                                Button(row.revisions[i]) { model.run("sequence_restore", ["id": row.id, "index": i]) }
                            }
                        }.disabled(row.revisions.isEmpty)
                        Button("Run from Selected") { model.run("sequence_from", ["id": row.id]) }.disabled(!row.enabled)
                        Button("Remove from Sequence") { model.run("sequence_remove", ["id": row.id]) }
                    }
                    Divider()
                    Button("Export Fitted CIF…") { exportCIF(row.id) }.disabled(row.status != "Accepted")
                    Button("Open in Peak Fitting…") { model.run("sequence_fit", ["id": row.id]) }
                        .disabled(!row.member)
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
                .fixedSize().accessibilityLabel("Pattern Actions")
            }
            if !row.branch.isEmpty || !row.segment.isEmpty {
                Text([row.branch, row.segment].filter { !$0.isEmpty }.joined(separator: " · ")).foregroundStyle(.secondary)
            }
            if !row.log.isEmpty {
                DisclosureGroup("Fit Log") { Text(row.log).font(.caption).textSelection(.enabled) }
            }
            if !row.warnings.isEmpty { Text(row.warnings).font(.callout).foregroundStyle(.secondary) }
        }.padding(.vertical, 4)
    }

    private func inspect(_ target: String, _ key: String) {
        model.run("sequence_inspect", ["target": target, "id": key]) { success in
            if success, let options = model.workspace.sequence?.editing {
                strategyDraft = StrategyDraft(target: target, key: key, options: options)
            }
        }
    }

    private func sequenceActions(_ state: RefinementState) -> some View {
        Menu("Sequence Actions") {
            Button("Edit Strategy…") { inspect("sequence", "") }
            Menu("Phase Segments") {
                ForEach(state.segments, id: \.self) { name in Button(name) { inspect("segment", name) } }
            }.disabled(state.segments.isEmpty)
            Button("Duplicate Sequence") { model.run("sequence_duplicate") }
            Divider()
            Button("Enable All") { model.run("sequence_bulk", ["enabled": true]) }
            Button("Disable All") { model.run("sequence_bulk", ["enabled": false]) }
            Button("Conditions from Filenames…") { infer = true }
            Button("Export Detailed Fits…") {
                let panel = NSOpenPanel()
                panel.canChooseFiles = false
                panel.canChooseDirectories = true
                if panel.runModal() == .OK, let path = panel.url?.path {
                    model.run("sequence_details", ["path": path])
                }
            }
        }.fixedSize().disabled(state.busy || model.busy)
    }

    private func assignmentEditor(_ row: RefinementState.Pattern) -> some View {
        Form {
            Text(row.name).font(.headline)
            TextField("Branch", text: $branch, prompt: Text("A"))
            TextField("Segment", text: $segment, prompt: Text("1"))
            HStack {
                Button("Cancel") { assignment = nil }
                Button("Apply") {
                    let request: [String: Any] = ["id": row.id, "enabled": row.enabled,
                        "condition": row.condition, "branch": branch, "segment": segment]
                    model.run("sequence_pattern", request) { if $0 { assignment = nil } }
                }.keyboardShortcut(.defaultAction)
            }
        }.padding().frame(width: 380)
    }

    private var conditionEditor: some View {
        Form {
            TextField("Prefix", text: $prefix, prompt: Text("run_"))
            TextField("Suffix", text: $suffix, prompt: Text("_K"))
            TextField("Regular expression", text: $expression, prompt: Text("[0-9]+"))
            TextField("Scale factor", text: $factor, prompt: Text("1"))
            HStack {
                Button("Cancel") { infer = false }
                Button("Apply") {
                    infer = false
                    model.run("sequence_infer", ["prefix": prefix, "suffix": suffix, "expression": expression, "factor": factor])
                }.keyboardShortcut(.defaultAction)
            }
        }.padding().frame(width: 420)
    }

    private func exportCIF(_ id: String) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "refined.cif"
        if panel.runModal() == .OK, let path = panel.url?.path {
            model.run("sequence_cif", ["id": id, "path": path])
        }
    }

    private func transfer(_ options: [String: Any]) {
        showGraph = false
        model.replacing("graph") {
            model.run("sequence_graph", options)
        }
    }

    private func graphOptions(_ state: RefinementState) -> some View {
        Form {
            Section("Trend") {
                Picker("Metric", selection: $metric) {
                    ForEach(state.metrics, id: \.self) { Text($0) }
                }
                Toggle("Compare compatible sequences", isOn: $compare)
                Toggle("Include results requiring review", isOn: $review)
                Button("Edit Trend in Graph Editor") {
                    transfer(["kind": "trend", "metric": metric, "compare": compare, "review": review])
                }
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
                Picker("Branch", selection: $mapBranch) {
                    Text("All branches").tag("")
                    ForEach(Set(state.rows.filter { $0.member && !$0.branch.isEmpty }.map(\.branch)).sorted(), id: \.self) {
                        Text($0).tag($0)
                    }
                }
                if !order {
                    TextField("Interpolation step", value: $conditionStep, format: .number, prompt: Text("Measured only"))
                }
                TextField("HKL overlays", text: $hkl, prompt: Text("1 1 0; 2 0 0"))
                Button("Edit Map in Graph Editor") {
                    var options: [String: Any] = ["kind": "map", "field": field, "axis": axis,
                                                  "order": order, "branch": mapBranch, "hkl": hkl]
                    if !order, let conditionStep { options["step"] = conditionStep }
                    transfer(options)
                }
            }
        }.formStyle(.grouped).frame(width: 410, height: 505)
    }

    private func exportCSV() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "sequence.csv"
        if panel.runModal() == .OK, let path = panel.url?.path {
            model.run("sequence_export", ["path": path])
        }
    }
}
