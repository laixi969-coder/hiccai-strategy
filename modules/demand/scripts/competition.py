#!/usr/bin/env python3
"""One exclusive choice per opportunity, with a common portfolio baseline."""
import math
from fractions import Fraction

if __package__:
    from . import priority as core
else:
    import priority as core


def cash(value):
    return float(round(value, 2))


def check_names(names):
    if not all(isinstance(k, str) and k.strip() and k == k.strip() for k in names):
        raise ValueError("备选名须为非空文本且首尾无空格")
    if len(set(names)) != len(names):
        raise ValueError("备选重名，不能跨类别复用名称")


def check_cell(cell, names):
    core.fields(cell, names)
    for name, value in cell.items():
        core.number(value, name, integer=True)
    if not sum(cell.values()):
        raise ValueError("组内至少有一次选择，须计入不买")


def validate(row, names, rivals):
    core.fields(row, ["名称", "需求", "能力", "对标", "设计", "新单贡献",
                      "每机会成本", "固定投入", "我方单改"], ["约束", "响应", "兑现"])
    for key in ("名称", "需求", "能力", "对标"):
        core.label(row, key)
    if row["对标"] not in rivals:
        raise ValueError("对标对象应在外部备选中")
    if row["设计"] not in ("随机", "观察", "情景"):
        raise ValueError("设计应为随机、观察或情景")
    if row.get("约束", "待核") not in ("通过", "待核", "不通过"):
        raise ValueError("约束应为通过、待核或不通过")
    for key in ("新单贡献", "每机会成本", "固定投入"):
        core.number(row[key], key)
    check_cell(row["我方单改"], names)
    groups = 1
    if "响应" in row:
        reply = row["响应"]
        core.fields(reply, ["动作", "路径", "双方都改"], ["对手单改"])
        core.label(reply, "动作")
        if reply["路径"] not in ("独立", "诱发", "未定"):
            raise ValueError("响应路径应为独立、诱发或未定")
        for key in ("双方都改", "对手单改"):
            if key in reply:
                check_cell(reply[key], names)
                groups += 1
    if "兑现" in row:
        proof = row["兑现"]
        core.fields(proof, ["指标", "我方", "对手", "底线%"])
        core.label(proof, "指标")
        core.fraction(proof["我方"])
        core.fraction(proof["对手"])
        if core.number(proof["底线%"], "底线%") > 100:
            raise ValueError("底线不能超过 100%")
    return groups


def rates(cell, limit):
    total = sum(cell.values())
    return {k: core.arm((x, total), limit) for k, x in cell.items()}


def contrast(a, b):
    result = {"差": core.pct(a[0] - b[0])}
    if a[1] is not None:
        result["范围"] = [core.pct(a[1] - b[2]), core.pct(a[2] - b[1])]
    return result


def portfolio(group, margins):
    """Bound a company's combined share using its items and their complement."""
    point = sum(group[k][0] for k in margins)
    if group["本品"][1] is None:
        return point, None, None
    rest = [k for k in group if k not in margins]
    low = max(sum(group[k][1] for k in margins), 1 - sum(group[k][2] for k in rest))
    high = min(sum(group[k][2] for k in margins), 1 - sum(group[k][1] for k in rest))
    return point, low, high


def delivery(proof, limit):
    own, rival = (core.arm(core.fraction(proof[k]), limit) for k in ("我方", "对手"))
    floor = Fraction(str(proof["底线%"])) / 100
    values = {"指标": proof["指标"], "底线%": proof["底线%"],
              "我方%": core.pct(own[0]), "对手%": core.pct(rival[0]),
              "我方领先百分点": contrast(own, rival)}
    if limit is not None:
        values["我方范围%"] = [core.pct(own[1]), core.pct(own[2])]
    passed = limit is not None and own[1] >= floor
    ahead = passed and own[1] > rival[2]
    return values, passed, ahead


def compare(row, before, after, margins, reach):
    """Difference of whole-portfolio contribution. Cost of the change is charged once."""
    new = dict(margins, 本品=Fraction(str(row["新单贡献"])))
    cost = reach * Fraction(str(row["每机会成本"])) + Fraction(str(row["固定投入"]))

    def net(i, j):
        change = sum(Fraction(after[k][i])*new[k] - Fraction(before[k][j])*margins[k]
                     for k in margins)
        return reach * change - cost

    value = net(0, 0)
    rival = row["对标"]
    result = {"本品变化百分点": contrast(after["本品"], before["本品"]),
              "我方合计变化百分点": contrast(portfolio(after, margins), portfolio(before, margins)),
              "对标选项净减少百分点": contrast(before[rival], after[rival]),
              "净增贡献": cash(value)}
    floor = None
    if after["本品"][1] is not None:
        floor = net(1, 2)
        result["净增贡献范围"] = [cash(floor), cash(net(2, 1))]
    return result, value, floor


def crossing(start, end):
    if start == end:
        return "不随响应覆盖变化"
    point = start / (start - end)
    if not 0 <= point <= 1:
        return "两端同号，区间内无回本交点"
    direction = "高于此值亏损" if start > end else "低于此值亏损"
    return {"响应覆盖%": core.pct(point), "方向": direction}


def evaluate(row, base, margins, reach, limit):
    if row["设计"] != "随机":
        limit = None
    original, own = rates(base, limit), rates(row["我方单改"], limit)
    out = {k: row[k] for k in ("名称", "需求", "能力", "对标", "设计")}
    out["约束"] = row.get("约束", "待核")
    out["我方单改时其他选项净减少百分点"] = {
        k: contrast(original[k], own[k]) for k in base if k != "本品"
    }
    out["老品贡献变化"] = cash(reach * sum(
        (own[k][0]-original[k][0])*margins[k] for k in margins if k != "本品"))
    out["对手不动"], first, low = compare(row, original, own, margins, reach)
    floors = [low]
    complete = False
    if "响应" in row:
        reply = row["响应"]
        path = reply["路径"]
        out["响应动作"], out["响应路径"] = reply["动作"], path
        both = rates(reply["双方都改"], limit)
        # If the competitor moves anyway, doing nothing faces the rival-only cell.
        if path in ("诱发", "未定"):
            result, value, low = compare(row, original, both, margins, reach)
            result["回本交点"] = crossing(first, value)
            out["我方诱发响应"] = result
            floors.append(low)
        if path in ("独立", "未定") and "对手单改" in reply:
            other = rates(reply["对手单改"], limit)
            result, value, low = compare(row, other, both, margins, reach)
            result["回本交点"] = crossing(first, value)
            out["对手独立行动"] = result
            floors.append(low)
        complete = path == "诱发" or "对手单改" in reply
    passed = ahead = False
    if "兑现" in row:
        out["交付对比"], passed, ahead = delivery(row["兑现"], limit)

    worst = min(floors) if complete and limit is not None else None
    if worst is not None:
        out["所列路径最低贡献下界"] = cash(worst)
    if out["约束"] == "不通过":
        decision = "受限，重做方案"
    elif limit is None:
        decision = "描述或情景测算，不进投入排序"
    elif out["约束"] != "通过":
        decision = "先核实约束"
    elif not complete:
        decision = "缺响应对照，不能判定竞争后收益"
    elif worst <= 0:
        decision = "未能在所有路径保本，查响应条件或复测"
    elif not passed:
        decision = "先验证交付底线"
    else:
        decision = "可投入候选"
    out["决策"] = decision
    out["交付领先且可投入"] = ahead and decision == "可投入候选"
    return out, worst if decision == "可投入候选" else None


def analyze(data):
    core.fields(data, ["口径", "覆盖", "我方单笔贡献", "外部备选", "原局", "方案"])
    scope = core.label(data, "口径")
    reach = core.number(data["覆盖"], "覆盖", integer=True, positive=True)
    own, rivals, rows = data["我方单笔贡献"], data["外部备选"], data["方案"]
    if not isinstance(own, dict) or "本品" not in own:
        raise ValueError("我方单笔贡献应包括本品")
    if not isinstance(rivals, list) or not rivals or not isinstance(rows, list) or not rows:
        raise ValueError("外部备选与方案均须为非空列表")
    names = list(own) + rivals + ["不买"]
    check_names(names)
    check_cell(data["原局"], names)
    margins = {k: Fraction(str(core.number(v, k))) for k, v in own.items()}
    seen = set()
    controls = {}
    cells = proofs = 0
    for i, row in enumerate(rows, 1):
        try:
            count = validate(row, names, rivals)
            name = core.label(row, "名称")
            if name in seen:
                raise ValueError("方案名称重复")
            seen.add(name)
            reply = row.get("响应", {})
            if "对手单改" in reply and reply["路径"] != "诱发":
                key = row["对标"], reply["动作"].strip()
                if controls.setdefault(key, reply["对手单改"]) != reply["对手单改"]:
                    raise ValueError("同一对标对象的相同动作必须共用同一份对手单改对照")
            if row["设计"] == "随机":
                cells += count
                proofs += 2 * ("兑现" in row)
        except ValueError as error:
            raise ValueError(f"方案 {i}，{error}") from error

    # Simultaneous marginal bounds require no independence between choices in a cell.
    k = ((1 + cells) * len(names) + proofs) if cells else 0
    limit = math.log(2*k / 0.05) if k else None
    results = [evaluate(r, data["原局"], margins, reach, limit) for r in rows]
    candidates = [(v, out["名称"]) for out, v in results if v is not None]
    candidates.sort(key=lambda pair: -pair[0])
    return {
        "口径": scope, "覆盖": reach, "同时界定的比例数": k,
        "说明": "净变化不识别个人转移。至多选一项，按所列路径最低净增下界降序，同值并列。空列表保留现状。",
        "可投入候选": [name for _, name in candidates],
        "明细": [out for out, _ in results],
    }


if __name__ == "__main__":
    core.run_cli(analyze, "衡量竞争响应下的选择与净增贡献，参见 assets/competition.json")
