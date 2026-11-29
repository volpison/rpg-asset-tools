# Tests

How the project is tested.

## Running the tests

```bash
python -m unittest discover -s tests
```

Or a single file: `python tests/test_core.py`. Set `RPGAT_NO_WATCHDOG=1` if you run anything that creates
the main window, so the hang watchdog does not arm.

`tests/test_gui_stub.py` drives the window code against a **fake Qt** (`tests/qt_stub.py`). That checks the
app's own logic (what is called, in which order), but it cannot tell whether a real Qt call is valid. That is
what the smoke test is for.

## Real-window smoke test

```bash
python rpg_asset_tools/smoke_test_qt.py                      # builds a small fake project in a temp folder
python rpg_asset_tools/smoke_test_qt.py --assets 6000        # more pictures: stress test for the table
python rpg_asset_tools/smoke_test_qt.py --project "D:\Games\MyGame"   # READ-ONLY timings on a real project
python rpg_asset_tools/smoke_test_qt.py --show               # show the windows instead of hiding them
```

It runs the real window with `QT_QPA_PLATFORM=offscreen`, answers message boxes automatically, and goes
through: open, rescan, table filter and sort, every Health tab, column fitting, moving stray files and
undo, and the process pool. It prints PASS/FAIL with timings. With `--project` it never moves or renames
anything; it only writes the usual `.asset_tools/cache`. Run it twice: the second run shows the warm
timings, because the first one pays for the operating system reading every file.
The smoke test turns on `faulthandler`, so a crash inside Qt, numpy or a native library prints the Python line instead of
vanishing. Lesson: one `soundfile.write()` of a 30 s Ogg overflowed the stack inside the Windows Vorbis encoder (the
test's own song maker, not the app), so test songs longer than about 15 s are written in 1 s pieces.

## Performance lessons (things that cost real time before)

* **The loop editor's wave is a cached image.** `WaveformView.paintEvent` paints everything that does not move
  (wave, grid, ruler, loop bar, seam marks) into a `QPixmap` (device-pixel-ratio aware) and only draws the hover
  line, the play cursor and the seam view's cursor twin on top of it; `set_cursor` repaints just the two columns
  the cursor touches. The picture is rebuilt when `_cache_key()` changes (size, pixel ratio, data identity, view,
  loop, grid, editable, seam, message, palette, font). A property that affects the picture but is missing from
  that key would show a stale wave, so the smoke step "loop editor cached wave painting" compares the cached
  picture with a freshly painted one after every kind of change; add a line there when adding a property.
* **Never use `QHeaderView.ResizeToContents` on the asset table.** Qt re-measures the whole column after
  every `setItem`; refilling a populated 5,000-row table froze the window for minutes. Use Interactive
  modes, `setRowCount(0)` then the new count, and one `resizeColumnToContents` after the fill.
* **Opening a file is slow on Windows** (about 5 to 10 ms with antivirus). Thousands of small reads dominate
  everything else. Remedies in the code: `threaded_map` for I/O, `FileFacts` (hashes and PNG sizes keyed by
  size and mtime), one shared cache file for small data files, plugin sources read once and memoised,
  `os.walk` instead of `pathlib` for listing assets.
* **Cold versus warm.** The first run after hours is two to four times slower than the next one, because
  of the OS file cache. Compare only warm runs.
* **Measure before optimising.** Several guesses about the slow part were wrong; the hang log and the
  smoke-test timings are what found the real causes.

## What CI checks

`.github/workflows/ci.yml` runs on every pull request and every push to `main`:

* **docs:** the Node tests of the scripts, `node scripts/check-docs.mjs` (links, heading links, index) and `node scripts/version.mjs check` (every version file says the same).
* **test (Windows, without audio libraries):** `python -m unittest discover -s tests` with only the standard library, which proves the app's logic does not need numpy or soundfile. Tests that need them are skipped.
* **test (Windows, with audio libraries):** the same, after `pip install numpy soundfile`, so the loop editor's tests run.

CI does not install PySide6 and does not run the smoke test. Run `python rpg_asset_tools/smoke_test_qt.py` by hand when a change touches the window, and say in the pull request whether you did.
