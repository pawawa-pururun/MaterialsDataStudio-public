"""Launch and capture native Mac workspaces with repository-owned synthetic data."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from importlib.util import find_spec
from pathlib import Path

from PIL import Image, ImageChops
from scripts.build_macos_workspace import ROOT, build_macos_workspace


def check_finder(bundle: Path, graph: Path, session: Path, work: Path) -> None:
    """Use Launch Services so the first document must survive cold startup."""
    directory = work / "finder"
    directory.mkdir(exist_ok=True)
    launch = ["open", "-n", "-a", str(bundle)]
    for key, value in {
        "MDS_SWIFTUI_TEST_FINDER": directory,
        "MDS_SWIFTUI_PYTHON": sys.executable,
        "MDS_SETTINGS_DIRECTORY": directory / "settings",
        "MDS_RECOVERY_DIRECTORY": directory / "recovery",
        "MPLCONFIGDIR": work / "matplotlib",
    }.items():
        launch.extend(["--env", f"{key}={value}"])
    pid = None
    for kind, document in (("graph", graph), ("analysis", session)):
        marker = directory / f"{kind}.opened"
        marker.unlink(missing_ok=True)
        subprocess.run([*launch, str(document)], check=True, timeout=30)
        deadline = time.monotonic() + 60
        while not marker.exists():
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Launch Services did not display {document.name}")
            time.sleep(0.25)
        process, opened = marker.read_text(encoding="utf-8").splitlines()
        if Path(opened).resolve() != document.resolve() or (pid is not None and process != pid):
            raise RuntimeError(f"Wrong document or process for {document.name}")
        pid = process
        launch = ["open", "-a", str(bundle)]


def check(work: Path) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        for module in ("PySide6", "shiboken6", "pyqtgraph"):
            if find_spec(module) is None:
                raise RuntimeError(f"Missing plot dependency in the SwiftUI job: {module}")
    work.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "MDS_SETTINGS_DIRECTORY": str(work / "settings"),
        "MDS_RECOVERY_DIRECTORY": str(work / "recovery"),
        "MPLCONFIGDIR": str(work / "matplotlib"),
        "MDS_SWIFTUI_PYTHON": sys.executable,
    }
    session = work / "Synthetic diffraction.mdss"
    graph = work / "Synthetic diffraction.mdsg"
    magnetization = work / "Synthetic magnetization.mdss"
    heat = work / "Synthetic heat capacity.mdss"
    waves = work / "Synthetic waves.csv"
    waves.write_text("Index,Signal\n" + "".join(f"{i},{i * i}\n" for i in range(12)), encoding="utf8")
    batches = {"analysis-batch": [], "graph-batch": []}
    for index in (1, 2):
        pattern = work / f"Pattern {index}.xy"
        pattern.write_text("".join(f"{15 + i / 10:.1f} {i * index}\n" for i in range(100)), encoding="ascii")
        wave = work / f"Wave {index}.itx"
        wave.write_text(f"IGOR\nWAVES/D Signal{index}\nBEGIN\n1\n2\nEND\n", encoding="ascii")
        batches["analysis-batch"].append(str(pattern))
        batches["graph-batch"].append(str(wave))
    actions = [
        {"command": "analysis"},
        {"command": "import", "path": str(ROOT / "docs" / "demo_data" / "xrd_observed.xy")},
        {"command": "save", "path": str(session)},
        {"command": "transfer"},
        {"command": "save", "path": str(graph)},
        {"command": "analysis"},
        {"command": "module", "value": "mpms"},
        {"command": "import", "path": str(ROOT / "docs" / "demo_data" / "mpms_mt_demo.dc.dat")},
        {"command": "save", "path": str(magnetization)},
        {"command": "analysis"},
        {"command": "module", "value": "ppms"},
        {"command": "import", "path": str(ROOT / "docs" / "demo_data" / "ppms_heat_capacity_demo.dat")},
        {"command": "save", "path": str(heat)},
    ]
    result = subprocess.run(
        [sys.executable, "-m", "materials_data_studio", "--mds-macos-workspace"],
        env=env, input="".join(json.dumps(action) + "\n" for action in actions),
        text=True, stdout=subprocess.PIPE, timeout=150, check=True,
    )
    replies = [json.loads(line) for line in result.stdout.splitlines()]
    if len(replies) != len(actions) or any("error" in reply for reply in replies):
        raise RuntimeError(f"Failed to build synthetic documents: {[r.get('error') for r in replies]}")
    executable = build_macos_workspace(work / "Materials Data Studio.app", debug=True)
    check_finder(executable.parents[2], graph, session, work)
    if directory := os.getenv("MDS_TEST_WORKSPACE_RESPONSES"):
        responses = Path(directory).resolve() / "responses.jsonl"
        subprocess.run([str(executable)], check=True, timeout=120, cwd=ROOT,
                       env={**env, "MDS_SWIFTUI_TEST_DECODE": str(responses)})
    for name, doc, dark, tool in (
        ("welcome-light", None, False, ""), ("welcome-dark", None, True, ""),
        ("welcome-ja-narrow", None, False, ""), ("welcome-empty", None, False, ""),
        ("analysis-light", session, False, ""), ("analysis-dark", session, True, ""),
        ("graph-light", graph, False, ""), ("graph-dark", graph, True, ""),
        ("analysis-batch", session, False, ""), ("graph-batch", graph, True, ""),
        ("graph-toolbar-hover", graph, False, ""),
        ("analysis-narrow", session, False, ""), ("graph-ja-narrow", graph, True, ""),
        ("graph-panels-hidden", graph, False, ""),
        ("phase-search", session, False, "phase_open"), ("peak-fitting", session, True, "peak_fit_open"),
        ("mpms-light", magnetization, False, ""), ("heat-capacity-dark", heat, True, ""),
        ("sequence-light", session, False, "sequence_open"), ("sequence-ja-dark-narrow", session, True, "sequence_open"),
        ("analysis-workbench", session, True, "workbench_open"),
        ("workbench-ja-light-narrow", session, False, "workbench_open"),
        ("recovery-center", session, False, "recovery_list"),
        ("settings", session, False, "preferences"),
        ("settings-ja-update", session, True, "preferences"),
        ("graph-import", graph, True, "graph_import_open"),
        ("graph-template-ja-light", graph, False, "template"),
        ("graph-gallery-ja-dark", graph, True, "gallery"),
        ("graph-layout", graph, False, "panels"),
        ("graph-analysis-ja-dark", graph, True, "analysis"),
        ("analysis-transfer-ja-light", session, False, "transfer"),
        ("analysis-recipe", session, False, "recipe"),
        ("phase-ja-dark-narrow", session, True, "phase_open"),
        ("phase-light-narrow", session, False, "phase_open"),
        ("graph-light-narrow", graph, False, ""),
    ):
        capture = work / f"{name}.png"
        capture.unlink(missing_ok=True)
        start = time.monotonic()
        scene = {
            "MDS_SWIFTUI_TEST_WELCOME": str(int(doc is None)),
            "MDS_SWIFTUI_TEST_NARROW": str(int(name.endswith("-narrow"))),
            "MDS_SWIFTUI_TEST_HIDE_PANELS": str(int(name.endswith("-hidden"))),
        }
        if name in batches:
            scene["MDS_SWIFTUI_TEST_IMPORTS"] = "\n".join(batches[name])
        if doc is not None:
            scene["MDS_SWIFTUI_TEST_DOCUMENT"] = str(doc)
        arguments = [str(executable)]
        if name.endswith("-narrow"):
            arguments += ["-AppleShowScrollBars", "Always"]
        if "-ja-" in name:
            arguments += ["-AppleLanguages", "(ja)"]
        if name == "settings-ja-update":
            scene["MDS_SWIFTUI_TEST_UPDATE"] = "1"
        if name == "welcome-empty":
            scene["MDS_SETTINGS_DIRECTORY"] = str(work / "empty-welcome-settings")
        if name == "graph-toolbar-hover":
            scene["MDS_SWIFTUI_TEST_TOOLBAR_HOVER"] = "1"
            capture.with_name(f"{name}-idle.png").unlink(missing_ok=True)
        subprocess.run(
            arguments, check=True, timeout=90, cwd=ROOT,
            env={**env, **scene,
                 "MDS_SWIFTUI_TEST_CAPTURE": str(capture), "MDS_SWIFTUI_TEST_DARK": str(int(dark)),
                 "MDS_SWIFTUI_TEST_TOOL": tool, "MDS_SWIFTUI_TEST_WAVES": str(waves)},
        )
        with Image.open(capture) as image:
            minimum_width, minimum_height = {
                "panels": (730, 520), "gallery": (720, 540), "analysis": (748, 510), "transfer": (530, 440),
                "recovery_list": (760, 420), "preferences": (600, 500), "template": (620, 510),
            }.get(tool, (800 if tool else 820, 520))
            if image.width < minimum_width or image.height < minimum_height or len(image.convert("RGB").getcolors(128) or []) == 1:
                raise RuntimeError(f"Invalid or blank native workspace capture: {name} {image.size}")
            if name == "graph-toolbar-hover":
                with Image.open(capture.with_name(f"{name}-idle.png")) as idle:
                    # The top band contains the title and toolbar. Ignore changes over the plot.
                    toolbar = (0, 0, image.width, image.height // 7)
                    difference = ImageChops.difference(image.convert("RGB").crop(toolbar), idle.convert("RGB").crop(toolbar))
                    changed = difference.convert("L").point([0] * 3 + [255] * 253).getbbox()
                    if changed is None or min(changed[2] - changed[0], changed[3] - changed[1]) < 24:
                        raise RuntimeError("Hover did not cover the Add control in the graph toolbar")
        duration = time.monotonic() - start
        print(f"{name} rendered in {duration:.2f} seconds", flush=True)
        if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(summary).open("a", encoding="utf-8") as report:
                print(f"- {name} · launch through capture and validation {duration:.2f} s", file=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT / ".test-tmp" / "swiftui")
    check(parser.parse_args().work.resolve())
