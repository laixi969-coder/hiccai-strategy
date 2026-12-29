"""Offline behavioral checks. Run from the skill root with python3 -B -m unittest discover -s tests."""

import copy
import json
import unittest
from pathlib import Path

from scripts.priority import analyze, object_once


class PriorityTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "assets" / "priority.json"
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.row = self.data["方案"][1]

    def one(self):
        return analyze({"口径": "模拟", "方案": [self.row]})["明细"][0]

    def test_protect_and_invest_are_different(self):
        report = analyze(self.data)
        cold, pickup, flavor, lid = report["明细"]
        self.assertEqual(report["随机组数"], 8)
        self.assertEqual(report["可投入候选"], [pickup["名称"]])
        self.assertGreater(cold["相对偏好"], pickup["相对偏好"])
        self.assertEqual(cold["有缺口时行动率%"], 80)
        self.assertEqual(cold["每千机会行动数"], 40)
        self.assertEqual(cold["降级损失百分点"], 10)
        self.assertEqual(cold["升级增益百分点"], 0.5)
        self.assertEqual(cold["净增贡献估计"], -11600)
        self.assertEqual(pickup["净增贡献估计"], 25000)
        self.assertEqual(pickup["回本所需转化率%"], 22)
        self.assertEqual(pickup["净增贡献范围"], [14852.91, 35120.17])
        self.assertLess(flavor["净增贡献范围"][0], 0)
        self.assertGreater(flavor["净增贡献估计"], pickup["净增贡献估计"])
        self.assertNotIn("净增贡献估计", lid)

    def test_lower_reach_changes_decision(self):
        self.row["经营"]["覆盖"] = 20000
        self.assertEqual(self.one()["净增贡献估计"], -600)
        self.assertEqual(analyze(self.data)["可投入候选"], [])

    def test_exact_break_even_and_never_profitable(self):
        self.row["对照"] = {"设计": "随机", "现状": "0/100", "升级": "100/100"}
        self.row["经营"].update(新单贡献=0.3, 每机会成本=0.1, 固定投入=20000)
        result = self.one()
        self.assertEqual(result["回本所需转化率%"], 100)
        self.assertEqual(result["净增贡献范围"][1], 0)
        self.assertNotIn("提示", result)
        self.row["经营"]["固定投入"] += 1
        self.assertGreater(self.one()["回本所需转化率%"], 100)

    def test_one_success_does_not_justify_this_rollout(self):
        self.row["对照"] = {"设计": "随机", "现状": "0/10000", "升级": "1/100"}
        self.row["经营"].update(每机会成本=0, 固定投入=450)
        result = self.one()
        self.assertGreater(result["净增贡献估计"], 0)
        self.assertLess(result["净增贡献范围"][0], 0)

    def test_no_evidence_is_not_zero_effect(self):
        self.row["行为"].update(缺口=0, 行动=0)
        self.row["对照"] = {"设计": "观察", "现状": "20/100"}
        result = self.one()
        self.assertIsNone(result["有缺口时行动率%"])
        self.assertNotIn("升级增益百分点", result)
        self.assertEqual(result["回本所需变化百分点"], 2)
        del self.row["行为"]["行动"]
        self.assertNotIn("每千机会行动数", self.one())

    def test_no_automatic_approval(self):
        for status in ("不通过", "待核"):
            self.row["约束"] = status
            self.assertEqual(analyze(self.data)["可投入候选"], [])
        del self.row["约束"]
        self.assertEqual(analyze(self.data)["可投入候选"], [])
        self.row["约束"] = "通过"
        self.row["对照"]["设计"] = "观察"
        self.assertEqual(analyze(self.data)["可投入候选"], [])

    def test_dominance_and_ties(self):
        other = copy.deepcopy(self.row)
        other["名称"] = "另选"
        self.data["方案"] = [self.row, other]
        self.assertCountEqual(analyze(self.data)["可投入候选"], [self.row["名称"], "另选"])
        other["对照"]["升级"] = "9000/20000"
        self.assertEqual(analyze(self.data)["可投入候选"], ["另选"])

    def test_bad_inputs(self):
        for block, field, invalid in (
            ("行为", "行动", 301), ("行为", "机会", 0), ("取舍", "最重要", 300),
            ("经营", "覆盖", True), ("经营", "固定投入", -1), ("经营", "新单贡献", 0),
            ("对照", "现状", "5/3"), ("对照", "升级", "0/0"), ("对照", "设计", "未知"),
        ):
            case = copy.deepcopy(self.data)
            case["方案"][1][block][field] = invalid
            with self.subTest(field=field), self.assertRaises(ValueError):
                analyze(case)
        with self.assertRaises(ValueError):
            json.loads('{"机会":1,"机会":2}', object_pairs_hook=object_once)
