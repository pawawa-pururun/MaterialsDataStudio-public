"""Persistent application settings."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from materials_data_studio.config import APP_NAME, ORGANIZATION_NAME


def create_settings():  # type: ignore[no-untyped-def]
    """Avoid importing a UI framework in the macOS worker."""
    directory = os.environ.get("MDS_SETTINGS_DIRECTORY", "").strip()
    if "--mds-macos-workspace" in sys.argv or (sys.platform == "darwin" and "PySide6.QtCore" not in sys.modules):
        from materials_data_studio.core.native_settings import NativeSettings
        return NativeSettings(directory)
    from PySide6.QtCore import QSettings
    if directory:
        return QSettings(str(Path(directory) / "preferences.ini"), QSettings.Format.IniFormat)
    return QSettings(ORGANIZATION_NAME, APP_NAME)
