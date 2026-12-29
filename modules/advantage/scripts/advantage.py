#!/usr/bin/env python3
"""Discover hypotheses from order evidence or test scoped binary contrasts."""
import argparse
from math import ceil, isfinite, log, sqrt
from pathlib import Path
import json
import re

if __package__:
    from .card import render
else:
    from card import render


# Keep the first seven contrasts in their original order. A missing arm is unknown.
CHECKS = (
    ("先行增选", "仅我", "原局", "增选", "销售在同价、同曝光下对照原方案和改动方案，按全部分组对象统计成交。"),
    ("跟进后增选", "双方", "仅对手", "增选", "销售先查顾客会改选谁。让备选也提供同类结果，随机比较我方改与不改时的成交率。"),
    ("自身达标", "我方", None, "达标", "运营在目标负载下抽查所有履约任务，核对承诺兑现率。"),
    ("跟进后领先", "我方", "对手", "领先", "运营用同一达标口径比较双方，纳入对手实现相同结果的其他做法。"),
    ("能力贡献", "我方", "停用", "能力", "运营在隔离演练中只切换所称能力，保持其他条件一致。"),
    ("复测达标", "复测我方", None, "达标", "运营在期限末以新样本复测兑现率，保留所有失败记录。"),
    ("复测领先", "复测我方", "复测对手", "领先", "运营在期限末对照双方新样本，查对手是否已追平。"),
    ("相对增选", "双方", "同等", "相对增选", "销售固定对手方案和价格，随机比较我方做到同等水平和领先水平的成交率。"),
)
COMBO = (
    ("增加乙的贡献", "我方", "仅甲", "能力", "运营先查只有甲时，是否已能实现整套结果。"),
    ("增加甲的贡献", "我方", "仅乙", "能力", "运营先查只有乙时，是否已能实现整套结果。"),
)
STATES = ("通过", "待核", "不通过")
SOURCES = ("顾客选择", "顾客流失", "企业能力", "资源禀赋", "能力组合")
FAILED = {"跟进后领先": "跟进后差距不足", "复测领先": "复测差距不足",
          "自身达标": "先补交付", "复测达标": "先补交付", "能力贡献": "能力贡献未达门槛",
          "相对增选": "领先带来的增选不足", "增加乙的贡献": "乙的增量不足", "增加甲的贡献": "甲的增量不足"}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("存在重复字段")
    return obj


def fields(obj, required, optional=()):
    if not isinstance(obj, dict):
        raise ValueError("预期对象")
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"缺少字段 {sorted(missing)}，未知字段 {sorted(extra)}")


def texts(obj, names):
    for name in names:
        if not isinstance(obj[name], str) or not obj[name].strip():
            raise ValueError(f"{name} 应为非空文本")


def discover(data):
    """Only join stated outcomes. Never infer a causal link from two anecdotes."""
    notes = data.get("线索", [])
    if not isinstance(notes, list):
        raise ValueError("线索须为列表")
    grouped = {}
    for note in notes:
        fields(note, ["入口", "事实"], ["结果", "做法"])
        texts(note, note)
        if note["入口"] not in SOURCES:
            raise ValueError("未知线索入口")
        if "结果" not in note:
            continue
        group = grouped.setdefault(note["结果"].strip(), {"入口": [], "做法": []})
        for key in group:
            if key in note and note[key].strip() not in group[key]:
                group[key].append(note[key].strip())
    leads = []
    for outcome, group in grouped.items():
        linked = bool(set(group["入口"]).intersection(SOURCES[:2]) and group["做法"])
        leads.append({"结果": outcome, **group, "可对照": linked})
    ready = [lead for lead in leads if lead["可对照"]]
    target = ready[0] if len(ready) == 1 and data["底线"] == "通过" else None
    if data["底线"] != "通过":
        action = "销售先查最近一笔落选记录，向决策人确认缺哪项会直接出局。"
    elif target:
        action = (f'客户经理找一笔原供应商在同价、同负载下的订单，核对能否同样做到“{target["结果"]}”。'
                  '若同样做到，先放下独有性主张。否则查付款前顾客是否知道差别。')
    elif ready:
        action = "销售对照最近一次改选和一次流失，找顾客为哪个结果实际多付钱或放弃了原方案。"
    else:
        action = "客户经理追查最近一笔改选。问清顾客省掉哪一步、谁替他做了什么，再找一笔没做到的反例。"
    return {**data, "线索": notes, "发现": leads, "优先验证": target and target["结果"],
            "入选方向": None, "主打": None, "结论": "从订单中找优势，尚未定论", "下一步": action}


def rate(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,15}/[0-9]{1,15}", value):
        raise ValueError("组计数应为成功数/总数，未测请省略")
    x, n = map(int, value.split("/"))
    if not n or x > n:
        raise ValueError("组计数超过范围")
    return 100*x/n, n


def validate(row):
    required = "名称 需求 能力 对标 跟进 指标 期限 设计 约束 核查".split()
    fields(row, required + ["阈值", "记录"], ["组合", "同等口径", "同等可比"])
    texts(row, required)
    if row["约束"] not in STATES or row["设计"] not in ("随机", "观察"):
        raise ValueError("约束或设计取值有误")
    checks = CHECKS
    if "组合" in row:
        pair = row["组合"]
        fields(pair, ["甲", "乙"])
        texts(pair, pair)
        if pair["甲"].strip() == pair["乙"].strip():
            raise ValueError("组合的两项能力应不同")
        checks += COMBO
    fields(row["阈值"], [], {c[3] for c in checks})
    fields(row["记录"], [], {arm for _, a, b, _, _ in checks for arm in (a, b) if arm})
    if row.get("同等可比", "待核") not in STATES:
        raise ValueError("同等可比须填通过、待核或不通过")
    if "同等口径" in row:
        texts(row, ["同等口径"])
    for value in row["阈值"].values():
        if type(value) not in (int, float) or not 0 < value <= 100 or not isfinite(value):
            raise ValueError("阈值必须大于 0 且不超过 100")
    return checks, {key: rate(v) for key, v in row["记录"].items()}


def comparable(row):
    return (row.get("同等可比") == "通过" and
            row.get("同等口径", "").strip() not in ("", "待核", "不通过", "未知", "未测"))


def contrast(check, row, groups, k, plan):
    name, a, b, metric, follow = check
    limit = row["阈值"].get(metric)
    test = {"项目": name, "单位": "个百分点" if b else "%", "门槛": limit,
            "状态": "未测", "补证": follow}
    # Same-size, perfect outcomes. This is a necessary bound, not a power calculation.
    factor = log(40*k)/2
    if limit is not None:
        best_n = None if limit == 100 else ceil(factor * (2 if b else 1) * (100/(100-limit))**2)
        test["理想最低每组数"] = best_n
    if plan is not None:
        test["状态"] = ("未定门槛" if limit is None else
                      "样本不足" if best_n is None or plan < best_n else "理论可达")
        return test
    if a not in groups or (b and b not in groups):
        return test
    x, n = groups[a]
    y, m = groups[b] if b else (0, None)
    delta = x - y
    test["估计"] = round(delta, 4)
    if b == "同等" and not comparable(row):
        test.update(状态="口径待核", 补证="核对同等组和领先组的价格、曝光、可见承诺及真实交付，只保留领先幅度的差别。")
        return test
    if row["设计"] == "观察":
        test["状态"] = "仅观察"
        return test
    radius = 100*sqrt(factor*(1/n + (1/m if m else 0)))
    lo, hi = max(-100 if b else 0, delta-radius), min(100, delta+radius)
    test["范围"] = [round(lo, 4), round(hi, 4)]
    if limit is None:
        test.update(状态="未定门槛", 补证="先约定足以改变决策的最低标准，再用新样本复测。")
    else:
        test["状态"] = "通过" if lo >= limit else "未过" if hi < limit else "待复测"
        if 100-radius < limit:
            test["满分也不足"] = True
            test["补证"] = (f"{name}即使满分也无法通过。先查一笔失败订单，确认问题后再规划独立复测。"
                          if best_n else "有限样本无法证明百分之百。核查合同和全部失败记录。")
    return test


def evaluate(row, checks, groups, k, plan):
    tests = [contrast(c, row, groups, k, plan) for c in checks]
    if plan is not None:
        return {"名称": row["名称"], "核验": tests}
    failures = [t for t in tests if t["状态"] == "未过"]
    pending = [t for t in tests if t["状态"] != "通过"]
    impossible = next((t for t in pending if t.get("满分也不足")), None)
    if row["约束"] == "不通过":
        status, action = "约束未过", "先解决成本、供给或准入问题，再评估是否主打。"
    elif failures:
        reason = failures[0]
        status, action = FAILED.get(reason["项目"], "改选幅度不足"), reason["补证"]
        if reason["项目"] == "相对增选":
            action = "先保留足以达标的版本。销售换一个确有额外代价的场景，再测领先是否改变签约。"
    elif pending:
        status, action = "待验证", (impossible or pending[0])["补证"]
        if pending[0]["项目"] == "相对增选" and pending[0]["状态"] == "待复测" and not impossible:
            action = (f'销售预先确定新样本量，独立复测同等版和领先版。只有成交率差的下界达到 '
                      f'{pending[0]["门槛"]} 个百分点，才考虑主打。')
        if row["设计"] == "观察":
            action = "销售先找同价同场景的反例。可行时按独立对象随机比较同等版与改进版，以实际成交核实差异。"
    elif row["约束"] == "待核":
        status, action = "约束待核", "财务与运营分别核对贡献、可用产能和履约风险。"
    else:
        limits = row["阈值"]
        status = "期限内通过"
        action = (f'运营与销售下期复测。若达标率下界低于 {limits["达标"]}%，交付领先下界低于 '
                  f'{limits["领先"]} 个百分点，或领先带来的成交增量下界低于 {limits["相对增选"]} 个百分点，撤回建议。')
    out = {**row, "各组率%": {a: round(x, 4) for a, (x, _) in groups.items()},
           "核验": tests, "结论": status, "下一步": action}
    if "双方" in groups and "原局" in groups:
        out["双方相对原局百分点"] = round(groups["双方"][0] - groups["原局"][0], 4)
    if comparable(row) and "同等" in groups and "仅对手" in groups:
        out["补齐增选百分点"] = round(groups["同等"][0] - groups["仅对手"][0], 4)
    return out


def analyze(data, plan=None):
    labels = "项目 性质 场景 先守住 底线 依据".split()
    fields(data, labels, ["候选", "线索"])
    texts(data, labels)
    if data["性质"] not in ("模拟", "实测") or data["底线"] not in STATES:
        raise ValueError("性质或底线取值有误")
    candidates = data.get("候选", [])
    if not isinstance(candidates, list):
        raise ValueError("候选须为列表")
    if not candidates:
        if plan is not None:
            raise ValueError("先确定一个候选与门槛，才能规划样本")
        return discover(data)
    if "线索" in data:
        raise ValueError("先用线索发现方向，再用候选单独核验")
    if plan is not None and (type(plan) is not int or not 1 <= plan < 10**15):
        raise ValueError("每组计划数应为正整数，最多 15 位")
    prepared = [validate(r) for r in candidates]
    if len({r["名称"].strip() for r in candidates}) != len(candidates):
        raise ValueError("候选名称重复")
    k = sum(len(checks) for checks, _ in prepared)
    rows = [evaluate(r, checks, groups, k, plan) for r, (checks, groups) in zip(candidates, prepared)]
    if plan is not None:
        return {"项目": data["项目"], "每组计划数": plan, "预留比较数": k, "候选": rows,
                "说明": "只检查理想条件下是否可能过线。实际样本规划还需考虑预期效果及检验效能。"}
    passed = [r for r in rows if r["结论"] == "期限内通过"]
    pending = [r for r in rows if r["结论"] == "待验证"]
    pick = None
    if data["底线"] != "通过":
        result, follow = "先核查入围条件", "先逐项核查底线，未确认前暂停主打。"
    elif len(passed) == 1:
        pick = passed[0]["名称"]
        result = ("模拟入选 · " if data["性质"] == "模拟" else "建议主打 · ") + pick
        follow = passed[0]["下一步"]
        if passed[0]["双方相对原局百分点"] <= 0:
            follow = "双方跟进后没有超过原局，先查防守价值和新增成本。" + follow
    elif passed:
        result = "多项通过，暂不强排"
        follow = "销售在同价同场景直接比较通过项，以真实成交和履约成本决定先做哪一项。"
    else:
        result = "暂无可确认的尖刀优势"
        if len(rows) == 1:
            follow = rows[0]["下一步"]
        elif len(pending) == 1:
            follow = pending[0]["名称"] + " · " + pending[0]["下一步"]
        elif any(t.get("满分也不足") for r in pending for t in r["核验"]):
            follow = "先查一笔顾客改选和一笔丢单，把可比条件核实后再规划独立复测。"
        else:
            follow = "销售核对一笔改选与一笔丢单，找出最能改变取舍的差异后再做同价对照。"
    return {**data, "候选": rows, "预留比较数": k, "入选方向": pick,
            "主打": pick if data["性质"] == "实测" else None, "结论": result, "下一步": follow}


def main():
    parser = argparse.ArgumentParser(description="发现和验证尖刀优势，示例见 assets/")
    parser.add_argument("file", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--html", action="store_true", help="生成离线决策卡")
    mode.add_argument("--plan", type=int, metavar="N", help="按每组 N 个独立对象预查门槛")
    args = parser.parse_args()
    try:
        data = json.loads(args.file.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        result = analyze(data, args.plan)
        print(render(result) if args.html else json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
