"""Publication boundaries must fail before remote mutation or unsafe extraction."""
from __future__ import annotations

import hashlib
import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image, UnidentifiedImageError
from PIL.PngImagePlugin import MAX_TEXT_CHUNK, PngInfo
from scripts import ci_test_plan
from scripts import prepare_reference_notices as notices
from scripts import publication_check as guard
from scripts import publish_release as releases
from scripts import validate_publication as validation
from scripts.ci_package_targets import package_targets
from scripts.ci_test_plan import plan
from scripts.collect_licenses import legal_name
from scripts.publication_privacy import PrivacyAudit, git_scan
from scripts.verify_local_package import verify_frozen_application


def test_desktop_verifies_template_modules_but_allows_source_only_mcp(tmp_path):
    package = tmp_path / "src/materials_data_studio/graph_mcp"
    package.mkdir(parents=True)
    source = "value = 1\n"
    for name in ("service", "server", "review"):
        (package / (name + ".py")).write_text(source, encoding="utf-8")

    reader = MagicMock()
    archive = reader.open_embedded_archive.return_value
    module = "materials_data_studio.graph_mcp.service"
    archive.toc = {module: object()}
    archive.extract.return_value = compile(source, module, "exec", dont_inherit=True)
    assert verify_frozen_application(tmp_path, reader) == 1
    archive.extract.assert_called_once_with(module)

    archive.toc.clear()
    with pytest.raises(AssertionError, match=module):
        verify_frozen_application(tmp_path, reader)


@pytest.mark.parametrize("stale_file", ["README.md", "README_ja.md"])
def test_readme_versions_match_publication_version(tmp_path, monkeypatch, stale_file):
    monkeypatch.setattr(guard, "ROOT", tmp_path)
    for filename, label in (("README.md", "Current version: "), ("README_ja.md", "現行版：")):
        version = "0.18.0" if filename == stale_file else "0.19.0"
        (tmp_path / filename).write_text(f"**{label}{version} · Windows.**\n", encoding="utf-8")
    with pytest.raises(ValueError, match=stale_file + " must display the publication version"):
        guard.check_readme_versions("0.19.0")
    path = tmp_path / stale_file
    path.write_text(path.read_text(encoding="utf-8").replace("0.18.0", "0.19.0"), encoding="utf-8")
    guard.check_readme_versions("0.19.0")


def test_local_ignored_fixture_cannot_hide_incomplete_checkout(tmp_path, monkeypatch):
    (tmp_path / "fixture.h5xp").write_bytes(b"local-only")
    monkeypatch.setattr(guard, "ROOT", tmp_path)
    monkeypatch.setattr(guard, "FIXTURE_HASHES", {"fixture.h5xp": "0" * 64})
    with pytest.raises(ValueError, match="not tracked"):
        guard.check_required_fixtures([])
    with pytest.raises(ValueError, match="provenance"):
        guard.check_required_fixtures(["fixture.h5xp"])


@pytest.mark.parametrize("status", ["HashMismatch", "NotTrusted", "UnknownError"])
def test_unsigned_policy_does_not_accept_broken_signatures(status):
    with pytest.raises(ValueError, match="signing policy"):
        releases.validate_signature(status, {"signing_policy": "unsigned-disclosed"})


def test_unsigned_installer_needs_explicit_policy():
    with pytest.raises(ValueError, match="signing policy"):
        releases.validate_signature("NotSigned", {})
    releases.validate_signature("NotSigned", {"signing_policy": "unsigned-disclosed"})
    releases.validate_signature("Valid", {})


def test_public_mp_distribution_requires_completed_contact(monkeypatch):
    monkeypatch.setattr(releases, "policy", lambda: {
        "repository": "owner/approved", "allow_public_repository": True,
        "repository_id": 1,
        "public_readiness": {"terms_reviewed": True}, "distribute_materials_project": True,
        "deferred_items": {"materials_project_redistribution_contact_completed": False},
    })
    monkeypatch.setattr(releases, "api", lambda *_a: {"full_name": "owner/approved", "id": 1, "private": False})
    with pytest.raises(ValueError, match="contact"):
        releases.target_repository()


def test_functional_cache_is_invalidated_by_app_changes_not_documentation(tmp_path, monkeypatch):
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text("value=1")
    (tmp_path / "README.md").write_text("First guide")
    monkeypatch.setattr(validation, "ROOT", tmp_path)
    monkeypatch.setattr(validation, "tracked", lambda: ["src/app.py", "README.md"])
    before = validation.functional_fingerprint()
    (tmp_path / "README.md").write_text("Updated guide")
    assert validation.functional_fingerprint() == before
    (tmp_path / "src/app.py").write_text("value=2")
    assert validation.functional_fingerprint() != before


@pytest.mark.parametrize("example", [
    "docs/graph_editor_baselines/solid-state-v2/reproducibility/build_domain_baseline.py",
    "docs/graph_mcp/examples/xrd-stack.json",
    "docs/graph_examples/data/xrd-pressure-map.csv",
])
def test_functional_cache_is_invalidated_by_plot_examples(tmp_path, monkeypatch, example):
    path = tmp_path / example
    path.parent.mkdir(parents=True)
    path.write_text("original")
    monkeypatch.setattr(validation, "ROOT", tmp_path)
    monkeypatch.setattr(validation, "tracked", lambda: [example])
    before = validation.functional_fingerprint()
    path.write_text("updated")
    assert validation.functional_fingerprint() != before


@pytest.mark.parametrize("name", ["LicenseRef-Qt-Commercial.txt", "LICENSE", "COPYING_GCC", "dragon4_LICENSE.txt", "LICENSE-MPL-2.0"])
def test_license_names_from_real_wheel_metadata_are_preserved(name):
    assert legal_name("component/" + name)


def test_library_implementation_is_not_mistaken_for_license_text():
    assert not legal_name("library/implementation.py")
    assert not legal_name("ci/check_wheel_licenses.py")


def test_wrong_push_remote_stops_before_any_remote_call(monkeypatch):
    monkeypatch.setattr(guard, "config", lambda: {"repository": "owner/approved"})
    monkeypatch.setattr(guard.subprocess, "check_output", lambda *_a, **_kw: pytest.fail("No network is allowed"))
    with pytest.raises(ValueError, match="destination"):
        guard.check_push("origin", "https://github.com/owner/private-history.git")


def test_contributor_fork_is_not_an_upstream_push_destination(monkeypatch):
    monkeypatch.setattr(guard, "config", lambda: {
        "repository": "owner/approved",
        "allow_public_repository": True,
    })
    monkeypatch.setattr(guard.subprocess, "check_output", lambda *_a, **_kw: pytest.fail("No remote check expected"))
    with pytest.raises(ValueError, match="destination"):
        guard.check_push("origin", "https://github.com/contributor/fork.git")


def test_swiftui_review_is_bound_to_branch_and_every_outgoing_commit(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    monkeypatch.setattr(guard, "ROOT", checkout)
    guard.git("init")
    guard.git("config", "user.email", "review@example.invalid")
    guard.git("config", "user.name", "Review Test")
    guard.git("commit", "--allow-empty", "-m", "Baseline")
    previous = guard.git("rev-parse", "HEAD")
    source = checkout / "Workspace.swift"
    source.write_text("struct Workspace {}\n", encoding="utf-8")
    guard.git("add", "Workspace.swift")
    guard.git("commit", "-m", "Workspace")
    head = guard.git("rev-parse", "HEAD")
    review = tmp_path / "review.json"
    refs = [(guard.SWIFTUI_REVIEW_REF, previous)]
    record = {
        "repository": "owner/review", "ref": refs[0][0], "previous": previous, "head": head,
        "compound_compositions_absent": True, "measured_data_absent": True,
    }
    review.write_text(json.dumps(record), encoding="utf-8")
    guard.check_swiftui_review(review, "owner/review", head, refs)
    with pytest.raises(ValueError, match="existing development branch"):
        guard.check_swiftui_review(review, "owner/review", head, [("refs/heads/main", previous)])
    with pytest.raises(ValueError, match="every outgoing commit"):
        guard.check_swiftui_review(review, "other/review", head, refs)

    data = checkout / "placeholder.csv"
    data.write_text("header\n", encoding="utf-8")
    guard.git("add", "placeholder.csv")
    guard.git("commit", "-m", "Add temporary file")
    guard.git("rm", "placeholder.csv")
    guard.git("commit", "-m", "Remove temporary file")
    record["head"] = guard.git("rev-parse", "HEAD")
    review.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="only text source"):
        guard.check_swiftui_review(review, "owner/review", str(record["head"]), refs)


def test_publisher_rejects_development_tree_before_git_or_network(tmp_path, monkeypatch):
    monkeypatch.setattr(releases, "ROOT", tmp_path)
    monkeypatch.setattr(releases.subprocess, "check_output", lambda *_a, **_kw: pytest.fail("No Git or network allowed"))
    with pytest.raises(ValueError, match="clean publication checkout"):
        releases.identity()


def test_reviewed_reference_digest_is_required_before_assembly(tmp_path, monkeypatch):
    folder = tmp_path / "release_assets"
    folder.mkdir()
    (folder / "reference.zip").write_bytes(b"changed")
    packaging = tmp_path / "packaging"
    packaging.mkdir()
    (packaging / "reference_assets.json").write_text(json.dumps([{"name": "reference.zip", "size": 7, "digest": "sha256:" + "0" * 64}]))
    monkeypatch.setattr(releases, "ROOT", tmp_path)
    monkeypatch.setattr(releases, "identity", lambda: ("0.14.7", "synthetic"))
    monkeypatch.setattr(releases, "policy", dict)
    monkeypatch.setattr(releases, "validate_feed", lambda *_a: pytest.fail("No assembly after digest mismatch"))
    with pytest.raises(ValueError, match="reviewed source manifest"):
        releases.assemble()


@pytest.mark.parametrize("native_checksum", ["valid", "missing", "wrong-name", "wrong-digest"])
def test_release_verifies_selected_native_package_and_checksum(tmp_path, monkeypatch, native_checksum):
    version = "0.15.6"
    targets = releases.ROOT / "packaging/desktop_targets.json"
    (tmp_path / "packaging").mkdir()
    (tmp_path / "packaging/desktop_targets.json").write_bytes(targets.read_bytes())
    monkeypatch.setattr(releases, "ROOT", tmp_path)
    monkeypatch.setattr(releases, "identity", lambda: (version, "synthetic"))
    monkeypatch.setattr(releases, "policy", lambda: {
        "repository": "owner/approved", "release_policy": {"required_desktop": ["macos"]},
    })
    monkeypatch.setattr(releases, "validate_feed", lambda *_args: None)
    folder = tmp_path / "release_assets"
    folder.mkdir()
    names = [f"MaterialsDataStudio-v{version}-Setup.exe", *releases.desktop_package_names(version).values()]
    for name in names:
        package = folder / name
        package.write_bytes(name.encode("ascii"))
        if name.endswith(".dmg") and native_checksum == "missing":
            continue
        checksum = "0" * 64 if name.endswith(".dmg") and native_checksum == "wrong-digest" else releases.digest(package)
        checksum_name = "other.dmg" if name.endswith(".dmg") and native_checksum == "wrong-name" else name
        (folder / (name + ".sha256")).write_text(f"{checksum}  {checksum_name}\n", encoding="ascii")
    assets = [{"name": item.name, "sha256": releases.digest(item), "bytes": item.stat().st_size} for item in folder.iterdir()]
    manifest = folder / "release-manifest.json"
    manifest.write_text(json.dumps({"version": version, "source_commit": "synthetic", "repository": "owner/approved", "assets": assets}))
    sums = [f"{item['sha256']}  {item['name']}\n" for item in assets]
    (folder / "SHA256SUMS").write_text("".join(sums) + f"{releases.digest(manifest)}  {manifest.name}\n", encoding="ascii")
    if native_checksum == "valid":
        assert releases.verify_local(desktop=("linux",))["assets"] == assets
    else:
        with pytest.raises(ValueError, match=r"checksum pair mismatch: .*macos-arm64\.dmg"):
            releases.verify_local()


def test_macos_release_scans_the_private_archive_and_omits_it_from_release_assets(tmp_path, monkeypatch):
    version = "0.15.6"
    dmg = releases.desktop_package_names(version)["macos"]
    audit_name = dmg + ".audit.tar.gz"
    folder = tmp_path / "release_assets"
    folder.mkdir()
    for name in (dmg, "release-manifest.json", "SHA256SUMS"):
        (folder / name).write_bytes(b"synthetic")
    asset = {"name": dmg, "bytes": (folder / dmg).stat().st_size, "sha256": releases.digest(folder / dmg)}
    monkeypatch.setattr(releases, "ROOT", tmp_path)
    monkeypatch.setattr(releases, "desktop_package_names", lambda _version: {"macos": dmg})
    monkeypatch.setattr(releases, "verify_local", lambda **_: {"assets": [asset], "version": version, "signature": "Valid"})
    monkeypatch.setattr(releases, "policy", dict)
    monkeypatch.setattr(PrivacyAudit, "local", lambda _root: PrivacyAudit({"literals": ["synthetic-id-720"]}))

    def write_audit(data):
        with tarfile.open(folder / audit_name, "w:gz") as archive:
            member = tarfile.TarInfo("Application/metadata.txt")
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
        return releases.digest(folder / audit_name)

    with pytest.raises(ValueError, match="requires its private audit archive"):
        releases.checked_assets(("macos",), build_files={dmg: asset["sha256"]})
    build_files = {dmg: asset["sha256"], audit_name: write_audit(b"synthetic-id-720")}
    with pytest.raises(ValueError, match="privacy check matched text"):
        releases.checked_assets(("macos",), build_files=build_files)
    reviewed_digest = write_audit(b"safe synthetic metadata")
    with pytest.raises(ValueError, match="differs from the official build"):
        releases.checked_assets(("macos",), build_files=build_files)
    build_files[audit_name] = reviewed_digest
    result = releases.checked_assets(("macos",), build_files=build_files)
    assert set(result) == {dmg, "release-manifest.json", "SHA256SUMS"}


def test_private_history_root_is_rejected(monkeypatch):
    monkeypatch.setattr(guard, "config", lambda: {"baseline_id": "reviewed", "baseline_commit": "clean-root"})
    monkeypatch.setattr(guard, "git", lambda *args: "old-root" if args[0] == "rev-list" else "reviewed")
    with pytest.raises(ValueError, match="Private development history"):
        guard.history_checks()


def test_merging_another_root_is_rejected(monkeypatch):
    monkeypatch.setattr(guard, "git", lambda *_args: "one\ntwo")
    with pytest.raises(ValueError, match="exactly one"):
        guard.history_checks()


def test_feed_cannot_reference_another_channel_version_or_path(tmp_path):
    payload = {"Assets": [{"PackageId": "MaterialsDataStudio", "Version": "0.14.7", "Type": "Full", "FileName": "../escape.nupkg"}]}
    (tmp_path / "releases.win.json").write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="identity"):
        releases.validate_feed(tmp_path, "0.14.7")


def test_new_update_feeds_require_bilingual_notes_before_publish(tmp_path):
    (tmp_path / "releases.win.json").write_text(json.dumps({"Assets": [{}]}))
    with pytest.raises(ValueError, match="bilingual release notes"):
        releases.validate_feed(tmp_path, "0.15.0")


def test_repacking_notices_preserves_payload_and_original_archive(tmp_path):
    source = tmp_path / "original.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("database.part1", b"synthetic-data" * 100)
        archive.writestr("manifest.json", '{"synthetic":true}')
        archive.writestr("NOTICE.txt", "old local-only wording")
    original = source.read_bytes()
    target = tmp_path / "prepared.zip"
    result = notices.repackage(source, target, "CC BY 4.0 / attribution", "出典とライセンス")
    assert source.read_bytes() == original
    assert len(result["unchanged_payloads"]) == 2
    with zipfile.ZipFile(target) as archive:
        assert archive.read("database.part1") == b"synthetic-data" * 100
        assert archive.read("NOTICE.txt") == b"CC BY 4.0 / attribution"
        assert archive.read("NOTICE_JA.txt").decode() == "出典とライセンス"
        assert len(archive.namelist()) == len(set(archive.namelist()))


def test_published_release_is_never_replaced(monkeypatch):
    monkeypatch.setattr(releases, "target_repository", lambda: {"full_name": "owner/approved", "private": True})
    monkeypatch.setattr(releases, "identity", lambda: ("0.14.7", "same-commit"))
    monkeypatch.setattr(releases, "api", lambda endpoint, **_kw: {"sha": "same-commit"} if endpoint.endswith("/commits/v0.14.7") else pytest.fail("No mutation allowed"))
    monkeypatch.setattr(releases, "all_releases", lambda _repo: [{"tag_name": "v0.14.7", "draft": False}])
    with pytest.raises(ValueError, match="immutable"):
        releases.draft()


def test_reused_repository_name_does_not_bypass_identity_check(monkeypatch):
    monkeypatch.setattr(releases, "policy", lambda: {"repository": "owner/approved", "repository_id": 2})
    monkeypatch.setattr(releases, "api", lambda *_a: {"full_name": "owner/approved", "id": 1, "private": True})
    with pytest.raises(ValueError, match="Wrong publication repository"):
        releases.target_repository()


def test_privacy_audit_checks_removed_content_in_an_intermediate_commit(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-b", "main")
    git("config", "user.name", "Publication Test")
    git("config", "user.email", "publication@example.invalid")
    tracked = tmp_path / "fixture.txt"
    tracked.write_text("test sample only", encoding="utf-8")
    git("add", ".")
    git("commit", "-m", "Audited baseline")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    tracked.write_text("synthetic-research-id-519", encoding="utf-8")
    git("commit", "-am", "Intermediate fixture")
    tracked.write_text("test sample only", encoding="utf-8")
    git("commit", "-am", "Clean current fixture")
    with pytest.raises(ValueError, match=r"matched text in fixture\.txt"):
        git_scan(tmp_path, git("rev-parse", "HEAD"), PrivacyAudit({"literals": ["synthetic-research-id-519"]}))


def test_privacy_audit_opens_nested_package_members():
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as inner:
        inner.writestr("metadata.txt", "Ｓｙｎｔｈｅｔｉｃ－ｉｄ－７２０")
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as archive:
        archive.writestr("nested.zip", payload.getvalue())
    outer.seek(0)
    with pytest.raises(ValueError, match=r"matched text in package\.zip/nested\.zip/metadata\.txt"):
        PrivacyAudit({"literals": ["synthetic-id-720"]}).scan("package.zip", outer)


def test_only_pinned_upstream_test_fixtures_can_fall_back_to_raw_scanning():
    def bundle(data: bytes, *, folder: str = "Tests", directory: str = "sources", fixture: str = "picker.png"):
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w:xz") as inner:
            member = tarfile.TarInfo(f"module/{folder}/{fixture}")
            member.size = len(data)
            inner.addfile(member, io.BytesIO(data))
        outer = io.BytesIO()
        archive_bytes = payload.getvalue()
        with zipfile.ZipFile(outer, "w") as archive:
            archive.writestr(f"{directory}/upstream.tar.xz", archive_bytes)
        outer.seek(0)
        return outer, hashlib.sha256(archive_bytes).hexdigest()

    def check(data, pin=None, *, bundle_name="Test-CorrespondingSources.zip", **kwargs):
        payload, digest = bundle(data, **kwargs)
        sources = {"upstream.tar.xz": digest if pin is True else pin} if pin is not None else {}
        audit = PrivacyAudit({"literals": ["synthetic-id-720"]}, upstream_sources=sources)
        audit.scan(bundle_name, payload)

    check(b"not an image", True)
    with pytest.raises(UnidentifiedImageError):
        check(b"not an image")
    with pytest.raises(UnidentifiedImageError):
        check(b"not an image", True, folder="assets")
    with pytest.raises(UnidentifiedImageError):
        check(b"not an image", True, directory="other")
    with pytest.raises(UnidentifiedImageError):
        check(b"not an image", True, bundle_name="package.zip")
    with pytest.raises(ValueError, match="differs from its pinned checksum"):
        check(b"not an image", "0" * 64)
    with pytest.raises(ValueError, match="matched text"):
        check(b"synthetic-id-720", True)
    valid_png = io.BytesIO()
    with Image.new("RGB", (16, 16)) as image:
        image.save(valid_png, "PNG")
    truncated = valid_png.getvalue()[:48]
    with pytest.raises(OSError, match="truncated"):
        check(truncated)
    check(truncated, True)
    with pytest.raises(zipfile.BadZipFile):
        check(b"not a ZIP file", fixture="corrupt.zip")
    check(b"not a ZIP file", True, fixture="corrupt.zip")
    check(b"not a ZIP file", True, folder="test cases", fixture="corrupt.zip")
    with pytest.raises(ValueError, match="matched text"):
        check(b"synthetic-id-720", True, fixture="corrupt.zip")
    with pytest.raises(tarfile.ReadError):
        check(b"not a tar file", fixture="corrupt.tar.gz")
    check(b"not a tar file", True, folder="test cases", fixture="corrupt.tar.gz")
    metadata = PngInfo()
    metadata.add_text("notes", "x" * (MAX_TEXT_CHUNK + 1), zip=True)
    oversized = io.BytesIO()
    with Image.new("RGB", (16, 16)) as image:
        image.save(oversized, "PNG", pnginfo=metadata)
    with pytest.raises(ValueError, match="Decompressed data too large"):
        check(oversized.getvalue())
    check(oversized.getvalue(), True)


def test_package_selection_keeps_windows_only_changes_separate():
    assert package_targets(["README.md", "packaging/build_installer.ps1"]) == {"windows"}
    assert package_targets(["docs/user_manual.md"]) == set()
    assert package_targets(["packaging/macos_entitlements.plist", "src/materials_data_studio/integrations/linux_files.py"]) == {"linux", "macos"}
    assert package_targets(["src/materials_data_studio/modules/xrd/native_xrd.rs"]) == {"linux", "macos", "windows"}
    assert package_targets([".github/workflows/ci.yml"]) == set()
    assert package_targets([".github/workflows/release.yml"]) == {"linux", "macos", "windows"}


def test_ci_plan_classifies_only_known_low_impact_changes():
    assert plan(["README.md", "docs/user_manual.md"]) == ("docs", set())
    assert plan(["README.md", "src/materials_data_studio/modules/xrd/cache.py"]) == ("focused", {"xrd"})
    assert plan(["src/materials_data_studio/plotting/backend.py", "tests/ppms/test_session.py"]) == (
        "focused", {"plotting", "ppms"},
    )
    assert plan(["uv.lock", "tests/xrd/test_parser.py"]) == ("full", set())
    assert plan(["src/materials_data_studio/app.py"]) == ("full", set())


def test_release_reuses_only_successful_ci_for_the_exact_tree(monkeypatch):
    repository = "owner/project"
    owner = {"full_name": repository}
    pr = {"number": 12, "merged_at": "synthetic", "merge_commit_sha": "merged", "base": {"ref": "main"},
          "head": {"sha": "head", "repo": owner}}
    run = {"id": 34, "run_attempt": 2, "head_sha": "head", "head_repository": owner, "event": "pull_request",
           "conclusion": "success", "path": ".github/workflows/ci.yml", "pull_requests": [{"number": 12}]}
    jobs = [{"name": name, "conclusion": "success"} for name in ("publication", "test (3.12)", "test (3.14)")]
    responses = {"commits/merged/pulls": [pr], "actions/runs/34/attempts/2/jobs": {"jobs": jobs},
                 "actions/workflows/ci.yml/runs?event=pull_request&status=success&head_sha=head": {"workflow_runs": [run]}}
    monkeypatch.setattr(ci_test_plan, "git", lambda *args: "merged" if args[-1] == "HEAD" else "tag-tree")
    monkeypatch.setattr(ci_test_plan, "api", lambda _repository, route: responses[route])
    evidence = ["wrong-tree"]

    def download(args, **_kwargs):
        assert "tested-pr-tree-2" in args
        (Path(args[-1]) / "tree.txt").write_text(evidence[0], encoding="ascii")

    monkeypatch.setattr(ci_test_plan.subprocess, "run", download)
    assert not ci_test_plan.tag_has_pr_evidence(repository)
    evidence[0] = "tag-tree"
    assert ci_test_plan.tag_has_pr_evidence(repository)
    jobs[-1]["conclusion"] = "failure"
    assert not ci_test_plan.tag_has_pr_evidence(repository)


@pytest.mark.parametrize("desktop", [(), ("linux",), ("macos",), ("linux", "macos")])
def test_release_notes_link_only_the_selected_platforms(desktop):
    template = "{{DESKTOP_EN}}\n\n{{DESKTOP_JA}}\n\n{{VERSION}}"
    notes = releases.render_release_notes(template, "0.17.1", "owner/project", desktop)
    assert "{{" not in notes
    assert ("Developer ID signature" in notes and "Appleの公証なし" in notes) == ("macos" in desktop)
    for platform, suffix in (("linux", "linux-x86_64.tar.gz"), ("macos", "macos-arm64.dmg")):
        link = f"https://github.com/owner/project/releases/download/v0.17.1/MaterialsDataStudio-v0.17.1-{suffix}"
        assert notes.count(link) == (2 if platform in desktop else 0)


def test_stable_release_only_cleans_stable_history_and_preserves_mac_assets(monkeypatch):
    version = "0.22.0"
    commit = "a" * 40
    tag = "v" + version
    old_dmg = releases.desktop_package_names("0.21.0")["macos"]
    archived = {"name": old_dmg, "size": 42, "digest": "sha256:" + "b" * 64}
    stable = {"tag_name": "v0.21.0", "draft": False, "prerelease": False, "assets": [archived]}
    dev = {"tag_name": "v0.22.0-dev.1", "draft": False, "prerelease": True}
    monkeypatch.setattr(releases, "target_repository", lambda: {"full_name": "owner/repo"})
    monkeypatch.setattr(releases, "identity", lambda: (version, commit))
    monkeypatch.setattr(releases, "api", lambda endpoint: {"sha": commit} if endpoint.endswith(tag) else {})
    monkeypatch.setattr(releases, "all_releases", lambda _repository: [stable, dev])

    _, _, _, prior, _ = releases.release_context()
    assert prior == [stable]
    with pytest.raises(ValueError, match="historical macOS package"):
        releases.verify_retained_macos(prior, {})
    releases.verify_retained_macos(prior, {old_dmg: {"size": archived["size"], "digest": archived["digest"]}})


def test_macos_development_promotion_keeps_the_stable_latest(monkeypatch, tmp_path):
    from scripts import publish_macos_development

    version = "0.22.0-dev.1"
    commit = "a" * 40
    checksum = "b" * 64
    approved = {"SHA256SUMS": {"size": 42, "digest": "sha256:" + checksum}}
    draft = {"id": 1, "tag_name": "v" + version, "draft": True, "prerelease": True, "html_url": "https://example.com"}
    calls = []
    monkeypatch.setattr(releases, "target_repository", lambda: {"full_name": "owner/repo"})
    monkeypatch.setattr(releases, "all_releases", lambda _repository: [draft])
    monkeypatch.setattr(releases.subprocess, "check_output", lambda *_args, **_kwargs: commit)
    monkeypatch.setattr(publish_macos_development, "checked_assets", lambda *_args: approved)
    monkeypatch.setattr(releases, "verify_remote", lambda *args: calls.append(args))

    def api(endpoint, *, method="GET", payload=None):
        if method == "GET":
            return {"sha": commit}
        calls.append((endpoint, method, payload))

    monkeypatch.setattr(releases, "api", api)
    with pytest.raises(ValueError, match="approved SHA256SUMS"):
        publish_macos_development.publish("promote", version, tmp_path, notes=None, checksum="wrong")
    assert calls == []
    publish_macos_development.publish("promote", version, tmp_path, notes=None, checksum=checksum)
    assert calls == [
        ("owner/repo", 1, approved),
        ("repos/owner/repo/releases/1", "PATCH", {"draft": False, "prerelease": True, "make_latest": "false"}),
    ]


@pytest.mark.parametrize("ref", ["refs/tags/v0.17.4", "refs/tags/v0.17.4-dev.1", "refs/tags/v0.17.5-dev.10"])
def test_publication_allows_current_stable_and_macos_development_tags(ref):
    guard.validate_release_tag(ref, "0.17.4")


@pytest.mark.parametrize("ref", [
    "refs/tags/v0.17.5", "refs/tags/v0.17.3-dev.1", "refs/tags/v0.17.5-beta.1",
    "refs/tags/v0.17.5-dev.0", "refs/tags/0.17.5-dev.1",
])
def test_publication_rejects_unrelated_tags(ref):
    with pytest.raises(ValueError):
        guard.validate_release_tag(ref, "0.17.4")


def test_macos_ci_checks_existing_run_before_reusing_the_dmg(monkeypatch):
    from scripts import macos_development_ci as ci

    valid = {
        "conclusion": "success", "event": "workflow_dispatch", "head_branch": "main",
        "path": ".github/workflows/macos-development.yml", "head_sha": "a" * 40,
    }
    monkeypatch.setattr(ci.release, "api", lambda _route: valid)
    assert ci.read_source("owner/repo", "123") == valid["head_sha"]
    valid["head_branch"] = "unreviewed"
    with pytest.raises(ValueError, match="from main"):
        ci.read_source("owner/repo", "123")


def test_macos_ci_refuses_changed_asset_before_creating_a_tag(monkeypatch, tmp_path):
    from scripts import macos_development_ci as ci

    version, commit = "0.22.0-dev.1", "a" * 40
    assets = {}
    for filename in ci.asset_names(version):
        path = tmp_path / filename
        path.write_bytes(b"reviewed content")
        assets[filename] = {"digest": "sha256:" + ci.release.digest(path), "size": path.stat().st_size}
    (tmp_path / ci.MANIFEST).write_text(json.dumps({
        "repository": "owner/repo", "version": version, "source_commit": commit, "assets": assets,
    }), encoding="utf-8")
    (tmp_path / "SHA256SUMS").write_bytes(b"substituted content")
    monkeypatch.setattr(ci.release, "api", lambda *_args, **_kwargs: pytest.fail("Unexpected GitHub call"))
    with pytest.raises(ValueError, match="changed before publication"):
        ci.publish("owner/repo", version, tmp_path, commit)
