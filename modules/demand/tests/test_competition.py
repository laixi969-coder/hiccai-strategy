"""Run from the skill root with python3 -B -m unittest discover -s tests."""
import copy
import json
import unittest
from pathlib import Path

from scripts.competition import analyze, crossing


class CompetitionTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "assets" / "competition.json"
        self.data = json.loads(path.read_text(encoding="utf-8"))
        self.size, self.pickup, self.flavor = self.data["方案"]

    def test_portfolio_disagrees_with_single_item_sales(self):
        result = analyze(self.data)
        row = result["明细"][0]
        self.assertEqual(row["对手不动"]["本品变化百分点"]["差"], 14)
        self.assertEqual(row["对手不动"]["我方合计变化百分点"]["差"], 4)
        self.assertEqual(row["老品贡献变化"], -60000)
        self.assertEqual(row["对手不动"]["净增贡献"], -1800)
        self.assertEqual(result["可投入候选"], ["午间快取"])

    def test_two_counterfactuals_give_opposite_signs(self):
        result = analyze(self.data)
        self.assertEqual(result["同时界定的比例数"], 44)
        _, pickup, flavor = result["明细"]
        self.assertTrue(pickup["交付领先且可投入"])
        self.assertEqual(pickup["所列路径最低贡献下界"], 5562.6)
        self.assertEqual(flavor["对手不动"]["净增贡献"], 44000)
        self.assertEqual(flavor["我方诱发响应"]["净增贡献"], -11000)
        self.assertEqual(flavor["对手独立行动"]["净增贡献"], 25000)
        self.assertEqual(flavor["我方诱发响应"]["回本交点"]["响应覆盖%"], 80)
        self.assertEqual(flavor["我方诱发响应"]["对标选项净减少百分点"]["差"], -2)

    def test_missing_rival_only_is_not_zero(self):
        del self.pickup["响应"]["对手单改"]
        result = analyze(self.data)
        self.assertEqual(result["可投入候选"], [])
        self.assertNotIn("对手独立行动", result["明细"][1])
        self.pickup["响应"]["路径"] = "诱发"
        self.assertEqual(analyze(self.data)["可投入候选"], ["午间快取"])

    def test_one_shared_rival_action_one_counterfactual(self):
        self.flavor["响应"]["动作"] = self.pickup["响应"]["动作"]
        with self.assertRaises(ValueError):
            analyze(self.data)
        self.flavor["响应"]["对手单改"] = self.pickup["响应"]["对手单改"]
        analyze(self.data)

    def test_scale_one_cell_and_keep_all_point_effects(self):
        before = analyze(self.data)["明细"][1]
        cell = self.pickup["我方单改"]
        self.pickup["我方单改"] = {k: v//10 for k, v in cell.items()}
        after = analyze(self.data)["明细"][1]
        self.assertEqual(before["对手不动"]["净增贡献"], after["对手不动"]["净增贡献"])
        self.assertGreater(before["对手不动"]["净增贡献范围"][0],
                           after["对手不动"]["净增贡献范围"][0])

    def test_non_random_or_unverified_is_not_an_investment(self):
        for change in ({"设计": "观察"}, {"设计": "情景"}, {"约束": "不通过"}, {"约束": "待核"}):
            case = copy.deepcopy(self.data)
            case["方案"][1].update(change)
            with self.subTest(change=change):
                self.assertEqual(analyze(case)["可投入候选"], [])
        self.pickup["兑现"]["底线%"] = 99
        self.assertEqual(analyze(self.data)["可投入候选"], [])
        del self.pickup["兑现"]
        self.assertEqual(analyze(self.data)["可投入候选"], [])

    def test_market_growth_can_coexist_with_rival_growth(self):
        self.pickup["我方单改"].update(罐装饮料=12000, 不买=11000)
        moves = analyze(self.data)["明细"][1]["我方单改时其他选项净减少百分点"]
        self.assertEqual(moves["罐装饮料"]["差"], -2)
        self.assertEqual(sum(x["差"] for x in moves.values()), 8)

    def test_more_response_can_restore_profit(self):
        crossing_result = crossing(-3000, 7000)
        self.assertEqual(crossing_result["响应覆盖%"], 30)
        self.assertIn("低于", crossing_result["方向"])
        self.assertIsInstance(crossing(0, 0), str)

    def test_invalid_data(self):
        for key, bad in (("本品", True), ("不买", -1), ("未知", 0), ("老款", 0.5)):
            case = copy.deepcopy(self.data)
            case["原局"][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                analyze(case)
        del self.pickup["响应"]["双方都改"]["不买"]
        with self.assertRaises(ValueError):
            analyze(self.data)
