# -*- coding: utf-8 -*-
"""v1.5 判定合成口径（缺维未测 / 旧格式兼容 / 硬指标缺测 / 舍入 / 可解释性）与 eval 评测闭环测试。"""
import unittest
from pathlib import Path

from menjin import evaluate, rules as R, verdict

ROOT = Path(__file__).resolve().parent.parent
FIVE_OK = {"视觉冲击力": 8, "语言钩子": 8, "情绪唤起": 8, "信息密度": 8, "节奏掌控": 8}
G2_OK = {"p0": 0, "p1": 0, "dims": {"D1": 5, "D2": 5, "D3": 5, "D4": 5, "D5": 5, "D6": 5}}


class RoundingTests(unittest.TestCase):
    def test_half_up_not_bankers(self):
        self.assertEqual(R.round_half_up(4.85), 4.9)
        self.assertEqual(R.round_half_up(0.15), 0.2)
        self.assertEqual(R.round_half_up(6.95), 7.0)

    def test_g1_total_uses_half_up(self):
        rules = R.load_rules()
        total, _ = R.g1_total(rules, {"视觉冲击力": 5, "语言钩子": 5, "情绪唤起": 5, "信息密度": 5, "节奏掌控": 4})
        self.assertEqual(total, 4.9)
        self.assertEqual(R.g1_verdict(rules, total), "BLOCK")


class G1CompatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()

    def test_partial_dims_is_untested(self):
        total, detail = R.g1_total(self.rules, {"视觉冲击力": 9, "语言钩子": 9, "情绪唤起": 9})
        self.assertIsNone(total)
        self.assertEqual(len(detail), 3)
        self.assertEqual(R.g1_missing_dims(self.rules, {"视觉冲击力": 9, "语言钩子": 9, "情绪唤起": 9}),
                         ["信息密度", "节奏掌控"])
        self.assertEqual(R.g1_verdict(self.rules, total), "未测")

    def test_english_alias_dims(self):
        dims = {"visual_impact": 5.0, "language_hook": 7.5, "emotion": 6.5,
                "info_density": 6.0, "pacing": 7.5}
        total, detail = R.g1_total(self.rules, dims)
        self.assertEqual(total, 6.4)
        self.assertIn("视觉冲击力", detail)
        self.assertEqual(R.g1_verdict(self.rules, total), "WARN")

    def test_partial_alias_still_untested(self):
        total, _ = R.g1_total(self.rules, {"visual_impact": 9, "pacing": 9})
        self.assertIsNone(total)

    def test_canonical_keys(self):
        self.assertEqual(R.canonical_g1_key(self.rules, "Pacing"), "节奏掌控")
        self.assertEqual(R.canonical_g1_key(self.rules, "视觉冲击力"), "视觉冲击力")
        self.assertIsNone(R.canonical_g1_key(self.rules, "unknown_dim"))
        self.assertEqual(R.canonical_g2_key(self.rules, "D1_封面"), "D1")
        self.assertEqual(R.canonical_g2_key(self.rules, "d6"), "D6")
        self.assertIsNone(R.canonical_g2_key(self.rules, "X9"))

    def test_g2_core_dims_from_legacy_scores(self):
        scores = {"D1_封面": 2.0, "D2_标题": 4.5, "D3_开头": 4.0, "D4_结构": 4.5,
                  "D5_CTA": 4.0, "D6_一致性": 5.0}
        self.assertEqual(R.g2_verdict(self.rules, 0, 0, scores), "WARN")
        self.assertEqual(R.g2_verdict(self.rules, 0, 0, {"D1": 3, "D2": 5}), "PASS")


class FinalizeCompatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()

    def test_partial_dims_report_untested(self):
        out = verdict.finalize_report({"gates": {
            "G1": {"dims": {"视觉冲击力": 9, "语言钩子": 9, "情绪唤起": 9}},
            "G2": G2_OK, "G3": {"fused": 0.75}}}, self.rules)
        self.assertEqual(out["gates"]["G1"]["verdict"], "未测")
        self.assertNotIn("total", out["gates"]["G1"])
        self.assertEqual(out["gates"]["G1"]["missing_dims"], ["信息密度", "节奏掌控"])
        self.assertEqual(out["verdict"], "INCOMPLETE")

    def test_english_dims_recomputed(self):
        out = verdict.finalize_report({"gates": {
            "G1": {"score": 6.4, "dims": {"visual_impact": {"score": 5.0}, "language_hook": 7.5,
                                          "emotion": 6.5, "info_density": 6.0, "pacing": 7.5}},
            "G2": G2_OK, "G3": {"fused": 0.75}}}, self.rules)
        self.assertEqual(out["gates"]["G1"]["total"], 6.4)
        self.assertEqual(out["gates"]["G1"]["verdict"], "WARN")
        self.assertIn("视觉冲击力", out["gates"]["G1"]["dims"])

    def test_score_only_report(self):
        out = verdict.finalize_report({"gates": {
            "G1": {"score": 8.0}, "G2": G2_OK, "G3": {"fused": 0.75}}}, self.rules)
        self.assertEqual(out["gates"]["G1"]["total"], 8.0)
        self.assertEqual(out["verdict"], "PASS")

    def test_g2_counts_only(self):
        out = verdict.finalize_report({"gates": {
            "G1": {"dims": FIVE_OK}, "G2": {"p0_count": 0, "p1_count": 1, "verdict": "PASS"},
            "G3": {"fused": 0.75}}}, self.rules)
        self.assertEqual(out["gates"]["G2"]["verdict"], "WARN")
        self.assertEqual(out["verdict"], "WARN")

    def test_g2_legacy_scores(self):
        out = verdict.finalize_report({"gates": {
            "G1": {"dims": FIVE_OK},
            "G2": {"p0": [], "p1": [], "verdict": "PASS",
                   "scores": {"D1_封面": 2.0, "D2_标题": 4.5, "D3_开头": 4.0, "D4_结构": 4.5,
                              "D5_CTA": 4.0, "D6_一致性": 5.0}},
            "G3": {"fused": 0.75}}}, self.rules)
        self.assertEqual(out["gates"]["G2"]["verdict"], "WARN")

    def test_motion_missing_metric_untested(self):
        hm = {"lsvq_test_technical_percentile": 87.6, "decode_errors": 0, "blackdetect_hits": 0,
              "integrated_lufs": None, "true_peak_dbfs": -1.3, "spec_ok": True}
        out = verdict.finalize_report({"gates": {
            "G1": {"dims": FIVE_OK}, "G2": G2_OK,
            "G3": {"verdict": "PASS", "rule_applied": "门禁规则 v1.5 §3.4 排版动效", "hard_metrics": hm}}},
            self.rules)
        self.assertEqual(out["gates"]["G3"]["verdict"], "未测")
        self.assertEqual(out["verdict"], "INCOMPLETE")

    def test_note_carries_reasons(self):
        out = verdict.finalize_report({"gates": {
            "G1": {"dims": {"视觉冲击力": 6, "语言钩子": 6, "情绪唤起": 6, "信息密度": 6, "节奏掌控": 6}},
            "G2": {"p0": [], "p1": ["结尾无 CTA"]},
            "G3": {"fused": 0.59}}}, self.rules)
        note = out["verdict_note"]
        self.assertIn("G1 WARN（6.0/10", note)
        self.assertIn("G2 WARN（P0=0，P1=1）", note)
        self.assertIn("G3 WARN（fused 0.59", note)
        self.assertIn("总判定 WARN", note)


class EvalTests(unittest.TestCase):
    def test_repo_cases_all_pass(self):
        res = evaluate.run_eval(cases_dir=ROOT / "evals" / "cases")
        self.assertGreater(res["cases"]["total"], 0)
        self.assertEqual(res["failed"], [], f"边界用例有失败：{res['failed']}")
        self.assertEqual(res["overall"]["score"], 1.0)

    def test_render_md(self):
        res = evaluate.run_eval(cases_dir=ROOT / "evals" / "cases")
        md = evaluate.render_eval_md(res)
        self.assertIn("# 判定回归评测", md)
        self.assertIn("✅", md)

    def test_samples_dir_replay(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            sub = Path(tmp) / "sample_a"
            sub.mkdir()
            (sub / "gate_report.json").write_text(json.dumps({
                "verdict": "WARN",
                "gates": {
                    "G1": {"verdict": "WARN"},
                    "G2": {"verdict": "PASS", "p0": 0, "p1": 0, "dims": {"D1": 5, "D2": 5, "D3": 5, "D4": 5, "D5": 5, "D6": 5}},
                    "G3": {"verdict": "WARN", "fused": 0.60},
                }}, ensure_ascii=False), encoding="utf-8")
            res = evaluate.run_eval(samples_dir=tmp)
            self.assertEqual(res["samples"]["total"], 1)
            self.assertEqual(res["samples"]["passed"], 1)


if __name__ == "__main__":
    unittest.main()
