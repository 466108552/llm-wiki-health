#!/usr/bin/env python3
"""执行窗口 h × 信号窗口 sig_h 通用矩阵——用户点名四组组合对比。

四组（用户口径）：
  1) 4周执行 / 13周信号
  2) 1周执行 / 13周信号
  3) 1周执行 / 4周信号
  4) 13周执行 / 4周信号
对照（同周期）：1周/1周、4周/4周、13周/13周。

关键：执行窗口 h 决定区间宽(σ√h)与实际收益 fwd(h)；信号窗口 sig_h 决定方向标定 roll_dirs(sig_h)。
二者解耦，故"信号周期>执行周期"与"信号周期<执行周期"可同表比较。
指标：方向准确率 + 方向超额(vs alwaysUp) + 区间宽 + 命中 + 信号增量(hit−pure) + 效率(增量/宽度) + 跨年。
复用 build_monthly_rebalance.py 纯函数逻辑（2024基准、2025+2026样本外、无前视）。
非买卖建议(R1/R5/R6)。
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/exec-signal-matrix.json"
COMM = ["WTI原油", "布伦特原油", "天然气", "LPG", "纯碱", "乙二醇", "PX", "焦炭", "SC原油"]

# (执行窗口h, 信号窗口sig_h, 标签)
PLANS = [
    (4, 13, "4周执行 / 13周信号"),
    (1, 13, "1周执行 / 13周信号"),
    (1, 4, "1周执行 / 4周信号"),
    (13, 4, "13周执行 / 4周信号"),
    (1, 1, "1周执行 / 1周信号(对照)"),
    (4, 4, "4周执行 / 4周信号(对照)"),
    (13, 13, "13周执行 / 13周信号(对照)"),
]


def main():
    d = json.loads(STATES.read_text(encoding="utf-8"))
    rows = d["rows"]
    idx = {r["date"]: i for i, r in enumerate(rows)}
    v25 = [r for r in rows if "2025-01-01" <= r["date"] <= "2025-12-31"]
    v26 = [r for r in rows if r["date"] >= "2026-01-01"]
    valid = v25 + v26

    def cs(r):
        s = [r[k]["score"] for k in COMM if r.get(k)]
        if not s:
            return None
        v = sum(s) / len(s)
        return "+" if v > 0.3 else "-" if v < -0.3 else "0"

    def fwd(r, n):
        i = idx[r["date"]]
        return rows[i + n]["price"] / r["price"] - 1 if i + n < len(rows) else None

    rets = [rows[i]["price"] / rows[i - 1]["price"] - 1
            for i in range(1, len(rows)) if rows[i]["date"] <= "2024-12-31"]
    sigma = statistics.stdev(rets)

    def roll_dirs(t, h, minn=6):
        ti = idx[t["date"]]
        g = {}
        for r in rows[:ti]:
            if idx[r["date"]] + h >= len(rows):
                continue
            v = cs(r)
            ret = fwd(r, h)
            if v and ret is not None:
                g.setdefault(v, []).append(ret)
        return {k: ("涨" if sum(1 for x in vs if x > 0) / len(vs) > 0.5 else "跌")
                for k, vs in g.items() if len(vs) >= minn}

    # 预计算每行各信号窗口的方向判定
    sig_windows = sorted({s for _, s, _ in PLANS})
    dirs_cache = {}
    for r in valid:
        v = cs(r)
        if not v:
            continue
        dirs_cache[r["date"]] = {s: roll_dirs(r, s).get(v) for s in sig_windows}

    plans = []
    for h, sig_h, lab in PLANS:
        half = sigma * math.sqrt(h)              # 区间宽由执行窗口决定
        w = t = hit = pure = 0
        yr = {"2025": [0, 0], "2026": [0, 0]}    # 方向
        yrh = {"2025": [0, 0], "2026": [0, 0]}   # 命中
        up = nup = 0
        for r in valid:
            act = fwd(r, h)
            if act is None:
                continue
            pred = dirs_cache.get(r["date"], {}).get(sig_h)
            if pred is None:
                continue
            drift = (half * 0.3) if pred == "涨" else (-half * 0.3)
            ok = (pred == "涨") == (act > 0)
            hin = drift - half <= act <= drift + half
            w += ok
            t += 1
            hit += hin
            pure += -half <= act <= half
            up += act > 0
            nup += 1
            lbl = "2025" if r in v25 else "2026"
            yr[lbl][0] += ok
            yr[lbl][1] += 1
            yrh[lbl][0] += hin
            yrh[lbl][1] += 1
        dir_pct = round(w / t * 100, 1)
        hit_pct = round(hit / t * 100, 1)
        pure_pct = round(pure / t * 100, 1)
        always_up = round(up / nup * 100, 1)
        excess = round(hit_pct - pure_pct, 1)
        width_pp = round(2 * half * 100, 1)
        plans.append({
            "h": h, "sig_h": sig_h, "label": lab,
            "dir_pct": dir_pct,
            "dir_excess_pp": round(dir_pct - always_up, 1),
            "always_up_pct": always_up,
            "dir_2025": round(yr["2025"][0] / yr["2025"][1] * 100, 1) if yr["2025"][1] else None,
            "dir_2026": round(yr["2026"][0] / yr["2026"][1] * 100, 1) if yr["2026"][1] else None,
            "width_pp": width_pp,
            "hit_pct": hit_pct,
            "pure_pct": pure_pct,
            "excess_hit_pp": excess,
            "efficiency": round(excess / width_pp, 3) if width_pp else None,
            "n_obs": t,
            "match": "信号>执行" if sig_h > h else "信号<执行" if sig_h < h else "同周期",
        })

    result = {
        "meta": {
            "generated": "2026-12-03", "base_year": 2024,
            "subject": "执行窗口×信号窗口通用矩阵——用户点名四组组合",
            "sigma_weekly_pct": round(sigma * 100, 2),
            "method": "执行窗口h决定区间宽σ√h与实际收益fwd(h)；信号窗口sig_h决定方向roll_dirs(sig_h)；二者解耦",
            "boundary": "命中率因宽度随√h变化不可跨执行周比；裁决看方向超额/信号增量(hit−pure)/效率(增量÷宽度)；非买卖建议(R1/R5/R6)。",
        },
        "plans": plans,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}\n")
    hdr = f"{'组合':>26} {'匹配':>9} {'方向%':>7} {'超额':>7} {'25/26':>13} {'宽pp':>6} {'命中%':>7} {'增量pp':>7} {'效率':>7} {'n':>4}"
    print(hdr)
    for x in plans:
        print(f"{x['label']:>26} {x['match']:>9} {x['dir_pct']:>7} {x['dir_excess_pp']:>7} "
              f"{str(x['dir_2025'])+'/'+str(x['dir_2026']):>13} {x['width_pp']:>6} {x['hit_pct']:>7} "
              f"{x['excess_hit_pp']:>7} {x['efficiency']:>7} {x['n_obs']:>4}")


if __name__ == "__main__":
    main()
