#!/usr/bin/env python3
"""探索「超4周失控周」的前置特征——无前视，只看当周之前的信息。

失控定义：当周收盘 > B_hi 或 < B_lo（超4周区间），共8/100周。
对每个周 t，用 t-1 及更早的信息算特征，看失控周 vs 正常周是否有可分性。
候选特征（全部 t-1 可得）：
  - prev1/prev2 chg: 前1/2周涨跌幅
  - run4: 前4周累计涨幅（动量）
  - vol4/vol8: 前4/8周周收益std（波动率放大）
  - abs_prev: 前1周绝对涨跌
  - dist_to_band: 前1周收盘距其自身4周区间边界的归一距离(越接近1越临界)
  - consec_up/down: 前序连续同向周数
纯探索，不预设结论；样本外 honesty 后续再做。
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SRC = BASE / "wiki/06-invest/04-meta/price-model/dual-band-candle.json"


def main():
    rows = json.loads(SRC.read_text(encoding="utf-8"))["rows"]
    n = len(rows)
    feats = []
    for i, r in enumerate(rows):
        c = r["chg_pct"] / 100.0
        prev = [rows[j]["chg_pct"] / 100.0 for j in range(max(0, i - 8), i)]
        f = {
            "i": i, "date": r["date"], "year": r["date"][:4],
            "chg": round(c * 100, 2),
            "cls": r["cls"],
            "loss": r["cls"] in ("上影之上(超4周)", "下影之下(超4周)"),
            "up_out": r["cls"] == "上影之上(超4周)",
            "dn_out": r["cls"] == "下影之下(超4周)",
        }
        # t-1 可得特征
        f["prev1"] = round(prev[-1] * 100, 2) if len(prev) >= 1 else None
        f["prev2"] = round(prev[-2] * 100, 2) if len(prev) >= 2 else None
        f["run4"] = round(sum(prev[-4:]) * 100, 2) if len(prev) >= 4 else None
        f["vol4"] = round(statistics.stdev(prev[-4:]) * 100, 2) if len(prev) >= 4 else None
        f["vol8"] = round(statistics.stdev(prev[-8:]) * 100, 2) if len(prev) >= 8 else None
        f["abs_prev"] = round(abs(prev[-1]) * 100, 2) if len(prev) >= 1 else None
        # 前一周收盘距其自身4周区间上/下界的归一距离：|close-base|/(σ√4·base)
        if i >= 1:
            pr = rows[i - 1]
            bw = (pr["B_hi"] - pr["B_lo"]) / 2
            f["dist_band"] = round(abs(pr["actual"] - pr["base"]) / bw, 2) if bw else None
        else:
            f["dist_band"] = None
        # 连续同向
        consec = 0
        for x in reversed(prev):
            if (x > 0) == (c > 0):
                consec += 1
            else:
                break
        f["consec_same"] = consec
        feats.append(f)

    loss = [f for f in feats if f["loss"]]
    norm = [f for f in feats if not f["loss"]]

    def ff(v, w=6, p=2):
        return f"{v:>{w}.{p}f}" if v is not None else " " * w

    print("=== 8个失控周及其前置特征 ===")
    for f in loss:
        print(f"  {f['date']} {f['year']} {'上' if f['up_out'] else '下'}超 chg={ff(f['chg'])}% | "
              f"prev1={ff(f['prev1'])} prev2={ff(f['prev2'])} run4={ff(f['run4'])} "
              f"vol4={ff(f['vol4'],5)} vol8={ff(f['vol8'],5)} |abs_prev|={ff(f['abs_prev'],5)} "
              f"dist_band={f['dist_band']} consec={f['consec_same']}")

    print("\n=== 特征均值对比（失控 vs 正常）===")
    keys = ["prev1", "prev2", "run4", "vol4", "vol8", "abs_prev", "dist_band", "consec_same"]
    for k in keys:
        lv = [f[k] for f in loss if f[k] is not None]
        nv = [f[k] for f in norm if f[k] is not None]
        print(f"  {k:12s} 失控均值={statistics.mean(lv):7.2f}  正常均值={statistics.mean(nv):7.2f}  "
              f"失控中位={statistics.median(lv):7.2f} 正常中位={statistics.median(nv):7.2f}")

    # vol4 分档看失控率（波动率放大是否预警）
    print("\n=== vol4 分档的失控率（全样本，探索性）===")
    bins = [(0, 3), (3, 4), (4, 5), (5, 7), (7, 99)]
    for lo, hi in bins:
        sub = [f for f in feats if f["vol4"] is not None and lo <= f["vol4"] < hi]
        if sub:
            lcnt = sum(f["loss"] for f in sub)
            print(f"  vol4 [{lo},{hi}): n={len(sub):3d} 失控={lcnt} 失控率={lcnt/len(sub)*100:5.1f}%")

    # |prev1| 分档
    print("\n=== |prev1| 分档的失控率 ===")
    for lo, hi in [(0, 2), (2, 4), (4, 6), (6, 99)]:
        sub = [f for f in feats if f["abs_prev"] is not None and lo <= f["abs_prev"] < hi]
        if sub:
            lcnt = sum(f["loss"] for f in sub)
            print(f"  |prev1| [{lo},{hi}): n={len(sub):3d} 失控={lcnt} 失控率={lcnt/len(sub)*100:5.1f}%")

    OUT = BASE / "wiki/06-invest/04-meta/price-model/loss-control-explore.json"
    OUT.write_text(json.dumps({"loss": loss, "all": feats}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n落盘 {OUT}")


if __name__ == "__main__":
    main()
