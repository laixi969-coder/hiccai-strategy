"""Offline cohort, feedback and cash-flow tests. Run with python3 -B -m unittest discover -s tests."""
import copy
import json
import unittest
from pathlib import Path

from scripts.growth import PLANS, analyze


def example():
    return json.loads((Path(__file__).resolve().parents[1] / "assets" / "growth.json").read_text(
        encoding="utf-8"))


def simple():
    plan = {"首购率%": 100, "复购曲线%": [0, 0, 0], "每百客净推荐": 0,
            "单次贡献": 10, "推荐每客成本": 0, "启动投入": 0,
            "每期固定支出": 0, "每期产能": 500, "约束": "通过"}
    return {"口径": "模拟", "需求A": "及时", "需求B": "合口味",
            "每期常规机会": [100, 0, 0], "期初首购人数": 0, "可开发新客": 500,
            "每期折现率%": 0, "增量垫资上限": 5000, "明细": True,
            "方案": {k: copy.deepcopy(plan) for k in PLANS}}


def base(data):
    return analyze(data)["情景"]["基准"]


class GrowthTests(unittest.TestCase):
    def test_investment_can_pay_back_before_it_leads(self):
        out = analyze(example())
        self.assertEqual(out["条件候选"], ["AB", "A", "B"])
        ref = out["情景"]["基准"]
        self.assertEqual(ref["组合持续领先起始期"], 9)
        self.assertEqual(ref["方案"]["AB"]["持续回本期"], 6)
        self.assertEqual(ref["全期净现值交互"], 11424.25)
        self.assertEqual(ref["组合相对最佳可行替代"], 17381.09)
        self.assertEqual(out["筛选"]["AB"]["最低相对净现值"], 32663.12)
        self.assertLess(ref["方案"]["AB"]["关闭两条反馈后相对现状净现值"],
                        ref["方案"]["A"]["关闭两条反馈后相对现状净现值"])

    def test_reactivation_and_last_age(self):
        d = simple()
        d["方案"]["A"]["复购曲线%"] = [0, 30, 0]
        rows = base(d)["方案"]["A"]["逐期"]
        self.assertEqual([v["付费"] for v in rows], [100, 0, 30])

    def test_referrals_arrive_next_period_and_cannot_exceed_market(self):
        d = simple()
        d["期初首购人数"] = 30
        d["可开发新客"] = 150
        d["方案"]["A"].update(每百客净推荐=80, 推荐每客成本=2)
        row = base(d)["方案"]["A"]
        self.assertEqual([v["推荐新客"] for v in row["逐期"]], [0, 50, 0])
        self.assertEqual(row["累计首次购买"], 150)
        self.assertEqual(row["净现值"], 1400)

    def test_capacity_and_priority_of_returning_buyers(self):
        d = simple()
        d["期初首购人数"] = 40
        d["期初在途推荐"] = 20
        d["方案"]["A"].update({"每期产能": 50, "复购曲线%": [100, 0, 0]})
        first = base(d)["方案"]["A"]["逐期"][0]
        self.assertEqual((first["复购"], first["常规新客"], first["推荐新客"]), (40, 10, 0))
        self.assertEqual(first["剩余新客池"], 490)
        self.assertEqual(first["未接需求"], 110)

    def test_lagged_learning_and_decay(self):
        d = simple()
        d["方案"]["B"]["积累"] = {"每期遗忘%": 100, "半效单量": 100,
                                   "每单最多节省": 4, "首轮复购最多提升百分点": 20}
        rows = base(d)["方案"]["B"]["逐期"]
        self.assertEqual(rows[0]["每单节省"], 0)
        self.assertEqual(rows[1]["复购"], 10)
        self.assertEqual(rows[1]["经营现金流"], 120)
        self.assertAlmostEqual(rows[2]["每单节省"], 0.36)

    def test_symmetric_shutdown_preserves_baseline_and_sunk_invitations(self):
        d = simple()
        d["期初在途推荐"] = 10
        for plan in d["方案"].values():
            plan["每百客净推荐"] = 20
        d["方案"]["A"]["推荐每客成本"] = 1
        rows = base(d)["方案"]
        self.assertEqual(rows["A"]["关闭两条反馈后相对现状净现值"], -10)
        self.assertEqual(rows["B"]["两条反馈合计增值"], 0)

    def test_launch_paid_once_and_future_cash_discounted(self):
        d = simple()
        d["每期折现率%"] = 10
        d["方案"]["AB"].update(单次贡献=12, 启动投入=100)
        row = base(d)["方案"]["AB"]
        self.assertEqual(row["相对现状净现值"], round(200/1.1-100, 2))
        self.assertEqual(row["持续回本期"], 1)

    def test_shock_does_not_rewrite_history_or_erase_pending_referrals(self):
        d = simple()
        d["方案"]["A"]["每百客净推荐"] = 50
        d["压力情景"] = [{"名称": "停止拉新", "起始期": 2,
                          "调整": {"A": {"每百客净推荐": 0}}}]
        cases = analyze(d)["情景"]
        path = cases["停止拉新"]["方案"]["A"]["逐期"]
        self.assertEqual(path[:2], cases["基准"]["方案"]["A"]["逐期"][:2])
        self.assertEqual([v["推荐新客"] for v in path], [0, 50, 0])

    def test_early_recovery_then_loss_does_not_count_as_payback(self):
        d = simple()
        d["方案"]["A"].update(单次贡献=12, 每期固定支出=90, 启动投入=50)
        row = base(d)["方案"]["A"]
        self.assertIsNone(row["持续回本期"])
        self.assertEqual(row["峰值增量垫资"], 120)

    def test_funding_and_impossible_options(self):
        d = example()
        d["增量垫资上限"] = 18000
        self.assertEqual(analyze(d)["条件候选"], ["A", "B"])
        self.assertIsNone(base(d)["组合相对最佳可行替代"])
        d["增量垫资上限"] = 18500
        d["方案"]["A"].update(约束="不通过", 单次贡献=100)
        self.assertEqual(base(d)["组合相对最佳可行替代"], 41938.01)
        for v in d["方案"].values():
            v["约束"] = "不通过"
        result = analyze(d)
        self.assertEqual(result["约束与垫资均通过"], [])
        self.assertEqual(result["条件候选"], [])

    def test_complementarity_does_not_imply_investing(self):
        d = simple()
        for k in ("A", "B", "AB"):
            d["方案"][k]["启动投入"] = 500
        result = analyze(d)
        self.assertEqual(result["情景"]["基准"]["全期净现值交互"], 500)
        self.assertEqual(result["条件候选"], [])

    def test_invalid_parameters(self):
        for field, bad in [("首购率%", 101), ("复购曲线%", [1]), ("每期产能", True),
                           ("每百客净推荐", -1), ("单次贡献", float("nan")), ("错字", 1)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                d = simple()
                d["方案"]["B"][field] = bad
                analyze(d)
        d = example()
        d["方案"]["AB"]["积累"]["首轮复购最多提升百分点"] = 50
        with self.assertRaises(ValueError):
            analyze(d)
