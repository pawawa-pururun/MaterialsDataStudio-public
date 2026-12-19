"""Fail closed on private-history exports, unsafe publication files and wrong remotes."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {".py", ".md", ".json", ".toml", ".lock", ".yml", ".yaml", ".txt", ".ps1", ".spec", ".ipf", ".tsv", ".csv", ".xy", ".dat", ".svg", ".swift", ".strings"}
ALLOWED_FIXTURES = {"tests/reference_igor/v10_03_discovery/labels.h5xp", "tests/reference_igor/v10_03_p2/mds_generated.h5xp"}
FIXTURE_HASHES = {
    "tests/reference_igor/v10_03_discovery/labels.h5xp": "328b7def73246e3a8ab177f4b0d89e4bf9f0474492caa92fac4b965845f846bb",
    "tests/reference_igor/v10_03_p2/mds_generated.h5xp": "665393d3071aa03d2ecc54af032c3b88975b5573e5b4a9e7db664783868f7e91",
}
VALIDATION = ROOT / ".test-tmp/publication-validation.json"
SWIFTUI_REVIEW_REF = "refs/heads/codex/macos-swiftui-workspace"
REVIEWABLE_SUFFIXES = {".md", ".py", ".strings", ".swift", ".yaml", ".yml"}


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8").strip()


def config() -> dict:
    return json.loads((ROOT / "packaging/publication.json").read_text(encoding="utf-8"))


def tracked() -> list[str]:
    return git("ls-files").splitlines()


def fingerprint() -> str:
    value = hashlib.sha256()
    for name in sorted(tracked()):
        path = ROOT / name
        value.update(name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return value.hexdigest()


def check_required_fixtures(names: list[str]) -> None:
    """Local ignored files must not hide missing files in a clean checkout."""
    for name, expected in FIXTURE_HASHES.items():
        if name not in names:
            raise ValueError("Required synthetic fixture is not tracked: " + name)
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise ValueError("Synthetic fixture needs provenance review: " + name)


def check_readme_versions(version: str) -> None:
    for filename, label in (("README.md", "Current version:"), ("README_ja.md", "現行版：")):
        path = ROOT / filename
        pattern = rf"(?m)^\*\*{re.escape(label)}\s*v?{re.escape(version)}\s+·"
        if not path.is_file() or not re.search(pattern, path.read_text(encoding="utf-8-sig")):
            raise ValueError(f"{filename} must display the publication version {version}")


def workflow_errors(workflows: dict[str, str]) -> list[str]:
    errors = []
    action_pins: dict[str, set[str]] = {}
    for name, text in workflows.items():
        if "pull_request_target:" in text:
            errors.append("Privileged pull_request_target is forbidden: " + name)
        for action in re.findall(r"uses:\s*([^\s#]+)", text):
            if action.startswith("./"):
                continue
            match = re.fullmatch(r"([^@\s]+)@([0-9a-f]{40})", action)
            if match is None:
                errors.append("Action must be pinned to a full commit SHA: " + action)
                continue
            action_pins.setdefault(match[1], set()).add(match[2])
    errors.extend("Inconsistent action pin across workflows: " + action
                  for action, pins in action_pins.items() if len(pins) > 1)
    return errors


def static_checks() -> None:
    settings = config()
    check_required_fixtures(tracked())
    if (ROOT / ".publication-root").read_text(encoding="utf-8").strip() != settings["baseline_id"]:
        raise ValueError("Missing audited publication root")
    module = ast.parse((ROOT / "src/materials_data_studio/version.py").read_text(encoding="utf-8"))
    versions = [ast.literal_eval(node.value) for node in module.body if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets)]
    project_version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if versions != [settings["version"]] or project_version != settings["version"]:
        raise ValueError("Publication and application versions differ")
    check_readme_versions(settings["version"])
    errors = []
    workflows = {}
    images = json.loads((ROOT / "packaging/reviewed_images.json").read_text(encoding="utf-8"))["sha256"]
    for name in tracked():
        path = ROOT / name
        parts = Path(name).parts
        suffix = path.suffix.lower()
        if (any(p in {"sample", "from_user", "user_data", ".venv", ".build-envs", ".test-tmp", "__pycache__"} for p in parts)
                or suffix in {".pem", ".pfx", ".p12", ".key", ".sqlite", ".pxp", ".mdss", ".mdsg", ".exe", ".dll", ".dylib", ".so", ".zip", ".log"}
                or (suffix == ".h5xp" and name not in ALLOWED_FIXTURES)
                or path.name == ".env" or path.name.startswith(".env.")):
            errors.append("Forbidden publication file: " + name)
        if suffix == ".png" and images.get(name) != hashlib.sha256(path.read_bytes()).hexdigest():
            errors.append("PNG needs privacy/provenance review: " + name)
        if suffix in TEXT_SUFFIXES:
            text = path.read_text(encoding="utf-8-sig", errors="replace")
            for match in re.finditer(r"[A-Z]:[\\/]+Users[\\/]+([^\\/\s<>\"']+)", text, re.I):
                if match.group(1).lower() not in {"private", "user", "username", "example", "public", "default"}:
                    errors.append("Personal Windows path: " + name)
            if re.search(r"\b(?:LAPTOP|DESKTOP)-[A-Z0-9]{5,}\b", text):
                errors.append("Personal host name: " + name)
        if name.startswith(".github/workflows/") and suffix in {".yml", ".yaml"}:
            workflows[name] = path.read_text(encoding="utf-8")
    errors.extend(workflow_errors(workflows))
    for name in tracked():
        if not name.endswith(".md"):
            continue
        path = ROOT / name
        text = path.read_text(encoding="utf-8")
        for link in re.findall(r"!?\[[^\]]*\]\(([^)\s]+)\)", text):
            if link.startswith(("https://", "http://", "mailto:", "#")):
                continue
            relative = link.split("#", 1)[0]
            if relative and not (path.parent / relative).is_file():
                errors.append(f"Broken local documentation link: {name}: {relative}")
    for left, right in [("README.md", "README_ja.md"), ("docs/installation.md", "docs/installation_ja.md"),
                        ("docs/reference_databases.md", "docs/reference_databases_ja.md"),
                        ("docs/building_and_licenses.md", "docs/building_and_licenses_ja.md"),
                        ("docs/user_manual_en.md", "docs/user_manual.md"), ("docs/graph_viewer_manual_en.md", "docs/graph_viewer_manual.md")]:
        if not (ROOT / left).is_file() or not (ROOT / right).is_file():
            errors.append("Missing bilingual pair: " + left)
    if errors:
        raise ValueError("\n".join(sorted(set(errors))))
    print(f"Publication file and documentation checks passed ({len(tracked())} files)")


def history_checks() -> None:
    roots = git("rev-list", "--all", "--max-parents=0").splitlines()
    if len(roots) != 1:
        raise ValueError("Publication history must have exactly one clean root")
    settings = config()
    if roots[0] != settings["baseline_commit"] or git("show", roots[0] + ":.publication-root") != settings["baseline_id"]:
        raise ValueError("Private development history must not be pushed")


def gitleaks() -> None:
    settings = config()["gitleaks"]
    if os.name == "nt":
        target, extension, filename = "windows", "zip", "gitleaks.exe"
    elif sys.platform == "linux" and platform.machine() == "x86_64":
        target, extension, filename = "linux", "tar.gz", "gitleaks"
    else:
        raise RuntimeError("Use the Windows x64 or Linux x86_64 publication validation environment")
    folder = ROOT / ".tools/gitleaks"
    executable = folder / filename
    executable_hash = settings[f"{target}_executable_sha256"]
    if not executable.is_file() or hashlib.sha256(executable.read_bytes()).hexdigest() != executable_hash:
        folder.mkdir(parents=True, exist_ok=True)
        version = settings["version"]
        archive = folder / f"gitleaks_{version}_{target}_x64.{extension}"
        url = f"https://github.com/gitleaks/gitleaks/releases/download/v{version}/{archive.name}"
        with urllib.request.urlopen(url, timeout=60) as response, archive.open("wb") as download:
            while chunk := response.read(1024**2):
                download.write(chunk)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != settings[f"{target}_archive_sha256"]:
            raise ValueError("Gitleaks archive checksum mismatch")
        if extension == "zip":
            with zipfile.ZipFile(archive) as source:
                binary = source.read(filename)
        else:
            with tarfile.open(archive) as source:
                member = source.extractfile(filename)
                if member is None:
                    raise ValueError("Gitleaks archive is missing the executable")
                binary = member.read()
        if hashlib.sha256(binary).hexdigest() != executable_hash:
            raise ValueError("Gitleaks executable checksum mismatch")
        executable.write_bytes(binary)
    if os.name != "nt":
        executable.chmod(0o700)
    output = ROOT / ".test-tmp"
    output.mkdir(exist_ok=True)
    subprocess.run([str(executable), "git", ".", "--log-opts=--all --full-history", "--redact=100", "--no-banner",
                    "--report-format=json", "--report-path=" + str(output / "gitleaks-publication.json")], cwd=ROOT, check=True)


def validate_release_tag(ref: str, source_version: str) -> None:
    from packaging.version import Version

    from materials_data_studio.integrations.macos_release import release_version

    prefix = "refs/tags/v"
    if ref == prefix + source_version:
        return
    if ref.startswith(prefix):
        base, marker, _ = release_version(ref.removeprefix(prefix)).partition("-dev.")
        if marker and Version(base) >= Version(source_version):
            return
    raise ValueError("Push the current stable tag or a macOS development tag X.Y.Z-dev.N")


def check_swiftui_review(path: Path, repository: str, head: str, refs: list[tuple[str, str]]) -> None:
    path = path.expanduser().resolve()
    if path.is_relative_to(ROOT.resolve()):
        raise ValueError("Keep the SwiftUI push review outside the checkout")
    if len(refs) != 1 or refs[0][0] != SWIFTUI_REVIEW_REF:
        raise ValueError("The SwiftUI review applies only to its existing development branch")
    ref, previous = refs[0]
    record = json.loads(path.read_text(encoding="utf-8"))
    if record != {
        "repository": repository, "ref": ref, "previous": previous, "head": head,
        "compound_compositions_absent": True, "measured_data_absent": True,
    } or record.get("compound_compositions_absent") is not True or record.get("measured_data_absent") is not True:
        raise ValueError("Review every outgoing commit for compound compositions and measured data")
    if not re.fullmatch(r"[0-9a-f]{40}", previous) or previous == "0" * 40:
        raise ValueError("The SwiftUI review needs a previously published branch tip")
    subprocess.run(["git", "merge-base", "--is-ancestor", previous, head], cwd=ROOT, check=True)
    for commit in git("rev-list", f"{previous}..{head}").splitlines():
        parents = git("rev-list", "--parents", "-n", "1", commit).split()[1:]
        if len(parents) != 1:
            raise ValueError("Review merge commits with the local privacy policy")
        changes = git("diff", "--numstat", "--no-renames", "-z", parents[0], commit).rstrip("\0")
        for change in changes.split("\0") if changes else ():
            added, removed, name = change.split("\t", 2)
            if (not added.isdecimal() or not removed.isdecimal()
                    or (Path(name).suffix not in REVIEWABLE_SUFFIXES and name != ".githooks/pre-push")):
                raise ValueError("The SwiftUI review accepts only text source, workflow and documentation changes")
            entries = [git("ls-tree", revision, "--", f":(literal){name}") for revision in (parents[0], commit)]
            modes = {entry.split(maxsplit=1)[0] for entry in entries if entry}
            if not modes or modes - {"100644", "100755"}:
                raise ValueError("The SwiftUI review accepts only regular files")
    print("SwiftUI outgoing commits match the local compound-composition and measurement review")


def require_actions_pr(repository: str, number: str, refs: list[tuple[str, str]]) -> None:
    """Only an update to the same open development PR can defer tests to Actions."""
    if not re.fullmatch(r"[1-9][0-9]*", number) or len(refs) != 1:
        raise ValueError("Specify one existing development PR and one branch")
    ref, previous = refs[0]
    if not ref.startswith("refs/heads/codex/") or not previous.strip("0"):
        raise ValueError("Actions testing requires an existing codex/ branch")
    pr = json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{repository}/pulls/{number}"], text=True, encoding="utf-8"
    ))
    if (pr["state"] != "open" or pr["base"]["ref"] != "main"
            or pr["head"]["repo"]["full_name"] != repository
            or pr["head"]["ref"] != ref.removeprefix("refs/heads/")
            or pr["head"]["sha"] != previous):
        raise ValueError("Requested PR does not match the development branch being updated")
    print(f"Tests deferred to GitHub Actions on {repository} PR #{number}. Verify CI before merge.")


def check_push(remote: str, url: str) -> None:
    from scripts.publication_privacy import PrivacyAudit, git_scan

    settings = config()
    expected = settings["repository"]
    repository_id = settings.get("repository_id")
    normalized = url.removesuffix(".git").rstrip("/")
    macos = settings.get("macos_development_repository", {})
    macos_review = bool(macos.get("name")) and normalized == f"https://github.com/{macos['name']}"
    if macos_review:
        expected, repository_id = macos["name"], macos["id"]
    if normalized not in {f"https://github.com/{expected}", f"git@github.com:{expected}", f"ssh://git@github.com/{expected}"}:
        raise ValueError("Push destination is not the approved publication repository")
    if git("status", "--porcelain"):
        raise ValueError("Commit all reviewed changes before pushing")
    metadata = json.loads(subprocess.check_output(["gh", "api", f"repos/{expected}"], text=True, encoding="utf-8"))
    if (metadata["full_name"] != expected or metadata["id"] != repository_id
            or (not metadata["private"] and not settings["allow_public_repository"])):
        raise ValueError("Repository visibility is not approved by the publication policy")
    head = git("rev-parse", "HEAD")
    refs = []
    for line in sys.stdin:
        if not line.strip():
            continue
        local_ref, local_sha, remote_ref, remote_sha = line.split()
        if macos_review and not remote_ref.startswith("refs/heads/codex/"):
            raise ValueError("Use a codex/ review branch in the macOS development repository")
        if set(local_sha) == {"0"}:
            raise ValueError("Ref deletion is not allowed by the publication hook")
        if git("rev-parse", local_sha + "^{commit}") != head:
            raise ValueError("Push only the currently validated checkout and its version tag.")
        if remote_ref.startswith("refs/tags/") and set(remote_sha) != {"0"} and local_sha != remote_sha:
            raise ValueError("Published tag updates are forbidden")
        if local_ref.startswith("refs/tags/"):
            validate_release_tag(local_ref, settings["version"])
        refs.append((remote_ref, remote_sha))
    actions_pr = os.environ.get("MDS_ACTIONS_PR")
    if actions_pr:
        if not macos_review or expected == settings["repository"]:
            raise ValueError("Actions-only testing is limited to the development fork")
        require_actions_pr(expected, actions_pr, refs)
    else:
        result = json.loads(VALIDATION.read_text(encoding="utf-8"))
        if result.get("fingerprint") != fingerprint() or not result.get("passed"):
            raise ValueError("Run validate_publication.py for the current content before push")
    review_path = os.environ.get("MDS_SWIFTUI_PUSH_REVIEW")
    if macos_review and review_path and not actions_pr:
        check_swiftui_review(Path(review_path), expected, head, refs)
    else:
        git_scan(ROOT, head, PrivacyAudit.local(ROOT))
    print(f"Approved push target: {remote}: {expected} ({metadata['visibility']})")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--secrets", action="store_true")
    parser.add_argument("--pre-push", nargs=2, metavar=("REMOTE", "URL"))
    args = parser.parse_args()
    static_checks()
    history_checks()
    if args.pre_push:
        check_push(*args.pre_push)
    if args.secrets or args.pre_push:
        gitleaks()


if __name__ == "__main__":
    main()
