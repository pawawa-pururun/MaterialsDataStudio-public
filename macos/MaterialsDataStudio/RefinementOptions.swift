import AppKit
import SwiftUI

struct RefinementOptions: Codable {
    struct Stage: Codable {
        var name: String
        var refine: [String] = []
        var cycles = 12
        var max_evaluations = 50
        var tolerance = 1e-5
        var enabled = true
    }
    var preset, phase_id, mode, radiation, background, weighting, loss, failure: String
    var wavelength: Double?
    var alpha2_ratio, smoothness, background_ratio, peak_grouping, max_rwp, max_cell_change: Double
    var background_iterations: Int
    var fit_range: [Double]?
    var excluded: [[Double]]
    var policies: [String: String]
    var values: [String: Double]
    var bounds: [String: [Double]]
    var stages: [Stage]
    var require_converged, carry_intensities: Bool
}

struct StrategyDraft: Identifiable {
    let id = UUID()
    let target, key: String
    let options: RefinementOptions
}

struct RefinementOptionsEditor: View {
    @ObservedObject var model: WorkspaceModel
    let state: RefinementState
    let draft: StrategyDraft
    @State private var options: RefinementOptions
    @Environment(\.dismiss) private var dismiss

    init(model: WorkspaceModel, state: RefinementState, draft: StrategyDraft) {
        self.model = model
        self.state = state
        self.draft = draft
        _options = State(initialValue: draft.options)
    }

    var body: some View {
        VStack {
            HStack {
                Text("Refinement Strategy").font(.headline)
                if draft.target == "segment" { Text(draft.key) }
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Apply") { apply() }.keyboardShortcut(.defaultAction)
                    .disabled(model.busy || options.phase_id.isEmpty)
            }
            TabView {
                general.tabItem { Text("Fit Settings") }
                parameters.tabItem { Text("Parameters") }
                stages.tabItem { Text("Stages") }
                quality.tabItem { Text("Quality") }
            }
            if let error = model.error { Text(error).foregroundStyle(.red).textSelection(.enabled) }
        }.padding(18).frame(width: 690, height: 535)
    }

    private func apply() {
        do {
            let data = try JSONEncoder().encode(options)
            let payload = try JSONSerialization.jsonObject(with: data)
            model.run("sequence_strategy", ["target": draft.target, "id": draft.key, "strategy": payload]) {
                if $0 { dismiss() }
            }
        } catch { model.error = error.localizedDescription }
    }

    private func selection(_ label: LocalizedStringKey, _ value: Binding<String>, _ choices: [String]) -> some View {
        Picker(label, selection: value) {
            ForEach(choices, id: \.self) { Text(LocalizedStringKey($0)).tag($0) }
        }
    }

    private func number(_ label: LocalizedStringKey, _ value: Binding<Double>) -> some View {
        TextField(label, value: value, format: .number.precision(.significantDigits(1...14)), prompt: Text("0"))
    }

    private func rangeFields(_ pair: Binding<[Double]>) -> some View {
        HStack {
            number("Minimum", pair[0])
            number("Maximum", pair[1])
        }
    }

    private var general: some View {
        Form {
            Picker("Phase / CIF", selection: $options.phase_id) {
                ForEach(state.phases.keys.sorted(), id: \.self) { key in Text(state.phases[key] ?? key).tag(key) }
            }
            selection("Radiation", $options.radiation, state.choices["radiation"]?.items ?? [])
                .onChange(of: options.radiation) { _, _ in options.wavelength = nil }
            TextField("Wavelength (Å)", value: $options.wavelength, format: .number.precision(.significantDigits(1...12)), prompt: Text("1.5406"))
            number("Doublet intensity ratio", $options.alpha2_ratio)
            number("Grouping factor", $options.peak_grouping)
            selection("Weighting", $options.weighting, ["uniform", "poisson", "custom"])
            selection("Loss", $options.loss, ["linear", "soft_l1", "huber", "cauchy", "arctan"])
            Section("Fit range (2θ deg)") {
                if let limits = Binding($options.fit_range) {
                    rangeFields(limits)
                    Button("Use measured limits") { options.fit_range = nil }
                } else {
                    Button("Set fit range") { options.fit_range = [1, 90] }
                }
            }
            Section("Excluded ranges") {
                ForEach(options.excluded.indices, id: \.self) { i in
                    HStack {
                        rangeFields($options.excluded[i])
                        Button("Remove") { options.excluded.remove(at: i) }
                    }
                }
                Button("Add Range") { options.excluded.append([0, 1]) }
            }
        }.formStyle(.grouped)
    }

    private var parameters: some View {
        Form {
            ForEach(state.parameters, id: \.self) { key in
                Section(key) {
                    selection("Initial value", Binding(get: { options.policies[key] ?? "" }, set: {
                        options.policies[key] = $0.isEmpty ? nil : $0
                    }), [""] + state.policies)
                    TextField("Reference", value: $options.values[key], format: .number.precision(.significantDigits(1...14)), prompt: Text("0"))
                    if let pair = Binding($options.bounds[key]) {
                        rangeFields(pair)
                        Button("Reset bounds") { options.bounds[key] = nil }
                    } else {
                        Button("Set bounds") { options.bounds[key] = [0, 1] }
                    }
                }
            }
        }.formStyle(.grouped)
    }

    private var stages: some View {
        Form {
            ForEach(options.stages.indices, id: \.self) { index in
                stage(index, $options.stages[index])
            }
            Button("Add Stage") { options.stages.append(.init(name: "Stage \(options.stages.count + 1)")) }
        }.formStyle(.grouped)
    }

    private func stage(_ i: Int, _ item: Binding<RefinementOptions.Stage>) -> some View {
        Section {
            HStack {
                Toggle("Enabled", isOn: item.enabled)
                TextField("Name", text: item.name, prompt: Text("Series A"))
                Button("Move Up") { options.stages.swapAt(i, i - 1) }.disabled(i == 0)
                Button("Move Down") { options.stages.swapAt(i, i + 1) }.disabled(i + 1 == options.stages.count)
                Button("Duplicate") { options.stages.insert(item.wrappedValue, at: i + 1) }
                Button("Remove") { options.stages.remove(at: i) }
            }
            TextField("Cycles", value: item.cycles, format: .number, prompt: Text("5"))
            TextField("Maximum evaluations", value: item.max_evaluations, format: .number, prompt: Text("100"))
            number("Tolerance", item.tolerance)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: 120), alignment: .leading)]) {
                ForEach(state.parameters, id: \.self) { key in
                    Toggle(key, isOn: Binding(get: { item.wrappedValue.refine.contains(key) }, set: { enabled in
                        item.wrappedValue.refine.removeAll { $0 == key }
                        if enabled { item.wrappedValue.refine.append(key) }
                    })).toggleStyle(.checkbox)
                }
            }
        }
    }

    private var quality: some View {
        Form {
            selection("Background", $options.background, state.backgrounds)
            number("Background smoothness", $options.smoothness)
            number("Convergence ratio", $options.background_ratio)
            TextField("Maximum iterations", value: $options.background_iterations, format: .number, prompt: Text("100"))
            selection("On failure", $options.failure, state.failures)
            number("Maximum Rwp (fraction)", $options.max_rwp)
            number("Maximum cell change", $options.max_cell_change)
            Toggle("Require convergence", isOn: $options.require_converged)
            Toggle("Carry intensities", isOn: $options.carry_intensities)
        }.formStyle(.grouped)
    }
}
