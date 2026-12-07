#!/usr/bin/env python3
"""万华化学(600309) 汇率传导链：取数落盘。

数据边界（红线：不臆造、口径写清）：
1. 汇率序列：ECB 参考汇率（frankfurter.app 公开 API，无 key），USD/CNY + EUR/CNY 日度，
   覆盖 2022-12-30 起。这是 ECB 每日参考价，非在岸收盘价，但方向/季度变动可用于传导分析。
2. 财务费用拆解：东财 F10 利润表接口（RPT_F10_FINANCE_GINCOME），40 期累计口径。
   汇兑及手续费净额代理 = 财务费用 − 利息费用 + 利息收入。
   ⚠️ 这是代理口径（含手续费/其他），不是财报附注的"汇兑损益"原值；
      已用 2025H1→2026H1 同比恶化 7.99 亿交叉校验 E18 锚点（约 8 亿），吻合。
3. 海外收入占比 47.4%（2025）/ 47.77%（2026H1）为核实常量（来源见脚本内 SOURCES），
   只做收入折算效应的量级说明，不臆造季度序列。
4. 累计口径差分：Q1/H1/Q3/年报分别累计 1/2/3/4 季，差分成单季；年报-Q3累计=Q4单季。

用法：
    python3 scripts/fetch_fx_panel.py
    python3 scripts/fetch_fx_panel.py --offline   # 不联网，只校验已有文件
"""
from __future__ import annotations

import argparse
import json
import urllib.request
from datetime import date
from pathlib import Path

OUT = Path("wiki/06-invest/04-meta/triad")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Referer": "https://emweb.securities.eastmoney.com/"}

SOURCES = {
    "fx": "ECB 参考汇率 via frankfurter.app（/2023-01-01..{today}?from=USD&to=CNY,EUR）；日度，无 key，公开可复现",
    "finance": "东方财富 F10 利润表 RPT_F10_FINANCE_GINCOME（SECUCODE=600309.SH）；FINANCE_EXPENSE / FE_INTEREST_EXPENSE / FE_INTEREST_INCOME，累计口径",
    "overseas": "2025年报海外收入 963.21 亿 / 占比 47.4%（上海证券报可视化年报、腾讯新闻 2026-04-27）；2026H1 境外 570.00 亿 / 47.77%（2026中报主营构成）",
    "anchor": "E18 锚点：2026H1 汇兑损益较上年同期减少约 8 亿税前收益（已核实财务费用 14.25 亿/+138.3%，由 -5.71 亿收益转 +2.23 亿损失）",
}

# 海外收入核实常量（只作量级说明，不臆造季度序列）
OVERSEAS = {
    "2025": {"revenue_yi": 2032.35, "overseas_yi": 963.21, "overseas_pct": 47.39, "period": "2025年报"},
    "2026H1": {"revenue_yi": 1193.16, "overseas_yi": 570.00, "overseas_pct": 47.77, "period": "2026中报"},
}


def get_json(url: str, timeout: int = 20) -> dict:
    req = urllib.request.Request(url, headers=UA)
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def fetch_fx() -> dict:
    """ECB 日度参考汇率：USD/CNY + EUR/CNY。"""
    today = date.today().isoformat()
    url = f"https://api.frankfurter.app/2023-01-01..{today}?from=USD&to=CNY,EUR"
    d = get_json(url)
    rates = d["rates"]
    usd_cny = {k: v["CNY"] for k, v in sorted(rates.items()) if "CNY" in v}
    # EUR/CNY 用 EUR→USD→CNY 交叉（frankfurter 的 EUR 是兑 USD 的报价，需乘 USD/CNY）
    eur_usd = {k: v["EUR"] for k, v in sorted(rates.items()) if "EUR" in v}  # 1 USD = ? EUR
    eur_cny = {k: (1.0 / eur_usd[k]) * usd_cny[k] for k in usd_cndy_keys(usd_cny, eur_usd)}
    return {"usd_cny": usd_cny, "eur_cny": eur_cny, "source": SOURCES["fx"]}


def usd_cndy_keys(usd_cny: dict, eur_usd: dict) -> list:
    """两序列共有日期。"""
    return sorted(set(usd_cny) & set(eur_usd))


def fetch_finance() -> list[dict]:
    """东财 F10 利润表累计口径，40 期。"""
    url = ("https://datacenter.eastmoney.com/securities/api/data/v1/get?"
           "reportName=RPT_F10_FINANCE_GINCOME&columns=ALL&filter=(SECUCODE%3D%22600309.SH%22)"
           "&pageSize=40&pageNumber=1&sortTypes=-1&sortColumns=REPORT_DATE")
    d = get_json(url)
    rows = (d.get("result") or {}).get("data") or []
    out = []
    for x in rows:
        dt = x.get("REPORT_DATE", "")[:10]
        if not dt:
            continue
        f = x.get("FINANCE_EXPENSE")
        ie = x.get("FE_INTEREST_EXPENSE")
        ii = x.get("FE_INTEREST_INCOME")
        if f is None or ie is None or ii is None:
            continue
        out.append({
            "date": dt,
            "finance_expense_yi": round(f / 1e8, 4),
            "interest_expense_yi": round(ie / 1e8, 4),
            "interest_income_yi": round(ii / 1e8, 4),
            "fx_proxy_yi": round((f - ie + ii) / 1e8, 4),  # 正=净支出(汇兑损失方向)；负=净收益
            "revenue_yi": round((x.get("TOTAL_OPERATE_INCOME") or 0) / 1e8, 4),
            "fairvalue_yi": round((x.get("FAIRVALUE_CHANGE_INCOME") or 0) / 1e8, 4),
        })
    return sorted(out, key=lambda r: r["date"])


def to_quarter(daily: dict) -> dict:
    """日度汇率 → 季度：均价 / 季末 / 季初 / 季度变动率(%)。"""
    from collections import defaultdict
    byq: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for dt, v in daily.items():
        y, m = int(dt[:4]), int(dt[5:7])
        q = (m - 1) // 3 + 1
        byq[f"{y}Q{q}"].append((dt, v))
    out = {}
    for q, arr in sorted(byq.items()):
        vals = [v for _, v in arr]
        out[q] = {
            "mean": round(sum(vals) / len(vals), 4),
            "start": round(vals[0], 4),
            "end": round(vals[-1], 4),
            "qoq_pct": round((vals[-1] / vals[0] - 1) * 100, 3),
            "days": len(vals),
        }
    return out


def to_single_quarter(cum: list[dict]) -> dict[str, dict]:
    """累计口径 → 单季差分。累计序列按报告期 Q1/H1/Q3/Q4。"""
    def key(dt: str) -> str | None:
        y, m = int(dt[:4]), int(dt[5:7])
        return {3: "Q1", 6: "Q2", 9: "Q3", 12: "Q4"}.get(m)

    # 按年分组，累计值差分
    byyear: dict[int, dict] = {}
    for r in cum:
        y = int(r["date"][:4]); q = key(r["date"])
        if q:
            byyear.setdefault(y, {})[q] = r
    out: dict[str, dict] = {}
    fields = ["finance_expense_yi", "interest_expense_yi", "interest_income_yi", "fx_proxy_yi", "revenue_yi", "fairvalue_yi"]
    for y, qs in sorted(byyear.items()):
        prev: dict[str, float] | None = None
        for q in ["Q1", "Q2", "Q3", "Q4"]:
            r = qs.get(q)
            if not r:
                continue
            cur = {f: r[f] for f in fields}
            single = {}
            for f in fields:
                # Q1 本身就是单季；Q2/H1-Q1；Q3=Q3累计-Q2累计；Q4=年报-Q3累计
                single[f] = round(cur[f] - (prev[f] if prev else 0.0), 4)
            single["cum_revenue_yi"] = cur["revenue_yi"]
            out[f"{y}{q}"] = single
            prev = cur
    return out


def validate_anchor(single: dict) -> dict:
    """交叉校验 E18 锚点：2025H1 vs 2026H1 汇兑代理同比恶化约 8 亿。"""
    def h1(y: int) -> float | None:
        a, b = single.get(f"{y}Q1"), single.get(f"{y}Q2")
        if a and b:
            return round(a["fx_proxy_yi"] + b["fx_proxy_yi"], 4)
        return None
    h25, h26 = h1(2025), h1(2026)
    diff = round(h26 - h25, 4) if (h25 is not None and h26 is not None) else None
    return {
        "fx_proxy_2025H1_yi": h25,
        "fx_proxy_2026H1_yi": h26,
        "yoy_change_yi": diff,
        "e18_anchor_yi": 8.0,
        "match": abs(abs(diff) - 8.0) <= 1.0 if diff is not None else False,
        "note": "代理=财务费用−利息费用+利息收入，含手续费/其他；锚点为 E18 已核实的 2026H1 汇兑损益同比减少约 8 亿税前收益。代理与锚点吻合仅说明方向/量级可用，不等于财报附注原值。",
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="不联网，只校验已有文件")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "fx_panel.json"

    if args.offline:
        if not path.exists():
            raise SystemExit(f"离线模式但文件不存在：{path}")
        print(f"离线校验：{path} 已存在，{path.stat().st_size} 字节")
        return

    print("抓取 ECB 汇率(USD/CNY, EUR/CNY)...", flush=True)
    fx = fetch_fx()
    print(f"  USD/CNY {len(fx['usd_cny'])} 日  {min(fx['usd_cny'])} → {max(fx['usd_cny'])}", flush=True)

    print("抓取东财 F10 财务费用拆解...", flush=True)
    cum = fetch_finance()
    print(f"  {len(cum)} 期累计  {cum[0]['date']} → {cum[-1]['date']}", flush=True)

    single = to_single_quarter(cum)
    anchor = validate_anchor(single)
    print(f"  汇兑代理 2025H1={anchor['fx_proxy_2025H1_yi']} → 2026H1={anchor['fx_proxy_2026H1_yi']} "
          f"同比变化={anchor['yoy_change_yi']} 亿  锚点匹配={anchor['match']}", flush=True)

    panel = {
        "meta": {
            "generated": date.today().isoformat(),
            "boundary": "汇兑损益用代理口径（财务费用−利息费用+利息收入），非财报附注原值；ECB 为参考汇率非在岸收盘；海外收入占比为核实常量不臆造季度序列。",
            "sources": SOURCES,
        },
        "fx_daily": {"usd_cny": fx["usd_cny"], "eur_cny": fx["eur_cny"]},
        "fx_quarterly": {"usd_cny": to_quarter(fx["usd_cny"]), "eur_cny": to_quarter(fx["eur_cny"])},
        "finance_cumulative": cum,
        "finance_single_quarter": single,
        "overseas": OVERSEAS,
        "anchor_validation": anchor,
    }
    path.write_text(json.dumps(panel, ensure_ascii=False), encoding="utf-8")
    print(f"落盘 {path}  {path.stat().st_size} 字节", flush=True)


if __name__ == "__main__":
    main()
