"""Entry point bundled alongside the SwiftUI executable on macOS."""

import os
import sys
from pathlib import Path


def main() -> int:
    if sys.argv[1:2] == ["--mds-macos-update-apply"]:
        from materials_data_studio.integrations.macos_updates import apply_main
        return apply_main(sys.argv[2:])
    if sys.argv[1:2] == ["--mds-update-worker"]:
        from materials_data_studio.integrations.updates import worker_main
        return worker_main(sys.argv[2:])
    if len(sys.argv) == 3 and sys.argv[1] == "--prepare-runtime-cache":
        from materials_data_studio.core.matplotlib_cache import configure_frozen_matplotlib_cache
        from materials_data_studio.core.runtime_cache import prepare_runtime_cache
        return 0 if prepare_runtime_cache(Path(sys.argv[2]), configure_frozen_matplotlib_cache()) else 1
    if sys.argv[1:2] != ["--mds-macos-workspace"]:
        return 2
    for variable in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ.setdefault(variable, "2")
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
    os.environ["MPLBACKEND"] = "Agg"
    from materials_data_studio.core.matplotlib_cache import configure_frozen_matplotlib_cache
    configure_frozen_matplotlib_cache()
    from materials_data_studio.macos_workspace import main as workspace_main
    return workspace_main()


if __name__ == "__main__":
    raise SystemExit(main())
