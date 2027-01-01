# -*- coding: utf-8 -*-
import os
from dataclasses import replace
from pathlib import Path

import pytest

from nowplaying_osd import config as C


def test_defaults_parse():
    cfg = C.parse("")
    assert cfg.players == ("aimp", "quodlibet", "smtc")
    assert cfg.format_playing == "{title}\n{album}"
    assert cfg.layout.position == "top-right"
    assert cfg.layout.effective_align == "right"
    assert cfg.output_mode == "window"
    assert cfg.mode_for("anygame.exe") == "window"
    assert cfg.hotkeys["move_up"] == "Ctrl+Alt+Up"
    assert cfg.window["color"] == "FFFFFF"


def test_example_file_matches_default():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "config.example.ini"), encoding="utf-8") as f:
        assert f.read() == C.DEFAULT_INI


def test_offsets():
    assert C.Offset.parse("20").to_px(1920) == 20
    assert C.Offset.parse("5%").to_px(1920) == 96
    assert C.Offset.parse("2,5%").to_px(1000) == 25
    assert str(C.Offset.parse("5%")) == "5%"
    assert str(C.Offset.parse("-10")) == "-10"
    with pytest.raises(C.ConfigError):
        C.Offset.parse("abc")


@pytest.mark.parametrize("pos,align", [
    ("top-right", "right"), ("bottom-right", "right"), ("center-right", "right"),
    ("top-left", "left"), ("center-left", "left"), ("custom", "left"),
    ("top-center", "center"), ("bottom-center", "center"),
])
def test_auto_align(pos, align):
    assert C.Layout(position=pos).effective_align == align


def test_game_override_and_mode():
    cfg = C.parse("""
[output]
mode = auto
window_for = valorant.exe, cs2.exe

[game:EldenRing.exe]
position = bottom-left
offset_y = 5%

[game:foo.exe]
mode = window
""")
    assert cfg.mode_for("VALORANT.exe") == "window"
    assert cfg.mode_for("eldenring.exe") == "window"
    assert cfg.mode_for("foo.exe") == "window"
    lay = cfg.layout_for("eldenring.exe")
    assert lay.position == "bottom-left"
    assert lay.offset_y == C.Offset(5, True)
    assert lay.offset_x == cfg.layout.offset_x
    assert cfg.layout_for("other.exe") is cfg.layout


def test_forced_mode():
    cfg = C.parse("[output]\nmode = rtss\nwindow_for = a.exe\n")
    assert cfg.mode_for("a.exe") == "rtss"


@pytest.mark.parametrize("text", [
    "[general]\nplayers = aimp, winamp\n",
    "[general]\nshow_when_paused = maybe\n",
    "[layout]\nposition = middle\n",
    "[rtss]\ncolor = red\n",
    "[game:x.exe]\nposition = nowhere\n",
    "[game:x.exe]\nmode = overlay\n",
    "not an ini",
    # not finite: inf/nan would crash at start, stop polling or fail on every tick
    "[window]\nfont_size = 1e999\n",
    "[general]\npoll_interval = nan\n",
    "[general]\naimp_interval = inf\n",
    "[layout]\noffset_x = inf\n",
    "[game:x.exe]\noffset_y = nan%\n",
    # broken formats would fail on every track (TypeError used to stop the main loop)
    "[general]\nformat_playing = {title[x]}\n",
    "[general]\nformat_paused = {title\n",
    "[general]\nformat_playing = {0}\n",
    "[general]\nformat_playing = {title.nope}\n",
    "[general]\nformat_playing = {title:d}\n",
])
def test_errors(text):
    with pytest.raises(C.ConfigError):
        C.parse(text)


def test_set_values_preserves_comments():
    text = "; top\n[layout]\n; where\nposition = top-right\noffset_x = 0\n\n[rtss]\ncolor =\n"
    out = C.set_values_in_text(text, "layout", {"position": "bottom-left", "align": "left"})
    assert "; top\n[layout]\n; where\nposition = bottom-left\noffset_x = 0\nalign = left\n" in out
    assert "[rtss]\ncolor =" in out


def test_set_values_replaces_colon_keys():
    # configparser also reads "key: value"; a second "key = ..." line would break the file
    text = "[layout]\nposition: top-left\noffset_x:5\n"
    out = C.set_values_in_text(text, "layout", {"position": "bottom-left", "offset_x": "10"})
    assert out == "[layout]\nposition = bottom-left\noffset_x = 10\n"
    layout = C.parse(out).layout
    assert (layout.position, layout.offset_x.value) == ("bottom-left", 10)


def test_ql_json_path_expands_home_and_variables(monkeypatch):
    monkeypatch.setenv("NP_TEST_DIR", "envdir")
    cfg = C.parse("[quodlibet]\njson_path = ~/np.json\n")
    assert cfg.ql_json_path == os.path.expanduser("~/np.json") != "~/np.json"
    cfg = C.parse("[quodlibet]\njson_path = $NP_TEST_DIR/np.json\n")
    assert cfg.ql_json_path == "envdir/np.json"


def test_set_values_adds_section():
    out = C.set_values_in_text("[layout]\nposition = top-right\n", "game:a.exe", {"offset_x": 5})
    assert out.endswith("\n[game:a.exe]\noffset_x = 5\n")
    assert C.parse(out).layout_for("a.exe").offset_x.value == 5


def test_load_creates_file_and_save_layout(tmp_path):
    path = str(tmp_path / "config.ini")
    cfg = C.load(path)
    assert os.path.isfile(path)
    new = C.Layout(position="bottom-center", offset_y=C.Offset(3, True))
    C.save_layout(cfg, new)
    again = C.load(path)
    assert again.layout.position == "bottom-center"
    assert str(again.layout.offset_y) == "3%"
    assert "; Now Playing OSD" in Path(path).read_text(encoding="utf-8")


def test_save_layout_to_game_section(tmp_path):
    path = str(tmp_path / "config.ini")
    with open(path, "w", encoding="utf-8") as f:
        f.write(C.DEFAULT_INI + "\n[game:g.exe]\nposition = top-left\n")
    cfg = C.load(path)
    C.save_layout(cfg, C.Layout(position="bottom-right", offset_x=C.Offset(40)), exe="G.EXE")
    again = C.load(path)
    assert again.layout.position == "top-right"
    assert again.layout_for("g.exe").position == "bottom-right"
    assert again.layout_for("g.exe").offset_x.value == 40


def test_save_layout_keeps_the_game_section_as_written(tmp_path):
    """[game: G.exe] (space, case): the layout goes into that section, no second one."""
    path = str(tmp_path / "config.ini")
    with open(path, "w", encoding="utf-8") as f:
        f.write(C.DEFAULT_INI + "\n[game: G.exe]\nmode = rtss\nposition = top-left\n")
    cfg = C.load(path)
    C.save_layout(cfg, C.Layout(position="bottom-left", offset_x=C.Offset(30)), exe="g.exe")
    text = Path(path).read_text(encoding="utf-8")
    assert sum(ln.startswith("[game") for ln in text.splitlines()) == 1
    again = C.load(path)
    assert again.mode_for("g.exe") == "rtss"
    assert again.layout_for("g.exe").position == "bottom-left"
    assert again.layout_for("g.exe").offset_x.value == 30


def test_format_track():
    from nowplaying_osd.app import format_track
    from nowplaying_osd.players.base import Track
    cfg = C.parse("")
    assert format_track(cfg, Track("T", "A")) == "T\nA"
    assert format_track(cfg, Track("T", "")) == "T"
    assert format_track(cfg, Track("T", "A", state="paused")) == "T\nA"
    assert format_track(cfg, None) is None
    hide = C.parse("[general]\nshow_when_paused = no\n")
    assert format_track(hide, Track("T", state="paused")) is None
    unknown = C.parse("[general]\nformat_playing = {artist} - {title} {nope}\n")
    assert format_track(unknown, Track("T", "A", "R")) == "R - T"
    # parse rejects these; if one gets through anyway, fall back instead of failing each tick
    for bad in ("{0}", "{title[x]}", "{title", "{title.nope}"):
        assert format_track(replace(cfg, format_playing=bad), Track("T", "A")) == "T\nA"
    custom = C.parse("[general]\nformat_playing = {artist} — {title}\n")
    assert format_track(custom, Track("T", "A", "R")) == "R — T"


def test_choose_track_prefers_playing():
    from nowplaying_osd.app import choose_track
    from nowplaying_osd.players.base import Track
    aimp_paused = Track("A", state="paused", source="AIMP")
    aimp_playing = Track("A", source="AIMP")
    ql_playing = Track("Q", source="Quod Libet")
    ql_paused = Track("Q", state="paused", source="Quod Libet")
    assert choose_track([aimp_paused, ql_playing]) is ql_playing
    assert choose_track([aimp_playing, ql_playing]) is aimp_playing
    assert choose_track([aimp_paused, ql_paused]) is aimp_paused
    assert choose_track([None, ql_paused, None]) is ql_paused
    assert choose_track([None, None]) is None


def test_window_mode_with_rtss_exceptions():
    cfg = C.parse("""
[output]
rtss_for = oldgame.exe

[game:other.exe]
mode = rtss
""")
    assert cfg.mode_for("game.exe") == "window"
    assert cfg.mode_for("OldGame.exe") == "rtss"
    assert cfg.mode_for("other.exe") == "rtss"


def test_auto_picks_the_mode_from_the_display_mode():
    cfg = C.parse("""
[output]
mode = auto
rtss_for = old.exe, both.exe
window_for = both.exe

[game:pinned.exe]
mode = rtss
""")
    assert cfg.choose_mode("RocketLeague.exe") == ("window", "auto: not exclusive fullscreen")
    assert cfg.choose_mode("RocketLeague.exe", exclusive=True) == ("rtss",
                                                                   "exclusive fullscreen")
    assert cfg.choose_mode("old.exe") == ("rtss", "listed in rtss_for")
    assert cfg.choose_mode("both.exe") == ("window", "listed in window_for")
    assert cfg.choose_mode("both.exe", exclusive=True)[0] == "rtss"
    assert cfg.choose_mode("pinned.exe") == ("rtss", "set in [game:pinned.exe]")


def test_describe_output_says_why():
    from nowplaying_osd.app import describe_output
    from nowplaying_osd.outputs.base import Target
    from nowplaying_osd.players.base import Track
    cfg = C.parse("[output]\nmode = auto\nnot_games = tool.exe\n")
    game = Target(exe="g.exe", is_game=True)
    track = Track(title="Song")

    def say(target=game, text="Song", track=track, **kw):
        return describe_output(cfg, target, text, track, **kw)

    assert say() == "g.exe: safe window (auto: not exclusive fullscreen)"
    full = replace(game, exclusive=True)
    assert "RTSS is not attached" in say(full)
    assert say(replace(full, rtss_attached=True)) == "g.exe: RTSS (exclusive fullscreen)"
    assert "not a game" in say(replace(game, is_game=False))
    assert "not_games" in say(Target(exe="tool.exe", is_game=True))
    assert "paused" in say(text=None, track=replace(track, state="paused"))
    assert "nothing playing" in say(text=None, track=None)
    assert "hotkey" in say(hidden=True)
    assert "Show is off" in say(enabled=False)
    assert "not shown" in say(full, status="RTSS is not running")


def test_hide_paused_browser_option():
    assert C.parse("").hide_paused_browser is True
    assert C.parse("[general]\nhide_paused_browser = no\n").hide_paused_browser is False


def test_hide_browser_option():
    assert C.parse("").hide_browser is False
    assert C.parse("[general]\nhide_browser = yes\n").hide_browser is True


def test_repeated_player_and_negative_rtss_size():
    cfg = C.parse("[general]\nplayers = aimp, AIMP, smtc, aimp\n[rtss]\nsize = -5\n")
    assert cfg.players == ("aimp", "smtc")
    assert cfg.rtss_size == 0


def test_not_games_option():
    assert C.parse("").not_games == frozenset()
    cfg = C.parse("[output]\nnot_games = Photoshop.exe, a.exe\n")
    assert cfg.not_games == {"photoshop.exe", "a.exe"}


class _StubOutput:
    drag_mode = False
    hwnd = 1

    def __init__(self):
        self.shown = None
        self.below = 0
        self.restacks = 0

    def show(self, text, _layout, _target):
        self.shown = text

    def place_below(self, hwnd):
        changed = hwnd != self.below
        self.below = hwnd
        return changed

    def restack(self):
        self.restacks += 1

    def hide(self):
        self.shown = None


def _output_engine(path, exe, is_game=True, exclusive=False):
    from nowplaying_osd.app import Engine
    from nowplaying_osd.outputs.base import OutputStatus, Target
    eng = Engine.__new__(Engine)
    eng.cfg = C.load(path)
    eng.target = Target(exe=exe, is_game=is_game, exclusive=exclusive)
    eng.text, eng.hidden, eng.enabled, eng.mode = "Song", False, True, None
    eng.status, eng.listeners, eng.last_game = "", [], ""
    eng.last_target = eng._described = eng._described_log = eng._rtss_game = None
    eng.last_status, eng._notified = "", set()
    eng.notify = lambda _text: None
    eng._window, eng._rtss = _StubOutput(), _StubOutput()
    eng._rtss.show = lambda text, *_a: (setattr(eng._rtss, "shown", text), OutputStatus.OK)[1]
    eng._window_key = eng._rtss_key = None
    eng._rtss_time = 0.0
    eng._scaler_time, eng._scaler, eng._scaler_settings = 0.0, 0, None
    eng._players, eng._config_mtime = [], None
    eng._hotkeys = None
    return eng


def test_not_games_hides_window_and_tray_toggle_saves(tmp_path):
    path = str(tmp_path / "config.ini")
    eng = _output_engine(path, "tool.exe")
    eng._output(1.0)
    assert eng._window.shown == "Song"

    eng.handle(("toggle_not_game", "tool.exe"))
    assert C.load(path).not_games == {"tool.exe"}
    eng._output(2.0)
    assert eng._window.shown is None

    eng.handle(("toggle_not_game", "tool.exe"))
    assert C.load(path).not_games == frozenset()
    eng._output(3.0)
    assert eng._window.shown == "Song"


def test_not_games_beats_game_section_and_rtss(tmp_path):
    path = str(tmp_path / "config.ini")
    with open(path, "w", encoding="utf-8") as f:
        f.write(C.DEFAULT_INI + "\n[game:g.exe]\nmode = rtss\n")
    eng = _output_engine(path, "g.exe")
    eng._output(1.0)
    assert eng._rtss.shown == "Song"
    eng.handle(("toggle_not_game", "g.exe"))
    eng._output(2.0)
    assert eng._rtss.shown is None


def test_not_games_in_exclusive_fullscreen(tmp_path):
    path = str(tmp_path / "config.ini")
    with open(path, "w", encoding="utf-8") as f:
        f.write(C.DEFAULT_INI.replace("not_games =", "not_games = g.exe"))
    eng = _output_engine(path, "g.exe", exclusive=True)
    eng._output(1.0)
    assert eng.mode == "rtss"
    assert eng._rtss.shown is None


def _auto_engine(tmp_path, monkeypatch, on_screen):
    """An engine in auto mode in old.exe (rtss_for); go(target) brings another app to front."""
    from nowplaying_osd import game_detect
    from nowplaying_osd.players.base import Track
    path = str(tmp_path / "config.ini")
    with open(path, "w", encoding="utf-8") as f:
        f.write(C.DEFAULT_INI.replace("mode = window\n", "mode = auto\n")
                .replace("rtss_for =", "rtss_for = old.exe"))
    monkeypatch.setattr(game_detect, "on_screen", lambda _hwnd: on_screen["now"])
    eng = _output_engine(path, "old.exe")
    assert eng.cfg.output_mode == "auto"
    eng.track = Track("Song")
    eng.notes, clock = [], {"now": 0.0}
    eng.notify = eng.notes.append

    def go(target):
        clock["now"] += 10
        eng.target = target
        eng._note_game()
        eng._output(clock["now"])
        eng._note_output()
        return eng.describe()
    return eng, go


def test_auto_keeps_rtss_text_while_the_game_is_on_screen(tmp_path, monkeypatch):
    from nowplaying_osd.outputs.base import Target
    on_screen = {"now": True}
    eng, go = _auto_engine(tmp_path, monkeypatch, on_screen)
    game = Target(exe="old.exe", is_game=True, rtss_attached=True, hwnd=1)
    go(game)
    assert eng._rtss.shown == "Song"
    assert go(Target(exe="chrome.exe")) == "chrome.exe: hidden, not a game"
    assert eng._rtss.shown == "Song" and eng._window.shown is None
    on_screen["now"] = False  # minimized or closed
    go(Target(exe="chrome.exe"))
    assert eng._rtss.shown is None and eng._window.shown is None
    go(game)
    go(Target(exe="new.exe", is_game=True))  # a window game takes the text over
    assert eng._rtss.shown is None and eng._window.shown == "Song"


def test_rtss_error_is_notified_once_until_rtss_works(tmp_path, monkeypatch):
    from nowplaying_osd.outputs.base import OutputStatus, Target
    eng, go = _auto_engine(tmp_path, monkeypatch, {"now": False})
    result = {"status": OutputStatus.NOT_RUNNING}
    eng._rtss.show = lambda *_a: result["status"]
    game = Target(exe="old.exe", is_game=True, rtss_attached=True, hwnd=1)
    for _ in range(3):
        assert "see the message" in go(game)
        assert "see the message" in go(Target())  # the desktop: still about the game
    assert len(eng.notes) == 1
    result["status"] = OutputStatus.OK
    assert go(game) == "old.exe: RTSS (listed in rtss_for)"
    result["status"] = OutputStatus.NOT_RUNNING
    go(game)
    assert len(eng.notes) == 2


def test_describe_ignores_the_other_outputs_error(tmp_path, monkeypatch):
    """RTSS is down, but the last game uses the window: the desktop's error isn't about it."""
    from nowplaying_osd.outputs.base import OutputStatus, Target
    eng, go = _auto_engine(tmp_path, monkeypatch, {"now": False})
    eng.cfg = C.parse("[output]\nmode = rtss\n[game:g.exe]\nmode = window\n")
    eng._rtss.show = lambda *_a: OutputStatus.NOT_RUNNING
    said = go(Target(exe="g.exe", is_game=True))
    assert "safe window" in said
    assert go(Target()) == said
    assert eng.status  # the error itself is still there


def test_describe_names_an_app_that_is_not_recognized(tmp_path, monkeypatch):
    from nowplaying_osd.outputs.base import Target
    _eng, go = _auto_engine(tmp_path, monkeypatch, {"now": False})
    go(Target(exe="a.exe", is_game=True))
    assert go(Target(exe="b.exe")) == "b.exe: hidden, not a game"
    assert go(Target()) == "b.exe: hidden, not a game"  # the taskbar, on the way to the tray


def test_last_game_survives_leaving_the_game(tmp_path):
    from nowplaying_osd.outputs.base import Target
    eng = _output_engine(str(tmp_path / "config.ini"), "g.exe")
    eng._note_game()
    assert eng.last_game == "g.exe"
    eng.target = Target(exe="", is_game=False)  # tray menu open, desktop
    eng._note_game()
    assert eng.last_game == "g.exe"


def test_tray_menu_keeps_the_game_as_target(tmp_path, monkeypatch):
    """The open tray menu is our own foreground window: tray actions still apply to the game
    (its [game:] section, its monitor), not to the global [layout]."""
    from nowplaying_osd import game_detect, win32
    from nowplaying_osd.outputs import rtss
    from nowplaying_osd.outputs.base import Target
    path = str(tmp_path / "config.ini")
    with open(path, "w", encoding="utf-8") as f:
        f.write(C.DEFAULT_INI + "\n[game:g.exe]\nposition = top-left\n")
    eng = _output_engine(path, "g.exe")
    eng.target = Target(exe="g.exe", is_game=True, monitor=(1920, 0, 3840, 1080))
    eng._target_time = 0.0
    monkeypatch.setattr(win32, "IS_WINDOWS", True)
    monkeypatch.setattr(rtss, "read_3d_pids", lambda: frozenset())
    monkeypatch.setattr(game_detect, "foreground", lambda **_kw: None)  # tray menu in front
    eng._detect(1.0)
    assert eng.target.exe == "g.exe" and eng.target.monitor == (1920, 0, 3840, 1080)

    eng.handle(("set_position", "bottom-left"))
    again = C.load(path)
    assert again.layout_for("g.exe").position == "bottom-left"
    assert again.layout.position == "top-right"

    desktop = Target(exe="", is_game=False)
    monkeypatch.setattr(game_detect, "foreground", lambda **_kw: desktop)
    eng._detect(2.0)
    assert eng.target is desktop


def test_tray_save_failure_is_reported(tmp_path, monkeypatch):
    """A read-only config.ini: the tray says the change didn't happen (not only the log)."""
    from nowplaying_osd import app
    eng = _output_engine(str(tmp_path / "config.ini"), "g.exe")
    notes = []
    eng.notify = notes.append

    def fail(*_a):
        raise PermissionError("read-only")

    monkeypatch.setattr(app.cfgmod, "save_values", fail)
    eng.handle(("set_mode", "rtss"))
    assert eng.cfg.output_mode == "window"
    assert len(notes) == 1 and "Could not save config.ini" in notes[0]
    eng.handle(("set_position", "bottom-left"))
    assert len(notes) == 2 and eng.cfg.layout.position == "top-right"


def test_missing_safe_window_is_reported(tmp_path):
    from nowplaying_osd import errors
    eng = _output_engine(str(tmp_path / "config.ini"), "g.exe")
    notes = []
    eng.notify = notes.append
    eng._window.hwnd = None  # CreateWindowEx failed
    eng._output(1.0)
    assert eng.status == errors.WINDOW_FAILED and notes == [errors.WINDOW_FAILED]


class _StubPlayer:
    def __init__(self, name, track=None, is_alive=True):
        self.name, self.track, self.is_alive = name, track, is_alive
        self.interval = 0

    def poll(self):
        return self.track

    def alive(self):
        return self.is_alive


def _engine_with(players, ini=""):
    from nowplaying_osd.app import Engine
    eng = Engine.__new__(Engine)
    eng.cfg = C.parse(ini)
    eng._players = players
    eng._player_state = {p.name: (0.0, None) for p in players}
    eng._last_errors = {}
    eng._last_played = (None, None)
    return eng


def test_title_stays_after_stop_until_player_closed():
    from nowplaying_osd.players.base import Track
    song = Track("Song", source="AIMP")
    aimp = _StubPlayer("aimp", song)
    eng = _engine_with([aimp])
    assert eng._poll(1.0) is song
    aimp.track = None  # Stop
    assert eng._poll(2.0) is song
    aimp.is_alive = False  # player closed
    assert eng._poll(3.0) is None


def test_reopened_player_does_not_bring_back_old_song():
    from nowplaying_osd.players.base import Track
    song = Track("Song", source="AIMP")
    aimp = _StubPlayer("aimp", song)
    eng = _engine_with([aimp])
    eng._poll(1.0)
    aimp.track, aimp.is_alive = None, False  # Stop, then AIMP closed
    assert eng._poll(2.0) is None
    aimp.is_alive = True  # opened again later, nothing playing
    assert eng._poll(3.0) is None


def test_song_from_smtc_ends_the_held_song():
    from nowplaying_osd.players.base import Track
    song, video = Track("Song"), Track("Video")
    aimp = _StubPlayer("aimp", song)
    browser = _StubPlayer("smtc")
    eng = _engine_with([aimp, browser])
    eng._poll(1.0)
    aimp.track = None  # Stop in AIMP: the song is held
    assert eng._poll(2.0) is song
    browser.track = video
    assert eng._poll(3.0) is video
    browser.track = None  # the video ends: the old AIMP song doesn't come back
    assert eng._poll(4.0) is None


def test_stop_option_off_and_real_track_wins():
    from nowplaying_osd.players.base import Track
    song, other = Track("Song"), Track("Other")
    aimp = _StubPlayer("aimp", song)
    ql = _StubPlayer("quodlibet")
    eng = _engine_with([aimp, ql], "[general]\nshow_when_stopped = no\n")
    assert eng._poll(1.0) is song
    aimp.track = None
    assert eng._poll(2.0) is None

    eng = _engine_with([aimp, ql])
    aimp.track = song
    eng._poll(1.0)
    aimp.track, ql.track = None, other
    assert eng._poll(2.0) is other


def test_browser_title_is_not_held_after_it_stops():
    from nowplaying_osd.players.base import Track
    smtc = _StubPlayer("smtc", Track("Video"))
    eng = _engine_with([smtc])
    assert eng._poll(1.0).title == "Video"
    smtc.track = None
    assert eng._poll(2.0) is None


def test_window_goes_under_scaler_with_dxgi_capture(tmp_path, monkeypatch):
    from nowplaying_osd import app, scalers, win32
    from nowplaying_osd.outputs.base import Target
    api = {"value": "DXGI"}
    monkeypatch.setattr(win32, "IS_WINDOWS", True)
    paths = []
    monkeypatch.setattr(scalers, "scaler_window", lambda _m: 77)
    monkeypatch.setattr(scalers, "capture_api",
                        lambda _x, p: paths.append(p) or api["value"])
    monkeypatch.setattr(scalers.SettingsCache, "text", lambda self: "")
    eng = _output_engine(str(tmp_path / "config.ini"), "g.exe")
    eng.target = Target(exe="g.exe", exe_path="C:/g.exe", hwnd=5, is_game=True)
    eng._scaler_time = -app.SCALER_CHECK
    eng._output(1.0)
    assert eng._window.below == 77
    assert eng._window.shown == "Song"
    assert paths == ["C:/g.exe"]  # the path stored on the target, not looked up again
    api["value"] = "WGC"  # only the game window is captured: stay on top
    eng._output(1.0 + app.SCALER_CHECK)
    assert eng._window.below == 0
    assert eng._window.restacks == 0  # z-order changed: re-shown instead
    eng._output(1.0 + 2 * app.SCALER_CHECK)  # still there: keep coming back over it
    assert eng._window.restacks == 1
    eng._output(1.0 + 2 * app.SCALER_CHECK + app.TICK)  # between checks: nothing
    assert eng._window.restacks == 1


def test_tray_tooltip_follows_running_time_and_config_reload(tmp_path, monkeypatch):
    from nowplaying_osd import app
    from nowplaying_osd.players.base import Track
    eng = _output_engine(str(tmp_path / "config.ini"), "g.exe")
    eng.cfg.format_playing = "{title} {position}"
    eng.text, eng.track = None, None
    eng.text_listeners, eng._title_text, eng._title_time, eng._refire = [], None, 0.0, False
    full, titles = [], []
    eng.listeners.append(lambda: full.append(eng.text))
    eng.text_listeners.append(lambda: titles.append(eng.text))
    clock = {"now": 100.0}
    monkeypatch.setattr(app.time, "monotonic", lambda: clock["now"])
    track = Track("Song", position=0.0, measured=100.0)
    for name in ("_handle_actions", "_check_config", "_detect", "_output", "_note_output"):
        monkeypatch.setattr(eng, name, lambda *_a: None)
    monkeypatch.setattr(eng, "_poll", lambda _now: track)

    eng.step()
    assert full == ["Song 0:00"] and titles == []  # new track: the whole tray
    clock["now"] = 100.5
    eng.step()  # same text
    clock["now"] = 101.2
    eng.step()  # the time ran on: just the tooltip
    assert titles == ["Song 0:01"] and len(full) == 1
    clock["now"] = 101.4
    eng.step()  # same second
    assert titles == ["Song 0:01"]

    eng.cfg.format_playing = "{title}"  # format changed in config.ini
    eng._refire = True
    clock["now"] = 101.5
    eng.step()
    assert full[-1] == "Song" and len(full) == 2


def test_tray_hide_when_not_playing_saves_both_keys(tmp_path):
    from nowplaying_osd.app import format_track, hold_track
    from nowplaying_osd.players.base import Track
    path = str(tmp_path / "config.ini")
    eng = _output_engine(path, "g.exe")
    eng.handle(("set_hide_not_playing", True))
    cfg = C.load(path)
    assert (cfg.show_when_paused, cfg.show_when_stopped) == (False, False)
    assert format_track(cfg, Track("T", state="paused")) is None
    aimp = _StubPlayer("aimp")
    assert hold_track(None, Track("T"), aimp, cfg.show_when_stopped) is None
    eng.handle(("set_hide_not_playing", False))
    cfg = C.load(path)
    assert (cfg.show_when_paused, cfg.show_when_stopped) == (True, True)


class _DragStub(_StubOutput):
    def __init__(self):
        super().__init__()
        self.drag_mode = True

    def set_drag_mode(self, enabled):
        was, self.drag_mode = self.drag_mode, enabled
        return ((100, 50), (200, 40)) if was and not enabled else None

    def hide(self):
        if not self.drag_mode:  # like WindowOutput: no hiding while dragging
            self.shown = None


def test_drag_mode_canceled_when_output_switches_to_rtss(tmp_path):
    path = str(tmp_path / "config.ini")
    eng = _output_engine(path, "g.exe")
    eng._window = _DragStub()
    notes = []
    eng.notify = notes.append
    eng._output(1.0)
    assert eng.mode == "window" and eng._window.shown == "Song"
    eng.target = replace(eng.target, exclusive=True)  # exclusive fullscreen → RTSS
    eng._output(2.0)
    assert eng.mode == "rtss"
    assert not eng._window.drag_mode and eng._window.shown is None
    assert notes and C.load(path).layout == eng.cfg.layout  # canceled, not saved


def test_drag_mode_can_be_turned_off_outside_window_mode(tmp_path):
    path = str(tmp_path / "config.ini")
    eng = _output_engine(path, "g.exe")
    eng.mode = "rtss"
    eng._window = _DragStub()
    eng.handle("drag_mode")
    assert not eng._window.drag_mode


def test_debug_flag_survives_config_reload(tmp_path):
    import logging
    from nowplaying_osd.app import Engine
    path = str(tmp_path / "config.ini")
    root = logging.getLogger()
    level = root.level
    try:
        eng = _output_engine(path, "g.exe")
        eng.debug = True
        eng._build_players = eng._build_rtss = lambda: None
        eng.reload_config()
        assert root.level == logging.DEBUG
        eng.debug = Engine.debug  # without --debug: the level from config.ini
        eng.reload_config()
        assert root.level == logging.INFO
    finally:
        root.setLevel(level)


def test_app_dir_source_vs_pip_install(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    src_file = os.path.join(str(tmp_path), "repo", "src", "nowplaying_osd", "config.py")
    assert C.app_dir(src_file) == os.path.join(str(tmp_path), "repo")
    pip_file = os.path.join(str(tmp_path), "Lib", "site-packages", "nowplaying_osd", "config.py")
    assert C.app_dir(pip_file) == os.path.join(str(tmp_path), "NowPlayingOSD")


def test_autostart_command_without_start_pyw(tmp_path, monkeypatch):
    from nowplaying_osd import app
    monkeypatch.setattr(app.cfgmod, "app_dir", lambda: str(tmp_path))
    assert app.autostart_command().endswith('" -m nowplaying_osd')
    (tmp_path / "start.pyw").write_text("")
    assert app.autostart_command().endswith('"%s"' % (tmp_path / "start.pyw"))
