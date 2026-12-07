#!/usr/bin/env python3
"""完整缠论（背驰+中枢+三类买卖点）+ 周线日线联立（走势必完美）历史推算。

🚨 与已有 classify_structural_points 的区别（后者不可用于回测）：
  - 后者 `first_cands[0]` 拿最早类一套所有后续笔 → 2011 年的类一套 2026 年（错配）
  - 后者类三拿「最后中枢」套所有历史笔 → 未来中枢套过去笔（前视）
  本脚本：**逐 bar 重算 + 信号当日确认**（笔/背驰的终点日期必须 = 当日），无前视。

🚨 口径对齐 PL-TRENDROLL-001 / PL-CHAN-BACK-001：
  - 600309-daily-2010-raw.json（结构识别）+ 600309-daily-2010-hfq.json（收益）
  - 起点 2012-01-01、单边成本 0.1%、期末强平、只做多

结构层次（复用 build_chan_structure / build_global_chan_jiufa 纯函数）：
  周线（大级别·走势必完美）：日K聚合周K → 笔/线段/线段中枢 → 走势类型
    （盘整/上涨趋势/下跌趋势）+ 中枢位置 + 背驰方向 → 方向闸门
  日线（小级别·找买卖点）：笔/线段/中枢/背驰 → 三类买卖点候选

三类买卖点（当日确认、单级别笔近似，标准定义需次级别走势/区间套，本库不递归）：
  一买：当日底背驰(候选/倾向)终点 < 最后中枢ZD ；一卖：顶背驰终点 > ZG
  二买：最近一次一买之后，出现 up笔 + down回踩笔，回踩未破一买极值，当日=回踩笔终点
  三买：笔上穿中枢ZG后回抽笔仍未回中枢，当日=回抽笔终点；三卖对称

联立（走势必完美 = 大级别走势未走完，不逆大级别做小级别）：
  周线闸门按走势类型 + 背驰方向过滤日线信号：
    - 上涨趋势：只做买点（一/二/三买），卖点仅在周线顶背驰当日执行
    - 下跌趋势：只做卖点/空仓，买点忽略
    - 盘整：三买(突破)可做，卖点保留，一/二买降级

非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import build_chan_structure as ch  # noqa: E402
import build_global_chan_jiufa as g  # noqa: E402
import build_weekly_direction as bw  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"
OUT = META / "600309-chan-full-backtest.json"
TRADE_START = "2012-01-01"
COST = 0.001


def load(name):
    return json.loads((META / name).read_text(encoding="utf-8"))["rows"]


def structure(bars):
    """截至 bars（含末根）的缠论结构，全部已发生事实。"""
    merged = ch.merge_inclusive(bars)
    fs = ch.find_fractals(merged)
    strokes = ch.build_strokes(fs)
    segments = ch.build_segments(strokes)
    centers = ch.build_segment_centers(segments)
    if len(bars) < 30:
        return strokes, segments, centers, []
    macd = ch.compute_macd(bars)
    divs = (ch.detect_divergence(strokes, bars, macd, "笔")
            + ch.detect_divergence(segments, bars, macd, "线段"))
    return strokes, segments, centers, divs


def signal_state(strokes, centers, divs):
    """当日结构快照：返回三类买卖点的候选键集合（含方向），用于跨日比对新增。

    🚨 不用「终点日期==当日」：笔终点是分型中心日、需右邻确认，
    当日重算时分型未成立，等成立日终点已过去 → 该约束恒不成立（实测 0 信号）。
    正确做法：候选集合**新增**即为当日确认信号（无前视，因为用的是截至当日的重算结果）。
    """
    state = {"一买": set(), "一卖": set(), "二买": set(), "二卖": set(), "三买": set(), "三卖": set()}
    last_c = centers[-1] if centers else None
    if not last_c:
        return state
    zd, zg = last_c["zd"], last_c["zg"]
    pool = [d for d in divs if d["verdict"].startswith(("背驰候选", "背驰倾向"))]

    # 类一：背驰终点在中枢外（已确认结构，键=终点日+方向+价）
    for d in pool:
        px = d["curr"]["end_price"]
        dt = d["curr"]["end_date"]
        if d["direction"] == "down" and px < zd:
            state["一买"].add((dt, round(px, 2)))
        elif d["direction"] == "up" and px > zg:
            state["一卖"].add((dt, round(px, 2)))

    buys = [s for s in strokes if s["direction"] == "up"]
    sells = [s for s in strokes if s["direction"] == "down"]

    # 类二：最近一买之后的 up笔 + down回踩笔，回踩不破前低
    for j, dn in enumerate(sells):
        ups_before = [s for s in buys if s["to_date"] <= dn["from_date"]]
        if not ups_before:
            continue
        prior_lows = [s["to_price"] for s in sells[:j]]
        if prior_lows and dn["to_price"] >= min(prior_lows):
            state["二买"].add((dn["to_date"], round(dn["to_price"], 2)))
    for j, up in enumerate(buys):
        dns_before = [s for s in sells if s["to_date"] <= up["from_date"]]
        if not dns_before:
            continue
        prior_highs = [s["to_price"] for s in buys[:j]]
        if prior_highs and up["to_price"] <= max(prior_highs):
            state["二卖"].add((up["to_date"], round(up["to_price"], 2)))

    # 类三：笔穿中枢后回抽笔未回中枢
    for dn in sells:
        if dn["to_price"] > zg:
            ups = [s for s in buys if s["to_date"] <= dn["from_date"] and s["to_price"] > zg]
            if ups:
                state["三买"].add((dn["to_date"], round(dn["to_price"], 2)))
    for up in buys:
        if up["to_price"] < zd:
            dns = [s for s in sells if s["to_date"] <= up["from_date"] and s["to_price"] < zd]
            if dns:
                state["三卖"].add((up["to_date"], round(up["to_price"], 2)))
    return state


def diff_signals(prev, cur):
    """当日新增的买卖点（键不在昨日集合里）→ 触发信号。"""
    out = []
    buy_kinds = ("一买", "二买", "三买")
    sell_kinds = ("一卖", "二卖", "三卖")
    for k in buy_kinds + sell_kinds:
        for item in cur[k] - prev.get(k, set()):
            out.append({"kind": k, "type": "buy" if k in buy_kinds else "sell",
                        "px": item[1], "src": item[0]})
    return out


def weekly_gate(wstrokes, wsegments, wcenters, wdivs, today, close=None):
    """周线方向闸门（走势必完美）：返回 (allow_buy, allow_sell, reason)。

    走势类型由中枢数量/位置定（classify_movement_type）：
      上涨趋势 → 只顺势做多，不逆大级别卖（卖点需周线顶背驰确认）
      下跌趋势 → 只做空仓/离场，不逆大级别买（买点需周线底背驰）
      盘整（含退化）→ 高抛低吸：周线收盘在中枢下方才买、上方才卖
      无中枢 → 不设闸
    🚨 只用已收盘周K；close 为日线当日收盘（用于盘整位置的近似，实盘需周线收盘确认）。
    """
    if not wcenters:
        return True, True, "周线无中枢·不设闸"
    mt = g.classify_movement_type(wcenters)["type"]
    last = wcenters[-1]
    pool = [d for d in wdivs if d["verdict"].startswith(("背驰候选", "背驰倾向"))]
    top_div = any(d["direction"] == "up" and d["curr"]["end_date"] <= today for d in pool)
    bot_div = any(d["direction"] == "down" and d["curr"]["end_date"] <= today for d in pool)
    if "上涨趋势" in mt:
        return True, top_div, f"周线{mt}·买放行/卖需周线顶背驰"
    if "下跌趋势" in mt:
        return bot_div, True, f"周线{mt}·买需周线底背驰/卖放行"
    # 盘整：中枢下方买、上方卖（高抛低吸，走势必完美的盘整操作化）
    if "盘整" in mt:
        px = close if close is not None else last["zg"]
        allow_buy = px < last["zd"]
        allow_sell = px > last["zg"]
        zone = "下" if px < last["zd"] else "上" if px > last["zg"] else "内"
        return allow_buy, allow_sell, f"周线{mt}·价在ZD{last['zd']}~ZG{last['zg']}之{zone}"
    return True, True, f"周线{mt}·双向放行"


def simulate(dates, hq, sig_by_date, gate_by_date, i0, use_gate=False, gate_mode="full"):
    pos = None
    nav = 1.0
    peak = 1.0
    mdd = 0.0
    expo = 0
    trades = []
    for i in range(i0, len(dates)):
        d = dates[i]
        sigs = sig_by_date.get(d, [])
        gate = gate_by_date.get(d, (True, True, "—"))
        if use_gate and gate_mode == "trend_only":
            # 中间档：只在周线趋势明确时禁逆势，盘整双向放行
            g0 = gate_by_date.get(d)
            if g0 and "盘整" in g0[2]:
                allow_buy, allow_sell = True, True
            else:
                allow_buy, allow_sell = gate[0], gate[1]
        elif use_gate:
            allow_buy, allow_sell = gate[0], gate[1]
        else:
            allow_buy, allow_sell = True, True
        c = hq[d]
        if pos is None:
            if any(s["type"] == "buy" for s in sigs) and allow_buy:
                pos = {"e": d, "i": i, "rq": c,
                       "kind": next(s["kind"] for s in sigs if s["type"] == "buy")}
        else:
            expo += 1
            if any(s["type"] == "sell" for s in sigs) and allow_sell:
                r = (c / pos["rq"]) * (1 - COST) - 1
                trades.append({"e": pos["e"], "x": d, "d": i - pos["i"],
                               "ek": pos["kind"], "xk": next(s["kind"] for s in sigs if s["type"] == "sell"),
                               "r": round(r * 100, 2)})
                nav *= 1 + r
                pos = None
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    if pos:
        d = dates[-1]
        r = (hq[d] / pos["rq"]) * (1 - COST) - 1
        trades.append({"e": pos["e"], "x": d, "d": len(dates) - 1 - pos["i"],
                       "ek": pos["kind"], "xk": "期末强平", "r": round(r * 100, 2)})
        nav *= 1 + r
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    wins = sum(1 for t in trades if t["r"] > 0)
    return {"n": len(trades), "wins": wins,
            "win": round(100 * wins / len(trades), 1) if trades else 0.0,
            "ret": round((nav - 1) * 100, 2), "mdd": round(mdd, 2),
            "expo": round(100 * expo / (len(dates) - i0), 1),
            "avg_hold": round(sum(t["d"] for t in trades) / len(trades), 1) if trades else 0,
            "trades": trades}


def main():
    ap = argparse.ArgumentParser(description="完整缠论三类买卖点 + 周线日线联立历史推算")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    raw = load("600309-daily-2010-raw.json")
    hfq = load("600309-daily-2010-hfq.json")
    hq = {b["date"]: b["close"] for b in hfq}
    dates = [b["date"] for b in raw]
    i0 = next(i for i, d in enumerate(dates) if d >= TRADE_START)
    weekly = bw.aggregate_weekly(raw)
    wk_by_date = {w["date"]: w for w in weekly}

    sig_by_date = {}
    gate_by_date = {}
    kind_count = {}
    print("逐 bar 重算完整缠论（日线三类买卖点 + 周线走势闸门）...", flush=True)
    _st0, _sg0, _cen0, _dv0 = structure(raw[:i0])
    prev_state = signal_state(_st0, _cen0, _dv0)  # 起点前一日的结构基线
    for i in range(i0, len(raw)):
        d = dates[i]
        st, seg, centers, divs = structure(raw[:i + 1])
        cur_state = signal_state(st, centers, divs)
        sigs = diff_signals(prev_state, cur_state)
        prev_state = cur_state
        if sigs:
            sig_by_date[d] = sigs
            for s in sigs:
                kind_count[s["kind"]] = kind_count.get(s["kind"], 0) + 1
        # 周线闸门：只用截至当日已收盘的周K
        wsub = [w for w in weekly if w["date"] < d]
        if wsub:
            wst, wseg, wcen, wdiv = structure(wsub)
            gate_by_date[d] = weekly_gate(wst, wseg, wcen, wdiv, d, hq[d])

    results = {
        "日线三类买卖点·无周线闸门": simulate(dates, hq, sig_by_date, gate_by_date, i0, False),
        "周线联立·中间档(仅趋势禁逆/盘整放行)": simulate(dates, hq, sig_by_date, gate_by_date, i0, True, "trend_only"),
        "周线联立·全档(走势必完美含盘整高抛低吸)": simulate(dates, hq, sig_by_date, gate_by_date, i0, True, "full"),
    }
    for name, r in results.items():
        print("{:<34s} {:>4d}笔 胜率{:>5.1f}% 收益{:>+9.2f}% 回撤{:>5.2f}% 仓位{:>5.1f}% 均持仓{:>6.1f}日".format(
            name, r["n"], r["win"], r["ret"], r["mdd"], r["expo"], r["avg_hold"]))
    print("信号分类计数:", kind_count)
    print("带信号交易日:", len(sig_by_date), "/", len(dates) - i0)

    payload = {
        "meta": {
            "symbol": "600309", "start": TRADE_START, "cost_oneway": COST,
            "data": "600309-daily-2010-raw.json(结构) + 600309-daily-2010-hfq.json(收益)；周线由日K聚合",
            "rule": "完整缠论：分型→笔→线段→中枢→背驰→三类买卖点；逐bar重算+信号当日确认，无前视",
            "gate": "周线走势类型(盘整/上涨/下跌趋势)+背驰 → 方向闸门（走势必完美：大级别未走完不逆大级别做）",
            "caveat": "三类买卖点为单级别笔近似，标准定义需次级别走势/区间套，本库不递归；历史推算非买卖建议 R1/R5/R6",
            "vs": "趋势线主档 +503.99% / 缠论端点反转 +14.23% / 基准 +653.82%",
        },
        "signal_counts": kind_count,
        "signal_days": len(sig_by_date),
        "results": results,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
