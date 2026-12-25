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
            Button("Template Gallery…") { model.showingTemplateGallery = true }
            Divider()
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
    @State private var cifLabels: [URL: String] = [:]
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
    @State private var referenceCount = 0
    @State private var savingInputs = false
    @State private var presetName = ""
    @State private var editedSlots: Set<String> = []
    private var kind: String { template.kind ?? template.id }
    private var trimmedName: String { presetName.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var waves: [WorkspaceItem] { columns.reversed() + (model.workspace.waves ?? []).reversed() }
    private var extra: [WorkspaceItem] { template.extra ?? [] }
    private var missing: String? {
        if template.mass == true {
            if !positive(mass) { return String(localized: "Sample mass (mg)") }
            if !positive(molar) { return String(localized: "Molar mass (g/mol)") }
        }
        if cifs.count < referenceCount {
            return String(localized: "Reference CIF")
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
        guard references.isEmpty || supportsCifs else {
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
                assignSeriesFiles()
                autoAssignWaves()
            } else { error = model.error; model.error = nil }
        }
    }

    private func assignSeriesFiles() {
        guard template.title != nil, template.preset == nil else { return }
        func assign(_ key: String, _ file: Int, _ column: Int) {
            if !editedSlots.contains(key) { assignments[key] = "@file:\(file):\(column)" }
        }
        if ["xrd_stack", "xrd_parent"].contains(kind), columns.count == 2 * files.count {
            let ids = Set(columns.map(\.id))
            guard files.indices.allSatisfy({ ids.contains("@file:\($0):0") && ids.contains("@file:\($0):1") }) else { return }
            added = max(added, files.count - 1)
            for i in files.indices {
                assign(i == 0 ? "angle" : "angle_\(i + 1)", i, 0)
                assign("scan_\(i + 1)", i, 1)
            }
        } else if ["lines", "scatter", "sticks"].contains(kind), files.count == 1, columns.count >= 2 {
            added = max(added, columns.count - 2)
            assign("x", 0, 0)
            for i in 1..<columns.count { assign("scan_\(i)", 0, i) }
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
            if template.title != nil && kind == "xrd_map" {
                Toggle("One condition per scan", isOn: Binding(
                    get: { mapScans }, set: { mapScans = $0; added = 0 }
                ))
            }
        }
    }

    private func field(_ values: Binding<[String: String]>, _ key: String) -> Binding<String> {
        Binding(get: { values.wrappedValue[key] ?? "" }, set: { values.wrappedValue[key] = $0 })
    }

    private func cifLabelBinding(_ url: URL) -> Binding<String> {
        Binding(get: { cifLabels[url] ?? "" }, set: { cifLabels[url] = $0 })
    }

    @ViewBuilder private func inputRow(_ input: WorkspaceItem) -> some View {
        let id = input.id
        let unit = input.detail ?? ""
        let suffix = input.required == false ? " " + NSLocalizedString("(optional)", comment: "") : ""
        let label = NSLocalizedString(input.name, comment: "") + (unit.isEmpty ? "" : " (\(unit))") + suffix
        WaveChooser(label: label, waves: waves, choice: Binding(
            get: { assignments[id] ?? "" },
            set: { editedSlots.insert(id); assignments[id] = $0 }
        ))
        if assignments[id, default: ""].isEmpty, let saved = template.preset?.fields[id], !saved.heading.isEmpty {
            Text("Match manually: \(saved.heading)").font(.caption).foregroundStyle(.secondary)
        }
        if assignments[id]?.isEmpty == false {
            DisclosureGroup("Input options") {
                TextField("Rows", text: field($rows, id), prompt: Text("1:50"))
                TextField("Unit", text: field($units, id), prompt: Text(unit.isEmpty ? "1" : unit))
                if template.title != nil && id.hasPrefix("scan_") && kind != "xrd_map" {
                    TextField("Legend", text: field($legends, id), prompt: Text("Series A"))
                }
            }
        }
    }
    private var supportsCifs: Bool {
        template.title != nil && ["xrd_stack", "xrd_parent", "xrd_rietveld"].contains(kind)
    }
    private var inputs: [WorkspaceItem] {
        var result = template.inputs.filter { cifs.isEmpty || !$0.id.hasPrefix("phase_") }
        var group = extra
        if mapScans {
            result = Array(template.inputs.prefix(2)) + extra
            group = Array(extra.suffix(2))
        } else if kind == "xrd_map" || template.title == nil {
            return result
        }
        for offset in 0..<added {
            for slot in group {
                let prefix = String(slot.id.prefix { !$0.isNumber })
                guard let start = Int(slot.id.dropFirst(prefix.count)) else { continue }
                let index = start + offset + (mapScans ? 1 : 0)
                var label = slot.name
                if let number = label.range(of: String(start), options: slot.id.hasPrefix("angle_") ? [] : .backwards) {
                    label.replaceSubrange(number, with: String(index))
                }
                result.append(WorkspaceItem(id: prefix + String(index), name: label,
                                            required: slot.required, detail: slot.detail))
            }
        }
        return result
    }

    @ViewBuilder private var reference: some View {
        if supportsCifs {
            if cifs.count < referenceCount {
                Text("Reference CIFs: \(cifs.count) / \(referenceCount)").foregroundStyle(.secondary)
                Button("Use current reference count") { referenceCount = cifs.count }
            }
            ForEach(Array(cifs.enumerated()), id: \.offset) { index, file in
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(file.lastPathComponent)
                        Spacer()
                        Button(role: .destructive) {
                            let removed = cifs.remove(at: index)
                            cifLabels.removeValue(forKey: removed)
                        } label: {
                            Image(systemName: "minus.circle")
                        }
                        .accessibilityLabel(Text("Remove reference CIF"))
                        .buttonStyle(.borderless)
                    }
                    TextField("Phase label", text: cifLabelBinding(file), prompt: Text(file.deletingPathExtension().lastPathComponent))
                        .font(.caption)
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
                Button(cifs.isEmpty ? NSLocalizedString("Select reference CIF…", comment: "") : NSLocalizedString("Add reference CIF…", comment: "")) {
                    let panel = NSOpenPanel()
                    panel.allowsMultipleSelection = true
                    panel.allowedContentTypes = [UTType(filenameExtension: "cif") ?? .data]
                    if panel.runModal() == .OK {
                        cifs.append(contentsOf: panel.urls.filter { !cifs.contains($0) })
                    }
                }
                if !cifs.isEmpty && ["xrd_parent", "xrd_rietveld"].contains(kind) {
                    Button("Use peak columns") {
                        cifs.removeAll()
                        cifLabels.removeAll()
                    }
                }
            }
        }
        if template.title != nil && ["xrd_stack", "xrd_parent"].contains(kind) {
            Toggle("Normalize each scan to 100", isOn: $normalize)
        } else if template.title != nil && kind == "xrd_map" {
            Toggle("Normalize to global maximum", isOn: $normalize)
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                fileControls
                Section {
                    if template.title != nil && kind != "xrd_map" {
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
                    if mapScans || (!extra.isEmpty && kind != "xrd_map") {
                        HStack {
                            Button("Add series") { added += 1 }.disabled(model.busy)
                            Button("Remove series") { added -= 1 }.disabled(model.busy || added == 0)
                        }
                    }
                } header: {
                    Text(template.preset == nil ? NSLocalizedString(template.title ?? kind, comment: "") : template.id)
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
                saveInputsButton
                Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction).disabled(model.busy)
                Button("Create Graph") {
                    let command = template.title == nil ? "graph_template_apply" : "graph_template_standard"
                    let cifEntries: [[String: String]] = cifs.map { url in
                        let label = (cifLabels[url] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                        return label.isEmpty ? ["path": url.path] : ["path": url.path, "label": label]
                    }
                    let values: [String: Any] = ["name": kind, "bindings": activeBindings,
                                                 "units": units, "rows": rows, "legends": legends, "mapScans": mapScans, "mass": mass, "palette": palette,
                                                 "molar": molar, "cif": cifs.first?.path ?? "", "cifs": cifEntries,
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
        .frame(width: 660, height: 540)
        .interactiveDismissDisabled(model.busy)
        .onDisappear { if !files.isEmpty && !model.busy { model.run("template_files", ["paths": [String]()]) } }
        .onAppear {
            if let preset = template.preset {
                referenceCount = preset.referenceCount
                added = preset.added
                mapScans = preset.mapScans
                normalize = preset.normalize
                palette = preset.palette
                units = preset.fields.mapValues { $0.unit }
                rows = preset.fields.mapValues { $0.rows }
                legends = preset.fields.mapValues { $0.legend }
            }
            autoAssignWaves()
        }
        .alert("Figure Templates", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: { Text(error ?? "") }
    }

    private var activeBindings: [String: String] {
        Dictionary(uniqueKeysWithValues: inputs.map { ($0.id, assignments[$0.id] ?? "") })
    }

    private var saveInputsButton: some View {
        Button("Save Inputs…") {
            presetName = template.preset == nil ? "" : template.id
            savingInputs = true
        }
        .disabled(model.busy)
        .alert("Save Inputs…", isPresented: $savingInputs) {
            TextField("Template Name", text: $presetName)
            Button("Cancel", role: .cancel) {}
            if model.workspace.graphTemplates?.contains(where: { $0.id == trimmedName }) == true {
                Button("Replace Template", role: .destructive) { saveInputs(overwrite: true) }
            } else {
                Button("Save") { saveInputs(overwrite: false) }.disabled(trimmedName.isEmpty)
            }
        } message: {
            Text("Reuse columns, units, rows and display settings. Supply files, masses and wavelength again.")
        }
    }

    private func saveInputs(overwrite: Bool) {
        var values: [String: Any] = [
            "name": trimmedName, "source": template.id, "overwrite": overwrite,
            "bindings": activeBindings, "units": units, "rows": rows, "legends": legends,
            "referenceCount": max(referenceCount, cifs.count), "added": added, "palette": palette, "mapScans": mapScans, "normalize": normalize
        ]
        if template.title != nil { values["kind"] = kind }
        model.run("graph_template_save_inputs", values) { ok in
            if ok { model.showToast(String(localized: "Input settings saved")) }
            else { error = model.error; model.error = nil }
        }
    }

    private func autoAssignWaves() {
        let candidatesForRestore = waves
        var used = Set(assignments.values.filter { !$0.isEmpty })
        for input in inputs {
            if let existing = assignments[input.id], !existing.isEmpty { continue }
            if editedSlots.contains(input.id) { continue }
            if let saved = template.preset?.fields[input.id] {
                if let match = saved.match(in: candidatesForRestore) {
                    assignments[input.id] = match
                    used.insert(match)
                }
                continue
            }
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


struct TemplateGallerySheet: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var selectedCategory: FigureCategory? = nil
    @State private var query = ""

    private var standardTemplates: [FigureTemplate] { model.workspace.standardTemplates ?? [] }

    private var filtered: [FigureTemplate] {
        standardTemplates.filter { item in
            let catOK = selectedCategory == nil || selectedCategory!.includes(item.id)
            guard catOK else { return false }
            let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
            if q.isEmpty { return true }
            let title = NSLocalizedString(item.title ?? item.id, comment: "")
            let desc = NSLocalizedString(templateSummary(for: item.id), comment: "")
            return title.localizedCaseInsensitiveContains(q)
                || item.id.localizedCaseInsensitiveContains(q)
                || desc.localizedCaseInsensitiveContains(q)
        }
    }

    private let columns = [GridItem(.adaptive(minimum: 185, maximum: 230), spacing: 12)]

    var body: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("Template Gallery").font(.title3.weight(.semibold))
                    Spacer()
                    TextField("Search templates", text: $query, prompt: Text("XRD, MPMS, Raman…"))
                        .textFieldStyle(.roundedBorder)
                        .frame(width: 220)
                }
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        categoryChip(title: String(localized: "All"), active: selectedCategory == nil) {
                            selectedCategory = nil
                        }
                        ForEach(FigureCategory.allCases, id: \.self) { cat in
                            categoryChip(title: NSLocalizedString(cat.rawValue, comment: ""), active: selectedCategory == cat) {
                                selectedCategory = cat
                            }
                        }
                    }
                }
            }
            .padding(16)
            Divider()
            ScrollView {
                LazyVGrid(columns: columns, spacing: 12) {
                    ForEach(filtered) { item in
                        Button {
                            dismiss()
                            model.template = item
                        } label: {
                            VStack(alignment: .leading, spacing: 6) {
                                TemplateSchematicThumbnail(templateID: item.id)
                                    .frame(height: 82)
                                    .frame(maxWidth: .infinity)
                                    .background(Color.white, in: RoundedRectangle(cornerRadius: 6))
                                    .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(.primary.opacity(0.1), lineWidth: 0.5))
                                Text(LocalizedStringKey(item.title ?? item.id))
                                    .font(.callout.weight(.medium))
                                    .foregroundStyle(.primary)
                                    .lineLimit(1)
                                Text(LocalizedStringKey(templateSummary(for: item.id)))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                                    .lineLimit(2)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            .padding(10)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
                            .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(.primary.opacity(0.08), lineWidth: 0.5))
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(16)
            }
            Divider()
            HStack {
                Text("\(filtered.count) templates").font(.caption).foregroundStyle(.secondary).monospacedDigit()
                Spacer()
                Button("Close", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction)
            }
            .padding(12)
        }
        .frame(width: 720, height: 540)
    }

    @ViewBuilder
    private func categoryChip(title: String, active: Bool, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(title)
                .font(.caption.weight(active ? .semibold : .regular))
                .padding(.horizontal, 10)
                .padding(.vertical, 4)
                .background(active ? Color.accentColor.opacity(0.18) : Color(nsColor: .controlBackgroundColor), in: Capsule())
                .foregroundStyle(active ? Color.accentColor : .primary)
        }
        .buttonStyle(.plain)
    }
}

private func templateSummary(for id: String) -> String {
    switch id {
    case "xrd_stack": return "Compare multiple powder XRD scans with vertical offsets and CIF ticks."
    case "xrd_parent": return "Highlight structural shifts against a parent phase reference."
    case "xrd_map": return "2D intensity contour map across temperature, pressure, or time."
    case "xrd_rietveld": return "Observed, calculated, difference curve and Bragg tick layout."
    case "mpms_zfc_fc": return "Zero-field-cooled and field-cooled susceptibility vs. temperature."
    case "ppms_cp": return "Low-temperature Cp/T versus T² linear Sommerfeld plot."
    case "inverse_chi": return "Curie–Weiss inverse susceptibility with linear fit guide."
    case "mh": return "Isothermal magnetization M–H hysteresis loops."
    case "rho_t": return "Electrical resistivity versus temperature curve."
    case "cp_t": return "Specific heat capacity Cp versus temperature."
    case "mr": return "Magnetoresistance percentage versus magnetic field."
    case "hall": return "Hall resistivity across positive and negative magnetic fields."
    case "arrhenius": return "Log transport quantity versus 1000/T activation plot."
    case "vrh": return "3D Mott variable-range hopping vs. T⁻¹/⁴."
    case "carrier": return "Carrier concentration versus temperature."
    case "mobility": return "Charge carrier mobility versus temperature."
    case "bands": return "Electronic band dispersion paired with density of states."
    case "phonon": return "Phonon dispersion branches along high-symmetry paths."
    case "nyquist": return "Complex impedance -Z'' versus Z' semicircle plot."
    case "raman": return "Raman intensity versus wavenumber shift (cm⁻¹)."
    case "xps": return "Core-level photoemission intensity versus reversed binding energy."
    case "tauc", "tauc_indirect": return "Optical band-gap Tauc plot versus photon energy (eV)."
    case "scatter": return "Paired X–Y scatter points with open or filled markers."
    case "sticks": return "Discrete vertical stick spectrum or Bragg reflection bars."
    case "lines": return "Multi-series line comparison on shared axes."
    default: return "Clean publication-ready X–Y scientific figure."
    }
}

private struct TemplateSchematicThumbnail: View {
    let templateID: String

    var body: some View {
        Canvas { ctx, size in
            let inset = CGRect(x: 12, y: 10, width: size.width - 24, height: size.height - 20)
            ctx.stroke(Path(inset), with: .color(.black.opacity(0.65)), lineWidth: 1)

            func pt(_ u: Double, _ v: Double) -> CGPoint {
                CGPoint(x: inset.minX + u * inset.width, y: inset.maxY - v * inset.height)
            }

            if templateID == "xrd_map" {
                let cols = 12, rows = 6
                for r in 0..<rows {
                    for c in 0..<cols {
                        let cx = Double(c) / Double(cols - 1)
                        let cy = Double(r) / Double(rows - 1)
                        let peak = exp(-pow((cx - 0.35 - 0.25 * cy) * 6, 2)) + 0.6 * exp(-pow((cx - 0.72) * 8, 2))
                        let cell = CGRect(
                            x: inset.minX + Double(c) * inset.width / Double(cols),
                            y: inset.minY + Double(r) * inset.height / Double(rows),
                            width: inset.width / Double(cols) + 0.5,
                            height: inset.height / Double(rows) + 0.5
                        )
                        ctx.fill(Path(cell), with: .color(Color(red: 0.1 + 0.85 * peak, green: 0.2 + 0.55 * peak, blue: 0.55 - 0.35 * peak)))
                    }
                }
                return
            }

            if templateID == "sticks" {
                for (u, h) in [(0.15, 0.4), (0.28, 0.85), (0.45, 0.55), (0.62, 0.92), (0.78, 0.35), (0.88, 0.6)] {
                    var p = Path()
                    p.move(to: pt(u, 0))
                    p.addLine(to: pt(u, h))
                    ctx.stroke(p, with: .color(.blue), lineWidth: 1.8)
                }
                return
            }

            if templateID == "scatter" {
                for (u, v) in [(0.1, 0.2), (0.22, 0.35), (0.35, 0.44), (0.48, 0.62), (0.6, 0.58), (0.74, 0.78), (0.88, 0.85)] {
                    let c = pt(u, v)
                    ctx.fill(Path(ellipseIn: CGRect(x: c.x - 2.5, y: c.y - 2.5, width: 5, height: 5)), with: .color(.blue))
                }
                return
            }

            if templateID == "mh" {
                var p = Path()
                for i in 0...40 {
                    let u = Double(i) / 40.0
                    let x = (u - 0.5) * 6
                    let v = 0.5 + 0.38 * tanh(x)
                    if i == 0 { p.move(to: pt(u, v)) } else { p.addLine(to: pt(u, v)) }
                }
                ctx.stroke(p, with: .color(.blue), lineWidth: 1.6)
                return
            }

            if templateID == "nyquist" {
                var p = Path()
                for i in 0...32 {
                    let theta = Double.pi * (1.0 - Double(i) / 32.0)
                    let u = 0.15 + 0.35 * (1 + cos(theta))
                    let v = 0.1 + 0.68 * sin(theta)
                    if i == 0 { p.move(to: pt(u, v)) } else { p.addLine(to: pt(u, v)) }
                }
                ctx.stroke(p, with: .color(.blue), lineWidth: 1.6)
                return
            }

            if templateID.hasPrefix("xrd_") || templateID == "raman" || templateID == "xps" {
                let offsets: [(Double, Color)] = templateID == "xrd_stack"
                    ? [(0.08, .black), (0.40, .blue), (0.68, .red)]
                    : templateID == "xrd_rietveld"
                        ? [(0.34, .black), (0.10, .blue)]
                        : [(0.12, .black)]
                for (base, col) in offsets {
                    var p = Path()
                    for i in 0...60 {
                        let u = Double(i) / 60.0
                        let amp = base == 0.10 ? 0.05 : 0.28
                        let y = base + amp * (
                            exp(-pow((u - 0.28) * 18, 2))
                            + 0.7 * exp(-pow((u - 0.54) * 20, 2))
                            + 0.45 * exp(-pow((u - 0.76) * 22, 2))
                        )
                        if i == 0 { p.move(to: pt(u, min(0.95, y))) } else { p.addLine(to: pt(u, min(0.95, y))) }
                    }
                    ctx.stroke(p, with: .color(col), lineWidth: 1.4)
                }
                return
            }

            // Default 2-curve scientific trend
            var p1 = Path()
            var p2 = Path()
            for i in 0...40 {
                let u = Double(i) / 40.0
                let v1 = 0.15 + 0.65 * pow(u, 1.3)
                let v2 = 0.25 + 0.52 * sin(u * Double.pi * 0.65)
                if i == 0 { p1.move(to: pt(u, v1)); p2.move(to: pt(u, v2)) }
                else { p1.addLine(to: pt(u, v1)); p2.addLine(to: pt(u, v2)) }
            }
            ctx.stroke(p1, with: .color(.black), lineWidth: 1.5)
            ctx.stroke(p2, with: .color(.red), lineWidth: 1.4)
        }
    }
}
