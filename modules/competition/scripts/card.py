"""将同一个评估结果呈现为可打印、离线使用的中文决策卡。"""

import math
from html import escape
from pathlib import Path
from string import Template


def e(value):
    return escape(str(value))


def num(v, plus=False):
    if abs(v) < 1e-8:
        return "0"
    prefix = ("+" if plus else "") if v > 0 else "−"
    if abs(v) < 0.01:
        return prefix + "<0.01"
    return prefix + f"{abs(v):,.2f}".rstrip("0").rstrip(".")


def span(b):
    if not b or "下界" not in b:
        return "未核定"
    return num(math.floor(b["下界"])) + " 至 " + num(math.ceil(b["上界"]))


def table(headers, rows):
    out = "<table><thead><tr>" + "".join(f"<th>{e(x)}</th>" for x in headers) + "</tr></thead><tbody>"
    for values, selected in rows:
        out += (
            ('<tr class="selected">' if selected else "<tr>")
            + "".join(f"<td>{e(x)}</td>" for x in values)
            + "</tr>"
        )
    return out + "</tbody></table>"


def section(n, heading, body):
    return f"<section><h2><i>0{n}</i>{heading}</h2>{body}</section>"


def ledger(items):
    return (
        '<div class="ledger">'
        + "".join(f"<div><span>{e(k)}</span><b>{e(v)}</b></div>" for k, v in items)
        + "</div>"
    )


def history(doc, result):
    leads = result["历史去向"]
    verified = [name for name, row in leads.items() if row["类型"] in ("同类", "跨类") and row["转入"]]
    head = "先查" + "、".join(verified) + "的替代记录" if verified else "先核实顾客原来怎么做"
    lost = result["报价未中去向"]
    reason = "先追一笔成交前取消了什么，再看一次失单后谁接走任务。"
    if leads or lost:
        reason = "缺少可比对照，还算不出本次行动能多赢几单。"
        if not verified:
            exits = [n for n, v in leads.items() if v["转出"]]
            if exits:
                head = "先查老客为何转向" + "、".join(exits)
            elif lost:
                head = "追查报价未中的实际去向"
            else:
                head = "核实原本没有付费购买的顾客为何改选"
    rows = [((name, r["类型"], r["转入"], r["转出"]), name in verified) for name, r in leads.items()]
    body = (
        table(["原方案", "类别", "转入我方", "转出我方"], rows)
        if rows
        else "<p>还没有核实过的跨方案记录。</p>"
    )
    body += "<small>只列能核对原选与现选的记录。样本内的次数不能当作市场份额。</small>"
    content = section(1, "哪些方案真的换过？", body)
    body = "　 /　 ".join(e(k) + " " + str(v) + " 笔" for k, v in result["另列"].items())
    if lost:
        body += (
            "<br>首次报价未中，未计老客流失。实际去向为"
            + "、".join(e(x) + " " + str(n) + " 笔" for x, n in lost.items())
            + "。"
        )
    content += section(
        2,
        "哪些记录另算？",
        "<p>"
        + (body or "暂无线索。")
        + "</p><small>口述要回查，继续并用要拆出少买的部分，失联保留未知。</small>",
    )
    records = [("核实", "已核对的记录"), ("并用", "可能推翻替代的记录")]
    stories = ""
    for typ, title in records:
        line = next((v for v in doc.get("线索", []) if v["证据"] == typ), None)
        if line:
            stories += (
                f"<div><h3>{title}</h3><p>{e(line['原选'])}与{e(line['现选'])}。{e(line['说明'])}</p></div>"
            )
    if stories:
        content += section(3, "钱和工作一起换了去向吗？", '<div class="story">' + stories + "</div>")
    return head, reason, content


def traces(doc):
    return "".join(
        "<p>" + e(f"{l['证据']} · {l['次数']} 笔 · {l['原选']} → {l['现选']} · {l['说明']}") + "</p>"
        for l in doc.get("线索", [])
    )


def quant(doc, result):
    d, opts, runs = doc["对照"], doc["选项"], result["情形"]
    active = [v for v in runs if v["用于决策"]]
    r, valid = (active or runs)[0], result["可推断"]
    context = "对手确定行动时" if r["用于决策"] and r != runs[0] else "对手未还手时"
    econ, response = d.get("经营"), d.get("响应")
    rivals, targets = r["蛋糕对手"], result["优先复测"]
    declines = r["受影响"]
    affected = [x for x in declines if opts[x] in ("同类", "跨类")]
    action = result["判断"]
    if action == "按全部覆盖规模可试投":
        action = f"按计划覆盖 {num(result['覆盖机会'])} 次，可试投"
    labels = {
        "仅我 对 原局": "对手不跟进",
        "双方 对 原局": "我方促使对手跟进",
        "双方 对 仅对手": "对手原本就会行动",
    }
    comparison = labels[r["比较"]]
    if not active:
        judge = "缺少对手确定行动时的比较。以下常规对照仅供参考。"
    elif rivals:
        judge = context + "，蛋糕对手是" + "、".join(rivals) + "。"
        if set(rivals) - set(result["蛋糕对手"]):
            judge += "其他情形下未能全部确认。"
    elif affected:
        judge = "、".join(affected) + "的订单减少，仍不能确认有多少直接转给我们。"
    elif declines:
        judge = "减少的是“" + "、".join(declines) + "”的选择。暂未确认外部付费对手。"
    elif valid:
        judge = "目前无法认定有外部付费对手向我方净转单。"
    else:
        judge = "只能描述样本差异，无法归因给这次行动。"
    if econ and econ["交付"] == "不可兑现":
        judge += "承诺无法交付，暂停推广。"
    elif targets:
        judge += "先复测原选“" + "、".join(targets) + "”的顾客。"
    elif d["分层"] == "未分层":
        judge += "未按原选分组，无法指定优先人群。"
    else:
        judge += "目前没有稳定通过的优先人群。"
    main = next(x for x in opts if opts[x] == "本品")
    delta = r["选项变化"]
    old = math.fsum(delta[x]["估计"] for x in opts if opts[x] == "自家")
    body = ledger(
        [
            ("本品变化 · 单", num(delta[main]["估计"], True)),
            ("自家其他 · 单", num(old, True)),
            ("自家合计 · 单", num(r["组合净增"]["估计"], True)),
        ]
    )
    rows = []
    for x, t in opts.items():
        if t not in ("本品", "自家"):
            rows.append(
                ((x, t, num(delta[x]["估计"], True), span(r.get("直接净转入", {}).get(x))), x in rivals)
            )
    body += table(["其他选择", "类别", "变化 / 单", "直接净转入我方 / 单"], rows)
    body += "<small>" + comparison + "，按 " + num(result["覆盖机会"]) + " 次机会折算。"
    body += (
        "负数代表减少。直接净转入范围含零时，无法确定方向。各行范围不能相加。"
        if valid
        else "差异为样本描述，未估计直接净转入。"
    ) + "</small>"
    content = section(1, "我们多卖的，可能来自哪里？", body)
    if d["分层"] == "事前原选":
        rows = []
        for sample in d["样本"]:
            x = sample["原选"]
            metric = "分组变动贡献" if econ else "分组净增"
            floor = min(v[metric][x]["下界"] for v in active) if valid and active else None
            rows.append(
                (
                    (
                        x,
                        num(sample["机会"]),
                        num(r["分组净增"][x]["估计"], True),
                        num(math.floor(floor)) if floor is not None else "未核定",
                    ),
                    x in targets,
                )
            )
        unit = "贡献下界 / 元" if econ else "净增下界 / 单"
        body = table(["事前原选", "机会", "净增 / 单", unit], rows)
        body += "<small>组内净增按“" + comparison + "”估计，可能包括留住的订单。下界取适用情形中的最低值。"
        body += ("若只投一组，须另扣固定投入。" if econ else "尚未核算成本。") + "</small>"
    else:
        body = "<p>只知道全体顾客的变化。先记录每个人行动前的常用方案，再在组内比较。</p>"
    content += section(2, "先争取哪群人？", body)
    body = ""
    if response:
        explain = {"诱发": "我方行动才会触发", "独立": "我方不行动也会发生", "未定": "两种可能都要核对"}[
            response["路径"]
        ]
        body = f"<p>{e(response['对象'])}{e(response['动作'])}，{explain}。</p>"
    if econ or response:
        rows = []
        for v in runs:
            money = v["净贡献"]
            rows.append(
                (
                    (
                        labels[v["比较"]] + ("" if v["用于决策"] else "（参考）"),
                        num(v["组合净增"]["估计"], True),
                        num(money["估计"], True) if money else "待查",
                        span(money),
                    ),
                    False,
                )
            )
        body += table(["情形", "净增 / 单", "净贡献 / 元", "贡献范围 / 元"], rows)
    if econ:
        body += (
            "<small>每次机会成本 "
            + num(econ["每机会成本"])
            + " 元，固定投入 "
            + num(econ["固定投入"])
            + " 元。"
        )
        if valid and active:
            cap = result["已测情形固定投入临界值"]
            body += (
                "已测条件下固定投入须低于约 " + num(cap) + " 元，贡献下界才为正。"
                if cap > 0
                else "即使免去固定投入，仍有情形的贡献下界不为正。"
            )
        body += "</small>"
    if result["缺口"]:
        body += '<p class="note"><strong>待核　</strong>' + e("、".join(result["缺口"])) + "。</p>"
    content += section(3, "对手还手后，还值得投吗？", body)
    return action, judge, content


def render(doc, result):
    is_trial = "对照" in doc
    headline, reason, content = (quant if is_trial else history)(doc, result)
    audit = traces(doc)
    boundary = "仅表示历史去向，不能据此推算投入回报。"
    if is_trial:
        d = doc["对照"]
        if result["可推断"]:
            boundary = "范围按 95% 同时覆盖计算，取整向外。只涵盖抽样误差与转移不确定性。"
            audit += (
                "<p>同时估计 "
                + str(result["同时估计数"])
                + " 项。独立随机、预先分组、口径一致、无干扰时适用。可触达机会与单笔贡献视作给定。</p>"
            )
        else:
            boundary = "仅作描述。缺少可比随机证据，不支持因果判断和投入决策。"
        audit += "<p>" + e(d["设计"] + "设计 · 核验" + d["核验"] + " · " + d["分层"]) + "</p>"
        for row in d["样本"]:
            audit += "<h3>" + e(row["原选"]) + " · " + num(row["机会"]) + " 次机会</h3>"
            for a in ("原局", "仅我", "双方", "仅对手"):
                if a in row:
                    audit += (
                        "<p>"
                        + a
                        + "　"
                        + e("，".join(x + " " + num(n) for x, n in row[a].items()))
                        + "</p>"
                    )
        if "经营" in d:
            econ = d["经营"]
            for key in ("原单贡献", "新单贡献"):
                audit += (
                    "<p>"
                    + key
                    + "　"
                    + e("，".join(x + " " + num(n) + " 元" for x, n in econ[key].items()))
                    + "</p>"
                )
            audit += "<p>交付核验　" + e(econ["交付"]) + "</p>"
        for run in result["情形"]:
            audit += (
                "<h3>"
                + run["比较"]
                + "</h3><p>组合净增范围　"
                + span(run["组合净增"])
                + "。蛋糕对手　"
                + e("、".join(run["蛋糕对手"]) or "未确认")
                + "</p>"
            )
            audit += table(
                ["选择", "变化估计 / 单", "变化范围 / 单", "直接净转入 / 单"],
                [
                    (
                        (
                            x,
                            num(m["估计"], True),
                            span(m),
                            span(run.get("直接净转入", {}).get(x))
                            if doc["选项"][x] not in ("本品", "自家")
                            else "—",
                        ),
                        False,
                    )
                    for x, m in run["选项变化"].items()
                ],
            )
    path = Path(__file__).resolve().parents[1] / "assets/card.html"
    return Template(path.read_text(encoding="utf-8")).substitute(
        kind="模拟演示" if doc["性质"] == "模拟" else "实测材料 · 条件判断",
        project=e(doc["项目"]),
        scope=e(doc["场景"] + " " + doc["行动"]),
        headline=e(headline),
        reason=e(reason),
        content=content,
        source=e(doc["依据"]),
        boundary=boundary,
        next_step=e(
            doc.get("验证", "核对一笔成交与一笔流失的最终去向。若没有实际替换，撤回对应的竞争判断。")
        ),
        audit=audit or "<p>暂无核实记录。</p>",
    )
