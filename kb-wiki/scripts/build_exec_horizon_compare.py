#!/usr/bin/env python3
"""执行窗口N × 13周信号：哪种组合更好（2024基准，2025+2026样本外）。

固定13周方向信号（用户口径），扫描执行窗口 N∈{1,2,3,4,5,6,8,10,13}。
四维度评判：
  1. dir_pct      ——13周信号判对N周后涨跌的准确率（方向能力）
  2. width_pp     ——区间宽 2×σ×√N×100（精准度，越窄越好）
  3. hit_pct      ——方向漂移中心的对称区间命中率
  4. excess_hit   ——hit_pct − pure_pct（13周信号相对"无脑居中"的增量价值）
  5. efficiency   ——excess_hit / width_pp（每单位宽度的信号增量）
对照：同周期信号（N周信号判N周执行）的 dir_pct，回答"为何用13周信号"。

复用 build_monthly_rebalance.py 的纯函数逻辑（同口径、滚动标定无前视）。
输出：wiki/06-invest/04-meta/price-model/exec-horizon-compare.json
非买卖建议（R1/R5/R6）。
"""
from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STATES = BASE / "wiki/06-invest/04-meta/price-model/weekly-states-2024base.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/exec-horizon-compare.json"
COMM = ["WTI原油", "布伦特原油", "天然气", "LPG", "纯碱", "乙二醇", "PX", "焦炭", "SC原油"]
NS = [1, 2, 3, 4, 5, 6, 8, 10, 13]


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

    # 预计算每个r的13周方向信号、同周期信号，避免重复roll_dirs
    sig_cache_13 = {}
    sig_cache_self = {}
    for r in valid:
        v = cs(r)
        if not v:
            continue
        sig_cache_13[r["date"]] = roll_dirs(r, 13).get(v)
        # 同周期信号按N分别算
        sig_cache_self[r["date"]] = {n: roll_dirs(r, n).get(v) for n in NS}

    table = []
    for n in NS:
        half = sigma * math.sqrt(n)
        w = t = hit = pure = 0
        yr = {"2025": [0, 0], "2026": [0, 0]}   # 方向
        yrh = {"2025": [0, 0], "2026": [0, 0]}  # 命中
        up = nup = 0
        # 同周期信号方向对照
        wself = tself = 0
        for r in valid:
            act = fwd(r, n)
            if act is None:
                continue
            pred = sig_cache_13.get(r["date"])
            if pred is None:
                continue
            drift = (half * 0.3) if pred == "涨" else (-half * 0.3)
            ok = (pred == "涨") == (act > 0)
            w += ok
            t += 1
            hit += drift - half <= act <= drift + half
            pure += -half <= act <= half
            up += act > 0
            nup += 1
            lbl = "2025" if r in v25 else "2026"
            yr[lbl][0] += ok
            yr[lbl][1] += 1
            yrh[lbl][0] += drift - half <= act <= drift + half
            yrh[lbl][1] += 1
            # 同周期信号
            ps = sig_cache_self.get(r["date"], {}).get(n)
            if ps is not None:
                wself += (ps == "涨") == (act > 0)
                tself += 1
        dir_pct = round(w / t * 100, 1)
        hit_pct = round(hit / t * 100, 1)
        pure_pct = round(pure / t * 100, 1)
        always_up = round(up / nup * 100, 1)
        excess = round(hit_pct - pure_pct, 1)
        dir_excess = round(dir_pct - always_up, 1)
        width_pp = round(2 * half * 100, 1)
        table.append({
            "n": n,
            "dir_pct": dir_pct,
            "dir_2025": f"{yr['2025'][0]}/{yr['2025'][1]}={yr['2025'][0]/yr['2025'][1]*100:.0f}%",
            "dir_2026": f"{yr['2026'][0]}/{yr['2026'][1]}={yr['2026'][0]/yr['2026'][1]*100:.0f}%",
            "always_up_pct": always_up,
            "dir_excess_pp": dir_excess,
            "self_sig_dir_pct": round(wself / tself * 100, 1) if tself else None,
            "width_pp": width_pp,
            "hit_pct": hit_pct,
            "pure_pct": pure_pct,
            "excess_hit_pp": excess,
            "efficiency": round(excess / width_pp, 3) if width_pp else None,
            "n_obs": t,
        })

    # 综合排序：信号增量价值(excess_hit) 与 效率 分别排名
    by_excess = sorted(table, key=lambda x: (x["excess_hit_pp"], x["efficiency"]), reverse=True)
    by_eff = sorted(table, key=lambda x: (x["efficiency"] or -9, x["excess_hit_pp"]), reverse=True)
    by_dir = sorted(table, key=lambda x: x["dir_pct"], reverse=True)
    best = {
        "max_signal_excess": by_excess[0]["n"],
        "max_efficiency": by_eff[0]["n"],
        "max_direction": by_dir[0]["n"],
    }

    result = {
        "meta": {
            "generated": "2026-12-03",
            "base_year": 2024,
            "subject": "执行窗口N × 13周信号：哪种组合更好",
            "sigma_weekly_pct": round(sigma * 100, 2),
            "signal": "固定13周方向信号（商品9维多数票滚动标定，无前视）",
            "scan_N": NS,
            "valid_n_2025": len(v25), "valid_n_2026": len(v26),
            "boundary": ("方向=13周信号判N周后涨跌；区间中心=±0.3×半宽、半宽=σ√N；"
                         "pure=无信号居中区间命中；excess=hit−pure 为信号增量价值；"
                         "效率=excess/宽度；alwaysUp=N周后实际上涨比例作方向基准；"
                         "样本2025+2026跨年，滚动标定仅用当周历史；非买卖建议(R1/R5/R6)。"),
        },
        "table": table,
        "ranking": {
            "by_signal_excess": [x["n"] for x in by_excess],
            "by_efficiency": [x["n"] for x in by_eff],
            "by_direction": [x["n"] for x in by_dir],
            "best": best,
        },
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"落盘 {OUT}\n")
    print(f"{'N周':>4} {'方向%':>7} {'超额dir':>8} {'同周期dir':>9} {'宽pp':>6} {'命中%':>7} {'pure%':>7} {'增量pp':>7} {'效率':>7} {'n':>5}")
    for x in table:
        print(f"{x['n']:>4} {x['dir_pct']:>7} {x['dir_excess_pp']:>8} "
              f"{str(x['self_sig_dir_pct']):>9} {x['width_pp']:>6} {x['hit_pct']:>7} "
              f"{x['pure_pct']:>7} {x['excess_hit_pp']:>7} {x['efficiency']:>7} {x['n_obs']:>5}")
    print("\n最优：", best)


if __name__ == "__main__":
    main()
