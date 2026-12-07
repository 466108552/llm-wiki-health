#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下午首根 5min（13:05）行为分析：午休段是不是「消化上午信息」。

分解一日三段（见 opening-behavior-signal.md §六）：
  am      = 11:30收 / 09:35开 − 1          上午博弈结果
  lunch   = 13:05开 / 11:30收 − 1          午休段（A股13:00 无集合竞价，直接连续竞价）
  pm1     = 13:05收 / 13:05开 − 1          下午首根
  pm_ex   = 15:00收 / 13:05收 − 1          下午剩余（去掉首根，避免成分重叠）
  am1     = 09:35收 / 09:35开 − 1          早盘首根
  am1_ex  = 15:00收 / 09:35收 − 1          早盘首根之后的全部时段

判据：
  - corr(am, pm1) ≈ 0 且 corr(am, pm_ex) ≈ 0 → 上午信息不在下午一次性消化，也不延续
  - lunch std 远小于隔夜 gap std（约 1%）→ 午休不是集中定价窗口
  - corr(pm1, pm_ex) 显著为正 → 下午首根有独立预测力（非成分重叠）
  - corr(am1, am1_ex) ≈ 0 → 早盘首根是一次性释放，与下午首根角色不同

用法：
  python3 scripts/analyze_afternoon_open.py                 # 全标的横截面
  python3 scripts/analyze_afternoon_open.py --symbol 600309 # 单标的明细
输出：
  04-meta/opening-behavior/afternoon-open-analysis.json
"""
import csv
import json
import argparse
import collections
import statistics as st
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
META = KB / "wiki" / "06-invest" / "04-meta"
NEED = ("09:35", "11:30", "13:05", "15:00")


def corr(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sx = sum((a - mx) ** 2 for a in x) ** 0.5
    sy = sum((b - my) ** 2 for b in y) ** 0.5
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy) if sx and sy else None


def load_by_day(path):
    by = collections.defaultdict(dict)
    with path.open(encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            by[r["dt"][:10]][r["dt"][11:]] = r
    return {d: b for d, b in by.items() if all(t in b for t in NEED)}


def analyze(path):
    """返回单标的指标字典；样本 <10 日返回 None。"""
    days = load_by_day(path)
    am, lunch, pm1, pm_ex, am1, am1_ex, volr = [], [], [], [], [], [], []
    for d, b in days.items():
        o = float(b["09:35"]["open"])
        fc = float(b["09:35"]["close"])
        am_end = float(b["11:30"]["close"])
        po = float(b["13:05"]["open"])
        pc = float(b["13:05"]["close"])
        e = float(b["15:00"]["close"])
        am.append((am_end / o - 1) * 100)
        lunch.append((po / am_end - 1) * 100)
        pm1.append((pc / po - 1) * 100)
        pm_ex.append((e / pc - 1) * 100)
        am1.append((fc / o - 1) * 100)
        am1_ex.append((e / fc - 1) * 100)
        v9 = float(b["09:35"]["volume_lots"])
        volr.append(float(b["13:05"]["volume_lots"]) / v9 if v9 else 0.0)
    if len(days) < 10:
        return None
    s = [(a, x, y) for a, x, y in zip(pm1, am, pm_ex) if abs(a) > 0.1]
    s2 = [(a, x) for a, x in zip(am1, am1_ex) if abs(a) > 0.1]
    return {
        "symbol": path.stem.replace("-m5", ""),
        "n_days": len(days),
        "span": [min(days), max(days)],
        "lunch_std_pct": round(st.pstdev(lunch), 4),
        "pm1_std_pct": round(st.pstdev(pm1), 4),
        "am_std_pct": round(st.pstdev(am), 4),
        "corr_am_lunch": round(corr(am, lunch), 4),
        "corr_am_pm1": round(corr(am, pm1), 4),
        "corr_pm1_pm_incl": round(corr(pm1, [a + b for a, b in zip(pm1, pm_ex)]), 4),
        "corr_pm1_pm_ex": round(corr(pm1, pm_ex), 4),
        "corr_am_pm_ex": round(corr(am, pm_ex), 4),
        "corr_am1_am1_ex": round(corr(am1, am1_ex), 4),
        "pm1_follow_ex": round(sum(1 for a, _, y in s if a * y > 0) / len(s), 4) if s else None,
        "am_follow_ex": round(sum(1 for a, x, y in s if x * y > 0) / len(s), 4) if s else None,
        "am1_follow_ex": round(sum(1 for a, x in s2 if a * x > 0) / len(s2), 4) if s2 else None,
        "vol_ratio_1305_to_0935": round(st.mean(volr), 4),
    }


def summarize(rows):
    keys = ("lunch_std_pct", "pm1_std_pct", "am_std_pct", "corr_am_lunch", "corr_am_pm1",
            "corr_pm1_pm_incl", "corr_pm1_pm_ex", "corr_am_pm_ex", "corr_am1_am1_ex",
            "pm1_follow_ex", "am_follow_ex", "am1_follow_ex", "vol_ratio_1305_to_0935")
    out = {"n_symbols": len(rows), "n_days_total": sum(r["n_days"] for r in rows)}
    for k in keys:
        v = [r[k] for r in rows if r.get(k) is not None]
        if v:
            out[k] = {"median": round(st.median(v), 4), "mean": round(st.mean(v), 4),
                      "min": round(min(v), 4), "max": round(max(v), 4),
                      "n_pos": sum(1 for x in v if x > 0), "n": len(v)}
            if "follow" in k:
                out[k]["n_gt_half"] = sum(1 for x in v if x > 0.5)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", help="只看单标的（如 600309）")
    ap.add_argument("--json", action="store_true", help="只输出 JSON")
    args = ap.parse_args()

    if args.symbol:
        paths = [META / "quotes" / f"{args.symbol}-m5.csv",
                 META / "indexes" / f"{args.symbol}-m5.csv"]
        paths = [p for p in paths if p.exists()]
    else:
        paths = sorted((META / "quotes").glob("*-m5.csv")) + sorted((META / "indexes").glob("*-m5.csv"))
    rows = [r for r in (analyze(p) for p in paths) if r]
    result = {"per_symbol": rows, "summary": summarize(rows)}
    out_dir = META / "opening-behavior"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "afternoon-open-analysis.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if not args.json:
        print(f"标的 {len(rows)} 只 / 合计 {sum(r['n_days'] for r in rows)} 日 → {out}")
        s = result["summary"]
        for k in ("lunch_std_pct", "pm1_std_pct", "am_std_pct", "corr_am_lunch", "corr_am_pm1",
                  "corr_pm1_pm_incl", "corr_pm1_pm_ex", "corr_am_pm_ex", "corr_am1_am1_ex",
                  "pm1_follow_ex", "am_follow_ex", "am1_follow_ex", "vol_ratio_1305_to_0935"):
            if k in s:
                v = s[k]
                extra = (f'  >50% {v["n_gt_half"]}/{v["n"]}' if "n_gt_half" in v
                         else f'  正号 {v["n_pos"]}/{v["n"]}')
                print(f'  {k:24s} median={v["median"]:+.4f}{extra}')
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
