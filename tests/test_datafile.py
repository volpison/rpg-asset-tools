"""Versioned data files in .asset_tools: migration, unknown fields, refusing bad files, backups."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rpg_asset_tools"))

import datafile                                                    # noqa: E402
import history                                                     # noqa: E402
import lint                                                        # noqa: E402
import plugin_refs                                                 # noqa: E402
import rename_engine                                               # noqa: E402
from annotations import COMMENTS, IGNORE, MARKS, Annotations, tool_dir   # noqa: E402
from datafile import DataFileError, Format                        # noqa: E402


def put(game: Path, name: str, content) -> Path:
    p = tool_dir(game) / name
    p.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return p


def get(game: Path, name: str):
    return json.loads((tool_dir(game, create=False) / name).read_text(encoding="utf-8"))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.game = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class ReadWrite(Base):
    def test_missing_file_is_a_new_empty_document(self):
        doc = datafile.read(self.game, COMMENTS)
        self.assertEqual(doc["comments"], {})
        self.assertEqual(doc["schema_version"], 1)
        self.assertEqual(doc["file_type"], "rpg_asset_tools.comments")

    def test_legacy_file_is_migrated_in_memory_and_not_touched(self):
        old = {"format": 2, "comments": {"picture:A": {"text": "hi", "updated": "t"}}}
        put(self.game, "comments.json", old)
        doc = datafile.read(self.game, COMMENTS)
        self.assertEqual(doc["schema_version"], 1)
        self.assertNotIn("format", doc)
        self.assertEqual(doc["comments"]["picture:A"]["text"], "hi")
        self.assertEqual(get(self.game, "comments.json"), old)

    def test_oldest_ignore_shape_is_a_bare_list(self):
        put(self.game, "ignore.json", ["picture:A", "B"])
        self.assertEqual(datafile.read(self.game, IGNORE)["ignore"], ["picture:A", "B"])

    def test_write_stamps_the_envelope_and_leaves_no_temp_file(self):
        doc = datafile.read(self.game, MARKS)
        doc["marks"]["picture:A"] = {"color": "#FFFFFF"}
        p = datafile.write(self.game, MARKS, doc)
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(list(data)[:3], ["file_type", "schema_version", "min_reader_version"])
        self.assertEqual(data["marks"]["picture:A"]["color"], "#FFFFFF")
        self.assertEqual([x.name for x in tool_dir(self.game).iterdir()], ["marks.json"])

    def test_unknown_fields_survive_a_save(self):
        put(self.game, "comments.json", {"format": 2, "future": {"x": 1},
                                         "comments": {"picture:A": {"text": "a", "mood": "happy"}}})
        ann = Annotations(self.game)
        ann.set_comment("picture", "B", "b")
        data = get(self.game, "comments.json")
        self.assertEqual(data["future"], {"x": 1})
        self.assertEqual(data["comments"]["picture:A"]["mood"], "happy")
        self.assertEqual(data["comments"]["picture:B"]["text"], "b")

    def test_a_version_ahead_but_still_readable_keeps_its_numbers(self):
        put(self.game, "marks.json", {"file_type": "rpg_asset_tools.marks", "schema_version": 3,
                                      "min_reader_version": 1, "marks": {}, "extra": [1]})
        ann = Annotations(self.game)
        ann.set_color("picture", "A", "#ffffff")
        data = get(self.game, "marks.json")
        self.assertEqual(data["schema_version"], 3)
        self.assertEqual(data["extra"], [1])


class Entries(Base):
    def test_editing_a_record_keeps_the_fields_this_version_does_not_know(self):
        put(self.game, "comments.json", {"format": 2, "comments": {"picture:A": {"text": "a", "mood": "happy"}}})
        put(self.game, "marks.json", {"format": 2, "marks": {"picture:A": {"color": "#000000", "label": "x"}}})
        ann = Annotations(self.game)
        ann.set_comment("picture", "A", "changed")
        ann.set_color("picture", "A", "#ffffff")
        self.assertEqual(get(self.game, "comments.json")["comments"]["picture:A"]["mood"], "happy")
        self.assertEqual(get(self.game, "comments.json")["comments"]["picture:A"]["text"], "changed")
        self.assertEqual(get(self.game, "marks.json")["marks"]["picture:A"]["label"], "x")
        ann.set_comment("picture", "A", "")                    # an explicit delete still deletes
        self.assertNotIn("picture:A", get(self.game, "comments.json")["comments"])

    def test_a_legacy_plain_string_record_becomes_a_record(self):
        put(self.game, "comments.json", {"format": 1, "comments": {"picture:A": "old text"}})
        ann = Annotations(self.game)
        self.assertEqual(ann.get_comment("picture", "A"), "old text")
        ann.set_comment("picture", "A", "new text")
        self.assertEqual(get(self.game, "comments.json")["comments"]["picture:A"]["text"], "new text")


class BadMarkers(Base):
    def test_a_marker_that_is_present_but_not_a_whole_number_is_refused(self):
        for field, value in (("schema_version", "next"), ("schema_version", None), ("schema_version", 1.5),
                             ("schema_version", -1), ("schema_version", True),
                             ("min_reader_version", "invalid"), ("min_reader_version", None),
                             ("min_reader_version", 0), ("min_reader_version", 1e400)):
            doc = {"file_type": "rpg_asset_tools.marks", "schema_version": 1, "min_reader_version": 1, "marks": {}}
            doc[field] = value
            text = json.dumps(doc).replace("Infinity", "1e400")
            p = put(self.game, "marks.json", text)
            before = p.read_bytes()
            with self.assertRaises(DataFileError, msg=f"{field}={value!r}"):
                datafile.read(self.game, MARKS)
            ann = Annotations(self.game)
            ann.set_color("picture", "A", "#ffffff")
            self.assertEqual(p.read_bytes(), before, f"{field}={value!r} was overwritten")

    def test_absent_markers_are_the_legacy_defaults(self):
        put(self.game, "marks.json", {"marks": {"picture:A": {"color": "#000000"}}})
        doc = datafile.read(self.game, MARKS)
        self.assertEqual((doc["schema_version"], doc["min_reader_version"]), (1, 1))


class SavingWhenTheFileChanged(Base):
    def test_write_judges_the_file_on_disk_by_the_same_rules_as_read(self):
        doc = datafile.read(self.game, COMMENTS)
        p = put(self.game, "comments.json", {"file_type": "rpg_asset_tools.comments", "schema_version": 1,
                                             "min_reader_version": 1, "comments": []})
        before = p.read_bytes()
        with self.assertRaises(DataFileError):
            datafile.write(self.game, COMMENTS, doc)
        self.assertEqual(p.read_bytes(), before)

    def test_a_failed_write_is_retried_by_the_next_change(self):
        ann = Annotations(self.game)
        real, calls = datafile.os.replace, []

        def locked(src, dst):
            calls.append(1)
            if len(calls) == 1:
                raise PermissionError(13, "The file is in use")
            return real(src, dst)
        datafile.os.replace = locked
        try:
            ann.set_comment("picture", "A", "one")
            self.assertIn("could not be saved", ann.take_save_error())
            self.assertEqual(ann.problems, {})                       # not blocked for the session
            ann.set_comment("picture", "B", "two")
        finally:
            datafile.os.replace = real
        saved = get(self.game, "comments.json")["comments"]
        self.assertEqual(sorted(saved), ["picture:A", "picture:B"])       # the first change was not lost
        self.assertEqual(ann.take_save_error(), "")

    def test_a_file_that_became_unusable_is_blocked_and_reported(self):
        ann = Annotations(self.game)
        ann.set_comment("picture", "A", "one")
        p = put(self.game, "comments.json", "{ broken")
        ann.set_comment("picture", "B", "two")
        self.assertIn("comments.json", ann.problems)
        self.assertIn("cannot be read", ann.take_save_error())
        self.assertEqual(p.read_text(encoding="utf-8"), "{ broken")


class Migrations(Base):
    def fmt(self):
        def one_to_two(doc):
            doc["items"] = [{"name": n} for n in doc["items"]]
            return doc
        return Format("things.json", "rpg_asset_tools.things", 2, "items", list,
                      lambda v: isinstance(v, list), "things",
                      {0: datafile.legacy_step("items", list), 1: one_to_two})

    def test_steps_run_in_order_from_any_version(self):
        fmt = self.fmt()
        put(self.game, "things.json", {"items": ["a", "b"]})                      # version 0
        self.assertEqual(datafile.read(self.game, fmt)["items"], [{"name": "a"}, {"name": "b"}])
        put(self.game, "things.json", {"file_type": "rpg_asset_tools.things", "schema_version": 1,
                                       "min_reader_version": 1, "items": ["c"]})  # version 1
        self.assertEqual(datafile.read(self.game, fmt)["items"], [{"name": "c"}])

    def test_a_missing_step_is_refused_not_guessed(self):
        fmt = Format("things.json", "rpg_asset_tools.things", 2, "items", list,
                     lambda v: isinstance(v, list), "things", {0: datafile.legacy_step("items", list)})
        put(self.game, "things.json", {"file_type": "rpg_asset_tools.things", "schema_version": 1,
                                       "min_reader_version": 1, "items": []})
        with self.assertRaises(DataFileError):
            datafile.read(self.game, fmt)


class Backup(Base):
    def test_first_save_after_an_upgrade_keeps_the_old_file_once(self):
        old = {"format": 2, "comments": {"picture:A": {"text": "old"}}}
        put(self.game, "comments.json", old)
        ann = Annotations(self.game)
        ann.set_comment("picture", "B", "new")
        bak = tool_dir(self.game) / datafile.BACKUP_DIR / "comments.v0.json"
        self.assertEqual(json.loads(bak.read_text(encoding="utf-8")), old)
        ann.set_comment("picture", "C", "newer")             # already version 1: no second backup
        self.assertEqual(len(list((tool_dir(self.game) / datafile.BACKUP_DIR).iterdir())), 1)
        self.assertEqual(json.loads(bak.read_text(encoding="utf-8")), old)

    def test_a_new_file_needs_no_backup(self):
        Annotations(self.game).set_comment("picture", "A", "x")
        self.assertFalse((tool_dir(self.game) / datafile.BACKUP_DIR).exists())


class Refusals(Base):
    def check_untouched(self, name, setter):
        p = tool_dir(self.game) / name
        before = p.read_bytes()
        ann = Annotations(self.game)
        self.assertIn(name, ann.problems)
        setter(ann)
        self.assertEqual(p.read_bytes(), before)
        return ann.problems[name]

    def test_a_damaged_file_is_reported_and_never_overwritten(self):
        put(self.game, "comments.json", "{ this is not json")
        msg = self.check_untouched("comments.json", lambda a: a.set_comment("picture", "A", "x"))
        self.assertIn("notes", msg)

    def test_a_file_from_a_newer_version_is_never_overwritten(self):
        put(self.game, "marks.json", {"file_type": "rpg_asset_tools.marks", "schema_version": 5,
                                      "min_reader_version": 5, "marks": {"picture:A": {"color": "#000000"}}})
        msg = self.check_untouched("marks.json", lambda a: a.set_color("picture", "B", "#ffffff"))
        self.assertIn("newer version", msg)

    def test_a_file_of_another_kind_is_refused(self):
        put(self.game, "ignore.json", {"file_type": "something.else", "ignore": []})
        msg = self.check_untouched("ignore.json", lambda a: a.set_ignored("picture", "A", True))
        self.assertIn("not a keep flags file", msg)

    def test_a_wrong_payload_shape_is_refused(self):
        put(self.game, "comments.json", {"format": 2, "comments": ["not", "a", "dict"]})
        self.check_untouched("comments.json", lambda a: a.set_comment("picture", "A", "x"))

    def test_the_other_files_keep_working(self):
        put(self.game, "comments.json", "damaged")
        ann = Annotations(self.game)
        ann.set_color("picture", "A", "#ffffff")
        self.assertEqual(get(self.game, "marks.json")["marks"]["picture:A"]["color"], "#FFFFFF")

    def test_write_itself_refuses_when_the_disk_file_became_newer(self):
        doc = datafile.read(self.game, COMMENTS)
        put(self.game, "comments.json", {"file_type": "rpg_asset_tools.comments", "schema_version": 9,
                                         "min_reader_version": 9, "comments": {}})
        with self.assertRaises(DataFileError):
            datafile.write(self.game, COMMENTS, doc)


class PluginMappings(Base):
    def test_legacy_file_is_upgraded_and_unknown_entries_are_kept(self):
        put(self.game, "plugin_params.json",
            {"format": 1, "params": {"Foo:icon": "picture", "Foo:odd": "future_kind"}})
        self.assertEqual(plugin_refs.load_user_map(self.game), {"Foo:icon": "picture"})
        plugin_refs.add_user_mappings(self.game, {"Bar:snd": "se"})
        data = get(self.game, "plugin_params.json")
        self.assertEqual(data["params"], {"Bar:snd": "se", "Foo:icon": "picture", "Foo:odd": "future_kind"})
        self.assertEqual(data["schema_version"], 1)
        self.assertNotIn("format", data)

    def test_a_newer_file_is_reported_and_not_overwritten(self):
        p = put(self.game, "plugin_params.json", {"file_type": "rpg_asset_tools.plugin_params",
                                                  "schema_version": 4, "min_reader_version": 4, "params": {}})
        before = p.read_bytes()
        self.assertIn("newer version", plugin_refs.user_map_problem(self.game))
        self.assertEqual(plugin_refs.load_user_map(self.game), {})
        with self.assertRaises(DataFileError):
            plugin_refs.add_user_mappings(self.game, {"A:b": "se"})
        self.assertEqual(p.read_bytes(), before)

    def test_no_file_is_no_problem(self):
        self.assertIsNone(plugin_refs.user_map_problem(self.game))


class Rules(Base):
    def test_the_default_file_is_versioned(self):
        lint.load_rules(self.game)
        data = get(self.game, "rules.json")
        self.assertEqual(data["file_type"], "rpg_asset_tools.rules")
        self.assertEqual(data["schema_version"], 1)
        self.assertIsNone(lint.rules_problem(self.game))

    def test_an_old_hand_edited_file_still_works_and_is_not_rewritten(self):
        p = put(self.game, "rules.json", {"max_length": 12})
        before = p.read_bytes()
        self.assertEqual(lint.load_rules(self.game)["max_length"], 12)
        self.assertIsNone(lint.rules_problem(self.game))
        self.assertEqual(p.read_bytes(), before)

    def test_bad_files_fall_back_to_the_defaults_with_a_message(self):
        for content, word in (("{ nope", "cannot be read"),
                              ({"min_reader_version": "unknown", "max_length": 3}, "invalid min_reader_version"),
                              ('{"min_reader_version": null, "max_length": 3}', "invalid min_reader_version"),
                              ('{"min_reader_version": 1e400, "max_length": 3}', "invalid min_reader_version"),
                              ({"file_type": "x.y", "max_length": 3}, "not a naming rules file"),
                              ({"min_reader_version": 7, "max_length": 3}, "newer version")):
            p = put(self.game, "rules.json", content)
            before = p.read_bytes()
            self.assertIn(word, lint.rules_problem(self.game))
            self.assertEqual(lint.load_rules(self.game)["max_length"], 0)
            self.assertEqual(p.read_bytes(), before)


class History(Base):
    def test_new_events_carry_their_version(self):
        history.append_history(self.game, {"id": "1", "op": "rename"})
        self.assertEqual(get_lines(self.game)[0]["schema_version"], 1)

    def test_old_lines_without_a_version_still_read(self):
        (tool_dir(self.game) / "history.jsonl").write_text('{"id": "1", "op": "rename"}\n{broken\n',
                                                           encoding="utf-8")
        self.assertEqual([e["id"] for e in history.read_history(self.game)], ["1"])
        self.assertFalse(history.needs_newer_tool(history.read_history(self.game)[0]))

    def test_undo_refuses_a_record_from_a_newer_tool(self):
        history.append_history(self.game, {"id": "9", "op": "rename", "schema_version": 99, "items": []})
        said = []
        self.assertFalse(rename_engine.undo_last(self.game, log=said.append))
        self.assertIn("newer version", said[0])


def get_lines(game):
    text = (tool_dir(game, create=False) / "history.jsonl").read_text(encoding="utf-8")
    return [json.loads(x) for x in text.splitlines() if x.strip()]


if __name__ == "__main__":
    unittest.main()
