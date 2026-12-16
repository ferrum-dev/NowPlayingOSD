# Contributing

Thanks for your interest in Now Playing OSD! Issues and pull requests are welcome, in English or Russian.

## Ground rules

- **Nothing goes into the game.** No DLL injection, no input hooks, no reading game memory. The app only writes to RTSS shared memory or shows its own window.
- **Leave other apps' settings alone.** The app never changes RTSS global settings or profiles, so MSI Afterburner and OverlayEditor keep working.
- Windows 10 / 11 x64 is the target. Tests also run on Linux in CI, so keep WinAPI calls behind `win32.IS_WINDOWS` and pure logic testable without Windows.

## Setup

```bash
python -m pip install -e ".[smtc,dev]"
```

Run from source without a console: `pythonw start.pyw`. Add `--debug` for a verbose log.

## Before a pull request

```bash
python -m pytest -q
```

```bash
python -m flake8 --max-line-length 100 src tests start.pyw plugins
```

- Add a test for a bug fix or new logic (see `tests/`; fake shared memory lives in `tests/test_rtss_mem.py`).
- If behavior or a setting changes, update both `README.md` and `README.ru.md`, and `config.example.ini` together with `DEFAULT_INI` in `config.py` (a test checks they match).
- Add a line to `CHANGELOG.md` under `[Unreleased]`.
- Say how you tested by hand: game, graphics API, display mode, player, output mode.

## Quod Libet plugin

`plugins/quodlibet/now_playing_export.py` is GPL-2.0-or-later, like Quod Libet; the rest of the project is MIT. Its test runs inside Quod Libet's test suite, see [plugins/quodlibet/INSTALL.md](plugins/quodlibet/INSTALL.md#tests).

## Reporting bugs

Use the bug report form. The log (`nowplaying_osd.log`, next to `config.ini`; tray menu → **Open log**) usually shows what went wrong.
