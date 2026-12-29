"""用选择记录查替代，用可比对照查净增。依赖 Python 3.9+ 标准库。"""

import argparse
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

OWN = {"本品", "自家"}
PAID = {"同类", "跨类"}
TYPES = OWN | PAID | {"自做", "推迟", "不买"}
EPS = 1e-8  # 只抑制浮点抵消误差，业务分界为零


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(obj, required, optional=""):
    must, may = set(required.split()), set(optional.split())
    require(isinstance(obj, dict), "需要对象，字段为 " + required)
    require(not (must - obj.keys()), "缺字段 " + str(sorted(must - obj.keys())))
    extra = obj.keys() - must - may
    require(not extra, "多余字段 " + str(sorted(extra)))


def text(s):
    require(isinstance(s, str) and s.strip() and s.strip() == s, "文字不能为空或含首尾空格")


def number(x, minimum=None, integer=False):
    require(
        type(x) in ((int,) if integer else (int, float))
        and math.isfinite(x)
        and (minimum is None or x >= minimum),
        f"数值或计数无效 {x}",
    )


def validate(doc):
    fields(doc, "项目 性质 场景 行动 依据 选项", "线索 对照 验证")
    for k in ("项目", "场景", "行动", "依据", "验证"):
        if k in doc:
            text(doc[k])
    require(doc["性质"] in ("模拟", "实测"), "性质应为模拟或实测")
    options = doc["选项"]
    require(isinstance(options, dict), "选项应为名称到类型的映射")
    for name, kind in options.items():
        text(name)
        require(name not in ("未知", "全体") and kind in TYPES, "选项名称保留或类型错误")
    kinds = list(options.values())
    require(kinds.count("本品") == 1 and "不买" in kinds, "须有一个本品，并记录不买")
    require(isinstance(doc.get("线索", []), list), "线索应为数组")
    for line in doc.get("线索", []):
        fields(line, "原选 现选 次数 证据 说明")
        number(line["次数"], 1, True)
        text(line["说明"])
        if line["证据"] == "报价未中":
            require(
                line["原选"] == "未知" or options.get(line["原选"]) in TYPES - OWN,
                "已用我方的老客改选应按实际转出核实",
            )
            require(options.get(line["现选"]) in TYPES - OWN, "报价未中须查清实际去向")
            continue
        require(line["证据"] in ("核实", "口述", "并用", "待查"), "证据类别无效")
        for k in ("原选", "现选"):
            require(
                line[k] in options or (line[k] == "未知" and line["证据"] == "待查"),
                "未知去向只能待查，不能算丢单或不买",
            )
    if "对照" not in doc:
        return
    d = doc["对照"]
    fields(d, "设计 核验 分层 样本", "经营 响应")
    require(
        d["设计"] in ("随机", "观察", "情景") and d["核验"] in ("通过", "待核", "不通过"), "设计或核验无效"
    )
    grouped = d["分层"] == "事前原选"
    require(grouped or d["分层"] == "未分层", "只能使用事前原选或未分层")
    require(isinstance(d["样本"], list) and d["样本"], "需要非空样本数组")
    arms, seen = None, set()
    for row in d["样本"]:
        fields(row, "原选 机会 原局 仅我", "双方 仅对手")
        name = row["原选"]
        require(name in options if grouped else name == "全体", "原选与分层不符")
        require(name not in seen, "分组重复")
        seen.add(name)
        number(row["机会"], 1, True)
        current = row.keys() - {"原选", "机会"}
        require(arms is None or arms == current, "各层的条件必须齐全一致")
        arms = current
        for arm in arms:
            cells = row[arm]
            require(
                isinstance(cells, dict) and cells.keys() == options.keys(),
                arm + " 需填全部选项，未知不可填零",
            )
            for count in cells.values():
                number(count, 0, True)
            require(sum(cells.values()) > 0, arm + " 无样本")
    if "响应" in d:
        r = d["响应"]
        fields(r, "对象 动作 路径")
        require(
            options.get(r["对象"]) in PAID and r["路径"] in ("诱发", "独立", "未定"), "响应对象或路径无效"
        )
        text(r["动作"])
    else:
        require(arms == {"原局", "仅我"}, "增加响应组时需说明响应")
    if "经营" in d:
        econ = d["经营"]
        fields(econ, "原单贡献 新单贡献 每机会成本 固定投入 交付")
        require(econ["交付"] in ("可兑现", "待核", "不可兑现"), "交付状态无效")
        for key in ("固定投入", "每机会成本"):
            number(econ[key], 0)
        for key in ("原单贡献", "新单贡献"):
            rates = econ[key]
            require(
                isinstance(rates, dict) and rates.keys() == {x for x, t in options.items() if t in OWN},
                key + " 需覆盖自家全部选项",
            )
            for x in rates.values():
                number(x)


def discover(doc):
    opts, leads, excluded, lost = doc["选项"], {}, {}, {}
    for line in doc.get("线索", []):
        a, b, n, e = (line[k] for k in ("原选", "现选", "次数", "证据"))
        if e == "报价未中":
            lost[b] = lost.get(b, 0) + n
            continue
        if e == "核实":
            left, right = opts[a] in OWN, opts[b] in OWN
            if left != right:
                other = b if left else a
                rec = leads.setdefault(other, {"类型": opts[other], "转入": 0, "转出": 0})
                rec["转出" if left else "转入"] += n
                continue
            e = "自家互转" if left and a != b else "其他未跨界"
        excluded[e] = excluded.get(e, 0) + n
    return {"历史去向": leads, "报价未中去向": lost, "另列": excluded}


@dataclass(frozen=True)
class Band:
    估计: float
    下界: float
    上界: float

    def diff(self, base, h, cost=0):
        return Band(
            (self.估计 - base.估计 - cost) * h,
            (self.下界 - base.上界 - cost) * h,
            (self.上界 - base.下界 - cost) * h,
        )


def total(items, fixed=0):
    rows = list(items)
    return Band(*(math.fsum(getattr(row, k) for row in rows) - fixed for k in ("估计", "下界", "上界")))


def direct(a_j, a_own, b_j, b_own, h):
    """J → 自家组合 减去 自家组合 → J。三类互斥，未知联合分布。"""
    lo = max(a_j.下界 + b_own.下界 - 1, -a_own.上界, -b_j.上界)
    hi = min(1 - b_j.下界 - a_own.下界, a_j.上界, b_own.上界)
    return h * lo, h * hi


def measures(row, arm, options, econ, logterm):
    cells = row[arm]
    n = sum(cells.values())
    radius = math.sqrt(logterm / (2 * n))

    def band(value, low=0, high=1):
        error = (high - low) * radius
        return Band(value, max(low, value - error), min(high, value + error))

    rates = {x: band(c / n) for x, c in cells.items()}
    portfolio = band(sum(cells[x] for x in cells if options[x] in OWN) / n)
    money = None
    if econ:
        margins = econ["新单贡献" if arm in ("仅我", "双方") else "原单贡献"]
        support = [0, *margins.values()]
        money = band(math.fsum((cells[x] / n) * m for x, m in margins.items()), min(support), max(support))
    return rates, portfolio, money


def compare(rows, baseline, changed, options, econ):
    gains, values = {}, {}
    changes = {x: [] for x in options}
    bounds = {x: [] for x, t in options.items() if t not in OWN}
    for name, h, arms in rows:
        a, oa, ma = arms[baseline]
        b, ob, mb = arms[changed]
        gains[name] = ob.diff(oa, h)
        if econ:
            values[name] = mb.diff(ma, h, econ["每机会成本"])
        for x, parts in changes.items():
            parts.append(b[x].diff(a[x], h))
            if x in bounds:
                bounds[x].append(direct(a[x], oa, b[x], ob, h))
    return {
        "比较": changed + " 对 " + baseline,
        "组合净增": total(gains.values()),
        "净贡献": total(values.values(), econ["固定投入"]) if econ else None,
        "分组净增": gains,
        "分组变动贡献": values,
        "选项变化": {x: total(parts) for x, parts in changes.items()},
        "直接净转入": {
            x: {"下界": math.fsum(p[0] for p in pairs), "上界": math.fsum(p[1] for p in pairs)}
            for x, pairs in bounds.items()
        },
    }


def assess(doc):
    validate(doc)
    findings = discover(doc)
    result = {
        "项目": doc["项目"],
        "性质": doc["性质"],
        "行动": doc["行动"],
        **findings,
        "蛋糕对手": [],
        "受影响": [],
        "优先复测": [],
        "判断": "先核对去向",
    }
    if "对照" not in doc:
        return result
    d, opts = doc["对照"], doc["选项"]
    econ, response = d.get("经营"), d.get("响应")
    eligible = d["设计"] == "随机" and d["核验"] == "通过"
    arms = [a for a in ("原局", "仅我", "双方", "仅对手") if a in d["样本"][0]]
    k = len(arms) * len(d["样本"]) * (len(opts) + 1 + int(bool(econ)))
    logterm = math.log(2 * k / 0.05) if eligible else 0
    rows = [
        (s["原选"], s["机会"], {a: measures(s, a, opts, econ, logterm) for a in arms}) for s in d["样本"]
    ]
    pairs = [("原局", "仅我")]
    gaps = []
    if not response:
        gaps.append("缺对手响应")
    else:
        path = response["路径"]
        if path in ("诱发", "未定"):
            pairs.append(("原局", "双方"))
        if path in ("独立", "未定"):
            pairs.append(("仅对手", "双方"))
    runs = []
    for a, b in pairs:
        if a in arms and b in arms:
            runs.append(compare(rows, a, b, opts, econ))
        else:
            gaps.append("缺 " + b + " 对 " + a)
    if not econ:
        gaps.append("缺经营数据")
    elif econ["交付"] != "可兑现":
        gaps.append("交付" + econ["交付"])
    # 对手已确定单独行动时，原局只作诊断，不能改变实际决策。
    independent = bool(response) and response["路径"] == "独立"
    for run in runs:
        run["用于决策"] = not independent or run["比较"] == "双方 对 仅对手"
        run["受影响"], run["蛋糕对手"] = [], []
        if eligible and run["组合净增"].下界 > EPS:
            for x, bound in run["直接净转入"].items():
                if run["选项变化"][x].上界 < -EPS:
                    run["受影响"].append(x)
                    if opts[x] in PAID and bound["下界"] > EPS:
                        run["蛋糕对手"].append(x)
    active = [v for v in runs if v["用于决策"]]
    if not eligible:
        gaps.insert(0, "未通过随机对照核验")
    if eligible and active:
        for key in ("蛋糕对手", "受影响"):
            result[key] = [x for x in opts if all(x in v[key] for v in active)]
        if d["分层"] == "事前原选":

            def score(name):
                return min(v["分组变动贡献" if econ else "分组净增"][name].下界 for v in active)

            candidates = [
                name
                for name, _, _ in rows
                if score(name) > EPS and all(v["分组净增"][name].下界 > EPS for v in active)
            ]
            if candidates:
                top = max(map(score, candidates))
                result["优先复测"] = [n for n in candidates if math.isclose(score(n), top, abs_tol=EPS)]
        if econ:
            result["已测情形固定投入临界值"] = min(total(v["分组变动贡献"].values()).下界 for v in active)

    if econ and econ["交付"] == "不可兑现":
        decision = "先解决交付"
        result["优先复测"] = []
    elif not eligible:
        decision = "仅作描述，补可比对照"
    elif not active:
        decision = "补齐对手行动后的对照"
    elif econ and active[0]["净贡献"].上界 <= EPS:
        decision = "按适用条件不划算" if independent else "原方案不划算"
    elif active[0]["组合净增"].上界 <= EPS:
        decision = "停止按增量推进"
    elif econ and any(v["净贡献"].上界 <= EPS for v in active[1:]):
        decision = "还手后不划算，暂缓投入"
    elif gaps:
        decision = "补证后再决定"
    elif all(v["净贡献"].下界 > EPS and v["组合净增"].下界 > EPS for v in active):
        decision = "按全部覆盖规模可试投"
    else:
        decision = "增量或贡献尚不稳，暂缓投入"
    result.update(
        {
            "判断": decision,
            "缺口": gaps,
            "可推断": eligible,
            "同时估计数": k if eligible else None,
            "覆盖机会": sum(h for _, h, _ in rows),
            "情形": [],
        }
    )

    def export(value):
        if isinstance(value, Band):
            return asdict(value) if eligible else {"估计": value.估计}
        if isinstance(value, dict):
            return {x: export(v) for x, v in value.items()}
        return value

    for run in runs:
        if not eligible:
            del run["直接净转入"]
        result["情形"].append(export(run))
    return result


def unique(pairs):
    output = {}
    for key, value in pairs:
        require(key not in output, "重复字段 " + key)
        output[key] = value
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--html", action="store_true", help="输出可离线查看的增长机会决策卡")
    args = parser.parse_args()
    try:
        doc = json.loads(args.file.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        result = assess(doc)
        data = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if args.html:
            from card import render

            data = render(doc, result)
        print(data)
    except (ValueError, OSError, TypeError, OverflowError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
