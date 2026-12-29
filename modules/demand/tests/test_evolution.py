"""Offline checks for changing standards, mixed samples and one-step projections."""
import copy
import json
import unittest
from pathlib import Path

from scripts.evolution import analyze


def example():
    return json.loads((Path(__file__).resolve().parents[1] / "assets" / "evolution.json")
                      .read_text(encoding="utf-8"))


def single(gains):
    d = example()
    del d["体验实验"]
    d["固定权重%"] = {"同一市场": 100}
    d["各期"] = [{"期": i, "客群": {"同一市场": {
        "低档": "3000/10000", "达标": "4000/10000", "升级": f"{4000+gain*100}/10000"
    }}} for i, gain in enumerate(gains, 1)]
    return d


class EvolutionTests(unittest.TestCase):
    def test_standardized_aggregate_and_signals(self):
        r = analyze(example())
        last = r["各期"][-1]
        self.assertEqual(last["样本直接汇总"]["升级增益"], 11.6)
        self.assertEqual(last["固定构成"]["升级增益"]["估计"], 8.4)
        self.assertEqual(r["固定构成末期减首期"]["降级损失"]["估计"], 7.4)
        self.assertEqual(r["固定构成判断"]["角色"], "从加分项转为基本要求的信号")
        self.assertIn("越过", r["各群判断"]["急用补货"]["更高档"])
        self.assertIn("低于", r["各群判断"]["家庭补货"]["更高档"])
        self.assertTrue(r["下期推演"]["是否越线的判断不一致"])

    def test_composition_shift_alone_does_not_signal_evolution(self):
        d = example()
        for t, row in enumerate(d["各期"]):
            for name, size in (("家庭补货", 8-t), ("急用补货", t+2)):
                fast = name == "急用补货"
                values = [90, 25, 50, 50, 70] if fast else [20, 20, 30, 40, 42]
                row["客群"][name] = {k: f"{v*size*100}/{size*10000}" for k, v in zip(
                    ("预期", "低档", "不突出", "达标", "升级"), values)}
        result = analyze(d)
        series = result["各期"]
        self.assertGreater(series[-1]["样本直接汇总"]["升级增益"],
                           series[0]["样本直接汇总"]["升级增益"])
        self.assertTrue(all(v["估计"] == 0 for v in result["固定构成末期减首期"].values()))
        self.assertNotIn("转为", result["固定构成判断"]["角色"])

    def test_can_reverse_and_requires_early_evidence(self):
        d = example()
        d["各期"].reverse()
        for t, row in enumerate(d["各期"], 1):
            row["期"] = t
        self.assertIn("回到", analyze(d)["固定构成判断"]["角色"])
        d = example()
        d["各期"] = d["各期"][-2:]
        self.assertIn("未证实", analyze(d)["固定构成判断"]["角色"])

    def test_marketing_backfire_and_uncertain_effect_are_not_neutral(self):
        for value in ("70000/100000", "1/2"):
            d = example()
            for row in d["各期"][-2:]:
                for g in row["客群"].values():
                    g["不突出"] = value
            state = analyze(d)["固定构成判断"]["角色"]
            self.assertNotIn("基本要求", state)
            if value != "1/2":
                self.assertIn("干扰", state)

    def test_unknown_expectations_and_sparse_time_series(self):
        report = analyze(single([3, 4, 5, 6]))
        self.assertIn("不能判定", report["固定构成判断"]["角色"])
        self.assertNotIn("参考情景", report["下期推演"])

    def test_observational_or_broken_series(self):
        for flag in ({"设计": "观察"}, {"设计": "情景"}, {"等距可比": False}):
            d = example()
            d.update(flag)
            result = analyze(d)
            self.assertNotIn("下期推演", result)
            self.assertNotIn("角色", result["固定构成判断"])
            if not d["等距可比"]:
                self.assertNotIn("固定构成末期减首期", result)
            if d["设计"] != "随机":
                self.assertNotIn("范围", result["各期"][0]["固定构成"]["升级增益"])

    def test_exposure_interaction_and_separate_design(self):
        d = example()
        trial = analyze(d)["体验实验"]
        self.assertEqual(trial["两组降级损失之差"]["估计"], 8)
        self.assertEqual(trial["预期占比组间差"]["估计"], 17)
        self.assertGreater(trial["两组降级损失之差"]["范围"][0], 0)
        d["体验实验"]["设计"] = "观察"
        self.assertNotIn("范围", analyze(d)["体验实验"]["两组降级损失之差"])

    def test_forecast_fallback_ties_and_line_contact(self):
        result = analyze(single([2, 4, 3, 6, 5, 7]))["下期推演"]
        self.assertEqual(result["参考情景"], "沿用上期")
        self.assertEqual(result["平均绝对误差百分点"]["沿用上期"], 1.75)
        self.assertEqual(analyze(single([2]*5))["下期推演"]["参考情景"], "沿用上期")
        drift = analyze(single([4, 5, 6, 7, 8, 9]))["下期推演"]
        self.assertEqual(drift["参考情景"], "线性漂移")
        self.assertEqual(drift["下一期升级增益情景百分点"]["线性漂移"], 10)
        self.assertTrue(drift["是否越线的判断不一致"])

    def test_no_future_leakage_in_backtest(self):
        prefix = analyze(single([1, 2, 4, 3, 5]))["下期推演"]["逐次绝对误差百分点"]
        longer = analyze(single([1, 2, 4, 3, 5, 40]))["下期推演"]["逐次绝对误差百分点"]
        self.assertEqual(longer[:-1], prefix)

    def test_invalid_inputs(self):
        d = example()
        for path, value in [
            (["各期", 0, "客群", "家庭补货", "达标"], "2/1"),
            (["各期", 0, "客群"], {}), (["各期", 2, "期"], 10),
            (["固定权重%", "家庭补货"], 60), (["档位", "升级"], d["档位"]["达标"]),
            (["判据", "连续期数"], 1), (["判据", "预期线%"], True),
            (["等距可比"], "是"), (["体验实验", "对照", "达标"], "0/0"),
        ]:
            case = copy.deepcopy(d)
            target = case
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                analyze(case)
