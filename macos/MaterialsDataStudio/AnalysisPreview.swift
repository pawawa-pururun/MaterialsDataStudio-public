import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct PlotInfo: Decodable {
    let token: String
    // Fractional bottom-left frame followed by limits in linear or log10 space.
    let axes, home: [[Double]]
    let logs: [[Bool]]
    let grid: [Bool]
    let hover: Bool?
    let hasLegend, legend: Bool
}

struct AnalysisPreview: View {
    let model: WorkspaceModel
    let image: NSImage
    let info: PlotInfo?
    var setRange: ((Double, Double) -> Void)? = nil

    var body: some View {
        if let info {
            PlotPanel(model: model, original: image, info: info, setRange: setRange).id(info.token)
        } else {
            Image(nsImage: image).resizable().scaledToFit()
        }
    }
}

private struct PlotPanel: View {
    let model: WorkspaceModel
    let setRange: ((Double, Double) -> Void)?
    let original: NSImage
    let info: PlotInfo
    @State private var rendered: NSImage?
    @State private var renderedInfo: PlotInfo?
    @State private var ranges: [[Double]]
    @State private var grid: [Bool]
    @State private var legend = true
    @State private var cursor = false
    @State private var radiation = false
    @State private var focused = false
    @State private var reading = ""
    @State private var peak: String?
    @State private var revision = 0
    @State private var problem: String?
    @State private var fitVisibleY = false
    @State private var axisMode = 0
    @State private var selectingRange = false
    @State private var selectedTemperature: [Double]?
    private var exclusions: [[Double]]? {
        guard setRange != nil, info.token == model.workspace.plotInfo?.token else { return nil }
        return model.workspace.excludedTemperatures
    }
    @State private var rectangleMode = false
    @State private var showOptions = false
    @State private var editLimits = false
    @State private var limits = ["", "", "", ""]

    init(model: WorkspaceModel, original: NSImage, info: PlotInfo, setRange: ((Double, Double) -> Void)?) {
        self.setRange = setRange
        self.model = model
        self.original = original
        self.info = info
        _ranges = State(initialValue: info.axes.map { Array($0.suffix(4)) })
        _legend = State(initialValue: info.legend)
        _grid = State(initialValue: info.grid)
    }

    var body: some View {
        panel(expanded: false)
            .sheet(isPresented: $focused) {
                panel(expanded: true).padding().frame(minWidth: 760, minHeight: 540)
            }
            .task(id: revision) {
                guard revision > 0 else { return }
                do {
                    try await Task.sleep(for: .milliseconds(65))
                    let reply = try await model.redraw(token: info.token, ranges: ranges, grid: grid, legend: legend, fitY: fitVisibleY)
                    try Task.checkCancellation()
                    guard reply.plotInfo?.token == info.token, let data = reply.preview,
                          let image = NSImage(data: data) else { return }
                    if fitVisibleY, let axes = reply.plotInfo?.axes {
                        ranges = axes.map { Array($0.suffix(4)) }
                        fitVisibleY = false
                    }
                    rendered = image
                    renderedInfo = reply.plotInfo
                    problem = nil
                } catch {
                    if !Task.isCancelled { problem = error.localizedDescription }
                }
            }
    }

    private func reset() {
        ranges = info.home
        revision += 1
    }

    private func apply(_ index: Int, _ bounds: [Double]) {
        for i in [0, 2] {
            let home = info.home[index]
            let ratio = (bounds[i+1] - bounds[i]) / (home[i+1] - home[i])
            guard (1e-10...100).contains(ratio), bounds[i].isFinite, bounds[i+1].isFinite else { return }
            if info.logs[index][i/2] && max(abs(bounds[i]), abs(bounds[i+1])) > 300 { return }
        }
        ranges[index] = bounds
        // The pattern and its residual share the horizontal axis.
        for n in ranges.indices where n != index {
            ranges[n][0] = bounds[0]
            ranges[n][1] = bounds[1]
        }
        revision += 1
    }

    private func zoom(_ scale: Double) {
        for n in ranges.indices {
            let r = ranges[n]
            var b = r
            for i in [0, 2] where (i != 0 || n == 0) && axisMode != (i == 0 ? 2 : 1) {
                let mid = (r[i] + r[i+1]) / 2
                b[i] = mid + (r[i] - mid) * scale
                b[i+1] = mid + (r[i+1] - mid) * scale
            }
            apply(n, b)
        }
    }

    @ViewBuilder private var actions: some View {
        Button("View All", action: reset)
        Button("Fit Y to Visible X") { fitVisibleY = true; revision += 1 }
        Button("Axis limits…") {
            showOptions = false
            limits = ranges[0].enumerated().map { i, value in
                String(info.logs[0][i/2] ? pow(10.0, value) : value)
            }
            editLimits = true
        }
        Picker("Mouse axes", selection: $axisMode) {
            Text("Both axes").tag(0)
            Text("X axis").tag(1)
            Text("Y axis").tag(2)
        }
        Toggle("Rectangle zoom", isOn: $rectangleMode)
        if setRange != nil {
            Button("Set fit range") {
                selectingRange = true
                showOptions = false
            }
        }
        if let exclusions, !exclusions.isEmpty {
            Button("Clear temperature exclusions") {
                model.run("analysis_setting", ["id": "excluded_ranges", "value": ""])
                showOptions = false
            }
        }
        Toggle("X grid", isOn: $grid[0])
        Toggle("Y grid", isOn: $grid[1])
        Toggle("Legend", isOn: $legend).disabled(!info.hasLegend)
        Toggle("Plot Cursor", isOn: $cursor)
        if model.workspace.module == "xrd" && model.workspace.plotInfo?.token == info.token &&
            model.workspace.options?.first(where: { $0.id == "display_axis" })?.index == 0 {
            Toggle("Cu Kα2 and Kβ Guides", isOn: $radiation).disabled(!cursor)
        }
        Button("Export PNG…", action: save)
        if info.token == model.workspace.plotInfo?.token && !model.toolIsOpen {
            Button("Export PDF…") { exportVector("pdf") }
            Button("Export SVG…") { exportVector("svg") }
        }
    }

    private var limitEditor: some View {
        VStack {
            ForEach(0..<4, id: \.self) { i in
                TextField(["X min", "X max", "Y min", "Y max"][i], text: $limits[i], prompt: Text("0"))
            }
            Button("Apply") {
                var values = limits.compactMap { Double($0) }
                guard values.count == 4 else { return }
                for i in values.indices where info.logs[0][i/2] { values[i] = log10(values[i]) }
                let previous = revision
                apply(0, values)
                if revision != previous { editLimits = false }
            }.keyboardShortcut(.defaultAction)
        }.padding().frame(width: 240)
    }

    private func panel(expanded: Bool) -> some View {
        VStack(spacing: 4) {
            HStack {
                Button("View All", systemImage: "arrow.up.left.and.arrow.down.right", action: reset).help("View All")
                Button("Zoom Out", systemImage: "minus.magnifyingglass") { zoom(1.35) }.help("Zoom Out")
                Button("Zoom In", systemImage: "plus.magnifyingglass") { zoom(1 / 1.35) }.help("Zoom In")
                ViewThatFits(in: .horizontal) {
                    HStack {
                        Toggle(isOn: $legend) { Label("Legend", systemImage: "list.bullet.rectangle") }
                            .disabled(!info.hasLegend).help("Legend")
                        Toggle(isOn: $cursor) { Label("Plot Cursor", systemImage: "scope") }.help("Plot Cursor")
                        Menu {
                            Button("Export PNG…", action: save)
                            if info.token == model.workspace.plotInfo?.token && !model.toolIsOpen {
                                Button("Export PDF…") { exportVector("pdf") }
                                Button("Export SVG…") { exportVector("svg") }
                            }
                        } label: { Label("Export…", systemImage: "square.and.arrow.up") }
                    }.toggleStyle(.button).fixedSize()
                    Color.clear.frame(width: 0, height: 0)
                }
                Menu("Plot Options", systemImage: "slider.horizontal.3") { actions }
                    .fixedSize().help("Plot Options")
                    .popover(isPresented: $editLimits) { limitEditor }
                Button { focused = !expanded } label: {
                    Label(expanded ? "Done" : "Focus plot", systemImage: expanded ? "xmark" : "arrow.up.left.and.down.right.magnifyingglass")
                }.help(expanded ? "Done" : "Focus plot")
            }.labelStyle(.iconOnly).controlSize(.small)
            if selectingRange {
                Button("Drag across the fit interval or click here to cancel") { selectingRange = false }
            }
            if let bounds = selectedTemperature {
                VStack {
                    Text(String(format: "%.4f – %.4f K", bounds[0], bounds[1])).monospacedDigit()
                    ViewThatFits(in: .horizontal) {
                        HStack { intervalButtons(bounds) }.fixedSize()
                        VStack { intervalButtons(bounds) }
                    }
                }
            }
            if let problem { Text(problem).font(.caption).foregroundStyle(.red) }
            if cursor { Text(reading.isEmpty ? " " : reading).monospacedDigit().font(.caption) }
            Image(nsImage: rendered ?? original).resizable().scaledToFit()
                .overlay {
                    PlotInput(model: model, radiation: radiation, info: renderedInfo ?? info, ranges: ranges, mode: axisMode, rectangle: rectangleMode, selecting: selectingRange,
                              cursor: cursor, exclusions: exclusions ?? [], read: { reading = $0 }, showPeak: { peak = $0 }, change: { n, r in
                                  if selectingRange {
                                      selectingRange = false
                                      let lo = info.logs[n][0] ? pow(10, r[0]) : r[0]
                                      let hi = info.logs[n][0] ? pow(10, r[1]) : r[1]
                                      if exclusions != nil { selectedTemperature = [lo, hi] }
                                      else { setRange?(lo, hi) }
                                  } else { apply(n, r) }
                              }, menu: { showOptions = true })
                }
                .overlay(alignment: .topTrailing) {
                    if let peak {
                        Text(peak).font(.caption).monospacedDigit().padding(6)
                            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 5))
                            .padding(8).allowsHitTesting(false)
                    }
                }
                .popover(isPresented: $showOptions) { VStack(alignment: .leading) { actions }.padding() }
                .accessibilityLabel("Scientific figure")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .onChange(of: grid) { _, _ in if expanded == focused { revision += 1 } }
        .onChange(of: legend) { _, _ in if expanded == focused { revision += 1 } }
    }

    @ViewBuilder private func intervalButtons(_ bounds: [Double]) -> some View {
        Button("Set fit range") {
            setRange?(bounds[0], bounds[1])
            selectedTemperature = nil
        }
        Button("Exclude from Debye–Einstein fit") {
            model.run("analysis_range", ["token": info.token, "bounds": bounds, "exclude": true])
            selectedTemperature = nil
        }
        Button("Cancel") { selectedTemperature = nil }
    }

    private func exportVector(_ suffix: String) {
        if let path = model.destination(suffix: suffix) { model.run("export", ["path": path]) }
    }

    private func save() {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.png]
        panel.nameFieldStringValue = "Plot.png"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            guard let tiff = (rendered ?? original).tiffRepresentation,
                  let data = NSBitmapImageRep(data: tiff)?.representation(using: .png, properties: [:])
            else { throw CocoaError(.fileWriteUnknown) }
            try data.write(to: url, options: .atomic)
        } catch { problem = error.localizedDescription }
    }
}

private struct PlotInput: NSViewRepresentable {
    let model: WorkspaceModel
    let radiation: Bool
    let info: PlotInfo
    let ranges: [[Double]]
    let mode: Int
    let rectangle, selecting, cursor: Bool
    let exclusions: [[Double]]
    let read: (String) -> Void
    let showPeak: (String?) -> Void
    let change: (Int, [Double]) -> Void
    let menu: () -> Void

    func makeNSView(context: Context) -> InputView { InputView(frame: .zero) }
    func updateNSView(_ view: InputView, context: Context) {
        view.input = self
        view.needsDisplay = true
    }

    final class InputView: NSView {
        var input: PlotInput!
        private var drag: (axis: Int, point: CGPoint, initial: [Double], box: Bool)?
        private var selection: CGRect?
        private var marker: CGPoint?
        private var scaleTask: Task<Void, Never>?
        private var stickDelta = 0.0
        private var lookup: Task<Void, Never>?
        private var hits: [Double] = []
        private var guides: [Double] = []
        private var tracking: NSTrackingArea?

        override func updateTrackingAreas() {
            super.updateTrackingAreas()
            if let tracking { removeTrackingArea(tracking) }
            let area = NSTrackingArea(rect: .zero, options: [.inVisibleRect, .activeInKeyWindow, .mouseMoved,
                                                            .mouseEnteredAndExited], owner: self)
            addTrackingArea(area)
            tracking = area
        }

        private func frameForAxis(_ n: Int) -> CGRect {
            let a = input.info.axes[n]
            return CGRect(x: a[0] * bounds.width, y: a[1] * bounds.height,
                          width: a[2] * bounds.width, height: a[3] * bounds.height)
        }

        private func axis(_ p: CGPoint) -> Int? {
            input.info.axes.indices.first { frameForAxis($0).contains(p) }
        }

        private func location(_ event: NSEvent) -> CGPoint { convert(event.locationInWindow, from: nil) }

        override func mouseMoved(with event: NSEvent) {
            guard input.cursor || input.info.hover == true else { return }
            let p = location(event)
            guard let n = axis(p) else { mouseExited(with: event); return }
            marker = p
            needsDisplay = true
            let f = frameForAxis(n), r = input.ranges[n]
            let x = r[0] + (p.x - f.minX) / f.width * (r[1] - r[0])
            let y = r[2] + (p.y - f.minY) / f.height * (r[3] - r[2])
            let caption = String(format: "x %.6g   y %.6g", input.info.logs[n][0] ? pow(10, x) : x,
                                 input.info.logs[n][1] ? pow(10, y) : y)
            if input.cursor { input.read(caption) }
            input.showPeak(nil)
            lookup?.cancel()
            hits = []
            guides = []
            lookup = Task { [weak self] in
                try? await Task.sleep(for: .milliseconds(30))
                guard !Task.isCancelled, let self else { return }
                let token = input.info.token
                let result = try? await input.model.cursorReading(
                    token: token, axis: n, x: x, y: y, tolerance: (r[1] - r[0]) * 4 / f.width,
                    radiation: input.radiation)
                guard !Task.isCancelled, token == input.info.token, let result else { return }
                input.showPeak(result.hover)
                guard input.cursor else { return }
                hits = result.values
                guides = result.guides
                input.read(result.label ?? caption)
                needsDisplay = true
            }
        }

        override func mouseExited(with event: NSEvent) {
            lookup?.cancel()
            marker = nil
            needsDisplay = true
            input.read("")
            input.showPeak(nil)
        }

        override func draw(_ dirtyRect: NSRect) {
            if !input.exclusions.isEmpty, let r = input.ranges.first, r[1] > r[0] {
                let f = frameForAxis(0)
                let scale = f.width / (r[1] - r[0])
                NSColor.systemOrange.withAlphaComponent(0.17).setFill()
                for pair in input.exclusions where pair.count == 2 {
                    let left = max(pair[0], r[0]), right = min(pair[1], r[1])
                    if right > left {
                        CGRect(x: f.minX + (left - r[0]) * scale, y: f.minY,
                               width: (right - left) * scale, height: f.height).fill()
                    }
                }
            }
            if let selection {
                NSColor.controlAccentColor.withAlphaComponent(0.16).setFill()
                selection.fill()
                NSColor.controlAccentColor.setStroke()
                NSBezierPath(rect: selection).stroke()
            }
            if input.cursor, let p = marker, let n = axis(p) {
                let f = frameForAxis(n)
                NSColor.controlAccentColor.setStroke()
                NSBezierPath.strokeLine(from: CGPoint(x: p.x, y: f.minY), to: CGPoint(x: p.x, y: f.maxY))
                let r = input.ranges[n]
                for (i, guide) in guides.enumerated() where guide >= r[0] && guide <= r[1] {
                    let x = f.minX + (guide - r[0]) / (r[1] - r[0]) * f.width
                    (i == 0 ? NSColor.systemOrange : NSColor.systemPurple).setStroke()
                    NSBezierPath.strokeLine(from: CGPoint(x: x, y: f.minY), to: CGPoint(x: x, y: f.maxY))
                }
                NSColor.controlAccentColor.setFill()
                var previous = -CGFloat.infinity
                for value in hits {
                    let y = f.minY + (value - r[2]) / (r[3] - r[2]) * f.height
                    NSBezierPath(ovalIn: CGRect(x: p.x - 3, y: y - 3, width: 6, height: 6)).fill()
                    guard y - previous > 14 else { continue }
                    previous = y
                    let label = String(format: "%.7g", input.info.logs[n][1] ? pow(10, value) : value) as NSString
                    label.draw(at: CGPoint(x: min(p.x + 6, f.maxX - 74), y: y - 7), withAttributes: [
                        .foregroundColor: NSColor.labelColor, .backgroundColor: NSColor.windowBackgroundColor,
                        .font: NSFont.monospacedDigitSystemFont(ofSize: 11, weight: .regular)
                    ])
                }
            }
        }

        private func scale(_ event: NSEvent, factor: Double) {
            guard !input.selecting else { return }
            let p = location(event)
            guard let n = axis(p) else { return }
            let f = frameForAxis(n)
            var r = input.ranges[n]
            for (i, t) in [(0, (p.x - f.minX) / f.width), (2, (p.y - f.minY) / f.height)] {
                if input.mode == (i == 0 ? 2 : 1) { continue }
                let anchor = r[i] + t * (r[i+1] - r[i])
                r[i] = anchor + (r[i] - anchor) * factor
                r[i+1] = anchor + (r[i+1] - anchor) * factor
            }
            input.change(n, r)
        }

        override func scrollWheel(with event: NSEvent) {
            let delta = event.scrollingDeltaY
            if delta == 0 { return }
            if event.modifierFlags.contains(.control), let phase = input.model.workspace.phase,
               !phase.busy, !phase.candidates.isEmpty {
                stickDelta += event.hasPreciseScrollingDeltas ? delta : delta * 120
                scaleTask?.cancel()
                scaleTask = Task { [weak self] in
                    try? await Task.sleep(for: .milliseconds(75))
                    guard !Task.isCancelled, let self else { return }
                    let factor = exp(max(-600, min(600, stickDelta)) / 600)
                    stickDelta = 0
                    input.model.run("phase_scale", ["factor": factor])
                }
                return
            }
            let steps = event.hasPreciseScrollingDeltas ? delta / 60 : delta
            scale(event, factor: pow(1.02, -15 * max(-5, min(5, steps))))
        }

        override func magnify(with event: NSEvent) {
            scale(event, factor: 1 / max(0.1, 1 + event.magnification))
        }

        private func begin(_ event: NSEvent, box: Bool) {
            let p = location(event)
            if let n = axis(p) { drag = (n, p, input.ranges[n], box) }
        }

        override func mouseDown(with event: NSEvent) { begin(event, box: input.rectangle || input.selecting) }
        override func rightMouseDown(with event: NSEvent) { begin(event, box: true) }
        override func rightMouseDragged(with event: NSEvent) { mouseDragged(with: event) }
        override func mouseDragged(with event: NSEvent) {
            guard let d = drag else { return }
            let p = location(event)
            if d.box {
                selection = CGRect(x: min(p.x, d.point.x), y: min(p.y, d.point.y),
                                   width: abs(p.x - d.point.x), height: abs(p.y - d.point.y))
                    .intersection(frameForAxis(d.axis))
                if input.selecting, let box = selection {
                    let f = frameForAxis(d.axis)
                    selection = CGRect(x: box.minX, y: f.minY, width: box.width, height: f.height)
                }
                needsDisplay = true
            } else {
                let f = frameForAxis(d.axis)
                var r = d.initial
                let dx = input.mode == 2 ? 0 : (p.x - d.point.x) / f.width * (r[1] - r[0])
                let dy = input.mode == 1 ? 0 : (p.y - d.point.y) / f.height * (r[3] - r[2])
                r[0] -= dx
                r[1] -= dx
                r[2] -= dy
                r[3] -= dy
                input.change(d.axis, r)
            }
        }

        override func rightMouseUp(with event: NSEvent) {
            if selection == nil { input.menu() }
            mouseUp(with: event)
        }

        override func mouseUp(with event: NSEvent) {
            defer { selection = nil; drag = nil; needsDisplay = true }
            guard let d = drag, let box = selection, box.width > 3, box.height > 3 else { return }
            let f = frameForAxis(d.axis)
            var r = d.initial
            if input.selecting || input.mode != 2 {
                let dx = (r[1] - r[0]) / f.width
                r[1] = r[0] + (box.maxX - f.minX) * dx
                r[0] += (box.minX - f.minX) * dx
            }
            if input.mode != 1 {
                let dy = (r[3] - r[2]) / f.height
                r[3] = r[2] + (box.maxY - f.minY) * dy
                r[2] += (box.minY - f.minY) * dy
            }
            input.change(d.axis, r)
        }
    }
}
