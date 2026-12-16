# Now Playing Export: Quod Libet plugin

## English

The plugin keeps a file up to date with what Quod Libet is playing and its
playback state (playing / paused / stopped). The file is JSON or text from a
pattern. Now Playing OSD reads this file, and it also works with OBS, overlays
and scripts.

### Installation

1. Close Quod Libet.
2. Copy `now_playing_export.py` into the user plugin folder:
   `%APPDATA%\Quod Libet\plugins\`
   (usually `C:\Users\<name>\AppData\Roaming\Quod Libet\plugins\`).
   Create the `plugins` folder if it doesn't exist. On Linux the folder is
   `~/.config/quodlibet/plugins/` (or `~/.quodlibet/plugins/`).
3. Start Quod Libet, open **File → Plugins**, find **Now Playing Export** and
   tick its checkbox.
4. If you want, click **Preferences** to change the output path, the format
   (JSON / text pattern) or the pattern.

Default output: `%APPDATA%\Quod Libet\now_playing.json`.

Example content:

```json
{
  "state": "playing",
  "title": "Song Title",
  "album": "Album",
  "artist": "Artist",
  "position": 61.5,
  "duration": 209.76,
  "timestamp": 1793283645.097,
  "enabled": true
}
```

`position` is in seconds at `timestamp` (Unix time). While `state` is
`playing`, you can work out the current position as
`position + (now - timestamp)`.

`enabled` becomes `false` only in the last write, when the plugin is being
disabled. This tells "plugin off" apart from "playback stopped".

### Tests

`test_now_playing_export.py` runs inside Quod Libet's own test suite (it uses
`tests.plugin.PluginTestCase`), so it is not part of this project's `pytest`
run or CI. In a Quod Libet source checkout, copy the plugin to
`quodlibet/ext/events/` and the test to `tests/plugin/`, then run
`pytest tests/plugin/test_now_playing_export.py`.

---

## Русский

Плагин записывает в файл, что сейчас играет в Quod Libet и в каком состоянии
плеер (играет / пауза / стоп). Формат файла: JSON или текст по шаблону.
Этот файл читает Now Playing OSD. Подойдёт и для OBS, оверлеев и скриптов.

### Установка

1. Закройте Quod Libet.
2. Скопируйте `now_playing_export.py` в папку плагинов пользователя:
   `%APPDATA%\Quod Libet\plugins\`
   (обычно `C:\Users\<имя>\AppData\Roaming\Quod Libet\plugins\`).
   Если папки `plugins` нет, создайте её. В Linux это папка
   `~/.config/quodlibet/plugins/` (или `~/.quodlibet/plugins/`).
3. Запустите Quod Libet, откройте **Файл → Плагины** (File → Plugins),
   найдите **Now Playing Export** и поставьте галочку.
4. Если нужно, нажмите **Настройки** (Preferences), чтобы изменить путь к
   файлу, формат (JSON / текстовый шаблон) или шаблон.

Файл по умолчанию: `%APPDATA%\Quod Libet\now_playing.json`. Формат файла
показан в английском разделе выше.

`position` — позиция в секундах на момент `timestamp` (Unix-время). Пока
`state` равен `playing`, текущую позицию можно досчитать самому:
`position + (now - timestamp)`.

`enabled` становится `false` только в последней записи, когда плагин
выключают. Так можно отличить выключенный плагин от остановленного плеера.

### Тесты

`test_now_playing_export.py` работает внутри тестов самого Quod Libet (он
использует `tests.plugin.PluginTestCase`), поэтому в `pytest` и CI этого
проекта не входит. В исходниках Quod Libet скопируйте плагин в
`quodlibet/ext/events/`, а тест в `tests/plugin/` и запустите
`pytest tests/plugin/test_now_playing_export.py`.
