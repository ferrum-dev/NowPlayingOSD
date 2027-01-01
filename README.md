# Now Playing OSD

[![CI](https://github.com/ferrum-dev/NowPlayingOSD/actions/workflows/ci.yml/badge.svg)](https://github.com/ferrum-dev/NowPlayingOSD/actions/workflows/ci.yml) [![Release](https://img.shields.io/github/v/release/ferrum-dev/NowPlayingOSD)](https://github.com/ferrum-dev/NowPlayingOSD/releases/latest) [![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Shows the song currently playing in **AIMP** or **Quod Libet** on top of your game: the track title, album and, if you like, the time in the song. By default the text sits in the top-right corner, and the position is configurable. You don't need to alt-tab to see what's playing.

[Русская версия](README.ru.md) · [Dev blog: how it was made](docs/devblog/01-making-of.md)

![Song title, album and time in the top-right corner of a game](assets/screenshot.png)

## Features

- Sources: **AIMP** (Remote API), **Quod Libet** (plugin with pause support, or the `current` file), **any player shown in the Windows media flyout** (SMTC: browsers, Spotify, …).
- Two output modes:
  - **Safe window** (default): a separate transparent always-on-top window. Real Unicode, nothing injected into the game; visible in borderless and windowed mode. Shown only over games, not over the desktop or a browser.
  - **RTSS**: the RivaTuner Statistics Server overlay. Visible in every display mode, including exclusive fullscreen, with DirectX 9/10/11/12, OpenGL and Vulkan. Cyrillic is transliterated.
- The mode can be set per game. In exclusive fullscreen the app switches from the window to RTSS by itself.
- Song time: `{time}` shows the position and length, `1:23 / 3:45`, updated every second.
- You can exclude an app you don't want the text over, and hide the browser as a source.
- Works with Lossless Scaling: the text shows once, not twice.
- Position: 8 presets plus custom coordinates, offsets in pixels or percent, per-game overrides.
- Hotkeys: nudge, next corner, hide/show, drag with the mouse.
- Tray icon, log file, start with Windows. Ships as a single `.exe`, no Python required.

## Support matrix

| | RTSS | Safe window |
|---|---|---|
| DirectX 9 / 10 / 11 / 12, OpenGL, Vulkan | yes | yes (window over the game) |
| DirectX 7 / 8 | via [dgVoodoo2](#old-games-directx-7--8) | yes, if windowed |
| Exclusive fullscreen | **yes** | **no** |
| Borderless / windowed | yes | yes |
| Injects into the game process | yes (RTSS does) | **no** |
| Online games with anti-cheat | depends on the game | safe* |
| Cyrillic / non-Latin text | transliterated (RTSS draws no Cyrillic) | always real |

\* There are no guarantees against anti-cheat systems; see [Online games](#online-games-and-anti-cheat).

Windows 11 x64 (primary), Windows 10 x64.

## Installation

1. Download `NowPlayingOSD-windows-x64.zip` from Releases and unzip it to a writable folder, for example `C:\Programs\NowPlayingOSD` (`config.ini` and the log are created next to the exe).
2. Run `NowPlayingOSD.exe`. A note icon appears in the tray.
3. Quod Libet: install the plugin (below). AIMP needs no setup.
4. Autostart: tray menu → **Start with Windows**.
5. For games in exclusive fullscreen, install and run [RivaTuner Statistics Server](https://www.guru3d.com/download/rtss-rivatuner-statistics-server-download/) with **Show On-Screen Display** on. Other games don't need RTSS.

> RTSS running as administrator usually isn't a problem. If the tray says "No access to RTSS", run `NowPlayingOSD.exe` as administrator too.

### Quod Libet

Without the plugin, the app reads the `current` file that Quod Libet writes itself. That file knows nothing about pause, and `quodlibet --status` returns nothing on Windows (QL's named pipe is inbound only). So without the plugin, a paused track keeps showing.

The **Now Playing Export** plugin reports track changes, pause and stop instantly, and the position in the song for `{time}`. See [plugins/quodlibet/INSTALL.md](plugins/quodlibet/INSTALL.md) for details:

1. Copy `plugins/quodlibet/now_playing_export.py` to `%APPDATA%\Quod Libet\plugins\` (create the folder if needed).
2. Restart Quod Libet, then enable **Now Playing Export** under **File → Plugins**.

### Running from source

```bash
python -m pip install -e ".[smtc]"
```

```bash
pythonw start.pyw
```

Run from source, `config.ini` and the log sit in the project folder. Installed with `pip install .` (without `-e`), the app starts with `nowplaying-osd` (or `pythonw -m nowplaying_osd`) and keeps them in `%APPDATA%\NowPlayingOSD`.

## Configuration

Everything lives in `config.ini` next to the exe. It is created on first run; see the commented [config.example.ini](config.example.ini). Changes apply without a restart. Tray menu → **Open config.ini**.

The main settings:

```ini
[general]
players = aimp, quodlibet, smtc        ; priority; a playing player beats a paused one
format_playing = {title}\n{album}      ; {title} {album} {artist} {time}, \n is a line break
format_paused = {title}\n{album}       ; you can add a label, e.g. {title} (paused)
show_when_paused = yes                 ; both no: hide when not playing (also in the tray menu)
show_when_stopped = yes                ; keep the title after Stop while the player is open
hide_paused_browser = yes              ; hide a browser while its video is paused
hide_browser = no                      ; yes: never show a browser (also in the tray menu)
text_mode = translit                   ; translit | native: Cyrillic in RTSS

[output]
mode = window                          ; window | rtss | auto
rtss_for = oldgame.exe                 ; for window and auto: games that always use RTSS
window_for =                           ; for auto: games kept in the safe window
not_games = photoshop.exe              ; never show over these apps (also in the tray menu)
```

**Song time.** `{time}` shows the playback position and length, `1:23 / 3:45`, updated every second. `{position}` and `{length}` give them separately. For example, `format_playing = {title}\n{album}\n{time}`. A line that ends up empty is dropped. Where it comes from:

- **AIMP**: position and length.
- **Quod Libet** with the Now Playing Export plugin: position and length; without the plugin: length only (the `current` file doesn't tell when playback paused).
- **Media flyout (SMTC)**: whatever the app reports. Verified: YouTube in Firefox reports both. Apps that report nothing get no time.

`auto` picks the mode from how the game runs: the safe window in borderless and windowed mode, RTSS in exclusive fullscreen and for games in `rtss_for`. `window_for` keeps a game in the safe window even if it is in `rtss_for`. In exclusive fullscreen no window is visible, so RTSS is used there whatever the lists say (and has to be running).

An RTSS game in `auto` keeps its text while you use another app, as long as the game's window isn't minimized.

The second line of the tray menu says where the text goes over the last app you used and why, or why it is hidden. The log has the same line.

### What the text shows over

The window appears only over games. The app treats these as games:
- an exe from a `[game:…]` section or from the `rtss_for` / `window_for` lists;
- a window covering the whole monitor (borderless or fullscreen);
- a process RTSS attached to as a 3D application.

Browsers, messengers, media players, launchers and Anki are never treated as games, even fullscreen. If your game isn't recognized, add a `[game:name.exe]` section.

If the text appears over something that isn't a game, use the tray menu item **Don't show over `name.exe`**. It applies to the last app the program took for a game and adds it to `not_games`; click again to undo. `not_games` overrides every other setting, including `[game:…]` sections, and works in both the window and RTSS.

### Overlay position

```ini
[layout]
position = top-right    ; top-right | top-left | top-center | bottom-right | bottom-left |
                        ; bottom-center | center-left | center-right | custom
offset_x = 20           ; offset from the edge: pixels (20) or percent of the screen (5%)
offset_y = 2%
x = 0                   ; for custom only: coordinates
y = 0
align = auto            ; left | right | center (auto: toward the edge)
```

**Without a restart:**
- tray menu → **Position**: corner presets, **Next corner**, **Drag with mouse (window)**;
- hotkeys (configurable in `[hotkeys]`):

| Keys | Action |
|---|---|
| `Ctrl+Alt+Arrows` | nudge by `step` px (default 10) |
| `Ctrl+Alt+PageDown` | next corner |
| `Ctrl+Alt+H` | hide / show |
| `Ctrl+Alt+D` | drag mode for the safe window: turn on, drag, press again to save |

Hotkeys use `RegisterHotKey`, so no keyboard hooks are installed. If a combination is taken by another app, a tray message tells you.

**Per-game position**, for example if a corner is taken by a minimap:

```ini
[game:eldenring.exe]
position = bottom-left
offset_x = 20
offset_y = 5%
mode = window           ; optional: output mode for this game
```

Hotkey changes in a game with such a section are saved to that section, otherwise to `[layout]`.

### How positioning works in RTSS

The app never changes RTSS global settings, so MSI Afterburner keeps working. It places its own text with hypertext tags:
- a "sticky" layer `<P2><Ln>` (P0–P8 is a 3×3 grid);
- offsets via a layer extent `<E=…>` plus margins `<M=…>` (margins alone clip the text);
- `<P=x,y><Ln>` for custom coordinates.

RTSS concatenates every client's text into one hypertext. So the app picks a layer number above the highest one used by other clients (an OverlayEditor preset uses layers 0–43). Otherwise the text lands inside someone else's layer and disappears.

If tags misbehave in your RTSS version, set `[rtss] position_tags = no`. The text then goes where the OSD is in RTSS settings. To check the tags, run this with a game open:

```bash
NowPlayingOSD.exe --test-tags
```

This cycles through 9 variants in RTSS, 6 seconds each, twice. Verified in a game (RTSS 7.3.5 with an OverlayEditor preset, OpenGL): corners, `<P=x,y>`, colors, and offsets via `<E>` + `<M>`. Negative `<M>` margins hide the text.

## Cyrillic and other non-Latin text

**The safe window always shows real Unicode**, so that is the way to see Cyrillic titles in a game.

**RTSS shows no Cyrillic.** Its OSD is not Unicode, and in testing it never drew Cyrillic. Test setup: RTSS 7.3.5, a Windows install with the Russian cp1251 code page, an OpenGL game. Tried without success:
- cp1251, UTF-8 and cp866 bytes;
- the RTSS font (Tahoma) and an OverlayEditor preset font;
- a font with Cyrillic (Consolas) in the preset;
- both raster and vector render modes.

Latin, digits and `°` render fine. So for RTSS the app transliterates by default (`text_mode = translit`, *Kino — Gruppa krovi*). `native` sends the raw bytes in the Windows code page, in case your RTSS version can draw them. Characters missing from the code page are replaced with similar ones (æ → ae, é → e), never with `???`.

For real Cyrillic use the safe window, which is the default (`[output] mode = window`). In exclusive fullscreen, where windows aren't visible, the app switches to RTSS by itself and the text is transliterated. You can also pin a game to RTSS with `rtss_for`.

Also tried and dropped: rendering the text to a PNG and showing it with RTSS's `<LI>` / `<I>` image tags (only stray characters appeared), a font charset setting (RTSS has none), and shared-memory embedded objects (graphs only).

## Old games (DirectX 7 / 8)

RTSS doesn't hook them. Drop [dgVoodoo2](https://dege.freeweb.hu/dgVoodoo2/) (`DDraw.dll`, `D3DImm.dll`, `D3D8.dll` from `MS\x86`) into the game folder. The game then runs through DirectX 11/12, and the RTSS overlay appears. Verified: The Suffering (DirectX 8) through dgVoodoo2, in RTSS mode.

**Don't use Windows XP compatibility mode** on such a game (exe properties → Compatibility). With dgVoodoo2 it isn't needed, and it breaks the overlay: RTSS attaches to the game and counts frames but draws nothing, not even its own FPS counter.

## Online games and anti-cheat

The app itself **injects nothing and never touches game memory**. It only writes text to RTSS shared memory or shows its own window. **RTSS** is what hooks the game. Most anti-cheats (EAC, BattlEye, …) allow it, but some games block it or refuse to start.

**There are no guarantees.** The app has not been tested in online games with anti-cheat; this advice is based on how it works.

- For competitive games with strict anti-cheat (Riot Vanguard, FACEIT, ESEA, …) use **only the safe window in borderless mode**. Also add an RTSS profile for that exe with **Application detection level = None**, so RTSS itself stays out of the game.
- The safe window is not visible in exclusive fullscreen.
- With Windows 11 fullscreen optimizations, DX11/DX12 games often run in independent flip mode, and the window may still be visible. Verified: Ultimate Chicken Horse (DX11, Unity) in "Fullscreen" mode shows the window. If a game hides it, make sure "Disable fullscreen optimizations" is not ticked in the exe's Compatibility tab, switch to borderless, or move the game to RTSS with `rtss_for`.

## FAQ

- **"RTSS is not running"**: the current game goes through RTSS (exclusive fullscreen, `rtss_for` or mode `rtss`). Start RTSS and the app reconnects automatically.
- **"Unsupported RTSS version"**: the RTSS shared memory is older than v2.0. Update RivaTuner Statistics Server.
- **No text in game**: the second line of the tray menu names the reason. Hover over the tray icon to see what was read. In window mode, the game must be recognized (see "What the text shows over"), not listed in `not_games`, and not in exclusive fullscreen. In RTSS mode, check that **Show On-Screen Display** is on and that the game isn't set to detection level None. RTSS attaches a few seconds after the game starts. If even the RTSS FPS counter is missing in one game, remove Windows XP compatibility mode from its exe.
- **Text shows twice with Lossless Scaling**: with DXGI capture, Lossless Scaling captures the screen together with the safe window and draws a second, scaled copy. While its scaling window is over the game, the app puts the safe window right under it, so only the copy in the scaled frame is seen. The capture API is read from the Lossless Scaling profile for the game's exe (or the Default profile); with WGC only the game window is captured, and the safe window stays on top. In RTSS mode RTSS draws in both the game and Lossless Scaling; to keep one copy, set **Application detection level = None** for one of them in RTSS.
- **Text shows over an app that isn't a game**: tray menu → **Don't show over `name.exe`**.
- **Resource use**: in testing, under 1% of one CPU core with AIMP, Quod Libet and RTSS in a game. Private memory is about 33 MB and did not keep growing over 4 hours.
- **Pause isn't detected in Quod Libet**: install the Now Playing Export plugin.
- **Text stays after the app was killed**: a normal exit (tray menu → **Exit**) frees the RTSS slot. After a forced kill, the text disappears on the next app start or RTSS restart.
- **Conflict with MSI Afterburner?** No: slot 0 stays with Afterburner, the app takes a free one and doesn't change RTSS global settings.

## Limitations

- RTSS: single-byte Windows code page only, Cyrillic is transliterated.
- Safe window: not visible in exclusive fullscreen.
- Quod Libet without the plugin: pause is not detected, and `{time}` shows the length only.
- SMTC: `{time}` only if the app reports its position (some apps report nothing).
- SMTC shows only the current Windows session (the one in the media flyout). If the browser is hidden and the current session is the browser, the first session of another app is used.
- Anki's audio appears in the media flyout as plain `mpv.exe`, so it isn't filtered. If it plays while a game is in the foreground, the file name shows briefly.

## Manual test checklist

- [x] AIMP: track and album appear, track changes apply at once, the text stays on pause.
- [x] After Stop the title stays; after closing the player it disappears (`show_when_stopped`).
- [x] Quod Libet without the plugin (`current` file): track is visible; pause is not detected (known limitation).
- [x] Quod Libet with the plugin: pause, unpause and Stop (from playing and from paused) are recognized at once.
- [x] Two players: a playing one beats a paused one (a paused AIMP doesn't block Quod Libet).
- [x] Song time `{time}` runs every second in AIMP, Quod Libet with the plugin and YouTube in Firefox (SMTC).
- [x] RTSS in OpenGL (Dead Cells), DX11 (Chants of Sennaar), DX12 (Silent Hill f): text visible (transliterated).
- [x] Vulkan (GTA San Andreas, Vulkan build): safe window visible, RTSS attaches.
- [x] RTSS text in Vulkan (GTA San Andreas, `rtss_for`): transliterated title next to the monitoring text.
- [x] RTSS text in DX9 (The Sims: Castaway Stories, 32-bit).
- [x] Exclusive fullscreen (The Sims, DX9): the app switches from the window to RTSS by itself, title visible and transliterated.
- [x] Cyrillic in RTSS: never drawn in any encoding, font or mode; the app transliterates.
- [x] Safe window in games (Dead Cells, Chants of Sennaar, Silent Hill f): real Cyrillic, no duplicate in RTSS.
- [x] Safe window doesn't show on the desktop or in a browser.
- [x] Anki fullscreen: the title doesn't appear when card audio plays.
- [x] Tray item **Don't show over `name.exe`** (RUN GORE): the title hides, a second click removes the game from `not_games`.
- [x] DX11 game in "Fullscreen" mode (Ultimate Chicken Horse, Unity): safe window visible, real Cyrillic.
- [x] `--test-tags`: variants 2–5, 7, 8 and the `<E>` + `<M>` offset land correctly (Dead Cells, OpenGL, OverlayEditor preset).
- [x] Hotkeys in game: `Ctrl+Alt+Arrows`, `Ctrl+Alt+PageDown`, `Ctrl+Alt+H`, drag with `Ctrl+Alt+D`; the position survives a restart.
- [x] `[game:<exe>]`: Dead Cells has its own position, other games use the common one.
- [x] Different game resolution (1920×1080 on a 2560×1600 monitor): title in place.
- [x] Start with Windows: after a reboot the app starts by itself and the title shows in game.
- [x] Old game (DirectX 8) through dgVoodoo2: The Suffering, RTSS mode.
- [ ] Online game with anti-cheat, safe window in borderless: not tested.

## Building

```bash
python -m pip install -e ".[smtc,dev]"
```

```bash
python -m pytest -q
```

```bash
pyinstaller --noconfirm --clean --distpath dist --workpath build/work build/nowplaying.spec
```

GitHub Actions: tests (Windows + Linux), exe build on `windows-latest`; on a `v*` tag the exe and zip are attached to the release. The Quod Libet plugin test runs in Quod Libet's own test suite, see [plugins/quodlibet/INSTALL.md](plugins/quodlibet/INSTALL.md#tests).

## License

MIT ([LICENSE](LICENSE)). The Quod Libet plugin (`plugins/quodlibet/`) is GPL-2.0-or-later, like Quod Libet itself.
