"""Version and bundle identity shared by macOS builds and updates."""
from __future__ import annotations

import os
import plistlib
import re
import sys
from contextlib import suppress
from pathlib import Path

NATIVE_MARKER = "<!-- mds-macos-native-v1 -->"
BUNDLE_NAME = "Materials Data Studio.app"
BUNDLE_ID = "org.kageyamalab.MaterialsDataStudio"
EXECUTABLE = Path("Contents/MacOS/MaterialsDataStudio")
VERSION_KEY = "MDSReleaseVersion"
UPDATE_REPOSITORY_KEY = "MDSUpdateRepository"
OFFICIAL_REPOSITORY = "tanabe0719/MaterialsDataStudio-public"
FORK_REPOSITORY = "pawawa-pururun/MaterialsDataStudio-public"
UPDATE_REPOSITORIES = (OFFICIAL_REPOSITORY, FORK_REPOSITORY)
BUILD_REPOSITORY_ENV = "MDS_MAC_UPDATE_REPOSITORY"
VERSION_PATTERN = r"(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}(?:-dev\.[1-9]\d{0,8})?"


def release_version(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(VERSION_PATTERN, value, re.ASCII):
        raise ValueError("Invalid macOS release version")
    return value


def dmg_name(version: str) -> str:
    return f"MaterialsDataStudio-v{release_version(version)}-macos-arm64.dmg"


def update_repository(value: object) -> str:
    if not isinstance(value, str) or value not in UPDATE_REPOSITORIES:
        raise ValueError("Unsupported macOS update repository")
    return value


def build_update_repository() -> str:
    override = os.environ.get(BUILD_REPOSITORY_ENV)
    if override is not None:
        return update_repository(override)
    repository = os.environ.get("GITHUB_REPOSITORY", OFFICIAL_REPOSITORY)
    return repository if repository in UPDATE_REPOSITORIES else OFFICIAL_REPOSITORY


def bundle_info(bundle: Path) -> dict:
    with (bundle / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    if not isinstance(info, dict) or info.get("CFBundleIdentifier") != BUNDLE_ID:
        raise ValueError("Unexpected macOS bundle identifier")
    return info


def bundle_version(bundle: Path) -> str:
    info = bundle_info(bundle)
    return release_version(info.get(VERSION_KEY, info.get("CFBundleShortVersionString")))


def bundle_update_repository(bundle: Path) -> str:
    return update_repository(bundle_info(bundle).get(UPDATE_REPOSITORY_KEY, OFFICIAL_REPOSITORY))


def application_update_repository() -> str:
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        with suppress(OSError, ValueError, IndexError):
            return bundle_update_repository(Path(sys.executable).resolve().parents[2])
    return OFFICIAL_REPOSITORY


def verify_native_contents(bundle: Path) -> None:
    """Require the SwiftUI launcher and the scientific worker's offscreen platform plugin."""
    if (bundle_info(bundle).get("CFBundleExecutable") != "MDSWorkspace"
            or not (bundle / "Contents/MacOS/MDSWorkspace").is_file()):
        raise ValueError("The disk image does not launch the native SwiftUI workspace")
    if not (bundle / EXECUTABLE).is_file():
        raise ValueError("The scientific worker is missing")
    if not any(path.is_file() for path in (bundle / "Contents/Frameworks").rglob("platforms/libqoffscreen.dylib")):
        raise ValueError("The Qt offscreen platform plugin is missing")
