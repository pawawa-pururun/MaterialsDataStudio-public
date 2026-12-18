"""Build and smoke-test a native Linux folder or macOS application bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(arguments: list[str], *, env: dict[str, str] | None = None, timeout: int = 900) -> None:
    subprocess.run(arguments, cwd=ROOT, env=env, check=True, timeout=timeout)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_qt_runtime() -> None:
    """Reject the Qt color-space lifetime regression before building a bundle."""
    import PySide6
    from PySide6.QtCore import QVersionNumber, qVersion

    version = qVersion()
    print(f"Building with PySide6 {PySide6.__version__}; Qt {version}", flush=True)
    # QTBUG-147602: Qt 6.11.1 can trap in QImage::toCGImage on macOS 27.2.
    if QVersionNumber.fromString(version) < QVersionNumber(6, 11, 2):
        raise RuntimeError("Qt >= 6.11.2 is required (QTBUG-147602). Run uv sync --frozen --extra dev.")


def run_smoke_tests(executable: Path, work: Path) -> None:
    """Check dependencies offscreen, then exercise Cocoa on macOS."""
    modes = [("packaging", "offscreen")]
    if sys.platform == "darwin":
        modes.append(("native-gui", "cocoa"))
    for mode, qt_platform in modes:
        private = work / mode
        env = {**os.environ, "QT_QPA_PLATFORM": qt_platform,
               "MDS_SETTINGS_DIRECTORY": str(private / "settings"),
               "MDS_RECOVERY_DIRECTORY": str(private / "recovery"),
               "MDS_MATPLOTLIB_CACHE_DIRECTORY": str(private / "matplotlib"),
               "MPLCONFIGDIR": str(private / "matplotlib"),
               "XDG_CONFIG_HOME": str(private / "config"),
               "XDG_DATA_HOME": str(private / "data"), "XDG_CACHE_HOME": str(private / "cache")}
        report = work / f"{mode}-smoke.txt"
        report.unlink(missing_ok=True)
        try:
            run([str(executable), f"--{mode}-smoke-test", str(report)], env=env, timeout=300)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if report.exists():
                print(report.read_text(encoding="utf-8"), file=sys.stderr)
            raise
        if not report.read_text(encoding="utf-8").startswith("OK\n"):
            raise RuntimeError(f"Frozen application {mode} smoke report is not successful: {report}")


def check_swiftui_worker(executable: Path, work: Path) -> None:
    """Verify that the bundled SwiftUI app can use its own scientific worker."""
    private = work / "swiftui-worker"
    env = {**os.environ, "MDS_SETTINGS_DIRECTORY": str(private / "settings"),
           "MDS_RECOVERY_DIRECTORY": str(private / "recovery"), "MPLCONFIGDIR": str(private / "matplotlib"),
           "MDS_MATPLOTLIB_CACHE_DIRECTORY": str(private / "matplotlib")}
    commands = ({"command": "refresh"}, {"command": "analysis"},
                {"command": "import", "path": str(ROOT / "docs" / "demo_data" / "xrd_observed.xy")},
                {"command": "transfer"})
    result = subprocess.run([str(executable), "--mds-macos-workspace"], cwd=ROOT, env=env, text=True,
                            input="".join(json.dumps(command) + "\n" for command in commands),
                            stdout=subprocess.PIPE, check=True, timeout=120)
    states = [json.loads(line).get("workspace", {}) for line in result.stdout.splitlines()]
    if ([state.get("kind") for state in states] != ["welcome", "analysis", "analysis", "graph"]
            or states[2].get("plotInfo", {}).get("renderer") != "pyqtgraph"
            or any(not state.get("preview") for state in states[2:])):
        raise RuntimeError("The bundled SwiftUI scientific worker could not render both workspaces.")


def prepare_user_cache(executable: Path, work: Path) -> bool:
    """Warm this build machine's real user cache without starting the GUI."""
    report = work / "user-cache-preparation.txt"
    report.unlink(missing_ok=True)
    try:
        run([str(executable), "--prepare-runtime-cache", str(report)], timeout=300)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        if report.exists():
            print(report.read_text(encoding="utf-8"), file=sys.stderr)
        print("User cache preparation did not finish; the application will prepare it when needed.", file=sys.stderr)
        return False
    details = report.read_text(encoding="utf-8")
    if not details.startswith("OK\n"):
        print(f"User font cache was not prepared: {details}", file=sys.stderr)
        return False
    print(details, flush=True)
    return True


def attach_macos_image(artifact: Path, mount: Path) -> None:
    """Wait for macOS to release a newly created DMG, without relaxing verification."""
    command = ["hdiutil", "attach", "-readonly", "-nobrowse", "-verify", "-mountpoint", str(mount), str(artifact)]
    delays = (1, 2, 4, 8, 16)
    for attempt in range(len(delays) + 1):
        try:
            subprocess.run(command, cwd=ROOT, check=True, timeout=120, stderr=subprocess.PIPE,
                           text=True, errors="replace", env={**os.environ, "LC_ALL": "C"})
            return
        except subprocess.CalledProcessError as exc:
            message = (exc.stderr or "").strip()
            print(message, file=sys.stderr, flush=True)
            if ("Resource temporarily unavailable" not in message
                    or attempt == len(delays) or mount.is_mount()):
                raise
            delay = delays[attempt]
            print(f"DMG temporarily busy, retrying verified mount in {delay}s", flush=True)
            time.sleep(delay)


def verify_macos_image(artifact: Path, app_name: str, work: Path, *, audit: bool, version: str,
                       repository: str | None = None, swiftui: bool = False) -> None:
    """Exercise the final image and capture its mounted contents for local review."""
    from materials_data_studio.integrations.macos_release import (
        EXECUTABLE,
        UPDATE_REPOSITORY_KEY,
        bundle_info,
        bundle_version,
    )

    with tempfile.TemporaryDirectory(prefix="mds-mount-", dir=work) as folder:
        mount = Path(folder)
        attach_macos_image(artifact, mount)
        try:
            app = mount / app_name
            applications = mount / "Applications"
            if app.is_symlink() or not app.is_dir() or applications.readlink() != Path("/Applications"):
                raise ValueError("Unexpected macOS disk image layout")
            run(["codesign", "--verify", "--deep", "--strict", str(app)])
            if bundle_version(app) != version:
                raise ValueError("The macOS disk image contains a different release")
            if repository is not None and bundle_info(app).get(UPDATE_REPOSITORY_KEY) != repository:
                raise ValueError("The macOS disk image contains a different update repository")
            from materials_data_studio.integrations.macos_release import verify_native_contents

            verify_native_contents(app)
            check_swiftui_worker(app / EXECUTABLE, work)
            worker = subprocess.run([str(app / EXECUTABLE), "--mds-update-worker", "check"],
                                    capture_output=True, text=True, check=True, timeout=30)
            if json.loads(worker.stdout) != {"event": "result", "value": {"supported": False, "plans": []}}:
                raise ValueError("The updater must run and refuse to update from a mounted disk image")
            if audit:
                with tarfile.open(artifact.with_name(artifact.name + ".audit.tar.gz"), "w:gz") as archive:
                    archive.add(mount, arcname="Materials Data Studio")
        finally:
            run(["hdiutil", "detach", str(mount)])


def build(output: Path, work: Path, *, notary_profile: str = "", warm_user_cache: bool = True,
          macos_audit: bool = False, macos_dev_version: str = "", swiftui: bool = False) -> Path:
    from materials_data_studio.version import __version__

    machine = {"amd64": "x86_64", "aarch64": "arm64"}.get(platform.machine().lower(), platform.machine().lower())
    targets = json.loads((ROOT / "packaging/desktop_targets.json").read_text(encoding="utf-8"))
    target = next((t for t in targets if t["platform"] == sys.platform and t["machine"] == machine), None)
    if swiftui and sys.platform != "darwin":
        raise ValueError("The SwiftUI workspace can only be built on macOS")
    if swiftui and macos_audit:
        raise ValueError("SwiftUI review builds are separate from audited release builds")
    if target is None:
        raise ValueError(f"No desktop target for {sys.platform}/{machine}; use build_windows.ps1 on Windows.")
    version = __version__
    commit = ""
    if macos_dev_version:
        from packaging.version import Version

        from materials_data_studio.integrations.macos_release import release_version

        if sys.platform != "darwin":
            raise ValueError("macOS development builds require an Apple Silicon Mac")
        version = release_version(macos_dev_version)
        if "-dev." not in version or Version(version.split("-")[0]) < Version(__version__):
            raise ValueError("Use a development version X.Y.Z-dev.N with a base at least as new as the source")
        if macos_audit:
            if notary_profile or os.environ.get("MDS_MAC_SIGN_IDENTITY"):
                raise ValueError("The macOS development distribution policy uses ad hoc signing")
            if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
                raise ValueError("Build a release candidate from a clean checkout")
            commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    repository = None
    if sys.platform == "darwin":
        from materials_data_studio.integrations.macos_release import build_update_repository

        repository = build_update_repository()
    check_qt_runtime()
    output, work = output.resolve(), work.resolve()
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    dist = work / "dist"
    legal = work / "legal"
    run([sys.executable, "-m", "scripts.build_native_xrd"])
    run([sys.executable, "-m", "scripts.prepare_corresponding_sources"], timeout=1800)
    run([sys.executable, "-m", "scripts.collect_licenses", "--output", str(legal)])
    env = {**os.environ, "MDS_LEGAL_DIR": str(legal)}
    if sys.platform == "darwin":
        env["MDS_MAC_RELEASE_VERSION"] = version
    run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--workpath", str(work / "pyinstaller"), "--distpath", str(dist),
         "packaging/materials_data_studio.spec"],
        env=env,
    )
    folder = dist / ("Materials Data Studio.app" if sys.platform == "darwin" else "MaterialsDataStudio")
    executable = folder / ("Contents/MacOS/MaterialsDataStudio" if sys.platform == "darwin" else "MaterialsDataStudio")
    marker = "-swiftui" if swiftui else ""
    artifact = output / f"MaterialsDataStudio-v{version}{marker}-{target['suffix']}"
    if sys.platform == "darwin":
        identity = os.environ.get("MDS_MAC_SIGN_IDENTITY", "")
        if notary_profile and not identity:
            raise ValueError("Notarization requires MDS_MAC_SIGN_IDENTITY")
        run([sys.executable, "-m", "scripts.build_macos_workspace", str(folder)])
        if identity:
            run(["codesign", "--verify", "--deep", "--strict", str(folder)])
        notary_options = ["--keychain-profile", notary_profile, "--wait"]
        if keychain := os.environ.get("MDS_MAC_NOTARY_KEYCHAIN"):
            notary_options += ["--keychain", keychain]
        if notary_profile:
            upload = work / "notarization.zip"
            run(["ditto", "-c", "-k", "--keepParent", str(folder), str(upload)])
            run(["xcrun", "notarytool", "submit", str(upload), *notary_options], timeout=1800)
            run(["xcrun", "stapler", "staple", str(folder)])
        with tempfile.TemporaryDirectory(prefix="mds-dmg-", dir=work) as staging:
            image = Path(staging)
            # Preserve tickets and framework links without merging a previous build.
            run(["ditto", str(folder), str(image / folder.name)])
            (image / "Applications").symlink_to("/Applications", target_is_directory=True)
            run(["hdiutil", "create", "-ov", "-format", "UDZO", "-volname", "Materials Data Studio", "-srcfolder", str(image), str(artifact)])
        if identity:
            run(["codesign", "--sign", identity, "--timestamp", str(artifact)])
        if notary_profile:
            run(["xcrun", "notarytool", "submit", str(artifact), *notary_options], timeout=1800)
            run(["xcrun", "stapler", "staple", str(artifact)])
            run(["xcrun", "stapler", "validate", str(artifact)])
        verify_macos_image(artifact, folder.name, work, audit=macos_audit, version=version,
                           repository=repository, swiftui=swiftui)
    else:
        run_smoke_tests(executable, work)
        (folder / "INSTALL.txt").write_text(
            "Run ./MaterialsDataStudio from this directory. Keep the entire directory together.\n"
            "To add file associations and a launcher, run ./MaterialsDataStudio --register-file-types\n"
            "This registers MDS for your user without changing existing default applications.\n",
            encoding="utf-8",
        )
        with tarfile.open(artifact, "w:gz") as archive:
            archive.add(folder, arcname=folder.name)
    if warm_user_cache:
        prepare_user_cache(executable, work)
    checksum = artifact.with_name(artifact.name + ".sha256")
    checksum.write_text(f"{digest(artifact)}  {artifact.name}\n", encoding="utf-8")
    if commit:
        if (subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT)
                or subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip() != commit):
            raise ValueError("The checkout changed during the macOS development build")
        corresponding = output / f"MaterialsDataStudio-v{version}-CorrespondingSources.zip"
        run([sys.executable, "-m", "scripts.prepare_corresponding_sources", "--bundle-output", str(corresponding)], timeout=1800)
        audit = artifact.with_name(artifact.name + ".audit.tar.gz")
        record = {"version": version, "source_commit": commit,
                  "files": {p.name: digest(p) for p in (artifact, checksum, audit, corresponding)}}
        (output / "macos-development-build.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(artifact)
    return artifact


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "release_assets")
    parser.add_argument("--work", type=Path, default=ROOT / ".test-tmp/desktop-build")
    parser.add_argument("--notary-profile", default=os.environ.get("MDS_MAC_NOTARY_PROFILE", ""))
    parser.add_argument("--macos-dev-version", default="", help="Build macOS development version X.Y.Z-dev.N")
    parser.add_argument("--swiftui", action="store_true", help="Build the native Mac review workspace")
    parser.add_argument("--macos-audit", action="store_true", help="Save the mounted DMG contents for release auditing")
    parser.add_argument("--prepare-user-cache", action=argparse.BooleanOptionalAction,
                        default=not bool(os.environ.get("CI")),
                        help="Prepare this machine's user font cache (default: local builds only)")
    args = parser.parse_args()
    build(args.output, args.work, notary_profile=args.notary_profile, warm_user_cache=args.prepare_user_cache,
          macos_audit=args.macos_audit, macos_dev_version=args.macos_dev_version, swiftui=args.swiftui)


if __name__ == "__main__":
    main()
