# -*- coding: utf-8 -*-
"""AIMP via the Remote API (apiRemote.h from the AIMP SDK).

Receiver window: class "AIMP2_RemoteInfo".
Shared memory "AIMP2_RemoteInfo" (AIMPRemoteAccessMapFileSize = 2048), structure
TAIMPRemoteFileInfo (#pragma pack 1):
  +0  HeaderSize (DWORD)   +4 Active   +8 BitRate   +12 Channels   +16 Duration (ms)
  +20 FileSize (INT64)     +28 FileMark +32 SampleRate +36 TrackNumber
  +40 AlbumLength, ArtistLength, DateLength, FileNameLength, GenreLength, TitleLength (DWORD×6)
  +64 Deprecated2[6] (DWORD×6)  → sizeof = 88
Right after the header (offset HeaderSize) come UTF-16LE strings without zeros, in the same
order: Album, Artist, Date, FileName, Genre, Title. Lengths are in characters.
State: SendMessage(WM_AIMP_PROPERTY = WM_USER + 0x77,
           AIMP_RA_PROPERTY_PLAYER_STATE | AIMP_RA_PROPERTY_VALUE_GET, 0) → 0 stop, 1 pause, 2 play.
Position: the same with AIMP_RA_PROPERTY_PLAYER_POSITION → milliseconds.
"""
import ctypes
import struct
import time

from .. import win32
from .base import PAUSED, PLAYING, Player, Track, title_from_filename

WINDOW_CLASS = "AIMP2_RemoteInfo"
MAP_NAME = "AIMP2_RemoteInfo"
MAP_SIZE = 2048
WM_AIMP_PROPERTY = 0x0400 + 0x77
AIMP_RA_PROPERTY_VALUE_GET = 0
AIMP_RA_PROPERTY_PLAYER_POSITION = 0x20
AIMP_RA_PROPERTY_PLAYER_STATE = 0x40
STATE_STOPPED, STATE_PAUSED, STATE_PLAYING = 0, 1, 2
# Ask AIMP for the position at most this often for the same track and state; in between it
# runs on from the last answer (Track.position_at). A seek shows up within this time.
POSITION_RESYNC = 1.0

HEADER_SIZE = 88
LENGTHS_OFFSET = 40
FIELDS = ("album", "artist", "date", "filename", "genre", "title")


def parse_remote_info(data):
    """Parses an AIMP2_RemoteInfo memory block. Returns a dict of fields or None."""
    if len(data) < HEADER_SIZE:
        return None
    header_size, active = struct.unpack_from("<2I", data, 0)
    duration = struct.unpack_from("<I", data, 16)[0]
    lengths = struct.unpack_from("<6I", data, LENGTHS_OFFSET)
    if not HEADER_SIZE <= header_size <= 1024:
        header_size = HEADER_SIZE
    total = sum(lengths) * 2
    if header_size + total > len(data):
        return None  # garbage or a write in progress: skip this poll
    info, pos = {"active": bool(active), "duration_ms": duration}, header_size
    for name, n in zip(FIELDS, lengths):
        info[name] = data[pos:pos + n * 2].decode("utf-16-le", "replace").strip("\0").strip()
        pos += n * 2
    return info


def track_from_info(info, state, position_ms=None, measured=0.0):
    if not info or state == STATE_STOPPED:
        return None
    title = info["title"] or title_from_filename(info["filename"])
    if not title:
        return None
    return Track(title=title, album=info["album"], artist=info["artist"],
                 state=PAUSED if state == STATE_PAUSED else PLAYING, source="AIMP",
                 length=info.get("duration_ms", 0) / 1000.0,
                 position=None if position_ms is None else position_ms / 1000.0,
                 measured=measured)


class AimpPlayer(Player):
    name = "aimp"

    def __init__(self, interval=0.25):
        self.interval = interval
        self._position = None  # (track and state key, position in ms, time.monotonic())
        if win32.IS_WINDOWS:
            from ctypes import wintypes as wt
            u = win32.user32
            u.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
            u.FindWindowW.restype = wt.HWND
            u.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM,
                                              wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
            u.SendMessageTimeoutW.restype = ctypes.c_ssize_t

    def _get(self, hwnd, prop):
        res = ctypes.c_size_t(0)
        ok = win32.user32.SendMessageTimeoutW(
            hwnd, WM_AIMP_PROPERTY, prop | AIMP_RA_PROPERTY_VALUE_GET,
            0, 0x0002, 200, ctypes.byref(res))  # SMTO_ABORTIFHUNG
        return res.value if ok else None

    def _state(self, hwnd):
        return self._get(hwnd, AIMP_RA_PROPERTY_PLAYER_STATE)

    def alive(self):
        return bool(win32.user32.FindWindowW(WINDOW_CLASS, None))

    def poll(self):
        hwnd = win32.user32.FindWindowW(WINDOW_CLASS, None)
        if not hwnd:
            return None
        state = self._state(hwnd)
        if state == STATE_STOPPED:
            return None
        try:
            with win32.Mapping(MAP_NAME, win32.FILE_MAP_READ) as view:
                data = view.read(0, min(MAP_SIZE, view.size or MAP_SIZE))
        except win32.MappingError:
            return None
        info = parse_remote_info(data)
        hung = state is None
        if hung:  # AIMP hung or didn't reply: go by the Active flag
            state = STATE_PLAYING if info and info["active"] else STATE_STOPPED
        position, measured = self._position_ms(hwnd, info, state, hung, time.monotonic())
        return track_from_info(info, state, position, measured)

    def _position_ms(self, hwnd, info, state, hung, now):
        """(position in ms or None, the moment it is for). Asks AIMP only for a new track or
        state, or every POSITION_RESYNC; never if it just didn't answer (it would block again)."""
        if not info:
            return None, now
        key = (info["filename"], info["title"], info["duration_ms"], state)
        cached = self._position
        if cached and cached[0] == key and (hung or now - cached[2] < POSITION_RESYNC):
            return cached[1], cached[2]
        if hung:
            return None, now
        position = self._get(hwnd, AIMP_RA_PROPERTY_PLAYER_POSITION)
        self._position = (key, position, now) if position is not None else None
        return position, now
