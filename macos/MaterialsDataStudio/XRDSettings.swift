import SwiftUI

struct XRDSettings: View {
    @ObservedObject var model: WorkspaceModel
    let options: [AnalysisOption]
    let dataset: WorkspaceItem?
    let count: Int
    @State private var filter = ""
    @State private var expanded: Set<String> = ["Plot", "Processing"]
    @State private var pending: String?

    private func category(_ id: String) -> String {
        if id.hasPrefix("arpls_") || id == "background_enabled" { return "Background" }
        if id.hasPrefix("wavelength") || ["difa", "difc", "tzero"].contains(id) { return "Radiation and calibration" }
        if ["normalization", "scale", "offset"].contains(id) { return "Processing" }
        if id.hasPrefix("phase_") { return "Phase markers" }
        if id.hasPrefix("orientation_") || ["particle_size", "isotropic_strain"].contains(id) { return "Crystal structure" }
        return "Plot"
    }

    private func matches(_ option: AnalysisOption, _ group: String) -> Bool {
        guard category(option.id) == group else { return false }
        return filter.isEmpty || [option.label, group, option.id].contains { word in
            NSLocalizedString(word, comment: "").localizedStandardContains(filter) || word.localizedStandardContains(filter)
        }
    }

    var body: some View {
        TextField("Filter settings", text: $filter).textFieldStyle(.roundedBorder)
        ForEach(["Plot", "Radiation and calibration", "Processing", "Background", "Crystal structure", "Phase markers"], id: \.self) { group in
            let fields = options.filter { matches($0, group) }
            let canEdit = group == "Crystal structure" && dataset?.canEditStructure == true
            if !fields.isEmpty || (canEdit && filter.isEmpty) {
                DisclosureGroup(LocalizedStringKey(group), isExpanded: Binding(get: {
                    !filter.isEmpty || expanded.contains(group)
                }, set: { open in
                    if open { expanded.insert(group) } else { expanded.remove(group) }
                })) {
                    VStack(alignment: .leading, spacing: 9) {
                        ForEach(fields) { field in
                            AnalysisOptionEditor(option: field) {
                                model.run("xrd_option", ["id": field.id, "value": $0])
                            }
                            .id("\(field.id)-\(dataset?.id ?? "")-\(field.number ?? 0)")
                            if count > 1 && ["normalization", "wavelength"].contains(field.id) {
                                Button(field.id == "normalization" ? "Apply Normalization to All" : "Apply Wavelength to All") {
                                    pending = field.id
                                }.controlSize(.small)
                            }
                        }
                        if let dataset {
                            if canEdit {
                                Button("Edit CIF Structure…") { model.run("cif_edit_open", ["id": dataset.id]) }
                            } else if group == "Background" && options.contains(where: { $0.id == "arpls_smoothness" }) {
                                Button("Estimate arPLS Background") { model.run("estimate_background", ["id": dataset.id]) }
                                if options.contains(where: { $0.id == "background_enabled" }) {
                                    Button("Clear Background") { model.run("clear_background", ["id": dataset.id]) }
                                }
                            }
                        }
                    }.padding(.top, 8)
                }
            }
        }
        .confirmationDialog("Apply to all XRD datasets?", isPresented: Binding(
            get: { pending != nil }, set: { if !$0 { pending = nil } }), presenting: pending
        ) { id in
            Button("Apply") { model.run("xrd_all", ["id": id]) }
        } message: { _ in
            Text("\(count) datasets · \(dataset?.name ?? "")")
        }
    }
}
