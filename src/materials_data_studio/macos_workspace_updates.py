"""Manual, consent-based updates for the native workspace."""

from __future__ import annotations

import shutil
import tempfile
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any

from packaging.version import Version

from materials_data_studio.integrations import macos_updates as backend
from materials_data_studio.integrations.macos_release import (
    NATIVE_MARKER,
    OFFICIAL_REPOSITORY,
    UPDATE_REPOSITORIES,
    application_update_repository,
    update_repository,
)
from materials_data_studio.version import __version__


class WorkspaceUpdates:
    """Keep the verified plan and staging path inside the worker, never in UI requests."""

    def __init__(self) -> None:
        self.status = "idle"
        self.repository: str | None = application_update_repository()
        self.destination: Path | None = None
        self.catalog: dict[str, dict[str, Any]] = {}
        self.plan: dict[str, Any] | None = None
        self.folder: Path | None = None
        self.progress = 0
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mac-update")
        self.job: Future | None = None

    def snapshot(self) -> dict[str, Any]:
        return {"status": self.status, "current": __version__, "progress": self.progress,
                "repositories": list(UPDATE_REPOSITORIES), "repository": self.repository,
                "versions": list(self.catalog),
                "manual": bool(self.plan and NATIVE_MARKER not in self.plan.get("notes", "")),
                "version": self.plan["version"] if self.plan else None,
                "size": self.plan["size"] if self.plan else None}

    def _discard(self) -> None:
        if self.folder is not None:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None

    def close(self) -> None:
        self.pool.shutdown(wait=True)
        self._discard()

    def _progress(self, value: int) -> None:
        self.progress = value

    def _finish(self) -> None:
        if self.job is None or not self.job.done():
            return
        job, self.job = self.job, None
        try:
            result = job.result()
            if self.status == "checking":
                if not result["supported"]:
                    self.status = "unsupported"
                    return
                current = Version(__version__)
                self.repository = result.get("repository", self.repository)
                self.catalog = {p["version"]: p for p in result["plans"]
                                if p.get("repository") == self.repository
                                and (p["version"] != __version__ or self.repository != result.get("installedRepository"))}
                # Older and development releases require an explicit selection.
                self.plan = next((p for p in self.catalog.values()
                                  if (self.repository == OFFICIAL_REPOSITORY or NATIVE_MARKER in p.get("notes", ""))
                                  and Version(p["version"]) > current
                                  and (current.is_prerelease or not Version(p["version"]).is_prerelease)), None)
                self.status = "available" if self.plan else "current"
            elif result.get("ready") is True:
                if self.destination is not None:
                    self._discard()
                    self.status = "saved"
                else:
                    self.status = "ready"
            else:
                raise ValueError("Incomplete update")
        except Exception:
            # Do not expose staging paths or signed download URLs.
            self._discard()
            self.status = "failed"

    def _download(self, plan: dict, destination: Path | None) -> dict:
        result = backend.download(plan, self._progress)
        if destination is not None and result.get("ready") is True:
            image = Path(plan["folder"]) / plan["filename"]
            # Publish only a complete copy and never replace an existing file.
            with tempfile.TemporaryDirectory(dir=destination) as directory:
                staged = Path(directory) / image.name
                shutil.copyfile(image, staged)
                (destination / image.name).hardlink_to(staged)
        return result

    def act(self, action: str, *, confirmed: bool = False, unsaved: bool = False,
            repository: str | None = None, version: str | None = None, destination: str | None = None) -> None:
        if action == "poll":
            self._finish()
            return
        if self.job is not None or self.status == "restarting":
            raise ValueError("An update is already in progress.")
        if action == "select":
            if not version or version not in self.catalog or repository != self.repository:
                raise ValueError("Choose a version from the current update source.")
            self._discard()
            self.plan = self.catalog[version]
            self.status = "available"
            self.progress = 0
        elif action == "check":
            self.repository = update_repository(repository) if repository is not None else None
            self.catalog.clear()
            self._discard()
            self.plan = None
            self.progress = 0
            self.status = "checking"
            self.job = self.pool.submit(backend.check, repository) if repository else self.pool.submit(backend.check)
        elif action == "download" and self.status == "available" and self.plan and confirmed:
            self.destination = None
            if NATIVE_MARKER not in self.plan.get("notes", ""):
                if not destination or not Path(destination).is_dir():
                    raise ValueError("Choose a folder for the verified disk image.")
                self.destination = Path(destination)
            self.folder = Path(tempfile.mkdtemp(prefix=backend.DOWNLOAD_PREFIX))
            self.status = "downloading"
            self.job = self.pool.submit(self._download, {**self.plan, "folder": str(self.folder)}, self.destination)
        elif action == "install" and self.status == "ready" and self.plan and self.folder and confirmed:
            if unsaved or backend.other_instances_running():
                raise ValueError("Save all documents and close other instances before updating.")
            backend.arm_restart(self.plan, [], self.folder)
            self.folder = None  # The installer owns the verified copy until it exits.
            self.status = "restarting"
        else:
            raise ValueError("Check for updates and confirm each step first.")
