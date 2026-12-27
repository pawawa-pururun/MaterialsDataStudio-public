import SwiftUI

struct GraphAnalysisOptions: Decodable {
    struct Operation: Decodable, Identifiable {
        let id, title: String
        let methods: [String]
        let statistics: Bool
    }
    let operations: [Operation]
    let parameters: [String: [String]]
}

struct GraphAnalysisPreview: Decodable {
    let summary: String
    let command: String?
    let coefficients: [Double]?
    let residualX, residualY: [Double]?
    let residualCount: Int?
}

private struct AnalysisForm: Equatable {
    var category = "fit"
    var trace = ""
    var function = "line"
    var minimum = ""
    var maximum = ""
    var start = ""
    var end = ""
    var mask = ""
    var weighted = false
    var report = true
    var initial: [String: String] = [:]
    var held: Set<String> = []

    var operation = "ttest"
    var inputs = [""]
    var method = 0
    var endpoint = 0
    var dfMethod = 0
    var mean = "0"
    var alpha = "0.05"
    var tail = 4
    var count = "201"
    var seed = "0"
    var table = true
    var removeDC = false
    var axisWave = ""
    var destination = "W_ttest"

    mutating func choose(_ id: String) {
        operation = id
        method = 0
        tail = 4
        switch id {
        case "smooth": count = "5"
        case "resample": count = "2000"
        case "cwt", "stft": count = "32"
        default: count = "201"
        }
        destination = "W_" + id
    }

    func payload(names: [String]) -> [String: Any] {
        if category != "fit" {
            return ["operation": operation, "method": method, "inputs": inputs, "destination": destination,
                    "alpha": alpha, "tail": tail, "dfMethod": dfMethod, "mean": mean, "endpoint": endpoint,
                    "count": count, "seed": operation == "resample" ? seed : "0", "table": table, "removeDC": removeDC,
                    "axisWave": axisWave, "pointAxis": axisWave == "@native"]
        }
        var values: [String: Any] = ["operation": "fit", "model": function, "trace": trace,
                                     "weighted": weighted, "report": report, "mask": mask]
        if !minimum.isEmpty || !maximum.isEmpty { values["limits"] = [minimum, maximum] }
        if !start.isEmpty || !end.isEmpty { values["extent"] = [start, end] }
        if !held.isEmpty || initial.values.contains(where: { !$0.isEmpty }) {
            values["initial"] = names.map { initial[$0] ?? "" }
            values["held"] = names.indices.filter { held.contains(names[$0]) }
        }
        return values
    }
}

struct GraphAnalysisEditor: View {
    @ObservedObject var model: WorkspaceModel
    var initialTrace: String = ""
    @Environment(\.dismiss) private var dismiss
    @State private var form = AnalysisForm()
    @State private var roiBounds = ""
    @State private var roiMode = "profile_x"
    @State private var roiWave = ""
    @State private var roiName = "ROI"
    @State private var sharing = false
    @State private var script = ""
    @State private var scripts: [String] = []
    @State private var diagnostics: [String] = []
    @State private var catalogue: GraphAnalysisOptions?
    @State private var preview: GraphAnalysisPreview?
    @State private var problem: String?
    private var fitting: Bool { form.category == "fit" }
    private var statistical: Bool { form.category == "statistics" }
    private var waves: [WorkspaceItem] { model.workspace.waves ?? [] }
    private var series: [String] { model.workspace.series ?? [] }
    private var operations: [GraphAnalysisOptions.Operation] {
        (catalogue?.operations ?? []).filter { $0.statistics == statistical }
    }
    private var parameters: [String] {
        if form.function.hasPrefix("poly"), let part = form.function.split(separator: ":").last,
           let order = Int(part), (2...10).contains(order) {
            return (0...order).map { "c\($0)" }
        }
        return catalogue?.parameters[form.function] ?? []
    }

    var body: some View {
        VStack(spacing: 0) {
            Picker("Analysis", selection: $form.category) {
                Text("Curve Fitting").tag("fit").disabled(series.isEmpty)
                Text("Statistics").tag("statistics")
                Text("Signal processing").tag("signal")
            }
            .pickerStyle(.segmented).labelsHidden().padding(14)
            .disabled(model.busy)
            HSplitView {
                Form {
                    if fitting { fitFields } else { waveFields }
                    documentTools
                }
                .formStyle(.grouped)
                .frame(minWidth: 395, idealWidth: 433)
                .disabled(model.busy)
                previewPane.frame(minWidth: 314, idealWidth: 350)
            }
            Divider()
            HStack {
                if model.busy { TaskStatus(model: model) }
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction).disabled(model.busy)
                Button("Preview Result") { submit(false) }
                    .disabled(model.busy || catalogue == nil ||
                              (fitting ? form.trace.isEmpty : form.inputs.contains("")))
                Button(fitting ? "Fit and Add Curve" : "Apply") { submit(true) }
                    .keyboardShortcut(.defaultAction)
                    .disabled(model.busy || preview == nil)
            }.padding(16)
        }
        .frame(minWidth: 748, idealWidth: 836, minHeight: 510, idealHeight: 622)
        .interactiveDismissDisabled(model.busy)
        .onAppear {
            form.trace = series.contains(initialTrace) ? initialTrace : series.first ?? ""
            if form.trace.isEmpty { form.category = "statistics" }
            form.inputs = [model.workspace.traces?.first { $0.id == form.trace }?.wave ?? waves.first?.id ?? ""]
            model.run("graph_analysis_info") { ok in
                if ok {
                    catalogue = model.workspace.graphAnalysisOptions
                    scripts = model.workspace.scripts ?? []
                    diagnostics = model.workspace.compatibilityNotes ?? []
                }
                else { showFailure() }
            }
        }
        .onChange(of: form.category) { _, category in
            if category != "fit" { form.choose(category == "statistics" ? "ttest" : "smooth") }
        }
        .onChange(of: form.function) { _, _ in form.initial = [:]; form.held = [] }
        .onChange(of: form) { _, _ in preview = nil; problem = nil }
    }

    private var documentTools: some View {
        Group {
            DisclosureGroup("Image region") {
                Picker("Image wave", selection: $roiWave) {
                    Text("Select…").tag("")
                    ForEach(waves) { Text($0.name).tag($0.id) }
                }
                TextField("X min, X max, Y min, Y max", text: $roiBounds)
                Picker("Operation", selection: $roiMode) {
                    ForEach(["profile_x", "profile_y", "sum", "mean", "integral"], id: \.self) { Text($0).tag($0) }
                }
                TextField("Destination", text: $roiName)
                Button("Extract Region") {
                    model.run("graph_roi", ["wave": roiWave, "bounds": roiBounds,
                                             "operation": roiMode, "name": roiName]) { ok in
                        if ok { dismiss() } else { showFailure() }
                    }
                }.disabled(roiWave.isEmpty || roiBounds.isEmpty)
            }
            DisclosureGroup("Processing history") {
                Menu("Choose Step") {
                    ForEach(scripts.indices, id: \.self) { i in
                        Button(String(scripts[i].prefix(60))) { script = scripts[i] }
                    }
                }.disabled(scripts.isEmpty)
                TextEditor(text: $script).font(.body.monospaced()).frame(height: 75)
                Button("Run Reviewed Command") {
                    model.run("graph_command", ["source": script]) { ok in
                        if ok { dismiss() } else { showFailure() }
                    }
                }.disabled(script.isEmpty)
            }
            DisclosureGroup("Igor compatibility") {
                Text(diagnostics.isEmpty ? "No reported issues" : diagnostics.joined(separator: "\n"))
                    .font(.caption).textSelection(.enabled)
            }
            Button("Review Sharing Copy…") {
                model.run("graph_share") { ok in
                    if ok { sharing = true } else { showFailure() }
                }
            }
            .sheet(isPresented: $sharing) {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Included graphs and waves").font(.headline)
                    Text("Labels, annotations and plotted data are retained. Check for sensitive information.")
                    List(model.workspace.sharingNames ?? [], id: \.self) { Text($0) }
                    HStack {
                        Button("Cancel") { sharing = false }
                        Spacer()
                        Button("Save Copy…") {
                            if let path = model.destination(suffix: "mdsg") {
                                sharing = false
                                model.run("graph_share", ["path": path, "reviewed": model.workspace.sharingNames ?? []]) { ok in
                                    if !ok { showFailure() }
                                }
                            }
                        }
                    }
                }.padding().frame(width: 470, height: 390)
            }
        }
    }

    private func showFailure() {
        problem = model.error
        model.error = nil
    }

    private func submit(_ apply: Bool) {
        if fitting {
            if !form.held.isEmpty || form.initial.values.contains(where: { !$0.isEmpty }) {
                guard parameters.allSatisfy({ Double(form.initial[$0] ?? "")?.isFinite == true }) else {
                    problem = String(localized: "Enter every initial value or leave them all blank.")
                    return
                }
            }
            guard form.minimum.isEmpty == form.maximum.isEmpty, form.start.isEmpty == form.end.isEmpty else {
                problem = String(localized: "Enter both limits or leave them blank.")
                return
            }
        }
        var request = form.payload(names: parameters)
        request["apply"] = apply
        problem = nil
        model.run("graph_analysis", request) { ok in
            guard ok else { showFailure(); return }
            if apply { dismiss() }
            else { preview = model.workspace.graphAnalysisPreview }
        }
    }

    @ViewBuilder private var fitFields: some View {
        Section("Curve Fitting") {
            Picker("Trace", selection: $form.trace) {
                ForEach(series, id: \.self) { Text($0).tag($0) }
            }
            Picker("Model", selection: $form.function) {
                ForEach(model.workspace.graphFitModels ?? ["line"], id: \.self) { name in
                    Text(LocalizedStringKey(["line": "Linear", "gauss": "Gaussian", "lor": "Lorentzian"][name] ?? name)).tag(name)
                }
            }
            TextField("Minimum X", text: $form.minimum, prompt: Text("Automatic"))
            TextField("Maximum X", text: $form.maximum, prompt: Text("Automatic"))
            Picker("Mask wave", selection: $form.mask) {
                Text("None").tag("")
                ForEach(waves) { wave in Text(wave.id).tag(wave.id) }
            }
            Text("Nonzero mask values include the corresponding points.").font(.caption).foregroundStyle(.secondary)
            Toggle("Weight by Y Uncertainty", isOn: $form.weighted)
        }
        Section("Initial coefficients") {
            Text("Preview with automatic values first, or fill all coefficients.").font(.caption).foregroundStyle(.secondary)
            ForEach(parameters, id: \.self) { key in
                HStack {
                    Text(LocalizedStringKey(key)).lineLimit(2)
                    Spacer()
                    TextField(key, text: Binding(
                        get: { form.initial[key] ?? "" }, set: { form.initial[key] = $0 }
                    ), prompt: Text("Automatic")).labelsHidden().frame(width: 126)
                    Toggle("Hold", isOn: Binding(
                        get: { form.held.contains(key) },
                        set: { if $0 { form.held.insert(key) } else { form.held.remove(key) } }
                    )).toggleStyle(.checkbox)
                }
            }
            Button("Reset coefficients") { form.initial = [:]; form.held = [] }
        }
        Section("Output curve") {
            TextField("Minimum X", text: $form.start, prompt: Text("Automatic"))
            TextField("Maximum X", text: $form.end, prompt: Text("Automatic"))
            Toggle("Add Fit Report to Graph", isOn: $form.report)
        }
    }

    private var hint: LocalizedStringKey {
        switch form.operation {
        case "chi": return "Observed counts, then expected counts with the same total."
        case "anova2": return "One matrix or a 3D array with balanced replicates."
        case "correlate": return "Reference first, then signal. Use the same wave twice for autocorrelation."
        case "convolve": return "Kernel first, then signal."
        case "interpolate": return "Y values first, optionally followed by strictly monotonic X values."
        case "filter": return "Signal, numerator coefficients and, for IIR, denominator coefficients."
        case "smooth": return "Smoothing changes the selected working wave. Use Undo to restore it."
        case "ttest": return form.method == 0 ? "Select one wave." : "Select two waves in comparison order."
        case "circular": return "Use angles in radians."
        default: return "Choose input waves in calculation order."
        }
    }

    @ViewBuilder private var waveFields: some View {
        Section("Method") {
            Picker("Operation", selection: Binding(get: { form.operation }, set: { form.choose($0) })) {
                ForEach(operations) { item in Text(LocalizedStringKey(item.title)).tag(item.id) }
            }
            if let operation = operations.first(where: { $0.id == form.operation }) {
                Picker("Method", selection: $form.method) {
                    ForEach(operation.methods.indices, id: \.self) { i in
                        Text(LocalizedStringKey(operation.methods[i])).tag(i)
                    }
                }
            }
        }
        Section("Input waves") {
            Text(hint).font(.callout).foregroundStyle(.secondary)
            if ["differentiate", "integrate", "fft"].contains(form.operation) {
                Picker("X coordinates", selection: $form.axisWave) {
                    Text("From plotted series").tag("")
                    Text("Wave scaling").tag("@native")
                    ForEach(waves) { Text($0.id).tag($0.id) }
                }
            }
            ForEach(form.inputs.indices, id: \.self) { i in
                HStack {
                    Picker("\(i + 1)", selection: Binding(
                        get: { form.inputs.indices.contains(i) ? form.inputs[i] : "" },
                        set: { if form.inputs.indices.contains(i) { form.inputs[i] = $0 } }
                    )) {
                        Text("Choose a Wave").tag("")
                        ForEach(waves) { wave in Text(wave.id).tag(wave.id) }
                    }
                    Button("Move up", systemImage: "arrow.up") {
                        form.inputs.swapAt(i, i - 1)
                    }.disabled(i == 0).labelStyle(.iconOnly)
                    Button("Remove", systemImage: "minus.circle") {
                        form.inputs.remove(at: i)
                    }.disabled(form.inputs.count <= 1).labelStyle(.iconOnly)
                }
            }
            Button("Add input wave") { form.inputs.append("") }
        }
        Section("Settings") {
            if statistical { statisticalFields } else { processingFields }
            if form.operation != "smooth" { TextField("Output wave name", text: $form.destination) }
        }
    }

    @ViewBuilder private var statisticalFields: some View {
        TextField("Significance level", text: $form.alpha)
        if ["ttest", "ftest", "correlation", "ks", "rank", "contingency"].contains(form.operation) {
            Picker("Alternative hypothesis", selection: $form.tail) {
                Text("Two-sided").tag(4)
                Text(form.operation == "ks" ? "F1 > F2 (CDF)" : "Greater").tag(1)
                Text(form.operation == "ks" ? "F1 < F2 (CDF)" : "Less").tag(2)
            }
        }
        if form.operation == "ttest" {
            if form.method == 0 { TextField("Hypothesized mean", text: $form.mean) }
            if form.method == 1 {
                Picker("Degrees of freedom", selection: $form.dfMethod) {
                    Text("Welch (fractional DF)").tag(0)
                    Text("Welch (integer DF)").tag(1)
                    Text("Equal variances").tag(2)
                }
            }
        }
        if form.operation == "resample" {
            TextField("Resamples", text: $form.count)
            TextField("Random seed", text: $form.seed)
        }
        Toggle("Show labelled result table", isOn: $form.table)
    }

    @ViewBuilder private var processingFields: some View {
        switch form.operation {
        case "smooth":
            TextField("Passes or window width", text: $form.count)
            Picker("End handling", selection: $form.endpoint) {
                Text("Bounce").tag(0)
                Text("Wrap").tag(1)
                Text("Zero").tag(2)
                Text("Repeat").tag(3)
            }
        case "interpolate", "lomb": TextField("Output points", text: $form.count)
        case "cwt": TextField("Maximum scale", text: $form.count)
        case "stft": TextField("Window length", text: $form.count)
        case "correlate": Toggle("Remove mean", isOn: $form.removeDC)
        default: EmptyView()
        }
    }

    private var previewPane: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text("Preview").font(.headline)
                if let problem { Text(problem).foregroundStyle(.red) }
                if let preview {
                    if let x = preview.residualX, let y = preview.residualY {
                        ResidualPreview(x: x, y: y, count: preview.residualCount ?? x.count)
                    }
                    Text(preview.summary).font(.system(.callout, design: .monospaced))
                    if let values = preview.coefficients {
                        Button("Use as initial values") {
                            form.initial = Dictionary(uniqueKeysWithValues: zip(parameters, values.map { String($0) }))
                        }
                    }
                    if let command = preview.command {
                        Divider()
                        Text("Graph Commands").font(.headline)
                        Text(command).font(.system(.caption, design: .monospaced))
                    }
                } else if problem == nil {
                    Text("Preview before applying. Your document is unchanged until you apply.")
                        .foregroundStyle(.secondary)
                }
            }.textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading).padding(16)
        }
    }
}

private struct ResidualPreview: View {
    let x, y: [Double]
    let count: Int

    var body: some View {
        let left = x.min() ?? 0
        let right = x.max() ?? 1
        let magnitude = max(abs(y.min() ?? 0), abs(y.max() ?? 0))
        VStack(alignment: .leading) {
            Text("Residuals").font(.headline)
            Text("±\(magnitude, format: .number.precision(.significantDigits(1...5)))").monospacedDigit()
            Canvas { context, size in
                let zero = size.height / 2
                var line = Path()
                line.move(to: CGPoint(x: 0, y: zero))
                line.addLine(to: CGPoint(x: size.width, y: zero))
                context.stroke(line, with: .color(.secondary), lineWidth: 1)
                for (a, b) in zip(x, y) {
                    let px = (a - left) / (right > left ? right - left : 1) * (size.width - 4)
                    let py = zero - b / (magnitude > 0 ? magnitude : 1) * (zero - 2)
                    context.fill(Path(ellipseIn: CGRect(x: px, y: py - 2, width: 4, height: 4)), with: .color(.accentColor))
                }
            }.frame(height: 154)
            HStack { Text(left.formatted()); Spacer(); Text("X"); Spacer(); Text(right.formatted()) }
            if count > x.count { Text("Preview points: \(x.count) / \(count)") }
        }
        .font(.caption)
    }
}
