"""Select installers affected by a pull request for the package verification jobs."""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from pathlib import Path

PLATFORMS = ("windows", "linux", "macos")
TEST_WORKFLOWS = {".github/workflows/ci.yml", ".github/workflows/ci-native.yml",
                  ".github/workflows/main-publication.yml"}
SPECIFIC = {
    "windows": ("packaging/*.ps1", "packaging/version_info.txt", "packaging/velopack.json",
                "scripts/verify_installer.py", "scripts/verify_local_package.py", "scripts/fetch_velopack.py"),
    "linux": ("src/materials_data_studio/integrations/linux_files.py",),
    "macos": ("packaging/macos_entitlements.plist", ".github/workflows/macos-development.yml",
              "src/materials_data_studio/integrations/macos_*.py", "scripts/publish_macos_development.py",
              "tests/integrations/test_macos_updates.py"),
}


def package_targets(paths: list[str]) -> set[str]:
    result: set[str] = set()
    for path in paths:
        if path in TEST_WORKFLOWS:
            continue
        specific = {platform for platform, patterns in SPECIFIC.items()
                    if any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)}
        if specific:
            result.update(specific)
        elif path.endswith(".rs") or path.startswith(("packaging/", "resources/", ".github/workflows/",
                              "scripts/prepare_corresponding_sources", "scripts/collect_licenses",
                              "scripts/build_desktop", "scripts/build_native_xrd", "scripts/publication_",
                              "scripts/publish_release", "scripts/ci_package_targets")) or path in {"uv.lock", "pyproject.toml"}:
            result.update(PLATFORMS)
    return result


def main() -> None:
    base = os.environ.get("BASE_SHA", "")
    try:
        if not re.fullmatch(r"[0-9a-f]{40}", base):
            raise ValueError("Invalid base SHA")
        diff = subprocess.check_output(["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD", "--"])
        selected = package_targets([path.decode() for path in diff.split(b"\0") if path])
    except (subprocess.CalledProcessError, ValueError):
        selected = set(PLATFORMS)
        print("Unable to classify the change. All package checks will run.")
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        for platform in PLATFORMS:
            print(f"{platform}={str(platform in selected).lower()}", file=output)


if __name__ == "__main__":
    main()
