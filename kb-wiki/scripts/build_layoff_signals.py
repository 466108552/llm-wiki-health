#!/usr/bin/env python3
"""用工收缩线索（裁员代理变量）——从年报「支付给职工的现金」算同比与用工剪刀差。

🚨 守界（先看这条再看代码）：
  PAY_STAFF_CASH = 现金流量表「支付给职工以及为职工支付的现金」，是**薪酬现金支出**，
  不等于员工人数。下降可能来自降薪、社保口径、合并范围变化，**不等于裁员**。
  本脚本只产出「用工收缩线索」，不认定裁员事实、不进排序、不硬否决（R1/R3/R6）。

数据源（均为东方财富一手接口，年报 12-31 口径，同报告期比较）：
  RPT_DMSK_FN_CASHFLOW  → PAY_STAFF_CASH（职工现金支出）
  RPT_F10_FINANCE_GINCOME → TOTAL_OPERATE_INCOME（营收）
  历史员工数知情人源均不可自动取：新浪/同花顺 F10 返回空、东财 F10 EMP_NUM 只有当前值，
  故**不臆造员工同比**，改用可机械复算的薪酬现金代理变量并在页面显式披露。

分级（事前写死，跑完不回头改）：
  S1 强收缩：职工现金同比 ≤ −10% 且营收同比 > 0（增收减人，最像人效优化）
  S2 收缩  ：职工现金同比 ≤ −10%；或 剪刀差 ≤ −20pp 且职工现金同比 < 0
  S3 观察  ：职工现金同比 < 0（但未达 S2）
  无信号   ：职工现金同比 ≥ 0；无两年年报 → 无数据

产物：04-meta/workforce/layoff-signals.{json,csv}
用法：
  python3 scripts/build_layoff_signals.py --limit 5    # 小样本试跑
  python3 scripts/build_layoff_signals.py --only 002241
  python3 scripts/build_layoff_signals.py              # 全量（断点续跑）
  python3 scripts/build_layoff_signals.py --force      # 强制重取
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from datetime import date
from pathlib import Path

import requests

from lib_sec import market

KB_ROOT = Path(__file__).resolve().parents[1]
WF = KB_ROOT / "wiki" / "06-invest" / "04-meta" / "workforce"
DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"
HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://emweb.securities.eastmoney.com/"}
SLEEP = 0.12

CASH_REPORT = "RPT_DMSK_FN_CASHFLOW"
INC_REPORT = "RPT_F10_FINANCE_GINCOME"


def get_json(params, retries=1):
    for i in range(retries + 1):
        try:
            r = requests.get(DC, params=params, headers=HDR, timeout=20)
            r.raise_for_status()
            d = r.json()
            if not d.get("success"):
                return None
            return (d.get("result") or {}).get("data") or []
        except Exception:
            if i == retries:
                return None
            time.sleep(0.4)
    return None


def annual_series(rows, field):
    """{年: 值}，仅年报（12-31），正值。"""
    out = {}
    for r in rows or []:
        d = (r.get("REPORT_DATE") or "")[:10]
        if not d.endswith("-12-31"):
            continue
        v = r.get(field)
        if isinstance(v, (int, float)) and v > 0:
            out[d[:4]] = float(v)
    return out


def yoy(series):
    ys = sorted(series, reverse=True)
    if len(ys) < 2:
        return None, None, None
    y1, y0 = ys[0], ys[1]
    return (series[y1] / series[y0] - 1) * 100, y1, y0


def level_of(staff_yoy, revenue_yoy):
    if staff_yoy is None:
        return "无数据", None
    sc = staff_yoy - revenue_yoy if revenue_yoy is not None else None
    if staff_yoy <= -10 and revenue_yoy is not None and revenue_yoy > 0:
        return "S1", sc
    if staff_yoy <= -10:
        return "S2", sc
    if sc is not None and sc <= -20 and staff_yoy < 0:
        return "S2", sc
    if staff_yoy < 0:
        return "S3", sc
    return "无信号", sc


def build_row(code, name):
    try:
        secucode = f"{code}.{market(code)}"
    except Exception as e:
        return {"code": code, "name": name, "level": "无数据", "status": f"代码非法:{e}"}

    cash = get_json({"reportName": CASH_REPORT, "columns": "ALL",
                     "filter": f'(SECUCODE="{secucode}")', "pageNumber": 1,
                     "pageSize": 40, "sortColumns": "REPORT_DATE", "sortTypes": -1})
    time.sleep(SLEEP)
    inc = get_json({"reportName": INC_REPORT, "columns": "ALL",
                    "filter": f'(SECUCODE="{secucode}")', "pageNumber": 1,
                    "pageSize": 40, "sortColumns": "REPORT_DATE", "sortTypes": -1})
    time.sleep(SLEEP)

    cs = annual_series(cash, "PAY_STAFF_CASH")
    rs = annual_series(inc, "TOTAL_OPERATE_INCOME")
    sy, y1, y0 = yoy(cs)
    ry, _, _ = yoy(rs)
    lvl, sc = level_of(sy, ry)

    return {
        "code": code, "name": name, "level": lvl,
        "staff_yoy_pct": None if sy is None else round(sy, 2),
        "revenue_yoy_pct": None if ry is None else round(ry, 2),
        "scissors_pp": None if sc is None else round(sc, 2),
        "years": [y1, y0] if y1 else [],
        "staff_cash_yi": {y: round(v / 1e8, 2) for y, v in cs.items() if y in (y1, y0)},
        "revenue_yi": {y: round(v / 1e8, 2) for y, v in rs.items() if y in (y1, y0)},
        "status": "自动(一手接口/年报口径)",
        "caveat": "薪酬现金支出代理变量，非员工人数；下降不等于裁员",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="只跑指定代码")
    ap.add_argument("--limit", type=int, help="只跑前 N 只（试跑用）")
    ap.add_argument("--force", action="store_true", help="强制重取，忽略已有结果")
    args = ap.parse_args()

    src = WF / "workforce.csv"
    with src.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    targets = [{"code": r["code"], "name": r.get("name") or ""} for r in rows if r.get("code")]
    if args.only:
        want = set(args.only)
        targets = [t for t in targets if t["code"] in want]
    if args.limit:
        targets = targets[:args.limit]

    out_json = WF / "layoff-signals.json"
    old = {}
    if out_json.exists() and not args.force:
        try:
            old = json.loads(out_json.read_text(encoding="utf-8")).get("codes") or {}
        except Exception:
            old = {}
    todo = [t for t in targets if args.force or t["code"] not in old]

    for i, t in enumerate(todo, 1):
        r = build_row(t["code"], t["name"])
        old[t["code"]] = r
        print(f"[{i}/{len(todo)}] {r['code']} {r['name']:<8} {r['level']:<5} "
              f"职工现金同比={r.get('staff_yoy_pct')}% 营收同比={r.get('revenue_yoy_pct')}% "
              f"剪刀差={r.get('scissors_pp')}pp {r.get('years')}")

    from collections import Counter
    cnt = Counter(v.get("level") for v in old.values())
    meta = {
        "built_at": str(date.today()),
        "universe": len(targets), "covered": len(old),
        "levels": dict(cnt),
        "sources": {
            "职工现金": f"{DC} → {CASH_REPORT}.PAY_STAFF_CASH",
            "营收": f"{DC} → {INC_REPORT}.TOTAL_OPERATE_INCOME",
        },
        "rules": {
            "period": "年报12-31，同报告期比较；取最近两个完整年报",
            "S1": "职工现金同比≤-10% 且营收同比>0（增收减人）",
            "S2": "职工现金同比≤-10%；或剪刀差≤-20pp且职工现金同比<0",
            "S3": "职工现金同比<0 但未达 S2",
            "none": "职工现金同比≥0 / 无两年年报",
        },
        "scope": "只用薪酬现金代理变量，不认定裁员、不进排序、不做硬否决（R1/R3/R6）",
        "limitations": [
            "PAY_STAFF_CASH 含薪资/社保等，不等于员工人数；降薪也会造成下降",
            "合并范围变化、会计政策变更会污染同比，须人工回溯年报附注",
            "年报滞后：当前最近完整年报为上一年度，非实时裁员信号",
            "历史员工数无可靠自动源（新浪/同花顺返回空、东财F10只有当前值），不臆造员工同比",
        ],
    }
    WF.mkdir(parents=True, exist_ok=True)
    (WF / "layoff-signals.json").write_text(
        json.dumps({"meta": meta, "codes": old}, ensure_ascii=False, indent=1), encoding="utf-8")

    cols = ["code", "name", "level", "staff_yoy_pct", "revenue_yoy_pct", "scissors_pp",
            "years", "status", "caveat"]
    with (WF / "layoff-signals.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for code in sorted(old):
            r = {**old[code]}
            r["years"] = "/".join(r.get("years") or [])
            w.writerow(r)
    print(f"\n写入 {WF/'layoff-signals.json'} / layoff-signals.csv；"
          f"本次 {len(todo)}，累计 {len(old)} 只；分级 {dict(cnt)}")


if __name__ == "__main__":
    main()
