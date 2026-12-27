"""Build the Windows plot library and matching Qt shaders with the CI toolchain."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import PySide6
from PySide6.QtCore import qVersion

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src/materials_data_studio/plotting"
OUT = ROOT / ".test-tmp/rhi"


def main() -> None:
    if sys.platform != "win32" or qVersion() != PySide6.__version__:
        raise RuntimeError("Build with the same Windows Qt runtime as the application")
    OUT.mkdir(parents=True, exist_ok=True)
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output([str(vswhere), "-latest", "-products", "*", "-requires",
                                  "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
                                  "installationPath"], text=True).strip()
    if not vs:
        raise RuntimeError("Install Visual C++ x64 build tools")
    vc = Path(vs) / "VC/Auxiliary/Build/vcvars64.bat"
    command = (f'call "{vc}" && cl /nologo /std:c++17 /O2 /EHsc /MT /LD "{SRC / "plot_core.cpp"}" '
               '/link /OUT:plot_core.dll /DYNAMICBASE /NXCOMPAT')
    subprocess.run(command, cwd=OUT, shell=True, check=True)
    # Qt Shader Tools is build-only. Do not change the app environment.
    tools = OUT.parent / "shader-tools" / qVersion()
    subprocess.run(["uv", "pip", "install", "--target", str(tools), "--python", sys.executable,
                    "--no-deps", "PySide6-Addons==" + qVersion()], check=True)
    qsb = tools / "PySide6/qsb.exe"
    env = dict(os.environ, PATH=str(Path(PySide6.__file__).parent) + os.pathsep + os.environ["PATH"])
    for ext in ("vert", "frag"):
        shader = "plot." + ext
        subprocess.run([str(qsb), "--hlsl", "50", "-o", shader + ".qsb", str(SRC / shader)],
                       cwd=OUT, env=env, check=True)


if __name__ == "__main__":
    main()
