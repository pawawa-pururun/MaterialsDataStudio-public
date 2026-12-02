"""Stage or publish an audited, immutable macOS-only development prerelease."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from scripts import publish_release as release
from scripts.publication_privacy import PrivacyAudit

from materials_data_studio.integrations.macos_release import dmg_name, release_version


def checked_assets(folder: Path, version: str, commit: str, *, audit: PrivacyAudit | None = None) -> dict:
    dmg = dmg_name(version)
    checksum = dmg + ".sha256"
    audit_name = dmg + ".audit.tar.gz"
    prefix = f"MaterialsDataStudio-v{version}"
    corresponding = prefix + "-CorrespondingSources.zip"
    source = prefix + "-ApplicationSource.zip"
    files = (dmg, checksum, audit_name, corresponding)
    record = json.loads((folder / "macos-development-build.json").read_text(encoding="utf-8"))
    if (record["version"] != version or record["source_commit"] != commit or set(record["files"]) != set(files)
            or any(release.digest(folder / name) != record["files"][name] for name in files)):
        raise ValueError("macOS artifacts do not match the audited build source and checksums")
    release.validate_checksum_pair(folder, record["files"], dmg)
    subprocess.run(["git", "archive", "--format=zip", "--output=" + str(folder / source), commit],
                   cwd=release.ROOT, check=True)
    sums = {name: record["files"][name] for name in (dmg, checksum, corresponding)}
    sums[source] = release.digest(folder / source)
    (folder / "SHA256SUMS").write_text("".join(f"{sha}  {name}\n" for name, sha in sums.items()), encoding="ascii")
    sums["SHA256SUMS"] = release.digest(folder / "SHA256SUMS")
    if audit is None:
        audit = PrivacyAudit.local(release.ROOT)
    for name, digest in {**sums, audit_name: record["files"][audit_name]}.items():
        with (folder / name).open("rb") as stream:
            audit.scan(name, stream)
        if release.digest(folder / name) != digest:
            raise ValueError("An asset changed during the macOS publication audit")
    expected = {name: {"digest": "sha256:" + sha, "size": (folder / name).stat().st_size} for name, sha in sums.items()}
    if any(not 0 < info["size"] < 2 * 1024**3 for info in expected.values()):
        raise ValueError("A development release asset is empty or too large")
    return expected


def release_notes(path: Path, version: str) -> str:
    return signed_release_notes(path.read_text(encoding="utf-8").strip(), version)


def signed_release_notes(notes: str, version: str) -> str:
    if "## English" not in notes or "## 日本語" not in notes:
        raise ValueError("Provide English and Japanese release notes")
    return notes + (
        f"\n\n**Apple Silicon:** `{dmg_name(version)}` uses ad hoc signing without Developer ID or notarization."
        f"\n\n**Apple Silicon:** `{dmg_name(version)}` はアドホック署名を使用しています。"
        "Developer ID署名とAppleの公証はありません。"
    )


def publish(action: str, version: str, folder: Path, *, notes: Path | None, checksum: str | None) -> None:
    if "-dev." not in release_version(version):
        raise ValueError("Expected a macOS development version X.Y.Z-dev.N")
    if action == "draft" and notes is None:
        raise ValueError("Provide bilingual --notes for the draft")
    repository = release.target_repository()["full_name"]
    tag = "v" + version
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=release.ROOT, text=True).strip()
    if release.api(f"repos/{repository}/commits/{tag}")["sha"] != commit:
        raise ValueError("Push the immutable development tag for the exact audited commit first")
    current = next((r for r in release.all_releases(repository) if r["tag_name"] == tag), None)
    if current and (not current["draft"] or not current["prerelease"]):
        raise ValueError("An existing release cannot be replaced")
    expected = checked_assets(folder, version, commit)
    digest = expected["SHA256SUMS"]["digest"].removeprefix("sha256:")
    if action == "promote":
        if current is None or checksum != digest:
            raise ValueError("Promotion needs the audited draft and its approved SHA256SUMS digest")
        release.verify_remote(repository, current["id"], expected)
        promote(repository, current["id"])
        return
    assert notes is not None
    draft = stage(repository, version, commit, folder, release_notes(notes, version), current, expected)
    print("Verified macOS development draft: " + draft["html_url"])
    print("SHA256SUMS digest: " + digest)


def promote(repository: str, release_id: int) -> None:
    result = release.api(f"repos/{repository}/releases/{release_id}", method="PATCH",
                         payload={"draft": False, "prerelease": True, "make_latest": "false"})
    url = f"https://github.com/{repository}/releases"
    if isinstance(result, dict):
        url = result["html_url"]
    print("Published macOS development prerelease: " + url)


def stage(repository: str, version: str, commit: str, folder: Path, body: str,
          current: dict | None, expected: dict) -> dict:
    tag = "v" + version
    if current is None:
        current = release.api(f"repos/{repository}/releases", method="POST", payload={
            "tag_name": tag, "target_commitish": commit, "name": "Materials Data Studio macOS " + tag,
            "body": body, "draft": True, "prerelease": True, "make_latest": "false",
        })
    elif current["body"] != body:
        raise ValueError("The draft already has different release notes")
    remote = {a["name"]: a for a in current["assets"]}
    if remote.keys() - expected.keys():
        raise ValueError("Unexpected asset already exists in the development draft")
    for name, info in expected.items():
        if name not in remote:
            release.gh("release", "upload", tag, str(folder / name), "--repo", repository)
        elif any(remote[name][key] != value for key, value in info.items()):
            raise ValueError("Draft asset differs; no overwrite attempted: " + name)
    release.verify_remote(repository, current["id"], expected)
    return current


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("draft", "promote"))
    parser.add_argument("version", help="Development version X.Y.Z-dev.N without the v prefix")
    parser.add_argument("--assets", type=Path, default=release.ROOT / "release_assets")
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--sha256sums-digest")
    args = parser.parse_args()
    publish(args.action, args.version, args.assets.resolve(), notes=args.notes, checksum=args.sha256sums_digest)


if __name__ == "__main__":
    main()
