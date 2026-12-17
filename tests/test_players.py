# -*- coding: utf-8 -*-
"""Parsing AIMP and Quod Libet data on fake bytes/files."""
import json
import os
import struct

import pytest

from nowplaying_osd.players import aimp, quodlibet as ql
from nowplaying_osd.players.base import PAUSED, PLAYING
from nowplaying_osd.players.smtc import app_name, is_browser


# ---------- AIMP ----------

def make_aimp(album="", artist="", date="", filename="", genre="", title="",
              header_size=88, active=1, size=2048):
    strings = [album, artist, date, filename, genre, title]
    hdr = struct.pack("<5IqIII6I6I", header_size, active, 320, 2, 215000, 9_000_000, 0,
                      44100, 3, *[len(s) for s in strings], *[0] * 6)
    assert len(hdr) == 88
    body = hdr + b"\0" * (header_size - 88) + "".join(strings).encode("utf-16-le")
    return body + b"\0" * (size - len(body))


def test_aimp_header_layout():
    data = make_aimp(title="T")
    assert struct.unpack_from("<6I", data, aimp.LENGTHS_OFFSET) == (0, 0, 0, 0, 0, 1)


def test_aimp_parse_cyrillic():
    data = make_aimp(album="Группа крови", artist="Кино", date="1988",
                     filename="C:\\Music\\Кино\\01.flac", genre="Rock", title="Группа крови")
    info = aimp.parse_remote_info(data)
    assert info["title"] == "Группа крови"
    assert info["artist"] == "Кино"
    assert info["filename"].endswith("01.flac")
    assert info["duration_ms"] == 215000
    t = aimp.track_from_info(info, aimp.STATE_PAUSED)
    assert (t.title, t.album, t.state, t.source) == ("Группа крови", "Группа крови", PAUSED,
                                                     "AIMP")


def test_aimp_title_from_filename():
    info = aimp.parse_remote_info(make_aimp(filename="D:\\m\\Blåbær - Song.mp3"))
    assert aimp.track_from_info(info, aimp.STATE_PLAYING).title == "Blåbær - Song"


def test_aimp_custom_header_size():
    info = aimp.parse_remote_info(make_aimp(title="X", album="Y", header_size=112))
    assert (info["title"], info["album"]) == ("X", "Y")


def test_aimp_bogus_header_size_falls_back():
    data = bytearray(make_aimp(title="Song"))
    struct.pack_into("<I", data, 0, 0)
    assert aimp.parse_remote_info(bytes(data))["title"] == "Song"


def test_aimp_lengths_overflow():
    data = bytearray(make_aimp(title="x"))
    struct.pack_into("<I", data, 60, 5000)
    assert aimp.parse_remote_info(bytes(data)) is None
    assert aimp.parse_remote_info(b"\0" * 10) is None


def test_aimp_stopped():
    info = aimp.parse_remote_info(make_aimp(title="x"))
    assert aimp.track_from_info(info, aimp.STATE_STOPPED) is None
    assert aimp.track_from_info(aimp.parse_remote_info(make_aimp()), 2) is None


# ---------- Quod Libet ----------

CURRENT = """\
~filename=C:\\Music\\a.flac
title=Песня
artist=Один
artist=Два
album=Альбом
~#length=200
~#rating=0.5
"""


def test_ql_parse_current():
    tags = ql.parse_current(CURRENT)
    assert tags["artist"] == "Один, Два"
    t = ql.track_from_current(tags)
    assert (t.title, t.album, t.artist, t.state) == ("Песня", "Альбом", "Один, Два", PLAYING)


def test_ql_current_without_title():
    assert ql.track_from_current({"~filename": "/x/y/Track 01.ogg"}).title == "Track 01"
    assert ql.track_from_current({}) is None


def test_ql_plugin_json():
    t = ql.parse_plugin_json(json.dumps({"state": "paused", "title": "Т", "album": "А",
                                         "artist": "И", "position": 12.5, "duration": 200,
                                         "timestamp": 1}))
    assert (t.title, t.state) == ("Т", PAUSED)
    assert ql.parse_plugin_json('{"state": "stopped", "title": "x"}') is None
    with pytest.raises(ValueError):
        ql.parse_plugin_json("{broken")
    with pytest.raises(ValueError):
        ql.parse_plugin_json("[]")


@pytest.fixture
def ql_dir(tmp_path, monkeypatch):
    d = tmp_path / "Quod Libet"
    d.mkdir()
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return d


def _touch(path, text, mtime):
    path.write_text(text, encoding="utf-8")
    os.utime(path, (mtime, mtime))


def test_ql_player_prefers_plugin_json(ql_dir):
    _touch(ql_dir / "current", CURRENT, 1000)
    _touch(ql_dir / "now_playing.json", '{"state": "paused", "title": "J"}', 1000)
    p = ql.QuodLibetPlayer(check_process=False)
    t = p.poll()
    assert (t.title, t.state, p.last_source) == ("J", PAUSED, "plugin")


def test_ql_player_stale_json_falls_back_to_current(ql_dir):
    _touch(ql_dir / "now_playing.json", '{"state": "playing", "title": "Old"}', 1000)
    _touch(ql_dir / "current", CURRENT, 2000)
    p = ql.QuodLibetPlayer(check_process=False)
    assert p.poll().title == "Песня"
    assert p.last_source == "current"


def test_ql_player_json_stopped_hides(ql_dir):
    _touch(ql_dir / "now_playing.json", '{"state": "stopped"}', 1000)
    assert ql.QuodLibetPlayer(check_process=False).poll() is None


def test_ql_player_nothing(ql_dir):
    assert ql.QuodLibetPlayer(check_process=False).poll() is None


def test_ql_player_explicit_json_path(ql_dir, tmp_path):
    other = tmp_path / "np.json"
    _touch(other, '{"state": "playing", "title": "Explicit"}', 1000)
    assert ql.QuodLibetPlayer(check_process=False, json_path=str(other)).poll().title == \
        "Explicit"


def test_smtc_app_name():
    assert app_name("Spotify.exe") == "Spotify"
    assert app_name("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic") == "ZuneMusic"
    assert app_name("") == "SMTC"


def test_ql_plugin_off_before_start_shows_current_as_paused(ql_dir):
    # the state at the moment the plugin went off is unknown: don't claim "playing"
    _touch(ql_dir / "current", CURRENT, 1000)
    _touch(ql_dir / "now_playing.json", '{"state": "stopped", "enabled": false}', 1005)
    p = ql.QuodLibetPlayer(check_process=False)
    t = p.poll()
    assert (t.title, t.state) == ("Песня", PAUSED)
    # a new song after the plugin went off: current is right again
    _touch(ql_dir / "current", CURRENT, 1010)
    t = p.poll()
    assert (t.title, t.state, p.last_source) == ("Песня", PLAYING, "current")


def test_ql_plugin_disabled_while_paused_stays_paused(ql_dir):
    # the current file knows nothing about pause: a paused song mustn't come back as playing
    _touch(ql_dir / "current", CURRENT, 1000)
    _touch(ql_dir / "now_playing.json", '{"state": "paused", "title": "J"}', 1005)
    p = ql.QuodLibetPlayer(check_process=False)
    assert p.poll().state == PAUSED
    _touch(ql_dir / "now_playing.json", '{"state": "stopped", "enabled": false}', 1010)
    t = p.poll()
    assert (t.title, t.state) == ("J", PAUSED)
    # a new song started: current is right again
    _touch(ql_dir / "current", CURRENT, 1020)
    t = p.poll()
    assert (t.title, t.state, p.last_source) == ("Песня", PLAYING, "current")


def test_ql_plugin_disabled_while_stopped_stays_hidden(ql_dir):
    _touch(ql_dir / "current", CURRENT, 1000)
    _touch(ql_dir / "now_playing.json", '{"state": "stopped", "enabled": true}', 1005)
    p = ql.QuodLibetPlayer(check_process=False)
    assert p.poll() is None
    _touch(ql_dir / "now_playing.json", '{"state": "stopped", "enabled": false}', 1010)
    assert p.poll() is None


def test_ql_plugin_disabled_while_playing_uses_current(ql_dir):
    _touch(ql_dir / "current", CURRENT, 1000)
    _touch(ql_dir / "now_playing.json", '{"state": "playing", "title": "J"}', 1005)
    p = ql.QuodLibetPlayer(check_process=False)
    assert p.poll().title == "J"
    _touch(ql_dir / "now_playing.json", '{"state": "stopped", "enabled": false}', 1010)
    assert p.poll().title == "Песня"


def test_ql_stop_detected_by_missing_current(ql_dir):
    # after Stop the plugin leaves "paused" and QL deletes current
    _touch(ql_dir / "now_playing.json", '{"state": "paused", "title": "J"}', 1000)
    assert ql.QuodLibetPlayer(check_process=False).poll() is None


def test_ql_playing_json_without_current_still_shown(ql_dir):
    _touch(ql_dir / "now_playing.json", '{"state": "playing", "title": "J"}', 1000)
    assert ql.QuodLibetPlayer(check_process=False).poll().title == "J"


def test_ql_stop_button_hides_even_with_current(ql_dir):
    # Stop in QL: the plugin writes stopped and the current file stays
    _touch(ql_dir / "current", CURRENT, 1000)
    _touch(ql_dir / "now_playing.json", '{"state": "stopped", "enabled": true}', 1005)
    assert ql.QuodLibetPlayer(check_process=False).poll() is None


@pytest.mark.parametrize("aumid,expected", [
    ("308046B0AF4A39CB", True),  # Firefox
    ("Chrome", True),
    ("MSEdge", True),
    ("DuckDuckGo.DesktopBrowser_ya2fgkz3nks94!App", True),
    ("Spotify.exe", False),
    ("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic", False),
    ("foobar2000.exe", False),
    ("", False),
])
def test_is_browser(aumid, expected):
    assert is_browser(aumid) is expected


def test_pick_session():
    from nowplaying_osd.players.smtc import pick_session
    firefox, chrome, spotify = "308046B0AF4A39CB", "Chrome", "Spotify.exe"
    same = lambda s: s  # noqa: E731
    all_sessions = [firefox, chrome, spotify]
    assert pick_session(firefox, all_sessions, False, same) == firefox
    assert pick_session(spotify, all_sessions, True, same) == spotify
    assert pick_session(firefox, all_sessions, True, same) == spotify
    assert pick_session(firefox, [firefox, chrome], True, same) is None
    assert pick_session(None, [], True, same) is None


def test_aimp_position_asked_once_per_resync(monkeypatch):
    p = aimp.AimpPlayer()
    asked = []
    monkeypatch.setattr(p, "_get", lambda _h, prop: asked.append(prop) or 5000)
    info = aimp.parse_remote_info(make_aimp(title="Song"))
    assert p._position_ms(1, info, aimp.STATE_PLAYING, False, 10.0) == (5000, 10.0)
    # within POSITION_RESYNC: the last answer, runs on from its moment
    assert p._position_ms(1, info, aimp.STATE_PLAYING, False, 10.5) == (5000, 10.0)
    assert len(asked) == 1
    # paused: asked again at once
    assert p._position_ms(1, info, aimp.STATE_PAUSED, False, 10.6) == (5000, 10.6)
    assert len(asked) == 2
    # AIMP hung: no new question, even after the resync time
    assert p._position_ms(1, info, aimp.STATE_PAUSED, True, 20.0) == (5000, 10.6)
    assert len(asked) == 2
    assert p._position_ms(1, info, aimp.STATE_PAUSED, False, 20.0) == (5000, 20.0)
    assert len(asked) == 3
    other = aimp.parse_remote_info(make_aimp(title="Other"))
    assert p._position_ms(1, other, aimp.STATE_PAUSED, True, 20.1) == (None, 20.1)
    assert len(asked) == 3


def test_ql_unreadable_json_falls_back_to_current(ql_dir):
    _touch(ql_dir / "current", CURRENT, 1000)
    unreadable = ql_dir / "locked"
    unreadable.mkdir()  # stat works, open fails with OSError: like a file locked mid-write
    p = ql.QuodLibetPlayer(check_process=False, json_path=str(unreadable))
    assert p.poll().title == "Песня"
    assert p.last_source == "current"
