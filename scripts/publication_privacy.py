"""Screen unpublished identifiers locally, before pushing or uploading a release."""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import unicodedata
import zipfile
from pathlib import Path

TEXT = {
    "", ".cif", ".csv", ".dat", ".html", ".ipf", ".itx", ".json", ".lock",
    ".md", ".plist", ".ps1", ".py", ".rs", ".spec", ".svg", ".toml", ".tsv",
    ".txt", ".xml", ".xy", ".yaml", ".yml",
}
ZIP = {".nupkg", ".rasx", ".whl", ".zip"}
ARCHIVE_DEPTH = 8


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


class PrivacyAudit:
    def __init__(self, rules: dict) -> None:
        literals = [normalize(item) for item in rules["literals"]]
        if not literals or any(len(item) < 4 for item in literals):
            raise ValueError("The local publication privacy policy needs nonempty identifiers.")
        self.literals = literals
        self.patterns = [re.compile(item, re.I) for item in rules.get("patterns", [])]
        self.binary = tuple(
            item.encode(encoding)
            for item in literals if item.isascii()
            for encoding in ("utf-8", "utf-16-le", "utf-16-be")
        )
        self.exact_binary = tuple(
            item.encode(encoding) for item in rules["literals"] if not item.isascii()
            for encoding in ("utf-8", "utf-16-le", "utf-16-be")
        )
        self.ocr_hashes = frozenset(rules.get("reviewed_ocr_sha256", []))

    @classmethod
    def local(cls, root: Path) -> PrivacyAudit:
        default = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".config")))
        default = default / "MaterialsDataStudio" / "PublicationPrivacy" / "rules.json"
        path = Path(os.environ.get("MDS_PUBLICATION_PRIVACY_RULES", str(default))).expanduser().resolve()
        if path.is_relative_to(root.resolve()) or not path.is_file():
            raise ValueError("A local publication privacy policy outside the checkout is required.")
        try:
            return cls(json.loads(path.read_text(encoding="utf-8-sig")))
        except (KeyError, TypeError, ValueError, re.error):
            raise ValueError("The local publication privacy policy is invalid.") from None

    def matches(self, text: str) -> bool:
        normalized = normalize(text)
        return any(item in normalized for item in self.literals) or any(p.search(normalized) for p in self.patterns)

    def scan(self, name: str, stream, *, depth: int = 0, source: bool = False) -> None:
        if depth > ARCHIVE_DEPTH:
            raise ValueError("Publication contains archives nested beyond the audit limit.")
        # A matching filename can itself be sensitive. Do not put it in logs.
        if self.matches(name):
            raise ValueError("Publication privacy check matched a file name.")
        suffix = Path(name).suffix.lower()
        archived = suffix in ZIP or (suffix == ".exe" and zipfile.is_zipfile(stream))
        compressed_tar = name.lower().endswith((".tar", ".tar.gz", ".tgz", ".tar.xz", ".tar.bz2"))
        stream.seek(0)
        if archived:
            with zipfile.ZipFile(stream) as archive:
                self.scan_text(name, archive.comment.decode("utf-8", errors="replace"))
                for member in archive.infolist():
                    if not member.is_dir():
                        with archive.open(member) as part:
                            self.scan_member(f"{name}/{member.filename}", part, depth + 1)
            return
        if compressed_tar:
            with tarfile.open(fileobj=stream, mode="r|*") as archive:
                for member in archive:
                    if self.matches(member.name) or self.matches(member.linkname):
                        raise ValueError("Publication privacy check matched an archive member name.")
                    if member.isfile():
                        part = archive.extractfile(member)
                        if part is None:
                            raise ValueError("Publication archive member could not be read.")
                        with part:
                            self.scan_member(f"{name}/{member.name}", part, depth + 1)
            return
        if suffix in {".png", ".ico"}:
            import hashlib

            from PIL import Image

            if source and suffix == ".png" and hashlib.file_digest(stream, "sha256").hexdigest() not in self.ocr_hashes:
                raise ValueError("A source PNG requires a local OCR and provenance review: " + name)
            stream.seek(0)
            with Image.open(stream) as image:
                self.scan_text(name, repr(image.info))
                self.scan_text(name, repr(dict(image.getexif())))
            return
        if suffix == ".h5xp":
            import h5py

            def inspect(label, obj):
                self.scan_text(name, label + repr(dict(obj.attrs)))
                if isinstance(obj, h5py.Dataset) and obj.dtype.kind in "SOUV":
                    payload = obj[()]
                    for value in getattr(payload, "flat", (payload,)):
                        self.scan_text(name, repr(value))

            with h5py.File(stream, "r") as experiment:
                inspect("", experiment)
                experiment.visititems(inspect)
            stream.seek(0)
        if suffix in TEXT:
            self.scan_text_stream(name, stream)
        else:
            self.scan_binary(name, stream)

    def scan_text(self, name: str, text: str) -> None:
        if self.matches(text):
            raise ValueError("Publication privacy check matched text in " + name)

    def scan_text_stream(self, name: str, stream) -> None:
        import codecs

        first = stream.read(1024 * 1024)
        encoding = "utf-16" if first.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        decode = codecs.getincrementaldecoder(encoding)(errors="replace")
        current = decode.decode(first)
        self.scan_text(name, current)
        last = current[-4096:]
        while block := stream.read(1024 * 1024):
            current = last + decode.decode(block)
            self.scan_text(name, current)
            last = current[-4096:]
        self.scan_text(name, last + decode.decode(b"", final=True))

    def scan_binary(self, name: str, stream) -> None:
        last = b""
        while block := stream.read(1024 * 1024):
            buffer = last + block
            folded = buffer.lower()
            if any(item in folded for item in self.binary) or any(item in buffer for item in self.exact_binary):
                raise ValueError("Publication privacy check matched a binary payload in " + name)
            last = buffer[-4096:]

    def scan_member(self, name: str, part, depth: int) -> None:
        import shutil

        suffix = Path(name).suffix.lower()
        if suffix in ZIP | {".exe", ".png", ".ico", ".h5xp"} or name.endswith((".tar.gz", ".tgz", ".tar.xz", ".tar.bz2", ".tar")):
            # Archive streams may not seek, especially entries in a streaming tar.
            with tempfile.SpooledTemporaryFile(max_size=16 * 1024**2) as copy:
                shutil.copyfileobj(part, copy)
                copy.seek(0)
                self.scan(name, copy, depth=depth)
        elif suffix in TEXT:
            if self.matches(name):
                raise ValueError("Publication privacy check matched an archive member name.")
            self.scan_text_stream(name, part)
        else:
            if self.matches(name):
                raise ValueError("Publication privacy check matched an archive member name.")
            self.scan_binary(name, part)


def git_scan(root: Path, commit: str, audit: PrivacyAudit) -> None:
    """Read blobs from every outgoing snapshot, sharing results across commits."""
    seen: set[tuple[str, str]] = set()
    revisions = subprocess.check_output(["git", "rev-list", commit], cwd=root).decode().splitlines()
    for revision in revisions:
        message = subprocess.check_output(["git", "show", "-s", "--format=%B", revision], cwd=root)
        audit.scan_text("a commit message", message.decode("utf-8", errors="replace"))
        tree = subprocess.check_output(["git", "ls-tree", "-r", "-z", revision], cwd=root)
        for entry in tree.split(b"\0"):
            if not entry:
                continue
            fields, name = entry.split(b"\t", 1)
            mode, kind, oid = fields.decode().split()
            filename = name.decode("utf-8")
            if kind != "blob" or mode == "120000":
                raise ValueError("Unexpected link or submodule in an outgoing snapshot.")
            if (filename, oid) in seen:
                continue
            payload = subprocess.check_output(["git", "cat-file", "blob", oid], cwd=root)
            audit.scan(filename, io.BytesIO(payload), source=True)
            seen.add((filename, oid))
    print(f"Local publication privacy check passed ({len(seen)} source entries).", flush=True)
