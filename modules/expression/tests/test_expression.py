import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.card import render
from scripts.expression import assess

ROOT = Path(__file__).resolve().parents[1]


def case(name="tea"):
    return json.loads((ROOT / "assets" / f"{name}.json").read_text(encoding="utf-8"))


def cli(source, *args):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "scripts" / "expression.py"), str(source), *args],
        check=False,
        capture_output=True,
        encoding="utf-8",
        cwd=ROOT.parent,
    )


class Decisions(unittest.TestCase):
    def test_simulated_cases_are_never_real_approval(self):
        for file in (ROOT / "assets").glob("*.json"):
            r = assess(case(file.stem))
            self.assertFalse(r["实测支持试用"])

    def test_rates_and_bounds(self):
        r = assess(case())
        self.assertTrue(r["满足试用条件"])
        lift = r["指标"]["增选"]
        self.assertAlmostEqual(lift["估计"], 12)
        self.assertAlmostEqual(lift["下界"], 9.175, delta=0.01)
        self.assertAlmostEqual(lift["上界"], 14.825, delta=0.01)
        self.assertEqual(r["指标"]["关键误读"]["估计"], 2)
        self.assertEqual(r["指标"]["正确复述"]["估计"], 90)

    def test_unequal_groups(self):
        d = case()
        d["试验"]["新版"] = [960, 3000]
        r = assess(d)
        self.assertAlmostEqual(r["指标"]["增选"]["估计"], 12)
        self.assertLess(r["指标"]["增选"]["下界"], 9.17)

    def test_all_readiness_combinations(self):
        d = case()
        # 使用合成数据遍历实测分支，结论仅用于软件测试。
        d["性质"] = "实测"
        for flags in itertools.product(("通过", "不符", "待核"), repeat=4):
            for key, flag in zip(d["核对"], flags):
                d["核对"][key][0] = flag
            r = assess(d)
            self.assertEqual(r["实测支持试用"], all(s == "通过" for s in flags))
            if d["核对"]["兑现"][0] == "不符":
                self.assertTrue(r["承诺停用"])

    def test_delivery_overrides_high_clicks(self):
        r = assess(case("warehouse"))
        self.assertEqual(r["指标"]["增选"]["结论"], "通过")
        self.assertTrue(r["承诺停用"])
        self.assertIn("停用", r["判断"])
        self.assertFalse(r["满足试用条件"])

    def test_visibility_before_title(self):
        r = assess(case("print"))
        self.assertIn("看见证据", r["判断"])
        self.assertFalse(r["指标"])

    def test_no_test_no_claim(self):
        d = case()
        del d["试验"]
        r = assess(d)
        self.assertIn("试读", r["判断"])
        self.assertFalse(r["满足试用条件"])

    def test_factual_accuracy_not_equivalent_to_increased_sales(self):
        r = assess(case("night"))
        self.assertIn("保留原说法", r["判断"])
        self.assertLess(r["指标"]["增选"]["上界"], 6)
        self.assertEqual(r["指标"]["正确复述"]["结论"], "通过")

    def test_proxies_cannot_win(self):
        d = case()
        d["试验"]["行为"] = "前置动作"
        r = assess(d)
        self.assertFalse(r["满足试用条件"])
        self.assertIn("真实选择", r["判断"])

    def test_not_random_or_not_verified(self):
        for field, value in (("设计", "同时改动"), ("设计", "观察"), ("核验", "待核"), ("核验", "不符")):
            d = case()
            d["试验"][field] = value
            r = assess(d)
            self.assertFalse(r["满足试用条件"])
            self.assertFalse(r["可作随机比较"])
            self.assertNotIn("下界", r["指标"]["增选"])
            self.assertIn("重新对照", r["判断"])

    def test_misunderstanding_escalates_even_if_nonrandom(self):
        d = case()
        d["试验"]["设计"] = "同时改动"
        d["试验"]["理解"] = {"正确": 0, "关键误读": 2000, "总数": 2000}
        r = assess(d)
        self.assertTrue(r["承诺停用"])
        self.assertIn("不能归因", r["理由"])

    def test_boundary_and_unrounded_decisions(self):
        d = case()
        u = d["试验"]["理解"]
        u["关键误读"] = 160
        r = assess(d)
        self.assertFalse(r["承诺停用"])
        self.assertFalse(r["满足试用条件"])
        u["关键误读"] = 161
        self.assertTrue(assess(d)["承诺停用"])

    def test_good_lift_cannot_offset_poor_understanding(self):
        d = case()
        d["试验"]["理解"]["正确"] = 1200
        r = assess(d)
        self.assertFalse(r["满足试用条件"])
        self.assertIn("没听明白", r["判断"])

    def test_small_counts_do_not_win(self):
        d = case()
        d["试验"].update({"原版": [0, 3], "新版": [3, 3]})
        r = assess(d)
        self.assertFalse(r["满足试用条件"])
        self.assertIn("证据还不够", r["判断"])

    def test_no_improvement_at_zero_threshold(self):
        d = case()
        d["试验"]["新版"] = d["试验"]["原版"]
        d["试验"]["预设"]["最低增选"] = 0
        self.assertFalse(assess(d)["满足试用条件"])


class Integrity(unittest.TestCase):
    def test_invalid_counts(self):
        for x in ([True, 5], [0, 0], [-1, 9], [3, 2], [1.5, 6], [1], None):
            d = case()
            d["试验"]["原版"] = x
            with self.assertRaises(ValueError):
                assess(d)
        d = case()
        d["试验"]["理解"]["正确"] = 1999
        with self.assertRaises(ValueError):
            assess(d)

    def test_disabled_or_bad_limits(self):
        for key, x in [
            ("最低复述", 0),
            ("最高误读", 100),
            ("最高误读", -1),
            ("最低增选", float("nan")),
            ("最低增选", True),
        ]:
            d = case()
            d["试验"]["预设"][key] = x
            with self.assertRaises(ValueError):
                assess(d)

    def test_reject_missing_or_wrong_fields(self):
        for key in ("凭证", "限制", "场景", "产品", "下一步", "核对"):
            d = case()
            del d[key]
            with self.assertRaises(ValueError):
                assess(d)
        d = case()
        d["新说法"] = d["原说法"]
        with self.assertRaises(ValueError):
            assess(d)

    def test_escaping(self):
        d = case()
        d["凭证"] = '<script>alert("x")</script>'
        result = render(d, assess(d))
        self.assertIn("&lt;script&gt;", result)
        self.assertNotIn("<script>", result)

    def test_repeated_field_in_json(self):
        with tempfile.TemporaryDirectory() as base:
            f = Path(base) / "bad.json"
            f.write_text('{"项目":"A","项目":"B"}', encoding="utf-8")
            out = cli(f)
            self.assertNotEqual(out.returncode, 0)
            self.assertIn("重复字段", out.stderr)

    def test_cli_from_another_directory(self):
        for src in (ROOT / "assets").glob("*.json"):
            resp = cli(src)
            self.assertEqual(resp.returncode, 0, resp.stderr)
            data = json.loads(resp.stdout)
            html = cli(src, "--html")
            self.assertEqual(html.returncode, 0, html.stderr)
            self.assertIn("模拟演示", html.stdout)
            for value in data["样稿"].values():
                self.assertIn(value, html.stdout)
            self.assertIn(data["判断"], html.stdout)
