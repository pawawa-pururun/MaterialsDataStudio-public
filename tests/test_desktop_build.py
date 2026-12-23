"""Native bundle gates must reject stale Qt and use the real Cocoa plugin."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from PySide6 import QtCore
from scripts import build_desktop


@pytest.mark.parametrize("version", ["6.8.3", "6.11.1"])
def test_build_rejects_qt_without_colorspace_fix(monkeypatch, version: str) -> None:
    monkeypatch.setattr(QtCore, "qVersion", lambda: version)
    with pytest.raises(RuntimeError, match=r"Qt >= 6\.11\.2.*uv sync --frozen"):
        build_desktop.check_qt_runtime()


def test_build_reports_fixed_qt_runtime(capsys) -> None:
    build_desktop.check_qt_runtime()
    assert f"Qt {QtCore.qVersion()}" in capsys.readouterr().out


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_smoke_uses_cocoa_only_for_mac(monkeypatch, tmp_path: Path, platform: str) -> None:
    calls = []

    def run(arguments, *, env, timeout):
        calls.append((arguments, env, timeout))
        Path(arguments[-1]).write_text("OK\n", encoding="utf-8")

    monkeypatch.setattr(build_desktop, "run", run)
    monkeypatch.setattr(build_desktop.sys, "platform", platform)
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    build_desktop.run_smoke_tests(tmp_path / "MaterialsDataStudio", tmp_path)
    assert [call[0][1] for call in calls] == (
        ["--packaging-smoke-test", "--native-gui-smoke-test"]
        if platform == "darwin" else ["--packaging-smoke-test"]
    )
    assert [call[1]["QT_QPA_PLATFORM"] for call in calls] == (
        ["offscreen", "cocoa"] if platform == "darwin" else ["offscreen"]
    )
    for _arguments, env, timeout in calls:
        assert Path(env["MDS_SETTINGS_DIRECTORY"]).is_relative_to(tmp_path)
        assert Path(env["MDS_RECOVERY_DIRECTORY"]).is_relative_to(tmp_path)
        assert Path(env["MPLCONFIGDIR"]).is_relative_to(tmp_path)
        assert env["MDS_MATPLOTLIB_CACHE_DIRECTORY"] == env["MPLCONFIGDIR"]
        assert timeout == 300


def test_native_crash_stops_build_and_prints_progress(monkeypatch, tmp_path: Path, capsys) -> None:
    def run(arguments, *, env, timeout):
        report = Path(arguments[-1])
        if arguments[1] == "--native-gui-smoke-test":
            report.write_text("RUNNING\nOpening Graph Editor\n", encoding="utf-8")
            raise subprocess.CalledProcessError(-5, arguments)
        report.write_text("OK\n", encoding="utf-8")

    monkeypatch.setattr(build_desktop, "run", run)
    monkeypatch.setattr(build_desktop.sys, "platform", "darwin")
    with pytest.raises(subprocess.CalledProcessError):
        build_desktop.run_smoke_tests(tmp_path / "MaterialsDataStudio", tmp_path)
    assert "Opening Graph Editor" in capsys.readouterr().err


@pytest.mark.parametrize("ci,option,expected", [
    (False, None, True), (True, None, False),
    (False, "--no-prepare-user-cache", False), (True, "--prepare-user-cache", True),
])
def test_only_local_builds_prepare_user_cache_by_default(monkeypatch, tmp_path: Path, ci, option, expected):
    seen = []
    monkeypatch.setenv("CI", "true" if ci else "")
    monkeypatch.setattr(build_desktop, "build", lambda *args, **kwargs: seen.append(kwargs))
    monkeypatch.setattr(build_desktop.sys, "argv", ["build_desktop.py", *([option] if option else [])])
    build_desktop.main()
    assert seen[0]["warm_user_cache"] is expected


def test_user_cache_is_prepared_by_the_built_executable(monkeypatch, tmp_path: Path):
    seen = []

    def run(arguments, *, timeout):
        seen.append(arguments)
        Path(arguments[-1]).write_text("OK\ncache_directory=prepared\n", encoding="utf-8")

    monkeypatch.setattr(build_desktop, "run", run)
    executable = tmp_path / "MDS.app/Contents/MacOS/MaterialsDataStudio"
    assert build_desktop.prepare_user_cache(executable, tmp_path)
    assert seen[0][:2] == [str(executable), "--prepare-runtime-cache"]


def test_user_cache_preparation_failure_is_visible(monkeypatch, tmp_path: Path, capsys):
    def run(arguments, *, timeout):
        Path(arguments[-1]).write_text("ERROR\nA persistent user font cache is unavailable\n", encoding="utf-8")
        raise subprocess.CalledProcessError(1, arguments)

    monkeypatch.setattr(build_desktop, "run", run)
    assert not build_desktop.prepare_user_cache(tmp_path / "MaterialsDataStudio", tmp_path)
    assert "persistent user font cache is unavailable" in capsys.readouterr().err


def test_development_build_rejected_on_linux(monkeypatch, tmp_path):
    monkeypatch.setattr(build_desktop.sys, "platform", "linux")
    monkeypatch.setattr(build_desktop.platform, "machine", lambda: "x86_64")
    with pytest.raises(ValueError, match="require an Apple Silicon Mac"):
        build_desktop.build(tmp_path / "output", tmp_path / "work", macos_dev_version="0.99.0-dev.1")


@pytest.mark.parametrize(("build_repository", "expected_owner"), [
    ("pawawa-pururun", "pawawa-pururun"),
    ("tanabe0719", "tanabe0719"),
    ("private-build", "tanabe0719"),
])
@pytest.mark.parametrize("swiftui", [False, True])
def test_macos_development_version_reaches_bundle_and_dmg(monkeypatch, tmp_path, build_repository, expected_owner, swiftui):
    monkeypatch.setattr(build_desktop.sys, "platform", "darwin")
    monkeypatch.setattr(build_desktop.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(build_desktop, "check_qt_runtime", lambda: None)
    monkeypatch.delenv("MDS_MAC_SIGN_IDENTITY", raising=False)
    monkeypatch.delenv("MDS_MAC_UPDATE_REPOSITORY", raising=False)
    monkeypatch.setenv("GITHUB_REPOSITORY", build_repository + "/MaterialsDataStudio-public")
    monkeypatch.setattr(Path, "symlink_to", lambda *_args, **_kwargs: None)
    version = "0.99.0-dev.10"
    output, work = tmp_path.resolve() / "output", tmp_path.resolve() / "work"
    built, verified = [], []

    def run(arguments, *, env=None, timeout=900):
        if "PyInstaller" in arguments:
            assert env is not None
            built.append(env["MDS_MAC_RELEASE_VERSION"])
        if arguments[:2] == ["hdiutil", "create"]:
            Path(arguments[-1]).write_bytes(b"synthetic dmg")

    def verify(artifact, app_name, build_work, *, audit, version, repository, swiftui):
        verified.append((artifact, app_name, build_work, audit, version, repository, swiftui))

    monkeypatch.setattr(build_desktop, "run", run)
    monkeypatch.setattr(build_desktop, "verify_macos_image", verify)
    artifact = build_desktop.build(output, work, macos_dev_version=version, warm_user_cache=False, swiftui=swiftui)
    marker = "-swiftui" if swiftui else ""
    expected = output / f"MaterialsDataStudio-v{version}{marker}-macos-arm64.dmg"
    assert artifact == expected
    assert built == [version]
    assert verified == [(expected, "Materials Data Studio.app", work, False, version,
                         expected_owner + "/MaterialsDataStudio-public", swiftui)]
    assert expected.with_name(expected.name + ".sha256").read_text().split() == [
        build_desktop.digest(expected), expected.name,
    ]


@pytest.mark.parametrize(("message", "failures", "delays"), [
    ("Resource temporarily unavailable", 2, [1, 2]),
    ("Resource temporarily unavailable", 6, [1, 2, 4, 8, 16]),
    ("image not recognized", 1, []),
])
def test_verified_dmg_mount_retries_only_transient_failures(monkeypatch, tmp_path, message, failures, delays):
    artifact = tmp_path / "release.dmg"
    mount = tmp_path / "mount"
    mount.mkdir()
    calls, sleeps = [], []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["check"] and kwargs["env"]["LC_ALL"] == "C"
        if len(calls) <= failures:
            raise subprocess.CalledProcessError(1, command, stderr=f"hdiutil: attach failed - {message}")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(build_desktop.time, "sleep", sleeps.append)
    if failures > len(delays):
        with pytest.raises(subprocess.CalledProcessError):
            build_desktop.attach_macos_image(artifact, mount)
    else:
        build_desktop.attach_macos_image(artifact, mount)
    assert sleeps == delays
    assert calls == [["hdiutil", "attach", "-readonly", "-nobrowse", "-verify",
                      "-mountpoint", str(mount), str(artifact)]] * (1 + len(delays))


def test_finder_declares_native_and_optional_measurement_handlers(tmp_path):
    from scripts.build_macos_workspace import register_documents

    info = {}
    register_documents(info, tmp_path)
    declarations = info["UTExportedTypeDeclarations"] + info["UTImportedTypeDeclarations"]
    extensions = {item["UTTypeIdentifier"]: item["UTTypeTagSpecification"]["public.filename-extension"]
                  for item in declarations}
    handlers = {extensions[item["LSItemContentTypes"][0]][0]: item for item in info["CFBundleDocumentTypes"]}
    assert set(handlers) == {"mdss", "mdsg", "xy", "ras", "rasx"}
    assert "mdsession" in extensions["org.kageyamalab.mds-session"]
    for suffix, handler in handlers.items():
        native = suffix in ("mdss", "mdsg")
        assert handler["LSHandlerRank"] == ("Owner" if native else "Alternate")
        assert handler["CFBundleTypeRole"] == ("Editor" if native else "Viewer")
        assert (tmp_path / handler["CFBundleTypeIconFile"]).read_bytes().startswith(b"icns")
