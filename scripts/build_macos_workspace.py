"""Compile the SwiftUI workspace with Apple's SDK for Apple Silicon macOS."""

from __future__ import annotations

import argparse
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NATIVE_EXECUTABLE = "MDSWorkspace"


def build_macos_workspace(bundle: Path, *, debug: bool = False, identity: str = "") -> Path:
    if sys.platform != "darwin":
        raise RuntimeError("Building the SwiftUI workspace requires macOS and Xcode 26 or later.")
    contents = bundle / "Contents"
    executable = contents / "MacOS" / NATIVE_EXECUTABLE
    executable.parent.mkdir(parents=True, exist_ok=True)
    sources = sorted((ROOT / "macos" / "MaterialsDataStudio").glob("*.swift"))
    subprocess.run(
        [
            "xcrun", "--sdk", "macosx", "swiftc", "-swift-version", "5",
            "-target", "arm64-apple-macos15.0", "-parse-as-library", "-O",
            *(["-D", "DEBUG"] if debug else []),
            "-o", str(executable), *(str(path) for path in sources),
        ],
        check=True,
    )
    for localization in (ROOT / "macos" / "MaterialsDataStudio").glob("*.lproj"):
        shutil.copytree(localization, contents / "Resources" / localization.name, dirs_exist_ok=True)
    shutil.copyfile(ROOT / "docs" / "demo_data" / "xrd_observed.xy", contents / "Resources" / "xrd_observed.xy")
    plist = contents / "Info.plist"
    info = plistlib.loads(plist.read_bytes()) if plist.is_file() else {
        "CFBundleIdentifier": "org.kageyamalab.MaterialsDataStudio.Workspace",
        "CFBundleName": "Materials Data Studio",
        "CFBundlePackageType": "APPL",
        "NSHighResolutionCapable": True,
    }
    previous_executable = info.get("CFBundleExecutable")
    info["CFBundleExecutable"] = NATIVE_EXECUTABLE
    info["LSMinimumSystemVersion"] = "15.0"
    info["CFBundleDevelopmentRegion"] = "en"
    plist.write_bytes(plistlib.dumps(info))
    # PyInstaller signs the original entry point with the bundle's Info.plist.
    # Re-sign it as a standalone helper after moving the entry point to SwiftUI.
    sign = ["codesign", "--force", "--sign", identity or "-"]
    if identity:
        sign += ["--timestamp", "--options", "runtime"]
    if isinstance(previous_executable, str) and previous_executable != NATIVE_EXECUTABLE:
        worker = executable.parent / previous_executable
        subprocess.run([*sign, str(worker)], check=True)
    subprocess.run([*sign, str(executable)], check=True)
    subprocess.run([*sign, str(bundle)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(bundle)], check=True)
    return executable


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    build_macos_workspace(args.bundle.resolve(), debug=args.debug,
                          identity=os.environ.get("MDS_MAC_SIGN_IDENTITY", ""))


if __name__ == "__main__":
    main()
