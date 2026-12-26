# -*- coding: utf-8 -*-
"""rules.yaml / 门禁规则.md 单一来源与各门判定边界测试。"""
import unittest

from menjin import rules as R


class RulesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()

    def test_version(self):
        self.assertEqual(R.rules_version(self.rules), "1.1")

    def test_rules_yaml_matches_rule_doc(self):
        problems = R.verify_doc(self.rules)
        self.assertEqual(problems, [], f"rules.yaml 与 门禁规则.md 不一致：{problems}")

    # ---- G1 ----
    def test_g1_total_and_verdict(self):
        dims = {"视觉冲击力": 8, "语言钩子": 7, "情绪唤起": 6, "信息密度": 7, "节奏掌控": 8}
        total, detail = R.g1_total(self.rules, dims)
        self.assertEqual(total, 7.3)
        self.assertEqual(detail["视觉冲击力"]["weighted"], 2.4)
        self.assertEqual(R.g1_verdict(self.rules, total), "PASS")

    def test_g1_dict_dims(self):
        dims = {k: {"score": 8, "reason": "x"} for k in self.rules["g1"]["weights"]}
        total, detail = R.g1_total(self.rules, dims)
        self.assertEqual(total, 8.0)
        self.assertEqual(detail["语言钩子"]["weight"], 0.25)

    def test_g1_boundaries(self):
        self.assertEqual(R.g1_verdict(self.rules, 7.0), "PASS")
        self.assertEqual(R.g1_verdict(self.rules, 6.9), "WARN")
        self.assertEqual(R.g1_verdict(self.rules, 5.0), "WARN")
        self.assertEqual(R.g1_verdict(self.rules, 4.9), "BLOCK")
        self.assertEqual(R.g1_verdict(self.rules, None), "未测")

    # ---- G2 ----
    def test_g2_verdict(self):
        self.assertEqual(R.g2_verdict(self.rules, 0, 0), "PASS")
        self.assertEqual(R.g2_verdict(self.rules, 0, 1), "WARN")
        self.assertEqual(R.g2_verdict(self.rules, 0, 0, {"D1": 2}), "WARN")
        self.assertEqual(R.g2_verdict(self.rules, 0, 0, {"D1": {"score": 2}, "D2": {"score": 5}}), "WARN")
        self.assertEqual(R.g2_verdict(self.rules, 1, 0), "BLOCK")
        self.assertEqual(R.g2_verdict(self.rules, ["封面与标题不符"], 0), "BLOCK")
        self.assertEqual(R.g2_verdict(self.rules, 1, 2), "BLOCK")

    # ---- G3 DOVER ----
    def test_g3_dover_boundaries(self):
        self.assertEqual(R.g3_dover_verdict(self.rules, 0.70), "PASS")
        self.assertEqual(R.g3_dover_verdict(self.rules, 0.6999), "WARN")
        self.assertEqual(R.g3_dover_verdict(self.rules, 0.55), "WARN")
        self.assertEqual(R.g3_dover_verdict(self.rules, 0.5499), "BLOCK")
        self.assertEqual(R.g3_dover_verdict(self.rules, None), "未测")

    # ---- G3 排版动效 §3.4 ----
    @staticmethod
    def _probe(**over):
        base = {
            "decode_errors": 0,
            "blackdetect": {"hits": 0},
            "loudness": {"integrated_lufs": -14.2, "true_peak_dbfs": -1.3},
            "spec_check": {"ok": True, "failures": []},
        }
        base.update(over)
        return base

    def test_motion_all_pass(self):
        mv = R.g3_motion_verdict(self.rules, self._probe(), 87.6)
        self.assertEqual(mv["verdict"], "PASS")
        self.assertTrue(all(c["ok"] for c in mv["checks"]))
        self.assertEqual(mv["hard_metrics"]["lsvq_test_technical_percentile"], 87.6)

    def test_motion_failures(self):
        self.assertEqual(R.g3_motion_verdict(self.rules, self._probe(), 79.9)["verdict"], "BLOCK")
        self.assertEqual(R.g3_motion_verdict(self.rules, self._probe(), None)["verdict"], "BLOCK")
        self.assertEqual(R.g3_motion_verdict(self.rules, self._probe(decode_errors=1), 90)["verdict"], "BLOCK")
        self.assertEqual(R.g3_motion_verdict(self.rules, self._probe(blackdetect={"hits": 1}), 90)["verdict"], "BLOCK")
        low = self._probe(loudness={"integrated_lufs": -16.0, "true_peak_dbfs": -1.3})
        self.assertEqual(R.g3_motion_verdict(self.rules, low, 90)["verdict"], "BLOCK")
        hot = self._probe(loudness={"integrated_lufs": -12.9, "true_peak_dbfs": -1.3})
        self.assertEqual(R.g3_motion_verdict(self.rules, hot, 90)["verdict"], "BLOCK")
        peak = self._probe(loudness={"integrated_lufs": -14.0, "true_peak_dbfs": -0.8})
        self.assertEqual(R.g3_motion_verdict(self.rules, peak, 90)["verdict"], "BLOCK")
        spec = self._probe(spec_check={"ok": False, "failures": ["分辨率"]})
        self.assertEqual(R.g3_motion_verdict(self.rules, spec, 90)["verdict"], "BLOCK")

    def test_motion_loudness_boundaries_inclusive(self):
        self.assertEqual(R.g3_motion_verdict(
            self.rules, self._probe(loudness={"integrated_lufs": -15.5, "true_peak_dbfs": -1.0}), 80)["verdict"], "PASS")
        self.assertEqual(R.g3_motion_verdict(
            self.rules, self._probe(loudness={"integrated_lufs": -13.0, "true_peak_dbfs": -1.0}), 80)["verdict"], "PASS")

    # ---- 总判定 ----
    def test_combine_verdicts(self):
        self.assertEqual(R.combine_verdicts({"G1": "PASS", "G2": "PASS", "G3": "PASS"}), "PASS")
        self.assertEqual(R.combine_verdicts({"G1": "PASS", "G2": "WARN", "G3": "PASS"}), "WARN")
        self.assertEqual(R.combine_verdicts({"G1": "PASS", "G2": "BLOCK", "G3": "WARN"}), "BLOCK")
        self.assertEqual(R.combine_verdicts({"G1": "未测", "G2": "BLOCK", "G3": "PASS"}), "BLOCK")
        self.assertEqual(R.combine_verdicts({"G1": "未测", "G2": "PASS", "G3": "PASS"}), "INCOMPLETE")
        self.assertEqual(R.combine_verdicts({"G1": None, "G2": "PASS", "G3": "PASS"}), "INCOMPLETE")

    def test_normalize_verdict(self):
        self.assertEqual(R.normalize_verdict("✅ PASS（可发）"), "PASS")
        self.assertEqual(R.normalize_verdict({"verdict": "⚠️ WARN"}), "WARN")
        self.assertEqual(R.normalize_verdict("❌ BLOCK（别发）"), "BLOCK")
        self.assertEqual(R.normalize_verdict("—"), "未测")
        self.assertEqual(R.normalize_verdict(None), "未测")
        self.assertEqual(R.normalize_verdict("INCOMPLETE"), "未测")


if __name__ == "__main__":
    unittest.main()