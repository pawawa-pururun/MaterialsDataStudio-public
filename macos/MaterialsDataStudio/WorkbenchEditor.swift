import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct WorkbenchEditor: View {
    @ObservedObject var model: WorkspaceModel
    @State private var tab = "results"
    @State private var parameter = ""
    @State private var condition = "temperature_k"
    @State private var recipe = ""
    @State private var mapping: [String: String] = [:]
    @State private var chi0 = ""
    @State private var mass = ""
    @State private var molar = ""
    @AppStorage("recipeFigureStyle") private var figureStyle = ""
    @State private var selectedRow: Int?
    @State private var confirmApply = false
    @State private var samples: [SampleDraft] = []
    @State private var selectedSample: UUID?
    @State private var applyDefaults = false

    var body: some View {
        if let workbench = model.workspace.workbench {
            VStack(spacing: 0) {
                HStack(spacing: 12) {
                    Text("Analysis Workbench").font(.headline).accessibilityAddTraits(.isHeader)
                    Spacer()
                    if workbench.busy {
                        ProgressView().controlSize(.small)
                        Button("Stop") { model.run("workbench_stop") }.disabled(model.busy)
                    }
                    Button("Done") { model.run("workbench_close") }.disabled(workbench.busy || model.busy)
                }
                .padding(16)
                HSplitView {
                    navigator(workbench)
                        .frame(minWidth: 185, idealWidth: 250, maxWidth: 345)
                    VStack(spacing: 12) {
                        Picker("Workbench View", selection: $tab) {
                            Text("Results").tag("results")
                            Text("Recipe").tag("recipe")
                            Text("Samples").tag("samples")
                            Text("History").tag("history")
                        }
                        .pickerStyle(.segmented).labelsHidden().frame(maxWidth: 380)
                        switch tab {
                        case "recipe": ScrollView { recipeEditor(workbench) }
                        case "samples": sampleRegistry(workbench)
                        case "history": processingHistory(workbench)
                        default: results(workbench)
                        }
                    }
                    .padding(16)
                    .frame(minWidth: 620, maxWidth: .infinity, maxHeight: .infinity)
                    .layoutPriority(1)
                }
                .disabled(workbench.busy || model.busy)
            }
            .frame(minWidth: 830, idealWidth: 1050, minHeight: 570, idealHeight: 700)
            .background(Color(nsColor: .windowBackgroundColor))
            .onAppear {
                load(workbench)
                if model.openRecipeTab { tab = "recipe"; model.openRecipeTab = false }
            }
            .onChange(of: workbench.recipe) { _, value in recipe = value }
            .onChange(of: workbench.parameters) { _, choices in
                if !choices.contains(parameter) { parameter = choices.first ?? "" }
            }
            .task(id: workbench.busy && model.error == nil) {
                while !Task.isCancelled && model.workspace.workbench?.busy == true && model.error == nil {
                    try? await Task.sleep(for: .milliseconds(400))
                    if !Task.isCancelled { model.run("workbench_poll") }
                }
            }
            .confirmationDialog("Apply Recipe to Selected Datasets?", isPresented: $confirmApply) {
                Button("Apply only if all succeed") { submit("apply", values: ["allOrNothing": true]) }
                Button("Apply successful results only") { submit("apply", values: ["allOrNothing": false]) }
            } message: {
                Text("\(workbench.selected.count) datasets selected")
            }
            .alert("Analysis Workbench", isPresented: Binding(
                get: { model.error != nil }, set: { if !$0 { model.error = nil } }
            )) { Button("OK", role: .cancel) { model.error = nil } } message: { Text(model.error ?? "") }
        }
    }

    private func navigator(_ workbench: WorkbenchState) -> some View {
        VStack(alignment: .leading, spacing: 9) {
            Text("Datasets").font(.headline).padding(.horizontal, 12)
            List(workbench.datasets) { item in
                Toggle(isOn: Binding(get: { workbench.selected.contains(item.id) }, set: { selected in
                    var ids = Set(workbench.selected)
                    if selected { ids.insert(item.id) } else { ids.remove(item.id) }
                    model.run("workbench_scope", ["ids": ids.sorted()])
                })) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.name).lineLimit(1).help(item.name)
                        if let detail = item.detail { Text(detail).font(.caption2).foregroundStyle(.secondary) }
                    }
                }
                .toggleStyle(.checkbox)
            }
            .listStyle(.sidebar)
            VStack(alignment: .leading) {
                Button("Select All") { model.run("workbench_scope", ["ids": workbench.datasets.map(\.id)]) }
                Button("Clear Selection") { model.run("workbench_scope", ["ids": [String]()]) }
            }
            .padding(.horizontal, 12)
        }
        .padding(.vertical, 14)
        .background(Color(nsColor: .controlBackgroundColor))
    }

    private func results(_ workbench: WorkbenchState) -> some View {
        VStack(alignment: .leading, spacing: 11) {
            Toggle("Include Stale Results", isOn: Binding(get: { workbench.includeStale }, set: {
                model.run("workbench_scope", ["includeStale": $0])
            }))
            Table(workbench.rows, selection: $selectedRow) {
                TableColumn("Dataset", value: \.dataset)
                TableColumn("Method", value: \.method)
                TableColumn("Parameter", value: \.parameter)
                TableColumn("Value", value: \.value)
                TableColumn("Std. Error", value: \.standard_error)
                TableColumn("Unit", value: \.unit)
                TableColumn("Status", value: \.status)
            }
            .overlay {
                if workbench.rows.isEmpty {
                    Text(workbench.selected.isEmpty ? String(localized: "Select datasets on the left.")
                         : String(localized: "No results yet. Run a fit or apply an analysis recipe."))
                        .foregroundStyle(.secondary).frame(maxWidth: 300).multilineTextAlignment(.center)
                        .allowsHitTesting(false)
                }
            }
            if let item = workbench.rows.first(where: { $0.id == selectedRow }) {
                VStack(alignment: .leading, spacing: 4) {
                    if !item.sample.isEmpty { Text("Sample: \(item.sample)") }
                    Text(item.conditions)
                    if !item.input_sha256.isEmpty { Text("Source Checksum: \(item.input_sha256)") }
                }
                .font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
            }
            HStack {
                Button("Copy Table") { copy(workbench.rows) }
                Button("Export CSV…") {
                    if let path = model.destination(suffix: "csv") { model.run("workbench_export", ["path": path]) }
                }
            }
            .disabled(workbench.rows.isEmpty)
            Divider()
            HStack {
                Picker("Parameter", selection: $parameter) {
                    if workbench.parameters.isEmpty { Text("None").tag("") }
                    ForEach(workbench.parameters, id: \.self) { Text($0).tag($0) }
                }
                .frame(maxWidth: .infinity)
                LabeledContent("Metadata Field") {
                    TextField("Metadata Field", text: $condition, prompt: Text("temperature")).labelsHidden().frame(width: 122)
                }
            }
            HStack {
                Spacer()
                Button("Create Comparison Graph") {
                    model.replacing("graph") {
                        model.run("workbench_compare", ["parameter": parameter, "condition": condition])
                    }
                }
                .disabled(parameter.isEmpty || condition.isEmpty)
            }
        }
    }

    private var hasRecipeSteps: Bool {
        guard !recipe.isEmpty, recipe.utf8.count <= 2 * 1024 * 1024,
              let root = try? JSONSerialization.jsonObject(with: Data(recipe.utf8)) as? [String: Any],
              let steps = root["steps"] as? [[String: Any]] else { return false }
        return !steps.isEmpty
    }

    private func recipeEditor(_ workbench: WorkbenchState) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Button("Capture Processing Steps") { model.run("workbench_capture", completion: replaceRecipe) }.disabled(workbench.selected.isEmpty)
                Button("Load Recipe…") { loadRecipe() }
                Button("Save Recipe…") {
                    if let path = model.destination(suffix: "mdsr") { submit("save", values: ["path": path]) }
                }
                .disabled(!hasRecipeSteps)
            }
            RecipeStepsEditor(workbench: workbench, recipe: $recipe)
            linkedFigure(workbench)
            HStack {
                Button("Check Selected Datasets") { submit("inspect") }
                Button("Preview Result") { submit("preview") }
                Spacer()
                Button("Apply Recipe…") { confirmApply = true }.buttonStyle(.borderedProminent)
            }
            .disabled(!hasRecipeSteps || workbench.selected.isEmpty)
            if recipe == workbench.recipe && !workbench.messages.isEmpty {
                ScrollView {
                    Text(workbench.messages.joined(separator: "\n"))
                        .font(.caption).textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .frame(maxHeight: 75)
            }
            if recipe == workbench.recipe, let preview = model.workbenchPreview {
                HStack {
                    Picker("Figure style", selection: $figureStyle) {
                        Text("Default").tag("")
                        ForEach(model.workspace.styleKits ?? []) { Text($0.name).tag($0.id) }
                    }
                    Button("Open in Graph Editor") { submit("figure", values: ["style": figureStyle]) }
                }
                AnalysisPreview(model: model, image: preview, info: model.workbenchPlotInfo)
                    .frame(maxWidth: .infinity, maxHeight: 175)
                    .accessibilityLabel("Recipe Figure Preview")
            }
        }
    }

    private func load(_ state: WorkbenchState) {
        recipe = state.recipe
        mapping = state.linkedBindings
        chi0 = state.chi0 ?? ""
        mass = ""
        molar = ""
        parameter = state.parameters.first ?? ""
        samples = state.samples.map { SampleDraft(value: $0) }
        selectedSample = samples.first?.id
    }

    private func sampleRegistry(_ workbench: WorkbenchState) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HSplitView {
                List(selection: $selectedSample) {
                    ForEach(samples) { sample in
                        Text(sample.value.id.isEmpty ? String(localized: "New Sample") : sample.value.id)
                            .tag(sample.id)
                    }
                }
                .frame(minWidth: 150, idealWidth: 190, maxWidth: 250)
                if let index = samples.firstIndex(where: { $0.id == selectedSample }) {
                    Form {
                        TextField("Sample ID", text: $samples[index].value.id, prompt: Text("A1"))
                        TextField("Formula", text: $samples[index].value.formula, prompt: Text("Enter value"))
                        TextField("Mass (mg)", text: $samples[index].value.mass_mg, prompt: Text("10"))
                        TextField("Width (mm)", text: $samples[index].value.width_mm, prompt: Text("Enter value"))
                        TextField("Thickness (mm)", text: $samples[index].value.thickness_mm, prompt: Text("Enter value"))
                        TextField("Contact Length (mm)", text: $samples[index].value.contact_length_mm, prompt: Text("Enter value"))
                        TextField("Notes", text: $samples[index].value.notes, prompt: Text("Enter value"))
                        LabeledContent("Conditions JSON") {
                            TextEditor(text: $samples[index].value.conditions)
                                .font(.system(.body, design: .monospaced))
                                .frame(minHeight: 65)
                        }
                    }
                    .formStyle(.grouped)
                    .frame(maxWidth: .infinity)
                }
            }
            HStack {
                Button("Add Sample", systemImage: "plus") {
                    let sample = SampleDraft(value: WorkbenchSample())
                    samples.append(sample)
                    selectedSample = sample.id
                }
                Button("Remove Sample", systemImage: "minus") {
                    samples.removeAll { $0.id == selectedSample }
                    selectedSample = samples.first?.id
                }
                .disabled(selectedSample == nil)
                Spacer()
                Button("Save Registry") { saveSamples(link: false) }
                Button("Link Selected Sample") { saveSamples(link: true) }
                    .buttonStyle(.borderedProminent)
                    .disabled(selectedSample == nil || workbench.selected.isEmpty)
            }
            Toggle("Apply sample defaults to selected datasets", isOn: $applyDefaults)
        }
    }

    private func saveSamples(link: Bool) {
        var values: [String: Any] = ["samples": samples.map { $0.value.values }]
        if link, let sample = samples.first(where: { $0.id == selectedSample }) {
            values["sample"] = sample.value.id
            values["override"] = applyDefaults
        }
        model.run("workbench_save_samples", values)
    }

    private func processingHistory(_ workbench: WorkbenchState) -> some View {
        ScrollView([.horizontal, .vertical]) {
            Text(workbench.history)
                .font(.system(.body, design: .monospaced))
                .textSelection(.enabled)
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .padding(11)
        }
        .background(Color(nsColor: .textBackgroundColor))
    }

    private func linkedFigure(_ state: WorkbenchState) -> some View {
        VStack(alignment: .leading) {
            Picker("Figure template", selection: Binding(get: { state.linked }, set: { value in
                model.run("workbench_link", ["template": value]) { ok in
                    if ok {
                        mapping = [:]
                        chi0 = model.workspace.workbench?.chi0 ?? ""
                        mass = ""
                        molar = ""
                    }
                }
            })) {
                Text("None").tag("")
                ForEach(Array(Set(state.templates + [state.linked])).filter { !$0.isEmpty }.sorted(), id: \.self) {
                    Text($0).tag($0)
                }
            }
            if !state.linked.isEmpty {
                if state.phaseRows {
                    HStack {
                        Button("Add Phase") { model.run("workbench_series", ["add": true]) }
                        Button("Remove last phase") { model.run("workbench_series", ["add": false]) }
                            .disabled(!state.slots.contains { $0.id == "phase_2_angle" })
                    }
                } else if state.repeatable {
                    HStack {
                        Button("Add series") { model.run("workbench_series", ["add": true]) }
                        Button("Remove last series") { model.run("workbench_series", ["add": false]) }
                    }
                }
                if state.available.isEmpty || recipe != state.recipe {
                    Text("Preview to bind recipe outputs.").font(.caption)
                } else {
                    ScrollView {
                        VStack {
                            ForEach(state.slots) { slot in
                                Picker(slot.name, selection: Binding(get: { mapping[slot.id] ?? "" },
                                    set: { mapping[slot.id] = $0 })) {
                                    Text("Select…").tag("")
                                    ForEach(state.available) { Text($0.name).tag($0.id) }
                                }
                            }
                        }
                    }.frame(maxHeight: 132)
                    HStack {
                        if state.chi0 != nil {
                            TextField("χ₀ (emu/(Oe mol))", text: $chi0, prompt: Text("0"))
                        }
                        if state.requiresMass {
                            TextField("Mass (mg)", text: $mass)
                            TextField("Molar mass", text: $molar)
                        }
                        Button("Create linked figure") { submit("linked") }
                            .disabled(state.busy || state.slots.contains { $0.required == true && mapping[$0.id, default: ""].isEmpty })
                    }
                }
            }
        }
    }

    private func submit(_ action: String, values: [String: Any] = [:]) {
        var request = values
        request["recipe"] = recipe
        request["bindings"] = mapping
        request["chi0"] = chi0
        request["mass"] = mass
        request["molar"] = molar
        model.run("workbench_\(action)", request)
    }

    private func replaceRecipe(_ success: Bool) {
        if success, let state = model.workspace.workbench {
            recipe = state.recipe
            mapping = state.linkedBindings
            chi0 = state.chi0 ?? ""
            mass = ""
            molar = ""
        }
    }

    private func loadRecipe() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [UTType(filenameExtension: "mdsr") ?? .data, .json]
        if panel.runModal() == .OK, let url = panel.url { model.run("workbench_load", ["path": url.path], completion: replaceRecipe) }
    }

    private func copy(_ rows: [WorkbenchRow]) {
        let headers = ["dataset", "sample", "method", "parameter", "value", "standard_error", "unit", "status", "conditions", "input_sha256"]
        let lines = ([headers] + rows.map(\.cells)).map { $0.joined(separator: "\t") }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(lines.joined(separator: "\n"), forType: .string)
    }
}

private struct SampleDraft: Identifiable {
    let id = UUID()
    var value: WorkbenchSample
}
