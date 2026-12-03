"""Installer lifecycle handling before importing the Qt application."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def forward_before_gui() -> bool:
    """Attempt optional document delivery before importing the application shell."""
    from materials_data_studio.core.startup_routing import (
        DOCUMENT_SUFFIXES,
        StartupRequest,
        parse_startup,
    )

    request = parse_startup(sys.argv[1:])
    if request.new_instance:
        return False
    if not request.paths and request.workspace is None:
        if sys.argv[1:]:
            return False
        request = StartupRequest(workspace="activate")
    if request.paths:
        if any(path.suffix.lower() not in DOCUMENT_SUFFIXES for path in request.paths):
            return False
        from materials_data_studio.core.settings import create_settings
        if not create_settings().value("documents/reuse_instance", True, type=bool):
            return False
    from PySide6.QtCore import QCoreApplication
    from shiboken6 import delete

    from materials_data_studio.integrations.document_open import forward_workspace, runtime_path

    instance = QCoreApplication.instance()
    temporary = QCoreApplication(sys.argv) if instance is None else None
    try:
        return forward_workspace(request, runtime_path())
    finally:
        if temporary is not None:
            delete(temporary)


def main() -> int:
    """Handle Velopack fast-exit hooks before any normal application startup."""
    if "--register-file-types" in sys.argv[1:]:
        if sys.platform.startswith("linux"):
            from materials_data_studio.integrations.linux_files import register_document_types
        elif sys.platform == "win32":
            from materials_data_studio.integrations.windows_files import register_document_types
        else:
            print("macOS document types are registered by the application bundle.")
            return 0
        register_document_types()
        return 0
    if sys.argv[1:2] == ["--mds-update-worker"]:
        from materials_data_studio.integrations.updates import worker_main
        return worker_main(sys.argv[2:])
    if sys.platform == "darwin" and sys.argv[1:2] == ["--mds-macos-update-apply"]:
        from materials_data_studio.integrations.macos_updates import apply_main
        return apply_main(sys.argv[2:])
    hooks = {"--veloapp-install", "--veloapp-updated", "--veloapp-obsolete", "--veloapp-uninstall"}
    if sys.platform == "win32" and (
        getattr(sys, "frozen", False) or any(arg in hooks for arg in sys.argv[1:])
    ):
        # The Unix all-platform type check does not install the Windows-only SDK.
        import velopack  # pyright: ignore[reportMissingImports]

        from materials_data_studio.integrations.windows_files import unregister_document_types

        def unregister(_version: str) -> None:
            unregister_document_types()

        # Downloads require consent in the GUI; never silently apply them on launch.
        (
            velopack.App()
            .set_args(sys.argv[1:])
            .set_auto_apply_on_startup(False)
            .on_before_uninstall_fast_callback(unregister)
            .run()
        )

    from materials_data_studio.core.matplotlib_cache import configure_frozen_matplotlib_cache

    persistent_cache = configure_frozen_matplotlib_cache()
    if "--prepare-runtime-cache" in sys.argv:
        index = sys.argv.index("--prepare-runtime-cache")
        if index + 1 >= len(sys.argv):
            return 2
        from materials_data_studio.core.runtime_cache import prepare_runtime_cache

        return 0 if prepare_runtime_cache(Path(sys.argv[index + 1]), persistent_cache) else 1

    if sys.argv[1:2] == ["--mds-macos-workspace"]:

        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")
        os.environ.setdefault("OMP_NUM_THREADS", "2")
        from materials_data_studio.macos_workspace import main as workspace_main

        return workspace_main()

    if forward_before_gui():
        return 0
    from materials_data_studio.core.startup_metrics import mark
    mark("bootstrap")
    # Two GUI workers already bound job concurrency. Bound nested BLAS pools
    # before NumPy/SciPy import; explicitly configured user limits take precedence.
    for variable in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ.setdefault(variable, "2")
    from materials_data_studio.app import main as application_main

    return application_main()
