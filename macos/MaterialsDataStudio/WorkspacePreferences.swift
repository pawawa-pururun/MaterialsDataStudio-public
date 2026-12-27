import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct WorkspacePreferencesData: Decodable, Equatable {
    var theme: String
    var density: String
    var plotTheme: String
    var startup: String
    var igor: String
    var plot: PlotPreferences

    var request: [String: Any] {
        [
            "theme": theme, "density": density, "plotTheme": plotTheme,
            "startup": startup, "igor": igor, "plot": plot.request,
        ]
    }
}

struct PlotPreferences: Decodable, Equatable {
    var switches: [String: Bool]
    var fonts: [String: String] = [:]
    var numbers: [String: Double]
    var light: [String: String]
    var dark: [String: String]

    private struct Field: CodingKey {
        var stringValue: String
        var intValue: Int? { nil }
        init(stringValue: String) { self.stringValue = stringValue }
        init?(intValue: Int) { return nil }
    }

    init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: Field.self)
        light = try fields.decode([String: String].self, forKey: Field(stringValue: "light"))
        dark = try fields.decode([String: String].self, forKey: Field(stringValue: "dark"))
        switches = [:]
        numbers = [:]
        for field in fields.allKeys where field.stringValue != "light" && field.stringValue != "dark" {
            if field.stringValue.hasSuffix("_font") {
                fonts[field.stringValue] = try fields.decode(String.self, forKey: field)
            } else if field.stringValue.hasPrefix("show_") {
                switches[field.stringValue] = try fields.decode(Bool.self, forKey: field)
            } else {
                numbers[field.stringValue] = try fields.decode(Double.self, forKey: field)
            }
        }
    }

    var request: [String: Any] {
        var result: [String: Any] = ["light": light, "dark": dark]
        switches.forEach { result[$0.key] = $0.value }
        fonts.forEach { result[$0.key] = $0.value }
        numbers.forEach { result[$0.key] = $0.value }
        return result
    }
}

struct WorkspacePreferences: View {
    @ObservedObject var model: WorkspaceModel
    @State private var draft: WorkspacePreferencesData?
    @State private var original: WorkspacePreferencesData?
    @State private var message: String?
    @State private var confirmReset = false
    @State private var tab = 0

    var body: some View {
        Group {
            if let settings = Binding($draft) {
                editor(settings)
            } else if model.busy {
                ProgressView()
            } else {
                Button("Load Settings") { apply("preferences") }
                    .disabled(model.toolIsOpen || model.toolIsBusy)
            }
        }
        .frame(width: 600, height: 544)
        .onAppear {
            if draft == nil || draft == original { apply("preferences") }
            checkIfRequested()
        }
        .onChange(of: model.requestedUpdateCheck) { _, _ in checkIfRequested() }
        .onChange(of: model.busy) { _, _ in checkIfRequested() }
        .alert("Settings", isPresented: Binding(get: { message != nil }, set: { if !$0 { message = nil } })) {
            Button("OK", role: .cancel) { message = nil }
        } message: {
            Text(message ?? "")
        }
        .confirmationDialog("Restore default settings?", isPresented: $confirmReset) {
            Button("Restore Defaults", role: .destructive) { apply("preferences_reset") }
            Button("Cancel", role: .cancel) {}
        }
    }

    private func checkIfRequested() {
        guard model.requestedUpdateCheck, !model.busy, draft != nil else { return }
        model.requestedUpdateCheck = false
        tab = 0
        if model.workspace.update?.status != "ready" && model.workspace.update?.inProgress != true {
            model.run("update_check")
        }
    }

    private func editor(_ settings: Binding<WorkspacePreferencesData>) -> some View {
        VStack(spacing: 0) {
            TabView(selection: $tab) {
                general(settings)
                    .tag(0)
                    .tabItem { Label("General", systemImage: "gearshape") }
                plotElements(settings.plot)
                    .tag(1)
                    .tabItem { Label("Plot Elements", systemImage: "chart.xyaxis.line") }
                plotGeometry(settings.plot)
                    .tag(2)
                    .tabItem { Label("Text & Lines", systemImage: "textformat") }
                plotColors(settings.plot)
                    .tag(3)
                    .tabItem { Label("Colors", systemImage: "paintpalette") }
            }
            Divider()
            HStack {
                Button("Restore Defaults…") { confirmReset = true }
                Spacer()
                Button("Revert") { draft = original }.disabled(draft == original)
                Button("Apply") { apply("preferences_save") }
                    .disabled(draft == original)
                    .keyboardShortcut(.defaultAction)
                    .buttonStyle(.borderedProminent)
            }
            .padding(16)
        }
        .disabled(model.busy || model.toolIsOpen || model.toolIsBusy)
    }

    private func general(_ settings: Binding<WorkspacePreferencesData>) -> some View {
        Form {
            UpdateSection(model: model)
            Section("Appearance") {
                Picker("Appearance", selection: settings.theme) {
                    Text("Follow System").tag("system")
                    Text("Light").tag("light")
                    Text("Dark").tag("dark")
                }
                Picker("Interface Density", selection: settings.density) {
                    Text("Compact").tag("compact")
                    Text("Standard").tag("standard")
                    Text("Comfortable").tag("comfortable")
                }
                Picker("Analysis Preview Theme", selection: settings.plotTheme) {
                    Text("Follow Application").tag("application")
                    Text("Light").tag("light")
                    Text("Dark").tag("dark")
                }
            }
            Section("Documents") {
                Picker("On Startup", selection: settings.startup) {
                    Text("Show Welcome Screen").tag("welcome")
                    Text("Open Materials Analysis").tag("analysis")
                    Text("Open Graph Editor").tag("graph")
                    Text("Open Last Used Workspace").tag("last")
                    Text("Restore Previous Workspace").tag("restore")
                }
                LabeledContent("Igor Pro") {
                    HStack {
                        Text(settings.igor.wrappedValue.isEmpty
                             ? String(localized: "System Default") : settings.igor.wrappedValue)
                            .lineLimit(1).truncationMode(.middle)
                        Button("Choose…") { selectIgor(settings.igor) }
                        if !settings.igor.wrappedValue.isEmpty {
                            Button("Clear") { settings.igor.wrappedValue = "" }
                        }
                    }
                }
            }
        }
        .formStyle(.grouped)
    }

    private func plotElements(_ plot: Binding<PlotPreferences>) -> some View {
        Form {
            Section("Visible Elements") {
                toggle("Plot Title", "show_title", plot.switches)
                toggle("Axis Labels", "show_axis_labels", plot.switches)
                toggle("Tick Labels", "show_tick_labels", plot.switches)
                toggle("Legend", "show_legend", plot.switches)
                toggle("Grid", "show_grid", plot.switches)
            }
            Section("Frame") {
                toggle("Left", "show_left_axis", plot.switches)
                toggle("Bottom", "show_bottom_axis", plot.switches)
                toggle("Top", "show_top_axis", plot.switches)
                toggle("Right", "show_right_axis", plot.switches)
            }
            Section("Ticks") {
                toggle("Major Ticks", "show_major_ticks", plot.switches)
                toggle("Minor Ticks", "show_minor_ticks", plot.switches)
                number("X Major Interval", "x_major_tick_interval", plot.numbers)
                number("X Minor Interval", "x_minor_tick_interval", plot.numbers)
                number("Y Major Interval", "y_major_tick_interval", plot.numbers)
                number("Y Minor Interval", "y_minor_tick_interval", plot.numbers)
                Text("A zero interval uses automatic spacing.").font(.footnote).foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
    }

    private func plotGeometry(_ plot: Binding<PlotPreferences>) -> some View {
        Form {
            Section("Text Size (pt)") {
                ForEach(["axis_label_font", "tick_label_font"], id: \.self) { key in
                    Picker(key == "axis_label_font" ? "Axis font" : "Tick font", selection: Binding(
                        get: { plot.wrappedValue.fonts[key] ?? "Arial" },
                        set: { plot.wrappedValue.fonts[key] = $0 }
                    )) {
                        ForEach(Array(Set(NSFontManager.shared.availableFontFamilies + Array(plot.wrappedValue.fonts.values))).sorted(), id: \.self) { Text($0).tag($0) }
                    }
                }
                number("Plot Title", "title_font_size", plot.numbers)
                number("Axis Labels", "axis_label_font_size", plot.numbers)
                number("Tick Labels", "tick_label_font_size", plot.numbers)
                number("Legend", "legend_font_size", plot.numbers)
            }
            Section("Lines") {
                number("Frame Width", "frame_width", plot.numbers)
                number("Tick Width", "tick_width", plot.numbers)
                number("Major Tick Length", "tick_length", plot.numbers)
                number("Minor Tick Length", "minor_tick_length", plot.numbers)
                number("Grid Width", "grid_width", plot.numbers)
                number("Grid Opacity", "grid_opacity", plot.numbers)
            }
        }
        .formStyle(.grouped)
    }

    private func plotColors(_ plot: Binding<PlotPreferences>) -> some View {
        Form {
            Section("Light Colors") { colorFields(plot.light) }
            Section("Dark Colors") { colorFields(plot.dark) }
        }
        .formStyle(.grouped)
    }

    @ViewBuilder
    private func colorFields(_ colors: Binding<[String: String]>) -> some View {
        color("Plot Background", "background", colors)
        color("Plot Title", "title", colors)
        color("Axis Labels", "axis_label", colors)
        color("Tick Labels", "tick_label", colors)
        color("Frame", "frame", colors)
        color("Ticks", "tick", colors)
        color("Grid", "grid", colors)
        color("Legend Text", "legend_text", colors)
        color("Legend Background", "legend_background", colors)
        color("Legend Border", "legend_border", colors)
    }

    private func toggle(_ label: LocalizedStringKey, _ key: String, _ values: Binding<[String: Bool]>) -> some View {
        Toggle(label, isOn: Binding(get: { values.wrappedValue[key, default: false] },
                                    set: { values.wrappedValue[key] = $0 }))
    }

    private func number(_ label: LocalizedStringKey, _ key: String, _ values: Binding<[String: Double]>) -> some View {
        TextField(label, value: Binding(get: { values.wrappedValue[key, default: 0] },
                                        set: { values.wrappedValue[key] = $0 }),
                  format: .number.precision(.fractionLength(0...6)), prompt: Text("0"))
            .monospacedDigit()
    }

    private func color(_ label: LocalizedStringKey, _ key: String, _ values: Binding<[String: String]>) -> some View {
        ColorPicker(label, selection: Binding(
            get: {
                let hex = values.wrappedValue[key, default: "#000000"]
                let raw = Int(hex.dropFirst(), radix: 16) ?? 0
                let rgb = hex.count == 9 ? raw >> 8 : raw
                return Color(red: Double((rgb >> 16) & 255) / 255, green: Double((rgb >> 8) & 255) / 255,
                             blue: Double(rgb & 255) / 255, opacity: hex.count == 9 ? Double(raw & 255) / 255 : 1)
            },
            set: { color in
                guard let rgb = NSColor(color).usingColorSpace(.sRGB) else { return }
                let components = [rgb.redComponent, rgb.greenComponent, rgb.blueComponent].map {
                    Int((min(max($0, 0), 1) * 255).rounded())
                }
                values.wrappedValue[key] = String(format: "#%02X%02X%02X", components[0], components[1], components[2])
                if rgb.alphaComponent < 1 { values.wrappedValue[key]?.append(String(format: "%02X", Int((rgb.alphaComponent * 255).rounded()))) }
            }
        ), supportsOpacity: true)
    }

    private func selectIgor(_ binding: Binding<String>) {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.application]
        if panel.runModal() == .OK, let url = panel.url { binding.wrappedValue = url.path }
    }

    private func apply(_ command: String) {
        let values = draft.map { ["preferences": $0.request] } ?? [:]
        model.run(command, values) { success in
            if success, let preferences = model.workspace.preferences {
                draft = preferences
                original = preferences
                checkIfRequested()
            } else {
                message = model.error
                model.error = nil
            }
        }
    }
}
