import Foundation
import SwiftUI

struct AnalysisOptionEditor: View {
    let option: AnalysisOption
    let apply: (Any) -> Void
    @State private var number = ""
    @State private var dragStart: Double?

    var body: some View {
        if let choices = option.choices, let index = option.index {
            Picker(option.label, selection: Binding(get: { index }, set: { apply($0) })) {
                ForEach(Array(choices.enumerated()), id: \.offset) { position, label in
                    Text(label).tag(position)
                }
            }
            .pickerStyle(.menu)
        } else if let enabled = option.enabled {
            Toggle(option.label, isOn: Binding(get: { enabled }, set: { apply($0) }))
        } else if let value = option.number {
            LabeledContent {
                TextField(LocalizedStringKey(option.label), text: $number)
                    .labelsHidden()
                    .multilineTextAlignment(.trailing)
                    .monospacedDigit()
                    .frame(maxWidth: 100)
                    .onAppear { number = String(value) }
                    .onSubmit {
                        if let next = Double(number), next.isFinite {
                            apply(next)
                        } else {
                            number = String(value)
                        }
                    }
            } label: {
                Label(LocalizedStringKey(option.label), systemImage: "arrow.left.and.right")
                    .labelStyle(.titleAndIcon)
                    .contentShape(Rectangle())
                    .help("Drag to adjust")
                    .gesture(DragGesture(minimumDistance: 3)
                        .onChanged { gesture in
                            if dragStart == nil { dragStart = value }
                            let initial = dragStart ?? value
                            let step = max(abs(initial) / 200, 0.0001)
                            let updated = initial + Double(gesture.translation.width) * step
                            number = String(format: "%.6f", clamp(updated))
                        }
                        .onEnded { _ in
                            dragStart = nil
                            if let next = Double(number) { apply(next) }
                        }
                    )
                    .accessibilityAdjustableAction { direction in
                        let step = max(abs(value) / 200, 0.0001)
                        switch direction {
                        case .increment: apply(clamp(value + step))
                        case .decrement: apply(clamp(value - step))
                        @unknown default: break
                        }
                    }
            }
        }
    }

    private func clamp(_ number: Double) -> Double {
        min(option.maximum ?? number, max(option.minimum ?? number, number))
    }
}

struct QuickFitEditor: View {
    let series: [String]
    let apply: ([String: Any]) -> Void
    @State private var trace = ""
    @State private var model = "line"
    @State private var minimum = ""
    @State private var maximum = ""

    var body: some View {
        DisclosureGroup("Quick Fit") {
            VStack(alignment: .leading, spacing: 8) {
                Picker("Trace", selection: $trace) {
                    ForEach(series, id: \.self) { Text($0).tag($0) }
                }
                Picker("Model", selection: $model) {
                    Text("Linear").tag("line")
                    Text("Gaussian").tag("gaussian")
                    Text("Lorentzian").tag("lorentzian")
                }
                HStack {
                    TextField("Minimum X", text: $minimum)
                    TextField("Maximum X", text: $maximum)
                }
                Button("Fit and Add Curve") {
                    var values: [String: Any] = ["trace": trace, "model": model]
                    if let lower = Double(minimum), let upper = Double(maximum) {
                        values["limits"] = [lower, upper]
                    }
                    apply(values)
                }
                .disabled(trace.isEmpty || !validRange)
            }
            .padding(.top, 8)
        }
        .onAppear { trace = series.first ?? "" }
    }

    private var validRange: Bool {
        if minimum.isEmpty && maximum.isEmpty { return true }
        guard let lower = Double(minimum), let upper = Double(maximum) else { return false }
        return lower.isFinite && upper.isFinite && lower < upper
    }
}

struct DataTable: View {
    let page: TablePage
    @ObservedObject var model: WorkspaceModel
    @State private var cell: Cell?
    @State private var value = ""

    private struct Cell: Identifiable {
        let row: Int
        let column: Int
        var id: String { "\(row):\(column)" }
    }

    private let width: CGFloat = 124

    var body: some View {
        VStack(spacing: 0) {
            ScrollView([.horizontal, .vertical]) {
                VStack(alignment: .leading, spacing: 0) {
                    HStack(spacing: 0) {
                        Text("Row").frame(width: 55, alignment: .trailing)
                        ForEach(Array(page.columns.enumerated()), id: \.offset) { _, label in
                            Text(label).lineLimit(1).help(label)
                                .frame(width: width, alignment: .trailing)
                        }
                    }
                    .font(.caption.weight(.semibold))
                    .padding(.vertical, 10)
                    Divider()
                    ForEach(Array(page.rows.enumerated()), id: \.offset) { index, row in
                        HStack(spacing: 0) {
                            Text("\(page.start + index)").foregroundStyle(.secondary)
                                .frame(width: 55, alignment: .trailing)
                            ForEach(Array(row.enumerated()), id: \.offset) { column, text in
                                Button {
                                    value = text
                                    cell = Cell(row: page.start + index, column: column)
                                } label: {
                                    Text(text).lineLimit(1).frame(width: width, alignment: .trailing)
                                        .contentShape(Rectangle())
                                }
                                .help(text)
                                .buttonStyle(.plain)
                            }
                        }
                        .font(.system(.callout, design: .monospaced))
                        .padding(.vertical, 5)
                        .background(index.isMultiple(of: 2) ? Color.primary.opacity(0.035) : Color.clear)
                    }
                }
                .padding(.horizontal, 14)
            }
            Divider()
            HStack {
                Button("Previous Page", systemImage: "chevron.left") {
                    model.run("table_page", ["start": page.start - 50])
                }
                .disabled(page.start == 0)
                Spacer()
                Text(page.rows.isEmpty ? "No rows" : "\(page.start + 1)–\(page.start + page.rows.count) of \(page.total)")
                    .font(.caption).foregroundStyle(.secondary).monospacedDigit()
                Spacer()
                Button("Next Page", systemImage: "chevron.right") {
                    model.run("table_page", ["start": page.start + 50])
                }
                .disabled(page.start + page.rows.count >= page.total)
            }
            .labelStyle(.iconOnly)
            .padding(10)
        }
        .disabled(model.busy)
        .sheet(item: $cell) { selected in
            VStack(alignment: .leading, spacing: 14) {
                Text(page.columns[selected.column]).font(.headline)
                TextField("Value", text: $value)
                HStack {
                    Spacer()
                    Button("Cancel") { cell = nil }.keyboardShortcut(.cancelAction)
                    Button("Apply") {
                        cell = nil
                        model.run("cell", ["row": selected.row, "column": selected.column, "value": value])
                    }
                    .keyboardShortcut(.defaultAction)
                }
            }
            .padding(22)
            .frame(width: 310)
        }
    }
}

struct ImportMappingEditor: View {
    let mapping: ImportMapping
    @ObservedObject var model: WorkspaceModel
    @State private var start: Int
    @State private var x = 0
    @State private var y = 1
    @State private var sigma = -1
    @State private var axis = "two_theta"
    @State private var unit = "counts"

    init(mapping: ImportMapping, model: WorkspaceModel) {
        self.mapping = mapping
        self.model = model
        _start = State(initialValue: mapping.start)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Map Measurement Columns").font(.title3.weight(.semibold))
            Text(URL(fileURLWithPath: mapping.path).lastPathComponent)
                .foregroundStyle(.secondary)
            Form {
                TextField("First data row", value: $start, format: .number)
                Picker("X", selection: $x) { columns }
                Picker("Intensity", selection: $y) { columns }
                Picker("Standard uncertainty", selection: $sigma) {
                    Text("None").tag(-1)
                    columns
                }
                Picker("Source unit", selection: $axis) {
                    Text("2θ (degrees)").tag("two_theta")
                    Text("2θ (radians)").tag("radians")
                    Text("TOF (µs)").tag("tof")
                }
                TextField("Intensity unit", text: $unit)
            }
            if !mapping.rows.isEmpty {
                Divider()
                Text("Sample values").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                ForEach(Array(mapping.rows.enumerated()), id: \.offset) { _, row in
                    Text(row.prefix(8).joined(separator: "    "))
                        .font(.system(.caption, design: .monospaced))
                        .lineLimit(1)
                }
            }
            HStack {
                Spacer()
                Button("Cancel") { model.run("cancel_import") }.keyboardShortcut(.cancelAction)
                Button("Import") {
                    model.run("import", [
                        "path": mapping.path,
                        "options": ["delimiter": "Auto", "start": start, "x": x, "y": y,
                                    "sigma": sigma < 0 ? NSNull() : sigma as Any,
                                    "axis": axis, "y_unit": unit] as [String: Any]
                    ])
                }
                .keyboardShortcut(.defaultAction)
                .disabled(start < 1 || x == y || sigma == x || sigma == y)
            }
        }
        .padding(22)
        .frame(width: 455)
        .disabled(model.busy)
    }

    private var columns: some View {
        ForEach(Array(mapping.columns.enumerated()), id: \.offset) { index, name in
            Text(name).tag(index)
        }
    }
}

struct GraphCommands: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var source = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Graph Commands").font(.title3.weight(.semibold))
            Text("Run analysis and editing commands on the active graph document.")
                .font(.callout).foregroundStyle(.secondary)
            ScrollView {
                Text((model.workspace.commandOutput ?? []).joined(separator: "\n"))
                    .font(.system(.callout, design: .monospaced))
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                    .padding(8)
            }
            .frame(height: 190)
            .background(.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
            TextField("Command", text: $source)
                .font(.system(.body, design: .monospaced))
                .accessibilityIdentifier("graph-command")
                .onSubmit(run)
            HStack {
                Button("List Commands") { model.run("graph_command", ["source": "Help"]) }
                Spacer()
                Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Run", action: run)
                    .disabled(source.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(22)
        .frame(width: 570)
        .disabled(model.busy)
    }

    private func run() {
        guard !model.busy, !source.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        model.run("graph_command", ["source": source])
        source = ""
    }
}

struct CifSimulationEditor: View {
    let cif: CifPreview
    @ObservedObject var model: WorkspaceModel
    @State private var radiation: String
    @State private var wavelength: Double
    @State private var minimum = 1.0
    @State private var maximum = 90.0
    @State private var broadened = true
    @State private var width = 0.15

    init(cif: CifPreview, model: WorkspaceModel) {
        self.cif = cif
        self.model = model
        _radiation = State(initialValue: cif.radiation)
        _wavelength = State(initialValue: cif.wavelength)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            Text("Simulate Diffraction").font(.title3.weight(.semibold))
            Text(URL(fileURLWithPath: cif.path).lastPathComponent).foregroundStyle(.secondary)
            Form {
                Picker("Radiation", selection: $radiation) {
                    ForEach(cif.presets.keys.sorted(), id: \.self) { Text($0).tag($0) }
                }
                TextField("Wavelength (Å)", value: $wavelength, format: .number.precision(.fractionLength(6)))
                TextField("Minimum 2θ (°)", value: $minimum, format: .number)
                TextField("Maximum 2θ (°)", value: $maximum, format: .number)
                Toggle("Gaussian broadened profile", isOn: $broadened)
                if broadened {
                    TextField("FWHM (°)", value: $width, format: .number)
                }
            }
            HStack {
                Spacer()
                Button("Cancel") { model.run("cancel_import") }.keyboardShortcut(.cancelAction)
                Button("Simulate") {
                    model.run("import", [
                        "path": cif.path,
                        "options": ["radiation": radiation, "wavelength": wavelength,
                                    "minimum": minimum, "maximum": maximum, "width": width,
                                    "broadened": broadened] as [String: Any]
                    ])
                }
                .keyboardShortcut(.defaultAction)
                .disabled(!valid)
            }
        }
        .padding(22)
        .frame(width: 410)
        .disabled(model.busy)
        .onChange(of: radiation) { _, value in
            if let preset = cif.presets[value] ?? nil { wavelength = preset }
        }
    }

    private var valid: Bool {
        (0.01...10).contains(wavelength) && minimum >= 0 && maximum <= 180
            && minimum < maximum && (!broadened || (0.001...20).contains(width))
    }
}

struct GraphCreationEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var kind = "graph"
    @State private var name = ""
    @State private var x = ""
    @State private var y = ""

    // The shared command grammar accepts single-quoted object references.
    // Offer only names that can be represented without changing their value.
    private var waves: [WorkspaceItem] {
        (model.workspace.waves ?? []).filter {
            !$0.id.contains("'") && !$0.id.contains("\\") && !$0.id.contains(where: \.isNewline)
        }
    }

    private var validName: Bool {
        name.range(of: "^[A-Za-z_][A-Za-z_0-9]*$", options: .regularExpression) != nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            Text("Create Graph or Table").font(.title3.weight(.semibold))
            Form {
                Picker("Document item", selection: $kind) {
                    Text("XY Graph").tag("graph")
                    Text("Data Table").tag("table")
                }
                .pickerStyle(.segmented)
                TextField("Name", text: $name)
                if kind == "graph" {
                    Picker("X Wave", selection: $x) {
                        Text("Sample Index").tag("")
                        waveChoices
                    }
                }
                Picker(kind == "graph" ? "Y Wave" : "Data Wave", selection: $y) {
                    waveChoices
                }
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Create") {
                    let command = if kind == "graph" {
                        "Display/N=\(name) '\(y)'" + (x.isEmpty ? "" : " vs '\(x)'")
                    } else {
                        "Edit/N=\(name) '\(y)'"
                    }
                    model.run("graph_command", ["source": command])
                    dismiss()
                }
                .keyboardShortcut(.defaultAction)
                .disabled(!validName || y.isEmpty || model.busy)
            }
        }
        .padding(22)
        .frame(width: 420)
        .onAppear {
            y = waves.first?.id ?? ""
            let existing = Set((model.workspace.items ?? []).map(\.id))
                .union((model.workspace.tables ?? []).map(\.id))
            let number = (1...existing.count + 1).first { !existing.contains("Figure\($0)") } ?? 1
            name = "Figure\(number)"
        }
    }

    private var waveChoices: some View {
        ForEach(waves) { wave in
            Text(wave.id).tag(wave.id)
        }
    }
}
