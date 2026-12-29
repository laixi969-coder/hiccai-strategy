"""Check inferred order separately from demand coverage."""
import json
import unittest
from pathlib import Path

from scripts.pyramid import analyze, render


EXAMPLE = Path(__file__).resolve().parents[1] / "assets" / "order.json"


class OrderTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.a, self.b = self.data["需求"]
        self.study = self.data["层级检验"]
        self.pair = self.study["对照"][0]
        self.groups = self.pair["四组"]

    def check_order(self, *order, shape=None):
        result = analyze(self.data)
        pair = result["层级检验"]["对照"][0]
        self.assertEqual(pair["方向"], list(order))
        self.assertEqual([row["本层"] for row in result["自下而上"]], [[name] for name in order])
        if shape is not None:
            self.assertEqual(pair["入围形态"], shape)
        return result

    def test_trial_orders_layers_but_survey_supplies_widths(self):
        result = self.check_order(self.a, self.b, shape="A单项门槛")
        self.assertEqual([r["累计人数"] for r in result["自下而上"]], [[140, 140], [120, 120]])
        self.assertIn("120 家", render(result))

    def test_swapping_single_feature_arms_reverses_order(self):
        g = self.groups
        g["仅A达标"], g["仅B达标"] = g["仅B达标"], g["仅A达标"]
        self.check_order(self.b, self.a, shape="B单项门槛")

    def test_reversing_survey_popularity_does_not_reverse_order(self):
        rows = self.data["组合明细"]
        rows[1]["人数"], rows[2]["人数"] = rows[2]["人数"], rows[1]["人数"]
        result = self.check_order(self.a, self.b)
        self.assertEqual(result["自下而上"][0]["累计人数"], [170, 170])

    def test_trial_without_survey_still_identifies_order(self):
        del self.data["样本量"], self.data["组合明细"]
        page = render(self.check_order(self.a, self.b))
        self.assertIn(self.a, page)
        self.assertIn(self.b, page)

    def test_trial_without_reach_or_thresholds_keeps_the_decision_open(self):
        del self.data["样本量"], self.data["组合明细"], self.study["阈值"]
        self.data.pop("建议", None)
        page = render(analyze(self.data))
        self.assertIn("覆盖未测", page)
        self.assertIn("未预设阈值", page)
        self.assertIn("产品取舍待定", page)
        self.assertNotIn("保留原格式 → 合并批注", page)
        self.assertNotIn("120 家", page)

    def test_decision_includes_only_the_supplied_actions_as_plain_text(self):
        self.data["建议"] = {"守住": "保留导出", "验证": "渠道同价试销", "暂缓": "<b>全量切换</b>"}
        page = render(analyze(self.data))
        self.assertIn("保留导出", page)
        self.assertIn("渠道同价试销", page)
        self.assertIn("&lt;b&gt;全量切换&lt;/b&gt;", page)
        self.assertNotIn("产品取舍待定", page)

    def test_positive_choice_interaction_alone_does_not_identify_a_gate(self):
        for arm in self.groups.values():
            del arm["入围"]
        self.check_order(shape="未测")

    def test_no_prior_thresholds_keep_uncertainty_but_cannot_rank(self):
        del self.study["阈值"]
        result = self.check_order(shape="未设阈值")
        self.assertIn("范围", result["层级检验"]["对照"][0]["差异百分点"]["有A加B"])
        self.assertIn("未预设阈值", render(result))

    def test_neither_joint_nor_interchangeable_gates_imply_order(self):
        self.groups["仅A达标"].update(入围=4, 选中=2)
        self.check_order(shape="并列门槛")
        for key in ("仅A达标", "仅B达标"):
            self.groups[key].update(入围=450, 选中=180)
        self.check_order(shape="任选其一")

    def test_zero_shortlists_in_tiny_arm_is_inconclusive(self):
        self.groups["仅B达标"].update(样本量=8, 入围=0, 选中=0)
        self.check_order(shape="未判定")

    def test_gain_without_a_must_be_precisely_negligible_in_both_directions(self):
        self.study["阈值"]["可忽略差异百分点"] = 0.6
        # Both estimates are within ±0.6 points, but their intervals extend outside it.
        for baseline, only_b in ((1, 3), (3, 1)):
            with self.subTest(baseline=baseline, only_b=only_b):
                self.groups["均未达标"]["选中"] = baseline
                self.groups["仅B达标"]["选中"] = only_b
                self.check_order()

    def test_both_required_gains_must_clear_the_useful_margin_with_uncertainty(self):
        # A 12-point estimate in either contrast does not establish a 10-point gain.
        for only_a, both in ((180, 180), (180, 252), (73, 360)):
            with self.subTest(only_a=only_a, both=both):
                self.groups["仅A达标"]["选中"] = only_a
                self.groups["均达标"]["选中"] = both
                self.check_order()

    def test_observation_or_unresolved_bypass_blocks_order(self):
        for design, bypass in (("观察", "未发现"), ("随机", "未查"), ("随机", "发现")):
            with self.subTest(design=design, bypass=bypass):
                self.pair.update(设计=design, 绕行检查=bypass)
                self.check_order()

    def test_shortlists_must_be_complete_and_include_all_choices(self):
        arm = self.groups["仅A达标"]
        del arm["入围"]
        with self.assertRaises(ValueError):
            analyze(self.data)
        arm["入围"] = arm["选中"] - 1
        with self.assertRaises(ValueError):
            analyze(self.data)

    def test_inverted_thresholds_are_invalid(self):
        thresholds = self.study["阈值"]
        for key, value in (("低入围上限%", 60), ("可忽略差异百分点", 12)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.study["阈值"] = dict(thresholds, **{key: value})
                analyze(self.data)

    def test_duplicate_pair_is_invalid_even_if_reversed(self):
        for a, b in ((self.a, self.b), (self.b, self.a)):
            with self.subTest(a=a, b=b), self.assertRaises(ValueError):
                self.study["对照"] = [self.pair, dict(self.pair, A=a, B=b)]
                analyze(self.data)

    def test_unknown_feature_is_invalid(self):
        self.pair["B"] = "未列出的需求"
        with self.assertRaises(ValueError):
            analyze(self.data)

    def test_same_sales_and_interaction_change_interpretation_with_shortlist(self):
        expected = self.check_order(self.a, self.b)["层级检验"]["对照"][0]
        for group in self.groups.values():
            group["入围"] = 570
        actual = self.check_order(shape="四组均高")["层级检验"]["对照"][0]
        self.assertEqual(actual["差异百分点"], expected["差异百分点"])
        self.assertNotIn("四格入围模式占比界限", actual)

    def test_original_denominators_and_pattern_bounds(self):
        result = self.check_order(self.a, self.b)["层级检验"]
        self.assertEqual(result["同时覆盖的比例数"], 8)
        test = result["对照"][0]
        self.assertEqual(test["四组"]["仅A达标"]["选中率%"]["估计"], 30)
        self.assertEqual(test["差异百分点"]["有A加B"]["估计"], 30)
        bounds = test["四格入围模式占比界限"]
        self.assertEqual(bounds["代入样本率%"], [57.5, 75])
        lo, hi = bounds["含抽样误差%"]
        self.assertLess(lo, 57.5)
        self.assertGreater(hi, 75)

    def test_multiple_pairs_are_not_stitched_into_a_chain(self):
        del self.data["样本量"], self.data["组合明细"]
        c = "同步归档"
        self.data["需求"].append(c)
        self.study["对照"].append(dict(self.pair, A=self.b, B=c))
        partial = analyze(self.data)["层级检验"]
        self.assertEqual(partial["自下而上"], [])
        self.assertEqual([p["方向"] for p in partial["对照"]], [[self.a, self.b], [self.b, c]])
        self.assertEqual(partial["同时覆盖的比例数"], 16)
        self.study["对照"].append(dict(self.pair, A=self.a, B=c))
        self.assertEqual(analyze(self.data)["自下而上"], [])
        self.study["对照"][-1] = dict(self.pair, A=c, B=self.a)
        cycle = analyze(self.data)["层级检验"]
        self.assertEqual(cycle["自下而上"], [])
        self.assertIn("循环", cycle["合图说明"])

    def test_unmeasured_nodes_are_visible_with_no_market_data(self):
        del self.data["样本量"], self.data["组合明细"]
        self.data["需求"].append("同步归档")
        self.pair["核查记录"] = "<script>alert(1)</script>"
        result = self.check_order(self.a, self.b)
        self.assertNotIn("累计人数", result["自下而上"][0])
        page = render(result)
        self.assertIn("同步归档", page)
        self.assertNotIn("<script>", page)

    def test_unattainable_bounds_are_not_treated_as_inconclusive_evidence(self):
        original = self.study["阈值"]
        for key, value in (("低入围上限%", 0), ("高入围下限%", 100),
                           ("可忽略差异百分点", 0), ("最小有用差异百分点", 50)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.study["阈值"] = dict(original, **{key: value})
                analyze(self.data)

    def test_manual_and_inferred_order_cannot_be_combined(self):
        self.data["层级"] = [{"本层": [name], "依据": "假设"} for name in (self.a, self.b)]
        with self.assertRaises(ValueError):
            analyze(self.data)
