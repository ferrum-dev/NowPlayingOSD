# -*- coding: utf-8 -*-
"""Shared ctypes WinAPI wrappers. On other OSes the module imports, but IS_WINDOWS = False."""
import ctypes
import os
import sys

IS_WINDOWS = sys.platform == "win32"

FILE_MAP_READ = 0x0004
FILE_MAP_WRITE = 0x0002
FILE_MAP_ALL_ACCESS = 0xF001F

ERROR_FILE_NOT_FOUND = 2
ERROR_ACCESS_DENIED = 5

if IS_WINDOWS:
    from ctypes import wintypes as wt

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)

    kernel32.OpenFileMappingW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
    kernel32.OpenFileMappingW.restype = wt.HANDLE
    kernel32.MapViewOfFile.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
    kernel32.MapViewOfFile.restype = ctypes.c_void_p
    kernel32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
    kernel32.UnmapViewOfFile.restype = wt.BOOL
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.restype = wt.BOOL
    kernel32.VirtualQuery.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    kernel32.VirtualQuery.restype = ctypes.c_size_t

    class MEMORY_BASIC_INFORMATION(ctypes.Structure):
        _fields_ = [("BaseAddress", ctypes.c_void_p), ("AllocationBase", ctypes.c_void_p),
                    ("AllocationProtect", wt.DWORD), ("PartitionId", wt.WORD),
                    ("RegionSize", ctypes.c_size_t), ("State", wt.DWORD),
                    ("Protect", wt.DWORD), ("Type", wt.DWORD)]
else:  # pragma: no cover - for tests on Linux
    kernel32 = user32 = None


class MappingError(OSError):
    pass


class Mapping:
    """Opens existing named shared memory (doesn't create it).

    Inside with, an object provides read(offset, n) / write(offset, data) / fill(...).
    """

    def __init__(self, name, access=FILE_MAP_READ):
        self.name = name
        self.access = access
        self.handle = None
        self.base = None
        self.size = 0

    def __enter__(self):
        self.handle = kernel32.OpenFileMappingW(self.access, False, self.name)
        if not self.handle:
            err = ctypes.get_last_error()
            raise MappingError(err, "OpenFileMapping(%s) failed" % self.name)
        self.base = kernel32.MapViewOfFile(self.handle, self.access, 0, 0, 0)
        if not self.base:
            err = ctypes.get_last_error()
            kernel32.CloseHandle(self.handle)
            self.handle = None
            raise MappingError(err, "MapViewOfFile(%s) failed" % self.name)
        mbi = MEMORY_BASIC_INFORMATION()
        if kernel32.VirtualQuery(self.base, ctypes.byref(mbi), ctypes.sizeof(mbi)):
            self.size = mbi.RegionSize
        return CtypesView(self.base, self.size)

    def __exit__(self, *exc):
        if self.base:
            kernel32.UnmapViewOfFile(self.base)
        if self.handle:
            kernel32.CloseHandle(self.handle)
        self.base = self.handle = None


class CtypesView:
    """Memory access by address with bounds checks (if the size is known)."""

    def __init__(self, base, size=0):
        self.base = base
        self.size = size

    def _check(self, offset, n):
        if offset < 0 or (self.size and offset + n > self.size):
            raise MappingError(0, "out of shared memory bounds: %d+%d > %d"
                               % (offset, n, self.size))

    def read(self, offset, n):
        self._check(offset, n)
        return ctypes.string_at(self.base + offset, n)

    def write(self, offset, data):
        self._check(offset, len(data))
        ctypes.memmove(self.base + offset, data, len(data))

    def fill(self, offset, n, byte=0):
        self._check(offset, n)
        ctypes.memset(self.base + offset, byte, n)


class BytesView:
    """The same API over a bytearray, for tests."""

    def __init__(self, buf):
        self.buf = buf
        self.size = len(buf)

    def read(self, offset, n):
        if offset < 0 or offset + n > len(self.buf):
            raise MappingError(0, "out of bounds")
        return bytes(self.buf[offset:offset + n])

    def write(self, offset, data):
        if offset < 0 or offset + len(data) > len(self.buf):
            raise MappingError(0, "out of bounds")
        self.buf[offset:offset + len(data)] = data

    def fill(self, offset, n, byte=0):
        self.write(offset, bytes([byte]) * n)


# ---------- processes ----------

if IS_WINDOWS:
    TH32CS_SNAPPROCESS = 0x00000002
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                    ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260)]

    kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wt.BOOL
    kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wt.BOOL
    kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel32.OpenProcess.restype = wt.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR,
                                                    ctypes.POINTER(wt.DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wt.BOOL


def process_names():
    """Set of exe names of all processes (lowercase)."""
    names = set()
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == wt.HANDLE(-1).value:
        return names
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            names.add(entry.szExeFile.lower())
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return names


def window_pid(hwnd):
    """PID of the process that owns the window, or 0."""
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_exe(pid):
    """Full path to a process's exe, or '' (no access / process ended)."""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wt.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def exe_name(path):
    return os.path.basename(path or "").lower()
