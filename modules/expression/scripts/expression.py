"""将一项定位假设和可选的主句对照整理成一页行动卡。"""

import argparse
import json
import math
from pathlib import Path

TEXT = "项目 性质 场景 原方案 门槛 概念 预期复述 取舍 产品 渠道 展示 原说法 新说法 凭证 限制 按钮 误读 下一步 依据"
CHECKS = ("场景", "门槛", "兑现", "展示")
REPAIR = {
    "场景": "先核对顾客和场景",
    "门槛": "先补齐入围条件",
    "兑现": "先核实产品承诺",
    "展示": "先让顾客在决定前看见证据",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(d, names, optional=()):
    require(isinstance(d, dict), "需要对象")
    missing = set(names) - d.keys()
    extra = d.keys() - set(names) - set(optional)
    require(not missing, "缺少字段 " + str(sorted(missing)))
    require(not extra, "未知字段 " + str(sorted(extra)))


def words(value):
    require(isinstance(value, str) and value.strip() and value.strip() == value, "内容不能为空或含首尾空格")


def validate(d):
    fields(d, TEXT.split() + ["核对"], ["试验"])
    for key in TEXT.split():
        words(d[key])
    require(d["性质"] in ("实测", "模拟"), "性质限实测或模拟")
    require(d["原说法"] != d["新说法"], "两版主句相同")
    fields(d["核对"], CHECKS)
    for k, pair in d["核对"].items():
        require(
            isinstance(pair, list) and len(pair) == 2 and pair[0] in ("通过", "待核", "不符"),
            "核对项需提供状态和依据 " + k,
        )
        words(pair[1])
    if "试验" not in d:
        return
    t = d["试验"]
    fields(t, ["设计", "核验", "行为", "说明", "原版", "新版", "理解", "预设"])
    words(t["说明"])
    require(
        t["设计"] in ("随机只换主句", "观察", "同时改动") and t["核验"] in ("通过", "待核", "不符"),
        "试验设计或核验状态错误",
    )
    require(t["行为"] in ("签约", "付款", "续订", "前置动作"), "请选择实际行为")
    for key in ("原版", "新版"):
        x = t[key]
        require(
            isinstance(x, list)
            and len(x) == 2
            and all(type(n) is int for n in x)
            and 0 <= x[0] <= x[1]
            and x[1] > 0,
            key + " 应填 [行为数,全部分配数]",
        )
    u = t["理解"]
    fields(u, ["正确", "关键误读", "总数"])
    require(
        all(type(n) is int and n >= 0 for n in u.values())
        and u["正确"] + u["关键误读"] <= u["总数"]
        and u["总数"] > 0,
        "理解计数应互斥，未答也计入总数",
    )
    fields(t["预设"], ["最低增选", "最低复述", "最高误读"])
    for k, n in t["预设"].items():
        require(type(n) in (int, float) and math.isfinite(n) and 0 <= n <= 100, k + " 需填 0 至 100 的数值")

    require(t["预设"]["最低复述"] > 0 and t["预设"]["最高误读"] < 100, "不能关闭理解和误读核验")


def metrics(t, comparable):
    """三个目标共用 5% 错误预算，选择差使用独立两组加权和的有界偏差界。"""
    a, n = t["原版"]
    b, m = t["新版"]
    u = t["理解"]
    thresholds = t["预设"]

    def measure(point, weight, key, reverse=False):
        target = thresholds[key]
        result = {"估计": point, "预设": target, "结论": "仅描述"}
        if not comparable:
            return result
        radius = 100 * math.sqrt(math.log(2 * 3 / 0.05) * weight / 2)
        lo = max(-100 if key == "最低增选" else 0, point - radius)
        hi = min(100, point + radius)
        if reverse:
            good, bad = hi <= target, lo > target
        else:
            good, bad = lo >= target, hi < target
            if key == "最低增选":
                good = good and lo > 0
                bad = bad or hi <= 0
        result.update({"下界": lo, "上界": hi, "结论": "通过" if good else "不达标" if bad else "待验证"})
        return result

    return {
        "增选": measure((b / m - a / n) * 100, 1 / n + 1 / m, "最低增选"),
        "正确复述": measure(u["正确"] / u["总数"] * 100, 1 / u["总数"], "最低复述"),
        "关键误读": measure(u["关键误读"] / u["总数"] * 100, 1 / u["总数"], "最高误读", True),
    }


def assess(d):
    validate(d)
    t = d.get("试验")
    comparable = bool(t and t["设计"] == "随机只换主句" and t["核验"] == "通过")
    stats = metrics(t, comparable) if t else {}
    checks = d["核对"]
    gaps = [k for k in CHECKS if checks[k][0] != "通过"]
    too_many_errors = bool(t and stats["关键误读"]["估计"] > stats["关键误读"]["预设"])
    supported = False
    if checks["兑现"][0] == "不符":
        title, why = "停用这句承诺", checks["兑现"][1]
    elif too_many_errors:
        title, why = "暂停使用，先排除误读", "本次关键误读比例已超过预设容忍度。" + d["误读"]
        if not comparable:
            why += "先排查风险，当前差异不能归因给主句。"
    elif gaps:
        k = next((x for x in gaps if checks[x][0] == "不符"), gaps[0])
        title, why = REPAIR[k], checks[k][1]
    elif not t:
        title, why = "先试读，再比较选择", "尚无表达对照。履约记录不能代替新旧说法的选择试验。"
    elif not comparable:
        title, why = (
            "保留候选，重新对照",
            "当前差异无法归给这一句话。固定产品、价格、凭证、人群与位置后再测。",
        )
    elif stats["正确复述"]["结论"] == "不达标":
        title, why = (
            "顾客没听明白，先改说法",
            "复述上界仍低于预设要求。回看顾客原话，删掉容易产生歧义的承诺。",
        )
    elif any(stats[k]["结论"] != "通过" for k in ("正确复述", "关键误读")):
        title, why = "先补理解证据", "还不能确认顾客能准确复述且不会过多误解。暂不凭行为数字采用新版。"
    elif t["行为"] == "前置动作":
        title, why = "继续验证真实选择", "点击或预约只能说明前置动作，不足以支持付款、签约或续订增加。"
    elif stats["增选"]["结论"] == "不达标":
        title, why = (
            "听懂了，仍保留原说法",
            "新版带来的" + t["行为"] + "率变化上界仍未达到业务要求。回查原方案和真实改选理由。",
        )
    elif stats["增选"]["结论"] != "通过":
        title, why = "增选证据还不够", "当前范围仍不能确认达到预设增选要求，暂不替换原说法。"
    else:
        title, why = (
            "本场景可试用新说法",
            "正确复述与误读均过线，" + t["行为"] + "率提升下界达到预设要求。结论限于本次人群与渠道。",
        )
        supported = True
    return {
        "项目": d["项目"],
        "性质": d["性质"],
        "概念": d["概念"],
        "判断": title,
        "理由": why,
        "实测支持试用": supported and d["性质"] == "实测",
        "满足试用条件": supported,
        "承诺停用": checks["兑现"][0] == "不符" or too_many_errors,
        "样稿": {k: d[k] for k in ("渠道", "原说法", "新说法", "凭证", "限制", "按钮")},
        "产品": d["产品"],
        "展示": d["展示"],
        "待处理": gaps,
        "指标": stats,
        "可作随机比较": comparable,
        "下一步": d["下一步"],
    }


def unique(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, "重复字段 " + k)
        obj[k] = v
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--html", action="store_true", help="生成离线定位行动卡")
    args = parser.parse_args()
    try:
        d = json.loads(args.file.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
        r = assess(d)
        if args.html:
            from card import render

            print(render(d, r))
        else:
            print(json.dumps(r, ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, TypeError, OSError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
