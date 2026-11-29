# Safety, backups and Undo

* **Keep a copy.** See [Getting started](getting-started.md).
* **Backups and Undo.** Before each change, the data files it edits are saved in `.asset_tools/backups/`
  (one backup per operation, only the files that change; the newest 20 are kept). Undo restores them, but refuses (and says why)
  if a file was changed by something else in the meantime, so work done in RPG Maker after the operation
  is never discarded.
* Exact-field JSON rewrite through the same walker the scanner uses.
* `enemy` + `sv_enemy` share one JSON field and move together; faces/characters stay separate.
* Audio twins (`.ogg` + `.m4a`) are one asset and move together.
* Files first, JSON second; any failure rolls both back.
* If any `data/*.json` cannot be parsed, moving and renaming are disabled (references would be invisible).
* JSON is written in the same compact format RPG Maker uses, so Git diffs stay small.

## Where things are stored

Everything the tool creates lives in `<project>/.asset_tools/` (comments, colours, keep flags,
history, backups, caches). **Delete or exclude that folder before you deploy / distribute the game.**
Add `.asset_tools/` to `.gitignore` if you use Git.
Files from the first version (`asset_comments.json`, `history.jsonl`, ...) are moved there automatically.

When a new version of the tool changes how one of these files is stored, the first save copies the old file to
`.asset_tools/format_backups/`. If one of the files is damaged, or was written by a newer version of the tool, the
tool tells you when you open the project, leaves that file exactly as it is, and works without it; your notes,
colours or keep flags in that file are not saved until you fix or remove it.
