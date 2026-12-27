"""Dispatch only relevant Qt events across all open workspaces."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject
from shiboken6 import isValid


class _Router(QObject):
    def __init__(self, application: QObject) -> None:
        super().__init__(application)
        self.routes: dict[QEvent.Type, list[QObject]] = {}

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        handlers = self.routes.get(event.type())
        if handlers:
            for handler in handlers:
                if isValid(handler) and handler.eventFilter(watched, event):
                    return True
        return False


def listen(application: QObject, handler: QObject, *types: QEvent.Type) -> None:
    """Share one Python callback and retain Qt's newest-first filter order."""
    router = getattr(application, "_mds_event_router", None)
    if router is None:
        router = _Router(application)
        application.installEventFilter(router)
        application._mds_event_router = router  # type: ignore[attr-defined]
    for kind in types:
        router.routes.setdefault(kind, []).insert(0, handler)
