"""Separate incremental value from the decision among feasible plans."""
import unittest

from scripts.growth import analyze


def case(rates, launch=0):
    # 100 opportunities, ten units of contribution per purchase, one period.
    plans = {}
    for key, rate in zip(("现状", "A", "B", "AB"), rates):
        plans[key] = {"首购率%": rate, "复购曲线%": [0], "每百客净推荐": 0,
                      "推荐每客成本": 0, "单次贡献": 10, "启动投入": launch if key == "AB" else 0,
                      "每期固定支出": 0, "每期产能": 100, "约束": "通过"}
    return {"口径": "模拟，单期，单位元", "需求A": "准时", "需求B": "合口味",
            "每期常规机会": [100], "期初首购人数": 0, "可开发新客": 100,
            "每期折现率%": 0, "增量垫资上限": 500, "方案": plans}


class GrowthValueTests(unittest.TestCase):
    def test_discount_preserves_additivity(self):
        for rates, discount in [((10, 20, 20, 30), 1), ((10, 20, 30, 40), 2)]:
            with self.subTest(discount=discount):
                d = case(rates)
                d["每期折现率%"] = discount
                result = analyze(d)
                self.assertEqual(result["情景"]["基准"]["净现值交互方向"], "零")
                self.assertIn("组合净增值等于", result["组合结论"])

    def test_exact_break_even_is_not_a_candidate(self):
        d = case((1, 0, 0, 11.2), 100)
        d["每期折现率%"] = 2
        d["增量垫资上限"] = 100
        result = analyze(d)
        report = result["情景"]["基准"]
        # (112 - 10) / 1.02 exactly covers the 100 paid at launch.
        self.assertIn("AB", result["约束与垫资均通过"])
        self.assertNotIn("AB", result["条件候选"])
        self.assertEqual(report["最佳可行替代"], ["现状"])
        self.assertEqual(report["组合表现"], "持平")
        self.assertIsNone(report["组合持续领先起始期"])

    def test_discounted_multiperiod_ties_and_a_real_small_expense(self):
        d = case((10, 10, 10, 10))
        d["每期折现率%"] = 2
        d["每期常规机会"] = [100, 0]
        # B and AB each earn 10.404 in period two, worth exactly 10 at launch.
        for key, plan in d["方案"].items():
            plan["复购曲线%"] = [10.404 if key in ("B", "AB") else 0, 0]
            plan["启动投入"] = 10 if key in ("B", "AB") else 0
        report = analyze(d)["情景"]["基准"]
        self.assertEqual(report["净现值交互方向"], "零")
        self.assertEqual(report["最佳可行替代"], ["现状", "A", "B"])
        self.assertEqual(report["组合表现"], "持平")
        d["方案"]["AB"]["每期固定支出"] = 1e-31
        report = analyze(d)["情景"]["基准"]
        self.assertEqual(report["净现值交互方向"], "负")
        self.assertEqual(report["组合表现"], "落后")

    def test_extra_value_and_best_alternative_are_different_questions(self):
        examples = [
            # rates, launch, purchase interaction, NPV interaction, sign, next best, gap, comparison
            ((10, 20, 20, 65), 500, 35, -150, "负", ["A", "B"], -50, "落后"),
            ((50, 70, 20, 55), 0, 15, 150, "正", ["A"], -150, "落后"),
            ((10, 20, 30, 40), 0, 0, 0, "零", ["B"], 100, "领先"),
            ((10, 20, 30, 55), 0, 15, 150, "正", ["B"], 250, "领先"),
            ((30, 30, 30, 30), 0, 0, 0, "零", ["现状", "A", "B"], 0, "持平"),
        ]
        for rates, cost, lift, value, sign, others, gap, rank in examples:
            with self.subTest(rates=rates):
                result = analyze(case(rates, cost))
                self.assertIn("仅测基准", result["组合结论"])
                report = result["情景"]["基准"]
                self.assertEqual(report["第1期输入首购率交互百分点"], lift)
                self.assertEqual(report["全期净现值交互"], value)
                self.assertEqual(report["净现值交互方向"], sign)
                self.assertEqual(report["最佳可行替代"], others)
                self.assertEqual(report["组合相对最佳可行替代"], gap)
                self.assertEqual(report["组合表现"], rank)

    def test_subcent_sign_and_comparison_survive_display_rounding(self):
        for rate, sign, rank in [(20.0001, "正", "领先"), (19.9999, "负", "落后")]:
            with self.subTest(rate=rate):
                result = analyze(case((10, 20, 10, rate)))
                report = result["情景"]["基准"]
                self.assertEqual(report["全期净现值交互"], 0)
                self.assertEqual(report["组合相对最佳可行替代"], 0)
                self.assertEqual(report["净现值交互方向"], sign)
                self.assertEqual(report["组合表现"], rank)
                self.assertIn("组合净现值高于" if rank == "领先" else "组合净现值低于", result["组合结论"])
        report = analyze(case((10, 20, 20.0001, 21)))["情景"]["基准"]
        self.assertEqual(report["最佳可行替代"], ["B"])

    def test_excluded_alternative_is_not_a_four_way_comparison(self):
        d = case((50, 70, 20, 55))
        del d["方案"]["A"]["约束"]
        result = analyze(d)
        self.assertIn("四案交互仅供试算", result["组合结论"])
        report = result["情景"]["基准"]
        self.assertEqual(report["最佳可行替代"], ["现状"])
        self.assertEqual(report["组合表现"], "领先")
        self.assertEqual(report["组合相对最佳可行替代"], 50)

    def test_funding_and_missing_alternatives_block_comparison(self):
        d = case((10, 20, 20, 90), 501)
        result = analyze(d)
        report = result["情景"]["基准"]
        self.assertEqual(report["净现值交互方向"], "正")
        self.assertEqual(report["最佳可行替代"], ["A", "B"])
        self.assertEqual(report["组合表现"], "组合未通过")
        self.assertIsNone(report["组合相对最佳可行替代"])
        self.assertNotIn("AB", result["条件候选"])
        self.assertIn("暂不列入", result["组合结论"])
        d["增量垫资上限"] = 501
        for key in ("现状", "A", "B"):
            d["方案"][key]["约束"] = "不通过"
        result = analyze(d)
        report = result["情景"]["基准"]
        self.assertEqual(report["组合表现"], "无可行替代")
        self.assertEqual(report["最佳可行替代"], [])
        self.assertIsNone(report["组合相对最佳可行替代"])
        self.assertIn("无法判断", result["组合结论"])

    def test_summary_counts_separate_outcomes_across_scenarios(self):
        d = case((50, 70, 20, 80))
        d["压力情景"] = [{"名称": "对手跟进", "起始期": 1, "调整": {"AB": {"首购率%": 55}}}]
        result = analyze(d)
        self.assertIn("其中 2 个情景", result["组合结论"])
        self.assertIn("组合在 1 个情景中严格领先", result["组合结论"])
        self.assertEqual(result["情景"]["基准"]["组合表现"], "领先")
        self.assertEqual(result["情景"]["对手跟进"]["组合表现"], "落后")
