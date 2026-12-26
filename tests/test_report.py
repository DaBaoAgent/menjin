# -*- coding: utf-8 -*-
"""verdict 合成 / report 渲染 / breakdown 分段 / SRT 解析 测试（不依赖 ffmpeg / torch）。"""
import json
import re
import tempfile
import unittest
from pathlib import Path

from menjin import breakdown, report, verdict
from menjin import rules as R
from menjin import media

DOVER_OK = {
    "model": "DOVER", "opt": "dover.yml", "device": "cpu", "seed": 0,
    "fused": 0.7096, "technical_raw": 0.08, "aesthetic_raw": 0.05, "elapsed_sec": 12.3,
    "datasets": {
        "LSVQ_Test": {"technical_percentile": 96.1, "aesthetic_percentile": 66.9},
        "LIVE_VQC": {"technical_percentile": 95.0, "aesthetic_percentile": 60.0},
    },
}
DOVER_LOW = {**DOVER_OK, "fused": 0.4031, "datasets": {
    "LSVQ_Test": {"technical_percentile": 70.2, "aesthetic_percentile": 34.2}}}
DOVER_MOTION = {**DOVER_OK, "fused": 0.3972, "datasets": {
    "LSVQ_Test": {"technical_percentile": 87.6, "aesthetic_percentile": 23.9}}}
PROBE_OK = {
    "decode_errors": 0, "blackdetect": {"hits": 0},
    "loudness": {"integrated_lufs": -14.2, "true_peak_dbfs": -1.3},
    "spec_check": {"ok": True, "failures": []},
}


class VerdictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()

    def test_g3_dover_category(self):
        g3 = verdict.g3_from_evidence(self.rules, "dover", DOVER_OK, PROBE_OK)
        self.assertEqual(g3["verdict"], "PASS")
        self.assertEqual(g3["weakest"], "美学")
        self.assertIn("§3.3", g3["rule_applied"])
        low = verdict.g3_from_evidence(self.rules, "dover", DOVER_LOW, PROBE_OK)
        self.assertEqual(low["verdict"], "BLOCK")

    def test_g3_motion_category(self):
        g3 = verdict.g3_from_evidence(self.rules, "motion_graphics", DOVER_MOTION, PROBE_OK)
        self.assertEqual(g3["verdict"], "PASS")
        self.assertIn("§3.4", g3["rule_applied"])
        self.assertEqual(g3["hard_metrics"]["lsvq_test_technical_percentile"], 87.6)
        self.assertTrue(g3["dover_note_only"])

    def test_g3_motion_untested_without_probe(self):
        g3 = verdict.g3_from_evidence(self.rules, "motion_graphics", DOVER_MOTION, None)
        self.assertEqual(g3["verdict"], "未测")
        g3 = verdict.g3_from_evidence(self.rules, "dover", None, PROBE_OK)
        self.assertEqual(g3["verdict"], "未测")

    def test_finalize_combines(self):
        rep = {"gates": {
            "G1": {"dims": {"视觉冲击力": 8, "语言钩子": 7, "情绪唤起": 6, "信息密度": 7, "节奏掌控": 8}},
            "G2": {"p0": 0, "p1": 0, "dims": {"D1": 5, "D2": 5, "D3": 5, "D4": 5, "D5": 5, "D6": 5}},
            "G3": verdict.g3_from_evidence(self.rules, "dover", DOVER_OK, None),
        }}
        out = verdict.finalize_report(rep, self.rules)
        self.assertEqual(out["gates"]["G1"]["verdict"], "PASS")
        self.assertEqual(out["gates"]["G1"]["total"], 7.3)
        self.assertEqual(out["gates"]["G1"]["max_loss_dim"], "语言钩子")
        self.assertEqual(out["gates"]["G1"]["max_loss"], 0.75)
        self.assertEqual(out["gates"]["G2"]["verdict"], "PASS")
        self.assertEqual(out["verdict"], "PASS")
        self.assertIn("总判定 PASS", out["verdict_note"])
        self.assertNotIn("_auto_note", out)

    def test_finalize_block_and_incomplete(self):
        rep = {"gates": {"G1": {"verdict": "未测"}, "G2": {"verdict": "未测"},
                         "G3": verdict.g3_from_evidence(self.rules, "dover", DOVER_LOW, None)}}
        out = verdict.finalize_report(rep, self.rules)
        self.assertEqual(out["verdict"], "BLOCK")

        rep2 = {"gates": {"G1": {"verdict": "未测"}, "G2": {"verdict": "PASS"}, "G3": {"verdict": "PASS"}}}
        out2 = verdict.finalize_report(rep2, self.rules)
        self.assertEqual(out2["verdict"], "INCOMPLETE")

    def test_finalize_motion_from_hard_metrics(self):
        rep = {"gates": {"G1": {"total": 7.0}, "G2": {"p0": 0, "p1": 1},
                         "G3": {"rule_applied": "门禁规则 v1.1 §3.4 排版动效", "hard_metrics": {
                             "lsvq_test_technical_percentile": 79.0, "decode_errors": 0, "blackdetect_hits": 0,
                             "integrated_lufs": -14.2, "true_peak_dbfs": -1.3, "spec_ok": True}}}}
        out = verdict.finalize_report(rep, self.rules)
        self.assertEqual(out["gates"]["G3"]["verdict"], "BLOCK")
        self.assertEqual(out["verdict"], "BLOCK")

    def test_preserves_manual_verdict_note(self):
        rep = {"verdict_note": "人工说明", "gates": {"G1": {"verdict": "PASS"}, "G2": {"verdict": "PASS"},
                                                "G3": {"verdict": "PASS"}}}
        out = verdict.finalize_report(rep, self.rules)
        self.assertEqual(out["verdict_note"], "人工说明")


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()

    def test_render_skeleton(self):
        rep = verdict.finalize_report({
            "rules_version": "门禁规则.md v1.1", "date": "2026-12-26", "project": "jiuyi", "slug": "es-02-v2",
            "platforms": ["tiktok", "youtube"],
            "gates": {"G1": {"verdict": "未测"}, "G2": {"verdict": "未测"},
                      "G3": verdict.g3_from_evidence(self.rules, "motion_graphics", DOVER_MOTION, PROBE_OK)},
            "inputs": {"video": "/x.mp4", "cover": None, "title": None, "platforms": ["tiktok"]},
        }, self.rules)
        md = report.render_md(rep, self.rules)
        self.assertTrue(md.startswith("# ⏳ INCOMPLETE（待补全评分） — jiuyi es-02-v2"))
        for sec in ("## 总表", "## 必改 Top 3", "## G1 前 3 秒钩子门禁", "## G2 封面 / 标题 / 素材体检",
                    "## G3 画质技术门禁", "### §3.4 硬指标（排版动效品类）", "## 数据来源 / 耗时 / 失败项"):
            self.assertIn(sec, md)
        self.assertIn("G1 未测", md)
        self.assertIn("87.6", md)

    def test_render_full_pass(self):
        rep = verdict.finalize_report({
            "rules_version": "门禁规则.md v1.1", "date": "2026-12-26", "project": "luhong", "slug": "ep55",
            "platforms": ["tiktok"],
            "gates": {
                "G1": {"dims": {"视觉冲击力": 8, "语言钩子": 7, "情绪唤起": 6, "信息密度": 7, "节奏掌控": 8},
                       "hook_type": "视觉冲击型", "cuts_0_3s": [0.0, 1.2]},
                "G2": {"p0": 0, "p1": 0, "dims": {"D1": 4, "D2": 4, "D3": 4, "D4": 4, "D5": 3, "D6": 4},
                       "title_candidates": [{"title": "t1", "formula": "1 数字+人群+效果"}]},
                "G3": verdict.g3_from_evidence(self.rules, "dover", DOVER_OK, PROBE_OK),
            },
            "top3": ["改开头", "换封面"],
            "inputs": {"video": "/x.mp4", "cover": "/c.png", "title": "My title", "platforms": ["tiktok"]},
            "elapsed_sec": {"total": 30.5},
            "skipped": [],
            "source": {"run": "menjin run"},
        }, self.rules)
        md = report.render_md(rep, self.rules)
        self.assertTrue(md.startswith("# ✅ PASS（可发） — luhong ep55"))
        self.assertIn("改开头", md)
        self.assertIn("D1", md)
        self.assertIn("0.7096", md)
        self.assertIn("视觉冲击型", md)
        self.assertTrue(md.endswith("\n"))

    def test_render_block_badge(self):
        rep = {"verdict": "BLOCK", "gates": {"G1": {"verdict": "BLOCK"}, "G2": {"verdict": "PASS"},
                                             "G3": {"verdict": "PASS"}}}
        self.assertTrue(report.render_md(rep, self.rules).startswith("# ❌ BLOCK（别发）"))


class BreakdownAndSrtTests(unittest.TestCase):
    def test_parse_srt(self):
        srt = ("1\n00:00:00,000 --> 00:00:02,500\nHello world\n\n"
               "2\n00:00:02,500 --> 00:00:05,000\nSecond line\n")
        d = tempfile.mkdtemp(prefix="menjin_srt_")
        p = Path(d) / "a.srt"
        p.write_text(srt, encoding="utf-8")
        tr = media.parse_srt(p)
        self.assertEqual(len(tr["segments"]), 2)
        self.assertEqual(tr["segments"][0]["start"], 0.0)
        self.assertEqual(tr["segments"][0]["end"], 2.5)
        self.assertEqual(tr["segments"][1]["text"], "Second line")

    def test_segment_bounds(self):
        # 分镜只切 0–3 秒钩子窗口：无切点时按 1s 等分
        manifest = {"meta": {"duration": 10.0}, "cuts_0_3s": []}
        bounds, end_lim = breakdown.segment_bounds(manifest)
        self.assertEqual(end_lim, 3.0)
        self.assertEqual(bounds, [0.0, 1.0, 2.0, 3.0])
        # 有切点（scene > 0.3）时按切点切
        manifest2 = {"meta": {"duration": 10.0}, "cuts_0_3s": [0.8, 1.9]}
        bounds2, _ = breakdown.segment_bounds(manifest2)
        self.assertEqual(bounds2, [0.0, 0.8, 1.9, 3.0])
        # 视频不足 3 秒时窗口收到片长
        bounds3, end3 = breakdown.segment_bounds({"meta": {"duration": 1.5}, "cuts_0_3s": []})
        self.assertEqual(end3, 1.5)
        self.assertEqual(bounds3, [0.0, 1.0, 1.5])

    def test_build_and_hook_segments(self):
        d = Path(tempfile.mkdtemp(prefix="menjin_bd_"))
        (d / "front3s").mkdir()
        for i in range(9):
            (d / "front3s" / f"front3s_{i:02d}.jpg").write_bytes(b"\xff\xd8\xff\xd9")
        (d / "frames").mkdir()
        (d / "frames" / "frame_0000.jpg").write_bytes(b"\xff\xd8\xff\xd9")
        manifest = {
            "video": "v.mp4", "workdir": str(d),
            "meta": {"duration": 2.0, "width": 1080, "height": 1920, "fps": 30, "vcodec": "h264",
                     "has_audio": True, "acodec": "aac"},
            "front3s_fps": 4, "full_fps": 1.0,
            "transcript": {"language": "en", "segments": [{"start": 0.0, "end": 1.0, "text": "hello there"},
                                                          {"start": 1.0, "end": 2.0, "text": "second line"}]},
            "sheets": [], "cuts_0_3s": [], "asr_status": "faster-whisper",
        }
        (d / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        bd = breakdown.build(d)
        self.assertEqual(len(bd["segments"]), 2)
        self.assertEqual(bd["segments"][0]["speech_text"], "hello there")
        self.assertEqual(bd["segments"][0]["frame_count"], 3)  # 4 帧裁到 max_frames=3
        self.assertEqual(bd["segments"][1]["speech_text"], "second line")
        out = d / "breakdown.json"
        self.assertTrue(out.is_file())
        hs = breakdown.write_hook_segments(out, d / "hook_segments.json")
        self.assertEqual(hs["segment_count"], 2)
        self.assertEqual(hs["total_duration"], 2.0)
        seg0 = hs["segments"][0]
        self.assertIn("frame_images", seg0)
        self.assertEqual(seg0["frame_count"], len(seg0["frame_images"]))
        self.assertEqual(seg0["speech_text"], "hello there")


if __name__ == "__main__":
    unittest.main()