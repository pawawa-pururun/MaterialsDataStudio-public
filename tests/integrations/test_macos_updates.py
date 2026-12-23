"""Release identity, pinned downloads, and the native macOS bundle replacement."""
from __future__ import annotations

import hashlib
import io
import plistlib
import sys
from pathlib import Path

import pytest

from materials_data_studio.integrations import macos_release, macos_updates


def published(version, *assets, draft=False, prerelease=False):
    return {
        "tag_name": "v" + version, "draft": draft, "prerelease": prerelease,
        "body": "## English\nTest\n## 日本語\n合成データ", "assets": list(assets),
    }


def image_asset(version, payload=b"test dmg"):
    return {
        "name": macos_release.dmg_name(version), "state": "uploaded", "size": len(payload),
        "digest": "sha256:" + hashlib.sha256(payload).hexdigest(),
    }


def test_catalog_offers_development_and_retained_stable_versions(monkeypatch):
    monkeypatch.setattr(macos_updates, "bundle_update_repository", lambda _: macos_release.FORK_REPOSITORY)
    monkeypatch.setattr(macos_updates, "installed_bundle", lambda: Path("/Applications/Test.app"))
    monkeypatch.setattr(macos_updates, "get_release_json", lambda _url: [
        published("0.20.0", image_asset("0.20.0"), image_asset("0.19.0")),
        published("0.21.0-dev.2", image_asset("0.21.0-dev.2"), prerelease=True),
        published("0.21.0-dev.10", image_asset("0.21.0-dev.10"), prerelease=True),
        published("0.22.0", image_asset("0.22.0"), draft=True),
        published("0.23.0", {"name": "MaterialsDataStudio-v0.23.0-Setup.exe"}),
        published("0.24.0", image_asset("0.24.0"), prerelease=True),
        published("0.25.0-dev.1", image_asset("0.25.0-dev.1")),
        published("0.26.0", {**image_asset("0.26.0"), "digest": None}),
    ])
    result = macos_updates.check(macos_release.FORK_REPOSITORY)
    assert result["supported"]
    assert [p["version"] for p in result["plans"]] == ["0.21.0-dev.10", "0.21.0-dev.2", "0.20.0", "0.19.0"]
    assert result["plans"][-1]["release_tag"] == "v0.20.0"
    assert result["plans"][-1]["notes"] == ""


@pytest.mark.parametrize(("key", "value"), [
    ("filename", "../app.dmg"),
    ("repository", "someone/MaterialsDataStudio-public"),
    ("version", "0.18.1-beta"),
    ("release_tag", "../release"),
    ("release_tag", "v99.0.0-dev.1"),
    ("sha256", ""),
    ("size", True),
])
def test_reject_invalid_bundle_download_identity(key, value):
    plan = next(macos_updates.release_plans(published("0.18.1", image_asset("0.18.1")), macos_release.OFFICIAL_REPOSITORY))
    plan[key] = value
    with pytest.raises(ValueError):
        macos_updates.validate_plan(plan)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX staging permissions")
@pytest.mark.parametrize("installed_version", ["0.21.0-dev.1", "0.19.0"])
def test_downloads_the_pinned_version_and_repository(monkeypatch, tmp_path, installed_version):
    payload = b"test dmg"
    release = published("0.20.0", image_asset("0.19.0", payload))
    plan = next(macos_updates.release_plans(release, macos_release.FORK_REPOSITORY))
    app = tmp_path / macos_release.BUNDLE_NAME
    fake_bundle(app, installed_version, macos_release.OFFICIAL_REPOSITORY)
    monkeypatch.setattr(macos_updates, "__version__", installed_version)
    monkeypatch.setattr(macos_updates, "installed_bundle", lambda: app)
    monkeypatch.setattr(macos_updates.tempfile, "gettempdir", lambda: str(tmp_path))
    folder = tmp_path / (macos_updates.DOWNLOAD_PREFIX + "test_dmg")
    folder.mkdir(mode=0o700)
    calls, progress = [], []

    def metadata(url):
        calls.append(url)
        return release

    def data(url):
        calls.append(url)
        return io.BytesIO(payload)

    monkeypatch.setattr(macos_updates, "get_release_json", metadata)
    monkeypatch.setattr(macos_updates, "github_open", data)
    assert macos_updates.download({**plan, "folder": str(folder)}, progress.append) == {"ready": True}
    assert calls == [
        f"https://api.github.com/repos/{macos_release.FORK_REPOSITORY}/releases/tags/v0.20.0",
        f"https://github.com/{macos_release.FORK_REPOSITORY}/releases/download/v0.20.0/" + macos_release.dmg_name("0.19.0"),
    ]
    assert (folder / plan["filename"]).read_bytes() == payload
    downloaded = macos_updates.downloaded_plan(folder)
    assert downloaded["version"] == "0.19.0"
    assert downloaded["repository"] == macos_release.FORK_REPOSITORY
    with pytest.raises(ValueError, match="does not match"):
        macos_updates.arm_restart({**plan, "repository": macos_release.OFFICIAL_REPOSITORY}, [], folder)
    assert progress == [100]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX staging permissions")
@pytest.mark.parametrize("changed_metadata", [False, True])
def test_download_refuses_modified_package(monkeypatch, tmp_path, changed_metadata):
    release = published("0.19.0", image_asset("0.19.0"))
    plan = next(macos_updates.release_plans(release, macos_release.FORK_REPOSITORY))
    monkeypatch.setattr(macos_updates, "installed_bundle", lambda: Path("/Applications/Test.app"))
    monkeypatch.setattr(macos_updates.tempfile, "gettempdir", lambda: str(tmp_path))
    folder = tmp_path / (macos_updates.DOWNLOAD_PREFIX + "test_dmg")
    folder.mkdir(mode=0o700)
    response = published("0.19.0", image_asset("0.19.0", b"test bad")) if changed_metadata else release
    monkeypatch.setattr(macos_updates, "get_release_json", lambda _url: response)
    monkeypatch.setattr(macos_updates, "github_open", lambda _url: io.BytesIO(b"test bad"))
    with pytest.raises(ValueError, match=r"changed|checksum"):
        macos_updates.download({**plan, "folder": str(folder)}, lambda _percent: None)
    assert not (folder / "release.json").exists()


def fake_bundle(bundle, version, repository=None):
    executable = bundle / macos_release.EXECUTABLE
    executable.parent.mkdir(parents=True)
    info = {
        "CFBundleIdentifier": macos_release.BUNDLE_ID, "CFBundleExecutable": executable.name,
        "CFBundleShortVersionString": version.split("-")[0], "CFBundleVersion": "1",
        "CFBundlePackageType": "APPL", macos_release.VERSION_KEY: version,
    }
    if repository is not None:
        info[macos_release.UPDATE_REPOSITORY_KEY] = repository
    (bundle / "Contents/Info.plist").write_bytes(plistlib.dumps(info))
    return executable


def test_bundle_identity_falls_back_to_legacy_stable(tmp_path):
    app = tmp_path / macos_release.BUNDLE_NAME
    fake_bundle(app, "0.17.4")
    plist = app / "Contents/Info.plist"
    info = plistlib.loads(plist.read_bytes())
    del info[macos_release.VERSION_KEY]
    plist.write_bytes(plistlib.dumps(info))
    assert macos_release.bundle_version(app) == "0.17.4"
    assert macos_release.bundle_update_repository(app) == macos_release.OFFICIAL_REPOSITORY


def test_update_catalog_uses_bundle_repository_and_explicit_override(monkeypatch, tmp_path):
    app = tmp_path / macos_release.BUNDLE_NAME
    fake_bundle(app, "0.20.0-dev.1", macos_release.FORK_REPOSITORY)
    monkeypatch.setattr(macos_updates, "installed_bundle", lambda: app)
    endpoints = []

    def releases(url):
        endpoints.append(url)
        if url.startswith(f"https://api.github.com/repos/{macos_release.FORK_REPOSITORY}/"):
            return [published("0.20.1-dev.1", image_asset("0.20.1-dev.1"), prerelease=True)]
        assert url.endswith("/releases/latest")
        return published("0.20.1", image_asset("0.20.1"), image_asset("0.20.0"))

    monkeypatch.setattr(macos_updates, "get_release_json", releases)
    fork = macos_updates.check()["plans"]
    official = macos_updates.check(macos_release.OFFICIAL_REPOSITORY)["plans"]
    assert [(p["repository"], p["version"]) for p in fork] == [(macos_release.FORK_REPOSITORY, "0.20.1-dev.1")]
    assert [(p["repository"], p["version"]) for p in official] == [(macos_release.OFFICIAL_REPOSITORY, "0.20.1")]
    with pytest.raises(ValueError, match="repository"):
        macos_updates.check("https://example.com")
    assert len(endpoints) == 2


@pytest.mark.skipif(sys.platform != "darwin", reason="Native macOS disk image and atomic swap")
@pytest.mark.parametrize("launch_fails", [False, True])
def test_native_mount_verify_swap_and_restore(monkeypatch, tmp_path, launch_fails):
    old_version = "0.21.1-dev.2"
    target_version = "0.20.0"
    bundle = tmp_path / "Installed Materials Data Studio.app"
    source = tmp_path / "payload"
    incoming = source / macos_release.BUNDLE_NAME
    for app, version in ((bundle, old_version), (incoming, target_version)):
        executable = fake_bundle(app, version)
        code = tmp_path / "test.c"
        code.write_text("int main(void) { return 0; }\n", encoding="ascii")
        macos_updates.native(["/usr/bin/clang", str(code), "-o", str(executable)])
        macos_updates.native(["/usr/bin/codesign", "--force", "--sign", "-", str(app)])
    folder = tmp_path / "download"
    folder.mkdir()
    dmg = folder / macos_release.dmg_name(target_version)
    macos_updates.native(["/usr/bin/hdiutil", "create", "-format", "UDZO", "-srcfolder", str(source), str(dmg)])
    plan = next(macos_updates.release_plans(
        published(target_version, image_asset(target_version, dmg.read_bytes())), macos_release.OFFICIAL_REPOSITORY,
    ))

    def relaunch(app, args):
        assert args == ["--welcome"]
        assert macos_release.bundle_version(app) == target_version
        if launch_fails:
            raise OSError("simulated relaunch failure")

    monkeypatch.setattr(macos_updates, "relaunch", relaunch)
    monkeypatch.setattr(macos_updates, "other_instances_running", lambda: False)
    if launch_fails:
        with pytest.raises(OSError, match="relaunch"):
            macos_updates.install(bundle, folder, plan, ["--welcome"])
    else:
        macos_updates.install(bundle, folder, plan, ["--welcome"])
    assert macos_release.bundle_version(bundle) == (old_version if launch_fails else target_version)
    assert not list(tmp_path.glob(".mds-replacement-*"))


def test_native_bundle_requires_swiftui_and_offscreen_renderer(tmp_path):
    app = tmp_path / macos_release.BUNDLE_NAME
    worker = fake_bundle(app, "0.17.4")
    worker.touch()
    with pytest.raises(ValueError, match="SwiftUI"):
        macos_release.verify_native_contents(app)
    plist = app / "Contents/Info.plist"
    info = plistlib.loads(plist.read_bytes())
    info["CFBundleExecutable"] = "MDSWorkspace"
    worker.with_name("MDSWorkspace").touch()
    plist.write_bytes(plistlib.dumps(info))
    with pytest.raises(ValueError, match="offscreen"):
        macos_release.verify_native_contents(app)
    plugin = app / "Contents/Frameworks/PySide6/Qt/plugins/platforms/libqoffscreen.dylib"
    plugin.parent.mkdir(parents=True)
    plugin.touch()
    macos_release.verify_native_contents(app)
    worker.unlink()
    with pytest.raises(ValueError, match="worker"):
        macos_release.verify_native_contents(app)


def finish_update(service):
    assert service.job is not None
    import concurrent.futures
    concurrent.futures.wait([service.job], timeout=5)
    service.act("poll")
    assert service.job is None


def test_workspace_update_requires_consent_and_a_clean_document(monkeypatch):
    from materials_data_studio import macos_workspace_updates as updates

    monkeypatch.setattr(updates, "__version__", "0.17.5-dev.9")
    plans = [{"version": "0.17.6", "notes": "Older UI", "size": 4},
             {"version": "0.17.5-dev.10", "notes": macos_release.NATIVE_MARKER, "size": 4}]
    monkeypatch.setattr(macos_updates, "check", lambda: {"supported": True, "plans": plans})
    armed = []
    monkeypatch.setattr(macos_updates, "arm_restart", lambda *args: armed.append(args))
    monkeypatch.setattr(macos_updates, "other_instances_running", lambda: False)

    def download(plan, progress):
        assert plan["version"] == plans[1]["version"]
        progress(100)
        return {"ready": True}

    monkeypatch.setattr(macos_updates, "download", download)
    service = updates.WorkspaceUpdates()
    try:
        service.act("check")
        finish_update(service)
        assert service.snapshot()["version"] == "0.17.5-dev.10"
        with pytest.raises(ValueError):
            service.act("download")
        service.act("download", confirmed=True)
        finish_update(service)
        assert service.status == "ready" and service.progress == 100
        with pytest.raises(ValueError):
            service.act("install")
        with pytest.raises(ValueError, match="Save"):
            service.act("install", confirmed=True, unsaved=True)
        assert not armed
        folder = service.folder
        assert folder is not None
        service.act("install", confirmed=True)
        assert armed == [(plans[1], [], folder)] and service.status == "restarting"
        folder.rmdir()
    finally:
        service.close()


def test_workspace_updates_skip_old_and_development_builds(monkeypatch):
    from materials_data_studio import macos_workspace_updates as updates

    monkeypatch.setattr(updates, "__version__", "0.17.5")
    plans = [{"version": version, "notes": macos_release.NATIVE_MARKER, "size": 4}
             for version in ("0.17.6-dev.1", "0.17.5", "0.17.4")]
    service = updates.WorkspaceUpdates()
    try:
        for supported, status in [(True, "current"), (False, "unsupported")]:
            monkeypatch.setattr(macos_updates, "check", lambda supported=supported: {"supported": supported, "plans": plans})
            service.act("check")
            finish_update(service)
            assert service.status == status and service.plan is None

        def broken():
            raise OSError("private staging path")
        monkeypatch.setattr(macos_updates, "check", broken)
        service.act("check")
        finish_update(service)
        assert service.status == "failed" and "private" not in str(service.snapshot())
    finally:
        service.close()


def test_native_version_picker_keeps_manual_images_out_of_installer(monkeypatch, tmp_path):
    from materials_data_studio import macos_workspace_updates as updates

    official, fork = macos_release.UPDATE_REPOSITORIES
    monkeypatch.setattr(updates, "__version__", "0.19.0")

    def check(repository):
        return {"supported": True, "repository": repository, "installedRepository": fork,
                "plans": [{"version": "0.18.2", "repository": repository, "size": 4,
                           "filename": "release.dmg", "notes": macos_release.NATIVE_MARKER if repository == fork else ""}]}

    def download(plan, progress):
        (Path(plan["folder"]) / plan["filename"]).write_bytes(b"test")
        return {"ready": True}

    monkeypatch.setattr(macos_updates, "check", check)
    monkeypatch.setattr(macos_updates, "download", download)
    service = updates.WorkspaceUpdates()
    try:
        for repository in (fork, official):
            service.act("check", repository=repository)
            finish_update(service)
            assert service.plan is None and service.snapshot()["versions"] == ["0.18.2"]
            service.act("select", repository=repository, version="0.18.2")
            assert service.snapshot()["manual"] == (repository == official)
        with pytest.raises(ValueError):
            service.act("select", repository=fork, version="0.18.2")
        with pytest.raises(ValueError):
            service.act("download", confirmed=True)
        service.act("download", confirmed=True, destination=str(tmp_path))
        finish_update(service)
        assert service.status == "saved" and (tmp_path / "release.dmg").read_bytes() == b"test"
        with pytest.raises(ValueError):
            service.act("install", confirmed=True)
    finally:
        service.close()

@pytest.mark.parametrize("version", ["0.20.0", "0.19.0", "0.21.0-dev.1"])
def test_official_mac_update_requires_newer_stable(monkeypatch, version):
    monkeypatch.setattr(macos_updates, "__version__", "0.20.0")
    monkeypatch.setattr(macos_updates, "installed_bundle", lambda: Path("/Applications/Test.app"))
    monkeypatch.setattr(macos_updates, "bundle_update_repository", lambda _: macos_release.OFFICIAL_REPOSITORY)
    release = published(version, image_asset(version), prerelease="-dev." in version)
    monkeypatch.setattr(macos_updates, "get_release_json", lambda _: release)
    assert macos_updates.check()["plans"] == []
