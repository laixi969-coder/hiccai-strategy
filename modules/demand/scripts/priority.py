#!/usr/bin/env python3
"""Compare mutually exclusive changes with one common status quo. Python 3.8+."""

import argparse
import json
import math
import re
from fractions import Fraction
from pathlib import Path


def object_once(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"重复字段 {key}")
        obj[key] = value
    return obj


def fields(data, required, optional=()):
    if not isinstance(data, dict):
        raise ValueError("需要 JSON 对象")
    missing = set(required) - data.keys()
    extra = data.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"缺少字段 {sorted(missing)}，未知字段 {sorted(extra)}")


def number(value, label, integer=False, positive=False):
    valid = type(value) is int or (not integer and type(value) is float)
    if not valid or not math.isfinite(value) or value < 0 or (positive and value == 0):
        kind = ("正" if positive else "非负") + ("整数" if integer else "数")
        raise ValueError(f"{label} 应为{kind}")
    return value


def label(data, key):
    value = data[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} 需要有内容的文本")
    return value.strip()


def fraction(text):
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]+/[0-9]+", text):
        raise ValueError("各组用字符串 成功数/总数，如 18/100")
    x, n = map(int, text.split("/"))
    if not 0 <= x <= n or not n:
        raise ValueError(f"组计数无效 {text}")
    return x, n


def kl_boundary(p, outside, limit):
    """Invert the binomial Chernoff bound. Return the outer bracket endpoint."""
    inside = p
    for _ in range(64):
        q = (inside + outside) / 2
        if q == inside or q == outside:
            break
        divergence = p * math.log(p / q) if p else 0
        if p < 1:
            divergence += (1-p) * math.log((1-p) / (1-q))
        if divergence > limit:
            outside = q
        else:
            inside = q
    return outside


def arm(counts, log_limit):
    x, n = counts
    p = Fraction(x, n)
    if log_limit is None:
        return p, None, None
    return (p, kl_boundary(float(p), 0.0, log_limit/n),
            kl_boundary(float(p), 1.0, log_limit/n))


def pct(value):
    return round(float(100 * value), 6)


def signals(row, out):
    if "行为" in row:
        h = row["行为"]
        fields(h, ["机会", "缺口"], ["行动"])
        n = number(h["机会"], "机会", integer=True, positive=True)
        gap = number(h["缺口"], "缺口", integer=True)
        if gap > n:
            raise ValueError("缺口不能超过机会")
        out["缺口率%"] = pct(gap / n)
        if "行动" in h:
            act = number(h["行动"], "行动", integer=True)
            if act > gap:
                raise ValueError("行动不能超过缺口")
            out["有缺口时行动率%"] = pct(act / gap) if gap else None
            out["每千机会行动数"] = round(1000 * act / n, 4)
    if "取舍" in row:
        s = row["取舍"]
        fields(s, ["展示", "最重要", "最不重要"])
        n = number(s["展示"], "展示", integer=True, positive=True)
        best = number(s["最重要"], "最重要", integer=True)
        worst = number(s["最不重要"], "最不重要", integer=True)
        if best + worst > n:
            raise ValueError("最重要与最不重要合计不能超过展示次数")
        out["相对偏好"] = round((best - worst) / n, 6)


def validate(row):
    fields(row, ["名称", "需求"], ["行为", "取舍", "对照", "经营", "约束"])
    out = {k: label(row, k) for k in ("名称", "需求")}
    out["约束"] = row.get("约束", "待核")
    if out["约束"] not in ("通过", "待核", "不通过"):
        raise ValueError("约束只接受 通过、待核、不通过")
    signals(row, out)
    counts = {}
    if "对照" in row:
        test = row["对照"]
        fields(test, ["设计", "现状"], ["降级", "升级"])
        if test["设计"] not in ("随机", "观察"):
            raise ValueError("设计只接受 随机、观察")
        out["设计"] = test["设计"]
        counts = {k: fraction(v) for k, v in test.items() if k != "设计"}
        out["组计数"] = {k: test[k] for k in counts}
    if "经营" in row:
        if not counts:
            raise ValueError("算回本线至少需要现状计数")
        e = row["经营"]
        fields(e, ["覆盖", "原单贡献", "新单贡献", "每机会成本", "固定投入"])
        for k, v in e.items():
            number(v, k, integer=(k == "覆盖"), positive=k in ("覆盖", "新单贡献"))
    return out, counts


def economics(e, base, new, out):
    n = e["覆盖"]
    m0, m1, c, fixed = (Fraction(str(e[k])) for k in ("原单贡献", "新单贡献", "每机会成本", "固定投入"))
    threshold = (base[0]*m0 + c + fixed/n) / m1
    out["回本所需转化率%"] = pct(threshold)
    out["回本所需变化百分点"] = pct(threshold - base[0])
    if threshold > 1:
        out["提示"] = "按当前基线估计，即使全部转化也无法回本"
    if new is None:
        return None

    def net(p1, p0):
        return n * (Fraction(p1)*m1 - Fraction(p0)*m0 - c) - fixed

    extra = round(float(n * (new[0] - base[0])), 4)
    value = float(round(net(new[0], base[0]), 2))
    if new[1] is None:
        out["仅按观察差异试算"] = {"选择差额": extra, "贡献差额": value}
        return None
    out["预计新增选择"] = extra
    out["净增贡献估计"] = value
    lo, hi = net(new[1], base[2]), net(new[2], base[1])
    out["净增贡献范围"] = [float(round(lo, 2)), float(round(hi, 2))]
    return lo, hi


def measure(row, out, counts, log_limit):
    randomized = out.get("设计") == "随机"
    groups = {k: arm(v, log_limit if randomized else None) for k, v in counts.items()}
    for k, (p, _, _) in groups.items():
        out[k + "率%"] = pct(p)
    for key, a, b in (("降级损失", "现状", "降级"), ("升级增益", "升级", "现状")):
        if a in groups and b in groups:
            left, right = groups[a], groups[b]
            out[key + "百分点"] = pct(left[0] - right[0])
            if randomized:
                out[key + "范围百分点"] = [pct(left[1]-right[2]), pct(left[2]-right[1])]
    bounds = None
    if "经营" in row:
        bounds = economics(row["经营"], groups["现状"], groups.get("升级"), out)
    if out["约束"] == "不通过":
        out["决策"] = "受限，先解决硬约束"
    elif "升级" not in counts:
        out["决策"] = "待测升级效果"
    elif not randomized:
        out["决策"] = "观察差异，仅供设计验证"
    elif bounds is None:
        out["决策"] = "待补经营数据"
    elif out["约束"] != "通过":
        out["决策"] = "先核实约束"
    else:
        return bounds
    return None


def analyze(data):
    fields(data, ["口径", "方案"])
    scope, rows = label(data, "口径"), data["方案"]
    if not isinstance(rows, list) or not rows:
        raise ValueError("方案必须是非空列表")
    prepared = []
    names = set()
    for i, row in enumerate(rows, 1):
        try:
            out, counts = validate(row)
            if out["名称"] in names:
                raise ValueError("方案名称重复")
            names.add(out["名称"])
            prepared.append((out, counts))
        except ValueError as error:
            raise ValueError(f"方案 {i}，{error}") from error
    # One prespecified family. Counting a shared control repeatedly errs on the cautious side.
    k = sum(len(counts) for out, counts in prepared if out.get("设计") == "随机")
    log_limit = math.log(2*k / 0.05) if k else None
    eligible = []
    for row, (out, counts) in zip(rows, prepared):
        bounds = measure(row, out, counts, log_limit)
        if bounds is not None:
            eligible.append((*bounds, out))

    eligible.sort(key=lambda item: -item[0])
    best_floor = max([0.0] + [lo for lo, _, _ in eligible])
    for lo, hi, out in eligible:
        if hi <= 0:
            out["决策"] = "暂缓，未胜过现状"
        elif hi < best_floor:
            out["决策"] = "暂缓，另有更优方案"
        elif lo <= 0:
            out["决策"] = "先复测，尚不能排除亏损"
        else:
            out["决策"] = "可投入候选"
    choices = [out["名称"] for _, _, out in eligible if out["决策"] == "可投入候选"]
    return {
        "口径": scope,
        "随机组数": k,
        "比较说明": "至多选一。按净增下界降序，同值并列。范围重叠时不宣称胜出，未核实和观察项目不参与排序。",
        "可投入候选": choices,
        "明细": [out for out, _ in prepared],
    }


def run_cli(analyzer, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("file", type=Path, help="UTF-8 JSON 数据文件")
    args = parser.parse_args()
    try:
        data = json.loads(args.file.read_text(encoding="utf-8-sig"), object_pairs_hook=object_once)
        print(json.dumps(analyzer(data), ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    run_cli(analyze, "比较同一决策下的互斥改动，参见 assets/priority.json")
