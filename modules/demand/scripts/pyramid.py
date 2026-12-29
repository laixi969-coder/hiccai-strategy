#!/usr/bin/env python3
"""Keep evidence about prerequisites separate from the sample measuring reach."""
import argparse
import json
from fractions import Fraction
from html import escape
from itertools import combinations
from pathlib import Path
from string import Template

if __package__:
    from . import order
    from . import priority as core
else:
    import order
    import priority as core


def names(values, allow_empty=False):
    if not isinstance(values, list) or (not values and not allow_empty):
        raise ValueError("需求名称应为列表，只有组合明细中的要求可为空")
    if any(not isinstance(v, str) or not v.strip() or v.strip() != v for v in values):
        raise ValueError("需求名称应为非空文本，去掉首尾空格")
    if len(set(values)) != len(values):
        raise ValueError("同一需求不能重复列出")
    return values


def read_counts(data, items, n):
    if ("组合明细" in data) == ("单项人数" in data):
        raise ValueError("组合明细和单项人数须且只能提供一项")
    if "单项人数" in data:
        counts = data["单项人数"]
        core.fields(counts, items)
        for item in items:
            if core.number(counts[item], item, integer=True) > n:
                raise ValueError("单项人数不能超过样本量")
        return counts, None

    rows = data["组合明细"]
    if not isinstance(rows, list):
        raise ValueError("组合明细应为列表")
    groups = {}
    for row in rows:
        core.fields(row, ["要求", "人数"])
        key = frozenset(names(row["要求"], allow_empty=True))
        if not key.issubset(items) or key in groups:
            raise ValueError("只使用已列需求，相同组合请先合并")
        groups[key] = core.number(row["人数"], "人数", integer=True, positive=True)
    if sum(groups.values()) != n:
        raise ValueError("每个对象只计一组，含无要求者，合计须等于样本量")
    counts = {k: sum(x for group, x in groups.items() if k in group) for k in items}
    return counts, groups


def overlap(keys, counts, groups, n):
    """Return inclusive intersection and union bounds, never assume independence."""
    if groups is not None:
        both = sum(x for group, x in groups.items() if group.issuperset(keys))
        either = sum(x for group, x in groups.items() if not group.isdisjoint(keys))
        return [both, both], [either, either]
    values = [counts[k] for k in keys]
    total = sum(values)
    return [max(0, total-(len(keys)-1)*n), min(values)], [max(values), min(n, total)]


def percent(x, base):
    return core.pct(Fraction(x, base)) if base else None


def coverage(data, items, tiers):
    n = core.number(data["样本量"], "样本量", integer=True, positive=True)
    counts, groups = read_counts(data, items, n)
    gaps = data.get("缺口", {})
    core.fields(gaps, [], items)
    single = {}
    for item in items:
        count = counts[item]
        single[item] = {"人数": count, "覆盖率%": percent(count, n)}
        if item in gaps:
            row = gaps[item]
            core.fields(row, ["未满足"], ["已行动"])
            unmet = core.number(row["未满足"], "未满足", integer=True)
            if unmet > count:
                raise ValueError("未满足人数不能超过该项要求人数")
            single[item].update({"未满足": unmet, "缺口率%": percent(unmet, count)})
            if "已行动" in row:
                acted = core.number(row["已行动"], "已行动", integer=True)
                if acted > unmet:
                    raise ValueError("已行动人数不能超过未满足人数")
                single[item].update({"已行动": acted, "缺口中行动率%": percent(acted, unmet)})

    all_items, any_item = overlap(items, counts, groups, n)
    pairs = []
    for keys in combinations(items, 2):
        both, either = overlap(keys, counts, groups, n)
        pair = {"需求": list(keys), "同时人数": both, "任一人数": either}
        if groups is not None:
            joint = Fraction(both[0], n)
            independent = Fraction(counts[keys[0]] * counts[keys[1]], n*n)
            pair.update({"同时率%": core.pct(joint), "独立参照%": core.pct(independent),
                         "超出独立参照百分点": core.pct(joint-independent)})
        pairs.append(pair)

    if "层级" in data and (not isinstance(tiers, list) or len(tiers) < 2):
        raise ValueError("层级至少两层，方向未知时请省略层级")
    levels, path = [], []
    for tier in tiers:
        core.fields(tier, ["本层", "依据"])
        keys = names(tier["本层"])
        if not set(keys).issubset(counts) or not set(keys).isdisjoint(path):
            raise ValueError("每项需求在一条路径上只能出现一次，且必须已列出")
        path.extend(keys)
        own, _ = overlap(keys, counts, groups, n)
        joint, _ = overlap(path, counts, groups, n)
        levels.append({"本层": keys, "依据": core.label(tier, "依据"), "本层同时人数": own,
                       "本层覆盖率%": [percent(x, n) for x in own],
                       "累计人数": joint, "累计覆盖率%": [percent(x, n) for x in joint]})
    return {"样本量": n, "计算依据": "同一对象的组合明细" if groups is not None else "单项计数，仅知可能范围",
            "说明": "上下界相同表示数量已确定。累计覆盖递减不能证明先后或销量。",
            "全部候选": {"同时人数": all_items, "任一人数": any_item},
            "单项": single, "两项": pairs, "自下而上": levels, "未分层": [k for k in items if k not in path]}


def analyze(data):
    core.fields(data, ["口径", "需求"], ["标题", "样本量", "组合明细", "单项人数", "层级", "层级检验",
                                       "缺口", "建议", "计数单位"])
    items = names(data["需求"])
    out = {"标题": core.label(data, "标题") if "标题" in data else "需求金字塔",
           "口径": core.label(data, "口径"),
           "计数单位": core.label(data, "计数单位") if "计数单位" in data else "人"}
    tiers = data.get("层级", [])
    if "层级检验" in data:
        if "层级" in data:
            raise ValueError("层级检验与手填层级不可同时使用")
        study = out["层级检验"] = order.assess(data["层级检验"], items)
        tiers = [{"本层": [item], "依据": "由本次入围与选择对照支持"} for item in study["自下而上"]]
    if "样本量" in data:
        out.update(coverage(data, items, tiers))
    elif "层级检验" in data and not {"组合明细", "单项人数", "缺口"}.intersection(data):
        out.update({"计算依据": "四组对照，市场覆盖未测", "自下而上": tiers,
                    "未分层": [k for k in items if k not in study["自下而上"]]})
    else:
        raise ValueError("测覆盖须提供样本量和计数，只有层级检验时省略全部覆盖字段")
    out["层序依据"] = "入围与选择对照" if "层级检验" in data else ("人工给定，未作自动检验" if tiers else "未定")
    if "建议" in data:
        keys = ["守住", "验证", "暂缓"]
        if not isinstance(data["建议"], dict):
            raise ValueError("建议须为包含守住、验证、暂缓三个文本字段的对象")
        core.fields(data["建议"], keys)
        out["建议"] = {k: core.label(data["建议"], k) for k in keys}
    return out


def span(bounds):
    lo, hi = bounds
    return str(lo) if lo == hi else f"{lo}–{hi}"


def bar(name, limits, n, unit, order=None):
    lo, hi = [percent(x, n) for x in limits]
    number = f"<small>{order:02}</small>" if order else ""
    rates = span([f"{x:g}" for x in (lo, hi)])
    return (f'<div class="level"><b>{number}{escape(name)}</b>'
            f'<div class="bar"><i style="width:{hi}%"></i><em style="width:{lo}%"></em></div>'
            f'<strong>{span(limits)} {unit}<small>{rates}%</small></strong></div>')


def row(*cells):
    return "<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in cells) + "</tr>"


def metric(value):
    if not value:
        return "未测"
    text = f'{value["估计"]:.2f}'
    if "范围" in value:
        lo, hi = value["范围"]
        text += f" [{lo:.2f}, {hi:.2f}]"
    return text


def evidence(study, unplaced):
    if not study:
        return ""
    title = " → ".join(study["自下而上"]) or "暂不排成一条路径"
    html = [f'<div class="test"><h3>层级检验 · {escape(title)}</h3><p>{study["合图说明"]}</p>']
    if "阈值" in study:
        low, high, small, useful = [study["阈值"][k] for k in order.LIMITS]
        html.append(f'<p class="hint">入围低线 ≤ {low}%　高线 ≥ {high}%　可忽略 ±{small} 个百分点　'
                    f'有用增益 ≥ {useful} 个百分点</p>')
    else:
        html.append('<p class="hint">未预设阈值，保留差异，不自动定向。</p>')
    if unplaced:
        html.append(f'<p>未纳入统一层序　{escape("、".join(unplaced))}</p>')
    for pair in study["对照"]:
        label = " → ".join(pair["方向"]) or "不定向"
        html.append(f'<h3>A　{escape(pair["A"])}　 /　 B　{escape(pair["B"])}</h3>'
                    f'<p>{pair["设计"]} · {pair["入围形态"]} · {escape(label)}　{pair["判断"]}</p>')
        findings = pair["组合判断"]
        html.extend(f'<p>{escape(line)}</p>' for line in findings["解读"])
        if "经营试算" in findings:
            card = findings["经营试算"]
            html.append(f'<p class="hint">{escape(card["口径"])}</p>'
                        '<table><thead><tr><th>方案</th><th>净贡献（元）</th></tr></thead><tbody>')
            html.extend(row(name, metric(v)) for name, v in card["四案净贡献元"].items())
            html.append('</tbody></table>')
        html.append('<table><thead><tr><th>版本</th><th>原组样本</th><th>入围率 %</th>'
                    '<th>选中率 %</th></tr></thead><tbody>')
        for name, group in pair["四组"].items():
            html.append(row(name, group["样本量"], metric(group.get("入围率%")), metric(group["选中率%"])))
        html.append('</tbody></table><table><thead><tr><th>选中率变化</th><th>差异（百分点）</th></tr></thead><tbody>')
        for name, effect in pair["差异百分点"].items():
            html.append(row(name, metric(effect)))
        html.append('</tbody></table><details><summary>查看达标口径、分组计数与绕行核查</summary>')
        for key in ("达标口径", "绕行检查", "核查记录"):
            if key in pair:
                html.append(f'<p><b>{key}</b>　{escape(pair[key])}</p>')
        for name, g in pair["四组"].items():
            html.append(f'<p>{name}　入围 {g.get("入围", "未测")}　选中 {g["选中"]}　原组 {g["样本量"]}</p>')
        if "四格入围模式占比界限" in pair:
            lo, hi = pair["四格入围模式占比界限"]["含抽样误差%"]
            html.append(f'<p>若每个对象在各版本下的入围反应稳定，与四组高低完全一致的对象'
                        f'占比只能界在 {lo:.2f}% 至 {hi:.2f}%。无法确定具体是谁或其心理顺序。</p>')
        html.append("</details>")
    html.append(f'<p class="hint">选中口径　{escape(study["选中定义"])}</p>')
    if "入围定义" in study:
        html.append(f'<p class="hint">入围口径　{escape(study["入围定义"])}</p>')
    if study["同时覆盖的比例数"]:
        html.append('<p class="hint">方括号为随机组的保守 95% 同时范围。按未舍入数判断，选择率以原始分组为分母。</p>')
    return "".join(html) + "</div>"


def render(out):

    levels = out["自下而上"]
    n = out.get("样本量")
    unit = escape(out["计数单位"])

    def chart(key):
        if not n:
            return ""
        return "".join(bar(" + ".join(t["本层"]), t[key], n, unit, i)
                       for i, t in reversed(list(enumerate(levels, 1))))

    notes = "".join(f'<p><b>{escape(" + ".join(t["本层"]))}</b> {escape(t["依据"])}</p>' for t in levels)
    if levels and out["未分层"] and "层级检验" not in out:
        notes += "<p>另列未分层需求　" + escape("、".join(out["未分层"])) + "</p>"
    if notes and not out.get("层级检验"):
        notes = "<details><summary>查看分层依据与待验证的问题</summary>" + notes + "</details>"
    elif out.get("层级检验"):
        notes = ""
    singles = flat = ""
    for name, s in out.get("单项", {}).items():
        if not levels:
            flat += bar(name, [s["人数"]]*2, n, unit)
        rate = s.get("缺口中行动率%")
        singles += row(name, s["人数"], f'{s["覆盖率%"]:.1f}%', s.get("未满足", "—"),
                       s.get("已行动", "—"), "—" if rate is None else f"{rate:.1f}%")
    pairs = "".join(row(" + ".join(p["需求"]), span(p["同时人数"]), span(p["任一人数"]),
                        f'{p["超出独立参照百分点"]:+.2f}' if "独立参照%" in p else "—")
                    for p in out.get("两项", []))
    if len(out.get("单项", {})) > 2:
        group = out["全部候选"]
        pairs += row("全部候选", span(group["同时人数"]), span(group["任一人数"]), "—")
    advice = "".join(f'<div><h3>{k}</h3>{escape(v)}</div>' for k, v in out.get("建议", {}).items())
    trials = out.get("层级检验", {}).get("对照", [])
    actions = []
    for trial in trials:
        info = trial["组合判断"]
        block = info.get("暂停条件")
        if block:
            move = "暂缓按此组合投入。" + block["说明"] + block["验证"]
        elif "经营试算" in info:
            move = "在给定成本下组合领先。复核成本、可触达规模和对手反应后再决定是否小试。"
        else:
            continue
        actions.append(f'<p><b>{escape(info["A"])} + {escape(info["B"])}</b>　{escape(move)}</p>')
    if actions:
        if advice:
            advice = '<details><summary>原建议仅供复核，暂停条件优先</summary>' + advice + '</details>'
        advice = "".join(actions) + advice
    elif advice:
        advice = f'<div class="actions">{advice}</div>'
    else:
        advice = ('<p>产品取舍待定。现有材料未给出行动建议。</p>'
                  '<p class="hint">先选一个改动与现状对照，约定用什么结果决定保留、调整或暂缓。</p>')
    template = Path(__file__).resolve().parents[1] / "assets" / "pyramid.html"
    basis = out["计算依据"] + (f" · {n} {unit}" if n else "")
    structure = ""
    if not n and levels:
        boxes = [f'<b>{escape(t["本层"][0])}</b>' for t in reversed(levels)]
        structure = ('<div class="structure">' + '↑'.join(boxes) +
                     '<p class="hint">从下向上读。覆盖未测，框宽不代表市场规模。</p></div>')
    elif not n:
        structure = ('<p>并列需求 · 层序未定</p><p>' + escape("、".join(out["未分层"])) +
                     '</p><p class="hint">覆盖未测，暂不估计各项需求的市场广度。</p>')
    return Template(template.read_text(encoding="utf-8")).substitute(
        title=escape(out["标题"]), scope=escape(out["口径"]), basis=basis, n=n or "", unit=unit,
        structure=structure, evidence=evidence(out.get("层级检验"), out["未分层"]),
        origin=out["层序依据"], reach_hidden="" if n else "hidden",
        mode="tiered" if levels else "flat", joint=chart("累计人数"), own=chart("本层同时人数"), flat=flat,
        notes=notes, singles=singles, pairs=pairs, advice=advice, pair_hidden="" if pairs else "hidden")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="核算需求组合与每层覆盖，参见 assets/pyramid.json")
    parser.add_argument("file", type=Path)
    parser.add_argument("--html", action="store_true", help="输出可离线查看的需求图表")
    args = parser.parse_args()
    try:
        data = json.loads(args.file.read_text(encoding="utf-8-sig"), object_pairs_hook=core.object_once)
        result = analyze(data)
        print(render(result) if args.html else json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))
