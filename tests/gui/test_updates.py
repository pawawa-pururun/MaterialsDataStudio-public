"""Startup opt-out, shared manual flow and cancelled restart preserve work."""
from __future__ import annotations

import json
import os
import subprocess
import sys

from PySide6.QtCore import QProcess, QTimer
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QWidget

from materials_data_studio.core.settings import create_settings
from materials_data_studio.ui import updates
from materials_data_studio.ui.localization import set_language


def make_controller(qapp, qtbot, *, macos=False):
    result = updates.UpdateController(qapp)
    result.macos = macos
    dialog = result.show()
    qtbot.addWidget(dialog)
    return result


def test_startup_opt_out_is_persistent_manual_check_still_works(qapp, qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    c = make_controller(qapp, qtbot)
    calls = []
    monkeypatch.setattr(c, "start", lambda operation: calls.append(operation))
    c.dialog.disable_startup.setChecked(True)
    assert not updates.startup_enabled()
    c.check(automatic=True)
    assert calls == []
    c.check()
    assert calls == ["check"]
    c.dialog.disable_startup.setChecked(False)
    assert updates.startup_enabled()
    c.deleteLater()


def test_release_notes_and_exact_version_link_are_shown_for_both_paths(qapp, qtbot):
    c = make_controller(qapp, qtbot)
    for automatic in (False, True):
        c.automatic = automatic
        c.plan = {"version": "0.15.1", "notes": "## English\nNew fitting\n## 日本語\n新しい機能"}
        c.offer(True)
        assert "New fitting" in c.dialog.notes.toPlainText()
        assert "新しい機能" in c.dialog.notes.toPlainText()
        assert c.release_url().endswith("/releases/tag/v0.15.1")
    c.deleteLater()


def test_cancelled_save_never_arms_update_or_closes_any_window(qapp, qtbot, monkeypatch):
    c = make_controller(qapp, qtbot)
    c.plan = {"version": "0.15.1"}
    class DirtyWindow(QWidget):
        def confirm_update_shutdown(self):
            return False
    window = DirtyWindow()
    qtbot.addWidget(window)
    monkeypatch.setattr(QApplication, "topLevelWidgets", lambda: [window])
    monkeypatch.setattr("materials_data_studio.ui.tasks.has_active_tasks", lambda: False)
    monkeypatch.setattr(updates.updates, "arm_restart", lambda *_a: __import__("pytest").fail("Must not apply"))
    c.restart()
    c.deleteLater()


def test_active_jobs_do_not_arm_updater_exit_timeout(qapp, qtbot, monkeypatch):
    c = make_controller(qapp, qtbot)
    c.plan = {"version": "0.15.1"}
    messages = []
    monkeypatch.setattr("materials_data_studio.ui.tasks.has_active_tasks", lambda: True)
    monkeypatch.setattr(QMessageBox, "information", lambda *_a: messages.append(True))
    monkeypatch.setattr(updates.updates, "arm_restart", lambda *_a: __import__("pytest").fail("Must not apply"))
    c.restart()
    assert messages == [True]
    c.deleteLater()


def test_update_actions_have_japanese_labels_and_restore_startup_check(qapp, qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    create_settings().setValue(updates.updates.STARTUP_SETTING, False)
    menu = QMenu()
    qtbot.addWidget(menu)
    updates.add_update_actions(menu, menu)
    set_language("ja")
    updates.translate_tree(menu)
    assert menu.actions()[0].text() == "アップデートを確認…"
    assert not menu.actions()[1].isChecked()
    menu.actions()[1].setChecked(True)
    assert updates.startup_enabled()
    set_language("en")


def test_notes_never_load_external_or_local_resources(qapp, qtbot):
    from PySide6.QtCore import QUrl
    browser = updates.NotesBrowser()
    qtbot.addWidget(browser)
    assert browser.loadResource(2, QUrl("file:///private.txt")) is None
    assert browser.loadResource(2, QUrl("https://example.com/pixel.png")) is None


def test_worker_keeps_gui_responsive_and_returns_a_visible_result(qapp, qtbot, monkeypatch):
    c = make_controller(qapp, qtbot)
    original = QProcess.setArguments
    response = json.dumps({"event": "result", "value": {"supported": True, "plan": None}})
    monkeypatch.setattr(QProcess, "setArguments", lambda process, _args: original(process, [
        "-c", "import time; time.sleep(.2); print(" + repr(response) + ",flush=True)"]))
    ticks = []
    QTimer.singleShot(50, lambda: ticks.append(True))
    c.check()
    qtbot.waitUntil(lambda: c.process is None, timeout=10000)
    assert ticks == [True]
    assert "latest" in c.dialog.status.text()
    c.deleteLater()


def test_failed_apply_keeps_documents_open(qapp, qtbot, monkeypatch):
    c = make_controller(qapp, qtbot)
    c.plan = {"version": "0.15.1"}
    class Document(QWidget):
        def confirm_update_shutdown(self):
            return True
    document = Document()
    qtbot.addWidget(document)
    document.show()
    monkeypatch.setattr(QApplication, "topLevelWidgets", lambda: [document])
    monkeypatch.setattr("materials_data_studio.ui.tasks.has_active_tasks", lambda: False)
    monkeypatch.setattr(updates.updates, "other_instances_running", lambda: False)
    def fail(*_args):
        raise OSError("cannot start updater")
    monkeypatch.setattr(updates.updates, "arm_restart", fail)
    messages = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *_a: messages.append(True))
    c.restart()
    assert document.isVisible() and not getattr(document, "_update_shutdown_approved", False)
    assert messages == [True]
    c.deleteLater()


def test_restart_checks_all_documents_before_arming_and_clean_shutdown(qapp, qtbot, monkeypatch):
    c = make_controller(qapp, qtbot)
    c.plan = {"version": "0.15.1"}
    events = []
    class Document(QWidget):
        def confirm_update_shutdown(self):
            events.append("confirm")
            return True
    document = Document()
    qtbot.addWidget(document)
    monkeypatch.setattr(QApplication, "topLevelWidgets", lambda: [document])
    monkeypatch.setattr("materials_data_studio.ui.tasks.has_active_tasks", lambda: False)
    monkeypatch.setattr(updates.updates, "other_instances_running", lambda: False)
    monkeypatch.setattr(updates.updates, "arm_restart", lambda *_a: events.append("arm"))
    monkeypatch.setattr(QApplication, "closeAllWindows", lambda: events.append("close"))
    monkeypatch.setattr(QApplication, "quit", lambda: events.append("quit"))
    c.restart()
    assert events == ["confirm", "arm", "close", "quit"]
    assert document._update_shutdown_approved
    c.deleteLater()


def test_downloaded_update_can_be_reopened_without_network(qapp, qtbot, monkeypatch):
    c = make_controller(qapp, qtbot)
    c.ready = True
    c.plan = {"version": "0.15.1"}
    calls = []
    monkeypatch.setattr(c, "start", lambda operation: calls.append(operation))
    c.check()
    assert calls == [] and c.ready
    c.check(force=True)
    assert calls == ["check"] and not c.ready
    c.deleteLater()


def test_a_job_started_during_save_confirmation_also_blocks_apply(qapp, qtbot, monkeypatch):
    c = make_controller(qapp, qtbot)
    c.plan = {"version": "0.15.1"}
    busy = [False]
    class Document(QWidget):
        def confirm_update_shutdown(self):
            busy[0] = True
            return True
    document = Document()
    qtbot.addWidget(document)
    monkeypatch.setattr(QApplication, "topLevelWidgets", lambda: [document])
    monkeypatch.setattr("materials_data_studio.ui.tasks.has_active_tasks", lambda: busy[0])
    monkeypatch.setattr(QMessageBox, "information", lambda *_a: None)
    monkeypatch.setattr(updates.updates, "arm_restart", lambda *_a: __import__("pytest").fail("Must not apply"))
    c.restart()
    assert not getattr(document, "_update_shutdown_approved", False)
    c.deleteLater()


def test_update_dialog_does_not_keep_application_alive_after_main_close():
    code = """
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget
from materials_data_studio.ui.updates import UpdateController
app=QApplication([])
app.setQuitOnLastWindowClosed(True)
owner=QWidget()
owner.show()
controller=UpdateController(app)
dialog=controller.show(owner)
assert dialog.parentWidget() is owner
timed_out=[]
def timeout():
    timed_out.append(True)
    app.quit()
QTimer.singleShot(100,owner.close)
QTimer.singleShot(1500,timeout)
app.exec()
assert not timed_out
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=15)
    assert result.returncode == 0, result.stderr


def test_help_setting_and_open_dialog_stay_synchronized(qapp, qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    c = make_controller(qapp, qtbot)
    monkeypatch.setattr(qapp, "_mds_update_controller", c, raising=False)
    c.dialog.disable_startup.setChecked(True)
    assert not updates.startup_enabled()
    updates.set_startup_enabled(True)
    assert not c.dialog.disable_startup.isChecked()
    create_settings().setValue(updates.updates.STARTUP_SETTING, False)
    c.show()
    assert c.dialog.disable_startup.isChecked()
    c.deleteLater()


def test_synchronous_windows_start_failure_restores_retry_controls(qapp, qtbot, monkeypatch):
    c = make_controller(qapp, qtbot)
    monkeypatch.setattr(QProcess, "start", lambda process: c.failed_start(process, QProcess.ProcessError.FailedToStart))
    c.check()
    assert c.process is None and c.dialog.action.isEnabled()
    assert c.dialog.progress.isHidden()
    c.deleteLater()


def mac_plans(repository=updates.macos_release.OFFICIAL_REPOSITORY):
    versions = ["0.21.1-dev.2", "0.21.0", "0.20.0", "0.19.0-dev.1"]
    return [{
        "repository": repository, "version": v, "release_tag": "v" + v, "filename": f"MaterialsDataStudio-v{v}-macos-arm64.dmg",
        "size": 100, "sha256": "a" * 64, "notes": f"Notes for {v}",
    } for v in versions]


def test_macos_stable_install_can_choose_dev_or_downgrade(qapp, qtbot, monkeypatch):
    monkeypatch.setattr(updates.updates, "__version__", "0.20.0")
    c = make_controller(qapp, qtbot, macos=True)
    c.offer_macos({"supported": True, "plans": mac_plans()})
    versions = c.dialog.versions
    assert versions is not None
    assert versions.currentText() == "0.21.0"
    versions.setCurrentIndex(0)
    assert c.plan is not None and c.plan["version"] == "0.21.1-dev.2"
    assert "Notes for 0.21.1-dev.2" in c.dialog.notes.toPlainText()
    assert c.release_url().endswith("/releases/tag/v0.21.1-dev.2")
    versions.setCurrentIndex(2)
    assert not c.dialog.action.isEnabled()
    versions.setCurrentIndex(3)
    assert c.dialog.action.isEnabled()
    assert c.dialog.action.text() == "Download older version"
    c.deleteLater()


def test_macos_startup_only_offers_stable_and_requires_consent(qapp, qtbot, monkeypatch, tmp_path):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(updates.updates, "__version__", "0.21.1-dev.2")
    c = make_controller(qapp, qtbot, macos=True)
    operations = []
    monkeypatch.setattr(c, "start", operations.append)
    c.automatic = True
    c.offer_macos({"supported": True, "plans": mac_plans()})
    assert c.plan is not None and c.plan["version"] == "0.21.0"
    assert c.dialog.versions.isHidden()
    assert c.dialog.recheck.text() == "Choose version…"
    assert operations == []
    c.dialog.action.click()
    assert operations == ["download"]
    c.cancel()
    c.dialog.recheck.click()
    assert c.dialog.versions.currentText() == "0.21.0"
    c.dialog.versions.setCurrentIndex(0)
    assert c.plan is not None and c.plan["version"] == "0.21.1-dev.2"
    assert operations == ["download"]
    c.deleteLater()


def test_macos_startup_offer_ignores_dev_builds_when_latest_stable_is_installed(qapp, qtbot, monkeypatch):
    monkeypatch.setattr(updates.updates, "__version__", "0.21.0")
    c = updates.UpdateController(qapp)
    c.macos = c.automatic = True
    c.offer_macos({"supported": True, "plans": mac_plans()})
    assert c.dialog is None
    c.deleteLater()


def test_macos_source_setting_switches_catalog_clears_download_and_restores_default(qapp, qtbot, monkeypatch, tmp_path):
    official = updates.macos_release.OFFICIAL_REPOSITORY
    fork = updates.macos_release.FORK_REPOSITORY
    monkeypatch.setattr(updates.macos_release, "application_update_repository", lambda: fork)
    c = make_controller(qapp, qtbot, macos=True)
    checked = []
    monkeypatch.setattr(c, "start", lambda operation: checked.append((operation, c.mac_repository)))
    sources = c.dialog.sources
    assert sources is not None
    assert sources.currentText() == "App default (pawawa-pururun)"
    c.check()
    assert checked == [("check", fork)]
    c.offer_macos({"supported": True, "plans": mac_plans(fork)})
    c.mac_download = tmp_path / "staged"
    c.mac_download.mkdir()
    c.ready = True

    sources.setCurrentIndex(sources.findData(official))
    assert checked[-1] == ("check", official)
    assert updates.macos_repository_override() == official
    assert c.plan is None and not c.ready and not (tmp_path / "staged").exists()
    assert c.release_url() == f"https://github.com/{official}/releases"
    c.offer_macos({"supported": True, "plans": mac_plans(fork)})
    assert c.plan is None
    c.offer_macos({"supported": True, "plans": mac_plans(official)})
    assert c.release_url() == f"https://github.com/{official}/releases/tag/v0.21.0"

    sources.setCurrentIndex(0)
    assert updates.macos_repository_override() is None
    assert checked[-1] == ("check", fork)
    c.deleteLater()


def test_macos_fork_without_stable_leaves_startup_silent(qapp, qtbot, monkeypatch):
    fork = updates.macos_release.FORK_REPOSITORY
    monkeypatch.setattr(updates.macos_release, "application_update_repository", lambda: fork)
    c = updates.UpdateController(qapp)
    c.macos = c.automatic = True
    c.offer_macos({"supported": True, "plans": [mac_plans(fork)[0]]})
    assert c.dialog is None
    c.deleteLater()
