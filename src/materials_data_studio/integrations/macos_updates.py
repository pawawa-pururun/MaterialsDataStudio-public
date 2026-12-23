"""Consent-driven replacement of installed Apple Silicon application bundles."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import platform
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

import certifi
from packaging.version import Version

from materials_data_studio.integrations.macos_release import (
    BUNDLE_NAME,
    EXECUTABLE,
    OFFICIAL_REPOSITORY,
    VERSION_PATTERN,
    bundle_info,
    bundle_update_repository,
    bundle_version,
    dmg_name,
    release_version,
    update_repository,
)
from materials_data_studio.integrations.updates import InstallationRequired
from materials_data_studio.version import __version__

DOWNLOAD_PREFIX = "mds-macos-update-"
MAX_NOTES = 5000
PLAN_IDENTITY = ("repository", "version", "release_tag", "filename", "sha256", "size")
DMG_PATTERN = rf"MaterialsDataStudio-v({VERSION_PATTERN})-macos-arm64\.dmg"


def installed_bundle() -> Path:
    if sys.platform != "darwin" or not getattr(sys, "frozen", False) or platform.machine() != "arm64":
        raise InstallationRequired
    executable = Path(sys.executable).resolve()
    try:
        bundle = executable.parents[2]
        if (bundle.suffix != ".app" or bundle.is_relative_to("/Volumes") or "AppTranslocation" in bundle.parts
                or executable != bundle / EXECUTABLE or bundle_version(bundle) != __version__
                or not os.access(bundle.parent, os.W_OK | os.X_OK)):
            raise InstallationRequired
    except (OSError, ValueError, IndexError) as exc:
        raise InstallationRequired from exc
    return bundle


def validate_plan(plan: dict[str, Any]) -> dict[str, Any]:
    update_repository(plan.get("repository"))
    version = release_version(plan.get("version"))
    tag = plan.get("release_tag")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise ValueError("Invalid macOS release tag")
    host_version = release_version(tag[1:])
    if host_version != version and (
        "-dev." in host_version or "-dev." in version or Version(host_version) <= Version(version)
    ):
        raise ValueError("Invalid archived macOS release")
    if plan.get("filename") != dmg_name(version):
        raise ValueError("Invalid macOS update package")
    if not isinstance(plan.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", plan["sha256"]):
        raise ValueError("Missing macOS update SHA-256")
    if type(plan.get("size")) is not int or not 0 < plan["size"] < 2 * 1024**3:
        raise ValueError("Invalid macOS update size")
    if not isinstance(plan.get("notes", ""), str) or len(plan.get("notes", "")) > MAX_NOTES:
        raise ValueError("Invalid macOS release notes")
    return plan


class GitHubRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or parsed.netloc not in {
            "github.com", "api.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
        }:
            raise ValueError("Unexpected update redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def github_open(url: str, *, api: bool = False):
    headers = {"User-Agent": "MaterialsDataStudio-macOS-updates"}
    if api:
        headers["Accept"] = "application/vnd.github+json"
    # A frozen Python may have no system CA path on the machine that runs it.
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return build_opener(GitHubRedirects(), HTTPSHandler(context=context)).open(Request(url, headers=headers), timeout=30)


def get_release_json(url: str) -> Any:
    with github_open(url, api=True) as response:
        limit = 16 * 1024**2
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("macOS release response too large")
        return json.loads(data)


def release_plans(release: dict[str, Any], repository: str):
    tag = release.get("tag_name", "")
    if release.get("draft") is not False or not isinstance(tag, str) or not tag.startswith("v"):
        return
    try:
        host_version = release_version(tag[1:])
    except ValueError:
        return
    if release.get("prerelease") is not ("-dev." in host_version):
        return
    body = release.get("body")
    for asset in release.get("assets", []):
        name, digest = asset.get("name"), asset.get("digest")
        if not isinstance(name, str) or not isinstance(digest, str) or not digest.startswith("sha256:"):
            continue
        match = re.fullmatch(DMG_PATTERN, name, re.ASCII)
        if match is None or asset.get("state") != "uploaded":
            continue
        version = match[1]
        plan = {"repository": repository, "version": version, "release_tag": tag, "filename": name,
                "sha256": digest.removeprefix("sha256:"), "size": asset.get("size"),
                "notes": body[:MAX_NOTES] if version == host_version and isinstance(body, str) else ""}
        try:
            yield validate_plan(plan)
        except ValueError:
            continue


def is_official_upgrade(plan: dict[str, Any]) -> bool:
    version = Version(plan["version"])
    return (plan["release_tag"] == "v" + plan["version"] and not version.is_prerelease
            and version > Version(__version__))


def check(repository: str | None = None) -> dict[str, Any]:
    if repository is not None:
        update_repository(repository)
    try:
        bundle = installed_bundle()
    except InstallationRequired:
        return {"supported": False, "plans": []}
    repository = repository if repository is not None else bundle_update_repository(bundle)
    endpoint = f"https://api.github.com/repos/{repository}/releases"
    if repository == OFFICIAL_REPOSITORY:
        release = get_release_json(f"{endpoint}/latest")
        if not isinstance(release, dict):
            raise ValueError("Invalid macOS release")
        candidates = [plan for plan in release_plans(release, repository)
                      if is_official_upgrade(plan)]
        return {"supported": True, "plans": candidates, "repository": repository,
                "installedRepository": bundle_update_repository(bundle)}
    plans: dict[str, dict[str, Any]] = {}
    # Read all pages so addressable releases are selectable and stable is picked by version.
    for page in range(1, 21):
        releases = get_release_json(f"{endpoint}?per_page=30&page={page}")
        if not isinstance(releases, list):
            raise ValueError("Invalid macOS release list")
        for release in releases:
            for plan in release_plans(release, repository):
                current = plans.get(plan["version"])
                if current is None or current["release_tag"] != "v" + current["version"]:
                    plans[plan["version"]] = plan
        if len(releases) < 30:
            break
    else:
        raise ValueError("macOS release catalog exceeds the supported size")
    ordered = sorted(plans.values(), key=lambda plan: Version(plan["version"]), reverse=True)
    # Keep the worker message bounded even with long or non-ASCII release notes.
    budget = 64_000
    for plan in ordered:
        plan["notes"] = plan["notes"][:budget]
        budget -= len(plan["notes"])
    return {"supported": True, "plans": ordered, "repository": repository,
            "installedRepository": bundle_update_repository(bundle)}


def download_folder(value: str) -> Path:
    path = Path(value)
    if path.parent.resolve() != Path(tempfile.gettempdir()).resolve() or not re.fullmatch(
        DOWNLOAD_PREFIX + r"[a-z0-9_]{8}", path.name
    ):
        raise ValueError("Invalid macOS update staging location")
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Invalid macOS update staging permissions")
    return path


def download(plan: dict[str, Any], progress) -> dict[str, Any]:
    bundle = installed_bundle()
    folder = download_folder(plan["folder"])
    selected = validate_plan(plan)
    repository = selected["repository"]
    if repository == OFFICIAL_REPOSITORY and not is_official_upgrade(selected):
        raise ValueError("Expected a newer stable macOS release")
    if selected["version"] == __version__ and repository == bundle_update_repository(bundle):
        raise ValueError("Requested macOS release is already installed")
    endpoint = f"https://api.github.com/repos/{repository}/releases/tags"
    versioned_release = get_release_json(f"{endpoint}/{selected['release_tag']}")
    actual = next((p for p in release_plans(versioned_release, repository) if p["version"] == selected["version"]), None)
    if actual is None or any(actual[key] != selected[key] for key in PLAN_IDENTITY):
        raise ValueError("macOS release changed; check again")
    url = f"https://github.com/{repository}/releases/download/{actual['release_tag']}/{actual['filename']}"
    downloaded, last_percent = 0, -1
    digest = hashlib.sha256()
    with github_open(url) as response, (folder / actual["filename"]).open("xb") as stream:
        while chunk := response.read(1024 * 1024):
            downloaded += len(chunk)
            if downloaded > actual["size"]:
                raise ValueError("Unexpected macOS update size")
            digest.update(chunk)
            stream.write(chunk)
            percent = downloaded * 100 // actual["size"]
            if percent != last_percent:
                progress(percent)
                last_percent = percent
    if downloaded != actual["size"] or digest.hexdigest() != actual["sha256"]:
        raise ValueError("macOS update checksum mismatch")
    (folder / "release.json").write_text(json.dumps({key: actual[key] for key in PLAN_IDENTITY}), encoding="utf-8")
    return {"ready": True}


def other_instances_running() -> bool:
    import psutil

    executable = Path(sys.executable).resolve()
    for process in psutil.process_iter():
        if process.pid == os.getpid():
            continue
        with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
            other = process.exe()
            if other and Path(other).resolve() == executable:
                return True
    return False


def downloaded_plan(folder: Path) -> dict[str, Any]:
    return validate_plan(json.loads((folder / "release.json").read_text(encoding="utf-8")))


def arm_restart(plan: dict[str, Any], restart_args: list[str], folder: Path) -> None:
    installed_bundle()
    recorded = downloaded_plan(download_folder(str(folder)))
    if any(recorded[key] != plan[key] for key in PLAN_IDENTITY):
        raise ValueError("Downloaded macOS update does not match the selected release")
    subprocess.Popen(
        [sys.executable, "--mds-macos-update-apply", str(folder), str(os.getpid()), *restart_args],
        start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def native(arguments: list[str], *, timeout: int = 180) -> str:
    result = subprocess.run(arguments, capture_output=True, text=True, check=True, timeout=timeout)
    return result.stdout + result.stderr


@contextmanager
def mounted_image(image: Path, folder: Path):
    mount = folder / "image"
    mount.mkdir()
    native(["/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-verify", "-mountpoint", str(mount), str(image)])
    try:
        yield mount
    finally:
        native(["/usr/bin/hdiutil", "detach", str(mount)])


def verify_bundle(bundle: Path, source: Path, version: str, repository: str) -> None:
    if bundle.is_symlink() or not (bundle / EXECUTABLE).is_file() or bundle_version(bundle) != version:
        raise ValueError("Unexpected macOS update bundle")
    if bundle_info(source).get("CFBundleExecutable") == "MDSWorkspace" and (
        bundle_info(bundle).get("CFBundleExecutable") != "MDSWorkspace"
        or bundle_update_repository(bundle) != update_repository(repository)
    ):
        raise ValueError("Unexpected native application or update channel")
    if bundle_info(source).get("CFBundleExecutable") == "MDSWorkspace":
        from materials_data_studio.integrations.macos_release import verify_native_contents
        verify_native_contents(bundle)
    native(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(bundle)])
    signature = native(["/usr/bin/codesign", "-d", "--verbose=4", str(source)])
    signer = re.search(r"(?m)^TeamIdentifier=([A-Z0-9]{10})$", signature)
    if signer:
        requirement = native(["/usr/bin/codesign", "-d", "-r-", str(source)]).partition("designated => ")[2].strip()
        if not requirement:
            raise ValueError("Missing installed application signing requirement")
        native(["/usr/bin/codesign", "--verify", "-R=" + requirement, str(bundle)])


def swap_bundles(bundle: Path, staged: Path) -> None:
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(os.fsencode(bundle), os.fsencode(staged), 0x00000002):  # RENAME_SWAP
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


def relaunch(bundle: Path, restart_args: list[str]) -> None:
    native(["/usr/bin/open", "-n", str(bundle), "--args", *restart_args], timeout=30)


def install(bundle: Path, folder: Path, plan: dict[str, Any], restart_args: list[str]) -> None:
    image = folder / plan["filename"]
    with image.open("rb") as stream:
        if image.stat().st_size != plan["size"] or hashlib.file_digest(stream, "sha256").hexdigest() != plan["sha256"]:
            raise ValueError("Downloaded macOS update is invalid")
    stage = Path(tempfile.mkdtemp(prefix=".mds-replacement-", dir=bundle.parent))
    swapped = False
    try:
        replacement = stage / BUNDLE_NAME
        with mounted_image(image, folder) as mount:
            source = mount / BUNDLE_NAME
            if source.is_symlink() or not source.is_dir():
                raise ValueError("Unexpected macOS disk image layout")
            native(["/usr/bin/ditto", str(source), str(replacement)])
        verify_bundle(replacement, bundle, plan["version"], plan["repository"])
        if other_instances_running():
            raise InstallationRequired("Another instance started while staging the update")
        swap_bundles(bundle, replacement)
        swapped = True
        try:
            relaunch(bundle, restart_args)
        except Exception:
            swap_bundles(bundle, replacement)
            swapped = False
            raise
        swapped = False
    finally:
        # If restoring the old bundle failed, keep that copy available in the staging directory.
        if not swapped:
            shutil.rmtree(stage, ignore_errors=True)


def apply_main(args: list[str]) -> int:
    if len(args) < 2 or args[2:] not in ([], ["--restore-workspaces"], ["--welcome"]):
        return 2
    try:
        bundle = installed_bundle()
        folder = download_folder(args[0])
        owner = int(args[1])
        if owner <= 1 or os.getppid() not in (owner, 1):
            return 2
    except (OSError, ValueError, InstallationRequired):
        return 2
    exited = False
    try:
        deadline = time.monotonic() + 120
        while os.getppid() == owner and time.monotonic() < deadline:
            time.sleep(0.2)
        exited = os.getppid() != owner
        if not exited:
            raise TimeoutError("Application did not exit")
        plan = downloaded_plan(folder)
        if plan["repository"] == OFFICIAL_REPOSITORY and not is_official_upgrade(plan):
            raise ValueError("Expected a newer stable macOS release")
        if plan["version"] == __version__ and plan["repository"] == bundle_update_repository(bundle):
            raise ValueError("Requested macOS release is already installed")
        if other_instances_running():
            raise InstallationRequired("Another instance is using the application")
        install(bundle, folder, plan, args[2:])
        return 0
    except Exception:
        if exited:
            with suppress(Exception):
                if not other_instances_running():
                    relaunch(bundle, args[2:])
        with suppress(Exception):
            native(["/usr/bin/osascript", "-e", 'display alert "Materials Data Studio" message '
                    '"Could not install the update. Check the app folder permissions or install from the DMG.\\n'
                    'アップデートを適用できませんでした。アプリのフォルダの権限を確認するか、DMGからインストールしてください。"'],
                   timeout=120)
        return 1
    finally:
        # Never recursively remove a still-mounted image on detach failure.
        if not os.path.ismount(folder / "image"):
            shutil.rmtree(folder, ignore_errors=True)
