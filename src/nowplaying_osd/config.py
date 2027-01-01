# -*- coding: utf-8 -*-
"""Settings from config.ini.

config.ini sits next to the exe (or next to the src folder when run from source).
If that location isn't writable, or the package was installed with pip:
%APPDATA%\\NowPlayingOSD\\config.ini.
On first run the file is created from DEFAULT_INI. [game:<name.exe>] sections
override the position and output mode for a specific game.
"""
import configparser
import math
import os
import re
import sys
from dataclasses import dataclass, field

APP_NAME = "NowPlayingOSD"

POSITIONS = ("top-right", "top-left", "top-center", "bottom-right", "bottom-left",
             "bottom-center", "center-left", "center-right", "custom")
ALIGNS = ("auto", "left", "right", "center")
OUTPUT_MODES = ("rtss", "window", "auto")
PLAYERS = ("aimp", "quodlibet", "smtc")

DEFAULT_INI = """\
; Now Playing OSD settings.
; Changes apply without a restart (the file is reloaded when saved).
; \\n in a format string is a line break. Available: {title} {album} {artist}
; {time} - position and length, "1:23 / 3:45" (updates every second);
; {position} and {length} - the same separately.

[general]
; Players by priority: aimp, quodlibet, smtc (any player in the Windows media flyout).
; A playing player always beats a paused one.
players = aimp, quodlibet, smtc
format_playing = {title}\\n{album}
format_paused = {title}\\n{album}
; Show a paused song. With show_when_stopped = no too, the text hides whenever nothing
; is playing (tray menu: Hide when not playing)
show_when_paused = yes
; After Stop, keep the last song's title while the player (AIMP, Quod Libet) is open
show_when_stopped = yes
; Hide a browser while its video is paused (show it while playing)
hide_paused_browser = yes
; Never show a browser: background video stays out of the game even while playing
hide_browser = no
; How often to poll players, seconds (AIMP is polled more often, see aimp_interval)
poll_interval = 1.0
aimp_interval = 0.25
; Cyrillic in RTSS: translit - as Latin letters (Kino - Gruppa krovi);
;                   native - real letters in the Windows code page. In testing, RTSS 7.3.5
;                   drew no Cyrillic at all, hence the translit default.
; For real Cyrillic use output mode window (the "safe window").
text_mode = translit
; DEBUG, INFO, WARNING, ERROR
log_level = INFO

[output]
; window - "safe window" over the game: full Unicode, nothing injected into the game,
;          visible in borderless and windowed mode (default);
; rtss   - RivaTuner overlay: visible in exclusive fullscreen too,
;          but RTSS draws no Cyrillic, so it is transliterated;
; auto   - picked for each game: window in borderless and windowed mode,
;          rtss in exclusive fullscreen and for games in rtss_for.
mode = window
; For mode = window and auto: games that always go through RTSS
rtss_for =
; For mode = auto: games kept in the safe window (wins over rtss_for)
window_for =
; Apps to never show over, even if they look like a game.
; Overrides every other setting. Example: not_games = photoshop.exe, oldgame.exe
not_games =

[layout]
; top-right | top-left | top-center | bottom-right | bottom-left | bottom-center |
; center-left | center-right | custom
position = top-right
; Offset from the chosen edge: pixels (20) or percent of the screen (5%)
offset_x = 0
offset_y = 0
; For position = custom only: coordinates of the text's top-left corner
x = 0
y = 0
; Line alignment: auto | left | right | center (auto: toward the edge the text sits at)
align = auto

[rtss]
; yes - position is set with RTSS tags (<P2><L0> etc.) from [layout];
; no  - text goes where the OSD is in RTSS settings (if tags fail in your RTSS version)
position_tags = yes
; Text color RRGGBB and size in percent (empty: as in RTSS settings)
color =
size =

[window]
font = Segoe UI
font_size = 18
bold = yes
color = FFFFFF
outline_color = 000000
outline_width = 2
shadow = yes
; Background: color and opacity 0-100 (0: no background)
background = 000000
background_opacity = 35
padding = 8
; Which monitor: game (the one with the active window), primary, or a number 1, 2, ...
monitor = game

[hotkeys]
; Format: Ctrl+Alt+Up. Empty: the hotkey is off.
move_up = Ctrl+Alt+Up
move_down = Ctrl+Alt+Down
move_left = Ctrl+Alt+Left
move_right = Ctrl+Alt+Right
next_corner = Ctrl+Alt+PageDown
toggle = Ctrl+Alt+H
drag_mode = Ctrl+Alt+D
; Nudge step, pixels
step = 10

[quodlibet]
; Show Quod Libet only while quodlibet.exe is running
check_process = yes
exe = quodlibet.exe
; Now Playing Export plugin file (empty: %APPDATA%\\Quod Libet\\now_playing.json)
json_path =
; Without the plugin pause is not detected: "quodlibet --status" returns nothing on Windows.

; Example of per-game settings:
; [game:eldenring.exe]
; position = bottom-left
; offset_x = 20
; offset_y = 5%
; mode = window
"""


class ConfigError(ValueError):
    pass


# ---------- values ----------

@dataclass(frozen=True)
class Offset:
    """Offset in pixels or in percent of the screen size."""
    value: float = 0
    percent: bool = False

    @classmethod
    def parse(cls, text):
        text = (text or "0").strip().replace(",", ".")
        percent = text.endswith("%")
        try:
            value = float(text.rstrip("%").strip() or 0)
        except ValueError:
            value = math.nan
        if not math.isfinite(value):
            raise ConfigError("bad offset %r (example: 20 or 5%%)" % text)
        return cls(value, percent)

    def to_px(self, total):
        return round(total * self.value / 100) if self.percent else round(self.value)

    def __str__(self):
        v = int(self.value) if self.value == int(self.value) else self.value
        return "%s%%" % v if self.percent else str(v)


@dataclass(frozen=True)
class Layout:
    position: str = "top-right"
    offset_x: Offset = Offset()
    offset_y: Offset = Offset()
    x: int = 0
    y: int = 0
    align: str = "auto"

    @property
    def effective_align(self):
        if self.align != "auto":
            return self.align
        if self.position.endswith("right"):
            return "right"
        if self.position.endswith("center") and self.position != "center-left":
            return "center"
        return "left"


@dataclass
class GameOverride:
    exe: str
    layout_keys: dict = field(default_factory=dict)  # raw strings from the section
    mode: str = ""
    # The section name as written ("game: Foo.exe"): saving goes back into it. A rebuilt
    # "game:foo.exe" would add a second section that overrides this one, mode included.
    section: str = ""


@dataclass
class Config:
    players: tuple = ("aimp", "quodlibet", "smtc")
    format_playing: str = "{title}\n{album}"
    format_paused: str = "{title}\n{album}"
    show_when_paused: bool = True
    show_when_stopped: bool = True
    hide_paused_browser: bool = True
    hide_browser: bool = False
    poll_interval: float = 1.0
    aimp_interval: float = 0.25
    text_mode: str = "translit"
    log_level: str = "INFO"

    output_mode: str = "window"
    window_for: frozenset = frozenset()
    rtss_for: frozenset = frozenset()
    not_games: frozenset = frozenset()

    layout: Layout = Layout()

    rtss_position_tags: bool = True
    rtss_color: str = ""
    rtss_size: int = 0

    window: dict = field(default_factory=dict)
    hotkeys: dict = field(default_factory=dict)
    hotkey_step: int = 10

    ql_check_process: bool = True
    ql_exe: str = "quodlibet.exe"
    ql_json_path: str = ""

    games: dict = field(default_factory=dict)  # exe (lower) → GameOverride
    path: str = ""

    def layout_for(self, exe):
        """Layout, taking the [game:<exe>] section into account."""
        game = self.games.get((exe or "").lower())
        if not game or not game.layout_keys:
            return self.layout
        return _parse_layout(game.layout_keys, base=self.layout, where="[game:%s]" % game.exe)

    def choose_mode(self, exe, exclusive=False):
        """(rtss or window, why) for this game.

        exclusive: the game is in exclusive fullscreen now, no window is visible over it."""
        exe = (exe or "").lower()
        game = self.games.get(exe)
        if game and game.mode in ("rtss", "window"):
            mode, why = game.mode, "set in [game:%s]" % exe
        elif self.output_mode == "auto" and exe in self.window_for:
            mode, why = "window", "listed in window_for"
        elif self.output_mode != "rtss" and exe in self.rtss_for:
            mode, why = "rtss", "listed in rtss_for"
        elif self.output_mode == "auto":
            mode, why = "window", "auto: not exclusive fullscreen"
        else:
            mode, why = self.output_mode, "mode = %s" % self.output_mode
        if mode == "window" and exclusive:
            return "rtss", "exclusive fullscreen"
        return mode, why

    def mode_for(self, exe):
        """rtss or window for this game when it isn't in exclusive fullscreen."""
        return self.choose_mode(exe)[0]


# ---------- parsing ----------

_BOOL = {"1": True, "yes": True, "true": True, "on": True, "да": True,
         "0": False, "no": False, "false": False, "off": False, "нет": False}


def _bool(text, key):
    try:
        return _BOOL[text.strip().lower()]
    except KeyError:
        raise ConfigError("%s: expected yes/no, not %r" % (key, text)) from None


def _float(text, key, minimum=0.0):
    try:
        v = float(text.strip().replace(",", "."))
    except ValueError:
        v = math.nan
    if not math.isfinite(v):  # nan would stop polling, inf would never poll again
        raise ConfigError("%s: expected a number, not %r" % (key, text))
    if v < minimum:
        raise ConfigError("%s: value must be at least %s" % (key, minimum))
    return v


def _int(text, key, default=0):
    text = text.strip()
    if not text:
        return default
    try:
        return int(float(text))
    except (ValueError, OverflowError):  # OverflowError: 1e999, inf
        raise ConfigError("%s: expected an integer, not %r" % (key, text)) from None


def _choice(text, key, choices):
    v = text.strip().lower()
    if v not in choices:
        raise ConfigError("%s: allowed values are %s, not %r" % (key, " / ".join(choices), text))
    return v


def _text_mode(text):
    v = text.strip().lower()
    v = {"auto": "translit"}.get(v, v)  # old value
    return _choice(v, "[general] text_mode", ("translit", "native"))


def _color(text, key):
    v = text.strip().lstrip("#").upper()
    if v and not re.fullmatch(r"[0-9A-F]{6}", v):
        raise ConfigError("%s: expected an RRGGBB color, not %r" % (key, text))
    return v


def _list(text):
    return [p.strip() for p in re.split(r"[,;]", text or "") if p.strip()]


def _unescape(text):
    return text.replace("\\n", "\n")


class _FormatFields(dict):
    """Unknown fields are empty, as in the overlay itself (app.format_track)."""

    def __missing__(self, key):
        return ""


FORMAT_SAMPLE = {"title": "Title", "album": "Album", "artist": "Artist", "position": "1:23",
                 "length": "3:45", "time": "1:23 / 3:45"}


def _format(text, key):
    """A format string, checked now: a broken one would fail on every track."""
    fmt = _unescape(text)
    try:
        fmt.format_map(_FormatFields(FORMAT_SAMPLE))
    except (ValueError, TypeError, AttributeError, IndexError, KeyError) as e:
        raise ConfigError("%s: bad format %r (%s). Available: {title} {album} {artist} "
                          "{time} {position} {length}" % (key, text, e)) from None
    return fmt


def _parse_layout(sect, base=None, where="[layout]"):
    base = base or Layout()
    get = sect.get
    try:
        return Layout(
            position=_choice(get("position", base.position), where + " position", POSITIONS),
            offset_x=Offset.parse(get("offset_x")) if "offset_x" in sect else base.offset_x,
            offset_y=Offset.parse(get("offset_y")) if "offset_y" in sect else base.offset_y,
            x=_int(get("x", ""), where + " x", base.x),
            y=_int(get("y", ""), where + " y", base.y),
            align=_choice(get("align", base.align), where + " align", ALIGNS),
        )
    except ConfigError as e:
        if str(e).startswith("["):
            raise
        raise ConfigError("%s %s" % (where, e)) from None


def new_parser():
    p = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=None)
    p.optionxform = str.lower
    return p


def parse(text, path=""):
    """Parses config.ini text. Missing keys come from DEFAULT_INI."""
    p = new_parser()
    p.read_string(DEFAULT_INI)
    try:
        p.read_string(text, source=path or "<config>")
    except configparser.Error as e:
        raise ConfigError("config.ini syntax error: %s" % e) from None

    g, o, r, w, h, q = (p["general"], p["output"], p["rtss"], p["window"], p["hotkeys"],
                        p["quodlibet"])
    # a repeated name is dropped: the engine keeps per-player state by name
    players = tuple(dict.fromkeys(x.lower() for x in _list(g["players"])))
    for name in players:
        if name not in PLAYERS:
            raise ConfigError("[general] players: unknown player %r (available: %s)"
                              % (name, ", ".join(PLAYERS)))

    cfg = Config(
        players=players,
        format_playing=_format(g["format_playing"], "[general] format_playing"),
        format_paused=_format(g["format_paused"], "[general] format_paused"),
        show_when_paused=_bool(g["show_when_paused"], "[general] show_when_paused"),
        show_when_stopped=_bool(g["show_when_stopped"], "[general] show_when_stopped"),
        hide_paused_browser=_bool(g["hide_paused_browser"], "[general] hide_paused_browser"),
        hide_browser=_bool(g["hide_browser"], "[general] hide_browser"),
        poll_interval=_float(g["poll_interval"], "[general] poll_interval", 0.1),
        aimp_interval=_float(g["aimp_interval"], "[general] aimp_interval", 0.05),
        text_mode=_text_mode(g["text_mode"]),
        log_level=_choice(g["log_level"], "[general] log_level",
                          ("debug", "info", "warning", "error")).upper(),
        output_mode=_choice(o["mode"], "[output] mode", OUTPUT_MODES),
        window_for=frozenset(x.lower() for x in _list(o["window_for"])),
        rtss_for=frozenset(x.lower() for x in _list(o["rtss_for"])),
        not_games=frozenset(x.lower() for x in _list(o["not_games"])),
        layout=_parse_layout(p["layout"]),
        rtss_position_tags=_bool(r["position_tags"], "[rtss] position_tags"),
        rtss_color=_color(r["color"], "[rtss] color"),
        rtss_size=max(0, _int(r["size"], "[rtss] size")),  # <S=-5> makes no sense
        window={
            "font": w["font"].strip() or "Segoe UI",
            "font_size": _int(w["font_size"], "[window] font_size", 18),
            "bold": _bool(w["bold"], "[window] bold"),
            "color": _color(w["color"], "[window] color") or "FFFFFF",
            "outline_color": _color(w["outline_color"], "[window] outline_color") or "000000",
            "outline_width": _int(w["outline_width"], "[window] outline_width"),
            "shadow": _bool(w["shadow"], "[window] shadow"),
            "background": _color(w["background"], "[window] background") or "000000",
            "background_opacity": max(0, min(100, _int(w["background_opacity"],
                                                       "[window] background_opacity"))),
            "padding": _int(w["padding"], "[window] padding"),
            "monitor": w["monitor"].strip().lower() or "game",
        },
        hotkeys={k: v.strip() for k, v in h.items() if k != "step"},
        hotkey_step=max(1, _int(h["step"], "[hotkeys] step", 10)),
        ql_check_process=_bool(q["check_process"], "[quodlibet] check_process"),
        ql_exe=q["exe"].strip() or "quodlibet.exe",
        # %APPDATA% and ~ (the Quod Libet plugin expands ~ in its own path setting)
        ql_json_path=os.path.expanduser(os.path.expandvars(q["json_path"].strip())),
        path=path,
    )

    for name in p.sections():
        if not name.lower().startswith("game:"):
            continue
        exe = name[5:].strip()
        sect = dict(p[name])
        mode = sect.pop("mode", "").strip().lower()
        if mode and mode not in ("rtss", "window"):
            raise ConfigError("[%s] mode: allowed values are rtss / window, not %r" % (name, mode))
        layout_keys = {k: v for k, v in sect.items()
                       if k in ("position", "offset_x", "offset_y", "x", "y", "align")}
        game = GameOverride(exe=exe, layout_keys=layout_keys, mode=mode, section=name)
        _parse_layout(layout_keys, base=cfg.layout, where="[%s]" % name)  # validation
        cfg.games[exe.lower()] = game
    return cfg


# ---------- file ----------

def app_dir(module_file=__file__):
    """App folder: next to the exe, the project root when run from source,
    or %APPDATA%\\NowPlayingOSD for a package installed with pip (site-packages)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    here = os.path.dirname(os.path.abspath(module_file))
    root = os.path.dirname(os.path.dirname(here))  # src/nowplaying_osd → root
    return root if os.path.basename(os.path.dirname(here)) == "src" else user_dir()


def user_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_NAME)


def _writable(directory):
    try:
        os.makedirs(directory, exist_ok=True)
        probe = os.path.join(directory, ".write_test")
        with open(probe, "w"):
            pass
        os.remove(probe)
        return True
    except OSError:
        return False


def default_path():
    env = os.environ.get("NOWPLAYING_CONFIG")
    if env:
        return env
    local = os.path.join(app_dir(), "config.ini")
    if os.path.isfile(local) or _writable(app_dir()):
        return local
    return os.path.join(user_dir(), "config.ini")


def load(path=None):
    """Reads config.ini (creates it from the template if missing)."""
    path = path or default_path()
    if not os.path.isfile(path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(DEFAULT_INI)
    with open(path, encoding="utf-8-sig") as f:
        return parse(f.read(), path)


# ---------- targeted file edits that keep comments ----------

_SECTION_RE = re.compile(r"^\s*\[(?P<name>[^\]]+)\]\s*$")
# "key = value" and "key: value": configparser reads both, so a missed "key: value" line
# would get a second "key = ..." line, and the file would no longer load (duplicate key)
_KEY_RE = re.compile(r"^(?P<indent>\s*)(?P<key>[^;#=:\s][^=:]*?)\s*[=:]")


def set_values_in_text(text, section, values):
    """Returns INI text with values (dict) set in section.

    Comments and line order are kept. A missing section is added at the end,
    a missing key at the end of its section.
    """
    lines = text.splitlines()
    pending = {k.lower(): (k, str(v)) for k, v in values.items()}
    start = end = None
    for i, line in enumerate(lines):
        m = _SECTION_RE.match(line)
        if m:
            if start is not None and end is None:
                end = i
            if m.group("name").strip().lower() == section.strip().lower():
                start, end = i, None
            continue
        if start is not None and end is None:
            km = _KEY_RE.match(line)
            if km and km.group("key").strip().lower() in pending:
                key, val = pending.pop(km.group("key").strip().lower())
                lines[i] = "%s%s = %s" % (km.group("indent"), km.group("key").strip(), val)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("[%s]" % section)
        lines.extend("%s = %s" % kv for kv in pending.values())
    elif pending:
        if end is None:
            end = len(lines)
        # insert after the section's last non-empty line
        insert_at = end
        while insert_at - 1 > start and not lines[insert_at - 1].strip():
            insert_at -= 1
        for kv in pending.values():
            lines.insert(insert_at, "%s = %s" % kv)
            insert_at += 1
    return "\n".join(lines) + "\n"


def save_values(path, section, values):
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    new = set_values_in_text(text, section, values)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(new)
    os.replace(tmp, path)


def layout_to_values(layout):
    return {"position": layout.position, "offset_x": str(layout.offset_x),
            "offset_y": str(layout.offset_y), "x": layout.x, "y": layout.y,
            "align": layout.align}


def save_layout(cfg, layout, exe=None):
    """Saves the layout: to [game:<exe>] if that section exists, otherwise to [layout]."""
    game = cfg.games.get((exe or "").lower())
    if game:
        section = game.section or "game:%s" % game.exe
        values = {k: v for k, v in layout_to_values(layout).items()
                  if k in ("position", "offset_x", "offset_y") or layout.position == "custom"}
        save_values(cfg.path, section, values)
        game.layout_keys.update({k: str(v) for k, v in values.items()})
    else:
        save_values(cfg.path, "layout", layout_to_values(layout))
        cfg.layout = layout


__all__ = ["Config", "ConfigError", "Layout", "Offset", "DEFAULT_INI", "load", "parse",
           "save_layout", "save_values", "set_values_in_text", "default_path", "app_dir",
           "user_dir"]
