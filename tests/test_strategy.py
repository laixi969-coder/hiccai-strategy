"""从顾客选择到投入和表达的行为测试。所有台账均为人工测试数据。"""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.report import render
from scripts.strategy import evaluate

ROOT = Path(__file__).resolve().parents[1]


def case(key="tea"):
    return json.loads((ROOT / "assets" / f"{key}.json").read_text(encoding="utf8"))


class Decision(unittest.TestCase):
    def setUp(self):
        self.c = case()
        self.p = self.c["证据"]
        self.pair = self.p["需求"]["数据"]["层级检验"]["对照"][0]
        self.candidate = self.p["优势"]["数据"]["候选"][0]
        self.study = self.p["竞争"]["数据"]["对照"]
        self.copy = self.p["表达"]

    def test_shared_counts_once(self):
        before = deepcopy(self.c)
        r = evaluate(self.c, True)
        self.assertEqual(self.c, before)
        self.assertEqual(r["共用选择表"], ["需求", "优势"])
        data = r["复核"]["各阶段输入"]
        rows = data["优势"]["候选"][0]["记录"]
        self.assertEqual(
            [rows[x] for x in ("原局", "仅我", "双方", "同等")],
            ["700/10000", "3520/10000", "2800/10000", "1300/10000"],
        )
        self.assertEqual(data["需求"]["层级检验"]["对照"][0]["四组"]["均达标"]["选中"], 3520)
        self.assertEqual(r["阶段"]["优势"]["领先增选"], 15)
        self.assertIsNone(r["首个阻断"])
        self.assertFalse(r["实测支持小试"])
        self.assertTrue(r["产品核算通过"])

    def test_conditional_not_complete(self):
        d = evaluate(self.c)["阶段"]["需求"]
        self.assertEqual(d["状态"], "限定")
        self.assertEqual(d["完整层序"], [])
        self.assertAlmostEqual(d["固定基础后增选"]["估计"], 28.2)
        self.pair["设计"] = "观察"
        self.assertEqual(evaluate(self.c)["首个阻断"], "需求")

    def test_swapped_axes(self):
        row = self.pair
        row["A"], row["B"] = row["B"], row["A"]
        g = row["四组"]
        g["仅A达标"], g["仅B达标"] = g["仅B达标"], g["仅A达标"]
        self.assertEqual(evaluate(self.c)["阶段"]["需求"]["状态"], "限定")

    def test_priority_group_pays_all_fixed_cost(self):
        r = evaluate(self.c)
        k = r["阶段"]["竞争"]
        self.assertEqual((k["原选"], k["机会"]), ("便利店瓶茶", 6000))
        rows = k["情形"]
        self.assertEqual([x["净增"]["估计"] for x in rows], [2700, 1980, 2100])
        self.assertEqual([x["净贡献"]["估计"] for x in rows], [3828, 2388, 2676])
        self.assertAlmostEqual(min(x["净贡献"]["下界"] for x in rows), 1657.7893, places=4)
        self.assertAlmostEqual(k["临界值"], 2857.7893, places=4)
        self.assertAlmostEqual(r["阶段"]["表达"]["指标"]["增选"]["估计"], 7)
        self.copy["数据"]["试验"]["新版"] = [4900, 6000]
        self.assertEqual(evaluate(self.c)["阶段"]["竞争"], k)
        self.study["经营"]["固定投入"] = 3000
        self.assertEqual(evaluate(self.c)["首个阻断"], "竞争")

    def test_all_and_focus_differ(self):
        self.study["经营"]["固定投入"] = 2300
        self.assertTrue(evaluate(self.c)["产品核算通过"])
        self.c["范围"] = "全体"
        self.assertFalse(evaluate(self.c)["产品核算通过"])

    def test_unsupported_focus(self):
        self.p["竞争"]["单组核验"] = "待核"
        self.assertEqual(evaluate(self.c)["首个阻断"], "竞争")

    def test_print_payment_cannot_override_misunderstanding(self):
        r = evaluate(case("print"))
        self.assertTrue(r["停用承诺"] and r["产品核算通过"])
        self.assertEqual(r["首个阻断"], "表达")
        stages = r["阶段"]
        self.assertEqual(stages["需求"]["状态"], "通过")
        self.assertEqual(stages["优势"]["领先增选"], 22)
        k = stages["竞争"]
        self.assertEqual((k["机会"], k["固定投入"]), (170, 900))
        self.assertAlmostEqual(min(x["净贡献"]["下界"] for x in k["情形"]), 3038.37, places=2)
        m = stages["表达"]["指标"]
        self.assertAlmostEqual(m["增选"]["估计"], 14)
        self.assertEqual((m["关键误读"]["估计"], m["关键误读"]["预设"]), (16, 10))
        self.assertIn("停用版本", render(r))

    def test_missing_fields_keep_risk(self):
        for path in [
            ("需求", "层级检验", "对照", 0, "四组", "仅A达标"),
            ("优势", "候选", 0, "阈值"),
            ("竞争", "对照", "经营", "固定投入"),
        ]:
            with self.subTest(path=path):
                c = case("print")
                obj = c["证据"][path[0]]["数据"]
                for x in path[1:-1]:
                    obj = obj[x]
                del obj[path[-1]]
                r = evaluate(c)
                self.assertTrue(r["停用承诺"])
                self.assertFalse(r["产品核算通过"])
                self.assertFalse(r["样稿"])
                self.assertIn(path[0], r["核对问题"])

    def test_delivery_contradiction(self):
        self.copy["数据"]["核对"]["兑现"] = ["不符", "无法同取"]
        r = evaluate(self.c)
        self.assertTrue(r["停用承诺"])
        self.assertFalse(r["产品核算通过"])
        self.assertNotIn("同价随机", render(r))

    def test_operations_override_copy_success(self):
        self.study["经营"]["交付"] = "不可兑现"
        r = evaluate(self.c, True)
        self.assertTrue(r["复核"]["各阶段原始结果"]["表达"]["满足试用条件"])
        self.assertTrue(r["停用承诺"])
        self.assertFalse(r["产品核算通过"])
        self.assertFalse(r["样稿"])
        self.assertIn("无法兑现", render(r))

    def test_two_stop_reasons(self):
        c = case("print")
        c["证据"]["竞争"]["数据"]["对照"]["经营"]["交付"] = "不可兑现"
        r = evaluate(c)
        self.assertIn("误读", r["停用原因"])
        self.assertIn("无法兑现", r["停用原因"])

    def test_manual_scope_disagreement(self):
        self.copy["数据"]["核对"]["场景"] = ["不符", "实际测的是复购"]
        r = evaluate(self.c)
        self.assertEqual(r["首个阻断"], "表达")
        self.assertEqual(r["样稿"], {})
        self.assertNotIn("指标", r["阶段"]["表达"])

    def test_sparse(self):
        r = evaluate(case("cake"))
        self.assertEqual(r["性质"], "待核")
        self.assertNotIn("情形", r["阶段"]["竞争"])
        self.assertNotIn("元", render(r).split("<body>")[1])
        self.assertIn("先问", r["下一步"])
        self.assertIn("自提", render(r))

    def test_different_price_or_project(self):
        for diff in ({"差异": {"价格": "每杯 6 元"}}, {"场景编号": "复购-1"}):
            c = case()
            c["证据"]["表达"].update(diff)
            r = evaluate(c)
            self.assertEqual(r["首个阻断"], "表达")
            self.assertFalse(r["样稿"])

    def test_different_target(self):
        self.candidate["需求"] = "换款茶"
        self.assertEqual(evaluate(self.c)["首个阻断"], "优势")

    def test_different_action(self):
        self.p["竞争"]["数据"]["行动"] = "改包装"
        self.candidate["记录"].update(
            evaluate(case(), True)["复核"]["各阶段输入"]["优势"]["候选"][0]["记录"]
        )
        self.assertEqual(evaluate(self.c)["首个阻断"], "竞争")

    def test_different_response(self):
        self.study["响应"]["动作"] = "满额赠饮"
        for through in (None, "advantage"):
            self.assertEqual(evaluate(self.c, through=through)["首个阻断"], "优势")

    def test_counts_must_agree(self):
        self.pair["四组"]["均达标"]["选中"] = 999
        self.candidate["记录"]["原局"] = "7500/10000"
        r = evaluate(self.c)
        self.assertEqual(r["首个阻断"], "需求")
        self.assertIn("优势", r["核对问题"])
        self.assertFalse(r["产品核算通过"])

    def test_counts_without_shared_competition(self):
        raw = evaluate(self.c, True)["复核"]["各阶段输入"]
        self.p["竞争"]["批次"] = "另测"
        self.pair["四组"] = raw["需求"]["层级检验"]["对照"][0]["四组"]
        self.candidate["记录"] = raw["优势"]["候选"][0]["记录"]
        self.candidate["记录"]["原局"] = "701/10000"
        self.assertEqual(evaluate(self.c)["首个阻断"], "优势")

    def test_strata_shift(self):
        self.study["样本"][0]["仅我"]["没买饮料"] += 1
        self.assertEqual(evaluate(self.c)["首个阻断"], "需求")

    def test_no_parity(self):
        del self.candidate["记录"]["同等"]
        self.assertEqual(evaluate(self.c)["首个阻断"], "优势")

    def test_expression_mismatch_and_reuse(self):
        for fields in (
            {"批次": self.p["需求"]["批次"]},
            {"独立样本": "待核"},
            {"原选": "连锁现制茶"},
            {"行动": "改配方"},
        ):
            c = case()
            c["证据"]["表达"].update(fields)
            self.assertEqual(evaluate(c)["首个阻断"], "表达")
        self.copy["数据"]["试验"].update({"原版": [300, 6000], "新版": [3000, 6000]})
        self.assertIn("独立分配", evaluate(self.c)["核对问题"]["表达"])

    def test_independent_rival_changes_baseline(self):
        self.study["响应"]["路径"] = "独立"
        r = evaluate(self.c)
        self.assertEqual(r["首个阻断"], "表达")
        self.assertEqual([x["比较"] for x in r["阶段"]["竞争"]["情形"]], ["双方 对 仅对手"])
        self.copy["条件"] = "双方"
        self.assertIsNone(evaluate(self.c)["首个阻断"])

    def test_nonbuyer_label_does_not_prove_activation(self):
        self.c["机会类型"] = "激活"
        sample = self.study["样本"][0]
        sample["原选"] = self.candidate["对标"] = self.copy["原选"] = "没买饮料"
        for arm in ("仅我", "双方"):
            sample[arm]["便利店瓶茶"] -= 1200
            sample[arm]["没买饮料"] += 1200
        r = evaluate(self.c)
        self.assertEqual(r["首个阻断"], "竞争")
        self.assertIn("原方案减少", r["阶段"]["竞争"]["说明"])

    def test_activation_requires_decline(self):
        self.c["机会类型"] = "激活"
        s = self.study["样本"][0]
        s["原选"] = self.candidate["对标"] = self.copy["原选"] = "没买饮料"
        for arm in ("原局", "仅我", "双方", "仅对手"):
            x = s[arm]
            x["没买饮料"], x["便利店瓶茶"] = x["便利店瓶茶"], x["没买饮料"]
        r = evaluate(self.c)
        self.assertIsNone(r["首个阻断"])
        self.assertGreater(r["阶段"]["竞争"]["目标组直接转入下界"], 0)

    def test_retention_requires_existing_customers(self):
        self.c["机会类型"] = "留存"
        self.assertEqual(evaluate(self.c)["首个阻断"], "竞争")
        self.study["样本"][0]["原选"] = self.copy["原选"] = "柜台冰茶"
        self.assertIsNone(evaluate(self.c)["首个阻断"])

    def test_untested_headline_does_not_affect_economics(self):
        del self.copy["数据"]["试验"]
        r = evaluate(self.c)
        self.assertTrue(r["产品核算通过"])
        self.assertEqual(r["首个阻断"], "表达")
        self.assertIn("候选主句", render(r))

    def test_qualitative_advantage(self):
        del self.p["优势"]["数据"]["候选"]
        self.assertEqual(evaluate(self.c)["首个阻断"], "优势")

    def test_unrelated_evidence_cannot_stop_copy(self):
        c = case("print")
        c["证据"]["表达"]["场景编号"] = "其他项目"
        r = evaluate(c)
        self.assertFalse(r["停用承诺"])
        self.assertFalse(r["样稿"])

    def test_evidence_labels(self):
        self.c["性质"] = "实测"
        self.assertEqual(evaluate(self.c)["性质"], "模拟")
        for b in self.p.values():
            b.update({"性质": "实测", "来源": "台账编号 A1"})
        self.assertTrue(evaluate(self.c)["实测支持小试"])
        self.copy["来源"] = "待核"
        self.assertFalse(evaluate(self.c)["实测支持小试"])

    def test_unsafe_text(self):
        c = case("print")
        c["问题"] = c["证据"]["表达"]["数据"]["误读"] = "<script>alert(1)</script>"
        html = render(evaluate(c))
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_cli_from_elsewhere_and_malformed_input(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "input.json"
            cmd = [sys.executable, "-B", str(ROOT / "scripts/strategy.py"), str(path)]
            path.write_text(json.dumps(self.c))
            r = subprocess.run([*cmd, "--audit"], check=True, cwd=d, capture_output=True)
            self.assertEqual(json.loads(r.stdout)["复核"]["原始记录"], self.c)
            for text in ['{"项目":1,"项目":2}', '{"a":NaN}', json.dumps({**self.c, "错别字": "x"})]:
                path.write_text(text)
                r = subprocess.run(cmd, check=False, cwd=d, capture_output=True)
                self.assertNotEqual(r.returncode, 0)
                self.assertNotIn(b"Traceback", r.stderr)
