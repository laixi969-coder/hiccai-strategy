#!/usr/bin/env python3
"""Finite-horizon, age-specific customer cohorts. One payment per person and period."""
import math
from decimal import Decimal as D
from fractions import Fraction
from itertools import accumulate

if __package__:
    from . import priority as core
else:
    import priority as core


PLANS = ("现状", "A", "B", "AB")
PARAMS = ("首购率%", "复购曲线%", "每百客净推荐", "推荐每客成本", "单次贡献",
          "启动投入", "每期固定支出", "每期产能")
LEARNING = ("每期遗忘%", "半效单量", "每单最多节省", "首轮复购最多提升百分点")
ZERO = D(0)


def num(value, name, signed=False):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError(f"{name} 必须是有限数值")
    if value < 0 and not signed:
        raise ValueError(f"{name} 不能为负")
    if name.endswith("%") and value > 100:
        raise ValueError(f"{name} 不得超过100")
    return D(str(value))


def curve(values, n):
    if not isinstance(values, list) or len(values) != n:
        raise ValueError(f"按客龄提供 {n} 个复购率，未知不填零")
    return [num(v, "复购率%") for v in values]


def parameters(row, n):
    core.fields(row, PARAMS, ["积累", "约束"])
    result = {k: num(row[k], k, k == "单次贡献") for k in PARAMS if k != "复购曲线%"}
    result["复购曲线%"] = curve(row["复购曲线%"], n)
    result["约束"] = row.get("约束", "待核")
    if result["约束"] not in ("通过", "不通过", "待核"):
        raise ValueError("约束应为通过、不通过或待核")
    if "积累" in row:
        core.fields(row["积累"], LEARNING)
        learning = {k: num(row["积累"][k], k) for k in LEARNING}
        if not learning["半效单量"]:
            raise ValueError("半效单量须为正")
        if learning["首轮复购最多提升百分点"] + result["复购曲线%"][0] > 100:
            raise ValueError("首轮复购率与提升上限之和不得超过100%")
        result["积累"] = learning
    return result


def prepare(data):
    core.fields(data, ["口径", "需求A", "需求B", "每期常规机会", "期初首购人数", "可开发新客",
                       "每期折现率%", "增量垫资上限", "方案"], ["压力情景", "明细", "期初在途推荐"])
    for key in ("口径", "需求A", "需求B"):
        core.label(data, key)
    if type(data.get("明细", False)) is not bool:
        raise ValueError("明细须为布尔值")
    flows = data["每期常规机会"]
    if not isinstance(flows, list) or not flows:
        raise ValueError("每期常规机会应为非空列表")
    settings = {k: num(data[k], k) for k in ("期初首购人数", "可开发新客", "每期折现率%", "增量垫资上限")}
    settings["期初在途推荐"] = num(data.get("期初在途推荐", 0), "期初在途推荐")
    settings["每期常规机会"] = [num(v, "机会") for v in flows]
    # One exact discount schedule for every plan and scenario, including period zero.
    factor = 100 / (100 + Fraction(settings["每期折现率%"]))
    settings["折现因子"] = tuple(factor**t for t in range(len(flows) + 1))
    raw = data["方案"]
    core.fields(raw, PLANS)
    plans = {k: parameters(raw[k], len(flows)) for k in PLANS}
    if plans["现状"]["启动投入"] != 0:
        raise ValueError("现状的新增启动投入须为零")
    cases = {"基准": (1, plans)}
    shocks = data.get("压力情景", [])
    if not isinstance(shocks, list):
        raise ValueError("压力情景应为列表")
    for shock in shocks:
        core.fields(shock, ["名称", "起始期", "调整"])
        name = core.label(shock, "名称")
        start = core.number(shock["起始期"], "起始期", integer=True, positive=True)
        if name in cases or start > len(flows):
            raise ValueError("情景名称重复或起始期超出观察窗")
        changes = shock["调整"]
        core.fields(changes, [], PLANS)
        if not changes:
            raise ValueError("空的情景调整")
        new = plans.copy()
        for k, patch in changes.items():
            core.fields(patch, [], (set(PARAMS) - {"启动投入"}) | {"积累"})
            new[k] = parameters({**raw[k], **patch}, len(flows))
        if new == plans:
            raise ValueError("情景未改变参数")
        cases[name] = (start, new)
    return settings, plans, cases


def simulate(settings, initial, start, changed, referral, learning):
    cohorts = [settings["期初首购人数"]]
    pending = settings["期初在途推荐"]
    pool = settings["可开发新客"]
    experience = ZERO
    trace = []
    for t, flow in enumerate(settings["每期常规机会"], 1):
        p = initial if t < start else changed
        learn = p.get("积累") if learning else None
        saving = lift = ZERO
        if learn:
            scale = experience / (experience + learn["半效单量"])
            saving = scale * learn["每单最多节省"]
            lift = scale * learn["首轮复购最多提升百分点"]

        # Unconditional purchase probability at each age, including returning buyers.
        repeat = sum(size * rate for size, rate in zip(reversed(cohorts), p["复购曲线%"]))
        repeat = (repeat + cohorts[-1]*lift) / 100
        direct = min(pool, flow) * p["首购率%"] / 100
        referred = min(pool-direct, pending)
        capacity = p["每期产能"]
        old = min(repeat, capacity)
        new = min(direct, capacity-old)
        invited = min(referred, capacity-old-new)
        served = old + new + invited
        pool -= new + invited
        # Cohorts use Decimal. From cash flows onward keep exact fractions, so
        # separately discounted plans cannot break a tie by a rounding residue.
        cash = (Fraction(served) * (Fraction(p["单次贡献"]) + Fraction(saving))
                - Fraction(invited) * Fraction(p["推荐每客成本"]) - Fraction(p["每期固定支出"]))
        trace.append({"复购": old, "常规新客": new, "推荐新客": invited, "付费": served,
                      "剩余新客池": pool, "未接需求": repeat+direct+referred-served,
                      "每单节省": saving, "首轮复购提升百分点": lift, "经营现金流": cash})
        cohorts.append(new + invited)
        pending = served*p["每百客净推荐"]/100 if referral else ZERO
        if learn:
            experience = experience * (1-learn["每期遗忘%"]/100) + served
    cashflows = [-Fraction(initial["启动投入"])] + [s["经营现金流"] for s in trace]
    values = list(accumulate(c * w for c, w in zip(cashflows, settings["折现因子"])))
    return values, cashflows, trace


def interaction(values):
    return values["AB"] - values["A"] - values["B"] + values["现状"]


def show(value):
    return float(round(value, 2))


def compare(settings, plans, case, details):
    start, changed = case
    runs = {}
    for referral, learning in ((True, True), (True, False), (False, True), (False, False)):
        runs[referral, learning] = {
            k: simulate(settings, plans[k], start, changed[k], referral, learning) for k in PLANS
        }
    full = runs[True, True]
    delta = {mode: {k: v[0][-1] - run["现状"][0][-1] for k, v in run.items()}
             for mode, run in runs.items()}
    both, neither = delta[True, True], delta[False, False]
    summary, cumulative = {}, {}
    stats = {}
    for k, (values, flows, trace) in full.items():
        cumulative[k] = values
        running = list(accumulate(a-b for a, b in zip(flows, full["现状"][1])))
        funding = max(0, -min(running))
        last_negative = max((t for t, balance in enumerate(running) if balance < 0), default=-1)
        payback = last_negative+1 if last_negative+1 < len(running) else None
        stats[k] = (both[k], funding)
        row = {"净现值": show(values[-1]), "相对现状净现值": show(both[k]), "峰值增量垫资": show(funding),
               "持续回本期": payback, "累计首次购买": show(settings["可开发新客"]-trace[-1]["剩余新客池"]),
               "累计付费人次": show(sum(s["付费"] for s in trace)),
               "未接需求人次": show(sum(s["未接需求"] for s in trace)),
               "关闭两条反馈后相对现状净现值": show(neither[k]),
               "两条反馈合计增值": show(both[k]-neither[k]),
               "仅关闭推荐的损失": show(both[k]-delta[False, True][k]),
               "仅关闭积累的损失": show(both[k]-delta[True, False][k])}
        if details:
            row["逐期"] = [dict({j: show(v) for j, v in s.items()},
                               累计相对净现值=show(values[t]-full["现状"][0][t]))
                          for t, s in enumerate(trace, 1)]
        summary[k] = row
    first = {k: (plans if start > 1 else changed)[k]["首购率%"] for k in PLANS}
    extra = interaction(both)
    return {
        "调整起始期": start,
        "第1期输入首购率交互百分点": show(interaction(first)),
        "全期净现值交互": show(extra),
        "净现值交互方向": "正" if extra > 0 else "负" if extra < 0 else "零",
        "反馈对交互的增量": show(extra-interaction(neither)),
        "方案": summary,
    }, stats, cumulative


def compare_feasible(cumulative, feasible):
    alternatives = [k for k in feasible if k != "AB"]
    best = max((cumulative[k][-1] for k in alternatives), default=None)
    winners = [k for k in alternatives if cumulative[k][-1] == best]
    if "AB" not in feasible or not alternatives:
        return {"最佳可行替代": winners, "组合相对最佳可行替代": None, "组合持续领先起始期": None,
                "组合表现": "组合未通过" if "AB" not in feasible else "无可行替代"}
    gaps = [value - max(cumulative[k][t] for k in alternatives)
            for t, value in enumerate(cumulative["AB"])]
    last_behind = max((t for t, v in enumerate(gaps) if v <= 0), default=-1)
    return {"最佳可行替代": winners, "组合相对最佳可行替代": show(gaps[-1]),
            "组合表现": "领先" if gaps[-1] > 0 else "落后" if gaps[-1] < 0 else "持平",
            "组合持续领先起始期": last_behind+1 if last_behind+1 < len(gaps) else None}


def combination_summary(reports, feasible):
    total = len(reports)
    scope = "仅测基准，未做压力测试。" if total == 1 else f"共推演 {total} 个情景。"
    missing = [k for k in PLANS if k not in feasible]
    if missing:
        value = "、".join(missing) + " 未通过全部约束和垫资核验，四案交互仅供试算。"
    elif total == 1:
        relation = {"正": "高于", "零": "等于", "负": "低于"}[reports["基准"]["净现值交互方向"]]
        value = f"组合净增值{relation}两项单做的净增值之和。"
    else:
        positive = sum(r["净现值交互方向"] == "正" for r in reports.values())
        value = f"其中 {positive} 个情景下，组合净增值超过两项单做的净增值之和。"
    if "AB" not in feasible:
        choice = "组合暂不列入投入候选。"
    elif len(feasible) == 1:
        choice = "没有可行替代，无法判断组合是否更优。"
    elif total == 1:
        relation = {"领先": "高于", "持平": "等于", "落后": "低于"}[reports["基准"]["组合表现"]]
        choice = f"组合净现值{relation}最佳可行替代。"
    else:
        ahead = sum(r["组合表现"] == "领先" for r in reports.values())
        choice = f"组合在 {ahead} 个情景中严格领先最佳可行替代。"
    return scope + value + choice


def analyze(data):
    settings, plans, cases = prepare(data)
    reports, stats, paths = {}, [], {}
    for name, case in cases.items():
        reports[name], measures, paths[name] = compare(settings, plans, case, data.get("明细", False))
        stats.append(measures)
    evaluations, candidates = {}, []
    feasible = ["现状"] if plans["现状"]["约束"] == "通过" else []
    for k in ("A", "B", "AB"):
        floor = min(s[k][0] for s in stats)
        funding = max(s[k][1] for s in stats)
        if plans[k]["约束"] != "通过":
            decision = "先核实或解决约束"
        elif funding > settings["增量垫资上限"]:
            decision = "超过增量垫资上限"
        else:
            feasible.append(k)
            if floor <= 0:
                decision = "至少一个情景未胜过现状"
            else:
                candidates.append((floor, k))
                decision = "条件候选"
        evaluations[k] = {"最低相对净现值": show(floor), "最高增量垫资": show(funding), "判断": decision}
    candidates.sort(key=lambda item: -item[0])
    for name, report in reports.items():
        report.update(compare_feasible(paths[name], feasible))
    if not feasible:
        note = "暂无通过约束和资金检查的方案。"
    elif "现状" not in feasible:
        note = "现状仅作数值参照，不能默认维持。另核实可行替代的绝对资金需求。"
    else:
        note = "无候选时维持现状。"
    return {
        "口径": data["口径"], "需求A": data["需求A"], "需求B": data["需求B"],
        "说明": "情景推演，非因果或置信下界。按已列情景中最低相对净现值降序，平手并列。"
                "金额显示两位小数，交互方向、领先与并列按未舍入值判断。" + note,
        "组合结论": combination_summary(reports, feasible),
        "约束与垫资均通过": feasible,
        "条件候选": [k for _, k in candidates], "筛选": evaluations, "情景": reports,
    }


if __name__ == "__main__":
    core.run_cli(analyze, "比较四种方案的互补、反馈与长期现金流，参见 assets/growth.json")
