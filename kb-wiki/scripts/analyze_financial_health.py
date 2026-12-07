#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""财务健康度四维诊断 —— 只读分析 + 批量打标的单一口径源。

判据口径：wiki/06-invest/03-foundation/financial-health-4d.md
数据源：
  - 04-meta/financials/annual.csv            年度 ROE / 负债率 / 净现比（2023–2025）
  - 04-meta/quarters/{code}-cumulative.csv   2026Q3 累计数（财务费用 / 有息负债 / 存货 / 合同负债）

纪律：
  - 阈值均为经验参考值，须按行业校准；本脚本只做客观标注，不荐股（R1/R6）。
  - 缺数标 unrated，不臆测；单季口径易受季节性扰动，现金流用累计口径。
  - 默认只读；写入由 tag_financial_health.py 调用本脚本的 classify()。
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INV = ROOT / "wiki" / "06-invest"
ASSETS = INV / "02-assets"
ANNUAL = INV / "04-meta" / "financials" / "annual.csv"
QUARTERS = INV / "04-meta" / "quarters"

# ---- 判据阈值（经验参考值，改这里；跨行业不可直接比） ----
RULES = {
    "roe_low": 8.0,             # ROE 低于此值 → 盈利能力弱
    "roe_high": 15.0,           # 高 ROE 门槛，用于识别"靠杠杆撑"
    "debt_high": 70.0,          # 高负债率（%）—— 只作组合条件，不单独定罪
    "dual_high_ratio": 20.0,    # 存贷双高：货币资金/总资产 与 有息负债/总资产 同时超过此值（%）
    "min_int_debt_yi": 1.0,     # 检查融资成本所需的最低有息负债（亿元）
    "finance_cost_max": 8.0,    # 融资成本率异常上限（%）
    "cash_ratio_min": 0.5,      # 净现比下限：OCF/净利润
    "inv_gap_pp": 10.0,         # 存货增速超营收增速的百分点门槛
    "inv_growth_min": 20.0,     # 触发库存 alert 的最低存货增速（%）
}

ALERT_LABELS = {
    "roe-alert": "盈利质量：ROE 偏低或靠杠杆撑起",
    "lev-alert": "杠杆结构：存贷双高 / 融资成本异常 / 高负债+高成本",
    "cash-alert": "利润落袋：经营现金流为负或净现比长期偏低",
    "inv-alert": "库存风险：存货增速显著快于营收或缺乏订单支撑",
    "clean": "四维均未触发",
    "unrated": "关键数据缺失，不判定",
}


def num(v) -> float | None:
    try:
        if v is None or str(v).strip() in ("", "nan", "None", "-"):
            return None
        return float(v)
    except (ValueError, TypeError):
        return None


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load_annual() -> dict[str, dict[int, dict]]:
    out: dict[str, dict[int, dict]] = defaultdict(dict)
    for row in read_csv(ANNUAL):
        year = num(row.get("year"))
        if year:
            out[row["code"]][int(year)] = row
    return out


def load_quarter(code: str) -> dict | None:
    path = QUARTERS / f"{code}-cumulative.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    return rows[-1] if rows else None


def compute(code: str, annual: dict, q: dict | None) -> dict:
    """从年度 + 最新累计报表算出六指标与证据串。"""
    a = annual.get(code, {})
    y25 = a.get(2025, {})

    roe = num(y25.get("roe_weighted_pct"))
    roe_source = "2025年报"
    if roe is None:
        # 少数标的 annual.csv 缺该年（如 002415 海康威视），用 Q3 累计 ROE 年化兜底
        q3_roe = num((q or {}).get("roe_pct"))
        if q3_roe is not None:
            roe = q3_roe * 4.0 / 3.0
            roe_source = "2026Q3累计年化估算"
    roe23 = num(a.get(2023, {}).get("roe_weighted_pct"))
    debt = num((q or {}).get("debt_ratio_pct"))
    fin_exp = num((q or {}).get("finance_expense_yi"))
    int_debt = num((q or {}).get("interest_debt_yi"))
    monetary = num((q or {}).get("monetary_yi"))
    total_assets = num((q or {}).get("total_assets_yi"))
    ocf = num((q or {}).get("ocf_yi"))
    net_profit = num((q or {}).get("np_yi"))
    inv_yoy = num((q or {}).get("inventory_yoy_pct"))
    rev_yoy = num((q or {}).get("revenue_yoy_pct"))
    cl_yoy = num((q or {}).get("contract_liab_yoy_pct"))
    report_date = (q or {}).get("report_date", "")

    # 融资成本率 = 财务费用 / 有息负债。财务费用为负时表示利息收入 > 支出。
    cost_rate = (fin_exp / int_debt * 100) if (fin_exp is not None and int_debt and int_debt > 0) else None
    # 净现比（累计口径）
    cash_ratio = (ocf / net_profit) if (ocf is not None and net_profit and net_profit > 0) else None
    # 存贷双高占比
    cash_pct = (monetary / total_assets * 100) if (monetary is not None and total_assets) else None
    debt_pct = (int_debt / total_assets * 100) if (int_debt is not None and total_assets) else None

    return {
        "code": code,
        "report_date": report_date,
        "roe_2025": roe, "roe_source": roe_source, "roe_2023": roe23,
        "debt_ratio": debt,
        "finance_expense_yi": fin_exp, "interest_debt_yi": int_debt,
        "monetary_pct": cash_pct, "interest_debt_pct": debt_pct,
        "financing_cost_pct": cost_rate,
        "ocf_yi": ocf, "net_profit_yi": net_profit, "cash_ratio": cash_ratio,
        "inventory_yoy": inv_yoy, "revenue_yoy": rev_yoy,
        "contract_liab_yoy": cl_yoy,
    }


def classify(m: dict) -> tuple[list[str], list[str]]:
    """返回 (alerts, 证据串列表)。口径见 financial-health-4d.md §三/§四。"""
    if m["roe_2025"] is None or m["debt_ratio"] is None or m["inventory_yoy"] is None:
        return ["unrated"], ["关键字段缺失（ROE/负债率/存货增速）"]

    alerts: list[str] = []
    ev: list[str] = []

    # ① 盈利能力：ROE 偏低；或高 ROE 但高杠杆（杜邦拆解的红旗）
    roe = m["roe_2025"]
    if roe < RULES["roe_low"]:
        alerts.append("roe-alert")
        ev.append(f"ROE {roe:.1f}%（{m['roe_source']}）< {RULES['roe_low']:.0f}%")
    elif roe > RULES["roe_high"] and m["debt_ratio"] > RULES["debt_high"]:
        alerts.append("roe-alert")
        ev.append(f"ROE {roe:.1f}%（{m['roe_source']}）靠负债率 {m['debt_ratio']:.1f}% 撑起")

    # ② 杠杆结构：存贷双高 / 有息负债高但财务费用为负 / 高负债叠加高融资成本
    lev = []
    if (m["monetary_pct"] is not None and m["interest_debt_pct"] is not None
            and m["monetary_pct"] > RULES["dual_high_ratio"]
            and m["interest_debt_pct"] > RULES["dual_high_ratio"]):
        lev.append(f"存贷双高 货币{m['monetary_pct']:.1f}%/有息{m['interest_debt_pct']:.1f}%（总资产）")
    # 负财务费用只在「高负债」时才可疑；低负债公司的负费用=利息收入>支出，是现金充裕的正常表现
    if (m["debt_ratio"] > RULES["debt_high"] and m["interest_debt_yi"]
            and m["interest_debt_yi"] > RULES["min_int_debt_yi"]
            and m["finance_expense_yi"] is not None and m["finance_expense_yi"] < 0):
        lev.append(f"高负债{m['debt_ratio']:.1f}%+有息{m['interest_debt_yi']:.1f}亿但财务费用{m['finance_expense_yi']:.2f}亿（需解释资本化/无息占款）")
    # 融资成本率异常要求有息负债足够大，小分母会让比率失真（如 0.13 亿有息 → 38%）
    if (m["debt_ratio"] > RULES["debt_high"] and m["interest_debt_yi"] and m["interest_debt_yi"] > 5
            and m["financing_cost_pct"] is not None
            and m["financing_cost_pct"] > RULES["finance_cost_max"]):
        lev.append(f"负债率{m['debt_ratio']:.1f}%+融资成本{m['financing_cost_pct']:.1f}%")
    if lev:
        alerts.append("lev-alert")
        ev.extend(lev)

    # ③ 利润落袋：累计经营现金流为负；或净现比低于门槛
    if m["ocf_yi"] is not None and m["ocf_yi"] < 0:
        alerts.append("cash-alert")
        ev.append(f"累计经营现金流 {m['ocf_yi']:.2f}亿 为负")
    elif m["cash_ratio"] is not None and m["cash_ratio"] < RULES["cash_ratio_min"]:
        alerts.append("cash-alert")
        ev.append(f"净现比 {m['cash_ratio']:.2f} < {RULES['cash_ratio_min']}")

    # ④ 库存风险：存货增速显著快于营收；或存货快于营收且合同负债转负（无订单支撑）
    inv = m["inventory_yoy"]
    rev = m["revenue_yoy"]
    if rev is not None:
        gap = inv - rev
        # 订单覆盖豁免：合同负债增速 >= 存货增速的一半 → 视为有订单支撑的扩张备货，不判积压
        order_cover = (m["contract_liab_yoy"] is not None
                       and m["contract_liab_yoy"] >= inv * 0.5)
        if gap > RULES["inv_gap_pp"] and inv > RULES["inv_growth_min"] and not order_cover:
            alerts.append("inv-alert")
            ev.append(f"存货+{inv:.1f}% vs 营收{rev:+.1f}%（差{gap:+.1f}pct，合同负债未覆盖备货）")
        elif gap > 0 and m["contract_liab_yoy"] is not None and m["contract_liab_yoy"] < 0:
            alerts.append("inv-alert")
            ev.append(f"存货+{inv:.1f}%快于营收{rev:+.1f}%，合同负债{m['contract_liab_yoy']:+.1f}%")

    if not alerts:
        alerts = ["clean"]
        ev.append("四维均未触发（经验阈值，非投资评级）")
    return alerts, ev


def collect() -> list[dict]:
    annual = load_annual()
    out = []
    names = {}
    for p in sorted(ASSETS.glob("[0-9]*.md")):
        code = p.stem.split("-")[0]
        names[code] = p.stem.split("-", 1)[-1]
        q = load_quarter(code)
        m = compute(code, annual, q)
        alerts, ev = classify(m)
        m["name"] = names[code]
        m["alerts"] = alerts
        m["evidence"] = ev
        out.append(m)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true", help="输出完整明细 JSON")
    ap.add_argument("--code", help="只看单只")
    args = ap.parse_args()

    rows = collect()
    if args.code:
        rows = [r for r in rows if r["code"] == args.code]
        for r in rows:
            print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0

    cnt = Counter()
    for r in rows:
        cnt.update(r["alerts"])
    print(f"标的 {len(rows)} 只 · 报告期 {Counter(r['report_date'] for r in rows).most_common(1)[0]}")
    print("\n=== 标签分布（多标签，同一只可命中多个）===")
    for k in ("roe-alert", "lev-alert", "cash-alert", "inv-alert", "clean", "unrated"):
        print(f"  {k:12s} {cnt[k]:3d}  {ALERT_LABELS[k]}")
    print(f"\n  无alert(含clean) {sum(1 for r in rows if not any(a.endswith('-alert') for a in r['alerts']))}")

    if args.json:
        print("\n=== 明细 JSON ===")
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
