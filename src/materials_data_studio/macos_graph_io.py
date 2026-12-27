"""Graph import and export commands shared with the native Mac workspace."""

from dataclasses import replace
from pathlib import Path
from typing import Any

from materials_data_studio.tools.graph_document import EditableGraphDocument, GraphState
from materials_data_studio.tools.graph_export_core import (
    GraphicsSettings,
    data_columns,
    save_data,
    save_graphics,
)
from materials_data_studio.tools.graph_waves import (
    column_names,
    import_columns,
    parse_text_columns,
    put_waves,
    read_text,
    text_column_defaults,
)

DELIMITERS = ("Auto", "Comma", "Tab", "Whitespace", "Semicolon")


class GraphTextImport:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.text = read_text(path)
        self.delimiter = DELIMITERS[0]
        self.rows, self.start, self.widths = parse_text_columns(self.text, self.delimiter)
        self.header = bool(column_names(self.rows, self.start))

    def preview(self, options: dict[str, Any]) -> dict[str, Any]:
        delimiter = options.get("delimiter", self.delimiter)
        if delimiter not in DELIMITERS:
            raise ValueError("Choose a supported delimiter.")
        if delimiter != self.delimiter:
            self.rows, self.start, self.widths = parse_text_columns(self.text, delimiter)
            self.header = bool(column_names(self.rows, self.start))
            self.delimiter = delimiter
        else:
            start = options.get("start", self.start + 1)
            if type(start) is not int or not 1 <= start <= max(len(self.rows), 1):
                raise ValueError("Choose a valid first data row.")
            self.start = start - 1
            self.header = bool(options.get("header", self.header))
        width, columns = text_column_defaults(self.rows, self.widths, self.start, self.header)
        first = max(0, self.start - 3)
        return {
            "name": self.path.name, "delimiter": self.delimiter, "start": self.start + 1,
            "header": self.header, "maximum": max(1, len(self.rows)), "first": first + 1,
            "rows": [row[:min(width, 32)] for row in self.rows[first:first + 100]],
            "columns": [{"id": index, "name": name, "kind": fmt} for index, (name, fmt) in enumerate(columns)],
        }

    def apply(self, document: EditableGraphDocument, options: dict[str, Any]) -> GraphState:
        names, kinds = options.get("names"), options.get("kinds")
        _, columns = text_column_defaults(self.rows, self.widths, self.start, self.header)
        if (not isinstance(names, list) or not isinstance(kinds, list) or len(names) != len(columns)
                or len(kinds) != len(columns) or any(not isinstance(name, str) for name in names)
                or any(kind not in ("Number", "Text", "Skip") for kind in kinds)):
            raise ValueError("Provide a wave name and format for every imported column.")
        waves = import_columns(self.rows, self.start, names, kinds)
        folder = document.current.environment.get("current_folder", "root")
        waves = [replace(wave, igor_path=f"{folder}:{wave.name}") if wave.igor_path == f"root:{wave.name}"
                 else wave for wave in waves]
        return put_waves(document, waves, overwrite=options.get("overwrite") is True)


def export_graph(path: Path, document: EditableGraphDocument, name: str, options: dict[str, Any]) -> None:
    suffix = path.suffix.lower().removeprefix(".")
    if suffix == "h5xp":
        from materials_data_studio.tools.graph_h5xp import save_h5xp

        save_h5xp(path, document)
    elif suffix in {"csv", "tsv", "itx"}:
        choices = options.get("series")
        if not isinstance(choices, list) or any(not isinstance(choice, str) for choice in choices):
            raise ValueError("Select traces or images to export.")
        columns = data_columns(document, name, choices, displayed=options.get("displayed", True) is True)
        if suffix == "itx":
            import re

            used: set[str] = set()
            with path.open("w", encoding="ascii", newline="\n") as stream:
                stream.write("IGOR\n")
                for i, (title, values) in enumerate(columns, 1):
                    base = re.sub("[^A-Za-z0-9_]", "_", title).strip("_") or f"Wave{i}"
                    if not base[0].isalpha():
                        base = "W_" + base
                    label = base[:31]
                    count = 1
                    while label.lower() in used:
                        count += 1
                        suffix_number = f"_{count}"
                        label = base[:31-len(suffix_number)] + suffix_number
                    used.add(label.lower())
                    stream.write(f"WAVES/D {label}\nBEGIN\n")
                    for value in values:
                        stream.write(f"{float(value):.17g}\n")
                    stream.write("END\n")
            return
        save_data(path, columns, "," if suffix == "csv" else "\t")
    else:
        size = (float(options["width"]) / 2.54, float(options["height"]) / 2.54) if options.get("customSize") else None
        settings = GraphicsSettings(format=suffix, size_inches=size, dpi=float(options.get("dpi", 300)),
                                    color=options.get("color", True) is True,
                                    transparent=options.get("transparent", False) is True,
                                    rasterize_meshes=options.get("rasterizeMeshes", False) is True)
        save_graphics(path, document, name, settings)


def panel_pdf(path: Path, document: EditableGraphDocument, options: dict[str, Any]) -> None:
    from tempfile import TemporaryDirectory

    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure

    from materials_data_studio.macos_figure_actions import panel_grid
    from materials_data_studio.tools.graph_render import IgorMatplotlibRenderer

    names, columns, rows = options["panels"], options["columns"], options["rowsPerPage"]
    if not names or not 1 <= rows <= 22 or not 1 <= columns <= len(names):
        raise ValueError("Invalid page grid.")
    count = columns * rows
    renderer = IgorMatplotlibRenderer()
    offset = 0
    with TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / "pages.pdf"
        with PdfPages(temp) as pdf:
            for start in range(0, len(names), count):
                batch = names[start:start + count]
                if not any(batch):
                    continue
                batch = batch + [""] * ((-len(batch)) % columns)
                doc, page = panel_grid(document, batch, columns, annotate=True, letter_offset=offset,
                                       sharing=options.get("sharing", "none"))
                offset += sum(bool(name) for name in batch)
                width, height = renderer.export_size(doc.graph(page))
                scale = min(1., 100 / max(width, height))
                fig = Figure(figsize=(width * scale, height * scale))
                renderer.render(fig, doc, page)
                pdf.savefig(fig)
                fig.clear()
            if not offset:
                raise ValueError("Choose at least one graph.")
        temp.replace(path)
