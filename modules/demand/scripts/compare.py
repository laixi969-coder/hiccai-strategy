#!/usr/bin/env python3
"""Descriptive comparison of four cells on the absolute probability scale."""

import argparse
import re
from decimal import Decimal
from fractions import Fraction


def rate(text):
    if not re.fullmatch(r"[0-9]+/[0-9]+", text):
        raise argparse.ArgumentTypeError("按 成功数/总数 输入整数，如 8/100")
    successes, total = map(int, text.split("/"))
    if total == 0 or successes > total:
        raise argparse.ArgumentTypeError("总数必须大于零，成功数不能超过总数")
    return Fraction(successes, total)


def percent(text):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text) or Decimal(text) > 100:
        raise argparse.ArgumentTypeError("业务线应是 0 到 100 之间的百分数，如 20 或 12.5")
    return Decimal(text)


def points(change):
    return f"{float(change * 100):+.2f} 个百分点"


def main():
    parser = argparse.ArgumentParser(
        description="输入同一正向结果的四组计数。顺序为基线、只改 A、只改 B、同时改。"
    )
    labels = ["基线", "只改 A", "只改 B", "同时改"]
    parser.add_argument("cells", metavar="成功数/总数", type=rate, nargs=4)
    parser.add_argument("--floor-pct", type=percent, help="可选的最低业务通过率，20 表示 20%%")
    args = parser.parse_args()

    for label, value in zip(labels, args.cells):
        status = ""
        if args.floor_pct is not None:
            status = " 达线" if value * 100 >= args.floor_pct else " 未达线"
        print(f"{label} {float(value * 100):.2f}%{status}")
    if args.floor_pct is not None:
        print(f"业务线 {args.floor_pct}%（按精确值比较，显示值保留两位小数）")

    base, a, b, both = args.cells
    print("未改 B 时加 A", points(a - base))
    print("已改 B 时加 A", points(both - b))
    print("未改 A 时加 B", points(b - base))
    print("已改 A 时加 B", points(both - a))
    print("交互差", points((both - a) - (b - base)))
    print("仅描述样本。互换 A、B 不改变交互差。不能单凭结果确定方向、显著性或因果。")


if __name__ == "__main__":
    main()
