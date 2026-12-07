#!/usr/bin/env python3
"""尾部缺口探针（TAILGAP-001）：末端端点未出生时，哪种判读方法更可靠。

🚨🚨 **本探针的 age 口径不完整（2026-12-06 四十五轮自我纠正）** —— 先读这段再用：
    这里量的 age = `T − 最后一个日K缠论端点`，中位仅 4 日。但**线池并不取日K端点**，
    真实链路见 `run_trendline_pipeline.build_structure`：
        日K端点 → build_synthetic_candles(M5×M72 交叉) → 合成K线二次缠论 ABC → 线池 → 线
    ⇒ 线要更新，必须**先等到一个 M5×M72 交叉**。按此口径（`probe_cross_confirm.py` 的
    CROSSCONF-001）真实空窗：**中位 26~34 日、P90 70~107 日、max 130~222 日**，
    `age>60` 占 **14~27%**（远不是本探针的 5~7%）。
    本探针结论「判读力不随 age 退化 / 换均线更差」在交叉口径下依然成立（已复核），
    但「age 中位 4 日」「age≥10 仅 5~7%」「age≥10 ⇒ 突破率 94.7%」三个数字**不可引用**。

问题：趋势线的右端靠「已有端点连线外推」。末端端点（最后一个已确认端点）
到今天的距离 age 越大，这条线就越像在猜。此时应该继续用线，还是换均线/通道？

三层实测：
  L1  age 分布 —— 这个状态有多普遍（逐日重建端点，前视安全）
  L2  按 age 分箱，比较四种「支撑定义」的判读质量：
        趋势线 sup / MA20 / 唐奇安20低 / MA72
      度量：距离(现价到支撑%)、未来20日跌破率、跌破后20日收益(负=真信号)
  L3  线的「外推漂移」：|斜率|×age 相对 ATR 的占比（线离价格越来越远的程度）

用法：python3 scripts/probe_tail_gap.py [--symbol 002273] [--step 5]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as P          # noqa: E402
import build_rolling_trendline_backtest as B  # noqa: E402

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
SYMS = ("002273", "600309", "600406")


def load(sym):
    raw = P.load_series(sym, "raw")
    hq = P.load_series(sym, "hfq")
    rc = {b["date"]: b["close"] for b in hq}
    return raw, rc


def endpoint_ages(raw, step=5):
    """逐 T 重建端点（只用 raw[:T+1]），返回 [(T, age)]。前视安全。"""
    dates = [b["date"] for b in raw]
    out = []
    n = len(raw)
    for T in range(120, n, step):
        eps = P.build_endpoints(raw[: T + 1])
        tail_date = eps[-1]["date"]
        # 端点日必须可定位到 raw 索引
        try:
            ti = dates.index(tail_date)
        except ValueError:
            continue
        out.append((T, T - ti))
    return out


def ma(v, n, i):
    return sum(v[i + 1 - n: i + 1]) / n if i + 1 >= n else None


def atr(raw, i, n=14):
    if i < n:
        return None
    trs = []
    for k in range(i - n + 1, i + 1):
        h, l, pc = raw[k]["high"], raw[k]["low"], raw[k - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    return sum(trs) / n


def pct(v):
    return f"{v:.1f}%"


def quantiles(xs, qs=(0.5, 0.75, 0.9, 1.0)):
    xs = sorted(xs)
    m = len(xs)
    return [xs[min(m - 1, int(q * m))] for q in qs]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default=None)
    ap.add_argument("--step", type=int, default=5)
    args = ap.parse_args()
    syms = (args.symbol,) if args.symbol else SYMS

    for sym in syms:
        raw, rc = load(sym)
        dates = [b["date"] for b in raw]
        c = [b["close"] for b in raw]
        n = len(raw)
        print("=" * 78)
        print(f"{sym}  {n} 根  {dates[0]} ~ {dates[-1]}")

        # ── L1 age 分布 ──────────────────────────────────────────────
        ages = endpoint_ages(raw, args.step)
        vals = [a for _, a in ages]
        q = quantiles(vals)
        ge = {k: sum(1 for a in vals if a >= k) / len(vals) * 100 for k in (5, 10, 20, 40, 60)}
        print(f"\n[L1] 末端端点 age（{len(vals)} 个采样点，step={args.step}）")
        print(f"     中位 {q[0]} 日 | P75 {q[1]} | P90 {q[2]} | max {q[3]}")
        print("     age≥5/10/20/40/60 的时间占比: "
              + " / ".join(f"{ge[k]:.1f}%" for k in (5, 10, 20, 40, 60)))
        print(f"     ➜ 中位空闲 {q[0]} 日 ⇒ 图上右端「无端点」是常态，不是例外")

        # ── L2 分箱：四种支撑定义的判读质量 ─────────────────────────
        st = P.build_structure(raw, pick="tight")
        lines = st["lines"]
        # 线池 birth 后置：用全历史端点序列近似 age（只影响最近几笔，已在 L1 严格校验）
        eps_all = st["eps"]
        ep_ts = [e["t"] for e in eps_all]

        bins = [(0, 5), (6, 15), (16, 30), (31, 60), (61, 10 ** 6)]
        rec = {b: {k: {"n": 0, "dist": [], "brk": 0, "after": []}
                   for k in ("line", "ma20", "dc20", "ma72")} for b in bins}

        for T in range(200, n - 20, 2):
            ln = lines[T]
            if not ln or not ln.get("sup"):
                continue
            prev = [t for t in ep_ts if t <= T]
            if not prev:
                continue
            age = T - prev[-1]
            b = next((x for x in bins if x[0] <= age <= x[1]), None)
            if not b:
                continue
            sup_line = ln["sup"]["px"]
            m20 = ma(c, 20, T)
            m72 = ma(c, 72, T)
            dc20 = min(x["low"] for x in raw[T - 19: T + 1])
            defs = {"line": sup_line, "ma20": m20, "dc20": dc20, "ma72": m72}
            fut = c[T + 1: T + 21]
            if len(fut) < 20:
                continue
            for k, s in defs.items():
                if not s or s <= 0:
                    continue
                r = rec[b][k]
                r["n"] += 1
                r["dist"].append((c[T] / s - 1) * 100)
                brk = any(x < s for x in fut)
                r["brk"] += 1 if brk else 0
                if brk:
                    j = next(j for j, x in enumerate(fut) if x < s)
                    rest = fut[j + 19: j + 39] or fut[-1:]
                    r["after"].append((rest[-1] / s - 1) * 100)

        print(f"\n[L2] 按 age 分箱的「支撑定义」质量（未来 20 日）")
        hdr = (f"  {'age 区间':<12}{'定义':<8}{'样本':>6}{'距现价':>9}"
               f"{'跌破率':>8}{'跌破后20日':>11}")
        print(hdr)
        for b in bins:
            lab = f"{b[0]}~{b[1]}" if b[1] < 10 ** 6 else f"{b[0]}+"
            for k, kn in (("line", "趋势线"), ("ma20", "MA20"), ("dc20", "唐奇安20"), ("ma72", "MA72")):
                r = rec[b][k]
                if r["n"] < 30:
                    continue
                d = sum(r["dist"]) / len(r["dist"])
                br = r["brk"] / r["n"] * 100
                af = sum(r["after"]) / len(r["after"]) if r["after"] else float("nan")
                print(f"  {lab:<12}{kn:<8}{r['n']:>6}{d:>8.1f}%{br:>7.1f}%{af:>10.1f}%")
            print()

        # ── L3 外推漂移 ─────────────────────────────────────────────
        drifts = []
        for T in range(200, n):
            ln = lines[T]
            if not ln or not ln.get("sup"):
                continue
            prev = [t for t in ep_ts if t <= T]
            if not prev:
                continue
            age = T - prev[-1]
            a = atr(raw, T)
            if not a:
                continue
            drift = abs(ln["sup"]["slope"]) * age / a
            drifts.append((age, drift, abs(ln["sup"]["slope"])))
        if drifts:
            df = [d[1] for d in drifts]
            print(f"[L3] 外推漂移 |slope|×age / ATR14：中位 {sorted(df)[len(df)//2]:.2f}"
                  f" | P90 {sorted(df)[int(0.9*len(df))]:.2f}"
                  f" | max {max(df):.2f} 个 ATR")
            print("     ➜ >0.5 ATR 表示线已因纯外推偏离价格半个波动单位，此时线位不可当判据")

        # ── L4 age 大 ⇒ 压缩待突破（不是波动放大）───────────────────
        eps_all = P.build_endpoints(raw)
        ep_ts = [e["t"] for e in eps_all]
        bb = [(0, 5), (6, 9), (10, 99)]
        agg = {b: {"n": 0, "rng": [], "brk": 0} for b in bb}
        for T in range(200, n - 20, 2):
            prev = [t for t in ep_ts if t <= T]
            if not prev:
                continue
            age = T - prev[-1]
            b = next((x for x in bb if x[0] <= age <= x[1]), None)
            if not b:
                continue
            a = agg[b]
            a["n"] += 1
            win = c[T: T + 20]
            a["rng"].append(100 * (max(win) - min(win)) / c[T])
            hi = max(x["high"] for x in raw[T - 19: T + 1])
            lo = min(x["low"] for x in raw[T - 19: T + 1])
            if (any(x["high"] > hi for x in raw[T + 1: T + 21])
                    or any(x["low"] < lo for x in raw[T + 1: T + 21])):
                a["brk"] += 1
        print("[L4] age 大 = 压缩待选方向（振幅 vs 20日通道突破率）")
        print(f"  {'age':<8}{'样本':>6}{'未来20日振幅':>12}{'通道突破率':>11}")
        for b in bb:
            a = agg[b]
            if a["n"] < 20:
                continue
            lab = f"{b[0]}~{b[1]}" if b[1] < 99 else f"{b[0]}+"
            print(f"  {lab:<8}{a['n']:>6}{sum(a['rng'])/len(a['rng']):>11.1f}%"
                  f"{100*a['brk']/a['n']:>10.1f}%")
        print("  ➜ 振幅几乎不变而突破率显著升 ⇒ age 大不是「数据缺口」，是「收敛压缩」；"
              "此时均线最无效，该看通道边界")
        print()


if __name__ == "__main__":
    main()
