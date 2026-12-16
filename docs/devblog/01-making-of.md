# Dev blog #1: putting the song title over the game

*December 2026 · [Русская версия](01-making-of.ru.md)*

I listen to music while I play, and I kept alt-tabbing out of games just to see what was playing. Now Playing OSD fixes that: it reads the current track from AIMP, Quod Libet or anything in the Windows media flyout, and puts the title in a corner of the game. It sounds like a weekend script, and the first version was one: a single `now_playing_osd.py` that polled AIMP and wrote a string to RivaTuner Statistics Server. This post is about everything that turned out to be harder than that.

![Song title, album and time in the top-right corner of a game](../../assets/screenshot.png)

## Rule zero: don't touch the game

Before any code, I set one rule: **the app injects nothing into the game and never reads its memory.** No DLL injection, no input hooks. That rules out the usual overlay tricks, and leaves two honest ways to get text on screen:

1. **RTSS.** It already hooks games for its FPS counter, and it has a documented shared memory interface (`RTSSSharedMemoryV2`) where other programs can leave text. MSI Afterburner works this way.
2. **A separate window**, transparent, always on top, click-through. Windows draws it over the game like any other window.

The app uses both, and most of the work went into knowing which one to use and when.

## RTSS: shared memory, shared with everyone

The RTSS shared memory has an array of OSD slots. Slot 0 belongs to Afterburner, so the app takes a free one, writes its owner name and text, and bumps a frame counter. The structures are checked against the RTSS SDK headers, field by field. The draft got two things wrong that the SDK sample gets right:

- **The busy flag.** RTSS 2.14+ has a `dwBusy` bit that means "someone is writing". The draft ignored it and could write while RTSS was rendering. Python has no atomic bit-test-and-set, so the app checks the bit, sets it, writes, and always clears it; if the bit is already set, it retries a few milliseconds later.
- **Releasing the slot.** The draft cleared only the text on exit, and the slot stayed claimed. Now the whole entry is zeroed, as `ReleaseOSD` does in the sample.

Then the position. Changing the global OSD position in RTSS would move Afterburner's overlay too, and I didn't want the app to touch anyone else's settings. RTSS supports hypertext tags inside the string itself, so the app positions only its own text: `<P2>` is the top-right cell of a 3×3 grid, `<L5>` is a layer. Offsets from the edge took a while. Margins `<M=…>` alone clip the text, because the layer doesn't grow to fit them; a layer extent `<E=-w,-h>` with room for the margin fixes it.

The layer number had its own trap. RTSS glues the text of *all* clients into one hypertext. An OverlayEditor preset uses layers 0 to 43, and if our text says `<L0>`, it lands inside someone else's layer, takes its size and background, and disappears. So before every write the app scans the other clients' text for `<Ln>` tags and takes the next free number.

To check tags in a real game, there's `NowPlayingOSD.exe --test-tags`: it cycles nine tag variants, six seconds each.

## RTSS draws no Cyrillic

Half my library has Cyrillic titles, so this one hurt. The RTSS OSD isn't Unicode; it takes bytes in the Windows code page. I tried cp1251, UTF-8 and cp866 bytes, the default font and an OverlayEditor font, a font that definitely has Cyrillic, raster and vector rendering. RTSS 7.3.5 drew Latin letters, digits and `°`, and nothing else. I also tried rendering the title to a PNG and showing it with the RTSS image tags: only stray characters.

So for RTSS the app transliterates: *Кино — Группа крови* becomes *Kino - Gruppa krovi*. Characters missing from the code page are replaced with close ones (æ → ae, é → e) instead of `???`. And that made the second output mode the default.

## The safe window

The safe window is a layered popup with `WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST`: clicks go through it, it never takes focus, and it's not in the taskbar or Alt+Tab. The text is drawn with Pillow (outline, shadow, translucent background) and handed to `UpdateLayeredWindow` as a premultiplied BGRA bitmap. Real Unicode, any font, per-monitor DPI.

Its weakness is exclusive fullscreen, where no ordinary window is visible. The app asks Windows directly: `SHQueryUserNotificationState` reports when an exclusive Direct3D app is running, and then the app switches to RTSS on its own. Many DX11/DX12 games on Windows 11 run in independent flip mode even in "Fullscreen", and there the window is still visible.

The other question is *where* to show it. Nobody wants a song title over the desktop or a browser. The app treats something as a game if its window covers the whole monitor, if RTSS found a 3D API in the process, or if you listed its exe. Browsers, messengers, launchers and media players never count. Anki earned its own line in that list: in fullscreen it looked like a game, and its card audio showed up in the media flyout.

## Lossless Scaling and the double title

Lossless Scaling puts its own fullscreen window over the game and draws a scaled copy of the screen in it. With DXGI capture, that copy includes our window, so the title appeared twice: once scaled, once on top. Excluding the window from capture fixed the duplicate but made Lossless Scaling draw blocky artifacts. What worked: while the scaler window is up, the safe window goes right *under* it, so only the scaled copy is seen. With WGC capture only the game window is captured, so the app reads the capture API from the Lossless Scaling profile for the game and stays on top in that case.

## Players

- **AIMP** has a Remote API: a window class to send messages to and a shared memory block with the track info as UTF-16 strings. Asking for the position on every poll was wasteful, so it's asked once a second and runs on locally in between. If AIMP hangs, the app stops asking rather than block again.
- **Quod Libet** writes a `current` file with the playing song, but it knows nothing about pause, and `quodlibet --status` returns nothing on Windows. So I wrote a small Quod Libet plugin, *Now Playing Export*, that writes state, position and a timestamp to JSON. Stop was the tricky part: Quod Libet has no "stopped" signal, Stop is "pause and seek to 0", so the plugin watches the player's `seekable` property, which flips when the pipeline is torn down. The plugin is GPL like Quod Libet; the rest of the project is MIT.
- **SMTC** covers everything else in the Windows media flyout: Spotify, browsers, other players. A browser paused on a forgotten video shouldn't hang over the game, so paused browsers are hidden by default, and there's a tray switch to hide browsers entirely.

When several players report something, a playing one beats a paused one, so a paused AIMP doesn't hide what Quod Libet is playing.

## Small things that make it usable

- Everything lives in a commented `config.ini` next to the exe, reloaded on save. Tray actions and hotkeys edit the file in place and keep your comments.
- Eight position presets plus custom coordinates, offsets in pixels or percent, per-game sections for a game whose minimap sits in the same corner.
- Hotkeys via `RegisterHotKey`, so no keyboard hooks. In window mode you can drag the text with the mouse.
- `{time}` shows `1:23 / 3:45` and runs every second, from AIMP, the Quod Libet plugin, or SMTC apps that report it.
- In testing it used under 1% of one CPU core, and memory stayed flat over four hours.

## What's not done

The app has **not** been tested in online games with anti-cheat. It injects nothing, but RTSS does, so for competitive games the advice is the safe window in borderless mode with RTSS detection off for that game. No guarantees.

The full list of what was checked by hand, game by game, is in the [README](../../README.md#manual-test-checklist).
