# Troubleshooting

**"Some of the tool's files cannot be used."** One of the files in `.asset_tools/` (notes, colours, keep flags,
plugin mappings or naming rules) is damaged, or was saved by a newer version of the tool. The message names the
file. Nothing was changed. Update the tool if it says "newer version"; otherwise open the file in a text editor and
fix it, or move it away (the tool then starts a new one). Then close the project and open it again; until then the tool keeps leaving that file alone. Older copies are in `.asset_tools/format_backups/`.

**The app will not start.** Run `check_dependencies.bat` (Windows) or `python check_env.py`. It tells you
whether Python is too old, PySide6 is missing, or app files are incomplete. A very new Python version may
not have a PySide6 build yet; use a 64-bit Python 3.9 to 3.13 from python.org.

**The window freezes.** The app keeps a small watchdog: if the window does not answer for about 8 seconds
it writes what every thread was doing to `~/.rpg_asset_tools/hang.log`
(Windows: `C:\Users\<you>\.rpg_asset_tools\hang.log`). Send that file with the bug report; it shows exactly
where the program was stuck.

**Messages in the console.** Qt may print lines such as `Cannot find font directory` or
`This plugin does not support propagateSizeHints()`. They appeared in test runs where everything passed.

**Check the real window on your machine.** `python smoke_test_qt.py` (or double-click `run_smoke_test.bat`)
opens the real window hidden, builds a small fake project in a temp folder and goes through the main
screens, printing PASS/FAIL with timings. `--project "D:\Games\MyGame"` runs read-only timings on your own project.
See the [developer guide](../technical/testing.md#real-window-smoke-test).
