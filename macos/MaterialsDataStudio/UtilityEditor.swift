import AppKit
import SwiftUI
import UniformTypeIdentifiers

enum UtilityKind: String, CaseIterable, Identifiable, Codable, Hashable {
    case molarMass, radii, rasx

    var id: String { rawValue }
    var title: LocalizedStringKey {
        switch self {
        case .molarMass: "Molecular Weight Calculator"
        case .radii: "Shannon Radii"
        case .rasx: "RASX Converter"
        }
    }
}

struct UtilityEditor: View {
    let kind: UtilityKind
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var input = ""
    @State private var history: [Calculation] = []
    @State private var selection: Set<UUID> = []
    @State private var elements: [ElementCell] = []
    @State private var property = -1
    @State private var radii: [UtilityRadius] = []
    @State private var oxidation: Int?
    @State private var paths: [URL] = []
    @State private var destination: URL?
    @State private var outputFormat = "xy"
    @State private var overwrite = false
    @State private var conversions: [UtilityConversion] = []

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text(kind.title).font(.headline).accessibilityAddTraits(.isHeader)
                Spacer()
                if model.busy { ProgressView().controlSize(.small) }
                Button("Done") { dismiss() }.disabled(model.busy)
            }
            .padding(16)
            Group {
                switch kind {
                case .molarMass: molecularWeight
                case .radii: shannonRadii
                case .rasx: rasxConverter
                }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 16)
            .disabled(model.busy)
        }
        .frame(minWidth: kind == .radii ? 785 : 620, idealWidth: kind == .radii ? 870 : 700,
               minHeight: kind == .radii ? 665 : 400, idealHeight: kind == .radii ? 710 : 480)
        .onAppear {
            if kind == .radii {
                model.run("utility_elements") { ok in
                    if ok { elements = model.workspace.utility?.elements ?? [] }
                }
            }
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .interactiveDismissDisabled(model.busy)
        .alert(kind.title, isPresented: Binding(
            get: { model.error != nil }, set: { if !$0 { model.error = nil } }
        )) { Button("OK", role: .cancel) { model.error = nil } } message: { Text(model.error ?? "") }
    }

    private var molecularWeight: some View {
        VStack(alignment: .leading, spacing: 11) {
            HStack {
                TextField("Formula", text: $input, prompt: Text("Enter value")).onSubmit(calculate)
                Button("Calculate", action: calculate).buttonStyle(.borderedProminent)
                    .disabled(input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
            if let result = history.first {
                Text("\(result.mass.formatted(.number.precision(.significantDigits(1...8)))) g/mol")
                    .font(.system(.title2, design: .monospaced)).textSelection(.enabled)
            }
            Table(history, selection: $selection) {
                TableColumn("Formula", value: \.formula)
                TableColumn("Molar mass (g/mol)") { entry in
                    Text(entry.mass, format: .number.precision(.significantDigits(1...10))).monospacedDigit()
                }
            }
            HStack {
                Button("Remove Selected") {
                    history.removeAll { selection.contains($0.id) }
                    selection.removeAll()
                }
                .disabled(selection.isEmpty)
                Button("Clear History") {
                    history.removeAll()
                    selection.removeAll()
                }
                .disabled(history.isEmpty)
            }
        }
    }

    private func calculate() {
        let formula = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !formula.isEmpty else { return }
        model.run("utility_molar", ["formula": formula]) { success in
            if success, let mass = model.workspace.utility?.molarMass {
                history.insert(Calculation(formula: formula, mass: mass), at: 0)
            }
        }
    }

    private var shannonRadii: some View {
        VStack(alignment: .leading, spacing: 11) {
            HStack {
                TextField("Element Symbol", text: $input, prompt: Text("Si")).onSubmit(searchRadii)
                Button("Look Up", action: searchRadii).buttonStyle(.borderedProminent)
                    .disabled(input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
            if !elements.isEmpty {
                ElementGrid(elements: elements, property: $property, selected: input) { symbol in
                    input = symbol
                    searchRadii()
                }
            }
            if !radii.isEmpty {
                Picker("Oxidation State", selection: $oxidation) {
                    Text("Any").tag(Int?.none)
                    ForEach(Set(radii.map(\.oxidation_state)).sorted(), id: \.self) { state in
                        Text(state, format: .number).tag(Optional(state))
                    }
                }
            }
            Table(radii.filter { radius in oxidation.map { radius.oxidation_state == $0 } ?? true }) {
                TableColumn("Oxidation State") { Text($0.oxidation_state, format: .number) }
                TableColumn("Coordination", value: \.coordination)
                TableColumn("Spin", value: \.spin)
                TableColumn("Ionic Radius (Å)") { Text($0.ionic_radius_a, format: .number).monospacedDigit() }
                TableColumn("Crystal Radius (Å)") { Text($0.crystal_radius_a, format: .number).monospacedDigit() }
            }
        }
    }

    private func searchRadii() {
        let symbol = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !symbol.isEmpty else { return }
        model.run("utility_radii", ["symbol": symbol]) { success in
            if success {
                radii = model.workspace.utility?.radii ?? []
                oxidation = nil
                if radii.isEmpty { model.error = String(localized: "No Shannon radii for this element.") }
            }
        }
    }

    private var rasxConverter: some View {
        VStack(alignment: .leading, spacing: 11) {
            HStack {
                Button("Add RASX Files…") { chooseFiles() }
                if !conversions.isEmpty {
                    Button("Edit File List") { conversions = [] }
                }
                Spacer()
                Picker("Format", selection: $outputFormat) {
                    Text("XY").tag("xy")
                    Text("DAT").tag("dat")
                }
                .fixedSize()
            }
            if conversions.isEmpty {
                List(paths, id: \.self) { url in
                    HStack {
                        Label(url.lastPathComponent, systemImage: "doc").help(url.path)
                        Spacer()
                        Button(role: .destructive) { paths.removeAll { $0 == url } } label: {
                            Image(systemName: "minus.circle")
                        }
                        .buttonStyle(.borderless)
                        .accessibilityLabel("Remove File")
                    }
                }
                .overlay {
                    if paths.isEmpty { Text("Drop RASX files here").foregroundStyle(.secondary).allowsHitTesting(false) }
                }
            } else {
                Table(conversions) {
                    TableColumn("File", value: \.name)
                    TableColumn("Result") { row in
                        if let error = row.error {
                            Text(error).foregroundStyle(.red).help(error)
                        } else if let result = row.destination {
                            Text(URL(fileURLWithPath: result).lastPathComponent).help(result)
                                .contextMenu {
                                    Button("Reveal in Finder") {
                                        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: result)])
                                    }
                                }
                        }
                    }
                }
            }
            HStack {
                Button("Output Folder…") { chooseFolder() }
                Text(destination?.lastPathComponent ?? String(localized: "Source folders"))
                    .foregroundStyle(.secondary).lineLimit(1)
                if destination != nil { Button("Use Source Folders") { destination = nil } }
            }
            HStack {
                Toggle("Replace Existing Files", isOn: $overwrite)
                Spacer()
                Button("Convert") { convert() }.buttonStyle(.borderedProminent).disabled(paths.isEmpty)
            }
        }
        .dropDestination(for: URL.self) { urls, _ in addFiles(urls) }
    }

    @discardableResult
    private func addFiles(_ urls: [URL]) -> Bool {
        guard !model.busy, urls.allSatisfy({ $0.isFileURL && $0.pathExtension.lowercased() == "rasx" }) else { return false }
        var seen = Set(paths.map(\.standardizedFileURL))
        let added = urls.filter { seen.insert($0.standardizedFileURL).inserted }
        guard !added.isEmpty else { return false }
        paths.append(contentsOf: added)
        conversions = []
        return true
    }

    private func chooseFiles() {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = true
        panel.allowedContentTypes = [UTType(filenameExtension: "rasx") ?? .data]
        if panel.runModal() == .OK {
            addFiles(panel.urls)
        }
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        if panel.runModal() == .OK { destination = panel.url }
    }

    private func convert() {
        var values: [String: Any] = ["paths": paths.map(\.path), "format": outputFormat, "overwrite": overwrite]
        if let destination { values["directory"] = destination.path }
        model.run("utility_rasx", values) { success in
            if success { conversions = model.workspace.utility?.conversions ?? [] }
        }
    }
}

private struct Calculation: Identifiable {
    let id = UUID()
    let formula: String
    let mass: Double
}

private struct ElementGrid: View {
    let elements: [ElementCell]
    @Binding var property: Int
    let selected: String
    let select: (String) -> Void

    var body: some View {
        let values = property < 0 ? [] : elements.compactMap { $0.values[property] }
        let low = values.min() ?? 0
        let high = values.max() ?? 1
        VStack {
            HStack {
                Picker("Color by", selection: $property) {
                    Text("Element block").tag(-1)
                    Text("Atomic radius (Å)").tag(0)
                    Text("Covalent radius (Å)").tag(1)
                    Text("Pauling electronegativity").tag(2)
                }.fixedSize()
                Spacer()
                if property >= 0 {
                    Text(low, format: .number)
                    LinearGradient(colors: [.purple, .teal, .yellow], startPoint: .leading, endPoint: .trailing)
                        .frame(width: 100, height: 10)
                    Text(high, format: .number)
                    Text("Gray: no value").foregroundStyle(.secondary)
                }
            }
            Grid(horizontalSpacing: 3, verticalSpacing: 3) {
                ForEach(1...9, id: \.self) { row in
                    GridRow {
                        ForEach(1...18, id: \.self) { column in
                            if let cell = elements.first(where: { $0.row == row && $0.column == column }) {
                                element(cell, low, high)
                            } else {
                                Color.clear.frame(height: 33)
                            }
                        }
                    }
                }
            }
        }
    }

    private func element(_ cell: ElementCell, _ low: Double, _ high: Double) -> some View {
        let value = property < 0 ? nil : cell.values[property]
        let ratio = ((value ?? low) - low) / max(high - low, 1e-12)
        let blockColors: [String: Color] = ["s": .blue, "p": .orange, "d": .teal, "f": .purple]
        let fill = property < 0 ? blockColors[cell.block] ?? .gray
            : value == nil ? Color.gray : Color(hue: 0.76 - ratio * 0.6, saturation: 0.83, brightness: 0.87)
        return Button { select(cell.symbol) } label: {
            VStack(spacing: 0) {
                Text(String(cell.id)).font(.system(size: 9))
                Text(cell.symbol).font(.system(size: 12, weight: .medium))
            }.frame(maxWidth: .infinity, minHeight: 33)
                .background(fill.opacity(0.42), in: RoundedRectangle(cornerRadius: 5))
                .overlay(RoundedRectangle(cornerRadius: 5).stroke(selected == cell.symbol ? Color.accentColor : .clear, lineWidth: 2))
        }.buttonStyle(.plain).help(cell.symbol + " · " + (value.map { String($0) } ?? cell.block))
    }
}
