# -*- coding: utf-8 -*-
"""Windows SMTC (GlobalSystemMediaTransportControlsSessionManager): any players
shown in the Windows media flyout (browsers, Spotify, foobar2000 with a plugin, ...).

Optional dependency: pip install winrt-runtime winrt-Windows.Media.Control
winrt-Windows.Foundation. Without it the source is turned off with a log entry.
"""
import asyncio
import datetime
import logging
import re
import time

from .base import PAUSED, PLAYING, Player, PlayerError, Track

log = logging.getLogger(__name__)

try:
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as _Manager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as _Status,
    )
except Exception:  # ImportError or a WinRT load failure
    _Manager = _Status = None

AVAILABLE = _Manager is not None


BROWSER_MARKS = ("chrome", "msedge", "firefox", "opera", "brave", "vivaldi", "yandex",
                 "browser", "chromium", "waterfox", "librewolf", "floorp")
# Firefox registers in Windows not by name but by a hash of its install path: 308046B0AF4A39CB.
_FIREFOX_AUMID = re.compile(r"[0-9A-F]{16}")


def is_browser(aumid):
    aumid = aumid or ""
    if _FIREFOX_AUMID.fullmatch(aumid):
        return True
    return any(mark in aumid.lower() for mark in BROWSER_MARKS)


def pick_session(current, sessions, hide_browser, aumid_of):
    """Which media flyout session to read. Usually the current one; if the browser is hidden and
    the current session is a browser, the first other one (Spotify may be playing alongside)."""
    if not hide_browser or current is None or not is_browser(aumid_of(current)):
        return current
    for session in sessions:
        if not is_browser(aumid_of(session)):
            return session
    return None


def app_name(aumid):
    """'Spotify.exe' / 'Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic' → short name."""
    name = (aumid or "").split("!")[-1].rsplit("\\", 1)[-1]
    if name.lower().endswith(".exe"):
        name = name[:-4]
    return name.split(".")[-1] or "SMTC"


def _seconds(value):
    if isinstance(value, datetime.timedelta):
        return value.total_seconds()
    try:
        return float(value) / 1e7  # TimeSpan in 100 ns ticks
    except (TypeError, ValueError):
        return 0.0


def timeline_values(start, end, position, updated, now_utc=None):
    """(length, position, measured) from SMTC timeline properties.

    The app reports the position only now and then; `updated` says when. Apps that report
    nothing give zeros: then the position is unknown."""
    length = max(0.0, _seconds(end) - _seconds(start))
    if not length:
        return 0.0, None, 0.0
    pos = max(0.0, _seconds(position) - _seconds(start))
    measured = time.monotonic()
    if isinstance(updated, datetime.datetime) and updated.year > 1970:
        now_utc = now_utc or datetime.datetime.now(datetime.timezone.utc)
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=datetime.timezone.utc)
        measured -= max(0.0, (now_utc - updated).total_seconds())
    return length, pos, measured


def timeline(session):
    try:
        t = session.get_timeline_properties()
        return timeline_values(t.start_time, t.end_time, t.position, t.last_updated_time)
    except (OSError, AttributeError, TypeError, ValueError, OverflowError):
        return 0.0, None, 0.0


class SmtcPlayer(Player):
    name = "smtc"

    def __init__(self, interval=1.0, ignore=(), hide_paused_browser=True, hide_browser=False):
        if not AVAILABLE:
            raise PlayerError("SMTC unavailable: winrt-Windows.Media.Control is not installed")
        self.interval = interval
        self.ignore = tuple(x.lower() for x in ignore)  # AUMIDs we read directly
        self.hide_paused_browser = hide_paused_browser
        self.hide_browser = hide_browser
        self._loop = asyncio.new_event_loop()
        self._manager = None

    async def _poll(self):
        if self._manager is None:
            self._manager = await _Manager.request_async()
        session = pick_session(self._manager.get_current_session(),
                               self._manager.get_sessions(), self.hide_browser,
                               lambda s: s.source_app_user_model_id)
        if session is None:
            return None
        aumid = session.source_app_user_model_id or ""
        if any(x in aumid.lower() for x in self.ignore):
            return None
        status = session.get_playback_info().playback_status
        if status == _Status.PLAYING:
            state = PLAYING
        elif status == _Status.PAUSED:
            if self.hide_paused_browser and is_browser(aumid):
                return None  # a video forgotten on pause shouldn't hang over the game
            state = PAUSED
        else:
            return None
        props = await session.try_get_media_properties_async()
        title = (props.title or "").strip()
        if not title:
            return None
        album = (props.album_title or "").strip()
        artist = (props.artist or props.album_artist or "").strip()
        length, position, measured = timeline(session)
        return Track(title=title, album=album, artist=artist, state=state,
                     source=app_name(aumid), length=length, position=position,
                     measured=measured)

    def poll(self):
        try:
            return self._loop.run_until_complete(self._poll())
        except OSError as e:  # WinRT exceptions arrive as OSError
            self._manager = None
            raise PlayerError("SMTC: %s" % e) from e

    def close(self):
        self._loop.close()
