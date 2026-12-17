#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""calc.py 自测：跑 5 个 case，逐项比对关键数值，打印 PASS/FAIL。

    python engine/selftest.py

expected 里的数值均由独立实现（另一套 Decimal 逐日累加 + 二分 IRR）手算复核，
与 calc.py 的实现路径无关，避免「自己验证自己」。
"""

from __future__ import annotations

import json
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import calc  # noqa: E402

LPR_PATH = HERE.parent / "research" / "lpr.json"
TESTDATA = HERE / "testdata"
SAMPLES = HERE.parent / "samples"
TOL = Decimal("0.02")  # 金额容差（分位舍入差异）

# case 文件 -> 期望值（None 表示不比对）
EXPECTED = {
    "case-a-cut-interest.json": {
        "label": "砍头息超限",
        "lpr_1y": Decimal("3.65"),
        "judicial_cap_rate": Decimal("14.6"),
        # 两种本金口径：合同线按名义本金，司法线按扣减后本金
        "principal_for_irr": Decimal("1000000.00"),
        "principal_judicial": Decimal("900000.00"),
        "net_proceeds": Decimal("900000.00"),
        "pre_deducted_amount": Decimal("100000.00"),
        "effective_annual_rate": Decimal("40.8467"),
        "judicial_cap_amount": Decimal("124803.47"),
        "contract_interest": Decimal("230596.29"),
        "interest_claimed": Decimal("230596.29"),
        "overcharge_interest": Decimal("105792.82"),
        "total_cost": Decimal("330596.29"),
        "excess_amount": Decimal("205792.82"),
        "final_payment": Decimal("1030596.29"),
        "is_over_cap": True,
        "periods": [
            # (start, end, days, principal, interest) —— 合同线（名义本金计息）
            ("2023-05-10", "2023-11-10", 184, "1000000.00", "120986.30"),
            ("2023-11-10", "2024-05-09", 181, "920986.30", "109609.99"),
        ],
        # 司法线逐期（上限基准，本金已扣减砍头息）
        "judicial_periods": [
            ("2023-05-10", "2023-11-10", 184, "900000.00", "108887.67"),
            ("2023-11-10", "2024-05-09", 181, "808887.67", "96268.71"),
        ],
    },
    "case-b-penalty.json": {
        "label": "违约金+利息并主张超限",
        # 合同成立日 2022-03-15，适用 2022-01-20 起报价 3.70%（3.65% 自 2022-08-22 起才生效）
        "lpr_1y": Decimal("3.70"),
        "judicial_cap_rate": Decimal("14.8"),
        "actual_principal": Decimal("500000.00"),
        "pre_deducted_amount": Decimal("0.00"),
        "effective_annual_rate": Decimal("27.05"),
        "judicial_cap_amount": Decimal("74000.00"),
        "interest_claimed": Decimal("135250.00"),
        "overcharge_interest": Decimal("61250.00"),
        "total_cost": Decimal("135250.00"),
        "excess_amount": Decimal("61250.00"),
        "total_penalty": Decimal("45250.00"),
        "final_payment": Decimal("635250.00"),
        "is_over_cap": True,
        "periods": [
            ("2022-03-15", "2022-09-15", 184, "500000.00", "45369.86"),
            ("2022-09-15", "2023-03-15", 181, "500000.00", "44630.14"),
        ],
    },
    "case-c-compound.json": {
        "label": "利滚利超限",
        "lpr_1y": Decimal("3.85"),
        "judicial_cap_rate": Decimal("15.4"),
        "actual_principal": Decimal("300000.00"),
        "pre_deducted_amount": Decimal("0.00"),
        "effective_annual_rate": Decimal("19.5617"),
        "judicial_cap_amount": Decimal("46200.00"),
        "interest_claimed": Decimal("58685.07"),
        "overcharge_interest": Decimal("12485.07"),
        "total_cost": Decimal("58685.07"),
        "excess_amount": Decimal("12485.07"),
        "final_payment": Decimal("358685.07"),
        "is_over_cap": True,
        "periods": [
            ("2021-06-01", "2021-07-01", 30, "300000.00", "4438.36"),
            ("2021-07-01", "2021-08-01", 31, "304438.36", "4654.15"),
            ("2021-08-01", "2021-09-01", 31, "309092.51", "4725.30"),
            ("2021-09-01", "2021-10-01", 30, "313817.81", "4642.78"),
            ("2021-10-01", "2021-11-01", 31, "318460.59", "4868.52"),
            ("2021-11-01", "2021-12-01", 30, "323329.11", "4783.50"),
            ("2021-12-01", "2022-01-01", 31, "328112.61", "5016.08"),
            ("2022-01-01", "2022-02-01", 31, "333128.69", "5092.76"),
            ("2022-02-01", "2022-03-01", 28, "338221.45", "4670.24"),
            ("2022-03-01", "2022-04-01", 31, "342891.69", "5242.02"),
            ("2022-04-01", "2022-05-01", 30, "348133.71", "5150.47"),
            ("2022-05-01", "2022-06-01", 31, "353284.18", "5400.89"),
        ],
    },
    # 真实样本：与 samples/case-01-contract.md 对应的机器可读版本。
    # 期望值取自 samples/case-01-answer-key.md（人工复核过的标准答案）。
    "case-01-realistic.json": {
        "label": "样本合同（砍头息+费用+违约金+复利）",
        "case_path": SAMPLES / "case-01.json",
        "lpr_1y": Decimal("3.65"),
        "judicial_cap_rate": Decimal("14.6"),
        "principal_for_irr": Decimal("10000000.00"),
        "principal_judicial": Decimal("8700000.00"),
        "net_proceeds": Decimal("8700000.00"),
        "pre_deducted_amount": Decimal("1300000.00"),
        "effective_annual_rate": Decimal("32.1839"),
        # 借期内上限利息 8,700,000 × 14.6% × 1 年 = 1,270,200
        "judicial_cap_amount": Decimal("1270200.00"),
        # 合同利息 10,000,000 × 15% × 1 年 = 1,500,000
        "contract_interest": Decimal("1500000.00"),
        "overcharge_interest": Decimal("229800.00"),
        "total_cost": Decimal("2800000.00"),
        "is_over_cap": True,
        "periods": [
            ("2023-05-17", "2024-05-16", 365, "10000000.00", "1500000.00"),
        ],
        "judicial_periods": [
            ("2023-05-17", "2024-05-16", 365, "8700000.00", "1305000.00"),
        ],
    },
    # ---- 测评集（边界）----
    "case-d-natural-person.json": {
        "label": "自然人之间借款·未约定利息",
        "lpr_1y": Decimal("3.65"),
        "judicial_cap_rate": Decimal("14.6"),
        "contract_annual_rate": Decimal("0"),
        "effective_annual_rate": Decimal("0"),
        # 未约定利息：借期内利息不予支持，司法保护上限金额为 0
        "judicial_cap_amount": Decimal("0"),
        "contract_interest": Decimal("0"),
        "interest_claimed": Decimal("0"),
        "claimable_interest": Decimal("0"),
        "excess_amount": Decimal("0"),
        "is_over_cap": False,
        "total_cost": Decimal("0"),
        "principal_judicial": Decimal("100000.00"),
        "actual_principal": Decimal("100000.00"),
        "pre_deducted_amount": Decimal("0"),
        "findings_include": ["第二十四条"],
        "periods": [
            ("2023-05-17", "2024-05-16", 365, "100000.00", "0.00"),
        ],
        "judicial_periods": [
            ("2023-05-17", "2024-05-16", 365, "100000.00", "0.00"),
        ],
    },
    "case-e-boundary-exact.json": {
        "label": "边界·年利率恰好=4×LPR",
        "lpr_1y": Decimal("3.65"),
        "judicial_cap_rate": Decimal("14.6"),
        "contract_annual_rate": Decimal("14.6"),
        "effective_annual_rate": Decimal("14.6"),
        "judicial_cap_amount": Decimal("146000.00"),
        "contract_interest": Decimal("146000.00"),
        "interest_claimed": Decimal("146000.00"),
        "claimable_interest": Decimal("0"),
        "excess_amount": Decimal("0"),
        "is_over_cap": False,
        "total_cost": Decimal("146000.00"),
        "principal_judicial": Decimal("1000000.00"),
        "actual_principal": Decimal("1000000.00"),
        "pre_deducted_amount": Decimal("0"),
        "findings_include": ["未超过司法保护上限"],
        "periods": [
            ("2023-05-17", "2024-05-16", 365, "1000000.00", "146000.00"),
        ],
        "judicial_periods": [
            ("2023-05-17", "2024-05-16", 365, "1000000.00", "146000.00"),
        ],
    },
}

FAILS: list[str] = []
CHECKS = 0


def check(ok: bool, name: str, got, want) -> None:
    global CHECKS
    CHECKS += 1
    if ok:
        print(f"  PASS  {name:<26} = {got}")
    else:
        print(f"  FAIL  {name:<26} got={got} want={want}")
        FAILS.append(f"{name}: got={got} want={want}")


def close(a: Decimal, b: Decimal) -> bool:
    return abs(Decimal(a) - Decimal(b)) <= TOL


def run_case(fname: str, exp: dict) -> dict:
    print(f"\n[{fname}] {exp['label']}")
    case_path = exp.get("case_path") or (TESTDATA / fname)
    with open(case_path, "r", encoding="utf-8") as fh:
        case = json.load(fh)
    quotes = calc.load_lpr(str(LPR_PATH))
    result = calc.compute(case, quotes)

    for key, want in exp.items():
        if key in ("label", "periods", "judicial_periods", "case_path",
                   "findings_include", "findings_exclude"):
            continue
        got = result[key]
        if isinstance(want, bool):
            check(got is want, key, got, want)
        else:
            check(close(got, want), key, got, want)

    def check_periods(detail_key, want_periods, prefix):
        got_list = result[detail_key]
        check(len(got_list) == len(want_periods),
              f"{prefix}.count", len(got_list), len(want_periods))
        for i, (ws, we, wd, wp, wi) in enumerate(want_periods):
            if i >= len(got_list):
                break
            g = got_list[i]
            tag = f"{prefix}[{i + 1}]"
            check(g["start"] == ws and g["end"] == we, f"{tag}.span",
                  f'{g["start"]}~{g["end"]}', f"{ws}~{we}")
            check(g["days"] == wd, f"{tag}.days", g["days"], wd)
            check(close(g["principal"], Decimal(wp)), f"{tag}.principal", g["principal"], wp)
            check(close(g["interest"], Decimal(wi)), f"{tag}.interest", g["interest"], wi)

    check_periods("interest_detail", exp["periods"], "period")
    if "judicial_periods" in exp:
        check_periods("judicial_detail", exp["judicial_periods"], "judicial")

    # 结构完整性
    for f in ("findings", "assumptions", "interest_detail"):
        check(isinstance(result[f], (list,)) and len(result[f]) > 0,
              f"{f}.present", len(result[f]), ">0")
    check(all("依据：" in s and "待研究线确认" not in s for s in result["findings"]),
          "findings.cites", "ok", "每条含依据且无占位符")
    for needle in exp.get("findings_include", []):
        hit = any(needle in s for s in result["findings"])
        check(hit, f"findings.include[{needle}]", hit, True)
    for needle in exp.get("findings_exclude", []):
        miss = all(needle not in s for s in result["findings"])
        check(miss, f"findings.exclude[{needle}]", miss, True)
    return result


def run_error_cases() -> None:
    """输入异常必须 exit 2。"""
    print("\n[错误路径] LPR 缺失")
    quotes = calc.load_lpr(str(LPR_PATH))
    early = calc.parse_date("2019-01-01")  # 早于首个报价 2019-08-20
    try:
        calc.pick_lpr(quotes, early)
    except SystemExit as exc:
        check(exc.code == 2, "missing_lpr.exit_code", exc.code, 2)
    else:
        check(False, "missing_lpr.exit_code", "no exit", 2)

    print("\n[错误路径] LPR 文件不存在")
    try:
        calc.load_lpr(str(HERE / "no-such-file.json"))
    except SystemExit as exc:
        check(exc.code == 2, "missing_file.exit_code", exc.code, 2)
    else:
        check(False, "missing_file.exit_code", "no exit", 2)


def run_day_count_checks() -> None:
    """新增 --day-count 开关：默认 act365 不变，thirty360 按法院写法（1年=360天、1月=30天）。"""
    from datetime import date as _date

    print("\n[计息口径] day_count_basis")
    check(calc.thirty360_split(_date(2020, 9, 23), _date(2021, 12, 19)) == (1, 2, 26),
          "thirty360.split", calc.thirty360_split(_date(2020, 9, 23), _date(2021, 12, 19)), "(1, 2, 26)")
    check(calc.count_days(_date(2020, 9, 23), _date(2021, 12, 19), "thirty360") == 446,
          "thirty360.days.seg1", 446, 446)
    check(calc.count_days(_date(2020, 9, 23), _date(2021, 12, 19), "act365") == 452,
          "act365.days.seg1", 452, 452)
    check(calc.count_days(_date(2021, 12, 20), _date(2022, 1, 19), "thirty360") == 30,
          "thirty360.days.seg2", 30, 30)
    check(calc.year_days("thirty360") == Decimal(360), "thirty360.year_basis", 360, 360)
    check(calc.year_days("act365") == Decimal(365), "act365.year_basis", 365, 365)

    quotes = calc.load_lpr(str(LPR_PATH))
    seg1 = {"case_id": "bt-j02-s1", "contract_date": "2020-09-23", "principal": 200000,
            "disbursed_date": "2020-09-23", "due_date": "2021-12-19",
            "rate_clause": {"type": "annual", "value": 0.154}}
    r30 = calc.compute(seg1, quotes, day_count="thirty360")
    check(close(r30["contract_interest"], Decimal("38157.78")), "thirty360.seg1.interest",
          r30["contract_interest"], "38157.78")
    check(r30["day_count_basis"] == "thirty360", "thirty360.field", r30["day_count_basis"], "thirty360")
    check(r30["interest_detail"][0]["days"] == 446, "thirty360.seg1.days",
          r30["interest_detail"][0]["days"], 446)
    check(r30["interest_detail"][0]["calendar_days"] == 452, "thirty360.seg1.calendar_days",
          r30["interest_detail"][0]["calendar_days"], 452)
    check(any("thirty360" in s for s in r30["assumptions"]), "thirty360.assumptions", True, True)

    seg2 = {"case_id": "bt-j02-s2", "contract_date": "2021-12-20", "principal": 200000,
            "disbursed_date": "2021-12-20", "due_date": "2022-01-19",
            "rate_clause": {"type": "annual", "value": 0.152}}
    r30b = calc.compute(seg2, quotes, day_count="thirty360")
    check(close(r30b["contract_interest"], Decimal("2533.33")), "thirty360.seg2.interest",
          r30b["contract_interest"], "2533.33")

    r0 = calc.compute(seg1, quotes)  # 缺省 = act365，原行为
    check(r0["day_count_basis"] == "act365", "default.day_count_basis", r0["day_count_basis"], "act365")
    check(close(r0["contract_interest"], Decimal("38141.37")), "default.seg1.interest",
          r0["contract_interest"], "38141.37")

    try:
        calc.compute(seg1, quotes, day_count="no-such")
    except SystemExit as exc:
        check(exc.code == 2, "bad_day_count.exit_code", exc.code, 2)
    else:
        check(False, "bad_day_count.exit_code", "no exit", 2)


def main() -> int:
    if not LPR_PATH.exists():
        print(f"FATAL 缺少 LPR 数据：{LPR_PATH}")
        return 2
    print(f"LPR 数据：{LPR_PATH}")
    print(f"报价条数：{len(calc.load_lpr(str(LPR_PATH)))}")

    results = {}
    for fname, exp in EXPECTED.items():
        results[fname] = run_case(fname, exp)
    run_error_cases()
    run_day_count_checks()

    print("\n" + "=" * 62)
    for fname, exp in EXPECTED.items():
        r = results[fname]
        print(f"{exp['label']:<16} 综合年化 {r['effective_annual_rate']}%  "
              f"上限 {r['judicial_cap_rate']}%  "
              f"{'超限' if r['is_over_cap'] else '未超限'}  "
              f"超出 {r['excess_amount']}")
    print("=" * 62)
    total = CHECKS
    failed = len(FAILS)
    print(f"结果：{total - failed} PASS / {failed} FAIL（共 {total} 项）")
    if FAILS:
        for f in FAILS:
            print(f"  - {f}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
