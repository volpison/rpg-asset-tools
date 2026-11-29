# Galv's Layer Graphics (`img/layers/`)

`img/layers/` is a normal category ("Layers (Galv)"): listed, previewed, checked for size (whole-map
images easily pass 4096 px), renamed, moved to `_unused/` and merged like any other asset.
The rules come from reading `GALV_LayerGraphicsMZ.js` itself:

* **Plugin commands** *Create Layer* / *Create Static Layer*: the `graphic` argument (`@dir img/layers/`).
* **Map notes**: every line the plugin would turn into a layer - `LAYER id graphic ...` and
  `LAYER_S id graphic ...` - parsed exactly like the plugin does (first `LAYER`, split on single
  spaces, third field). A rename rewrites just that field and keeps the rest of the note and its line endings.
  Only active when the plugin is installed; if it is disabled the layers show as *Possible*, never *Missing*.
* **Script calls**: `Galv.LG.bLayer(id,'graphic',...)` (battle layers) and `ImageManager.loadLayerGraphic("name")`
  when the name is a literal.
* Layers named by a variable cannot be seen (the plugin's `v2` trick only applies to numbers, so the
  graphic name is normally literal). *Where is this used?* lists the map note line or command.
* Names with a space cannot be written into a map note, so a rename to such a name is refused.
