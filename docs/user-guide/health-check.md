# Health check (Ctrl+H)

Seven project checks in one window. It never changes anything itself; each button hands
the job to the normal preview / confirm / undo path.

**Run only what you need.** The Health check window opens instantly and every tab starts empty. Press
**Run this check** on a tab, **Refresh <tab>** to redo the tab you are looking at, or **Check all tabs**
for the ones not yet run. Results are kept while the project is not re-scanned, so closing and reopening
the window is free. Slow checks (Duplicates, Database, Maps) show a progress window; the others take moments.
Empty results are explained in the tab ("No identical files found.", "Nothing to report ...").

Tabs, in order: Duplicates, Naming | Plugin params, Plugin files | Database, Maps | Deploy size.

In the Database and Maps tabs the list is on top and the details below; drag the divider to give the
list more room. Columns can be dragged, resized and reordered in every tab.

## Duplicates

Byte-identical files in the same folder (audio twins compared as a set).
Pick the asset to keep, then *Merge*: every reference is re-pointed to it and the copies go to
`_unused/`. Undoable. (Enemies/SV enemies, animation textures, effects and engine files are never auto-merged.)

## Naming

Catches *case mismatches* (`"hero"` in the data, `Hero.png` on disk: fine on Windows,
broken on Android / web / Linux), spaces, non-ASCII characters, names that differ only by case, and
your own convention. One suggested name per asset fixes everything; *Fix...* opens the rename
dialog pre-filled so you still see the preview. Your convention lives in `.asset_tools/rules.json`,
for example `{"categories": {"se": {"prefix": "se_", "style": "snake"}}}`
(styles: `lower`, `snake`, `pascal`).

## Plugin params

*Plugin params* = plugin parameters that hold asset names. Lists undeclared parameters (the header says
`@type string`) whose value is exactly an existing asset name. *Treat as references* stores the choice in
`.asset_tools/plugin_params.json`; see [Plugins are real references](plugins.md).

## Plugin files

An overview of `js/plugins/` against `js/plugins.js`: status, size, commands called / declared, asset
references, and dependencies (`@base` in the headers). These are the `.js` files themselves, not their parameters.

* **Not loaded**: the file exists but `plugins.js` has no entry. The game never uses it, so it can be
  moved to `js/plugins/_unused/` (button; Undo available). A file another loaded plugin needs (`@base`)
  is never offered. The Deploy size tab lists `_unused/` so you leave it out of the build, and
  *Move _unused/ folders out* takes it along.
* **Disabled**: kept (you may enable it later). To remove it, delete its entry in the Plugin Manager.
* **Entry without file**: the game cannot load it; remove the entry in the Plugin Manager or restore the file.
* **Enabled** plugins are never called "unused": many change the engine and nothing refers to them
  (menu layouts, windows ...). The tab only shows how many command calls and asset references they have.
* *Keep* flags a file you want to stay where it is. Removing plugins stays the Plugin Manager's job.

## Database

Finds entries nothing refers to: items, weapons, armors, skills, states, actors, classes, enemies,
troops, common events, animations - and **switches and variables**.

* Looks at traits, effects, drops, enemy actions, class learnings, troop members/pages, every event
  command (maps, common events, troops) incl. page conditions and encounter lists, text codes
  `\V[n]` / `\N[n]`, script calls (`$gameSwitches.value(3)`, `$dataItems[5]`, `reserveCommonEvent(2)`),
  plugin parameters / commands declared `@type item|switch|variable|...`, and literal ids in `js/plugins/*.js`.
* Switches/variables get two extra answers: **set, never checked** and **checked, never set**.
* **Broken reference**: something points at an entry that is empty or does not exist.
* Engine-fixed entries (Attack, Guard, Death) are never reported. *Keep / un-keep* flags entries you want
  on purpose (stored in `.asset_tools/ignore.json`). *Export CSV* saves the current list.
* Honest limits: ids computed at run time (`$gameSwitches.value(x)`) and plugin numbers that are not
  declared as ids make entries show as *Possibly used*, never *Unused*; the caveats are listed under the
  table. Map an undeclared plugin parameter in `.asset_tools/plugin_params.json` with a database type,
  e.g. `"MyPlugin.QuestSwitch": "switch"`.
* The tab only reports. Delete entries in RPG Maker's own editor (it keeps ids stable), then re-check.

## Maps

Which maps can the player reach? Roots are the starting map and the vehicles' start maps
(`System.json`) plus any transfer found in common events and troops; edges are Transfer Player,
Set Vehicle Location and `reserveTransfer(map, ...)` inside each map's events. Results:
*Reachable*, *Unused* (nothing transfers there, or only other unused maps do), *Possibly used*
(a plugin parameter named like a map id, or a transfer whose destination is a variable),
*Orphan file* (`MapNNN.json` not in `MapInfos.json`: invisible in the editor but still shipped),
*File missing* (listed in `MapInfos.json` without a file) and *Broken target* (a transfer to a map that
does not exist). The tab also shows the assets only one map uses and the total used only by unused
maps (what deleting them in the editor would free). *Who sends the player here?* lists each transfer
with map / event / page / line. Read-only: delete maps in the editor so `MapInfos.json` stays consistent.
Limits: transfers made by plugin commands or computed in plugin code cannot be seen.

**Stray files in `data/`.** The tab also lists every `.json` in `data/` that is not one of the engine's
data files (Actors, Items, System, MapInfos ...) and not a `MapNNN.json`: copies and backups like
`Map004 - Copy.json`, `Copy of Map004.json`, `Map004.json.bak`, and any other leftover. The game never
loads them, but they still ship. A file whose name appears in a plugin (or `plugins.js`) is assumed to be
plugin data and is NOT listed. Select the rows and use *Move stray files to data/_unused/...* (undoable).

## Deploy size

Size per category, how much is unused / duplicated, largest files, images over
4096 px, very large PNG/audio, and things that should not ship: `_unused/` folders (a plain copy of
the project would include them), `.asset_tools`, `.git`, `data_backup_*`, test saves.
*Move _unused/ folders out of the project...* relocates them to a folder you choose, keeping the layout
(this one step is not covered by Undo). It is last because it is a size summary to read just before you build.
