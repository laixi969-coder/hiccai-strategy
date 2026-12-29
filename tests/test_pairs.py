"""One decision book must preserve both the demand evidence and its limits."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.report import render
from scripts.strategy import evaluate

ROOT = Path(__file__).resolve().parents[1]
DEMAND = ROOT / "modules" / "demand"


class Integration(unittest.TestCase):
    def setUp(self):
        self.case = json.loads((ROOT / "assets/tea.json").read_text(encoding="utf-8"))
        self.trial = self.case["证据"]["需求"]["数据"]["层级检验"]["对照"][0]
        self.cash = {
            "口径": "测试，四案同口径",
            "机会数": 1000,
            "四案可行": "通过",
            "方案": {k: {"单次贡献": 2, "固定投入": 0, "每机会成本": 0} for k in self.trial["四组"]},
        }

    def test_existing_books_show_selection_but_never_invent_bundle_profit(self):
        result = evaluate(self.case)
        findings = result["阶段"]["需求"]["组合判断"]
        self.assertIn("仅组合才选", findings)
        self.assertNotIn("经营试算", findings)
        self.assertIn("未核算四案净贡献", render(result))
        self.assertTrue(result["产品核算通过"])

    def test_precommitted_joint_threshold_narrows_only(self):
        self.trial["组合门槛%"] = 99
        result = evaluate(self.case)
        self.assertEqual(result["首个阻断"], "需求")
        self.assertEqual(result["阶段"]["需求"]["状态"], "未过")
        self.assertFalse(result["产品核算通过"])
        self.trial["组合门槛%"] = 1
        self.trial["绕行检查"] = "未查"
        self.assertEqual(evaluate(self.case)["首个阻断"], "需求")

    def test_known_loss_wins_over_uncertainty_and_stops_downstream_adoption(self):
        self.trial["组合经营"] = self.cash
        self.trial["组合门槛%"] = 30
        self.cash["方案"]["均达标"]["固定投入"] = 2000
        self.cash["口径"] = "<script>1</script>"
        for through in ("demand", "advantage", None):
            result = evaluate(self.case, through=through)
            demand = result["阶段"]["需求"]
            self.assertEqual(result["首个阻断"], "需求")
            self.assertEqual(demand["状态"], "未过")
            self.assertIn("是否达标未定", demand["说明"])
            self.assertIn("未胜过暂缓", demand["说明"])
            self.assertNotIn("<script>", render(result))
            self.assertIn("不与竞争收益相加", render(result))

    def test_no_addition_to_competition_value(self):
        before = evaluate(self.case)
        self.trial["组合经营"] = self.cash
        after = evaluate(self.case)
        self.assertEqual(after["首个阻断"], None)
        self.assertEqual(before["阶段"]["竞争"], after["阶段"]["竞争"])
        self.assertIn("组合领先", render(after))

    def test_native_cli_equivalence_for_both_pair_examples(self):
        def run(script):
            return subprocess.check_output([sys.executable, "-B", script, path, "--html"])

        for name in ("invitation", "pickup"):
            path = DEMAND / "assets/pairs" / (name + ".json")
            self.assertEqual(run(ROOT / "scripts/strategy.py"), run(DEMAND / "scripts/pyramid.py"))
