#!/usr/bin/env python3
"""年度财务序列（10+ 年）：把歌尔页「十年财务序列」那一节变成可复现的脚本。

为什么要有这一步
    歌尔页的 2016–2025 十年表是**人工翻年报摘要 PDF 拼出来的**（12 个来源 ID、逐格核对）。
    这套人工流程复制不到 80 只标的上——一只要半小时，且换人就会错行。
    而十年序列恰恰是判断「当期是不是异常」的唯一底座：
      歌尔 2025 归母 +47.85% 看着强，放进十年序列才发现扣非/归母 37.6% 是十年最低；
      万华 2026 前三季归母 +70.99% 看着强，放进序列才看得出 2021 峰值是 246 亿、现在才回到 156 亿。
    没有底座，「同比」只是一个孤零零的百分数。

数据源（全为东财 F10 转述的**定期报告原始科目**，非二手计算值）
    RPT_F10_FINANCE_MAINFINADATA  主要指标 年报：营收 / 归母 / 扣非 / ROE(加权) / 毛利率 / 净利率 / 资产负债率 / EPS
    RPT_F10_FINANCE_GCASHFLOW     现金流量表 年报：经营现金流净额 / 购建长期资产（扩张强度）
    RPT_F10_FINANCE_GINCOME       利润表 年报：研发费用

口径（引用时必须一起给）
    1. 只取 REPORT_TYPE="年报" 的 12-31 行，**不含半年/季度**，与「年度可比」逐格对齐。
    2. 金额统一折算亿元（原文单位元，÷1e8）；比率为接口原值（%）。
    3. ROE 为加权口径；毛利率/净利率为销售毛利率/销售净利率。
    4. 研发费用是**利润表科目**，与年报「研发投入」（含资本化）不是同一口径，不可混引。
    5. 派生三件套（净现比 / 扣非占比 / 非经常占比）按定义算，保留原始两位小数相除，
       不做「先四舍五入再相除」——那会把 ±0.01 的差放大成 0.5pct。

用法
    python3 scripts/fetch_annual_series.py 600309 002273 600893
    python3 scripts/fetch_annual_series.py 002241 --years 10     # 拿歌尔做回归自检

产出（04-meta/financials/，AI R/W 数据层）
    {code}-annual.csv    逐年的营收/利润/现金流/研发/比率 + 派生指标
    _annual_manifest.json 取数时间、接口、字段映射、口径
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lib_sec import secucode  # noqa: E402

INV = Path(__file__).resolve().parent.parent / "wiki" / "06-invest"
OUT = INV / "04-meta" / "financials"
CST = timezone(timedelta(hours=8))
API = "https://datacenter-web.eastmoney.com/api/data/v1/get"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://emweb.securities.eastmoney.com/"}

# (输出列名, 接口字段, 缩放, 单位)
MAIN_COLS = [
    ("revenue_yi", "TOTALOPERATEREVE", 1e8, "亿元"),
    ("net_profit_yi", "PARENTNETPROFIT", 1e8, "亿元"),
    ("deduct_np_yi", "KCFJCXSYJLR", 1e8, "亿元"),
    ("roe_weighted_pct", "ROEJQ", 1, "%"),
    ("gross_margin_pct", "XSMLL", 1, "%"),
    ("net_margin_pct", "XSJLL", 1, "%"),
    ("debt_ratio_pct", "ZCFZL", 1, "%"),
    ("eps_yuan", "EPSJB", 1, "元/股"),
]
CF_COLS = [("ocf_yi", "NETCASH_OPERATE", 1e8, "亿元"),
           ("capex_yi", "CONSTRUCT_LONG_ASSET", 1e8, "亿元")]
INC_COLS = [("rd_expense_yi", "RESEARCH_EXPENSE", 1e8, "亿元")]


def _get(report: str, code: str, page_size: int = 40) -> list[dict]:
    """取一只标的的年报行。失败重试 3 次——东财偶发 502，不重试会把网络抖动写成「无数据」。"""
    p = {
        "reportName": report, "columns": "ALL",
        "filter": f'(SECUCODE="{secucode(code)}")(REPORT_TYPE="年报")',
        "pageNumber": "1", "pageSize": str(page_size),
        "sortColumns": "REPORT_DATE", "sortTypes": "-1",
        "source": "HSF10", "client": "PC",
    }
    url = API + "?" + urllib.parse.urlencode(p)
    last = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            d = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
            if not d.get("success"):
                raise RuntimeError(d.get("message") or "接口 success=false")
            return ((d.get("result") or {}).get("data")) or []
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (i + 1))
    raise RuntimeError(f"{report} 取数失败（重试 3 次）：{last}")


def _num(v, scale=1):
    if v is None:
        return None
    try:
        return round(float(v) / scale, 4)
    except (TypeError, ValueError):
        return None


def build(code: str, years: int) -> list[dict]:
    main = {r["REPORT_DATE"][:4]: r for r in _get("RPT_F10_FINANCE_MAINFINADATA", code)}
    cf = {r["REPORT_DATE"][:4]: r for r in _get("RPT_F10_FINANCE_GCASHFLOW", code)}
    inc = {r["REPORT_DATE"][:4]: r for r in _get("RPT_F10_FINANCE_GINCOME", code)}

    y_from = datetime.now(CST).year - years
    years_sorted = sorted(y for y in main if int(y) > y_from)
    rows: list[dict] = []
    for y in years_sorted:
        r = {"code": code, "year": int(y), "report_date": f"{y}-12-31"}
        for col, key, scale, _u in MAIN_COLS:
            r[col] = _num(main[y].get(key), scale)
        for col, key, scale, _u in CF_COLS:
            r[col] = _num((cf.get(y) or {}).get(key), scale)
        for col, key, scale, _u in INC_COLS:
            r[col] = _num((inc.get(y) or {}).get(key), scale)

        # 派生三件套：只有分子分母都在才算，缺一个就留 None，不做插补
        np_, dnp, ocf = r.get("net_profit_yi"), r.get("deduct_np_yi"), r.get("ocf_yi")
        r["deduct_ratio_pct"] = round(dnp / np_ * 100, 2) if np_ and dnp is not None else None
        r["nonrecurring_ratio_pct"] = round(100 - r["deduct_ratio_pct"], 2) if r.get("deduct_ratio_pct") is not None else None
        r["cash_to_profit"] = round(ocf / np_, 2) if np_ and ocf is not None else None
        r["rd_ratio_pct"] = (round(r["rd_expense_yi"] / r["revenue_yi"] * 100, 2)
                             if r.get("rd_expense_yi") and r.get("revenue_yi") else None)
        r["capex_to_ocf_pct"] = (round(r["capex_yi"] / ocf * 100, 2)
                                 if r.get("capex_yi") is not None and ocf else None)
        rows.append(r)
    return rows


def write_merge(rows: list[dict]) -> Path:
    """按键合并写：多标的共用一张 annual.csv，整体重写会覆盖别家的历史。

    幂等性坑（已修）：`build()` 里 year 是 int，从 CSV 读回来是 str，
    而主键比较用 `(code, year)` 原值 → int 永远不等于 str，旧行一条都剔不掉，
    **重跑一次同一批标的，行数就翻一倍**（实测 600312 从 10 行变 20 行）。
    这种 bug 不会报错、不会崩，只会让人以为「数据变多了」。
    """
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / "annual.csv"
    old: list[dict] = []
    if p.exists():
        with p.open(encoding="utf-8-sig") as f:
            old = list(csv.DictReader(f))
    for r in rows:                       # 统一成 str，与 CSV 读回的类型对齐
        r["year"] = str(r["year"])
    keys = {(r["code"], r["year"]) for r in rows}
    kept = [r for r in old if (r.get("code"), r.get("year")) not in keys]
    # 双保险：按主键去重，后出现的（本次行）优先
    dedup: dict[tuple[str, str], dict] = {}
    for r in kept + rows:
        dedup[(r.get("code") or "", str(r.get("year") or ""))] = r
    merged = sorted(dedup.values(), key=lambda r: (r.get("code") or "", int(r.get("year") or 0)))
    cols = list(rows[0].keys())
    with p.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(merged)
    return p


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", help="6 位代码；缺省读 universe 的 T1")
    ap.add_argument("--years", type=int, default=11, help="回溯年数，默认 11（含当年=10 个完整年度）")
    args = ap.parse_args()

    codes = args.codes
    if not codes:
        uni = INV / "04-meta" / "universe" / "universe.csv"
        with uni.open(encoding="utf-8-sig") as f:
            codes = sorted({r["code"] for r in csv.DictReader(f)
                            if r["tier"] == "T1" and r["non_a"] == "False"})

    all_rows: list[dict] = []
    for i, code in enumerate(codes, 1):
        try:
            rows = build(code, args.years)
        except Exception as e:  # noqa: BLE001
            print(f"[{i}/{len(codes)}] {code} ✗ {e}")
            continue
        all_rows.extend(rows)
        first, last = rows[0], rows[-1]
        print(f"[{i}/{len(codes)}] {code} {len(rows)} 年（{first['year']}–{last['year']}）"
              f"｜最新营收 {last['revenue_yi']} 亿 / 归母 {last['net_profit_yi']} 亿"
              f"｜扣非占比 {last['deduct_ratio_pct']}% / 净现比 {last['cash_to_profit']}")

    if not all_rows:
        sys.exit("无数据")
    p = write_merge(all_rows)
    (OUT / "_annual_manifest.json").write_text(json.dumps({
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
        "api": [API + "（RPT_F10_FINANCE_MAINFINADATA / GCASHFLOW / GINCOME，REPORT_TYPE=年报）"],
        "columns": {c: f"{k} ÷ {int(s) if s > 1 else 1}{'（' + u + '）' if u else ''}"
                    for c, k, s, u in MAIN_COLS + CF_COLS + INC_COLS},
        "derived": {
            "deduct_ratio_pct": "扣非 ÷ 归母 × 100",
            "nonrecurring_ratio_pct": "100 − 扣非占比",
            "cash_to_profit": "经营现金流净额 ÷ 归母（净现比）",
            "rd_ratio_pct": "研发费用 ÷ 营收 × 100",
            "capex_to_ocf_pct": "购建长期资产 ÷ 经营现金流 × 100（扩张强度）",
        },
        "caveat": "研发费用为利润表科目，与年报「研发投入」（含资本化）口径不同；ROE 为加权口径",
        "compliance": "R3 每列带单位与年度；R5 只登记已披露年度数据，不预测",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n完成 → {p}")


if __name__ == "__main__":
    main()
