import UniformTypeIdentifiers
import AppKit
import Foundation
import SwiftUI

struct AnalysisOptionEditor: View {
    let option: AnalysisOption
    let apply: (Any) -> Void
    @State private var number = ""
    @State private var text = ""
    @State private var dragStart: Double?

    var body: some View {
        if let choices = option.choices, let index = option.index {
            VStack(alignment: .leading, spacing: 4) {
                Text(LocalizedStringKey(option.label)).foregroundStyle(.secondary)
                Picker(LocalizedStringKey(option.label), selection: Binding(get: { index }, set: { apply($0) })) {
                    ForEach(Array(choices.enumerated()), id: \.offset) { position, label in
                        Text(label).tag(position)
                    }
                }
                .labelsHidden()
                .pickerStyle(.menu)
                .frame(maxWidth: .infinity, alignment: .leading)
                .help(choices.indices.contains(index) ? choices[index] : "")
            }
        } else if let enabled = option.enabled {
            Toggle(LocalizedStringKey(option.label), isOn: Binding(get: { enabled }, set: { apply($0) }))
        } else if let current = option.text {
            VStack(alignment: .leading, spacing: 4) {
                Text(LocalizedStringKey(option.label)).foregroundStyle(.secondary)
                TextField(LocalizedStringKey(option.label), text: $text)
                    .labelsHidden()
                    .onAppear { text = current }
                    .onChange(of: current) { _, value in text = value }
                    .onSubmit { apply(text) }
            }
        } else if let value = option.number {
            LabeledContent {
                TextField(LocalizedStringKey(option.label), text: $number)
                    .labelsHidden()
                    .multilineTextAlignment(.trailing)
                    .monospacedDigit()
                    .frame(minWidth: 68, maxWidth: 92)
                    .onAppear { number = String(value) }
                    .onChange(of: value) { _, next in number = String(next) }
                    .onSubmit {
                        if let next = Double(number), next.isFinite {
                            apply(next)
                        } else {
                            number = String(value)
                        }
                    }
            } label: {
                Text(LocalizedStringKey(option.label))
                    .fixedSize(horizontal: false, vertical: true)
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
    let models: [String]
    let summary: String?
    let apply: ([String: Any]) -> Void
    @State private var trace = ""
    @State private var model = "line"
    @State private var minimum = ""
    @State private var maximum = ""
    @State private var weighted = false
    @State private var addReport = false

    var body: some View {
        DisclosureGroup("Quick Fit") {
            VStack(alignment: .leading, spacing: 8) {
                Picker("Trace", selection: $trace) {
                    ForEach(series, id: \.self) { Text($0).tag($0) }
                }
                Picker("Model", selection: $model) {
                    ForEach(models, id: \.self) { name in
                        Text(LocalizedStringKey(["line": "Linear", "gauss": "Gaussian", "lor": "Lorentzian"][name] ?? name)).tag(name)
                    }
                }
                HStack {
                    TextField("Minimum X", text: $minimum)
                    TextField("Maximum X", text: $maximum)
                }
                Toggle("Weight by Y Uncertainty", isOn: $weighted)
                Toggle("Add Fit Report to Graph", isOn: $addReport)
                Button("Fit and Add Curve") {
                    var values: [String: Any] = ["trace": trace, "model": model, "weighted": weighted, "report": addReport]
                    if let lower = Double(minimum), let upper = Double(maximum) {
                        values["limits"] = [lower, upper]
                    }
                    apply(values)
                }
                .disabled(trace.isEmpty || !validRange)
                if let summary {
                    Text(summary).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                }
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

struct FitResultsGrid: View {
    let rows: [[String]]

    var body: some View {
        ScrollView(.horizontal) {
            Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 6) {
                GridRow {
                    Text("Parameter")
                    Text("Value")
                    Text("Std. error")
                    Text("Unit")
                    Text("State")
                }.fontWeight(.medium).foregroundStyle(.secondary)
                Divider()
                ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                    GridRow {
                        ForEach(Array(row.enumerated()), id: \.offset) { index, value in
                            if index == 0 || index == 4 {
                                Text(LocalizedStringKey(value))
                            } else {
                                Text(verbatim: value).monospacedDigit()
                            }
                        }
                    }
                }
            }
            .font(.caption).textSelection(.enabled).fixedSize()
            .padding(.bottom, 6)
        }
    }
}

struct TraceAppearanceEditor: View {
    let traces: [GraphTrace]
    @ObservedObject var model: WorkspaceModel
    @State private var selected = ""

    var body: some View {
        DisclosureGroup("Trace Appearance") {
            VStack(alignment: .leading, spacing: 8) {
                Picker("Trace", selection: $selected) {
                    ForEach(traces) { Text($0.id).tag($0.id) }
                }
                if let trace = traces.first(where: { $0.id == selected }) {
                    HStack {
                        Button {
                            model.run("graph_trace", ["trace": trace.id, "field": "move", "value": -1])
                        } label: { Label("Move up", systemImage: "arrow.up") }
                        .disabled(trace.id == traces.first?.id)
                        Button {
                            model.run("graph_trace", ["trace": trace.id, "field": "move", "value": 1])
                        } label: { Label("Move down", systemImage: "arrow.down") }
                        .disabled(trace.id == traces.last?.id)
                    }
                    TraceAppearanceFields(trace: trace) { property, value in
                        model.run("graph_trace", ["trace": trace.id, "field": property, "value": value])
                    }
                    .id(trace.id)
                }
            }
            .padding(.top, 8)
        }
        .onAppear { selected = traces.first?.id ?? "" }
        .onChange(of: traces.map(\.id)) { _, names in
            if !names.contains(selected) { selected = names.first ?? "" }
        }
    }
}

private struct TraceAppearanceFields: View {
    let trace: GraphTrace
    let apply: (String, Any) -> Void
    @State private var color = Color.accentColor

    var body: some View {
        Toggle("Visible", isOn: Binding(get: { trace.visible }, set: { apply("visible", $0) }))
        Picker("Trace Mode", selection: Binding(get: { trace.mode ?? 0 }, set: { apply("mode", $0) })) {
            Text("Lines").tag(0)
            Text("Dots").tag(2)
            Text("Markers").tag(3)
            Text("Lines and Markers").tag(4)
            Text("Histogram Bars").tag(5)
            Text("Steps").tag(6)
            if let mode = trace.mode, ![0, 2, 3, 4, 5, 6].contains(mode) { Text("Custom").tag(mode) }
        }
        HStack {
            ColorPicker("Color", selection: $color, supportsOpacity: true)
            Button("Apply") { applyColor() }
        }
        .onAppear { readColor(trace.color) }
        .onChange(of: trace.color) { _, hex in readColor(hex) }
        dimension("Line width (pt)", key: "line_width", value: trace.lineWidth ?? 1)
        dimension("Marker size (pt)", key: "marker_size", value: trace.markerSize ?? 3)
        Text("\(trace.wave) · \(trace.axis)").font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
    }

    private func dimension(_ label: String, key: String, value: Double) -> some View {
        AnalysisOptionEditor(option: AnalysisOption(id: key, label: label, choices: nil, index: nil,
                                                   enabled: nil, number: value, minimum: 0.01, maximum: 100, text: nil)) {
            apply(key, $0)
        }
        .id("\(key)-\(value)")
    }

    private func readColor(_ hex: String?) {
        if let hex, let rgb = Int(hex.dropFirst().prefix(6), radix: 16), hex.first == "#", [7, 9].contains(hex.count) {
            let alpha = hex.count == 9 ? Int(hex.suffix(2), radix: 16) ?? 255 : 255
            color = Color(red: Double((rgb >> 16) & 255) / 255,
                          green: Double((rgb >> 8) & 255) / 255, blue: Double(rgb & 255) / 255, opacity: Double(alpha) / 255)
        } else {
            color = .accentColor
        }
    }

    private func applyColor() {
        guard let srgb = NSColor(color).usingColorSpace(.sRGB) else { return }
        let components = [srgb.redComponent, srgb.greenComponent, srgb.blueComponent, srgb.alphaComponent]
        let hex = components.map { channel in String(format: "%02X", Int((min(1, max(0, channel)) * 255).rounded())) }.joined()
        apply("color", "#\(hex)")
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
            .background(Color(nsColor: .textBackgroundColor))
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
        (model.workspace.waves ?? []).filter(\.canUseInGraphCommand)
    }

    private var validName: Bool {
        let existing = kind == "table" ? model.workspace.tables : model.workspace.items
        return name.range(of: "^[A-Za-z_][A-Za-z_0-9]*$", options: .regularExpression) != nil
            && existing?.contains(where: { $0.id == name }) != true
    }

    private var xWaves: [WorkspaceItem] {
        waves.filter { $0.waveRank == 1 }
    }

    private var yWaves: [WorkspaceItem] {
        waves.filter { wave in
            let rank = wave.waveRank
            switch kind {
            case "image": return wave.canDisplayAsImage
            case "box", "violin", "table": return rank == 1 || rank == 2
            default: return rank == 1
            }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            Text("Create Graph or Table").font(.title3.weight(.semibold))
            Form {
                Picker("Document item", selection: $kind) {
                    Text("XY Graph").tag("graph")
                    Text("Image Plot").tag("image")
                    Text("Box Plot").tag("box")
                    Text("Violin Plot").tag("violin")
                    Text("Data Table").tag("table")
                }
                TextField("Name", text: $name)
                if kind == "graph" || kind == "box" || kind == "violin" {
                    Picker("X Wave", selection: $x) {
                        Text("Sample Index").tag("")
                        waveChoices(xWaves)
                    }
                }
                Picker(kind == "graph" ? "Y Wave" : "Data Wave", selection: $y) {
                    if yWaves.isEmpty { Text("None").tag("") }
                    waveChoices(yWaves)
                }
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Create", action: create)
                .keyboardShortcut(.defaultAction)
                .disabled(!validName || y.isEmpty || model.busy)
            }
        }
        .padding(22)
        .frame(width: 420)
        .onAppear {
            y = yWaves.first?.id ?? ""
            let existing = Set((model.workspace.items ?? []).map(\.id))
                .union((model.workspace.tables ?? []).map(\.id))
            let number = (1...existing.count + 1).first { !existing.contains("Figure\($0)") } ?? 1
            name = "Figure\(number)"
        }
        .onChange(of: kind) { _, _ in
            if !yWaves.contains(where: { $0.id == y }) { y = yWaves.first?.id ?? "" }
        }
        .alert("Create Graph or Table", isPresented: Binding(
            get: { model.error != nil }, set: { if !$0 { model.error = nil } }
        )) { Button("OK", role: .cancel) { model.error = nil } } message: { Text(model.error ?? "") }
    }

    private func waveChoices(_ waves: [WorkspaceItem]) -> some View {
        ForEach(waves) { wave in
            Text(wave.id).tag(wave.id)
        }
    }

    private func create() {
        let window = "Display/N=\(name)"
        let xReference = x.isEmpty ? "" : " vs '\(x)'"
        let command: String
        switch kind {
        case "image": command = "\(window)\nAppendImage '\(y)'"
        case "box": command = "\(window)\nAppendBoxPlot '\(y)'\(xReference)"
        case "violin": command = "\(window)\nAppendViolinPlot '\(y)'\(xReference)"
        case "table": command = "Edit/N=\(name) '\(y)'"
        default: command = "\(window) '\(y)'\(xReference)"
        }
        model.run("graph_command", ["source": command]) { success in
            guard success else { return }
            if kind == "table" { model.run("table", ["value": name, "wave": false]) }
            else { model.run("select", ["value": name]) }
            dismiss()
        }
    }
}

struct PlotInfo: Decodable {
    let axes: [[Double]]
    let withoutLegend: Data?
}

struct AnalysisPreview: View {
    let image: NSImage
    let info: PlotInfo?
    @State private var legend = true
    @State private var cursor = false
    @State private var focused = false
    @State private var reading = ""
    @State private var zoom: CGFloat = 1
    @State private var saveError: String?

    private var displayed: NSImage {
        if !legend, let data = info?.withoutLegend, let alternate = NSImage(data: data) {
            return alternate
        }
        return image
    }

    var body: some View {
        panel(expanded: false)
            .sheet(isPresented: $focused) {
                panel(expanded: true).padding().frame(minWidth: 760, minHeight: 540)
            }
            .alert("Export failed", isPresented: Binding(
                get: { saveError != nil }, set: { if !$0 { saveError = nil } }
            )) { Button("OK") {} } message: { Text(saveError ?? "") }
    }

    private func panel(expanded: Bool) -> some View {
        VStack(spacing: 4) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack {
                    Button { zoom = 1 } label: { Label("Auto range", systemImage: "arrow.up.left.and.arrow.down.right") }
                        .help("Auto range")
                    Button { zoom = min(zoom * 1.5, 6) } label: { Label("Zoom In", systemImage: "plus.magnifyingglass") }
                        .disabled(zoom >= 6).help("Zoom In")
                    Toggle(isOn: $legend) { Label("Legend", systemImage: "list.bullet.rectangle") }
                        .disabled(info?.withoutLegend == nil).help("Legend")
                    Toggle(isOn: $cursor) { Label("Cursor", systemImage: "scope") }.help("Cursor")
                    Button(action: save) { Label("Export PNG…", systemImage: "square.and.arrow.up") }.help("Export PNG…")
                    Button { focused = !expanded } label: {
                        Label(expanded ? "Done" : "Focus plot", systemImage: expanded ? "xmark" : "arrow.up.left.and.down.right.magnifyingglass")
                    }.help(expanded ? "Done" : "Focus plot")
                }.labelStyle(.iconOnly).toggleStyle(.button).controlSize(.small)
            }
            if cursor { Text(reading.isEmpty ? " " : reading).monospacedDigit().font(.caption) }
            GeometryReader { proxy in
                let scale = min(proxy.size.width / image.size.width, proxy.size.height / image.size.height) * zoom
                let width = image.size.width * scale
                let height = image.size.height * scale
                ScrollView([.horizontal, .vertical]) {
                    Image(nsImage: displayed).resizable().frame(width: width, height: height)
                        .onContinuousHover { phase in
                            guard cursor, case .active(let point) = phase else { reading = ""; return }
                            reading = coordinates(Double(point.x / width), 1 - Double(point.y / height))
                        }
                        .frame(minWidth: proxy.size.width, minHeight: proxy.size.height)
                }
            }
        }
    }

    private func coordinates(_ x: Double, _ y: Double) -> String {
        for a in info?.axes ?? [] where a.count == 8 {
            let u = (x - a[0]) / a[2], v = (y - a[1]) / a[3]
            if (0...1).contains(u), (0...1).contains(v) {
                return String(format: "x %.6g   y %.6g", a[4] + u * (a[5] - a[4]), a[6] + v * (a[7] - a[6]))
            }
        }
        return ""
    }

    private func save() {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.png]
        panel.nameFieldStringValue = "Plot.png"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            guard let tiff = displayed.tiffRepresentation,
                  let data = NSBitmapImageRep(data: tiff)?.representation(using: .png, properties: [:])
            else { throw CocoaError(.fileWriteUnknown) }
            try data.write(to: url, options: .atomic)
        } catch { saveError = error.localizedDescription }
    }
}
