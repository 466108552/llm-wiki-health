#!/usr/bin/env python3
"""趋势线（三OR入场 + 009a离场）+ 完整缠论三类买卖点 组合回测。

回答用户 2026-12-04 提问：「完整缠论·日线三类买卖点 + 趋势线 是不是更好」。

设计：
  1) 两个系统各自还原为**逐日潜在信号**（不只是已成交笔），才能公平处理
     「提前离场后重新入场」——若只取成交笔，提前离场后的空档会漏掉再入场信号。
  2) 口径完全对齐：600309 raw(结构) + hfq(收益)、起点 2012-01-01、
     单边成本 0.1%、期末强平、只做多。缠论逐 bar 重算无前视。
  3) 两个单系统模式 T_base / C_base 必须先复现原结果（34笔/+503.99%、
     135笔/+59.47%），否则组合结果不可信。
  4) 组合规则（入场/离场分离）：
     T_base        : T.entry          / T.exit
     C_base        : C.buy            / C.sell
     T_entry_C_exit: T.entry          / T.exit 或 C.sell（先到先走）
     T_C_confirm   : T.entry 且近W日C.buy / T.exit
     C_entry_T_exit: C.buy            / T.exit 或 C.sell
     AND_both      : T.entry 且近W日C.buy / T.exit 或 C.sell
     OR_both       : T.entry 或 C.buy / T.exit 或 C.sell

非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as T  # noqa: E402
import build_chan_full_backtest as C  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"
OUT = META / "600309-chan-trendline-combo.json"

# 组合规则：entry / exit；W 为买点确认窗口（交易日）
MODES = {
    "T_base":         ("T",     "T"),
    "C_base":         ("C",     "C"),
    "T_entry_C_exit": ("T",     "T|C"),
    "T_C_confirm":    ("T&C",   "T"),
    "C_entry_T_exit": ("C",     "T|C"),
    "AND_both":       ("T&C",   "T|C"),
    "OR_both":        ("T|C",   "T|C"),
}


def trendline_signals(raw, hq):
    """趋势线主档逐日潜在信号：entry(三OR) / exit(009a)，与主档 simulate 逐字对齐。"""
    dates = [b["date"] for b in raw]
    closes = [b["close"] for b in raw]
    vols = [b.get("volume") or 0 for b in raw]
    m4, m5 = T.ma(closes, 4), T.ma(closes, 5)
    m12, m72 = T.ma(closes, 12), T.ma(closes, 72)
    near_pair = (1, 4)
    mac = {1: closes, 4: m4}

    eps_d = T.daily_endpoints(raw, "close", 4, T.CONFIRM_D)
    candles, _ = T.build_synthetic_candles(raw, eps_d, 5, 72, T.CONFIRM_D)
    syn = T.synth_abc(candles, T.SYN_GAP, merge=False)
    pool = T.build_line_pool(raw, syn, T.POOL_MAX_SKIP)
    lines = T.make_lines_pool(raw, pool, True, "hits", T.LINE_HIT_TOL)

    entry, exits = {}, {}
    i0 = next(i for i, d in enumerate(dates) if d >= T.TRADE_START)
    for i in range(i0, len(raw)):
        d = dates[i]
        c = closes[i]
        ln = lines[i]
        sup = ln["sup"]["px"] if ln else None
        ds = (c / sup - 1) * 100 if sup else None
        gold = bool(m5[i-1] and m12[i-1] and m5[i-1] <= m12[i-1] and m5[i] > m12[i])
        gold72 = bool(m5[i-1] and m72[i-1] and m5[i-1] <= m72[i-1] and m5[i] > m72[i])
        mf_, ms_ = mac[1], mac[4]
        gold_pair = bool(i > 0 and mf_[i-1] is not None and ms_[i-1] is not None
                         and mf_[i-1] <= ms_[i-1] and mf_[i] > ms_[i])
        dead = bool(m5[i-1] and m12[i-1] and m5[i-1] >= m12[i-1] and m5[i] < m12[i])
        base = vols[i-5:i]
        vol_ratio = (vols[i] / (sum(base) / len(base))) if len(base) == 5 and sum(base) > 0 else 0.0
        m12_down = bool(i >= T.EXIT_M12_W and m12[i - T.EXIT_M12_W]
                        and m12[i] < m12[i - T.EXIT_M12_W])

        esrc = None
        if gold_pair and ds is not None and 0 <= ds <= T.NEAR_MAIN:
            esrc = "近支撑+M1叉M4"
        if T.ENTRY_017["entry_gold12_vol"] and gold and vol_ratio >= T.ENTRY_017["entry_vol_th"]:
            esrc = (esrc + "+" if esrc else "") + "金叉M12放量"
        if T.ENTRY_017["entry_gold72_vol"] and gold72 and vol_ratio >= T.ENTRY_017["entry_vol_th"]:
            esrc = (esrc + "+" if esrc else "") + "金叉M72放量"
        if esrc:
            entry[d] = esrc

        reason = None
        if dead and (vol_ratio >= T.EXIT_VOL_TH or m12_down):
            reason = "死叉M12" + ("+放量" if vol_ratio >= T.EXIT_VOL_TH else "") \
                     + ("+M12向下" if m12_down else "")
        if reason:
            exits[d] = reason
    return entry, exits, i0


def chan_signals(raw, i0):
    """完整缠论逐日新增三类买卖点（逐 bar 重算、候选集合跨日新增，无前视）。"""
    dates = [b["date"] for b in raw]
    st0, _, cen0, dv0 = C.structure(raw[:i0])
    prev = C.signal_state(st0, cen0, dv0)
    sigs_by_date = {}
    for i in range(i0, len(raw)):
        d = dates[i]
        st, _, cen, dv = C.structure(raw[:i+1])
        cur = C.signal_state(st, cen, dv)
        sigs = C.diff_signals(prev, cur)
        prev = cur
        if sigs:
            sigs_by_date[d] = sigs
    return sigs_by_date


def has_kind(sigs, typ):
    return any(s["type"] == typ for s in sigs)


def first_kind(sigs, typ):
    return next(s["kind"] for s in sigs if s["type"] == typ)


def combo(dates, hq, i0, t_ent, t_ext, c_sig, entry_rule, exit_rule, window=5):
    """组合状态机：只做多、单仓位、信号当日收盘成交。"""
    pos = None
    nav, peak, mdd, expo = 1.0, 1.0, 0.0, 0
    trades = []
    n = len(dates)
    for i in range(i0, n):
        d = dates[i]
        cs = c_sig.get(d, [])
        te, tx = t_ent.get(d), t_ext.get(d)
        cb, cx = has_kind(cs, "buy"), has_kind(cs, "sell")

        def c_buy_in_window():
            return any(has_kind(c_sig.get(dates[j], []), "buy")
                       for j in range(max(i0, i - window + 1), i + 1))

        if pos is None:
            ent = False
            if entry_rule == "T":
                ent = bool(te)
            elif entry_rule == "C":
                ent = cb
            elif entry_rule == "T&C":
                ent = bool(te) and c_buy_in_window()
            elif entry_rule == "T|C":
                ent = bool(te) or cb
            if ent:
                src = te or (first_kind(cs, "buy") if cb else "—")
                pos = {"e": d, "i": i, "rq": hq[d], "src": src}
        else:
            expo += 1
            ext = False
            if exit_rule == "T":
                ext = bool(tx)
            elif exit_rule == "C":
                ext = cx
            elif exit_rule == "T|C":
                ext = bool(tx) or cx
            if ext:
                rp = hq[d]
                r = (rp / pos["rq"]) * (1 - C.COST) - 1
                trades.append({"e": pos["e"], "x": d, "d": i - pos["i"],
                               "ek": pos["src"], "xk": tx or (first_kind(cs, "sell") if cx else "—"),
                               "r": round(r * 100, 2),
                               "trig": "T" if tx else "C"})
                nav *= 1 + r
                pos = None
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)

    if pos:
        d = dates[-1]
        r = (hq[d] / pos["rq"]) * (1 - C.COST) - 1
        trades.append({"e": pos["e"], "x": d, "d": n - 1 - pos["i"],
                       "ek": pos["src"], "xk": "期末强平", "r": round(r * 100, 2), "trig": "END"})
        nav *= 1 + r
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)

    wins = sum(1 for t in trades if t["r"] > 0)
    ret = (nav - 1) * 100
    return {"n": len(trades), "wins": wins,
            "win": round(100 * wins / len(trades), 1) if trades else 0.0,
            "ret": round(ret, 2), "mdd": round(mdd, 2),
            "calmar": round(ret / mdd, 2) if mdd else None,
            "expo": round(100 * expo / (n - i0), 1),
            "avg_hold": round(sum(t["d"] for t in trades) / len(trades), 1) if trades else 0,
            "trades": trades}


def main():
    ap = argparse.ArgumentParser(description="趋势线 + 完整缠论三类买卖点组合回测")
    ap.add_argument("--window", type=int, default=5, help="买点确认窗口（交易日），默认5")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    raw = C.load("600309-daily-2010-raw.json")
    hfq = C.load("600309-daily-2010-hfq.json")
    hq = {b["date"]: b["close"] for b in hfq}
    dates = [b["date"] for b in raw]

    print("还原趋势线逐日信号...", flush=True)
    t_ent, t_ext, i0 = trendline_signals(raw, hq)
    print(f"  趋势线入场信号 {len(t_ent)} 日 / 离场信号 {len(t_ext)} 日", flush=True)
    print("逐 bar 重算缠论三类买卖点（约 40 秒）...", flush=True)
    c_sig = chan_signals(raw, i0)
    print(f"  缠论带信号交易日 {len(c_sig)} 日", flush=True)

    results = {}
    for name, (er, xr) in MODES.items():
        r = combo(dates, hq, i0, t_ent, t_ext, c_sig, er, xr, a.window)
        results[name] = r
        print("{:<18s} {:>4d}笔 胜率{:>5.1f}% 收益{:>+10.2f}% 回撤{:>6.2f}% "
              "Calmar{:>6} 仓位{:>5.1f}% 均持仓{:>6.1f}日".format(
                  name, r["n"], r["win"], r["ret"], r["mdd"], r["calmar"], r["expo"], r["avg_hold"]),
              flush=True)

    base_t = results["T_base"]
    base_c = results["C_base"]
    print("\n校验：T_base 应= 34笔/+503.99%/回撤40.14%；C_base 应= 135笔/+59.47%/回撤41.19%")
    ok_t = (base_t["n"] == 34 and abs(base_t["ret"] - 503.99) < 0.05)
    ok_c = (base_c["n"] == 135 and abs(base_c["ret"] - 59.47) < 0.05)
    print(f"  T_base {'PASS' if ok_t else 'FAIL'} | C_base {'PASS' if ok_c else 'FAIL'}")

    # 窗口敏感性：验证 W=1~3 低回撤是否稳定，以及 W=20 收益超越是不是噪声
    er, xr = MODES["T_C_confirm"]
    window_sens = {}
    for w in (0, 1, 3, 5, 10, 20, 40):
        r = combo(dates, hq, i0, t_ent, t_ext, c_sig, er, xr, w)
        window_sens[str(w)] = {k: r[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo")}
        print("  W=%2d → %3d笔 收益%+9.2f%% 回撤%6.2f%% Calmar%s" %
              (w, r["n"], r["ret"], r["mdd"], r["calmar"]), flush=True)

    # 归因：缠论卖点提前离场到底切掉了什么
    early = [t for t in results["T_entry_C_exit"]["trades"] if t["trig"] == "C"]
    tm = {t["e"]: t for t in base_t["trades"]}
    matched = [(t, tm[t["e"]]) for t in early if t["e"] in tm]
    diff_sum = round(sum(t["r"] - o["r"] for t, o in matched), 2)
    attribution = {
        "early_exit_n": len(early), "matched_n": len(matched),
        "single_trade_diff_sum_pp": diff_sum,
        "worst_cuts": sorted(
            [{"entry": t["e"], "c_exit": t["x"], "c_ret": t["r"],
              "t_exit": o["x"], "t_ret": o["r"], "diff": round(t["r"] - o["r"], 2)}
             for t, o in matched], key=lambda x: x["diff"])[:5],
    }
    print("  缠论卖点提前离场 %d 笔，可匹配 %d 笔，单笔差合计 %.2fpp（简单加总）" %
          (len(early), len(matched), diff_sum), flush=True)

    payload = {
        "meta": {
            "symbol": "600309", "start": C.TRADE_START, "cost_oneway": C.COST,
            "window": a.window,
            "data": "600309-daily-2010-raw.json(结构) + 600309-daily-2010-hfq.json(收益)",
            "trendline": "主档三OR入场(near12/M1×M4、金叉M12放量、金叉M72放量) + 009a离场(死叉M12且放量或M12向下)",
            "chan": "三类买卖点逐bar重算、候选集合跨日新增，单级别笔近似",
            "verify": {"T_base": ok_t, "C_base": ok_c},
            "caveat": "历史推算，非买卖建议 R1/R5/R6",
        },
        "signal_days": {"trend_entry": len(t_ent), "trend_exit": len(t_ext), "chan": len(c_sig)},
        "window_sensitivity": window_sens,
        "attribution": attribution,
        "results": results,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已写入 {OUT.relative_to(BASE)}")
    if a.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
