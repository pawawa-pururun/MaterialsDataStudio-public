"""Best-effort task registration under the AppUserModelID used by Velopack."""
from __future__ import annotations

import ctypes as ct
import logging
import sys
from contextlib import ExitStack
from pathlib import Path
from uuid import UUID

from materials_data_studio.ui.localization import tr

TASKS = (
    ("Open Materials Analysis", "--analysis"),
    ("Open Graph Editor", "--graph"),
    ("Show Welcome Screen", "--welcome"),
)


def task_executable(executable: Path) -> Path:
    if executable.parent.name.lower() == "current":
        root = executable.parent.parent
        launcher = root / executable.name
        if launcher.is_file() and (root / "Update.exe").is_file():
            return launcher
    return executable


class GUID(ct.Structure):
    _fields_ = [("value", ct.c_ubyte * 16)]

    @classmethod
    def parse(cls, value: str) -> GUID:
        return cls.from_buffer_copy(UUID(value).bytes_le)


class PropertyKey(ct.Structure):
    _fields_ = [("guid", GUID), ("pid", ct.c_uint32)]


class PropVariant(ct.Structure):
    _fields_ = [("vt", ct.c_uint16), ("reserved", ct.c_uint16 * 3),
                ("storage", ct.c_void_p * 2)]


def _check(status: int) -> None:
    if status < 0:
        raise OSError(f"Windows Shell HRESULT 0x{status & 0xFFFFFFFF:08X}")


def _call(pointer: ct.c_void_p, index: int, result, types: tuple, *args):
    # IUnknown and the documented COM interfaces share the vtable ABI.
    table = ct.cast(pointer, ct.POINTER(ct.POINTER(ct.c_void_p))).contents
    method = ct.WINFUNCTYPE(result, ct.c_void_p, *types)(table[index])
    return method(pointer, *args)


def _release(pointer: ct.c_void_p) -> None:
    if pointer:
        _call(pointer, 2, ct.c_ulong, ())


def _create(ole, stack: ExitStack, clsid: str, iid: str) -> ct.c_void_p:
    pointer = ct.c_void_p()
    _check(ole.CoCreateInstance(ct.byref(GUID.parse(clsid)), None, 1,
                                ct.byref(GUID.parse(iid)), ct.byref(pointer)))
    stack.callback(_release, pointer)
    return pointer


def _register(executable: Path) -> None:
    ole = ct.WinDLL("ole32")
    shell = ct.WinDLL("shell32")
    status = ole.CoInitializeEx(None, 2)
    # Qt may have already initialized the current thread with a different model.
    if status != -2147417850:
        _check(status)
    with ExitStack() as stack:
        if status >= 0:
            stack.callback(ole.CoUninitialize)
        destinations = _create(ole, stack, "77f10cf0-3db5-4966-b520-b7c54fd35ed6", "6332debf-87b5-4670-90c0-5e57b408a49e")
        collection = _create(ole, stack, "2d3468c1-36a7-43b6-ac24-d3f02fd9607a", "5632b1a4-e38a-400a-928a-d4cd63230295")
        app_id = ct.c_wchar_p()
        if shell.GetCurrentProcessExplicitAppUserModelID(ct.byref(app_id)) >= 0 and app_id.value:
            stack.callback(ole.CoTaskMemFree, ct.cast(app_id, ct.c_void_p))
            _check(_call(destinations, 3, ct.c_long, (ct.c_wchar_p,), app_id.value))
        array_iid = GUID.parse("92ca9dcd-5622-4bba-a805-5e9f541bd8c9")
        slots, removed = ct.c_uint(), ct.c_void_p()
        _check(_call(destinations, 4, ct.c_long, (ct.c_void_p,) * 3,
                     ct.byref(slots), ct.byref(array_iid), ct.byref(removed)))
        stack.callback(_release, removed)
        try:
            for label, argument in TASKS:
                with ExitStack() as link_stack:
                    link = _create(ole, link_stack, "00021401-0000-0000-c000-000000000046", "000214f9-0000-0000-c000-000000000046")
                    _check(_call(link, 20, ct.c_long, (ct.c_wchar_p,), str(executable)))
                    _check(_call(link, 11, ct.c_long, (ct.c_wchar_p,), argument))
                    _check(_call(link, 17, ct.c_long, (ct.c_wchar_p, ct.c_int), str(executable), 0))
                    store = ct.c_void_p()
                    property_iid = GUID.parse("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99")
                    _check(_call(link, 0, ct.c_long, (ct.c_void_p, ct.c_void_p), ct.byref(property_iid), ct.byref(store)))
                    link_stack.callback(_release, store)
                    title_key = PropertyKey(GUID.parse("f29f85e0-4ff9-1068-ab91-08002b27b3d9"), 2)
                    title = ct.create_unicode_buffer(tr(label))
                    prop = PropVariant()
                    prop.vt = 31  # VT_LPWSTR, borrowed for SetValue.
                    prop.storage[0] = ct.cast(title, ct.c_void_p).value
                    _check(_call(store, 6, ct.c_long, (ct.c_void_p, ct.c_void_p), ct.byref(title_key), ct.byref(prop)))
                    _check(_call(store, 7, ct.c_long, ()))
                    # IObjectCollection follows IObjectArray's GetCount/GetAt.
                    _check(_call(collection, 5, ct.c_long, (ct.c_void_p,), link))
            _check(_call(destinations, 7, ct.c_long, (ct.c_void_p,), collection))
            _check(_call(destinations, 8, ct.c_long, ()))
        except Exception:
            _call(destinations, 11, ct.c_long, ())
            raise


def register_jump_list() -> None:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    try:
        _register(task_executable(Path(sys.executable)))
    except Exception:
        logging.getLogger(__name__).warning("Could not register Windows Jump List tasks", exc_info=True)
