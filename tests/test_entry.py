"""使用者只安装根技能，在其他工作目录调用。"""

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
CLI = ROOT / "scripts/strategy.py"
MODULES = ROOT / "modules"


def sample(name="tea"):
    return json.loads((ROOT / "assets" / f"{name}.json").read_text(encoding="utf-8"))


def invoke(script, *args, fail=False):
    with tempfile.TemporaryDirectory() as cwd:
        r = subprocess.run(
            [sys.executable, "-B", script, *args], capture_output=True, check=not fail, cwd=cwd
        )
    if fail:
        if r.returncode == 0 or b"Traceback" in r.stderr:
            raise AssertionError(r.stderr.decode())
        return r.stderr.decode()
    return r.stdout


class Entry(unittest.TestCase):
    def test_single_install(self):
        self.assertEqual(list(ROOT.rglob("SKILL.md")), [ROOT / "SKILL.md"])
        for name in ("demand", "advantage", "competition", "expression"):
            self.assertTrue((MODULES / name / "guide.md").is_file())

    def test_each_native_sample_matches(self):
        for module in ("demand", "advantage", "competition", "expression"):
            base = MODULES / module
            for path in sorted((base / "assets").glob("*.json")):
                with self.subTest(module=module, example=path.name):
                    script = module
                    if module == "demand":
                        script = (
                            "pyramid" if path.stem in ("pyramid", "pyramid-b2b", "order") else path.stem
                        )
                    native = base / "scripts" / (script + ".py")
                    self.assertEqual(json.loads(invoke(CLI, path)), json.loads(invoke(native, path)))
                    if module != "demand" or script == "pyramid":
                        doc = invoke(CLI, path, "--html")
                        self.assertEqual(doc, invoke(native, path, "--html"))
                        self.assertIn(b"</html>", doc)

    def test_plan_and_flag_boundaries(self):
        base = MODULES / "advantage"
        data = base / "assets/rental.json"
        args = [data, "--plan", "100"]
        self.assertEqual(
            json.loads(invoke(CLI, *args)), json.loads(invoke(base / "scripts/advantage.py", *args))
        )
        for flag in (["--through", "advantage"], ["--audit"], ["--plan", "10", "--html"]):
            invoke(CLI, data, *flag, fail=True)
        invoke(CLI, MODULES / "expression/assets/tea.json", "--plan", "40", fail=True)
        invoke(CLI, MODULES / "demand/assets/priority.json", "--html", fail=True)
        invoke(CLI, ROOT / "assets/tea.json", "--plan", "50", fail=True)

    def test_ambiguous_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "case.json"
            for data in (
                [],
                {},
                {"选项": {}, "先守住": "质量"},
                {"原方案": "未知", "新说法": "待验", "证据": {}},
            ):
                path.write_text(json.dumps(data), encoding="utf-8")
                invoke(CLI, path, fail=True)

    def test_standalone_without_other_modules(self):
        # 模拟另三个模块均不可用，一份单项记录应仍然可以生成自己的报告。
        import shutil

        with tempfile.TemporaryDirectory() as d:
            target = Path(d)
            for part in ("scripts", "modules/expression"):
                shutil.copytree(ROOT / part, target / part)
            path = target / "modules/expression/assets/tea.json"
            self.assertEqual(
                invoke(target / "scripts/strategy.py", path, "--html"), invoke(CLI, path, "--html")
            )

    def test_selected_stages_only(self):
        for n, through in enumerate(("demand", "advantage", "competition"), 1):
            with self.subTest(through=through):
                path = ROOT / "assets/tea.json"
                r = json.loads(invoke(CLI, path, "--through", through, "--audit"))
                expected = ["需求", "优势", "竞争"][:n]
                self.assertEqual(list(r["阶段"]), expected)
                self.assertEqual(set(r["复核"]["各阶段原始结果"]), set(expected))
                self.assertIsNone(r["首个阻断"])
                self.assertNotIn("实测支持小试", r)
                self.assertNotIn("样稿", r)
                self.assertNotIn("表达", r["证据"])
                doc = invoke(CLI, path, "--through", through, "--html").decode()
                self.assertEqual(doc.count('class="step '), n)
                self.assertNotIn("冰茶跟午餐一起拿。", doc)
                self.assertEqual("贡献下界 / 元" in doc, n == 3)


class Boundaries(unittest.TestCase):
    def test_partial_can_stop_before_incomplete_downstream(self):
        c = sample()
        del c["证据"]["竞争"]["数据"]["对照"]["经营"]["固定投入"]
        del c["证据"]["表达"]["数据"]["概念"]
        before = deepcopy(c)
        result = evaluate(c, True, "advantage")
        self.assertEqual(c, before)
        self.assertEqual(result["阶段"]["优势"]["领先增选"], 15)
        self.assertNotIn("表达", result["复核"]["原始记录"]["证据"])
        self.assertFalse(evaluate(c)["实测支持小试"])

    def test_cannot_upgrade_unverified_shared_counts(self):
        for field, value in (("核验", "不通过"), ("核验", "待核"), ("设计", "观察")):
            c = sample()
            c["证据"]["竞争"]["数据"]["对照"][field] = value
            for through in ("demand", "advantage", "competition", None):
                with self.subTest(through=through, field=field, value=value):
                    r = evaluate(c, through=through)
                    self.assertEqual(r["首个阻断"], "需求")
                    self.assertFalse(r["共用选择表"])

    def test_partial_preserves_known_delivery_failure(self):
        c = sample()
        costs = c["证据"]["竞争"]["数据"]["对照"]["经营"]
        costs["交付"] = "不可兑现"
        del costs["固定投入"]
        decision = evaluate(c, through="advantage")
        self.assertTrue(decision["停用承诺"])
        self.assertIn("无法兑现", decision["停用原因"])
        self.assertNotIn("竞争", decision["阶段"])

    def test_borrowed_data_require_matching_scope(self):
        c = sample()
        c["证据"]["竞争"]["差异"] = {"价格": "每杯 7 元"}
        r = evaluate(c, through="advantage")
        self.assertFalse(r["共用选择表"])
        self.assertNotEqual(r["阶段"]["优势"]["状态"], "通过")

    def test_duplicate_data_other_group_and_total(self):
        for counts in (
            ([700, 10000], [3520, 10000]),
            ([400, 4000], [520, 4000]),
            ([0, 10000], [3280, 10000]),
        ):
            with self.subTest(counts=counts):
                c = sample()
                b = c["证据"]["表达"]
                b["数据"]["试验"].update({"原版": counts[0], "新版": counts[1]})
                self.assertIn("独立分配", evaluate(c)["核对问题"]["表达"])
                b["独立凭证"] = "独立分流台账与样本去重明细 B2"
                self.assertNotIn("表达", evaluate(c)["核对问题"])

    def test_wrong_context_cannot_veto_current_decision(self):
        for cause in ("场景", "行动"):
            c = sample("print")
            b = c["证据"]["表达"]
            b["数据"]["核对"]["兑现"] = ["不符", "其他场景失约"]
            if cause == "场景":
                b["数据"]["核对"]["场景"] = ["不符", "只测了复购"]
            else:
                b["行动"] = "总部配送"
            result = evaluate(c)
            self.assertTrue(result["产品核算通过"])
            self.assertEqual(result["首个阻断"], "表达")
            self.assertFalse(result["停用承诺"])
            self.assertFalse(result["样稿"])

    def test_risk_isolated_by_audience(self):
        c = sample("print")
        c["证据"]["表达"]["原选"] = "另一人群"
        r = evaluate(c)
        self.assertFalse(r["停用承诺"])
        self.assertEqual(r["阶段"]["表达"]["状态"], "冲突")
        self.assertNotIn("停用版本", render(r))
