import SwiftUI

struct AnalysisExportEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var format = "pdf"
    @State private var options: AnalysisExportOptions
    @State private var selectedCurves: Set<Int>
    @State private var error: String?

    private let curves: [String]

    init(model: WorkspaceModel, options: AnalysisExportOptions, curves: [String]) {
        self.model = model
        self.curves = curves
        _options = State(initialValue: options)
        _selectedCurves = State(initialValue: Set(curves.indices))
    }

    private var isData: Bool { ["csv", "tsv"].contains(format) }
    private var isVector: Bool { ["pdf", "svg"].contains(format) }
    private var isImage: Bool { !isData && format != "h5xp" }
    private var dimensionsAreValid: Bool {
        (2...100).contains(options.width) && (2...100).contains(options.height)
            && (isVector || (50...2400).contains(options.dpi))
    }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section("Export Analysis Plot") {
                    Picker("Format", selection: $format) {
                        ForEach(["pdf", "svg", "png", "tiff", "jpg", "csv", "tsv", "h5xp"], id: \.self) {
                            Text($0.uppercased()).tag($0)
                        }
                    }
                    if isImage {
                        imageOptions
                    } else if isData {
                        curveOptions
                    }
                }
            }
            .formStyle(.grouped)
            Divider()
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Export…", action: export)
                    .buttonStyle(.borderedProminent)
                    .disabled(model.busy || (isData && selectedCurves.isEmpty) || (isImage && !dimensionsAreValid))
            }
            .padding(16)
        }
        .frame(width: 450, height: 390)
        .alert("Export Analysis Plot", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: {
            Text(error ?? "")
        }
    }

    @ViewBuilder
    private var imageOptions: some View {
        TextField("Width (cm)", value: $options.width, format: .number)
        TextField("Height (cm)", value: $options.height, format: .number)
        if !isVector {
            TextField("Resolution (DPI)", value: $options.dpi, format: .number)
        }
        if format != "jpg" {
            Toggle("Transparent Background", isOn: $options.transparent)
        }
        if !dimensionsAreValid {
            Text("Enter a width and height from 2 to 100 cm and a resolution from 50 to 2400 DPI.")
                .font(.footnote).foregroundStyle(.secondary)
        }
    }

    private var curveOptions: some View {
        ForEach(curves.indices, id: \.self) { index in
            Toggle(curves[index], isOn: Binding(
                get: { selectedCurves.contains(index) },
                set: { selected in
                    if selected { selectedCurves.insert(index) }
                    else { selectedCurves.remove(index) }
                }
            ))
        }
    }

    private func export() {
        guard let path = model.destination(suffix: format) else { return }
        let values: [String: Any] = [
            "path": path, "options": [
                "width": options.width, "height": options.height,
                "dpi": isVector ? 300 : options.dpi, "transparent": options.transparent,
                "curves": selectedCurves.sorted(),
            ],
        ]
        model.run("export", values) { success in
            if success {
                dismiss()
            } else {
                error = model.error
                model.error = nil
            }
        }
    }
}
