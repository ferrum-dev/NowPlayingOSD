# -*- coding: utf-8 -*-
import datetime
import json
import time

from nowplaying_osd import config as C
from nowplaying_osd.app import format_track, hold_track
from nowplaying_osd.players import aimp, quodlibet, smtc
from nowplaying_osd.players.base import PAUSED, Track, format_time


def test_format_time():
    assert format_time(0) == "0:00"
    assert format_time(83.9) == "1:23"
    assert format_time(3725) == "1:02:05"


def test_position_runs_while_playing_and_stops_at_length():
    t = Track("Song", length=200, position=10, measured=100.0)
    assert t.position_at(105.5) == 15.5
    assert t.position_at(1000.0) == 200
    paused = Track("Song", state=PAUSED, length=200, position=10, measured=100.0)
    assert paused.position_at(150.0) == 10


def test_time_fields():
    t = Track("Song", length=225, position=83, measured=0.0)
    f = t.fields(0.0)
    assert (f["position"], f["length"], f["time"]) == ("1:23", "3:45", "1:23 / 3:45")
    f = Track("Song", length=225).fields(0.0)
    assert (f["position"], f["time"]) == ("", "3:45")
    assert Track("Song").fields(0.0)["time"] == ""


def test_position_not_part_of_track_identity():
    assert Track("Song", position=1, measured=1) == Track("Song", position=50, measured=9)
    assert Track("Song", length=100) != Track("Song", length=200)


def test_format_track_with_time_updates_each_second():
    cfg = C.parse("[general]\nformat_playing = {title}\\n{time}\n")
    t = Track("Song", length=225, position=0, measured=10.0)
    assert format_track(cfg, t, 10.0) == "Song\n0:00 / 3:45"
    assert format_track(cfg, t, 71.0) == "Song\n1:01 / 3:45"


def test_empty_time_line_is_dropped():
    cfg = C.parse("[general]\nformat_playing = {title}\\n{time}\n")
    assert format_track(cfg, Track("Song"), 0.0) == "Song"


class _Alive:
    def alive(self):
        return True


def test_held_track_after_stop_has_no_running_position():
    last = Track("Song", length=200, position=30, measured=0.0)
    held = hold_track(None, last, _Alive(), True)
    assert held == last and held.position is None


def test_quodlibet_plugin_position():
    now = time.time()
    data = {"state": "playing", "title": "Song", "position": 42.0, "duration": 180.0,
            "timestamp": now - 3}
    t = quodlibet.parse_plugin_json(json.dumps(data))
    assert t.length == 180.0
    assert abs(t.position_at(time.monotonic()) - 45.0) < 0.5


def test_quodlibet_current_file_has_length_only():
    t = quodlibet.track_from_current(quodlibet.parse_current("title=Song\n~#length=212\n"))
    assert t.length == 212.0 and t.position is None


def test_aimp_position_and_duration():
    info = {"title": "Song", "album": "", "artist": "", "filename": "", "duration_ms": 180500}
    t = aimp.track_from_info(info, aimp.STATE_PLAYING, 61000, 5.0)
    assert t.length == 180.5
    assert t.position_at(5.0) == 61.0
    assert aimp.track_from_info(info, aimp.STATE_PLAYING).position is None


def test_smtc_timeline():
    now = datetime.datetime(2026, 1, 1, 12, 0, 10, tzinfo=datetime.timezone.utc)
    updated = now - datetime.timedelta(seconds=4)
    length, pos, measured = smtc.timeline_values(
        datetime.timedelta(0), datetime.timedelta(seconds=200),
        datetime.timedelta(seconds=30), updated, now_utc=now)
    assert (length, pos) == (200.0, 30.0)
    assert abs((time.monotonic() - measured) - 4.0) < 0.5


def test_smtc_timeline_unknown():
    zero = datetime.timedelta(0)
    assert smtc.timeline_values(zero, zero, zero, None) == (0.0, None, 0.0)
