# Roadmap

Where this project is going, and where it is not. It is a plan, not a promise: the order can change, and each
item becomes its own pull request. The *why* of finished work is in [the decision log](docs/technical/decisions.md).

## What this is

A Windows desktop tool (Python and PySide6) that tidies the assets of an RPG Maker MZ project: it finds unused,
missing and misnamed files, renames and merges them safely with Undo, shows where an asset is used, checks
plugins, and edits the loop tags of BGM and BGS files. It is for people who make games with RPG Maker MZ and are
not programmers.

## What it is not

* **Not a game editor.** It does not edit maps, events, the database or plugin code. Editing events and changing
  switch or variable IDs belong to the sibling project
  [rpg-story-adjuster](https://github.com/volpison/rpg-story-adjuster) (see the decision log).
* **Not an audio editor.** The loop editor changes loop tags only. It does not cut, convert, normalise or
  re-encode sound; pitch and pan are for listening and are never saved.
* **Not a picture editor.** It previews and renames pictures; it does not draw, resize or convert them.
* **Not a cloud or team tool.** It works on one project folder on one computer and keeps its own data in
  `.asset_tools/` inside that folder.
* **Not for other engines.** MV and other engines may work by accident; only MZ is tested.

## Now

**Reform the project to the house guidelines**, in three pull requests:

1. Docs layout: a leaflet README, `docs/user-guide/`, `docs/technical/`, an index, a decision log, `CLAUDE.md`,
   `CONVENTIONS.md` and the docs check. ✅
2. Plumbing: a pull-request template, CI on Windows, version files and a release workflow. ✅
3. Data formats: a `schema_version`, `file_type` and migrations for every file under `.asset_tools/`, and a page
   describing them (`docs/technical/file-format.md`). *(this change)*

## Next

* **Rpg-story-adjuster, phase 0** (in its own repository): skeleton, table of event commands, byte-exact JSON writer.
* Optional loop-editor extra: a beat grid per section for songs that change tempo.

## Later

* A smoke-test convention for the project template (reminder, not scheduled).

## Done

* ✅ Loop editor: play, seam view, suggest loops, pan and pitch, memory for long songs, BPM finder, cached
  wave painting.
* ✅ Switch and variable ID reassign: moved to rpg-story-adjuster.
