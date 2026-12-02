"""Application version."""

import sys

__version__ = "0.17.4"

if sys.platform == "darwin" and getattr(sys, "frozen", False):
    from contextlib import suppress
    from pathlib import Path

    from materials_data_studio.integrations.macos_release import bundle_version

    with suppress(OSError, ValueError, IndexError):
        __version__ = bundle_version(Path(sys.executable).resolve().parents[2])
