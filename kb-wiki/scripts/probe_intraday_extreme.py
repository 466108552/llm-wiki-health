#!/usr/bin/env python3
"""
probe_intraday_extreme.py — 日内极值时间分布一手复算

问题：A股是否在「指定时间」集中出现当日最高/最低价？
口径（写死，禁改后沿用旧结论）：
  - 数据：04-meta/quotes/{code}-m5.csv（东财 push2，5min，约 30 交易日窗口）
  - 每根 K 线 dt 标签 = 该 5min 的结束时点（09:35 = 09:30~09:35）
  - 每日取 high 最大的那根的时间标签 = 当日最高价时间；low 最小同理
  - 并列极值取时间靠前那根（first occurrence）
  - 基准 = 均匀 1/N_bars_per_day；超额 = 实占 − 基准
  - 分半：按标的内部交易日排序，前半 vs 后半，检验稳健性
  - 🚨 这是描述性统计，不是预测器：P(极值在t) != P(t出极值后守住极值)
  - 🚨 样本窗口仅约 30 日、单一年份，禁跨年外推；禁当买卖点

输出：04-meta/intraday-extreme/intraday-extreme.json
"""
import csv
import glob
import json
import os
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QDIR = os.path.join(ROOT, "wiki/06-invest/04-meta/quotes")
OUT = os.path.join(ROOT, "wiki/06-invest/04-meta/intraday-extreme/intraday-extreme.json")


def load_m5(path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            t = r["dt"]
            if len(t) < 16:
                continue
            rows.append({
                "date": t[:10],
                "time": t[11:16],
                "high": float(r["high"]),
                "low": float(r["low"]),
            })
    return rows


def main():
    files = sorted(glob.glob(os.path.join(QDIR, "*-m5.csv")))
    hi_cnt = Counter()
    lo_cnt = Counter()
    hi_half = [Counter(), Counter()]
    lo_half = [Counter(), Counter()]
    per_symbol = {}
    total_days = 0
    bars_per_day = Counter()

    for path in files:
        code = os.path.basename(path).replace("-m5.csv", "")
        rows = load_m5(path)
        by_day = defaultdict(list)
        for r in rows:
            by_day[r["date"]].append(r)
        days = sorted(by_day)
        if len(days) < 5:
            continue
        half = len(days) // 2
        sym_hi = Counter()
        sym_lo = Counter()
        for di, d in enumerate(days):
            bars = sorted(by_day[d], key=lambda x: x["time"])
            bars_per_day[len(bars)] += 1
            total_days += 1
            hb = max(bars, key=lambda x: x["high"])
            lb = min(bars, key=lambda x: x["low"])
            hi_cnt[hb["time"]] += 1
            lo_cnt[lb["time"]] += 1
            sym_hi[hb["time"]] += 1
            sym_lo[lb["time"]] += 1
            k = 0 if di < half else 1
            hi_half[k][hb["time"]] += 1
            lo_half[k][lb["time"]] += 1
        per_symbol[code] = {
            "days": len(days),
            "date_from": days[0],
            "date_to": days[-1],
            "top_high_times": sym_hi.most_common(3),
            "top_low_times": sym_lo.most_common(3),
        }

    nb = bars_per_day.most_common(1)[0][0]
    baseline = 1.0 / nb

    def summarize(cnt, total, halfs):
        out = []
        for t, n in cnt.most_common():
            out.append({
                "time": t,
                "n": n,
                "pct": round(n / total * 100, 2),
                "vs_uniform_pp": round((n / total - baseline) * 100, 2),
                "half1": halfs[0].get(t, 0),
                "half2": halfs[1].get(t, 0),
            })
        return out

    res = {
        "meta": {
            "question": "A股是否在指定时间集中出现当日最高/最低价",
            "data": "04-meta/quotes/*-m5.csv（东财 push2 5min）",
            "symbols": len(per_symbol),
            "symbol_days": total_days,
            "bars_per_day_mode": nb,
            "baseline_uniform_pct": round(baseline * 100, 2),
            "date_span": sorted({v["date_from"] for v in per_symbol.values()})[:1]
                         + sorted({v["date_to"] for v in per_symbol.values()})[-1:],
            "rule": "每日 high/low 极值所在 5min 结束时间标签；并列取靠前；分半按标的内部交易日顺序",
            "boundary": "描述性统计非预测器；约30日单一年份窗口禁跨年外推；禁当买卖点（R1/R5/R6）",
        },
        "high": {
            "top10": summarize(hi_cnt, total_days, hi_half)[:10],
            "first_bar": {
                "n": hi_cnt.get("09:35", 0),
                "pct": round(hi_cnt.get("09:35", 0) / total_days * 100, 2),
                "half1_pct": round(hi_half[0].get("09:35", 0) / (total_days // 2) * 100, 2),
                "half2_pct": round(hi_half[1].get("09:35", 0) / (total_days - total_days // 2) * 100, 2),
            },
            "tail_window": {
                "14:15-15:00": round(sum(v for k, v in hi_cnt.items() if "14:15" <= k <= "15:00") / total_days * 100, 2),
            },
        },
        "low": {
            "top10": summarize(lo_cnt, total_days, lo_half)[:10],
            "first_bar": {
                "n": lo_cnt.get("09:35", 0),
                "pct": round(lo_cnt.get("09:35", 0) / total_days * 100, 2),
                "half1_pct": round(lo_half[0].get("09:35", 0) / (total_days // 2) * 100, 2),
                "half2_pct": round(lo_half[1].get("09:35", 0) / (total_days - total_days // 2) * 100, 2),
            },
            "tail_window": {
                "14:15-15:00": round(sum(v for k, v in lo_cnt.items() if "14:15" <= k <= "15:00") / total_days * 100, 2),
            },
        },
        "per_symbol": per_symbol,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)

    print(f"symbols={len(per_symbol)} symbol_days={total_days} bars/day={nb} baseline={baseline*100:.2f}%")
    print("\n=== 最高价 top10 ===")
    for x in res["high"]["top10"]:
        print(f"  {x['time']}  {x['pct']:5.2f}%  vs均匀{x['vs_uniform_pp']:+6.2f}pp  半1/半2 {x['half1']}/{x['half2']}")
    print("\n=== 最低价 top10 ===")
    for x in res["low"]["top10"]:
        print(f"  {x['time']}  {x['pct']:5.2f}%  vs均匀{x['vs_uniform_pp']:+6.2f}pp  半1/半2 {x['half1']}/{x['half2']}")
    print("\n=== 关键窗口 ===")
    print("  高 09:35 首根:", res["high"]["first_bar"])
    print("  低 09:35 首根:", res["low"]["first_bar"])
    print("  高 14:15-15:00:", res["high"]["tail_window"])
    print("  低 14:15-15:00:", res["low"]["tail_window"])
    print(f"\n→ {OUT}")


if __name__ == "__main__":
    main()
