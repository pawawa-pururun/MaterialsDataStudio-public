import AppKit
import SwiftUI

struct PeakFitEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var settings: [String: String] = [:]
    @State private var editIndex: Int?
    @State private var phaseName = ""
    @State private var spaceGroup = ""
    @State private var cell = ""
    @State private var appendPhase = true
    @State private var confirmation: FitConfirmation?
    @State private var applied: Set<String> = ["lattice", "profile"]

    var body: some View {
        if let fit = model.workspace.fit {
            VStack(spacing: 0) {
                HStack(spacing: 12) {
                    Text("Peak Fitting").font(.headline).accessibilityAddTraits(.isHeader)
                    Spacer()
                    if fit.busy {
                        ProgressView().controlSize(.small)
                        if fit.canStop { Button("Stop") { model.run("peak_fit_stop") }.disabled(model.busy) }
                    }
                    Button("Done") {
                        if fit.sequenceFit { returnToSequence(apply: false) }
                        else { model.run("peak_fit_close") { if $0 { dismiss() } } }
                    }
                        .disabled(fit.busy || model.busy)
                }
                .padding(16)
                HSplitView {
                    inspector(fit)
                        .frame(minWidth: 302, idealWidth: 352, maxWidth: 450, maxHeight: .infinity)
                    results(fit)
                        .frame(minWidth: 490, maxWidth: .infinity, maxHeight: .infinity)
                        .layoutPriority(1)
                }
                Divider()
                HStack {
                    Text(fit.progressLabel)
                        .font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                    Spacer()
                    if fit.busy {
                        ProgressView(value: Double(fit.progress), total: 100).frame(width: 92)
                    }
                }
                .padding(.horizontal, 16).padding(.vertical, 8)
            }
            .frame(minWidth: 820, idealWidth: 1050, minHeight: 580, idealHeight: 715)
            .background(Color(nsColor: .windowBackgroundColor))
            .onAppear { load(fit.fields) }
            .onChange(of: fit.fields) { _, fields in load(fields) }
            .onChange(of: fit.warnings) { _, warnings in
                if !warnings.isEmpty {
                    confirmation = FitConfirmation(title: "Parameter Correlation Warning", message: warnings.joined(separator: "\n\n")) {
                        submit("run", fit: fit, extra: ["confirmed": true])
                    }
                }
            }
            .task(id: fit.busy && model.error == nil) {
                while !Task.isCancelled && model.workspace.fit?.busy == true && model.error == nil {
                    try? await Task.sleep(for: .milliseconds(400))
                    if !Task.isCancelled { model.run("peak_fit_poll") }
                }
            }
            .alert(item: $confirmation) { item in
                Alert(title: Text(item.title), message: Text(item.message),
                      primaryButton: .default(Text("Continue"), action: item.action), secondaryButton: .cancel())
            }
            .alert("Peak Fitting", isPresented: Binding(
                get: { model.error != nil }, set: { if !$0 { model.error = nil } }
            )) {
                Button("OK", role: .cancel) { model.error = nil }
            } message: { Text(model.error ?? "") }
        }
    }

    private func inspector(_ fit: FitState) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            if !fit.sequenceFit {
                HStack {
                    Menu(fit.externalEngine ?? "MDS") {
                        Button("MDS") { submit("engine", fit: fit, extra: ["engine": "MDS"]) }
                        ForEach(["GSAS-II", "FullProf"], id: \.self) { name in
                            Button("Connect \(name)…") {
                                let panel = NSOpenPanel()
                                panel.canChooseFiles = false
                                panel.canChooseDirectories = true
                                panel.message = "Choose a trusted installation. A test refinement will run."
                                panel.prompt = "Connect"
                                if panel.runModal() == .OK, let url = panel.url {
                                    submit("engine", fit: fit, extra: ["engine": name, "folder": url.path])
                                }
                            }
                        }
                    }
                    if let options = fit.engineOptions {
                        EngineControls(options: options) { submit("options", fit: fit, extra: $0) }
                    }
                    Menu("Restore…") {
                        ForEach(fit.revisions.indices.reversed(), id: \.self) { i in
                            Button(fit.revisions[i]) { submit("restore", fit: fit, extra: ["index": i]) }
                        }
                    }.disabled(fit.revisions.isEmpty)
                }
            }
            picker("Experimental Dataset", key: "dataset", fit: fit)
            picker("CIF Phase", key: "phase", fit: fit)
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if !fit.sequenceFit { phaseList(fit) }
                    DisclosureGroup("Optional background") {
                        Text(fit.backgroundStatus).font(.caption)
                        fields(fit.background)
                        Button("Apply arPLS Background") { submit("background", fit: fit) }
                            .buttonStyle(.borderedProminent)
                            .disabled(fit.choices["dataset"]?.items.isEmpty != false)
                    }
                    modelSettings(fit)
                }
                .padding(.trailing, 4)
            }
        }
        .padding(14)
        .background(Color(nsColor: .controlBackgroundColor))
        .disabled(fit.busy || model.busy)
    }

    private func phaseList(_ fit: FitState) -> some View {
        DisclosureGroup("Le Bail · Phases") {
            ForEach(fit.phaseNames.indices, id: \.self) { i in
                HStack {
                    Text(fit.phaseNames[i])
                    Spacer()
                    Button("Edit") {
                        editIndex = i
                        phaseName = fit.phaseNames[i]
                        spaceGroup = fit.phaseGroups[i]
                        cell = fit.phaseCells[i]
                    }
                    Button("Remove") { editIndex = nil; submit("models", fit: fit, extra: ["remove": i]) }
                }.buttonStyle(.borderless)
            }
            if let index = editIndex, fit.phaseNames.indices.contains(index) {
                HStack {
                    Button("Update Phase") {
                        submit("models", fit: fit, extra: ["replace": index, "name": phaseName, "group": spaceGroup, "cell": cell])
                        editIndex = nil
                    }
                    Button("Cancel") { editIndex = nil }
                }
            }
            if fit.phaseNames.isEmpty {
                Toggle("Keep selected CIF", isOn: $appendPhase)
            }
            Menu("Add CIF Phase") {
                ForEach(fit.availablePhases.keys.sorted(), id: \.self) { key in
                    Button(fit.availablePhases[key] ?? key) {
                        submit("models", fit: fit, extra: ["cif": key, "append": appendPhase])
                    }
                }
            }.disabled(fit.availablePhases.isEmpty)
            TextField("Phase name", text: $phaseName)
            TextField("Space group", text: $spaceGroup)
            TextField("a b c (Å) α β γ (°)", text: $cell)
            Button("Add Phase") {
                submit("models", fit: fit, extra: ["name": phaseName, "group": spaceGroup,
                                                  "cell": cell, "append": appendPhase])
            }.disabled(editIndex != nil || phaseName.isEmpty || spaceGroup.isEmpty || cell.isEmpty)
        }
    }

    private func modelSettings(_ fit: FitState) -> some View {
        Group {

            if fit.choices["phase"]?.items.isEmpty != false {
                Text("Add a phase or import a CIF in XRD.").foregroundStyle(.secondary).font(.caption)
            }
            Toggle("Enable selected phase", isOn: Binding(get: { fit.phaseEnabled }, set: {
                submit("settings", fit: fit, extra: ["phaseEnabled": $0])
            }))
            picker("Radiation", key: "radiation", fit: fit)
            picker("Intensity Model", key: "intensity_mode", fit: fit)
            picker("Weighting", key: "weighting", fit: fit)
            picker("Loss", key: "loss", fit: fit)
            fields(fit.settings)
            Button("Use Full Range") { submit("full_range", fit: fit) }
            HStack {
                Button("Run Fit") { submit("run", fit: fit) }
                    .buttonStyle(.borderedProminent)
                    .disabled(!fit.phaseEnabled || fit.choices["phase"]?.items.isEmpty != false)
                Button("Undo Fit") { model.run("peak_fit_undo") }.disabled(!fit.canUndo)
            }
            Menu("Use as Sequential Template…") {
                Button("Current Parameters") { submit("template", fit: fit) }
                Button("Fitted Parameters") { submit("template", fit: fit, extra: ["fitted": true]) }
                    .disabled(!fit.hasResult)
            }.disabled(fit.sequenceFit || fit.choices["phase"]?.items.isEmpty != false)
            DisclosureGroup("Refinement Parameters") {
                ForEach(fit.parameters.filter { !$0.name.hasPrefix("area_") }) { parameter in
                    parameterEditor(parameter, fit: fit)
                }
                .padding(.top, 7)
            }
        }
    }

    private func parameterEditor(_ parameter: FitParameter, fit: FitState) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Toggle(LocalizedStringKey(parameter.label), isOn: Binding(get: { parameter.refine }, set: {
                submit("parameter", fit: fit, extra: ["id": parameter.id, "field": "refine", "value": $0])
            }))
            .toggleStyle(.checkbox)
            HStack {
                NumericFitField("Value", value: parameter.value) { change(parameter, "value", $0, fit: fit) }
                NumericFitField("Lower", value: parameter.lower) { change(parameter, "lower", $0, fit: fit) }
                NumericFitField("Upper", value: parameter.upper) { change(parameter, "upper", $0, fit: fit) }
            }
            if let error = parameter.standard_error {
                Text("Standard error: \(error.formatted(.number.precision(.significantDigits(1...6))))")
                    .font(.caption).monospacedDigit().textSelection(.enabled)
            }
            Text(parameter.unit + " · " + parameter.status).font(.caption2).foregroundStyle(.secondary)
        }
    }

    private func change(_ parameter: FitParameter, _ field: String, _ value: Double, fit: FitState) {
        submit("parameter", fit: fit, extra: ["id": parameter.id, "field": field, "value": value])
    }

    private func results(_ fit: FitState) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            if let preview = model.fitPreview {
                AnalysisPreview(model: model, image: preview, info: model.fitPlotInfo,
                                setRange: fit.busy ? nil : { low, high in
                    settings["fit_min"] = String(low)
                    settings["fit_max"] = String(high)
                    submit("settings", fit: fit)
                })
                    .accessibilityLabel("Peak fitting preview")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .padding(14)
            } else {
                ContentUnavailableView("Peak Fitting Preview", systemImage: "waveform.path.ecg")
                    .frame(maxHeight: .infinity)
            }
            Divider()
            if !fit.groups.isEmpty {
                reflectionTable(fit).frame(height: 120)
                Divider()
            }
            if !fit.status.isEmpty || !fit.progressDetails.isEmpty {
                VStack(alignment: .leading, spacing: 3) {
                    Text("Fit log").font(.headline)
                    ScrollView {
                        Text([fit.status, fit.progressDetails].filter { !$0.isEmpty }.joined(separator: "\n"))
                            .font(.system(.caption, design: .monospaced)).textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .defaultScrollAnchor(fit.busy ? .bottom : .top)
                }
                .padding(8).frame(height: 122)
                Divider()
            }
            HStack {
                if fit.sequenceFit {
                    Button("Apply to Sequence") { returnToSequence(apply: true) }
                        .disabled(!fit.hasResult)
                } else {
                Menu("Apply to Simulation") {
                    fitOption("Lattice Parameters", "lattice")
                    fitOption("Wavelength", "wavelength")
                    fitOption("Zero and Displacement Shifts", "shifts")
                    fitOption("Profile FWHM", "profile")
                    fitOption("Phase Scale", "scale")
                    Divider()
                    Button("Apply Values") { model.run("peak_fit_apply", ["options": applied.sorted()]) }
                        .disabled(applied.isEmpty)
                }
                }
                Menu("Export Fit") {
                    if !fit.sequenceFit {
                        Button("Plot with results") {
                            model.replacing("graph") { model.run("peak_fit_transfer") }
                        }
                        Divider()
                    }
                    ForEach(["png", "pdf", "svg", "tiff"], id: \.self) { ext in
                        Button("Export \(ext.uppercased())…") { export(ext, kind: "figure") }
                    }
                    Divider()
                    ForEach(["csv", "tsv", "dat", "itx"], id: \.self) { ext in
                        Button("Export \(ext.uppercased())…") { export(ext, kind: "data") }
                    }
                }
                Spacer()
            }
            .padding(12)
            .disabled(!fit.hasResult || fit.busy || model.busy)
        }
    }

    private func reflectionTable(_ fit: FitState) -> some View {
        let parameters = Dictionary(uniqueKeysWithValues: fit.parameters.map { ($0.id, $0) })
        let headers = ["Group", "Phase", "hkl", "Calc. 2θ (°)", "Fit 2θ (°)", "Calc. d (Å)", "Fit d (Å)",
                       "Calc. intensity", fit.externalEngine == "GSAS-II" ? "Fobs²" : (fit.externalEngine == "FullProf" ? "Intensity" : "Fitted Area"), "FWHM (°)", "Status"]
        let widths: [CGFloat] = [55, 120, 160, 95, 95, 95, 95, 110, 100, 95, 140]
        return ScrollView([.horizontal, .vertical]) {
            LazyVStack(alignment: .leading, pinnedViews: [.sectionHeaders]) {
                Section {
                    ForEach(fit.groups) { group in
                        HStack {
                            Toggle("Refine Area", isOn: Binding(get: {
                                parameters["area_\(group.id)"]?.refine ?? false
                            }, set: { value in
                                submit("parameter", fit: fit, extra: ["id": "area_\(group.id)", "field": "refine", "value": value])
                            }))
                            .labelsHidden().toggleStyle(.checkbox).frame(width: 88)
                            .disabled(parameters["area_\(group.id)"] == nil)
                            ForEach(headers.indices, id: \.self) { i in
                                let text = group.cells[i]
                                Text(text).lineLimit(1).frame(width: widths[i], alignment: .leading)
                                    .help(text).textSelection(.enabled)
                            }
                        }.monospacedDigit()
                    }
                } header: {
                    HStack {
                        Text("Refine Area").frame(width: 88)
                        ForEach(headers.indices, id: \.self) { i in
                            Text(LocalizedStringKey(headers[i])).frame(width: widths[i], alignment: .leading)
                        }
                    }.font(.headline).padding(.vertical, 4).background(.background)
                }
            }
        }
        .disabled(fit.busy || model.busy)
    }

    private func fitOption(_ title: LocalizedStringKey, _ key: String) -> some View {
        Toggle(title, isOn: Binding(get: { applied.contains(key) }, set: { enabled in
            if enabled { applied.insert(key) } else { applied.remove(key) }
        }))
    }

    private func picker(_ title: LocalizedStringKey, key: String, fit: FitState) -> some View {
        Picker(title, selection: Binding(get: { fit.choices[key]?.selected ?? "" }, set: { value in
            let values: [String: Any] = ["key": key, "value": value, "confirmed": true]
            if fit.hasResult && (key == "dataset" || key == "phase") {
                confirmation = FitConfirmation(title: "Clear Current Fit?", message: String(localized: "Changing the dataset or phase clears the current fit result.")) {
                    submit("choose", fit: fit, extra: values)
                }
            } else {
                submit("choose", fit: fit, extra: values)
            }
        })) {
            if fit.choices[key]?.items.isEmpty != false { Text("None").tag("") }
            ForEach(fit.choices[key]?.items ?? []) { item in
                Group {
                    if key == "dataset" || key == "phase" { Text(verbatim: item.name) }
                    else { Text(LocalizedStringKey(item.name)) }
                }.tag(item.id)
            }
        }.disabled(fit.sequenceFit && (key == "phase" || key == "dataset"))
    }

    private func returnToSequence(apply: Bool) {
        model.run("peak_fit_return", ["apply": apply]) { success in
            if success {
                model.reopenSequence = true
                dismiss()
            }
        }
    }

    private func fields(_ fields: [WorkspaceField]) -> some View {
        Grid(alignment: .leading, horizontalSpacing: 10, verticalSpacing: 7) {
            ForEach(fields) { field in
                GridRow {
                    Text(LocalizedStringKey(field.label))
                    TextField(LocalizedStringKey(field.label), text: Binding(
                        get: { settings[field.id] ?? display(field) }, set: { settings[field.id] = $0 }
                    ), prompt: Text("Enter value"))
                    .labelsHidden().monospacedDigit().frame(minWidth: 65, maxWidth: 125)
                }
            }
        }
    }

    private func display(_ field: WorkspaceField) -> String {
        field.text ?? field.value?.formatted(.number.grouping(.never).precision(.fractionLength(0...9))) ?? ""
    }

    private func load(_ fields: [WorkspaceField]) {
        settings = Dictionary(uniqueKeysWithValues: fields.map { ($0.id, display($0)) })
    }

    private func submit(_ action: String, fit: FitState, extra: [String: Any] = [:]) {
        var request = extra
        var numeric: [String: Double] = [:]
        for field in fit.fields {
            guard let text = settings[field.id], text != display(field) else { continue }
            if field.value != nil {
                guard let value = fitNumber(text) else {
                    model.error = String(localized: "Enter a valid numeric value for \(NSLocalizedString(field.label, comment: "Peak fitting setting")).")
                    return
                }
                numeric[field.id] = value
            } else {
                request[field.id] = text
            }
        }
        request["numeric"] = numeric
        model.run("peak_fit_\(action)", request) { ok in
            if ok && action == "template" {
                model.reopenSequence = true
                dismiss()
            }
        }
    }

    private func export(_ suffix: String, kind: String) {
        guard let path = model.destination(suffix: suffix) else { return }
        let url = URL(fileURLWithPath: path)
        let prefix = url.deletingPathExtension().lastPathComponent
        let companions = ["\(prefix)_parameters.\(suffix)", "\(prefix)_reflections.\(suffix)", "\(prefix)_analysis_log.txt"]
        let existing = companions.filter { FileManager.default.fileExists(atPath: url.deletingLastPathComponent().appendingPathComponent($0).path) }
        if kind == "data" && !existing.isEmpty {
            confirmation = FitConfirmation(title: "Overwrite Fit Files?", message: existing.joined(separator: "\n")) {
                model.run("peak_fit_data", ["path": path, "overwrite": true])
            }
        } else {
            model.run("peak_fit_\(kind)", ["path": path])
        }
    }
}

private struct FitConfirmation: Identifiable {
    let id = UUID()
    let title: LocalizedStringKey
    let message: String
    let action: () -> Void
}

private func fitNumber(_ input: String) -> Double? {
    let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
    let formatter = NumberFormatter()
    formatter.numberStyle = .decimal
    guard let value = Double(text) ?? formatter.number(from: text)?.doubleValue, value.isFinite else { return nil }
    return value
}

private struct NumericFitField: View {
    let label: LocalizedStringKey
    let value: Double
    let commit: (Double) -> Void
    @State private var text = ""

    init(_ label: LocalizedStringKey, value: Double, commit: @escaping (Double) -> Void) {
        self.label = label
        self.value = value
        self.commit = commit
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(.caption2).foregroundStyle(.secondary)
            TextField(label, text: $text, prompt: Text("Enter value"))
                .labelsHidden().monospacedDigit()
                .onSubmit {
                    if let next = fitNumber(text), next != value { commit(next) }
                    else { text = formatted }
                }
        }
        .onAppear { text = formatted }
        .onChange(of: value) { _, _ in text = formatted }
    }

    private var formatted: String {
        String(value)
    }
}

struct EngineOptions: Codable {
    let backend: String
    var fields: [String: String]
    let choices: [String: [String]]
    let flags: [String]
    var selected: [String]
}

struct EngineControls: View {
    let options: EngineOptions
    let apply: ([String: Any]) -> Void
    @State private var editing = false

    var body: some View {
        Button("Engine settings…") { editing = true }
            .sheet(isPresented: $editing) {
                EngineSheet(draft: options, apply: apply)
            }
    }
}

private struct EngineSheet: View {
    @State var draft: EngineOptions
    let apply: ([String: Any]) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var presets: [String: EngineOptions] = [:]
    private var key: String { "refinement.presets." + draft.backend }

    private func fieldBinding(_ key: String) -> Binding<String> {
        Binding(get: { draft.fields[key] ?? "" }, set: { draft.fields[key] = $0 })
    }

    private func persist() {
        if let data = try? JSONEncoder().encode(presets) {
            UserDefaults.standard.set(data, forKey: key)
        }
    }

    var body: some View {
        VStack {
            HStack {
                Menu("Presets") {
                    ForEach(presets.keys.sorted(), id: \.self) { title in
                        Button(title) {
                            if let value = presets[title] { draft = value; name = title }
                        }
                    }
                }.fixedSize()
                TextField("Preset name", text: $name)
                Button(presets[name] == nil ? "Save" : "Overwrite") {
                    presets[name] = draft
                    persist()
                }.disabled(name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                Button("Delete", role: .destructive) {
                    presets.removeValue(forKey: name)
                    persist()
                }.disabled(presets[name] == nil)
            }
            Form {
                Section(draft.backend) {
                    ForEach(draft.choices.keys.sorted(), id: \.self) { field in
                        Picker(field, selection: fieldBinding(field)) {
                            ForEach(draft.choices[field] ?? [], id: \.self) { Text($0).tag($0) }
                        }
                    }
                }
                Section("Instrument and broadening") {
                    Text("Radius in mm, Size in µm. Separate values with commas and four-value peak rows with semicolons.")
                        .font(.caption)
                    ForEach(draft.fields.keys.sorted().filter { draft.choices[$0] == nil }, id: \.self) { field in
                        TextField(field, text: fieldBinding(field))
                    }
                }
                Section("Refine") {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 125), alignment: .leading)]) {
                        ForEach(draft.flags, id: \.self) { flag in
                            Toggle(flag, isOn: Binding(get: { draft.selected.contains(flag) }, set: { on in
                                draft.selected.removeAll { $0 == flag }
                                if on { draft.selected.append(flag) }
                            })).toggleStyle(.checkbox)
                        }
                    }
                }
            }.formStyle(.grouped)
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Apply") {
                    apply(["fields": draft.fields, "selected": draft.selected])
                    dismiss()
                }.keyboardShortcut(.defaultAction)
            }
        }.padding().frame(width: 600, height: 590)
        .onAppear {
            if let data = UserDefaults.standard.data(forKey: key) {
                presets = (try? JSONDecoder().decode([String: EngineOptions].self, from: data)) ?? [:]
            }
        }
    }
}
