#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用 5 份真实判决书回测「thirty360」计息口径（30/360：1年=360天、1月=30天）。

    python engine/backtest.py

数据源：research/judgments.json（只读，不改任何一个数字）。

对每份判决抽取「可对拍数据点」：本金、起止日、法院认定的年利率、法院判决的利息金额。
可对拍的用 thirty360 口径复算并逐项与判决金额比对；判决书没写清、无法复算的，
如实标「不可对拍」并说明缺什么，不硬凑。

复算式（与 calc.compute(..., day_count="thirty360") 的合同线逐期利息一致）：
    我方 = 本金 × 年利率 × thirty360天数 ÷ 360
    天数 = 年×360 + 月×30 + 日（从起始日先数满年、再数满月、余数为日）
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding='utf-8', errors='replace')
    except Exception: pass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import calc  # noqa: E402

CENT = Decimal("0.01")
HUNDRED = Decimal(100)

# 判项原文里的分段句式，例：
#   「2020年9月23日起至2021年12月19日止按……即年利率15.4%标准计算为38157.78元（计息时间为1年2个月零26天）」
SEG_RE = re.compile(
    r"(?P<sy>\d{4})年(?P<sm>\d{1,2})月(?P<sd>\d{1,2})日(?:起)?至"
    r"(?P<ey>\d{4})年(?P<em>\d{1,2})月(?P<ed>\d{1,2})日(?:止)?"
    r".*?年利率\s*(?P<rate>\d+(?:\.\d+)?)\s*%"
    r".*?计算为\s*(?P<amount>[\d,]+(?:\.\d+)?)\s*元"
    r"(?:\s*[（(]计息时间为(?P<dur>[^）)]+)[）)])?",
    re.S,
)

# 没有可对拍数据点的判决：说明缺什么（判词依据都在 judgments.json 的对应字段里）。
NOT_COMPARABLE = {
    "J01": "缺：判决利息金额、计息截止日、逐期冲抵附表（判决只写“以尚欠借款本金179,115.52元为基数，"
           "自2020-12-28起按一年期LPR四倍计算至本金清偿完毕之日止”，未给金额和终止日）",
    "J03": "缺：判决利息金额、计息截止日、判决未写 LPR 数值（判决只写“以88,745元为基数，"
           "从2020-11-26起至借款清偿之日止，按一年期LPR四倍计付”）",
    "J04": "缺：可独立复算的逐期还款/冲抵明细（只有结论数“截至2022-12-05利息52,505.39元”，"
           "已付利息121,000元的逐期抵扣过程不在 judgments.json 里）",
    "J05": "缺：判决利息金额、计息截止日、判决未写 LPR 数值（判决只写“以2,256,000元为基数，"
           "自2021-05-01起至实际清偿之日止，按一年期LPR四倍计算”）",
}


def D(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def q(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def norm_case_no(s: str) -> str:
    """（2022）… → (2022)…（与文章示例的括号写法一致）。"""
    return str(s).replace("（", "(").replace("）", ")")


def parse_cn_duration(text: str) -> tuple[int, int, int]:
    """把法院写的「1年2个月零26天」拆成 (年, 月, 日)。"""
    s = re.sub(r"\s+", "", text or "")
    y = re.search(r"(\d+)年", s)
    m = re.search(r"(\d+)个月", s)
    d = re.search(r"(\d+)天", s)
    return (int(y.group(1)) if y else 0,
            int(m.group(1)) if m else 0,
            int(d.group(1)) if d else 0)


def extract_points(judgment: dict) -> list[dict]:
    """从判项原文（judgment_holding_quote）抽取全部带金额的计息分段。"""
    text = judgment.get("judgment_holding_quote") or ""
    points: list[dict] = []
    principal = judgment.get("loan_principal_found")
    for i, m in enumerate(SEG_RE.finditer(text), 1):
        start = f"{int(m.group('sy')):04d}-{int(m.group('sm')):02d}-{int(m.group('sd')):02d}"
        end = f"{int(m.group('ey')):04d}-{int(m.group('em')):02d}-{int(m.group('ed')):02d}"
        points.append({
            "segment": i,
            "start": start,
            "end": end,
            "rate_pct": D(m.group("rate")),
            "court_amount": q(D(m.group("amount").replace(",", ""))),
            "court_duration_text": (m.group("dur") or "").strip(),
            "principal": D(principal) if principal is not None else None,
        })
    return points


def thirty360_days_and_split(start_s: str, end_s: str) -> tuple[int, tuple[int, int, int]]:
    s = calc.parse_date(start_s)
    e = calc.parse_date(end_s)
    return calc.count_days(s, e, "thirty360"), calc.thirty360_split(s, e)


def fmt_duration(split: tuple[int, int, int]) -> str:
    y, m, d = split
    if y and m:
        return f"{y}年{m}个月{d}天"
    if y:
        return f"{y}年{d}天"
    if m:
        return f"{m}个月{d}天"
    return f"{d}天"


def recompute(point: dict, basis: str) -> Decimal:
    """按指定口径复算：本金 × 年利率 × 天数 ÷ 年基。"""
    days = calc.count_days(calc.parse_date(point["start"]), calc.parse_date(point["end"]), basis)
    return q(point["principal"] * point["rate_pct"] / HUNDRED * D(days) / calc.year_days(basis))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="真实判决书 thirty360 口径回测")
    ap.add_argument("--judgments", default=str(ROOT / "research" / "judgments.json"))
    args = ap.parse_args(argv)

    with open(args.judgments, "r", encoding="utf-8") as fh:
        judgments = json.load(fh)

    all_points: list[tuple[dict, dict]] = []
    for j in judgments:
        for p in extract_points(j):
            all_points.append((j, p))

    print("借款利息判决回测 — thirty360 口径（1年=360天，1月=30天）")
    try:
        src_display = Path(args.judgments).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        src_display = args.judgments
    print(f"数据源：{src_display}（{len(judgments)} 份判决）")
    print()
    print("【可对拍数据点】")
    n_match = 0
    deviations: list[Decimal] = []
    mismatches: list[tuple[dict, dict, Decimal]] = []
    for j, p in all_points:
        days, split = thirty360_days_and_split(p["start"], p["end"])
        ours = recompute(p, "thirty360")
        dev = ours - p["court_amount"]
        pct = dev / p["court_amount"] * HUNDRED if p["court_amount"] else Decimal(0)
        if dev == 0:
            n_match += 1
            verdict = "一致"
        else:
            verdict = f"偏差 {dev:+.2f} 元（{pct:+.4f}%） 不一致"
            mismatches.append((j, p, dev))
        deviations.append(abs(dev))
        dur = p["court_duration_text"]
        if dur and parse_cn_duration(dur) == split:
            dur_note = f"{dur}"
        elif dur:
            dur_note = f"{dur}（与 thirty360 拆分 {fmt_duration(split)} 不符）"
        else:
            dur_note = fmt_duration(split)
        print(
            f"{norm_case_no(j['case_no'])}  段{p['segment']} {p['start']}~{p['end']}  "
            f"本金 {p['principal']:,.2f}  年利率 {p['rate_pct']}%  天数 {days}（{dur_note}）  "
            f"法院 {p['court_amount']:,.2f}  我方 {ours:,.2f}  {verdict}"
        )

    print()
    print("【不可对拍】")
    for j in judgments:
        if any(j is x[0] for x in all_points):
            continue
        reason = NOT_COMPARABLE.get(j.get("id"), "缺：判决利息金额、计息起止日、利率")
        print(f"{norm_case_no(j['case_no'])}  {j.get('id', '')}  不可对拍 — {reason}")

    print()
    n = len(all_points)
    median = statistics.median(deviations) if deviations else Decimal(0)
    print(f"汇总：{len(judgments)} 份判决 / {n} 个可对拍数据点 / {n_match} 个完全一致 / "
          f"偏差中位数 {q(D(median)):,.2f} 元")
    print("口径：偏差 = 我方 - 法院；偏差% = 偏差 / 法院 * 100。复算式：本金 × 年利率 × "
          "thirty360天数 ÷ 360（Decimal，ROUND_HALF_UP 到 0.01）。")

    # 同一批数据换 ACT/365 会怎样：只作对照，不参与上面的判定。
    if all_points:
        print()
        print("【口径对照：同一批数据用 ACT/365 复算（不参与判定）】")
        for j, p in all_points:
            s = calc.parse_date(p["start"])
            e = calc.parse_date(p["end"])
            days = calc.count_days(s, e, "act365")
            ours = recompute(p, "act365")
            dev = ours - p["court_amount"]
            pct = dev / p["court_amount"] * HUNDRED
            print(f"{norm_case_no(j['case_no'])}  段{p['segment']}  ACT/365 天数 {days}  "
                  f"我方 {ours:,.2f}  法院 {p['court_amount']:,.2f}  "
                  f"偏差 {dev:+.2f} 元（{pct:+.4f}%）")

    print()
    print("【未完全一致的项及可能原因】")
    if not mismatches:
        print("无：全部可对拍数据点逐项精确相等（|我方 − 法院| = 0.00 元）。")
    else:
        for j, p, dev in mismatches:
            print(f"{norm_case_no(j['case_no'])}  段{p['segment']} {p['start']}~{p['end']}  "
                  f"偏差 {dev:+.2f} 元（未完全一致）")
        print("可能原因（不调参，如实记录）：法院可能按 365 天；可能分段日期与我理解不同；"
              "可能判决书表述简化（天数/金额为约数）；也可能判决书自身算错。")

    return 0 if not mismatches else 1


if __name__ == "__main__":
    sys.exit(main())
