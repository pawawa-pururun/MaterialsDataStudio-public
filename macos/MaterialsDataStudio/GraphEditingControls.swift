import AppKit
import Foundation
import UniformTypeIdentifiers
import SwiftUI

struct GraphAdditions: View {
    @ObservedObject var model: WorkspaceModel

    var body: some View {
        Button("Append Trace…") { model.addition = .trace }
            .disabled(!model.availableWaves.contains { $0.waveRank == 1 })
        Button("Append Image…") { model.addition = .image }
            .disabled(!model.availableWaves.contains(where: \.canDisplayAsImage))
        Button("Add Annotation…") { model.addition = .annotation }
    }
}

extension WorkspaceModel {
    var availableWaves: [WorkspaceItem] {
        (workspace.waves ?? []).filter(\.canUseInGraphCommand)
    }
}

enum GraphAddition: String, Identifiable {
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

struct GraphAdditionEditor: View {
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

private enum TemplateReference { case none, peaks, cif }

private extension FigureTemplate {
    var galleryID: String { (preset == nil ? "standard:" : "saved:") + id }
}

struct FigureInputEditor: View {
    @ObservedObject var model: WorkspaceModel
    let template: FigureTemplate
    @Environment(\.dismiss) private var dismiss
    @State private var cifs: [URL] = []
    @State private var cifLabels: [URL: String] = [:]
    @State private var wavelength = ""
    @State private var normalize = false
    @State private var chi0 = ""
    @State private var mass = ""
    @State private var molar = ""
    @State private var palette = "journal_classic"
    @State private var assignments: [String: String] = [:]
    @State private var error: String?
    @State private var files: [URL] = []
    @State private var confirmedMapping = false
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
    @State private var referenceMode = TemplateReference.none
    @State private var previewFile: Int?
    @State private var figurePreview: NSImage?
    @State private var copyingSeries: String?
    @State private var dragID = UUID().uuidString
    @State private var initialized = false
    private var activeCifs: [URL] { referenceMode == .cif ? cifs : [] }
    private var kind: String { template.kind ?? template.id }
    private var trimmedName: String { presetName.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var waves: [WorkspaceItem] { columns.reversed() + (model.workspace.waves ?? []).reversed() }
    private var extra: [WorkspaceItem] { template.extra ?? [] }
    private var unassigned: [WorkspaceItem] {
        inputs.filter { $0.required != false && assignments[$0.id, default: ""].isEmpty }
    }

    private func inputLabel(_ input: WorkspaceItem) -> String {
        guard template.title != nil else { return input.name }
        if input.id.hasPrefix("scan_"), let n = Int(input.id.dropFirst(5)) {
            let format = sharedX ? "Y %d" : "Scan %d intensity"
            return String(format: NSLocalizedString(format, comment: ""), n)
        }
        if input.id.hasPrefix("angle_"), let n = Int(input.id.dropFirst(6)) {
            return String(format: NSLocalizedString("Scan %d 2θ (default: first scan)", comment: ""), n)
        }
        if let prefix = seriesPrefix, input.id.hasPrefix(prefix),
           let n = Int(input.id.dropFirst(prefix.count)),
           let base = template.inputs.first(where: { $0.id == prefix }) {
            return NSLocalizedString(base.name, comment: "") + " " + String(n)
        }
        return NSLocalizedString(input.name, comment: "")
    }

    private var missing: String? {
        if template.mass == true {
            if !positive(mass) { return String(localized: "Sample mass (mg)") }
            if !positive(molar) { return String(localized: "Molar mass (g/mol)") }
        }
        if referenceMode == .cif && cifs.count < max(1, referenceCount) {
            return String(localized: "Reference CIF")
        }
        if !activeCifs.isEmpty && !positive(wavelength.trimmingCharacters(in: CharacterSet(charactersIn: " ÅA"))) {
            return String(localized: "Wavelength (Å)")
        }
        if let slot = unassigned.first { return inputLabel(slot) }
        return nil
    }
    private var requiredLocation: String {
        if template.mass == true {
            if !positive(mass) { return "sampleMass" }
            if !positive(molar) { return "molarMass" }
        }
        if referenceMode == .cif {
            if cifs.count < max(1, referenceCount) { return "cifSource" }
            if !positive(wavelength.trimmingCharacters(in: CharacterSet(charactersIn: " ÅA"))) { return "wavelength" }
        }
        let key = unassigned.first?.id ?? ""
        return stacked && key == "angle" ? "scan_1" : key
    }

    private func positive(_ text: String) -> Bool {
        guard let n = Double(text.trimmingCharacters(in: .whitespaces)) else { return false }
        return n > 0 && n.isFinite
    }

    private func addFiles(_ urls: [URL]) {
        guard !model.busy else { return }
        var seen = Set(files + cifs)
        let new = urls.filter { seen.insert($0).inserted }
        let references = new.filter { $0.pathExtension.lowercased() == "cif" }
        guard references.isEmpty || supportsCifs else {
            error = String(localized: "Check CIF support and phase count.")
            return
        }
        let data = files + new.filter { !references.contains($0) }
        if data == files {
            if !references.isEmpty { cifs += references; referenceMode = .cif }
        } else {
            loadFiles(data, references: references)
        }
    }

    // Only change file numbers once the worker has successfully staged the new tables.
    private func loadFiles(_ data: [URL], references: [URL] = [], replacing: URL? = nil) {
        let oldFiles = files
        let oldColumns = Dictionary(uniqueKeysWithValues: columns.map { ($0.id, $0) })
        model.run("template_files", ["paths": data.map(\.path)]) { ok in
            guard ok else { error = model.error; model.error = nil; return }
            let staged = model.workspace.fileColumns ?? []
            if template.preset == nil && ["xrd_stack", "xrd_parent"].contains(kind) {
                for key in scanKeys.reversed() where added > 0 {
                    if let old = fileIndex(assignments[key]), oldFiles.indices.contains(old),
                       oldFiles[old] != replacing && !data.contains(oldFiles[old]) {
                        moveScan(key, to: nil)
                    }
                }
            }
            for (key, value) in assignments {
                guard let index = fileIndex(value), oldFiles.indices.contains(index) else { continue }
                let file = oldFiles[index]
                if file == replacing, let title = oldColumns[value]?.heading {
                    let matches = staged.filter { fileIndex($0.id) == index && $0.heading == title }
                    assignments[key] = matches.count == 1 ? matches.first?.id : nil
                    if matches.count != 1 { editedSlots.insert(key) }
                } else if let next = data.firstIndex(of: file) {
                    assignments[key] = value.replacingOccurrences(of: "@file:\(index):", with: "@file:\(next):")
                } else {
                    assignments[key] = nil
                    editedSlots.remove(key)
                }
            }
            if let preset = template.preset {
                for (key, field) in preset.fields where !editedSlots.contains(key) {
                    if let identity = field.fileKey, staged.contains(where: { $0.fileKey == identity }) {
                        assignments[key] = nil
                    }
                }
            }
            files = data
            columns = staged
            if !references.isEmpty { cifs += references; referenceMode = .cif }
            assignSeriesFiles()
            autoAssignWaves()
        }
    }

    private func fileIndex(_ value: String?) -> Int? {
        guard let value, value.hasPrefix("@file:") else { return nil }
        return Int(value.dropFirst(6).prefix { $0.isNumber })
    }

    private var stacked: Bool { template.title != nil && ["xrd_stack", "xrd_parent"].contains(kind) }
    private var sharedX: Bool { template.title != nil && ["lines", "scatter", "sticks"].contains(kind) }

    private func assignSeriesFiles() {
        guard template.preset == nil, !files.isEmpty else { return }
        let hasErrors = kind == "scatter" && columns.contains {
            $0.suggestedRoles?.contains(where: { $0.hasPrefix("scatter:") }) == true
        }
        if stacked && Dictionary(grouping: columns, by: { fileIndex($0.id) }).values.allSatisfy({ $0.count == 2 }) {
            added = max(added, files.count - 1)
        } else if sharedX && files.count == 1 && columns.count >= 2 {
            let count = columns.filter { $0.suggestedRoles?.contains(where: { $0.hasPrefix("scatter:scan_") }) == true }.count
            added = max(added, hasErrors ? count - 1 : columns.count - 2)
        } else { return }
        // Drop guesses made from document waves before loading a file, especially when
        // the shared column resolver has declined to choose between ambiguous headers.
        for id in inputs.map(\.id) where !editedSlots.contains(id) {
            if id == "x" || id.hasPrefix("scan_") || id.hasPrefix("angle") { assignments[id] = nil }
        }
        for column in columns {
            for hint in column.suggestedRoles ?? [] where hint.hasPrefix("xrd:") == stacked {
                guard hint.hasPrefix("scatter:") == hasErrors else { continue }
                let key = hasErrors ? String(hint.dropFirst(8)) : (stacked ? String(hint.dropFirst(4)) : hint)
                if !editedSlots.contains(key) { assignments[key] = column.id }
            }
        }
    }

    private func chooseMeasurementFiles(replacing file: URL? = nil) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = file == nil
        let suffixes = ["rasx", "xy", "csv", "dat", "tsv", "txt"] + (file == nil && supportsCifs ? ["cif"] : [])
        panel.allowedContentTypes = suffixes.compactMap { UTType(filenameExtension: $0) }
        guard panel.runModal() == .OK else { return }
        if let file, let next = panel.url, let index = files.firstIndex(of: file) {
            guard !files.contains(next) || file == next else {
                error = String(localized: "This file is already loaded.")
                return
            }
            var data = files
            data[index] = next
            loadFiles(data, replacing: file)
        } else { addFiles(panel.urls) }
    }

    private var fileControls: some View {
        Section {
            Button("Add or drop measurement files…") { chooseMeasurementFiles() }
            ForEach(Array(files.enumerated()), id: \.element) { index, file in
                HStack {
                    Text(file.lastPathComponent).lineLimit(1).truncationMode(.middle).help(file.path)
                    Spacer()
                    Button("Data Preview") { previewFile = index }
                    Button("Replace…") { chooseMeasurementFiles(replacing: file) }
                    Button(role: .destructive) {
                        loadFiles(files.filter { $0 != file })
                    } label: { Image(systemName: "minus.circle") }
                    .accessibilityLabel("Remove file")
                }
            }
            if template.title != nil && kind == "xrd_map" {
                Toggle("One condition per scan", isOn: Binding(
                    get: { mapScans }, set: { mapScans = $0; added = 0 }
                ))
            }
        }
    }

    @ViewBuilder private var previewContent: some View {
        if let image = figurePreview {
            Image(nsImage: image).resizable().scaledToFit().background(.white)
                .accessibilityLabel("Figure Preview")
        } else if let index = previewFile, files.indices.contains(index) {
            Text(files[index].lastPathComponent).font(.headline)
            ScrollView([.horizontal, .vertical]) {
                LazyHStack(alignment: .top, spacing: 16) {
                    ForEach(columns.filter { fileIndex($0.id) == index }) { column in
                        VStack(alignment: .leading, spacing: 8) {
                            Text(column.heading ?? column.name).bold()
                            Text(column.detail ?? "").foregroundStyle(.secondary)
                            ForEach(Array((column.sampleValues ?? []).enumerated()), id: \.offset) { _, cell in
                                Text(cell.isEmpty ? "—" : cell).monospacedDigit()
                            }
                        }
                    }
                }
            }
        }
    }

    private func field(_ values: Binding<[String: String]>, _ key: String) -> Binding<String> {
        Binding(get: { values.wrappedValue[key] ?? "" }, set: { values.wrappedValue[key] = $0 })
    }

    private func cifLabelBinding(_ url: URL) -> Binding<String> {
        Binding(get: { cifLabels[url] ?? "" }, set: { cifLabels[url] = $0 })
    }

    private var seriesPrefix: String? {
        guard template.title != nil, !mapScans, kind != "xrd_map", let example = extra.last else { return nil }
        return String(example.id.prefix { !$0.isNumber })
    }

    private var scanKeys: [String] {
        guard let prefix = seriesPrefix else { return [] }
        return inputs.map(\.id).filter { $0.hasPrefix(prefix) && $0.dropFirst(prefix.count).allSatisfy(\.isNumber) }
    }

    private func angleKey(_ key: String) -> String {
        key == "scan_1" ? "angle" : "angle_" + String(key.dropFirst(5))
    }

    private func moveScan(_ source: String, to target: String?) {
        let keys = scanKeys
        guard let from = keys.firstIndex(of: source) else { return }
        var order = keys
        order.remove(at: from)
        if let target, let end = keys.firstIndex(of: target) {
            order.insert(source, at: end)
        } else {
            guard added > 0 else { return }
            added -= 1
        }
        // Preserve the effective angle even when a scan inherits the first scan's grid.
        let selected = assignments
        let previousUnits = units, previousRows = rows, previousLegends = legends
        func copy(_ key: String, from old: String?) {
            assignments[key] = old.flatMap { selected[$0] }
            units[key] = old.flatMap { previousUnits[$0] }
            rows[key] = old.flatMap { previousRows[$0] }
            legends[key] = old.flatMap { previousLegends[$0] }
            if old != nil { editedSlots.insert(key) } else { editedSlots.remove(key) }
        }
        for (index, key) in keys.enumerated() {
            let old = index < order.count ? order[index] : nil
            copy(key, from: old)
            if kind == "scatter" {
                copy("sigma_y_" + String(key.dropFirst(5)), from: old.map { "sigma_y_" + String($0.dropFirst(5)) })
            }
            if stacked {
                let angle = old.map { angleKey($0) }
                copy(angleKey(key), from: angle.map { selected[$0, default: ""].isEmpty ? "angle" : $0 })
            }
        }
    }

    private func applySeriesOptions(_ source: String) {
        let title = legends[source, default: ""].trimmingCharacters(in: .whitespacesAndNewlines)
        if sharedX && rows["x", default: ""].isEmpty { rows["x"] = rows[source] }
        if stacked && rows[angleKey(source), default: ""].isEmpty {
            rows[angleKey(source)] = rows[source]
        }
        for (index, key) in scanKeys.enumerated() where key != source {
            units[key] = units[source]
            rows[key] = rows[source]
            if !title.isEmpty { legends[key] = title + " " + String(index + 1) }
            if stacked {
                let sourceAngle = angleKey(source)
                rows[angleKey(key)] = rows[sourceAngle]
                units[angleKey(key)] = units[sourceAngle]
            }
        }
    }

    private func choose(_ key: String) -> Binding<String> {
        Binding(get: { assignments[key] ?? "" },
                set: { editedSlots.insert(key); assignments[key] = $0 })
    }

    private func seriesRow(_ key: String, index: Int, keys: [String], unit: String) -> some View {
        HStack(spacing: 6) {
            Menu {
                Button("Move Up") { if index > 0 { moveScan(key, to: keys[index-1]) } }.disabled(index == 0)
                Button("Move Down") { if index+1 < keys.count { moveScan(key, to: keys[index+1]) } }
                    .disabled(index+1 == keys.count)
                Button("Copy options to all series…") { copyingSeries = key }
                if let source = fileIndex(assignments[key]), files.indices.contains(source) {
                    Button("Data Preview") { previewFile = source }
                    Button("Replace…") { chooseMeasurementFiles(replacing: files[source]) }
                }
                Button("Remove series", role: .destructive) { moveScan(key, to: nil) }.disabled(added == 0)
            } label: {
                Label(String(index+1), systemImage: "line.3.horizontal")
            }.frame(width: 66)
            .draggable(dragID + key)
            if stacked {
                WaveChooser(label: index == 0 ? "2θ" : String(localized: "2θ (first if blank)"),
                            waves: waves, choice: choose(angleKey(key)), compact: true,
                            input: inputs.first { $0.id == angleKey(key) }, anchor: assignments[key])
            }
            WaveChooser(label: "Y", waves: waves, choice: choose(key), compact: true,
                        input: inputs.first { $0.id == key }, anchor: assignments[angleKey(key)] ?? assignments["x"])
            TextField("Unit", text: field($units, key), prompt: Text(unit.isEmpty ? "1" : unit))
                .frame(width: 72)
            TextField("Rows", text: field($rows, key), prompt: Text("1:50")).frame(width: 70)
            if stacked || sharedX { TextField("Legend", text: field($legends, key)).frame(width: 100) }
        }
        .labelsHidden()
        .contentShape(Rectangle())
        .dropDestination(for: String.self) { values, _ in
            guard let value = values.first, value.hasPrefix(dragID) else { return false }
            moveScan(String(value.dropFirst(dragID.count)), to: key)
            return true
        }
    }

    @ViewBuilder private var bindingRows: some View {
        let keys = scanKeys
        let series = Set(keys)
        let slots = inputs
        let ordinary = slots.filter { !series.contains($0.id) && !(stacked && $0.id.hasPrefix("angle")) }
        ForEach(ordinary) { inputRow($0) }
        if !keys.isEmpty {
            let defaults = Dictionary(uniqueKeysWithValues: slots.map { ($0.id, $0.detail ?? "") })
            HStack(spacing: 6) {
                Text("Order").frame(width: 66)
                if stacked { Text("2θ").frame(maxWidth: .infinity) }
                Text(seriesLabel).frame(maxWidth: .infinity)
                Text("Unit").frame(width: 72)
                Text("Rows").frame(width: 70)
                if stacked || sharedX { Text("Legend").frame(width: 100) }
            }.font(.caption).foregroundStyle(.secondary)
            ForEach(Array(keys.enumerated()), id: \.element) { index, key in
                seriesRow(key, index: index, keys: keys, unit: defaults[key] ?? "").id(key)
            }
            if stacked {
                DisclosureGroup("Angle units and rows") {
                    ForEach(Array(keys.enumerated()), id: \.element) { index, key in
                        HStack {
                            Text("2θ　\(index+1)")
                            TextField("Unit", text: field($units, angleKey(key)), prompt: Text("degree"))
                            TextField("Rows", text: field($rows, angleKey(key)), prompt: Text("1:50"))
                        }
                    }
                }
            }
            Text(stacked ? String(localized: "Drag the row number to reorder scans from bottom to top. Blank angles reuse the first scan.")
                 : String(localized: "Drag the row number to reorder series.")).font(.caption).foregroundStyle(.secondary)
        }
    }

    private var seriesLabel: String {
        if stacked { return String(localized: "Intensity") }
        if sharedX { return "Y" }
        guard let key = scanKeys.first, let input = template.inputs.first(where: { $0.id == key }) else { return "Y" }
        return inputLabel(input)
    }

    @ViewBuilder private func inputRow(_ input: WorkspaceItem) -> some View {
        let id = input.id
        let unit = input.detail ?? ""
        let suffix = input.required == false ? " " + NSLocalizedString("(optional)", comment: "") : ""
        let label = inputLabel(input) + (unit.isEmpty ? "" : " (\(unit))") + suffix
        WaveChooser(label: label, waves: waves, choice: choose(id), input: input,
                    anchor: id == "temperature" ? nil : assignments["temperature"] ?? assignments["angle"] ?? assignments["x"]).id(id)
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
        guard template.title != nil else { return template.inputs }
        var result = template.inputs.filter { referenceMode == .peaks || !$0.id.hasPrefix("phase_") }
        if kind == "xrd_stack" && referenceMode == .peaks && !result.contains(where: { $0.id == "phase_1_angle" }) {
            if let parent = model.workspace.standardTemplates?.first(where: { $0.id == "xrd_parent" }) {
                result += parent.inputs.filter { $0.id.hasPrefix("phase_") }
            }
        }
        if kind == "xrd_rietveld" && referenceMode == .peaks {
            for offset in 0..<added {
                let i = offset + 2
                result.append(WorkspaceItem(id: "phase_\(i)_angle", name: "Phase \(i) Bragg positions",
                                            required: true, detail: "degree"))
            }
        }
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
                let label = prefix == "sigma_y_" ? String(localized: "Y \(index) uncertainty") : slot.name
                result.append(WorkspaceItem(id: prefix + String(index), name: label,
                                            required: slot.required, detail: slot.detail))
            }
        }
        return result
    }

    @ViewBuilder private var reference: some View {
        if supportsCifs {
            Picker("Reference data", selection: $referenceMode) {
                if kind == "xrd_stack" { Text("None").tag(TemplateReference.none) }
                Text("Calculate from CIF").tag(TemplateReference.cif)
                Text("Peak columns").tag(TemplateReference.peaks)
            }.pickerStyle(.segmented).id("cifSource")
        }
        if supportsCifs && referenceMode == .cif {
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
                TextField("Wavelength (Å)", text: $wavelength, prompt: Text("1.5406")).id("wavelength")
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

            }
        }
        if template.title != nil && ["xrd_stack", "xrd_parent"].contains(kind) {
            Toggle("Normalize each scan to 100", isOn: $normalize)
        } else if template.title != nil && kind == "xrd_map" {
            Toggle("Normalize to global maximum", isOn: $normalize)
        }
    }

    private var inputChanges: [String] {
        guard let preset = template.preset else { return [] }
        let lookup = Dictionary(grouping: columns, by: \.id)
        return activeBindings.keys.sorted().compactMap { key in
            guard let old = preset.fields[key], let id = assignments[key],
                  let column = lookup[id]?.first else { return nil }
            let unit = column.detail ?? ""
            let target = units[key] ?? ""
            let legend = legends[key] ?? ""
            var changes: [String] = []
            if !target.isEmpty && !unit.isEmpty && unit != target {
                changes.append(unit + " → " + target)
            }
            if let fileKey = old.fileKey, fileKey != column.fileKey {
                changes.append(String(localized: "Replacement file"))
            }
            if !legend.isEmpty && (old.fileKey == nil || old.fileKey != column.fileKey || old.legend != legend) {
                changes.append("→ " + legend)
            }
            if !old.heading.isEmpty && old.heading != column.heading { changes.append(old.heading) }
            return changes.isEmpty ? nil : key + " · " + column.name + "  " + changes.joined(separator: " · ")
        }
    }

    private var templateRequest: [String: Any] {
        let entries: [[String: String]] = activeCifs.map { url in
            let label = (cifLabels[url] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            return label.isEmpty ? ["path": url.path] : ["path": url.path, "label": label]
        }
        return ["name": kind, "bindings": activeBindings, "convertUnits": template.preset != nil, "savedFigure": template.title == nil,
                "units": units, "rows": rows, "legends": legends, "mapScans": mapScans,
                "mass": mass, "chi0": chi0, "palette": palette, "molar": molar, "cifs": entries,
                "wavelength": wavelength, "normalize": normalize]
    }

    private func submit(preview: Bool) {
        let command = template.title == nil ? "graph_template_apply" : "graph_template_standard"
        model.run(preview ? "template_preview" : command, templateRequest) { ok in
            if !ok { error = model.error; model.error = nil; return }
            if preview {
                figurePreview = model.workspace.templatePreview.flatMap { NSImage(data: $0) }
                if figurePreview == nil { error = String(localized: "Could not preview the figure.") }
            } else {
                let recent = UserDefaults.standard.stringArray(forKey: "recentFigureTemplates") ?? []
                UserDefaults.standard.set([template.galleryID] + Array(recent.filter { $0 != template.galleryID }.prefix(19)),
                                          forKey: "recentFigureTemplates")
                files.removeAll()
                dismiss()
            }
        }
    }

    private var actions: some View {
        HStack(spacing: 10) {
            if model.busy { TaskStatus(model: model) }
            Spacer()
            saveInputsButton
            Button("Preview") { submit(preview: true) }.disabled(model.busy || missing != nil)
            Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction).disabled(model.busy)
            Button("Create Graph") { submit(preview: false) }
                .disabled(!inputChanges.isEmpty && !confirmedMapping)
                .keyboardShortcut(.defaultAction)
                .buttonStyle(.borderedProminent)
                .disabled(model.busy || missing != nil)
        }.padding(14)
    }

    private var showingPreview: Binding<Bool> {
        Binding(get: { previewFile != nil || figurePreview != nil }, set: {
            if !$0 { previewFile = nil; figurePreview = nil }
        })
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollViewReader { proxy in
            Form {
                fileControls
                if !inputChanges.isEmpty {
                    Section("Check units and legends") {
                        ForEach(inputChanges, id: \.self) { Text($0).font(.caption) }
                        Button("Use input units and file labels") {
                            for (key, id) in activeBindings where id.hasPrefix("@file:") {
                                units[key] = ""
                                legends[key] = ""
                            }
                        }
                        Toggle("Confirm conversion and labels", isOn: $confirmedMapping)
                    }
                }
                Section {
                    if template.title != nil && kind != "xrd_map" {
                        Picker("Color palette", selection: $palette) {
                            ForEach(model.workspace.figurePalettes ?? []) { item in
                                Text(verbatim: item.name).tag(item.id)
                            }
                        }
                    }
                    if kind == "inverse_chi" || kind == "inverse_chi_raw" {
                        TextField("χ₀ (emu/(Oe mol))", text: $chi0, prompt: Text("0"))
                        Group {
                            if kind == "inverse_chi" {
                                Text("Use molar χ (Derived_Chi_emu_mol_Oe). Leave χ₀ at zero for 1/χ or for already corrected data.")
                            } else {
                                Text("Use Raw_moment_emu and Raw_field_oe. Enter both masses to calculate molar χ before inversion.")
                            }
                        }.font(.caption).foregroundStyle(.secondary)
                    }
                    if template.mass == true {
                        TextField("Sample mass (mg)", text: $mass, prompt: Text("10")).id("sampleMass")
                        TextField("Molar mass (g/mol)", text: $molar, prompt: Text("100")).id("molarMass")
                    }
                    reference
                    if sharedX || stacked {
                        if !files.isEmpty && unassigned.contains(where: { $0.id == "x" || $0.id.hasPrefix("scan_") || $0.id == "angle" }) {
                            Text("Check unassigned columns. Choose the correct source for each required input.")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                    bindingRows
                    if kind == "xrd_rietveld" && referenceMode == .peaks {
                        HStack {
                            Button("Add Phase") { added += 1 }
                            Button("Remove last phase") { added -= 1 }.disabled(added == 0)
                        }
                    }
                    if mapScans || (!extra.isEmpty && kind != "xrd_map") {
                        HStack {
                            Button("Add series") { added += 1 }.disabled(model.busy)
                            Button("Remove series") {
                                if let last = scanKeys.last { moveScan(last, to: nil) }
                                else if added > 0 { added -= 1 }
                            }.disabled(model.busy || added == 0)
                        }
                    }
                } header: {
                    Text(template.preset == nil ? NSLocalizedString(template.title ?? kind, comment: "") : template.id)
                } footer: {
                    Text("Assign each shared wave once.")
                }
            }.formStyle(.grouped).textFieldStyle(.roundedBorder)
            .disabled(model.busy)
            .dropDestination(for: URL.self) { urls, _ in
                guard !model.busy else { return false }
                addFiles(urls)
                return true
            }
            if let missing {
                Button {
                    let key = requiredLocation
                    withAnimation { proxy.scrollTo(key, anchor: .center) }
                } label: {
                    Text("Next required input: \(missing)")
                    if !unassigned.isEmpty { Text(verbatim: " (\(unassigned.count))") }
                }
                .font(.callout).buttonStyle(.link)
                .lineLimit(1).padding(.vertical, 5)
            }
            }
            Divider()
            actions
        }
        .onChange(of: inputChanges) { _, _ in confirmedMapping = false }
        .frame(minWidth: 760, idealWidth: 850, minHeight: 540, idealHeight: 660)
        .sheet(isPresented: showingPreview) {
            VStack {
                previewContent
                Button("Close") { showingPreview.wrappedValue = false }.keyboardShortcut(.cancelAction)
            }.padding().frame(width: 730, height: 470)
        }
        .confirmationDialog("Copy units, row ranges and numbered legend labels to all series?",
                            isPresented: Binding(get: { copyingSeries != nil }, set: { if !$0 { copyingSeries = nil } }),
                            presenting: copyingSeries) { source in
            Button("Apply") { applySeriesOptions(source) }
        }
        .interactiveDismissDisabled(model.busy)
        .onDisappear {
            if !showingPreview.wrappedValue && !files.isEmpty && !model.busy {
                model.run("template_files", ["paths": [String]()])
            }
        }
        .onAppear {
            guard !initialized else { return }
            initialized = true
            if let preset = template.preset {
                chi0 = preset.chi0 ?? ""
                referenceCount = preset.referenceCount
                added = preset.added
                mapScans = preset.mapScans
                normalize = preset.normalize
                if model.workspace.figurePalettes?.contains(where: { $0.id == preset.palette }) == true {
                    palette = preset.palette
                }
                units = preset.fields.mapValues { $0.unit }
                rows = preset.fields.mapValues { $0.rows }
                legends = preset.fields.mapValues { $0.legend }
            }
            if supportsCifs {
                if template.preset?.fields["phase_1_angle"] != nil { referenceMode = .peaks }
                else if referenceCount > 0 || kind != "xrd_stack" { referenceMode = .cif }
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
            "bindings": activeBindings, "units": units, "rows": rows, "legends": legends, "chi0": chi0,
            "referenceCount": referenceMode == .cif ? max(1, referenceCount, cifs.count) : 0, "added": added, "palette": palette, "mapScans": mapScans, "normalize": normalize
        ]
        if template.title != nil { values["kind"] = kind }
        model.run("graph_template_save_inputs", values) { ok in
            if ok { model.showToast(String(localized: "Input settings saved")) }
            else { error = model.error; model.error = nil }
        }
    }

    private func autoAssignWaves() {
        let reserved = Set(template.preset?.fields.values.compactMap { $0.fileKey } ?? [])
        let candidatesForRestore = waves
        var used = Set(assignments.values.filter { !$0.isEmpty })
        for input in inputs {
            if let existing = assignments[input.id], !existing.isEmpty { continue }
            if editedSlots.contains(input.id) { continue }
            if let saved = template.preset?.fields[input.id] {
                let candidates = candidatesForRestore.filter { item in
                    guard let key = item.fileKey else { return true }
                    return saved.fileKey == key || !reserved.contains(key)
                }
                if let match = saved.match(in: candidates) {
                    assignments[input.id] = match
                    used.insert(match)
                }
                continue
            }
            if !files.isEmpty && (stacked || sharedX) &&
                (input.id.hasPrefix("scan_") || input.id.hasPrefix("angle") || input.id == "x") { continue }
            if kind == "inverse_chi" || kind == "inverse_chi_raw" {
                let candidates = waves.filter { !used.contains($0.id) }
                let matches = WaveRecommendations.matches(input, in: candidates, anchor: assignments["temperature"])
                if matches.count == 1, let only = matches.first {
                    assignments[input.id] = only.id
                    used.insert(only.id)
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
        case "mpms_zfc_fc", "ppms_cp", "cp_t", "mh", "inverse_chi", "inverse_chi_raw": return self == .magnet
        case "rho_t", "mr", "hall", "vrh", "arrhenius", "carrier", "mobility", "nyquist": return self == .transport
        case "raman", "xps", "bands", "phonon", "tauc", "tauc_indirect": return self == .spectra
        default: return self == .general
        }
    }
}

private enum WaveRecommendations {
    static func source(_ path: String) -> String {
        String(path.prefix(upTo: path.lastIndex(of: ":") ?? path.endIndex))
    }

    static func matches(_ input: WorkspaceItem, in waves: [WorkspaceItem], anchor: String?) -> [WorkspaceItem] {
        let hints = (input.hints ?? [input.name]).map { $0.lowercased() }
        let expected = (input.detail ?? "").replacingOccurrences(of: " ", with: "")
        let sample = anchor.map(source)
        var groups = [[WorkspaceItem]](repeating: [], count: 2 * (hints.count + 1))
        for wave in waves {
            let file = wave.id.hasPrefix("@file:")
            let unit = ((file ? wave.detail : wave.waveUnit) ?? "").replacingOccurrences(of: " ", with: "")
            guard unit.isEmpty || expected.isEmpty || expected == unit else { continue }
            let name = (wave.heading ?? wave.name).trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            let priority: Int
            if wave.id == input.id || wave.suggestedRoles?.contains("xrd:" + input.id) == true {
                priority = 0
            } else if let index = hints.firstIndex(of: name) {
                priority = index + 1
            } else {
                continue
            }
            let offset = sample == source(wave.id) ? 0 : hints.count + 1
            groups[offset + priority].append(wave)
        }
        return groups.flatMap { $0 }
    }
}

private struct WaveChooser: View {
    let label: String
    let waves: [WorkspaceItem]
    @Binding var choice: String
    var compact = false
    var input: WorkspaceItem?
    var anchor: String?
    @State private var query = ""
    @State private var showing = false

    var body: some View {
        if compact {
            picker.frame(maxWidth: .infinity).accessibilityLabel(Text(label))
        } else {
            LabeledContent(label) { picker }
        }
    }

    private var picker: some View {
            Button {
                query = ""
                showing = true
            } label: {
                if let item = waves.first(where: { $0.id == choice }) {
                    Text(item.id.hasPrefix("@file:") ? item.name : item.id).lineLimit(1).truncationMode(.middle)
                    .frame(maxWidth: compact ? .infinity : nil)
                } else {
                    Text(compact ? label : String(localized: "Select Wave…")).lineLimit(1)
                        .frame(maxWidth: compact ? .infinity : nil)
                }
            }
            .popover(isPresented: $showing) {
                VStack(alignment: .leading) {
                    let matches = input.map { WaveRecommendations.matches($0, in: waves, anchor: anchor) } ?? []
                    let recommended = Set(matches.map(\.id))
                    let ordered = matches + waves.filter { !recommended.contains($0.id) }
                    Text(label).font(.headline)
                    if let example = input?.hints?.first {
                        Text("Suggested column: \(example)").foregroundStyle(.secondary)
                    }
                    if matches.isEmpty {
                        Text("No confident match. Check the column name and units.").font(.caption)
                    } else {
                        Label("Recommended series first. Check the sample.", systemImage: "star.fill")
                            .font(.caption).foregroundStyle(Color.accentColor)
                    }
                    TextField("Search waves", text: $query, prompt: Text("Name or path"))
                    Button("Clear") { choice = ""; showing = false }
                    List(ordered.filter { query.isEmpty || ($0.id + $0.name).localizedCaseInsensitiveContains(query) }) { wave in
                        Button {
                            choice = wave.id
                            showing = false
                        } label: {
                            HStack {
                                if recommended.contains(wave.id) {
                                    Image(systemName: "star.fill").foregroundStyle(Color.accentColor)
                                }
                                Text(wave.id.hasPrefix("@file:") ? wave.name : wave.id + " · " + (wave.detail ?? ""))
                                if wave.id == choice { Image(systemName: "checkmark") }
                            }.frame(maxWidth: .infinity, alignment: .leading).contentShape(Rectangle())
                        }.buttonStyle(.plain)
                    }
                }.padding().frame(width: 440, height: 390)
            }
    }
}


private enum TemplateCollection: String, CaseIterable {
    case all = "All", recent = "Recently Used", favorites = "Favorites"
    case custom = "My Figures", presets = "Saved Inputs", standard = "Standard Templates"
}

private extension FigureTemplate {
    var collection: TemplateCollection { preset == nil ? .standard : title == nil ? .custom : .presets }
    var displayName: String { preset == nil ? NSLocalizedString(title ?? id, comment: "") : id }

    var summary: String {
        if title == nil { return String(localized: "Reuse a figure with new data.") }
        if let kind { return NSLocalizedString(title ?? kind, comment: "") }
        return NSLocalizedString(templateSummary(for: id), comment: "")
    }
}

struct TemplateGallerySheet: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var collection = TemplateCollection.all
    @State private var selectedCategory: FigureCategory?
    @State private var query = ""
    @State private var favorites = Set(UserDefaults.standard.stringArray(forKey: "favoriteFigureTemplates") ?? [])
    @State private var deleting: FigureTemplate?

    private var filtered: [FigureTemplate] {
        let all = (model.workspace.graphTemplates ?? []) + (model.workspace.standardTemplates ?? [])
        let templates: [FigureTemplate]
        switch collection {
        case .all: templates = all
        case .recent:
            let recent = UserDefaults.standard.stringArray(forKey: "recentFigureTemplates") ?? []
            templates = recent.compactMap { id in all.first { $0.galleryID == id } }
        case .favorites: templates = all.filter { favorites.contains($0.galleryID) }
        default: templates = all.filter { $0.collection == collection }
        }
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        return templates.filter { item in
            if let selectedCategory, item.title == nil || !selectedCategory.includes(item.kind ?? item.id) {
                return false
            }
            return q.isEmpty || [item.displayName, item.summary, item.id, item.kind ?? "", item.title ?? ""]
                .contains { $0.localizedCaseInsensitiveContains(q) }
        }
    }

    private func toggleFavorite(_ item: FigureTemplate) {
        if !favorites.insert(item.galleryID).inserted { favorites.remove(item.galleryID) }
        UserDefaults.standard.set(Array(favorites), forKey: "favoriteFigureTemplates")
    }

    private var columns: [GridItem] { [GridItem(.adaptive(minimum: 192, maximum: 260), spacing: 12)] }

    private func card(_ item: FigureTemplate) -> some View {
        let favorite = favorites.contains(item.galleryID)
        return VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(LocalizedStringKey(item.collection.rawValue)).font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button { toggleFavorite(item) } label: {
                    Image(systemName: favorite ? "star.fill" : "star")
                        .foregroundStyle(favorite ? Color.orange : Color.secondary)
                        .frame(width: 24, height: 24)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(favorite ? Text("Remove from Favorites") : Text("Add to Favorites"))
                if item.preset != nil {
                    Menu {
                        Button("Delete Template…", role: .destructive) { deleting = item }
                    } label: { Image(systemName: "ellipsis.circle") }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
                }
            }
            Button {
                dismiss()
                DispatchQueue.main.async { model.template = item }
            } label: {
                VStack(alignment: .leading, spacing: 6) {
                    Group {
                        if item.title == nil {
                            Image(systemName: "chart.xyaxis.line").font(.largeTitle).foregroundStyle(Color.accentColor)
                        } else {
                            TemplateSchematicThumbnail(templateID: item.kind ?? item.id)
                        }
                    }
                    .frame(height: 78)
                    .frame(maxWidth: .infinity)
                    .background(Color.white, in: RoundedRectangle(cornerRadius: 6))
                    Text(item.displayName).font(.callout.weight(.medium)).lineLimit(2).help(item.displayName)
                    Text(item.summary).font(.caption).foregroundStyle(.secondary)
                        .lineLimit(2).fixedSize(horizontal: false, vertical: true)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(.primary.opacity(0.08), lineWidth: 0.5))
    }

    var body: some View {
        VStack(spacing: 0) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text("Template Gallery").font(.title3.weight(.semibold))
                    Spacer()
                    TextField("Search templates", text: $query, prompt: Text("XRD, MPMS, Raman…"))
                        .textFieldStyle(.roundedBorder)
                        .frame(width: 220)
                }
                Picker("Collection", selection: $collection) {
                    ForEach(TemplateCollection.allCases, id: \.self) { scope in
                        Text(LocalizedStringKey(scope.rawValue)).tag(scope)
                    }
                }
                .pickerStyle(.menu)
                .onChange(of: collection) { _, _ in selectedCategory = nil }
                if collection != .custom {
                    ScrollView(.horizontal) {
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
            }
            .padding(16)
            Divider()
            let matches = filtered
            if matches.isEmpty {
                ContentUnavailableView("No matching templates", systemImage: "rectangle.stack", description: Text("Change the filter or search another collection."))
            } else {
                ScrollView {
                    LazyVGrid(columns: columns, spacing: 12) {
                        ForEach(matches, id: \.galleryID) { item in card(item) }
                    }.padding(16)
                }
            }
            Divider()
            HStack {
                Text("\(matches.count) templates").font(.caption).foregroundStyle(.secondary).monospacedDigit()
                Spacer()
                Button("Close", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction)
            }
            .padding(12)
        }
        .frame(minWidth: 720, idealWidth: 820, minHeight: 540, idealHeight: 680)
        .disabled(model.busy)
        .alert("Delete Template…", isPresented: Binding(
            get: { deleting != nil }, set: { if !$0 { deleting = nil } }
        ), presenting: deleting) { item in
            Button("Cancel", role: .cancel) {}
            Button("Delete Template", role: .destructive) {
                model.run("graph_template_delete", ["name": item.id]) { ok in
                    if ok { forgetTemplate(item) }
                }
            }
        } message: { item in Text(item.id) }
    }

    private func forgetTemplate(_ item: FigureTemplate) {
        if favorites.contains(item.galleryID) { toggleFavorite(item) }
        let recent = UserDefaults.standard.stringArray(forKey: "recentFigureTemplates") ?? []
        UserDefaults.standard.set(recent.filter { $0 != item.galleryID }, forKey: "recentFigureTemplates")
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
    case "inverse_chi_raw": return "Calculate molar χ from moment (emu), field (Oe) and sample properties before inversion."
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
