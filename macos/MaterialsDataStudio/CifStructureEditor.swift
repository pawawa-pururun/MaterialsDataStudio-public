import AppKit
import SwiftUI

struct CifStructureEditor: View {
    @ObservedObject var model: WorkspaceModel
    @State private var section = "cell"
    @State private var cell: [String: Double]
    @State private var group: String
    @State private var changed = "a"
    @State private var sites: [CifSiteDraft]
    @State private var settings: CifSimulationSettings
    @State private var broadened: Bool
    @State private var width: Double
    @State private var preview: NSImage?
    @State private var simulated: CifPreviewDraft?
    @State private var measurement = ""
    @State private var livePreview = true
    @State private var sliderCenters: [String: Double]

    init(structure: CifStructure, model: WorkspaceModel) {
        self.model = model
        _cell = State(initialValue: structure.cell)
        _sliderCenters = State(initialValue: structure.cell)
        _group = State(initialValue: structure.symmetry.name)
        _sites = State(initialValue: structure.sites.map(CifSiteDraft.init))
        _settings = State(initialValue: structure.settings)
        if let selected = model.workspace.analysisSelected, structure.measurements[selected] != nil {
            _measurement = State(initialValue: selected)
        }
        _broadened = State(initialValue: structure.settings.width != nil)
        _width = State(initialValue: structure.settings.width ?? 0.15)
    }

    private var currentDraft: CifPreviewDraft {
        var options = settings
        options.width = broadened ? width : nil
        return CifPreviewDraft(measurement: measurement, cell: cell, group: group, sites: sites, settings: options)
    }

    var body: some View {
        if let structure = model.workspace.cifStructure {
            VStack(alignment: .leading, spacing: 0) {
                HStack {
                    Text("CIF Structure").font(.headline).accessibilityAddTraits(.isHeader)
                    Spacer()
                    Text(structure.name).foregroundStyle(.secondary).lineLimit(1)
                }
                .padding(16)
                HSplitView {
                    List(selection: $section) {
                        Label("Unit Cell", systemImage: "cube").tag("cell")
                        Label("Atom Sites", systemImage: "point.3.connected.trianglepath.dotted").tag("sites")
                        Label("Simulation", systemImage: "waveform.path.ecg").tag("simulation")
                    }
                    .listStyle(.sidebar)
                    .frame(minWidth: 155, idealWidth: 172, maxWidth: 210)
                    content(structure)
                        .frame(minWidth: 550, maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                }
                Divider()
                if let preview {
                    Image(nsImage: preview).resizable().scaledToFit()
                        .frame(maxWidth: .infinity, minHeight: 148, idealHeight: 194, maxHeight: 228)
                        .accessibilityLabel("Simulated diffraction preview")
                        .opacity(simulated == currentDraft ? 1 : 0.28)
                        .overlay {
                            if simulated != currentDraft && !model.busy {
                                Button("Preview Pattern") { submit("preview") }
                            }
                        }
                }
                HStack {
                    Button("Preview Pattern") { submit("preview") }
                    Toggle("Preview after slider edits", isOn: $livePreview)
                    Spacer()
                    if preview != nil {
                        Button("Hide Preview") { preview = nil }
                    }
                }.padding(.horizontal, 16).padding(.top, 8)
                HStack {
                    Button("Revert Changes") { model.run("cif_edit_revert", completion: load) }
                    Button("Save Edited CIF As…") {
                        if let path = model.destination(suffix: "cif") { submit("save", values: ["path": path]) }
                    }
                    Spacer()
                    Button("Cancel") { model.run("cif_edit_close") }.keyboardShortcut(.cancelAction)
                    Button("Simulate") { submit("apply") }.buttonStyle(.borderedProminent)
                }
                .padding(16)
            }
            .frame(minWidth: 760, idealWidth: 900, minHeight: 535, idealHeight: 690)
            .background(Color(nsColor: .windowBackgroundColor))
            .disabled(model.busy)
            .overlay(alignment: .top) { if model.busy { TaskStatus(model: model) } }
            .alert("CIF Structure", isPresented: Binding(
                get: { model.error != nil }, set: { if !$0 { model.error = nil } }
            )) { Button("OK", role: .cancel) { model.error = nil } } message: { Text(model.error ?? "") }
        }
    }

    @ViewBuilder
    private func content(_ structure: CifStructure) -> some View {
        switch section {
        case "sites": siteTable
        case "simulation": simulation(structure)
        default: unitCell(structure)
        }
    }

    private func unitCell(_ structure: CifStructure) -> some View {
        Form {
            Section("Symmetry") {
                TextField("Space Group (H-M)", text: $group, prompt: Text("P 1"))
                    .onSubmit { submit("review") }
                LabeledContent("International Number", value: String(structure.symmetry.number))
                LabeledContent("Crystal System", value: structure.symmetry.crystal_system.capitalized)
                Button("Apply Symmetry") { submit("review") }
            }
            Section("Lattice Parameters") {
                ForEach(["a", "b", "c", "alpha", "beta", "gamma"], id: \.self) { key in
                    latticeValue(key, editable: structure.editable.contains(key))
                }
            }
            if !structure.warnings.isEmpty {
                Text("The structure includes sites with partial occupancy.").foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
    }

    private func latticeValue(_ key: String, editable: Bool) -> some View {
        let center = sliderCenters[key] ?? 1.0
        let low = max(0.001, center * 0.95)
        let high = max(low + 0.001, min(center * 1.05, key.count == 1 ? Double.greatestFiniteMagnitude : 179.999))
        let value = Binding<Double>(
            get: { cell[key] ?? center },
            set: { number in cell[key] = number; changed = key }
        )
        let label = "\(key) (\(key.count == 1 ? "Å" : "°"))"
        return LabeledContent {
            HStack {
                if editable {
                    Slider(value: Binding(
                        get: { min(high, max(low, value.wrappedValue)) },
                        set: { value.wrappedValue = $0 }
                    ), in: low...high, onEditingChanged: { editing in
                        if !editing && livePreview { submit("preview") }
                    }).accessibilityLabel(Text(label))
                }
                TextField(label, value: value, format: .number.precision(.fractionLength(0...8)))
                    .labelsHidden().monospacedDigit().frame(width: 118)
                    .onSubmit {
                        if value.wrappedValue.isFinite && value.wrappedValue > 0 { sliderCenters[key] = value.wrappedValue }
                        if livePreview { submit("preview") }
                    }
            }
        } label: { Text(label) }
        .disabled(!editable)
    }

    private var siteTable: some View {
        VStack(alignment: .leading, spacing: 10) {
            ScrollView([.vertical, .horizontal]) {
                Grid(alignment: .leading, horizontalSpacing: 8, verticalSpacing: 8) {
                    GridRow {
                        ForEach(["Label", "Species", "x", "y", "z", "Occupancy", "U/B iso"], id: \.self) {
                            Text(LocalizedStringKey($0)).font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                        }
                    }
                    ForEach($sites) { $site in
                        GridRow {
                            TextField("Label", text: $site.label, prompt: Text("A1")).labelsHidden().frame(width: 90)
                            TextField("Species", text: $site.species, prompt: Text("Si")).labelsHidden().frame(width: 62)
                            siteField("x", value: $site.x)
                            siteField("y", value: $site.y)
                            siteField("z", value: $site.z)
                            occupancyField($site.occupancy)
                            siteField("U/B iso", value: $site.displacement)
                            Menu {
                                Button("Duplicate Site") {
                                    var duplicate = site
                                    duplicate.id = UUID()
                                    duplicate.label += "_copy"
                                    sites.append(duplicate)
                                }
                                Button("Remove Site", role: .destructive) { sites.removeAll { $0.id == site.id } }
                            } label: { Image(systemName: "ellipsis.circle") }
                            .accessibilityLabel("Atom Site Actions")
                            .menuStyle(.borderlessButton)
                            .menuIndicator(.hidden)
                        }
                    }
                }
                .padding(15)
            }
            Button("Add Site", systemImage: "plus") {
                sites.append(CifSiteDraft(label: "Site\(sites.count + 1)"))
            }
            .padding(.horizontal, 15).padding(.bottom, 13)
        }
    }

    private func occupancyField(_ value: Binding<String>) -> some View {
        HStack {
            siteField("Occupancy", value: value)
            Slider(value: Binding(
                get: { min(1, max(0, Double(value.wrappedValue) ?? 0)) },
                set: { value.wrappedValue = String($0) }
            ), in: 0...1, step: 0.001, onEditingChanged: { editing in
                if !editing && livePreview { submit("preview") }
            }).frame(width: 100).accessibilityLabel("Occupancy")
        }
    }

    private func siteField(_ label: LocalizedStringKey, value: Binding<String>) -> some View {
        TextField(label, text: value, prompt: Text("Enter value")).labelsHidden().monospacedDigit().frame(width: 66)
    }

    private func simulation(_ structure: CifStructure) -> some View {
        Form {
            Picker("Compare with (max = 100)", selection: $measurement) {
                Text("First visible 2θ measurement").tag("")
                ForEach(structure.measurements.keys.sorted(), id: \.self) { key in
                    Text(structure.measurements[key] ?? key).tag(key)
                }
            }
            Picker("Radiation", selection: $settings.radiation) {
                ForEach(structure.presets.keys.sorted(), id: \.self) { Text($0).tag($0) }
            }
            TextField("Wavelength (Å)", value: $settings.wavelength, format: .number, prompt: Text("1.5406"))
            TextField("Minimum 2θ (°)", value: $settings.minimum, format: .number, prompt: Text("10"))
            TextField("Maximum 2θ (°)", value: $settings.maximum, format: .number, prompt: Text("90"))
            Toggle("Gaussian broadened profile", isOn: $broadened)
            if broadened {
                TextField("FWHM (°)", value: $width, format: .number, prompt: Text("0.15"))
                TextField("Profile Step (°)", value: $settings.step, format: .number, prompt: Text("0.01"))
            }
            TextField("Relative Scale", value: $settings.scale, format: .number, prompt: Text("1"))
            TextField("Vertical Offset", value: $settings.offset, format: .number, prompt: Text("0"))
        }
        .formStyle(.grouped)
        .onChange(of: settings.wavelength) { _, value in
            if let preset = structure.presets[settings.radiation] ?? nil, abs(value - preset) > 1e-8 {
                settings.radiation = "Custom"
            }
        }
        .onChange(of: settings.radiation) { _, value in
            if let preset = structure.presets[value] ?? nil { settings.wavelength = preset }
        }
    }

    private func submit(_ action: String, values: [String: Any] = [:]) {
        let rows = sites.compactMap(\.request)
        guard rows.count == sites.count else {
            model.error = String(localized: "Enter valid coordinates, occupancy and displacement for all atom sites.")
            return
        }
        var request = values
        request["measurement"] = measurement
        request["spaceGroup"] = group
        request["cell"] = cell
        request["changed"] = changed
        request["sites"] = rows
        request["settings"] = ["radiation": settings.radiation, "wavelength": settings.wavelength,
                               "minimum": settings.minimum, "maximum": settings.maximum,
                               "width": broadened ? width as Any : NSNull(), "step": settings.step,
                               "scale": settings.scale, "offset": settings.offset] as [String: Any]
        if action == "preview" {
            model.run("cif_edit_preview", request) { success in
                if success, let data = model.workspace.cifPreview {
                    cell = data.cell
                    simulated = currentDraft
                    preview = NSImage(data: data.image)
                }
            }
        } else {
            model.run("cif_edit_\(action)", request, completion: action == "review" ? load : nil)
        }
    }

    private func load(_ success: Bool) {
        guard success, let structure = model.workspace.cifStructure else { return }
        cell = structure.cell
        sliderCenters = cell
        preview = nil
        group = structure.symmetry.name
        sites = structure.sites.map(CifSiteDraft.init)
    }
}

private struct CifPreviewDraft: Equatable {
    let measurement: String
    let cell: [String: Double]
    let group: String
    let sites: [CifSiteDraft]
    let settings: CifSimulationSettings
}

private struct CifSiteDraft: Identifiable, Equatable {
    var id = UUID()
    var label: String
    var species = ""
    var x = "0"
    var y = "0"
    var z = "0"
    var occupancy = "1"
    var displacement = ""

    init(label: String) {
        self.label = label
    }

    init(_ site: CifSite) {
        label = site.label
        species = site.species
        x = String(site.fract_x)
        y = String(site.fract_y)
        z = String(site.fract_z)
        occupancy = String(site.occupancy)
        displacement = site.displacement.map { String($0) } ?? ""
    }

    var request: [String: Any]? {
        let optionalDisplacement = displacement.trimmingCharacters(in: .whitespacesAndNewlines)
        let thermal = finite(optionalDisplacement)
        guard let fx = finite(x), let fy = finite(y), let fz = finite(z), let amount = finite(occupancy),
              optionalDisplacement.isEmpty || thermal != nil else { return nil }
        return ["label": label, "species": species, "fract_x": fx, "fract_y": fy, "fract_z": fz,
                "occupancy": amount, "displacement": thermal.map { $0 as Any } ?? NSNull()]
    }

    private func finite(_ value: String) -> Double? {
        guard let number = Double(value.trimmingCharacters(in: .whitespacesAndNewlines)), number.isFinite else { return nil }
        return number
    }
}
