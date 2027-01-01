# Changelog

## [Unreleased]

## [0.1.10] — 2027-01-02

### Fixed
- The tray line about where the text goes named the previous game when the current app wasn't recognized as a game.
- After leaving a game, that line could give a wrong reason: it mixed the game with the RTSS status of the desktop.
- `mode = auto`: "RTSS is not running" popped up again on every return to an RTSS game. Now it shows once, until RTSS works again.
- `mode = auto`: the text in an RTSS game disappeared when another app was clicked, even with the game still on screen.

## [0.1.9] — 2027-01-01

### Added
- The tray menu and the log say where the text goes over the game and why, or why it is hidden: paused, not a game, `not_games`, RTSS not attached, and so on.

### Changed
- `mode = auto` now picks the mode from how the game runs: the safe window in borderless and windowed mode, RTSS in exclusive fullscreen and for games in `rtss_for`. Before, it sent every game missing from `window_for` to RTSS, and in some games the text didn't show. To keep a game in RTSS, add it to `rtss_for`.

## [0.1.8] — 2026-12-23

### Fixed
- Quod Libet plugin: skipping to the next or previous song wrote "stopped" for a moment before the new song, so the overlay could flicker between tracks. Quod Libet marks a skipped song as "ended, stopped", and the plugin took that for the Stop button. A real stop is still recognized (Stop button, end of the playlist, quitting Quod Libet).

## [0.1.7] — 2026-12-17

### Fixed
- Quod Libet: the 0.1.6 fix didn't cover the app being started after the plugin was turned off: the song from the `current` file still showed as playing. Now, until the next song starts, it counts as paused (with `show_when_paused = no` it's hidden).

## [0.1.6] — 2026-12-17

### Fixed
- Quod Libet: with `show_when_paused = no`, a paused song came back on screen when the Now Playing Export plugin was turned off (or Quod Libet turned it off itself). The app then reads the `current` file, which knows nothing about pause. Now a paused or stopped song stays as it was until the next song starts.

## [0.1.5] — 2026-12-17

### Fixed
- RTSS: Cyrillic titles were cut off at the end once the overlay had an offset from the edge (after moving it with Ctrl+Alt+arrow keys, for example). The text area was measured before transliteration, which makes one letter up to four (щ → shch).
- config.ini written as `key: value` (configparser allows it) broke on the first save from the tray or a hotkey: a second `key = ...` line was added, and the file no longer loaded. Such lines are now updated in place.
- After closing and reopening AIMP or Quod Libet, the song from its last session no longer comes back as "now playing". Likewise, a song stopped in AIMP no longer reappears when a browser video (or another SMTC player) ends.
- `[quodlibet] json_path` expands `~` as well as `%APPDATA%`-style variables, so a `~` path written the same way in the Quod Libet plugin settings points to the same file.

## [0.1.4] — 2026-12-17

### Fixed
- Quod Libet plugin: on Windows a pause or track change could be lost when Now Playing OSD was reading the file at that very moment (a file being read can't be replaced). The plugin now retries for a moment.
- Quod Libet plugin: a path starting with `~` is expanded to the home folder, and changing the format or pattern in the plugin settings rewrites the file right away.
- Quod Libet plugin: a stop check queued just before the plugin was turned off no longer writes the file again afterwards.

## [0.1.3] — 2026-12-17

### Fixed
- Tray menu: **Position** and turning drag mode off apply to the game you came from: its `[game:...]` section and its monitor. Before, the open menu counted as "no game", so they changed the global `[layout]`, and a position dragged on a second monitor was saved against the first one.
- config.ini: a broken `format_playing` / `format_paused` (like `{title[x]}` or `{title`) is reported as a config error. Before, some of them stopped the overlay and filled the log with an error every second.
- Saving a position into a game section written as `[game: Game.exe]` (with a space) no longer adds a second `[game:Game.exe]` section, which overrode the first one and dropped its `mode`.
- If config.ini can't be written (read-only, locked), tray actions (output mode, position, hiding options) say so in a notification. Before, they silently did nothing, with the error only in the log.
- If the safe window can't be created, the tray says so and suggests RTSS mode. Before, no text appeared, with no message.
- RTSS, `position = custom`: the text gets its own layer (`<P=x,y><Ln>`), as the other positions do, so it doesn't pick up the size and background of another app's layer.
- config.ini: a player listed twice in `players` is used once, and a negative `[rtss] size` counts as empty.

## [0.1.2] — 2026-12-16

The app itself is unchanged; this release fixes the zip contents and the documentation.

### Changed
- The release zip includes `CHANGELOG.md`, the screenshot and the dev blog (`docs/devblog/`), so the pictures and links in the READMEs work after unzipping.

### Documentation
- FAQ: what "Unsupported RTSS version" means.
- Install commands quote `".[smtc]"`, so they also work in shells that expand brackets.
- READMEs: a `pip install .` adds the `nowplaying-osd` command.

## [0.1.1] — 2026-12-16

### Fixed
- An old RTSS (shared memory older than v2.0) is reported as "Unsupported RTSS version", not as "RTSS is not running".
- config.ini: `inf`, `nan` and huge numbers (`1e999`) are reported as config errors. Before, they crashed the app at start, stopped player polling or failed on every tick.
- `[hotkeys]`: an unknown action name (a typo like `move_upp`) is reported in the tray instead of registering a hotkey that does nothing.
- The hotkey thread always stops on a config reload, also when every hotkey is empty.
- Installed with `pip install .` (without `-e`): `config.ini` and the log go to `%APPDATA%\NowPlayingOSD` instead of the current folder, and **Start with Windows** runs `pythonw -m nowplaying_osd` instead of a missing `start.pyw`.

### Documentation
- How to run the Quod Libet plugin test (it needs Quod Libet's test suite).
- `CONTRIBUTING.md`, issue forms (bug report, feature request) and a pull request template.
- LICENSE is plain MIT text, so GitHub detects it; the GPL note for the plugin is in the READMEs.

## [0.1.0] — 2026-12-16

First version of the project (from the `now_playing_osd.py` draft).

### Added
- `nowplaying_osd` package: sources AIMP (Remote API), Quod Libet (plugin / `current` file), Windows SMTC.
- RTSS output: structures checked against the SDK, `dwBusy` locking (v2.14+), full slot release on exit.
- RTSS: own layer number above other clients' (compatible with OverlayEditor presets), offsets via `<E>` + `<M>`.
- `text_mode = translit | native`, translit by default: in testing, RTSS 7.3.5 drew no Cyrillic in any encoding, font or mode (cp1251/UTF-8/cp866, Tahoma/Consolas, raster/vector).
- Safe window: click-through, always on top, no focus stealing, per-monitor DPI v2, mouse dragging.
- Safe window with real Cyrillic is the default mode; it shows only over games (fullscreen, 3D app according to RTSS, known exes). `rtss_for` lists games that need RTSS; `[game:<exe>]` sections set position and mode.
- In exclusive fullscreen (SHQueryUserNotificationState) the app switches from the window to RTSS by itself.
- Quod Libet: the plugin recognizes Stop (via `notify::seekable`, also from paused) and writes `"enabled": false` when disabled; the app tells a disabled plugin from a stopped player.
- `hide_paused_browser` (on by default): a paused browser isn't shown, a paused AIMP or Quod Libet is.
- `hide_browser` and the **Hide browser** tray item: the browser is never shown, other media flyout players still work.
- **Hide when not playing** tray item: sets `show_when_paused` and `show_when_stopped` to `no` together, so the text shows only while a song plays.
- `show_when_stopped` (on by default): after Stop the AIMP / Quod Libet title stays while the player is open.
- Anki in fullscreen isn't treated as a game: card audio (its bundled mpv appears in the Windows media flyout) no longer shows over it.
- `not_games` and the **Don't show over `name.exe`** tray item: apps the text never shows over, in any output mode.
- `{time}`, `{position}`, `{length}` in format strings: song position and length, updated every second (AIMP, Quod Libet with the plugin, SMTC apps that report it).
- Lossless Scaling: while it scales with DXGI capture, the safe window goes right under its window, so the text no longer shows twice. (Excluding the window from capture was tried and dropped: Lossless Scaling then showed blocky artifacts.) With WGC capture the window is brought back over the scaler's window if Lossless Scaling starts after the text is shown; if the scaler window closes on a track change, the text no longer vanishes.
- The tray tooltip follows the running time and format changes in config.ini.
- AIMP: the position is asked for once a second (and on a new track or state), not on every poll, and not at all while AIMP doesn't answer.
- A playing player beats a paused one; the window doesn't go off screen; crashes are written to the log (native crashes to `nowplaying_osd.log.crash`, so the main log still rotates on Windows).
- Position: 8 presets + custom, offsets in px and %, hotkeys, saved to config.ini.
- Drag mode ends by itself (without saving) when the output switches to RTSS, so the framed window never stays over the game catching clicks; the hotkey turns it off in any mode.
- Tray (pystray), rotating log, autostart, clear error messages.
- `--test-tags`: checks RTSS tags in a game.
- Quod Libet plugin "Now Playing Export" (GPL-2.0-or-later).
- pytest tests, PyInstaller build, GitHub Actions.
- English interface and documentation; the Russian guide is in `README.ru.md`.

### Fixed compared to the draft
- Writing to RTSS without checking `dwBusy` could overlap with rendering.
- Only part of the OSD entry was released on exit.
- `tasklist` replaced with `CreateToolhelp32Snapshot` (faster, no child processes).

[Unreleased]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.10...HEAD
[0.1.10]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.9...v0.1.10
[0.1.9]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.8...v0.1.9
[0.1.8]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.7...v0.1.8
[0.1.7]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.6...v0.1.7
[0.1.6]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.5...v0.1.6
[0.1.5]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.4...v0.1.5
[0.1.4]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/ferrum-dev/NowPlayingOSD/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/ferrum-dev/NowPlayingOSD/releases/tag/v0.1.0
