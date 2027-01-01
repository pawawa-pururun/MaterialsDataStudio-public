import Foundation

// Optional display metadata can be missing in older or partially populated
// documents. Keep identifiers, numeric measurements and safety flags strict.
@propertyWrapper
struct DisplayText: Decodable, Hashable {
    var wrappedValue: String
    init(wrappedValue: String) { self.wrappedValue = wrappedValue }
    init(from decoder: Decoder) throws {
        wrappedValue = try decoder.singleValueContainer().decode(String.self)
    }
}

extension KeyedDecodingContainer {
    func decode(_ type: DisplayText.Type, forKey key: Key) throws -> DisplayText {
        DisplayText(wrappedValue: try decodeIfPresent(String.self, forKey: key) ?? "")
    }
}

struct WorkspaceItem: Decodable, Identifiable {
    let id: String
    let name: String
    var heading: String?
    var fileKey: String?
    var suggestedRoles: [String]?
    var hints: [String]?
    var waveUnit: String?
    var sampleValues: [String]?
    var required: Bool?
    var visible: Bool?
    var detail: String?
    var canEditStructure: Bool?
    var canPanel: Bool?
    var tags: String?
    var parent: String?
    var colors: [String]?
}

struct PreflightIssue: Decodable, Identifiable, Hashable {
    let id: String
    let severity: String
    let message: String
    let fixable: Bool
}

struct FigureInputPreset: Decodable {
    struct Field: Decodable {
        let file: Int
        let heading, unit, rows, legend: String
        let fileKey: String?

        func match(in candidates: [WorkspaceItem]) -> String? {
            guard !heading.isEmpty else { return nil }
            if let key = fileKey, !key.isEmpty {
                let sameFile = candidates.filter { $0.fileKey == key }
                if !sameFile.isEmpty {
                    let exact = sameFile.filter { $0.heading == heading }
                    return exact.count == 1 ? exact[0].id : nil
                }
            }
            let matches = candidates.filter { wave in
                if file == -1 { return wave.id == heading }
                return wave.id.hasPrefix("@file:\(file):") && wave.heading == heading
            }
            return matches.count == 1 ? matches.first?.id : nil
        }
    }
    let fields: [String: Field]
    let chi0: String?
    let added, referenceCount: Int
    let palette: String
    let normalize, mapScans: Bool
}

struct FigureTemplate: Decodable, Identifiable {
    var preset: FigureInputPreset?
    var kind: String?
    let id: String
    var title: String?
    var mass: Bool?
    let inputs: [WorkspaceItem]
    var extra: [WorkspaceItem]?
}

struct PanelGrid: Decodable {
    let names: [String]
    let columns: Int
    let sharing: String
}

struct GraphAxis: Decodable, Identifiable, Hashable {
    var synchronized: Bool?
    var primary: String?
    let id: String
    @DisplayText var label: String
    let limits: [Double]?
}

struct GraphTrace: Decodable, Identifiable, Hashable {
    let id: String
    var graph: String?
    let mode: Int?
    let visible: Bool
    let color: String?
    let lineWidth: Double?
    let markerSize: Double?
    let axis: String
    let wave: String

    var selectionKey: String { "\(graph ?? "")::\(id)" }
}

struct GraphAnnotationItem: Decodable, Identifiable, Hashable {
    let id: String
    let graph: String
    let name: String
    let text: String
    let kind: String
}

struct AnalysisTabs: Decodable {
    let labels: [String]
    let index: Int
}

struct AnalysisExportOptions: Decodable {
    var width: Double
    var height: Double
    var dpi: Int
    var transparent: Bool
}

struct GraphTextColumn: Decodable, Identifiable {
    let id: Int
    var name: String
    var kind: String
}

struct GraphTextMapping: Decodable {
    let name: String
    let delimiter: String
    let start: Int
    let header: Bool
    let maximum: Int
    let first: Int
    let rows: [[String]]
    let columns: [GraphTextColumn]
}

struct AnalysisOption: Decodable, Identifiable {
    let id: String
    @DisplayText var label: String
    let choices: [String]?
    let index: Int?
    let enabled: Bool?
    let number: Double?
    let minimum: Double?
    let maximum: Double?
    let text: String?
}

struct AnalysisControlSection: Decodable, Identifiable {
    let id: String
    let options: [AnalysisOption]
    let buttons: [WorkspaceItem]
    let results: [String]
    let rows: [[String]]?
}

struct TablePage: Decodable {
    let name: String
    let start: Int
    let total: Int
    let firstColumn: Int?
    let stats: [String]?
    let columnCount: Int
    let columns: [String]
    let rows: [[String]]
}

struct ImportMapping: Decodable, Identifiable {
    let path: String
    let start: Int
    let columns: [String]
    let rows: [[String]]
    var id: String { path }
}

struct CifSite: Decodable {
    @DisplayText var label: String
    let species: String
    let fract_x: Double
    let fract_y: Double
    let fract_z: Double
    let occupancy: Double
    let displacement: Double?
}

struct CifSimulationSettings: Decodable, Equatable {
    var radiation: String
    var wavelength: Double
    var minimum: Double
    var maximum: Double
    var width: Double?
    var step: Double
    var scale: Double
    var offset: Double
}

struct CifSymmetry: Decodable {
    let name: String
    let number: Int
    let crystal_system: String
}

struct CifPreview: Decodable {
    let image: Data
    let cell: [String: Double]
}

struct CifStructure: Decodable {
    let measurements: [String: String]
    let name: String
    let cell: [String: Double]
    let sites: [CifSite]
    let warnings: [String]
    let symmetry: CifSymmetry
    let editable: [String]
    let settings: CifSimulationSettings
    let presets: [String: Double?]
}

struct WorkspaceField: Decodable, Identifiable, Equatable {
    let id: String
    @DisplayText var label: String
    let value: Double?
    let text: String?
}

struct WorkspaceChoice: Decodable {
    let items: [WorkspaceItem]
    let selected: String
}

struct PhasePeak: Decodable, Identifiable {
    let id: Int
    let position: Double
    let intensity: Double
    let width: Double?
    let included: Bool
}

struct PhaseCandidate: Decodable, Identifiable {
    let id: String
    let row: Int
    let name: String
    @DisplayText var source: String
    @DisplayText var spaceGroup: String
    let score: Double
    let matches: Int
    let included: Bool
}

struct PhaseDatabase: Decodable, Identifiable {
    let id: String
    let path: String?
    let snapshot: String?
    let count: Int?
    let license: String?
}

struct PhaseState: Decodable {
    let busy: Bool
    @DisplayText var status: String
    @DisplayText var details: String
    let canSearch: Bool
    let canAdopt: Bool
    let canRecalculate: Bool
    @DisplayText var selectedDataset: String
    let datasets: [WorkspaceItem]
    let choices: [String: WorkspaceChoice]
    let observation: [WorkspaceField]
    let detection: [WorkspaceField]
    let filters: [WorkspaceField]
    let search: [WorkspaceField]
    let peaks: [PhasePeak]
    let candidates: [PhaseCandidate]
    let library: [WorkspaceItem]
    let databases: [PhaseDatabase]
    @DisplayText var databaseNotices: String
    let codDownload: String
    let canViewCif: Bool
    let cifText: String?
    let sourceLink: String?
    let preview: Data?
    let plotInfo: PlotInfo?
    let previewUnchanged: Bool

    var fields: [WorkspaceField] { observation + detection + filters + search }
}

struct FitParameter: Decodable, Identifiable {
    let name: String
    @DisplayText var label: String
    let value: Double
    let lower: Double
    let upper: Double
    @DisplayText var unit: String
    let refine: Bool
    @DisplayText var status: String
    let standard_error: Double?
    var id: String { name }
}

struct FitReflectionGroup: Decodable, Identifiable {
    let id: Int
    let cells: [String]
}

struct FitState: Decodable {
    let sequenceFit: Bool
    let busy: Bool
    let canStop: Bool
    let hasResult: Bool
    let externalEngine: String?
    let engineOptions: EngineOptions?
    let phaseNames, phaseGroups, phaseCells, revisions: [String]
    let availablePhases: [String: String]
    let backgroundReady: Bool
    let phaseEnabled: Bool
    let canUndo: Bool
    let warnings: [String]
    @DisplayText var backgroundStatus: String
    @DisplayText var status: String
    let progress: Int
    @DisplayText var progressLabel: String
    @DisplayText var progressDetails: String
    let choices: [String: WorkspaceChoice]
    let background: [WorkspaceField]
    let settings: [WorkspaceField]
    let parameters: [FitParameter]
    let groups: [FitReflectionGroup]
    let preview: Data?
    let plotInfo: PlotInfo?
    let previewUnchanged: Bool

    var fields: [WorkspaceField] { background + settings }
}

struct UtilityRadius: Decodable, Identifiable {
    let id: Int
    let oxidation_state: Int
    @DisplayText var coordination: String
    @DisplayText var spin: String
    let ionic_radius_a: Double
    let crystal_radius_a: Double
}

struct UtilityConversion: Decodable, Identifiable {
    let id: String
    let name: String
    let destination: String?
    let points: Int?
    let error: String?
}

struct ElementCell: Decodable, Identifiable {
    let id, row, column: Int
    let symbol, block: String
    let values: [Double?]
}

struct UtilityResult: Decodable {
    let elements: [ElementCell]?
    let molarMass: Double?
    let radii: [UtilityRadius]?
    let conversions: [UtilityConversion]?
}

struct WorkbenchRow: Decodable, Identifiable {
    let id: Int
    let dataset: String
    @DisplayText var sample: String
    let method: String
    let parameter: String
    let value: String
    @DisplayText var standard_error: String
    @DisplayText var unit: String
    @DisplayText var status: String
    @DisplayText var conditions: String
    @DisplayText var input_sha256: String

    var cells: [String] { [dataset, sample, method, parameter, value, standard_error, unit, status, conditions, input_sha256] }
}

struct WorkbenchState: Decodable {
    let repeatable, phaseRows: Bool
    let templates: [String]
    let linked: String
    let requiresMass: Bool
    let chi0: String?
    let linkedBindings: [String: String]
    let slots, available: [WorkspaceItem]
    let stepDefaults: String?
    let numericKeys: [String]?
    let plotInfo: PlotInfo?
    let datasets: [WorkspaceItem]
    let selected: [String]
    let includeStale: Bool
    let rows: [WorkbenchRow]
    let parameters: [String]
    let samples: [WorkbenchSample]
    @DisplayText var history: String
    @DisplayText var recipe: String
    let messages: [String]
    let busy: Bool
    let preview: Data?
    let previewUnchanged: Bool
}

struct WorkbenchSample: Decodable {
    var id = ""
    var formula = ""
    var mass_mg = ""
    var width_mm = ""
    var thickness_mm = ""
    var contact_length_mm = ""
    var notes = ""
    var conditions = "{}"

    var values: [String: String] {
        ["id": id, "formula": formula, "mass_mg": mass_mg, "width_mm": width_mm,
         "thickness_mm": thickness_mm, "contact_length_mm": contact_length_mm, "notes": notes, "conditions": conditions]
    }
}

struct RecoveryEntry: Decodable, Identifiable {
    let id: String
    let kind: String
    let name: String
    @DisplayText var summary: String
    let bytes: Int64
    let modified: Double
}

struct PlotReading: Decodable {
    let hover: String?
    let values, guides: [Double]
    let label: String?
}

struct WorkspaceState: Decodable {
    var scripts, compatibilityNotes, sharingNames: [String]?
    var graphAnalysisOptions: GraphAnalysisOptions?
    var graphAnalysisPreview: GraphAnalysisPreview?
    var geometry: GraphGeometry?
    var fileColumns: [WorkspaceItem]?
    var templatePreview: Data?
    var graphTargets: [WorkspaceItem]?
    var pinnedPaths: [String]?
    var analysisPath, graphPath, transferAxes: String?
    var analysisDirty, graphDirty: Bool?
    var undoName, redoName: String?
    var cursor: PlotReading?
    var picked: WorkspaceItem?
    var kind = "welcome"
    var recents: [String] = []
    var hasAnalysis = false
    var hasGraph = false
    var hasUnsaved = false
    var path: String?
    var title: String?
    var module: String?
    var previewUnchanged = false
    var preview: Data?
    var plotInfo: PlotInfo?
    var phase: PhaseState?
    var fit: FitState?
    var sequence: RefinementState?
    var palettes: [String]?
    var utility: UtilityResult?
    var workbench: WorkbenchState?
    var recovery: [RecoveryEntry]?
    var preferences: WorkspacePreferencesData?
    var update: UpdateState?
    var appearance: String?
    var density: String?
    var dirty: Bool?
    var canUndo: Bool?
    var canRedo: Bool?
    var items: [WorkspaceItem]?
    var series: [String]?
    var tabs: [String: AnalysisTabs]?
    var selected: String?
    var axes: [GraphAxis]?
    var formatting: [FormattingTarget]?
    var commandOutput: [String]?
    var table: TablePage?
    var measurement: MeasurementPage?
    var importPreview: ImportMapping?
    var cifStructure: CifStructure?
    var cifPreview: CifPreview?
    var options: [AnalysisOption]?
    var analysisControls: [AnalysisControlSection]?
    var styleFields: [AnalysisOption]?
    var exportOptions: AnalysisExportOptions?
    var graphExportSeries: [WorkspaceItem]?
    var graphImport: GraphTextMapping?
    var analysisJobBusy: Bool?
    var analysisFeedback: String?
    var provisionalSamples: [String]?
    var excludedTemperatures: [[Double]]?
    var analysisSelected: String?
    var analysisView: String?
    var hasResidual: Bool?
    var canSetRange: Bool?
    var traces: [GraphTrace]?
    var graphFitModels: [String]?
    var graphFitSummary: String?
    var waves: [WorkspaceItem]?
    var graphTemplates: [FigureTemplate]?
    var figurePalettes: [WorkspaceItem]?
    var styleKits: [WorkspaceItem]?
    var workflowRecipes: [WorkspaceItem]?
    var hasCopiedStyle: Bool?
    var preflightIssues: [PreflightIssue]?
    var panelGrid: PanelGrid?
    var inLayout: Bool?
    var layoutPanels: [WorkspaceItem]?
    var annotations: [GraphAnnotationItem]?
    var standardTemplates: [FigureTemplate]?
    var tables: [WorkspaceItem]?
}

struct EngineResponse: Decodable {
    let workspace: WorkspaceState?
    let error: String?
}

struct WorkspaceError: LocalizedError {
    let message: String
    var errorDescription: String? {
        if message == "Use a one-based range such as 1:50." || message == "Cancelled" {
            return NSLocalizedString(message, comment: "")
        }
        return message
    }
}

final class WorkspaceEngine: @unchecked Sendable {
    deinit { try? input?.close() }

    private let queue = DispatchQueue(label: "org.kageyamalab.MaterialsDataStudio.Engine")
    private var process: Process?
    private var input: FileHandle?
    private var output: FileHandle?
    private var buffer = Data()

    static func executable() throws -> (URL, [String]) {
        if let python = ProcessInfo.processInfo.environment["MDS_SWIFTUI_PYTHON"] {
            return (URL(fileURLWithPath: python), ["-m", "materials_data_studio"])
        }
        guard let directory = Bundle.main.executableURL?.deletingLastPathComponent() else {
            throw WorkspaceError(message: "The Materials Data Studio application bundle is unavailable.")
        }
        return (directory.appendingPathComponent("MaterialsDataStudio"), [])
    }

    private func start() throws {
        let (executable, arguments) = try Self.executable()
        let child = Process()
        let writer = Pipe()
        let reader = Pipe()
        child.executableURL = executable
        child.arguments = arguments + ["--mds-macos-workspace"]
        child.standardInput = writer
        child.standardOutput = reader
        child.standardError = FileHandle.standardError
        try child.run()
        process = child
        input = writer.fileHandleForWriting
        output = reader.fileHandleForReading
    }

    private func receive() throws -> Data {
        guard let output else { throw WorkspaceError(message: "Analysis service output is unavailable.") }
        while true {
            if let delimiter = buffer.firstIndex(of: 10) {
                let result = Data(buffer[..<delimiter])
                buffer.removeSubrange(...delimiter)
                return result
            }
            // This pipe stays open between requests. A fixed-length read can
            // wait for bytes belonging to a request that has not been sent.
            let chunk = output.availableData
            guard !chunk.isEmpty else {
                throw WorkspaceError(message: "The analysis service closed unexpectedly.")
            }
            buffer.append(chunk)
        }
    }

    func send(_ command: String, values: [String: Any]) async throws -> WorkspaceState {
        var request = values
        request["command"] = command
        var data = try JSONSerialization.data(withJSONObject: request)
        data.append(10)
        let payload = data
        return try await withCheckedThrowingContinuation { continuation in
            queue.async {
                do {
                    if self.process == nil { try self.start() }
                    guard let input = self.input, self.process?.isRunning == true else {
                        throw WorkspaceError(message: "Restart Materials Data Studio to reopen the analysis service.")
                    }
                    try input.write(contentsOf: payload)
                    let reply = try JSONDecoder().decode(EngineResponse.self, from: self.receive())
                    guard let workspace = reply.workspace else {
                        throw WorkspaceError(message: reply.error ?? "The analysis service returned an invalid reply.")
                    }
                    continuation.resume(returning: workspace)
                } catch let error as DecodingError {
                    let keys: [CodingKey]
                    switch error {
                    case let .keyNotFound(key, context): keys = context.codingPath + [key]
                    case let .typeMismatch(_, context), let .valueNotFound(_, context), let .dataCorrupted(context):
                        keys = context.codingPath
                    @unknown default: keys = []
                    }
                    let path = keys.map { $0.stringValue }.joined(separator: ".")
                    let reason = String(localized: "The analysis service returned incomplete or incompatible data.")
                    continuation.resume(throwing: WorkspaceError(message: "\(reason) (\(command) · \(path))"))
                } catch {
                    continuation.resume(throwing: error)
                }
            }
        }
    }
}
