import AppKit
import SwiftUI
import UniformTypeIdentifiers

enum UtilityKind: String, CaseIterable, Identifiable {
    case molarMass, radii, rasx

    var id: String { rawValue }
    var title: LocalizedStringKey {
        switch self {
        case .molarMass: "Molecular Weight Calculator"
        case .radii: "Shannon Radii"
        case .rasx: "RASX Converter"
        }
    }

    var icon: String {
        switch self {
        case .molarMass: "scalemass"
        case .radii: "atom"
        case .rasx: "arrow.left.arrow.right"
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
                Label(kind.title, systemImage: kind.icon).font(.headline)
                Spacer()
                if model.busy { ProgressView().controlSize(.small) }
                Button("Done") { dismiss() }.disabled(model.busy)
            }
            .padding(14).background(.bar)
            Divider()
            Group {
                switch kind {
                case .molarMass: molecularWeight
                case .radii: shannonRadii
                case .rasx: rasxConverter
                }
            }
            .padding(14)
            .disabled(model.busy)
        }
        .frame(minWidth: 620, idealWidth: 700, minHeight: 400, idealHeight: 480)
        .background(Color(nsColor: .windowBackgroundColor))
        .interactiveDismissDisabled(model.busy)
        .alert(kind.title, isPresented: Binding(
            get: { model.error != nil }, set: { if !$0 { model.error = nil } }
        )) { Button("OK", role: .cancel) { model.error = nil } } message: { Text(model.error ?? "") }
    }

    private var molecularWeight: some View {
        VStack(alignment: .leading, spacing: 11) {
            HStack {
                TextField("Formula", text: $input).onSubmit(calculate)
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
                TextField("Element Symbol", text: $input).onSubmit(searchRadii)
                Button("Look Up", action: searchRadii).buttonStyle(.borderedProminent)
                    .disabled(input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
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
                Button("Choose RASX Files…") { chooseFiles() }
                Spacer()
                Picker("Format", selection: $outputFormat) {
                    Text("XY").tag("xy")
                    Text("DAT").tag("dat")
                }
                .fixedSize()
            }
            if conversions.isEmpty {
                List(paths, id: \.self) { url in
                    Label(url.lastPathComponent, systemImage: "doc").help(url.path)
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
    }

    private func chooseFiles() {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = true
        panel.allowedContentTypes = [UTType(filenameExtension: "rasx") ?? .data]
        if panel.runModal() == .OK {
            paths = panel.urls
            conversions = []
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
