import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct PhaseSearchEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var tab = "observed"
    @State private var draft: [String: String] = [:]
    @State private var registering = false

    var body: some View {
        if let phase = model.workspace.phase {
            VStack(spacing: 0) {
                HStack(spacing: 12) {
                    Label("Phase Search–Match", systemImage: "waveform.path.ecg")
                        .font(.headline)
                    Spacer()
                    if phase.busy {
                        ProgressView().controlSize(.small)
                        Button("Stop") { model.run("phase_stop") }.disabled(model.busy)
                    }
                    Button("Done") { model.run("phase_close") { if $0 { dismiss() } } }
                        .disabled(phase.busy || model.busy)
                }
                .padding(14)
                .background(.bar)
                Divider()
                HSplitView {
                    inspector(phase)
                        .frame(minWidth: 290, idealWidth: 330, maxWidth: 420, maxHeight: .infinity)
                    results(phase)
                        .frame(minWidth: 500, maxWidth: .infinity, maxHeight: .infinity)
                        .layoutPriority(1)
                }
                Divider()
                Text(phase.status)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 14).padding(.vertical, 9)
                    .textSelection(.enabled)
            }
            .frame(minWidth: 810, idealWidth: 1020, minHeight: 560, idealHeight: 675)
            .background(Color(nsColor: .windowBackgroundColor))
            .onAppear { loadDraft(phase.fields) }
            .onChange(of: phase.fields) { _, fields in loadDraft(fields) }
            .task(id: phase.busy && model.error == nil) {
                while !Task.isCancelled && model.workspace.phase?.busy == true && model.error == nil {
                    try? await Task.sleep(for: .milliseconds(350))
                    if !Task.isCancelled { model.run("phase_poll") }
                }
            }
            .fileImporter(
                isPresented: $registering,
                allowedContentTypes: [UTType(filenameExtension: "cif") ?? .data],
                allowsMultipleSelection: true
            ) { result in
                switch result {
                case .success(let urls): model.run("phase_register", ["paths": urls.map(\.path)])
                case .failure(let error): model.error = error.localizedDescription
                }
            }
            .alert("Phase Search–Match", isPresented: Binding(
                get: { model.error != nil }, set: { if !$0 { model.error = nil } }
            )) {
                Button("OK", role: .cancel) { model.error = nil }
            } message: { Text(model.error ?? "") }
        }
    }

    private func inspector(_ phase: PhaseState) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Picker("Experimental Dataset", selection: Binding(
                get: { phase.selectedDataset }, set: { model.run("phase_dataset", ["value": $0]) }
            )) {
                ForEach(phase.datasets) { Text($0.name).tag($0.id) }
            }
            Picker("Phase Search Settings", selection: $tab) {
                Text("Observed Peaks").tag("observed")
                Text("Search").tag("search")
                Text("Library").tag("library")
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    switch tab {
                    case "search": searchInputs(phase)
                    case "library": library(phase)
                    default: observation(phase)
                    }
                }
                .padding(.trailing, 4)
            }
        }
        .padding(14)
        .background(Color(nsColor: .controlBackgroundColor))
        .disabled(phase.busy || model.busy)
    }

    private func observation(_ phase: PhaseState) -> some View {
        Group {
            picker("Radiation", key: "radiation", phase: phase)
            fields(phase.observation)
            Button("Use Measured Range") { submit("range", phase: phase) }
            DisclosureGroup("Advanced Detection") { fields(phase.detection).padding(.top, 8) }
            HStack {
                Button("Detect Peaks") { submit("detect", phase: phase) }
                    .buttonStyle(.borderedProminent)
                Button("Use Fitted Peaks") { submit("use_fit", phase: phase) }
            }
            if !phase.peaks.isEmpty {
                Divider()
                Text("Detected Reflections").font(.headline)
                ForEach(phase.peaks) { peak in
                    Toggle(isOn: Binding(get: { peak.included }, set: {
                        model.run("phase_peak", ["row": peak.id, "included": $0])
                    })) {
                        HStack {
                            Text(peak.position, format: .number.precision(.fractionLength(3)))
                            Text("°").foregroundStyle(.secondary)
                            Spacer()
                            Text(peak.intensity, format: .number.precision(.significantDigits(1...5)))
                                .foregroundStyle(.secondary)
                        }
                        .monospacedDigit()
                    }
                    .toggleStyle(.checkbox)
                }
            }
        }
    }

    private func searchInputs(_ phase: PhaseState) -> some View {
        Group {
            picker("Database", key: "source", phase: phase)
            fields(Array(phase.filters.prefix(4)))
            DisclosureGroup("Advanced Search") {
                VStack(alignment: .leading, spacing: 9) {
                    picker("Crystal System", key: "crystal_system", phase: phase)
                    fields(Array(phase.filters.dropFirst(4)))
                    fields(phase.search)
                }
                .padding(.top, 8)
            }
            HStack {
                Button("Search Candidates") { submit("search", phase: phase) }
                    .buttonStyle(.borderedProminent)
                    .disabled(!phase.canSearch)
                Button("Recalculate") { submit("recalculate", phase: phase) }
                    .disabled(!phase.canSearch || !phase.canRecalculate)
            }
            Button("Apply Settings") { submit("apply", phase: phase) }
            if !phase.canSearch {
                Text("Detect or select fitted peaks to enable search.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        }
    }

    private func library(_ phase: PhaseState) -> some View {
        Group {
            Button("Register CIF Files…") { registering = true }
            if phase.library.isEmpty {
                Text("No registered CIF files").foregroundStyle(.secondary)
            }
            ForEach(phase.library) { entry in
                HStack {
                    VStack(alignment: .leading) {
                        Text(entry.name).lineLimit(1)
                        Text(entry.detail ?? "").font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Button { model.run("phase_remove", ["id": entry.id]) } label: {
                        Label("Remove Registration", systemImage: "minus.circle")
                    }
                    .labelStyle(.iconOnly)
                    .buttonStyle(.borderless)
                    .help("Remove Registration")
                }
            }
        }
    }

    private func results(_ phase: PhaseState) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            if let preview = model.phasePreview {
                Image(nsImage: preview).resizable().scaledToFit()
                    .accessibilityLabel("Diffraction preview")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .padding(14)
            } else {
                ContentUnavailableView("Diffraction Preview", systemImage: "waveform.path.ecg")
                    .frame(maxHeight: .infinity)
            }
            Divider()
            if !phase.candidates.isEmpty {
                Table(phase.candidates) {
                    TableColumn("Use") { candidate in
                        Toggle("Include \(candidate.name)", isOn: Binding(get: { candidate.included }, set: {
                            model.run("phase_candidate", ["row": candidate.row, "included": $0])
                        }))
                        .labelsHidden()
                        .toggleStyle(.checkbox)
                    }
                    .width(min: 30, ideal: 38, max: 56)
                    TableColumn("Formula", value: \.name)
                    TableColumn("Database", value: \.source)
                    TableColumn("Space Group", value: \.spaceGroup)
                    TableColumn("Match Score") { row in
                        Text(row.score, format: .number.precision(.fractionLength(2))).monospacedDigit()
                    }
                    TableColumn("Matched") { row in Text(row.matches, format: .number) }
                }
                .frame(height: 120)
                .disabled(phase.busy || model.busy)
                Divider()
            }
            ScrollView {
                Text(phase.details)
                    .font(.caption)
                    .textSelection(.enabled)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(12)
            }
            .frame(height: 67)
            Divider()
            HStack {
                Button("Add Calculated Pattern") { submit("overlay", phase: phase) }
                Button("Add Matched Markers") { submit("markers", phase: phase) }
                Button("Add Phase Ticks") { submit("ticks", phase: phase) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(12)
            .disabled(!phase.canAdopt || model.busy)
        }
    }

    private func picker(_ label: LocalizedStringKey, key: String, phase: PhaseState) -> some View {
        Picker(label, selection: Binding(
            get: { phase.choices[key]?.selected ?? "" },
            set: { submit("choice", phase: phase, extra: ["key": key, "value": $0]) }
        )) {
            ForEach(phase.choices[key]?.items ?? []) { item in
                Text(item.name.isEmpty ? LocalizedStringKey("Any") : LocalizedStringKey(item.name)).tag(item.id)
            }
        }
    }

    private func fields(_ fields: [WorkspaceField]) -> some View {
        Grid(alignment: .leading, horizontalSpacing: 10, verticalSpacing: 7) {
            ForEach(fields) { field in
                GridRow {
                    Text(LocalizedStringKey(field.label))
                    TextField(LocalizedStringKey(field.label), text: Binding(
                        get: { draft[field.id] ?? display(field) }, set: { draft[field.id] = $0 }
                    ))
                    .labelsHidden()
                    .frame(minWidth: 65, maxWidth: 115)
                    .monospacedDigit()
                }
            }
        }
    }

    private func display(_ field: WorkspaceField) -> String {
        field.text ?? field.value?.formatted(.number.grouping(.never).precision(.fractionLength(0...9))) ?? ""
    }

    private func loadDraft(_ fields: [WorkspaceField]) {
        draft = Dictionary(uniqueKeysWithValues: fields.map { ($0.id, display($0)) })
    }

    private func submit(_ action: String, phase: PhaseState, extra: [String: Any] = [:]) {
        var numeric: [String: Double] = [:]
        var text: [String: String] = [:]
        let formatter = NumberFormatter()
        formatter.numberStyle = .decimal
        for field in phase.fields {
            guard let input = draft[field.id], input != display(field) else { continue }
            if field.value != nil {
                let trimmed = input.trimmingCharacters(in: .whitespacesAndNewlines)
                guard let value = Double(trimmed) ?? formatter.number(from: trimmed)?.doubleValue, value.isFinite else {
                    model.error = String(localized: "Enter a valid numeric value for \(NSLocalizedString(field.label, comment: "Phase search setting")).")
                    return
                }
                numeric[field.id] = value
            } else {
                text[field.id] = input
            }
        }
        var values = extra
        values["numeric"] = numeric
        values["text"] = text
        model.run("phase_\(action)", values)
    }
}
