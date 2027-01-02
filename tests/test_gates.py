# -*- coding: utf-8 -*-
"""口播稿 / 标题 / 封面 / 项目档案 门禁测试。"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from menjin import cli, cover_gate, profiles, script_gate
from menjin import rules as R

EP55_LINES = [
    "Every single wheelchair leaves our factory only after I ride it myself.",
    "Six years ago, I couldn't walk.",
    "I ride every chair before it leaves the factory.",
    "That is why every single weld matters.",
    "Every brake is checked by my team twice.",
    "We build these chairs for people who refuse to stop.",
    "You can watch the full test right now.",
    "Which part surprised you most? Tell me down below.",
]


class ScriptGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()
        _, cls.luhong = profiles.resolve_project("luhong")

    def _write_tmp(self, content: str, suffix: str) -> str:
        d = tempfile.mkdtemp(prefix="menjin_test_")
        p = Path(d) / f"script{suffix}"
        p.write_text(content, encoding="utf-8")
        return str(p)

    def test_luhong_shape_passes(self):
        p = self._write_tmp(json.dumps([{"id": f"EP55-{i:02d}", "en": s} for i, s in enumerate(EP55_LINES, 1)],
                                       ensure_ascii=False), ".json")
        res = script_gate.gate_script(p, rules=self.rules, profile=self.luhong)
        st = res["stats"]
        self.assertEqual(res["language"], "en")
        self.assertEqual(st["sentences"], 8)
        self.assertEqual(st["total_units"], 69)
        self.assertEqual(st["first_sentence_units"], 12)
        self.assertEqual(st["last_sentence_units"], 9)
        self.assertLessEqual(st["est_duration_sec"], 30)
        self.assertEqual(res["verdict"], "PASS", res["issues"])

    def test_json_zh_sub_field(self):
        data = [{"en": "First line here now.", "zh": "第一句中文口播稿子。"},
                {"en": "Second line here now.", "zh": "第二句中文口播稿子，关注我吧？"}]
        p = self._write_tmp(json.dumps(data, ensure_ascii=False), ".json")
        res = script_gate.gate_script(p, rules=self.rules, field="zh")
        self.assertEqual(res["language"], "zh")
        self.assertEqual(res["stats"]["total_units"], 22)  # 9 + 13 个汉字

    def test_filler_opening_warns(self):
        lines = ["大家好，今天给大家看一台轮椅。", "它能走也能坐，关注我了解更多。"]
        p = self._write_tmp("\n".join(lines), ".txt")
        res = script_gate.gate_script(p, rules=self.rules, profile={"script": {"words_per_sec": 4.2}})
        ids = {c["id"]: c for c in res["checks"]}
        self.assertFalse(ids["filler_opening"]["ok"])
        self.assertEqual(res["verdict"], "WARN")

    def test_redline_blocks(self):
        p = self._write_tmp("这是全网第一的轮椅，绝对安全。", ".txt")
        res = script_gate.gate_script(p, rules=self.rules)
        self.assertEqual(res["verdict"], "BLOCK")
        terms = {h["term"] for h in res["lexicon_hits"]}
        self.assertIn("全网第一", terms)
        self.assertIn("绝对", terms)

    def test_duration_block(self):
        lines = ["This is a very long sentence with many many words in it."] * 20
        p = self._write_tmp("\n".join(lines), ".txt")
        res = script_gate.gate_script(p, rules=self.rules, profile=self.luhong)
        ids = {c["id"]: c for c in res["checks"]}
        self.assertFalse(ids["duration_max"]["ok"])
        self.assertEqual(res["verdict"], "BLOCK")

    def test_srt_input(self):
        srt = "1\n00:00:00,000 --> 00:00:01,500\nI built this chair.\n\n2\n00:00:01,500 --> 00:00:03,000\nWill you try it?\n"
        p = self._write_tmp(srt, ".srt")
        res = script_gate.gate_script(p, rules=self.rules)
        self.assertEqual(res["source_format"], "srt")
        self.assertEqual(res["stats"]["sentences"], 2)

    def test_render_script_md(self):
        p = self._write_tmp("\n".join(EP55_LINES), ".txt")
        res = script_gate.gate_script(p, rules=self.rules, profile=self.luhong)
        md = script_gate.render_script_md(res)
        self.assertTrue(md.startswith("# "))

    def test_wps_priority_override(self):
        p = self._write_tmp("第一句中文口播稿子。\n第二句中文口播稿子。", ".txt")
        # 语言默认：zh 4.0
        res = script_gate.gate_script(p, rules=self.rules, lang="zh")
        self.assertEqual(res["stats"]["words_per_sec"], 4.0)
        self.assertEqual(res["stats"]["words_per_sec_source"], "default")
        self.assertEqual(res["stats"]["est_duration_sec"], round(res["stats"]["total_units"] / 4.0, 2))
        # 项目档案 > 语言默认
        res = script_gate.gate_script(p, rules=self.rules, lang="zh", profile={"script": {"words_per_sec": 4.2}})
        self.assertEqual(res["stats"]["words_per_sec"], 4.2)
        self.assertEqual(res["stats"]["words_per_sec_source"], "project")
        # 命令行 > 项目档案
        res = script_gate.gate_script(p, rules=self.rules, lang="zh",
                                      profile={"script": {"words_per_sec": 4.2}}, wps=2.0)
        self.assertEqual(res["stats"]["words_per_sec"], 2.0)
        self.assertEqual(res["stats"]["words_per_sec_source"], "cli")
        self.assertEqual(res["stats"]["est_duration_sec"], round(res["stats"]["total_units"] / 2.0, 2))

    def test_wps_invalid_raises(self):
        p = self._write_tmp("第一句中文口播稿子。", ".txt")
        with self.assertRaises(ValueError):
            script_gate.gate_script(p, rules=self.rules, lang="zh", wps=0)

    def test_cli_wps_overrides_project(self):
        p = self._write_tmp("第一句中文口播稿子，关注我吧？\n第二句中文口播稿子。", ".txt")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(["script", p, "--project", "dabb", "--wps", "4.2", "--no-fail"])
        self.assertEqual(code, 0)
        res = json.loads(buf.getvalue())
        self.assertEqual(res["project"], "dabb")
        self.assertEqual(res["stats"]["words_per_sec"], 4.2)
        self.assertEqual(res["stats"]["words_per_sec_source"], "cli")
        # 不传 --wps 时用 dabb 档案的 4.2
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.main(["script", p, "--project", "dabb", "--no-fail"])
        res = json.loads(buf.getvalue())
        self.assertEqual(res["stats"]["words_per_sec"], 4.2)
        self.assertEqual(res["stats"]["words_per_sec_source"], "project")
        # --words-per-sec 别名
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli.main(["script", p, "--project", "dabb", "--words-per-sec", "3.5", "--no-fail"])
        res = json.loads(buf.getvalue())
        self.assertEqual(res["stats"]["words_per_sec"], 3.5)
        self.assertEqual(res["stats"]["words_per_sec_source"], "cli")
        # 非正数报错（退出码 1）
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["script", p, "--wps", "0"]), 1)


class TitleGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()

    def test_xhs_too_long_warns(self):
        res = script_gate.gate_title("今天给大家分享一个超级好用的AI视频门禁工具，让你效率翻倍不踩坑！",
                                     platforms=["xiaohongshu"], rules=self.rules, keyword="门禁")
        ids = {c["id"]: c for c in res["checks"]}
        self.assertEqual(res["verdict"], "WARN")
        self.assertFalse(ids["title_max_chars"]["ok"])
        self.assertFalse(ids["title_core_position"]["ok"])
        self.assertFalse(ids["hashtags"]["ok"])

    def test_redline_blocks(self):
        res = script_gate.gate_title("全网第一好用的工具", platforms=["tiktok"], rules=self.rules)
        self.assertEqual(res["verdict"], "BLOCK")

    def test_tiktok_pass(self):
        text = "This 165th-place match changed everything #wheelchair #story #viral"
        res = script_gate.gate_title(text, platforms=["tiktok"], rules=self.rules)
        self.assertEqual(res["verdict"], "PASS", res["issues"])
        self.assertEqual(res["stats"]["hashtags"], 3)

    def test_hashtag_extra(self):
        res = script_gate.gate_title("Short title", platforms=["tiktok"], rules=self.rules,
                                     hashtags=["#a", "#b", "#c"])
        self.assertEqual(res["stats"]["hashtags"], 3)
        self.assertEqual(res["verdict"], "PASS")

    def test_unknown_platform_warns(self):
        res = script_gate.gate_title("hello", platforms=["myspace"], rules=self.rules)
        self.assertEqual(res["verdict"], "WARN")

    def test_render_title_md(self):
        res = script_gate.gate_title("A title here", platforms=["tiktok"], rules=self.rules)
        self.assertIn("#", script_gate.render_title_md(res))


class CoverGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = R.load_rules()
        try:
            from PIL import Image  # noqa: F401
            import numpy  # noqa: F401
            cls.has_pil = True
        except Exception:
            cls.has_pil = False

    def setUp(self):
        if not self.has_pil:
            self.skipTest("Pillow/numpy 未安装")
        import numpy as np
        from PIL import Image
        self._tmp = tempfile.mkdtemp(prefix="menjin_cover_")
        self.np, self.Image = np, Image

    def _save(self, arr, name):
        p = Path(self._tmp) / name
        self.Image.fromarray(arr).save(p)
        return str(p)

    def test_vertical_high_contrast_passes_tiktok(self):
        col = self.np.linspace(0, 255, 1920, dtype=self.np.uint8)
        arr = self.np.stack([self.np.repeat(col[:, None], 1080, axis=1)] * 3, axis=-1)
        res = cover_gate.gate_cover(self._save(arr, "ok.png"), platforms=["tiktok"], rules=self.rules)
        self.assertEqual(res["verdict"], "PASS", res["issues"])

    def test_horizontal_blocks_vertical_platform(self):
        arr = self.np.zeros((1080, 1920, 3), dtype=self.np.uint8)
        arr[:, :960] = 255
        res = cover_gate.gate_cover(self._save(arr, "wide.png"), platforms=["tiktok"], rules=self.rules)
        self.assertEqual(res["verdict"], "BLOCK")
        ids = {c["id"]: c for c in res["checks"]}
        self.assertFalse(ids["aspect"]["ok"])

    def test_secondary_platform_only_warns(self):
        arr = self.np.zeros((1920, 1080, 3), dtype=self.np.uint8)
        arr[:960] = 255
        res = cover_gate.gate_cover(self._save(arr, "vertical.png"), platforms=["tiktok", "youtube"], rules=self.rules)
        self.assertEqual(res["verdict"], "WARN")
        yt = [c for c in res["checks"] if c["platform"] == "youtube"]
        self.assertTrue(yt and all(c["severity"] == "WARN" for c in yt))

    def test_low_contrast_warns(self):
        arr = self.np.full((1920, 1080, 3), 128, dtype=self.np.uint8)
        res = cover_gate.gate_cover(self._save(arr, "flat.png"), platforms=["tiktok"], rules=self.rules)
        self.assertEqual(res["verdict"], "WARN")
        ids = {c["id"]: c for c in res["checks"]}
        self.assertFalse(ids["contrast"]["ok"])

    def test_render_cover_md(self):
        arr = self.np.full((1920, 1080, 3), 128, dtype=self.np.uint8)
        res = cover_gate.gate_cover(self._save(arr, "md.png"), platforms=["tiktok"], rules=self.rules)
        md = cover_gate.render_cover_md(res)
        self.assertIn("封面技术体检", md)


class ProfilesTests(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(profiles.resolve_project("AutoXu")[0], "autoxu")
        self.assertEqual(profiles.resolve_project("alanxu")[0], "autoxu")
        self.assertEqual(profiles.resolve_project("陆鸿")[0], "luhong")
        self.assertEqual(profiles.resolve_project("代码宣传片")[0], "code-promo")
        self.assertEqual(profiles.resolve_project("code_promo")[0], "code-promo")
        self.assertEqual(profiles.resolve_project("jiuyi")[0], "jiuyi")
        self.assertEqual(profiles.resolve_project("donghua")[0], "donghua")
        self.assertEqual(profiles.resolve_project(None)[0], "generic")

    def test_category(self):
        self.assertEqual(profiles.resolve_project("jiuyi")[1]["category"], "motion_graphics")
        self.assertEqual(profiles.resolve_project("luhong")[1]["category"], "dover")

    def test_unknown_project_raises(self):
        with self.assertRaises(KeyError):
            profiles.resolve_project("no-such-project")

    def test_out_dir_naming(self):
        _, luhong = profiles.resolve_project("luhong")
        self.assertEqual(profiles.out_dir_name(luhong, "20261226", "ep55_test_ride"), "20261226_luhong_ep55_test_ride")
        _, jiuyi = profiles.resolve_project("jiuyi")
        self.assertEqual(profiles.out_dir_name(jiuyi, "20261226", "es-02-v2"), "20261226_es-02-v2")

    def test_all_projects_listed(self):
        ids = {p["id"] for p in profiles.list_projects()}
        self.assertTrue({"generic", "autoxu", "luhong", "jiuyi", "code-promo", "donghua", "dabb"} <= ids)

    def test_dabb_wps(self):
        _, dabb = profiles.resolve_project("dabb")
        self.assertEqual(dabb["script"]["words_per_sec"], 4.2)


if __name__ == "__main__":
    unittest.main()