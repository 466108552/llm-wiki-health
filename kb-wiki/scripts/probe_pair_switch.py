#!/usr/bin/env python3
"""条件式检验：M5×30 是否只该在「M5×72 的线已经太远」时启用？

背景：STABILITY-001（20 标扩样）显示 M5×30 全样本只 1/20 达标、drift 0/20 更优、brk 1/20 更优。
但分段时间发现 `early` 段（2010~2018）M5×72 的 d 中位高达 **14.5%**（线离现价太远、当不了止损），
M5×30 拉回 **6.6%**。所以真假设不是「30 更好」，而是：

    H: M5×30 的价值 = 补救 · 只在 d72 过大时启用；d72 合格时换成 30 反而更差

本探针在同一批 T 点上**逐 T 配对**（两个口径的线在同一 T 同时算），按 **d72 分箱**，
比较 M5×30 相对 M5×72 的 brk20 / after20 / drift。配对比较可消除标的与时间差异。

🚨 前视红线：逐 T 只用 raw[:T+1]；drift 用 T+20 的 raw[:T+21] 重建，与该 T 的延长线比。

用法：python3 scripts/probe_pair_switch.py [--symbols ...] [--step 20]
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

BINS = [(0, 6), (6, 12), (12, 20), (20, 10 ** 6)]
BIN_LAB = ["d72<6%", "6~12%", "12~20%", ">20%"]

# 🚨 用户问的正是这一维：「只新端点没有出现的那段时间」= age72（末次 M5×72 交叉距今）
AGE_BINS = [(0, 20), (20, 40), (40, 60), (60, 10 ** 6)]
AGE_LAB = ["age≤20", "20~40", "40~60", "age>60"]


def bin_of(d):
    for (lo, hi), lab in zip(BINS, BIN_LAB):
        if lo <= d < hi:
            return lab
    return BIN_LAB[-1]


def abin_of(a):
    if a is None:
        return None
    for (lo, hi), lab in zip(AGE_BINS, AGE_LAB):
        if lo <= a < hi:
            return lab
    return AGE_LAB[-1]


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


def eval_line(closes, T, px, sl, horizon):
    n = len(closes)
    c0 = closes[T]
    brk = None
    for j in range(1, horizon + 1):
        if T + j >= n:
            break
        if closes[T + j] < px + sl * j:
            brk = j
            break
    after = dd = None
    if brk:
        j2 = min(T + brk + horizon, n - 1)
        after = 100 * (closes[j2] / closes[T + brk] - 1)
        seg = closes[T + brk: j2 + 1]
        if seg:
            dd = 100 * (min(seg) / closes[T + brk] - 1)
    return brk, after, dd


def run(syms, step=20, horizon=20, fast=(5, 30)):
    out = {}
    for sym in syms:
        raw = P.load_series(sym, "raw")
        n = len(raw)
        closes = [b["close"] for b in raw]
        rows = []
        for T in range(400, n - horizon, step):
            epsT = P.build_endpoints(raw[: T + 1])
            s72 = build_pair(raw[: T + 1], 5, 72, eps=epsT)
            s30 = build_pair(raw[: T + 1], fast[0], fast[1], eps=epsT)
            v72, v30 = sup_of(s72), sup_of(s30)
            if not v72 or not v30:
                continue
            c72, c30 = s72["crosses"], s30["crosses"]
            age72 = (T - c72[-1][2]) if c72 else None
            age30 = (T - c30[-1][2]) if c30 else None
            d72 = 100 * (closes[T] / v72[0] - 1)
            d30 = 100 * (closes[T] / v30[0] - 1)
            b72, a72, dd72 = eval_line(closes, T, v72[0], v72[1], horizon)
            b30, a30, dd30 = eval_line(closes, T, v30[0], v30[1], horizon)
            # drift：T+horizon 用同口径重建，与该 T 延长线比（归一化 %）
            T2 = T + horizon
            eps2 = P.build_endpoints(raw[: T2 + 1])
            r72 = sup_of(build_pair(raw[: T2 + 1], 5, 72, eps=eps2))
            r30 = sup_of(build_pair(raw[: T2 + 1], fast[0], fast[1], eps=eps2))
            dr72 = 100 * abs(v72[0] + v72[1] * horizon - r72[0]) / closes[T2] if r72 else None
            dr30 = 100 * abs(v30[0] + v30[1] * horizon - r30[0]) / closes[T2] if r30 else None
            rows.append(dict(T=T, age72=age72, age30=age30, d72=d72, d30=d30,
                             b72=b72, b30=b30, a72=a72, a30=a30, dd72=dd72, dd30=dd30,
                             dr72=dr72, dr30=dr30))
        out[sym] = rows
        print(f"  跑 {sym} … {len(rows)} 个 T 点", flush=True)
    return out


def report(out, horizon=20):
    allrows = [r for v in out.values() for r in v]
    print(f"\n{'═'*104}\nL1 按 d72 分箱配对比较（{len(allrows)} 个 T 点，{len(out)} 标的）")
    print(f"  {'d72 箱':<10}{'样本':>6}{'d72中位':>9}{'d30中位':>9}"
          f"{'brk72':>8}{'brk30':>8}{'Δbrk':>8}{'after72':>9}{'after30':>9}{'drift72':>8}{'drift30':>8}")
    for lab in BIN_LAB:
        R = [r for r in allrows if bin_of(r["d72"]) == lab]
        if len(R) < 30:
            print(f"  {lab:<10}{len(R):>6}   样本不足")
            continue
        b72 = 100 * sum(1 for r in R if r["b72"]) / len(R)
        b30 = 100 * sum(1 for r in R if r["b30"]) / len(R)
        a72 = [r["a72"] for r in R if r["a72"] is not None]
        a30 = [r["a30"] for r in R if r["a30"] is not None]
        d72 = [r["dr72"] for r in R if r["dr72"] is not None]
        d30 = [r["dr30"] for r in R if r["dr30"] is not None]
        print(f"  {lab:<10}{len(R):>6}{st.median([r['d72'] for r in R]):>9.1f}"
              f"{st.median([r['d30'] for r in R]):>9.1f}"
              f"{b72:>7.1f}%{b30:>7.1f}%{b30-b72:>+7.1f}pp"
              f"{(st.mean(a72) if a72 else float('nan')):>+8.1f}%"
              f"{(st.mean(a30) if a30 else float('nan')):>+8.1f}%"
              f"{(st.median(d72) if d72 else float('nan')):>8.2f}"
              f"{(st.median(d30) if d30 else float('nan')):>8.2f}")

    # ═══ L1b 按 age72 分箱（用户真场景：新端点未出现的空窗长度） ═══
    print(f"\n{'═'*104}\nL1b 按 age72 分箱配对比较（空窗越长，M5×30 是否越有用）")
    print(f"  {'age72 箱':<10}{'样本':>6}{'占比':>6}{'d72中位':>9}{'d30中位':>9}"
          f"{'brk72':>8}{'brk30':>8}{'Δbrk':>8}{'after72':>9}{'after30':>9}{'dr72':>7}{'dr30':>7}")
    for lab in AGE_LAB:
        R = [r for r in allrows if abin_of(r["age72"]) == lab]
        if len(R) < 30:
            print(f"  {lab:<10}{len(R):>6}   样本不足")
            continue
        b72 = 100 * sum(1 for r in R if r["b72"]) / len(R)
        b30 = 100 * sum(1 for r in R if r["b30"]) / len(R)
        a72 = [r["a72"] for r in R if r["a72"] is not None]
        a30 = [r["a30"] for r in R if r["a30"] is not None]
        d72 = [r["dr72"] for r in R if r["dr72"] is not None]
        d30 = [r["dr30"] for r in R if r["dr30"] is not None]
        print(f"  {lab:<10}{len(R):>6}{100*len(R)/len(allrows):>5.1f}%"
              f"{st.median([r['d72'] for r in R]):>9.1f}"
              f"{st.median([r['d30'] for r in R]):>9.1f}"
              f"{b72:>7.1f}%{b30:>7.1f}%{b30-b72:>+7.1f}pp"
              f"{(st.mean(a72) if a72 else float('nan')):>+8.1f}%"
              f"{(st.mean(a30) if a30 else float('nan')):>+8.1f}%"
              f"{(st.median(d72) if d72 else float('nan')):>7.2f}"
              f"{(st.median(d30) if d30 else float('nan')):>7.2f}")

    # ═══ L1c age 与 d 的交叉：长空窗里线到底远不远 ═══
    print(f"\n{'═'*104}\nL1c age72 × d72 交叉（长空窗是否必然「线太远」）")
    print(f"  {'age72 箱':<10}" + "".join(f"{x:>14}" for x in ("d72中位", "d72>12%占比", "d30中位")))
    for lab in AGE_LAB:
        R = [r for r in allrows if abin_of(r["age72"]) == lab]
        if len(R) < 30:
            continue
        far = 100 * sum(1 for r in R if r["d72"] > 12.0) / len(R)
        print(f"  {lab:<10}{st.median([r['d72'] for r in R]):>14.1f}{far:>13.1f}%"
              f"{st.median([r['d30'] for r in R]):>14.1f}")

    # L2 逐标一致性：只看 d72>12% 子样本
    print(f"\n{'═'*104}\nL2 逐标一致性（仅 d72>12% 子样本：线太远的场景）")
    print(f"  {'标的':<9}{'样本':>6}{'brk72':>8}{'brk30':>8}{'Δbrk':>8}"
          f"{'after72':>9}{'after30':>9}{'drift30':>9}{'判定':>6}")
    win = tot = 0
    for sym, rows in out.items():
        R = [r for r in rows if r["d72"] > 12.0]
        if len(R) < 10:
            print(f"  {sym:<9}{len(R):>6}   样本不足")
            continue
        b72 = 100 * sum(1 for r in R if r["b72"]) / len(R)
        b30 = 100 * sum(1 for r in R if r["b30"]) / len(R)
        a72 = [r["a72"] for r in R if r["a72"] is not None]
        a30 = [r["a30"] for r in R if r["a30"] is not None]
        d30 = [r["dr30"] for r in R if r["dr30"] is not None]
        better = b30 <= b72 + 5
        win += better
        tot += 1
        print(f"  {sym:<9}{len(R):>6}{b72:>7.1f}%{b30:>7.1f}%{b30-b72:>+7.1f}pp"
              f"{(st.mean(a72) if a72 else float('nan')):>+8.1f}%"
              f"{(st.mean(a30) if a30 else float('nan')):>+8.1f}%"
              f"{(st.median(d30) if d30 else float('nan')):>9.2f}"
              f"{'✅' if better else '❌':>6}")
    print(f"  d72>12% 子样本上 brk30 ≤ brk72+5pp 的标的：{win}/{tot}")

    # L3 时间分半：d72>12% 场景在前后半段是否都存在且同向
    print(f"\n{'═'*104}\nL3 时间分半（d72>12% 子样本的 Δbrk，前后半段）")
    for sym, rows in out.items():
        if len(rows) < 40:
            continue
        mid = st.median([r["T"] for r in rows])
        parts = {}
        for nm, sel in (("early", lambda r: r["T"] < mid), ("late", lambda r: r["T"] >= mid)):
            R = [r for r in rows if sel(r) and r["d72"] > 12.0]
            if len(R) < 8:
                parts[nm] = None
                continue
            b72 = 100 * sum(1 for r in R if r["b72"]) / len(R)
            b30 = 100 * sum(1 for r in R if r["b30"]) / len(R)
            parts[nm] = (b30 - b72, len(R))
        e, l = parts.get("early"), parts.get("late")
        fmt = lambda x: f"{x[0]:+.1f}pp(n={x[1]})" if x else "样本不足"
        print(f"  {sym:<9} early {fmt(e):<18} late {fmt(l):<18}")


    # ═══ L4 逐标一致性：只看 age72>60（真空窗）════
    print(f"\n{'═'*104}\nL4 逐标一致性（仅 age72>60 子样本：新端点久未出现的真空窗）")
    print(f"  {'标的':<9}{'样本':>6}{'age中位':>8}{'d72':>7}{'d30':>7}"
          f"{'brk72':>8}{'brk30':>8}{'Δbrk':>8}{'after72':>9}{'after30':>9}{'dr30':>7}{'判定':>6}")
    win = tot = 0
    for sym, rows in out.items():
        R = [r for r in rows if r["age72"] is not None and r["age72"] > 60]
        if len(R) < 10:
            print(f"  {sym:<9}{len(R):>6}   样本不足")
            continue
        b72 = 100 * sum(1 for r in R if r["b72"]) / len(R)
        b30 = 100 * sum(1 for r in R if r["b30"]) / len(R)
        a72 = [r["a72"] for r in R if r["a72"] is not None]
        a30 = [r["a30"] for r in R if r["a30"] is not None]
        d30 = [r["dr30"] for r in R if r["dr30"] is not None]
        d72m, d30m = st.median([r["d72"] for r in R]), st.median([r["d30"] for r in R])
        # 判据：线被拉回有效区（d30 落在 6~12%）且 brk 不恶化超 10pp，且 after 不转负
        ok = (6.0 <= d30m < 12.0) and (b30 <= b72 + 10) and (not a30 or st.mean(a30) > 0)
        win += ok
        tot += 1
        print(f"  {sym:<9}{len(R):>6}{st.median([r['age72'] for r in R]):>8.0f}"
              f"{d72m:>7.1f}{d30m:>7.1f}{b72:>7.1f}%{b30:>7.1f}%{b30-b72:>+7.1f}pp"
              f"{(st.mean(a72) if a72 else float('nan')):>+8.1f}%"
              f"{(st.mean(a30) if a30 else float('nan')):>+8.1f}%"
              f"{(st.median(d30) if d30 else float('nan')):>7.2f}"
              f"{'✅' if ok else '❌':>6}")
    print(f"  age72>60 子样本达标（d30∈6~12% 且 Δbrk≤+10pp 且 after>0）：{win}/{tot}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=None)
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--horizon", type=int, default=20)
    ap.add_argument("--fast", default="5x30")
    ap.add_argument("--tag", default="_s20")
    args = ap.parse_args()
    syms = tuple(x.strip() for x in args.symbols.split(",")) if args.symbols else SYMS
    fast = tuple(int(x) for x in args.fast.split("x"))
    print(f"配对探针：M5×72 vs M5×{fast[1]}｜{len(syms)} 标的｜step={args.step}")
    out = run(syms, args.step, args.horizon, fast)
    report(out, args.horizon)
    meta = {s: v for s, v in out.items()}
    p = META / f"pair-switch-scan{args.tag}.json"
    p.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print(f"\n→ 已写 {p}")


if __name__ == "__main__":
    main()
