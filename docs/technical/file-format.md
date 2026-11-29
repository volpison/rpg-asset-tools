# File format

The tool keeps its own data in `<project>/.asset_tools/`, never in the game's own files. That data is a promise to
users: a file saved today must open next year, and a file written by a newer version must never be damaged by an
older one. The rules are in [the conventions](../../CONVENTIONS.md#3-data-and-compatibility); this page records
the facts. The code is `rpg_asset_tools/datafile.py`; `gridstore.py` follows the same scheme.

## The versioned files

Each of these has the same shape: a few marker fields, then the data under one key named after the file.

```json
{
  "file_type": "rpg_asset_tools.comments",
  "schema_version": 1,
  "min_reader_version": 1,
  "comments": { "picture:Hero": { "text": "Needs a smaller version", "updated": "2026-11-28T12:00:00+00:00" } }
}
```

| File | `file_type` | Data key | What it holds |
|---|---|---|---|
| `comments.json` | `rpg_asset_tools.comments` | `comments` | Notes: `"category:name"` to `{text, updated}` |
| `marks.json` | `rpg_asset_tools.marks` | `marks` | Colours: `"category:name"` to `{color, updated}` |
| `ignore.json` | `rpg_asset_tools.ignore` | `ignore` | Keep flags: a sorted list of keys (`"category:name"`, or `"db:item:5"` for database entries) |
| `plugin_params.json` | `rpg_asset_tools.plugin_params` | `params` | Plugin parameters the user mapped to an asset folder or database type: `"Plugin:param"` to a category |
| `loop_grids.json` | `rpg_asset_tools.loop_grids` | `grids` | BPM grid per song (see below) |
| `rules.json` | `rpg_asset_tools.rules` | (flat) | Naming rules, edited by hand; the tool writes it once and only reads it afterwards |

`loop_grids.json` has the key `"audio/bgm/Theme.ogg"` mapped to `{bpm, offset, beats_per_bar}`; renaming the song
forgets its grid.

## Files that are not documents

| File or folder | How it is versioned |
|---|---|
| `history.jsonl` | One JSON object per line. Each line has its own `schema_version` (new lines: 1). A line without one is version 0 and has the same fields. A line from a newer version is kept, and Undo refuses it. A line that cannot be parsed is skipped. |
| `backups/<id>/data/...` | Copies of the game's own data files, one folder per operation. The matching `history.jsonl` line says which operation it belongs to; there is nothing in the folder to version. Only the newest 20 are kept. |
| `format_backups/` | Copies of this tool's own files as they were before their first save after an upgrade, named `<file>.v<version>.json`. Kept once per version, never pruned. |
| `cache/` | Rebuilt whenever needed, so it is not a promise. `filecache.py` has `CACHE_VERSION` and `filefacts.py` has `VERSION`; an entry of another version is ignored, never misread. Deleting the folder is always safe. |

## Compatibility rules

* **Legacy files.** A file without `schema_version` is version 0: the shape of the first releases (a plain
  `"format": n` field, or for `ignore.json` sometimes a bare list). The first save after an upgrade turns it into
  version 1 and first copies the old file to `format_backups/`.
* **Migrations.** `datafile.read` turns version *n* into *n+1*, one step at a time, in memory. A step is never
  edited after release; a change adds a new step, a row below and a test.
* **Unknown fields are kept** and written back, at the top level and inside entries.
* **`min_reader_version`** is the lowest version of the tool that can read the file safely. It is raised only when
  an older tool would misread the file, not for every addition. A file whose `schema_version` is higher but whose
  `min_reader_version` allows this version is read, and its numbers are kept when it is saved.
* **Refusing.** A file that cannot be parsed, has another `file_type`, has the wrong shape or needs a newer tool
  is never overwritten. The window says so once, when the project is opened ("Some of the tool's files cannot be
  used"), and the rest of the tool keeps working with that file treated as empty.
  A marker that is present but not a whole number (`"schema_version": "next"`, `"min_reader_version": null`) makes
  the file unusable; only an *absent* marker means "legacy" or "version 1". The same rules judge a file when it is
  loaded and again just before it is replaced, so a file edited behind the tool's back is not overwritten either.
* **Writing** goes through a temporary file and a rename, so a crash cannot leave half a file. A write that fails
  while the file itself is fine (it is locked for a moment) is reported and retried by the next change; the
  change stays in memory meanwhile.
* **Entries keep their unknown fields** too: editing a note or colour changes `text` or `color` and `updated`
  and leaves the rest of that record alone.
* A new kind of document gets its own file, its own `file_type` and one data key.

## Version history

| File | Version | What changed |
|---|---|---|
| `comments.json`, `marks.json`, `ignore.json`, `plugin_params.json` | 0 | Legacy: no markers, a plain `"format": 1` or `2`, `ignore.json` sometimes a bare list. |
| the same four | 1 | Added `file_type`, `schema_version` and `min_reader_version`; removed `format`. The data is unchanged. |
| `rules.json` | 1 | The default file got the three markers. Older hand-edited files without them are read as they are and are not rewritten. |
| `loop_grids.json` | 1 | The first format. |
| `history.jsonl` | 1 | Each new line has `schema_version`. |

Add a row for every change, in the same pull request as its migration and its test.
