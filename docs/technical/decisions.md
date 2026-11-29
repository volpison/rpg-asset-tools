# Decision log

What was decided, and why. Newest decisions are not sorted by date: each entry starts with its topic.
The plan for what comes next is in the [roadmap](../../ROADMAP.md).

**Loop editor: BPM finder = onset autocorrelation + beat folding.** `bpmdetect.py` reduces the song to about
11 kHz in chunks (never a whole mono copy), takes the rise of 24 log band energies every 11.6 ms (spectral flux,
slow background removed, clipped), and finds rough tempi by autocorrelation with a mild preference for tempi near 120.
Each rough tempo is refined by folding the onset strengths on a beat period (+-3 %, 241 steps) and keeping the
period with the most peaked fold: that is what makes it exact to about 0.01 BPM (a 1 % error drifts a beat in 100)
and it also gives the beat phase. Two heuristics: a slow tempo makes a sparser fold that scores higher, so when the
half-way position of the best fold is at least half as busy as its peak the double tempo is used instead
(`DOUBLE_RATIO`); and beat 1 of a bar is the strongest of the `beats_per_bar` alignments by onset plus
un-compressed low-pitch (< 200 Hz) rise. The window-to-time lag (`LAG`) was calibrated on click tracks (beat error
about 0 +- 3 ms). Tap tempo is a separate pure module: the average interval over the latest 16 taps, a pause over
2 s starts again. Left out: tempo changes (a grid per section is still to do), time signatures other than the given
beats per bar, learning-based beat trackers.

**Loop editor: pan and pitch are playback-only.** Pitch is MZ's: a playback-rate change (speed and pitch together,
50-150), done by linear-interpolation resampling in `loopplayback.render_rate` (positions are floats; the loop wrap
and the play-once end are exact; at rate 1.0 the old whole-sample path is used unchanged). Pan is the Web Audio
stereo-panner formula (`audiofx.apply_pan`), applied to the chunk before the metronome is mixed in. The cursor is
found with `advance(..., rate)`. A pitch change restarts the run (rate is per run, debounced 100 ms); pan is live.
Nothing is saved and loop tags stay in file samples. Left out: pitch without speed (time-stretching), because the game does not do it.

**Main window: no in-app preview for sounds.** The small "Play audio" window (QMediaPlayer; volume, pitch and pan
never worked for Ogg on Windows) was removed. A sound is played by **Open in external player...**, which hands the
file to the system's default player with no confirmation (`audio_preview.open_in_external_player(ask=False)`; the
module keeps only that and the file lookup). The loop editor plays music itself, through its own sound path.

**Loop editor: optional numpy + soundfile for decoding.** QtMultimedia (the old "Play audio" window used it)
often cannot decode `.ogg` on Windows, and the editor needs exact sample counts. soundfile (libsndfile) and
numpy are permissively licensed, and the app starts and works without them (`audiodecode.missing_dependencies()`,
`requirements-audio.txt`). Left out: decoding through `QAudioDecoder` (codec availability varies by machine).

**Loop editor: our own Ogg reader instead of mutagen.** mutagen is GPL; this project is MIT. `oggmeta.py` is a
small pure-Python reader. The writer for step 2 will follow the same rule and must be tested by comparing the
decoded audio before and after.

**Loop editor: playback through `QAudioSink` fed by our own PCM**, not `QMediaPlayer`. The jump from loop end
to loop start is then exact to the sample, and the later metronome can be mixed into the same buffer so it
stays in time. Left out: `QMediaPlayer` (cannot loop on a sample).

**Loop editor: engine rules come from `js/rmmz_core.js` (MZ 1.0.0).** `enginetags.py` is a faithful port of
the engine's byte scan, quirks included, because the editor must show what the game will play. Rules found:
upper-case names only; each Ogg page scanned alone and a comment block that spans pages is skipped (its size
becomes NaN); tag text runs to the next zero byte, so a following comment of 48 to 57 bytes puts a digit
into the number; LOOPSTART without LOOPLENGTH is ignored (whole file loops); LOOPLENGTH without LOOPSTART
starts at 0. **Constraints for the step-2 writer:** write both tags in upper case, keep them in the first
Ogg page of the comment block, avoid the digit quirk, and verify by running `enginetags` on the written file.
Only MZ 1.0.0 was checked; newer builds of `rmmz_core.js` should be compared.

**Loop editor: playback is push mode.** A `QIODevice` subclass pulled by the sink failed on Windows (playback
stopped at once), so `_Feeder` writes into the device from a 10 ms timer. `playback_report()` prints state,
error and byte counts for bug reports.

**Loop editor: writing tags.** `oggwrite.py` repaginates only the header pages: the comment packet gets a
page of its own, the setup header follows, the audio pages are copied byte for byte (renumbered with new CRCs
only when the header page count changes). Names are upper case, LOOPSTART and LOOPLENGTH are the last comments
(so the engine's zero-byte-terminated text never swallows a digit), and a comment packet over one page
(65,024 bytes) is refused because the engine cannot read tags from it. The new file is checked before it is used
(`verify_written`) and the original is backed up first; Undo reuses the generic history/backups mechanism with
the file path as the key. Snap is applied only to mouse drags and the cursor buttons, never to typed values.

**Loop editor: beat grid and metronome.** The grid is a fixed tempo (floats, never rounded to whole frames
per beat, so it does not drift over a long song) plus an offset. It is stored beside the project's other
tool data (`.asset_tools/loop_grids.json`, schema_version 1), not in the .ogg: RPG Maker ignores unknown
tags but other tools might not, and the grid is an editing aid, not part of the song. The metronome is mixed
into the same PCM chunk as the music using `loopplayback.positions()` (the file position of each output
sample), so it follows the loop jump exactly and needs no second timer. Left out: tempo changes, tap tempo,
automatic BPM detection.

**Loop editor: suggestions by self-comparison.** `loopfind.py` reduces the song to about 11 kHz, describes
each 2048-sample frame by 32 log-spaced band energies (song mean removed, unit length, silent frames zeroed),
builds the cosine self-similarity matrix and, for every loop length, averages the diagonal over about +-2 s.
Peaks are thinned by non-maximum suppression, one point is refined to the exact sample by waveform
cross-correlation and a seam score (waveform match just after and just before the jump) is added; candidates
with a seam score below 0.3 are dropped, and the windows at the file edges count at least half a window so
a short match at the very edge cannot win. No BPM is needed. It runs in a worker thread with a cancel flag.
Left out: tempo or key analysis, learning-based methods, crossfading the loop.
Memory: the matrix is frames x frames of float32, so it is capped at `MAX_FRAMES` (4000, 64 MB): a longer song
has `coarse_factor` neighbouring frames averaged into one (`_coarsen`, hop times k), so the matrix of a 20-minute song is
64 MB instead of about 670 MB. Whole search, measured with `tracemalloc` on a 20-minute stereo 44.1 kHz song: about
281 MB on top of the song (the mono mix-down alone is about 212 MB; a mono input peaks near 68 MB). `waveform.build_pyramid` folds the channels and builds the first level in
chunks of `CHUNK` frames (the result is identical to the all-at-once build, tested), so only the finished
~2 MB pyramid is kept. The decoded song itself (float32, about 423 MB for 20 minutes) is still whole in memory.

**Loop editor: seam view is a timeline remap, not a second widget.** In seam view the waveform's timeline is
the file up to the loop end followed by the loop's beginning (`loopmath.seam_source`, `seam_extent`,
`seam_tail`): `WaveformView.total()` returns the longer or shorter timeline, `frame_at` maps a click back to
the file sample that is heard there, and the part after the jump is painted with a sample shift (wave, grid
and ruler share one `shift` argument). The real outro is not shown at all, which is the point; the tail is
capped at 15 s so a loop ending at the end of a long song stays readable. Dragging and typed values still
work on real sample numbers. Left out: seam view during playback follow, a crossfade preview.

**Switch and variable ID reassign lives in RPG Story Adjuster (2026-11-27).**
Changing a switch or variable ID everywhere it is used is game-logic editing, not asset management, so it will
**not** be built in this app. It lives in the sibling project
[rpg-story-adjuster](https://github.com/volpison/rpg-story-adjuster), together with a readable text form of
event commands and a safe round trip back to the game's JSON.

Why: first it looked like one more tool on top of `dbscan.py`, which already
knows every place an ID can hide. Then the wider goals (readable events, editing them, converting back) showed
a different product with different risks and almost nothing in common with renames or audio. It needs its own
table of event commands, which also serves the printer and the parser.

What stays here: the Health check's *Database* tab keeps finding unused, write-only and read-only switches and
variables (`dbscan.py`). The two projects each keep their own knowledge of the commands for now; a shared library
is worth extracting only if a third project needs it.

Rules the new project follows (they came out of this analysis): dry-run by default; one walker for scanning and
rewriting; never rewrite computed references (`$gameSwitches.value(x)`); refuse a range that contains the ID and a
new ID that is already used; backup, signature check, rollback and Undo; then **rescan to prove** the old ID has no
hits left. Not covered: save files made before the change, plugin code, plugin parameters not declared as a switch
or variable.

**Reform to the house guidelines (2026-11-28).** The manual became `docs/user-guide/` pages (one task each) and the
developer guide became `docs/technical/` pages (architecture, tests, decisions). The roadmap moved to the root
and gained "what it is not". The docs check is the template's Node script, copied as it is: a second language
for one small script is cheaper than a Python port that could drift from the template. Left out: renaming the
`rpg_asset_tools/` folder or splitting it into packages (a pure move for its own pull request if ever wanted).

**Versioned data files (2026-11-28).** One module, `datafile.py`, reads and writes every small document in
`.asset_tools/` with the same envelope (`file_type`, `schema_version`, `min_reader_version`, data under one key),
migrations n to n+1, kept unknown fields, a copy of the old file before the first upgraded save, and a refusal to
overwrite a file that is damaged, foreign or newer. `gridstore.py` had this scheme already and stays as it is.
Version 0 is the legacy shape (`"format": n`); the upgrade does not change the data. Behaviour change worth
knowing: a damaged notes, colours or keep-flags file used to be replaced by an empty one on the next save; now it is
left alone and reported. `rules.json` is edited by hand, so it is only read (never rewritten) and old files
without markers stay valid. `history.jsonl` is versioned per line because it is append-only. The cache is not a
promise and keeps its own version numbers. The backup folder is `format_backups/`, not inside `backups/`, because
`backups/` is pruned to the newest 20. Left out: a migration framework with rollback (a backup copy is enough
at this size), versioning the `backups/<id>/` folders (they hold the game's own files), a repair tool for damaged
files (the message says what to do).

**CI and releases (2026-11-28).** CI runs the unit tests on Windows twice, without and with numpy and soundfile, so the
promise "the app works without the optional audio libraries" is tested and not only written. PySide6 is not
installed in CI and the smoke test stays a manual step before a release: it needs a display and a Windows Vorbis
encoder behaves differently on a runner. The program had no version number in code; `rpg_asset_tools/version.py`
now holds it (1.0.0, the last release in the changelog) and `scripts/version.mjs` keeps it equal to the tag. The
release workflow makes a draft with no attached files, because the tool is run from source. Left out: building a
Windows executable (a separate decision when someone wants it), Linux and macOS test jobs (only Windows is
supported and tested).
