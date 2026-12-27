import SwiftUI

private struct ExportProfile: Codable, Identifiable, Equatable {
    var id: String { name }
    let name: String
    let format: String
    let width: Double
    let height: Double
    let dpi: Int
    let transparent: Bool
    let customSize: Bool
}

private enum ExportProfileStore {
    private static let key = "MDSExportProfiles"

    static func load() -> [ExportProfile] {
        guard let data = UserDefaults.standard.data(forKey: key),
              let profiles = try? JSONDecoder().decode([ExportProfile].self, from: data) else { return [] }
        return profiles
    }

    static func save(_ profiles: [ExportProfile]) {
        if let data = try? JSONEncoder().encode(profiles) {
            UserDefaults.standard.set(data, forKey: key)
        }
    }
}

struct PlotExportEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var format = "pdf"
    @State private var options: AnalysisExportOptions
    @State private var selectedSeries: Set<String>
    @State private var error: String?
    @State private var customSize = false
    @State private var displayed = true
    @State private var color = true
    @State private var rasterizeMeshes = false
    @State private var profiles: [ExportProfile] = ExportProfileStore.load()
    @State private var savingProfile = false
    @State private var profileName = ""

    private let series: [WorkspaceItem]
    private let isGraph: Bool

    init(model: WorkspaceModel, options: AnalysisExportOptions, series: [WorkspaceItem], isGraph: Bool) {
        self.model = model
        self.series = series
        self.isGraph = isGraph
        _options = State(initialValue: options)
        _selectedSeries = State(initialValue: Set(series.filter { $0.visible != false }.map(\.id)))
    }

    private var isData: Bool { ["csv", "tsv", "itx"].contains(format) }
    private var isVector: Bool { ["pdf", "svg", "eps"].contains(format) }
    private var isImage: Bool { !isData && format != "h5xp" }
    private var canBeTransparent: Bool { !["jpg", "bmp", "eps"].contains(format) }
    private var title: LocalizedStringKey { isGraph ? "Export Graph" : "Export Analysis Plot" }
    private var formats: [String] {
        let basic = ["pdf", "svg", "png", "tiff", "jpg", "csv", "tsv", "h5xp"]
        return isGraph ? basic + ["eps", "bmp", "itx"] : basic + ["itx"]
    }

    private var dimensionsAreValid: Bool {
        if isGraph {
            return (!customSize || (0 < options.width && options.width <= 254 && 0 < options.height && options.height <= 254))
                && (10...2400).contains(options.dpi)
        }
        return (2...100).contains(options.width) && (2...100).contains(options.height)
            && (isVector || (50...2400).contains(options.dpi))
    }

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section(title) {
                    Picker("Format", selection: $format) {
                        ForEach(formats, id: \.self) {
                            Text($0.uppercased()).tag($0)
                        }
                    }
                    if isImage {
                        imageOptions
                    } else if isData {
                        seriesOptions
                    }
                }
            }
            .formStyle(.grouped)
            Divider()
            HStack {
                Spacer()
                if model.busy { TaskStatus(model: model) }
                Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction).disabled(model.busy)
                Button("Export…", action: export)
                    .buttonStyle(.borderedProminent)
                    .disabled(model.busy || (isData && selectedSeries.isEmpty) || (isImage && !dimensionsAreValid))
            }
            .padding(16)
        }
        .frame(width: 450, height: 464)
        .alert("Save Export Profile…", isPresented: $savingProfile) {
            TextField("Profile Name", text: $profileName, prompt: Text("PRB Single Column"))
            Button("Cancel", role: .cancel) {}
            Button("Save") { saveCurrentProfile() }
                .disabled(profileName.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
        .alert(title, isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            Button("OK", role: .cancel) { error = nil }
        } message: {
            Text(error ?? "")
        }
    }

    @ViewBuilder
    private var imageOptions: some View {
        Menu("Publication size") {
            Button("APS / Nature · 8.6 cm") { resize(8.6) }
            Button("Two columns · 17.8 cm") { resize(17.8) }
            Button("Slide · 16:9") { customSize = true; options.width = 25.6; options.height = 14.4 }
            if !profiles.isEmpty {
                Divider()
                ForEach(profiles) { profile in
                    Button(profile.name) { applyProfile(profile) }
                }
                Menu("Delete Profile…") {
                    ForEach(profiles) { profile in
                        Button(profile.name, role: .destructive) { deleteProfile(profile) }
                    }
                }
            }
            Divider()
            Button("Save Current as Profile…") {
                profileName = ""
                savingProfile = true
            }
        }
        if isGraph {
            Toggle("Custom Figure Size", isOn: $customSize)
        }
        if !isGraph || customSize {
            TextField("Width (cm)", value: $options.width, format: .number, prompt: Text("8.6"))
            TextField("Height (cm)", value: $options.height, format: .number, prompt: Text("6.4"))
        }
        if !isVector {
            TextField("Resolution (DPI)", value: $options.dpi, format: .number, prompt: Text("600"))
        }
        if canBeTransparent {
            Toggle("Transparent Background", isOn: $options.transparent)
        }
        if isGraph {
            Toggle("Color", isOn: $color)
            if ["pdf", "svg"].contains(format) {
                Toggle("Rasterize Image Meshes", isOn: $rasterizeMeshes)
            }
        }
        if !dimensionsAreValid {
            Text(isGraph
                 ? "Enter positive dimensions up to 254 cm and a resolution from 10 to 2400 DPI."
                 : "Enter a width and height from 2 to 100 cm and a resolution from 50 to 2400 DPI.")
                .font(.footnote).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder
    private var seriesOptions: some View {
        if isGraph {
            Toggle("Use Displayed Coordinates", isOn: $displayed)
        }
        ForEach(series) { item in
            Toggle(item.name, isOn: Binding(
                get: { selectedSeries.contains(item.id) },
                set: { selected in
                    if selected { selectedSeries.insert(item.id) }
                    else { selectedSeries.remove(item.id) }
                }
            ))
        }
    }

    private func resize(_ width: Double) {
        let ratio = options.width > 0 ? options.height / options.width : 0.75
        customSize = true
        options.width = width
        options.height = max(2, width * ratio)
    }

    private func export() {
        guard let path = model.destination(suffix: format) else { return }
        let identifiers = series.map(\.id).filter { selectedSeries.contains($0) }
        let values: [String: Any] = [
            "path": path, "options": [
                "width": options.width, "height": options.height,
                "dpi": isVector ? 300 : options.dpi, "transparent": canBeTransparent && options.transparent,
                "curves": identifiers.compactMap { Int($0) },
                "series": identifiers, "displayed": displayed, "color": color,
                "customSize": customSize, "rasterizeMeshes": rasterizeMeshes,
            ],
        ]
        model.run("export", values) { success in
            if success {
                model.showToast(String(localized: "Figure exported"))
                dismiss()
            } else {
                error = model.error
                model.error = nil
            }
        }
    }

    private func applyProfile(_ profile: ExportProfile) {
        if formats.contains(profile.format) { format = profile.format }
        customSize = profile.customSize
        options.width = profile.width
        options.height = profile.height
        options.dpi = profile.dpi
        options.transparent = profile.transparent
    }

    private func saveCurrentProfile() {
        let trimmed = profileName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        let entry = ExportProfile(
            name: trimmed, format: format, width: options.width, height: options.height,
            dpi: options.dpi, transparent: options.transparent, customSize: customSize
        )
        profiles.removeAll { $0.name == trimmed }
        profiles.append(entry)
        profiles.sort { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
        ExportProfileStore.save(profiles)
    }

    private func deleteProfile(_ profile: ExportProfile) {
        profiles.removeAll { $0.id == profile.id }
        ExportProfileStore.save(profiles)
    }
}
