"""Workspace launch arguments and persistent launch preferences."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

STARTUP_SETTING = "workspaces/startup"
LAST_SETTING = "workspaces/last"
RESTORE_SETTING = "workspaces/previous"
WORKSPACES = ("analysis", "graph")
STARTUP_MODES = {
    "welcome": "Show Welcome Screen",
    "analysis": "Open Materials Analysis",
    "graph": "Open Graph Editor",
    "last": "Open Last Used Workspace",
    "restore": "Restore Previous Workspace",
}
ANALYSIS_SUFFIXES = frozenset({".mdss", ".mdsession"})
GRAPH_SUFFIXES = frozenset({".mdsg", ".pxp", ".h5xp"})
DOCUMENT_SUFFIXES = ANALYSIS_SUFFIXES | GRAPH_SUFFIXES
SHARED_SUFFIXES = frozenset({".csv", ".tsv", ".txt", ".dat", ".xy"})
ANALYSIS_IMPORTS = frozenset({".ras", ".rasx", ".xrdml", ".cif"})
GRAPH_IMPORTS = frozenset({".ipf", ".itx"})


@dataclass(frozen=True)
class StartupRequest:
    paths: tuple[Path, ...] = ()
    workspace: str | None = None
    new_instance: bool = False


def parse_startup(arguments: list[str]) -> StartupRequest:
    paths: list[Path] = []
    modes: set[str] = set()
    new_instance = False
    positional = False
    for argument in arguments:
        if not positional and argument == "--":
            positional = True
        elif not positional and argument in {"--analysis", "--graph", "--welcome"}:
            modes.add(argument[2:])
        elif not positional and argument == "--restore-workspaces":
            modes.add("restore")
        elif not positional and argument == "--new-instance":
            new_instance = True
        elif positional or not argument.startswith("-"):
            paths.append(Path(argument))
    return StartupRequest(tuple(paths), next(iter(modes)) if len(modes) == 1 else None, new_instance)


def workspace_for(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix in ANALYSIS_SUFFIXES | ANALYSIS_IMPORTS:
        return "analysis"
    if suffix in GRAPH_SUFFIXES | GRAPH_IMPORTS:
        return "graph"
    return None


def startup_mode() -> str:
    from materials_data_studio.core.settings import create_settings

    mode = str(create_settings().value(STARTUP_SETTING, "welcome"))
    return mode if mode in STARTUP_MODES else "welcome"
