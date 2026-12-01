"""Version and bundle identity shared by macOS builds and updates."""
from __future__ import annotations

import plistlib
import re
from pathlib import Path

BUNDLE_NAME = "Materials Data Studio.app"
BUNDLE_ID = "org.kageyamalab.MaterialsDataStudio"
EXECUTABLE = Path("Contents/MacOS/MaterialsDataStudio")
VERSION_KEY = "MDSReleaseVersion"
VERSION_PATTERN = r"(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}(?:-dev\.[1-9]\d{0,8})?"


def release_version(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(VERSION_PATTERN, value, re.ASCII):
        raise ValueError("Invalid macOS release version")
    return value


def dmg_name(version: str) -> str:
    return f"MaterialsDataStudio-v{release_version(version)}-macos-arm64.dmg"


def bundle_version(bundle: Path) -> str:
    with (bundle / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    if info.get("CFBundleIdentifier") != BUNDLE_ID:
        raise ValueError("Unexpected macOS bundle identifier")
    return release_version(info.get(VERSION_KEY, info.get("CFBundleShortVersionString")))
