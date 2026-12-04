# SPDX-License-Identifier: GPL-3.0-or-later
"""Read running Windows process names without launching a shell command."""

from __future__ import annotations

from collections import Counter
from pathlib import PureWindowsPath
import ctypes
import sys
from ctypes import wintypes


TH32CS_SNAPPROCESS = 0x00000002
ERROR_NO_MORE_FILES = 18
MAX_PROCESS_NAME = 260


class _ProcessEntry32(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * MAX_PROCESS_NAME),
    ]


def normalize_process_name(value: object) -> str:
    """Normalize a process name or full Windows path to a case-insensitive key."""
    if not isinstance(value, str):
        return ""
    name = PureWindowsPath(value.strip()).name
    if not name or name in (".", "..") or "\x00" in name:
        return ""
    return name.casefold()


def process_counts(names) -> list[dict]:
    """Aggregate raw executable names into a stable, display-ready list."""
    display_names: dict[str, str] = {}
    counts: Counter[str] = Counter()
    for value in names:
        if not isinstance(value, str):
            continue
        display = PureWindowsPath(value.strip()).name
        key = normalize_process_name(display)
        if not key:
            continue
        display_names.setdefault(key, display)
        counts[key] += 1
    return [{"name": display_names[key], "key": key, "count": counts[key]}
            for key in sorted(counts)]


def scan_running_processes() -> list[str]:
    """Return executable names visible to this user through Toolhelp32."""
    if sys.platform != "win32":
        raise OSError("本机进程扫描仅支持 Windows")

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry32)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry32)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())

    names: list[str] = []
    try:
        entry = _ProcessEntry32()
        entry.dwSize = ctypes.sizeof(entry)
        if not kernel32.Process32FirstW(handle, ctypes.byref(entry)):
            error = ctypes.get_last_error()
            if error != ERROR_NO_MORE_FILES:
                raise ctypes.WinError(error)
            return names
        while True:
            if entry.szExeFile:
                names.append(entry.szExeFile)
            if kernel32.Process32NextW(handle, ctypes.byref(entry)):
                continue
            error = ctypes.get_last_error()
            if error != ERROR_NO_MORE_FILES:
                raise ctypes.WinError(error)
            return names
    finally:
        kernel32.CloseHandle(handle)
