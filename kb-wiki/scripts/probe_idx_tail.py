#!/usr/bin/env python3
"""指数末端规则探针：上证指数（sh000001）与深证成指（sz399001）该用哪条末端线？

背景：个股侧已否证「缩短慢线」（STABILITY-001 20 标 0/20、LEADTIME-001 真空窗 0/20）。
指数与个股结构不同（波动更低、无复权、成分平滑），必须在指数样本上单独实测，不能照搬。

本探针只回答三件事，全部在指数自己的样本上算：
  L0 当前状态：最新交易日的末次 M5×72 交叉、age72、支撑/压制线位置与 d，
                以及 M5×30 / M5×120 / M5×144 在同一天的位置（换不换线的直接依据）
  L1 距离闸门：按 d72 分箱的 brk20 / after20 / drift20，检验个股口径
                「d<6% 报废区、6~12% 唯一有效区」在指数上是否同构
  L2 换线率：T 时刻延长线 vs T+20 重建线的归一化偏差，≥5% 记为换线

🚨 前视红线：L1/L2 逐 T 只用 raw[:T+1]；L2 用 raw[:T+21] 重建，与该 T 的延长线比。
🚨 指数只有 2 个样本 ⇒ 结论只能表述为「两指数一致/不一致」，不得外推到个股。

用法：python3 scripts/probe_idx_tail.py [--symbols 000001,399001] [--step 20] [--tag _idx2]
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as P             # noqa: E402
import probe_pair_switch as PS                 # noqa: E402

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
IDX = ("000001", "399001")
CAND = [(5, 72), (5, 30), (5, 120), (5, 144)]
BINS = [(0, 6), (6, 12), (12, 20), (20, 10 ** 6)]
BIN_LAB = ["d<6%", "6~12%", "12~20%", ">20%"]


def line_at(raw, T, mf, ms):
    """返回 (sup, res, crosses)；sup/res = (px_at_T, slope) 或 None。"""
    eps = P.build_endpoints(raw[: T + 1])
    s = PS.build_pair(raw[: T + 1], mf, ms, eps=eps)
    ln = s["lines"][-1] if s["lines"] else None
    sup = res = None
    if ln:
        if ln.get("sup"):
            sup = (ln["sup"]["px"], ln["sup"].get("slope") or 0.0)
        if ln.get("res"):
            res = (ln["res"]["px"], ln["res"].get("slope") or 0.0)
    return sup, res, s["crosses"]


def bin_of(d):
    for (lo, hi), lab in zip(BINS, BIN_LAB):
        if lo <= d < hi:
            return lab
    return BIN_LAB[-1]


def l0_now(sym):
    raw = P.load_series(sym, "raw")
    n = len(raw)
    T = n - 1
    closes = [b["close"] for b in raw]
    lows = [b["low"] for b in raw]
    print(f"\n{'═'*100}\nL0 {sym} 当前末端状态（T = {raw[T]['date']}，收盘 {closes[T]:.2f}）")
    print(f"  {'口径':<10}{'末次交叉':>12}{'age':>6}{'支撑线@T':>12}{'d_sup':>8}"
          f"{'压制线@T':>12}{'d_res':>8}{'V4底线':>10}")
    for mf, ms in CAND:
        sup, res, cr = line_at(raw, T, mf, ms)
        if not cr or not sup:
            print(f"  M5×{ms:<6}{'—':>12}{'—':>6}{'—':>12}{'—':>8}{'—':>12}{'—':>8}{'—':>10}")
            continue
        c0 = cr[-1][2]
        age = T - c0
        d_sup = 100 * (closes[T] / sup[0] - 1) if sup[0] else float("nan")
        d_res = 100 * (closes[T] / res[0] - 1) if res else float("nan")
        v4 = min(lows[c0: T + 1])
        print(f"  M5×{ms:<6}{raw[c0]['date']:>12}{age:>6}{sup[0]:>12.2f}{d_sup:>+7.1f}%"
              f"{(res[0] if res else float('nan')):>12.2f}{d_res:>+7.1f}%{v4:>10.2f}")
    return {}


def l1_bins(sym, step=20, horizon=20):
    raw = P.load_series(sym, "raw")
    n = len(raw)
    closes = [b["close"] for b in raw]
    rows = []
    for T in range(400, n - horizon, step):
        sup, _, _ = line_at(raw, T, 5, 72)
        if not sup:
            continue
        d = 100 * (closes[T] / sup[0] - 1)
        brk, after, dd = PS.eval_line(closes, T, sup[0], sup[1], horizon)
        T2 = T + horizon
        sup2, _, _ = line_at(raw, T2, 5, 72)
        dr = (100 * abs(sup[0] + sup[1] * horizon - sup2[0]) / closes[T2]) if sup2 else None
        rows.append(dict(d=d, brk=brk, after=after, dd=dd, dr=dr))
    print(f"\n{'═'*100}\nL1 {sym} 距离闸门（{len(rows)} 个 T 点，step={step}，horizon={horizon}）")
    print(f"  {'d72 箱':<10}{'n':>5}{'占比':>7}{'brk20':>8}{'after':>8}{'dd':>8}{'drift':>8}")
    for lab in BIN_LAB:
        R = [r for r in rows if bin_of(r["d"]) == lab]
        if not R:
            print(f"  {lab:<10}{0:>5}   样本不足")
            continue
        b = 100 * sum(1 for r in R if r["brk"]) / len(R)
        a = [r["after"] for r in R if r["after"] is not None]
        d_ = [r["dd"] for r in R if r["dd"] is not None]
        g = [r["dr"] for r in R if r["dr"] is not None]
        print(f"  {lab:<10}{len(R):>5}{100*len(R)/len(rows):>6.1f}%{b:>7.1f}%"
              f"{(st.mean(a) if a else float('nan')):>+8.2f}"
              f"{(st.median(d_) if d_ else float('nan')):>+8.2f}"
              f"{(st.median(g) if g else float('nan')):>8.2f}")
    return rows


def l2_swap(sym, step=20, horizon=20):
    raw = P.load_series(sym, "raw")
    n = len(raw)
    closes = [b["close"] for b in raw]
    gaps = []
    for T in range(400, n - horizon, step):
        sup, _, _ = line_at(raw, T, 5, 72)
        sup2, _, _ = line_at(raw, T + horizon, 5, 72)
        if not sup or not sup2:
            continue
        gaps.append(100 * abs(sup[0] + sup[1] * horizon - sup2[0]) / closes[T + horizon])
    if not gaps:
        print(f"\n{'═'*100}\nL2 {sym} 换线率：样本为空")
        return {}
    ge1 = 100 * sum(1 for g in gaps if g >= 1.0) / len(gaps)
    ge5 = 100 * sum(1 for g in gaps if g >= 5.0) / len(gaps)
    print(f"\n{'═'*100}\nL2 {sym} 延长线时效（{len(gaps)} 个配对，{horizon} 日后重建 vs 延长）")
    print(f"  归一化偏差：中位 {st.median(gaps):.2f}%｜均值 {st.mean(gaps):.2f}%｜"
          f"P90 {sorted(gaps)[int(len(gaps)*0.9)]:.2f}%｜max {max(gaps):.2f}%")
    print(f"  ≥1% 占 {ge1:.1f}%｜**≥5%（换线）占 {ge5:.1f}%**")
    return dict(n=len(gaps), med=st.median(gaps), ge1=ge1, ge5=ge5, mx=max(gaps))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=None)
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--horizon", type=int, default=20)
    ap.add_argument("--tag", default="_idx2")
    a = ap.parse_args()
    syms = tuple(a.symbols.split(",")) if a.symbols else IDX
    print(f"指数末端规则探针：{len(syms)} 标的｜step={a.step}｜horizon={a.horizon}")
    out = {}
    for sym in syms:
        out[sym] = dict(bins=l1_bins(sym, a.step, a.horizon),
                        swap=l2_swap(sym, a.step, a.horizon))
        l0_now(sym)
    p = META / f"idx-tail-scan{a.tag}.json"
    p.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"\n→ 已写 {p}")


if __name__ == "__main__":
    main()
