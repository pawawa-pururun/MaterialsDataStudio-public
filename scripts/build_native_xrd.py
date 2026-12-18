"""Build the XRD Rust library using the pinned toolchain and no Cargo dependencies."""
from __future__ import annotations

import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.95.0"
XRD = ROOT / "src/materials_data_studio/modules/xrd"
TARGETS = {
    ("win32", "x86_64"): ("x86_64-pc-windows-gnu", "mds_xrd.dll"),
    ("linux", "x86_64"): ("x86_64-unknown-linux-gnu", "libmds_xrd.so"),
    ("darwin", "arm64"): ("aarch64-apple-darwin", "libmds_xrd.dylib"),
}


def main() -> None:
    machine = platform.machine().lower()
    if machine == "amd64":
        machine = "x86_64"
    target = TARGETS.get((sys.platform, machine))
    if target is None:
        raise SystemExit(f"No native XRD build target for {sys.platform}/{machine}.")
    triplet, filename = target
    toolchain_id = f"{VERSION}-{triplet}"
    install = f"rustup toolchain install {toolchain_id} --profile minimal"
    rustup = shutil.which("rustup")
    if rustup is None:
        raise SystemExit(f"Install Rustup, then run: {install}")
    found = subprocess.run([rustup, "which", "--toolchain", toolchain_id, "rustc"], capture_output=True, text=True)
    if found.returncode:
        raise SystemExit(f"Install the pinned toolchain: {install}")
    rustc = Path(found.stdout.strip()).resolve()
    toolchain = rustc.parents[1]
    # Rust 1.95's Mach-O strip step can misalign the string table. dyld on
    # macOS 27 rejects that layout (rust-lang/rust#157750, llvm/llvm-project#203678).
    strip = "none" if sys.platform == "darwin" else "debuginfo"
    linker_options: list[str] = []
    if sys.platform == "win32":
        linker = toolchain / f"lib/rustlib/{triplet}/bin/rust-lld.exe"
        if not linker.is_file():
            raise SystemExit("The pinned Rust toolchain does not contain its self-contained linker.")
        linker_options = ["-C", f"linker={linker}", "-C", "linker-flavor=ld.lld"]
    work = ROOT / ".test-tmp"
    work.mkdir(exist_ok=True)
    source_notices = toolchain / "share/doc/rust"
    notices = work / "native-xrd-notices"
    notices.mkdir(exist_ok=True)
    for name in ("COPYRIGHT-library.html", "COPYRIGHT.html"):
        shutil.copyfile(source_notices / name, notices / name)
    shutil.copytree(source_notices / "licenses", notices / "licenses", dirs_exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mds-xrd-", dir=work) as directory:
        output = Path(directory) / filename
        subprocess.run([
            str(rustc), "--target", triplet, "--crate-type", "cdylib", "-O", "-C", "panic=abort",
            *linker_options, "-C", f"strip={strip}", "--remap-path-prefix", f"{ROOT}=.",
            "-o", str(output), str(XRD / "native_xrd.rs"),
        ], cwd=ROOT, check=True)
        if sys.platform == "darwin":
            from ctypes import CDLL

            CDLL(str(output))
        output.replace(XRD / filename)


if __name__ == "__main__":
    main()
