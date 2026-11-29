# Plugins are real references

Plugin parameters and plugin commands count as used, and renaming an asset updates them.

* **Automatic:** the tool reads each plugin's header in `js/plugins/*.js`. Parameters and command
  arguments declared `@type file` + `@dir img/pictures/` (also `file[]`, `struct<...>`, `struct<...>[]`,
  nested several levels) become references - in `js/plugins.js` and in Plugin Commands inside events.
* **Plugins that just say `@type string`:** Health check -> *Plugin params* tab lists undeclared parameters whose value
  is exactly an existing asset name. *Treat as references* stores the choice in
  `.asset_tools/plugin_params.json`, e.g. `{"params": {"MyPlugin.Background": "picture",
  "MyPlugin.Buttons.icon": "picture", "cmd:MyPlugin.show.pic": "picture"}}`
  (arrays add no path segment). Names that exist in several folders are ambiguous: set them in that file.
* `@dir img/pictures/ui/` works: the stored value `ico` is the asset `ui/ico`, and a rename must stay inside `ui/`.
* **Disabled plugins:** their files show as *Possible* (never missing, never moved) and are still
  updated by a rename, so re-enabling the plugin later does not break.
* `plugins.js` is rewritten in place keeping its layout; structs/arrays inside parameters are
  re-encoded in Plugin Manager's compact format, only for the parameters that changed.
  Rename, merge and Undo all cover it. If `plugins.js` cannot be parsed, moving/renaming is blocked.
