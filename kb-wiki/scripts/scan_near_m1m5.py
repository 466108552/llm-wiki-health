#!/usr/bin/env python3
"""TRENDROLL-019：只做①（近支撑 + M1×M5 金叉）时，near 取哪一档更好。

口径完全沿用 017/018：
  - 支撑线 = 94 根合成K线 → 缠论(min_gap=2) → 25 端点 → 95 条候选（相邻+跳连 skip<=4）
             → pick="hits"（LINE_HIT_TOL=2%）逐日延长、无前视
  - 入场 = ① 近支撑 0<=d_sup<=near% 且 MA1 金叉 MA5（M1=当日收盘价）；②③ 放量分支全关
  - 离场 = 009 主档（MA5 死叉 M12 且放量/M12向下；MA5 死叉 M72 无条件）
  - 信号/线距用 raw，收益用 hfq，成本单边 0.1%/回合，起点 2012-01-01
非买卖建议。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_rolling_trendline_backtest as B

NEARS = (5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 22, 25, 30, 35, 40)
PAIR = (1, 5)
ONLY = dict(B.NEAR_PAIR_ONLY)


def build():
    raw = B.load("600309-daily-2010-raw.json")
    hfq = B.load("600309-daily-2010-hfq.json")
    hq = {b["date"]: b["close"] for b in hfq}
    eps_d = B.daily_endpoints(raw, "close", 4, B.CONFIRM_D)
    candles, _ = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
    syn = B.synth_abc(candles, B.SYN_GAP, merge=False)
    pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
    lines = B.make_lines_pool(raw, pool, True, "hits", B.LINE_HIT_TOL)
    return raw, hq, lines


def stats(r):
    tr = r["trades"]
    n = len(tr)
    wins = [t["r"] for t in tr if t["r"] > 0]
    loss = [t["r"] for t in tr if t["r"] <= 0]
    pf = (sum(wins) / abs(sum(loss))) if loss and sum(loss) != 0 else None
    avg = sum(t["r"] for t in tr) / n if n else 0
    hold = sum(t["d"] for t in tr) / n if n else 0
    ci = B.wilson_ci(n, round(r["win"] * n / 100)) if n else (0, 0)
    ys = B.yearly_stats(tr)
    pos_years = sum(1 for v in ys if v["sum_r"] > 0)
    return {
        "n": n, "win": r["win"], "win_ci": ci, "ret": r["ret"], "excess": r["excess"],
        "mdd": r["mdd"], "expo": r["expo"], "avg_hold": round(hold, 1),
        "avg_trade": round(avg, 2), "pf": round(pf, 2) if pf else None,
        "best": max((t["r"] for t in tr), default=0), "worst": min((t["r"] for t in tr), default=0),
        "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
        "pos_years": pos_years, "years": len(ys),
        "trades": tr,
    }


def main():
    raw, hq, lines = build()
    rows = {}
    for nv in NEARS:
        r = B.simulate(raw, lines, hq, near=nv, entry_near_pair=PAIR, **ONLY)
        rows[str(nv)] = stats(r)
        print(f"near={nv:>3}% n={rows[str(nv)]['n']:>3} win={rows[str(nv)]['win']:>5}% "
              f"ret={rows[str(nv)]['ret']:>8.2f}% mdd={rows[str(nv)]['mdd']:>5.2f}% "
              f"calmar={rows[str(nv)]['calmar']}", flush=True)

    # 同 near 下 10 组排名（只做①），看 M1×M5 排第几
    rank = {}
    for nv in NEARS:
        tab = {}
        for a, b in B.NEAR_PAIRS:
            r = B.simulate(raw, lines, hq, near=nv, entry_near_pair=(a, b), **ONLY)
            tab[f"M{a}×M{b}"] = {"n": r["n"], "win": r["win"], "ret": r["ret"], "mdd": r["mdd"]}
        by_win = sorted(tab, key=lambda k: (-tab[k]["win"], -tab[k]["ret"]))
        by_ret = sorted(tab, key=lambda k: -tab[k]["ret"])
        rank[str(nv)] = {
            "win_rank": by_win.index("M1×M5") + 1,
            "ret_rank": by_ret.index("M1×M5") + 1,
            "win_champ": by_win[0], "ret_champ": by_ret[0],
            "table": tab,
        }

    # 成本敏感（0/0.05/0.10/0.15/0.20%）
    cost_sens = {}
    old = B.COST
    for nv in (8, 10, 12, 15, 20):
        cost_sens[str(nv)] = {}
        for c in (0.0, 0.0005, 0.001, 0.0015, 0.002):
            B.COST = c
            r = B.simulate(raw, lines, hq, near=nv, entry_near_pair=PAIR, **ONLY)
            cost_sens[str(nv)][f"{c*100:.2f}"] = {"n": r["n"], "win": r["win"], "ret": r["ret"], "mdd": r["mdd"]}
    B.COST = old

    # 分年
    yearly = {}
    for nv in (10, 12, 15, 20):
        r = B.simulate(raw, lines, hq, near=nv, entry_near_pair=PAIR, **ONLY)
        yearly[str(nv)] = B.yearly_stats(r["trades"])

    # 闸门覆盖度：有线段的日子里 0<=d_sup<=near 的占比（near 越大闸门越接近失效）
    cov = {}
    for nv in NEARS:
        r = B.simulate(raw, lines, hq, near=nv, entry_near_pair=PAIR, with_series=True, **ONLY)
        dd = [s for s in r["daily"] if s.get("d_sup") is not None]
        cov[str(nv)] = round(100 * sum(1 for s in dd if 0 <= s["d_sup"] <= nv) / len(dd), 1)

    # 前后段切分（防前段拟合）
    iA = max(i for i, b in enumerate(raw) if b["date"] <= "2019-12-31")
    rawA, linesA = raw[:iA + 1], lines[:iA + 1]
    seg = {}
    for nv in NEARS:
        a = B.simulate(rawA, linesA, hq, near=nv, entry_near_pair=PAIR, **ONLY)
        b_ = B.simulate(raw, lines, hq, near=nv, start="2020-01-01", entry_near_pair=PAIR, **ONLY)
        seg[str(nv)] = {
            "A": {"n": a["n"], "win": a["win"], "ret": a["ret"]},
            "B": {"n": b_["n"], "win": b_["win"], "ret": b_["ret"]},
        }

    # 鲁棒性：剔除贡献最大的 1/2/3 笔后重算复利（看收益是否只靠单笔）
    drop = {}
    for nv in NEARS:
        tr = rows[str(nv)]["trades"]
        srt = sorted(tr, key=lambda t: -t["r"])

        def re(k):
            nav = 1.0
            skip = {id(x) for x in srt[:k]}
            for t in tr:
                if id(t) in skip:
                    continue
                nav *= (1 + t["r"] / 100)
            return round((nav - 1) * 100, 2)
        drop[str(nv)] = {"d1": re(1), "d2": re(2), "d3": re(3)}

    # 闸门完全失效基准（near=100）
    no_gate = B.simulate(raw, lines, hq, near=100, entry_near_pair=PAIR, **ONLY)

    # 与三条 OR（011）/ M1×M4（017）对照
    refs = {
        "OR3_013": B.simulate(raw, lines, hq, near=12, entry_gold12_vol=True, entry_gold72_vol=True,
                              entry_vol_th=B.ENTRY_VOL_TH),
        "M1×M4_near12": B.simulate(raw, lines, hq, near=12, entry_near_pair=(1, 4), **ONLY),
        "M2×M4_near12": B.simulate(raw, lines, hq, near=12, entry_near_pair=(2, 4), **ONLY),
    }
    refs_out = {k: {x: v[x] for x in ("n", "win", "ret", "mdd", "excess")} for k, v in refs.items()}

    out = {
        "meta": {
            "id": "TRENDROLL-019",
            "generated": "2026-12-03",
            "symbol": "600309",
            "pair": "M1×M5",
            "entry": "① 近支撑 0<=d_sup<=near% 且 MA1 金叉 MA5（②③放量分支全关）",
            "exit": "MA5 死叉 M12 且(放量>=1.5 或 MA12[t]<MA12[t-10])；MA5 死叉 M72 无条件",
            "cost": 0.001,
            "start": B.TRADE_START,
            "nears": list(NEARS),
            "note": "支撑线口径同 013/017/018；d_sup 负值恒 0（支撑<=收盘）",
        },
        "rows": rows,
        "rank": rank,
        "cov": cov,
        "seg": seg,
        "drop": drop,
        "no_gate": {x: no_gate[x] for x in ("n", "win", "ret", "mdd", "excess")},
        "cost_sens": cost_sens,
        "yearly": yearly,
        "refs": refs_out,
    }
    p = B.META / "rolling-trendline-m1m5-near.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("written", p)

    print("\n=== 各 near 档排名（只做① 10 组中 M1×M5 的位置）===")
    for nv in NEARS:
        x = rank[str(nv)]
        print(f"near={nv:>3}% win_rank={x['win_rank']:>2}/10  ret_rank={x['ret_rank']:>2}/10  "
              f"win_champ={x['win_champ']:<7} ret_champ={x['ret_champ']}")


if __name__ == "__main__":
    main()
