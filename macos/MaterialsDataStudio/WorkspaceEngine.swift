import Foundation

struct WorkspaceItem: Decodable, Identifiable {
    let id: String
    let name: String
    var visible: Bool?
    var detail: String?
}

struct GraphAxis: Decodable, Identifiable, Hashable {
    let id: String
    let label: String
    let limits: [Double]?
}

struct AnalysisTabs: Decodable {
    let labels: [String]
    let index: Int
}

struct AnalysisOption: Decodable, Identifiable {
    let id: String
    let label: String
    let choices: [String]?
    let index: Int?
    let enabled: Bool?
    let number: Double?
    let minimum: Double?
    let maximum: Double?
}

struct TablePage: Decodable {
    let name: String
    let start: Int
    let total: Int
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

struct CifPreview: Decodable, Identifiable {
    let path: String
    let radiation: String
    let wavelength: Double
    let presets: [String: Double?]
    var id: String { path }
}

struct WorkspaceState: Decodable {
    var kind = "welcome"
    var recents: [String] = []
    var hasAnalysis = false
    var hasGraph = false
    var hasUnsaved = false
    var path: String?
    var title: String?
    var module: String?
    var preview: Data?
    var dirty: Bool?
    var canUndo: Bool?
    var canRedo: Bool?
    var items: [WorkspaceItem]?
    var series: [String]?
    var tabs: [String: AnalysisTabs]?
    var selected: String?
    var axes: [GraphAxis]?
    var commandOutput: [String]?
    var table: TablePage?
    var importPreview: ImportMapping?
    var cifPreview: CifPreview?
    var options: [AnalysisOption]?
    var waves: [WorkspaceItem]?
    var tables: [WorkspaceItem]?
}

private struct EngineResponse: Decodable {
    let workspace: WorkspaceState?
    let error: String?
}

struct WorkspaceError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

final class WorkspaceEngine: @unchecked Sendable {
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
                } catch {
                    continuation.resume(throwing: error)
                }
            }
        }
    }
}
