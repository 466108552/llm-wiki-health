#!/usr/bin/env python3
"""快均线对当「近端端点源」的可行性（FASTPAIR-001）：在 M5×M72 空窗里换 M5×M12 找端点？

背景（用户 2026-12-06 四十七轮原话）：
    「最后一个日K缠论端点后，是不是采用 M5叉M12 找端点，也用压制和支撑加上延长线处理」

现行架构（CROSSCONF-001）：日K端点 → **M5×M72 交叉** → 合成K线 → 二次缠论 → 线池(28) → 线
空窗中位 23~34 日 ⇒ 用户提议：空窗期改用 **M5×M12**（更密交叉）产近端端点，同样画线 + 延长。

三种口径同批 T 点对照（逐 T 只用 raw[:T+1]）：
    H2  M5×M72（现状）
    H1  M5×M12（纯替换）
    H3  混合：age72 > SWITCH 时用 M5×M12 的末端线，否则 M5×M72

指标：age / d_now / brk20 / after20 / dd_aft / drift（T vs T+20 归一化 %）/ 换线率

⚠ 与 RF-001 区分：RF-001 的「离场 = 死叉 M5×M12」是**离场口径**，本探针是把 M5×M12 当**端点源**，
   两者共用均线对但语义不同，结论不可互引。

用法：python3 scripts/probe_fast_pair.py [--symbol 002273] [--step 10] [--switch 60]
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
SYMS = ("002273", "600309", "600406")          # 默认三标（股）
SYMS6 = ("002273", "600309", "600406", "600369", "000001", "399001")  # 六标（含深市指数）



def build_pair(raw, mf, ms, pick="tight", eps=None):
    if eps is None:
        eps = P.build_endpoints(raw)
    candles, crosses = B.build_synthetic_candles(raw, eps, mf, ms, confirm=P.FROZEN["ep_confirm"])
    syn = P.build_abc(candles, "realdate")
    pool = B.build_line_pool(raw, syn, max_skip=P.FROZEN["pool_max_skip"])
    lines = B.make_lines_pool(raw, pool, enforce_order=True, pick=pick)
    return {"eps": eps, "candles": candles, "crosses": crosses, "syn": syn,
            "pool": pool, "lines": lines}


def last_cross_i(st_):
    """返回 (末次交叉 bar idx, 该交叉是否为金叉)；无则 None。"""
    cr = st_["crosses"]
    if not cr:
        return None
    return cr[-1][2]


def sup_of(st_, T):
    ln = st_["lines"][-1] if st_["lines"] else None
    if not ln or not ln.get("sup"):
        return None
    return ln["sup"]["px"], (ln["sup"].get("slope") or 0.0)


def eval_line(raw, T, px, sl, horizon=20):
    n = len(raw)
    closes = [b["close"] for b in raw]
    c0 = closes[T]
    brk_at = None
    for j in range(1, horizon + 1):
        if T + j >= n:
            break
        if closes[T + j] < px + sl * j:
            brk_at = j
            break
    after = dd = None
    if brk_at:
        j2 = min(T + brk_at + horizon, n - 1)
        after = 100 * (closes[j2] / closes[T + brk_at] - 1)
        seg = closes[T + brk_at: min(T + brk_at + horizon, n - 1) + 1]
        if seg:
            dd = 100 * (min(seg) / closes[T + brk_at] - 1)
    return dict(d=100 * (c0 / px - 1) if px else None, brk=brk_at is not None,
                after=after, dd=dd, px=px, sl=sl)


def run(sym, pairs, step=10, horizon=20, switch=60, switch_fast="5x30", only_age_min=0,
        dyn_target=None, segments=1):
    raw = P.load_series(sym, "raw")
    n = len(raw)
    closes = [b["close"] for b in raw]
    fast = tuple(int(x) for x in switch_fast.split("x")) if switch_fast else (5, 30)
    slow = (5, 72)

    labels = [f"H_M{mf}xM{ms}" for mf, ms in pairs] + ["H3_混合"]
    if dyn_target is not None:
        labels.append("H_DYN动态选线")
    segs = ("all",) if segments == 1 else ("early", "late")
    mid = 400 + (n - horizon - 400) // 2
    agg = {sg: {m: dict(n=0, age=[], d=[], d_ok=0, d_close=0, brk=0, after=[], dd=[], drift=[])
                for m in labels} for sg in segs}
    sw = {sg: {m: dict(n=0, ge5=0, mx=0.0) for m in labels} for sg in segs}

    def sup_last(st_, T):
        ln = st_["lines"][-1] if st_["lines"] else None
        if not ln or not ln.get("sup"):
            return None
        return ln["sup"]["px"], (ln["sup"].get("slope") or 0.0)

    def cross_t(st_):
        cr = st_["crosses"]
        return cr[-1][2] if cr else None

    for T in range(400, n - horizon, step):
        epsT = P.build_endpoints(raw[: T + 1])
        stT = {p: build_pair(raw[: T + 1], p[0], p[1], eps=epsT) for p in pairs}
        T2 = T + horizon
        epsT2 = P.build_endpoints(raw[: T2 + 1])
        stT2 = {p: build_pair(raw[: T2 + 1], p[0], p[1], eps=epsT2) for p in pairs}

        cands, rebs = {}, {}
        for p in pairs:
            lab = f"H_M{p[0]}xM{p[1]}"
            c = cross_t(stT[p])
            if c is None:
                continue
            cands[lab] = (sup_last(stT[p], T), T - c)
            c2 = cross_t(stT2[p])
            rebs[lab] = (sup_last(stT2[p], T2), (T2 - c2) if c2 is not None else None)

        cslow = cross_t(stT[(5, 72)]) if (5, 72) in stT else None
        cslow2 = cross_t(stT2[(5, 72)]) if (5, 72) in stT2 else None
        if only_age_min and (cslow is None or (T - cslow) < only_age_min):
            continue
        if cslow is not None and fast in stT:
            use_fast = (T - cslow) > switch and sup_last(stT[fast], T)
            cands["H3_混合"] = ((sup_last(stT[fast], T), T - cross_t(stT[fast]))
                                if use_fast else (sup_last(stT[(5, 72)], T), T - cslow))
            use_fast2 = (cslow2 is not None and T2 - cslow2 > switch and sup_last(stT2[fast], T2))
            rebs["H3_混合"] = ((sup_last(stT2[fast], T2), None) if use_fast2
                               else (sup_last(stT2[(5, 72)], T2), None))

        if dyn_target is not None:
            # 🚨 前视安全：只用当期 d（close vs 当期线）判优劣，不碰未来
            best = None
            for lab, (v, age) in cands.items():
                if lab == "H3_混合" or not v:
                    continue
                rr = eval_line(raw, T, v[0], v[1], horizon)
                if rr["d"] is None:
                    continue
                sc = abs(rr["d"] - dyn_target)
                if best is None or sc < best[0]:
                    best = (sc, lab, v, age)
            if best:
                cands["H_DYN动态选线"] = (best[2], best[3])
                rebs["H_DYN动态选线"] = rebs.get(best[1])

        sg_list = list(segs) if segments == 1 else [("early" if T < mid else "late")]
        for m, (v, age) in cands.items():
            if not v:
                continue
            r = eval_line(raw, T, v[0], v[1], horizon)
            if r["d"] is None:
                continue
            # 每段各记一份（segments=1 时只有 all）
            for sg in sg_list:
                A = agg[sg][m]
                A["n"] += 1
                if age is not None:
                    A["age"].append(age)
                A["d"].append(r["d"])
                if 6.0 <= r["d"] < 12.0:
                    A["d_ok"] += 1
                if r["d"] < 6.0:
                    A["d_close"] += 1
                if r["brk"]:
                    A["brk"] += 1
                    if r["after"] is not None:
                        A["after"].append(r["after"])
                    if r["dd"] is not None:
                        A["dd"].append(r["dd"])
                rb = rebs.get(m)
                if rb and rb[0]:
                    dft = 100 * abs(v[0] + v[1] * horizon - rb[0][0]) / closes[T2]
                    A["drift"].append(dft)
                    S = sw[sg][m]
                    S["n"] += 1
                    S["mx"] = max(S["mx"], dft)
                    if dft >= 5:
                        S["ge5"] += 1
    return agg, sw, len(raw)


def report(sym, agg, sw, n):
    print(f"\n{'═'*92}\n{sym}  n={n}  空窗期端点源对照")
    for sg in agg:
        a_sg, s_sg = agg[sg], sw[sg]
        print(f"  ── 段 {sg}")
        report_seg(a_sg, s_sg)


def report_seg(agg, sw):
    print(f"  {'口径':<14}{'样本':>5}{'age中位':>8}{'P90':>6}{'d_now':>8}"
          f"{'d6~12':>7}{'d<6':>6}{'brk20':>8}{'after20':>9}{'dd_aft':>8}{'drift':>8}{'换线率':>8}")
    for m in agg:
        A = agg[m]
        if not A["n"]:
            continue
        age = st.median(A["age"]) if A["age"] else float("nan")
        p90 = sorted(A["age"])[int(len(A["age"]) * .9)] if A["age"] else float("nan")
        d = st.median(A["d"])
        br = 100 * A["brk"] / A["n"]
        af = sum(A["after"]) / len(A["after"]) if A["after"] else float("nan")
        dd = sum(A["dd"]) / len(A["dd"]) if A["dd"] else float("nan")
        dr = st.median(A["drift"]) if A["drift"] else float("nan")
        swr = 100 * sw[m]["ge5"] / sw[m]["n"] if sw[m]["n"] else float("nan")
        ok = 100 * A["d_ok"] / A["n"]
        cl = 100 * A["d_close"] / A["n"]
        print(f"  {m:<14}{A['n']:>5}{age:>8.0f}{p90:>6.0f}{d:>7.1f}%"
              f"{ok:>6.1f}%{cl:>5.1f}%{br:>7.1f}%{af:>+8.1f}%{dd:>+7.1f}%"
              f"{dr:>8.2f}{swr:>7.1f}%")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default=None)
    ap.add_argument("--symbols", default=None, help="逗号分隔任意标的列表，覆盖 --symbol/--syms")
    ap.add_argument("--syms", default="3", choices=("3", "6"))
    ap.add_argument("--segments", type=int, default=1, choices=(1, 2))
    ap.add_argument("--tag", default=None, help="输出文件名后缀（禁与其他探针共用）")
    ap.add_argument("--step", type=int, default=10)
    ap.add_argument("--horizon", type=int, default=20)
    ap.add_argument("--switch", type=int, default=60)
    ap.add_argument("--pairs", default="5x72,5x12,5x20,5x30,5x48")
    ap.add_argument("--fast", dest="switch_fast", default="5x30")
    ap.add_argument("--only-age-min", type=int, default=0)
    ap.add_argument("--dyn-target", type=float, default=None,
                    help="动态选线：从候选周期里挑 d 最接近该值的（如 8=GAPFILL 6~12%% 中位）")
    args = ap.parse_args()
    pairs = tuple(tuple(int(x) for x in q.split("x")) for q in args.pairs.split(","))
    if args.symbols:
        syms = tuple(x.strip() for x in args.symbols.split(",") if x.strip())
    elif args.symbol:
        syms = (args.symbol,)
    else:
        syms = SYMS6 if args.syms == "6" else SYMS
    out = {}
    for s in syms:
        print(f"跑 {s} …", flush=True)
        agg, sw, n = run(s, pairs, args.step, args.horizon, args.switch,
                         args.switch_fast, args.only_age_min, args.dyn_target,
                         args.segments)
        report(s, agg, sw, n)
        out[s] = {sg: {m: {k: (st.median(v) if isinstance(v, list) and v else
                              (len(v) if isinstance(v, list) else v))
                          for k, v in A.items()} for m, A in agg[sg].items()}
                  for sg in agg}
        out[s]["_swap"] = sw
    tag = args.tag if args.tag else ("_s6" if args.syms == "6" else "")
    p = META / f"fast-pair-scan{tag}.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n→ 已写 {p}")


if __name__ == "__main__":
    main()
