"""Test an asymmetric screening rule separately from the final choice, one context at a time."""
import math

if __package__:
    from . import priority as core
else:
    import priority as core


CELLS = ("均未达标", "仅A达标", "仅B达标", "均达标")
LIMITS = ("低入围上限%", "高入围下限%", "可忽略差异百分点", "最小有用差异百分点")
GATES = {("低", "高", "低", "高"): "A单项门槛", ("低", "低", "高", "高"): "B单项门槛",
         ("低", "低", "低", "高"): "并列门槛", ("低", "高", "高", "高"): "任选其一"}
EFFECTS = {"缺A加B": (2, 0), "有A加B": (3, 1), "缺B加A": (1, 0), "有B加A": (3, 2)}


def validate(trial, items):
    core.fields(trial, ["A", "B", "达标口径", "设计", "四组"], ["绕行检查", "核查记录"])
    a, b = (core.label(trial, k) for k in ("A", "B"))
    if a == b or a not in items or b not in items:
        raise ValueError("A 和 B 须为两项已列需求")
    core.label(trial, "达标口径")
    if trial["设计"] not in ("随机", "观察"):
        raise ValueError("设计须为随机或观察")
    bypass = trial.get("绕行检查", "未查")
    if bypass not in ("未查", "发现", "未发现"):
        raise ValueError("绕行检查须为未查、发现或未发现")
    if bypass != "未查" and "核查记录" not in trial:
        raise ValueError("已查绕行时须给出核查记录")
    if "核查记录" in trial:
        core.label(trial, "核查记录")
    groups = trial["四组"]
    core.fields(groups, CELLS)
    measured = False
    for i, name in enumerate(CELLS):
        row = groups[name]
        core.fields(row, ["样本量", "选中"], ["入围"])
        n = core.number(row["样本量"], "样本量", integer=True, positive=True)
        picked = core.number(row["选中"], "选中", integer=True)
        passed = core.number(row.get("入围", n), "入围", integer=True)
        if not picked <= passed <= n:
            raise ValueError("须满足 选中 ≤ 入围 ≤ 原始样本量")
        if i == 0:
            measured = "入围" in row
        if measured != ("入围" in row):
            raise ValueError("四组须全部测量入围或全部省略")
    return a, b, measured


def diff(x, y):
    if x[1] is None:
        return x[0]-y[0], None, None
    return x[0]-y[0], x[1]-y[2], x[2]-y[1]


def report(values):
    out = {"估计": core.pct(values[0])}
    if values[1] is not None:
        out["范围"] = [core.pct(v) for v in values[1:]]
    return out


def pattern_bounds(levels, rates):
    # Marginal experiment arms do not identify anyone's four potential outcomes.
    events = [v if level == "高" else (1-v[0], 1-v[2], 1-v[1])
              for level, v in zip(levels, rates)]
    def bounds(lower, upper):
        return [core.pct(max(0, sum(e[lower] for e in events)-3)),
                core.pct(min(e[upper] for e in events))]
    return {"代入样本率%": bounds(0, 0), "含抽样误差%": bounds(1, 2)}


def decide(gate, effects, bypass, small, useful):
    if gate == "仅观察":
        return [], "观察组只报告差异，先排除客群、价格和可得性差别。"
    if gate == "未测":
        return [], "缺独立入围记录。保留增量比较，不能从成交倒推入围。"
    if gate == "未设阈值":
        return [], "保留估计和范围。另定事前标准，用独立样本验证。"
    if gate == "四组均高":
        return [], "两项都不足也能稳定入围。本次未见单项门槛，按最终选择的增量比较方案。"
    if gate == "四组均低":
        return [], "两项都达标仍很少入围。先查遗漏的筛选条件与可得性。"
    if gate == "未判定":
        return [], "没有形成明确的入围模式。查逐组范围、筛选过程与反例。"
    if bypass == "发现":
        return [], "发现可绕行路径，按路径拆分后复测。"
    if bypass == "未查":
        return [], "尚未核查例外与替代路径，先回查缺项仍入围的记录。"
    if gate == "并列门槛":
        return [], "只在两项齐备时达到高入围线，按并列门槛处理，不分先后。"
    if gate == "任选其一":
        return [], "两项单独都能达到高入围线，检查不同人群及替代路径。"
    first, second = ("A", "B") if gate == "A单项门槛" else ("B", "A")
    before = effects[f"缺{first}加{second}"]
    after = effects[f"有{first}加{second}"]
    reverse = effects[f"缺{second}加{first}"]
    if before[1] < -small or before[2] > small:
        return [], f"缺{first}加{second}的差异尚不能限定在可忽略范围内，不能排除补偿或损害。"
    if reverse[1] < useful:
        return [], f"缺{second}时，{first}单独改善的选择增益下界未达到有用线。先区分入围与选中。"
    if after[1] < useful:
        return [], f"{first}有入围门槛的证据，过线后加{second}的选择增益下界未达到有用线。"
    return [first, second], f"在本场景和预设容差内，先守住 {first}，再验证 {second} 的新增收益能否覆盖成本。"


def evaluate(trial, pair, thresholds, log_limit):
    a, b, measured = pair
    low, high, small, useful = thresholds or (None,)*4
    limit = log_limit if trial["设计"] == "随机" else None
    result = dict(trial, A=a, B=b, 绕行检查=trial.get("绕行检查", "未查"), 四组={})
    levels, rates, choices = [], [], []
    for name in CELLS:
        row = trial["四组"][name]
        n = row["样本量"]
        choice = core.arm((row["选中"], n), limit)
        choices.append(choice)
        summary = dict(row, **{"选中率%": report(choice)})
        if measured:
            passed = core.arm((row["入围"], n), limit)
            rates.append(passed)
            summary["入围率%"] = report(passed)
            if limit is not None and thresholds:
                status = "低" if passed[2] <= low else "高" if passed[1] >= high else "未定"
                levels.append(status)
                summary["入围判定"] = status
        result["四组"][name] = summary
    gate = GATES.get(tuple(levels), "未判定") if measured else "未测"
    if levels == ["高"]*4 or levels == ["低"]*4:
        gate = "四组均" + levels[0]
    if measured and not thresholds:
        gate = "未设阈值"
    if limit is None:
        gate = "仅观察"
    effects = {k: diff(choices[i], choices[j]) for k, (i, j) in EFFECTS.items()}
    effects["交互差"] = diff(effects["有A加B"], effects["缺A加B"])
    direction, reason = decide(gate, effects, result["绕行检查"], small, useful)
    result["入围形态"] = gate
    if tuple(levels) in GATES:
        result["四格入围模式占比界限"] = pattern_bounds(levels, rates)
    result["差异百分点"] = {k: report(v) for k, v in effects.items()}
    result["方向"] = [result[k] for k in direction]
    result["判断"] = reason
    return result


def combine(results):
    # A shared name does not imply the same intervention or background conditions.
    edges = [r["方向"] for r in results if r["方向"]]
    if not edges:
        return [], "未确定单向关系，按各对的入围形态和判断处理。"
    if len(results) == 1:
        return edges[0], "自下而上排列。仅限同一任务、同一阶段和所测水平下的群体选择。"
    remaining = {node for edge in edges for node in edge}
    while remaining:
        starts = remaining - {b for a, b in edges if a in remaining}
        if not starts:
            return [], "存在循环，暂停合图。核对人群、阶段、达标定义及绕行路径。"
        remaining -= starts
    return [], "仅列各对局部判断。请核对固定条件、重复版本与流程记录，不能直接串成多层。"


def thresholds(values):
    core.fields(values, LIMITS)
    limits = [core.number(values[k], k)/100 for k in LIMITS]
    if not limits[0] < limits[1] <= 1 or not limits[2] < limits[3] <= 1:
        raise ValueError("百分数须在 0 至 100 之间，低入围线须低于高线，可忽略差异须小于最小有用差异")
    if limits[0] == 0 or limits[1] == 1 or limits[2] == 0 or limits[3] >= 0.5:
        raise ValueError("有限样本无法按这些界限定向。低线与可忽略差异须大于 0，高线低于 100%，"
                         "两次有用增益各须小于 50 个百分点。绝对门槛请另查规则与机制。")
    return limits


def assess(data, items):
    core.fields(data, ["选中定义", "对照"], ["入围定义", "阈值"])
    core.label(data, "选中定义")
    if "入围定义" in data:
        core.label(data, "入围定义")
    limits = thresholds(data["阈值"]) if "阈值" in data else None
    trials = data["对照"]
    if not isinstance(trials, list) or not trials:
        raise ValueError("对照应为非空列表")
    pairs = [validate(t, items) for t in trials]
    if len({frozenset((a, b)) for a, b, _ in pairs}) != len(pairs):
        raise ValueError("同一对只录一次，反向增益已同时计算")
    if any(m for _, _, m in pairs) and "入围定义" not in data:
        raise ValueError("测得入围时须说明如何独立记录入围")
    k = sum(8 if pair[2] else 4 for t, pair in zip(trials, pairs) if t["设计"] == "随机")
    limit = math.log(2*k/0.05) if k else None
    results = [evaluate(t, pair, limits, limit) for t, pair in zip(trials, pairs)]
    order, note = combine(results)
    return dict(data, 对照=results, 同时覆盖的比例数=k, 自下而上=order, 合图说明=note)
