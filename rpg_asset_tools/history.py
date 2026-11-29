"""
history.py
----------
Append-only operation log (.asset_tools/history.jsonl). Every rename / orphan
move writes one record with enough detail to undo it.

One JSON object per line. Each line carries its own "schema_version" (now 1); a line without one was
written before versions existed and is version 0, which has the same fields. A line whose version is newer
than this tool knows is kept as it is, and Undo refuses it (`needs_newer_tool`) instead of guessing. A line
that cannot be parsed (for example a half-written last line) is skipped. See docs/technical/file-format.md.
"""

from __future__ import annotations

import json
from pathlib import Path

from annotations import tool_dir


SCHEMA_VERSION = 1


def needs_newer_tool(event: dict) -> bool:
    """True for a record written by a newer version of this tool (this version must not undo it)."""
    try:
        return int(event.get("schema_version", 0)) > SCHEMA_VERSION
    except (TypeError, ValueError):
        return False


def history_path(game_folder: Path) -> Path:
    return tool_dir(game_folder) / "history.jsonl"


def append_history(game_folder: Path, event: dict) -> None:
    with open(history_path(game_folder), "a", encoding="utf-8") as f:
        f.write(json.dumps({"schema_version": SCHEMA_VERSION, **event}, ensure_ascii=False) + "\n")


def read_history(game_folder: Path) -> list[dict]:
    p = history_path(game_folder)
    if not p.is_file():
        return []
    events = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def last_undoable(game_folder: Path) -> dict | None:
    """Most recent rename/move/loop-tag operation that has not been undone yet."""
    events = read_history(game_folder)
    undone = {e.get("target") for e in events if e.get("op") == "undo"}
    for e in reversed(events):
        if e.get("op") in ("rename", "move_unused", "merge", "loop_tags") and e.get("id") not in undone:
            return e
    return None
