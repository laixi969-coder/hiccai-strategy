"""单项策略结论的离线决策书。"""

from html import escape
from pathlib import Path
from string import Template


def num(n):
    return f"{n:,.2f}".rstrip("0").rstrip(".")


def render(r):
    def t(x):
        return escape(str(x))

    scope = r["场景"]
    steps = r["阶段"]
    d, a, k, e = (steps.get(x, {}) for x in ("需求", "优势", "竞争", "表达"))
    parts = []
    for index, (name, stage) in enumerate(steps.items(), 1):
        info = t(stage["说明"])
        if (
            name == "表达"
            and stage["状态"] == "停用"
            and e.get("指标")
            and e["指标"]["关键误读"]["结论"] == "不达标"
        ):
            info = "即使顾客愿意付款，也要先改写容易引起误解的承诺。"
        if name == "需求" and stage.get("固定基础后增选"):
            info += " 该条件下增选 " + num(stage["固定基础后增选"]["估计"]) + " 个百分点。"
        if (
            name == "竞争"
            and stage.get("蛋糕对手")
            and r["机会类型"] == "替代"
            and stage["状态"] == "通过"
            and [stage["原选"]] != stage["蛋糕对手"]
        ):
            info += " 有直接转单证据的对手为" + "、".join(map(t, stage["蛋糕对手"])) + "。"
        style = (
            "ok" if stage["状态"] == "通过" else "wait" if stage["状态"] in ("未采用", "缺证") else "alert"
        )
        parts.append(
            f'<div class="step {style}"><b>0{index}　{name}</b><span>{t(stage["状态"])}</span><p>{info}</p></div>'
        )
    financial = ""
    if k.get("情形"):
        names = {
            "仅我 对 原局": "对手不跟进",
            "双方 对 原局": "我方引发跟进",
            "双方 对 仅对手": "对手原本就会行动",
        }
        rows = ""
        for row in k["情形"]:
            cash = row["净贡献"]
            rows += f"<tr><td>{names[row['比较']]}</td><td>{num(row['净增']['估计'])}</td><td>{num(cash['估计'])}</td><td>{num(cash['下界'])}</td></tr>"
        limit = (
            "即使没有固定费也未必划算。"
            if k["临界值"] <= 0
            else "固定投入临界值约 " + num(k["临界值"]) + " 元。"
        )
        financial = f"""<section><h2>这一组值得投入吗？</h2><p>{t(k["原选"])}　·　{num(k["机会"])} 次机会　·　整笔固定投入 {num(k["固定投入"])} 元</p>
        <table><thead><tr><th>情形</th><th>组合净增 / 单</th><th>净贡献 / 元</th><th>贡献下界 / 元</th></tr></thead><tbody>{rows}</tbody></table>
        <small>{limit} 实际固定费要低于未舍入的临界值，同时组合净增下界为正。主句效果未计入收益。</small></section>"""
    wording = ""
    copy = r.get("样稿", {})
    if copy:
        mark = "停用版本" if r["停用承诺"] else "候选主句" if e["状态"] != "通过" else "小试样稿"
        commentary = ""
        if e.get("指标"):
            gain = e["指标"]["增选"]["估计"]
            risk = e["指标"]["关键误读"]
            commentary = f"{t(e['行为'])}率变化 {num(gain)} 个百分点，关键误读 {num(risk['估计'])}%，预设上限 {num(risk['预设'])}%。"
        condition = {"仅我": "对手未跟进", "双方": "对手已行动"}.get(e.get("条件"), "未核定")
        wording = f"""<section><h2>{t(copy["概念"])}　·　{mark}</h2>
        <div class="pair"><div class="mock"><small>{t(copy["渠道"])}</small><b>{t(copy["新说法"])}</b>
        <p>{t(copy["凭证"])}</p><small>{t(copy["限制"])}</small></div>
        <div class="tasks"><p><b>产品　</b>{t(copy["产品"])}</p><p><b>渠道　</b>{t(copy["展示"])}</p></div></div>
        <small>原句　{t(copy["原说法"])}　·　{condition}。</small><small>{commentary}</small></section>"""
    decision = "请先补齐关键证据，暂不据此分配预算。"
    if r["停用承诺"]:
        decision = t(r["停用原因"])
        if e.get("指标"):
            risk = e["指标"]["关键误读"]
            if risk["估计"] > risk["预设"]:
                decision = (
                    "关键误读率 "
                    + num(risk["估计"])
                    + "%，超过预设的 "
                    + num(risk["预设"])
                    + "%。"
                    + t(copy.get("误读", r["停用原因"]))
                )
    elif "表达" not in steps:
        decision = t(steps[r["首个阻断"] or next(reversed(steps))]["说明"])
    elif r["产品核算通过"]:
        group = "全部目标顾客" if k["原选"] == "全体" else "原选“" + t(k["原选"]) + "”的顾客"
        decision = "先向" + group + "验证“" + t(a["方案"]) + "”。"
        if e["状态"] == "通过":
            low = min(x["净贡献"]["下界"] for x in k["情形"])
            decision += "各情形中最低的净贡献下界为 " + num(low) + " 元。"
        else:
            decision += t(e["说明"])
    elif r["首个阻断"]:
        decision = t(steps[r["首个阻断"]]["说明"])
    evidence = []
    if d.get("原判"):
        evidence.append("<p>需求原判　" + t(d["原判"]) + "</p>")
        evidence.extend("<p>" + t(line) + "</p>" for line in d["组合判断"]["解读"])
        if "经营试算" in d["组合判断"]:
            evidence.append("<p>四案口径　" + t(d["组合判断"]["经营试算"]["口径"]) + "。不与竞争收益相加。</p>")
    if a.get("能力"):
        evidence.append(
            "<p>交付能力　"
            + t(a["能力"])
            + "　"
            + t(a["期限"])
            + "</p><p>参照方案　"
            + t(a["参照"])
            + "　跟进动作　"
            + t(a["响应"])
            + "</p>"
        )
    if copy:
        evidence.append("<p>原方案　" + t(copy["原方案"]) + "</p><p>原说法　" + t(copy["原说法"]) + "</p>")
    for name, b in r["证据"].items():
        evidence.append(f"<p><b>{t(name)} · {t(b['性质'])} · {t(b['批次'])}</b>　{t(b['来源'])}</p>")
    if r["共用选择表"]:
        evidence.append("<p>与竞争共用选择计数　" + "、".join(r["共用选择表"]) + "。同一结果只计一次。</p>")
    if r.get("线索") and not r["证据"]:
        notes = r["线索"]
        decision = t(notes["疑问"])
        wording = (
            "<section><h2>手里有哪些记录？</h2><p>"
            + t(notes["记录"])
            + "</p></section><section><h2>候选方案 · 先核实再使用</h2><p>"
            + t(notes["候选"])
            + "</p></section>"
        )
        parts = [
            f'<div class="step wait"><b>{name}</b><span>待核</span><p>{t(item)}</p></div>'
            for name, item in (
                ("需求", "“" + r["基础需求"] + "”和“" + r["目标需求"] + "”能否一起改变选择？"),
                ("优势", "缺少同价对照和重复交付记录，不能确认有优势。"),
                ("竞争", "还不能确认从谁手里赢得订单。净增与可投入金额未知。"),
                ("表达", "先核对能兑现的范围，再请顾客复述自己的理解。"),
            )
        ]
    action = t(r["下一步"])
    return Template(
        (Path(__file__).resolve().parents[1] / "assets/book.html").read_text(encoding="utf-8")
    ).substitute(
        route="　→　".join(steps),
        project=t(r["项目"]),
        kind=t(r["性质"]),
        question=t(r["问题"] if "表达" in steps else r["项目"] + " · " + next(reversed(steps)) + "判断"),
        scene=t(" · ".join(scope[x] for x in ("顾客", "任务", "价格", "周期"))),
        boundary=t(" · ".join(scope[x] for x in ("决策人", "渠道", "时点"))),
        verdict=t(r["结论"]),
        reason=decision,
        style="stop" if r["停用承诺"] else "",
        stages="".join(parts),
        money=financial,
        sample=wording,
        action=action,
        audit="".join(evidence) or "<p>暂未提交量化证据。不能据此计算收益。</p>",
        limit="仅对此次记录负责，复核原始数据后再作决定。"
        if r["性质"] == "实测"
        else "仅作模拟或待核分析，不支持直接投放。",
    )
