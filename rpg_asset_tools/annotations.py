"""
annotations.py
--------------
Per-project user data, all kept in <game>/.asset_tools/ so the game folder
itself stays clean:

  comments.json   notes per asset
  marks.json      colour per asset
  ignore.json     "keep / not an orphan" flags
  history.jsonl   operation log (used by Undo)
  backups/        data/ backups, one per operation

Keys are "category:name". Files written by the first version of this tool
(asset_comments.json etc. in the game root) are migrated automatically.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import datafile
from datafile import DataFileError, DataFileSaveError, Format, TOOL_DIR_NAME, legacy_step, tool_dir   # tool_dir is re-exported


_LEGACY = {
    "asset_comments.json": "comments.json",
    "asset_marks.json": "marks.json",
    "asset_ignore.json": "ignore.json",
    "history.jsonl": "history.jsonl",
}

PRESET_COLORS = {
    "Mint Green": "#B6F2D1", "Sage": "#D3E08C", "Lavender": "#DAB1DA",
    "Lilac": "#C1BFFF", "Blush Pink": "#FFC5D3", "Peach": "#FFDBBB",
    "Apricot": "#F7D78D", "Powder Blue": "#BADDFF", "Sky Blue": "#94B5FD",
}


# Migration 0 -> 1 (all three): the files had no marker or a plain "format": n. Entries are unchanged.
_is_dict = lambda v: isinstance(v, dict)
_is_list = lambda v: isinstance(v, list)
COMMENTS = Format("comments.json", "rpg_asset_tools.comments", 1, "comments", dict, _is_dict, "notes",
                  {0: legacy_step("comments", dict)})
MARKS = Format("marks.json", "rpg_asset_tools.marks", 1, "marks", dict, _is_dict, "colours",
               {0: legacy_step("marks", dict)})
IGNORE = Format("ignore.json", "rpg_asset_tools.ignore", 1, "ignore", list, _is_list, "keep flags",
                {0: legacy_step("ignore", list)})


def migrate_legacy_files(game_folder: Path, log=None) -> None:
    game_folder = Path(game_folder)
    for old, new in _LEGACY.items():
        src = game_folder / old
        if src.is_file():
            dst = tool_dir(game_folder) / new
            if not dst.exists():
                shutil.move(str(src), str(dst))
                if log:
                    log(f"Moved {old} -> {TOOL_DIR_NAME}/{new}")


def key_of(category: str | None, name: str) -> str:
    return f"{(category or 'unknown')}:{name}"


def normalize_hex(color: str) -> str | None:
    c = (color or "").strip().lstrip("#")
    if not c:
        return ""
    if len(c) != 6:
        return None
    try:
        int(c, 16)
    except ValueError:
        return None
    return "#" + c.upper()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Annotations:
    """Loads once, saves on every change (files are tiny)."""

    def __init__(self, game_folder: Path):
        self.game = Path(game_folder)
        migrate_legacy_files(self.game)
        self.problems: dict[str, str] = {}           # file name -> what is wrong with the file (no saving)
        self.save_error = ""                         # the last save that failed and can be retried
        self._docs: dict[str, dict] = {}
        self.comments: dict = self._load(COMMENTS)
        self.marks: dict = self._load(MARKS)
        self.ignore: set = {str(x) for x in self._load(IGNORE)}

    # ---- io --------------------------------------------------------------
    def _load(self, fmt: Format):
        """The payload of one file. A file that cannot be used is reported in `problems` (one sentence
        for the user), behaves as empty, and is never overwritten (datafile.write refuses it)."""
        try:
            doc = datafile.read(self.game, fmt)
        except DataFileError as e:
            self.problems[fmt.file_name] = str(e)
            doc = {fmt.key: fmt.empty()}
        self._docs[fmt.file_name] = doc
        return doc[fmt.key]

    def _save(self, fmt: Format, payload) -> None:
        if fmt.file_name in self.problems:
            return                                   # the unusable file stays as it is
        doc = self._docs[fmt.file_name]
        doc[fmt.key] = payload
        try:
            datafile.write(self.game, fmt, doc)
            self.save_error = ""
        except DataFileSaveError as e:               # the file is fine, writing failed: the next change retries
            self.save_error = str(e)
        except DataFileError as e:                   # the file became unusable: leave it alone from now on
            self.problems[fmt.file_name] = str(e)
            self.save_error = str(e)

    def take_save_error(self) -> str:
        """The message of a failed save (once), for the window to show; empty when all is well."""
        msg, self.save_error = self.save_error, ""
        return msg

    @staticmethod
    def _entry(old, field: str, value: str) -> dict:
        """The record with one field replaced; fields this version does not know stay in it."""
        entry = dict(old) if isinstance(old, dict) else {}
        entry.update({field: value, "updated": _now()})
        return entry

    # ---- comments --------------------------------------------------------
    def get_comment(self, category, name) -> str:
        e = self.comments.get(key_of(category, name))
        if isinstance(e, dict):
            return e.get("text", "")
        return e if isinstance(e, str) else ""

    def set_comment(self, category, name, text: str) -> None:
        text = (text or "").strip()
        k = key_of(category, name)
        if text:
            if self.get_comment(category, name) == text:
                return
            self.comments[k] = self._entry(self.comments.get(k), "text", text)
        elif k in self.comments:
            del self.comments[k]
        else:
            return
        self._save(COMMENTS, self.comments)

    # ---- colours ---------------------------------------------------------
    def get_color(self, category, name) -> str:
        e = self.marks.get(key_of(category, name))
        if isinstance(e, dict):
            return e.get("color", "")
        return e if isinstance(e, str) else ""

    def set_color(self, category, name, color: str) -> None:
        color = normalize_hex(color) or ""
        k = key_of(category, name)
        if color:
            self.marks[k] = self._entry(self.marks.get(k), "color", color)
        else:
            self.marks.pop(k, None)
        self._save(MARKS, self.marks)

    # ---- ignore ----------------------------------------------------------
    def is_ignored(self, category, name) -> bool:
        return key_of(category, name) in self.ignore or name in self.ignore

    def set_ignored(self, category, name, value: bool) -> None:
        k = key_of(category, name)
        if value:
            self.ignore.add(k)
        else:
            self.ignore.discard(k)
            self.ignore.discard(name)
        self._save_ignore()

    def is_flagged(self, key: str) -> bool:
        """Exact-key flag (used for database entries, e.g. 'db:item:5')."""
        return key in self.ignore

    def set_flagged(self, key: str, value: bool) -> None:
        if value:
            self.ignore.add(key)
        else:
            self.ignore.discard(key)
        self._save_ignore()

    def _save_ignore(self) -> None:
        self._save(IGNORE, sorted(self.ignore))

    # ---- rename support --------------------------------------------------
    def migrate(self, category, old: str, new: str) -> None:
        """Carry notes/colour/ignore over when an asset is renamed."""
        ok, nk = key_of(category, old), key_of(category, new)
        changed = {"comments": False, "marks": False, "ignore": False}
        if ok in self.comments:
            self.comments[nk] = self.comments.pop(ok)
            changed["comments"] = True
        if ok in self.marks:
            self.marks[nk] = self.marks.pop(ok)
            changed["marks"] = True
        if ok in self.ignore:
            self.ignore.discard(ok)
            self.ignore.add(nk)
            changed["ignore"] = True
        if changed["comments"]:
            self._save(COMMENTS, self.comments)
        if changed["marks"]:
            self._save(MARKS, self.marks)
        if changed["ignore"]:
            self.set_ignored(category, new, True)
