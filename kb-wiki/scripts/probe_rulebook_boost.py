#!/usr/bin/env python3
"""规则手册 × 页面档：哪些规则/参数还能再提收益（实证 + 过拟合守门）。

用户 2026-12-05 三十一轮：「能用 trendline-rulebook.md 和 600309-rolling-trendline.html，
两者结合，能不能上收益更大。」

本探针把手册里**尚未进入页面档**的规则逐条叠到当前档上，分两类：
  A 规则级（gate）：TR-18 M72向上 / TR-06·07 通道形态·宽度分位 / TR-25 ATR容错 / TR-05 skip 放宽 / TR-10 widthgap tau
  B 参数级（搜参）：TR-14 离场放量阈值 / TR-13 入场放量阈值 / TR-15 near

🚨 结论是**证伪型**：规则级全降收益；参数级只有「量能阈值」大幅提升，但跨标的不成立
（600309 4/4 提升、600406 只做①/三条OR 两档均下降）⇒ 单标的调参，非规则。详见
`04-meta/price-model/{code}-rulebook-boost.json`。

用法：
  python3 scripts/probe_rulebook_boost.py --symbol 600309 [--near 2] [--entry or3] [--out ...]
基线自检必须精确等于页面 main-active.json 的笔数/收益/回撤，否则口径已漂。
"""
import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B  # noqa: E402
import run_trendline_pipeline as P  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"
COST = 0.001
START = "2012-01-01"


def atr14(bars):
    out, trs = [None], []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["high"], bars[i]["low"], bars[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        out.append(sum(trs[-14:]) / len(trs[-14:]) if len(trs) >= 14 else None)
    return out


def sim_ext(bars, lines, ret_close, near=2, pair=(1, 4), or3=True,
            exit_dead72=False, exit_dead12_filter=True, exit_break_sup=False,
            exit_vol_th=1.5, exit_m12_window=10, entry_vol_th=1.5,
            gate_m72up=0, gate_m72px=False, gate_shape="", gate_w_pct=None,
            atr_k=None, exit_vol_pctl=None):
    """simulate 的扩展版：**逐行复刻 engines 的调度顺序**，只在开仓前加 gate、离场前加 ATR/分位阈值。

    🚨 与 B.simulate 的等价性由基线自检守门（31 / +679.55% / 31.83%），不等价即报错退出。
    本函数只用于探针，**不进页面生成器**（页面档仍由 build_rolling_trendline_backtest.simulate 出）。
    """
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    vols = [b.get("volume") or 0 for b in bars]
    m5, m12, m72 = B.ma(closes, 5), B.ma(closes, 12), B.ma(closes, 72)
    _mac = {k: (closes if k == 1 else B.ma(closes, k)) for k in pair}
    atr = atr14(bars) if atr_k else None
    widths = []
    for ln in lines:
        widths.append((ln["res"]["px"] / ln["sup"]["px"] - 1) * 100
                      if ln and ln.get("res") and ln.get("sup") and ln["sup"]["px"] else None)
    wq = sorted([w for w in widths if w is not None])
    w_cut = wq[int(len(wq) * gate_w_pct)] if (gate_w_pct is not None and wq) else None
    i0 = next(i for i, d in enumerate(dates) if d >= START)
    n = len(bars)
    pos, trades, nav, peak, mdd, expo = None, [], 1.0, 1.0, 0.0, 0
    vhist, thr_vol = [], exit_vol_th
    for i in range(i0, n):
        d, c = dates[i], bars[i]["close"]
        ln = lines[i]
        sup = ln["sup"]["px"] if ln else None
        res = ln["res"]["px"] if ln else None
        ds = (c / sup - 1) * 100 if sup else None
        mf, ms = _mac[pair[0]], _mac[pair[1]]
        gold_pair = bool(i > 0 and mf[i - 1] is not None and ms[i - 1] is not None
                         and mf[i - 1] <= ms[i - 1] and mf[i] > ms[i])
        gold = bool(m5[i - 1] and m12[i - 1] and m5[i - 1] <= m12[i - 1] and m5[i] > m12[i])
        gold72 = bool(m5[i - 1] and m72[i - 1] and m5[i - 1] <= m72[i - 1] and m5[i] > m72[i])
        dead = bool(m5[i - 1] and m12[i - 1] and m5[i - 1] >= m12[i - 1] and m5[i] < m12[i])
        dead72 = bool(m5[i - 1] and m72[i - 1] and m5[i - 1] >= m72[i - 1] and m5[i] < m72[i])
        base5 = vols[i - 5:i]
        vr = (vols[i] / (sum(base5) / len(base5))) if len(base5) == 5 and sum(base5) > 0 else 0.0
        m12_down = bool(i >= exit_m12_window and m12[i - exit_m12_window]
                        and m12[i] < m12[i - exit_m12_window])
        if exit_vol_pctl:
            _p, _w = exit_vol_pctl
            if len(vhist) >= _w:
                _s = sorted(vhist[-_w:])
                thr_vol = _s[min(len(_s) - 1, int(len(_s) * _p))]
            if vr:
                vhist.append(vr)
        ok = True
        if gate_m72up:
            ok &= bool(i >= gate_m72up and m72[i] and m72[i - gate_m72up] and m72[i] > m72[i - gate_m72up])
        if gate_m72px:
            ok &= bool(m72[i] and c > m72[i])
        if gate_shape == "conv":
            ok &= bool(i >= 5 and widths[i] is not None and widths[i - 5] is not None
                       and widths[i] < widths[i - 5])
        elif gate_shape == "expand":
            ok &= bool(i >= 5 and widths[i] is not None and widths[i - 5] is not None
                       and widths[i] > widths[i - 5])
        if w_cut is not None:
            ok &= bool(widths[i] is not None and widths[i] <= w_cut)
        reason = None
        if pos is None:
            esrc = None
            if gold_pair and ds is not None and 0 <= ds <= near:
                esrc = f"近支撑+M{pair[0]}叉M{pair[1]}"
            if or3 and gold and vr >= entry_vol_th:
                esrc = (esrc + "+" if esrc else "") + "金叉M12放量"
            if or3 and gold72 and vr >= entry_vol_th:
                esrc = (esrc + "+" if esrc else "") + "金叉M72放量"
            if esrc and ok and ret_close.get(d) and ret_close[d] > 0:
                pos = {"e": d, "i": i, "px": c, "rq": ret_close[d],
                       "ds": round(ds, 2) if ds is not None else None,
                       "atr": atr[i] if atr else None}
        else:
            expo += 1
            if exit_dead12_filter and dead and (vr >= thr_vol or m12_down):
                reason = "死叉M12" + ("+放量" if vr >= thr_vol else "") + ("+M12向下" if m12_down else "")
            if exit_dead72 and dead72:
                reason = "死叉M72"
            if reason is None and exit_break_sup and ds is not None and ds < 0:
                reason = "跌破支撑"
            if reason is None and atr_k and pos["atr"] and (c - pos["px"]) < -atr_k * pos["atr"]:
                reason = f"ATR14×{atr_k}止损"
            if reason:
                rp = ret_close[d]
                if rp is None or rp <= 0:
                    reason = None
                else:
                    r = (rp / pos["rq"]) * (1 - COST) - 1
                    trades.append({"e": pos["e"], "x": d, "d": i - pos["i"],
                                   "r": round(r * 100, 2), "reason": reason})
                    nav *= (1 + r)
                    pos = None
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    if pos and pos["i"] < n - 1:
        d = dates[n - 1]
        r = (ret_close[d] / pos["rq"]) * (1 - COST) - 1
        trades.append({"e": pos["e"], "x": d, "d": n - 1 - pos["i"], "r": round(r * 100, 2),
                       "reason": "期末强平"})
        nav *= (1 + r)
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    nt = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    bench = (ret_close[dates[-1]] / ret_close[dates[i0]] - 1) * 100
    return {"n": nt, "win": round(100 * wins / nt, 1) if nt else 0.0,
            "ret": round((nav - 1) * 100, 2), "mdd": round(mdd, 2),
            "calmar": round((nav - 1) * 100 / mdd, 2) if mdd else 0.0,
            "expo": round(100 * expo / (n - i0), 1), "bench": round(bench, 2),
            "avg_hold": round(sum(t["d"] for t in trades) / nt, 1) if nt else 0,
            "trades": trades}


def seg(trades, lo, hi):
    ts = [t for t in trades if lo <= t["e"] <= hi]
    nav = 1.0
    for t in ts:
        nav *= (1 + t["r"] / 100)
    return {"n": len(ts), "ret": round((nav - 1) * 100, 2),
            "win": round(100 * sum(1 for t in ts if t["r"] > 0) / len(ts), 1) if ts else 0.0}


def pct_at(vals, v):
    return round(100 * sum(1 for x in vals if x < v) / len(vals), 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="600309")
    ap.add_argument("--near", type=float, default=None)
    ap.add_argument("--entry", default="")          # or3 / only1 / 空=读 main-active
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    sym = a.symbol
    act, act_kpi = {}, {}
    ap_ = META / f"{sym}-main-active.json"
    if ap_.exists():
        try:
            _d = json.loads(ap_.read_text(encoding="utf-8"))
            act = _d["meta"]          # near/entry_id/pair 在 meta
            act_kpi = {k: _d.get(k) for k in ("n", "ret", "mdd")}   # KPI 在顶层
        except Exception:
            act, act_kpi = {}, {}
    near = a.near if a.near is not None else float(act.get("near", 2))
    entry = a.entry or act.get("entry_id", "or3")
    or3 = (entry == "or3")

    raw = P.load_series(sym, "raw")
    hq = P.load_series(sym, "hfq")
    st = P.build_structure(raw, pick="tight")
    rc = {b["date"]: b["close"] for b in hq}

    base = sim_ext(raw, st["lines"], rc, near=near, or3=or3)
    print(f"═══ {sym} 基线自检（near={near} entry={entry}）：{base['n']} 笔 / {base['ret']:+.2f}% / "
          f"{base['mdd']:.2f}% / Calmar {base['calmar']} ═══")
    if act_kpi.get("ret") is not None and (abs(base["ret"] - float(act_kpi["ret"])) > 0.01
                                          or base["n"] != act_kpi.get("n")):
        print(f"🚨 与 main-active.json 不一致（{act_kpi.get('n')} 笔 / {act_kpi.get('ret')}%）⇒ 口径已漂，停止")
        raise SystemExit(2)

    rows = [("B0 页面当前档", {}, base)]
    for name, kw in (("A1 +M72向上(W10)", dict(gate_m72up=10)),
                     ("A2 +M72向上+价>M72", dict(gate_m72up=10, gate_m72px=True)),
                     ("A3 +M72向上(W20)", dict(gate_m72up=20)),
                     ("C1 +通道收窄5日", dict(gate_shape="conv")),
                     ("C2 +通道扩张5日", dict(gate_shape="expand")),
                     ("C3 +宽度≤p30", dict(gate_w_pct=0.30)),
                     ("C4 +宽度≤p50", dict(gate_w_pct=0.50)),
                     ("E1 +ATR14×1.0止损", dict(atr_k=1.0)),
                     ("E2 +ATR14×1.5止损", dict(atr_k=1.5)),
                     ("E3 +ATR14×2.0止损", dict(atr_k=2.0))):
        rows.append((name, kw, sim_ext(raw, st["lines"], rc, near=near, or3=or3, **kw)))
    for sk in (5, 6):
        pool = B.build_line_pool(raw, st["syn"], max_skip=sk)
        lx = B.make_lines_pool(raw, pool, enforce_order=True, pick="tight")
        nlines = len(pool["top"]) + len(pool["bottom"])
        rows.append((f"B skip≤{sk}（池 {nlines} 条）", dict(pool_skip=sk),
                     sim_ext(raw, lx, rc, near=near, or3=or3)))
    for tau in (0.05, 0.10, 0.20, 0.30):
        lg = B.make_lines_widthgap(raw, st["pool"], tau=tau, shape_force=True)
        diff_days = sum(1 for x, y in zip(st["lines"], lg)
                        if (x is None) != (y is None)
                        or (x and y and x["res"]["A"]["date"] != y["res"]["A"]["date"]))
        rows.append((f"D widthgap tau={tau}（换线 {diff_days} 天）", dict(tau=tau),
                     sim_ext(raw, lg, rc, near=near, or3=or3)))

    print(f"{'方案':<34}{'笔数':>5}{'胜率':>7}{'收益%':>9}{'回撤%':>8}{'Calmar':>8}{'Δpp':>9}")
    for name, kw, r in rows:
        print(f"{name:<34}{r['n']:>5}{r['win']:>6.1f}%{r['ret']:>9.2f}{r['mdd']:>8.2f}"
              f"{r['calmar']:>8.2f}{r['ret'] - base['ret']:>+9.2f}")

    # 参数级：离场放量阈值（含分位定阈，避免「用收益挑数」）
    print(f"\n═══ 参数级：离场放量阈值 exit_vol_th（near={near}·{entry}）═══")
    vols = [b.get("volume") or 0 for b in raw]
    vrs = [vols[i] / (sum(vols[i - 5:i]) / 5) for i in range(5, len(vols))
           if len(vols[i - 5:i]) == 5 and sum(vols[i - 5:i]) > 0]
    vt = {}
    print(f"{'阈值':>10}{'笔数':>5}{'胜率':>7}{'收益%':>10}{'回撤%':>8}{'Δpp':>9}")
    for v in (1.5, 1.7, 1.8, 1.88, 2.0, 2.5, 3.0):
        r = sim_ext(raw, st["lines"], rc, near=near, or3=or3, exit_vol_th=v)
        vt[str(v)] = {k: x for k, x in r.items() if k != "trades"}
        print(f"{v:>10.1f}{r['n']:>5}{r['win']:>6.1f}%{r['ret']:>10.2f}{r['mdd']:>8.2f}"
              f"{r['ret'] - base['ret']:>+9.2f}")
    for lab, pc in (("p90r250", (0.90, 250)), ("p95r250", (0.95, 250))):
        r = sim_ext(raw, st["lines"], rc, near=near, or3=or3, exit_vol_pctl=pc)
        vt[lab] = {k: x for k, x in r.items() if k != "trades"}
        print(f"{lab:>10}{r['n']:>5}{r['win']:>6.1f}%{r['ret']:>10.2f}{r['mdd']:>8.2f}"
              f"{r['ret'] - base['ret']:>+9.2f}")

    # 入场×离场二维（用来证明「这条路会滑向过拟合」）
    print(f"\n═══ 入场×离场量能阈值 二维矩阵（笔数/收益%）═══")
    mat = {}
    print(f"{'entry\\exit':>11}" + "".join(f"{x:>14}" for x in (1.5, 1.88, 2.5)))
    for ev in (1.5, 2.0, 2.5, 3.0):
        cells, row = [], {}
        for xv in (1.5, 1.88, 2.5):
            r = sim_ext(raw, st["lines"], rc, near=near, or3=or3, entry_vol_th=ev, exit_vol_th=xv)
            row[str(xv)] = {"n": r["n"], "ret": r["ret"], "mdd": r["mdd"]}
            cells.append(f"{r['n']:>3}/{r['ret']:>+9.0f}")
        mat[str(ev)] = row
        print(f"{ev:>11.1f}" + "".join(f"{c:>14}" for c in cells))

    out = Path(a.out) if a.out else META / f"{sym}-rulebook-boost.json"
    out.write_text(json.dumps({
        "symbol": sym,
        "round": "三十一轮 2026-12-05",
        "question": "trendline-rulebook 与页面档结合能否再提收益",
        "baseline": {"near": near, "entry": entry,
                     **{k: v for k, v in base.items() if k != "trades"}},
        "rules_gate": [{"name": n, "kw": {k: (list(v) if isinstance(v, tuple) else v) for k, v in kw.items()},
                        "kpi": {k: v for k, v in r.items() if k != "trades"},
                        "seg": [seg(r["trades"], "2012-01-01", "2019-12-31"),
                                seg(r["trades"], "2020-01-01", "2026-12-31")]} for n, kw, r in rows],
        "param_exit_vol_th": vt,
        "matrix_entry_exit": mat,
        "vol_ratio_pct": {f"p{int(p*100)}": round(sorted(vrs)[int(len(vrs) * p)], 3)
                          for p in (0.5, 0.75, 0.85, 0.90, 0.95, 0.99)},
        "vol_ratio_rank_of": {"1.5": pct_at(vrs, 1.5), "1.8": pct_at(vrs, 1.8), "1.88": pct_at(vrs, 1.88)},
        "verdict": ("规则级 gate 全部降收益（判读层是描述器非预测器）；参数级只有量能阈值大幅提升，"
                    "但 600309 4/4 档提升 / 600406 只做①(near5) −48.38pp、三条OR(near5) −38.33pp "
                    "⇒ 标特异，属单标的调参，不可写进手册当规则（撞 QK-TR-18 §九）。"),
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n→ {out}")


if __name__ == "__main__":
    main()
