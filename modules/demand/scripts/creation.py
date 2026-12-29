#!/usr/bin/env python3
"""Measure task expansion and audit category base rates on separate denominators."""
import math
from fractions import Fraction

if __package__:
    from . import priority as core
else:
    import priority as core


CONTROL, INFO, PRODUCT, BOTH = ("对照", "仅提醒", "仅供给", "提醒加供给")
OPTIONS = ("本品", "自家其他", "外部付费", "免费自办", "未完成")
SCENE = "其中目标场景"
CLASSES = ("有信号", "无信号")
SUPPORTED = "观察窗内支持持续新增"
UNAVAILABLE = ("只报描述差异", "常态观察期不足")


def flag(obj, key):
    if type(obj[key]) is not bool:
        raise ValueError(f"{key} 应为 true 或 false")
    return obj[key]


def count_cell(row, n, scene):
    core.fields(row, [*OPTIONS, SCENE] if scene else OPTIONS)
    for key, x in row.items():
        core.number(x, key, integer=True)
    if sum(row[k] for k in OPTIONS) != n:
        raise ValueError("五项合计须等于原始分组人数，失访不能记为未完成")
    counts = {"任务": n - row["未完成"], "付费": sum(row[k] for k in OPTIONS[:3]),
              "我方": row["本品"] + row["自家其他"], "本品": row["本品"]}
    if scene:
        if row[SCENE] > counts["任务"]:
            raise ValueError("目标场景不能多于全部完成")
        counts["目标场景"] = row[SCENE]
    return counts


def contrast(plus, minus):
    point = sum(a[0] for a in plus) - sum(a[0] for a in minus)
    if plus[0][1] is None:
        return point, None, None
    low = sum(a[1] for a in plus) - sum(a[2] for a in minus)
    high = sum(a[2] for a in plus) - sum(a[1] for a in minus)
    return point, low, high


def report(effect):
    out = {"估计": core.pct(effect[0])}
    if effect[1] is not None:
        out["范围"] = [core.pct(effect[1]), core.pct(effect[2])]
    return out


def cumulative(effects):
    # Sum simultaneous marginal bounds. Units can return in later periods.
    return tuple(sum(v) if v[0] is not None else None for v in zip(*effects))


def summarize(changes):
    point = {k: v[0] for k, v in changes.items()}
    out = {k: report(v) for k, v in changes.items()}
    out["本品净增分解"] = {
        "自家其他净减少": core.pct(point["本品"]-point["我方"]),
        "外部付费净减少": core.pct(point["我方"]-point["付费"]),
        "免费自办净减少": core.pct(point["付费"]-point["任务"]),
        "全部任务净增": core.pct(point["任务"]),
    }
    if "目标场景" in changes:
        out["其他场景净变化"] = core.pct(point["任务"]-point["目标场景"])
    return out


def experiment(data):
    core.fields(data, ["口径", "任务", "供给", "设计", "最低任务增量百分点", "常态确认期数",
                       "组人数", "各期"], ["提醒", "目标场景"])
    for key in ("口径", "任务", "供给"):
        core.label(data, key)
    if data["设计"] not in ("随机", "观察", "情景"):
        raise ValueError("设计应为随机、观察或情景")
    factorial = "提醒" in data
    scene = "目标场景" in data
    for key in ("提醒", "目标场景"):
        if key in data:
            core.label(data, key)
    sizes = data["组人数"]
    core.fields(sizes, [CONTROL, PRODUCT, INFO, BOTH] if factorial else [CONTROL, PRODUCT])
    for key, n in sizes.items():
        core.number(n, key, integer=True, positive=True)
    threshold = core.number(data["最低任务增量百分点"], "最低任务增量百分点") / 100
    if threshold > 1:
        raise ValueError("最低任务增量不能超过 100 个百分点")
    width = core.number(data["常态确认期数"], "常态确认期数", integer=True, positive=True)
    if width < 2:
        raise ValueError("持续新增至少需要两个常态期")
    waves = data["各期"]
    if not isinstance(waves, list) or not waves:
        raise ValueError("各期须为非空列表")
    k = len(waves) * len(sizes) * (4+scene)
    limit = math.log(2*k/0.05) if data["设计"] == "随机" else None
    pairs = {PRODUCT: (PRODUCT, CONTROL)}
    if factorial:
        pairs.update({INFO: (INFO, CONTROL), BOTH: (BOTH, CONTROL),
                      "有提醒时供给增益": (BOTH, INFO), "有供给时提醒增益": (BOTH, PRODUCT)})
    changes = {name: [] for name in pairs}
    interactions = []
    periods = []
    for t, wave in enumerate(waves, 1):
        core.fields(wave, ["期", "常态", "分组"])
        if core.number(wave["期"], "期", integer=True) != t:
            raise ValueError("各期须从 1 起连续编号")
        result = {"期": t, "常态": flag(wave, "常态")}
        core.fields(wave["分组"], sizes)
        cells = {}
        for a, n in sizes.items():
            counts = count_cell(wave["分组"][a], n, scene)
            if a in (CONTROL, INFO) and counts["本品"]:
                raise ValueError("未开放本品的组出现本品成交，先核实交叉使用或重设比较")
            cells[a] = {m: core.arm((x, n), limit) for m, x in counts.items()}
        for name, (a, b) in pairs.items():
            diffs = {m: contrast([cells[a][m]], [cells[b][m]]) for m in cells[a]}
            changes[name].append(diffs)
            result[name] = summarize(diffs)
        if factorial:
            task = {a: cells[a]["任务"] for a in sizes}
            interactions.append(contrast([task[BOTH], task[CONTROL]], [task[INFO], task[PRODUCT]]))
            result["任务交互"] = report(interactions[-1])
        periods.append(result)

    totals = {}
    for a, history in changes.items():
        sums = {m: cumulative([h[m] for h in history]) for m in history[0]}
        entry = summarize(sums)
        entry["对比"] = " 减 ".join(pairs[a])
        if limit is None:
            signal = UNAVAILABLE[0]
        elif len(waves) < width or not all(w["常态"] for w in waves[-width:]):
            signal = UNAVAILABLE[1]
        elif sums["任务"][1] > 0 and all(h["任务"][1] > threshold for h in history[-width:]):
            signal = SUPPORTED
        elif sums["任务"][2] <= 0:
            signal = "观察窗内不支持累计增加"
        else:
            signal = "持续新增尚未证实"
        entry["判断"] = signal
        totals[a] = entry
    out = {k: v for k, v in data.items() if k != "各期"}
    out["说明"] = "每期差值用百分点，累计为每百名原始对象的净增次数。净额不能识别个人迁移。"
    if limit is not None:
        out["同时覆盖的比例数"] = k
    if factorial:
        out["累计任务交互"] = report(cumulative(interactions))
    out.update({"累计": totals, "各期": periods})
    return out


def pool(rows, keys):
    counts = [r[k] for r in rows for k in keys if k in r]
    return sum(x for x, _ in counts), sum(n for _, n in counts)


def score(p, x, n):
    # Total squared error over binary cases, not error against a cohort mean.
    return x*(1-p)**2 + (n-x)*p**2


def backtest(history, lag, target):
    baseline = separate = n_cases = 0
    target_base = target_split = target_cases = target_rounds = 0
    rounds = []
    for t, test in history:
        train = [r for s, r in history if s+lag <= t]
        if not all(pool(train, [k])[1] for k in test):
            continue
        p = Fraction(*pool(train, CLASSES))
        ref = split = count = 0
        for k, (x, n) in test.items():
            q = Fraction(*pool(train, [k]))
            ref += score(p, x, n)
            split += score(q, x, n)
            count += n
            if k == target:
                target_base += score(p, x, n)
                target_split += score(q, x, n)
                target_cases += n
                target_rounds += 1
        n_cases += count
        baseline += ref
        separate += split
        rounds.append({"期": t, "市场数": count, "总体误差": round(float(ref/count), 6),
                       "分层误差": round(float(split/count), 6)})
    out = {"检验批次": rounds, "检验市场数": n_cases,
           "目标层检验批数": target_rounds, "目标层检验市场数": target_cases}
    if n_cases:
        out["总体Brier"] = round(float(baseline/n_cases), 6)
        out["分层Brier"] = round(float(separate/n_cases), 6)
    if target_cases:
        out["目标层用总体Brier"] = round(float(target_base/target_cases), 6)
        out["目标层用分层Brier"] = round(float(target_split/target_cases), 6)
    return out, target_rounds >= 3 and separate < baseline and target_split < target_base


def mismatches(rules, trial, name):
    # Historical thresholds must be declared independently of the current result.
    current = {"对比": name, "最低任务增量百分点": trial["最低任务增量百分点"],
               "常态确认期数": trial["常态确认期数"], "组人数": trial["组人数"],
               "各期常态": [w["常态"] for w in trial["各期"]], "含目标场景": "目标场景" in trial}
    core.fields(rules, current)
    core.label(rules, "对比")
    core.number(rules["最低任务增量百分点"], "最低任务增量百分点")
    core.number(rules["常态确认期数"], "常态确认期数", integer=True, positive=True)
    flag(rules, "含目标场景")
    if not isinstance(rules["各期常态"], list) or not all(type(x) is bool for x in rules["各期常态"]):
        raise ValueError("各期常态须为布尔值列表")
    if not isinstance(rules["组人数"], dict):
        raise ValueError("历史组人数须按组给出")
    for key, n in rules["组人数"].items():
        core.number(n, key, integer=True, positive=True)
    return [k for k in current if current[k] != rules[k]]


def category(data, trial):
    required = ["目标实验对比", "历史实验规则"] if trial else ["目标有信号"]
    core.fields(data, ["口径", "成立事件", "早期信号", *required, "登记完整且可比",
                       "成熟间隔", "评估期", "各批"])
    out = {k: core.label(data, k) for k in ("口径", "成立事件", "早期信号")}
    different = []
    if trial:
        name = core.label(data, "目标实验对比")
        if name not in trial["累计"] or trial["累计"][name]["判断"] in UNAVAILABLE:
            raise ValueError("目标实验对比须指向有足够常态期的随机对比，资料不足时只运行任务实验")
        out["目标实验对比"] = name
        different = mismatches(data["历史实验规则"], trial, name)
        positive = trial["累计"][name]["判断"] == SUPPORTED
    else:
        positive = flag(data, "目标有信号")
    target = CLASSES[0 if positive else 1]
    complete = flag(data, "登记完整且可比")
    lag = core.number(data["成熟间隔"], "成熟间隔", integer=True, positive=True)
    now = core.number(data["评估期"], "评估期", integer=True, positive=True)
    if not isinstance(data["各批"], list):
        raise ValueError("各批须为列表")
    history = []
    pending = prev = 0
    for wave in data["各批"]:
        core.fields(wave, ["期"], [*CLASSES, "未到期"])
        t = core.number(wave["期"], "期", integer=True, positive=True)
        if not prev < t <= now:
            raise ValueError("登记期须递增且不晚于评估期")
        prev = t
        if t+lag > now:
            core.fields(wave, ["期", "未到期"])
            pending += core.number(wave["未到期"], "未到期", integer=True, positive=True)
        else:
            counts = {k: core.fraction(wave[k]) for k in CLASSES if k in wave}
            if not counts or "未到期" in wave:
                raise ValueError("成熟批次须给出可核实的成功数/登记数")
            history.append((t, counts))
    out["未到期市场数"] = pending
    if different:
        out["口径不符"] = different
        out["判断"] = "目标实验和历史实验规则不同，保留实验结果，暂不估计成立率"
        return out
    out["目标分层"] = target
    if not complete or not history:
        out["判断"] = "登记不完整、不可比或无到期市场，暂不估计成立率"
        return out
    rows = [r for _, r in history]
    for label, keys in (("总体", CLASSES), ("有信号", CLASSES[:1]), ("无信号", CLASSES[1:])):
        x, n = pool(rows, keys)
        if n:
            out[label] = {"成功数": x, "到期数": n, "历史成立率%": core.pct(Fraction(x, n))}
    out["滚动回测"], improved = backtest(history, lag, target)
    use_group = improved and all(k in out for k in CLASSES)
    out["参考层"] = target if use_group else "总体"
    out["判断"] = ("总体和目标层的回测均改善，参考目标层。" if use_group else
                 "分层证据不足，保留总体基准。") + "仅为历史频率，不能直接预测个案。"
    return out


def analyze(data):
    core.fields(data, [], ["任务实验", "品类档案"])
    if not data:
        raise ValueError("至少提供任务实验或品类档案之一")
    out = {}
    if "任务实验" in data:
        out["任务实验"] = experiment(data["任务实验"])
    if "品类档案" in data:
        out["品类档案"] = category(data["品类档案"], out.get("任务实验"))
    return out


if __name__ == "__main__":
    core.run_cli(analyze, "评估新增任务和新品类历史基准，参见 assets/creation.json")
