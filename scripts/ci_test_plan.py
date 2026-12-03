"""Choose test scope and verify reusable PR evidence for the tagged tree."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from contextlib import suppress
from pathlib import Path

SAFETY = (
    "tests/test_publication_safety.py", "tests/test_installer_bootstrap.py",
    "tests/integrations/test_updates.py", "tests/integrations/test_update_native.py",
    "tests/integrations/test_macos_updates.py", "tests/gui/test_updates.py", "tests/tools/test_sandbox_paths.py",
    "tests/tools/test_procedure_interaction.py", "tests/tools/test_igor_realistic_profile.py",
    "tests/core/test_session.py", "tests/core/test_recovery.py",
    "tests/xrd/test_reference_search.py", "tests/graph_mcp",
    "tests/test_stability_v097.py::test_main_figure_export_rejects_unsafe_allocation",
    "tests/tools/test_igor_parameter_panel.py::test_callback_rejects_untrusted_or_missing_entry",
)
SMOKE = (
    "tests/core/test_gui_smoke.py", "tests/core/test_platform_support.py",
    "tests/tools/test_graph_document.py", "tests/xrd/test_native_xrd.py",
    "tests/xrd/test_parser.py", "tests/mpms/test_parser.py",
    "tests/ppms/test_heat_capacity_parser.py", "tests/ppms/test_resistivity_parser.py",
)
SCIENCE = ("tests/xrd/test_peak_fitting.py", "tests/xrd/test_cif_simulation.py",
           "tests/xrd/test_phase_search.py", "tests/ppms/test_session.py")
AREAS = {
    "xrd": ("src/materials_data_studio/modules/xrd/", "tests/xrd/"),
    "mpms": ("src/materials_data_studio/modules/mpms/", "tests/mpms/"),
    "ppms": ("src/materials_data_studio/modules/ppms/", "tests/ppms/"),
    "plotting": ("src/materials_data_studio/plotting/", "tests/plotting/"),
}
TYPING_INPUTS = {"pyproject.toml", "uv.lock", "pyrightconfig.json", "pyright-tests.json", ".github/workflows/ci.yml"}


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], encoding="utf-8").strip()


def plan(paths: list[str]) -> tuple[str, set[str]]:
    areas = set()
    for path in paths:
        if path in {"README.md", "README_ja.md"} or (path.startswith("docs/") and path.endswith(".md")):
            continue
        match = next((name for name, prefixes in AREAS.items() if path.startswith(prefixes)), "")
        if not match:
            return "full", set()
        areas.add(match)
    return ("focused" if areas else "docs"), areas


def api(repository: str, route: str):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{repository}/{route}"], encoding="utf-8"))


def tag_has_pr_evidence(repository: str, ref: str = "HEAD") -> bool:
    commit = git("rev-parse", ref)
    tree = git("rev-parse", ref + "^{tree}")
    for pr in api(repository, f"commits/{commit}/pulls"):
        if (not pr["merged_at"] or pr["merge_commit_sha"] != commit or pr["base"]["ref"] != "main"
                or pr["head"]["repo"]["full_name"] != repository):
            continue
        head = pr["head"]["sha"]
        runs = api(repository, f"actions/workflows/ci.yml/runs?event=pull_request&status=success&head_sha={head}")
        for run in runs["workflow_runs"]:
            if (run["head_sha"] != head or run["event"] != "pull_request" or run["conclusion"] != "success"
                    or run["head_repository"]["full_name"] != repository
                    or run["path"].split("@")[0] != ".github/workflows/ci.yml"):
                continue
            # GitHub can omit these links after a fork PR is merged. The
            # exact PR head and the verified tree artifact still bind the run.
            linked_prs = run["pull_requests"]
            if linked_prs and not any(item["number"] == pr["number"] for item in linked_prs):
                continue
            jobs = api(repository, f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs")["jobs"]
            passed = {job["name"] for job in jobs if job["conclusion"] == "success"}
            if not {"publication", "test (3.12)", "test (3.14)"} <= passed:
                continue
            with tempfile.TemporaryDirectory() as folder:
                try:
                    subprocess.run(["gh", "run", "download", str(run["id"]), "--repo", repository, "--name",
                                    f"tested-pr-tree-{run['run_attempt']}", "--dir", folder],
                                   check=True, capture_output=True, timeout=30)
                    evidence = (Path(folder) / "tree.txt").read_text(encoding="ascii").strip()
                    if evidence == tree:
                        return True
                except (OSError, subprocess.SubprocessError):
                    continue
    return False


def main() -> None:
    if sys.argv[1:] == ["--release-proof"]:
        try:
            matched = tag_has_pr_evidence(os.environ["GITHUB_REPOSITORY"])
        except (OSError, KeyError, TypeError, ValueError, subprocess.SubprocessError):
            matched = False
        print(f"verified={'true' if matched else 'false'}")
        return
    platform, version = sys.argv[1:]
    mode, areas = "full", set()
    typing = True
    if os.environ.get("MDS_RELEASE_PR_VERIFIED") == "true":
        mode = "release"
        typing = False
    elif base := os.environ.get("MDS_PR_BASE"):
        with suppress(subprocess.CalledProcessError):
            changed = git("diff", "--name-only", "--no-renames", "-z", base, "HEAD").split("\0")
            mode, areas = plan([path for path in changed if path])
            typing = any(path.endswith((".py", ".pyi")) or path in TYPING_INPUTS for path in changed)
    paths = list(SAFETY)
    if mode != "docs":
        paths.extend(SMOKE)
    if mode != "docs" and platform != "linux":
        paths.extend(SCIENCE)
    if mode == "focused" and platform == "windows" and version == "3.12":
        paths.extend(f"tests/{area}" for area in sorted(areas))
    if mode == "full":
        paths = ["--cov=materials_data_studio", "--cov-report=term-missing", "--cov-fail-under=80"]
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as stream:
            print(f"mode={mode}", file=stream)
            print(f"typing={'true' if typing else 'false'}", file=stream)
            print(f"visual={'true' if mode == 'full' or 'plotting' in areas else 'false'}", file=stream)
    print(f"Test profile: {mode}", flush=True)
    subprocess.run([sys.executable, "-m", "pytest", "-q", "--maxfail=1", "--durations=50",
                    "-o", "faulthandler_timeout=120",
                    *dict.fromkeys(paths)], check=True)


if __name__ == "__main__":
    main()
