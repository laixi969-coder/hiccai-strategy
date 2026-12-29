"""Decision-level counterexamples. Run in the demand module."""

import json
import unittest
from itertools import product
from pathlib import Path

from scripts.pyramid import analyze, render

ASSETS = Path(__file__).resolve().parents[1] / "assets"


def sample(name):
    return json.loads((ASSETS / (name + ".json")).read_text(encoding="utf-8"))


class PairTests(unittest.TestCase):
    def setUp(self):
        self.data = sample("pairs/pickup")
        self.study = self.data["层级检验"]
        self.trial = self.study["对照"][0]
        self.cash = self.trial["组合经营"]
        self.rows = self.trial["四组"]
        self.ab = self.cash["方案"]["均达标"]

    def outcome(self):
        return analyze(self.data)["层级检验"]["对照"][0]

    def findings(self):
        return self.outcome()["组合判断"]

    def set_rates(self, rates):
        for cell, rate in zip(self.rows.values(), rates):
            cell["选中"] = rate * 100

    def test_co_mentions_are_descriptive_only(self):
        record = {"口径": "同一问卷", "需求": ["口感", "提神"], "样本量": 3568}
        counts = [98, 1449, 115, 1906]
        groups = [
            {"要求": names, "人数": n} for names, n in zip([[], ["口感"], ["提神"], record["需求"]], counts)
        ]
        report = analyze(dict(record, 组合明细=groups))
        pair = report["两项"][0]
        self.assertEqual(pair["同时人数"], [1906, 1906])
        self.assertAlmostEqual(pair["超出独立参照百分点"], 0.158303, places=6)
        self.assertEqual(report["自下而上"], [])
        marginal = analyze(dict(record, 单项人数={"口感": 3355, "提神": 2021}))
        self.assertNotIn("独立参照%", marginal["两项"][0])

    def test_same_choice_margins_can_hide_distinct_response_types(self):
        # One mixture has no 0001 customers. The second has 20%. Both have a positive interaction.
        populations = [
            {"1000": 20, "0101": 20, "0011": 20, "0000": 40},
            {"1111": 20, "0001": 20, "0000": 60},
        ]
        for pop in populations:
            self.set_rates([sum(int(x[i]) * count for x, count in pop.items()) for i in range(4)])
            info = self.findings()
            self.assertEqual(info["选中互补"], "支持")
            self.assertEqual(info["仅组合才选"]["代入样本率%"], [0, 40])
            self.assertEqual(info["共同必要"], "是否达标未定")

    def test_all_pure_response_types_and_a_bypass(self):
        for pattern in product((0, 1), repeat=4):
            for cell, choice in zip(self.rows.values(), pattern):
                cell.update(入围=10000, 选中=choice * 10000)
            info = self.findings()
            for key, applies in (
                ("仅组合才选", pattern == (0, 0, 0, 1)),
                ("撤任一项即不选", pattern[1:] == (0, 0, 1)),
            ):
                self.assertEqual(info[key]["代入样本率%"], [100 * applies] * 2)
                lo, hi = info[key]["含抽样误差%"]
                self.assertLessEqual(lo, 100 * applies)
                self.assertGreaterEqual(hi, 100 * applies)

    def test_only_paying_together_does_not_order_the_shortlist(self):
        self.set_rates([1, 1, 1, 75])
        out = self.outcome()
        self.assertEqual(out["入围形态"], "四组均高")
        self.assertEqual(out["方向"], [])
        self.assertEqual(out["组合判断"]["仅组合才选"]["代入样本率%"], [72, 75])
        self.assertEqual(out["组合判断"]["共同必要"], "达到门槛")
        for threshold, expected in ((80, "低于门槛"), (73, "是否达标未定")):
            self.trial["组合门槛%"] = threshold
            self.assertEqual(self.findings()["共同必要"], expected)

    def test_joint_screen_without_sales(self):
        self.trial.update(绕行检查="未发现", 核查记录="模拟抽查缺项路径")
        for i, cell in enumerate(self.rows.values()):
            cell.update(入围=9000 if i == 3 else 100, 选中=0)
        out = self.outcome()
        self.assertEqual(out["入围形态"], "并列门槛")
        self.assertEqual(out["组合判断"]["共同必要"], "低于门槛")
        self.assertEqual(out["方向"], [])

    def test_directional_checks_distinguish_rejection_and_insufficient_precision(self):
        self.data = sample("order")
        trial = self.data["层级检验"]["对照"][0]
        rows = trial["四组"]
        info = self.findings()
        self.assertEqual(list(info["方向核验"].values()), ["支持"] * 3)
        path = info["仅基础入围未选且组合选中"]
        self.assertEqual(path["代入样本率%"], [3.5, 45])
        self.assertEqual(path["含抽样误差%"][0], 0)
        for picked, status in [(240, "未定"), (30, "反证")]:
            rows["均达标"]["选中"] = picked
            self.assertEqual(self.findings()["方向核验"]["有A加B"], status)
            self.assertEqual(self.outcome()["方向"], [])

    def test_reversing_features_reverses_only_direction(self):
        self.data = sample("order")
        trial = self.data["层级检验"]["对照"][0]
        base = self.outcome()
        rows = trial["四组"]
        rows["仅A达标"], rows["仅B达标"] = rows["仅B达标"], rows["仅A达标"]
        reverse = self.outcome()
        self.assertEqual(reverse["方向"], base["方向"][::-1])
        for k in ("仅组合才选", "选中交互百分点", "仅基础入围未选且组合选中"):
            self.assertEqual(reverse["组合判断"][k], base["组合判断"][k])

    def test_published_response_is_not_evidence_for_a_hierarchy_or_profit(self):
        self.data = sample("pairs/invitation")
        info = self.findings()
        self.assertEqual(info["选中交互百分点"]["估计"], 2.6)
        self.assertEqual(info["选中互补"], "未定")
        self.assertNotIn("经营试算", info)
        self.assertEqual(self.outcome()["方向"], [])

    def test_observations_cannot_name_a_causal_type(self):
        self.trial["设计"] = "观察"
        with self.assertRaises(ValueError):
            self.outcome()
        del self.trial["组合经营"]
        info = self.findings()
        self.assertEqual(info["选中互补"], "仅描述")
        self.assertNotIn("仅组合才选", info)
        self.assertNotIn("范围", info["选中交互百分点"])

    def test_profit_interaction_is_distinct_from_selection_and_dominance(self):
        for rates, cost, extra, gap, verdict in (
            ([10, 20, 20, 65], 5000, -1500, -500, "组合落后"),
            ([50, 70, 20, 55], 0, 1500, -1500, "组合落后"),
            ([10, 20, 30, 40], 0, 0, 1000, "组合领先"),
            ([10, 20, 30, 40], 1000, -1000, 0, "领先未定"),
        ):
            self.set_rates(rates)
            self.ab["固定投入"] = cost
            out = self.findings()["经营试算"]
            self.assertEqual(out["净贡献交互元"]["估计"], extra)
            self.assertEqual(out["组合相对最佳替代元"]["估计"], gap)
            self.assertEqual(out["判断"], verdict)

    def test_costs_on_all_opportunities_and_negative_margin(self):
        self.ab.update(单次贡献=-10, 每机会成本=2, 固定投入=12)
        info = self.findings()["经营试算"]
        net = info["四案净贡献元"]["均达标"]
        self.assertEqual(net["估计"], -8512)
        self.assertLess(net["范围"][0], -8512)
        self.assertGreater(net["范围"][1], -8512)
        self.assertEqual(info["点估计最佳替代"], ["仅A达标", "仅B达标"])

    def test_widest_alternative_may_not_be_the_point_winner(self):
        self.rows["仅B达标"].update(样本量=5, 入围=5, 选中=0)
        self.ab["固定投入"] = 0
        result = self.findings()["经营试算"]
        self.assertEqual(result["点估计最佳替代"], ["仅A达标"])
        self.assertEqual(result["组合相对最佳替代元"]["估计"], 4500)
        self.assertEqual(result["判断"], "领先未定")

    def test_feasibility_and_cost_validation(self):
        self.ab["固定投入"] = 0
        self.cash["四案可行"] = "待核"
        self.assertEqual(self.findings()["经营试算"]["判断"], "先核实四案可行性")
        for key, val in [("固定投入", -1), ("单次贡献", True), ("每机会成本", float("inf"))]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.ab[key] = val
                self.outcome()
            self.ab[key] = 0
        for v in (0, 100, True, "5", float("nan")):
            self.trial["组合门槛%"] = v
            with self.assertRaises(ValueError):
                self.outcome()
        del self.trial["组合门槛%"], self.ab["固定投入"]
        with self.assertRaises(ValueError):
            self.outcome()

    def test_native_business_report_escapes_labels(self):
        self.cash["口径"] = "<img src=x>"
        page = render(analyze(self.data))
        self.assertIn("组合落后", page)
        self.assertNotIn("<img", page)
        self.assertIn("&lt;img", page)

    def test_strict_quote_ceiling_and_choice_vs_saving(self):
        cash = self.findings()["经营试算"]
        cap = cash["组合固定投入上限元"]
        self.assertEqual(cap, 4198.74)
        self.ab["固定投入"] = cap
        self.assertEqual(self.findings()["经营试算"]["判断"], "组合领先")
        self.ab["固定投入"] = round(cap + 0.01, 2)
        self.assertEqual(self.findings()["经营试算"]["判断"], "领先未定")
        self.ab["固定投入"] = 0
        for card in self.cash["方案"].values():
            card["每机会成本"] = 10
        result = self.findings()["经营试算"]
        self.assertGreater(result["组合相对最佳替代元"]["范围"][0], 0)
        self.assertEqual(result["判断"], "组合未胜过暂缓")
        self.assertIsNone(result["组合固定投入上限元"])

    def test_infeasible_plans_never_approved(self):
        self.cash["四案可行"] = "不通过"
        self.ab["固定投入"] = 0
        info = self.findings()
        self.assertEqual(info["经营试算"]["净贡献互补"], "仅试算")
        self.assertEqual(info["暂停条件"]["状态"], "未过")

    def test_fixed_cost_savings_can_be_the_only_source_of_synergy(self):
        self.set_rates([10, 20, 30, 40])
        for key in ("仅A达标", "仅B达标"):
            self.cash["方案"][key]["固定投入"] = 800
        self.ab["固定投入"] = 800
        info = self.findings()
        self.assertEqual(info["选中互补"], "未定")
        self.assertEqual(info["经营试算"]["净贡献交互元"]["估计"], 800)
        self.assertEqual(info["经营试算"]["净贡献互补"], "支持")
        self.assertEqual(info["经营试算"]["判断"], "组合领先")

    def test_new_shortlists_can_explain_all_extra_sales(self):
        for row, s, y in zip(self.rows.values(), (0, 80, 0, 100), (0, 20, 0, 40)):
            row.update(入围=s * 100, 选中=y * 100)
        self.trial.update(绕行检查="未发现", 核查记录="模拟核查")
        info = self.findings()
        self.assertGreater(info["仅组合才选"]["含抽样误差%"][0], 0)
        self.assertEqual(info["仅基础入围未选且组合选中"]["含抽样误差%"][0], 0)
        self.assertIn("不能确认增选来自原先已入围的人", render(analyze(self.data)))
        self.trial["绕行检查"] = "发现"
        self.assertNotIn("仅基础入围未选且组合选中", self.findings())
