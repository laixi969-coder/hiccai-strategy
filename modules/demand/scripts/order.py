"""Test an asymmetric screening rule separately from the final choice, one context at a time."""
import math

if __package__:
    from . import bundle
    from . import priority as core
else:
    import bundle
    import priority as core


CELLS = ("均未达标", "仅A达标", "仅B达标", "均达标")
LIMITS = ("低入围上限%", "高入围下限%", "可忽略差异百分点", "最小有用差异百分点")
GATES = {("低", "高", "低", "高"): "A单项门槛", ("低", "低", "高", "高"): "B单项门槛",
         ("低", "低", "低", "高"): "并列门槛", ("低", "高", "高", "高"): "任选其一"}
EFFECTS = {"缺A加B": (2, 0), "有A加B": (3, 1), "缺B加A": (1, 0), "有B加A": (3, 2)}


def validate(trial, items):
    core.fields(trial, ["A", "B", "达标口径", "设计", "四组"], ["绕行检查", "核查记录", "组合门槛%", "组合经营"])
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
    if "组合门槛%" in trial and not 0 < core.number(trial["组合门槛%"], "组合门槛%") < 100:
        raise ValueError("组合门槛须在 0 与 100 之间，不含端点")
    if "组合经营" in trial and trial["设计"] != "随机":
        raise ValueError("观察计数不能直接代入组合经营，请先取得可比随机对照或单独做情景推演")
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


def complement(rate):
    return 1-rate[0], 1-rate[2], 1-rate[1]


def intersection(events):
    # No assumption that adding a feature can only help.
    def bounds(low, high):
        return max(0, sum(e[low] for e in events) - (len(events)-1)), min(e[high] for e in events)
    limits = bounds(1, 2)
    return {"代入样本率%": [core.pct(v) for v in bounds(0, 0)],
            "含抽样误差%": [core.pct(v) for v in limits]}, limits


def joint(trial, choices, interaction):
    info = {"A": trial["A"], "B": trial["B"], "选中交互百分点": report(interaction)}
    if trial["设计"] == "观察":
        return dict(info, 共同必要="观察资料无法识别", 选中互补="仅描述")
    baseline, a, b, both = choices
    deletion = [both, complement(a), complement(b)]
    info["撤任一项即不选"] = intersection(deletion)[0]
    info["仅组合才选"], (low, high) = intersection(deletion + [complement(baseline)])
    threshold = trial.get("组合门槛%")
    if threshold is None:
        status = "下界为正，规模门槛未设" if low > 0 else "无法确认占比为正"
    else:
        info["组合门槛%"] = threshold
        status = "达到门槛" if 100*low >= threshold else "低于门槛" if 100*high < threshold else "是否达标未定"
    info["共同必要"] = status
    info["选中互补"] = "支持" if interaction[1] > 0 else "负交互" if interaction[2] < 0 else "未定"
    if "组合经营" in trial:
        info["经营试算"] = bundle.price(trial["组合经营"], CELLS, choices)
    return info


def constraints(info):
    reasons = []
    failed = False
    if "组合门槛%" in info and info["共同必要"] != "达到门槛":
        failed = info["共同必要"] == "低于门槛"
        reasons.append("仅组合才选的占比" + info["共同必要"] + "。")
    card = info.get("经营试算")
    if card and card["判断"] != "组合领先":
        failed |= card["判断"] in ("组合落后", "组合无法严格领先", "组合未胜过暂缓", "四案可行性未通过")
        reasons.append(card["判断"] + "。")
    if reasons:
        action = ("先核对可行替代、暂缓投入和固定报价。仅当组合净贡献和领先差额的下界都为正时再评。"
                  if card and card["判断"] != "组合领先"
                  else "复核单项仍选的记录。若仅凭四组比例无法判定，改做同人交叉验证。")
        return {"状态": "未过" if failed else "缺证", "说明": "".join(reasons), "验证": action}


def explain(info):
    def band(bounds):
        lo, hi = bounds["含抽样误差%"]
        return f"{lo:.2f}% 至 {hi:.2f}%"

    lines = []
    if "仅组合才选" in info:
        threshold = f'（事前门槛 {info["组合门槛%"]:g}%）' if "组合门槛%" in info else ""
        lines.append(f'从组合撤任一项就不再选的人可能占全体 {band(info["撤任一项即不选"])}。'
                     f'再排除两项都缺时仍选的人，只有两项齐备才选的占比为 {band(info["仅组合才选"])}。'
                     f'{info["共同必要"]}{threshold}。这是潜在反应的界限，无法确定具体是谁。')
    else:
        lines.append("观察组只能描述差异，无法确定有多少人缺一不可。")
    if "方向核验" in info:
        labels = ("缺基础时加另一项可忽略", "基础单独有用", "固定基础后再加另一项能提高总体选中率")
        tests = "，".join(f"{k}（{v}）" for k, v in zip(labels, info["方向核验"].values()))
        lines.append(f'以{info["门槛项"]}为基础。{tests}。')
    path = info.get("仅基础入围未选且组合选中")
    if path:
        caveat = "不能确认增选来自原先已入围的人。" if not path["含抽样误差%"][0] else ""
        lines.append(f'假定选中必先入围。缺基础不入围、仅有基础时入围未选、两项都有才选的人'
                     f'可能占 {band(path)}。{caveat}')
    effect = info["选中交互百分点"]
    interval = ""
    if "范围" in effect:
        lo, hi = effect["范围"]
        interval = f" [{lo:+.2f}, {hi:+.2f}]"
    finding = {"支持": "支持选中率互补", "负交互": "低于两项增量之和",
               "未定": "尚不能确定选中率互补", "仅描述": "仅描述组间差别"}[info["选中互补"]]
    lines.append(f'选中率的加法交互为 {effect["估计"]:+.2f}{interval} 个百分点。'
                 f'{finding}。')
    if "经营试算" in info:
        card = info["经营试算"]
        def cash(v):
            lo, hi = v["范围"]
            return f'{v["估计"]:+,.2f} [{lo:+,.2f}, {hi:+,.2f}] 元'
        cap = card["组合固定投入上限元"]
        note = "四案可行性未通过核验，金额仅供试算。"
        if card["四案可行"] == "通过":
            note = ("即使固定投入为零也未证实组合胜出。" if cap is None
                    else f"要在保守估计下胜过其余三案和暂缓，组合固定投入最多 {cap:,.2f} 元。")
        other = "、".join(card["点估计最佳替代"])
        lines.append(f'按 {card["机会数"]:,} 次机会试算，组合净贡献 {cash(card["四案净贡献元"]["均达标"])}，'
                     f'净贡献交互 {cash(card["净贡献交互元"])}。'
                     f'按点估计，最佳替代为{other}。组合相对最佳替代的净差 {cash(card["组合相对最佳替代元"])}。{card["判断"]}。'
                     '范围只计选中率的抽样误差。' + note)
    else:
        lines.append("未核算四案净贡献，暂不判断组合能否多赚钱。")
    return lines


def check_direction(first, effects, small, useful):
    second = "B" if first == "A" else "A"
    results = {}
    for name, tolerance in ((f"缺{first}加{second}", True),
                            (f"缺{second}加{first}", False),
                            (f"有{first}加{second}", False)):
        _, lo, hi = effects[name]
        if tolerance:
            ok, refuted = lo >= -small and hi <= small, hi < -small or lo > small
        else:
            ok, refuted = lo >= useful, hi < useful
        results[name] = "支持" if ok else "反证" if refuted else "未定"
    return results


def decide(gate, checks, bypass):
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
    if checks[f"缺{first}加{second}"] != "支持":
        return [], f"缺{first}加{second}的差异尚不能限定在可忽略范围内，不能排除补偿或损害。"
    if checks[f"缺{second}加{first}"] != "支持":
        return [], f"缺{second}时，{first}单独改善的选择增益下界未达到有用线。先区分入围与选中。"
    if checks[f"有{first}加{second}"] != "支持":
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
    findings = result["组合判断"] = joint(trial, choices, effects["交互差"])
    checks = {}
    if gate in ("A单项门槛", "B单项门槛"):
        findings["门槛项"] = result[gate[0]]
        checks = findings["方向核验"] = check_direction(gate[0], effects, small, useful)
    if checks and result["绕行检查"] == "未发现":
        # S=1,Y=0 in the gate-only arm is observed, since Y implies S.
        i, j = (1, 2) if gate[0] == "A" else (2, 1)
        p, lo, hi = diff(rates[i], choices[i])
        events = [complement(rates[0]), complement(rates[j]), (p, max(0, lo), hi), choices[3]]
        findings["仅基础入围未选且组合选中"] = intersection(events)[0]
    direction, reason = decide(gate, checks, result["绕行检查"])
    result["入围形态"] = gate
    if tuple(levels) in GATES:
        result["四格入围模式占比界限"] = intersection(
            [v if level == "高" else complement(v) for level, v in zip(levels, rates)]
        )[0]
    result["差异百分点"] = {k: report(v) for k, v in effects.items()}
    block = constraints(findings)
    if block:
        findings["暂停条件"] = block
    findings["解读"] = explain(findings)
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
