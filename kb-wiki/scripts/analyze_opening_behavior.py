#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开盘行为信号四层分析（opening-behavior-signal.md 的可执行实现）。

对单标的跑完整四层：L1 隔夜/日内分解 → L2 分类+转移矩阵 → L3 条件分层+跨年同号 → L4 三道闸门。

口径与 opening-behavior-signal.md 逐字一致：
  gap   = open[t]/close[t-1] - 1
  intra = close[t]/open[t] - 1
  c5    = 前5交易日 gap 多数票（>0.03% 记 +1，< -0.03% 记 -1）
  九法阈值：开高 >0.3% / 开平 |gap|<=0.3% / 开低 < -0.3%
  成本：双边 0.2%（往返）

用法：
  python3 scripts/analyze_opening_behavior.py 000001
  python3 scripts/analyze_opening_behavior.py 000001 399001 600309 --out-dir 04-meta/opening-behavior
输出：
  04-meta/opening-behavior/{code}-analysis.json + 控制台对照表
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
INV = KB / "wiki" / "06-invest"
PRICE = INV / "04-meta" / "price-model"
COST = 0.2  # 双边成本 %（往返）


def load(code):
    p = PRICE / f"{code}-daily-2010-raw.json"
    d = json.loads(p.read_text())
    return d["rows"]


def build(rows):
    """构造带 gap/intra/c5/档位的逐日序列，全部无前视。"""
    out = []
    for i in range(1, len(rows)):
        prev, cur = rows[i - 1], rows[i]
        gap = (cur["open"] / prev["close"] - 1) * 100
        intra = (cur["close"] / cur["open"] - 1) * 100
        if gap > 0.03:
            s = 1
        elif gap < -0.03:
            s = -1
        else:
            s = 0
        out.append({
            "date": cur["date"], "year": int(cur["date"][:4]),
            "gap": gap, "intra": intra, "sign": s,
            "grade": "开高" if gap > 0.3 else ("开低" if gap < -0.3 else "开平"),
        })
    for i, r in enumerate(out):
        r["c5"] = sum(x["sign"] for x in out[max(0, i - 5):i]) if i >= 5 else None
        r["rel"] = ("背离" if r["c5"] is not None and r["c5"] != 0 and r["sign"] != 0
                    and r["sign"] != (1 if r["c5"] > 0 else -1)
                    else ("共振" if r["c5"] is not None and r["c5"] != 0 and r["sign"] != 0
                          and r["sign"] == (1 if r["c5"] > 0 else -1) else "未定"))
    return [r for r in out if r["c5"] is not None]


def corr(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    return cov / math.sqrt(va * vb) if va and vb else 0.0


def stat(rs):
    n = len(rs)
    if n == 0:
        return {"n": 0, "mean": None, "red": None, "years_pos": 0, "years": 0}
    by_year = defaultdict(list)
    for r in rs:
        by_year[r["year"]].append(r["intra"])
    yp = sum(1 for v in by_year.values() if sum(v) / len(v) > 0)
    return {
        "n": n,
        "mean": round(sum(r["intra"] for r in rs) / n, 4),
        "red": round(sum(1 for r in rs if r["intra"] > 0) / n * 100, 2),
        "years_pos": yp, "years": len(by_year),
        "net": round(sum(r["intra"] for r in rs) / n - COST, 4),
    }


def analyze(code, rows):
    rs = build(rows)
    gaps = [r["gap"] for r in rs]
    intra = [r["intra"] for r in rs]
    base = stat(rs)
    l1 = {
        "n": len(rs),
        "gap_mean": round(sum(gaps) / len(gaps), 4),
        "gap_std": round(math.sqrt(sum((g - sum(gaps) / len(gaps)) ** 2 for g in gaps) / len(gaps)), 4),
        "intra_mean": round(sum(intra) / len(intra), 4),
        "intra_std": round(math.sqrt(sum((x - sum(intra) / len(intra)) ** 2 for x in intra) / len(intra)), 4),
        "corr_gap_intra": round(corr(gaps, intra), 4),
        "corr_gap_lag1": round(corr(gaps[:-1], gaps[1:]), 4),
    }
    # L2 转移矩阵（今日 gap 档 → 明日 gap 档）
    trans = defaultdict(lambda: defaultdict(int))
    for a, b in zip(rs[:-1], rs[1:]):
        trans[a["grade"]][b["grade"]] += 1
    grades = ["开高", "开平", "开低"]
    matrix = {}
    for g in grades:
        tot = sum(trans[g].values())
        matrix[g] = {k: round(trans[g][k] / tot * 100, 2) if tot else None for k in grades}
        matrix[g]["n"] = tot
    uncond = {g: round(sum(1 for r in rs if r["grade"] == g) / len(rs) * 100, 2) for g in grades}
    persist_gap = max(abs(matrix[g][g] - uncond[g]) for g in grades)

    # L3 条件分层（绝对阈值，与主口径一致）
    layers = {
        "温和高开0.3~1%": stat([r for r in rs if 0.3 < r["gap"] <= 1.0]),
        "过热高开>1%": stat([r for r in rs if r["gap"] > 1.0]),
        "开低<-1%": stat([r for r in rs if r["gap"] < -1.0]),
        "c5=+5": stat([r for r in rs if r["c5"] == 5]),
        "c5=-5": stat([r for r in rs if r["c5"] == -5]),
        "强多共振c5>=3": stat([r for r in rs if r["c5"] >= 3 and r["rel"] == "共振"]),
        "强空背离c5<=-3": stat([r for r in rs if r["c5"] <= -3 and r["rel"] == "背离"]),
    }
    # L3b 相对阈值（按各自 gap 标准差归一化，跨波动率可比）
    sd = l1["gap_std"]
    rel_layers = {
        f"高开0.3~1sd({0.3*sd:.2f}~{sd:.2f}%)": stat([r for r in rs if 0.3 * sd < r["gap"] <= sd]),
        f"高开>1sd(>{sd:.2f}%)": stat([r for r in rs if r["gap"] > sd]),
    }
    # L4 三道闸门（对甜区）
    sweet = layers["温和高开0.3~1%"]
    gates = {
        "跨年同号": sweet["years_pos"] >= sweet["years"] / 2 and sweet["years"] > 0,
        "扣成本为正": sweet["net"] > 0,
        "超额>1pp": (sweet["mean"] - base["mean"]) > 0.01,
    }
    return {
        "code": code, "range": [rows[1]["date"], rows[-1]["date"]],
        "L1": l1, "L2": {"matrix": matrix, "uncond": uncond, "persist_gap_pp": round(persist_gap, 2)},
        "L3": layers, "L3_rel": rel_layers,
        "L4": {"base_intra_mean": base["mean"], "sweet": sweet, "gates": gates,
               "excess_pp": round(sweet["mean"] - base["mean"], 4)},
    }


def fmt(code, a):
    l1, l2, l4 = a["L1"], a["L2"], a["L4"]
    print(f"\n{'='*74}\n{code}  {a['range'][0]}~{a['range'][1]}  n={l1['n']}")
    print(f"L1  gap均值/标准差 {l1['gap_mean']:+.3f}% / {l1['gap_std']:.3f}% | "
          f"intra {l1['intra_mean']:+.3f}% / {l1['intra_std']:.3f}% | "
          f"corr(gap,intra) {l1['corr_gap_intra']:+.3f} | corr(gap[t],gap[t+1]) {l1['corr_gap_lag1']:+.3f}")
    print(f"L2  转移矩阵(高/平/低%)  高 {l2['matrix']['开高']['开高']}/{l2['matrix']['开高']['开平']}/{l2['matrix']['开高']['开低']} (n={l2['matrix']['开高']['n']})  "
          f"无条件 {l2['uncond']['开高']}/{l2['uncond']['开平']}/{l2['uncond']['开低']}  "
          f"最大偏离 {l2['persist_gap_pp']}pp")
    print(f"L3  条件分层（绝对阈值）：")
    for k, v in a["L3"].items():
        if v["n"]:
            print(f"    {k:<18} n={v['n']:<5} 日内{v['mean']:+.3f}% 红盘{v['red']:.1f}% "
                  f"跨年{v['years_pos']}/{v['years']} 净{v['net']:+.3f}%")
    print(f"L3b 相对阈值（按gap标准差归一）：")
    for k, v in a["L3_rel"].items():
        if v["n"]:
            print(f"    {k:<28} n={v['n']:<5} 日内{v['mean']:+.3f}% 红盘{v['red']:.1f}% "
                  f"跨年{v['years_pos']}/{v['years']} 净{v['net']:+.3f}%")
    g = l4["gates"]
    print(f"L4  甜区 {l4['sweet']['mean']:+.3f}% → 净 {l4['sweet']['net']:+.3f}% | "
          f"基准 {l4['base_intra_mean']:+.3f}% 超额 {l4['excess_pp']:+.3f}pp | "
          f"闸门 跨年{'✅' if g['跨年同号'] else '❌'} 成本{'✅' if g['扣成本为正'] else '❌'} "
          f"超额{'✅' if g['超额>1pp'] else '❌'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("codes", nargs="+")
    ap.add_argument("--out-dir", default="04-meta/opening-behavior")
    args = ap.parse_args()
    out = INV / args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for code in args.codes:
        a = analyze(code, load(code))
        results.append(a)
        fmt(code, a)
        (out / f"{code}-analysis.json").write_text(json.dumps(a, ensure_ascii=False, indent=2), encoding="utf-8")
    if len(results) > 1:
        print(f"\n{'='*74}\n跨标的对照（甜区 0.3~1%）：")
        print(f"{'标的':<10}{'n':>7}{'gapσ%':>9}{'日内%':>9}{'红盘%':>8}{'跨年':>9}{'净%':>9}{'超额pp':>9}")
        for a in results:
            s = a["L4"]["sweet"]
            yr = f"{s['years_pos']}/{s['years']}"
            print(f"{a['code']:<10}{s['n']:>7}{a['L1']['gap_std']:>9.3f}{s['mean']:>+9.3f}"
                  f"{s['red']:>8.1f}{yr:>9}{s['net']:>+9.3f}"
                  f"{a['L4']['excess_pp']:>+9.3f}")
    print(f"\n输出：{out}")


if __name__ == "__main__":
    main()
