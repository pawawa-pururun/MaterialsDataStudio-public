import AppKit
import CoreImage
import SwiftUI

extension Color {
    init?(hex: String) {
        let cleaned = hex.trimmingCharacters(in: CharacterSet.alphanumerics.inverted)
        guard cleaned.count == 6, let value = UInt64(cleaned, radix: 16) else { return nil }
        self.init(
            red: Double((value >> 16) & 0xff) / 255.0,
            green: Double((value >> 8) & 0xff) / 255.0,
            blue: Double(value & 0xff) / 255.0
        )
    }

    var hexString: String {
        guard let rgb = NSColor(self).usingColorSpace(.sRGB) else { return "#000000" }
        let r = Int(round(max(0, min(1, rgb.redComponent)) * 255))
        let g = Int(round(max(0, min(1, rgb.greenComponent)) * 255))
        let b = Int(round(max(0, min(1, rgb.blueComponent)) * 255))
        return String(format: "#%02x%02x%02x", r, g, b)
    }

    func cvdSimulated(_ mode: Int) -> Color {
        guard mode != 0, let rgb = NSColor(self).usingColorSpace(.sRGB) else { return self }
        let r = Double(rgb.redComponent), g = Double(rgb.greenComponent), b = Double(rgb.blueComponent)
        if mode == 3 {
            let l = max(0, min(1, 0.2126 * r + 0.7152 * g + 0.0722 * b))
            return Color(red: l, green: l, blue: l)
        }
        let nr, ng, nb: Double
        if mode == 1 {
            nr = 0.367 * r + 0.861 * g - 0.228 * b
            ng = 0.280 * r + 0.673 * g + 0.047 * b
            nb = -0.012 * r + 0.043 * g + 0.969 * b
        } else {
            nr = 0.152 * r + 1.053 * g - 0.205 * b
            ng = 0.115 * r + 0.786 * g + 0.099 * b
            nb = -0.004 * r - 0.048 * g + 1.052 * b
        }
        return Color(red: max(0, min(1, nr)), green: max(0, min(1, ng)), blue: max(0, min(1, nb)))
    }
}

struct PaletteSwatch: View {
    let colors: [String]
    var body: some View {
        HStack(spacing: 2) {
            ForEach(Array(colors.prefix(6).enumerated()), id: \.offset) { _, hex in
                RoundedRectangle(cornerRadius: 2)
                    .fill(Color(hex: hex) ?? .secondary)
                    .frame(width: 10, height: 10)
            }
        }
        .accessibilityHidden(true)
    }
}

private enum CVDSimulator {
    private static let context = CIContext(options: [.useSoftwareRenderer: false])

    static func transform(_ image: NSImage, mode: Int) -> NSImage {
        guard mode == 1 || mode == 2,
              let tiff = image.tiffRepresentation,
              let input = CIImage(data: tiff),
              let filter = CIFilter(name: "CIColorMatrix") else { return image }
        filter.setValue(input, forKey: kCIInputImageKey)
        if mode == 1 {
            // Deuteranopia approximation (Machado et al.)
            filter.setValue(CIVector(x: 0.367, y: 0.861, z: -0.228, w: 0), forKey: "inputRVector")
            filter.setValue(CIVector(x: 0.280, y: 0.673, z: 0.047, w: 0), forKey: "inputGVector")
            filter.setValue(CIVector(x: -0.012, y: 0.043, z: 0.969, w: 0), forKey: "inputBVector")
        } else {
            // Protanopia approximation (Machado et al.)
            filter.setValue(CIVector(x: 0.152, y: 1.053, z: -0.205, w: 0), forKey: "inputRVector")
            filter.setValue(CIVector(x: 0.115, y: 0.786, z: 0.099, w: 0), forKey: "inputGVector")
            filter.setValue(CIVector(x: -0.004, y: -0.048, z: 1.052, w: 0), forKey: "inputBVector")
        }
        guard let output = filter.outputImage,
              let cg = context.createCGImage(output, from: output.extent) else { return image }
        return NSImage(cgImage: cg, size: image.size)
    }
}

struct TaskStatus: View {
    @ObservedObject var model: WorkspaceModel
    var body: some View {
        HStack {
            ProgressView().controlSize(.small)
            Text(model.operation).lineLimit(1)
            if model.cancelFile != nil {
                Button("Stop") { model.stop() }.disabled(model.stopping)
            }
        }
        .padding(8).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 8))
    }
}

struct GraphGeometry: Decodable {
    struct Target: Decodable {
        let id: String
        var kind: String?
        let rect: [Double]
    }
    let name, x, y: String
    let rect, limits: [Double]
    let logX, logY: Bool
    let targets: [Target]

    func values(_ point: CGPoint, size: CGSize) -> [Double] {
        let u = (point.x / size.width - rect[0]) / rect[2]
        let v = (1 - point.y / size.height - rect[1]) / rect[3]
        func interpolate(_ start: Double, _ end: Double, _ fraction: Double, _ log: Bool) -> Double {
            let t = min(1, max(0, fraction))
            return log ? exp(Foundation.log(start) * (1 - t) + Foundation.log(end) * t) : start + t * (end - start)
        }
        return [interpolate(limits[0], limits[1], u, logX), interpolate(limits[2], limits[3], v, logY)]
    }
}

struct FigureCanvas: View {
    @ObservedObject var model: WorkspaceModel
    let image: NSImage
    let space: CGSize
    @Binding var zoom: Double
    let paper: Int
    var cvd: Int = 0
    var onSelectTarget: ((String, String) -> Void)? = nil
    @GestureState private var magnification: CGFloat = 1
    @State private var reading = ""
    @State private var selection: CGRect?

    private var size: CGSize {
        let factor = min(max(1, space.width - 56) / image.size.width, max(1, space.height - 82) / image.size.height)
        let value = factor * min(6, max(0.25, zoom * magnification))
        return CGSize(width: image.size.width * value, height: image.size.height * value)
    }

    private func box(_ rect: [Double]) -> CGRect {
        CGRect(x: rect[0] * size.width, y: (1 - rect[1] - rect[3]) * size.height,
               width: rect[2] * size.width, height: rect[3] * size.height)
    }

    private func target(_ p: CGPoint, _ info: GraphGeometry) -> GraphGeometry.Target? {
        info.targets.first { ($0.kind ?? "annotation") != "axis" && box($0.rect).insetBy(dx: -4, dy: -4).contains(p) }
    }

    private func clickableTarget(_ p: CGPoint, _ info: GraphGeometry) -> GraphGeometry.Target? {
        info.targets.first { box($0.rect).insetBy(dx: -4, dy: -4).contains(p) }
    }

    private var drag: some Gesture {
        DragGesture(minimumDistance: 4)
            .onChanged { event in
                guard let info = model.workspace.geometry else { return }
                if let hit = target(event.startLocation, info) {
                    selection = box(hit.rect).offsetBy(dx: event.translation.width, dy: event.translation.height)
                } else if box(info.rect).contains(event.startLocation) {
                    selection = CGRect(origin: event.startLocation, size: event.translation).standardized.intersection(box(info.rect))
                }
            }
            .onEnded { event in
                defer { selection = nil }
                guard let info = model.workspace.geometry, let area = selection else { return }
                if let hit = target(event.startLocation, info) {
                    model.run("move_annotation", ["graph": info.name, "target": hit.id,
                        "dx": event.translation.width / (size.width * info.rect[2]),
                        "dy": -event.translation.height / (size.height * info.rect[3])])
                } else if area.width > 6 && area.height > 6 && info.x != info.y {
                    let a = info.values(CGPoint(x: area.minX, y: area.minY), size: size)
                    let b = info.values(CGPoint(x: area.maxX, y: area.maxY), size: size)
                    model.run("graph_zoom", ["graph": info.name, "bounds": [info.x: [a[0], b[0]], info.y: [a[1], b[1]]]])
                }
            }
    }

    var body: some View {
        let rendered = cvd == 1 || cvd == 2 ? CVDSimulator.transform(image, mode: cvd) : image
        ScrollView([.horizontal, .vertical]) {
            Image(nsImage: rendered).resizable().frame(width: size.width, height: size.height)
                .saturation(cvd == 3 ? 0 : 1)
                .background {
                    if paper == 0 { Color.white }
                    if paper == 1 {
                        Canvas { context, bounds in
                            context.fill(Path(CGRect(origin: .zero, size: bounds)), with: .color(.white))
                            for y in stride(from: 0, to: Int(bounds.height), by: 12) {
                                for x in stride(from: (y / 12 % 2) * 12, to: Int(bounds.width), by: 24) {
                                    context.fill(Path(CGRect(x: x, y: y, width: 12, height: 12)), with: .color(.gray.opacity(0.25)))
                                }
                            }
                        }
                    }
                }
                .overlay(alignment: .topLeading) {
                    if let area = selection {
                        Rectangle().stroke(Color.accentColor, lineWidth: 1.5)
                            .frame(width: area.width, height: area.height).offset(x: area.minX, y: area.minY)
                    }
                }
                .shadow(color: paper == 2 ? .clear : .black.opacity(0.14), radius: 14, y: 4)
                .contentShape(Rectangle())
                .onContinuousHover { phase in
                    if case .active(let point) = phase, let info = model.workspace.geometry, box(info.rect).contains(point) {
                        let values = info.values(point, size: size)
                        reading = String(format: "x %.6g   y %.6g", values[0], values[1])
                    } else { reading = "" }
                }
                .onTapGesture { location in
                    guard let name = model.workspace.selected, let onSelectTarget, !model.busy,
                          size.width > 0, size.height > 0 else { return }
                    if let info = model.workspace.geometry, let hit = clickableTarget(location, info) {
                        onSelectTarget(hit.kind ?? "annotation", hit.id)
                    } else {
                        Task { @MainActor in
                            let hit = await model.pickGraph(name, u: location.x / size.width, v: 1 - location.y / size.height)
                            guard name == model.workspace.selected, image === model.preview else { return }
                            onSelectTarget(hit?.name ?? "plot", hit?.id ?? "")
                        }
                    }
                }
                .gesture(drag)
                .accessibilityLabel("Scientific figure")
                .help("Drag a rectangle to change the exported axes. Pinch to magnify the preview only.")
                .accessibilityHint("Drag a rectangle to change the exported axes. Pinch to magnify the preview only.")
                .padding(.horizontal, 28).padding(.top, 24).padding(.bottom, 58)
                .frame(minWidth: space.width, minHeight: space.height)
        }
        .simultaneousGesture(MagnifyGesture().updating($magnification) { value, state, _ in
            state = value.magnification
        }.onEnded { zoom = max(0.25, min(6, zoom * $0.magnification)) })
        .overlay(alignment: .topLeading) {
            if selection != nil {
                Text("Editing axes or annotation").font(.caption).padding(6).background(.regularMaterial).allowsHitTesting(false)
            } else if !reading.isEmpty {
                Text(reading)
                    .font(.caption.monospacedDigit())
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(.regularMaterial, in: Capsule())
                    .overlay(Capsule().strokeBorder(.primary.opacity(0.12), lineWidth: 0.5))
                    .padding(12)
                    .allowsHitTesting(false)
            }
        }
    }
}

struct PanelEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var columns = 2
    @State private var rowsPerPage = 0
    @State private var names = ["", "", "", ""]
    @State private var format = "pdf"
    @State private var title = "Figure"
    @State private var sharing = "none"
    @State private var editing: String?
    @State private var error: String?

    private var candidates: [WorkspaceItem] {
        (model.workspace.items ?? []).filter { $0.canPanel == true }
    }
    private var ready: Bool {
        names.contains { !$0.isEmpty } && !model.busy
    }

    private func preset(_ count: Int, columns: Int) {
        self.columns = columns
        let selected = names.filter { !$0.isEmpty }
        names = selected + Array(repeating: "", count: max(0, count - selected.count))
    }

    private func perform(_ command: String, _ values: [String: Any]) {
        error = nil
        model.run(command, values) { success in
            if success { dismiss() }
            else { error = model.error; model.error = nil }
        }
    }

    private var placement: some View {
        VStack(spacing: 10) {
            HStack {
                Text("Layout")
                Button("1 × 3") { preset(3, columns: 3) }
                Button("3 × 1") { preset(3, columns: 1) }
                Button("2 × 2") { preset(4, columns: 2) }
                Spacer()
                Stepper("Columns: \(columns)", value: $columns, in: 1...max(1, names.count))
                    .fixedSize()
            }
            Picker("Shared axes", selection: $sharing) {
                Text("Independent").tag("none")
                Text("X").tag("x")
                Text("Y").tag("y")
                Text("X and Y").tag("xy")
            }.pickerStyle(.segmented)
            ScrollView([.vertical, .horizontal]) {
                LazyVGrid(columns: Array(repeating: GridItem(.fixed(205)), count: columns), spacing: 12) {
                    ForEach(names.indices, id: \.self) { i in
                        slot(i)
                    }
                }.padding(10)
            }.background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 8))
            HStack {
                Button("Add panel", systemImage: "plus") { names.append("") }
                Spacer()
                Text("Empty cells are kept.").font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    private func slot(_ index: Int) -> some View {
        VStack {
            Picker("Graph", selection: Binding(get: { names.indices.contains(index) ? names[index] : "" }, set: {
                if names.indices.contains(index) { names[index] = $0 }
            })) {
                Text("Empty").tag("")
                ForEach(candidates) { Text(verbatim: $0.name).tag($0.id) }
            }.labelsHidden().frame(maxWidth: .infinity)
            HStack {
                Text("#\(index + 1)").monospacedDigit()
                Spacer()
                Button("Move earlier", systemImage: "arrow.left") { names.swapAt(index, index - 1) }.disabled(index == 0)
                Button("Move later", systemImage: "arrow.right") { names.swapAt(index, index + 1) }
                    .disabled(index + 1 >= names.count)
                Button("Remove panel", systemImage: "minus.circle") {
                    names.remove(at: index)
                    columns = min(columns, names.count)
                }.disabled(names.count == 1)
            }.labelStyle(.iconOnly)
        }.padding(10).background(.background, in: RoundedRectangle(cornerRadius: 8))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Arrange panels…").font(.title3.bold())
                Spacer()
                TextField("Layout name", text: $title).disabled(editing != nil).frame(width: 210)
            }
            if candidates.isEmpty {
                Text("Multi-panel export requires individual graphs.").foregroundStyle(.secondary)
            }
            placement
            if let error { Text(error).foregroundStyle(.red).textSelection(.enabled) }
            Divider()
            HStack {
                Picker("Format", selection: $format) {
                    Text("PDF").tag("pdf")
                    Text("SVG").tag("svg")
                }.labelsHidden().frame(width: 86)
                if format == "pdf" {
                    Stepper(rowsPerPage == 0 ? "Single page" : "\(rowsPerPage) rows/page",
                            value: $rowsPerPage, in: 0...22)
                }
                Button("Export…") {
                    guard let path = model.destination(suffix: format) else { return }
                    let options: [String: Any] = ["panels": names, "columns": columns, "sharing": sharing, "rowsPerPage": format == "pdf" ? rowsPerPage : 0]
                    perform("export", ["path": path, "options": options])
                }.disabled(!ready)
                Text("Export adds letters.").font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button(editing == nil ? LocalizedStringKey("Add layout") : LocalizedStringKey("Update layout")) {
                    perform("arrange_panels", ["title": title, "panels": names, "columns": columns,
                                               "sharing": sharing, "updating": editing ?? ""])
                }.disabled(!ready).keyboardShortcut(.defaultAction)
            }
        }
        .padding(20).frame(width: 730, height: 520).disabled(model.busy)
        .interactiveDismissDisabled(model.busy)
        .onAppear {
            if let grid = model.workspace.panelGrid, let current = model.workspace.selected {
                editing = current
                title = current
                names = grid.names
                columns = grid.columns
                sharing = grid.sharing
            } else if let current = model.workspace.selected, candidates.contains(where: { $0.id == current }) {
                names[0] = current
            }
        }
    }
}
struct WorkspaceAction: Identifiable {
    let id = UUID()
    let name: String
    let perform: () -> Void
    init(_ name: String, _ perform: @escaping () -> Void) {
        self.name = NSLocalizedString(name, comment: "")
        self.perform = perform
    }
}

struct WorkspaceActions: View {
    @ObservedObject var model: WorkspaceModel
    let commands: [WorkspaceAction]
    @State private var query = ""
    @State private var selection: UUID?
    @FocusState private var focus: Bool
    private var matches: [WorkspaceAction] {
        commands.filter { query.isEmpty || $0.name.localizedCaseInsensitiveContains(query) }
    }
    private func choose(_ action: WorkspaceAction?) {
        guard let action else { return }
        model.showingActions = false
        DispatchQueue.main.async { action.perform() }
    }
    var body: some View {
        VStack {
            TextField("Search commands", text: $query, prompt: Text("Command or template"))
                .focused($focus)
                .onSubmit { choose(matches.first { $0.id == selection } ?? matches.first) }
                .onMoveCommand { direction in
                    guard !matches.isEmpty, direction == .up || direction == .down else { return }
                    let current = matches.firstIndex { $0.id == selection } ?? 0
                    selection = matches[min(matches.count - 1, max(0, current + (direction == .down ? 1 : -1)))].id
                }
            List(matches, selection: $selection) { action in
                Button(action.name) { choose(action) }.buttonStyle(.plain)
            }
            Button("Cancel", role: .cancel) { model.showingActions = false }.keyboardShortcut(.cancelAction)
        }.padding().frame(width: 470, height: 400).onAppear { focus = true }
    }
}
