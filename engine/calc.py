#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""借款利息合规核算引擎（Python 3.12，仅标准库）。

CLI:
    python calc.py --case <case.json> --lpr <lpr.json> --out <result.json>

两条线严格分开：
  * 合同线 —— 名义本金 + 约定利率，产生借款人真实还款义务，用于算 IRR / 综合资金成本。
  * 司法线 —— 扣减砍头息后的本金，用于算四倍 LPR 上限与可主张金额。
二者不可互相替换，否则砍头息的成本会被"蒸发"。

计息口径可配置（--day-count {act365,thirty360}，默认 act365）：
  act365     = 实际日历天数，年基 365（原行为）；
  thirty360  = 年×360 + 月×30 + 日（先数满年、再数满月、余数为日），年基 360。
放款日不计息、还款日计息；金额全程 Decimal，量化到 0.01。
利率类字段一律输出「年化百分数」（14.6 表示 14.6%）。
"""

from __future__ import annotations

import argparse
import calendar
import json
import sys
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, getcontext

getcontext().prec = 60

# ---------------------------------------------------------------- 常量表
# 条文号集中管理（已逐条对照 research/ 原文核对）；代码其余部分不得出现硬编码条文号。
LEGAL_REFS = {
    "cap": "《中华人民共和国民法典》第六百八十条第一款；《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十五条",  # 一年期 LPR 四倍司法保护上限
    "lpr_basis": "《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十五条第一款",  # 上限以合同成立时 LPR 为基准
    "pre_deducted_interest": "《中华人民共和国民法典》第六百七十条；《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十六条",  # 利息不得预先在本金中扣除（砍头息）
    "actual_principal": "《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十六条",  # 本金以实际出借金额认定
    "fee_disguised_interest": "《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十九条",  # 以服务费等名义变相收取利息
    "compound_interest": "《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十七条",  # 复利（利滚利）不受保护
    "penalty_and_interest_total": "《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十九条",  # 利息与违约金等总计受同一上限约束
    "payment_order": "《中华人民共和国民法典》第五百六十一条",  # 还款抵充顺序：费用、利息、主债务
    "self_labeling": "《中华人民共和国民法典》第一百四十六条；第六百八十条第一款",  # 当事人自行约定"不属于利息"不能规避审查
    "fixed_penalty": "《中华人民共和国民法典》第五百八十五条第二款；《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十八条、第二十九条",  # 固定违约金畸高可予调减
    "no_interest_agreed": "《最高人民法院关于审理民间借贷案件适用法律若干问题的规定》第二十四条",  # 未约定利息：借期内利息不予支持
}

CENT = Decimal("0.01")
RATE_Q = Decimal("0.000001")
YEAR_DAYS = Decimal(365)
ZERO = Decimal(0)
ONE = Decimal(1)
TWO = Decimal(2)
HUNDRED = Decimal(100)

COMPOUND_STEP = {"monthly": 1, "quarterly": 3, "annual": 12}
DAY_COUNT_BASES = ("act365", "thirty360")
UPFRONT_ALIASES = {"upfront", "prepaid", "advance", "放款时", "放款日"}
DUE_ALIASES = {"due", "on_due", "maturity", "到期", "到期日", "还款时"}


# ---------------------------------------------------------------- 基础工具
def die(msg: str) -> None:
    """输入数据问题：打印原因并以退出码 2 结束。"""
    print(msg)
    raise SystemExit(2)


def D(x) -> Decimal:
    if isinstance(x, Decimal):
        return x
    if isinstance(x, bool):
        raise TypeError("布尔值不能作为金额/利率")
    if isinstance(x, int):
        return Decimal(x)
    if isinstance(x, float):
        return Decimal(str(x))
    if isinstance(x, str):
        return Decimal(x.strip())
    raise TypeError(f"无法转换为 Decimal: {x!r}")


def q(x: Decimal) -> Decimal:
    """金额量化到分。"""
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def qr(x: Decimal) -> Decimal:
    """利率量化到百万分之一。"""
    return x.quantize(RATE_Q, rounding=ROUND_HALF_UP)


def money(x: Decimal) -> str:
    return f"{x:,.2f}"


def parse_date(s) -> date:
    if isinstance(s, date):
        return s
    try:
        return date.fromisoformat(str(s).strip())
    except ValueError:
        die(f"日期格式不合法：{s!r}（应为 YYYY-MM-DD）")


def add_months(d: date, n: int) -> date:
    y = d.year + (d.month - 1 + n) // 12
    m = (d.month - 1 + n) % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def add_years(d: date, n: int = 1) -> date:
    """加 n 年；2 月 29 日落到非闰年时取 2 月 28 日。"""
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(year=d.year + n, day=28)


def thirty360_split(start: date, end: date) -> tuple[int, int, int]:
    """30/360 的「整年 / 整月 / 余日」拆分（法院写法）。

    从起始日先数满年数，再数满月数，剩下不足一月的按实际日历日计为「日」。
    例：2020-09-23 → 2021-12-19 = 1 年 + 2 个月 + 26 天 = 446 天。
    """
    if end < start:
        raise ValueError("thirty360_split: end < start")
    anchor = start
    years = 0
    while True:
        nxt = add_years(anchor, 1)
        if nxt <= end:
            anchor = nxt
            years += 1
        else:
            break
    months = 0
    while True:
        nxt = add_months(anchor, 1)
        if nxt <= end:
            anchor = nxt
            months += 1
        else:
            break
    return years, months, (end - anchor).days


def count_days(start: date, end: date, basis: str = "act365") -> int:
    """按指定计息口径返回计息天数。"""
    if basis == "act365":
        return (end - start).days
    if basis == "thirty360":
        y, m, d = thirty360_split(start, end)
        return y * 360 + m * 30 + d
    die(f"不支持的 day_count：{basis}（可选 {' / '.join(DAY_COUNT_BASES)}）")


def year_days(basis: str = "act365") -> Decimal:
    """该计息口径下「一年」折算的天数。"""
    if basis == "act365":
        return YEAR_DAYS
    if basis == "thirty360":
        return Decimal(360)
    die(f"不支持的 day_count：{basis}（可选 {' / '.join(DAY_COUNT_BASES)}）")


# ---------------------------------------------------------------- LPR 读取
def normalize_lpr(v: Decimal) -> Decimal:
    """lpr 允许写百分数(3.65)或小数(0.0365)，大于 1 视为百分数。"""
    return v / HUNDRED if v > ONE else v


def load_lpr(path: str) -> list[tuple[date, Decimal]]:
    """读取 LPR 数据。兼容多种结构：
    顶层数组 / {"quotes": [...]} / {"all_quotes_1y": [...]} / {"rates": [...]} / 扁平映射。
    条目字段支持 date 或 effective_from，值支持 rate_1y / lpr_1y / lpr1y / rate。
    """
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except FileNotFoundError:
        die(f"缺少 LPR 数据文件：{path}")
    except json.JSONDecodeError as exc:
        die(f"LPR 数据文件不是合法 JSON：{path}（{exc}）")

    items = raw
    if isinstance(raw, dict):
        for key in ("quotes", "all_quotes_1y", "rates", "series_data", "data"):
            if key in raw:
                items = raw[key]
                break

    quotes: list[tuple[date, Decimal]] = []
    if isinstance(items, dict):  # 扁平映射 {"2023-05-31": 3.65}
        for k, v in items.items():
            quotes.append((parse_date(k), normalize_lpr(D(v))))
    elif isinstance(items, list):
        for it in items:
            if not isinstance(it, dict):
                die(f"LPR 报价条目格式不合法：{it!r}")
            d = it.get("date") or it.get("effective_from")
            v = None
            for k in ("lpr_1y", "rate_1y", "lpr1y", "rate"):
                if it.get(k) is not None:
                    v = it[k]
                    break
            if d is None or v is None:
                die(f"LPR 报价条目缺少日期或一年期利率：{it!r}")
            quotes.append((parse_date(d), normalize_lpr(D(v))))
    else:
        die(f"LPR 数据文件结构无法识别：{path}")

    if not quotes:
        die(f"LPR 数据文件没有有效报价：{path}")
    return sorted(quotes)


def pick_lpr(quotes: list[tuple[date, Decimal]], target: date) -> tuple[date, Decimal]:
    """取目标日当天或之前最近一次报价。"""
    best = None
    for qd, rate in quotes:
        if qd <= target and (best is None or qd > best[0]):
            best = (qd, rate)
    if best is None:
        die(
            f"LPR 数据缺失：找不到 {target.isoformat()} 当天或之前的最近一次一年期 LPR 报价，"
            f"请补充 {target.isoformat()} 之前（含当日）的报价。"
        )
    return best


# ---------------------------------------------------------------- 条款换算
def annual_rate_from_clause(clause: dict) -> Decimal:
    """把利率条款统一换算为年化小数（0.24 表示 24%）。"""
    t = str(clause.get("type", "annual")).strip().lower()
    v = D(clause.get("value", 0))
    if t == "annual":
        return v
    if t == "monthly":
        return v * 12
    if t == "daily":
        return v * 365
    if t == "monthly_fen":  # 月息 X 分 = X * 1% / 月
        return v / HUNDRED * 12
    die(f"不支持的 rate_clause.type：{t}（支持 annual/monthly/daily/monthly_fen）")


def parse_penalty(clause: dict) -> tuple[str, Decimal]:
    t = str(clause.get("type", "daily_bp")).strip().lower()
    v = D(clause.get("value", 0))
    if t == "daily_bp":  # 日万分之 X
        return "daily", v / 10000
    if t == "pct_of_unpaid":  # 未还金额的 X%
        return "pct", v / HUNDRED
    die(f"不支持的 penalty_clause.type：{t}（支持 daily_bp/pct_of_unpaid）")


# ---------------------------------------------------------------- IRR
def npv(rate: Decimal, flows: list[tuple[int, Decimal]]) -> Decimal:
    ln1p = (ONE + rate).ln()
    total = ZERO
    for days, amt in flows:
        t = Decimal(days) / YEAR_DAYS
        total += amt * (-t * ln1p).exp()
    return total


def solve_irr(flows: list[tuple[int, Decimal]]) -> Decimal:
    """二分法求解年化 IRR（NPV 关于利率单调递增）。返回小数。"""
    if not flows or all(a >= 0 for _, a in flows) or all(a <= 0 for _, a in flows):
        return ZERO
    lo, hi = Decimal("-0.9999"), Decimal("10")
    if npv(lo, flows) > 0 or npv(hi, flows) < 0:
        return ZERO
    for _ in range(400):
        mid = (lo + hi) / TWO
        if npv(mid, flows) > 0:
            hi = mid
        else:
            lo = mid
        if hi - lo < Decimal("1e-18"):
            break
    return (lo + hi) / TWO


# ---------------------------------------------------------------- 分期引擎
def run_schedule(base_principal, daily_rate, points, reps, comp_set, compound,
                 day_count_basis: str = "act365"):
    """按给定本金与利率跑一遍分期，返回 (periods, outstanding, unpaid_interest)。"""
    outstanding = base_principal
    unpaid = ZERO
    periods: list[dict] = []
    prev = None
    for p in points:
        if prev is None:
            prev = p
            continue
        days = count_days(prev, p, day_count_basis)
        if days > 0:
            interest = q(outstanding * daily_rate * Decimal(days))
            notes = []
            if p in reps:
                notes.append(f"还款 {money(reps[p])}（先冲利息、再冲本金）")
            if compound and p in comp_set:
                notes.append("期末未付利息转为本金（复利）")
            periods.append({
                "period": len(periods) + 1,
                "start": prev.isoformat(),
                "end": p.isoformat(),
                "days": days,
                "calendar_days": (p - prev).days,
                "principal": outstanding,
                "annual_rate": qr(daily_rate * year_days(day_count_basis) * HUNDRED),
                "daily_rate": qr(daily_rate),
                "interest": interest,
                "note": "；".join(notes),
            })
            unpaid += interest

        if p in reps:
            pay = reps[p]
            to_interest = min(pay, unpaid)
            unpaid -= to_interest
            pay -= to_interest
            if pay > outstanding:
                pay = outstanding
            outstanding -= pay

        if compound and p in comp_set and unpaid > 0:
            outstanding += unpaid
            unpaid = ZERO
        prev = p

    return periods, outstanding, unpaid


# ---------------------------------------------------------------- 主核算
def compute(case: dict, quotes: list[tuple[date, Decimal]], day_count: str = "act365") -> dict:
    basis = str(day_count).strip().lower()
    if basis not in DAY_COUNT_BASES:
        die(f"不支持的 day_count：{day_count}（可选 {' / '.join(DAY_COUNT_BASES)}）")
    yb = year_days(basis)
    case_id = str(case.get("case_id") or "")
    contract_date = parse_date(case["contract_date"])
    nominal = q(D(case["principal"]))
    disbursed_date = parse_date(case["disbursed_date"])
    disbursed_amount = q(D(case.get("disbursed_amount", nominal)))
    due_date = parse_date(case["due_date"])
    as_of = parse_date(case["as_of_date"]) if case.get("as_of_date") else due_date

    if due_date < disbursed_date:
        die("due_date 早于 disbursed_date")
    if as_of < due_date:
        as_of = due_date
    if nominal <= 0 or disbursed_amount < 0:
        die("principal 必须为正数，disbursed_amount 不能为负")

    lpr_date, lpr_rate = pick_lpr(quotes, contract_date)
    lpr_pct = qr(lpr_rate * HUNDRED)
    cap_rate = qr(lpr_pct * 4)          # 百分数
    cap_frac = cap_rate / HUNDRED       # 小数
    annual_rate = annual_rate_from_clause(case.get("rate_clause") or {})
    pen_kind, pen_value = parse_penalty(case.get("penalty_clause") or {})
    daily_rate = annual_rate / yb

    # --- 费用
    upfront_fees = ZERO
    scheduled_fees: list[tuple[date, Decimal, str]] = []
    for f in case.get("fees") or []:
        amt = q(D(f.get("amount", 0)))
        at = str(f.get("at", "upfront")).strip()
        name = str(f.get("name") or "费用")
        if at.lower() in UPFRONT_ALIASES:
            upfront_fees += amt
        elif at.lower() in DUE_ALIASES:
            scheduled_fees.append((due_date, amt, name))
        else:
            scheduled_fees.append((parse_date(at), amt, name))

    # --- 两种本金口径（关键：不可互相替换）
    # 司法本金：砍头息不计息，且放款环节费用一并冲减
    principal_judicial = min(disbursed_amount, nominal - upfront_fees)
    if principal_judicial < 0:
        principal_judicial = ZERO
    principal_judicial = q(principal_judicial)
    # 合同本金：借款人是按名义本金还本付息的，IRR 必须用这个
    principal_for_irr = nominal
    haircut = q(nominal - principal_judicial)

    # 实际到手：已放款额扣除「超出砍头息缺口之外」另付的前置费用
    deducted = max(ZERO, nominal - disbursed_amount)
    extra_upfront = max(ZERO, upfront_fees - deducted)
    net_proceeds = q(disbursed_amount - extra_upfront)
    upfront_burden = q(nominal - net_proceeds)   # 借款人被前置扣走的总成本

    # --- 还款
    reps: dict[date, Decimal] = {}
    for r in case.get("repayments") or []:
        d = parse_date(r["date"])
        reps[d] = reps.get(d, ZERO) + q(D(r["amount"]))

    # --- 复利口径
    comp = case.get("compounding")
    period = comp if isinstance(comp, str) else (
        comp.get("period", "monthly") if isinstance(comp, dict) and comp.get("enabled", True) else None
    )
    step = COMPOUND_STEP.get(str(period).strip().lower()) if period else None
    if period and step is None:
        die(f"不支持的 compounding.period：{period}（支持 monthly/quarterly/annual）")
    # 布尔型 compound_interest 仅作违规标记，不参与借期内计息（复利不受保护）
    compound_flag = bool(step) or bool(case.get("compound_interest"))
    comp_set: set[date] = set()
    if step:
        n = step
        while True:
            d = add_months(disbursed_date, n)
            if d >= as_of:
                break
            comp_set.add(d)
            n += step

    points = sorted({disbursed_date, due_date, as_of} | set(reps) | comp_set)

    # --- 合同线（真实还款义务）
    contract_periods, contract_outstanding, contract_unpaid = run_schedule(
        principal_for_irr, daily_rate, points, reps, comp_set, bool(step), basis)
    contract_interest = sum((p["interest"] for p in contract_periods), ZERO)

    # --- 司法线（上限基准，不计复利）
    judicial_periods, judicial_outstanding, judicial_unpaid = run_schedule(
        principal_judicial, daily_rate, points, reps, comp_set, False, basis)

    # --- 违约金
    overdue_days = (as_of - due_date).days
    penalty = ZERO
    if overdue_days > 0 and contract_outstanding > 0:
        if pen_kind == "daily":
            penalty = q(contract_outstanding * pen_value * Decimal(overdue_days))
        else:
            penalty = q(contract_outstanding * pen_value)

    # 固定违约金（逾期满 N 日另付名义本金的 X%）
    extra_pen = case.get("extra_penalty") or {}
    extra_penalty = ZERO
    if extra_pen and overdue_days > int(extra_pen.get("trigger_days_overdue", 0)):
        et = str(extra_pen.get("type", "pct_of_principal")).strip().lower()
        ev = D(extra_pen.get("value", 0))
        if et == "pct_of_principal":
            extra_penalty = q(nominal * ev)
        elif et == "pct_of_unpaid":
            extra_penalty = q(contract_outstanding * ev)
        else:
            die(f"不支持的 extra_penalty.type：{et}")

    # 按日计费的催收/管理费
    per_day = D(case.get("collection_fee_per_day", 0) or 0)
    collection_fee = q(per_day * Decimal(max(0, overdue_days)))

    penalty_total = penalty + extra_penalty + collection_fee

    # --- 司法上限金额（按司法本金逐期累计）
    # 未约定利息（annual_rate == 0）：借期内利息不予支持，司法保护上限金额为 0。
    if annual_rate == 0:
        cap_amount = ZERO
        for p in judicial_periods:
            p["cap_interest"] = ZERO
    else:
        cap_accrued = sum(
            (p["principal"] * cap_frac * Decimal(p["days"]) / yb for p in judicial_periods), ZERO)
        cap_amount = q(cap_accrued)
        for p in judicial_periods:
            p["cap_interest"] = q(p["principal"] * cap_frac * Decimal(p["days"]) / yb)

    interest_claimed = contract_interest + penalty_total
    claimable_interest = max(ZERO, cap_amount - interest_claimed)
    overcharge = max(ZERO, interest_claimed - cap_amount)

    # --- 综合成本与 IRR（合同现金流）
    scheduled_total = sum((a for _, a, _ in scheduled_fees), ZERO)
    total_cost = contract_interest + penalty_total + upfront_burden + scheduled_total

    flows: list[tuple[int, Decimal]] = [(0, net_proceeds)]
    for d, amt in sorted(reps.items()):
        flows.append(((d - disbursed_date).days, -amt))
    for d, amt, _ in scheduled_fees:
        flows.append(((d - disbursed_date).days, -amt))
    final_payment = contract_outstanding + contract_unpaid + penalty_total
    flows.append(((as_of - disbursed_date).days, -final_payment))

    effective = qr(solve_irr(flows) * HUNDRED)  # 百分数
    if effective == 0:  # 消除二分法尾差造成的 -0.000000
        effective = ZERO
    excess = max(ZERO, total_cost - cap_amount)
    is_over = bool(excess > 0 or effective > cap_rate)

    return {
        "case_id": case_id,
        "contract_date": contract_date.isoformat(),
        "disbursed_date": disbursed_date.isoformat(),
        "due_date": due_date.isoformat(),
        "as_of_date": as_of.isoformat(),
        "day_count_basis": basis,
        "overdue_days": max(0, overdue_days),
        "lpr_quote_date": lpr_date.isoformat(),
        "lpr_1y": lpr_pct,
        "judicial_cap_rate": cap_rate,
        "judicial_cap_rate_pct": cap_rate,
        "effective_annual_rate": effective,
        "effective_annual_rate_pct": effective,
        "is_over_cap": is_over,
        "excess_amount": excess,
        "judicial_cap_amount": cap_amount,
        "contract_annual_rate": qr(annual_rate * HUNDRED),
        # 两种本金口径，分开输出
        "principal": nominal,
        "principal_for_irr": principal_for_irr,
        "principal_judicial": principal_judicial,
        "actual_principal": principal_judicial,
        "disbursed_amount": disbursed_amount,
        "net_proceeds": net_proceeds,
        "pre_deducted_amount": haircut,
        "upfront_burden": upfront_burden,
        # 金额结论
        "contract_interest": q(contract_interest),
        "total_interest": q(contract_interest),
        "total_penalty": q(penalty),
        "extra_penalty": extra_penalty,
        "collection_fee": collection_fee,
        "total_fees": q(upfront_fees + scheduled_total),
        "total_cost": q(total_cost),
        "interest_claimed": q(interest_claimed),
        "claimable_interest": q(claimable_interest),
        "claimable_total": q(judicial_outstanding + judicial_unpaid + claimable_interest),
        "overcharge_interest": q(overcharge),
        "final_payment": q(final_payment),
        "interest_detail": contract_periods,
        "judicial_detail": judicial_periods,
        "findings": build_findings(
            cap_rate, lpr_pct, lpr_date, contract_date, effective, excess,
            haircut, upfront_fees, nominal, disbursed_amount, is_over,
            compound_flag, penalty_total, reps, total_cost, principal_judicial,
            interest_claimed, cap_amount, claimable_interest, net_proceeds,
            annual_rate, extra_penalty, collection_fee, overdue_days,
        ),
        "assumptions": build_assumptions(compound_flag, pen_kind, bool(step), basis),
    }


# ---------------------------------------------------------------- 文本输出
def build_findings(cap_rate, lpr_pct, lpr_date, contract_date, effective, excess,
                   haircut, upfront_fees, nominal, disbursed_amount, is_over,
                   compound_flag, penalty_total, reps, total_cost, principal_judicial,
                   interest_claimed, cap_amount, claimable_interest, net_proceeds,
                   annual_rate, extra_penalty, collection_fee, overdue_days) -> list[str]:
    out = [
        f"司法保护上限按合同成立日（{contract_date.isoformat()}）适用的最近一次一年期LPR "
        f"{lpr_pct}%（{lpr_date.isoformat()} 报价）的四倍确定，即 {cap_rate}%。"
        f"依据：{LEGAL_REFS['cap']}；{LEGAL_REFS['lpr_basis']}"
    ]
    if annual_rate == 0:
        out.append(
            "借贷双方没有约定利息，出借人主张支付利息的，人民法院不予支持。"
            f"依据：{LEGAL_REFS['no_interest_agreed']}"
        )
    if haircut > 0:
        out.append(
            f"名义本金 {money(nominal)}，实际到手 {money(net_proceeds)}，"
            f"被前置扣走 {money(nominal - net_proceeds)}。利息不得预先在本金中扣除，"
            f"司法认定的计息本金应为 {money(principal_judicial)}。"
            f"依据：{LEGAL_REFS['pre_deducted_interest']}；{LEGAL_REFS['actual_principal']}"
        )
    if upfront_fees > 0:
        out.append(
            f"放款环节另收取费用合计 {money(upfront_fees)}，属以费用名义变相收取利息，"
            f"应与利息合并计入综合成本。依据：{LEGAL_REFS['fee_disguised_interest']}"
        )
    if qr(annual_rate * HUNDRED) > cap_rate:
        out.append(
            f"约定年利率 {qr(annual_rate * HUNDRED)}% 本身已超过上限 {cap_rate}%，"
            f"超出部分不予支持。依据：{LEGAL_REFS['cap']}"
        )
    if compound_flag:
        out.append(
            "合同约定将未付利息计入本金继续计息（利滚利），复利部分加重借款人负担，"
            f"不受司法保护；前期已超上限的利息亦不得滚入本金。依据：{LEGAL_REFS['compound_interest']}"
        )
    if penalty_total > 0:
        out.append(
            f"合同同时主张利息与违约金等（合计 {money(penalty_total)}，其中固定违约金 "
            f"{money(extra_penalty)}、按日计费 {money(collection_fee)}，逾期 {overdue_days} 天），"
            f"与利息、费用总计不得超过四倍LPR，超过部分不予支持。"
            f"依据：{LEGAL_REFS['penalty_and_interest_total']}；{LEGAL_REFS['fixed_penalty']}"
        )
    if reps:
        out.append(
            f"借款人共 {len(reps)} 期还款，按费用、利息、主债务的顺序抵充。"
            f"依据：{LEGAL_REFS['payment_order']}"
        )
    if is_over:
        out.append(
            f"综合年化成本 {effective}%（IRR 口径，以实际到手 {money(net_proceeds)} 为分母、"
            f"按合同应还口径计算）超过司法保护上限 {cap_rate}%；"
            f"利息性质款项已主张 {money(interest_claimed)}，上限仅 {money(cap_amount)}，"
            f"超出 {money(excess)} 元法院不予支持。依据：{LEGAL_REFS['cap']}"
        )
    else:
        out.append(
            f"综合年化成本 {effective}% 未超过司法保护上限 {cap_rate}%；"
            f"利息性质款项 {money(interest_claimed)} 在上限 {money(cap_amount)} 之内，"
            f"尚可主张 {money(claimable_interest)} 元。依据：{LEGAL_REFS['cap']}"
        )
    return out


def build_assumptions(compound_flag, pen_kind, has_period, day_count: str = "act365") -> list[str]:
    if day_count == "thirty360":
        first = ("day_count_basis=thirty360：计息天数按 thirty360 口径，"
                 "天数 = 年×360 + 月×30 + 日（从起始日先算满年数、再算满月数，余数为日），年基 360 天。")
        second = "放款日不计息、还款日计息；起止日按 thirty360 的整年整月余日拆分。"
        cap_line = "司法保护上限金额按司法本金逐期累计：Σ(各期本金 × 天数) × 上限年利率 / 360。"
        irr_line = ("综合年化成本采用 IRR 口径：以实际到手金额为 t0 流入，各期还款、费用、"
                    "按合同应还的期末本息与违约金为流出，按 (1+r)^(实际日历天数/365) 折现，二分法求解 NPV=0。"
                    "IRR 折现指数不随 day_count_basis 变，仍按实际日历天数/365。")
    else:
        first = "day_count_basis=act365：计息天数按 ACT/365 实际天数计算，一年按 365 天折算，不区分闰年。"
        second = "放款日不计息、还款日计息，区间天数 = 止息日 - 起息日。"
        cap_line = "司法保护上限金额按司法本金逐期累计：Σ(各期本金 × 天数) × 上限年利率 / 365。"
        irr_line = ("综合年化成本采用 IRR 口径：以实际到手金额为 t0 流入，各期还款、费用、"
                    "按合同应还的期末本息与违约金为流出，按 (1+r)^(天数/365) 折现，二分法求解 NPV=0。")
    out = [
        first,
        second,
        "金额全程使用 decimal.Decimal 计算，逐期利息 ROUND_HALF_UP 量化到 0.01 元后再累加。",
        "【两种本金口径】合同线用名义本金（借款人是按这个数还本付息的），用于算 IRR 与综合成本；"
        "司法线用扣减后的司法本金（min(实际放款额, 名义本金 - 放款费用)），用于算四倍LPR上限与可主张金额。"
        "两者不可互相替换，否则砍头息的成本会被低估。",
        cap_line,
        irr_line,
        "day_count_basis 仅作用于利息（含司法保护上限）的计息天数与年基；"
        "逾期天数、按日违约金、按日催收费仍按自然日计算。",
        "还款抵充顺序为费用、利息、主债务；同一日期多笔还款合并处理。",
        "违约金按逾期时合同未还本金计收，与利息、费用合并后统一受四倍 LPR 上限约束。",
        "lpr 数值大于 1 按百分数解析（3.65 即 3.65%），否则按小数解析（0.0365）。",
        "as_of_date 为核算截止日，缺省等于 due_date；截止日前的逾期期间同时计提利息与违约金。",
        "利率类输出字段（judicial_cap_rate / effective_annual_rate）均为年化百分数，14.6 表示 14.6%。",
    ]
    if compound_flag and not has_period:
        out.append(
            "case 中 compound_interest=true 但未给出结转周期时，仅作为违规标记计入 findings，"
            "借期内仍按单利核算（复利不受保护）。给出 compounding.period 时才按该周期结转。"
        )
    elif has_period:
        out.append("复利按约定的月度/季度/年度边界结转，结转后未付利息并入本金参与后续计息。")
    if pen_kind == "pct":
        out.append("penalty_clause.type=pct_of_unpaid 时，违约金按逾期时未还本金的一次性百分比计收。")
    return out


# ---------------------------------------------------------------- CLI
def jsonable(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, dict):
        return {k: jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    return obj


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="借款利息合规核算引擎")
    ap.add_argument("--case", required=True, help="case.json 路径")
    ap.add_argument("--lpr", required=True, help="lpr.json 路径")
    ap.add_argument("--out", required=True, help="result.json 输出路径")
    ap.add_argument("--day-count", dest="day_count", choices=DAY_COUNT_BASES, default="act365",
                    help="计息口径：act365（默认，实际日历天数/365）或 thirty360（年×360+月×30+日 /360）")
    args = ap.parse_args(argv)

    try:
        with open(args.case, "r", encoding="utf-8") as fh:
            case = json.load(fh)
    except FileNotFoundError:
        die(f"缺少案件文件：{args.case}")
    except json.JSONDecodeError as exc:
        die(f"案件文件不是合法 JSON：{args.case}（{exc}）")

    quotes = load_lpr(args.lpr)
    result = compute(case, quotes, day_count=args.day_count)

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(jsonable(result), fh, ensure_ascii=False, indent=2)
        fh.write("\n")

    print(
        f"[{result['case_id']}] 综合年化 {result['effective_annual_rate']}% / "
        f"上限 {result['judicial_cap_rate']}% / "
        f"{'超限' if result['is_over_cap'] else '未超限'} / "
        f"超出金额 {money(result['excess_amount'])} / "
        f"day_count_basis={result['day_count_basis']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
