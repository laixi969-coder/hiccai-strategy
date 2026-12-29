"""Behavioral checks for task expansion and historical market denominators."""
import json
import unittest
from pathlib import Path

from scripts.creation import analyze


def example():
    return json.loads((Path(__file__).resolve().parents[1] / "assets" / "creation.json")
                      .read_text(encoding="utf-8"))


def archive():
    data = example()["品类档案"]
    del data["目标实验对比"], data["历史实验规则"]
    data["目标有信号"] = True
    return data


class CreationTests(unittest.TestCase):
    def test_factorial_effects_and_interaction(self):
        r = analyze(example())["任务实验"]
        self.assertEqual(r["累计"]["提醒加供给"]["任务"]["估计"], 21)
        self.assertEqual(r["累计"]["提醒加供给"]["判断"], "观察窗内支持持续新增")
        self.assertEqual(r["累计任务交互"]["估计"], 13)
        self.assertLess(r["累计任务交互"]["范围"][0], 0)
        for name, scene in (("有提醒时供给增益", 42), ("有供给时提醒增益", 18)):
            self.assertEqual([w[name]["任务"]["估计"] for w in r["各期"]], [7, 5, 5])
            self.assertEqual(r["累计"][name]["任务"]["估计"], 17)
            self.assertEqual(r["累计"][name]["目标场景"]["估计"], scene)

    def test_product_and_scene_gains_include_substitution(self):
        r = analyze(example())["任务实验"]
        product = r["累计"]["仅供给"]
        self.assertEqual(product["本品"]["估计"], 62)
        self.assertEqual(product["本品净增分解"], {
            "自家其他净减少": 14, "外部付费净减少": 21, "免费自办净减少": 23, "全部任务净增": 4})
        self.assertEqual(product["目标场景"]["估计"], 26)
        self.assertEqual(product["其他场景净变化"], -22)
        self.assertEqual(r["各期"][-1]["仅供给"]["任务"]["估计"], 0)
        self.assertEqual(product["判断"], "持续新增尚未证实")

    def test_paid_product_can_entirely_replace_self_service(self):
        d = example()["任务实验"]
        for wave in d["各期"]:
            arms = wave["分组"]
            arms["仅供给"] = dict(arms["对照"], 本品=6000, 免费自办=0)
        out = analyze({"任务实验": d})["任务实验"]["累计"]["仅供给"]
        self.assertEqual(out["本品"]["估计"], 90)
        self.assertEqual(out["付费"]["估计"], 90)
        self.assertEqual(out["任务"]["估计"], 0)
        self.assertEqual(out["本品净增分解"]["免费自办净减少"], 90)

    def test_initial_gain_reverses_in_later_periods(self):
        d = example()
        for wave in d["任务实验"]["各期"][1:]:
            row = wave["分组"]["提醒加供给"]
            row["免费自办"] -= 7000 - row["未完成"]
            row["未完成"] = 7000
        r = analyze(d)
        self.assertEqual([w["提醒加供给"]["任务"]["估计"] for w in r["任务实验"]["各期"]], [10, -5, -5])
        self.assertEqual(r["任务实验"]["累计"]["提醒加供给"]["任务"]["估计"], 0)
        self.assertEqual(r["品类档案"]["目标分层"], "无信号")

    def test_late_gains_only_make_up_for_early_losses(self):
        d = example()
        d["任务实验"]["各期"][0]["分组"]["提醒加供给"].update({"本品": 2200, "未完成": 8200})
        r = analyze(d)
        for wave in r["任务实验"]["各期"][-2:]:
            self.assertGreater(wave["提醒加供给"]["任务"]["范围"][0], 2)
        self.assertEqual(r["任务实验"]["累计"]["提醒加供给"]["任务"]["估计"], 0)
        self.assertEqual(r["品类档案"]["目标分层"], "无信号")

    def test_reminder_alone_explains_combined_task_gain(self):
        d = example()
        for wave in d["任务实验"]["各期"]:
            arms = wave["分组"]
            remaining = arms["提醒加供给"]["未完成"]
            arms["仅提醒"]["免费自办"] += arms["仅提醒"]["未完成"] - remaining
            arms["仅提醒"]["未完成"] = remaining
        d["品类档案"]["目标实验对比"] = "有提醒时供给增益"
        d["品类档案"]["历史实验规则"]["对比"] = "有提醒时供给增益"
        r = analyze(d)
        totals = r["任务实验"]["累计"]
        self.assertEqual(totals["提醒加供给"]["判断"], "观察窗内支持持续新增")
        self.assertEqual(totals["有提醒时供给增益"]["任务"]["估计"], 0)
        self.assertEqual(r["品类档案"]["参考层"], "无信号")

    def test_two_arms_with_unequal_sizes_and_no_scene(self):
        d = example()["任务实验"]
        del d["提醒"], d["目标场景"]
        d["组人数"] = {"仅供给": 20000, "对照": 40000}
        for wave in d["各期"]:
            arms = wave["分组"]
            del arms["仅提醒"], arms["提醒加供给"]
            for row in arms.values():
                del row["其中目标场景"]
            arms["对照"] = {k: 2*v for k, v in arms["对照"].items()}
        r = analyze({"任务实验": d})["任务实验"]
        self.assertEqual(r["累计"]["仅供给"]["任务"]["估计"], 4)
        self.assertNotIn("目标场景", r["累计"]["仅供给"])
        self.assertNotIn("累计任务交互", r)

    def test_nonrandom_designs_cannot_supply_a_signal(self):
        for design in ("观察", "情景"):
            d = example()
            d["任务实验"]["设计"] = design
            r = analyze({"任务实验": d["任务实验"]})["任务实验"]
            self.assertNotIn("范围", r["各期"][0]["有提醒时供给增益"]["任务"])
            self.assertNotIn("范围", r["累计任务交互"])
            self.assertEqual(r["累计"]["提醒加供给"]["判断"], "只报描述差异")
            with self.assertRaises(ValueError):
                analyze(d)

    def test_two_consecutive_ordinary_periods_required(self):
        d = example()
        d["任务实验"]["各期"][-2]["常态"] = False
        r = analyze({"任务实验": d["任务实验"]})["任务实验"]
        self.assertEqual(r["累计"]["提醒加供给"]["判断"], "常态观察期不足")
        with self.assertRaises(ValueError):
            analyze(d)
        d["任务实验"]["常态确认期数"] = 1
        with self.assertRaises(ValueError):
            analyze({"任务实验": d["任务实验"]})

    def test_invalid_scene_denominator_and_crossovers(self):
        for change in ({"其中目标场景": 14001}, {"未完成": 5999}, {"本品": 1, "免费自办": 5999}):
            d = example()["任务实验"]
            d["各期"][0]["分组"]["对照"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                analyze({"任务实验": d})

    def test_link_follows_selected_contrast_and_rejects_manual_override(self):
        d = example()
        self.assertEqual(analyze(d)["品类档案"]["目标分层"], "有信号")
        d["品类档案"]["目标实验对比"] = "仅供给"
        self.assertNotIn("参考层", analyze(d)["品类档案"])
        d["品类档案"]["历史实验规则"]["对比"] = "仅供给"
        self.assertEqual(analyze(d)["品类档案"]["目标分层"], "无信号")
        d["品类档案"] = archive()
        with self.assertRaises(ValueError):
            analyze(d)

    def test_incompatible_history_keeps_trial_but_suppresses_rates(self):
        for key, value in [("对比", "仅供给"), ("常态确认期数", 3), ("最低任务增量百分点", 4),
                           ("组人数", {"对照": 5000, "仅供给": 5000}), ("含目标场景", False),
                           ("各期常态", [True, True, True])]:
            d = example()
            d["品类档案"]["历史实验规则"][key] = value
            r = analyze(d)
            self.assertEqual(r["任务实验"]["累计"]["提醒加供给"]["任务"]["估计"], 21)
            self.assertEqual(r["品类档案"]["口径不符"], [key])
            self.assertNotIn("总体", r["品类档案"])
            self.assertNotIn("参考层", r["品类档案"])

    def test_only_mature_markets_count(self):
        r = analyze({"品类档案": archive()})["品类档案"]
        self.assertEqual(r["总体"]["成功数"], 49)
        self.assertEqual(r["总体"]["到期数"], 210)
        self.assertEqual(r["未到期市场数"], 60)
        self.assertEqual(r["有信号"]["历史成立率%"], 40)
        self.assertEqual(r["参考层"], "有信号")

    def test_backtest_uses_only_outcomes_known_at_registration(self):
        d = archive()
        before = analyze({"品类档案": d})["品类档案"]["滚动回测"]["检验批次"]
        self.assertEqual([row["期"] for row in before], [4, 5, 6, 7])
        self.assertEqual(before[0]["分层误差"], 0.141667)
        d["各批"][1]["有信号"] = "10/10"  # Registered in period 2, mature in period 5.
        after = analyze({"品类档案": d})["品类档案"]["滚动回测"]["检验批次"]
        self.assertEqual(before[0], after[0])
        self.assertNotEqual(before[1], after[1])

    def test_incomplete_or_entirely_pending_archive_has_no_estimate(self):
        for change in ({"登记完整且可比": False}, {"各批": [{"期": 9, "未到期": 30}]}):
            d = archive()
            d.update(change)
            r = analyze({"品类档案": d})["品类档案"]
            self.assertNotIn("总体", r)
            self.assertNotIn("参考层", r)

    def test_invalid_market_counts_or_maturity(self):
        for row in ({"期": 7, "有信号": "0/0"}, {"期": 7, "未到期": 20},
                    {"期": 8, "有信号": "2/10"}):
            d = archive()
            d["各批"] = [row]
            with self.subTest(row=row), self.assertRaises(ValueError):
                analyze({"品类档案": d})

    def test_split_must_improve_both_overall_and_target_errors(self):
        d = archive()
        d["成熟间隔"] = 1
        d["各批"] = [{"期": t, "有信号": f"{x}/10", "无信号": "0/10"}
                   for t, x in enumerate([7, 3, 3, 3], 1)]
        r = analyze({"品类档案": d})["品类档案"]
        scores = r["滚动回测"]
        self.assertLess(scores["分层Brier"], scores["总体Brier"])
        self.assertGreater(scores["目标层用分层Brier"], scores["目标层用总体Brier"])
        self.assertEqual(r["参考层"], "总体")
        d["目标有信号"] = False
        self.assertEqual(analyze({"品类档案": d})["品类档案"]["参考层"], "无信号")
        d["各批"] = [{"期": t, "有信号": f"{x}/10", "无信号": "5/10"}
                   for t, x in enumerate([0, 5, 5, 5], 1)]
        r = analyze({"品类档案": d})["品类档案"]
        scores = r["滚动回测"]
        self.assertGreater(scores["分层Brier"], scores["总体Brier"])
        self.assertLess(scores["目标层用分层Brier"], scores["目标层用总体Brier"])
        self.assertEqual(r["参考层"], "总体")

    def test_three_target_batches_required_even_with_perfect_split(self):
        d = archive()
        d["成熟间隔"] = 1
        d["各批"] = [{"期": t, "有信号": "10/10", "无信号": "0/10"} for t in range(1, 5)]
        del d["各批"][-1]["有信号"]
        r = analyze({"品类档案": d})["品类档案"]
        self.assertEqual(len(r["滚动回测"]["检验批次"]), 3)
        self.assertEqual(r["滚动回测"]["目标层检验批数"], 2)
        self.assertEqual(r["滚动回测"]["分层Brier"], 0)
        self.assertEqual(r["参考层"], "总体")
