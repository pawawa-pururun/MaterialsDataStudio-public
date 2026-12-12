"""Atomic storage for the native worker's preferences and recent documents."""

import json
import os
import plistlib
import tempfile
from pathlib import Path
from typing import Any


class NativeSettings:
    def __init__(self, folder: str) -> None:
        directory = Path(folder) if folder else Path.home() / "Library/Application Support/Materials Data Studio"
        self.path = directory / "preferences.json"
        self.migrate = not folder
        self.pending: dict[str, Any] = {}
        self.removed: set[str] = set()

    def _legacy(self) -> dict[str, Any]:
        """Read supported keys from the previous Mac preferences on first launch."""
        if not self.migrate:
            return {}
        preferences = Path.home() / "Library/Preferences"
        for domain in ("com.kageyama-lab.Materials Data Studio", "com.Kageyama Lab.Materials Data Studio"):
            try:
                values = plistlib.loads((preferences / (domain + ".plist")).read_bytes())
            except (OSError, plistlib.InvalidFileException):
                continue
            if isinstance(values, dict):
                return {key.replace(".", "/"): value for key, value in values.items()
                        if key.split(".")[0] in {"appearance", "workspaces", "workspace", "integrations", "documents"}
                        and isinstance(value, str | bool | int | float)}
        return {}

    def _read(self) -> dict[str, Any]:
        try:
            values = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return self._legacy()
        except ValueError:
            return {}
        return values if isinstance(values, dict) else {}

    def value(self, key, default=None, **options):
        if not hasattr(self, "values"):
            self.values = self._read()
        value = self.pending.get(key, self.values.get(key, default))
        return options["type"](value) if "type" in options else value

    def contains(self, key: str) -> bool:
        return self.value(key) is not None

    def setValue(self, key, value) -> None:
        self.pending[key] = value
        if not key.startswith("appearance/plot/"):
            self.sync()

    def remove(self, key) -> None:
        self.removed.add(key)
        self.sync()

    def sync(self) -> None:
        if not self.pending and not self.removed:
            return
        values = {k: v for k, v in self._read().items()
                  if not any(k == key or k.startswith(key + "/") for key in self.removed)}
        values.update(self.pending)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                stream.write(json.dumps(values, allow_nan=False).encode())
                stream.flush()
                os.replace(temporary, self.path)
            finally:
                temporary.unlink(missing_ok=True)
        self.values = values
        self.pending.clear()
        self.removed.clear()
