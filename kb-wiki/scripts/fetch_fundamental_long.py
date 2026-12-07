#!/usr/bin/env python3
"""拉取万华化学长周期单季财务 + 季末股价（基本面锚定建模用）。

数据源：
- 东财 F10 利润表 RPT_F10_FINANCE_GINCOME（107 期累计口径）→ 差分单季营收/营业成本/归母净利
  单季毛利率 = (单季营收 - 单季营业成本) / 单季营收 × 100
- 新浪日线 scale=240 datalen=5000 → 按季末取最后收盘

🚨 口径校验：差分出的 2021Q1-2026Q3 单季毛利率/净利，与 wiki/06-invest/04-meta/quarters/
   600309-single-quarter.csv 交叉核对（该CSV已是单季值），差异大则报警。

输出：wiki/06-invest/04-meta/price-model/fundamental-long.json
"""
from __future__ import annotations

import csv
import json
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "wiki/06-invest/04-meta/price-model/fundamental-long.csv"
CSV_REF = BASE / "wiki/06-invest/04-meta/quarters/600309-single-quarter.csv"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://emweb.securities.eastmoney.com/"}


def fetch_f10():
    url = ("https://datacenter.eastmoney.com/securities/api/data/v1/get?"
           "reportName=RPT_F10_FINANCE_GINCOME&columns=ALL&filter=(SECUCODE%3D%22600309.SH%22)"
           "&pageNumber=1&pageSize=200&sortTypes=-1&sortColumns=REPORT_DATE&source=HSF10&client=PC")
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30).read()
    d = json.loads(raw)
    rows = d["result"]["data"]
    out = []
    for r in rows:
        date = (r.get("REPORT_DATE") or "")[:10]
        if not date:
            continue
        y, m = int(date[:4]), int(date[5:7])
        q = (m - 1) // 3 + 1
        def num(k):
            v = r.get(k)
            return float(v) if isinstance(v, (int, float)) else None
        out.append({
            "quarter": f"{y}Q{q}", "report_date": date,
            "rev_cum": num("TOTAL_OPERATE_INCOME"), "cost_cum": num("OPERATE_COST"),
            "np_cum": num("PARENT_NETPROFIT"),
        })
    return out


def diff_single(cum_rows):
    """累计→单季：Q1直接取；Q2/Q3/Q4=本季累计-上季累计（严格同年）。"""
    byyear = {}
    for r in cum_rows:
        y, q = int(r["quarter"][:4]), int(r["quarter"][-1])
        byyear.setdefault(y, {})[q] = r
    out = []
    for y in sorted(byyear):
        for q in range(1, 5):
            r = byyear[y].get(q)
            if not r or r["rev_cum"] is None or r["cost_cum"] is None:
                continue
            if q == 1:
                rev, cost, np_ = r["rev_cum"], r["cost_cum"], r["np_cum"]
            else:
                prev = byyear[y].get(q - 1)
                if not prev or prev["rev_cum"] is None or prev["cost_cum"] is None:
                    continue
                rev = r["rev_cum"] - prev["rev_cum"]
                cost = r["cost_cum"] - prev["cost_cum"]
                np_ = (r["np_cum"] - prev["np_cum"]) if (r["np_cum"] is not None and prev["np_cum"] is not None) else None
            if rev <= 0:  # 累计差分异常
                continue
            gm = (rev - cost) / rev * 100
            out.append({"quarter": f"{y}Q{q}", "revenue_yi": round(rev / 1e8, 2),
                        "gm_pct": round(gm, 2), "np_yi": round(np_ / 1e8, 2) if np_ is not None else None})
    return out


def fetch_stock_quarter_end():
    u = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
         "CN_MarketData.getKLineData?symbol=sh600309&scale=240&ma=no&datalen=5000")
    raw = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30).read())
    byq = {}
    for b in raw:
        d = b["day"]
        y, m = int(d[:4]), int(d[5:7])
        q = (m - 1) // 3 + 1
        byq[f"{y}Q{q}"] = (d, float(b["close"]))  # 按日覆盖，最后一条即季末最后交易日
    return {k: {"date": v[0], "close": v[1]} for k, v in byq.items()}


def cross_check(single):
    ref = {}
    with open(CSV_REF, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                ref[r["quarter"]] = (float(r["gross_margin_pct"]), float(r["np_yi"]))
            except (ValueError, TypeError):
                pass
    diffs = []
    for r in single:
        if r["quarter"] in ref and r["np_yi"] is not None:
            gm_ref, np_ref = ref[r["quarter"]]
            diffs.append({"q": r["quarter"], "gm_calc": r["gm_pct"], "gm_ref": gm_ref,
                          "gm_diff": round(r["gm_pct"] - gm_ref, 2),
                          "np_calc": r["np_yi"], "np_ref": np_ref,
                          "np_diff": round(r["np_yi"] - np_ref, 2)})
    return diffs


def main():
    print("抓取 F10 累计财务...", flush=True)
    cum = fetch_f10()
    single = diff_single(cum)
    print(f"  累计期数 {len(cum)} → 单季 {len(single)} ({single[0]['quarter']}~{single[-1]['quarter']})")

    print("抓取新浪长日线转季末价...", flush=True)
    px = fetch_stock_quarter_end()
    print(f"  季末价 {len(px)} ({min(px)}~{max(px)})")

    diffs = cross_check(single)
    big = [d for d in diffs if abs(d["gm_diff"]) > 2 or abs(d["np_diff"]) > 3]
    print(f"  口径交叉校验 {len(diffs)} 季，偏差>阈值(毛利率2pp/净利3亿) {len(big)} 季")
    for d in big[:8]:
        print("   ⚠", d)

    # 合并落 CSV
    merged = []
    for r in single:
        p = px.get(r["quarter"])
        merged.append({**r, "px_date": p["date"] if p else "", "price_qend": p["close"] if p else ""})
    with open(OUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["quarter", "revenue_yi", "gm_pct", "np_yi", "px_date", "price_qend"])
        w.writeheader()
        for r in merged:
            w.writerow(r)
    print(f"落盘 {OUT} ({len(merged)} 季)")


if __name__ == "__main__":
    main()
