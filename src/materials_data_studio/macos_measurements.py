"""On-demand rows and measurement editing for the Swift inspector."""

from typing import Any

from materials_data_studio.core.array_edits import convert_value, edited_array
from materials_data_studio.core.measurement_branches import (
    MT_PROTOCOLS,
    apply_branches,
    automatic_branches,
    measurement_row_count,
    root_dataset,
    set_protocol,
)
from materials_data_studio.macos_analysis import CustomPlot


def measurement(window, request: dict[str, Any], theme: str) -> dict[str, Any]:
    view = window.active_analysis()
    dataset = view.dataset_list.current_dataset()
    if dataset is None or dataset.dataset_id != request["id"]:
        raise ValueError("The selected measurement changed.")
    root = root_dataset(window.state, dataset)
    operation = request.get("operation", "read")
    if operation in {"duplicate", "edit", "delete"} and isinstance(view, CustomPlot):
        descriptor = view._descriptor_by_key(dataset, request["column"])
        if descriptor is None:
            raise ValueError("Select an existing column.")
        if operation == "duplicate":
            view.apply_duplicate_column(dataset, descriptor)
        elif operation == "delete":
            view.apply_delete_column(dataset, descriptor)
        else:
            values = view._array(dataset, descriptor)
            edits = {}
            for index, value in request["changes"].items():
                row = int(index)
                if not 0 <= row < len(values):
                    raise ValueError("Row outside the selected column.")
                edits[row, 0] = convert_value(values, value)
            view.apply_edit_column(dataset, descriptor, edited_array(values, edits))
        view.refresh()
        window.checkpoint()
    elif operation == "apply" and root is not dataset:
        old = {item["id"]: item for item in root.metadata["branch_definitions"]}
        definitions = []
        for row in request["branches"]:
            key = row["id"]
            entry = {**old.get(key, {}), "id": key, "name": row["name"].strip(),
                     "start": int(row["start"]), "stop": int(row["stop"])}
            if view.kind == "heat_capacity":
                entry["average_pairs"] = bool(row["average"])
            elif view.kind != "generic":
                transport = view.kind == "resistivity"
                if row["mode"] not in (("rho_t", "rho_h") if transport else ("mt", "mh")):
                    raise ValueError("Invalid measurement mode.")
                entry["mode"] = row["mode"]
                if view.kind == "mpms":
                    if row.get("protocol") == "unknown":
                        prefix, separator, suffix = entry["name"].partition(" · ")
                        if prefix == entry.pop("branch", None) and separator:
                            entry["name"] = suffix
                        entry["protocol_source"] = "unknown"
                    else:
                        if row.get("protocol") and (row["protocol"] != entry.get("branch") or row.get("manual")):
                            entry["protocol_source"] = "manual"
                        set_protocol(entry, row.get("protocol"))
                if transport:
                    entry["bridge"] = int(row["bridge"])
            definitions.append(entry)
        if not definitions:
            raise ValueError("Keep at least one branch.")
        apply_branches(window.state, root, definitions)
        children = [d for d in window.state.datasets if d.metadata.get("measurement_parent") == root.dataset_id]
        view.dataset_list.select(next((d.dataset_id for d in children if d is dataset), children[0].dataset_id))
        view.refresh()
        window.checkpoint()
        return {}
    elif operation not in {"read", "automatic", "preview"}:
        raise ValueError("This measurement operation is unavailable.")

    source = request.get("source", "raw")
    columns = []
    arrays = []
    if source == "columns" and isinstance(view, CustomPlot):
        for item in view._descriptors(dataset):
            columns.append({"id": item["key"], "name": item["name"]})
            arrays.append(view._array(dataset, item))
    else:
        data = {"raw": dataset.raw_data, "processed": dataset.processed_data, "original": root.raw_data}[source]
        for key, values in data.items():
            if values.ndim == 1:
                columns.append({"id": key, "name": key})
                arrays.append(values)
    total = max(map(len, arrays), default=0)
    start = max(0, min(int(request.get("start", 0)), total - 1))
    rows = [[str(values[i]) if i < len(values) else "" for values in arrays]
            for i in range(start, min(start + 100, total))]
    result = dict(name=dataset.display_name, start=start, total=total, columns=columns, rows=rows,
                  custom=isinstance(view, CustomPlot), source=source, kind=view.kind or view.module.value)
    if root is not dataset and operation in {"automatic", "read"} and request.get("includeBranches"):
        branches = automatic_branches(root) if operation == "automatic" else root.metadata["branch_definitions"]
        bridges = [int(k) for k, v in root.metadata.get("bridges", {}).items() if v.get("available")]
        signals = [k for k, v in root.raw_data.items() if v.ndim == 1 and v.dtype.kind in "biuf"
                   and len(v) == measurement_row_count(root)]
        result.update(signals=signals, count=measurement_row_count(root), bridges=bridges, branches=[
            dict(id=b["id"], name=b["name"], start=int(b["start"]), stop=int(b["stop"]),
                 protocolSource=b.get("protocol_source", "inferred"), protocolName=b.get("branch") if b.get("branch") in MT_PROTOCOLS else None, average=b.get("average_pairs", True), mode=b.get("mode", ""), bridge=int(b.get("bridge", 1)))
            for b in branches])
    if operation == "preview":
        from materials_data_studio.macos_plot import InteractivePlot
        from materials_data_studio.plotting.branch_preview import branch_preview

        row = request["branch"]
        lo, hi = int(row["start"]), int(row["stop"])
        if not 0 <= lo <= hi < measurement_row_count(root):
            raise ValueError("Invalid original row interval.")
        spec = branch_preview(root, request["signal"], dict(start=lo, stop=hi, average_pairs=row["average"]))
        result["plot"] = InteractivePlot(spec, theme, selection=(lo, hi)).image()
    return result
