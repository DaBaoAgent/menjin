# -*- coding: utf-8 -*-
"""probe：ffmpeg 单遍日志解析 / mp4 faststart box 解析 / 平台规格口径测试（不需要 ffmpeg）。"""
import tempfile
import unittest
from pathlib import Path

from menjin import probe
from menjin import rules as R

FFMPEG_LOG = """\
Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'clip.mp4':
  Duration: 00:00:10.00, start: 0.000000, bitrate: 1234 kb/s
[blackdetect @ 0x7f] black_start:0 black_end:1 black_duration:1
[freezedetect @ 0x7f] lavfi.freezedetect.freeze_start: 1.966667
[freezedetect @ 0x7f] lavfi.freezedetect.freeze_duration: 2.033333
[freezedetect @ 0x7f] lavfi.freezedetect.freeze_end: 4
[h264 @ 0x7f] [error] Invalid NAL unit size (0 > 123)
[h264 @ 0x7f] [error] Error splitting the input into NAL units.
[video @ 0x7f] [fatal] corrupt tail
[Parsed_ebur128_0 @ 0x7f] Summary:

  Integrated loudness:
    I:            -14.2 LUFS
    Threshold:    -24.2 LUFS

  Loudness range:
    LRA:           2.1 LU
    Threshold:    -34.2 LUFS

  True peak:
    Peak:         -1.3 dBFS
"""


class ProbeParseTests(unittest.TestCase):
    def test_parse_full_log(self):
        res = probe.parse_probe_log(FFMPEG_LOG, duration=10.0)
        self.assertEqual(res["decode_errors"], 3)
        self.assertEqual(len(res["decode_error_samples"]), 3)
        self.assertIn("Invalid NAL unit size", res["decode_error_samples"][0])
        self.assertEqual(res["blackdetect"]["hits"], 1)
        self.assertEqual(res["blackdetect"]["segments"][0], {"start": 0.0, "end": 1.0, "duration": 1.0})
        self.assertEqual(res["freezedetect"]["hits"], 1)
        self.assertEqual(res["freezedetect"]["segments"][0]["duration"], 2.033)
        self.assertEqual(res["loudness"], {"integrated_lufs": -14.2, "lra_lu": 2.1, "true_peak_dbfs": -1.3})

    def test_clean_log(self):
        res = probe.parse_probe_log("[info] frame= 10 fps=0.0\n", duration=10.0)
        self.assertEqual(res["decode_errors"], 0)
        self.assertEqual(res["blackdetect"]["hits"], 0)
        self.assertEqual(res["freezedetect"]["hits"], 0)
        self.assertIsNone(res["loudness"])

    def test_error_while_filtering_ignored(self):
        log = "[error] Error while filtering: Cannot allocate memory\n"
        self.assertEqual(probe.parse_probe_log(log)["decode_errors"], 0)

    def test_freeze_open_segment_closed_by_duration(self):
        log = "[freezedetect @ 0x1] lavfi.freezedetect.freeze_start: 1.966667\n"
        segs = probe.parse_freezedetect(log, duration=10.0)
        self.assertEqual(len(segs), 1)
        self.assertEqual(segs[0]["end"], 10.0)
        self.assertAlmostEqual(segs[0]["duration"], 8.033, places=3)

    def test_freeze_only_duration_no_end(self):
        log = ("[freezedetect @ 0x1] lavfi.freezedetect.freeze_start: 2.5\n"
               "[freezedetect @ 0x1] lavfi.freezedetect.freeze_duration: 3.0\n")
        segs = probe.parse_freezedetect(log, duration=10.0)
        self.assertEqual(segs[0]["duration"], 3.0)
        self.assertEqual(segs[0]["end"], 5.5)

    def test_parse_ebur128_absent(self):
        self.assertIsNone(probe.parse_ebur128("no loudness here"))


class FaststartTests(unittest.TestCase):
    def _box(self, typ: str, payload: bytes = b"") -> bytes:
        return (8 + len(payload)).to_bytes(4, "big") + typ.encode("latin1") + payload

    def _write(self, data: bytes) -> str:
        d = tempfile.mkdtemp(prefix="menjin_mp4_")
        p = Path(d) / "fake.mp4"
        p.write_bytes(data)
        return str(p)

    def test_moov_before_mdat(self):
        p = self._write(self._box("ftyp", b"isom") + self._box("moov", b"\x00" * 16) + self._box("mdat", b"\x00" * 32))
        self.assertTrue(probe.mp4_faststart(p))

    def test_mdat_before_moov(self):
        p = self._write(self._box("ftyp", b"isom") + self._box("mdat", b"\x00" * 32) + self._box("moov", b"\x00" * 16))
        self.assertFalse(probe.mp4_faststart(p))

    def test_not_mp4(self):
        p = self._write(b"not a real mp4 file at all")
        self.assertIsNone(probe.mp4_faststart(p))


class SpecCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()

    def _meta(self, **over):
        m = {"width": 1080, "height": 1920, "fps": 30.0, "vcodec": "h264", "pix_fmt": "yuv420p",
             "duration": 44.3, "format_name": "mov,mp4,m4a,3gp,3g2,mj2"}
        m.update(over)
        return m

    def test_tiktok_with_project_spec_ok(self):
        res = probe.check_spec(self._meta(), True, self.rules, platform="tiktok",
                               spec={"width": 1080, "height": 1920, "fps": 30})
        self.assertTrue(res["ok"], res["failures"])
        ids = {c["id"] for c in res["checks"]}
        self.assertTrue({"aspect", "resolution", "fps", "codec", "pix_fmt", "faststart"} <= ids)

    def test_wrong_resolution_and_fps(self):
        res = probe.check_spec(self._meta(width=1280, height=720, fps=29.97), True, self.rules, platform="tiktok",
                               spec={"width": 1080, "height": 1920, "fps": 30})
        self.assertFalse(res["ok"])
        self.assertTrue(any("画幅" in f for f in res["failures"]))
        self.assertTrue(any("分辨率" in f for f in res["failures"]))
        self.assertTrue(any("帧率" in f for f in res["failures"]))

    def test_no_faststart_fails(self):
        res = probe.check_spec(self._meta(), False, self.rules, platform="tiktok")
        self.assertFalse(res["ok"])
        self.assertTrue(any("faststart" in f for f in res["failures"]))

    def test_youtube_long_video_16_9(self):
        res = probe.check_spec(self._meta(width=1920, height=1080, duration=600, fps=24), True,
                               self.rules, platform="youtube")
        self.assertTrue(res["ok"], res["failures"])

    def test_youtube_shorts_over_180s(self):
        res = probe.check_spec(self._meta(duration=200), True, self.rules, platform="youtube")
        self.assertFalse(res["ok"])
        self.assertTrue(any("Shorts" in f for f in res["failures"]))

    def test_xhs_9_16_allowed(self):
        res = probe.check_spec(self._meta(), True, self.rules, platform="xiaohongshu")
        self.assertTrue(res["ok"], res["failures"])

    def test_xhs_16_9_rejected(self):
        res = probe.check_spec(self._meta(width=1920, height=1080), True, self.rules, platform="xiaohongshu")
        self.assertFalse(res["ok"])


if __name__ == "__main__":
    unittest.main()