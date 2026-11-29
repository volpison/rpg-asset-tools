"""
datafile.py
-----------
One way to read and write the small JSON files this tool keeps in <game>/.asset_tools/ (notes, colours,
keep flags, plugin mappings, ...). They are promises to the user: a file saved today must open next year,
and a file written by a newer version of the tool must never be damaged by an older one.

File shape (every file):
  {"file_type": "rpg_asset_tools.comments", "schema_version": 1, "min_reader_version": 1,
   "comments": { ... }}                         <- the payload, under one key named after the file

Rules, in one place:
  * A file without "schema_version" is the legacy shape (version 0). Migrations turn version n into n+1,
    one step at a time; never edit an old step, add a new one (and a test).
  * Unknown fields are kept and written back.
  * A file that cannot be read, is of another kind, or needs a newer version raises DataFileError with a
    sentence for the user, and it is never overwritten.
  * Before the first save of a file that is still in an older version, a copy of it goes to
    .asset_tools/format_backups/ (once per version).
  * Files are written through a temporary file, so a crash cannot leave half a file.

The format of each file is described in docs/technical/file-format.md.
"""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

TOOL_DIR_NAME = ".asset_tools"
BACKUP_DIR = "format_backups"


def tool_dir(game_folder: Path, create: bool = True) -> Path:
    """<game>/.asset_tools, the only place the tool keeps its own data."""
    d = Path(game_folder) / TOOL_DIR_NAME
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


class DataFileError(Exception):
    """A data file cannot be used. The text is meant for the user."""


class DataFileSaveError(DataFileError):
    """Writing failed (for example the file is locked right now) but the file on disk is fine: try again."""


@dataclass(frozen=True)
class Format:
    file_name: str                          # e.g. "comments.json"
    file_type: str                          # e.g. "rpg_asset_tools.comments"
    version: int                            # the version this code writes
    key: str                                # where the payload lives
    empty: Callable[[], Any]                # a fresh empty payload
    valid: Callable[[Any], bool]            # is this payload the right shape?
    label: str                              # plain words for messages: "notes"
    migrations: dict = field(default_factory=dict)   # {n: function(doc) -> doc at n+1}
    min_reader: int = 1                     # the oldest version that can read what we write safely


def path_of(game_folder: Path, fmt: Format, create: bool = False) -> Path:
    return tool_dir(game_folder, create=create) / fmt.file_name


def legacy_step(key: str, empty: Callable[[], Any]) -> Callable[[dict], dict]:
    """The migration 0 -> 1 shared by the files that had no version marker or a plain "format": n."""
    def step(doc: dict) -> dict:
        doc.pop("format", None)
        if key not in doc:
            doc[key] = empty()
        return doc
    return step


def _problem(fmt: Format, p: Path, what: str, outcome: str) -> DataFileError:
    return DataFileError(f"{p.name} in .asset_tools {what}. {outcome}")


def _parse(p: Path, fmt: Format) -> Any:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise _problem(fmt, p, f"cannot be read ({e})",
                       f"Your {fmt.label} are not saved until it is fixed or removed.") from e


def _number(raw: dict, name: str, default: int, minimum: int, fmt: Format, p: Path) -> int:
    """A whole-number marker. Absent: the default. Present but not a whole number: the file is refused."""
    if name not in raw:
        return default
    v = raw[name]
    if isinstance(v, bool) or not isinstance(v, int) or v < minimum:
        raise _problem(fmt, p, f"has an invalid {name}",
                       f"Your {fmt.label} are not saved until it is fixed or removed.")
    return v


def _version_of(raw: Any, fmt: Format, p: Path) -> int:
    """The schema version of a parsed file: 0 (legacy) only when the marker is absent."""
    return _number(raw, "schema_version", 0, 0, fmt, p) if isinstance(raw, dict) else 0


def _check(raw: Any, fmt: Format, p: Path) -> None:
    """Refuse files of another kind and files that need a newer version of the tool."""
    if isinstance(raw, dict):
        ft = raw.get("file_type")
        if ft is not None and ft != fmt.file_type:
            raise _problem(fmt, p, f"is not a {fmt.label} file",
                           f"Your {fmt.label} are not saved until it is fixed or removed.")
        if _number(raw, "min_reader_version", 1, 1, fmt, p) > fmt.version:
            raise _problem(fmt, p, "was written by a newer version of this tool",
                           f"Update the tool to use your {fmt.label}; the file was left alone.")
    elif not isinstance(raw, list):
        raise _problem(fmt, p, f"is not a {fmt.label} file",
                       f"Your {fmt.label} are not saved until it is fixed or removed.")


def _load_existing(p: Path, fmt: Format) -> tuple[dict, int]:
    """Parse, check, migrate and validate a file that exists. Returns (document, version found on disk).

    The one routine behind both read and write, so a file is judged by the same rules when it is
    loaded and when it is about to be replaced.
    """
    raw = _parse(p, fmt)
    _check(raw, fmt, p)
    doc = {fmt.key: raw} if isinstance(raw, list) else dict(raw)      # a bare list is the oldest shape
    on_disk = v = _version_of(doc, fmt, p)
    while v < fmt.version:
        step = fmt.migrations.get(v)
        if step is None:
            raise _problem(fmt, p, f"is in version {v}, which this tool cannot upgrade",
                           f"Your {fmt.label} are not saved until it is fixed or removed.")
        doc = step(doc)
        v += 1
        doc["schema_version"] = v
    doc["file_type"] = fmt.file_type
    doc.setdefault("min_reader_version", fmt.min_reader)
    if not fmt.valid(doc.get(fmt.key)):
        raise _problem(fmt, p, f"is damaged (the {fmt.key} part is not the expected shape)",
                       f"Your {fmt.label} are not saved until it is fixed or removed.")
    return doc, on_disk


def read(game_folder: Path, fmt: Format) -> dict:
    """The document, migrated to this version in memory (the file is not touched).

    A missing file gives a new empty document. Raises DataFileError when the file is unusable.
    """
    p = path_of(game_folder, fmt)
    if not p.is_file():
        return {"file_type": fmt.file_type, "schema_version": fmt.version,
                "min_reader_version": fmt.min_reader, fmt.key: fmt.empty()}
    return _load_existing(p, fmt)[0]


def write(game_folder: Path, fmt: Format, doc: dict) -> Path:
    """Save the document.

    Raises DataFileError when the file on disk is unusable or newer (it is then left alone), and its
    subclass DataFileSaveError when only the writing failed (worth trying again later).
    """
    p = path_of(game_folder, fmt, create=True)
    if p.is_file():
        _, on_disk = _load_existing(p, fmt)
        if on_disk < fmt.version:
            _backup_old(game_folder, p, on_disk)
    out = {"file_type": fmt.file_type,
           "schema_version": max(_version_of(doc, fmt, p), fmt.version),
           "min_reader_version": max(_number(doc, "min_reader_version", 1, 1, fmt, p), fmt.min_reader)}
    out.update({k: v for k, v in doc.items() if k not in out})
    tmp = p.with_name(p.name + ".tmp_rpgat")
    try:
        tmp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    except OSError as e:
        raise DataFileSaveError(f"{p.name} could not be saved: {e.strerror or e}") from e
    return p


def _backup_old(game_folder: Path, p: Path, version: int) -> None:
    """Keep the file as it was before its first save in a newer version (once per version)."""
    d = tool_dir(game_folder) / BACKUP_DIR
    dst = d / f"{p.stem}.v{version}{p.suffix}"
    if dst.exists():
        return
    try:
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)
    except OSError as e:
        raise DataFileSaveError(f"A backup of {p.name} could not be made ({e.strerror or e}), so it was not "
                                "changed.") from e
