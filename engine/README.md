# 借款利息合规核算引擎

纯标准库（Python 3.12）的借款利息司法保护上限核算器。

## 用法

```bash
python engine/calc.py --case <case.json> --lpr <lpr.json> --out <result.json> [--day-count act365|thirty360]
python engine/selftest.py        # 自测，期望 229 PASS / 0 FAIL（共 229 项断言），exit 0
python engine/backtest.py        # 5 份真实判决书 thirty360 口径回测（只读 research/judgments.json）
```
（实测：加入 case-d / case-e 前 156 PASS / 0 FAIL、共 156 项断言；加入后 214 PASS / 0 FAIL、共 214 项断言；加入 day_count 开关专项后 229 PASS / 0 FAIL。）

LPR 数据默认用 `research/lpr.json`（88 条真实报价，2019-08-20 ~ 2026-11-20）。

## 输入

```json
{
  "case_id": "case-01",
  "contract_date": "2023-05-10",
  "principal": 1000000,
  "disbursed_date": "2023-05-10",
  "disbursed_amount": 900000,
  "due_date": "2024-05-09",
  "as_of_date": "2024-05-09",
  "rate_clause": {"type": "annual", "value": 0.24},
  "fees": [{"name": "服务费", "amount": 50000, "at": "upfront"}],
  "penalty_clause": {"type": "daily_bp", "value": 5},
  "compounding": {"enabled": true, "period": "monthly"},
  "repayments": [{"date": "2023-11-10", "amount": 200000}]
}
```

- `rate_clause.type`：`annual` / `monthly` / `daily` / `monthly_fen`（月息 X 分 = X×1%）
- `penalty_clause.type`：`daily_bp`（日万分之 X）/ `pct_of_unpaid`（未还本金的 X%）
- `fees[].at`：`upfront`（放款时）/ `due`（到期时）/ 具体日期
- `compounding` 可选，缺省不复利；`as_of_date` 可选，缺省等于 `due_date`
- `--day-count`：计息口径开关，默认 `act365`（实际日历天数 ÷ 365，原行为）；
  可选 `thirty360`（天数 = 年×360 + 月×30 + 日，按整年整月余日拆分，年基 360）。
  输出 JSON 增 `day_count_basis` 字段，`assumptions` 会说明所用口径。
  `--day-count` 只改利息（含司法保护上限）的计息天数与年基；逾期天数、按日违约金仍按自然日。

## 输出要点

| 字段 | 含义 |
|---|---|
| `judicial_cap_rate` | 上限年化**百分数**（14.6 表示 14.6%） |
| `effective_annual_rate` | 综合年化百分数，IRR 口径 |
| `is_over_cap` / `excess_amount` | 是否超限 / 超出金额 |
| `interest_detail` | 逐期明细（起止日、天数、本金、利率、利息） |
| `findings` | 问题 + 依据条文号 |
| `assumptions` | 计算口径说明 |

其余字段：`actual_principal`（实际计息本金）、`judicial_cap_amount`（上限利息）、
`interest_claimed`（利息性质主张）、`claimable_interest`（尚可主张）、
`overcharge_interest`（超收）、`claimable_total`（可主张总额）。

## 两种本金口径的区别（技术要点）

这是引擎最关键的设计：**两条线必须分开，不能互相替换**。

| 用途 | 用哪个本金 | 为什么 |
|---|---|---|
| 算 IRR / 综合资金成本 | `principal_for_irr` = **名义本金** | 借款人是按合同写的本金还本付息的，还款义务不会因为砍头息而变小 |
| 算司法保护上限 | `principal_judicial` = **扣减后本金** | 利息不得预先在本金中扣除，砍头息部分不产生受保护的利息 |
| 算可主张合计 | 司法本金 + 可主张利息 | 上限只约束利息性质款项，本金照实返还 |

输出中 `principal_for_irr` 与 `principal_judicial` 同时给出，`interest_detail` 走合同线，
`judicial_detail` 走司法线。

**反例（曾踩过的坑）**：若用司法本金替换合同本金来算 IRR，10,000,000 名义本金、
实际到手 8,700,000、年利率 15% 的场景会算出 IRR = 15%，砍头息的 2,800,000 元成本完全"蒸发"。
正确做法是：以 8,700,000 为 t0 流入、11,500,000 为 t1 流出，IRR = **32.18%** ——
这才是借款人真实承受的资金成本，也是法定上限的 2.2 倍。

## 核心口径

- **实际本金** = `min(实际放款额, 名义本金 - 放款环节费用)`。砍头息不计息，利息不得预先在本金中扣除。
- **司法上限**：合同成立日适用的最近一次 1Y LPR × 4（取「当天或之前最近一次」报价）。
- **上限金额**：`Σ(各期本金 × 天数) × 上限利率 / 365`，与实际主张逐项比对。
- **计息**：默认 ACT/365，放款日不计息、还款日计息，区间天数 = 止息日 − 起息日；
  `--day-count thirty360` 时天数按「年×360 + 月×30 + 日」（先满年、再满月、余数为日）、年基 360。
- **IRR**：以实际本金为 t0 流入，还款 / 费用 / 期末本息与违约金为流出，
  按 `(1+r)^(天数/365)` 折现，二分法求 NPV=0。
- **还款抵充**：费用 → 利息 → 主债务。
- **金额**全程 `Decimal`，逐期 `ROUND_HALF_UP` 量化到 0.01。

## 条文号

`calc.py` 顶部 `LEGAL_REFS` 集中管理，已逐条对照 `research/` 原文填入条文号，
代码其余部分不含硬编码条文号。

## 错误处理

LPR 文件缺失、结构无法识别、或查不到合同成立日当天及之前的报价，
均打印缺失日期并以 **exit code 2** 退出。

## 测试

`engine/testdata/` 五个 case：砍头息超限、违约金+利息并主张超限、利滚利超限、
自然人之间借款未约定利息（case-d）、年利率恰好等于四倍 LPR 的边界（case-e）。
期望值由独立实现（另一套 Decimal 逐日累加 + 二分 IRR）手算复核，非引擎自证。
