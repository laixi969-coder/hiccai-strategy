"""Value a single decision window using the original four choice denominators."""

from fractions import Fraction
from math import ceil

if __package__:
    from . import growth
    from . import priority as core
else:
    import growth
    import priority as core


def money(values):
    point, low, high = values
    return {"估计": growth.show(point), "范围": [growth.show(low), growth.show(high)]}


def price(card, cells, choices):
    core.fields(card, ["口径", "机会数", "四案可行", "方案"])
    scope = core.label(card, "口径")
    volume = core.number(card["机会数"], "机会数", integer=True, positive=True)
    feasible = card["四案可行"]
    if feasible not in ("通过", "待核", "不通过"):
        raise ValueError("四案可行须填通过、待核或不通过")
    core.fields(card["方案"], cells)
    net = {}
    for cell, rates in zip(cells, choices):
        item = card["方案"][cell]
        core.fields(item, ["单次贡献", "每机会成本", "固定投入"])
        margin, cost, fixed = (
            Fraction(growth.num(item[k], k, k == "单次贡献"))
            for k in ("单次贡献", "每机会成本", "固定投入")
        )
        # Fixed inputs. A negative contribution reverses the rate endpoints.
        point, x, y = (volume * (Fraction(p) * margin - cost) - fixed for p in rates)
        net[cell] = (point, min(x, y), max(x, y))

    def interaction(indices):
        # The first cell is the factorial reference, not necessarily today's product.
        return growth.interaction(
            {name: net[cell][i] for name, cell, i in zip(growth.PLANS, cells, indices)}
        )

    extra = (interaction((0, 0, 0, 0)), interaction((1, 2, 2, 1)), interaction((2, 1, 1, 2)))
    others, both = cells[:-1], net[cells[-1]]
    best = [max(net[k][i] for k in others) for i in range(3)]
    gap = (both[0] - best[0], both[1] - best[2], both[2] - best[1])
    # Defer is worth zero in this window. Quotes must strictly clear both tests.
    fixed_ab = Fraction(str(card["方案"][cells[-1]]["固定投入"]))
    cap = ceil(100 * (fixed_ab + both[1] - max(0, best[2]))) - 1
    if feasible == "不通过":
        decision = "四案可行性未通过"
    elif feasible == "待核":
        decision = "先核实四案可行性"
    elif both[2] <= 0:
        decision = "组合未胜过暂缓"
    elif gap[2] <= 0:
        decision = "组合落后" if gap[2] < 0 else "组合无法严格领先"
    elif both[1] <= 0:
        decision = "组合净贡献未证实为正"
    elif gap[1] > 0:
        decision = "组合领先"
    else:
        decision = "领先未定"
    synergy = "支持" if extra[1] > 0 else "负交互" if extra[2] < 0 else "未定"
    return {
        "口径": scope,
        "机会数": volume,
        "四案可行": feasible,
        "四案净贡献元": {k: money(v) for k, v in net.items()},
        "净贡献交互元": money(extra),
        "净贡献互补": synergy if feasible == "通过" else "仅试算",
        "点估计最佳替代": [k for k in others if net[k][0] == best[0]],
        "组合相对最佳替代元": money(gap),
        "组合固定投入上限元": cap / 100 if cap >= 0 and feasible == "通过" else None,
        "判断": decision,
    }
