"""Windows only: one taskbar identity for the app's window and its shortcut.

The app's window belongs to the browser and its shortcut starts Python, so Windows takes them for two programs:
the pinned icon stays unlit and a second icon appears beside it. Windows groups by "app user model ID", so the
same ID is written on the window and on the shortcut, and the window is told how to start the app again (so
pinning the open window pins Hippocampus, not the browser). Standard library only: the few shell calls are made
through ctypes. Every function returns False, changing nothing, when a call fails or the system is not Windows.
"""
import ctypes
import sys
from pathlib import Path

APP_ID = "Hippocampus.App"
_STORE = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"            # IPropertyStore
_APP_MODEL = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"        # System.AppUserModel.*
_RELAUNCH_COMMAND, _RELAUNCH_ICON, _RELAUNCH_NAME, _ID = 2, 3, 4, 5


class _Guid(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]


class _Key(ctypes.Structure):
    _fields_ = [("fmtid", _Guid), ("pid", ctypes.c_uint32)]


class _Variant(ctypes.Structure):                             # a PROPVARIANT holding one string
    _fields_ = [("vt", ctypes.c_uint16), ("r1", ctypes.c_uint16), ("r2", ctypes.c_uint16), ("r3", ctypes.c_uint16),
                ("text", ctypes.c_wchar_p), ("pad", ctypes.c_void_p)]


def _guid(text: str) -> _Guid:
    guid = _Guid()
    ctypes.windll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(guid))
    return guid


def _method(store, index: int, *argtypes):
    table = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    call = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(table[index])
    return lambda *args: call(store, *args)


def _write(store, values: dict[int, str]) -> bool:
    """Set string values on an open property store, save and release it."""
    try:
        set_value = _method(store, 6, ctypes.POINTER(_Key), ctypes.POINTER(_Variant))
        ok = True
        for pid, text in values.items():
            key, value = _Key(_guid(_APP_MODEL), pid), _Variant(31, 0, 0, 0, text, None)     # 31: a wide string
            ok = set_value(ctypes.byref(key), ctypes.byref(value)) >= 0 and ok
        return _method(store, 7)() >= 0 and ok                    # Commit
    finally:
        _method(store, 2)()                                       # Release


def mark_window(window: int, command: str, icon: str = "") -> bool:
    """Give the app's window the shared ID, and say how to start the app again from it."""
    if sys.platform != "win32" or not window:
        return False
    try:
        store = ctypes.c_void_p()
        shell = ctypes.windll.shell32
        shell.SHGetPropertyStoreForWindow.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
        if shell.SHGetPropertyStoreForWindow(window, ctypes.byref(_guid(_STORE)), ctypes.byref(store)) < 0 or not store:
            return False
        values = {_ID: APP_ID, _RELAUNCH_COMMAND: command, _RELAUNCH_NAME: "Hippocampus"}
        if icon:
            values[_RELAUNCH_ICON] = icon
        return _write(store, values)
    except (OSError, AttributeError, ValueError):
        return False


def mark_shortcut(shortcut: Path) -> bool:
    """Write the shared ID into a .lnk file, so the taskbar treats it and the open window as one app."""
    if sys.platform != "win32":
        return False
    try:
        store = ctypes.c_void_p()
        shell = ctypes.windll.shell32
        shell.SHGetPropertyStoreFromParsingName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_int,
                                                            ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
        ctypes.windll.ole32.CoInitialize(None)
        if shell.SHGetPropertyStoreFromParsingName(str(shortcut), None, 2, ctypes.byref(_guid(_STORE)),   # 2: read and write
                                                   ctypes.byref(store)) < 0 or not store:
            return False
        return _write(store, {_ID: APP_ID})
    except (OSError, AttributeError, ValueError):
        return False
