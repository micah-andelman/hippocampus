"""Windows only: give the app's window its own taskbar identity, so it does not show up as a second icon.

The app's window belongs to the browser, and the browser gives it an id of its own, so Windows shows it as a
separate program from the Hippocampus shortcut that started it. Windows groups taskbar buttons by "app user model
ID" (learn.microsoft.com/windows/win32/shell/appids), and the id can be set on one window from outside, through the
window's property store. So, once the window exists, it gets a fixed id and is told how to start the app again
(command, icon and name), which is what "Pin to taskbar" on the open window uses. A shortcut setup makes from
scratch gets the same id, so a pin made from it and the open window are one button.

This never touches a shortcut that already exists, and never a pinned one. Every function returns False, changing
nothing, off Windows or when any call fails, so the app opens either way. Standard library only: ctypes.
"""
import ctypes
import sys
from pathlib import Path

APP_ID = "Hippocampus.App"
_STORE = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"             # IID_IPropertyStore
_APP_MODEL = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"         # the System.AppUserModel.* properties
_RELAUNCH_COMMAND, _RELAUNCH_ICON, _RELAUNCH_NAME, _ID = 2, 3, 4, 5
_WIDE_STRING = 31                                              # VT_LPWSTR


class _Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


class _Key(ctypes.Structure):
    _fields_ = [("fmtid", _Guid), ("pid", ctypes.c_uint32)]


class _Variant(ctypes.Structure):                              # a PROPVARIANT holding one string
    _fields_ = [("vt", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("r2", ctypes.c_uint16), ("r3", ctypes.c_uint16),
                ("text", ctypes.c_void_p), ("pad", ctypes.c_void_p)]


def _guid(text: str) -> _Guid:
    guid = _Guid()
    if ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(guid)) < 0:
        raise OSError("bad guid")
    return guid


def _method(store, index: int, *argtypes):
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    call = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(table[index])
    return lambda *args: call(store, *args)


def _set_strings(store, values: list[tuple[int, str]]) -> bool:
    """Set string properties, in order, on an open property store; save and release it."""
    try:
        set_value = _method(store, 6, ctypes.POINTER(_Key), ctypes.POINTER(_Variant))
        ok = True
        for pid, text in values:
            buffer = ctypes.create_unicode_buffer(text)
            value = _Variant(_WIDE_STRING, 0, 0, 0, ctypes.cast(buffer, ctypes.c_void_p), None)
            ok = set_value(ctypes.byref(_Key(_guid(_APP_MODEL), pid)), ctypes.byref(value)) >= 0 and ok
        return _method(store, 7)() >= 0 and ok                     # Commit (a window's store needs none; a file's does)
    finally:
        _method(store, 2)()                                        # Release


def _window_store(window: int):
    store = ctypes.c_void_p()
    shell = ctypes.windll.shell32
    shell.SHGetPropertyStoreForWindow.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
    if shell.SHGetPropertyStoreForWindow(ctypes.c_void_p(window), ctypes.byref(_guid(_STORE)), ctypes.byref(store)) < 0:
        return None
    return store if store.value else None


def _file_store(path: Path):
    store = ctypes.c_void_p()
    shell = ctypes.windll.shell32
    shell.SHGetPropertyStoreFromParsingName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_int,
                                                        ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
    ctypes.windll.ole32.CoInitialize(None)
    if shell.SHGetPropertyStoreFromParsingName(str(path), None, 2, ctypes.byref(_guid(_STORE)),   # 2: read and write
                                               ctypes.byref(store)) < 0:
        return None
    return store if store.value else None


def mark_window(window: int, command: str, icon: str = "") -> bool:
    """Give the app's window the app's id, and say how to start the app again from it (for Pin to taskbar).

    The relaunch command and its name only count together, and only on a window with its own id, and they are to be
    set before the id (Microsoft's pages on System.AppUserModel.RelaunchCommand and System.AppUserModel.ID)."""
    if sys.platform != "win32" or not window or not command:
        return False
    try:
        store = _window_store(window)
        if not store:
            return False
        values = [(_RELAUNCH_COMMAND, command), (_RELAUNCH_NAME, "Hippocampus")]
        if icon:
            values.append((_RELAUNCH_ICON, f"{icon},0"))           # a .ico file takes ",0", with no minus sign
        return _set_strings(store, values + [(_ID, APP_ID)])
    except Exception:
        return False


def mark_new_shortcut(shortcut: Path) -> bool:
    """Write the app's id into a shortcut setup has just made. Never call this on a shortcut that was already there:
    changing a shortcut the taskbar has pinned can leave the pin without its icon."""
    if sys.platform != "win32":
        return False
    try:
        store = _file_store(shortcut)
        return bool(store) and _set_strings(store, [(_ID, APP_ID)])
    except Exception:
        return False


def find_app_window(timeout: float = 15.0, sleep=None) -> int:
    """The app's window (found by its exact title, which only it has), waiting for it to appear. 0 if it does not."""
    if sys.platform != "win32":
        return 0
    import time
    sleep = sleep or time.sleep
    try:
        from ctypes import wintypes
        find = ctypes.windll.user32.FindWindowW
        find.restype = wintypes.HWND
        for _ in range(max(1, int(timeout / 0.05))):
            window = find("Chrome_WidgetWin_1", "Hippocampus")
            if window:
                return int(window)
            sleep(0.05)
    except Exception:
        pass
    return 0
