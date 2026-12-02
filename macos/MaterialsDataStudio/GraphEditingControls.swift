import Foundation
import SwiftUI

struct GraphEditingControls: View {
    @ObservedObject var model: WorkspaceModel
    @State private var openEditor: GraphAddition?

    var body: some View {
        Menu {
            Button("Append Trace…", systemImage: "waveform.path") { openEditor = .trace }
                .disabled(!waves.contains(where: { $0.waveRank == 1 }))
            Button("Append Image…", systemImage: "photo") { openEditor = .image }
                .disabled(!waves.contains(where: \.canDisplayAsImage))
            Button("Add Annotation…", systemImage: "text.bubble") { openEditor = .annotation }
            Divider()
            Button("Show Legend", systemImage: "list.bullet.rectangle") { run("Legend") }
                .disabled(model.workspace.traces?.isEmpty != false)
            Button("Hide Legend") { run("Legend/K") }
            Button("Fit Axes to Data", systemImage: "arrow.up.left.and.arrow.down.right") { fitAxes() }
                .disabled(model.workspace.axes?.isEmpty != false)
        } label: {
            Label("Edit Graph", systemImage: "slider.horizontal.3")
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
