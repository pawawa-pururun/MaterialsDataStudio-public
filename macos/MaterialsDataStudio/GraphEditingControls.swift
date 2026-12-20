import AppKit
import Foundation
import UniformTypeIdentifiers
import SwiftUI

struct GraphEditingControls: View {
    @ObservedObject var model: WorkspaceModel
    @State private var openEditor: GraphAddition?

    var body: some View {
        Menu("Edit Graph") {
            Button("Append Trace…") { openEditor = .trace }
                .disabled(!waves.contains(where: { $0.waveRank == 1 }))
            Button("Append Image…") { openEditor = .image }
                .disabled(!waves.contains(where: \.canDisplayAsImage))
            Button("Add Annotation…") { openEditor = .annotation }
            Divider()
            Button("Show Legend") { run("Legend") }
                .disabled(model.workspace.traces?.isEmpty != false)
            Button("Hide Legend") { run("Legend/K") }
            Button("Fit Axes to Data") { fitAxes() }
                .disabled(model.workspace.axes?.isEmpty != false)
        }
        .sheet(item: $openEditor) { editor in
            GraphAdditionEditor(operation: editor, waves: waves, model: model)
        }
    }

    private var waves: [WorkspaceItem] {
        (model.workspace.waves ?? []).filter(\.canUseInGraphCommand)
    }

    private func run(_ command: String) {
        model.run("graph_command", ["source": command])
    }

    private func fitAxes() {
        let axes = (model.workspace.axes ?? []).filter {
            !$0.id.contains("'") && !$0.id.contains("\\") && !$0.id.contains(where: \.isNewline)
        }
        run(axes.map { "SetAxis/A '\($0.id)'" }.joined(separator: "\n"))
    }
}

private enum GraphAddition: String, Identifiable {
    case trace, image, annotation
    var id: Self { self }

    var title: LocalizedStringKey {
        switch self {
        case .trace: "Append Trace"
        case .image: "Append Image"
        case .annotation: "Add Annotation"
        }
    }
}

private struct GraphAdditionEditor: View {
    let operation: GraphAddition
    let waves: [WorkspaceItem]
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var x = ""
    @State private var y = ""
    @State private var rightAxis = false
    @State private var text = ""
    @State private var error: String?

    private var availableWaves: [WorkspaceItem] {
        operation == .image ? waves.filter(\.canDisplayAsImage) : waves.filter { $0.waveRank == 1 }
    }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section(operation.title) {
                    if operation == .annotation {
                        TextEditor(text: $text)
                            .font(.body)
                            .scrollContentBackground(.hidden)
                            .frame(height: 118)
                            .accessibilityLabel("Annotation Text")
                    } else {
                        wavePickers
                    }
                }
            }
            .formStyle(.grouped)
            Divider()
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Add", action: add)
                    .keyboardShortcut(.defaultAction)
                    .buttonStyle(.borderedProminent)
                    .disabled(model.busy || (operation == .annotation
                              ? text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty : y.isEmpty))
            }
            .padding(16)
        }
        .frame(width: 460, height: 300)
        .onAppear { y = availableWaves.first?.id ?? "" }
        .alert(operation.title, isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: {
            Text(error ?? "")
        }
    }

    @ViewBuilder
    private var wavePickers: some View {
        Picker(operation == .trace ? "Y Wave" : "Data Wave", selection: $y) {
            ForEach(availableWaves) { Text($0.id).tag($0.id) }
        }
        if operation == .trace {
            Picker("X Wave", selection: $x) {
                Text("Sample Index").tag("")
                ForEach(availableWaves) { Text($0.id).tag($0.id) }
            }
            Picker("Y Axis", selection: $rightAxis) {
                Text("Left").tag(false)
                Text("Right").tag(true)
            }
        }
    }

    private func add() {
        let command: String
        switch operation {
        case .trace:
            let xWave = x.isEmpty ? "" : " vs '\(x)'"
            command = "AppendToGraph\(rightAxis ? "/R" : "/L") '\(y)'\(xWave)"
        case .image:
            command = "AppendImage '\(y)'"
        case .annotation:
            let encoder = JSONEncoder()
            encoder.outputFormatting = .withoutEscapingSlashes
            guard let encoded = try? encoder.encode(text) else { return }
            let name = "annotation_" + UUID().uuidString.replacingOccurrences(of: "-", with: "")
            command = "TextBox/N=\(name)/A=LT/X=5/Y=5 " + String(decoding: encoded, as: UTF8.self)
        }
        model.run("graph_command", ["source": command]) { success in
            if success {
                dismiss()
            } else {
                error = model.error
                model.error = nil
            }
        }
    }
}

extension WorkspaceItem {
    var canUseInGraphCommand: Bool {
        !id.contains("'") && !id.contains("\\") && !id.contains(where: \.isNewline)
    }

    var waveRank: Int { detail?.components(separatedBy: " × ").count ?? 0 }

    var canDisplayAsImage: Bool {
        let channels = detail?.components(separatedBy: " × ").last.flatMap(Int.init)
        return waveRank == 2 || (waveRank == 3 && (channels == 3 || channels == 4))
    }
}

struct FigureTemplateControls: View {
    @ObservedObject var model: WorkspaceModel
    @State private var saving = false
    @State private var name = ""

    @State private var deleting: FigureTemplate?

    private var templates: [FigureTemplate] { model.workspace.graphTemplates ?? [] }
    private var trimmed: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var exists: Bool { templates.contains { $0.id == trimmed } }

    var body: some View {
        Menu("Figure Templates") {
            Menu("Standard Templates") {
                ForEach(FigureCategory.allCases, id: \.self) { category in
                    Menu(LocalizedStringKey(category.rawValue)) {
                        ForEach((model.workspace.standardTemplates ?? []).filter { category.includes($0.id) }) { item in
                            Button(LocalizedStringKey(item.title ?? item.id)) { model.template = item }
                        }
                    }
                }
            }
            Divider()
            Button("Save Figure as Template…") {
                name = model.workspace.selected ?? ""
                saving = true
            }.disabled(model.workspace.selected?.isEmpty != false)
            if !templates.isEmpty {
                Divider()
                ForEach(templates) { item in
                    Button(item.id) { model.template = item }
                }
                Menu("Delete Template…") {
                    ForEach(templates) { item in
                        Button(item.id) { deleting = item }
                    }
                }
            }
        }
        .disabled(model.busy)
        .alert("Save Figure as Template…", isPresented: $saving) {
            TextField("Template Name", text: $name, prompt: Text("Figure 1"))
            Button("Cancel", role: .cancel) {}
            if exists {
                Button("Replace Template", role: .destructive) { save(overwrite: true) }
            } else {
                Button("Save") { save(overwrite: false) }.disabled(trimmed.isEmpty)
            }
        }
        .alert("Delete Template…", isPresented: Binding(
            get: { deleting != nil }, set: { if !$0 { deleting = nil } }
        ), presenting: deleting) { item in
            Button("Cancel", role: .cancel) {}
            Button("Delete Template", role: .destructive) {
                model.run("graph_template_delete", ["name": item.id])
            }
        } message: { item in Text(item.id) }

    }

    private func save(overwrite: Bool) {
        model.run("graph_template_save", ["name": trimmed, "overwrite": overwrite])
    }
}

struct FigureInputEditor: View {
    @ObservedObject var model: WorkspaceModel
    let template: FigureTemplate
    @Environment(\.dismiss) private var dismiss
    @State private var cifs: [URL] = []
    @State private var wavelength = ""
    @State private var normalize = false
    @State private var mass = ""
    @State private var molar = ""
    @State private var palette = "journal_classic"
    @State private var assignments: [String: String] = [:]
    @State private var error: String?
    @State private var files: [URL] = []
    @State private var columns: [WorkspaceItem] = []
    @State private var units: [String: String] = [:]
    @State private var rows: [String: String] = [:]
    @State private var legends: [String: String] = [:]
    @State private var added = 0
    @State private var mapScans = false
    private var waves: [WorkspaceItem] { columns.reversed() + (model.workspace.waves ?? []).reversed() }
    private var extra: [WorkspaceItem] { template.extra ?? [] }
    private var missing: String? {
        if template.mass == true {
            if !positive(mass) { return String(localized: "Sample mass (mg)") }
            if !positive(molar) { return String(localized: "Molar mass (g/mol)") }
        }
        if !cifs.isEmpty && !positive(wavelength.trimmingCharacters(in: CharacterSet(charactersIn: " ÅA"))) {
            return String(localized: "Wavelength (Å)")
        }
        if let slot = inputs.first(where: { $0.required != false && assignments[$0.id, default: ""].isEmpty }) {
            return NSLocalizedString(slot.name, comment: "")
        }
        return nil
    }
    private func positive(_ text: String) -> Bool {
        guard let n = Double(text.trimmingCharacters(in: .whitespaces)) else { return false }
        return n > 0 && n.isFinite
    }

    private func addFiles(_ urls: [URL]) {
        guard !model.busy else { return }
        let new = urls.filter { !files.contains($0) && !cifs.contains($0) }
        let references = new.filter { $0.pathExtension.lowercased() == "cif" }
        guard references.isEmpty || (supportsCifs && cifs.count + references.count <= maxCifs) else {
            error = String(localized: "Check CIF support and phase count.")
            return
        }
        let data = files + new.filter { !references.contains($0) }
        if data == files { cifs += references; return }
        model.run("template_files", ["paths": data.map(\.path)]) { ok in
            if ok {
                files = data
                cifs += references
                columns = model.workspace.fileColumns ?? []
                autoAssignWaves()
            } else { error = model.error; model.error = nil }
        }
    }

    private var fileControls: some View {
        Section {
            Button("Add or drop measurement files…") {
                let panel = NSOpenPanel()
                panel.allowsMultipleSelection = true
                panel.allowedContentTypes = ["rasx", "xy", "csv", "dat", "cif", "tsv", "txt"].compactMap { UTType(filenameExtension: $0) }
                if panel.runModal() == .OK { addFiles(panel.urls) }
            }
            ForEach(files, id: \.self) { Text($0.lastPathComponent).font(.caption) }
            if template.title != nil && template.id == "xrd_map" {
                Toggle("One condition per scan", isOn: $mapScans)
                    .onChange(of: mapScans) { _, _ in added = 0 }
            }
        }
    }

    private func field(_ values: Binding<[String: String]>, _ key: String) -> Binding<String> {
        Binding(get: { values.wrappedValue[key] ?? "" }, set: { values.wrappedValue[key] = $0 })
    }

    @ViewBuilder private func inputRow(_ input: WorkspaceItem) -> some View {
        let id = input.id
        let unit = input.detail ?? ""
        let suffix = input.required == false ? " " + NSLocalizedString("(optional)", comment: "") : ""
        let label = NSLocalizedString(input.name, comment: "") + (unit.isEmpty ? "" : " (\(unit))") + suffix
        WaveChooser(label: label, waves: waves, choice: field($assignments, id))
        if assignments[id]?.isEmpty == false {
            DisclosureGroup("Input options") {
                TextField("Rows", text: field($rows, id), prompt: Text("1:50"))
                TextField("Unit", text: field($units, id), prompt: Text(unit.isEmpty ? "1" : unit))
                if template.title != nil && id.hasPrefix("scan_") && template.id != "xrd_map" {
                    TextField("Legend", text: field($legends, id), prompt: Text("Series A"))
                }
            }
        }
    }
    private var maxCifs: Int { template.id == "xrd_rietveld" ? 6 : 5 }
    private var supportsCifs: Bool {
        template.title != nil && ["xrd_stack", "xrd_parent", "xrd_rietveld"].contains(template.id)
    }
    private var inputs: [WorkspaceItem] {
        if mapScans { return Array(template.inputs.prefix(2)) + Array(extra.prefix(3 + added * 2)) }
        let base = template.inputs.filter { cifs.isEmpty || !$0.id.hasPrefix("phase_") }
        return template.id == "xrd_map" ? base : base + Array(extra.prefix(added))
    }

    @ViewBuilder private var reference: some View {
        if supportsCifs {
            ForEach(Array(cifs.enumerated()), id: \.offset) { index, file in
                HStack {
                    Text(file.lastPathComponent)
                    Spacer()
                    Button(role: .destructive) {
                        cifs.remove(at: index)
                    } label: {
                        Image(systemName: "minus.circle")
                    }
                    .accessibilityLabel(Text("Remove reference CIF"))
                    .buttonStyle(.borderless)
                }
            }
            if !cifs.isEmpty {
                TextField("Wavelength (Å)", text: $wavelength, prompt: Text("1.5406"))
                HStack {
                    Button("Cu Kα") { wavelength = "1.5406" }
                    Button("Mo Kα") { wavelength = "0.71073" }
                }
            }
            HStack {
                if cifs.count < maxCifs {
                    Button(cifs.isEmpty ? NSLocalizedString("Select reference CIF…", comment: "") : NSLocalizedString("Add reference CIF…", comment: "")) {
                        let panel = NSOpenPanel()
                        panel.allowsMultipleSelection = true
                        panel.allowedContentTypes = [UTType(filenameExtension: "cif") ?? .data]
                        if panel.runModal() == .OK {
                            let remaining = maxCifs - cifs.count
                            let additions = panel.urls.filter { !cifs.contains($0) }
                            guard additions.count <= remaining else {
                                error = String(format: NSLocalizedString("Select at most %d more CIF files.", comment: ""), remaining)
                                return
                            }
                            cifs.append(contentsOf: additions)
                        }
                    }
                }
                if !cifs.isEmpty && ["xrd_parent", "xrd_rietveld"].contains(template.id) {
                    Button("Use peak columns") { cifs.removeAll() }
                }
            }
        }
        if template.title != nil && ["xrd_stack", "xrd_parent"].contains(template.id) {
            Toggle("Normalize each scan to 100", isOn: $normalize)
        } else if template.title != nil && template.id == "xrd_map" {
            Toggle("Normalize to global maximum", isOn: $normalize)
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                fileControls
                Section {
                    if template.title != nil && template.id != "xrd_map" {
                        Picker("Color palette", selection: $palette) {
                            ForEach(model.workspace.figurePalettes ?? []) { item in
                                Text(verbatim: item.name).tag(item.id)
                            }
                        }
                    }
                    if template.mass == true {
                        TextField("Sample mass (mg)", text: $mass, prompt: Text("10"))
                        TextField("Molar mass (g/mol)", text: $molar, prompt: Text("100"))
                    }
                    reference
                    ForEach(inputs) { inputRow($0) }
                    if mapScans || (!extra.isEmpty && template.id != "xrd_map") {
                        HStack {
                            Button("Add series") { added += 1 }
                                .disabled((mapScans ? 3 + added * 2 : added) >= extra.count)
                            Button("Remove series") { added -= 1 }.disabled(added == 0)
                        }
                    }
                } header: {
                    Text(template.title.map { NSLocalizedString($0, comment: "") } ?? template.id)
                } footer: {
                    Text("Assign each shared wave once.")
                }
            }.formStyle(.grouped).textFieldStyle(.roundedBorder)
            .dropDestination(for: URL.self) { urls, _ in
                guard !model.busy else { return false }
                addFiles(urls)
                return true
            }
            Divider()
            HStack {
                if model.busy { TaskStatus(model: model) }
                else if let missing {
                    Text("Next required input: \(missing)").font(.callout).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction).disabled(model.busy)
                Button("Create Graph") {
                    let command = template.title == nil ? "graph_template_apply" : "graph_template_standard"
                    let values: [String: Any] = ["name": template.id, "bindings": assignments.filter { pair in inputs.contains { $0.id == pair.key } },
                                                 "units": units, "rows": rows, "legends": legends, "mapScans": mapScans, "mass": mass, "palette": palette,
                                                 "molar": molar, "cif": cifs.first?.path ?? "", "cifs": cifs.map(\.path),
                                                 "wavelength": wavelength, "normalize": normalize]
                    model.run(command, values) { ok in
                        if ok {
                            files.removeAll()
                            dismiss()
                        }
                        else { error = model.error; model.error = nil }
                    }
                }
                .keyboardShortcut(.defaultAction)
                .buttonStyle(.borderedProminent)
                .disabled(model.busy || missing != nil)
            }.padding(16)
        }
        .frame(width: 620, height: 510)
        .interactiveDismissDisabled(model.busy)
        .onDisappear { if !files.isEmpty && !model.busy { model.run("template_files", ["paths": [String]()]) } }
        .onAppear { autoAssignWaves() }
        .alert("Figure Templates", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: { Text(error ?? "") }
    }

    private func autoAssignWaves() {
        var used = Set(assignments.values.filter { !$0.isEmpty })
        for input in inputs {
            if let existing = assignments[input.id], !existing.isEmpty { continue }
            if let exact = waves.first(where: { $0.id == input.id }) {
                assignments[input.id] = exact.id
                used.insert(exact.id)
                continue
            }
            let suffix = input.id.components(separatedBy: ":").last ?? input.id
            let exactNames = waves.filter { $0.name == suffix && !used.contains($0.id) }
            if exactNames.count == 1, let only = exactNames.first {
                assignments[input.id] = only.id
                used.insert(only.id)
                continue
            }
            let candidates = waves.filter { !used.contains($0.id) }
            if let smart = smartMatchWave(for: input, in: candidates) {
                assignments[input.id] = smart.id
                used.insert(smart.id)
            }
        }
    }

    private func smartMatchWave(for input: WorkspaceItem, in candidates: [WorkspaceItem]) -> WorkspaceItem? {
        let slotText = (input.id + " " + input.name + " " + (input.detail ?? "")).lowercased()
        let keywordGroups: [(slotKeys: [String], colKeys: [String])] = [
            (["2theta", "two_theta", "angle", "deg"], ["2theta", "two_theta", "twotheta", "2θ", "theta", "deg"]),
            (["temp", "temperature"], ["temp", "temperature", "(k)", " t ", "t_k"]),
            (["field", "magnetic field", "tesla", "oe"], ["field", "magnetic", "(t)", "(oe)", "oe", "tesla"]),
            (["intensity", "counts"], ["intensity", "counts", "cps", "int"]),
            (["moment", "magnetization", "chi", "susceptibility"], ["moment", "mag", "emu", "chi", "suscept"]),
            (["heat", "cp", "capacity"], ["cp", "heat", "j/mol", "capacity"]),
            (["resist", "rho"], ["rho", "resist", "ohm"]),
            (["raman", "shift", "wavenumber"], ["shift", "raman", "cm-1", "cm^-1", "wavenumber"]),
            (["energy", "binding", "photon"], ["energy", "ev", "binding"]),
            (["freq", "frequency"], ["freq", "hz"]),
        ]
        for group in keywordGroups {
            guard group.slotKeys.contains(where: { slotText.contains($0) }) else { continue }
            let matched = candidates.filter { wave in
                let hay = (wave.name + " " + (wave.detail ?? "")).lowercased()
                return group.colKeys.contains(where: { hay.contains($0) })
            }
            if matched.count == 1 { return matched.first }
        }
        return nil
    }
}

enum FigureCategory: String, CaseIterable {
    case general = "General", xrd = "XRD", magnet = "Magnetic & thermal"
    case transport = "Transport", spectra = "Spectroscopy & electronic structure"

    func includes(_ id: String) -> Bool {
        if id.hasPrefix("xrd_") { return self == .xrd }
        switch id {
        case "mpms_zfc_fc", "ppms_cp", "cp_t", "mh", "inverse_chi": return self == .magnet
        case "rho_t", "mr", "hall", "vrh", "arrhenius", "carrier", "mobility", "nyquist": return self == .transport
        case "raman", "xps", "bands", "phonon", "tauc", "tauc_indirect": return self == .spectra
        default: return self == .general
        }
    }
}

private struct WaveChooser: View {
    let label: String
    let waves: [WorkspaceItem]
    @Binding var choice: String
    @State private var query = ""
    @State private var showing = false

    var body: some View {
        LabeledContent(label) {
            Button {
                query = ""
                showing = true
            } label: {
                if let item = waves.first(where: { $0.id == choice }) {
                    Text(item.id.hasPrefix("@file:") ? item.name : item.id).lineLimit(1).truncationMode(.middle)
                } else { Text("Select Wave…") }
            }
            .popover(isPresented: $showing) {
                VStack(alignment: .leading) {
                    TextField("Search waves", text: $query, prompt: Text("Name or path"))
                    Button("Clear") { choice = ""; showing = false }
                    List(waves.filter { query.isEmpty || ($0.id + $0.name).localizedCaseInsensitiveContains(query) }) { wave in
                        Button {
                            choice = wave.id
                            showing = false
                        } label: {
                            Text(wave.id.hasPrefix("@file:") ? wave.name : wave.id + " · " + (wave.detail ?? ""))
                                .frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
                        }.buttonStyle(.plain)
                    }
                }.padding().frame(width: 390, height: 310)
            }
        }
    }
}
