#!/usr/bin/env python3
"""Track fixed service levels over time. One-step upgrade scenarios only."""
import math
from fractions import Fraction

if __package__:
    from . import priority as core
else:
    import priority as core


LEVELS = ("低档", "达标", "升级")
PREDICTORS = ("沿用上期", "线性漂移")
RULES = ("预期线%", "降级容忍百分点", "表达价值线百分点", "升级价值线百分点")
METRICS = {"降级损失": ("达标", "低档"), "突出承诺增益": ("达标", "不突出"), "升级增益": ("升级", "达标")}


def proportion(value, key, positive=True):
    if core.number(value, key, positive=positive) > 100:
        raise ValueError(f"{key} 不得超过100")
    return Fraction(str(value)) / 100


def randomized(source):
    if source["设计"] not in ("随机", "观察", "情景"):
        raise ValueError("设计应为随机、观察或情景")
    return source["设计"] == "随机"


def read_counts(group, required, optional=()):
    core.fields(group, required, optional)
    return {k: core.fraction(v) for k, v in group.items()}


def prepare(data):
    core.fields(data, ["口径", "需求", "档位", "设计", "等距可比", "固定权重%", "判据", "各期"], ["体验实验"])
    for k in ("口径", "需求"):
        core.label(data, k)
    core.fields(data["档位"], LEVELS)
    if len({core.label(data["档位"], k) for k in LEVELS}) != 3:
        raise ValueError("三个档位要能区分")
    if type(data["等距可比"]) is not bool:
        raise ValueError("等距可比必须为布尔值")
    rules = data["判据"]
    core.fields(rules, [*RULES, "连续期数"])
    thresholds = [proportion(rules[k], k, positive=k in ("预期线%", "表达价值线百分点")) for k in RULES]
    if core.number(rules["连续期数"], "连续期数", integer=True) < 2:
        raise ValueError("连续确认至少需要两期")
    raw = data["固定权重%"]
    if not isinstance(raw, dict) or not raw or any(not key.strip() for key in raw):
        raise ValueError("需要命名固定客群")
    weights = {k: proportion(v, k) for k, v in raw.items()}
    if sum(weights.values()) != 1:
        raise ValueError("固定权重之和须为100")
    if not isinstance(data["各期"], list) or not data["各期"]:
        raise ValueError("各期须为非空列表")
    waves = {}
    columns = None
    previous = None
    for wave in data["各期"]:
        core.fields(wave, ["期", "客群"])
        t = core.number(wave["期"], "期", integer=True)
        if previous is not None and (t <= previous or (data["等距可比"] and t != previous+1)):
            raise ValueError("期序须递增，等距可比时不能跳期")
        previous = t
        core.fields(wave["客群"], weights)
        waves[t] = {}
        for name in weights:
            group = read_counts(wave["客群"][name], LEVELS, ["预期", "不突出"])
            if columns is not None and set(group) != columns:
                raise ValueError(f"第{t}期 {name} 测量列不一致，请另分可比窗口")
            columns = set(group)
            waves[t][name] = group
    k = len(waves)*len(weights)*len(columns) if randomized(data) else 0
    trial = None
    if "体验实验" in data:
        raw = data["体验实验"]
        core.fields(raw, ["设计", "对照", "先体验"])
        trial = [read_counts(raw[key], ["低档", "达标"], ["预期"]) for key in ("对照", "先体验")]
        if trial[0].keys() != trial[1].keys():
            raise ValueError("体验实验两组测量须一致")
        if randomized(raw):
            k += 2*len(trial[0])
    return waves, weights, thresholds, trial, k


def difference(a, b):
    if a[1] is None:
        return a[0]-b[0], None, None
    return a[0]-b[0], a[1]-b[2], a[2]-b[1]


def display(interval):
    point, low, high = interval
    out = {"估计": core.pct(point)}
    if low is not None:
        out["范围"] = [core.pct(low), core.pct(high)]
    return out


def rates(row, limit):
    return {key: core.arm(counts, limit) for key, counts in row.items()}


def aggregate(groups, weights, limit):
    standardized, pooled = {}, {}
    intervals = {key: rates(row, limit) for key, row in groups.items()}
    for col in next(iter(groups.values())):
        totals = tuple(map(sum, zip(*(row[col] for row in groups.values()))))
        pooled[col] = core.arm(totals, None)
        point = sum(w*intervals[k][col][0] for k, w in weights.items())
        bounds = [sum(float(w)*intervals[k][col][i] for k, w in weights.items())
                  for i in (1, 2)] if limit is not None else [None, None]
        standardized[col] = (point, *bounds)
    return standardized, pooled, intervals


def metrics(row):
    out = {"预期占比": row["预期"]} if "预期" in row else {}
    for name, (a, b) in METRICS.items():
        if b in row:
            out[name] = difference(row[a], row[b])
    return out


def phase(history, rules, width, supported):
    if not supported or len(history) < width:
        return {"提示": "仅描述，设计、可比性或连续期数不足"}
    expect, loss, signal, gain = rules
    recent = history[-width:]
    defend = all(row["降级损失"][1] > loss for row in recent)
    if all(row["升级增益"][1] > gain for row in recent):
        opportunity = "持续越过升级线，进入竞争和成本验证"
    elif all(row["升级增益"][2] < gain for row in recent):
        opportunity = "持续低于升级线"
    else:
        opportunity = "升级证据未稳定"
    state = "缺预期或表达对照，不能判定角色变化"
    if {"预期占比", "突出承诺增益"} <= history[0].keys():
        added, basic = [], []
        for row in history:
            expected, message = row["预期占比"], row["突出承诺增益"]
            valued = row["降级损失"][1] > loss
            added.append(valued and expected[2] < expect and message[1] > signal)
            basic.append(valued and expected[1] >= expect and -signal < message[1] and message[2] < signal)

        def earlier(events):
            return any(all(events[i-width:i]) for i in range(width, len(events)-width+1))

        if all(row["突出承诺增益"][2] < -signal for row in recent):
            state = "突出承诺持续降低选择率，检查反感或表达干扰"
        elif all(basic[-width:]):
            state = "从加分项转为基本要求的信号" if earlier(added) else "当前有基本要求信号，早期加分未证实"
        elif all(added[-width:]):
            state = "从基本要求回到加分项的信号" if earlier(basic) else "当前有加分信号"
        else:
            state = "证据混合或未连续过线"
    return {"角色": state, "降级损失连续超过容忍线": defend, "更高档": opportunity}


def forecast(series, threshold):
    # Estimate ONE outcome: upgrade minus target. Project each arm within [0,1].
    if len(series) < 5:
        return {"提示": "少于三次滚动检验，不作外推"}

    def project(prefix):
        def next_rate(col):
            first, last = prefix[0][col][0], prefix[-1][col][0]
            return max(0, min(1, last + (last-first)/(len(prefix)-1)))
        last = prefix[-1]
        return last["升级"][0]-last["达标"][0], next_rate("升级")-next_rate("达标")

    errors = []
    for i in range(2, len(series)):
        actual = series[i]["升级"][0] - series[i]["达标"][0]
        errors.append([abs(pred-actual) for pred in project(series[:i])])
    mae = [sum(col)/len(errors) for col in zip(*errors)]
    wins = sum(trend < naive for naive, trend in errors)
    choice = int(mae[1] < mae[0] and wins*2 > len(errors))
    estimates = project(series)
    return {
        "滚动次数": len(errors), "漂移胜出次数": wins,
        "平均绝对误差百分点": dict(zip(PREDICTORS, map(core.pct, mae))),
        "下一期升级增益情景百分点": dict(zip(PREDICTORS, map(core.pct, estimates))),
        "参考情景": PREDICTORS[choice],
        "参考值高于升级线": estimates[choice] > threshold,
        "是否越线的判断不一致": (estimates[0] > threshold) != (estimates[1] > threshold),
        "逐次绝对误差百分点": [dict(zip(PREDICTORS, map(core.pct, pair))) for pair in errors],
    }


def experience(trial, limit):
    before, after = [rates(row, limit) for row in trial]
    losses = [difference(row["达标"], row["低档"]) for row in (before, after)]
    result = {"对照降级损失": display(losses[0]), "先体验降级损失": display(losses[1]),
              "两组降级损失之差": display(difference(losses[1], losses[0]))}
    if "预期" in before:
        result["预期占比组间差"] = display(difference(after["预期"], before["预期"]))
    return result


def analyze(data):
    waves, weights, thresholds, trial, k = prepare(data)
    bound = math.log(2*k/0.05) if k else None
    limit = bound if randomized(data) else None
    supported = limit is not None and data["等距可比"]
    series, rows = [], []
    segments = {name: [] for name in weights}
    for t, groups in waves.items():
        fixed, pooled, intervals = aggregate(groups, weights, limit)
        series.append(fixed)
        for name, sample in intervals.items():
            segments[name].append(metrics(sample))
        rows.append({"期": t, "样本直接汇总": {k: core.pct(v[0]) for k, v in metrics(pooled).items()},
                     "固定构成": {k: display(v) for k, v in metrics(fixed).items()}})
    width = data["判据"]["连续期数"]
    hist = list(map(metrics, series))
    result = {
        "口径": data["口径"], "需求": data["需求"], "档位": data["档位"], "设计": data["设计"],
        "说明": "预期占比为百分数，差值为百分点。跨期群体变化不能单独归因于体验。外推只用于安排验证。",
        "固定构成判断": phase(hist, thresholds, width, supported),
        "各群判断": {s: {**phase(h, thresholds, width, supported),
                         "最新一期": {k: display(v) for k, v in h[-1].items()}} for s, h in segments.items()},
        "判据": data["判据"], "固定权重%": data["固定权重%"], "同时界定的比例数": k, "各期": rows,
    }
    if data["等距可比"] and len(hist) >= 2:
        result["固定构成末期减首期"] = {k: display(difference(hist[-1][k], hist[0][k])) for k in hist[0]}
    if supported:
        result["下期推演"] = forecast(series, thresholds[-1])
    if trial:
        design = data["体验实验"]["设计"]
        result["体验实验"] = {"设计": design,
                              **experience(trial, bound if design == "随机" else None)}
    return result


if __name__ == "__main__":
    core.run_cli(analyze, "固定客群构成，检验需求演化并回测下一期增益，参见 assets/evolution.json")
