"""Run from the skill root with python3 -B -m unittest discover -s tests."""
import unittest

from scripts.pyramid import analyze, render


def layer(*needs):
    return {"本层": list(needs), "依据": "假设"}


def groups(*rows):
    return [{"要求": list(needs), "人数": count} for needs, count in rows]


class PyramidTests(unittest.TestCase):
    def setUp(self):
        self.base = {"口径": "模拟", "样本量": 20, "需求": ["A", "B", "C"]}
        self.exact = dict(self.base, 组合明细=groups(("AB", 6), ("A", 8), ("BC", 2), ("", 4)))
        self.marginal = dict(self.base, 单项人数={"A": 14, "B": 8, "C": 2})

    def check_pairs(self, result, expected):
        pairs = result["两项"]
        self.assertEqual(len(pairs), len(expected))
        self.assertEqual({"".join(sorted(p["需求"])): (p["同时人数"], p["任一人数"]) for p in pairs},
                         expected)

    def test_exact_counts_include_people_with_no_requirements_in_denominator(self):
        result = analyze(self.exact)
        self.assertEqual({k: (v["人数"], v["覆盖率%"]) for k, v in result["单项"].items()},
                         {"A": (14, 70), "B": (8, 40), "C": (2, 10)})
        self.check_pairs(result, {"AB": ([6, 6], [16, 16]), "AC": ([0, 0], [16, 16]),
                                  "BC": ([2, 2], [8, 8])})

    def test_identical_marginals_can_have_different_intersections(self):
        other = dict(self.base, 组合明细=groups(("ABC", 2), ("A", 12), ("B", 6)))
        for data, expected in ((self.exact, 6), (other, 2)):
            result = analyze(dict(data, 层级=[layer("A"), layer("B")]))
            self.assertEqual({k: v["人数"] for k, v in result["单项"].items()},
                             self.marginal["单项人数"])
            self.assertEqual(result["自下而上"][1]["累计人数"], [expected, expected])
            self.assertEqual(result["未分层"], ["C"])

    def test_marginals_only_bound_intersections_and_unions(self):
        self.check_pairs(analyze(self.marginal), {"AB": ([2, 8], [14, 20]),
                                                  "AC": ([0, 2], [14, 16]),
                                                  "BC": ([0, 2], [8, 10])})

    def test_no_layer_inference_from_frequency(self):
        for data in (self.exact, self.marginal):
            result = analyze(data)
            self.assertEqual(result["自下而上"], [])
            self.assertCountEqual(result["未分层"], ["A", "B", "C"])

    def test_all_candidates_without_an_order(self):
        self.assertEqual(analyze(self.exact)["全部候选"], {"同时人数": [0, 0], "任一人数": [16, 16]})
        self.assertEqual(analyze(self.marginal)["全部候选"], {"同时人数": [0, 2], "任一人数": [14, 20]})

    def test_unobserved_actions_are_not_zero(self):
        r = analyze(dict(self.exact, 缺口={"A": {"未满足": 7}}))["单项"]["A"]
        self.assertEqual(r["缺口率%"], 50)
        self.assertNotIn("已行动", r)
        self.assertNotIn("缺口中行动率%", r)

    def test_organization_and_project_units(self):
        for unit, data in [("家", dict(self.exact, 层级=[layer("A"), layer("B")])),
                           ("个项目", self.marginal)]:
            original = analyze(data)
            changed = analyze(dict(data, 计数单位=unit))
            self.assertEqual(original["计数单位"], "人")
            self.assertEqual(original["全部候选"], changed["全部候选"])
            page = render(changed)
            self.assertIn("20 " + unit, page)
            self.assertIn("14 " + unit, page)
            self.assertNotIn(" 人", page)

    def test_unit_label_handling(self):
        for invalid in (" ", 4, None, True):
            with self.assertRaises(ValueError):
                analyze(dict(self.exact, 计数单位=invalid))
        self.assertNotIn("<script>", render(analyze(dict(self.exact, 计数单位="<script>"))))

    def test_html_safely_renders_names_and_ranges(self):
        data = dict(self.marginal, 标题="<script>alert(1)</script>", 层级=[layer("A"), layer("B")])
        page = render(analyze(data))
        self.assertIn("2–8 人", page)
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_more_popular_upper_item_cannot_expand_cumulative_coverage(self):
        result = analyze(dict(self.exact, 层级=[layer("C"), layer("A")]))
        levels = result["自下而上"]
        self.assertEqual([r["本层"] for r in levels], [["C"], ["A"]])
        self.assertEqual([r["本层覆盖率%"] for r in levels], [[10, 10], [70, 70]])
        self.assertEqual([r["累计覆盖率%"] for r in levels], [[10, 10], [0, 0]])

    def test_require_all_items_within_and_across_layers(self):
        levels = [layer("A", "B"), layer("C")]
        exact = analyze(dict(self.exact, 层级=levels))
        self.assertEqual([r["累计人数"] for r in exact["自下而上"]], [[6, 6], [0, 0]])
        data = dict(self.base, 单项人数={"A": 19, "B": 18, "C": 17}, 层级=levels)
        bounds = analyze(data)["自下而上"]
        self.assertEqual([r["累计人数"] for r in bounds], [[17, 18], [14, 17]])
        self.assertEqual(bounds[-1]["累计覆盖率%"], [70, 85])

    def test_gap_rates_use_distinct_denominators_and_preserve_missing_data(self):
        items = analyze(dict(self.exact, 缺口={"A": {"未满足": 4, "已行动": 1}}))["单项"]
        self.assertEqual((items["A"]["未满足"], items["A"]["已行动"]), (4, 1))
        self.assertAlmostEqual(items["A"]["缺口率%"], 28.571429, places=6)
        self.assertEqual(items["A"]["缺口中行动率%"], 25)
        self.assertNotIn("未满足", items["B"])
        self.assertNotIn("已行动", items["B"])

    def test_zero_denominators_and_forced_overlap(self):
        gaps = {k: {"未满足": 0, "已行动": 0} for k in ("A", "B")}
        data = dict(self.base, 单项人数={"A": 20, "B": 0, "C": 7}, 缺口=gaps,
                    层级=[layer("A"), layer("C"), layer("B")])
        result = analyze(data)
        self.assertEqual([r["累计人数"] for r in result["自下而上"]], [[20, 20], [7, 7], [0, 0]])
        self.assertEqual(result["单项"]["A"]["缺口率%"], 0)
        self.assertIsNone(result["单项"]["A"]["缺口中行动率%"])
        self.assertIsNone(result["单项"]["B"]["缺口率%"])

    def test_exactly_one_source_and_valid_schema(self):
        for data in (self.base, dict(self.exact, **self.marginal), dict(self.exact, 错字=1),
                     dict(self.exact, 需求=["A", "B", "C", "A"]),
                     dict(self.exact, 需求=["A", "B", "C", " "]),
                     dict(self.base, 样本量=True, 单项人数={"A": 1, "B": 1, "C": 0}),
                     dict(self.base, 样本量=0, 单项人数={"A": 0, "B": 0, "C": 0})):
            with self.subTest(data=data), self.assertRaises(ValueError):
                analyze(data)

    def test_invalid_marginals(self):
        for counts in ({"A": 14, "B": 8}, {"A": 14, "B": 8, "C": 2, "D": 0},
                       *({"A": n, "B": 8, "C": 2} for n in (-1, True, 1.5, 21))):
            with self.subTest(counts=counts), self.assertRaises(ValueError):
                analyze(dict(self.base, 单项人数=counts))

    def test_exact_groups_must_be_unique_and_exhaustive(self):
        for rows in (groups(("A", 19)), groups(("A", 21)), groups(("AB", 6), ("BA", 14)),
                     groups(("AA", 20)), groups(("D", 20)), groups(("A", 0), ("B", 20)),
                     groups(("A", True), ("B", 19)), groups(("A", 1.5), ("B", 18.5)),
                     [{"要求": ["A"], "人数": 20, "错字": 1}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                analyze(dict(self.base, 组合明细=rows))

    def test_invalid_layers(self):
        for upper in ([], [layer()], [layer("A")], [layer("B", "B")], [layer("D")],
                      [{"本层": ["B"]}], [dict(layer("B"), 依据=" ")], [dict(layer("B"), 错字=1)]):
            with self.subTest(upper=upper), self.assertRaises(ValueError):
                analyze(dict(self.exact, 层级=[layer("A")] + upper))

    def test_gap_counts_must_be_nested_within_each_requirement(self):
        for key, missing, action in (("D", 0, 0), ("A", 15, 0), ("A", 4, 5), ("A", 4, -1),
                                     ("A", True, 0), ("A", 4, False), ("A", 2.5, 1)):
            with self.subTest(case=(key, missing, action)), self.assertRaises(ValueError):
                analyze(dict(self.marginal, 缺口={key: {"未满足": missing, "已行动": action}}))
