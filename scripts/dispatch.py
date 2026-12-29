"""将原生输入交给对应计算器。自然语言任务由 SKILL.md 选择范围。"""

import sys
from importlib import import_module
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

STEPS = {"需求": "demand", "优势": "advantage", "竞争": "competition", "表达": "expression"}
# 只接受下列固定入口，记录里的值不参与路径拼接。
TOOLS = {
    "demand": ("demand", "pyramid", "analyze"),
    "advantage": ("advantage", "advantage", "analyze"),
    "competition": ("competition", "competition", "assess"),
    "expression": ("expression", "expression", "assess"),
    "priority": ("demand", "priority", "analyze"),
    "alternatives": ("demand", "competition", "analyze"),
    "creation": ("demand", "creation", "analyze"),
    "growth": ("demand", "growth", "analyze"),
    "evolution": ("demand", "evolution", "analyze"),
}


def identify(data):
    if not isinstance(data, dict):
        raise TypeError("每次提交一个 JSON 对象")
    signatures = {
        "strategy": "证据" in data,
        "demand": isinstance(data.get("需求"), list),
        "advantage": "先守住" in data,
        "competition": "选项" in data,
        "expression": "新说法" in data,
        "creation": not data.keys().isdisjoint(("任务实验", "品类档案")),
        "growth": "需求A" in data,
        "evolution": "档位" in data,
        "alternatives": "外部备选" in data,
        "priority": "方案" in data and data.keys() <= {"口径", "方案"},
    }
    matches = [name for name, matched in signatures.items() if matched]
    if len(matches) != 1:
        raise ValueError("记录类型不明确，请提供一份原生输入，或用统一记录的证据字段分开各阶段")
    return matches[0]


def calculate(name, data, plan=None):
    folder, script, method = TOOLS[name]
    module = import_module(f"modules.{folder}.scripts.{script}")
    analyze = getattr(module, method)
    if plan is not None:
        if name != "advantage":
            raise ValueError("--plan 只适用于单项优势候选的样本预查")
        return analyze(data, plan)
    return analyze(data)


def card(name, data, result):
    if name == "demand":
        from modules.demand.scripts.pyramid import render

        return render(result)
    if name not in STEPS.values():
        raise ValueError("需求专题仅提供 JSON，请去掉 --html")
    render = import_module(f"modules.{name}.scripts.card").render
    return render(result) if name == "advantage" else render(data, result)
