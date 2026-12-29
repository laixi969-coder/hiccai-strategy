"""Behavior at the boundaries between a lead, parity, and a defensible recommendation."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts.advantage import analyze, render

ROOT = Path(__file__).resolve().parents[1]


def sample(name):
    return json.loads((ROOT / f"assets/{name}.json").read_text(encoding="utf-8"))


def check(row, key):
    return next(t for t in row["核验"] if t["项目"] == key)


class DiscoveryTests(unittest.TestCase):
    def test_real_notes_only_ever_produce_a_hypothesis(self):
        data = sample("orders")
        data.update(性质="实测", 候选=[])
        r = analyze(data)
        self.assertIsNone(r["主打"])
        self.assertIsNone(r["入选方向"])
        self.assertEqual(r["优先验证"], data["线索"][0]["结果"])
        self.assertEqual(r["发现"][0]["做法"], ["按教室分箱", "箱外贴版本清单"])
        self.assertIn("原供应商", r["下一步"])

    def test_unresolved_prerequisite_precedes_discovery(self):
        result = analyze(dict(sample("orders"), 底线="待核"))
        self.assertIsNone(result["优先验证"])
        self.assertIn("先核对入围条件", render(result))

    def test_no_shared_outcome_no_invented_combination(self):
        data = sample("orders")
        data["线索"] = data["线索"][:3]
        data["线索"][2]["结果"] = "减少装车时间"
        self.assertIsNone(analyze(data)["优先验证"])
        data["线索"] = [{"入口": "企业能力", "事实": "<script>alert(1)</script>"}]
        r = analyze(data)
        self.assertFalse(r["发现"])
        self.assertNotIn("<script>", render(r))
        self.assertIn("&lt;script&gt;", render(r))

    def test_no_candidate_or_notes_starts_with_a_specific_order(self):
        data = sample("rental")
        data["候选"] = []
        r = analyze(data)
        self.assertIsNone(r["主打"])
        self.assertIn("一笔", r["下一步"])
        self.assertIn("尚缺记录", render(r))

    def test_discovery_cli_includes_each_input_without_fabricating_rates(self):
        data = sample("orders")
        html = subprocess.check_output(
            [sys.executable, "-B", str(ROOT/"scripts/advantage.py"), str(ROOT/"assets/orders.json"), "--html"],
            cwd=ROOT.parent).decode()
        for note in data["线索"]:
            self.assertIn(note["事实"], html)
        self.assertNotIn("期末履约差", html)

    def test_mixed_inputs_do_not_silently_drop_evidence(self):
        with self.assertRaises(ValueError):
            analyze(dict(sample("tea"), 线索=sample("orders")["线索"]))


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.data = sample("rental")
        self.row = self.data["候选"][1]
        self.g = self.row["记录"]

    def test_decomposition_does_not_require_a_gain_at_parity(self):
        self.g["同等"] = "240/1000"
        result = analyze(self.data)
        row = result["候选"][1]
        self.assertEqual(row["补齐增选百分点"], 0)
        self.assertEqual(check(row, "相对增选")["估计"], 26)
        self.assertEqual(result["入选方向"], self.row["名称"])

    def test_one_point_is_inconclusive_then_below_target(self):
        self.g["同等"] = "490/1000"
        for factor, expected in [(1, "待复测"), (5, "未过")]:
            with self.subTest(factor=factor):
                self.g.update(同等=f"{490*factor}/{1000*factor}", 双方=f"{500*factor}/{1000*factor}")
                r = analyze(self.data)
                row = r["候选"][1]
                self.assertIsNone(r["入选方向"])
                self.assertEqual(check(row, "跟进后增选")["估计"], 26)
                self.assertEqual(row["补齐增选百分点"], 25)
                self.assertEqual(check(row, "相对增选")["估计"], 1)
                self.assertEqual(check(row, "相对增选")["状态"], expected)

    def test_parity_needs_a_definition_and_a_separate_standard(self):
        for location, key in [(self.row, "同等口径"), (self.row["阈值"], "相对增选"), (self.g, "同等")]:
            old = location.pop(key)
            result = analyze(self.data)
            self.assertIsNone(result["入选方向"])
            self.assertIn("同等", result["下一步"] + render(result))
            location[key] = old

    def test_unchecked_parity_is_not_an_advantage(self):
        self.data["性质"] = "实测"
        for key, value in [("同等可比", "待核"), ("同等可比", "不通过"), ("同等口径", "待核")]:
            data = copy.deepcopy(self.data)
            data["候选"][1][key] = value
            result = analyze(data)
            self.assertIsNone(result["主打"])
            self.assertIn("可比性", render(result))
            self.assertIn("待核", render(result).split("<details>")[0])
        self.row.pop("同等可比")
        self.assertIsNone(analyze(self.data)["主打"])

    def test_v1_records_retain_their_evidence_without_assuming_parity(self):
        for row in self.data["候选"]:
            del row["同等可比"], row["同等口径"], row["阈值"]["相对增选"], row["记录"]["同等"]
        result = analyze(self.data)
        self.assertIsNone(result["入选方向"])
        tested = result["候选"][1]
        self.assertEqual(check(tested, "跟进后增选")["估计"], 26)
        self.assertEqual(check(tested, "相对增选")["状态"], "未测")
        self.assertNotIn("补齐增选百分点", tested)
        self.assertIn("同等", result["下一步"])

    def test_an_unsupported_parity_control_cannot_supply_a_partial_gain(self):
        self.row["同等可比"] = "不通过"
        del self.g["双方"]
        result = analyze(self.data)
        self.assertNotIn("补齐增选百分点", result["候选"][1])
        self.assertIsNone(result["入选方向"])

    def test_negative_relative_effect_cancels_an_apparent_winner(self):
        self.g["同等"] = "600/1000"
        r = analyze(self.data)
        self.assertIsNone(r["入选方向"])
        self.assertEqual(check(r["候选"][1], "相对增选")["估计"], -10)

    def test_observations_cannot_prove_superiority(self):
        self.row["设计"] = "观察"
        r = analyze(self.data)
        self.assertIsNone(r["入选方向"])
        self.assertNotIn("范围", check(r["候选"][1], "相对增选"))

    def test_bundle_must_beat_either_component_and_keep_its_attribution(self):
        data = sample("combination")
        r = analyze(data)
        self.assertIsNotNone(r["入选方向"])
        self.assertEqual(check(r["候选"][0], "增加乙的贡献")["估计"], 17)
        self.assertEqual(check(r["候选"][0], "增加甲的贡献")["估计"], 30)
        for key in ["仅甲", "仅乙"]:
            partial = copy.deepcopy(data)
            g = partial["候选"][0]["记录"]
            del g[key]
            self.assertIsNone(analyze(partial)["入选方向"])
            g[key] = "990/1000"
            self.assertIsNone(analyze(partial)["入选方向"])

    def test_bad_bundle_or_stray_arm_is_rejected(self):
        for combo in [{"甲": "X", "乙": "X"}, {"甲": "X"}, None]:
            self.row["组合"] = combo
            with self.assertRaises(ValueError):
                analyze(self.data)
        del self.row["组合"]
        self.g["仅乙"] = "3/4"
        with self.assertRaises(ValueError):
            analyze(self.data)

    def test_feasibility_boundary_is_aligned_with_real_analysis(self):
        for n, possible in [(100, False), (323, False), (324, True)]:
            with self.subTest(n=n):
                plan = analyze(self.data, n)
                self.assertNotIn("入选方向", plan)
                test = check(plan["候选"][1], "自身达标")
                self.assertEqual(test["理想最低每组数"], 324)
                self.assertEqual(test["状态"] == "理论可达", possible)
                self.g["我方"] = f"{n}/{n}"
                observed = check(analyze(self.data)["候选"][1], "自身达标")
                self.assertEqual(observed["状态"] == "通过", possible)
                self.assertEqual(bool(observed.get("满分也不足")), not possible)

    def test_perfect_threshold_and_invalid_plan_sizes(self):
        self.row["阈值"]["达标"] = 100
        test = check(analyze(self.data, 1000000)["候选"][1], "自身达标")
        self.assertIsNone(test["理想最低每组数"])
        self.assertEqual(test["状态"], "样本不足")
        for n in (0, -1, 2.5, True):
            with self.assertRaises(ValueError):
                analyze(self.data, n)

    def test_cli_plan_is_a_pretest_not_an_investment_recommendation(self):
        cmd = [sys.executable, "-B", str(ROOT/"scripts/advantage.py"),
               str(ROOT/"assets/rental.json"), "--plan", "100"]
        out = json.loads(subprocess.check_output(cmd, cwd=ROOT.parent))
        self.assertEqual(out["每组计划数"], 100)
        self.assertNotIn("主打", out)
        self.assertEqual(check(out["候选"][1], "自身达标")["状态"], "样本不足")
        self.assertNotIn("估计", check(out["候选"][1], "自身达标"))


if __name__ == "__main__":
    unittest.main()
