"""Tests for the loop editor's pure parts: Ogg header reader, loop numbers, waveform data,
playback rules, decoder wrapper. No Qt and no sound device needed.

The OGG files in tests/data were made with ffmpeg (libvorbis); see tests/data/README.md."""

import importlib.machinery
import json
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rpg_asset_tools"))
sys.path.insert(0, str(HERE))

try:
    import numpy as np
except ImportError:                      # numpy is optional (only the loop editor's drawing/playing needs it)
    np = None

import audiodecode  # noqa: E402
import beatgrid  # noqa: E402
import gridstore  # noqa: E402
import enginetags  # noqa: E402
import fixture  # noqa: E402
import history  # noqa: E402
import loopedit  # noqa: E402
if np is not None:
    import audiofx  # noqa: E402
    import bpmdetect  # noqa: E402
    import loopfind  # noqa: E402
    import loopplayback as _lp  # noqa: E402
import loopwrite  # noqa: E402
import rename_engine  # noqa: E402
import taptempo  # noqa: E402
import loopmath  # noqa: E402
import oggmeta  # noqa: E402
import oggwrite  # noqa: E402

if np is not None:
    import loopplayback  # noqa: E402
    import metronome  # noqa: E402
    import waveform  # noqa: E402

needs_numpy = unittest.skipIf(np is None, "numpy is not installed")
DATA = HERE / "data"


# --------------------------------------------------------------------------
class TestOggMeta(unittest.TestCase):
    def test_tagged_file(self):
        info = oggmeta.read_ogg_info(DATA / "loop_tagged.ogg")
        self.assertEqual((info.sample_rate, info.channels), (44100, 2))
        tags = oggmeta.loop_tags(info)
        self.assertEqual((tags.start, tags.length), (22050, 44100))
        self.assertEqual(tags.notes, ())

    def test_no_tags(self):
        info = oggmeta.read_ogg_info(DATA / "no_tags.ogg")
        self.assertEqual((info.sample_rate, info.channels), (22050, 1))
        tags = oggmeta.loop_tags(info)
        self.assertEqual((tags.start, tags.length, tags.notes), (None, None, ()))

    def test_lower_case_names_are_read_and_noted(self):
        info = oggmeta.read_ogg_info(DATA / "lower_case.ogg")
        self.assertEqual(info.sample_rate, 48000)
        tags = oggmeta.loop_tags(info)
        self.assertEqual((tags.start, tags.length), (1000, 5000))
        self.assertEqual(len(tags.notes), 2)
        self.assertIn("upper case", tags.notes[0])

    def test_start_only(self):
        tags = oggmeta.loop_tags(oggmeta.read_ogg_info(DATA / "start_only.ogg"))
        self.assertEqual((tags.start, tags.length), (30000, None))

    def test_comment_block_spanning_many_pages(self):
        info = oggmeta.read_ogg_info(DATA / "big_comment.ogg")
        sizes = {n: len(v) for n, v in info.comments}
        self.assertEqual(sizes["DESCRIPTION"], 70000)       # ffmpeg renames COMMENT to DESCRIPTION
        tags = oggmeta.loop_tags(info)
        self.assertEqual((tags.start, tags.length), (100, 2000))

    def test_opus_is_refused_in_plain_words(self):
        with self.assertRaises(oggmeta.OggError) as cm:
            oggmeta.read_ogg_info(DATA / "opus.ogg")
        self.assertIn("Opus", str(cm.exception))
        self.assertIn("Vorbis", str(cm.exception))

    def test_bad_files(self):
        good = (DATA / "loop_tagged.ogg").read_bytes()
        cases = {
            "empty": b"",
            "text": b"hello, this is not audio at all\n" * 5,
            "cut in the first page": good[:20],
            "cut in the comments": good[:130],
        }
        with tempfile.TemporaryDirectory() as d:
            for name, blob in cases.items():
                p = Path(d) / "x.ogg"
                p.write_bytes(blob)
                with self.subTest(name), self.assertRaises(oggmeta.OggError):
                    oggmeta.read_ogg_info(p)

    def test_missing_file(self):
        with self.assertRaises(oggmeta.OggError) as cm:
            oggmeta.read_ogg_info(DATA / "does_not_exist.ogg")
        self.assertIn("could not be read", str(cm.exception))

    def test_header_agrees_with_ffprobe(self):
        probe = shutil.which("ffprobe")
        if not probe:
            self.skipTest("ffprobe not installed")
        for f in sorted(DATA.glob("*.ogg")):
            if f.name == "opus.ogg":
                continue
            out = subprocess.run(
                [probe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                 "stream=sample_rate,channels", "-of", "json", str(f)],
                capture_output=True, text=True, check=True).stdout
            s = json.loads(out)["streams"][0]
            info = oggmeta.read_ogg_info(f)
            with self.subTest(f.name):
                self.assertEqual((info.sample_rate, info.channels),
                                 (int(s["sample_rate"]), int(s["channels"])))

    def test_loop_tags_odd_values(self):
        def tags(*pairs):
            return oggmeta.loop_tags(oggmeta.OggInfo(44100, 2, "v", tuple(pairs)))
        t = tags(("LOOPSTART", "9" * 5000))                 # beyond Python's digit limit: no crash
        self.assertIsNone(t.start)
        self.assertTrue(t.notes)
        t = tags(("LOOPSTART", "abc"), ("LOOPLENGTH", "-5"))
        self.assertEqual((t.start, t.length), (None, None))
        self.assertEqual(len(t.notes), 2)
        t = tags(("LOOPSTART", " 120 "), ("LOOPSTART", "999"), ("LOOPLENGTH", "7"))
        self.assertEqual((t.start, t.length), (120, 7))
        self.assertIn("more than once", t.notes[0])
        t = tags(("LOOPSTART", "٣"))            # a non-ASCII digit is not a number here
        self.assertIsNone(t.start)
        t = tags(("TITLE", "x"), ("loopstart", "5"))
        self.assertEqual(t.start, 5)


# --------------------------------------------------------------------------
def ogg_header(comments, rate=44100, split_after=None):
    """A minimal Ogg Vorbis header (identification + comment pages) built by hand, for the
    engine-reader quirks. `comments` is a list of byte strings (each 'NAME=value')."""
    import struct

    def page(body, seq, header_type=0):
        segs, n = [], len(body)
        while n >= 255:
            segs.append(255)
            n -= 255
        segs.append(n)                     # a body that is an exact multiple of 255 ends with a 0
        return (b"OggS\x00" + bytes([header_type]) + b"\0" * 8 + b"\1\0\0\0"
                + struct.pack("<I", seq) + b"\0\0\0\0" + bytes([len(segs)]) + bytes(segs) + body)
    ident = b"\x01vorbis" + struct.pack("<IBIiii", 0, 2, rate, 0, 0, 0) + b"\xb8\x01"
    vendor = b"test"
    body = b"\x03vorbis" + struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(comments))
    for c in comments:
        body += struct.pack("<I", len(c)) + c
    return page(ident, 0, 2) + page(body + b"\x01", 1)


class TestEngineTags(unittest.TestCase):
    def fixture(self, name):
        return enginetags.read_engine_tags_from_file(DATA / name)

    def test_normal_file(self):
        t = self.fixture("loop_tagged.ogg")
        self.assertEqual((t.sample_rate, t.loop_start, t.loop_length), (44100, 22050, 44100))

    def test_lower_case_names_are_not_found(self):
        t = self.fixture("lower_case.ogg")
        self.assertEqual((t.loop_start, t.loop_length), (0, 0))

    def test_start_only(self):
        t = self.fixture("start_only.ogg")
        self.assertEqual((t.loop_start, t.loop_length), (30000, 0))
        self.assertFalse(enginetags.engine_loop(t, 100000).from_tags)

    def test_tags_after_a_page_spanning_comment_block_are_lost(self):
        t = self.fixture("big_comment.ogg")
        self.assertEqual((t.loop_start, t.loop_length), (0, 0))

    def test_opus_has_no_rate(self):
        self.assertEqual(self.fixture("opus.ogg").sample_rate, 0)

    def test_hand_built_header(self):
        t = enginetags.read_engine_tags(ogg_header([b"LOOPSTART=100", b"LOOPLENGTH=2000"], rate=48000))
        self.assertEqual((t.sample_rate, t.loop_start, t.loop_length), (48000, 100, 2000))

    def test_digit_after_the_number_is_swallowed(self):
        # the next comment's length byte is '0'..'9' (48..57 bytes) and ends up in the number
        nxt = b"TITLE=" + b"x" * 42                       # 48 bytes long -> length byte 0x30 = '0'
        self.assertEqual(len(nxt), 48)
        t = enginetags.read_engine_tags(ogg_header([b"LOOPSTART=100", nxt, b"LOOPLENGTH=2000"]))
        self.assertEqual(t.loop_start, 1000)

    def test_no_such_digit_means_no_problem(self):
        nxt = b"TITLE=" + b"x" * 20
        t = enginetags.read_engine_tags(ogg_header([b"LOOPSTART=100", nxt, b"LOOPLENGTH=2000"]))
        self.assertEqual((t.loop_start, t.loop_length), (100, 2000))

    def test_loop_length_zero_means_whole_file(self):
        t = enginetags.read_engine_tags(ogg_header([b"LOOPSTART=100", b"LOOPLENGTH=0"]))
        el = enginetags.engine_loop(t, 5000)
        self.assertEqual((el.start, el.length, el.from_tags), (0, 5000, False))

    def test_length_only_starts_at_zero(self):
        t = enginetags.read_engine_tags(ogg_header([b"LOOPLENGTH=700"]))
        el = enginetags.engine_loop(t, 5000)
        self.assertEqual((el.start, el.length, el.from_tags), (0, 700, True))

    def test_huge_number_is_unusable_not_a_crash(self):
        t = enginetags.read_engine_tags(ogg_header([b"LOOPSTART=" + b"9" * 5000, b"LOOPLENGTH=20"]))
        self.assertIsNone(t.loop_start)
        self.assertFalse(enginetags.engine_loop(t, 1000).from_tags)

    def test_truncated_data_does_not_crash(self):
        data = ogg_header([b"LOOPSTART=100", b"LOOPLENGTH=2000"])
        for cut in range(0, len(data), 7):
            enginetags.read_engine_tags(data[:cut])
        enginetags.read_engine_tags(b"")


# --------------------------------------------------------------------------
def synthetic_ogg(comments, header_pages_extra=0, audio_pages=3):
    """A small, well-formed Ogg Vorbis file (headers and fake audio pages) with valid CRCs."""
    import struct
    ident = b"\x01vorbis" + struct.pack("<IBIiii", 0, 2, 44100, 0, 0, 0) + b"\xb8\x01"
    vendor = b"test"
    comment = b"\x03vorbis" + struct.pack("<I", len(vendor)) + vendor + struct.pack("<I", len(comments))
    for c in comments:
        comment += struct.pack("<I", len(c)) + c
    comment += b"\x01"
    setup = b"\x05vorbis" + bytes(range(256)) * 3
    out = oggwrite.build_page(2, 0, 7, 0, oggwrite._lacing_for(len(ident)), ident)
    seq = 1
    body = comment + setup                         # comment and setup share pages, as libvorbis does
    laces = oggwrite._lacing_for(len(comment)) + oggwrite._lacing_for(len(setup))
    out += oggwrite.build_page(0, 0, 7, seq, laces, body)
    seq += 1
    for k in range(audio_pages):
        pkt = bytes([k + 1]) * (100 + k)
        out += oggwrite.build_page(0, (k + 1) * 1000, 7, seq, oggwrite._lacing_for(len(pkt)), pkt)
        seq += 1
    return out


class TestOggWrite(unittest.TestCase):
    def all_crcs_ok(self, data):
        for p in oggwrite.read_pages(data):
            zeroed = p.raw[:22] + b"\0\0\0\0" + p.raw[26:]
            self.assertEqual(oggwrite.page_crc(zeroed), int.from_bytes(p.raw[22:26], "little"))

    def test_crc_matches_real_files(self):
        for name in ("loop_tagged.ogg", "no_tags.ogg", "lower_case.ogg"):
            self.all_crcs_ok((DATA / name).read_bytes())

    def test_real_files_round_trip(self):
        for name in ("loop_tagged.ogg", "no_tags.ogg", "lower_case.ogg", "start_only.ogg"):
            with self.subTest(name):
                data = (DATA / name).read_bytes()
                out = oggwrite.rewrite_headers(data, 12345, 67890)
                self.all_crcs_ok(out)
                oggwrite.verify_written(data, out, 12345, 67890)
                eng = enginetags.read_engine_tags(out)
                self.assertEqual((eng.loop_start, eng.loop_length), (12345, 67890))
                with tempfile.TemporaryDirectory() as d:
                    p = Path(d) / "x.ogg"
                    p.write_bytes(out)
                    tags = oggmeta.loop_tags(oggmeta.read_ogg_info(p))     # the standard reading agrees
                    self.assertEqual((tags.start, tags.length), (12345, 67890))
                    self.assertEqual(tags.notes, ())

    def test_lower_case_tags_are_replaced_by_upper_case_ones(self):
        data = (DATA / "lower_case.ogg").read_bytes()
        out = oggwrite.rewrite_headers(data, 5, 10)
        _, entries = oggwrite._split_comments(oggwrite._layout(oggwrite.read_pages(out)).comment)
        names = [e.split(b"=")[0] for e in entries]
        self.assertEqual(names.count(b"LOOPSTART"), 1)
        self.assertEqual(names.count(b"LOOPLENGTH"), 1)
        self.assertNotIn(b"loopstart", names)
        self.assertNotIn(b"looplength", names)

    def test_other_comments_and_audio_are_untouched(self):
        data = synthetic_ogg([b"TITLE=Song", b"loopstart=1", b"ARTIST=Me", b"LOOPLENGTH=9"])
        out = oggwrite.rewrite_headers(data, 100, 2000)
        _, entries = oggwrite._split_comments(oggwrite._layout(oggwrite.read_pages(out)).comment)
        self.assertEqual(entries, [b"TITLE=Song", b"ARTIST=Me", b"LOOPSTART=100", b"LOOPLENGTH=2000"])
        a, b = oggwrite.read_pages(data), oggwrite.read_pages(out)
        self.assertEqual([p.body for p in a[-3:]], [p.body for p in b[-3:]])
        self.all_crcs_ok(out)

    def test_audio_pages_are_copied_byte_for_byte_when_the_header_page_count_is_the_same(self):
        data = synthetic_ogg([b"TITLE=Song"])
        # ident, comment+setup page: 2 header pages in, 3 out (comment alone, setup) -> pages renumbered
        out = oggwrite.rewrite_headers(data, 1, 2)
        self.assertEqual([p.seq for p in oggwrite.read_pages(out)], list(range(6)))
        self.all_crcs_ok(out)
        out2 = oggwrite.rewrite_headers(out, 3, 4)             # now the layout is the writer's own
        self.assertEqual(out2[-300:], out[-300:])              # audio pages not rewritten at all

    def test_digit_quirk_cannot_happen(self):
        nxt = b"TITLE=" + b"x" * 42                            # a 48-byte comment: its length byte is '0'
        for comments in ([b"LOOPSTART=1", nxt], [nxt, b"LOOPSTART=1"], [b"LOOPLENGTH=1", nxt]):
            data = synthetic_ogg(comments)
            out = oggwrite.rewrite_headers(data, 100, 2000)
            eng = enginetags.read_engine_tags(out)
            self.assertEqual((eng.loop_start, eng.loop_length), (100, 2000))

    def test_removing_the_loop(self):
        data = synthetic_ogg([b"LOOPSTART=1", b"LOOPLENGTH=2", b"TITLE=x"])
        out = oggwrite.rewrite_headers(data, None, None)
        oggwrite.verify_written(data, out, None, None)
        eng = enginetags.read_engine_tags(out)
        self.assertEqual((eng.loop_start, eng.loop_length), (0, 0))

    def test_bad_values_are_refused(self):
        data = synthetic_ogg([b"TITLE=x"])
        for start, length in [(-1, 5), (5, 0), (5, None), (None, 5), (10 ** 15, 5), (1.5, 5), (True, 5)]:
            with self.subTest(start=start, length=length):
                with self.assertRaises(oggwrite.OggWriteError):
                    oggwrite.rewrite_headers(data, start, length)

    def test_files_that_must_not_be_touched(self):
        with self.assertRaises(oggwrite.OggWriteError) as cm:
            oggwrite.rewrite_headers((DATA / "big_comment.ogg").read_bytes(), 1, 2)
        self.assertIn("too big", str(cm.exception))
        with self.assertRaises(oggwrite.OggWriteError):
            oggwrite.rewrite_headers((DATA / "opus.ogg").read_bytes(), 1, 2)
        for junk in (b"", b"not an ogg file at all", (DATA / "loop_tagged.ogg").read_bytes()[:60]):
            with self.assertRaises(oggwrite.OggWriteError):
                oggwrite.rewrite_headers(junk, 1, 2)

    def test_verify_catches_damage(self):
        data = synthetic_ogg([b"TITLE=x"])
        out = bytearray(oggwrite.rewrite_headers(data, 1, 2))
        out[-5] ^= 0xFF                                        # a changed audio byte
        with self.assertRaises(oggwrite.OggWriteError):
            oggwrite.verify_written(data, bytes(out), 1, 2)
        good = oggwrite.rewrite_headers(data, 1, 2)
        with self.assertRaises(oggwrite.OggWriteError):        # the tags are not the ones asked for
            oggwrite.verify_written(data, good, 5, 6)

    def test_write_loop_tags_leaves_the_source_alone(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "a.ogg", Path(d) / "b.ogg"
            shutil.copy(DATA / "loop_tagged.ogg", src)
            before = src.read_bytes()
            oggwrite.write_loop_tags(src, dst, 1000, 5000)
            self.assertEqual(src.read_bytes(), before)
            tags = oggmeta.loop_tags(oggmeta.read_ogg_info(dst))
            self.assertEqual((tags.start, tags.length), (1000, 5000))

    @needs_numpy
    def test_decoded_audio_is_identical(self):
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg is not installed")
        try:
            import soundfile
        except ImportError:
            self.skipTest("soundfile is not installed")
        with tempfile.TemporaryDirectory() as d:
            dst = Path(d) / "b.ogg"
            oggwrite.write_loop_tags(DATA / "loop_tagged.ogg", dst, 777, 4444)
            a, ra = soundfile.read(str(DATA / "loop_tagged.ogg"))
            b, rb = soundfile.read(str(dst))
            self.assertEqual(ra, rb)
            np.testing.assert_array_equal(a, b)


# --------------------------------------------------------------------------
class TestLoopEdit(unittest.TestCase):
    def test_parse_position(self):
        p = loopedit.parse_position
        self.assertEqual(p("132300", 44100), 132300)
        self.assertEqual(p(" 3 s ", 44100), 132300)
        self.assertEqual(p("3.5", 44100), 154350)
        self.assertEqual(p("3,5s", 44100), 154350)
        self.assertEqual(p("1:23.5", 44100), 3682350)
        self.assertEqual(p("0:03", 44100), 132300)
        self.assertEqual(p("1:02:03", 48000), (3723) * 48000)
        self.assertEqual(p("0.00001", 44100), 0)               # rounds to the nearest sample
        self.assertEqual(p("0.5", 22050), 11025)

    def test_parse_position_errors(self):
        for bad in ("", "abc", "-1", "-1.5s", "1:", ":5", "1:2:3:4", "1e5s", "1:-5"):
            with self.subTest(bad):
                with self.assertRaises(ValueError) as cm:
                    loopedit.parse_position(bad, 44100)
                self.assertTrue(str(cm.exception))
        with self.assertRaises(ValueError):
            loopedit.parse_position("5", 0)

    @needs_numpy
    def test_snap_finds_the_nearest_rising_crossing(self):
        n = 44100
        t = np.arange(n) / 44100.0
        sine = np.sin(2 * np.pi * 100 * t).astype(np.float32)[:, None]       # period 441 samples
        for pos in (1000, 5000, 20000, 33333):
            k = loopedit.snap_to_zero_crossing(sine, pos, 441)
            self.assertLessEqual(abs(k - pos), 441 // 2 + 1)
            self.assertLess(sine[k - 1, 0], 0.0 + 1e-6)                        # below zero before
            self.assertGreaterEqual(sine[k, 0], 0.0)                           # zero or above at k

    @needs_numpy
    def test_snap_edge_cases(self):
        s = np.ones((1000, 2), np.float32)                                     # never crosses zero
        self.assertEqual(loopedit.snap_to_zero_crossing(s, 500, 100), 500)
        self.assertEqual(loopedit.snap_to_zero_crossing(s, 500, 0), 500)
        self.assertEqual(loopedit.snap_to_zero_crossing(np.zeros((1, 1), np.float32), 0, 10), 0)
        x = np.zeros((100, 1), np.float32)
        x[:50] = -1.0
        self.assertEqual(loopedit.snap_to_zero_crossing(x, 30, 40), 50)        # the only crossing
        self.assertEqual(loopedit.snap_to_zero_crossing(x, 99, 10), 99)        # out of range
        x2 = -x                                                                 # falling only
        self.assertEqual(loopedit.snap_to_zero_crossing(x2, 30, 40, rising=True), 30)
        self.assertEqual(loopedit.snap_to_zero_crossing(x2, 30, 40, rising=False), 50)

    @needs_numpy
    def test_snap_averages_channels(self):
        s = np.zeros((100, 2), np.float32)
        s[:40, 0], s[:40, 1] = -1.0, -0.5          # both negative, then both zero
        self.assertEqual(loopedit.snap_to_zero_crossing(s, 45, 20), 40)


# --------------------------------------------------------------------------
class TestLoopWrite(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.game = fixture.build(self.tmp / "g")
        self.ogg = self.game / "audio" / "bgm" / "Theme.ogg"
        shutil.copy(DATA / "loop_tagged.ogg", self.ogg)       # a real Ogg Vorbis file
        self.original = self.ogg.read_bytes()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_save_then_undo(self):
        log = []
        op = loopwrite.save_loop_tags(self.game, self.ogg, 1234, 5678, log.append)
        tags = oggmeta.loop_tags(oggmeta.read_ogg_info(self.ogg))
        self.assertEqual((tags.start, tags.length), (1234, 5678))
        eng = enginetags.read_engine_tags_from_file(self.ogg)
        self.assertEqual((eng.loop_start, eng.loop_length), (1234, 5678))
        self.assertFalse(list(self.ogg.parent.glob("*.loop_tmp")))
        ev = history.last_undoable(self.game)
        self.assertEqual((ev["id"], ev["op"], ev["file"]), (op, "loop_tags", "audio/bgm/Theme.ogg"))
        self.assertEqual(rename_engine.describe_last_undoable(self.game), "loop tags of Theme.ogg")
        self.assertTrue(rename_engine.undo_last(self.game, log.append))
        self.assertEqual(self.ogg.read_bytes(), self.original)
        self.assertIsNone(history.last_undoable(self.game))

    def test_undo_refuses_when_the_file_changed_afterwards(self):
        loopwrite.save_loop_tags(self.game, self.ogg, 1, 2, lambda *_: None)
        loopwrite.save_loop_tags(self.game, self.ogg, 3, 4, lambda *_: None)
        self.assertTrue(rename_engine.undo_last(self.game, lambda *_: None))     # back to 1, 2
        tags = oggmeta.loop_tags(oggmeta.read_ogg_info(self.ogg))
        self.assertEqual((tags.start, tags.length), (1, 2))
        with open(self.ogg, "ab") as f:                                          # edited elsewhere
            f.write(b"x")
        msgs = []
        self.assertFalse(rename_engine.undo_last(self.game, msgs.append))
        self.assertTrue(any("CANNOT UNDO" in m for m in msgs))

    def test_a_failed_save_changes_nothing(self):
        self.ogg.write_bytes((DATA / "big_comment.ogg").read_bytes())
        before = self.ogg.read_bytes()
        with self.assertRaises(oggwrite.OggWriteError):
            loopwrite.save_loop_tags(self.game, self.ogg, 1, 2, lambda *_: None)
        self.assertEqual(self.ogg.read_bytes(), before)
        self.assertEqual(history.read_history(self.game), [])
        self.assertFalse(list(self.ogg.parent.glob("*.loop_tmp")))
        backups = self.game / ".asset_tools" / "backups"
        self.assertFalse(backups.exists() and any(backups.iterdir()))

    def test_files_outside_the_project_are_refused(self):
        other = self.tmp / "elsewhere.ogg"
        shutil.copy(DATA / "loop_tagged.ogg", other)
        with self.assertRaises(oggwrite.OggWriteError):
            loopwrite.save_loop_tags(self.game, other, 1, 2, lambda *_: None)
        self.assertEqual(other.read_bytes(), (DATA / "loop_tagged.ogg").read_bytes())

    def test_removing_the_loop_can_be_undone_too(self):
        loopwrite.save_loop_tags(self.game, self.ogg, None, None, lambda *_: None)
        eng = enginetags.read_engine_tags_from_file(self.ogg)
        self.assertEqual((eng.loop_start, eng.loop_length), (0, 0))
        self.assertTrue(rename_engine.undo_last(self.game, lambda *_: None))
        self.assertEqual(self.ogg.read_bytes(), self.original)


# --------------------------------------------------------------------------
class TestBeatGrid(unittest.TestCase):
    G = beatgrid.Grid(120.0, 1000, 4)                       # a beat every 22050 frames at 44100 Hz

    def test_lengths(self):
        self.assertEqual(self.G.beat_length(44100), 22050.0)
        self.assertEqual(self.G.bar_length(44100), 88200.0)
        self.assertEqual(beatgrid.Grid(100, 0, 3).bar_length(48000), 86400.0)

    def test_beats_in_range(self):
        beats = beatgrid.beats_in_range(self.G, 44100, 0, 100000)
        self.assertEqual(beats, [(1000, True), (23050, False), (45100, False), (67150, False), (89200, True)])
        self.assertEqual(beatgrid.beats_in_range(self.G, 44100, 1001, 23050), [])        # end is exclusive
        self.assertEqual(beatgrid.beats_in_range(self.G, 44100, 5, 5), [])
        before = beatgrid.beats_in_range(beatgrid.Grid(120, 50000, 4), 44100, 0, 50000)   # runs backwards too
        self.assertEqual(before, [(5900, False), (27950, False)])

    def test_downbeat_pattern_with_negative_beats(self):
        g = beatgrid.Grid(120, 100000, 4)
        beats = beatgrid.beats_in_range(g, 44100, 0, 100001)
        self.assertEqual(beats, [(11800, True), (33850, False), (55900, False), (77950, False), (100000, True)])

    def test_nearest_beat_and_bar(self):
        self.assertEqual(beatgrid.nearest_beat(self.G, 44100, 30000), 23050)
        self.assertEqual(beatgrid.nearest_beat(self.G, 44100, 40000), 45100)
        self.assertEqual(beatgrid.nearest_beat(self.G, 44100, 40000, per_bar=True), 1000)
        self.assertEqual(beatgrid.nearest_beat(self.G, 44100, 60000, per_bar=True), 89200)
        self.assertEqual(beatgrid.nearest_beat(beatgrid.Grid(120, 30000, 4), 44100, 5), 7950)
        self.assertEqual(beatgrid.nearest_beat(beatgrid.Grid(120, 100, 4), 44100, 0), 100)   # never before 0

    def test_bars_and_tempo(self):
        self.assertEqual(beatgrid.bars_to_frames(self.G, 44100, 8), 705600)
        self.assertEqual(beatgrid.bars_to_frames(self.G, 44100, 0.5), 44100)
        self.assertAlmostEqual(beatgrid.frames_to_bars(self.G, 44100, 176400), 2.0)
        self.assertAlmostEqual(beatgrid.bpm_from_loop(705600, 44100, 8, 4), 120.0)
        self.assertAlmostEqual(beatgrid.bpm_from_loop(1323000, 44100, 8, 4), 64.0)
        with self.assertRaises(beatgrid.GridError):
            beatgrid.bpm_from_loop(0, 44100, 8)

    def test_bad_values(self):
        for args in ((0, 0, 4), (500, 0, 4), (float("nan"), 0, 4), (120, -1, 4), (120, 0, 0), (120, 0, 17)):
            with self.subTest(args):
                with self.assertRaises(beatgrid.GridError):
                    beatgrid.Grid(*args)

    def test_no_drift_over_a_long_song(self):
        g = beatgrid.Grid(93.7, 12345, 4)                     # a tempo that is not a whole number of frames
        k = 5000
        exact = g.offset + k * 60.0 * 44100 / 93.7
        self.assertAlmostEqual(g.beat_frame(44100, k), exact, places=3)
        beats = beatgrid.beats_in_range(g, 44100, exact - 10, exact + 10)
        self.assertEqual(len(beats), 1)
        self.assertLessEqual(abs(beats[0][0] - exact), 0.5)


class TestGridStore(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_round_trip_and_forget(self):
        self.assertIsNone(gridstore.load_grid(self.tmp, "audio/bgm/A.ogg"))
        g = beatgrid.Grid(128.5, 22050, 3)
        gridstore.save_grid(self.tmp, "audio/bgm/A.ogg", g)
        self.assertEqual(gridstore.load_grid(self.tmp, "audio/bgm/A.ogg"), g)
        self.assertIsNone(gridstore.load_grid(self.tmp, "audio/bgm/B.ogg"))
        gridstore.save_grid(self.tmp, "audio/bgm/B.ogg", beatgrid.Grid(90, 0, 4))
        gridstore.save_grid(self.tmp, "audio/bgm/A.ogg", None)
        self.assertIsNone(gridstore.load_grid(self.tmp, "audio/bgm/A.ogg"))
        self.assertEqual(gridstore.load_grid(self.tmp, "audio/bgm/B.ogg").bpm, 90)
        data = json.loads(gridstore.store_path(self.tmp).read_text(encoding="utf-8"))
        self.assertEqual((data["file_type"], data["schema_version"], data["min_reader_version"]),
                         (gridstore.FILE_TYPE, 1, 1))

    def test_unknown_fields_are_kept(self):
        p = gridstore.store_path(self.tmp)
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"file_type": gridstore.FILE_TYPE, "schema_version": 1, "min_reader_version": 1,
                                 "future": {"x": 1},
                                 "grids": {"audio/bgm/A.ogg": {"bpm": 100, "offset": 5, "note": "intro"}}}), encoding="utf-8")
        gridstore.save_grid(self.tmp, "audio/bgm/A.ogg", beatgrid.Grid(110, 6, 4))
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["future"], {"x": 1})
        self.assertEqual(data["grids"]["audio/bgm/A.ogg"]["note"], "intro")
        self.assertEqual(data["grids"]["audio/bgm/A.ogg"]["bpm"], 110)

    def test_newer_or_damaged_files_are_never_overwritten(self):
        p = gridstore.store_path(self.tmp)
        p.parent.mkdir(parents=True)
        for text in ('{"file_type": "%s", "schema_version": 9, "min_reader_version": 9, "grids": {}}' % gridstore.FILE_TYPE,
                     "not json at all", '{"file_type": "other", "grids": {}}', "[]"):
            with self.subTest(text[:20]):
                p.write_text(text, encoding="utf-8")
                with self.assertRaises(gridstore.GridStoreError):
                    gridstore.load_grid(self.tmp, "a")
                with self.assertRaises(gridstore.GridStoreError):
                    gridstore.save_grid(self.tmp, "a", beatgrid.Grid(100, 0, 4))
                self.assertEqual(p.read_text(encoding="utf-8"), text)

    def test_a_bad_entry_is_ignored(self):
        p = gridstore.store_path(self.tmp)
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps({"file_type": gridstore.FILE_TYPE, "schema_version": 1, "grids": {
            "a": {"bpm": "fast", "offset": 1}, "b": {"bpm": 1000, "offset": 0}, "c": 5}}), encoding="utf-8")
        for key in "abc":
            self.assertIsNone(gridstore.load_grid(self.tmp, key))


@needs_numpy
class TestMetronome(unittest.TestCase):
    def test_positions_match_render(self):
        n = 1000
        samples = np.arange(n, dtype=np.float32)[:, None]
        for pos, count, ls, le in [(0, 300, 0, None), (950, 300, 0, None), (100, 700, 200, 400),
                                   (350, 50, 200, 400), (399, 5, 200, 400), (0, 2500, 100, 900), (500, 10, 0, 500)]:
            with self.subTest(pos=pos, count=count, ls=ls, le=le):
                chunk, _ = loopplayback.render(samples, pos, count, ls, le)
                got = loopplayback.positions(pos, count, ls, le, n)
                np.testing.assert_array_equal(got, chunk[:, 0].astype(np.int64))

    def clicks(self, grid, positions, rate=44100, volume=1.0):
        m = metronome.Metronome(grid, rate, volume)
        chunk = np.zeros((len(positions), 2), np.float32)
        m.mix_into(chunk, positions)
        return chunk

    @staticmethod
    def click_starts(chunk):
        """Indices where a click begins (a click is a burst; its sine crosses zero inside it)."""
        nz = np.flatnonzero(np.abs(chunk[:, 0]) > 1e-6)
        if len(nz) == 0:
            return []
        return [int(nz[0])] + [int(x) for x, gap in zip(nz[1:], np.diff(nz)) if gap > 100]

    def test_clicks_fall_on_the_beats(self):
        g = beatgrid.Grid(120, 1000, 4)
        chunk = self.clicks(g, np.arange(100000))
        starts = self.click_starts(chunk)
        self.assertEqual(len(starts), 5)
        for got, want in zip(starts, [1000, 23050, 45100, 67150, 89200]):
            self.assertLessEqual(abs(got - want), 3)
        np.testing.assert_array_equal(chunk[:, 0], chunk[:, 1])               # both channels

    def test_first_beat_of_a_bar_is_louder(self):
        g = beatgrid.Grid(120, 0, 4)
        chunk = self.clicks(g, np.arange(4 * 22050))
        peaks = [float(np.abs(chunk[i * 22050:(i + 1) * 22050]).max()) for i in range(4)]
        self.assertGreater(peaks[0], peaks[1])
        self.assertAlmostEqual(peaks[1], peaks[2], places=5)

    def test_clicks_follow_the_loop_jump(self):
        g = beatgrid.Grid(120, 0, 4)                                          # beats every 22050
        pos = loopplayback.positions(40000, 60000, 22050, 66150, 100000)       # loops 22050..66150
        chunk = self.clicks(g, pos)
        starts = self.click_starts(chunk)
        got = [int(pos[i]) for i in starts]
        for g_, want in zip(got, [44100, 22050, 44100]):                       # a click on every pass
            self.assertLessEqual(abs(g_ - want), 3)
        self.assertEqual(len(got), 3)
        self.assertEqual(len(pos), 60000)

    def test_off_and_silent_do_nothing(self):
        g = beatgrid.Grid(120, 0, 4)
        m = metronome.Metronome(g, 44100, 0.5)
        chunk = np.zeros((100, 1), np.float32)
        m.enabled = False
        m.mix_into(chunk, np.arange(100))
        self.assertEqual(float(np.abs(chunk).max()), 0.0)
        m.enabled, m.volume = True, 0.0
        m.mix_into(chunk, np.arange(100))
        self.assertEqual(float(np.abs(chunk).max()), 0.0)
        m.volume = 0.5
        m.mix_into(chunk, np.zeros(0, np.int64))                              # an empty chunk is fine

    def test_clicks_are_added_to_the_music(self):
        g = beatgrid.Grid(120, 0, 4)
        m = metronome.Metronome(g, 44100, 1.0)
        chunk = np.full((50, 1), 0.25, np.float32)
        m.mix_into(chunk, np.arange(50))
        self.assertNotEqual(float(chunk[10, 0]), 0.25)
        self.assertEqual(float(chunk[0, 0]), 0.25)                            # the click starts silent


# --------------------------------------------------------------------------
class TestLoopMath(unittest.TestCase):
    def view(self, start, length, total=1000):
        """A file whose tags are read the same way by the game and by the Vorbis rules."""
        eng = enginetags.EngineTags(44100, start or 0, length or 0)
        return loopmath.resolve_loop(eng, total, oggmeta.LoopTags(start, length, ()))

    def test_complete(self):
        v = self.view(100, 300)
        self.assertEqual((v.start, v.end, v.length, v.status), (100, 400, 300, loopmath.COMPLETE))
        self.assertEqual(v.notes, ())

    def test_seam_view_timeline(self):
        v = self.view(100, 300, total=2000)                   # loop 100..400 in a file of 2000
        self.assertEqual(loopmath.seam_source(v, 399), 399)
        self.assertEqual(loopmath.seam_source(v, 400), 100)   # the first sample after the jump
        self.assertEqual(loopmath.seam_source(v, 450), 150)
        self.assertEqual(loopmath.seam_tail(v, 44100), 300)   # a short loop: its whole length
        self.assertEqual(loopmath.seam_extent(v, 44100), 700)  # the real outro is not part of it

    def test_seam_view_tail_is_capped_and_end_of_file_works(self):
        v = self.view(0, 44100 * 100, total=44100 * 100)      # a loop that ends exactly at the file end
        self.assertEqual(loopmath.seam_tail(v, 44100), int(loopmath.SEAM_TAIL_SECONDS * 44100))
        self.assertGreater(loopmath.seam_extent(v, 44100), 44100 * 100)

    def test_seam_window_is_centred_on_the_jump(self):
        v = self.view(100, 300, total=2000)
        first, n = loopmath.seam_window(v, 100, seconds=2.0)
        self.assertEqual((first, n), (400 - 200, 400))

    def test_end_exactly_at_file_end_is_fine(self):
        self.assertEqual(self.view(200, 800).status, loopmath.COMPLETE)

    def test_no_tags_loops_the_whole_file(self):
        v = self.view(None, None)
        self.assertEqual((v.start, v.end, v.status), (0, 1000, loopmath.NONE))

    def test_start_only_is_ignored_by_the_game(self):
        v = self.view(250, None)
        self.assertEqual((v.start, v.end, v.status), (0, 1000, loopmath.START_ONLY))
        self.assertTrue(v.notes)

    def test_length_only_starts_at_zero(self):
        v = self.view(None, 400)
        self.assertEqual((v.start, v.end, v.status), (0, 400, loopmath.LENGTH_ONLY))

    def test_values_that_do_not_fit(self):
        v = self.view(5000, 10)
        self.assertEqual((v.start, v.end, v.status), (0, 1000, loopmath.INVALID))
        v = self.view(900, 500)                      # ends after the file: shown until the end
        self.assertEqual((v.start, v.end, v.status), (900, 1000, loopmath.INVALID))
        v = self.view(1000, 5)                       # start exactly at the end: nothing to loop
        self.assertEqual(v.status, loopmath.INVALID)

    def test_negative_start_is_invalid(self):
        v = loopmath.resolve_loop(enginetags.EngineTags(44100, -5, 100), 1000)
        self.assertEqual((v.start, v.end, v.status), (0, 1000, loopmath.INVALID))

    def test_game_and_standard_disagree(self):
        eng = enginetags.EngineTags(44100, 0, 0)     # the game finds nothing...
        v = loopmath.resolve_loop(eng, 1000, oggmeta.LoopTags(100, 300, ()))   # ...the file has tags
        self.assertEqual((v.start, v.end, v.status), (0, 1000, loopmath.NONE))
        self.assertIn("does not find LOOPSTART", " ".join(v.notes))
        eng = enginetags.EngineTags(44100, 1000, 300)
        v = loopmath.resolve_loop(eng, 5000, oggmeta.LoopTags(100, 300, ()))
        self.assertEqual(v.start, 1000)
        self.assertIn("reads LOOPSTART as 1000", " ".join(v.notes))

    def test_empty_audio(self):
        v = self.view(0, 10, total=0)
        self.assertEqual((v.start, v.end), (0, 0))

    def test_format_time(self):
        self.assertEqual(loopmath.format_time(66150, 44100), "0:01.500")
        self.assertEqual(loopmath.format_time(0, 44100), "0:00.000")
        self.assertEqual(loopmath.format_time(44100 * 125, 44100), "2:05.000")
        self.assertEqual(loopmath.format_time(-22050, 44100), "-0:00.500")
        self.assertEqual(loopmath.format_time(5, 0), "0:00.000")

    def test_format_time_with_a_huge_value_does_not_overflow(self):
        self.assertIn(":", loopmath.format_time(10 ** 400, 44100))

    def test_seconds(self):
        self.assertAlmostEqual(loopmath.frames_to_seconds(132300, 44100), 3.0)
        self.assertEqual(loopmath.frames_to_seconds(5, 0), 0.0)

    def test_seam_start(self):
        v = self.view(100, 300)
        self.assertEqual(loopmath.seam_start(v, 100, 1.0), 300)
        self.assertEqual(loopmath.seam_start(v, 44100), 0)           # never before the start

    def test_tick_step(self):
        last = 0
        for span in (0.001, 0.05, 1, 10, 100, 1000, 3600):      # up to an hour of audio
            step = loopmath.nice_tick_seconds(span, 900)
            self.assertGreaterEqual(step * 900 / span, 90 - 1e-9)
            self.assertGreaterEqual(step, last)
            last = step
        self.assertEqual(loopmath.nice_tick_seconds(0, 900), 1.0)


# --------------------------------------------------------------------------
@needs_numpy
class TestWaveform(unittest.TestCase):
    def brute(self, s, start, end, width):
        n = s.shape[0]
        spp = (end - start) / width
        f, g = s.min(axis=1), s.max(axis=1)
        lo = np.zeros(width, np.float32)
        hi = np.zeros(width, np.float32)
        edges = start + spp * np.arange(width + 1)
        for i in range(width):
            if spp < 1:
                a = int(np.floor(edges[i]))
                if 0 <= a < n:
                    lo[i], hi[i] = f[a], g[a]
            else:
                a = max(0, int(np.floor(edges[i])))
                b = min(n, int(np.floor(edges[i + 1])))
                if b > a:
                    lo[i], hi[i] = f[a:b].min(), g[a:b].max()
        return lo, hi

    def test_fine_zoom_matches_brute_force_exactly(self):
        rng = np.random.default_rng(1)
        for n, ch in [(1000, 1), (50000, 2), (7, 1), (64, 2), (65, 1)]:
            s = rng.standard_normal((n, ch)).astype(np.float32)
            pyr = waveform.build_pyramid(s)
            for start, end, width in [(0, n, 800), (0, n, 3), (n * .25, n * .5, 500), (-100, n + 100, 400),
                                      (n - 50, n + 50, 300), (10, 30, 200), (n * .5, n * .5 + 40, 640),
                                      (-500, -10, 100), (n + 5, n + 500, 100), (0, n, 1)]:
                if (end - start) / width >= waveform.BASE:
                    continue                      # coarse levels are checked below
                lo, hi = waveform.peaks(pyr, start, end, width)
                bl, bh = self.brute(s, start, end, width)
                with self.subTest(n=n, ch=ch, start=start, end=end, width=width):
                    np.testing.assert_array_equal(lo, bl)
                    np.testing.assert_array_equal(hi, bh)

    def test_coarse_levels_keep_peaks(self):
        n = 400_000
        s = np.zeros((n, 2), np.float32)
        s[123_456] = (1.0, 0.5)
        s[300_001] = (-0.9, -1.0)
        pyr = waveform.build_pyramid(s)
        self.assertGreater(len(pyr.sizes), 3)
        lo, hi = waveform.peaks(pyr, 0, n, 500)
        self.assertEqual(hi.max(), 1.0)
        self.assertEqual(lo.min(), -1.0)
        self.assertFalse(np.isnan(lo).any() or np.isnan(hi).any())
        col = int(np.argmax(hi))                       # the spike is in (or next to) the right column
        self.assertLessEqual(abs(col - 123_456 * 500 // n), 1)

    def test_spike_in_the_last_partial_bucket_is_drawn(self):
        s = np.zeros((1000, 1), np.float32)
        s[999] = 1.0
        pyr = waveform.build_pyramid(s)
        lo, hi = waveform.peaks(pyr, 0, 1000, 10)            # 100 samples per column: level of 64
        self.assertEqual(hi[-1], 1.0)
        self.assertEqual(hi[:-1].max(), 0.0)

    def test_repaint_only_folds_what_is_on_screen(self):
        s = np.random.default_rng(2).standard_normal((200_000, 2)).astype(np.float32)
        pyr = waveform.build_pyramid(s)
        calls = []
        real = waveform._folded
        waveform._folded = lambda p, a=0, b=None: (calls.append((a, b)), real(p, a, b))[1]
        try:
            waveform.peaks(pyr, 100_000, 100_400, 100)         # 4 samples per column
            waveform.peaks(pyr, 150_000, 150_050, 100)         # deep zoom
        finally:
            waveform._folded = real
        for a, b in calls:
            self.assertLess(b - a, 1000)

    def test_peaks_outside_audio_are_zero(self):
        s = np.ones((1000, 1), np.float32)
        pyr = waveform.build_pyramid(s)
        lo, hi = waveform.peaks(pyr, -1000, 0, 50)
        self.assertEqual((lo.max(), hi.max()), (0.0, 0.0))
        lo, hi = waveform.peaks(pyr, 0, 2000, 100)
        self.assertEqual(hi[0], 1.0)
        self.assertEqual(hi[-1], 0.0)

    def test_empty_and_mono_1d(self):
        pyr = waveform.build_pyramid(np.zeros((0, 2), np.float32))
        lo, hi = waveform.peaks(pyr, 0, 10, 5)
        self.assertEqual(lo.tolist(), [0.0] * 5)
        pyr = waveform.build_pyramid(np.arange(100, dtype=np.float32))
        self.assertEqual(pyr.frames, 100)

    def test_samples_in_view(self):
        s = np.arange(20, dtype=np.float32).reshape(10, 2)
        pyr = waveform.build_pyramid(s)
        frames, vals = waveform.samples_in_view(pyr, 2.5, 5.2)
        self.assertEqual(frames.tolist(), [2, 3, 4, 5, 6])
        self.assertEqual(vals.tolist(), [4.5, 6.5, 8.5, 10.5, 12.5])
        frames, vals = waveform.samples_in_view(pyr, 50, 60)
        self.assertEqual(len(frames), 0)


# --------------------------------------------------------------------------
@needs_numpy
class TestLoopPlayback(unittest.TestCase):
    ramp = np.arange(10, dtype=np.float32).reshape(10, 1) if np is not None else None

    def test_jump_is_exact_and_can_fall_in_the_middle_of_a_chunk(self):
        out, pos = loopplayback.render(self.ramp, 0, 25, 3, 7)
        self.assertEqual(out[:, 0].astype(int).tolist(),
                         [0, 1, 2, 3, 4, 5, 6, 3, 4, 5, 6, 3, 4, 5, 6, 3, 4, 5, 6, 3, 4, 5, 6, 3, 4])
        self.assertEqual(pos, 5)

    def test_chunks_join_without_a_gap(self):
        whole, _ = loopplayback.render(self.ramp, 0, 40, 2, 9)
        pos, parts = 0, []
        for n in (1, 6, 2, 11, 7, 13):
            chunk, pos = loopplayback.render(self.ramp, pos, n, 2, 9)
            parts.append(chunk)
        np.testing.assert_array_equal(np.concatenate(parts), whole)

    def test_play_once_stops_at_the_end(self):
        out, pos = loopplayback.render(self.ramp, 6, 10, 0, None)
        self.assertEqual(out[:, 0].astype(int).tolist(), [6, 7, 8, 9])
        self.assertEqual(pos, 10)
        out, pos = loopplayback.render(self.ramp, pos, 10, 0, None)
        self.assertEqual(len(out), 0)

    def test_start_after_the_loop_end_goes_back_to_the_loop(self):
        out, pos = loopplayback.render(self.ramp, 8, 3, 2, 6)
        self.assertEqual(out[:, 0].astype(int).tolist(), [2, 3, 4])

    def test_whole_file_loop(self):
        out, pos = loopplayback.render(self.ramp, 8, 5, 0, 10)
        self.assertEqual(out[:, 0].astype(int).tolist(), [8, 9, 0, 1, 2])

    def test_advance_matches_render(self):
        rng = np.random.default_rng(3)
        for _ in range(200):
            total = int(rng.integers(5, 40))
            s = np.arange(total, dtype=np.float32).reshape(total, 1)
            ls = int(rng.integers(0, total - 1))
            le = int(rng.integers(ls + 1, total + 1))
            pos = int(rng.integers(0, total))
            k = int(rng.integers(0, 200))
            _, new_pos = loopplayback.render(s, pos, k, ls, le)
            self.assertEqual(loopplayback.advance(pos, k, total, ls, le), new_pos,
                             (total, ls, le, pos, k))
        self.assertEqual(loopplayback.advance(3, 100, 10, 0, None), 10)

    def test_bad_loop_is_refused(self):
        for bad in [(5, 5), (6, 5), (0, 11), (-1, 4)]:
            with self.subTest(bad), self.assertRaises(ValueError):
                loopplayback.render(self.ramp, 0, 4, *bad)

    def test_pcm16(self):
        data = np.array([[0.0, 1.0], [-1.0, 2.0], [0.5, -2.0]], dtype=np.float32)
        out = np.frombuffer(loopplayback.to_pcm16(data), dtype="<i2")
        self.assertEqual(out.tolist(), [0, 32767, -32767, 32767, 16383, -32768])


# --------------------------------------------------------------------------
class TestAudioDecode(unittest.TestCase):
    def setUp(self):
        self._saved = sys.modules.get("soundfile", "absent")

    def tearDown(self):
        if self._saved == "absent":
            sys.modules.pop("soundfile", None)
        else:
            sys.modules["soundfile"] = self._saved

    def fake_soundfile(self, reader):
        mod = types.ModuleType("soundfile")
        mod.__spec__ = importlib.machinery.ModuleSpec("soundfile", None)
        mod.read = reader
        sys.modules["soundfile"] = mod

    def test_missing_package_gives_install_instructions(self):
        sys.modules["soundfile"] = None                     # makes `import soundfile` fail
        self.assertIn("soundfile", audiodecode.missing_dependencies())
        with self.assertRaises(audiodecode.DecodeError) as cm:
            audiodecode.decode("x.ogg")
        self.assertIn(audiodecode.INSTALL_COMMAND, str(cm.exception))

    @needs_numpy
    def test_decode_shapes_and_extra_channels(self):
        seen = {}

        def reader(path, dtype, always_2d):
            seen.update(path=path, dtype=dtype, always_2d=always_2d)
            return np.zeros((50, 6), dtype=np.float32)[:, ::1], 48000
        self.fake_soundfile(reader)
        self.assertEqual(audiodecode.missing_dependencies(), [])
        got = audiodecode.decode(Path("a.ogg"))
        self.assertEqual((got.frames, got.channels, got.sample_rate, got.dropped_channels),
                         (50, 2, 48000, 4))
        self.assertEqual(got.samples.dtype, np.float32)
        self.assertTrue(got.samples.flags["C_CONTIGUOUS"])
        self.assertEqual((seen["dtype"], seen["always_2d"]), ("float32", True))

    @needs_numpy
    def test_decoder_errors_become_plain_messages(self):
        def reader(path, dtype, always_2d):
            raise RuntimeError("Error opening 'a.ogg': Format not recognised.")
        self.fake_soundfile(reader)
        with self.assertRaises(audiodecode.DecodeError) as cm:
            audiodecode.decode("a.ogg")
        self.assertIn("could not be read", str(cm.exception))

    @needs_numpy
    def test_real_decoder_agrees_with_ffmpeg(self):
        """Only runs where soundfile and ffmpeg are both installed."""
        sys.modules.pop("soundfile", None)
        if audiodecode.missing_dependencies() or not shutil.which("ffmpeg"):
            self.skipTest("soundfile or ffmpeg not installed")
        f = DATA / "loop_tagged.ogg"
        got = audiodecode.decode(f)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "f32le", "-"],
                             capture_output=True, check=True).stdout
        ref = np.frombuffer(raw, dtype="<f4").reshape(-1, got.channels)
        self.assertEqual(got.sample_rate, 44100)
        self.assertEqual(got.frames, ref.shape[0])
        self.assertLess(float(np.abs(got.samples - ref).max()), 1e-3)


def _pattern_song(rate=22050):
    """3 s of intro, a 4 s pattern four times, 2 s of outro. Returns (song, rate)."""
    rng = np.random.default_rng(1)
    pat = np.zeros(4 * rate)
    for k, f in enumerate([220, 277, 330, 440, 330, 277, 247, 196]):
        s0 = int(k * 0.5 * rate)
        seg = np.arange(int(0.5 * rate)) / rate
        pat[s0:s0 + len(seg)] += np.sin(2 * np.pi * f * seg) * np.exp(-seg * 4) + 0.3 * np.sin(4 * np.pi * f * seg) * np.exp(-seg * 6)
    t = np.arange(3 * rate) / rate
    intro = rng.normal(0, 0.05, 3 * rate) + 0.3 * np.sin(2 * np.pi * 120 * t)
    outro = rng.normal(0, 0.05, 2 * rate)
    return np.concatenate([intro, np.tile(pat, 4), outro]).astype(np.float32), rate


@needs_numpy
class TestLoopFind(unittest.TestCase):
    def test_finds_the_repeating_pattern(self):
        song, rate = _pattern_song()
        res = loopfind.find_loops(song, rate, min_length=3.0)
        self.assertTrue(res)
        top = res[0]
        self.assertAlmostEqual((top.length / rate) % 4.0 or 4.0, 4.0, delta=0.02)
        self.assertGreaterEqual(top.start, 3 * rate - rate // 2)
        self.assertLessEqual(top.end, 19 * rate + rate // 2)
        self.assertGreater(top.seam, 0.9)
        self.assertGreater(top.score, 0.9)

    def test_results_are_sane_and_sorted(self):
        song, rate = _pattern_song()
        res = loopfind.find_loops(song, rate, min_length=3.0, count=5)
        self.assertLessEqual(len(res), 5)
        for c in res:
            self.assertTrue(0 <= c.start < c.end <= len(song))
            self.assertGreaterEqual(c.length, 3.0 * rate * 0.9)
        keys = [0.5 * c.score + 0.5 * c.seam for c in res]
        self.assertEqual(keys, sorted(keys, reverse=True))

    def test_fixed_start_keeps_the_start(self):
        song, rate = _pattern_song()
        res = loopfind.find_loops(song, rate, min_length=3.0, start_range=(int(6.9 * rate), int(7.1 * rate)))
        self.assertTrue(res)
        for c in res:
            self.assertAlmostEqual(c.start / rate, 7.0, delta=0.2)

    def test_fixed_end_keeps_the_end(self):
        song, rate = _pattern_song()
        res = loopfind.find_loops(song, rate, min_length=3.0, end_range=(int(14.9 * rate), int(15.1 * rate)))
        self.assertTrue(res)
        for c in res:
            self.assertAlmostEqual(c.end / rate, 15.0, delta=0.2)

    def test_cancel_returns_nothing(self):
        song, rate = _pattern_song()
        self.assertEqual(loopfind.find_loops(song, rate, cancel=lambda: True), [])

    def test_short_and_silent_input(self):
        self.assertEqual(loopfind.find_loops(np.zeros(5000, np.float32), 22050), [])
        self.assertEqual(loopfind.find_loops(np.zeros(22050 * 30, np.float32), 22050), [])

    def test_stereo_is_accepted(self):
        song, rate = _pattern_song()
        st = np.stack([song, song * 0.5], axis=1)
        res = loopfind.find_loops(st, rate, min_length=3.0)
        self.assertTrue(res)
        self.assertGreater(res[0].seam, 0.9)


@needs_numpy
class TestPlaybackRate(unittest.TestCase):
    def ramp(self, n=1000, ch=2):
        return np.tile(np.arange(n, dtype=np.float32)[:, None], (1, ch))

    def test_rate_one_equals_the_plain_render(self):
        s = self.ramp()
        for loop in ((200, 700), (0, 1000), None):
            ls, le = loop if loop else (0, None)
            pos_a, pos_b, out_a, out_b = 150, 150.0, [], []
            for _ in range(6):                                  # several chunks, across the jump
                a, pos_a = _lp.render(s, pos_a, 300, ls, le)
                b, pos_b, _src = _lp.render_rate(s, pos_b, 300, ls, le, 1.0)
                out_a.append(a)
                out_b.append(b)
                self.assertEqual(pos_a, int(pos_b))
            self.assertTrue(np.allclose(np.concatenate(out_a), np.concatenate(out_b)))

    def test_double_rate_steps_by_two(self):
        s = self.ramp()
        chunk, pos, src = _lp.render_rate(s, 10.0, 5, 0, None, 2.0)
        self.assertEqual(chunk[:, 0].tolist(), [10.0, 12.0, 14.0, 16.0, 18.0])
        self.assertEqual(pos, 20.0)
        self.assertEqual(src.tolist(), [10.0, 12.0, 14.0, 16.0, 18.0])

    def test_half_rate_interpolates(self):
        s = self.ramp()
        chunk, pos, _src = _lp.render_rate(s, 10.0, 4, 0, None, 0.5)
        self.assertTrue(np.allclose(chunk[:, 0], [10.0, 10.5, 11.0, 11.5]))
        self.assertAlmostEqual(pos, 12.0)

    def test_play_once_stops_at_the_end(self):
        s = self.ramp(100)
        chunk, pos, _src = _lp.render_rate(s, 90.0, 50, 0, None, 1.5)
        self.assertLess(len(chunk), 50)
        self.assertLessEqual(float(chunk[-1, 0]), 99.0)
        empty, _p, _s = _lp.render_rate(s, 99.5, 10, 0, None, 1.5)
        self.assertEqual(len(empty), 0)

    def test_loop_jump_is_exact_at_any_rate(self):
        s = self.ramp(1000)
        chunk, pos, src = _lp.render_rate(s, 690.0, 20, 200, 700, 2.0)    # 690, 692 ... 698, then 200 + (700 - 700)
        self.assertEqual(src[:5].tolist(), [690.0, 692.0, 694.0, 696.0, 698.0])
        self.assertEqual(src[5], 200.0)                                    # the first sample at the end reads the loop start
        self.assertTrue(np.all(src < 700.0) and np.all(src >= 200.0))
        self.assertTrue(200.0 <= pos < 700.0)

    def test_the_sample_after_the_last_one_of_the_loop_is_its_first(self):
        s = self.ramp(1000)
        chunk, _p, _src = _lp.render_rate(s, 698.5, 1, 200, 700, 1.0)      # between 698 and 699: plain interpolation
        self.assertAlmostEqual(float(chunk[0, 0]), 698.5, places=4)
        chunk, _p, _src = _lp.render_rate(s, 699.5, 1, 200, 700, 1.0)      # between 699 and the loop start 200
        self.assertAlmostEqual(float(chunk[0, 0]), (699 + 200) / 2, places=3)

    def test_a_sine_changes_pitch_with_the_rate(self):
        rate = 22050
        t = np.arange(rate * 2) / rate
        s = np.sin(2 * np.pi * 440 * t).astype(np.float32)[:, None]
        for factor in (0.5, 1.5):
            chunk, _p, _src = _lp.render_rate(s, 0.0, rate, 0, None, factor)
            spec = np.abs(np.fft.rfft(chunk[:, 0] * np.hanning(len(chunk))))
            peak = float(np.argmax(spec)) * rate / len(chunk)
            self.assertAlmostEqual(peak, 440 * factor, delta=3.0)

    def test_advance_counts_in_file_samples(self):
        self.assertEqual(_lp.advance(100, 1000, 100000, 0, None, 1.5), 1600)
        self.assertEqual(_lp.advance(100, 1000, 100000, 0, None), 1100)
        self.assertEqual(_lp.advance(0, 1000, 100000, 200, 500, 2.0), 200 + (2000 - 500) % 300)


@needs_numpy
class TestAudioFx(unittest.TestCase):
    def test_pitch_to_rate(self):
        self.assertEqual(audiofx.rate_from_pitch(100), 1.0)
        self.assertEqual(audiofx.rate_from_pitch(150), 1.5)
        self.assertEqual(audiofx.rate_from_pitch(50), 0.5)
        self.assertEqual(audiofx.rate_from_pitch(10), 0.5)      # clamped to MZ's range
        self.assertEqual(audiofx.rate_from_pitch(900), 1.5)

    def test_centre_pan_changes_nothing(self):
        c = np.array([[0.5, -0.25], [0.1, 0.2]], np.float32)
        self.assertTrue(audiofx.apply_pan(c, 0) is c)

    def test_full_left_and_full_right(self):
        c = np.array([[0.5, 0.25], [0.1, 0.2]], np.float32)
        left = audiofx.apply_pan(c, -100)
        self.assertTrue(np.allclose(left[:, 1], 0.0, atol=1e-6))
        self.assertTrue(np.allclose(left[:, 0], c[:, 0] + c[:, 1], atol=1e-6))
        right = audiofx.apply_pan(c, 100)
        self.assertTrue(np.allclose(right[:, 0], 0.0, atol=1e-6))
        self.assertTrue(np.allclose(right[:, 1], c[:, 0] + c[:, 1], atol=1e-6))

    def test_half_way_is_equal_power_and_in_between(self):
        c = np.array([[1.0, 0.0]], np.float32)               # only the left channel
        out = audiofx.apply_pan(c, 50)
        self.assertAlmostEqual(float(out[0, 0]), float(np.cos(np.pi / 4)), places=5)
        self.assertAlmostEqual(float(out[0, 1]), float(np.sin(np.pi / 4)), places=5)

    def test_not_stereo_is_left_alone(self):
        mono = np.ones((4, 1), np.float32)
        self.assertTrue(audiofx.apply_pan(mono, 80) is mono)
        six = np.ones((4, 6), np.float32)
        self.assertTrue(audiofx.apply_pan(six, -80) is six)
        empty = np.zeros((0, 2), np.float32)
        self.assertEqual(len(audiofx.apply_pan(empty, 80)), 0)


@needs_numpy
class TestLongSongs(unittest.TestCase):
    """Memory work for very long songs: the pyramid is built in chunks, the matrix is capped."""

    def test_chunked_pyramid_equals_the_whole_build(self):
        rng = np.random.default_rng(5)
        for frames, ch in ((1, 2), (63, 1), (64, 2), (5000, 2), (3 * waveform.CHUNK + 777, 2)):
            x = rng.normal(size=(frames, ch)).astype("float32")
            pyr = waveform.build_pyramid(x)
            lo, hi = x.min(axis=1), x.max(axis=1)         # the straightforward, all-at-once version
            level_lo, level_hi = waveform._reduce(lo, hi, waveform.BASE)
            self.assertTrue(np.array_equal(pyr.mins[0], level_lo), frames)
            self.assertTrue(np.array_equal(pyr.maxs[0], level_hi), frames)
            self.assertEqual(pyr.sizes[0], waveform.BASE)

    def test_empty_audio_does_not_break_the_pyramid(self):
        pyr = waveform.build_pyramid(np.zeros((0, 2), np.float32))
        self.assertEqual(pyr.frames, 0)

    def test_chunk_is_a_multiple_of_the_bucket(self):
        self.assertEqual(waveform.CHUNK % waveform.BASE, 0)

    def test_coarse_factor(self):
        rate = 44100
        self.assertEqual(loopfind.coarse_factor(rate * 60 * 3, rate), 1)
        self.assertEqual(loopfind.coarse_factor(rate * 60 * 20, rate), 4)
        self.assertEqual(loopfind.coarse_factor(100, rate), 1)

    def test_coarsen_keeps_unit_vectors_and_silence(self):
        f = np.zeros((10, 4), np.float32)
        f[:4, 0] = 1.0
        f[4:8, 1] = 1.0                                    # frames 8, 9 stay silent
        out = loopfind._coarsen(f, 4)
        self.assertEqual(out.shape, (2, 4))
        self.assertAlmostEqual(float(np.linalg.norm(out[0])), 1.0, places=5)
        self.assertEqual(float(np.linalg.norm(loopfind._coarsen(np.zeros((8, 4), np.float32), 4))), 0.0)

    def test_kept_point_range_rounds_inward(self):
        hop = 16384                                        # a 20-minute song at 44.1 kHz
        lo, hi = loopfind._frame_range((439535, 461585), hop, 10000)
        self.assertGreaterEqual(lo * hop, 439535)          # never before the range ...
        self.assertLessEqual(hi * hop, 461585)             # ... nor after it
        self.assertEqual((lo, hi), (27, 28))
        self.assertEqual(loopfind._frame_range((0, 100), hop, 10000), (0, 0))

    def test_a_range_narrower_than_a_frame_still_gets_one(self):
        lo, hi = loopfind._frame_range((20000, 30000), 16384, 10000)   # no frame start lies inside it
        self.assertEqual(lo, hi)
        self.assertEqual(lo, 2)                            # the nearest to its middle (25000 / 16384)
        self.assertEqual(loopfind._frame_range((10**9, 10**9 + 5), 16384, 100), (99, 99))

    def test_a_capped_search_still_finds_the_pattern(self):
        song, rate = _pattern_song()
        old = loopfind.MAX_FRAMES
        loopfind.MAX_FRAMES = 60                           # the 14 s song has ~150 frames: factor 3
        try:
            self.assertGreater(loopfind.coarse_factor(len(song), rate), 1)
            res = loopfind.find_loops(song, rate, min_length=3.0)
        finally:
            loopfind.MAX_FRAMES = old
        self.assertTrue(res)
        top = res[0]
        self.assertAlmostEqual((top.length / rate) % 4.0 or 4.0, 4.0, delta=0.05)
        self.assertGreaterEqual(top.start, 3 * rate - rate // 2)
        self.assertLessEqual(top.end, 19 * rate + rate // 2)


class TestTapTempo(unittest.TestCase):
    def test_steady_taps(self):
        t = taptempo.TapTempo()
        self.assertIsNone(t.tap(0.0))
        self.assertIsNone(t.tap(0.5))                       # two taps are one interval: not enough yet
        self.assertAlmostEqual(t.tap(1.0), 120.0)
        for k in range(3, 10):
            bpm = t.tap(k * 0.5)
        self.assertAlmostEqual(bpm, 120.0)
        self.assertEqual(t.count, 10)

    def test_one_late_tap_hardly_matters(self):
        t = taptempo.TapTempo()
        times = [k * 0.5 for k in range(12)]
        times[6] += 0.06                                    # one tap 60 ms late
        for x in times:
            bpm = t.tap(x)
        self.assertAlmostEqual(bpm, 120.0, delta=0.5)

    def test_a_pause_starts_again(self):
        t = taptempo.TapTempo()
        for k in range(5):
            t.tap(k * 0.5)
        self.assertIsNone(t.tap(10.0))                      # 8 s of silence: a new count
        self.assertEqual(t.count, 1)
        t.tap(10.4)
        self.assertAlmostEqual(t.tap(10.8), 150.0)

    def test_only_recent_taps_count_and_reset(self):
        t = taptempo.TapTempo()
        now = 0.0
        for _ in range(8):                                  # 100 BPM
            t.tap(now)
            now += 0.6
        for _ in range(taptempo.KEEP):                      # then 150 BPM: the old taps drop out
            bpm = t.tap(now)
            now += 0.4
        self.assertAlmostEqual(bpm, 150.0, delta=0.1)
        self.assertLessEqual(t.count, taptempo.KEEP)
        t.reset()
        self.assertEqual(t.count, 0)
        self.assertIsNone(t.bpm)

    def test_source_tempo_from_the_heard_one(self):
        self.assertAlmostEqual(taptempo.source_bpm(120.0), 120.0)
        self.assertAlmostEqual(taptempo.source_bpm(60.0, 0.5), 120.0)     # pitch 50: half speed
        self.assertAlmostEqual(taptempo.source_bpm(180.0, 1.5), 120.0)    # pitch 150
        self.assertAlmostEqual(taptempo.source_bpm(100.0, 0.0), 100.0)    # a nonsense rate changes nothing

    def test_a_clock_going_backwards_does_not_break_it(self):
        t = taptempo.TapTempo()
        t.tap(5.0)
        self.assertIsNone(t.tap(4.0))
        self.assertEqual(t.count, 1)


def _click_track(bpm, offset, secs=40.0, rate=22050, seed=0, equal=False, channels=2):
    """Kicks on every beat (the first of every 4 stronger and lower) and hats between some of them."""
    rng = np.random.default_rng(seed)
    n = int(secs * rate)
    x = rng.normal(0, 0.02, n).astype("float32")
    beat = 60.0 / bpm
    seg = np.arange(int(0.12 * rate)) / rate
    k = 0
    while offset + k * beat < secs - 0.3:
        t0 = int((offset + k * beat) * rate)
        strong = k % 4 == 0 and not equal
        x[t0:t0 + len(seg)] += (0.9 if strong else 0.5) * np.sin(2 * np.pi * (60 if strong else 90) * seg) * np.exp(-seg * 30)
        t1 = t0 + int(beat / 2 * rate)
        if k % 2 == 1 and t1 + len(seg) < n:
            x[t1:t1 + len(seg)] += 0.2 * rng.normal(0, 1, len(seg)) * np.exp(-seg * 60)
        k += 1
    return np.column_stack([x, x]) if channels == 2 else x


@needs_numpy
class TestBpmDetect(unittest.TestCase):
    def test_tempo_and_first_beat(self):
        for i, (bpm, off) in enumerate([(117.3, 0.33), (90.0, 1.0), (140.5, 0.9), (75.2, 0.5), (200.0, 0.2)]):
            with self.subTest(bpm=bpm):
                found = bpmdetect.detect(_click_track(bpm, off, seed=i), 22050)
                self.assertTrue(found)
                top = found[0]
                self.assertAlmostEqual(top.bpm, bpm, delta=0.05)
                bar = 4 * 60.0 / bpm                         # the bar's first beat, to within 25 ms
                err = ((top.offset / 22050 - off) + bar / 2) % bar - bar / 2
                self.assertLess(abs(err), 0.025, (top, err))
                self.assertGreater(top.confidence, 0.5)

    def test_sample_rate_44100_mono_input(self):
        x = _click_track(100.0, 0.45, secs=30.0, rate=44100, channels=1)
        top = bpmdetect.detect(x, 44100)[0]
        self.assertAlmostEqual(top.bpm, 100.0, delta=0.05)
        self.assertLess(abs(top.offset / 44100 - 0.45), 0.025)

    def test_the_fast_tempo_wins_when_every_beat_is_alike(self):
        top = bpmdetect.detect(_click_track(124.0, 0.5, secs=60.0, equal=True), 22050)[0]
        self.assertAlmostEqual(top.bpm, 124.0, delta=0.1)   # not 62

    def test_slow_tempo_stays_slow(self):
        top = bpmdetect.detect(_click_track(62.0, 0.5, secs=60.0, equal=True), 22050)[0]
        self.assertAlmostEqual(top.bpm, 62.0, delta=0.1)    # not 124

    def test_half_and_double_are_offered(self):
        found = bpmdetect.detect(_click_track(95.0, 0.5, secs=40.0), 22050)
        self.assertAlmostEqual(found[0].bpm, 95.0, delta=0.1)
        for wanted in (47.5, 190.0):                         # as a plain candidate or as a labelled one
            self.assertTrue(any(abs(t.bpm - wanted) < 0.3 for t in found), (wanted, found))
        self.assertTrue(all(t.note in ("", "half", "double") for t in found))

    def test_a_part_of_the_song_gives_offsets_in_the_whole_file(self):
        rate = 22050
        song = _click_track(110.0, 0.2, secs=60.0)
        first, last = 20 * rate, 50 * rate
        top = bpmdetect.detect(song, rate, first=first, last=last)[0]
        self.assertAlmostEqual(top.bpm, 110.0, delta=0.05)
        self.assertGreaterEqual(top.offset, first)          # relative to the whole file, inside the part
        self.assertLess(top.offset, first + 4 * 60.0 / 110.0 * rate + 1)
        beat = 60.0 / 110.0
        err = (((top.offset / rate) - 0.2) + beat / 2) % beat - beat / 2
        self.assertLess(abs(err), 0.025)                    # and on a real beat of the whole song

    def test_nothing_to_find(self):
        rate = 22050
        self.assertEqual(bpmdetect.detect(np.zeros((rate * 20, 2), np.float32), rate), [])
        self.assertEqual(bpmdetect.detect(np.zeros((rate * 3, 2), np.float32), rate), [])
        noise = np.random.default_rng(4).normal(0, 0.1, (rate * 20, 2)).astype("float32")
        for t in bpmdetect.detect(noise, rate):
            self.assertLess(t.confidence, 0.5)               # noise has no clear beat

    def test_cancel(self):
        self.assertEqual(bpmdetect.detect(_click_track(120.0, 0.0), 22050, cancel=lambda: True), [])

    def test_beats_per_bar_decides_the_first_beat_guess(self):
        x = _click_track(120.0, 0.0, secs=40.0)
        three = bpmdetect.detect(x, 22050, beats_per_bar=3)[0]
        self.assertAlmostEqual(three.bpm, 120.0, delta=0.05)
        self.assertLess(three.offset, int(3 * 0.5 * 22050) + 1)   # within the first bar of 3 beats

    def test_an_offset_is_never_negative(self):
        for i in range(4):
            top = bpmdetect.detect(_click_track(130.0, 0.05 * i, secs=20.0, seed=i), 22050)[0]
            self.assertGreaterEqual(top.offset, 0)


if __name__ == "__main__":
    unittest.main()
