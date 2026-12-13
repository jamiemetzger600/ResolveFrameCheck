import datetime
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from framecheck import core  # noqa: E402


def C(path, frames, fps=24.0, tc="01:00:00:00", b=""):
    return core.Clip(os.path.basename(path), path, frames, fps, tc, b)


class T(unittest.TestCase):
    def status(self, raws, tcs):
        return [(r.status, r.stem, r.delta) for r in core.compare(raws, tcs)]

    def test_ok(self):
        self.assertEqual(self.status([C("/r/A001_C001.braw", 100)], [C("/t/A001_C001.mov", 100)]),
                         [(core.OK, "a001_c001", 0)])

    def test_mismatch_delta(self):
        r = core.compare([C("/r/A1.braw", 100)], [C("/t/A1.mov", 98)])[0]
        self.assertEqual((r.status, r.delta), (core.MISMATCH, -2))

    def test_missing_and_orphan(self):
        s = [x.status for x in core.compare([C("/r/A1.braw", 10)], [C("/t/Z9.mov", 10)])]
        self.assertEqual(sorted(s), sorted([core.MISSING, core.ORPHAN]))

    def test_suffix_and_case(self):
        r = core.compare([C("/r/A1.braw", 10)], [C("/t/a1_PROXY.mov", 10)])[0]
        self.assertEqual(r.status, core.OK)

    def test_red_segment_suffix(self):
        r = core.compare([C("/r/A001_C005_100668_001.R3D", 100)], [C("/t/A001_C005_100668.mov", 100)])
        self.assertEqual([(x.status, x.stem) for x in r], [(core.OK, "a001_c005_100668")])

    def test_dng_sequence_first_frame(self):
        r = core.compare([C("/r/D0004C001_261017_232721UY_BGTMP_00000000.DNG", 1753)],
                         [C("/t/D0004C001_261017_232721UY_BGTMP.mov", 1753)])
        self.assertEqual([(x.status, x.stem, x.delta) for x in r], [(core.OK, "d0004c001_261017_232721uy_bgtmp", 0)])

    def test_dng_sequence_bracket_range(self):
        r = core.compare([C("/r/D0004C001_261017_232721UY_BGTMP_[00000000-00001752].DNG", 1753)],
                         [C("/t/D0004C001_261017_232721UY_BGTMP.mov", 1750)])
        self.assertEqual([(x.status, x.delta) for x in r], [(core.MISMATCH, -3)])

    def test_dng_sequence_folder_name(self):
        r = core.compare([C("/r/D0004C001_261017_232721UY_BGTMP_f0-1752_dng_261017_124004654", 1753)],
                         [C("/t/D0004C001_261017_232721UY_BGTMP.mov", 1753)])
        self.assertEqual([x.status for x in r], [core.OK])

    def test_exact_match_preferred_over_red_strip(self):
        r = core.compare([C("/r/A1_001.braw", 10)], [C("/t/A1_001.mov", 10), C("/t/A1.mov", 10)])
        self.assertEqual(sorted((x.status, x.stem) for x in r), [(core.OK, "a1_001"), (core.ORPHAN, "a1")])

    def test_ambiguous(self):
        r = core.compare([C("/r/A1.braw", 10)], [C("/t/A1.mov", 10), C("/u/A1.mp4", 10)])[0]
        self.assertEqual(r.status, core.AMBIGUOUS)

    def test_fps_warning(self):
        r = core.compare([C("/r/A1.braw", 10, 24)], [C("/t/A1.mov", 10, 25)])[0]
        self.assertEqual(r.status, core.CHECK)
        self.assertTrue(any("FPS" in w for w in r.warnings))

    def test_frames_fallback(self):
        c = core.clip_from_props({"Clip Name": "x", "File Path": "/x.mov", "Frames": "", "FPS": "24",
                                  "Start TC": "01:00:00:00", "End TC": "01:00:01:00"})
        self.assertEqual(c.frames, 24)

    def test_unavailable_frames(self):
        r = core.compare([C("/r/A1.braw", None)], [C("/t/A1.mov", 10)])[0]
        self.assertEqual(r.status, core.MISMATCH)

    def test_duplicate_raw_names(self):
        r = core.compare([C("/a/A1.mxf", 10), C("/b/A1.mxf", 10)], [C("/t/A1.mov", 10)])
        self.assertEqual([x.status for x in r], [core.AMBIGUOUS, core.AMBIGUOUS])

    def test_start_tc_difference_is_check(self):
        r = core.compare([C("/r/A1.mxf", 10)], [C("/t/A1.mov", 10, tc="02:00:00:00")])[0]
        self.assertEqual(r.status, core.CHECK)

    def test_mismatch_outranks_check(self):
        r = core.compare([C("/r/A1.mxf", 10, 24)], [C("/t/A1.mov", 9, 25)])[0]
        self.assertEqual(r.status, core.MISMATCH)

    def test_csv_name(self):
        when = datetime.datetime(2026, 12, 12, 14, 5, 9)
        self.assertEqual(core.csv_name("Day 02/x", when), "framecheck_Day-02-x_2026-12-12_140509.csv")


def touch(root, *paths):
    for p in paths:
        full = os.path.join(root, p)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write("stand-in")  # an empty camera file counts as cut short


class CardCheck(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name

    def path(self, p):
        return os.path.join(self.root, p)

    def check(self, disk, clips):
        return sorted((x.status, x.stem) for x in core.check_files(disk, clips)[0])

    def test_two_way_file_check(self):
        touch(self.root, "A/Clip/A1/A1.mxf", "A/Clip/A2/A2.MXF", "A/Clip/A1/A1.XML", "A/Clip/A1/._A4.mxf",
              "A/Sub/A1.mp4", "Proxy/A1.mov", "Avid_DNxHD36(OFFLINE)/A1_A01.mxf")
        disk, errors, skipped = core.scan_media(self.root)
        self.assertEqual((errors, skipped), ([], ["Avid_DNxHD36(OFFLINE)", "Proxy"]))
        clips = [C("/elsewhere/A1.mxf", 10), C("/elsewhere/A3.mxf", 10), C("/elsewhere/sound.wav", 10),
                 core.Clip("timeline")]
        self.assertEqual(self.check(disk, clips),
                         [(core.NOT_IMPORTED, "a2.mxf"), (core.NOT_ON_DRIVE, "a3.mxf"), (core.OK, "a1.mxf")])
        self.assertEqual(core.check_files(disk, clips)[1], 1)

    def test_sequences_and_red_segments_are_one_clip(self):
        touch(self.root, *["D/X_%08d.DNG" % i for i in range(3)])
        touch(self.root, "D/Y_00000000.DNG", "R/B1_001.R3D", "R/B1_002.R3D")
        disk = core.scan_media(self.root)[0]
        self.assertEqual(sorted((c.name, c.frames or 0) for c in disk),
                         [("B1_001.R3D", 0), ("X_00000000.DNG", 3), ("Y_00000000.DNG", 1)])
        clips = [C("/r/X_[00000000-00000002].DNG", 3), C("/r/B1_001.R3D", 10)]
        self.assertEqual(self.check(disk, clips),
                         [(core.NOT_IMPORTED, "y.dng"), (core.OK, "b1.r3d"), (core.OK, "x.dng")])

    def test_sequence_frame_difference(self):
        touch(self.root, "D/X_00000000.DNG", "D/X_00000001.DNG")
        res = core.check_files(core.scan_media(self.root)[0], [C("/r/X_00000000.DNG", 3)])[0]
        self.assertEqual([(x.status, x.delta) for x in res], [(core.MISMATCH, -1)])

    def test_duplicate_names(self):
        touch(self.root, "one/A1.mxf", "two/A1.mxf")
        disk = core.scan_media(self.root)[0]
        self.assertEqual(self.check(disk, [C("/r/A1.mxf", 1)]), [(core.AMBIGUOUS, "a1.mxf")])
        self.assertEqual(self.check(disk, [C("/r/A1.mxf", 1), C("/s/A1.mxf", 1)]), [(core.CHECK, "a1.mxf")])

    def test_bins_under_skips_tx_and_audio(self):
        paths = ["M", "M/Day02", "M/Day02/TX", "M/Day02/TX/sub", "M/Day02/Audio", "M/Day02/A", "M/Day02/A/x", "M/Day03"]
        self.assertEqual(core.bins_under(paths, ["M/Day02"], ["tx", "audio"]), ["M/Day02", "M/Day02/A", "M/Day02/A/x"])
        self.assertEqual(core.bins_under(paths, ["M/Day02/TX"], ["tx"]), [])

    def test_missing_folder_is_reported(self):
        disk, errors, _ = core.scan_media(self.path("nope"))
        self.assertEqual((disk, errors), ([], [self.path("nope")]))

    def test_deep_check_counts_dng_files(self):
        touch(self.root, "D/X_00000000.DNG", "D/X_00000001.DNG", "D/Z_00000000.DNG")
        self.assertEqual(core.count_sequence(self.path("D/X_[00000000-00000001].DNG")), 2)
        self.assertEqual(core.count_sequence(self.path("D/X_00000000.DNG")), 2)
        self.assertIsNone(core.count_sequence(self.path("gone/X_00000000.DNG")))


def _fake_mxf(frames):
    """The smallest file mxf_info understands: header pack, timecode set, footer, partition index."""
    def item(key, value):
        return key + bytes([0x83]) + len(value).to_bytes(3, "big") + value

    def pack(kind, footer):
        value = bytes(24) + footer.to_bytes(8, "big") + bytes(56)
        return item(core._PARTITION + bytes([kind, 4, 0]), value)

    timecode = item(core._TIMECODE_SET, bytes.fromhex("02020008") + frames.to_bytes(8, "big"))
    footer = len(pack(2, 0)) + len(timecode)
    rip = core._RIP + bytes([4]) + (21).to_bytes(4, "big")
    return pack(2, footer) + timecode + pack(4, footer) + rip


class TotalsTest(unittest.TestCase):
    def test_totals(self):
        clips = [core.Clip("a", "/a.mxf", 100), core.Clip("b", "/b.mxf", 36), core.Clip("Timeline 1", "", 500)]
        self.assertEqual(core.total_frames(clips), (136, 0))
        unknown = clips + [core.Clip("c", "/c.mxf")]
        self.assertEqual(core.totals_text(("Transcode", clips), ("RAW", unknown)),
                         "Total frames: Transcode 136, RAW 136 (1 clips not counted)")

    def test_csv_total_row(self):
        raws = [core.Clip("A.mxf", "/r/A.mxf", 100)]
        tcs = [core.Clip("A.mov", "/t/A.mov", 98)]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r.csv")
            core.write_csv(core.compare(raws, tcs), path, (raws, tcs))
            with open(path) as f:
                last = f.read().splitlines()[-1].split(",")
        self.assertEqual((last[0], last[4], last[6], last[7]), ("TOTAL", "100", "98", "-2"))


class MxfTest(unittest.TestCase):
    def scan(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "A001C001.mxf")
            with open(path, "wb") as f:
                f.write(data)
            disk, _, _ = core.scan_media(tmp)
            results, _ = core.check_files(disk, [core.Clip("A001C001.mxf", path, 36)])
            return disk[0], results[0]

    def test_frames_read_from_file(self):
        clip, result = self.scan(_fake_mxf(36))
        self.assertEqual((clip.frames, result.status, result.delta), (36, core.OK, 0))

    def test_different_frame_count(self):
        _, result = self.scan(_fake_mxf(30))
        self.assertEqual((result.status, result.delta), (core.MISMATCH, -6))

    def test_cut_short(self):
        clip, result = self.scan(_fake_mxf(36)[:120])
        self.assertIsNone(clip.frames)
        self.assertEqual(result.status, core.MISMATCH)
        self.assertIn("cut short", result.warnings[0])


if __name__ == "__main__":
    unittest.main()
