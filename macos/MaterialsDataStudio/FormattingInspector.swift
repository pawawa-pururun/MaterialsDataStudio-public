import AppKit
import SwiftUI

struct FormattingTarget: Decodable, Identifiable {
    struct Field: Decodable, Identifiable {
        let id, label, kind, value, section: String
        let choices: [String]?
    }
    let id, kind, name: String
    let fields: [Field]

    var sections: [String] {
        fields.reduce(into: [String]()) { result, field in
            if !result.contains(field.section) { result.append(field.section) }
        }
    }
}

struct FormattingInspector: View {
    @ObservedObject var model: WorkspaceModel
    let targets: [FormattingTarget]
    @State private var changes: [String: String] = [:]
    @State private var drafts: [String: ([String: String], Set<String>)] = [:]
    @State private var axes = Set<String>()
    @State private var search = ""

    private var target: FormattingTarget? {
        targets.first { $0.id == model.formatTarget } ?? targets.first
    }

    var body: some View {
        if let target {
            VStack(alignment: .leading, spacing: 8) {
                Text("Detailed Formatting").font(.headline)
                Picker("Format", selection: Binding(get: { target.id }, set: { model.formatTarget = $0 })) {
                    ForEach(targets) { item in
                        HStack {
                            Text(LocalizedStringKey(item.kind.capitalized))
                            Text(item.name + (drafts[item.id] == nil ? "" : " •")).lineLimit(1)
                        }.tag(item.id)
                    }
                }.labelsHidden()
                if target.kind == "axis" {
                    DisclosureGroup("Also apply to axes") {
                        ForEach(targets.filter { $0.kind == "axis" && $0.id != target.id }) { other in
                            Toggle(other.name, isOn: Binding(get: { axes.contains(other.name) }, set: { enabled in
                                if enabled { axes.insert(other.name) } else { axes.remove(other.name) }
                            }))
                        }
                    }
                }
                TextField("Filter settings", text: $search, prompt: Text("Search"))
                HStack {
                    Button("Revert") { changes.removeAll() }
                    Spacer()
                    Button("Apply") {
                        model.run("graph_format", ["target": target.id, "changes": changes, "axes": Array(axes)]) { ok in
                            if ok { changes.removeAll() }
                        }
                    }.buttonStyle(.borderedProminent)
                }.disabled(changes.isEmpty || model.busy)
                ForEach(target.sections, id: \.self) { section in
                    let fields = target.fields.filter { field in
                        field.section == section && (search.isEmpty || field.label.localizedCaseInsensitiveContains(search)
                            || NSLocalizedString(field.label, comment: "").localizedCaseInsensitiveContains(search))
                    }
                    if !fields.isEmpty {
                        DisclosureGroup(LocalizedStringKey(section)) {
                            VStack(alignment: .leading, spacing: 10) {
                                ForEach(fields) { field in
                                    FormattingControl(field: field, value: Binding(
                                        get: { changes[field.id] ?? field.value },
                                        set: { changes[field.id] = $0 == field.value ? nil : $0 }
                                    ))
                                }
                            }.padding(.vertical, 6)
                        }
                    }
                }
                Divider()
            }
            .onChange(of: target.id) { old, new in
                drafts[old] = changes.isEmpty ? nil : (changes, axes)
                let draft = drafts.removeValue(forKey: new)
                changes = draft?.0 ?? [:]
                axes = draft?.1 ?? []
            }
        }
    }
}

private struct FormattingControl: View {
    let field: FormattingTarget.Field
    @Binding var value: String
    private var title: LocalizedStringKey { LocalizedStringKey(field.label) }

    var body: some View {
        if let choices = field.choices {
            VStack(alignment: .leading, spacing: 3) {
                Text(title).foregroundStyle(.secondary)
                Picker(title, selection: $value) {
                    if value == "-1" { Text("Custom").tag("-1") }
                    ForEach(choices.indices, id: \.self) { i in
                        Text(LocalizedStringKey(choices[i])).tag(String(i))
                    }
                }.labelsHidden()
            }
        } else if field.kind == "bool" {
            Toggle(title, isOn: Binding(get: { value == "True" }, set: { value = $0 ? "True" : "False" }))
        } else {
            VStack(alignment: .leading, spacing: 3) {
                Text(title).foregroundStyle(.secondary)
                HStack {
                    TextField(title, text: $value, prompt: Text("Enter value"), axis: .vertical).lineLimit(1...5).labelsHidden()
                    if field.kind == "color" {
                        ColorPicker(title, selection: color, supportsOpacity: true).labelsHidden()
                        if field.id == "marker_fill" { Button("No fill") { value = "none" } }
                    }
                }
            }
        }
    }

    private var color: Binding<Color> {
        Binding(get: {
            let hex = value.dropFirst()
            guard value.hasPrefix("#"), let rgb = UInt64(hex.prefix(6), radix: 16) else { return Color.primary }
            let alpha = hex.count == 8 ? UInt64(hex.suffix(2), radix: 16) ?? 255 : 255
            return Color(red: Double(rgb >> 16) / 255, green: Double((rgb >> 8) & 255) / 255,
                         blue: Double(rgb & 255) / 255, opacity: Double(alpha) / 255)
        }, set: { selected in
            guard let rgb = NSColor(selected).usingColorSpace(.sRGB) else { return }
            let channels = [rgb.redComponent, rgb.greenComponent, rgb.blueComponent, rgb.alphaComponent]
            value = "#" + channels.map { String(format: "%02X", Int((min(1, max(0, $0)) * 255).rounded())) }.joined()
        })
    }
}
