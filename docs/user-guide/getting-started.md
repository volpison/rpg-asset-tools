# Getting started

Start the app (`python main.py`, or `check_dependencies.bat` on Windows) and open your project folder: the
one containing `data/`, `img/` and `audio/`.

Work on a **copy** the first time. The first time the tool is about to change your project (rename, merge,
move) it asks you to confirm that you have a copy; there is a "do not show again for this project" tick
box. Close RPG Maker MZ first so it cannot overwrite the changes.

## The asset list

| Status | Meaning |
|---|---|
| **OK** | referenced, file exists |
| **Missing** | referenced, but no file. *Rename...* re-points the references to an existing file |
| **Unused** | no reference anywhere (data, notes, scripts, plugins, effects) - safe to move |
| **Possible** | no hard reference, but the name appears in plugins / notes / scripts / effects - never moved automatically |
| **Engine** | default `img/system` file the engine loads by name |
| **Kept** | you flagged it "keep" |

* **Rename... (F2)**: select one or many rows. The dialog shows, live, every file and data
  field that will change and blocks conflicts. Tools: find/replace (regex), prefix/suffix,
  move to folder, paste a list from a spreadsheet, load a CSV / old `rename_mapping.json`.
* **Move unused...**: moves only *Unused* assets into `_unused/` folders next to them.
* **Undo**: reverts the last rename / move (refuses if you edited the data files in RPG Maker since).
* Notes and highlight colours save automatically (the colour menu shows a swatch for each colour);
  **Export...** writes JSON / CSV.

### Unused files go to `_unused/`

Everything the app moves aside ("Move unused", merged duplicates, not-loaded plugin files, stray map
copies) goes into a folder called `_unused` next to the original (`img/pictures/_unused/`,
`js/plugins/_unused/`, `data/_unused/`). The underscore keeps it at the top of the folder list. Folders
named `unused` from older versions are still recognised.
