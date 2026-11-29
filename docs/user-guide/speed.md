# Speed on big projects

* The first time a project is opened, every big `data/*.json` is read and analysed in **separate
  processes** (all cores; the window stays responsive), and a **progress window with a log** appears
  when it takes longer than a moment.
* The result per file is remembered in `.asset_tools/cache/` (JSON). Next time only the files that
  changed are read again. The cache is thrown away automatically when `plugins.js`, a plugin header or
  `plugin_params.json` changes. **It is safe to delete that folder**; it only makes the next open slower.
* The first run after a long time (or after a reboot) is several times slower than the next ones, because
  the operating system and antivirus have to read every file again. That part cannot be cached.
* Duplicates and Deploy size need to open many asset files (hash them / read PNG headers). Results are
  remembered in `.asset_tools/cache/filefacts.json` while a file's size and modification time are unchanged.
* Many small files (such as hundreds of tiny map files) share one cache file per check.
* If starting helper processes is impossible on your machine, the tool quietly does the work in one process.
