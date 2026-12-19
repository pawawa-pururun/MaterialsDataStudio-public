import AppKit
import SwiftUI

struct PeakFitEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var tab = "prepare"
    @State private var settings: [String: String] = [:]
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
                    Text(tab == "prepare" ? fit.backgroundStatus : fit.progressLabel)
                        .font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                    Spacer()
                    if fit.busy && tab == "fit" {
                        ProgressView(value: Double(fit.progress), total: 100).frame(width: 92)
                    }
                }
                .padding(.horizontal, 16).padding(.vertical, 8)
            }
            .frame(minWidth: 820, idealWidth: 1050, minHeight: 580, idealHeight: 715)
            .background(Color(nsColor: .windowBackgroundColor))
            .onAppear { load(fit.fields) }
            .onChange(of: fit.fields) { _, fields in load(fields) }
            .onChange(of: fit.backgroundReady) { _, ready in if ready { tab = "fit" } }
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
            picker("Experimental Dataset", key: "dataset", fit: fit)
            picker("CIF Phase", key: "phase", fit: fit)
            Picker("Peak Fit Settings", selection: $tab) {
                Text("Background").tag("prepare")
                Text("Fit Model").tag("fit")
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if tab == "prepare" {
                        fields(fit.background)
                        Button("Apply arPLS Background") { submit("background", fit: fit) }
                            .buttonStyle(.borderedProminent)
                            .disabled(fit.choices["dataset"]?.items.isEmpty != false)
                    } else {
                        modelSettings(fit)
                    }
                }
                .padding(.trailing, 4)
            }
        }
        .padding(14)
        .background(Color(nsColor: .controlBackgroundColor))
        .disabled(fit.busy || model.busy)
    }

    private func modelSettings(_ fit: FitState) -> some View {
        Group {
            if !fit.backgroundReady {
                Text("Apply the background before fitting.").foregroundStyle(.secondary).font(.caption)
            }
            if fit.choices["phase"]?.items.isEmpty != false {
                Text("Import and simulate a CIF phase in XRD.").foregroundStyle(.secondary).font(.caption)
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
                    .disabled(!fit.phaseEnabled || !fit.backgroundReady || fit.choices["phase"]?.items.isEmpty != false)
                Button("Undo Fit") { model.run("peak_fit_undo") }.disabled(!fit.canUndo)
            }
            Menu("Use as Sequential Template…") {
                Button("Current Parameters") { submit("template", fit: fit) }
                Button("Fitted Parameters") { submit("template", fit: fit, extra: ["fitted": true]) }
                    .disabled(!fit.hasResult)
            }.disabled(fit.sequenceFit || !fit.backgroundReady || fit.choices["phase"]?.items.isEmpty != false)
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
                            if !model.workspace.hasGraph || model.mayReplace() { model.run("peak_fit_transfer") }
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
                       "Calc. intensity", "Fitted Area", "FWHM (°)", "Status"]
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
