#!/usr/bin/env python3
"""空窗期临时支撑线横向选型（GAPFILL-001）：末端端点未出生前，用什么更好？

背景（用户 2026-12-06 四十六轮）：
    四十五轮已证「末端支撑线延长线」可用，但代价是**死线 + 距现价被动收窄 + 跌破迟到**。
    用户追问「有没有更好的处理这种场景的办法」⇒ 本探针对同批 T 点做变体横向对比。

🚨 前视红线：末次交叉的合成K线 end_date 在未来、low 未知。
   所以「交叉锚点」只能用交叉**前**已出生的 prior 端点价（= candle.open），
   或交叉**后**到 T 为止的已实现最低价。禁用 candle.low。

七个变体（全部只用 raw[:T+1]）：
    V0  引擎末端 sup 斜率延长      —— 现状（合成K线 28 端点，死线）
    V1  日K末两底连线（斜率延长）   —— 更新快（端点 age 中位 4 日），但会回头改写
    V2  日K末两底水平（后底价）     —— V1 的去斜率版
    V3  max(V0, V1) 取近者          —— 双线并行，更敏感
    V4  交叉后至今最低价（只下移）  —— 「创交叉以来新低 = 破坏」结构定义
    V5  末次交叉前锚点价（水平）    —— 最正宗的「5叉72 前后高低点」前半
    V6  MA20                        —— 负对照（四十四轮已知：均线当离场全负）

指标（20 日窗口）：
    d_now   距线 %（可当止损的合理区间 4~12%）
    brk20   未来 20 日跌破率
    after20 跌破后 20 日收益（<0 = 真跌，止损有效）
    dd_aft  跌破后 20 日最低点续跌（更负 = 止损更值钱）
    drift   T 线 vs T+20 同口径重建线，在同一时刻的偏差 %（0 = 死线，大 = 乱跳）
    age     线龄 = T − 该线最后锚定日（中位，交易日）

用法：python3 scripts/probe_gap_fill.py [--symbol 002273] [--step 10]
"""
import argparse
import bisect
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as P            # noqa: E402

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
SYMS = ("002273", "600309", "600406")
BINS = [(0, 20), (21, 60), (61, 10 ** 9)]
BIN_LAB = ["0~20", "21~60", "61+"]
VARS = ["V0引擎延长", "V1日K双底连线", "V2日K双底水平", "V3双线取近",
        "V4交叉后新低", "V5交叉前锚", "V7斜率+日K底", "V8斜率+交叉低",
        "V11取远(V0/近20低)", "V9_2.5ATR", "V10_3.5ATR", "V6_MA20"]


DIST_BINS = [(None, 3), (3, 6), (6, 12), (12, None)]
DIST_LAB = ["<3%", "3~6%", "6~12%", ">12%"]


def dbin_of(d):
    for (lo, hi), lab in zip(DIST_BINS, DIST_LAB):
        if (lo is None or d >= lo) and (hi is None or d < hi):
            return lab
    return DIST_LAB[-1]


def bin_of(age):
    for (lo, hi), lab in zip(BINS, BIN_LAB):
        if lo <= age <= hi:
            return lab
    return BIN_LAB[-1]


def ma(v, n, i):
    return sum(v[i + 1 - n:i + 1]) / n if i + 1 >= n else None


def atr(raw, i, n=14):
    """真实波幅均值。i 时刻取值只用 raw[:i+1]，前视安全。"""
    if i < n:
        return None
    trs = []
    for k in range(i - n + 1, i + 1):
        c1 = raw[k - 1]["close"]
        trs.append(max(raw[k]["high"] - raw[k]["low"],
                       abs(raw[k]["high"] - c1), abs(raw[k]["low"] - c1)))
    return sum(trs) / n


# ── 各变体在 T 时刻的 (线价, 斜率, 锚定日 idx) ────────────────────────────
def v0_line(st_):
    ln = st_["lines"][-1] if st_["lines"] else None
    if not ln or not ln.get("sup"):
        return None
    return ln["sup"]["px"], (ln["sup"].get("slope") or 0.0), None


def v1_v2_from_eps(eps, T):
    """日K最后两个 bottom 端点 → 连线（V1）与水平（V2）。"""
    bots = [e for e in eps if e["kind"] == "bottom" and e["t"] <= T]
    if len(bots) < 2:
        return None, None
    a, b = bots[-2], bots[-1]
    span = b["t"] - a["t"]
    if span <= 0:
        return None, None
    sl = (b["price"] - a["price"]) / span
    px_at_T = b["price"] + sl * (T - b["t"])
    return (px_at_T, sl, b["t"]), (b["price"], 0.0, b["t"])


def v4_line(raw, cross_t, T):
    """交叉后至今已实现最低价（只下移）。前视安全。返回 (价, 0, 该低点 idx)。"""
    if cross_t is None or T <= cross_t:
        return None
    seg = raw[cross_t + 1: T + 1]
    if not seg:
        return None
    lo_i = min(range(len(seg)), key=lambda i: seg[i]["low"])
    return seg[lo_i]["low"], 0.0, cross_t + 1 + lo_i


def v7_line(eps, T, slope):
    """V7：老线斜率 + 最近日K底点重锚（斜率稳、截距跟上新低）。"""
    if slope is None:
        return None
    bots = [e for e in eps if e["kind"] == "bottom" and e["t"] <= T]
    if not bots:
        return None
    b = bots[-1]
    return b["price"] + slope * (T - b["t"]), slope, b["t"]


def v8_line(raw, cross_t, T, slope):
    """V8：老线斜率 + 交叉后最低点重锚（斜率稳、锚定已实现低点）。"""
    v4 = v4_line(raw, cross_t, T)
    if not v4 or slope is None:
        return None
    _, _, lo_t = v4
    return raw[lo_t]["low"] + slope * (T - lo_t), slope, lo_t


def v5_line(candles_by_cross, cross_t, T, raw):
    """末次交叉的 prior 端点价（= candle.open），水平。前视安全。"""
    if cross_t is None:
        return None
    c = candles_by_cross.get(cross_t)
    if not c:
        return None
    return c["open"], 0.0, cross_t


def l_check(raw, T, variants, horizon=20):
    """variants: name -> (px, sl, anchor_t) 静态线 | ("atr", k) 动态跟踪止损。"""
    n = len(raw)
    closes = [b["close"] for b in raw]
    c0 = closes[T]
    row = {}
    for name, v in variants.items():
        if not v:
            row[name] = None
            continue
        if v[0] == "atr":                       # 每日重算，无预判 ⇒ 不适用 drift
            k_atr = v[1]
            a0 = atr(raw, T)
            if not a0:
                row[name] = None
                continue
            px, sl, anchor_t = c0 - k_atr * a0, 0.0, None
            # 跟踪止损：止损位 = max(close[T..j]) − k×ATR(前一日)
            brk_at = None
            hi = c0
            for j in range(1, horizon + 1):
                if T + j >= n:
                    break
                hi = max(hi, closes[T + j - 1])
                aj1 = atr(raw, T + j - 1)
                if aj1 and closes[T + j] < hi - k_atr * aj1:
                    brk_at = j
                    break
            d = 100 * (c0 / px - 1)
            after = dd = None
            if brk_at:
                j2 = min(T + brk_at + horizon, n - 1)
                after = 100 * (closes[j2] / closes[T + brk_at] - 1)
                seg = closes[T + brk_at: min(T + brk_at + horizon, n - 1) + 1]
                if seg:
                    dd = 100 * (min(seg) / closes[T + brk_at] - 1)
            row[name] = dict(d=d, brk=brk_at is not None, after=after, dd=dd,
                             px=px, sl=0.0, anchor_t=None)
            continue
        px, sl, anchor_t = v
        brk_at = None
        for j in range(1, horizon + 1):
            if T + j >= n:
                break
            if closes[T + j] < px + sl * j:
                brk_at = j
                break
        d = 100 * (c0 / px - 1) if px else None
        after = dd = None
        if brk_at:
            j2 = min(T + brk_at + horizon, n - 1)
            after = 100 * (closes[j2] / closes[T + brk_at] - 1)
            seg = closes[T + brk_at: min(T + brk_at + horizon, n - 1) + 1]
            if seg:
                dd = 100 * (min(seg) / closes[T + brk_at] - 1)
        row[name] = dict(d=d, brk=brk_at is not None, after=after, dd=dd,
                         px=px, sl=sl, anchor_t=anchor_t)
    return row


def rebuild_variants(raw2, T2, cbr, cross_t2):
    """T+horizon 时刻用完全同口径重建，用于 drift（禁读代码，跑出来的）。"""
    st2 = P.build_structure(raw2, pick="tight")
    eps2 = st2["eps"]
    v0b = v0_line(st2)
    sl0b = v0b[1] if v0b else 0.0
    v = {"V0引擎延长": v0b,
         "V7斜率+日K底": v7_line(eps2, T2, sl0b),
         "V8斜率+交叉低": v8_line(raw2, cross_t2, T2, sl0b)}
    a, _ = v1_v2_from_eps(eps2, T2)
    v["V1日K双底连线"] = a
    v["V4交叉后新低"] = v4_line(raw2, cross_t2, T2)
    v["V5交叉前锚"] = v5_line(cbr, cross_t2, T2, raw2)
    return v, st2


def cross_index(candles, dates):
    """cross_date → bar idx 映射。"""
    out = {}
    for c in candles:
        try:
            out[dates.index(c["cross_date"])] = c
        except ValueError:
            continue
    return out


def run(sym, step=10, horizon=20):
    raw = P.load_series(sym, "raw")
    n = len(raw)
    dates = [b["date"] for b in raw]
    closes = [b["close"] for b in raw]
    # 全历史交叉（只为拿 cross_t 索引；逐 T 用 bisect 截断保证前视安全）
    st_all = P.build_structure(raw, pick="tight")
    cbr = cross_index(st_all["candles"], dates)
    ci = sorted(cbr.keys())

    agg = {v: {lab: dict(n=0, d=[], brk=0, after=[], dd=[], drift=[], age=[])
               for lab in BIN_LAB} for v in VARS}
    dist = {lab: dict(n=0, brk=0, after=[], dd=[]) for lab in DIST_LAB}
    swap = {"n": 0, "ge1": 0, "ge5": 0, "mx": 0.0}

    for T in range(400, n - horizon, step):
        k = bisect.bisect_right(ci, T)
        if k == 0:
            continue
        cross_t = ci[k - 1]
        age = T - cross_t
        lab = bin_of(age)

        st_ = P.build_structure(raw[: T + 1], pick="tight")
        v0 = v0_line(st_)
        sl0 = v0[1] if v0 else 0.0
        variants = {"V0引擎延长": v0,
                    "V7斜率+日K底": v7_line(st_["eps"], T, sl0),
                    "V8斜率+交叉低": v8_line(raw, cross_t, T, sl0)}
        a, h = v1_v2_from_eps(st_["eps"], T)
        variants["V1日K双底连线"] = a
        variants["V2日K双底水平"] = h
        variants["V4交叉后新低"] = v4_line(raw, cross_t, T)
        variants["V5交叉前锚"] = v5_line(cbr, cross_t, T, raw)
        variants["V3双线取近"] = (max(a[0], v0[0]), 0.0, a[2]) if (a and v0) else None
        m20 = ma(closes, 20, T)
        variants["V6_MA20"] = (m20, 0.0, T - 20) if m20 else None
        lo20 = min(b["low"] for b in raw[max(0, T - 19): T + 1])
        variants["V11取远(V0/近20低)"] = (min(v0[0], lo20), 0.0, T - 19) if v0 else None
        variants["V9_2.5ATR"] = ("atr", 2.5)
        variants["V10_3.5ATR"] = ("atr", 3.5)

        row = l_check(raw, T, variants, horizon)

        # drift：T+horizon 重建同口径
        T2 = T + horizon
        k2 = bisect.bisect_right(ci, T2)
        cross_t2 = ci[k2 - 1] if k2 else None
        reb, st2 = rebuild_variants(raw[: T2 + 1], T2, cbr, cross_t2)
        _, h2 = v1_v2_from_eps(st2["eps"], T2)
        reb["V2日K双底水平"] = h2
        reb["V3双线取近"] = (max(reb["V1日K双底连线"][0], reb["V0引擎延长"][0]), 0.0, None) \
            if (reb.get("V1日K双底连线") and reb.get("V0引擎延长")) else None
        lo20b = min(b["low"] for b in raw[max(0, T2 - 19): T2 + 1])
        reb["V11取远(V0/近20低)"] = (min(reb["V0引擎延长"][0], lo20b), 0.0, None) \
            if reb.get("V0引擎延长") else None
        m20b = ma(closes, 20, T2)
        reb["V6_MA20"] = (m20b, 0.0, None) if m20b else None

        for name in VARS:
            r = row.get(name)
            if not r:
                continue
            A = agg[name][lab]
            A["n"] += 1
            if r["d"] is not None:
                A["d"].append(r["d"])
            if r["brk"]:
                A["brk"] += 1
                if r["after"] is not None:
                    A["after"].append(r["after"])
                if r["dd"] is not None:
                    A["dd"].append(r["dd"])
            if r["anchor_t"] is not None:
                A["age"].append(T - r["anchor_t"])
            rb = reb.get(name)
            if rb and rb[0]:
                now = r["px"] + r["sl"] * horizon
                dft = 100 * abs(now - rb[0]) / closes[T2]
                A["drift"].append(dft)

        # L5：V0 按「距线距离」分箱 —— 判定距离闸门
        r0 = row.get("V0引擎延长")
        if r0 and r0["d"] is not None:
            Bx = dist[dbin_of(r0["d"])]
            Bx["n"] += 1
            if r0["brk"]:
                Bx["brk"] += 1
                if r0["after"] is not None:
                    Bx["after"].append(r0["after"])
                if r0["dd"] is not None:
                    Bx["dd"].append(r0["dd"])
        # 换线率：V0 的 T 线 vs T+20 重建线（>=1% / >=5% 视为换线）
        rb0 = reb.get("V0引擎延长")
        if r0 and rb0 and rb0[0] and r0["px"]:
            dft = 100 * abs(r0["px"] + r0["sl"] * horizon - rb0[0]) / closes[T2]
            swap["n"] += 1
            swap["mx"] = max(swap["mx"], dft)
            if dft >= 1:
                swap["ge1"] += 1
            if dft >= 5:
                swap["ge5"] += 1

    return agg, dist, swap, n, dates


def report(sym, agg, dist, swap, n, dates):
    print(f"\n{'═'*100}\n{sym}  n={n}  ({dates[0]} ~ {dates[-1]})  空窗期临时支撑线横向对比")
    for lab in BIN_LAB:
        tot = agg["V0引擎延长"][lab]["n"]
        if tot < 30:
            continue
        print(f"\n  ── age {lab} 日  (n={tot})")
        print(f"      {'变体':<18}{'d_now':>8}{'brk20':>8}{'after20':>9}{'dd_aft':>8}"
              f"{'drift%':>8}{'lineAge':>9}")
        for v in VARS:
            A = agg[v][lab]
            if not A["d"]:
                continue
            d = st.median(A["d"])
            br = 100 * A["brk"] / A["n"] if A["n"] else float("nan")
            af = sum(A["after"]) / len(A["after"]) if A["after"] else float("nan")
            dd = sum(A["dd"]) / len(A["dd"]) if A["dd"] else float("nan")
            dr = st.median(A["drift"]) if A["drift"] else float("nan")
            ag = st.median(A["age"]) if A["age"] else float("nan")
            dr_s = f"{dr:>7.2f}" if dr == dr else f"{'n/a':>7}"
            ag_s = f"{ag:>8.0f}" if ag == ag else f"{'n/a':>8}"
            print(f"      {v:<18}{d:>7.1f}%{br:>7.1f}%{af:>+8.1f}%{dd:>+7.1f}%"
                  f"{dr_s}{ag_s}")

    print(f"\n  ── L5  V0 按「距线距离」分箱（判距离闸门：太近是否被洗掉）")
    print(f"      {'距离':<10}{'样本':>5}{'brk20':>8}{'after20':>9}{'dd_aft':>8}")
    for lab in DIST_LAB:
        Bx = dist[lab]
        if Bx["n"] < 30:
            print(f"      {lab:<10}{Bx['n']:>5}   样本不足")
            continue
        br = 100 * Bx["brk"] / Bx["n"]
        af = sum(Bx["after"]) / len(Bx["after"]) if Bx["after"] else float("nan")
        dd = sum(Bx["dd"]) / len(Bx["dd"]) if Bx["dd"] else float("nan")
        print(f"      {lab:<10}{Bx['n']:>5}{br:>7.1f}%{af:>+8.1f}%{dd:>+7.1f}%")

    if swap["n"]:
        print(f"\n  ── L6  V0「延长 ≠ 重建」换线率（20 日后同口径重建，偏差 ≥1%/≥5% 视为换线）")
        print(f"      样本 {swap['n']} | ≥1% {100*swap['ge1']/swap['n']:.1f}% | "
              f"≥5% {100*swap['ge5']/swap['n']:.1f}% | max {swap['mx']:.1f}%")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default=None)
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--horizon", type=int, default=20)
    args = ap.parse_args()
    syms = (args.symbol,) if args.symbol else SYMS
    out = {}
    for s in syms:
        print(f"跑 {s} …", flush=True)
        agg, dist, swap, n, dates = run(s, step=args.step, horizon=args.horizon)
        report(s, agg, dist, swap, n, dates)
        out[s] = {"_swap": swap, "_dist": {lab: {"n": Bx["n"], "brk": Bx["brk"]}
                                          for lab, Bx in dist.items()},
                  "variants": {v: {lab: {k: (st.median(x) if isinstance(x, list) and x else
                                (len(x) if isinstance(x, list) else x))
                           for k, x in A.items()} for lab, A in a.items()}
                  for v, a in agg.items()}}
    p = META / "gap-fill-scan.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n→ 已写 {p}")


if __name__ == "__main__":
    main()
