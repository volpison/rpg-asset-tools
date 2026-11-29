# Architecture

How the code is organised.

```
rpg_asset_tools/   the app (flat modules; run with: python main.py)
tests/             unit tests (no Qt needed)
docs/              user guide and technical pages
```

The logic lives in pure-Python modules that never import Qt. The GUI modules (`gui.py`, `health_gui.py`,
`progress_gui.py`, `usage_gui.py`, `fit_table.py`, `image_preview.py`, `audio_preview.py`) are thin and
call into them. Keep it that way: it is what makes most of the app testable without a display.

## Code map

| Module | Role |
|---|---|
| `asset_paths.py` | category table, `_unused` folder names, listing assets on disk |
| `refs.py` | the one reference walker (data, events, notes) |
| `scanner.py` | project scan |
| `index.py` | asset statuses, `RefLocations` |
| `dbscan.py` | unused database entries |
| `usage.py`, `usage_gui.py` | "where is this used" paths |
| `mapscan.py` | reachable / unused maps, stray files in `data/` |
| `pluginscan.py` | plugin files against `plugins.js` |
| `plugin_refs.py` | plugin headers, parameters, commands; plugin source text (read once, memoised) |
| `rename_engine.py` | plan / apply / undo, backups |
| `history.py` | append-only operation log (`.asset_tools/history.jsonl`) that Undo reads |
| `system_defaults.py` | default `img/system` files the engine loads by fixed name (never renamed or reported) |
| `progress.py`, `progress_gui.py` | progress reporting through the `log` callable; the progress window |
| `jsonio.py` | format-preserving JSON writes |
| `annotations.py` | notes, colours, keep flags |
| `batch_tools.py` | bulk-rename helpers |
| `duplicates.py`, `lint.py`, `deploy.py` | Duplicates, Naming and Deploy size checks |
| `health.py` | `SECTIONS`, `run_section`, `HealthReport`: runs one Health tab at a time |
| `health_gui.py`, `gui.py` | windows |
| `oggmeta.py` | reads an Ogg Vorbis header: sample rate, channels, comment tags, `loop_tags()` (pure Python, read-only) |
| `enginetags.py` | what RPG Maker MZ's own reader finds in an .ogg (port of `_readLoopComments` / `_readMetaData` / `_onDecode`), read-only |
| `oggwrite.py` | rewrites only the comment header of an .ogg (CRC, page layout), then `verify_written` (same audio/headers, engine reader finds the tags) |
| `loopwrite.py` | saves tags safely: backup, temp file, check, replace, history op `loop_tags` (Undo goes through `rename_engine.undo_last`) |
| `loopedit.py` | typed position parsing (samples / seconds / m:ss), snap to rising zero crossing |
| `beatgrid.py` | `Grid` (BPM, offset, beats per bar): beat/bar frames, nearest beat, bars <-> frames, BPM from a loop (pure) |
| `gridstore.py` | per-song grids in `.asset_tools/loop_grids.json` (versioned, keeps unknown fields, refuses newer/damaged files) |
| `metronome.py` | click sound added into the playback buffer by file position (numpy) |
| `loopmath.py` | which loop is shown/played for the tags found, time formatting, ruler steps |
| `waveform.py` | min/max pyramid for drawing any zoom level quickly (numpy) |
| `loopplayback.py` | which samples come next (also at a changed rate), the exact loop jump, cursor position (numpy) |
| `audiofx.py` | MZ-style pitch (rate from 50-150) and the stereo pan formula (numpy) |
| `audiodecode.py` | the one place that decodes audio (optional numpy + soundfile; clear message when missing) |
| `loopfind.py` | loop-point suggestions by self-comparison of the song (numpy, no Qt) |
| `loop_suggest_gui.py` | the "Suggest loops" window: background search, candidate table |
| `bpmdetect.py` | tempo and first-beat detection from the audio (numpy, no Qt) |
| `taptempo.py` | tap tempo from tap times (pure) |
| `bpm_finder_gui.py` | the "BPM finder" window: detect (background thread) + tap, candidate table |
| `loop_editor_gui.py` | the loop editor window: `WaveformView`, `LoopEditorDialog`, `open_loop_editor()` |
| `fit_table.py` | `FitTable`: fitted, resizable, reorderable columns with an empty-state overlay |
| `filecache.py`, `filefacts.py`, `parallel.py` | per-file caches, cached file hashes / PNG sizes, process pool and `threaded_map` |
| `watchdog.py` | hang log |
| `check_env.py`, `check_dependencies.bat` | environment check |
| `smoke_test_qt.py`, `smoke_fixture.py`, `run_smoke_test.bat` | real-window self-test |

## Caches

`FileCache` keeps one JSON file per analysed data file in `<project>/.asset_tools/cache/`; files under
30 KB share `small__<section>.json` (call `flush()` after a scan). A fingerprint of `plugins.js`, the plugin
headers and `plugin_params.json`, plus each file's size and mtime, decides whether an entry is still valid.
Bump `CACHE_VERSION` in `filecache.py` whenever the shape of a cached result changes. Deleting the folder is
always safe.

## Hang watchdog

`watchdog.py` uses `faulthandler.dump_traceback_later`, re-armed every second by a `QTimer` in the main
window. If the UI thread stops for about 8 seconds, every thread's stack goes to
`~/.rpg_asset_tools/hang.log`. Set `RPGAT_NO_WATCHDOG=1` to disable it (the tests do).

## Rules for new code

* Anything the tool saves in `.asset_tools/` is a versioned document: use `datafile.py` (see
  [File format](file-format.md)), add a migration and a test for every change, and a row to the version history.

* New project-wide checks go through `health.SECTIONS` / `run_section`, so they run on demand and show up
  as a lazy tab.
* Anything that changes the project goes through `rename_engine` (backup, files first then JSON, rollback,
  Undo). Do not write project files from GUI code.
* Pure logic gets a unit test in `tests/`; anything that touches real Qt behaviour gets a step in
  `smoke_test_qt.py`.
* Test audio lives in `tests/data/` (see its README for how the files were made).
