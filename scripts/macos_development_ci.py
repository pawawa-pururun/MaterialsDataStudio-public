"""Prepare verified macOS development assets and publish them as a prerelease."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from scripts import build_desktop, ci_test_plan, prepare_corresponding_sources
from scripts import publish_macos_development as development
from scripts import publish_release as release
from scripts.publication_privacy import PrivacyAudit, git_scan

from materials_data_studio.integrations.macos_release import BUNDLE_NAME, dmg_name, release_version

ROOT = release.ROOT
MANIFEST = "publication-assets.json"


def repository() -> str:
    name = os.environ["GITHUB_REPOSITORY"]
    policy = release.policy()
    if name == policy["repository"]:
        return release.target_repository()["full_name"]
    target = policy["macos_development_repository"]
    if name != target["name"]:
        raise ValueError("This repository is not an approved macOS development destination")
    record = release.api("repos/" + name)
    if (record["full_name"] != name or record["id"] != target["id"] or not record["fork"]
            or record["parent"]["id"] != policy["repository_id"]):
        raise ValueError("The macOS development repository identity does not match policy")
    if not record["private"] and (not policy["allow_public_repository"] or not all(policy["public_readiness"].values())):
        raise ValueError("Public distribution readiness is not approved")
    return name


def asset_names(version: str) -> set[str]:
    dmg = dmg_name(version)
    prefix = f"MaterialsDataStudio-v{version}"
    return {dmg, dmg + ".sha256", prefix + "-ApplicationSource.zip", prefix + "-CorrespondingSources.zip", "SHA256SUMS"}


def read_source(name: str, run_id: str) -> str:
    if not run_id:
        if os.environ["GITHUB_REF"] != "refs/heads/main":
            raise ValueError("Dispatch new development releases from main")
        return ci_test_plan.git("rev-parse", "HEAD")
    if not re.fullmatch(r"[1-9][0-9]{0,19}", run_id):
        raise ValueError("Enter the numeric run ID of a successful macOS development build")
    run = release.api(f"repos/{name}/actions/runs/{run_id}")
    if (run["conclusion"], run["event"], run["head_branch"], run["path"]) != (
        "success", "workflow_dispatch", "main", ".github/workflows/macos-development.yml"
    ):
        raise ValueError("The source run must be a successful macOS development build from main")
    return run["head_sha"]


def require_main_source(commit: str) -> None:
    if (not re.fullmatch(r"[0-9a-f]{40}", commit)
            or ci_test_plan.git("merge-base", commit, "origin/main") != commit):
        raise ValueError("Release source must be an exact commit on main")


def restore_build(name: str, commit: str, version: str, run_id: str, folder: Path) -> None:
    # Only take the previously built binary when the exact dependency and license inputs match.
    subprocess.run(["git", "diff", "--quiet", commit, "HEAD", "--", "pyproject.toml", "uv.lock",
                    "packaging/corresponding_sources.json", "docs/building_and_licenses.md",
                    "docs/building_and_licenses_ja.md", "docs/reference_databases.md",
                    "docs/reference_databases_ja.md"], cwd=ROOT, check=True)
    release.gh("run", "download", run_id, "--repo", name, "--name", "MaterialsDataStudio-macos-arm64",
               "--dir", str(folder))
    dmg = dmg_name(version)
    checksum = dmg + ".sha256"
    if {path.name for path in folder.iterdir()} != {dmg, checksum}:
        raise ValueError("The selected run does not contain the named development version")
    release.validate_checksum_pair(folder, {dmg: release.digest(folder / dmg), checksum: ""}, dmg)
    build_desktop.verify_macos_image(folder / dmg, BUNDLE_NAME, folder, audit=True, version=version)
    corresponding = folder / f"MaterialsDataStudio-v{version}-CorrespondingSources.zip"
    prepare_corresponding_sources.prepare(bundle_output=corresponding)
    files = (dmg, checksum, dmg + ".audit.tar.gz", corresponding.name)
    (folder / "macos-development-build.json").write_text(json.dumps({
        "version": version, "source_commit": commit,
        "files": {item: release.digest(folder / item) for item in files},
    }), encoding="utf-8")


def actions_audit(commit: str) -> PrivacyAudit:
    reviewed = set()
    for revision in ci_test_plan.git("rev-list", commit).splitlines():
        inventory = json.loads(ci_test_plan.git("show", revision + ":packaging/reviewed_images.json"))
        reviewed.update(inventory["sha256"].values())
    pinned = json.loads(ci_test_plan.git("show", commit + ":packaging/corresponding_sources.json"))["sources"]
    return PrivacyAudit({"literals": [os.environ["GH_TOKEN"]], "reviewed_ocr_sha256": reviewed},
                        upstream_sources={item["name"]: item["sha256"] for item in pinned})


def prepare(name: str, version: str, output: Path, run_id: str, source_commit: str) -> None:
    if os.uname().sysname != "Darwin" or os.uname().machine != "arm64":
        raise ValueError("Preparation requires an Apple Silicon runner")
    commit = read_source(name, run_id)
    require_main_source(commit)
    if commit != source_commit:
        raise ValueError("Build source differs from the checked commit")
    output.mkdir(parents=True)
    staging = output.parent / "macos-local-audit"
    staging.mkdir()
    if run_id:
        restore_build(name, commit, version, run_id, staging)
    else:
        build_desktop.build(staging, ROOT / ".test-tmp/desktop-build", macos_dev_version=version,
                            macos_audit=True, warm_user_cache=False)
    audit = actions_audit(commit)
    git_scan(ROOT, commit, audit)
    assets = development.checked_assets(staging, version, commit, audit=audit)
    if set(assets) != asset_names(version):
        raise ValueError("Unexpected macOS development asset list")
    for filename in assets:
        shutil.move(staging / filename, output / filename)
    (output / MANIFEST).write_text(json.dumps({
        "repository": name, "source_commit": commit, "version": version, "assets": assets,
    }), encoding="utf-8")


def publish(name: str, version: str, folder: Path, source_commit: str) -> None:
    manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
    commit = manifest["source_commit"]
    expected = manifest["assets"]
    filenames = asset_names(version)
    if (manifest["repository"] != name or manifest["version"] != version or commit != source_commit
            or expected.keys() != filenames or {path.name for path in folder.iterdir()} != filenames | {MANIFEST}):
        raise ValueError("Verified artifact manifest does not match this publication")
    for filename in filenames:
        path = folder / filename
        if expected[filename] != {"digest": "sha256:" + release.digest(path), "size": path.stat().st_size}:
            raise ValueError("Verified artifact changed before publication: " + filename)
    require_main_source(commit)
    tag = "v" + version
    current = next((item for item in release.all_releases(name) if item["tag_name"] == tag), None)
    if current and not current["prerelease"]:
        raise ValueError("The version is already used by a stable release")
    refs = release.api(f"repos/{name}/git/matching-refs/tags/{tag}")
    if not any(item["ref"] == "refs/tags/" + tag for item in refs):
        release.api(f"repos/{name}/git/refs", method="POST", payload={"ref": "refs/tags/" + tag, "sha": commit})
    if release.api(f"repos/{name}/commits/{tag}")["sha"] != commit:
        raise ValueError("The development tag already identifies a different source")
    if current and not current["draft"]:
        release.verify_remote(name, current["id"], expected)
        print("Verified existing immutable prerelease: " + current["html_url"])
        return
    body = development.signed_release_notes(
        f"## English\n\nmacOS development build {version} from `{commit[:12]}`. Install the Apple Silicon DMG.\n\n"
        f"## 日本語\n\nコミット `{commit[:12]}` から作成したmacOS開発版 {version} です。Apple Silicon用DMGを使用してください。",
        version,
    )
    draft = development.stage(name, version, commit, folder, body, current, expected)
    development.promote(name, draft["id"])
    release.verify_remote(name, draft["id"], expected)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("source", "prepare", "publish"))
    parser.add_argument("--version", required=True)
    parser.add_argument("--assets", type=Path)
    parser.add_argument("--source-commit", default="")
    parser.add_argument("--from-run", default="")
    args = parser.parse_args()
    version = release_version(args.version)
    if "-dev." not in version:
        raise ValueError("Enter a macOS development version such as 0.17.5-dev.1")
    name = repository()
    if args.action == "source":
        commit = read_source(name, args.from_run)
        require_main_source(commit)
        verified = ci_test_plan.tag_has_pr_evidence(name, commit)
        with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="ascii") as output:
            print(f"commit={commit}", file=output)
            print(f"pr_verified={str(verified).lower()}", file=output)
    elif args.assets is None or not args.source_commit:
        parser.error("--assets and --source-commit are required")
    elif args.action == "prepare":
        prepare(name, version, args.assets.resolve(), args.from_run, args.source_commit)
    else:
        publish(name, version, args.assets.resolve(), args.source_commit)


if __name__ == "__main__":
    main()
