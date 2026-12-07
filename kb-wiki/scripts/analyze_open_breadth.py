#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开盘首根横截面广度：大盘 5min 的独占信息（描述器，非预测器）。

回答「大盘第一根 5min 能做什么」：单股 4000 日 open/close 序列没有
「同一时刻其他股票在做什么」，指数首根的横截面同号率是独占信息。

口径（无前视）：
  am1   = 09:35收 / 09:35开 − 1        首根方向（0.01% 阈值）
  fw    = 15:00收 / 09:35收 − 1        日内剩余（去掉首根，避免成分重叠）
  gap   = 09:35开 / 前收 − 1           隔夜竞价（日线 raw）
  同号率 = 个股 am1 与指数 am1 同号占比（|am1|>0.01% 的个股）
  量比   = 当日首根量 / 前 10 日首根均量

检验：
  A 同号率基线（集体定价是否存在）
  B 指数首根 → 自身日内剩余（是否延续）
  C 个股首根超额 → 个股日内剩余（逐日 Rank IC）
  D 首根量比高低 → 同号率（量能辨别力）
  E 隔夜 gap → 首根方向（确认还是修正竞价）
  F 开盘广度 → 指数日内剩余（广度择时是否成立）

用法：python3 scripts/analyze_open_breadth.py [--json]
输出：04-meta/opening-behavior/open-breadth-analysis.json
"""
import csv
import json
import math
import statistics as st
import sys
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
META = KB / "wiki" / "06-invest" / "04-meta"
INDEXES = ("000001", "399001")
EPS = 0.01


def pct(a, b):
    return (a / b - 1) * 100


def corr(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sx = sum((a - mx) ** 2 for a in x) ** 0.5
    sy = sum((b - my) ** 2 for b in y) ** 0.5
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy) if sx and sy else None


def ranks(x):
    order = sorted(range(len(x)), key=lambda i: x[i])
    r = [0] * len(x)
    for k, i in enumerate(order):
        r[i] = k + 1
    return r


def load_m5(path):
    by = {}
    with path.open(encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            by.setdefault(r["dt"][:10], {})[r["dt"][11:]] = r
    return by


def bar(day, t):
    r = day.get(t)
    if not r:
        return None
    return {"o": float(r["open"]), "c": float(r["close"]),
            "h": float(r["high"]), "l": float(r["low"]),
            "v": float(r["volume_lots"])}


def build_rows():
    idx = {c: load_m5(META / "indexes" / f"{c}-m5.csv") for c in INDEXES}
    common = sorted(set(idx[INDEXES[0]]) & set(idx[INDEXES[1]]))
    stocks = {}
    for p in sorted((META / "quotes").glob("*-m5.csv")):
        c = p.stem.replace("-m5", "")
        if c not in INDEXES:
            stocks[c] = load_m5(p)
    raw = {}
    for c in INDEXES:
        rr = json.loads((META / "price-model" / f"{c}-daily-2010-raw.json").read_text())["rows"]
        raw[c] = {rr[i]["date"]: rr[i - 1]["close"] for i in range(1, len(rr))}
    rows = []
    for d in common:
        bm = {}
        for c in INDEXES:
            b, e = bar(idx[c][d], "09:35"), bar(idx[c][d], "15:00")
            if not (b and e):
                continue
            gap = pct(b["o"], raw[c][d]) if d in raw[c] else None
            bm[c] = {"am1": pct(b["c"], b["o"]), "fw": pct(e["c"], b["c"]),
                     "v": b["v"], "gap": gap}
        one = []
        for bd in stocks.values():
            if d not in bd:
                continue
            b, e = bar(bd[d], "09:35"), bar(bd[d], "15:00")
            if b and e:
                one.append({"am1": pct(b["c"], b["o"]), "fw": pct(e["c"], b["c"])})
        rows.append({"d": d, "bm": bm, "stocks": one})
    return rows


def rate_of(day, stocks):
    s = [x for x in stocks if abs(x["am1"]) > EPS]
    if len(s) < 20 or abs(day["am1"]) < EPS:
        return None
    return sum(1 for x in s if x["am1"] * day["am1"] > 0) / len(s)


def analyze_index(rows, c, i):
    A, Bf = [], []
    for r in rows:
        m = r["bm"].get(c)
        if not m:
            continue
        rate = rate_of(m, r["stocks"])
        if rate is not None:
            A.append(rate)
        Bf.append((m["am1"], m["fw"]))
    C = []
    for r in rows:
        m = r["bm"].get(c)
        if not m or len(r["stocks"]) < 20:
            continue
        ex = [x["am1"] - m["am1"] for x in r["stocks"]]
        fw = [x["fw"] for x in r["stocks"]]
        ic = corr(ranks(ex), ranks(fw))
        if ic is not None:
            C.append(ic)
    cmean = st.mean(C)
    ct = cmean / (st.stdev(C) / math.sqrt(len(C)))
    hi, lo = [], []
    for k in range(10, len(rows)):
        m = rows[k]["bm"].get(c)
        if not m:
            continue
        rate = rate_of(m, rows[k]["stocks"])
        hist = [rows[j]["bm"][c]["v"] for j in range(k - 10, k) if c in rows[j]["bm"]]
        if rate is None or len(hist) < 10:
            continue
        (hi if m["v"] / st.mean(hist) >= 1 else lo).append(rate)
    conf = rev = 0
    gc, ga, gf = [], [], []
    for r in rows:
        m = r["bm"].get(c)
        if not m or m["gap"] is None or abs(m["gap"]) < 0.05 or abs(m["am1"]) < EPS:
            continue
        gc.append(m["gap"])
        ga.append(m["am1"])
        gf.append(m["fw"])
        if m["gap"] * m["am1"] > 0:
            conf += 1
        else:
            rev += 1
    rates, fws = [], []
    for r in rows:
        m = r["bm"].get(c)
        if not m:
            continue
        rate = rate_of(m, r["stocks"])
        if rate is not None:
            rates.append(rate)
            fws.append(m["fw"])
    return {
        "symbol": c,
        "n_days": len(Bf),
        "n_stocks_avg": round(st.mean(len(r["stocks"]) for r in rows), 1),
        "span": [min(r["d"] for r in rows), max(r["d"] for r in rows)],
        "A_same_sign_mean": round(st.mean(A), 4),
        "A_same_sign_median": round(st.median(A), 4),
        "A_days_gt_half": sum(1 for x in A if x > 0.5),
        "A_range": [round(min(A), 4), round(max(A), 4)],
        "B_corr_am1_fw": round(corr([x[0] for x in Bf], [x[1] for x in Bf]), 4),
        "B_same_sign_rate": round(sum(1 for a, f in Bf if a * f > 0) / len(Bf), 4),
        "C_rank_ic_mean": round(cmean, 4),
        "C_rank_ic_std": round(st.stdev(C), 4),
        "C_t": round(ct, 2),
        "C_days_pos": sum(1 for x in C if x > 0),
        "D_hi_vol_rate": round(st.mean(hi), 4),
        "D_hi_n": len(hi),
        "D_lo_vol_rate": round(st.mean(lo), 4),
        "D_lo_n": len(lo),
        "E_confirm": conf,
        "E_reverse": rev,
        "E_corr_gap_am1": round(corr(gc, ga), 4),
        "E_corr_gap_fw": round(corr(gc, gf), 4),
        "F_corr_breadth_fw": round(corr(rates, fws), 4),
    }


def main():
    rows = build_rows()
    result = {
        "method": "开盘首根横截面广度（描述器，非预测器）",
        "n_common_days": len(rows),
        "per_index": [analyze_index(rows, c, i) for i, c in enumerate(INDEXES)],
        "boundary": "样本仅 29 日、2026-10~12 单一年份；不可跨年检验，不可升级为 gate",
    }
    out = META / "opening-behavior" / "open-breadth-analysis.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if "--json" in sys.argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"共同交易日 {len(rows)} 日 → {out}")
    for a in result["per_index"]:
        print(f"  {a['symbol']}: 同号率 {a['A_same_sign_mean']*100:.1f}% "
              f"({a['A_days_gt_half']}/{a['n_days']} 日过半) | "
              f"首根→日内 corr {a['B_corr_am1_fw']:+.3f} | "
              f"超额 IC {a['C_rank_ic_mean']:+.3f} (t={a['C_t']:+.2f}) | "
              f"竞价反转 {a['E_reverse']}/{a['E_confirm']+a['E_reverse']}")


if __name__ == "__main__":
    main()
