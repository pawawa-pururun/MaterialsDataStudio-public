"""Independent workspace routing, lifetime and safe document restoration."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QMenu, QMessageBox, QPushButton, QToolButton
from shiboken6 import isValid

from materials_data_studio.core.project_state import ProjectState
from materials_data_studio.core.recent_documents import (
    change_recent,
    recent_documents,
    remember_document,
)
from materials_data_studio.core.session import save_session
from materials_data_studio.core.settings import create_settings
from materials_data_studio.core.startup_routing import (
    RESTORE_SETTING,
    STARTUP_SETTING,
    StartupRequest,
    parse_startup,
)
from materials_data_studio.integrations.document_open import workspace_request
from materials_data_studio.integrations.windows_jump_list import task_executable
from materials_data_studio.tools.graph_document import save_graph_document
from materials_data_studio.tools.graph_waves import empty_document
from materials_data_studio.ui.workspace_controller import WorkspaceController


@pytest.fixture
def manager(qapp, monkeypatch, tmp_path):
    monkeypatch.setenv("MDS_SETTINGS_DIRECTORY", str(tmp_path / "settings"))
    monkeypatch.setenv("MDS_RECOVERY_DIRECTORY", str(tmp_path / "recovery"))
    old_quit = qapp.quitOnLastWindowClosed()
    controller = WorkspaceController(qapp)
    yield controller
    qapp.commitDataRequest.disconnect(controller._system_shutdown)
    for window in controller.live():
        window._update_shutdown_approved = True
        window.close()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    controller.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp._mds_workspaces = None
    qapp.setQuitOnLastWindowClosed(old_quit)


def drain() -> None:
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


def test_document_routing_uses_file_type_and_preserves_independent_windows(manager, tmp_path):
    analysis_path = tmp_path / "Synthetic session 測定.mdss"
    graph_path = tmp_path / "Synthetic graph 図.mdsg"
    save_session(ProjectState(), analysis_path)
    save_graph_document(graph_path, empty_document())
    manager.deliver(StartupRequest((graph_path,), "analysis"))
    assert not manager.live("analysis") and len(manager.live("graph")) == 1
    graph: Any = manager.live("graph")[0]
    manager.deliver(StartupRequest((graph_path, analysis_path)))
    analysis: Any = manager.live("analysis")[0]
    assert graph is manager.live("graph")[0]
    assert analysis.state.path == analysis_path
    assert graph.editor.path == graph_path
    assert graph.parent() is None and analysis.parent() is None

    graph.editor.saved = False
    assert analysis.close()
    drain()
    assert not isValid(analysis) and isValid(graph)
    assert graph.editor.dirty
    new_analysis = manager.open_workspace("analysis")
    graph.editor.saved = True
    assert graph.close()
    drain()
    assert isValid(new_analysis) and not manager.live("graph")
    assert new_analysis.close()
    drain()
    assert not manager.live()


def test_welcome_stays_on_failed_import_and_closes_after_new_workspace(manager, monkeypatch, tmp_path):
    manager.deliver(StartupRequest())
    welcome: Any = manager.live("welcome")[0]
    from materials_data_studio.ui.localization import set_language

    set_language("ja")
    assert welcome.recent.accessibleName() == "最近使ったファイル"
    set_language("en")
    assert welcome.recent.accessibleName() == "Recent Files"
    from PySide6.QtWidgets import QLabel
    assert [column.text() for column in welcome.recent_header.findChildren(QLabel)] == ["Name", "Path", "Last opened"]
    monkeypatch.setattr(QMessageBox, "warning", lambda *_: None)
    monkeypatch.setattr("materials_data_studio.ui.main_window.show_error", lambda *_: None)
    manager.deliver(StartupRequest((tmp_path / "Missing.mdsg",)))
    assert manager.live("welcome") == [welcome]
    bad = tmp_path / "Bad.mdss"
    bad.write_bytes(b"not a session")
    manager.deliver(StartupRequest((bad,)))
    drain()
    assert manager.live("welcome") == [welcome]
    next(button for button in welcome.findChildren(QPushButton) if button.text() == "New Graph Document").click()
    drain()
    assert not isValid(welcome) and len(manager.live("graph")) == 1
    graph = manager.live("graph")[0]
    menu = graph.findChild(QToolButton, "WorkspaceMenuButton")
    assert menu is not None
    contents = menu.menu()
    assert isinstance(contents, QMenu)
    manager.populate_menu(contents, graph)
    entries = contents.findChild(QMenu, "WorkspaceOpenWindows")
    assert entries is not None and entries.actions()[0].isChecked()
    next(action for action in contents.actions() if action.text() == "Open Materials Analysis").trigger()
    assert manager.live("analysis")
    manager.open_workspace("welcome").close()
    drain()
    assert manager.live("graph") == [graph]


def test_startup_restore_keeps_saved_workspace_and_skips_missing(manager, tmp_path):
    saved = tmp_path / "Saved.mdsg"
    save_graph_document(saved, empty_document())
    settings = create_settings()
    settings.setValue(STARTUP_SETTING, "restore")
    settings.setValue(RESTORE_SETTING, json.dumps([
        {"kind": "graph", "path": str(saved)},
        {"kind": "analysis", "path": str(tmp_path / "Missing.mdss")},
    ]))
    manager.deliver(StartupRequest())
    assert len(manager.live("graph")) == 1
    assert not manager.live("analysis") and not manager.live("welcome")
    assert manager.prepare_restart() == ["--restore-workspaces"]


def test_close_cancel_checks_only_the_owned_document(manager, monkeypatch):
    analysis = manager.open_workspace("analysis")
    graph = manager.create_workspace("graph")
    graph.editor.saved = False
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Cancel)
    assert not graph.close()
    assert analysis.close()
    drain()
    assert manager.live("graph") == [graph] and graph.editor.dirty


def test_recent_pinning_and_removal_are_shared(manager, tmp_path):
    analysis, graph = tmp_path / "Session.mdss", tmp_path / "Figure.mdsg"
    remember_document(analysis)
    change_recent(analysis, pinned=True)
    remember_document(graph)
    remember_document(analysis)
    assert [Path(item.path) for item in recent_documents()] == [analysis, graph]
    assert recent_documents()[0].pinned
    change_recent(analysis, pinned=None)
    assert [Path(item.path) for item in recent_documents()] == [graph]


def test_explicit_launch_and_ipc_allowlist(tmp_path):
    document = tmp_path / "Sample 測定.pxp"
    assert parse_startup(["--graph", "--analysis", str(document)]).paths == (document,)
    assert parse_startup(["--welcome", "--new-instance"]).new_instance
    assert parse_startup(["--restore-workspaces"]).workspace == "restore"
    assert workspace_request(b'{"version":2,"workspace":"welcome"}').workspace == "welcome"
    assert workspace_request(json.dumps({"version": 2, "paths": [str(document)]}).encode()).paths == (document,)
    with pytest.raises(ValueError):
        workspace_request(b'{"version":2,"workspace":"graph","command":"open"}')
    with pytest.raises(ValueError):
        workspace_request(b'{"version":2,"paths":["relative.mdsg"]}')


def test_jump_list_points_to_velopack_stable_launcher(tmp_path):
    current = tmp_path / "current"
    current.mkdir()
    binary = current / "MaterialsDataStudio.exe"
    stub = tmp_path / binary.name
    stub.touch()
    assert task_executable(binary) == binary
    (tmp_path / "Update.exe").touch()
    assert task_executable(binary) == stub


def test_startup_last_mode_activates_previously_used_workspace(manager):
    create_settings().setValue(STARTUP_SETTING, "last")
    create_settings().setValue("workspaces/last", "graph")
    manager.deliver(StartupRequest())
    assert len(manager.live("graph")) == 1 and not manager.live("analysis")


def test_h5xp_launch_uses_graph_editor_only(manager):
    path = Path(__file__).parents[1] / "reference_igor/v10_03_p2/mds_generated.h5xp"
    assert manager.open_file(path, quiet=True)
    assert not manager.live("analysis")
    window: Any = manager.live("graph")[0]
    assert window.opened_path == path and window.editor is not None


def test_recovery_center_keeps_failed_snapshot_and_recovers_into_new_window(manager, tmp_path, monkeypatch):
    from materials_data_studio.ui.recovery_center import RecoveryCenter

    bad, good = tmp_path / "Bad.mdss", tmp_path / "Good.mdss"
    bad.write_bytes(b"broken")
    save_session(ProjectState(), good)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_: None)
    center = RecoveryCenter(manager.open_workspace("welcome"))
    center.entries = [("Session", bad), ("Session", good)]
    center.table.setRowCount(2)
    center.table.selectRow(0)
    center.recover()
    assert bad.is_file() and not manager.live("analysis")
    center.table.selectRow(1)
    center.recover()
    window: Any = manager.live("analysis")[0]
    assert window.state.modified and window.state.path is None
    assert window.state.recovery_source == good and good.exists()
    center.deleteLater()


def test_welcome_empty_history_keyboard_open_and_startup_setting(manager, tmp_path, qtbot):
    from PySide6.QtCore import Qt

    window: Any = manager.open_workspace("welcome")
    assert window.recent_pages.currentIndex() == 1
    window.startup.setCurrentIndex(window.startup.findData("graph"))
    assert create_settings().value(STARTUP_SETTING) == "graph"
    create_settings().setValue(STARTUP_SETTING, "analysis")
    window.sync_startup()
    assert window.startup.currentData() == "analysis"

    path = tmp_path / ("Synthetic " + "long " * 18 + "図.mdsg")
    save_graph_document(path, empty_document())
    remember_document(path)
    window.refresh_language()
    assert window.recent_pages.currentIndex() == 0
    assert window.recent.item(0).toolTip() == str(path)
    window.recent.setCurrentRow(0)
    window.recent.setFocus()
    qtbot.keyClick(window.recent, Qt.Key.Key_Return)
    drain()
    assert not manager.live("welcome")
    assert len(manager.live("graph")) == 1



def test_welcome_manual_update_check_uses_shared_controller(manager, monkeypatch):
    from types import SimpleNamespace

    from materials_data_studio.ui import updates
    from materials_data_studio.ui.welcome import WelcomeWindow

    window = manager.open_workspace("welcome")
    assert isinstance(window, WelcomeWindow)
    calls = []
    monkeypatch.setattr(updates, "controller", lambda: SimpleNamespace(check=calls.append))
    assert not window.check_updates.icon().isNull()
    window.check_updates.click()
    assert calls == [window]


def test_welcome_new_analysis_and_cancelled_browse(manager, monkeypatch):
    from materials_data_studio.ui.welcome import QFileDialog

    window: Any = manager.open_workspace("welcome")
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_: ([], ""))
    buttons = {button.text(): button for button in window.findChildren(QPushButton)}
    buttons["Open files…"].click()
    assert manager.live("welcome") == [window]
    buttons["New Analysis Session"].click()
    drain()
    assert not manager.live("welcome") and len(manager.live("analysis")) == 1


def test_welcome_drop_and_history_removal_preserve_source(manager, tmp_path, qtbot):
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    path = tmp_path / "Synthetic.mdss"
    save_session(ProjectState(), path)
    remember_document(path)
    window: Any = manager.open_workspace("welcome")
    window._show_recent_actions(window.recent.item(0))
    menu = window.findChild(QMenu)
    assert menu is not None
    next(action for action in menu.actions() if action.text() == "Remove from Recent Files").trigger()
    menu.close()
    assert path.is_file() and window.recent_pages.currentIndex() == 1

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    drop = QDropEvent(QPointF(40, 40), Qt.DropAction.CopyAction, mime,
                      Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    window.dropEvent(drop)
    assert drop.isAccepted()
    qtbot.waitUntil(lambda: bool(manager.live("analysis")))
    assert manager.live("analysis")[0].state.path == path


def test_sequential_transfer_selects_an_open_graph_document(manager, monkeypatch, qtbot):
    import numpy as np
    from PySide6.QtWidgets import QDialog

    from materials_data_studio.modules.xrd.sequential_window import SequentialLeBailWindow
    from materials_data_studio.plotting.plot_spec import CurveSpec, PlotSpec
    from materials_data_studio.ui.plot_transfer_dialog import PlotTransferDialog

    host: Any = manager.open_workspace("analysis")
    graph: Any = manager.open_workspace("graph")
    window = host.active_widget().open_sequence()
    assert isinstance(window, SequentialLeBailWindow)
    qtbot.addWidget(window)
    window.tabs.setCurrentIndex(1)
    window.trend_spec = PlotSpec("Condition", "Lattice parameter", [
        CurveSpec(np.array([1., 2.]), np.array([4., 3.]), "Synthetic series")
    ])
    invocations = []

    def choose(dialog):
        assert dialog.parent() is window
        assert dialog.mode.findData("traces") >= 0
        dialog.mode.setCurrentIndex(dialog.mode.findData("graph"))
        invocations.append(dialog.target.currentIndex())
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PlotTransferDialog, "exec", choose)
    assert graph.editor is None
    window.send_graph()
    assert invocations == [0]
    assert manager.live("graph") == [graph]
    assert len(graph.editor.document.current.graphs) == 1
