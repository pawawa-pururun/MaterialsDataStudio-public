import CoreFoundation
import SwiftUI

// Preserve the rest of a loaded recipe, including symbol bindings and provenance.
// All edited recipes still go through the shared worker's allowlist and unit checks.
private typealias RecipeObject = [String: Any]

private func recipeLabel(_ key: String) -> String {
    let translated = NSLocalizedString("recipe." + key, value: "", comment: "")
    if translated != "recipe." + key && !translated.isEmpty { return translated }
    return key.replacingOccurrences(of: "_", with: " ").capitalized
}

private struct StepDraft: Identifiable {
    let id = UUID()
    let index: Int
    let step: RecipeObject
}

struct RecipeStepsEditor: View {
    let workbench: WorkbenchState
    @Binding var recipe: String
    @State private var draft: StepDraft?
    @State private var editingJSON = false
    @State private var problem = ""

    private var defaults: [String: RecipeObject] {
        guard let source = workbench.stepDefaults else { return [:] }
        return (try? JSONSerialization.jsonObject(with: Data(source.utf8)) as? [String: RecipeObject]) ?? [:]
    }

    private var document: RecipeObject? {
        if recipe.isEmpty {
            guard let data = workbench.datasets.first(where: { workbench.selected.contains($0.id) }),
                  let module = data.detail?.lowercased() else { return nil }
            return ["name": data.name, "module": module, "format": "mds-analysis-recipe", "version": 1, "steps": [RecipeObject]()]
        }
        guard recipe.utf8.count <= 2 * 1024 * 1024,
              let root = try? JSONSerialization.jsonObject(with: Data(recipe.utf8)) as? RecipeObject,
              root["format"] as? String == "mds-analysis-recipe",
              let steps = root["steps"] as? [RecipeObject],
              steps.allSatisfy({ $0["operation"] is String }) else { return nil }
        return root
    }

    private func write(_ steps: [RecipeObject]) {
        guard var value = document else { return }
        value["steps"] = steps
        do {
            let data = try JSONSerialization.data(withJSONObject: value, options: [.prettyPrinted, .sortedKeys])
            recipe = String(decoding: data, as: UTF8.self)
            problem = ""
        } catch { problem = error.localizedDescription }
    }

    var body: some View {
        let steps = document?["steps"] as? [RecipeObject] ?? []
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Picker("Edit Recipe", selection: $editingJSON) {
                    Text("Recipe Steps").tag(false)
                    Text("JSON").tag(true)
                }.pickerStyle(.segmented).labelsHidden().frame(maxWidth: 230)
                Spacer()
                if !editingJSON {
                    Menu("Add Operation…") {
                        ForEach(defaults.keys.sorted(), id: \.self) { key in
                            Button(recipeLabel(key)) {
                                draft = StepDraft(index: steps.count, step: ["operation": key, "parameters": defaults[key] ?? [:]])
                            }
                        }
                    }.fixedSize().disabled(defaults.isEmpty || document == nil || steps.count >= 100)
                }
            }
            if editingJSON {
                TextEditor(text: $recipe).font(.system(.body, design: .monospaced))
                    .accessibilityLabel("Analysis Recipe").border(Color(nsColor: .separatorColor))
            } else if document == nil || steps.isEmpty {
                Text(recipe.isEmpty || document != nil ? String(localized: "Select datasets, then capture steps or add an operation.") : String(localized: "Check the recipe JSON before editing steps."))
                    .foregroundStyle(.secondary).frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                List(steps.indices, id: \.self) { i in
                    stepRow(steps, i)
                }
                .listStyle(.inset)
            }
            if !problem.isEmpty { Text(problem).foregroundStyle(.red) }
        }
        .frame(minHeight: 108)
        .sheet(item: $draft) { item in
            RecipeParameters(step: item.step, keys: workbench.numericKeys ?? []) { updated in
                var next = steps
                if item.index == steps.count { next.append(updated) }
                else if steps.indices.contains(item.index) { next[item.index] = updated }
                write(next)
                draft = nil
            }
        }
    }

    private func stepRow(_ steps: [RecipeObject], _ i: Int) -> some View {
        let step = steps[i]
        let parameters = step["parameters"] as? RecipeObject ?? [:]
        let details = parameters.keys.sorted().map { recipeLabel($0) + " = " + String(describing: parameters[$0] ?? "") }
        return HStack(spacing: 9) {
            Text(String(i + 1)).foregroundStyle(.secondary).monospacedDigit()
            VStack(alignment: .leading) {
                Text(recipeLabel(step["operation"] as? String ?? "")).fontWeight(.medium)
                if !details.isEmpty {
                    Text(details.joined(separator: " · ")).lineLimit(2).font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            Button("Edit Parameters…") { draft = StepDraft(index: i, step: step) }
            Button("Move up", systemImage: "arrow.up") {
                var next = steps
                next.swapAt(i, i - 1)
                write(next)
            }.labelStyle(.iconOnly).disabled(i == 0)
            Button("Move down", systemImage: "arrow.down") {
                var next = steps
                next.swapAt(i, i + 1)
                write(next)
            }.labelStyle(.iconOnly).disabled(i + 1 >= steps.count)
            Menu {
                Button("Duplicate Step") {
                    var next = steps
                    next.insert(step, at: i + 1)
                    write(next)
                }.disabled(steps.count >= 100)
                Button("Remove Step", role: .destructive) {
                    var next = steps
                    next.remove(at: i)
                    write(next)
                }
            } label: { Image(systemName: "ellipsis.circle") }.fixedSize()
        }
        .buttonStyle(.borderless)
        .padding(.vertical, 5)
    }
}

private struct RecipeParameters: View {
    let step: RecipeObject
    let keys: [String]
    let save: (RecipeObject) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var fields: [String: String] = [:]
    @State private var error = ""
    private var parameters: RecipeObject { step["parameters"] as? RecipeObject ?? [:] }
    private var operation: String { step["operation"] as? String ?? "" }

    var body: some View {
        VStack {
            Text(recipeLabel(operation)).font(.headline)
            Form {
                if parameters.isEmpty { Text("This step has no parameters.") }
                ForEach(parameters.keys.sorted(), id: \.self) { key in
                    parameter(key)
                }
                if parameters["x"] != nil {
                    Text("Verify column names and physical units for each dataset.").font(.caption).foregroundStyle(.secondary)
                }
            }.formStyle(.grouped)
            if !error.isEmpty { Text(error).foregroundStyle(.red) }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Apply", action: submit).keyboardShortcut(.defaultAction)
            }
        }
        .frame(width: 480, height: 385)
        .padding(16)
    }

    private func choices(_ key: String) -> [String] {
        switch key {
        case "x", "y", "sigma":
            let offered = keys.filter { field in
                if !field.hasPrefix("__") { return true }
                if operation == "expression_fit" { return false }
                if key == "sigma" { return field.hasSuffix("_sigma") }
                if key == "x" { return field.hasSuffix("_temperature") }
                return !field.hasSuffix("_temperature") && !field.hasSuffix("_sigma")
            }
            return key == "sigma" ? [""] + offered : offered
        case "branch": return ["ZFC", "FC"]
        case "normalization": return ["none", "max_1", "max_100", "area"]
        case "vertical_source": return ["resistivity", "resistance"]
        default: return []
        }
    }

    private func initial(_ key: String) -> String {
        if let value = parameters[key] as? String { return value }
        if parameters[key] is NSNull && key == "sigma" { return "" }
        guard let raw = parameters[key], let data = try? JSONSerialization.data(withJSONObject: raw, options: [.fragmentsAllowed]) else { return "" }
        return String(decoding: data, as: UTF8.self)
    }

    @ViewBuilder private func parameter(_ key: String) -> some View {
        let title = recipeLabel(key)
        let value = Binding<String>(get: { fields[key] ?? initial(key) }, set: { fields[key] = $0 })
        let options = choices(key)
        if !options.isEmpty {
            Picker(title, selection: value) {
                if !options.contains(value.wrappedValue) {
                    Text(value.wrappedValue).tag(value.wrappedValue)
                }
                ForEach(options, id: \.self) { choice in
                    Text(choice.isEmpty ? String(localized: "None") : choice).tag(choice)
                }
            }
        } else if let number = parameters[key] as? NSNumber, CFGetTypeID(number) == CFBooleanGetTypeID() {
            Toggle(title, isOn: Binding(get: { value.wrappedValue == "true" },
                                        set: { value.wrappedValue = $0 ? "true" : "false" }))
        } else {
            TextField(title, text: value)
        }
    }

    private func submit() {
        var next = step
        var values = parameters
        for (key, text) in fields {
            if key == "sigma" && text.isEmpty { values[key] = NSNull() }
            else if parameters[key] is String || key == "sigma" { values[key] = text }
            else {
                guard let parsed = try? JSONSerialization.jsonObject(with: Data(text.utf8), options: [.fragmentsAllowed]),
                      !(parameters[key] is NSNumber) || parsed is NSNumber else {
                    error = String(localized: "Invalid parameter") + " · " + recipeLabel(key)
                    return
                }
                values[key] = parsed
            }
        }
        next["parameters"] = values
        save(next)
    }
}
