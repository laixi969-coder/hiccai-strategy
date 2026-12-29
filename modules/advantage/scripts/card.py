"""Render both order leads and checked comparisons on one offline decision card."""
from html import escape
from pathlib import Path
from string import Template


def number(value, sign=False):
    if value is None:
        return "未测"
    return ("+" if sign and value > 0 else "") + f"{value:.2f}".rstrip("0").rstrip(".")


def cells(values, cell="td", selected=False):
    content = "".join(f"<{cell}>{escape(str(v))}</{cell}>" for v in values)
    tag = ' class="selected"' if selected else ""
    return f"<tr{tag}>{content}</tr>"


def audit(row):
    t = {k: escape(v) for k, v in row.items() if isinstance(v, str)}
    html = [f'<h3>{t["名称"]} · {t["设计"]}</h3><p>{t["需求"]}。对标{t["对标"]}。'
            f'{t["跟进"]}。期限为{t["期限"]}。约束{t["约束"]}。</p>']
    if "同等口径" in t:
        html.append(f'<p><b>同等对照　</b>{t["同等口径"]}</p>')
    if "组合" in row:
        html.append('<p>' + '　'.join(f'{k} · {escape(v)}' for k, v in row["组合"].items()) + '</p>')
    html.append('<p>' + '　'.join(f'{k} {escape(v)}' for k, v in row["记录"].items()) + '</p>')
    if "双方相对原局百分点" in row:
        html.append(f'<p>双方相对原局的成交率变化为 {number(row["双方相对原局百分点"], True)} 个百分点，只作描述。</p>')
    html.append('<table><thead>'+cells(["核验项", "估计", "区间", "门槛", "结论"], "th")+'</thead><tbody>')
    for test in row["核验"]:
        unit = "%" if test["单位"] == "%" else ""
        interval = " 至 ".join(number(x) for x in test.get("范围", [])) or "—"
        val = number(test["估计"]) + unit if "估计" in test else "未测"
        limit = number(test["门槛"]) + unit if test["门槛"] is not None else "未定"
        html.append(cells([test["项目"], val, interval, limit, test["状态"]]))
    html.append("</tbody></table>")
    return "".join(html)


def story(row, tests, selected):
    tag = ' class="selected"' if selected else ""
    evidence = []
    def pct(key):
        return number(row["各组率%"][key]) + "%"
    g = row["各组率%"]
    if "我方" in g and "对手" in g:
        evidence.append(f'{escape(row["指标"])}。我方 {pct("我方")}，对手 {pct("对手")}。')
    if "组合" in row:
        for key, label in row["组合"].items():
            value = pct("仅"+key) if "仅"+key in g else "未测"
            evidence.append(f'只做“{escape(label)}”时为 {value}。')
        evidence.append("逐项拆分只检验交付，不能把各项增量相加。")
    if "停用" in g and "我方" in g:
        evidence.append(f'停用后为 {pct("停用")}。')
    if "复测我方" in g and "复测对手" in g:
        evidence.append(f'期末双方分别为 {pct("复测我方")} 和 {pct("复测对手")}。')
    if row.get("双方相对原局百分点", 1) <= 0:
        evidence.append("双方改动后未超过原局，需另查防守价值。")
    if not evidence:
        evidence.append(f'待核实{escape(row["指标"])}。')
    blocked = next((t for t in tests.values() if t.get("满分也不足")), None)
    if blocked:
        n = blocked["理想最低每组数"]
        evidence.append(f'{blocked["项目"]}按现有组量，即使满分也无法过线。')
        if n:
            evidence.append(f'等组理想下限为每组 {n} 个，实际可能需要更多。')
    return (f'<div{tag}><h3>{escape(row["名称"])}</h3><p>{escape(row["能力"])}。</p>'
            f'<p>{"".join(evidence)}</p><small>{escape(row["核查"])}</small></div>')


def explanation(data):
    if data["底线"] != "通过":
        return "先核对必要的准入和履约条件。"
    rows = data["候选"]
    if data["入选方向"]:
        row = next(r for r in rows if r["名称"] == data["入选方向"])
        g = row["各组率%"]
        return (f'{row["跟进"]}。对手方案固定，我方不提供时成交率为 {number(g["仅对手"])}%，'
                f'做到同等水平为 {number(g["同等"])}%，交付领先时为 {number(g["双方"])}%。')
    if data["结论"].startswith("多项"):
        return "直接比较通过项，再决定优先级。"
    if any(r["结论"] == "待验证" and any(t.get("满分也不足") for t in r["核验"]) for r in rows):
        return "现有样本无法验证部分门槛。先用订单排查反例，保留未证实的方向。"
    for row in rows:
        tests = {t["项目"]: t for t in row["核验"]}
        rel = tests["相对增选"]
        if row["结论"] == "待验证" and rel["状态"] == "口径待核":
            return "同等组的可比性尚未核实，不能把成交差异归给领先。"
        if row["结论"] in ("待验证", "领先带来的增选不足") and rel["状态"] in ("待复测", "未过"):
            return (f'{row["名称"]}。从同等到领先，成交率变化 {number(rel["估计"], True)} 个百分点。'
                    f'预设门槛为 {number(rel["门槛"])} 个百分点，'
                    + ("区间上限仍未达到门槛。" if rel["状态"] == "未过" else "区间仍跨过门槛，暂不能定论。"))
        if row["结论"] == "待验证" and tests["跟进后增选"]["状态"] == "通过" and rel["状态"] != "通过":
            return "已经知道增加服务的效果，仍需单独测量做到同等水平后，进一步领先能否多赢订单。"
        if row["结论"] == "待验证" and tests["能力贡献"]["状态"] == "待复测":
            return "撤掉关键能力后的对照还不能解释交付领先。先排查其他做法。"
    if len(rows) == 1:
        row = rows[0]
        g = row["各组率%"]
        if "原局" in g and "仅我" in g and "双方" not in g:
            return (f'成交率从 {number(g["原局"])}% 变为 {number(g["仅我"])}%。'
                    '只测过我方改动，仍缺对手跟进后的对照。')
        return row["名称"] + " · " + row["结论"]
    if all(r["结论"] in ("跟进后差距不足", "复测差距不足") for r in rows):
        return "对手也能实现同样的结果。双方的履约差距达不到预定要求。"
    return "各项判断见下表。先核对未通过的证据，再决定重点。"


def comparisons(data):
    rows, stories, detail = [], [], []
    for row in data["候选"]:
        tests = {t["项目"]: t for t in row["核验"]}
        selected = row["名称"] == data["入选方向"]
        parity = number(row.get("补齐增选百分点"), True)
        gain = number(tests["相对增选"].get("估计"), True)
        if tests["相对增选"]["状态"] == "口径待核":
            parity = gain = "待核"
        label = row["名称"] + ("（仅观察）" if row["设计"] == "观察" else "")
        rows.append(cells([label, parity, gain, number(tests["复测领先"].get("估计"), True),
                           row["结论"]], selected=selected))
        stories.append(story(row, tests, selected))
        detail.append(audit(row))
    counts = data["预留比较数"]
    return dict(reason=escape(explanation(data)), question="做得更好，能提高多少成交率？",
                columns=cells(["候选方向", "补齐服务", "进一步领先", "期末履约差", "判断"], "th"),
                rows="".join(rows), story_title="差距从哪里来？", stories="".join(stories),
                caption="单位为百分点。前两列分别显示从没有到同等、从同等到领先的成交率变化。期末领先指双方履约率之差。",
                audit_title="展开计数、门槛与判断依据",
                audit=f"<small>随机设计预留 {counts} 项比较，保守 95% 同时区间只计抽样误差。观察组只展示差异。按未舍入值判断。</small>"+"".join(detail))


def leads(data):
    target = data["优先验证"]
    reason = "优先验证 · "+target if target else "先找一笔有明确取舍的订单，核实顾客实际改变了什么。"
    if data["底线"] != "通过":
        reason = "先核对入围条件，未过线之前保留以下线索。"
    notes = data["线索"]
    rows = "".join(cells([n["入口"], n["事实"]]) for n in notes)
    if not rows:
        rows = cells(["尚缺记录", "取一笔转单或丢单，核对顾客最后确认的事和实际付款。"])
    stories = []
    for lead in data["发现"]:
        actions = " ＋ ".join(lead["做法"]) or "还要查是谁、在哪一步做到了这一点"
        stories.append(f'<div><h3>{escape(lead["结果"])}</h3><p>{escape(actions)}</p></div>')
    if not stories:
        stories.append("<div><p>从顾客最后省掉的一步往回查，记录能重复的具体做法。</p></div>")
    return dict(reason=escape(reason),
                question="哪些事实值得追查？", columns=cells(["入口", "订单与交付记录"], "th"),
                rows=rows, story_title="哪些做法可能有用？", stories="".join(stories),
                caption="同一结果下的做法仅是线索。请对照只少一个环节的订单，排除降价、人手或交期变化。",
                audit_title="查看判断边界", audit="<p>线索只能帮助设计验证。不能凭一笔改选、一次落选或两个环节同时出现就确认优势。</p>")


def render(data):
    template = Path(__file__).resolve().parents[1] / "assets" / "card.html"
    discovery = "发现" in data
    return Template(template.read_text(encoding="utf-8")).substitute(
        project=escape(data["项目"]), scope=escape(data["场景"]), guard=escape(data["先守住"]),
        kind="模拟案例" if data["性质"] == "模拟" else "实测记录", headline=escape(data["结论"]),
        next_step=escape(data["下一步"]), source=escape(data["依据"]), mode="leads" if discovery else "compare",
        **(leads(data) if discovery else comparisons(data)))
