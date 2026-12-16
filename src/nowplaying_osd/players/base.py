# -*- coding: utf-8 -*-
"""Common types for track sources."""
import ntpath
import os
import time
from dataclasses import dataclass, field

PLAYING = "playing"
PAUSED = "paused"


@dataclass(frozen=True)
class Track:
    title: str
    album: str = ""
    artist: str = ""
    state: str = PLAYING
    source: str = ""
    length: float = 0.0  # seconds, 0: unknown
    # Playback position in seconds at the moment `measured` (time.monotonic()), None: unknown.
    # Not compared: a track that only moved on is the same track.
    position: object = field(default=None, compare=False)
    measured: float = field(default=0.0, compare=False)

    @property
    def paused(self):
        return self.state == PAUSED

    def position_at(self, now=None):
        """Position in seconds at `now` (time.monotonic()): runs on while playing."""
        if self.position is None:
            return None
        pos = self.position
        if self.state == PLAYING:
            pos += (time.monotonic() if now is None else now) - self.measured
        pos = max(0.0, pos)
        return min(pos, self.length) if self.length else pos

    def fields(self, now=None):
        pos = self.position_at(now)
        position = format_time(pos) if pos is not None else ""
        length = format_time(self.length) if self.length else ""
        return {"title": self.title, "album": self.album, "artist": self.artist,
                "position": position, "length": length,
                "time": " / ".join(x for x in (position, length) if x)}


def format_time(seconds):
    """83 → '1:23', 3725 → '1:02:05'."""
    s = int(seconds)
    h, m = divmod(s // 60, 60)
    return "%d:%02d:%02d" % (h, m, s % 60) if h else "%d:%02d" % (m, s % 60)


def wall_to_monotonic(wall_time):
    """A time.time() moment → the matching time.monotonic() moment."""
    return time.monotonic() - (time.time() - wall_time)


def title_from_filename(path):
    """Title from the file name if there are no tags. ntpath splits on both \\ and /:
    AIMP gives Windows paths, also when tests run on Linux."""
    return os.path.splitext(ntpath.basename(path or ""))[0]


class PlayerError(Exception):
    """Source error (logged, doesn't stop the app)."""


class Player:
    """Track source. poll() returns a Track or None (nothing playing / not running)."""

    name = "base"
    interval = 1.0  # seconds between polls

    def poll(self):
        raise NotImplementedError

    def alive(self):
        """Whether the player itself is running (even if nothing is playing)."""
        return True

    def close(self):
        pass
