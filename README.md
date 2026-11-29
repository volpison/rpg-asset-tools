# RPG Asset Tools for RPG Maker MZ

A desktop tool that finds unused and missing assets in an RPG Maker MZ project, and renames, merges or
moves them **without breaking the project**. Every reference (event commands, database fields, plugin
parameters, notes) is updated together with the file, and every change can be undone.

![Main window screenshot](screenshots/MainWindow.png)

Built for big projects: tested on a game with about 5,600 assets and 1.5 GB of data.

> **Work on a copy the first time.** Every change can be undone and the app asks you to confirm you have a
> copy, but a copy costs nothing. Close RPG Maker MZ before you change anything.

## What it does

- Asset list with a status per file, and safe rename, merge and move with a preview and Undo.
- Plugins count as real references, including Galv's Layer Graphics.
- "Where is this used?" shows each reference as a path you can follow in the editor.
- Health check with seven on-demand reports.
- Loop editor for BGM and BGS (optional): waveform, looping playback, loop tags saved with a backup, BPM finder,
  suggested loops, pan and pitch for listening.

![Rename window screenshot](screenshots/Rename.png)
![Health check window screenshot](screenshots/HealthCheck.png)

## Requirements

- Python 3.9 or newer, 64-bit
- [PySide6](https://pypi.org/project/PySide6/) 6.5 or newer (installed with pip; the only required package)
- Optional, for the loop editor only: numpy and soundfile
  (`pip install -r rpg_asset_tools/requirements-audio.txt`). Everything else works without them.

Developed and tested on Windows with Python 3.12 and PySide6 6.12. Linux and macOS should work but have
not been tried with the real window.

## Install and run

```bash
git clone https://github.com/volpison/rpg-asset-tools.git
cd rpg-asset-tools/rpg_asset_tools
pip install -r requirements.txt
python main.py
```

On Windows you can double-click `rpg_asset_tools/check_dependencies.bat` instead. It finds Python,
checks the version and PySide6, offers to install what is missing and to start the app.
Options: `/install`, `/nolaunch`, `/nopause`.

Then choose your project folder (the one that contains `data/`, `img/` and `audio/`).

## Safety

Every change makes a backup and can be undone; nothing is ever deleted (unused files move to `_unused/`). The app
keeps its own files in `<project>/.asset_tools/`: leave that folder out of your release build and out of Git.
Details in [Safety, backups and Undo](docs/user-guide/safety-and-undo.md).

## Limits

The tool cannot see asset names built at run time (`"Pic" + n`), plugin parameters not declared `@type file`
(until you map them), or third-party notetag conventions. Those assets show up as *Possible* or *Unused*; use
*Keep* for anything it cannot know about. See [what it cannot see](docs/user-guide/what-it-cannot-see.md).

## Documentation

All pages are listed in the [documentation index](docs/index.md). Start with the
[user guide](docs/user-guide/getting-started.md), or see the [roadmap](ROADMAP.md) for what this tool is not and
what comes next. The [changelog](CHANGELOG.md) lists what changed in each version. The sibling project
[RPG Story Adjuster](https://github.com/volpison/rpg-story-adjuster) is for event logic.

## Tests

```bash
python -m unittest discover -s tests
```

The unit tests need no Qt. To check the real window, run `python rpg_asset_tools/smoke_test_qt.py`
(see [Tests](docs/technical/testing.md)).

## Reporting a bug

Open an issue and choose *Bug report*. If the window froze, attach `~/.rpg_asset_tools/hang.log`
(Windows: `%USERPROFILE%\.rpg_asset_tools\hang.log`). Please do not attach project files you do not
have the right to share.

## License

[MIT](LICENSE). PySide6 is installed separately and has its own license (LGPLv3 / GPLv3 / commercial).

This project is not affiliated with or endorsed by the makers of RPG Maker (Gotcha Gotcha Games).

"RPG Maker" is a registered trademark of Gotcha Gotcha Games Inc.
