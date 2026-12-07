#!/usr/bin/env python3
"""条件式检验之二：M5×30 在「真空窗」里有没有**预警价值**？

背景：STABILITY-001 已否掉「M5×30 替代 M5×72」；配对探针按 d72 / age72 分箱也显示
换成 30 后 brk20 系统性升高（噪声变多）。但用户的真实诉求是「末端结构没出生时怎么处理」，
判据不该只是「跌破率高不高」，而应是：

    M5×30 是否能在 M5×72 还没跌破之前先跌破，并且这次「先跌」后来被 M5×72 证实？

于是定义三件事（全部逐 T、只用 raw[:T+1]，线用 T 时刻值向后延长 horizon 日，不重画）：

  1. **领先天数 lead** = j72 − j30（两者都跌破时；正值 = M30 更早）
  2. **命中率 hit** = M30 跌破且 M72 终将跌破 / M30 全部跌破  （M30 信号里有多少被证实）
  3. **漏报** = 只有 M72 跌破、M30 没跌破

只有在 age72 > --age-min（默认 60，即「新端点久未出现」）的 T 点上统计。

🚨 前视红线：逐 T 只用 raw[:T+1]，线的斜率按 T 时刻值线性延长，不读 T+1 之后的结构。
🚨 口径：这是**描述器**评测，不进回测、不产买卖指令。

用法：
  python3 scripts/probe_lead_time.py [--symbols ...] [--step 20] [--age-min 60]
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as P            # noqa: E402
import build_rolling_trendline_backtest as B  # noqa: E402

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
SYMS = ("000001", "000651", "000858", "002230", "002273", "002415", "002594", "600019",
        "600030", "600036", "600276", "600309", "600369", "600406", "600519", "600585",
        "600887", "601166", "601318", "601899")


def build_pair(raw, mf, ms, eps=None):
    if eps is None:
        eps = P.build_endpoints(raw)
    candles, crosses = B.build_synthetic_candles(raw, eps, mf, ms, confirm=P.FROZEN["ep_confirm"])
    syn = P.build_abc(candles, "realdate")
    pool = B.build_line_pool(raw, syn, max_skip=P.FROZEN["pool_max_skip"])
    lines = B.make_lines_pool(raw, pool, enforce_order=True, pick="tight")
    return {"crosses": crosses, "lines": lines}


def sup_of(stx):
    ln = stx["lines"][-1] if stx["lines"] else None
    if not ln or not ln.get("sup"):
        return None
    return ln["sup"]["px"], (ln["sup"].get("slope") or 0.0)


def first_break(closes, T, px, sl, horizon):
    n = len(closes)
    for j in range(1, horizon + 1):
        if T + j >= n:
            return None
        if closes[T + j] < px + sl * j:
            return j
    return None


def run(syms, step=20, horizon=20, age_min=60, fast=(5, 30)):
    out = {}
    for sym in syms:
        raw = P.load_series(sym, "raw")
        n = len(raw)
        closes = [b["close"] for b in raw]
        rows = []
        for T in range(400, n - horizon, step):
            epsT = P.build_endpoints(raw[: T + 1])
            s72 = build_pair(raw[: T + 1], 5, 72, eps=epsT)
            c72 = s72["crosses"]
            if not c72:
                continue
            age72 = T - c72[-1][2]
            if age72 <= age_min:                    # 只看真空窗
                continue
            s30 = build_pair(raw[: T + 1], fast[0], fast[1], eps=epsT)
            v72, v30 = sup_of(s72), sup_of(s30)
            if not v72 or not v30:
                continue
            j72 = first_break(closes, T, v72[0], v72[1], horizon)
            j30 = first_break(closes, T, v30[0], v30[1], horizon)
            rows.append(dict(
                T=T, age72=age72,
                d72=100 * (closes[T] / v72[0] - 1),
                d30=100 * (closes[T] / v30[0] - 1),
                j72=j72, j30=j30,
            ))
        out[sym] = rows
        print(f"  跑 {sym} … {len(rows)} 个真空窗 T 点", flush=True)
    return out


def agg_block(rows):
    """返回 (n, m30_only, both, m72_only, neither, lead中位, lead均值)"""
    n = len(rows)
    m30 = [r for r in rows if r["j30"] is not None]
    m72 = [r for r in rows if r["j72"] is not None]
    both = [r for r in rows if r["j30"] is not None and r["j72"] is not None]
    only30 = [r for r in rows if r["j30"] is not None and r["j72"] is None]
    only72 = [r for r in rows if r["j30"] is None and r["j72"] is not None]
    none = n - len(m30) - len(only72)
    leads = [r["j72"] - r["j30"] for r in both]
    return dict(n=n, m30=len(m30), m72=len(m72), both=len(both), only30=len(only30),
                only72=len(only72), none=none,
                lead_med=(st.median(leads) if leads else None),
                lead_mean=(st.mean(leads) if leads else None),
                lead_pos=(sum(1 for x in leads if x > 0)),
                lead_zero=(sum(1 for x in leads if x == 0)),
                lead_neg=(sum(1 for x in leads if x < 0)))


def report(out, horizon, age_min):
    allrows = [r for v in out.values() for r in v]
    print(f"\n{'═'*104}")
    print(f"L0 样本：age72>{age_min} 的 T 点共 {len(allrows)} 个，覆盖 {len(out)} 标的")
    A = agg_block(allrows)
    if not A["n"]:
        print("  样本为空")
        return
    print(f"  M30 跌破 {A['m30']} ({100*A['m30']/A['n']:.1f}%) ｜ M72 跌破 {A['m72']} ({100*A['m72']/A['n']:.1f}%)")
    print(f"  两者都跌破 {A['both']} ｜ 仅 M30 {A['only30']} ｜ 仅 M72 {A['only72']} ｜ 都不跌破 {A['none']}")

    print(f"\n{'═'*104}\nL1 预警价值：M30 先跌破 → M72 后来是否证实")
    hit = A["both"] / A["m30"] if A["m30"] else float("nan")
    prec = A["both"] / (A["both"] + A["only30"]) if (A["both"] + A["only30"]) else float("nan")
    print(f"  M30 跌破的 {A['m30']} 次里，{A['both']} 次 M72 最终也跌破 ⇒ **命中率 {100*hit:.1f}%**")
    print(f"  即 M30 有 {A['only30']} 次「假跌破」({100*(1-hit):.1f}%)")
    print(f"  M72 跌破的 {A['m72']} 次里，M30 漏报 {A['only72']} 次 ⇒ **漏报率 {100*A['only72']/A['m72']:.1f}%**" if A["m72"] else "")
    if A["lead_med"] is not None:
        print(f"  两者都跌破时领先天数：中位 {A['lead_med']:.0f} 日、均值 {A['lead_mean']:+.1f} 日"
              f"（早 {A['lead_pos']} / 同日 {A['lead_zero']} / 晚 {A['lead_neg']}）")

    print(f"\n{'═'*104}\nL2 逐标（真空窗内）")
    print(f"  {'标的':<9}{'样本':>5}{'d72':>7}{'d30':>7}{'M30跌破':>8}{'命中率':>8}"
          f"{'假跌':>7}{'漏报':>7}{'领先中位':>9}{'早/同/晚':>12}")
    wins = []
    for sym, rows in out.items():
        if len(rows) < 10:
            print(f"  {sym:<9}{len(rows):>5}   样本不足")
            continue
        B_ = agg_block(rows)
        hit = 100 * B_["both"] / B_["m30"] if B_["m30"] else float("nan")
        miss = 100 * B_["only72"] / B_["m72"] if B_["m72"] else float("nan")
        lead = f"{B_['lead_med']:.0f}" if B_["lead_med"] is not None else "—"
        B_plus = (B_["lead_pos"], B_["lead_zero"], B_["lead_neg"])
        print(f"  {sym:<9}{B_['n']:>5}{st.median([r['d72'] for r in rows]):>7.1f}"
              f"{st.median([r['d30'] for r in rows]):>7.1f}"
              f"{100*B_['m30']/B_['n']:>7.1f}%{hit:>7.1f}%"
              f"{B_['only30']:>7}{B_['only72']:>7}{lead:>9}"
              f"{f'{B_plus[0]}/{B_plus[1]}/{B_plus[2]}':>12}")
        wins.append((sym, hit))
    if wins:
        print(f"\n  命中率 ≥50% 的标的：{sum(1 for _, h in wins if h >= 50)}/{len(wins)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=None)
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--horizon", type=int, default=20)
    ap.add_argument("--age-min", type=int, default=60)
    ap.add_argument("--fast", default="5x30")
    ap.add_argument("--tag", default="_age20")
    args = ap.parse_args()
    syms = tuple(x.strip() for x in args.symbols.split(",")) if args.symbols else SYMS
    fast = tuple(int(x) for x in args.fast.split("x"))
    print(f"领先性探针：M5×72 vs M5×{fast[1]}｜{len(syms)} 标的｜step={args.step}｜age72>{args.age_min}")
    out = run(syms, args.step, args.horizon, args.age_min, fast)
    report(out, args.horizon, args.age_min)
    p = META / f"lead-time-scan{args.tag}.json"
    p.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"\n→ 已写 {p}")


if __name__ == "__main__":
    main()
