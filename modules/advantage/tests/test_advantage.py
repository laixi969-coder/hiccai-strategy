import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts.advantage import analyze, render

ROOT = Path(__file__).resolve().parents[1]


class AdvantageTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "assets/rental.json").read_text(encoding="utf-8"))
        self.tea = json.loads((ROOT / "assets/tea.json").read_text(encoding="utf-8"))
        self.winner = self.data["候选"][1]
        self.g = self.winner["记录"]
        self.label = self.winner["名称"]

    def test_desirable_feature_is_not_automatically_the_advantage(self):
        result = analyze(self.data)
        lookup, swap = result["候选"]
        self.assertEqual(lookup["双方相对原局百分点"], 0)
        self.assertEqual(lookup["核验"][1]["估计"], 15)
        self.assertEqual(swap["核验"][1]["估计"], 26)
        self.assertEqual(swap["双方相对原局百分点"], 20)
        self.assertEqual(result["入选方向"], self.label)
        self.assertIsNone(result["主打"])
        self.data["性质"] = "实测"
        self.assertEqual(analyze(self.data)["主打"], self.label)

    def test_missing_arms_do_not_inherit_evidence(self):
        r = analyze(self.tea)
        self.assertEqual(r["候选"][0]["核验"][0]["估计"], 15)
        self.assertIsNone(r["入选方向"])
        self.assertIn("同类结果", r["下一步"])
        for arm in self.g:
            with self.subTest(missing=arm):
                partial = copy.deepcopy(self.data)
                del partial["候选"][1]["记录"][arm]
                self.assertIsNone(analyze(partial)["入选方向"])

    def test_late_imitation_removes_lead(self):
        self.g["复测对手"] = "980/1000"
        self.assertIsNone(analyze(self.data)["入选方向"])

    def test_no_value_when_both_respond(self):
        self.g["双方"] = "200/1000"
        self.assertIsNone(analyze(self.data)["入选方向"])

    def test_positive_but_too_small_under_own_business_standard(self):
        self.g["停用"] = "880/1000"
        self.winner["阈值"]["能力"] = 20
        r = analyze(self.data)
        self.assertIsNone(r["入选方向"])
        self.assertIn("未达门槛", r["候选"][1]["结论"])

    def test_against_late_replication_and_tiny_samples(self):
        self.g["复测我方"] = "10/10"
        self.g["复测对手"] = "0/10"
        r = analyze(self.data)
        self.assertIsNone(r["入选方向"])
        self.assertEqual(r["候选"][1]["核验"][5]["状态"], "待复测")

    def test_defending_share_does_not_imply_growth(self):
        self.g.update(原局="500/1000", 仅我="750/1000", 仅对手="50/1000", 同等="100/1000", 双方="250/1000")
        r = analyze(self.data)
        self.assertEqual(r["候选"][1]["双方相对原局百分点"], -25)
        self.assertIn("防守", r["下一步"])
        self.assertIn("撤回", r["下一步"])

    def test_constraint_and_design_vetoes(self):
        self.data["性质"] = "实测"
        for key, val in [("设计", "观察"), ("约束", "待核"), ("约束", "不通过"), ("阈值", {})]:
            with self.subTest(key=key, value=val):
                edited = copy.deepcopy(self.data)
                edited["候选"][1][key] = val
                self.assertIsNone(analyze(edited)["主打"])
        self.data["底线"] = "待核"
        self.assertIsNone(analyze(self.data)["主打"])

    def test_multiple_passes_are_not_ranked_by_name_or_input_order(self):
        self.data["候选"][0] = dict(self.winner, 名称="另一方案")
        for _ in range(2):
            r = analyze(self.data)
            self.assertIsNone(r["入选方向"])
            self.assertIn("直接比较", r["下一步"])
            self.data["候选"].reverse()

    def test_missing_threshold_never_treated_as_zero(self):
        del self.winner["阈值"]["能力"]
        self.assertIsNone(analyze(self.data)["入选方向"])

    def test_bad_records_and_thresholds_are_rejected(self):
        for val in ["0/0","130/100","1.5/2","-1/2",True,None]:
            self.g["我方"] = val
            with self.assertRaises(ValueError):
                analyze(self.data)
        self.g["我方"] = "980/1000"
        for val in [0,-1,101,True,float("nan"),float("inf")]:
            self.winner["阈值"]["领先"] = val
            with self.assertRaises(ValueError):
                analyze(self.data)

    def test_html_does_not_execute_supplied_text(self):
        self.winner["名称"] = self.data["项目"] = self.winner["跟进"] = '<script>alert(1)</script>'
        report = render(analyze(self.data))
        self.assertNotIn("<script>",report)
        self.assertIn("&lt;script&gt;",report)
        self.assertIn("模拟案例",report)

    def test_script_runs_from_outside_skill(self):
        for case in ("rental", "tea"):
            cmd = [sys.executable, "-B", str(ROOT/"scripts/advantage.py"), str(ROOT/f"assets/{case}.json")]
            summary = json.loads(subprocess.check_output(cmd, cwd=ROOT.parent))
            report = subprocess.check_output(cmd+["--html"], cwd=ROOT.parent).decode()
            self.assertIn(summary["结论"], report)
            self.assertIn(summary["项目"], report)


if __name__ == "__main__":
    unittest.main()
