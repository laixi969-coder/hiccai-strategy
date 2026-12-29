import itertools
import json
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.card import render
from scripts.competition import assess

ROOT = Path(__file__).resolve().parents[1]


def sample(case):
    return json.loads((ROOT / "assets" / f"{case}.json").read_text(encoding="utf-8"))


def evaluate(case):
    return assess(sample(case))


def set_arm(doc, arm, counts):
    doc["对照"]["样本"][0][arm] = dict(zip(doc["选项"], counts))


def invoke(path, *options):
    return subprocess.run(
        [sys.executable, "-B", "scripts/competition.py", path, *options],
        cwd=ROOT,
        check=False,
        text=True,
        encoding="utf-8",
        capture_output=True,
    )


class Discovery(unittest.TestCase):
    def test_unverified_mentions_and_coexistence_do_not_win(self):
        r = evaluate("warehouse")
        self.assertEqual(r["历史去向"]["临时核单班"], {"转入": 3, "转出": 1, "类型": "跨类"})
        self.assertNotIn("竞品系统", r["历史去向"])
        self.assertEqual(r["另列"], {"口述": 8, "并用": 2, "待查": 2})
        self.assertEqual(r["蛋糕对手"], [])
        self.assertNotIn("情形", r)

    def test_lost_bid_does_not_count_as_churn(self):
        d = sample("warehouse")
        d["线索"] = [d["线索"][-1]]
        r = assess(d)
        self.assertEqual(r["报价未中去向"], {"临时核单班": 1})
        self.assertFalse(r["历史去向"])
        self.assertIn("未计老客流失", render(d, r))
        d["线索"][0]["现选"] = "未知"
        with self.assertRaises(ValueError):
            assess(d)

    def test_no_records(self):
        d = sample("warehouse")
        del d["线索"]
        self.assertIn("还没有核实", render(d, assess(d)))

    def test_unknown_is_never_a_loss(self):
        d = sample("warehouse")
        d["线索"][-2]["证据"] = "核实"
        with self.assertRaises(ValueError):
            assess(d)

    def test_internal_switch_and_nonbuyer(self):
        d = sample("tea")
        del d["对照"]
        d["线索"] = [
            {"原选": x, "现选": "预点冰茶", "次数": 1, "证据": "核实", "说明": "回单"}
            for x in ("柜台茶", "没买饮料")
        ]
        r = assess(d)
        self.assertEqual(r["另列"], {"自家互转": 1})
        self.assertEqual(r["历史去向"]["没买饮料"]["转入"], 1)
        self.assertEqual(r["蛋糕对手"], [])


class Decisions(unittest.TestCase):
    def test_cross_category_and_cash(self):
        r = evaluate("tea")
        self.assertEqual(r["性质"], "模拟")
        self.assertEqual(r["蛋糕对手"], ["便利店瓶茶"])
        self.assertEqual(r["优先复测"], ["便利店瓶茶"])
        self.assertEqual(r["判断"], "按全部覆盖规模可试投")
        self.assertEqual(r["覆盖机会"], 16000)
        for v, cash, gain in zip(r["情形"], [12100, 8300, 11300], [3140, 2380, 2880]):
            self.assertAlmostEqual(v["净贡献"]["估计"], cash)
            self.assertAlmostEqual(v["组合净增"]["估计"], gain)
            self.assertAlmostEqual(sum(x["估计"] for x in v["选项变化"].values()), 0)
            self.assertGreater(v["直接净转入"]["便利店瓶茶"]["下界"], 0)
        cap = r["已测情形固定投入临界值"]
        self.assertAlmostEqual(cap, min(v["净贡献"]["下界"] for v in r["情形"]) + 2000)
        d = sample("tea")
        d["对照"]["经营"]["固定投入"] = cap
        self.assertNotIn("可试投", assess(d)["判断"])

    def test_equal_changes_do_not_identify_transfers(self):
        r = evaluate("ambiguous")
        self.assertEqual(r["受影响"], ["甲店"])
        self.assertEqual(r["蛋糕对手"], [])
        self.assertEqual(r["优先复测"], [])
        b = r["情形"][0]["直接净转入"]["甲店"]
        self.assertLessEqual(b["下界"], -20)
        self.assertGreaterEqual(b["上界"], 30)

    def test_activation_is_not_a_brand(self):
        r = evaluate("activation")
        self.assertEqual(r["优先复测"], ["未处理"])
        self.assertEqual(r["蛋糕对手"], [])
        self.assertAlmostEqual(r["情形"][0]["组合净增"]["估计"], 1350)
        self.assertIsNone(r["情形"][0]["净贡献"])
        self.assertNotIn("可试投", r["判断"])

    def test_cannibalization(self):
        r = evaluate("mix")
        self.assertAlmostEqual(r["情形"][0]["组合净增"]["估计"], 0)
        self.assertAlmostEqual(r["情形"][0]["净贡献"]["估计"], -10000)
        self.assertIn("不划算", r["判断"])

    def test_response_reverses_profit(self):
        r = evaluate("ride")
        before, after = r["情形"]
        self.assertEqual(before["蛋糕对手"], ["快线"])
        self.assertEqual(after["蛋糕对手"], [])
        self.assertEqual(r["蛋糕对手"], [])
        self.assertAlmostEqual(before["净贡献"]["估计"], 12000)
        self.assertAlmostEqual(after["净贡献"]["估计"], -4800)
        self.assertIn("还手后不划算", r["判断"])

    def test_independent_action_has_its_own_baseline(self):
        d = sample("ride")
        d["对照"]["响应"]["路径"] = "独立"
        for arm, counts in [
            ("原局", [5000, 4500, 400, 100]),
            ("仅我", [5100, 4400, 400, 100]),
            ("仅对手", [500, 9000, 400, 100]),
            ("双方", [5000, 4500, 400, 100]),
        ]:
            set_arm(d, arm, counts)
        r = assess(d)
        self.assertFalse(r["情形"][0]["用于决策"])
        self.assertAlmostEqual(r["情形"][0]["净贡献"]["估计"], -5600)
        self.assertAlmostEqual(r["情形"][1]["净贡献"]["估计"], 12000)
        self.assertEqual(r["蛋糕对手"], ["快线"])
        self.assertIn("可试投", r["判断"])
        self.assertIn("对手确定行动时", render(d, r))

    def test_incomplete_response_holds_decision(self):
        for path in ("独立", "未定", "诱发", None):
            d = sample("ride")
            del d["对照"]["样本"][0]["双方"]
            if path:
                d["对照"]["响应"]["路径"] = path
            else:
                del d["对照"]["响应"]
            r = assess(d)
            self.assertTrue(r["缺口"])
            self.assertNotIn("可试投", r["判断"])
            if path == "独立":
                self.assertEqual(r["蛋糕对手"], [])
                self.assertNotIn("已测情形固定投入临界值", r)
            self.assertIn("待核", render(d, r))

    def test_small_groups_do_not_clear(self):
        d = sample("ride")
        set_arm(d, "原局", [0, 3, 0, 0])
        set_arm(d, "仅我", [3, 0, 0, 0])
        set_arm(d, "双方", [3, 0, 0, 0])
        r = assess(d)
        self.assertFalse(r["蛋糕对手"])
        self.assertNotIn("可试投", r["判断"])

    def test_observation_or_incomplete_checks_are_descriptive(self):
        for key, value in [("设计", "观察"), ("设计", "情景"), ("核验", "待核"), ("核验", "不通过")]:
            d = sample("tea")
            d["对照"][key] = value
            r = assess(d)
            self.assertNotIn("直接净转入", r["情形"][0])
            self.assertNotIn("下界", r["情形"][0]["组合净增"])
            self.assertEqual(r["蛋糕对手"], [])
            self.assertNotIn("可试投", render(d, r))
            self.assertNotIn("已测情形固定投入临界值", r)

    def test_unavailable_service_stops_even_with_good_sales(self):
        for mode in ("随机", "观察"):
            d = sample("tea")
            d["对照"]["设计"] = mode
            d["对照"]["经营"]["交付"] = "不可兑现"
            self.assertEqual(assess(d)["判断"], "先解决交付")

    def test_group_mix_alone_cannot_create_lift(self):
        d = sample("activation")
        first, second = d["对照"]["样本"]
        for row, counts, multipliers in [(first, [8, 1, 1], (2, 8)), (second, [2, 4, 4], (8, 2))]:
            for arm, m in zip(("原局", "仅我"), multipliers):
                row[arm] = dict(zip(d["选项"], [n * m for n in counts]))
        # 合并样本会误报 32% → 68%，各层内实际没有变化。
        r = assess(d)
        self.assertAlmostEqual(r["情形"][0]["组合净增"]["估计"], 0)
        self.assertFalse(r["优先复测"])

    def test_target_can_differ_from_rival(self):
        d = sample("tea")
        first, second, _ = d["对照"]["样本"]
        # 交换事前标签。比较时点的真实选择分布不变。
        first["原选"], second["原选"] = second["原选"], first["原选"]
        r = assess(d)
        self.assertEqual(r["蛋糕对手"], ["便利店瓶茶"])
        self.assertEqual(r["优先复测"], ["连锁现制茶"])

    def test_different_reach_requires_new_calculation(self):
        d = sample("tea")
        d["对照"]["样本"] = d["对照"]["样本"][1:2]
        d["对照"]["样本"][0]["机会"] = 200
        r = assess(d)
        self.assertTrue(r["优先复测"])
        self.assertIn("不划算", r["判断"])
        self.assertLess(r["情形"][0]["净贡献"]["上界"], 0)


class Verification(unittest.TestCase):
    def test_all_small_joint_tables_are_covered(self):
        # 枚举四个独立选择的所有三类转移表，把边际重复放大以逼近无抽样误差。
        d = sample("activation")
        d["对照"]["样本"] = d["对照"]["样本"][:1]
        d["对照"]["样本"][0]["机会"] = 4
        groups = {}
        for pairs in itertools.combinations_with_replacement(range(9), 4):
            base = tuple(sum(i // 3 == j for i in pairs) for j in range(3))
            test = tuple(sum(i % 3 == j for i in pairs) for j in range(3))
            groups.setdefault((base, test), []).append(pairs.count(3) - pairs.count(1))
        for (base, test), net in groups.items():
            set_arm(d, "原局", [v * 10**12 for v in base])
            set_arm(d, "仅我", [v * 10**12 for v in test])
            b = assess(d)["情形"][0]["直接净转入"]["同行软件"]
            self.assertLessEqual(b["下界"], min(net))
            self.assertGreaterEqual(b["上界"], max(net))
            self.assertAlmostEqual(b["下界"], min(net), delta=0.0001)
            self.assertAlmostEqual(b["上界"], max(net), delta=0.0001)

    def test_invalid_inputs_rejected(self):
        for bad in (-1, True, 0.1, None, float("nan"), "20"):
            d = sample("tea")
            d["对照"]["样本"][0]["仅我"]["柜台茶"] = bad
            with self.assertRaises(ValueError):
                assess(d)
        for k in ("缺选项", "重层", "缺组", "缺款", "错别字", "无分母", "无穷"):
            d = sample("tea")
            row = d["对照"]["样本"][0]
            if k == "缺选项":
                del row["原局"]["没买饮料"]
            elif k == "重层":
                d["对照"]["样本"].append(row)
            elif k == "缺组":
                del row["双方"]
            elif k == "缺款":
                del d["对照"]["经营"]["新单贡献"]["柜台茶"]
            elif k == "错别字":
                d["机会数"] = 3
            elif k == "无穷":
                d["对照"]["经营"]["固定投入"] = float("inf")
            else:
                row["原局"] = dict.fromkeys(d["选项"], 0)
            with self.assertRaises(ValueError):
                assess(d)

    def test_cli_reports_and_html(self):
        for f in sorted((ROOT / "assets").glob("*.json")):
            data = invoke(f)
            self.assertEqual(data.returncode, 0, data.stderr)
            self.assertEqual(json.loads(data.stdout)["性质"], "模拟")
            card = invoke(f, "--html")
            self.assertEqual(card.returncode, 0, card.stderr)
            self.assertIn("模拟演示", card.stdout)
            self.assertIn(json.loads(data.stdout)["项目"], card.stdout)

    def test_html_escapes_input(self):
        d = sample("tea")
        d["场景"] = '<script>alert("x")</script>'
        html = render(d, assess(d))
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_duplicate_keys(self):
        import tempfile

        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "dup.json"
            path.write_text('{"项目":"甲","项目":"乙"}', encoding="utf-8")
            out = invoke(path)
            self.assertNotEqual(out.returncode, 0)
            self.assertIn("重复字段", out.stderr)
