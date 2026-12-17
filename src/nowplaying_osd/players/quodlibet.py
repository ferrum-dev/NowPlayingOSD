# -*- coding: utf-8 -*-
"""Quod Libet.

1. The "Now Playing Export" plugin (plugins/quodlibet) writes JSON with the fields
   state / title / album / artist / position / duration / timestamp, and knows about pause.
2. Without the plugin, the "current" file written by QL's core (qltk/tracker.py, FSInterface):
   key=value lines (song.to_dump()), multi-valued tags repeat the key.
   The file is created when a song starts and deleted when it ends/stops and on exit.
   It knows nothing about pause. "quodlibet --status" returns nothing on Windows
   (QL's named pipe is inbound only), so pause isn't detected without the plugin.
"""
import json
import os
import time
from dataclasses import replace

from .. import win32
from .base import PAUSED, PLAYING, Player, Track, title_from_filename, wall_to_monotonic

JSON_NAME = "now_playing.json"
# If the JSON is older than current by more than this many seconds, the plugin is likely off.
STALE_JSON_SLACK = 2.0


def user_dirs():
    appdata = os.environ.get("APPDATA", "")
    home = os.path.expanduser("~")
    return [os.path.join(appdata, "Quod Libet"), os.path.join(appdata, "quodlibet"),
            os.path.join(home, ".quodlibet"), os.path.join(home, ".config", "quodlibet")]


def parse_current(text):
    """Parses the current file → dict (repeated keys are joined with ', ')."""
    tags = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if not sep:
            continue
        if key in tags and not key.startswith("~#"):
            tags[key] += ", " + value
        else:
            tags.setdefault(key, value)
    return tags


def track_from_current(tags):
    title = tags.get("title") or title_from_filename(tags.get("~filename", ""))
    if not title:
        return None
    # No position here: the file doesn't tell when playback paused.
    return Track(title=title, album=tags.get("album", ""), artist=tags.get("artist", ""),
                 state=PLAYING, source="Quod Libet", length=_number(tags.get("~#length")))


def _number(value):
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


_NO_STATE = object()


class PluginDisabled(ValueError):
    """The plugin is off (last write has "enabled": false): read the current file."""


def parse_plugin_json(text):
    """Parses the plugin JSON → Track or None (stopped / empty). ValueError on garbage,
    PluginDisabled if the plugin was turned off."""
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("Quod Libet plugin JSON: expected an object")
    if data.get("enabled") is False:
        raise PluginDisabled("plugin disabled")
    state = str(data.get("state", "")).lower()
    if state not in (PLAYING, PAUSED):
        return None
    title = str(data.get("title") or "") or title_from_filename(str(data.get("filename") or ""))
    if not title:
        return None
    position = measured = None
    if "position" in data and "timestamp" in data:
        position = _number(data.get("position"))
        measured = wall_to_monotonic(_number(data.get("timestamp")))
    return Track(title=title, album=str(data.get("album") or ""),
                 artist=str(data.get("artist") or ""), state=state, source="Quod Libet",
                 length=_number(data.get("duration")), position=position,
                 measured=measured or 0.0)


class _FileCache:
    """Rereads the file only when mtime/size changes."""

    def __init__(self):
        self.key = None
        self.value = None

    def get(self, path, parse):
        try:
            st = os.stat(path)
        except OSError:
            self.key = self.value = None
            return None, None
        key = (path, st.st_mtime_ns, st.st_size)
        if key != self.key:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:  # replaced, deleted or locked right now: as if missing
                self.key = self.value = None
                return None, None
            self.value = parse(text)
            self.key = key
        return self.value, st.st_mtime


class QuodLibetPlayer(Player):
    name = "quodlibet"

    def __init__(self, interval=0.25, check_process=True, exe="quodlibet.exe", json_path=""):
        self.interval = interval
        self.check_process = check_process
        self.exe = exe.lower()
        self.json_path = json_path
        self._json = _FileCache()
        self._current = _FileCache()
        self._proc = (0.0, False)
        self.last_source = ""  # "plugin" / "current", for the log and hints
        # The plugin's last state before it was disabled: Track, None (stopped)
        # or _NO_STATE (never seen, or it was playing).
        self._plugin_last = _NO_STATE

    def _after_disable(self, json_path, current, current_mtime):
        """The plugin is off. The current file knows nothing about pause, so a paused
        or stopped song would show up as playing. Until current changes (a new song
        started), keep the plugin's last state; if it is unknown (the app started after
        the plugin went off), show the song from current as paused.
        Returns the track, or _NO_STATE to read current as it is."""
        try:
            disabled_at = os.stat(json_path).st_mtime
        except OSError:
            return _NO_STATE
        if not current or (current_mtime and current_mtime > disabled_at):
            self._plugin_last = _NO_STATE  # a new song: from now on current is right
            return _NO_STATE
        last = self._plugin_last
        if last is _NO_STATE:
            track = track_from_current(current)
            return replace(track, state=PAUSED) if track else None
        if last is not None and not last.paused:
            return _NO_STATE  # it was playing: current is right
        return last

    def _running(self):
        if not self.check_process or not win32.IS_WINDOWS:
            return True
        now = time.monotonic()
        if now - self._proc[0] > 2.0:
            self._proc = (now, self.exe in win32.process_names())
        return self._proc[1]

    def alive(self):
        return self._running()

    def _find(self, name):
        for d in user_dirs():
            p = os.path.join(d, name)
            if os.path.isfile(p):
                return p
        return None

    def poll(self):
        if not self._running():
            self._plugin_last = _NO_STATE
            return None
        json_path = self.json_path or self._find(JSON_NAME)
        current_path = self._find("current")

        current = current_mtime = None
        if current_path:
            current, current_mtime = self._current.get(current_path, parse_current)

        if json_path:
            try:
                track, json_mtime = self._json.get(json_path, parse_plugin_json)
            except PluginDisabled:
                held = self._after_disable(json_path, current, current_mtime)
                if held is not _NO_STATE:
                    self.last_source = "plugin"
                    return held
                track = json_mtime = None
            except ValueError:
                track = json_mtime = None  # file being written or broken: use current
            if json_mtime is not None and not (
                    current_mtime and current_mtime - json_mtime > STALE_JSON_SLACK):
                self.last_source = "plugin"
                # "paused" without current: QL stopped completely (end of playlist, exit),
                # and then it deletes current. The plugin itself recognizes the Stop button.
                if track is not None and track.paused and current_path is None:
                    track = None
                self._plugin_last = track
                return track

        self.last_source = "current" if current else ""
        return track_from_current(current) if current else None
