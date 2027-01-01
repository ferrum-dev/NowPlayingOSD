# -*- coding: utf-8 -*-
"""Now Playing OSD: polls players → output to RTSS or the safe window, tray, hotkeys.

Usage: NowPlayingOSD.exe [--debug] [--config path] [--test-tags]
"""
import argparse
import ctypes
import logging
import logging.handlers
import os
import queue
import sys
import threading
import time
from dataclasses import replace

from . import __version__, config as cfgmod, errors, layout as lay, render, win32
from .encoding import AnsiEncoder
from .outputs.base import OutputStatus, Target
from .players.base import PlayerError

log = logging.getLogger("nowplaying_osd")

APP_TITLE = "Now Playing OSD"
RTSS_REFRESH = 2.0       # rewrite the RTSS slot at least this often (recovers after RTSS restart)
TARGET_REFRESH = 0.5     # how often to check the active window
CONFIG_CHECK = 1.0       # how often to check config.ini for changes
TICK = 0.1
SCALER_CHECK = 1.0       # how often to look for a Lossless Scaling window over the game
TITLE_REFRESH = 1.0      # tray tooltip: follow text changes (running time) at most this often

MOVES = {"move_up": (0, -1), "move_down": (0, 1), "move_left": (-1, 0), "move_right": (1, 0)}


# ---------- helpers ----------

class _SafeDict(dict):
    def __missing__(self, key):
        return ""


def format_track(cfg, track, now=None):
    """Track → overlay text or None. now: time.monotonic() for {position} / {time}."""
    if track is None or (track.paused and not cfg.show_when_paused):
        return None
    fmt = cfg.format_paused if track.paused else cfg.format_playing
    fields = _SafeDict(track.fields(now))
    try:
        text = fmt.format_map(fields)
    except Exception:  # config.parse checks the format; this must never stop the main loop
        text = "{title}\n{album}".format_map(fields)
    lines = [ln.rstrip() for ln in text.split("\n") if ln.strip()]
    return "\n".join(lines) or None


def describe_output(cfg, target, text, track, enabled=True, hidden=False, status=""):
    """Where the text goes over this app and why, or why it isn't shown (tray menu, log)."""
    exe = target.exe or "desktop"
    if not enabled:
        return "Hidden: Show is off in the tray menu"
    if hidden:
        return "Hidden with the hotkey"
    if target.exe in cfg.not_games:
        return "%s: hidden, listed in not_games" % exe
    if text is None:
        if track is not None and track.paused:
            return "Hidden: the song is paused"
        return "Hidden: nothing playing"
    mode, why = cfg.choose_mode(target.exe, target.exclusive)
    if status:
        return "%s: not shown, see the message in the tray (%s)" % (exe, mode)
    if mode == "rtss":
        if not target.rtss_attached:
            return "%s: not shown, RTSS is not attached to it (%s)" % (exe, why)
        return "%s: RTSS (%s)" % (exe, why)
    if not target.is_game:
        return "%s: hidden, not a game" % exe
    return "%s: safe window (%s)" % (exe, why)


def choose_track(results):
    """From the player results (in [general] players order): the first playing one, or if none
    is playing, the first paused one. So a paused AIMP doesn't block a playing Quod Libet."""
    tracks = [t for t in results if t is not None]
    for t in tracks:
        if not t.paused:
            return t
    return tracks[0] if tracks else None


def hold_track(chosen, last, player, enabled):
    """After Stop, keep the last track while its player is open."""
    if chosen is not None or not enabled or last is None or player is None:
        return chosen
    if not player.alive():
        return None
    # stopped: the position doesn't run on (and isn't known any more)
    return replace(last, position=None) if last.position is not None else last


def setup_logging(level, path, console=False):
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    try:
        fh = logging.handlers.RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2,
                                                  encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except OSError:
        pass
    if console and sys.stderr:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


def enable_crash_log(log_path):
    """Send ctypes/WinAPI crashes and thread exceptions to the log instead of losing them.

    faulthandler gets its own file (log_path + ".crash"): an open handle to the main log
    would make the RotatingFileHandler's rename fail on Windows, and logging would stop."""
    import faulthandler
    try:
        enable_crash_log.file = open(log_path + ".crash", "a", encoding="utf-8")
        faulthandler.enable(enable_crash_log.file, all_threads=True)
    except OSError:
        pass

    def thread_hook(args):
        log.error("unhandled exception in thread %s",
                  args.thread.name if args.thread else "?",
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    threading.excepthook = thread_hook


def message_box(text, title=APP_TITLE, error=False):
    if win32.IS_WINDOWS:
        win32.user32.MessageBoxW(None, text, title, 0x10 if error else 0x40)
    else:  # pragma: no cover
        print(text, file=sys.stderr)


def single_instance():
    """True if no other instance exists. The mutex lives until the process ends."""
    kernel32 = win32.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    single_instance.handle = kernel32.CreateMutexW(None, False, "Local\\NowPlayingOSD")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


# ---------- autostart ----------

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "NowPlayingOSD"


def autostart_command():
    if getattr(sys, "frozen", False):
        return '"%s"' % sys.executable
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    python = pyw if os.path.isfile(pyw) else sys.executable
    script = os.path.join(cfgmod.app_dir(), "start.pyw")
    if os.path.isfile(script):  # run from source
        return '"%s" "%s"' % (python, script)
    return '"%s" -m nowplaying_osd' % python  # installed with pip: there is no start.pyw


def is_autostart():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except OSError:
        return False


def set_autostart(enabled):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enabled:
            winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_VALUE)
            except FileNotFoundError:
                pass


# ---------- engine ----------

class Engine:
    """Everything except the tray. Runs in its own thread; actions arrive through a queue."""

    debug = False  # --debug: DEBUG log level whatever config.ini says, also after a reload

    def __init__(self, cfg, notify=None, debug=False):
        self.cfg = cfg
        self.debug = debug
        self.notify = notify or (lambda text: None)
        self.actions = queue.Queue()
        self.stop_event = threading.Event()
        self.enabled = True
        self.hidden = False
        self.track = None
        self.text = None
        self.target = Target()
        self.mode = None
        self.status = ""
        self._players = []
        self._player_state = {}
        self._rtss = None
        self._window = None
        self._hotkeys = None
        self._rtss_key = None
        self._rtss_time = 0.0
        self._rtss_status = None
        self._window_key = None
        self._target_time = 0.0
        self._scaler_time = -SCALER_CHECK
        self._scaler = 0
        self._scaler_settings = None
        self._config_time = 0.0
        self._config_mtime = self._mtime()
        self._last_errors = {}
        self._last_played = (None, None)  # (player name, its last track)
        self.last_target = None  # the last app's Target (not the desktop), for describe()
        self.last_status = ""  # the status that went with it
        self._rtss_game = None  # auto mode: the last game's Target shown through RTSS
        self._notified = set()  # errors already notified, see _set_status
        self._described = None  # what describe() last said
        self._described_log = None  # the last of those logged
        self.last_game = ""  # for the tray item: an open menu takes the foreground from the game
        self.listeners = []  # called when the track/status changes (to update the tray)
        self.text_listeners = []  # called when only the text changed (the tray tooltip)
        self._title_text = None  # text the text listeners last saw
        self._title_time = 0.0
        self._refire = False  # config reloaded: tell the listeners once the new text is ready
        self._apply_config(first=True)

    # ----- setup -----

    def _mtime(self):
        try:
            return os.stat(self.cfg.path).st_mtime_ns if self.cfg.path else None
        except OSError:
            return None

    def _build_players(self):
        from .players.aimp import AimpPlayer
        from .players.quodlibet import QuodLibetPlayer
        players = []
        for name in self.cfg.players:
            try:
                if name == "aimp":
                    players.append(AimpPlayer(self.cfg.aimp_interval))
                elif name == "quodlibet":
                    players.append(QuodLibetPlayer(
                        interval=min(self.cfg.poll_interval, 0.25),
                        check_process=self.cfg.ql_check_process, exe=self.cfg.ql_exe,
                        json_path=self.cfg.ql_json_path))
                elif name == "smtc":
                    from .players.smtc import SmtcPlayer
                    players.append(SmtcPlayer(self.cfg.poll_interval,
                                              ignore=[p for p in self.cfg.players
                                                      if p != "smtc"],
                                              hide_paused_browser=self.cfg.hide_paused_browser,
                                              hide_browser=self.cfg.hide_browser))
            except PlayerError as e:
                log.warning("%s", e)
        for p in self._players:
            p.close()
        self._players = players
        self._player_state = {p.name: (0.0, None) for p in players}

    def _style(self, layout):
        return render.Style.from_config(self.cfg.window, layout.effective_align)

    def _rtss_tags(self, layout, target, hdr, layer=0, text=""):
        tags = ""
        if self.cfg.rtss_position_tags:
            tags = lay.rtss_position_tags(layout, (target.client_w, target.client_h), layer,
                                          text)
        return tags + lay.rtss_style_tags(self.cfg.rtss_color, self.cfg.rtss_size)

    def _build_rtss(self):
        from .outputs.rtss import RtssOutput
        if self._rtss:
            self._rtss.close()
        self._rtss = RtssOutput(self.encoder, tag_builder=self._rtss_tags)
        self._rtss_key = None

    def _window_output(self):
        if self._window is None:
            from .outputs.window import WindowOutput
            self._window = WindowOutput(self._style)
        return self._window

    def _start_hotkeys(self):
        if self._hotkeys:
            self._hotkeys.stop()
            self._hotkeys = None
        if not win32.IS_WINDOWS:
            return
        from .hotkeys import HotkeyThread
        self._hotkeys = HotkeyThread(self.cfg.hotkeys, self.actions.put)
        self._hotkeys.start()
        for err in self._hotkeys.wait_ready():
            log.warning("%s", err)
            self.notify(err)

    def _apply_config(self, first=False, old=None):
        logging.getLogger().setLevel("DEBUG" if self.debug else self.cfg.log_level)
        self.encoder = AnsiEncoder(mode=self.cfg.text_mode)

        def player_settings(c):
            return (c.players, c.aimp_interval, c.poll_interval, c.hide_paused_browser,
                    c.hide_browser,
                    c.ql_check_process, c.ql_exe, c.ql_json_path)

        if first or old is None or player_settings(old) != player_settings(self.cfg):
            self._build_players()
        if first or old is None or old.text_mode != self.cfg.text_mode:
            self._build_rtss()
        self._rtss_key = self._window_key = None
        if old is not None and old.hotkeys != self.cfg.hotkeys:
            self._start_hotkeys()  # on first start this happens in run()
        log.info(self.encoder.describe())

    def reload_config(self):
        try:
            new = cfgmod.load(self.cfg.path)
        except (cfgmod.ConfigError, OSError) as e:
            msg = errors.CONFIG_ERROR % e
            log.error(msg)
            self.notify(msg)
            return False
        old, self.cfg = self.cfg, new
        self._apply_config(old=old)
        self._refire = True  # the format may have changed: the tray needs the new text
        log.info("config.ini reloaded")
        return True

    def _check_config(self, now):
        if now - self._config_time < CONFIG_CHECK:
            return
        self._config_time = now
        m = self._mtime()
        if m != self._config_mtime:
            self._config_mtime = m
            self.reload_config()

    # ----- polling -----

    def _poll(self, now):
        results = []
        for p in self._players:
            due, result = self._player_state[p.name]
            if now >= due:
                try:
                    result = p.poll()
                    self._last_errors.pop(p.name, None)
                except Exception as e:  # a player must not bring the app down
                    if self._last_errors.get(p.name) != str(e):
                        log.warning("%s: %s", p.name, e)
                        self._last_errors[p.name] = str(e)
                    result = None
                self._player_state[p.name] = (now + p.interval, result)
            results.append(result)
        chosen = choose_track(results)
        for p, result in zip(self._players, results):
            if result is chosen and chosen is not None:
                # SMTC isn't held after a stop; a song from it still ends the held one,
                # or a song stopped in AIMP would come back when a browser video ends
                self._last_played = (p.name, chosen) if p.name != "smtc" else (None, None)
        name, last = self._last_played
        player = next((p for p in self._players if p.name == name), None)
        held = hold_track(chosen, last, player, self.cfg.show_when_stopped)
        if held is None:
            # player closed (or holding is off): forget the song, so reopening the player
            # later doesn't bring back a song from its last session
            self._last_played = (None, None)
        return held

    def _detect(self, now):
        if now - self._target_time < TARGET_REFRESH:
            return self.target
        self._target_time = now
        if win32.IS_WINDOWS:
            from . import game_detect
            try:
                from .outputs.rtss import read_3d_pids
                known = set(self.cfg.games) | self.cfg.window_for | self.cfg.rtss_for
                target = game_detect.foreground(monitor_choice=self.cfg.window["monitor"],
                                                rtss_3d_pids=read_3d_pids(), known=known)
                if target is not None:  # None: the tray menu is open, keep the game we had
                    self.target = target
            except OSError as e:
                log.debug("game_detect: %s", e)
            self._note_game()
        return self.target

    def describe(self):
        """describe_output for the last app: on the way to the tray menu, the taskbar takes
        the foreground from it."""
        target, status = ((self.last_target, self.last_status) if self.last_target
                          else (self.target, self.status))
        return describe_output(self.cfg, target, self.text, self.track,
                               self.enabled, self.hidden, status)

    def _note_output(self):
        """Logs the reason the text is or isn't shown, and updates it in the tray menu."""
        if self.target.exe:
            self.last_target, self.last_status = self.target, ""
        last = self.last_target
        # the status is about the output in use now: for an app with the other one it says nothing
        if last and self.cfg.choose_mode(last.exe, last.exclusive)[0] == self.mode:
            self.last_status = self.status
        text = self.describe()
        if text != self._described:
            self._described = text
            # with no text, the "now playing" line already says why
            if self.text is not None and text != self._described_log:
                self._described_log = text
                log.info("output: %s", text)
            self._fire()

    def _note_game(self):
        if self.target.is_game and self.target.exe != self.last_game:
            self.last_game = self.target.exe
            self._fire()

    def current_layout(self):
        return self.cfg.layout_for(self.target.exe)

    # ----- output -----

    def _set_status(self, status):
        if status != self.status:
            self.status = status
            # the status clears when the user leaves an RTSS game for another app: coming back
            # to the same error is not news. _output forgets RTSS errors once RTSS works
            if status and status not in self._notified:
                self._notified.add(status)
                log.warning("%s", status)
                self.notify(status)
            self._fire()

    def _fire(self, listeners=None):
        if listeners is None:
            listeners = self.listeners
        self._title_text, self._title_time = self.text, time.monotonic()
        for cb in listeners:
            try:
                cb()
            except Exception:
                log.exception("listener")

    def _output_target(self):
        """(Target to show the text over, rtss or window).

        In auto mode an RTSS game keeps its text while another app is in front of it
        (e.g. a browser on the second monitor), until its window is minimized or closed."""
        target = self.target
        mode = self.cfg.choose_mode(target.exe, target.exclusive)[0]
        if self.cfg.output_mode != "auto":
            self._rtss_game = None
        elif target.is_game:
            self._rtss_game = target if mode == "rtss" else None
        elif mode == "window" and self._rtss_game is not None:
            game = self._rtss_game
            from . import game_detect
            if (self.cfg.choose_mode(game.exe, game.exclusive)[0] == "rtss"
                    and game_detect.on_screen(game.hwnd)):
                return game, "rtss"
            self._rtss_game = None
        return target, mode

    def _output(self, now):
        target, mode = self._output_target()
        layout = self.cfg.layout_for(target.exe)
        text = None if (self.hidden or not self.enabled) else self.text
        if target.exe in self.cfg.not_games:
            text = None

        if mode != self.mode:
            if self.mode == "rtss" and self._rtss:
                self._rtss.hide()
            elif self.mode == "window" and self._window:
                if self._window.drag_mode:
                    # otherwise the framed window would stay over the game catching clicks,
                    # and drag mode can't be turned off outside window mode
                    self._end_drag(save=False)
                    self.notify("Drag mode canceled: the output switched to RTSS.")
                self._window.hide()
            log.info("output mode: %s (%s%s%s)", mode, target.exe or "desktop",
                     ", game" if target.is_game else "",
                     ", exclusive fullscreen" if target.exclusive else "")
            self.mode = mode
            self._rtss_key = self._window_key = None

        if mode == "rtss":
            key = (text, layout, target.client_w, target.client_h)
            if text is None:
                if self._rtss_key != key:
                    self._rtss.hide()
                    self._rtss_key = key
                return
            if key != self._rtss_key or now - self._rtss_time > RTSS_REFRESH:
                status = self._rtss.show(text, layout, target)
                self._rtss_time = now
                self._rtss_key = key if status == OutputStatus.OK else None
                if status == OutputStatus.OK:
                    self._notified &= {errors.WINDOW_FAILED}  # only the RTSS errors are over
                if status != OutputStatus.BUSY:
                    self._set_status(errors.rtss_message(status))
        else:
            win = self._window_output()
            below, over = self._scaler_state(now, target)
            if win.place_below(below):
                self._window_key = None  # re-show to apply the new z-order
            elif over:
                win.restack()  # the scaler window may have come over the shown text
            if not target.is_game and not win.drag_mode:
                text = None  # desktop, browser, etc.: no window needed
            key = (text, layout, target.monitor, target.dpi, win.drag_mode)
            if key == self._window_key:
                return
            self._window_key = key
            if text is None and not win.drag_mode:
                win.hide()
            else:
                win.show(text or "Now Playing OSD", layout, target)
            # no window (CreateWindowEx failed): nothing is ever shown, so say it
            self._set_status("" if win.hwnd else errors.WINDOW_FAILED)

    def _scaler_state(self, now, target):
        """Lossless Scaling (see scalers.py) → (window to put the safe window under or 0,
        whether to bring the safe window back over a scaler window just found)."""
        if now - self._scaler_time < SCALER_CHECK:
            return self._scaler, False
        self._scaler_time = now
        self._scaler = 0
        if not win32.IS_WINDOWS or not target.hwnd:
            return 0, False
        from . import scalers
        hwnd = scalers.scaler_window(target.monitor)
        if not hwnd:
            return 0, False
        if self._scaler_settings is None:
            self._scaler_settings = scalers.SettingsCache()
        api = scalers.capture_api(self._scaler_settings.text(), target.exe_path)
        if api == "WGC":  # WGC captures only the game window: stay over the scaler's window
            return 0, True
        self._scaler = hwnd
        return hwnd, False

    def step(self):
        now = time.monotonic()
        self._handle_actions()
        self._check_config(now)
        track = self._poll(now)
        self._detect(now)
        text = format_track(self.cfg, track, now)
        new_track = track != self.track or (text is None) != (self.text is None)
        if new_track:
            log.info("now playing: %s", text.replace("\n", " | ") if text else
                     "(paused, hidden)" if track is not None and track.paused else "(nothing)")
        self.text, self.track = text, track
        if new_track or self._refire:
            self._refire = False
            self._fire()  # the whole tray (menu too): on a new track or config only
        elif text != self._title_text and now - self._title_time >= TITLE_REFRESH:
            self._fire(self.text_listeners)  # just the tooltip, e.g. the running time
        self._output(now)
        self._note_output()

    def run(self):
        log.info("%s %s started, config: %s", APP_TITLE, __version__, self.cfg.path)
        # If the previous run crashed, its text is still in RTSS, so clear it.
        self._rtss.hide()
        self._start_hotkeys()
        while not self.stop_event.is_set():
            try:
                self.step()
            except Exception:
                log.exception("main loop error")
                time.sleep(1)
            self.stop_event.wait(TICK)
        self.shutdown()

    def shutdown(self):
        if self._hotkeys:
            self._hotkeys.stop()
        if self._rtss:
            self._rtss.close()
        if self._window:
            self._window.close()
        for p in self._players:
            p.close()
        log.info("exit")

    # ----- actions (hotkeys, tray) -----

    def _handle_actions(self):
        while True:
            try:
                action = self.actions.get_nowait()
            except queue.Empty:
                return
            try:
                self.handle(action)
            except Exception:
                log.exception("action %r", action)

    def _save_failed(self, e):
        """config.ini can't be written (read-only, locked): say so, not just in the log."""
        msg = errors.SAVE_ERROR % e
        log.error(msg)
        self.notify(msg)

    def _save_layout(self, layout):
        try:
            cfgmod.save_layout(self.cfg, layout, self.target.exe)
            self._config_mtime = self._mtime()
        except OSError as e:
            self._save_failed(e)
        self._rtss_key = self._window_key = None

    def _save_values(self, section, values):
        """Writes keys from a tray action and applies them. False if config.ini can't be written."""
        try:
            cfgmod.save_values(self.cfg.path, section, values)
        except OSError as e:
            self._save_failed(e)
            return False
        self.reload_config()
        self._config_mtime = self._mtime()
        return True

    def handle(self, action):
        """action: str or (str, argument)."""
        name, arg = (action, None) if isinstance(action, str) else action
        layout = self.current_layout()
        if name in MOVES:
            dx, dy = MOVES[name]
            step = self.cfg.hotkey_step
            self._save_layout(lay.move(layout, dx * step, dy * step, step))
        elif name == "next_corner":
            self._save_layout(lay.next_corner(layout))
        elif name == "set_position":
            self._save_layout(lay.with_position(layout, arg))
        elif name == "toggle":
            self.hidden = not self.hidden
            log.info("overlay %s", "hidden" if self.hidden else "shown")
        elif name == "set_enabled":
            self.enabled = bool(arg)
        elif name == "drag_mode":
            self._toggle_drag()
        elif name == "set_mode":
            self._save_values("output", {"mode": arg})
        elif name == "set_hide_browser":
            self._save_values("general", {"hide_browser": "yes" if arg else "no"})
        elif name == "set_hide_not_playing":
            show = "no" if arg else "yes"
            self._save_values("general", {"show_when_paused": show, "show_when_stopped": show})
        elif name == "toggle_not_game":
            games = self.cfg.not_games ^ {arg}
            if self._save_values("output", {"not_games": ", ".join(sorted(games))}):
                log.info("%s: %s", arg, "hide" if arg in games else "show")
        elif name == "reload":
            self.reload_config()
        self._fire()

    def _toggle_drag(self):
        if self._window is not None and self._window.drag_mode:
            self._end_drag()  # always allowed, whatever the output mode now
            return
        if self.mode != "window":
            self.notify("Dragging works in safe window mode. In RTSS, move the "
                        "overlay with Ctrl+Alt+arrow keys.")
            return
        win = self._window_output()
        win.set_drag_mode(True)
        self._window_key = None
        log.info("drag mode on")

    def _end_drag(self, save=True):
        """Turns drag mode off; save: store where the window was dragged to."""
        result = self._window.set_drag_mode(False)
        self._window_key = None
        if result is None:
            return
        if not save:
            log.info("drag mode canceled")
            return
        origin, size = result
        new = lay.layout_from_window(self.current_layout(), self.target.monitor, origin, size)
        self._save_layout(new)
        log.info("position saved: %s", new)

    def stop(self):
        self.stop_event.set()


# ---------- tray ----------

def make_icon(active=True, size=64):
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    color = (80, 200, 120, 255) if active else (150, 150, 150, 255)
    d.rounded_rectangle((2, 2, size - 3, size - 3), radius=size // 5, fill=(30, 30, 30, 255))
    s = size / 64
    d.ellipse((14 * s, 38 * s, 30 * s, 52 * s), fill=color)
    d.ellipse((36 * s, 32 * s, 52 * s, 46 * s), fill=color)
    d.rectangle((26 * s, 14 * s, 30 * s, 45 * s), fill=color)
    d.rectangle((48 * s, 8 * s, 52 * s, 39 * s), fill=color)
    d.polygon([(26 * s, 14 * s), (52 * s, 8 * s), (52 * s, 16 * s), (26 * s, 22 * s)],
              fill=color)
    return img


POSITION_LABELS = [
    ("top-right", "Top right"), ("top-center", "Top center"),
    ("top-left", "Top left"), ("center-right", "Center right"),
    ("center-left", "Center left"), ("bottom-right", "Bottom right"),
    ("bottom-center", "Bottom center"), ("bottom-left", "Bottom left"),
]


class Tray:
    def __init__(self, engine, log_path):
        import pystray
        self.pystray = pystray
        self.engine = engine
        self.log_path = log_path
        self.icon = pystray.Icon("NowPlayingOSD", make_icon(), APP_TITLE, menu=self._menu())
        engine.notify = self.notify
        engine.listeners.append(self.refresh)
        engine.text_listeners.append(self.refresh_title)

    def notify(self, text):
        try:
            self.icon.notify(text[:250], APP_TITLE)
        except Exception:
            pass

    def refresh_title(self):
        e = self.engine
        if e.status:
            title = e.status
        elif e.text:
            title = e.text.replace("\n", " — ")
        else:
            title = "nothing playing"
        title = ("%s: %s" % (APP_TITLE, title))[:127]
        if self.icon.title != title:
            self.icon.title = title

    def refresh(self):
        e = self.engine
        self.refresh_title()
        self.icon.icon = make_icon(e.enabled and not e.hidden)
        self.icon.update_menu()

    def _menu(self):
        M, Item = self.pystray.Menu, self.pystray.MenuItem
        e = self.engine
        put = e.actions.put

        def position_item(pos, label):
            return Item(label, lambda: put(("set_position", pos)),
                        checked=lambda _i: e.current_layout().position == pos, radio=True)

        def mode_item(mode, label):
            return Item(label, lambda: put(("set_mode", mode)),
                        checked=lambda _i: e.cfg.output_mode == mode, radio=True)

        def hide_not_playing():
            """Paused and stopped songs are both hidden (see set_hide_not_playing)."""
            return not e.cfg.show_when_paused and not e.cfg.show_when_stopped

        def toggle_autostart(_icon, _item):
            try:
                set_autostart(not is_autostart())
            except OSError as ex:
                self.notify("Could not change autostart: %s" % ex)

        return M(
            Item(lambda _i: (e.text or "nothing playing").replace("\n", " — ")[:60], None,
                 enabled=False),
            Item(lambda _i: e.describe()[:90], None, enabled=False),
            M.SEPARATOR,
            Item("Show", lambda: put(("set_enabled", not e.enabled)),
                 checked=lambda _i: e.enabled, default=True),
            Item("Position", M(
                *[position_item(p, label) for p, label in POSITION_LABELS],
                M.SEPARATOR,
                Item("Next corner", lambda: put("next_corner")),
                Item("Drag with mouse (window)", lambda: put("drag_mode"),
                     checked=lambda _i: bool(e._window and e._window.drag_mode)),
            )),
            Item("Output mode", M(
                mode_item("auto", "Auto (window, RTSS in exclusive fullscreen)"),
                mode_item("rtss", "RTSS"),
                mode_item("window", "Safe window"),
            )),
            M.SEPARATOR,
            Item("Hide browser", lambda: put(("set_hide_browser", not e.cfg.hide_browser)),
                 checked=lambda _i: e.cfg.hide_browser),
            Item("Hide when not playing",
                 lambda: put(("set_hide_not_playing", not hide_not_playing())),
                 checked=lambda _i: hide_not_playing()),
            Item(lambda _i: "Don't show over %s" % (e.last_game or "this game"),
                 lambda: put(("toggle_not_game", e.last_game)),
                 checked=lambda _i: e.last_game in e.cfg.not_games,
                 enabled=lambda _i: bool(e.last_game)),
            M.SEPARATOR,
            Item("Open config.ini", lambda: os.startfile(e.cfg.path)),
            Item("Reload config.ini", lambda: put("reload")),
            Item("Open log", lambda: os.startfile(self.log_path)),
            Item("Start with Windows", toggle_autostart,
                 checked=lambda _i: is_autostart()),
            M.SEPARATOR,
            Item("Exit", self.quit),
        )

    def quit(self):
        self.engine.stop()
        self.icon.stop()

    def run(self):
        worker = threading.Thread(target=self.engine.run, name="engine", daemon=True)

        def setup(icon):
            icon.visible = True
            worker.start()

        self.icon.run(setup=setup)
        self.engine.stop()
        worker.join(3)


# ---------- RTSS tag test ----------

def tag_test_variants(layer, translit):
    L = "<L%d>" % layer
    ru = "Kirillitsa translitom" if translit else "Кириллица текстом"
    text6 = "test 6: top-right, offset 80/40"
    return [
        ("1 plain, no tags", "NowPlayingOSD test 1: plain text, no tags"),
        ("2 <P2>%s top-right" % L, "<P2>%stest 2: sticky top-right" % L),
        ("3 <P8>%s bottom-right" % L, "<P8>%stest 3: sticky bottom-right" % L),
        ("4 <P6>%s bottom-left" % L, "<P6>%stest 4: sticky bottom-left" % L),
        ("5 <P1>%s top-center" % L, "<P1>%stest 5: sticky top-center" % L),
        ("6 extent+margins",
         "<P2>%s%s<M=0,40,80,0>%s" % (L, lay.rtss_extent(text6, 80, 40), text6)),
        ("7 <P=200,100>", "<P=200,100>%stest 7: absolute 200,100" % L),
        ("8 color", "<P2>%s<C=FF5050>test 8: red<C>\nsecond line" % L),
        ("9 cyrillic", "<P2>%stest 9: %s" % (L, ru)),
    ]


def run_tag_test(cfg, seconds=6, rounds=2):
    from .outputs.rtss import HEADER_SIZE, SHARED_MEMORY_NAME, Header, RtssOutput, foreign_info
    enc = AnsiEncoder(mode=cfg.text_mode)
    rtss = RtssOutput(enc)
    try:
        with win32.Mapping(SHARED_MEMORY_NAME, win32.FILE_MAP_READ) as view:
            info = foreign_info(view, Header.parse(view.read(0, HEADER_SIZE)), rtss.owner)
    except win32.MappingError:
        message_box(errors.rtss_message(OutputStatus.NOT_RUNNING), error=True)
        return 1
    translit = not enc.native_cyrillic
    variants = tag_test_variants(info.max_layer + 1, translit)
    log.info("RTSS tag test: %d variants, %d s each, layer %d", len(variants), seconds,
             info.max_layer + 1)
    try:
        for _ in range(rounds):
            for name, text in variants:
                status = rtss.write_raw(enc.encode(text))
                log.info("variant %s -> %s", name, status)
                print("variant %s -> %s" % (name, status), flush=True)
                if status in (OutputStatus.NOT_RUNNING, OutputStatus.ACCESS_DENIED):
                    message_box(errors.rtss_message(status), error=True)
                    return 1
                time.sleep(seconds)
    except KeyboardInterrupt:
        pass
    finally:
        rtss.hide()
    return 0


# ---------- entry point ----------

def main(argv=None):
    ap = argparse.ArgumentParser(prog="NowPlayingOSD", description=APP_TITLE)
    ap.add_argument("--config", help="path to config.ini")
    ap.add_argument("--debug", action="store_true", help="verbose log, also to the console")
    ap.add_argument("--test-tags", action="store_true",
                    help="cycle through position tag variants in RTSS")
    ap.add_argument("--version", action="version", version=__version__)
    if sys.stdout is None:  # exe without a console: --help / --version / errors go to a message box
        import io
        buf = io.StringIO()
        sys.stdout = sys.stderr = buf
        try:
            args = ap.parse_args(argv)
        except SystemExit as e:
            message_box(buf.getvalue().strip() or APP_TITLE, error=bool(e.code))
            return e.code or 0
        finally:
            sys.stdout = sys.stderr = None
    else:
        args = ap.parse_args(argv)

    path = args.config or cfgmod.default_path()
    log_path = os.path.join(os.path.dirname(os.path.abspath(path)), "nowplaying_osd.log")
    setup_logging(logging.DEBUG if args.debug else logging.INFO, log_path,
                  console=args.debug or args.test_tags)
    enable_crash_log(log_path)
    try:
        cfg = cfgmod.load(path)
    except (cfgmod.ConfigError, OSError) as e:
        message_box("Error in config.ini:\n%s\n\nFix the file or delete it, and it will be "
                    "created again.\n%s" % (e, path), error=True)
        return 2

    if args.test_tags:
        return run_tag_test(cfg)

    if win32.IS_WINDOWS:
        if not single_instance():
            message_box(errors.ALREADY_RUNNING)
            return 0
        from .outputs.window import set_dpi_awareness
        set_dpi_awareness()

    engine = Engine(cfg, debug=args.debug)
    try:
        tray = Tray(engine, log_path)
    except Exception:
        log.exception("tray unavailable, running without it (Ctrl+C to exit)")
        try:
            engine.run()
        except KeyboardInterrupt:
            engine.stop()
            engine.shutdown()
        return 0
    tray.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
