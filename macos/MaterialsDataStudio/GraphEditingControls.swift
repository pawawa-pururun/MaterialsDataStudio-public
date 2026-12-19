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
    @State private var selected: FigureTemplate?
    @State private var deleting: FigureTemplate?

    private var templates: [FigureTemplate] { model.workspace.graphTemplates ?? [] }
    private var trimmed: String { name.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var exists: Bool { templates.contains { $0.id == trimmed } }

    var body: some View {
        Menu("Figure Templates") {
            Menu("Standard Templates") {
                ForEach(model.workspace.standardTemplates ?? []) { item in
                    Button(LocalizedStringKey(item.title ?? item.id)) { selected = item }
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
                    Button(item.id) { selected = item }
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
            TextField("Template Name", text: $name)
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
        .sheet(item: $selected) { item in
            FigureInputEditor(model: model, template: item)
        }
    }

    private func save(overwrite: Bool) {
        model.run("graph_template_save", ["name": trimmed, "overwrite": overwrite])
    }
}

private struct FigureInputEditor: View {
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
    private var waves: [WorkspaceItem] { model.workspace.waves ?? [] }
    private var maxCifs: Int { template.id == "xrd_rietveld" ? 6 : 5 }
    private var supportsCifs: Bool {
        template.title != nil && ["xrd_stack", "xrd_parent", "xrd_rietveld"].contains(template.id)
    }
    private var inputs: [WorkspaceItem] {
        template.inputs.filter { cifs.isEmpty || !$0.id.hasPrefix("phase_") }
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
                TextField("Wavelength (Å)", text: $wavelength)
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
                Section {
                    if template.title != nil && template.id != "xrd_map" {
                        Picker("Color palette", selection: $palette) {
                            ForEach(model.workspace.figurePalettes ?? []) { item in
                                Text(verbatim: item.name).tag(item.id)
                            }
                        }
                    }
                    if template.mass == true {
                        TextField("Sample mass (mg)", text: $mass)
                        TextField("Molar mass (g/mol)", text: $molar)
                    }
                    reference
                    ForEach(inputs) { input in
                        let unit = input.detail ?? ""
                        let suffix = input.required == false ? " " + NSLocalizedString("(optional)", comment: "") : ""
                        let label = NSLocalizedString(input.name, comment: "") + (unit.isEmpty ? "" : " (\(unit))") + suffix
                        Picker(label, selection: Binding(
                            get: { assignments[input.id] ?? "" },
                            set: { assignments[input.id] = $0 }
                        )) {
                            Text("Select Wave…").tag("")
                            ForEach(waves) { wave in
                                Text(wave.id + " · " + (wave.detail ?? "")).tag(wave.id)
                            }
                        }
                    }
                } header: {
                    Text(template.title.map { NSLocalizedString($0, comment: "") } ?? template.id)
                } footer: {
                    Text("Import data into the document first. Assign each shared wave once.")
                }
            }.formStyle(.grouped)
            Divider()
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Create Graph") {
                    let command = template.title == nil ? "graph_template_apply" : "graph_template_standard"
                    let values: [String: Any] = ["name": template.id, "bindings": assignments, "mass": mass, "palette": palette,
                                                 "molar": molar, "cif": cifs.first?.path ?? "", "cifs": cifs.map(\.path),
                                                 "wavelength": wavelength, "normalize": normalize]
                    model.run(command, values) { ok in
                        if ok { dismiss() }
                        else { error = model.error; model.error = nil }
                    }
                }
                .keyboardShortcut(.defaultAction)
                .buttonStyle(.borderedProminent)
                .disabled(model.busy || (template.mass == true && (mass.isEmpty || molar.isEmpty))
                          || (!cifs.isEmpty && wavelength.isEmpty) || inputs.contains { $0.required != false && assignments[$0.id, default: ""].isEmpty })
            }.padding(16)
        }
        .frame(width: 540, height: 420)
        .onAppear {
            for input in template.inputs {
                let matches = waves.filter { $0.name == input.id.components(separatedBy: ":").last }
                assignments[input.id] = waves.first { $0.id == input.id }?.id
                    ?? (matches.count == 1 ? matches.first?.id : nil)
            }
        }
        .alert("Figure Templates", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: { Text(error ?? "") }
    }
}
