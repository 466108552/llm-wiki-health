#!/usr/bin/env python3
"""TRENDROLL-020：near 全整数档 5~40 的「参数平原 / 边际笔质量 / 前后段」诊断。

回答：「只做① 且 M1×M5，near 哪三档最合适」——不只看单档数字，要看
  1) 参数平原：±2 邻域平均（消除 13% 这种单点凸起）
  2) 边际笔质量：near 放宽 1% 新放进来的那批交易，胜率/均值是否还为正
  3) 前后段一致：2012-19 vs 2020-26
  4) 闸门有效性：覆盖日占比（near 太大 → 退化为无闸门）
口径同 019（013 支撑线 + 009 离场，只做①，M1×M5）。
非买卖建议。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_rolling_trendline_backtest as B
import scan_near_m1m5 as S

NEARS = list(range(5, 41))
PAIR = (1, 5)
ONLY = dict(B.NEAR_PAIR_ONLY)


def main():
    raw, hq, lines = S.build()
    iA = max(i for i, b in enumerate(raw) if b["date"] <= "2019-12-31")
    rawA, linesA = raw[:iA + 1], lines[:iA + 1]

    rows = {}
    for nv in NEARS:
        r = B.simulate(raw, lines, hq, near=nv, entry_near_pair=PAIR, with_series=True, **ONLY)
        tr = r["trades"]
        dd = [s for s in r["daily"] if s.get("d_sup") is not None]
        a = B.simulate(rawA, linesA, hq, near=nv, entry_near_pair=PAIR, **ONLY)
        b_ = B.simulate(raw, lines, hq, near=nv, start="2020-01-01", entry_near_pair=PAIR, **ONLY)
        rows[nv] = {
            "n": r["n"], "win": r["win"], "ret": r["ret"], "mdd": r["mdd"],
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
            "expo": r["expo"], "avg_hold": r["avg_hold"],
            "avg_trade": round(sum(t["r"] for t in tr) / len(tr), 2) if tr else 0,
            "worst": min((t["r"] for t in tr), default=0),
            "win_ci": B.wilson_ci(r["n"], round(r["win"] * r["n"] / 100)),
            "cov": round(100 * sum(1 for s in dd if 0 <= s["d_sup"] <= nv) / len(dd), 1),
            "A": {"n": a["n"], "win": a["win"], "ret": a["ret"]},
            "B": {"n": b_["n"], "win": b_["win"], "ret": b_["ret"]},
            "entries": [t["e"] for t in tr],
            "trades": tr,
        }
        print(f"near={nv:>2} n={rows[nv]['n']:>2} win={rows[nv]['win']:>5}% ret={rows[nv]['ret']:>8.2f}% "
              f"mdd={rows[nv]['mdd']:>5.2f}% ca={rows[nv]['calmar']:>5.2f} at={rows[nv]['avg_trade']:>5.2f}% "
              f"cov={rows[nv]['cov']:>5.1f}% A={rows[nv]['A']['win']:>4}% B={rows[nv]['B']['win']:>4}%", flush=True)

    # 邻域平滑：±2 档（含自身）的胜率/收益/calmar 均值
    smooth = {}
    for nv in NEARS:
        ks = [k for k in range(nv - 2, nv + 3) if k in rows]
        smooth[nv] = {
            "win": round(sum(rows[k]["win"] for k in ks) / len(ks), 2),
            "ret": round(sum(rows[k]["ret"] for k in ks) / len(ks), 2),
            "calmar": round(sum(rows[k]["calmar"] for k in ks) / len(ks), 2),
            "n_avg": round(sum(rows[k]["n"] for k in ks) / len(ks), 1),
        }

    # 边际笔：near 从 k-1 放宽到 k 时新进来的交易质量
    marg = {}
    for nv in NEARS:
        if nv - 1 not in rows:
            continue
        prev = {t["e"] for t in rows[nv - 1]["trades"]}
        new = [t for t in rows[nv]["trades"] if t["e"] not in prev]
        if new:
            marg[nv] = {
                "add_n": len(new),
                "win": round(100 * sum(1 for t in new if t["r"] > 0) / len(new), 1),
                "avg_r": round(sum(t["r"] for t in new) / len(new), 2),
                "sum_r": round(sum(t["r"] for t in new), 2),
                "list": [(t["e"], t["entry_ds"], t["r"]) for t in new],
            }
        else:
            marg[nv] = {"add_n": 0, "win": None, "avg_r": None, "sum_r": 0, "list": []}

    # 多目标综合排名（越小越好）：胜率、收益、calmar、后段收益、平滑胜率
    import statistics as st

    def rank_of(fn):
        order = sorted(NEARS, key=lambda k: fn(k), reverse=True)
        return {k: order.index(k) + 1 for k in NEARS}

    rk = {"win": rank_of(lambda k: rows[k]["win"]),
          "ret": rank_of(lambda k: rows[k]["ret"]),
          "calmar": rank_of(lambda k: rows[k]["calmar"]),
          "Bret": rank_of(lambda k: rows[k]["B"]["ret"]),
          "Bwin": rank_of(lambda k: rows[k]["B"]["win"]),
          "smooth_win": rank_of(lambda k: smooth[k]["win"])}
    comp = {k: round(sum(rk[m][k] for m in rk) / len(rk), 1) for k in NEARS}

    out = {"meta": {"id": "TRENDROLL-020", "pair": "M1×M5", "nears": NEARS, "cost": B.COST,
                    "entry": "① near 且 MA1×MA5 金叉（②③关）", "smooth_win": 2},
           "rows": {str(k): {x: v[x] for x in v if x != "trades"} for k, v in rows.items()},
           "smooth": {str(k): v for k, v in smooth.items()},
           "marg": {str(k): v for k, v in marg.items()},
           "rank": {m: {str(k): v for k, v in rk[m].items()} for m in rk},
           "comp": {str(k): v for k, v in comp.items()}}
    p = B.META / "rolling-trendline-m1m5-near-grid.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("written", p)

    print("\n=== 综合分（6 项排名均值，越小越好）Top12 ===")
    for k in sorted(NEARS, key=lambda x: comp[x])[:12]:
        print(f"near={k:>2} comp={comp[k]:>5.1f}  win={rows[k]['win']:>4}%(#{rk['win'][k]:>2}) "
              f"ret={rows[k]['ret']:>7.1f}%(#{rk['ret'][k]:>2}) ca={rows[k]['calmar']:>5.2f}(#{rk['calmar'][k]:>2}) "
              f"Bwin={rows[k]['B']['win']:>4}%(#{rk['Bwin'][k]:>2}) Bret={rows[k]['B']['ret']:>6.1f}%(#{rk['Bret'][k]:>2}) "
              f"smoothWin={smooth[k]['win']:>5}(#{rk['smooth_win'][k]:>2})")

    print("\n=== 边际新增笔（near k-1 → k 新放进来的交易）===")
    for k in NEARS:
        if k not in marg:
            continue
        m = marg[k]
        if not m["add_n"]:
            continue
        print(f"near={k-1}→{k}: +{m['add_n']:>2} 笔 胜率 {m['win']:>5}% 均值 {m['avg_r']:>6.2f}% 合计 {m['sum_r']:>7.2f}%  "
              + ", ".join(f"{e}({ds}%,{r:+.1f})" for e, ds, r in m["list"])[:150])


if __name__ == "__main__":
    main()
