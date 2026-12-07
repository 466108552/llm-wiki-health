#!/usr/bin/env python3
"""收益真伪审计（600309）：把 +770.75% 拆成「能不能成交 / 口径对不对 / 有没有前视」。

不复用回测引擎的结论，只复用它的**入场日期与离场日期**，价格一律回到 hfq 独立复算：
  T1 逐笔复算       r_ind = hfqclose[exit]/hfqclose[entry] - 1 - 成本，与引擎 r 逐笔比对
  T2 复利闭合       prod(1+r) 是否等于引擎 nav（8.7075）
  T3 基准与年化     bench = 买入持有 hfq；两者年化差多少
  T4 回撤口径      引擎 mdd 只在「平仓日」更新 nav ⇒ 不含持仓浮亏；此处补 mark-to-market MDD
  T5 成交价假设    信号日收盘成交 vs 次日开盘成交（A股 T+1，收盘价成交是最乐观假设）
  T6 成本口径      单边 0.1% 只扣一次（引擎 (1-COST)）vs 双边 0.2%
  T7 前视敏感      把线可用日（birth=C 端点日）顺延 k 根，看收益衰减（C 端点确认需后续K线）

用法：python3 scripts/probe_return_truth.py [--symbol 600309] [--near 6] [--pair 1,4] [--exit 009a]
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))

import build_rolling_trendline_backtest as B  # noqa: E402
import run_trendline_pipeline as R  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"


def mtm_drawdown(raw, trades, ret, start="2012-01-01"):
    """mark-to-market 净值：持仓期间按当日 hfq 收盘估值，平仓日结算含成本。"""
    dates = [r["date"] for r in raw]
    i0 = next(i for i, d in enumerate(dates) if d >= start)
    by_e = {t["e"]: t for t in trades}
    nav, peak, mdd = 1.0, 1.0, 0.0
    mdd_at = None
    pos = None
    for i in range(i0, len(dates)):
        d = dates[i]
        if pos is None and d in by_e:
            pos = by_e[d]
        if pos is not None:
            eq = nav * (ret[d] / ret[pos["e"]]) * (1 - 0.001)  # 含卖出成本的浮动净值
            if d == pos["x"]:
                nav = eq            # 平仓结算
                pos = None
                eq = nav
            peak = max(peak, eq)
            dd = (peak - eq) / peak * 100
            if dd > mdd:
                mdd, mdd_at = dd, d
    return {"mdd_mtm": round(mdd, 2), "mdd_mtm_at": mdd_at, "nav_end": round(nav, 4)}


def shift_birth(pool, dates, k):
    """线可用日 = C 端点日顺延 k 个交易日（模拟「端点需后续K线确认」）。"""
    out = {"top": [], "bottom": [], "eps": pool["eps"]}
    for kind in ("top", "bottom"):
        for ln in pool[kind]:
            c = dict(ln)
            j = min(ln["cdy"] + k, len(dates) - 1)
            c["birth"] = dates[j]
            out[kind].append(c)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="600309")
    ap.add_argument("--near", type=float, default=None)
    ap.add_argument("--pair", default="")
    ap.add_argument("--exit", default="")
    ap.add_argument("--entry", default="")     # or3 / only1 / 空 = 跟随 main-active.json
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    SYM = a.symbol
    # 🚨 三十轮：审计对象必须是**页面当前档**。原默认写死 near=6/009a/只做① ⇒ 切到三条OR·near2 后
    #   审计的是旧档（27 笔/568.22），与页面 KPI 不同源。未显式传参时一律读 main-active.json。
    _act = {}
    _ap = META / f"{SYM}-main-active.json"
    if _ap.exists():
        try:
            _act = json.loads(_ap.read_text(encoding="utf-8"))["meta"]
        except Exception:
            _act = {}
    if a.near is None:
        a.near = _act.get("near", 6)
    if not a.pair:
        a.pair = (_act.get("pair") or "M1×M4").replace("M", "").replace("×", ",")
    if not a.exit:
        a.exit = _act.get("exit", "009a")
    if not a.entry:
        a.entry = _act.get("entry_id", "only1")
    OR3 = (a.entry == "or3")
    # 🚨 三十二轮：局部趋势过滤必须跟随 main-active（否则审计的是「去掉过滤」的旧档）
    GATE = _act.get("gate")
    pair = tuple(int(x) for x in a.pair.split(","))
    R.EXIT_MODE = a.exit

    raw = R.load_series(SYM, "raw")
    hq = R.load_series(SYM, "hfq")
    dates = [r["date"] for r in raw]
    ret = {r["date"]: r["close"] for r in hq}
    hqo = {r["date"]: r["open"] for r in hq}
    idx = {d: i for i, d in enumerate(dates)}

    B0 = B.BIRTH_CONFIRM          # 当前标准：C 端点确认延迟（默认 4）

    def run_at(k, cost_=None):
        """按 birth 延迟 k 根重建整条结构再回测（不复用旧 pool，避免叠加口径）。"""
        B.BIRTH_CONFIRM = k
        st_k = R.build_structure(raw, "tight", "realhl", "realdate")
        r = R.run_backtest(raw, st_k["lines"], hq, near=a.near, pair=pair, or3=OR3, gate=GATE)
        B.BIRTH_CONFIRM = B0
        if cost_ is None:
            return r
        nav_ = 1.0
        for t in r["trades"]:
            nav_ *= (ret[t["x"]] / ret[t["e"]]) * (1 - cost_)
        return r, nav_

    st = R.build_structure(raw, "tight", "realhl", "realdate")
    base = R.run_backtest(raw, st["lines"], hq, near=a.near, pair=pair, or3=OR3, with_series=True, gate=GATE)
    trades = base["trades"]
    met = R.metrics(base)
    COST = 0.001

    # ---- T1 逐笔独立复算 -------------------------------------------------
    rows = []
    worst = 0.0
    for t in trades:
        r_ind = (ret[t["x"]] / ret[t["e"]]) * (1 - COST) - 1
        dv = abs(r_ind * 100 - t["r"])
        worst = max(worst, dv)
        rows.append({"e": t["e"], "x": t["x"], "r_engine": t["r"],
                     "r_indep": round(r_ind * 100, 2), "delta": round(dv, 3),
                     "hold_days": t["d"], "reason": t["reason"]})
    # 🚨 三十轮：trades 里的 `r` 是 **round(r*100, 2) 的展示值**，引擎 nav 用的是未舍入 r
    #   ⇒ 用展示值连乘会有 O(n×0.005pp) 的舍入累积（31 笔实测 679.38 vs 679.55，差 0.17pp，
    #     看起来像「不闭合」其实是假差）。T2 必须用**独立重算的精确 r** 连乘。
    prod = 1.0
    for t in trades:
        prod *= (ret[t["x"]] / ret[t["e"]]) * (1 - COST)
    bench = (ret[dates[-1]] / ret[dates[next(i for i, d in enumerate(dates) if d >= "2012-01-01")]] - 1) * 100

    # ---- T4 mark-to-market 回撤 -----------------------------------------
    mtm = mtm_drawdown(raw, trades, ret)

    # ---- T5 次日开盘成交 ------------------------------------------------
    r_open = []
    for t in trades:
        i = idx[t["e"]]
        nxt = dates[i + 1] if i + 1 < len(dates) else None
        if nxt is None or nxt > t["x"]:
            r_open.append(None)
            continue
        r_open.append((ret[t["x"]] / hqo[nxt]) * (1 - COST) - 1)
    nav_open = 1.0
    for r in r_open:
        if r is None:
            continue
        nav_open *= 1 + r
    # 次日开盘成交的独立整段（缺失则跳过该笔）
    open_ok = sum(1 for r in r_open if r is not None)

    # ---- T6 双边成本 ----------------------------------------------------
    nav_c2 = 1.0
    for t in trades:
        nav_c2 *= (ret[t["x"]] / ret[t["e"]]) * (1 - 0.002)

    # ---- T7 前视敏感（birth 顺延） --------------------------------------
    lag_rows = {}
    for k in (0, 1, 2, 3, 4, 6, 8, 10, 20):
        r = run_at(k)
        lag_rows[k] = {"n": r["n"], "win": r["win"], "ret": r["ret"],
                       "mdd": r["mdd"], "calmar": (r["ret"] / r["mdd"]) if r["mdd"] else None}

    # ---- T7b 入场日距所用支撑线 birth 的天数 ----------------------------
    birth_gap = []
    for t in trades:
        i = idx[t["e"]]
        ln = st["lines"][i]
        if not ln:
            continue
        b = idx.get(ln["sup"]["C"]["date"])
        birth_gap.append({"e": t["e"], "e_minus_birth": None if b is None else i - b,
                          "sup_tag": ln["sup"]["tag"], "r": t["r"]})

    # ---- T7c 顺延 4 根后，哪几笔换了（定位前视暴露点） -------------------
    lag4 = run_at(B0 + 4)     # 在当前标准之上再顺延 4 根（压力测试，非标准档）
    be = {t["e"]: t for t in trades}
    le = {t["e"]: t for t in lag4["trades"]}
    only_base = [be[d] for d in be.keys() - le.keys()]
    only_lag = [le[d] for d in le.keys() - be.keys()]
    same_changed = [{"e": d, "r_base": be[d]["r"], "r_lag4": le[d]["r"],
                     "x_base": be[d]["x"], "x_lag4": le[d]["x"]}
                    for d in be.keys() & le.keys() if abs(be[d]["r"] - le[d]["r"]) > 0.05]
    hold_min = min(t["d"] for t in trades)

    # ---- T8 三处口径一起改（保守口径） ----------------------------------
    cons = run_at(B0)
    nav_c = 1.0
    for t in cons["trades"]:
        nav_c *= (ret[t["x"]] / ret[t["e"]]) * (1 - 0.002)
    mtm_c = mtm_drawdown(raw, cons["trades"], ret)
    conservative = {
        "rules": f"当前标准 birth+{B0} 根 + 双边成本 0.2% + mark-to-market 回撤",
        "n": cons["n"], "win": cons["win"],
        "ret": round((nav_c - 1) * 100, 2), "mdd_mtm": mtm_c["mdd_mtm"],
        "calmar": round((nav_c - 1) * 100 / mtm_c["mdd_mtm"], 2) if mtm_c["mdd_mtm"] else None,
    }

    # ---- T9 起点：2012（冻结）vs 2010（全样本） --------------------------
    def bench_from(d0: str) -> float:
        i = next(i for i, d in enumerate(dates) if d >= d0)
        return (ret[dates[-1]] / ret[dates[i]] - 1) * 100

    starts = {"2012-01-01": bench_from("2012-01-01"), "2010-01-01": bench_from("2010-01-01")}

    yrs = (idx[dates[-1]] - idx[dates[next(i for i, d in enumerate(dates) if d >= "2012-01-01")]]) / 242.0
    nav_base = 1 + base["ret"] / 100
    out = {
        "symbol": SYM, "params": {"near": a.near, "pair": pair, "exit": a.exit, "or3": OR3,
                        "entry_id": a.entry, "gate": GATE,
                                  "start": "2012-01-01", "cost_one_side": COST},
        "engine": met | {"skipped_nonpos": base.get("skipped_nonpos")},
        "T1_independent": {"n": len(rows), "worst_delta_pp": round(worst, 3),
                           "all_match": worst < 0.011, "rows": rows},
        "T2_compound": {"prod_minus_1_pct": round((prod - 1) * 100, 2),
                        "note": "用独立重算的精确 r（非 trades 里 round 2 位的展示值）连乘",
                        "engine_ret": base["ret"], "match": abs((prod - 1) * 100 - base["ret"]) < 0.05},
        "T3_bench_cagr": {"bench_pct": round(bench, 2),
                          "years": round(yrs, 1),
                          "cagr_strategy": round((nav_base ** (1 / yrs) - 1) * 100, 2),
                          "cagr_bench": round(((1 + bench / 100) ** (1 / yrs) - 1) * 100, 2)},
        "T4_mtm_drawdown": mtm | {"engine_mdd": base["mdd"],
                                  "calmar_mtm": round(base["ret"] / mtm["mdd_mtm"], 2) if mtm["mdd_mtm"] else None},
        "T5_next_open": {"trades_usable": open_ok, "ret_pct": round((nav_open - 1) * 100, 2),
                         "delta_vs_engine_pp": round((nav_open - 1) * 100 - base["ret"], 2)},
        "T6_cost_two_sides": {"ret_pct": round((nav_c2 - 1) * 100, 2),
                              "delta_vs_engine_pp": round((nav_c2 - 1) * 100 - base["ret"], 2)},
        "T7_birth_lag": {str(k): v for k, v in lag_rows.items()},
        "T7b_entry_vs_sup_birth": birth_gap,
        "T7c_lag4_changes": {"only_base": only_base, "only_lag": only_lag,
                             "same_entry_diff": same_changed,
                             "hold_days_min": hold_min},
        "T8_conservative": conservative,
        "T9_bench_by_start": {k: round(v, 2) for k, v in starts.items()},
    }
    p = Path(a.out) if a.out else META / f"{SYM}-return-truth.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"═══ {SYM} 收益真伪审计 · near={a.near} pair={pair} exit={a.exit} "
          f"{('三条OR' if OR3 else '只做①')}（entry={a.entry}）═══")
    print(f"T0 引擎：{met['n']} 笔 / 胜率 {met['win']}% / 收益 {met['ret']}% / 回撤 {met['mdd']}% / "
          f"Calmar {met['calmar']} / 在场 {met['expo']}%")
    print(f"T1 逐笔独立复算：worst Δ {worst:.3f}pp → {'全部一致' if worst < 0.011 else '有偏差'}")
    print(f"T2 复利闭合：prod-1 = {(prod-1)*100:.2f}% vs 引擎 {met['ret']}% → "
          f"{'一致' if abs((prod-1)*100-met['ret'])<0.05 else '不一致'}")
    print(f"T3 年化：策略 {(nav_base**(1/yrs)-1)*100:.2f}% vs 基准 {( (1+bench/100)**(1/yrs)-1)*100:.2f}% "
          f"（{yrs:.1f} 年，基准 {bench:.2f}%）")
    print(f"T4 回撤：引擎（仅平仓日）{met['mdd']}% vs mark-to-market {mtm['mdd_mtm']}%（{mtm['mdd_mtm_at']}）"
          f" → Calmar {met['calmar']} vs {met['ret']/mtm['mdd_mtm'] if mtm['mdd_mtm'] else None:.2f}")
    print(f"T5 次日开盘成交：{open_ok}/{len(trades)} 笔可用 → {((nav_open-1)*100):.2f}% "
          f"（Δ {((nav_open-1)*100-met['ret']):+.2f}pp）")
    print(f"T6 双边成本 0.2%：{((nav_c2-1)*100):.2f}%（Δ {((nav_c2-1)*100-met['ret']):+.2f}pp）")
    print("T7 线可用日顺延 k 根（前视敏感）：")
    for k, v in lag_rows.items():
        print(f"   k={k:<2} {v['n']:>2} 笔 / 胜率 {v['win']:>4}% / 收益 {v['ret']:>8}% / 回撤 {v['mdd']}%")
    gaps = [x["e_minus_birth"] for x in birth_gap if x["e_minus_birth"] is not None]
    if gaps:
        import statistics as s
        print(f"T7b 入场日 − 支撑线 C 端点日：min {min(gaps)} / median {s.median(gaps)} / max {max(gaps)} 日，"
              f"≤4 日的 {sum(1 for g in gaps if g <= 4)}/{len(gaps)} 笔")
    print(f"T7c 顺延 4 根：消失 {len(only_base)} 笔 / 新增 {len(only_lag)} 笔 / 同日入场但结果变 {len(same_changed)} 笔；"
          f"最短持仓 {hold_min} 日")
    for r_ in only_base:
        print(f"   仅基准有：{r_['e']} → {r_['x']}  {r_['r']:+}%")
    for r_ in only_lag:
        print(f"   仅顺延有：{r_['e']} → {r_['x']}  {r_['r']:+}%")
    print(f"T8 保守口径（birth+4 + 双边0.2% + MTM回撤）：{conservative['n']} 笔 / 胜率 {conservative['win']}% / "
          f"收益 {conservative['ret']}% / 回撤 {conservative['mdd_mtm']}% / Calmar {conservative['calmar']}")
    print("T9 基准随起点：" + " | ".join(f"{k} 起 {v:.2f}%" for k, v in starts.items()))
    print(f"→ {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
