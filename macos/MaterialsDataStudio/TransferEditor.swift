import AppKit
import SwiftUI

struct TransferRequest: Identifiable {
    let id = UUID()
    var note = ""
}

struct TransferEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var targetID: UUID?
    @State private var mode = "graph"
    @State private var graph = ""
    @State private var note: String
    @State private var confirmed = false
    @State private var message: String?
    @State private var sending = false

    init(model: WorkspaceModel, request: TransferRequest) {
        self.model = model
        _note = State(initialValue: request.note)
    }

    private var candidates: [WorkspaceModel] {
        WorkspaceModel.instances.allObjects.filter {
            $0.workspace.hasGraph && !$0.toolIsOpen && !$0.toolIsBusy
        }.sorted { $0.documentName("graph") < $1.documentName("graph") }
    }
    private var target: WorkspaceModel? { candidates.first { $0.windowID == targetID } }
    private var targets: [WorkspaceItem] { target?.workspace.graphTargets ?? [] }
    private var axes: String { targets.first { $0.id == graph }?.detail ?? "" }
    private var checkAxes: Bool { targetID != nil && mode == "traces" && (axes.isEmpty || axes != model.workspace.transferAxes) }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section("Destination") {
                    Picker("Graph Document", selection: $targetID) {
                        Text("New Document in New Window").tag(nil as UUID?)
                        ForEach(candidates, id: \.windowID) { entry in
                            Text(entry.documentName("graph") + (entry === model ? String(localized: " (this window)") : ""))
                                .tag(Optional(entry.windowID))
                        }
                    }
                    if targetID != nil {
                        Picker("Transfer", selection: $mode) {
                            Text("Add graph and waves").tag("graph")
                            Text("Append to existing graph").tag("traces")
                            Text("Add waves only").tag("waves")
                        }
                        if mode == "traces" {
                            Picker("Graph", selection: $graph) {
                                Text("Select a Graph").tag("")
                                ForEach(targets) { item in Text(item.name).tag(item.id) }
                            }
                            if checkAxes && !graph.isEmpty {
                                Text("Check axis labels and units before appending.").foregroundStyle(.orange)
                                LabeledContent("Source", value: model.workspace.transferAxes ?? "—")
                                LabeledContent("Destination", value: axes.isEmpty ? "—" : axes)
                                Toggle("Use the destination axes without unit conversion", isOn: $confirmed)
                            }
                        }
                    }
                }
                Section("Series") {
                    ForEach(Array((model.workspace.series ?? []).enumerated()), id: \.offset) { _, title in Text(title) }
                }
                if targetID == nil || mode != "waves" {
                    Section("Annotation") {
                        if let controls = model.workspace.analysisControls {
                            ForEach(controls) { group in
                                ForEach(group.results, id: \.self) { result in
                                    Button(result) { note = result }
                                }
                            }
                        }
                        TextField("Optional annotation", text: $note, axis: .vertical).lineLimit(1...6)
                    }
                }
            }.formStyle(.grouped)
            Divider()
            HStack {
                if let message { Text(message).foregroundStyle(.red) }
                if sending { ProgressView().controlSize(.small) }
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Send to Graph Editor", action: send)
                    .keyboardShortcut(.defaultAction)
                    .disabled(targetID != nil && (target == nil || target?.busy == true ||
                        (mode == "traces" && (!targets.contains { $0.id == graph } || (checkAxes && !confirmed)))))
            }.padding()
        }
        .frame(width: 530, height: 440)
        .disabled(sending)
        .interactiveDismissDisabled(sending)
        .onChange(of: targetID) { _, _ in graph = ""; confirmed = false }
        .onChange(of: graph) { _, _ in confirmed = false }
    }

    private func send() {
        let destination = target
        let selectedMode = targetID == nil ? "new" : mode
        var options: [String: Any] = ["target": graph, "mode": selectedMode, "note": note]
        sending = true
        if destination === model {
            model.run("transfer", options) { ok in
                sending = false
                if ok { dismiss() }
                else { message = model.error; model.error = nil }
            }
            return
        }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString).appendingPathExtension("mdsg")
        options["path"] = file.path
        model.run("transfer_stage", ["path": file.path]) { ok in
            sending = false
            guard ok else {
                try? FileManager.default.removeItem(at: file)
                message = model.error
                model.error = nil
                return
            }
            let receive: (WorkspaceModel) -> Void = { receiver in
                guard !receiver.busy, !receiver.toolIsOpen, !receiver.toolIsBusy else {
                    try? FileManager.default.removeItem(at: file)
                    model.error = String(localized: "The destination is busy. Try again.")
                    return
                }
                receiver.window?.makeKeyAndOrderFront(nil)
                receiver.run("transfer_receive", options) { _ in try? FileManager.default.removeItem(at: file) }
            }
            dismiss()
            if let destination { receive(destination) }
            else { model.inNewWindow(receive) }
        }
    }
}
