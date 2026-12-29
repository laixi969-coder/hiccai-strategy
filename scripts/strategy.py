"""一次业务决策，一份记录。四个计算器只读入各自的原生数据。"""

import argparse
import json
import math
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

if __package__:
    from .dispatch import STEPS, calculate, card, identify
else:
    from dispatch import STEPS, calculate, card, identify

SCOPE = ["编号", "顾客", "任务", "决策人", "时点", "渠道", "价格", "周期", "单位"]
ARMS = ("原局", "仅我", "双方", "仅对手")
OK = ("通过", "限定")
KINDS = ("模拟", "实测", "待核")
EMPTY = {
    "待核",
    "待确认",
    "待验证",
    "待查",
    "未知",
    "未填",
    "未测",
    "未提供",
    "不详",
    "无",
    "-",
    "—",
    "n/a",
    "?",
    "？",
    "tbd",
}
BAD_INPUT = (TypeError, ValueError, KeyError, AttributeError, IndexError, ArithmeticError)


def placeholder(value):
    return isinstance(value, str) and value.strip().lower().strip("。") in EMPTY


DEFAULTS = {
    "需求": "查一次缺少基础条件仍入围的选择，再比较条件满足后改进能否带来付费。",
    "优势": "固定价格和曝光，对照同等结果与领先版本，再核查交付能否重复。",
    "竞争": "记录原选、未买和自家其他款，按先前做法分组复测，补齐响应与成本。",
    "表达": "把凭证放在决定前，用新样本固定产品和价格只换主句，核对误读与真实选择。",
}


def require(value, message):
    if not value:
        raise ValueError(message)


def words(x):
    return isinstance(x, str) and bool(x.strip()) and x.strip() == x


def fields(data, required, optional=()):
    require(isinstance(data, dict), "需要一个对象")
    missing = set(required) - data.keys()
    extra = data.keys() - set(required) - set(optional)
    require(not missing, "缺字段 " + str(sorted(missing)))
    require(not extra, "未知字段 " + str(sorted(extra)))


def validate(c):
    fields(
        c,
        ["项目", "问题", "性质", "场景", "基础需求", "目标需求", "证据"],
        ["范围", "机会类型", "验证计划", "线索"],
    )
    require(
        all(words(c[x]) for x in ("项目", "问题", "基础需求", "目标需求")), "项目、问题和两项需求需填文字"
    )
    require(c["基础需求"] != c["目标需求"], "基础和目标需分别定义")
    require(c["性质"] in KINDS, "性质须为模拟、实测或待核")
    fields(c["场景"], SCOPE)
    require(all(words(x) for x in c["场景"].values()), "场景各项填文字，价格注明单位")
    require(c.get("范围", "优先组") in ("全体", "优先组"), "范围须为全体或优先组")
    require(c.get("机会类型", "替代") in ("替代", "激活", "留存"), "请区分替代、激活和留存")
    if "线索" in c:
        fields(c["线索"], ["记录", "疑问", "候选"])
        require(all(words(x) for x in c["线索"].values()), "请标明记录、疑问和候选方案")
    if "验证计划" in c:
        fields(c["验证计划"], ["负责人", "期限", "动作", "停止"])
        require(all(words(x) for x in c["验证计划"].values()), "验证计划缺实质内容")
    fields(c["证据"], [], STEPS)
    for stage, b in c["证据"].items():
        opt = {
            "需求": [],
            "优势": [],
            "竞争": ["单组核验"],
            "表达": ["原选", "行动", "条件", "独立样本", "独立凭证"],
        }[stage]
        fields(b, ["场景编号", "批次", "来源", "性质", "数据"], ["差异", *opt])
        require(
            all(words(b[k]) for k in ("场景编号", "批次", "来源")) and b["性质"] in KINDS,
            stage + "证据标识不完整",
        )
        require(isinstance(b["数据"], dict), stage + "数据须为对象")
        fields(b.get("差异", {}), [], SCOPE)
        require(all(words(x) for x in b.get("差异", {}).values()), "差异须注明实测口径")
        for k in opt:
            if k in b:
                require(words(b[k]), k + "需填文字")
        if stage == "表达" and "条件" in b:
            require(b["条件"] in ("仅我", "双方"), "表达条件限仅我或双方")
        for k in ("独立样本", "单组核验"):
            if k in b:
                require(b[k] in ("通过", "待核", "不符"), k + "应为通过、待核或不符")


def prepare(c):
    """每份原始观测保留出处，公共字段从同一个场景生成。"""
    scope = c["场景"]
    overview = "，".join(scope[k] for k in SCOPE[1:-1])
    docs, issues = {}, {}
    for name, b in c["证据"].items():
        diff = [k for k, v in b.get("差异", {}).items() if v != scope[k]]
        if b["场景编号"] != scope["编号"]:
            diff.append("场景编号")
        if diff:
            issues[name] = "适用范围不同，另案核对" + "、".join(diff) + "。"
            continue
        d = deepcopy(b["数据"])
        if not d:
            continue
        if name == "需求":
            common = {
                "标题": c["项目"],
                "计数单位": scope["单位"],
                "口径": b["性质"] + "。" + overview + "。" + b["来源"],
            }
        else:
            common = {"项目": c["项目"], "场景": overview, "性质": b["性质"], "依据": b["来源"]}
        if any(k in d and d[k] != v for k, v in common.items()):
            issues[name] = "数据中的项目、性质或适用口径和共同记录冲突。"
            continue
        if b["性质"] == "实测" and (
            placeholder(b["来源"]) or placeholder(b["批次"]) or b["来源"].startswith("模拟")
        ):
            issues[name] = "来源或样本标识待查，不能按实测放行。"
        if b["性质"] == "待核":
            issues[name] = "来源性质尚未核实。"
            continue
        docs[name] = {**d, **common}
    return docs, issues


def match_pair(c, rows):
    return next((t for t in rows if {t["A"], t["B"]} == {c["基础需求"], c["目标需求"]}), None)


def share(c, docs, issues):
    """同批次才可回填。竞争分组表是独立选择的原始计数，不能跨批拼接。"""
    comp = docs.get("竞争", {})
    samples = comp.get("对照", {}).get("样本", [])
    if not samples:
        return []
    evidence = c["证据"]
    own = [x for x, k in comp["选项"].items() if k in ("本品", "自家")]
    totals = {}
    for arm in ARMS:
        if not all(arm in s for s in samples):
            continue
        den = [sum(s[arm].values()) for s in samples]
        require(min(den) > 0, "选择分母不能为零")
        totals[arm] = (
            sum(s[arm][x] for s in samples for x in own),
            sum(den),
            [Fraction(x, sum(den)) for x in den],
        )
    transfers = []
    for stage in ("需求", "优势"):
        if stage not in docs or evidence[stage]["批次"] != evidence["竞争"]["批次"]:
            continue
        trial = comp["对照"]
        if trial["核验"] != "通过" or trial["设计"] != "随机":
            issues[stage] = "共用选择表没有通过随机对照核验，不能据此认定改选效果。"
            continue
        keys = ("原局", "仅我") if stage == "需求" else tuple(totals)
        if any(totals[k][2] != totals["原局"][2] for k in keys):
            issues[stage] = "同批选择的各组构成不同，不能直接合并，先按同一人群构成复核。"
            continue
        if stage == "需求":
            test = match_pair(c, docs[stage].get("层级检验", {}).get("对照", []))
            if not test:
                continue
            base = "仅A达标" if test["A"] == c["基础需求"] else "仅B达标"
            for arm, cell in [("原局", base), ("仅我", "均达标")]:
                row = test["四组"][cell]
                for key, n in zip(("选中", "样本量"), totals[arm][:2]):
                    if row.setdefault(key, n) != n:
                        issues[stage] = f"同批选择在{arm}的{key}冲突。"
        else:
            row = next((r for r in docs[stage].get("候选", []) if r["名称"] == comp["行动"]), None)
            if row is None:
                continue
            response = trial.get("响应")
            if response and (
                response["动作"] != row["跟进"]
                or (c.get("机会类型") != "激活" and response["对象"] != row["对标"])
            ):
                issues[stage] = "共用选择表中的对手或响应动作与优势候选不符。"
                continue
            record = row.setdefault("记录", {})
            for arm, (won, n, _) in totals.items():
                if record.setdefault(arm, f"{won}/{n}") != f"{won}/{n}":
                    issues[stage] = f"同批选择在{arm}的成交数或分母冲突。"
        if stage not in issues:
            transfers.append(stage)
    return transfers


def check_shared_pair(c, docs, issues):
    """同一批计数也可能只在两个上游模块内出现。"""
    packets = c["证据"]
    if packets["需求"]["批次"] != packets["优势"]["批次"]:
        return
    pair = match_pair(c, docs["需求"].get("层级检验", {}).get("对照", []))
    if not pair:
        return
    base = "仅A达标" if pair["A"] == c["基础需求"] else "仅B达标"
    for candidate in docs["优势"].get("候选", []):
        if candidate["需求"] != c["目标需求"]:
            continue
        for arm, cell in [("原局", base), ("仅我", "均达标")]:
            row = pair["四组"][cell]
            actual = candidate.get("记录", {}).get(arm)
            if actual and actual != f"{row['选中']}/{row['样本量']}":
                issues["优势"] = f"与需求同批的{arm}成交数或分母冲突。"


def decision(status, text, action=""):
    return {"状态": status, "说明": text, "验证": action}


def need(c, d):
    a, b = c["基础需求"], c["目标需求"]
    if "单项" in d and not {a, b}.issubset(d["单项"]):
        return decision("冲突", "待验证的需求与本次统计对象不符。")
    study = d.get("层级检验", {})
    pair = match_pair(c, study.get("对照", []))
    if not pair:
        return decision("缺证", "尚无这两项的入围和选择对照，覆盖人数不能确定先后。")
    letter = "A" if pair["A"] == a else "B"
    other = "B" if letter == "A" else "A"
    effect = pair["差异百分点"][f"有{letter}加{other}"]
    findings = pair["组合判断"]
    result = {
        "基础": a,
        "目标": b,
        "完整层序": study["自下而上"],
        "固定基础后增选": effect,
        "原判": pair["判断"],
        "入围形态": pair["入围形态"],
        "组合判断": findings,
    }
    if pair["方向"] == [a, b]:
        verdict = decision("通过", f"所测组合支持先守住{a}，再改善{b}。")
    elif pair["方向"]:
        verdict = decision("冲突", "对照支持相反的先后顺序，重新定义基础与目标。")
    elif (
        pair["设计"] == "随机"
        and pair["入围形态"] == letter + "单项门槛"
        and pair["绕行检查"] == "未发现"
        and findings["方向核验"][f"有{letter}加{other}"] == "支持"
    ):
        verdict = decision("限定", f"层序未定。只在已满足“{a}”的条件下验证“{b}”。")
    else:
        verdict = decision("缺证", pair["判断"])
    # Optional precommitted conditions only narrow adoption. They never establish a direction.
    if "暂停条件" in findings and verdict["状态"] != "冲突":
        verdict = findings["暂停条件"]
    return {**verdict, **result}


def edge(c, a):
    if a["底线"] == "不通过":
        return decision("未过", "基础条件不达标，先修产品。", a["下一步"])
    chosen = next((x for x in a.get("候选", []) if x["名称"] == a.get("入选方向")), None)
    if not chosen:
        return decision("缺证", a["结论"], a["下一步"])
    if chosen["需求"] != c["目标需求"]:
        return decision("冲突", "入选优势解决的是另一项需求。")
    lift = next(t["估计"] for t in chosen["核验"] if t["项目"] == "相对增选")
    return {
        **decision("通过", chosen["名称"] + "。相对同等方案增选 " + f"{lift:g} 个百分点。"),
        "方案": chosen["名称"],
        "能力": chosen["能力"],
        "参照": chosen["对标"],
        "响应": chosen["跟进"],
        "期限": chosen["期限"],
        "领先增选": lift,
        "底线": a["先守住"],
    }


def money(c, doc, k, a):
    obj = doc["选项"]
    trial = doc.get("对照", {})
    response = trial.get("响应", {})
    if doc["行动"] != a["方案"]:
        return decision("冲突", "竞争对照中的行动与已经验证的优势不一致。")
    if a["参照"] not in obj:
        return decision("冲突", "真实备选没有进入本次选择表。")
    mode = c.get("机会类型", "替代")
    if response and ((mode != "激活" and response["对象"] != a["参照"]) or response["动作"] != a["响应"]):
        return decision("冲突", "两阶段采用了不同的响应者或响应动作，分开测算。")
    if trial.get("经营", {}).get("交付") == "不可兑现":
        return decision("未过", "交付能力不足，停止新增承诺。")
    if not k.get("可推断") or k.get("缺口"):
        return decision("缺证", "、".join(k.get("缺口", [])) or "只有去向线索，无法计算净增。")
    scope = c.get("范围", "优先组")
    target = "全体"
    if scope == "优先组":
        if len(k["优先复测"]) != 1:
            return decision("缺证", "未得到唯一的优先人群。并列时保留候选，未分组时只能评估全体。")
        target = k["优先复测"][0]
        if c["证据"]["竞争"].get("单组核验") != "通过":
            return decision("缺证", "先查能否提前识别并单独触达这组顾客，以及缩小范围后单位成本是否不变。")
    if mode == "替代" and a["参照"] not in k["蛋糕对手"]:
        return decision("缺证", "不能确认原参照向我方直接净转单。保留人群线索，暂不按抢单投入。")
    if mode in ("激活", "留存"):
        kinds = {"自做", "推迟", "不买"} if mode == "激活" else {"本品", "自家"}
        if obj.get(target) not in kinds or (mode == "激活" and a["参照"] != target):
            return decision("冲突", "当前人群与所声称的增长来源不相符。")
    fixed = trial["经营"]["固定投入"]
    rows = []
    for v in k["情形"]:
        if not v["用于决策"]:
            continue
        if target == "全体":
            change, net = v["组合净增"], v["净贡献"]
        else:
            change = v["分组净增"][target]
            net = {key: x - fixed for key, x in v["分组变动贡献"][target].items()}
        rows.append({"比较": v["比较"], "净增": change, "净贡献": net})
    require(rows, "没有可用于决策的情形")
    cap = min(r["净贡献"]["下界"] for r in rows) + fixed
    count = sum(r["机会"] for r in trial["样本"] if target == "全体" or r["原选"] == target)
    stats = {
        "原选": target,
        "蛋糕对手": k["蛋糕对手"],
        "机会": count,
        "固定投入": fixed,
        "临界值": cap,
        "情形": rows,
        "响应路径": response["路径"],
        "全体判断": k["判断"],
    }
    if cap - fixed <= 1e-8 or any(r["净增"]["下界"] <= 1e-8 for r in rows):
        return {
            **decision(
                "未过",
                "至少一种适用情形的净增或净贡献下界不为正。",
                "降低固定投入或调整交付成本后，按相同范围复算。",
            ),
            **stats,
        }
    if mode in ("替代", "激活") and target != "全体":
        # 目标组直接转入下界按原全体比较数重算，选择后不缩窄区间。
        sample = next(v for v in trial["样本"] if v["原选"] == target)
        ref = a["参照"]

        def bound(arm, group, upper=False):
            cells = sample[arm]
            n = sum(cells.values())
            r = math.sqrt(math.log(40 * k["同时估计数"]) / (2 * n))
            v = sum(cells[x] for x in group) / n
            return min(1, v + r) if upper else max(0, v - r)

        mine = [x for x in obj if obj[x] in ("本品", "自家")]
        checks = []
        for row in rows:
            new, old = row["比较"].split(" 对 ")
            if bound(old, [ref]) <= bound(new, [ref], True):
                return {**decision("缺证", "目标组没有足够证据证明原方案减少，暂停归因。"), **stats}
            direct = (bound(old, [ref]) + bound(new, mine) - 1) * count
            checks.append(direct)
        stats["目标组直接转入下界"] = min(checks)
        if min(checks) <= 0:
            return {
                **decision(
                    "缺证",
                    "该群体可能增长，但不能确认增量会直接来自原参照。",
                    "复查目标组的实际改选和流失，不把全体替代关系外推到单组。",
                ),
                **stats,
            }
    return {
        **decision("通过", "全体覆盖" if target == "全体" else "优先验证原选“" + target + "”的人群。"),
        **stats,
    }


def wording(c, doc, e, a, k):
    b = c["证据"]["表达"]
    if b.get("行动") != a["方案"] or b.get("原选") != k["原选"]:
        return decision("冲突", "表达试验的人群或行动不同，不能移用结果。")
    if b.get("条件") not in ("仅我", "双方") or (k["响应路径"] == "独立" and b["条件"] != "双方"):
        return decision("冲突", "表达试验没有覆盖实际对手条件。")
    if doc["核对"]["场景"][0] != "通过":
        return decision("冲突", "购买场景核对未通过，先核实顾客与实际决策时点。")
    if e["承诺停用"]:
        return decision("停用", e["理由"], doc["下一步"])
    if any(placeholder(record[1]) for record in doc["核对"].values()):
        return decision("缺证", "核对记录尚无实质依据。")
    if not e["满足试用条件"]:
        return decision(
            "未过" if any(m["结论"] == "不达标" for m in e["指标"].values()) else "缺证",
            e["判断"] + "。" + e["理由"],
            doc["下一步"],
        )
    if b.get("独立样本") != "通过":
        return decision("缺证", "表达试验需核实为独立样本。")
    return decision("通过", e["理由"], doc["下一步"])


def check_trial(packets, docs, raw):
    b = packets["表达"]
    if b["批次"] in {j["批次"] for i, j in packets.items() if i != "表达"}:
        return "表达试验与上游共用批次，不能再次计算增量。"
    if "竞争" not in raw:
        return None
    t = docs["表达"]["试验"]
    if words(b.get("独立凭证")) and not placeholder(b["独立凭证"]):
        return None
    comp = docs["竞争"]
    samples = comp.get("对照", {}).get("样本", [])
    # 摘抄任一分组或全表的原数后改写人群名称，不能视作独立试验。
    for groups in [[s] for s in samples] + ([samples] if len(samples) > 1 else []):
        for labels in [("本品",), ("本品", "自家")]:
            own = [x for x, kind in comp["选项"].items() if kind in labels]
            counts = {
                arm: [
                    sum(g[arm][x] for g in groups for x in own),
                    sum(sum(g[arm].values()) for g in groups),
                ]
                for arm in ARMS
                if arm in groups[0]
            }
            if any(
                counts.get(left) == t["原版"] and counts.get(right) == t["新版"]
                for left, right in [("原局", "仅我"), ("仅对手", "双方"), ("原局", "双方")]
            ):
                return "两组分子和分母与产品对照完全相同。先核对独立分配凭证。"
    return None


def scope_case(c, through):
    """保留被请求的阶段。早期若共用选择表，只从同批竞争材料借计数。"""
    if through is None:
        return c, tuple(STEPS)
    endings = tuple(STEPS.values())[:-1]
    require(through in endings, "请选择需求、优势或竞争作为阶段终点")
    names = tuple(STEPS)[: endings.index(through) + 1]
    fields(c["证据"], [], STEPS)
    kept = {x: b for x, b in c["证据"].items() if x in names}
    source = c["证据"].get("竞争")
    if "竞争" not in names and source and any(b.get("批次") == source.get("批次") for b in kept.values()):
        shared = deepcopy(source)
        table = shared["数据"].get("对照", {})
        costs = table.pop("经营", None)
        if through == "advantage" and isinstance(costs, dict) and costs.get("交付") == "不可兑现":
            table["经营"] = {"交付": "不可兑现"}
        shared["数据"].pop("线索", None)
        kept["竞争"] = shared
    selected = {**c, "证据": kept}
    selected.pop("验证计划", None)
    return selected, names


def evaluate(c, audit=False, through=None):
    c, names = scope_case(c, through)
    validate(c)
    docs, issues = prepare(c)
    packets = c["证据"]
    kinds = {c["性质"], *(v["性质"] for v in packets.values())}
    kind = "模拟" if "模拟" in kinds else "待核" if "待核" in kinds else "实测"
    raw = {}

    def analyze(name):
        if name in docs:
            try:
                raw[name] = calculate(STEPS[name], docs[name])
            except BAD_INPUT as err:
                issues[name] = f"缺失或不适用的{name}输入，请核对 {err}。"

    # 分阶段检查，缺失上游数据仍要保留独立发现的误读或失约。
    analyze("表达")
    if "竞争" in names:
        analyze("竞争")
    elif "竞争" in docs and "竞争" not in issues:
        from modules.competition.scripts.competition import validate as validate_counts

        try:
            table = deepcopy(docs["竞争"])
            table.get("对照", {}).pop("经营", None)
            validate_counts(table)
        except BAD_INPUT as err:
            issues["竞争"] = f"共用选择表无法核对 {err}。"
    reused = []
    for stage in ("需求", "优势"):
        if stage not in docs:
            continue
        if "竞争" in docs and "竞争" not in issues:
            try:
                reused.extend(share(c, {stage: docs[stage], "竞争": docs["竞争"]}, issues))
            except BAD_INPUT as err:
                issues[stage] = f"缺少可对齐的{stage}记录，请复核 {err}。"
        if stage not in issues:
            analyze(stage)
    if "竞争" in issues:
        for stage in ("需求", "优势"):
            if stage in issues and stage in packets and packets[stage]["批次"] == packets["竞争"]["批次"]:
                issues[stage] += " 共用选择表待修复，先核对竞争记录。"
    if "需求" in raw and "优势" in raw:
        check_shared_pair(c, docs, issues)
    if kind == "实测" and any(placeholder(v) for v in c["场景"].values()):
        issues["需求"] = "缺少可核实的决策场景。"
    if "表达" in raw and "试验" in docs["表达"]:
        flag = check_trial(packets, docs, raw)
        if flag:
            issues["表达"] = flag
    action = raw.get("优势", {}).get("入选方向") or raw.get("竞争", {}).get("行动")
    same_copy = (
        "表达" in raw
        and docs["表达"]["核对"]["场景"][0] != "不符"
        and (not action or packets["表达"].get("行动") == action)
    )
    if "表达" in raw and not same_copy:
        issues["表达"] = "表达记录的场景或行动与当前决定不符。另案核实该承诺。"
    steps = {}
    first = None
    for name in names:
        if name in issues:
            row = decision(
                "缺证" if issues[name].startswith(("缺", "只有", "来源")) else "冲突", issues[name]
            )
        elif first:
            row = decision("未采用", f"先处理{first}阶段的判断。")
        elif name not in raw:
            row = decision("缺证", "缺少" + name + "材料。")
        elif name == "需求":
            row = need(c, raw[name])
        elif name == "优势":
            row = edge(c, raw[name])
        elif name == "竞争":
            row = money(c, docs[name], raw[name], steps["优势"])
        else:
            row = wording(c, docs[name], raw[name], steps["优势"], steps["竞争"])
        if (
            name == "表达"
            and "表达" in raw
            and "表达" not in issues
            and not first
            and row["状态"] != "冲突"
        ):
            row.update(
                {
                    "条件": packets[name].get("条件", "未知"),
                    "指标": raw[name]["指标"],
                    "行为": docs[name].get("试验", {}).get("行为", "未测"),
                }
            )
        steps[name] = row
        if row["状态"] not in OK and not first:
            first = name
    # 同场景的交付问题和误读即使前置判断失败也要提示。其他人群的误读另案处理。
    stops = []
    if (
        "竞争" in docs
        and "竞争" not in issues
        and docs["竞争"]["行动"] == action
        and docs["竞争"].get("对照", {}).get("经营", {}).get("交付") == "不可兑现"
    ):
        stops.append("经营记录显示“" + docs["竞争"]["行动"] + "”无法兑现。")
    if same_copy:
        target = steps["竞争"].get("原选")
        wrong_group = target and target != packets["表达"].get("原选")
        if raw["表达"]["承诺停用"] and (not wrong_group or docs["表达"]["核对"]["兑现"][0] == "不符"):
            stops.append(raw["表达"]["理由"])
    stop_copy = bool(stops)
    book = {
        "项目": c["项目"],
        "性质": kind,
        "问题": c["问题"],
        "场景": c["场景"],
        "基础需求": c["基础需求"],
        "目标需求": c["目标需求"],
        "机会类型": c.get("机会类型", "替代"),
        "停用承诺": stop_copy,
        "停用原因": "".join(stops),
        "阶段": steps,
        "首个阻断": first,
        "共用选择表": reused,
        "核对问题": issues,
        "证据": {name: {k: v for k, v in b.items() if k != "数据"} for name, b in packets.items()},
    }
    if audit:
        book["复核"] = {"原始记录": c, "各阶段输入": docs, "各阶段原始结果": raw}
    if through:
        end = names[-1]
        if first:
            headline = "暂停采用，先查" + first
            follow = steps[first]["验证"] or DEFAULTS[first]
        else:
            headline = {
                "需求": "明确需求组合的适用条件",
                "优势": "保留这一优势候选",
                "竞争": "保留这一增长机会",
            }[end]
            follow = {
                "需求": DEFAULTS["需求"],
                "优势": raw.get("优势", {}).get("下一步"),
                "竞争": docs.get("竞争", {}).get("验证"),
            }[end] or DEFAULTS[end]
        if stop_copy:
            headline = "交付不符，暂停承诺和新增投入"
            follow = "先核对交付记录，恢复兑现能力后重新验证。"
        return {**book, "结论": headline, "下一步": follow}

    conflict = same_copy and any(x in raw["表达"]["待处理"] for x in ("兑现", "门槛"))
    product = steps["竞争"]["状态"] == "通过" and not conflict
    allow = not first and kind == "实测" and not stop_copy and raw["表达"]["实测支持试用"]
    headline = (
        "限本场景小范围验证"
        if allow
        else "模拟支持小试，先核实交付与成本"
        if not first and kind == "模拟"
        else "先核实证据来源"
    )
    if first:
        headline = "保留产品方向，暂不换主句" if product else "暂缓投入，先查" + first
    if stop_copy:
        headline = "保留产品方向，停用这句承诺" if product else "停用这句承诺，暂缓投入"
    e = docs.get("表达", {})
    # 只有本场景的样稿可以交给决策书；证据错配时不复制其他场景的话术。
    copy = (
        {
            k: e[k]
            for k in (
                "概念",
                "原方案",
                "原说法",
                "新说法",
                "凭证",
                "限制",
                "按钮",
                "产品",
                "渠道",
                "展示",
                "误读",
            )
        }
        if product and "表达" in raw and steps["表达"]["状态"] != "冲突"
        else {}
    )
    follow = (steps[first]["验证"] or DEFAULTS[first]) if first else e["下一步"]
    if first in issues:
        follow = issues[first] + DEFAULTS[first]
    if stop_copy:
        follow = e["下一步"] if copy else "先撤回该承诺，核查兑现范围和顾客的实际理解。"
    plan = c.get("验证计划", {})
    if (
        not first or (first == "表达" and product and steps["表达"]["状态"] == "停用") or not packets
    ) and plan:
        follow = " · ".join(plan[k] for k in ("负责人", "期限", "动作", "停止"))
    return {
        **book,
        "结论": headline,
        "产品核算通过": product,
        "实测支持小试": allow,
        "样稿": copy,
        "下一步": follow,
        "线索": c.get("线索", {}),
    }


def unique(items):
    result = {}
    for k, v in items:
        require(k not in result, "重复字段 " + k)
        result[k] = v
    return result


def invalid_number(value):
    raise ValueError("不是有限数值 " + value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--html", action="store_true", help="输出离线决策书")
    mode.add_argument("--audit", action="store_true", help="保留转换前后及四阶段原始结果，仅供内部复核")
    mode.add_argument("--plan", type=int, metavar="N", help="单项优势验证，检查每组 N 个对象是否可能达标")
    parser.add_argument(
        "--through", choices=tuple(STEPS.values())[:-1], help="统一记录只分析至本阶段，默认完整决策"
    )
    args = parser.parse_args()
    try:
        case = json.loads(
            args.file.read_text(encoding="utf-8-sig"),
            object_pairs_hook=unique,
            parse_constant=invalid_number,
        )
        name = identify(case)
        if name == "strategy":
            require(args.plan is None, "--plan 只适用于单项优势记录")
            result = evaluate(case, args.audit, args.through)
            if args.html:
                if __package__:
                    from .report import render
                else:
                    from report import render
                print(render(result))
                return
        else:
            require(not args.through and not args.audit, "--through 和 --audit 只适用于统一记录")
            result = calculate(name, case, args.plan)
            if args.html:
                print(card(name, case, result))
                return
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (TypeError, ValueError, KeyError, AttributeError, IndexError, ArithmeticError, OSError) as error:
        parser.error("输入或计算错误，请核对证据与对应字段。" + str(error))


if __name__ == "__main__":
    main()
