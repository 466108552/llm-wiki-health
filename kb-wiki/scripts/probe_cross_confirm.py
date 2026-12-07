#!/usr/bin/env python3
"""交叉确认探针（CROSSCONF-001）：末端结构靠 M5×M72 交叉界定，空窗到底多长？

背景（用户 2026-12-06 四十五轮原话）：
    「我说 端点 的方式，需要 5叉72 那个点 的前后 高低点，所以时间应该不止4日。
      现在一般采用的是 未端 支撑线的延长线或支撑线 在处理」

🚨 纠错对象：`probe_tail_gap.py` 的 age 只量了**日K缠论端点**（中位 4 日），
   而结构确认的真实链条是：
       日K端点出生  →  等 M5×M72 交叉  →  取交叉前后高低点做合成K线  →  再等 confirm=5 日
   整条链的末端（合成K线收盘价）= `end_date` 所在日K端点 + 5 日确认。
   所以「末端未出生」的窗口由**末次交叉距今**决定，不是由日K端点 age 决定。

四层实测（逐 T 只用 raw[:T+1]，前视安全）：
  L1  交叉确认 age 分布（= T − 末次交叉 idx），分箱占比
  L2  端点出生 → 下一个交叉的等待（结构「被钦定」的滞后）
  L3  按交叉 age 分箱，末端支撑线延长线的判读质量：
        距离(d_sup) / 未来20日跌破率 / 跌破后20日收益 / 外推漂移
  L4  两种「延长」用法的对比：斜率延长(引擎现状) vs 水平延长(横线) vs 均线

用法：python3 scripts/probe_cross_confirm.py [--symbol 002273] [--step 10]
"""
import argparse
import bisect
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as P            # noqa: E402
import build_rolling_trendline_backtest as B  # noqa: E402

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
SYMS = ("002273", "600309", "600406")
BINS = [(0, 5), (6, 20), (21, 60), (61, 10 ** 9)]
BIN_LAB = ["0~5", "6~20", "21~60", "61+"]


def load(sym):
    raw = P.load_series(sym, "raw")
    hq = P.load_series(sym, "hfq")
    return raw, {b["date"]: b["close"] for b in hq}


def ma(v, n, i):
    return sum(v[i + 1 - n:i + 1]) / n if i + 1 >= n else None


def atr(raw, i, n=14):
    if i < n:
        return None
    trs = []
    for k in range(i - n + 1, i + 1):
        c1 = raw[k - 1]["close"]
        trs.append(max(raw[k]["high"] - raw[k]["low"],
                       abs(raw[k]["high"] - c1), abs(raw[k]["low"] - c1)))
    return sum(trs) / n


def q(xs, p):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, int(len(s) * p))]


def bin_of(age):
    for (lo, hi), lab in zip(BINS, BIN_LAB):
        if lo <= age <= hi:
            return lab
    return BIN_LAB[-1]


# ══════════════════════════════════════════════════════════════════════════
# L1 / L2：交叉 age 与「被钦定」滞后
# ══════════════════════════════════════════════════════════════════════════
def l1_l2(raw):
    dates = [b["date"] for b in raw]
    n = len(raw)
    eps = P.build_endpoints(raw)
    _, crosses = B.build_synthetic_candles(raw, eps, 5, 72, confirm=5)
    ci = [c[2] for c in crosses]

    ages = []
    for T in range(ci[0] + 1, n):
        k = bisect.bisect_right(ci, T)
        if k == 0:
            continue
        ages.append(T - ci[k - 1])

    waits = []
    for e in eps:
        k = bisect.bisect_right(ci, e["t"])
        if k < len(ci):
            waits.append(ci[k] - e["t"])

    # 合成K线收盘可确认滞后：cross_date → end_date+confirm（confirm=5）
    lag_conf, lag_close = [], []
    for c in B.build_synthetic_candles(raw, eps, 5, 72, confirm=5)[0]:
        cd = dates.index(c["cross_date"])
        ed = dates.index(c["end_date"])
        lag_close.append(ed - cd)
        lag_conf.append(ed + 5 - cd)

    print("  L1  交叉确认 age（T − 末次 M5×M72 交叉）")
    print(f"      中位 {st.median(ages):.0f} 日 | P75 {q(ages,.75):.0f} | P90 {q(ages,.90):.0f} | max {max(ages)}")
    tot = len(ages)
    line = "      "
    for lab in BIN_LAB:
        c = sum(1 for a in ages if bin_of(a) == lab)
        line += f"{lab}: {100*c/tot:4.1f}%   "
    print(line)
    print(f"  L2  端点出生 → 下一个交叉（被钦定）等待：中位 {st.median(waits):.0f} 日 | "
          f"P75 {q(waits,.75):.0f} | P90 {q(waits,.90):.0f} | max {max(waits)}  (n={len(waits)})")
    print(f"      合成K线 end_date 相对 cross_date 滞后：中位 {st.median(lag_close):.0f} 日 | max {max(lag_close)}")
    print(f"      ⭐ cross_date → 该合成K线收盘可确认：中位 {st.median(lag_conf):.0f} 日 | "
          f"P90 {q(lag_conf,.90):.0f} | max {max(lag_conf)}")
    return ci


# ══════════════════════════════════════════════════════════════════════════
# L3 / L4：按交叉 age 分箱，测「末端支撑线延长线」的判读质量
# ══════════════════════════════════════════════════════════════════════════
def l3_l4(raw, ci, step=10, horizon=20):
    n = len(raw)
    dates = [b["date"] for b in raw]
    closes = [b["close"] for b in raw]
    lows = [b["low"] for b in raw]
    agg = {lab: dict(n=0, dsup=[], brk=0, after=[], drift=[], drift_h=[], ma20brk=0,
                     minpref=[], under=[], dd_after=[]) for lab in BIN_LAB}

    for T in range(400, n - horizon, step):
        k = bisect.bisect_right(ci, T)
        if k == 0:
            continue
        age = T - ci[k - 1]
        lab = bin_of(age)
        st_ = P.build_structure(raw[: T + 1], pick="tight")
        ln = st_["lines"][-1] if st_["lines"] else None
        if not ln or not ln.get("sup"):
            continue
        sup_px = ln["sup"]["px"]
        sup_sl = ln["sup"].get("slope") or 0.0
        c0 = closes[T]
        a = agg[lab]
        a["n"] += 1
        a["dsup"].append(100 * (c0 / sup_px - 1))

        # 未来 horizon 内是否跌破「斜率延长线」
        brk_at = None
        for j in range(1, horizon + 1):
            if T + j >= n:
                break
            ext = sup_px + sup_sl * j
            if closes[T + j] < ext:
                brk_at = j
                break
        if brk_at:
            a["brk"] += 1
            j2 = min(T + brk_at + horizon, n - 1)
            a["after"].append(100 * (closes[j2] / closes[T + brk_at] - 1))
            # 跌破后 horizon 内最大继续下行幅度（从跌破点算）
            seg = closes[T + brk_at: min(T + brk_at + horizon, n - 1) + 1]
            if seg:
                a["dd_after"].append(100 * (min(seg) / closes[T + brk_at] - 1))

        # 水平延长（用当前 sup_px 不变）跌破
        brk_h = any(closes[T + j] < sup_px for j in range(1, min(horizon, n - T - 1) + 1))
        a["drift_h"].append(1 if brk_h else 0)

        # 延长线的「守位能力」：未来 horizon 最低价相对延长线的位置（负=被压到线下方）
        lows_rel = []
        for j in range(1, min(horizon, n - T - 1) + 1):
            ext = sup_px + sup_sl * j
            lows_rel.append(100 * (lows[T + j] / ext - 1))
        if lows_rel:
            a["minpref"].append(min(lows_rel))

        # 外推漂移：T 时刻斜率延长线 vs T+horizon 时刻真实重建的线
        if T + horizon < n:
            st2 = P.build_structure(raw[: T + horizon + 1], pick="tight")
            ln2 = st2["lines"][-1] if st2["lines"] else None
            if ln2 and ln2.get("sup"):
                ext = sup_px + sup_sl * horizon
                a["drift"].append(abs(ext - ln2["sup"]["px"]))

        # MA20 跌破率对照
        m20 = ma(closes, 20, T)
        if m20 and any(ma(closes, 20, T + j) and closes[T + j] < ma(closes, 20, T + j)
                       for j in range(1, min(horizon, n - T - 1) + 1)):
            a["ma20brk"] += 1

    print(f"\n  L3  按交叉 age 分箱 —— 末端支撑线（斜率延长）的判读质量 [{horizon} 日窗口]")
    print(f"      {'age':<8}{'样本':>5}{'距离中位':>9}{'跌破率':>8}{'跌后20日':>10}{'跌破后续跌':>11}{'MA20跌破':>9}{'外推漂移':>9}")
    for lab in BIN_LAB:
        a = agg[lab]
        if a["n"] < 30:
            print(f"      {lab:<8}{a['n']:>5}   样本不足")
            continue
        d = st.median(a["dsup"])
        br = 100 * a["brk"] / a["n"]
        af = sum(a["after"]) / len(a["after"]) if a["after"] else float("nan")
        dd = sum(a["dd_after"]) / len(a["dd_after"]) if a["dd_after"] else float("nan")
        m20 = 100 * a["ma20brk"] / a["n"]
        dr = st.median(a["drift"]) if a["drift"] else float("nan")
        print(f"      {lab:<8}{a['n']:>5}{d:>8.1f}%{br:>7.1f}%{af:>+9.1f}%{dd:>+10.1f}%{m20:>8.1f}%{dr:>8.2f}")

    print(f"\n  L3b 延长线的「守位能力」（未来 {horizon} 日最低价相对延长线，负=被有效跌破）")
    print(f"      {'age':<8}{'最低价相对线(中位)':>18}{'最低价相对线(P10)':>18}{'穿透<−3%占比':>13}")
    for lab in BIN_LAB:
        a = agg[lab]
        if a["n"] < 30 or not a["minpref"]:
            continue
        mp = st.median(a["minpref"])
        p10 = q(a["minpref"], 0.10)
        pen = 100 * sum(1 for x in a["minpref"] if x < -3) / len(a["minpref"])
        print(f"      {lab:<8}{mp:>+17.1f}%{p10:>+17.1f}%{pen:>12.1f}%")

    print(f"\n  L4  两种延长方式对比（同期样本，跌破率越低≠越好，看「跌破后是否续跌」）")
    print(f"      {'age':<8}{'斜率延长跌破':>13}{'水平延长跌破':>13}{'斜率-水平':>11}{'说明':>10}")
    for lab in BIN_LAB:
        a = agg[lab]
        if a["n"] < 30:
            continue
        br = 100 * a["brk"] / a["n"]
        hb = 100 * sum(a["drift_h"]) / len(a["drift_h"])
        note = "水平更敏感" if hb > br + 5 else ("斜率更敏感" if br > hb + 5 else "接近")
        print(f"      {lab:<8}{br:>12.1f}%{hb:>12.1f}%{br-hb:>10.1f}pp{note:>10}")
    return agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default=None)
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--horizon", type=int, default=20)
    args = ap.parse_args()
    syms = (args.symbol,) if args.symbol else SYMS
    out = {}
    for s in syms:
        raw, rc = load(s)
        print(f"\n{'═'*74}\n{s}  n={len(raw)}  ({raw[0]['date']} ~ {raw[-1]['date']})")
        ci = l1_l2(raw)
        agg = l3_l4(raw, ci, step=args.step, horizon=args.horizon)
        out[s] = {lab: {k: (v if not isinstance(v, list) else
                            dict(n=len(v), med=st.median(v) if v else None))
                        for k, v in a.items()} for lab, a in agg.items()}
    (META / "cross-confirm-scan.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n→ 已写 {META / 'cross-confirm-scan.json'}")


if __name__ == "__main__":
    main()
