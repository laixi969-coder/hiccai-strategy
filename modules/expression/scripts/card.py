"""离线行动卡，原版与新版共用同一展示区域和凭证。"""

import math
from html import escape
from pathlib import Path
from string import Template


class CardTemplate(Template):
    idpattern = r"\w+"


def pct(x):
    return f"{x:.2f}".rstrip("0").rstrip(".")


def render(d, r):
    values = {key: escape(value) for key, value in d.items() if isinstance(value, str)}
    values.update({key: escape(r[key]) for key in ("判断", "理由")})
    values["标记"] = "模拟演示" if d["性质"] == "模拟" else "实测材料"
    values["风险"] = "ready" if r["满足试用条件"] else "hold"
    values["状态"] = "停用示例" if r["承诺停用"] else "内部样稿"
    rows = []
    audit = []
    for name, (status, evidence) in d["核对"].items():
        audit.append(f"<p><b>{name} · {status}</b>　{escape(evidence)}</p>")
    if d.get("试验"):
        t = d["试验"]
        metric = t["行为"]
        a, n = t["原版"]
        b, m = t["新版"]
        u = t["理解"]
        findings = f"{metric}率从 {pct(a / n * 100)}% 到 {pct(b / m * 100)}%。"
        for k, v in r["指标"].items():
            unit = " 点" if k == "增选" else "%"
            name = metric + "率变化" if k == "增选" else k
            interval = "未估计"
            if "下界" in v:
                lo = math.floor(v["下界"] * 100) / 100
                hi = math.ceil(v["上界"] * 100) / 100
                interval = f"{pct(lo)} 至 {pct(hi)}"
            mark = "≤" if k == "关键误读" else "≥"
            if k == "增选" and v["预设"] == 0:
                mark = ">"
            rows.append(
                f"<tr><td>{name}</td><td>{pct(v['估计'])}{unit}</td><td>{interval}</td><td>{mark} {pct(v['预设'])}{unit}</td><td>{v['结论']}</td></tr>"
            )
        note = (
            "点指百分点。区间按 95% 同时覆盖向外取整。"
            if r["可作随机比较"]
            else "点指百分点。仅描述差异，不能归因给主句。"
        )
        values["指标"] = (
            "<table><thead><tr><th>检验</th><th>观察值</th><th>估计范围</th><th>事前要求</th><th>判断</th></tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table><small>"
            + findings
            + note
            + "</small>"
        )
        audit.append(f"<p><b>{t['设计']} · 核验{t['核验']}</b>　{escape(t['说明'])}</p>")
        audit.append(
            f"<p>原版{metric} {a:,}/{n:,}，新版 {b:,}/{m:,}。新版独立复述 {u['总数']:,} 人，其中正确 {u['正确']:,} 人，关键误读 {u['关键误读']:,} 人。</p>"
        )
    else:
        values["指标"] = "<p>还没有新旧表达的行为对照，先做一次无提示复述和现场演示。</p>"
    values["依据明细"] = "".join(audit)
    return CardTemplate(
        (Path(__file__).resolve().parents[1] / "assets/card.html").read_text(encoding="utf-8")
    ).substitute(values)
