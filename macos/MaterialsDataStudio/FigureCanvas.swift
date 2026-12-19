import AppKit
import SwiftUI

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
                    let a = info.values(event.startLocation, size: size)
                    let b = info.values(event.location, size: size)
                    model.run("graph_zoom", ["graph": info.name, "bounds": [info.x: [a[0], b[0]], info.y: [a[1], b[1]]]])
                }
            }
    }

    var body: some View {
        ScrollView([.horizontal, .vertical]) {
            Image(nsImage: image).resizable().frame(width: size.width, height: size.height)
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
                .contentShape(Rectangle())
                .onContinuousHover { phase in
                    if case .active(let point) = phase, let info = model.workspace.geometry, box(info.rect).contains(point) {
                        let values = info.values(point, size: size)
                        reading = String(format: "x %.6g   y %.6g", values[0], values[1])
                    } else { reading = "" }
                }
                .gesture(drag)
                .accessibilityLabel("Scientific figure")
                .padding(.horizontal, 28).padding(.top, 24).padding(.bottom, 58)
                .frame(minWidth: space.width, minHeight: space.height)
        }
        .simultaneousGesture(MagnifyGesture().updating($magnification) { value, state, _ in
            state = value.magnification
        }.onEnded { zoom = max(0.25, min(6, zoom * $0.magnification)) })
        .overlay(alignment: .topLeading) {
            if !reading.isEmpty {
                Text(reading).font(.caption.monospacedDigit()).padding(4).background(.regularMaterial).allowsHitTesting(false)
            }
        }
    }
}

struct PanelEditor: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.dismiss) private var dismiss
    @State private var columns = 2
    @State private var names = ["", "", "", ""]
    @State private var format = "pdf"
    private var count: Int { columns == 2 ? 4 : 3 }
    private var candidates: [WorkspaceItem] {
        (model.workspace.items ?? []).filter { $0.canPanel == true }
    }

    var body: some View {
        VStack {
            if candidates.isEmpty {
                Text("Multi-panel export requires individual graphs.").foregroundStyle(.secondary)
            }
            Picker("Layout", selection: $columns) {
                Text("2 × 2").tag(2)
                Text("1 × 3").tag(3)
                Text("3 × 1").tag(1)
            }.pickerStyle(.segmented)
            LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: columns)) {
                ForEach(0..<count, id: \.self) { i in
                    Picker(["(a)", "(b)", "(c)", "(d)"][i], selection: $names[i]) {
                        Text("Select a Graph").tag("")
                        ForEach(candidates) { Text($0.name).tag($0.id) }
                    }
                }
            }
            Picker("Format", selection: $format) {
                Text("PDF").tag("pdf")
                Text("SVG").tag("svg")
            }
            HStack {
                if model.busy { TaskStatus(model: model) }
                Spacer()
                Button("Cancel") { dismiss() }.disabled(model.busy)
                Button("Export…") {
                    guard let path = model.destination(suffix: format) else { return }
                    let options: [String: Any] = ["panels": Array(names.prefix(count)), "columns": columns]
                    model.run("export", ["path": path, "options": options]) { if $0 { dismiss() } }
                }.disabled(candidates.isEmpty || names.prefix(count).contains("") || model.busy)
            }
        }.padding().frame(width: 580)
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
