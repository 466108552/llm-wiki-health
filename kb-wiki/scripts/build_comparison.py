#!/usr/bin/env python3
"""比价四比计算（大盘 / 板块 / 行业位次 / 历年分位）：纯客观位次，不判方向。

守 R5：只输出「相对位次」这一客观事实，不推导"贵不贵""该不该买"，不写买卖建议。
守 R3：每个数值带单位 + 数据时点 + 来源接口。

四比口径：
  1. 和大盘比：个股 vs 沪深300 / 上证 / 创业板指 的 当日 / 近20日 / 近60日 / YTD 涨跌幅差
  2. 和板块比：个股当日涨幅 vs 所属东财行业板块涨幅 → 超额（pct）
  3. 和行业比：所属板块在当日全部行业板块按涨幅的排名（位次 + 总数）
  4. 和历年比：52 周最高/最低 + 当前价在区间分位 + 月线近 12 月变化

⚠️ 口径差异（须在页面标注，不可混用）：
  - 板块排名用**东财行业板块**（≈496 个），原比价页曾用**申万 124 行业** → 位次不可直接互相引用
  - PE：东财 f162 为动态 PE，与原页 20.83（疑 TTM）口径不同

数据来源：04-meta/quotes/（由 fetch_quotes.py 产出）+ 实时补取指数日K与板块排名。
产出：04-meta/comparison/{code}-comparison.json

用法：
  python3 scripts/build_comparison.py 002241
  python3 scripts/build_comparison.py 002241 300750
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    sys.exit("需要 requests：pip install requests")

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
QUOTES = INV / "04-meta" / "quotes"
OUT_DIR = INV / "04-meta" / "comparison"
CST = timezone(timedelta(hours=8))

HDR = {"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"}
HIST = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
PUSH = "https://push2.eastmoney.com/api/qt"
INDEXES = {"1.000300": "沪深300", "1.000001": "上证指数", "0.399006": "创业板指"}


def _get(url, params=None, timeout=20):
    r = requests.get(url, params=params, headers=HDR, timeout=timeout)
    r.raise_for_status()
    return r.json()


def load_daily(code: str) -> list[dict]:
    p = QUOTES / f"{code}-daily.csv"
    if not p.exists():
        sys.exit(f"缺少 {p}\n请先跑：python3 scripts/fetch_quotes.py {code}")
    with p.open(encoding="utf-8-sig") as f:
        return [{"date": r["date"], "close": float(r["close"]),
                 "high": float(r["high"]), "low": float(r["low"])} for r in csv.DictReader(f)]


def fetch_index_daily(secid: str, days=260) -> list[dict]:
    d = _get(HIST, {"secid": secid, "fields1": "f1,f2,f3", "fields2": "f51,f53",
                    "klt": 101, "fqt": 1, "end": "20500101", "lmt": days})
    out = []
    for line in ((d.get("data") or {}).get("klines") or []):
        p = line.split(",")
        if len(p) >= 2:
            out.append({"date": p[0], "close": float(p[1])})
    return out


def fetch_stock_sector(secid: str) -> dict:
    """个股所属行业板块（f127）与概念标签（f129）。"""
    x = (_get(f"{PUSH}/stock/get", {"secid": secid, "fields": "f57,f58,f127,f129"}).get("data") or {})
    return {"name": x.get("f58"), "industry": x.get("f127"), "concepts": x.get("f129")}


def fetch_sector_ranking() -> tuple[list[dict], int]:
    """东财行业板块按当日涨幅降序（全量）。"""
    d = _get(f"{PUSH}/clist/get", {
        "pn": 1, "pz": 500, "po": 1, "np": 1, "fltt": 2, "invt": 2,
        "fid": "f3", "fs": "m:90+t:2", "fields": "f12,f14,f3",
    })
    data = d.get("data") or {}
    rows = [{"code": x.get("f12"), "name": x.get("f14"), "pct": x.get("f3")}
            for x in (data.get("diff") or [])]
    return rows, data.get("total") or len(rows)


def pct_change(series: list[dict], n: int) -> float | None:
    """近 n 个交易日涨跌幅（%）。"""
    if len(series) <= n:
        return None
    a, b = series[-n - 1]["close"], series[-1]["close"]
    return round((b - a) / a * 100, 2)


def ytd(series: list[dict]) -> float | None:
    """年初至今日涨跌幅：取上一年最后一个交易日收盘为基准。"""
    if not series:
        return None
    last_year = series[-1]["date"][:4]
    base = next((r for r in reversed(series) if r["date"][:4] != last_year), None)
    if base is None:
        return None
    return round((series[-1]["close"] - base["close"]) / base["close"] * 100, 2)


def monthly_closes(series: list[dict], n=13) -> list[dict]:
    """每月最后一个交易日的收盘价。"""
    out = {}
    for r in series:
        out[r["date"][:7]] = {"month": r["date"][:7], "close": r["close"]}
    return sorted(out.values(), key=lambda x: x["month"])[-n:]


def build(code: str) -> dict:
    daily = load_daily(code)
    if len(daily) < 61:
        sys.exit(f"{code} 日K不足 61 根（当前 {len(daily)}），无法算 60 日比价")
    snap_path = QUOTES / f"{code}-snapshot.json"
    snap = json.loads(snap_path.read_text(encoding="utf-8")) if snap_path.exists() else {}
    secid = snap.get("secid") or f"0.{code}"

    stock = fetch_stock_sector(secid)
    idx_series = {name: fetch_index_daily(sid) for sid, name in INDEXES.items()}
    sector_rows, sector_total = fetch_sector_ranking()

    # 1) 和大盘比
    stock_pcts = {"当日": round((daily[-1]["close"] - daily[-2]["close"]) / daily[-2]["close"] * 100, 2),
                  "近20日": pct_change(daily, 20), "近60日": pct_change(daily, 60), "YTD": ytd(daily)}
    vs_index = {}
    for name, series in idx_series.items():
        if not series:
            continue
        idx_pcts = {"当日": round((series[-1]["close"] - series[-2]["close"]) / series[-2]["close"] * 100, 2),
                    "近20日": pct_change(series, 20), "近60日": pct_change(series, 60), "YTD": ytd(series)}
        vs_index[name] = {
            "index_pct": idx_pcts,
            "excess_pct": {k: (round(stock_pcts[k] - idx_pcts[k], 2)
                               if stock_pcts.get(k) is not None and idx_pcts.get(k) is not None else None)
                           for k in ("当日", "近20日", "近60日", "YTD")},
        }

    # 2) + 3) 和板块比 / 和行业比
    ind = stock.get("industry")
    rank, ind_pct, ind_code = None, None, None
    for i, row in enumerate(sector_rows, 1):
        if row["name"] == ind:
            rank, ind_pct, ind_code = i, row["pct"], row["code"]
            break
    vs_sector = {
        "industry": ind, "industry_code": ind_code,
        "industry_pct": ind_pct,
        "stock_pct": stock_pcts["当日"],
        "excess_pct": (round(stock_pcts["当日"] - ind_pct, 2)
                       if ind_pct is not None else None),
        "rank": rank, "total": sector_total,
        "rank_scope": "东财行业板块（≈496），非申万124，位次不可与原页混用",
    }

    # 4) 和历年比
    highs = max(r["high"] for r in daily)
    lows = min(r["low"] for r in daily)
    cur = daily[-1]["close"]
    pos = round((cur - lows) / (highs - lows) * 100, 1) if highs > lows else None
    months = monthly_closes(daily)
    history = {
        "window": f"{daily[0]['date']} ～ {daily[-1]['date']}（{len(daily)} 根）",
        "high": high_meta(highs, daily, "high"),
        "low": high_meta(lows, daily, "low"),
        "current": cur,
        "position_pct": pos,
        "monthly_closes": months[-3:],
        "monthly_change_pct": (round((months[-1]["close"] - months[-13]["close"]) / months[-13]["close"] * 100, 2)
                               if len(months) >= 13 else None),
    }

    return {
        "code": code, "name": stock.get("name") or snap.get("name"),
        "built_at": datetime.now(CST).isoformat(timespec="seconds"),
        "data_point": daily[-1]["date"],
        "units": "涨跌幅 % / 价格 元CNY",
        "vs_index": vs_index,
        "vs_sector": vs_sector,
        "vs_history": history,
        "stock_pct": stock_pcts,
        "snapshot": snap.get("snapshot", {}),
        "caveats": [
            "板块/行业位次为东财口径（≈496 个），原比价页曾用申万 124 行业 → 不可混用",
            "PE 口径：东财 f162 为动态 PE，与原页 20.83（疑 TTM）不同",
            "四比仅客观位次，不含估值判断与买卖建议（R1/R5）",
        ],
    }


def high_meta(value: float, daily: list[dict], field: str) -> dict:
    row = next(r for r in daily if r[field] == value)
    return {"value": value, "date": row["date"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="*", default=["002241"])
    args = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for code in args.codes:
        r = build(code)
        (OUT_DIR / f"{code}-comparison.json").write_text(
            json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[{code} {r['name']}] 快照 {r['data_point']}")
        print(f"  个股: {r['stock_pct']}")
        for name, v in r["vs_index"].items():
            print(f"  vs {name}: 超额 {v['excess_pct']}")
        s = r["vs_sector"]
        print(f"  板块 {s['industry']}: 板块 {s['industry_pct']}% / 个股 {s['stock_pct']}% → 超额 {s['excess_pct']}pct")
        print(f"  行业位次: {s['rank']}/{s['total']}")
        h = r["vs_history"]
        print(f"  历年: 高 {h['high']['value']}({h['high']['date']}) / 低 {h['low']['value']}({h['low']['date']}) "
              f"/ 当前 {h['current']} → 分位 {h['position_pct']}%")
        print(f"  → {OUT_DIR / f'{code}-comparison.json'}")


if __name__ == "__main__":
    main()
