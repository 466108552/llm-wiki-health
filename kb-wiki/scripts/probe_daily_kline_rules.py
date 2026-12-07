#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QK-TR-19 缺口线/回补 + QK-TR-20 AVWAP 的独立计算与断言。

只做判读层机械计算，不产买卖点、不进回测（R1/R5/R6）。

价格空间铁律（本脚本的核心防坑）：
  1. `04-meta/quotes/{code}-daily.csv` 的 OHLC 是 **qfq**（fetch_quotes.py 用 fqt=1），
     但 `amount_cny` / `volume_lots` 是**不复权原始值**。直接算 amount/(volume*100)
     得到的均价可能高于当日 qfq high（600309 2025-11-25：63.42 vs qfq high 62.04）。
  2. raw 不复权序列含除权断层（600406 2011-03-25 从 69.38 跳到 35.63），
     直接在其上找缺口会把送转/分红当成「未回补大缺口」（实测宽 86.88%）。
  ⇒ 缺口与 AVWAP 统一在 **hfq 后复权空间**：逐日因子 `fac = hfq.close / raw.close`，
    `VWAP_hfq = amount / (volume_lots×100) × fac`，raw 只用于单位与空间校验。

断言（任一失败即非零退出）：
  A1 raw/hfq 日K日期严格升序且无重复；缺口区间上下沿合法。
  A2 当日 VWAP 在 raw[low,high]（0.5%）且在 hfq[low,high]（1%）：
     同时钉死「1 手=100 股」与「价格空间不可混」。
  A3 回补日严格晚于缺口日；缺口宽度 > 0。
  A4 锚点日 AVWAP == 当日 VWAP（累计从锚点当日起）。
  A5 无前视：最近 20 日用「只到该日」的截断序列重算 AVWAP，逐值相等。
  A6 AVWAP 落在参与累计的 hfq low 最小值 ~ hfq high 最大值之间。

用法：python3 scripts/probe_daily_kline_rules.py
输出：wiki/06-invest/04-meta/price-model/daily-kline-rules-verify.json
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta"
DEFAULT_CODES = ("600406", "600309")
RAW_TOL = 0.005          # raw 金额/手数四舍五入
HFQ_TOL = 0.01           # hfq 价格 2 位小数 + 日因子近似
LOOKAHEAD_SAMPLE = 20


def _load(code):
    def rows_of(kind):
        p = META / "price-model" / f"{code}-daily-2010-{kind}.json"
        return json.loads(p.read_text(encoding="utf-8"))["rows"]

    raw = rows_of("raw")
    hfq = rows_of("hfq")
    raw_by = {r["date"]: r for r in raw}
    hfq_by = {r["date"]: r for r in hfq}
    fac_by = {d: float(h["close"]) / float(raw_by[d]["close"]) for d, h in hfq_by.items()
              if d in raw_by and float(raw_by[d]["close"]) > 0}

    qrows = list(csv.DictReader(
        (META / "quotes" / f"{code}-daily.csv").open(encoding="utf-8-sig")))
    joined, skipped = [], []
    for r in qrows:
        d = (r.get("date") or "").strip()
        q, h = raw_by.get(d), hfq_by.get(d)
        if not q or not h:
            continue
        amt_s, vol_s = (r.get("amount_cny") or "").strip(), (r.get("volume_lots") or "").strip()
        if not amt_s or not vol_s:
            skipped.append(d)
            continue
        amt, lots = float(amt_s), float(vol_s)
        shares = lots * 100.0                       # 1 手 = 100 股
        fac = fac_by[d]
        vwap_raw = amt / shares
        joined.append({
            "date": d, "amount": amt, "lots": lots, "shares": shares, "fac": fac,
            "vwap_raw": vwap_raw, "vwap": vwap_raw * fac,
            "raw_low": float(q["low"]), "raw_high": float(q["high"]),
            "low": float(h["low"]), "high": float(h["high"]), "close": float(h["close"]),
        })
    return raw, hfq, fac_by, joined, skipped, qrows


def _gap_count(rows):
    n = 0
    for p, c in zip(rows, rows[1:]):
        if float(c["low"]) > float(p["high"]) or float(c["high"]) < float(p["low"]):
            n += 1
    return n


def _gaps(hfq, fac_by):
    """缺口只取 hfq 后复权日K：上=今 low>昨 high；下=今 high<昨 low。"""
    out = []
    for i in range(1, len(hfq)):
        p, c = hfq[i - 1], hfq[i]
        if c["low"] > p["high"]:
            lo, hi = float(p["high"]), float(c["low"])
            width = (hi / lo - 1) * 100
            fill_i, fill_date = None, None
            for j in range(i + 1, len(hfq)):      # j=i 不可自回补
                if float(hfq[j]["low"]) <= lo:
                    fill_i, fill_date = j, hfq[j]["date"]
                    break
            direction = "up"
        elif c["high"] < p["low"]:
            lo, hi = float(c["high"]), float(p["low"])
            width = (hi / lo - 1) * 100
            fill_i, fill_date = None, None
            for j in range(i + 1, len(hfq)):
                if float(hfq[j]["high"]) >= hi:
                    fill_i, fill_date = j, hfq[j]["date"]
                    break
            direction = "down"
        else:
            continue
        out.append({
            "dir": direction, "date": c["date"],
            "lower": round(lo, 3), "upper": round(hi, 3), "width_pct": round(width, 3),
            "lower_raw": round(lo / fac_by.get(p["date"], 1), 3),
            "upper_raw": round(hi / fac_by.get(c["date"], 1), 3),
            "fill_date": fill_date, "bars_to_fill": (fill_i - i) if fill_i else None,
        })
    return out


def _avwap(joined, kind):
    """锚点 = 该自然月/自然年首个有金额数据的交易日；累计 Σ额 / Σ(手×100)，hfq 空间。"""
    def key_of(d):
        return d[:7] if kind == "month" else d[:4]

    out, cur_key, cum_amt, cum_vol = [], None, 0.0, 0.0
    for r in joined:
        k = key_of(r["date"])
        if k != cur_key:
            cur_key, cum_amt, cum_vol = k, 0.0, 0.0
        cum_amt += r["amount"] * r["fac"]        # 逐日换到 hfq 空间后再累计
        cum_vol += r["shares"]
        out.append({
            "date": r["date"],
            "anchor": (out[-1]["anchor"] if out and out[-1]["key"] == k else r["date"]),
            "key": k,
            "days": (out[-1]["days"] + 1 if out and out[-1]["key"] == k else 1),
            "avwap": cum_amt / cum_vol,
            "close": r["close"],
        })
    return out


def _assertions(raw, hfq, joined, skipped, gaps, av):
    a = []

    def put(name, ok, detail):
        a.append({"id": name, "ok": bool(ok), "detail": detail})

    for label, rows in (("raw", raw), ("hfq", hfq)):
        dates = [r["date"] for r in rows]
        put("A1-" + label, dates == sorted(dates) and len(dates) == len(set(dates)),
            f"{label} {len(dates)} 根，升序且无重复={dates == sorted(dates)}")

    bad_raw = [r["date"] for r in joined
               if not (r["raw_low"] * (1 - RAW_TOL) <= r["vwap_raw"] <= r["raw_high"] * (1 + RAW_TOL))]
    bad_hfq = [r["date"] for r in joined
               if not (r["low"] * (1 - HFQ_TOL) <= r["vwap"] <= r["high"] * (1 + HFQ_TOL))]
    put("A2", not bad_raw and not bad_hfq,
        f"VWAP 越界 raw {len(bad_raw)}/{len(joined)}、hfq {len(bad_hfq)}/{len(joined)}"
        f"（跳过无金额日 {len(skipped)}）")

    bad_gap = [g for g in gaps if g["upper"] <= g["lower"] or g["width_pct"] <= 0]
    bad_fill = [g for g in gaps if g["fill_date"] and g["fill_date"] <= g["date"]]
    put("A3", not bad_gap and not bad_fill,
        f"缺口区间非法 {len(bad_gap)}、回补日不晚于缺口日 {len(bad_fill)}")

    bad_anchor = []
    for kind, series in av.items():
        for r in series:
            if r["days"] == 1:
                j = next(k for k, x in enumerate(joined) if x["date"] == r["date"])
                if abs(r["avwap"] - joined[j]["vwap"]) > 1e-9:
                    bad_anchor.append((kind, r["date"]))
    put("A4", not bad_anchor, f"锚点日 AVWAP≠当日 VWAP 的条目 {len(bad_anchor)}")

    bad_look = []
    for kind, series in av.items():
        by_date = {r["date"]: r for r in series}
        for r in series[-LOOKAHEAD_SAMPLE:]:
            cut = [x for x in joined if x["date"] <= r["date"]]
            recomputed = _avwap(cut, kind)[-1]
            if abs(recomputed["avwap"] - by_date[r["date"]]["avwap"]) > 1e-9:
                bad_look.append((kind, r["date"]))
    put("A5", not bad_look, f"最近 {LOOKAHEAD_SAMPLE} 日截断重算不一致 {len(bad_look)}")

    idx = {r["date"]: i for i, r in enumerate(joined)}
    bad_range = []
    for kind, series in av.items():
        for r in series:
            i1 = idx[r["date"]]
            i0 = i1
            while i0 > 0 and idx[joined[i0 - 1]["date"]] >= 0 and \
                    series[idx[joined[i0 - 1]["date"]]]["key"] == r["key"]:
                i0 -= 1
            lo = min(joined[k]["low"] for k in range(i0, i1 + 1))
            hi = max(joined[k]["high"] for k in range(i0, i1 + 1))
            if not (lo * (1 - HFQ_TOL) <= r["avwap"] <= hi * (1 + HFQ_TOL)):
                bad_range.append((kind, r["date"]))
    put("A6", not bad_range, f"AVWAP 越出参与日 hfq 价格区间 {len(bad_range)}")
    return a


def _summary(code, raw, hfq, fac_by, joined, skipped, gaps, av, assertions, qrows):
    filled = [g for g in gaps if g["fill_date"]]
    open_gaps = [g for g in gaps if not g["fill_date"]]
    bars = sorted(g["bars_to_fill"] for g in filled)
    med = bars[len(bars) // 2] if bars else None
    raw_by = {r["date"]: r for r in raw}
    hfq_by = {r["date"]: r for r in hfq}
    span = [r for r in qrows if r["date"] in raw_by]
    raw_span = [raw_by[r["date"]] for r in span]
    wide_raw = []
    for a, b in zip(raw, raw[1:]):
        up = (float(b["low"]) / float(a["high"]) - 1) * 100
        down = (float(a["low"]) / float(b["high"]) - 1) * 100
        if max(up, down) > 20:
            hb, hc = hfq_by.get(a["date"]), hfq_by.get(b["date"])
            raw_dir = "up" if up > down else "down"
            hfq_gap = ("up" if float(hc["low"]) > float(hb["high"]) else
                       "down" if float(hc["high"]) < float(hb["low"]) else None) if (hb and hc) else None
            wide_raw.append({"date": b["date"], "width_pct": round(max(up, down), 2),
                             "raw_dir": raw_dir, "hfq_gap": hfq_gap,
                             "vanished_or_flipped": hfq_gap != raw_dir})
    space_check = {
        "overlap_bars": len(span),
        "hfq_gaps": _gap_count([hfq_by[r["date"]] for r in span]),
        "qfq_gaps": _gap_count(span),
        "raw_gaps": _gap_count(raw_span),
        "full_raw_wide_gt20pct": wide_raw,
        "note": "hfq 消掉除权断层；raw 的 >20% 宽缺口是送转/分红假缺口，不入池",
    }
    return {
        "code": code,
        "data": {
            "raw_bars": len(raw), "raw_range": [raw[0]["date"], raw[-1]["date"]],
            "quote_bars": len(joined) + len(skipped), "amount_bars": len(joined),
            "skipped_no_amount": skipped,
        },
        "QK-TR-19": {
            "price_space": "hfq（后复权），raw 仅用于换算展示",
            "up_gaps": sum(g["dir"] == "up" for g in gaps),
            "down_gaps": sum(g["dir"] == "down" for g in gaps),
            "filled": len(filled), "open": len(open_gaps), "median_bars_to_fill": med,
            "price_space_check": space_check,
            "recent_gaps": gaps[-8:], "recent_open": open_gaps[-8:],
        },
        "QK-TR-20": {
            "price_space": "hfq；VWAP = amount/(volume_lots×100)×(hfq.close/raw.close)",
            "anchors": {k: {"count": len({r["anchor"] for r in s}), "latest": s[-1]}
                        for k, s in av.items()},
        },
        "assertions": assertions,
        "all_ok": all(x["ok"] for x in assertions),
    }


def main():
    ap = argparse.ArgumentParser(description="QK-TR-19/20 日K判读规则探针")
    ap.add_argument("--codes", default=",".join(DEFAULT_CODES))
    ap.add_argument("--out", default=str(META / "price-model" / "daily-kline-rules-verify.json"))
    args = ap.parse_args()
    codes = [c.strip() for c in args.codes.split(",") if c.strip()]

    report = {
        "meta": {
            "rulebook": "PL-RULEBOOK-001（QK-TR-19 / QK-TR-20）",
            "src": "SRC-20261205-DAILYLINE-001",
            "generated_by": "scripts/probe_daily_kline_rules.py",
            "note": "判读层，不进回测/不产买卖点；缺口与 AVWAP 均在 hfq 后复权空间计算。",
        },
        "symbols": {},
    }
    all_ok = True
    for code in codes:
        raw, hfq, fac_by, joined, skipped, qrows = _load(code)
        gaps = _gaps(hfq, fac_by)
        av = {"month": _avwap(joined, "month"), "year": _avwap(joined, "year")}
        asserts = _assertions(raw, hfq, joined, skipped, gaps, av)
        report["symbols"][code] = _summary(
            code, raw, hfq, fac_by, joined, skipped, gaps, av, asserts, qrows)
        all_ok = all_ok and report["symbols"][code]["all_ok"]
    report["all_ok"] = all_ok

    out = Path(args.out)
    if not out.is_absolute():
        out = BASE / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for code, s in report["symbols"].items():
        g, m = s["QK-TR-19"], s["QK-TR-20"]["anchors"]["month"]["latest"]
        print(f"{code}: 缺口 {g['up_gaps']}↑/{g['down_gaps']}↓ 未回补 {g['open']} "
              f"中位回补 {g['median_bars_to_fill']}日 | 月锚 {m['anchor']} "
              f"AVWAP {m['avwap']:.2f} 收 {m['close']:.2f} | "
              f"{'PASS' if s['all_ok'] else 'FAIL'}")
    print(f"输出：{out.relative_to(BASE)}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
