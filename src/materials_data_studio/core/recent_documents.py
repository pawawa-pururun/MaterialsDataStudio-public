"""Local history for both workspaces, with migration from session-only entries."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from materials_data_studio.core.settings import create_settings
from materials_data_studio.core.startup_routing import DOCUMENT_SUFFIXES

SETTING = "workspaces/recent"


def path_key(path: Path) -> str:
    # No stat/resolve at startup: network and cloud locations can block.
    return os.path.normcase(os.path.abspath(path))


@dataclass(frozen=True)
class RecentDocument:
    path: str
    accessed: str = ""
    pinned: bool = False


def recent_documents() -> list[RecentDocument]:
    settings = create_settings()
    try:
        stored = json.loads(str(settings.value(SETTING, "null")))
    except ValueError:
        stored = None
    if not isinstance(stored, list):
        legacy = settings.value("workspace/recent", [])
        stored = [{"path": path} for path in legacy] if isinstance(legacy, list) else []
    items = {}
    for entry in stored:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            continue
        path = Path(entry["path"])
        if path.is_absolute() and path.suffix.lower() in DOCUMENT_SUFFIXES:
            items.setdefault(path_key(path), RecentDocument(str(path), str(entry.get("accessed", "")), entry.get("pinned") is True))
    return sorted(items.values(), key=lambda entry: (entry.pinned, entry.accessed), reverse=True)


def _save(items: list[RecentDocument]) -> None:
    pinned = [entry for entry in items if entry.pinned]
    unpinned = [entry for entry in items if not entry.pinned]
    create_settings().setValue(SETTING, json.dumps([asdict(entry) for entry in pinned[:30] + unpinned[:20]]))


def remember_document(path: Path) -> None:
    if path.suffix.lower() not in DOCUMENT_SUFFIXES:
        return
    key = path_key(path)
    items = recent_documents()
    pinned = any(entry.pinned and path_key(Path(entry.path)) == key for entry in items)
    entry = RecentDocument(os.path.abspath(path), datetime.now(UTC).isoformat(), pinned)
    _save([entry, *(item for item in items if path_key(Path(item.path)) != key)])


def clear_recent() -> None:
    settings = create_settings()
    settings.remove("workspace/recent")
    settings.remove(SETTING)


def change_recent(path: Path, *, pinned: bool | None) -> None:
    key = path_key(path)
    _save([
        entry if path_key(Path(entry.path)) != key else RecentDocument(entry.path, entry.accessed, bool(pinned))
        for entry in recent_documents()
        if pinned is not None or path_key(Path(entry.path)) != key
    ])
