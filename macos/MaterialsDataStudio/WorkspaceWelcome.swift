import AppKit
import SwiftUI

struct WorkspaceWelcome: View {
    @ObservedObject var model: WorkspaceModel
    @State private var selectedRecent: String?

    var body: some View {
        HStack(spacing: 40) {
            introduction
            VStack(alignment: .leading, spacing: 20) {
                workspaces
                Divider()
                recentDocuments
            }
            .padding(.vertical, 24)
            .frame(width: 336)
            .frame(maxHeight: .infinity, alignment: .topLeading)
        }
        .frame(maxWidth: 960, maxHeight: 464)
        .padding(28)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private var introduction: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Materials Data Studio")
                .font(.largeTitle.weight(.semibold))
                .accessibilityAddTraits(.isHeader)
            Text("Analyze measurements and prepare scientific figures.")
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Button("Try demo data") {
                if let url = Bundle.main.url(forResource: "xrd_observed", withExtension: "xy") {
                    _ = model.acceptDrop([url])
                }
            }.disabled(model.busy)
            Button("Import Measurements…") { model.importData() }.disabled(model.busy)
            DiffractionIllustration()
                .padding(.top, 16)
                .accessibilityHidden(true)
            Text("Illustrative diffraction pattern")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .padding(28)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Color(nsColor: .underPageBackgroundColor))
    }

    private var workspaces: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Start a Workspace").font(.title2.weight(.semibold))
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 0)
                if model.busy {
                    ProgressView().controlSize(.small).accessibilityLabel("Opening workspace")
                }
            }
            VStack(spacing: 0) {
                action(model.workspace.hasAnalysis ? "Resume Analysis" : "Materials Analysis", detail: model.workspace.hasAnalysis ? model.documentName("analysis") : String(localized: "Import measurements and run analyses."), symbol: "waveform.path") {
                    model.openWorkspace("analysis")
                }
                action(model.workspace.hasGraph ? "Resume Graph" : "Graph Editor", detail: model.workspace.hasGraph ? model.documentName("graph") : String(localized: "Edit plots and prepare figures for export."), symbol: "chart.xyaxis.line") {
                    model.openWorkspace("graph")
                }
            }
        }
    }

    private var recentDocuments: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Recent Documents").font(.headline).accessibilityAddTraits(.isHeader)
                Spacer(minLength: 8)
                Button("Open Document…") { model.openDocument() }
                    .controlSize(.small)
            }
            if model.workspace.recents.isEmpty {
                Text("Documents you open will appear here.")
                    .foregroundStyle(.secondary)
            } else {
                List(model.workspace.recents, id: \.self, selection: $selectedRecent) { path in
                    HStack {
                        if model.workspace.pinnedPaths?.contains(path) == true { Image(systemName: "pin.fill") }
                        recentDocument(URL(fileURLWithPath: path))
                    }
                        .tag(path)
                        .contextMenu {
                            let pinned = model.workspace.pinnedPaths?.contains(path) == true
                            Button(pinned ? "Unpin" : "Pin") { model.run("recent_pin", ["path": path, "pin": !pinned]) }
                            Button("Copy Path") {
                                NSPasteboard.general.clearContents()
                                NSPasteboard.general.setString(path, forType: .string)
                            }
                            Button("Reveal in Finder") { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)]) }
                            Button("Remove from Recents") { model.run("recent_remove", ["path": path]) }
                            Button("Remove missing files") { model.run("recent_remove", ["missing": true]) }
                        }
                }
                .listStyle(.plain)
                .scrollContentBackground(.hidden)
                .contextMenu(forSelectionType: String.self) { _ in } primaryAction: { paths in
                    if let path = paths.first { model.open(URL(fileURLWithPath: path)) }
                }
                .onKeyPress(.return) {
                    guard let path = selectedRecent else { return .ignored }
                    model.open(URL(fileURLWithPath: path))
                    return .handled
                }
            }
        }
        .disabled(model.busy)
    }

    private func recentDocument(_ url: URL) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(url.lastPathComponent).lineLimit(1).truncationMode(.middle)
            Text(url.deletingLastPathComponent().lastPathComponent)
                .font(.caption).foregroundStyle(.secondary).lineLimit(1)
        }
        .help(url.path)
    }

    private func action(
        _ title: LocalizedStringKey, detail: String, symbol: String, action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            HStack(spacing: 12) {
                Image(systemName: symbol)
                    .font(.title3)
                    .frame(width: 24)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.headline)
                    Text(detail).font(.callout).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
                Image(systemName: "chevron.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.secondary)
                    .accessibilityHidden(true)
            }
        }
        .buttonStyle(WorkspaceChoiceStyle())
        .disabled(model.busy)
    }
}

private struct WorkspaceChoiceStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.modifier(WorkspaceChoiceSurface(isPressed: configuration.isPressed))
    }
}

private struct WorkspaceChoiceSurface: ViewModifier {
    let isPressed: Bool
    @Environment(\.isEnabled) private var enabled
    @State private var hovering = false

    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: 6)
        let highlight = isPressed ? 0.12 : 0.07
        content
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(.primary.opacity(enabled && (hovering || isPressed) ? highlight : 0), in: shape)
            .contentShape(shape)
            .onHover { hovering = $0 }
            .opacity(enabled ? 1 : 0.55)
    }
}

private struct DiffractionIllustration: View {
    // Invented peaks for the welcome illustration. No dataset or analysis engine is used.
    private static let peaks: [(position: Double, height: Double, width: Double)] = [
        (0.11, 0.12, 0.012), (0.20, 0.35, 0.009), (0.31, 0.71, 0.008),
        (0.36, 0.20, 0.010), (0.47, 0.95, 0.009), (0.53, 0.26, 0.012),
        (0.62, 0.55, 0.011), (0.73, 0.32, 0.014), (0.82, 0.19, 0.010),
        (0.87, 0.10, 0.009), (0.92, 0.18, 0.012),
    ]
    private static let signal = (0...600).map { index in
        let fraction = Double(index) / 600
        return peaks.reduce(0.035 + 0.035 * exp(-6 * fraction)) { value, peak in
            let offset = (fraction - peak.position) / peak.width
            return value + peak.height * exp(-offset * offset / 2)
        }
    }

    var body: some View {
        Canvas { context, size in
            let plot = CGRect(x: 0.5, y: 2, width: max(1, size.width - 14), height: max(1, size.height - 35))
            var grid = Path()
            for row in 0..<4 {
                let y = plot.minY + plot.height * Double(row) / 4
                grid.move(to: CGPoint(x: plot.minX, y: y))
                grid.addLine(to: CGPoint(x: plot.maxX, y: y))
            }
            context.stroke(grid, with: .color(.secondary.opacity(0.22)), lineWidth: 0.5)

            var trace = Path()
            for (index, intensity) in Self.signal.enumerated() {
                let x = plot.minX + plot.width * Double(index) / Double(Self.signal.count - 1)
                let point = CGPoint(x: x, y: plot.maxY - plot.height * intensity / 1.1)
                if index == 0 { trace.move(to: point) } else { trace.addLine(to: point) }
            }
            var area = trace
            area.addLine(to: CGPoint(x: plot.maxX, y: plot.maxY))
            area.addLine(to: CGPoint(x: plot.minX, y: plot.maxY))
            area.closeSubpath()
            context.fill(area, with: .color(.accentColor.opacity(0.09)))
            context.stroke(trace, with: .color(.accentColor), style: StrokeStyle(lineWidth: 1.5, lineJoin: .round))

            drawAxis(in: context, plot: plot)
        }
    }

    private func drawAxis(in context: GraphicsContext, plot: CGRect) {
        var axis = Path()
        axis.move(to: CGPoint(x: plot.minX, y: plot.maxY))
        axis.addLine(to: CGPoint(x: plot.maxX, y: plot.maxY))
        for (index, angle) in [20, 30, 40, 50, 60, 70, 80].enumerated() {
            let x = plot.minX + plot.width * Double(index) / 6
            axis.move(to: CGPoint(x: x, y: plot.maxY))
            axis.addLine(to: CGPoint(x: x, y: plot.maxY + 4))
            context.draw(Text("\(angle)°").font(.caption2.monospacedDigit()).foregroundColor(.secondary),
                         at: CGPoint(x: x, y: plot.maxY + 8), anchor: index == 0 ? .topLeading : .top)
        }
        context.stroke(axis, with: .color(.secondary.opacity(0.7)), lineWidth: 0.75)
        context.draw(Text(verbatim: "2θ").font(.caption2).foregroundColor(.secondary),
                     at: CGPoint(x: plot.midX, y: plot.maxY + 23), anchor: .top)
    }
}

struct WorkspaceSwitches: View {
    @ObservedObject var model: WorkspaceModel
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        Button("Workspaces") { model.run("welcome") }
        Button {
            model.openWorkspace("analysis")
        } label: {
            if model.workspace.hasAnalysis { Text("Resume Analysis") + Text(" · " + model.documentName("analysis")) }
            else { Text("Materials Analysis") }
        }
        Button {
            model.openWorkspace("graph")
        } label: {
            if model.workspace.hasGraph { Text("Resume Graph") + Text(" · " + model.documentName("graph")) }
            else { Text("Graph Editor") }
        }
        Divider()
        Button("New Window") { openWindow(id: "workspace", value: UUID()) }
        ForEach(WorkspaceModel.instances.allObjects.filter { $0 !== model }, id: \.windowID) { entry in
            Button(entry.workspace.kind == "welcome" ? "Materials Data Studio" : entry.name) {
                entry.window?.makeKeyAndOrderFront(nil)
            }
        }
    }
}
