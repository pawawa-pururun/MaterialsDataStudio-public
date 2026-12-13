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
    "tests/core/test_session.py", "tests/core/test_recovery.py", "tests/core/test_platform_support.py",
    "tests/xrd/test_reference_search.py", "tests/graph_mcp",
    "tests/test_stability_v097.py::test_main_figure_export_rejects_unsafe_allocation",
    "tests/tools/test_igor_parameter_panel.py::test_callback_rejects_untrusted_or_missing_entry",
    "tests/tools/test_pxp_revision094.py::test_os_boundary_files_network_process_and_clipboard",
    "tests/tools/test_igor_conversion_isolation.py::test_public_command_does_not_grant_converted_code_host_dispatch",
    "tests/tools/test_igor_conversion_isolation.py::test_converted_failed_or_stopped_worker_never_applies_partial_edits",
    "tests/tools/test_command_workspace.py::test_worker_exception_and_concurrent_edits_are_not_committed",
    "tests/test_stability_v097.py::test_nested_npz_limit_is_checked_before_allocation",
)
PLATFORM_SMOKE = (
    "tests/core/test_gui_smoke.py", "tests/core/test_platform_support.py",
    "tests/xrd/test_native_xrd.py",
)
WINDOWS_SMOKE = (*PLATFORM_SMOKE, "tests/tools/test_graph_document.py")
PARSERS = {
    "xrd": "tests/xrd/test_parser.py",
    "mpms": "tests/mpms/test_parser.py",
    "ppms": "tests/ppms/test_resistivity_parser.py",
}
SCIENCE = {
    "xrd": ("tests/xrd/test_peak_fitting.py", "tests/xrd/test_cif_simulation.py",
            "tests/xrd/test_phase_search.py"),
    "mpms": ("tests/mpms/test_parser.py",),
    "ppms": ("tests/ppms/test_session.py", "tests/ppms/test_heat_capacity_parser.py"),
}
MACOS_SMOKE = (*PLATFORM_SMOKE,
    "tests/core/test_runtime_cache.py", "tests/core/test_matplotlib_cache.py",
    "tests/gui/test_main_file_drop.py", "tests/gui/test_workspace_controller.py",
    "tests/integrations/test_igor.py", "tests/test_desktop_build.py",
    "tests/test_wheel_resources.py", "tests/tools/test_import_reentrancy.py",
)
AREA_TESTS = {
    "application": ("tests/core/test_feature_startup.py", "tests/gui/test_workspace_controller.py"),
    "graph": ("tests/tools/test_graph_property_lifecycle.py", "tests/tools/test_graph_properties_sections.py"),
    "ui": ("tests/gui/test_color_swatches.py", "tests/gui/test_panel_actions.py",
           "tests/gui/test_ui_v0147.py::test_small_main_window_keeps_settings_navigation_reachable"),
    "plotting": ("tests/plotting/test_interactive_options.py", "tests/tools/test_graph_axis_color_range.py"),
    "previews": ("tests/gui/test_preview_assets.py::test_build_rejects_stale_or_damaged_previews",),
    "examples": ("tests/tools/test_graph_examples.py",),
}
AREAS = {
    **{module: (f"src/materials_data_studio/modules/{module}/", f"tests/{module}/")
       for module in PARSERS},
    "plotting": ("src/materials_data_studio/plotting/", "tests/plotting/"),
    "graph": ("src/materials_data_studio/tools/", "tests/tools/"),
    "ui": ("src/materials_data_studio/ui/", "tests/gui/"),
    "application": ("src/materials_data_studio/core/", "src/materials_data_studio/app.py", "tests/core/"),
    "previews": ("resources/previews/", "scripts/render_graph_previews.py", "tests/gui/test_preview_assets.py",
                 "src/materials_data_studio/core/preview_catalog.py",
                 "src/materials_data_studio/tools/preview_render.py",
                 "src/materials_data_studio/tools/pxp_style.py"),
    "examples": ("docs/graph_examples/data/", "scripts/render_graph_examples.py", "tests/tools/test_graph_examples.py"),
}
VISUAL_INPUTS = (
    "src/materials_data_studio/tools/pxp_render.py", "src/materials_data_studio/tools/graph_render.py",
    "src/materials_data_studio/plotting/matplotlib_backend.py", "tests/visual_baselines/",
    "scripts/check_visual_performance.py",
)
TYPING_INPUTS = {"pyproject.toml", "uv.lock", "pyrightconfig.json", "pyright-tests.json", ".github/workflows/ci.yml"}


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], encoding="utf-8").strip()


def plan(paths: list[str]) -> tuple[str, set[str]]:
    """Select related tests for a PR without treating shared code as a full run."""
    areas = set()
    for path in paths:
        if path.startswith(("docs/screenshots/", "docs/graph_examples/figures/")) or (
            path in {"README.md", "README_ja.md"} or (path.startswith("docs/") and path.endswith(".md"))
        ):
            continue
        matched = {name for name, prefixes in AREAS.items() if path.startswith(prefixes)}
        areas.update(matched or {"shared"})
    return ("focused" if areas else "docs"), areas


def selectors(mode: str, platform: str, version: str, areas: set[str],
              changed: tuple[str, ...] = ()) -> list[str]:
    if mode == "full":
        return ["--cov=materials_data_studio", "--cov-report=term-missing", "--cov-fail-under=80"]
    if platform == "macos":
        return list(MACOS_SMOKE)
    tests = list(SAFETY)
    if mode == "docs":
        return tests
    tests.extend(PLATFORM_SMOKE)
    if platform != "windows" or version != "3.12":
        return list(dict.fromkeys(tests))
    tests.extend(WINDOWS_SMOKE)
    if mode == "release":
        return list(dict.fromkeys((*SAFETY, *PLATFORM_SMOKE)))
    if mode in {"release-fallback", "scheduled"} or "shared" in areas:
        areas = areas | set(SCIENCE)
    for area in sorted(areas):
        if area in PARSERS:
            tests.extend((PARSERS[area], *SCIENCE[area]))
        tests.extend(AREA_TESTS.get(area, ()))
    # Always include a changed test file on the primary interpreter. Removed
    # files are skipped, while unrelated packages keep their compact smoke plan.
    tests.extend(path for path in changed if path.startswith("tests/")
                 and Path(path).name.startswith("test_") and path.endswith(".py") and Path(path).is_file())
    return list(dict.fromkeys(tests))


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
    mode, areas = "scheduled", set()
    changed: tuple[str, ...] = ()
    typing = True
    if os.environ.get("MDS_CI_FULL") == "true":
        mode = "full"
    elif os.environ.get("MDS_CI_RELEASE") == "true":
        verified = os.environ.get("MDS_RELEASE_PR_VERIFIED") == "true"
        mode = "release" if verified else "release-fallback"
        typing = not verified
    elif base := os.environ.get("MDS_PR_BASE"):
        with suppress(subprocess.CalledProcessError):
            changed = tuple(path for path in git("diff", "--name-only", "--no-renames", "-z", base, "HEAD").split("\0") if path)
            mode, areas = plan(list(changed))
            typing = any(path.endswith((".py", ".pyi")) or path in TYPING_INPUTS for path in changed)
    visual = mode == "full" or any(path.startswith(VISUAL_INPUTS) for path in changed)
    paths = selectors(mode, platform, version, areas, changed)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as stream:
            print(f"mode={mode}", file=stream)
            print(f"typing={'true' if typing else 'false'}", file=stream)
            print(f"visual={'true' if visual else 'false'}", file=stream)
    print(f"Test profile: {mode}", flush=True)
    subprocess.run([sys.executable, "-m", "pytest", "-q", "--maxfail=1", "--durations=50",
                    "-o", "faulthandler_timeout=120",
                    *dict.fromkeys(paths)], check=True)


if __name__ == "__main__":
    main()
