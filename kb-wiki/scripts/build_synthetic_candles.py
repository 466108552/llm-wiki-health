#!/usr/bin/env python3
"""M5×M72 交叉前后端点 → 合成K线（用于高点连高点 / 低点连低点）。

规则（用户定）：
  金叉(MA5上穿MA72)：前最近低点 = 合成K线起点价，后最近高点 = 终点价
  死叉(MA5下穿MA72)：前最近高点 = 起点价，后最近低点 = 终点价
  后点放宽到「交叉后最近同类型端点」，不限下一交叉（用户确认），保证16根全闭合
  合成K线: open=前点价, close=后点价, high=max, low=min
           实体方向=金叉红(涨)/死叉绿(跌, 中国习惯), 宽度用前点日期~后点日期
  连线: 每根合成K线的 high=高点、low=低点, 按时间连高点线/低点线
  二次缠论: 合成K线上再跑缠论得 A顶-C顶/A底-C底(min_gap=2 放宽, 非标准笔)
  延长线信号: 两条A-C连线按斜率(Δ价/Δbar)向两边延长 → 压制线放量上穿=空翻多、
              支撑线放量下穿=多翻空; 端点日收价=线价的构造假象已排除。
  三角内组合: 近支撑线(0~near%)+金叉5×12入场 → 近压制线(-near~0%)+死叉5×12离场;
              距离/信号用不复权(与线同空间), 收益用前复权(含分红); near与过滤敏感性。
              🚨结构性矛盾: 近支撑=下跌末端M72必向下, 与原规则M72入场过滤天然互斥。
MA: 日K收盘价简单均线 MA5/MA72, 交叉当日确认, 无前视。非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import build_chan_abc_trendline as cat  # noqa: E402
import build_chan_structure as ch  # noqa: E402

META_DIR = BASE / "wiki/06-invest/04-meta/price-model"
SRC_DAILY = META_DIR / "600309-daily-full.json"
OUT_DATA = META_DIR / "synthetic-candles.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/600309-synthetic-candles.html"
START = "2024-01-01"


def synth_chan_abc(candles, lines):
    """在 N 根合成K线上再跑缠论：包含处理 → 三根分型 → 严格老笔 → 端点 → ABC 连线。

    与原始日K缠论(CAT-001)的差别：
      - 输入是合成K线序列（每根 high=高点线取点/顶端点价、low=低点线取点/底端点价）；
      - 分型识别用 high/low（缠论标准），端点价直接取合成K线的 high(顶)/low(底)
        ——因为合成K线的 high/low 本身就是端点价，没有「原始K线 open/close」可退；
      - 合成K线只有 16 根（包含处理后 10 根），严格老笔 min_gap=4/3 一笔都成不了，
        主口径放宽到 min_gap=2 才能成 3 笔 → 4 端点 → 2 组 ABC；如实标注这不是标准笔。
    ABC = 连续三笔 A→B→C，A/C 同类型端点；连线 = A顶 high 连 C顶 high、A底 low 连 C底 low。
    """
    hp = {p["idx"]: p for p in lines["high_points"]}
    lp = {p["idx"]: p for p in lines["low_points"]}
    bars = [{"idx": c["idx"], "date": c["cross_date"], "high": c["high"], "low": c["low"]}
            for c in candles]
    merged = ch.merge_inclusive(bars)

    def build_fractals():
        fs = ch.find_fractals(merged)
        for f in fs:
            src = merged[f["idx"]]["src_indices"]  # 0-based 索引（指向 bars）
            if f["kind"] == "top":
                best = max(src, key=lambda i: bars[i]["high"])
                f["orig_idx"] = best
                f["orig_date"] = hp[best + 1]["date"]  # hp key 用 1-based 合成K线序号
            else:
                best = min(src, key=lambda i: bars[i]["low"])
                f["orig_idx"] = best
                f["orig_date"] = lp[best + 1]["date"]
            f["price"] = round(f["price"], 2)
            f["syn_idx"] = best + 1
        return fs

    fs = build_fractals()
    sens = {}
    for gap in (2, 3, 4):
        strokes = cat.strokes_from(fs, min_gap=gap)
        eps = cat.endpoints(strokes)
        abcs = []
        for i in range(len(eps) - 2):
            a, b, c = eps[i], eps[i + 1], eps[i + 2]
            if a["kind"] == c["kind"]:
                abcs.append({
                    "kind": a["kind"],
                    "A": {"date": a["date"], "price": a["price"], "syn_idx": a["t"] + 1},
                    "B": {"date": b["date"], "price": b["price"], "syn_idx": b["t"] + 1},
                    "C": {"date": c["date"], "price": c["price"], "syn_idx": c["t"] + 1},
                    "line": "下降线" if c["price"] < a["price"] else "上升线",
                })
        sens[str(gap)] = {"strokes": len(strokes), "endpoints": len(eps), "abcs": abcs}
    main_gap = "2"
    strokes = cat.strokes_from(fs, min_gap=2)
    eps = cat.endpoints(strokes)
    endpoints_out = [{
        "kind": e["kind"], "date": e["date"], "price": e["price"],
        "syn_idx": e["t"] + 1, "field": "high" if e["kind"] == "top" else "low",
    } for e in eps]
    return {
        "main_gap": 2, "merged_n": len(merged), "n_fractals": len(fs),
        "fractals": [{"kind": f["kind"], "date": f["orig_date"], "price": f["price"],
                      "syn_idx": f["syn_idx"]} for f in fs],
        "strokes": [{"from": f'{s["from_date"]}@{s["from_price"]:.2f}',
                     "to": f'{s["to_date"]}@{s["to_price"]:.2f}',
                     "dir": s["direction"]} for s in strokes],
        "endpoints": endpoints_out, "abcs": sens[main_gap]["abcs"], "sens": sens,
        "note": "合成K线 high=顶端点价/low=底端点价；分型用 high/low 识别、端点价取 high/low；"
                "主口径 min_gap=2（放宽，非标准笔），min_gap=3/4 无 ABC；连线 A顶-C顶 / A底-C底。",
    }


def extended_line_signals(bars, abc, qfq_close=None):
    """把两条 A-C 连线按斜率向两边延长成动态阈值线，检测放量突破/跌破。

    - 横轴=交易日序号（每根K线移动固定价格），slope=(C价-A价)/(C_bar-A_bar) 元/bar
    - 压制线(A顶-C顶,下降)：空翻多 = 昨收在线下 & 今收在线上 & 放量(量比>=1.5)
    - 支撑线(A底-C底,上升)：多翻空 = 昨收在线上 & 今收在线下 & 放量
    - 🚨 端点日收价恰=线价（线过端点），其"穿越"是构造假象，必须排除
    - 穿越判断用不复权（与端点线同空间）；前瞻20/60日收益用前复权（含分红）
    """
    dates = [b["date"] for b in bars]
    idx = {d: i for i, d in enumerate(dates)}
    n = len(bars)
    ep_dates = {e["date"] for e in abc["endpoints"]}

    def line_at(pair, t):
        d1, p1 = pair["A"]["date"], pair["A"]["price"]
        d2, p2 = pair["C"]["date"], pair["C"]["price"]
        return p1 + (p2 - p1) * (t - idx[d1]) / (idx[d2] - idx[d1])

    def slope_of(pair):
        return (pair["C"]["price"] - pair["A"]["price"]) / (
            idx[pair["C"]["date"]] - idx[pair["A"]["date"]])

    def vol_ratio(i):
        if i < 5:
            return None
        return bars[i]["volume"] / (sum(bars[j]["volume"] for j in range(i - 5, i)) / 5)

    def fwd(i, days):
        if not qfq_close or i + days >= n:
            return None
        d0, d1 = dates[i], dates[i + days]
        if d0 not in qfq_close or d1 not in qfq_close:
            return None
        return round((qfq_close[d1] / qfq_close[d0] - 1) * 100, 2)

    top = next((a for a in abc["abcs"] if a["kind"] == "top"), None)
    bot = next((a for a in abc["abcs"] if a["kind"] == "bottom"), None)
    if not top or not bot:
        return None

    # 逐日线价序列（2024 起，向两边延长：公式在全序列外推成立）
    i0 = next(i for i, d in enumerate(dates) if d >= START)
    series = []
    for i in range(i0, n):
        series.append({"date": dates[i], "close": bars[i]["close"],
                       "res": round(line_at(top, i), 2), "sup": round(line_at(bot, i), 2),
                       "vr": round(vol_ratio(i), 2) if vol_ratio(i) else None})

    def scan(pair, direction, th=1.5, pen=0.0, skip_ep=True):
        out = []
        for i in range(max(i0, 1), n):
            d = dates[i]
            if skip_ep and d in ep_dates:
                continue
            prev, cur = line_at(pair, i - 1), line_at(pair, i)
            c, pc = bars[i]["close"], bars[i - 1]["close"]
            vr = vol_ratio(i)
            if not vr or vr < th:
                continue
            if direction == "up" and pc < prev and c >= cur * (1 + pen / 100):
                out.append({"date": d, "close": c, "line": round(cur, 2), "vr": round(vr, 2),
                            "r20": fwd(i, 20), "r60": fwd(i, 60)})
            if direction == "down" and pc > prev and c <= cur * (1 - pen / 100):
                out.append({"date": d, "close": c, "line": round(cur, 2), "vr": round(vr, 2),
                            "r20": fwd(i, 20), "r60": fwd(i, 60)})
        return out

    # 构造端点日的假穿越（列出供对照，不作为信号）
    ep_rows = []
    for d in sorted(ep_dates):
        if d not in idx:
            continue
        i = idx[d]
        ep_rows.append({"date": d, "close": bars[i]["close"],
                        "res": round(line_at(top, i), 2), "sup": round(line_at(bot, i), 2),
                        "vr": round(vol_ratio(i), 2) if vol_ratio(i) else None})

    # 敏感性：量比 × 穿透幅度
    sens = {}
    for th in (1.5, 1.2, 1.0):
        sens[f"{th:.1f}"] = {}
        for pen in (0, 1, 2):
            up = scan(top, "up", th, pen)
            dn = scan(bot, "down", th, pen)
            sens[f"{th:.1f}"][str(pen)] = {"up": len(up), "down": len(dn),
                                            "up_rows": up, "down_rows": dn}

    main_up = scan(top, "up", 1.5, 0)
    main_dn = scan(bot, "down", 1.5, 0)

    # 当前状态
    last = n - 1
    c = bars[last]["close"]
    res_px, sup_px = line_at(top, last), line_at(bot, last)
    future = []
    for k in range(1, 6):
        future.append({"k": k, "res": round(line_at(top, last + k), 2),
                       "sup": round(line_at(bot, last + k), 2)})
    gap_track = []
    for d in [top["A"]["date"], bot["A"]["date"], top["C"]["date"], bot["C"]["date"], dates[last]]:
        i = idx[d]
        gap_track.append({"date": d, "gap": round(line_at(top, i) - line_at(bot, i), 2)})

    return {
        "rule": "压制线(A顶-C顶,下降)：放量上穿→空翻多；支撑线(A底-C底,上升)：放量下穿→多翻空。"
                "横轴=交易日序号, slope=Δ价/Δbar(元/bar); 放量=当日量/前5日均量≥1.5(九法口径)。"
                "端点日收价恰=线价, 其穿越是构造假象已排除。穿越判复用不复权(与端点线同空间), "
                "前瞻20/60日收益用前复权(含分红)。非买卖建议 R1/R5/R6。",
        "res": {"A": top["A"], "C": top["C"], "slope": round(slope_of(top), 4), "line": top["line"]},
        "sup": {"A": bot["A"], "C": bot["C"], "slope": round(slope_of(bot), 4), "line": bot["line"]},
        "series": series, "main_up": main_up, "main_dn": main_dn, "ep_rows": ep_rows,
        "sens": sens, "current": {"date": dates[last], "close": c,
                                   "res": round(res_px, 2), "sup": round(sup_px, 2),
                                   "to_res": round((res_px / c - 1) * 100, 2),
                                   "to_sup": round((c / sup_px - 1) * 100, 2),
                                   "future": future},
        "gap_track": gap_track,
    }


def triangle_combo(bars, qfq_close, near=10, m72up=False, vol_filter=False,
                   stop=None, maxhold=None, start=START):
    """收敛三角内组合策略：近支撑线+金叉5×12入场；近压制线+死叉5×12离场。

    - 近支撑 = 0 <= (收/支撑线-1)*100 <= near；近压制 = -near <= (收/压制线-1)*100 <= 0
    - 金叉/死叉用 MA5×MA12 收盘价简单均线，交叉当日确认，无前视
    - 可选过滤：M72向上(Δ=MA72[t]-MA72[t-10]>0)、放量(量比>=1.5)、跌破支撑止损、持有到期
    - 🚨 结构性矛盾：近支撑入场时价格处于下跌末端，M72 几乎必然向下，
      所以"M72向上"过滤会把这套抄底策略全部砍掉（不能用原规则那套入场过滤）。
    - 穿越/距离用不复权（与端点线同空间）；收益展示用前复权对齐（含分红）
    """
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    idx = {d: i for i, d in enumerate(dates)}
    n = len(bars)
    i0 = next(i for i, d in enumerate(dates) if d >= start)
    cost = 0.001

    def ma(k):
        out = [None] * n
        for i in range(k - 1, n):
            out[i] = sum(closes[i - k + 1:i + 1]) / k
        return out
    ma5, ma12, ma72 = ma(5), ma(12), ma(72)

    res = (("2024-10-08", 93.75), ("2026-03-03", 91.09))
    sup = (("2025-06-23", 52.53), ("2026-10-15", 64.95))

    def line_at(pair, t):
        (d1, p1), (d2, p2) = pair
        return p1 + (p2 - p1) * (t - idx[d1]) / (idx[d2] - idx[d1])

    def vol_ratio(i):
        if i < 5:
            return None
        return bars[i]["volume"] / (sum(bars[j]["volume"] for j in range(i - 5, i)) / 5)

    def d72(i):
        if i - 10 < 0 or ma72[i] is None or ma72[i - 10] is None:
            return None
        return ma72[i] - ma72[i - 10]

    pos = None
    trades = []
    skip_in = []
    for i in range(i0, n):
        c = closes[i]
        s, r = line_at(sup, i), line_at(res, i)
        ds = (c / s - 1) * 100
        dr = (c / r - 1) * 100
        gold = bool(ma5[i-1] and ma12[i-1] and ma5[i-1] <= ma12[i-1] and ma5[i] > ma12[i])
        dead = bool(ma5[i-1] and ma12[i-1] and ma5[i-1] >= ma12[i-1] and ma5[i] < ma12[i])
        v, d = vol_ratio(i), d72(i)
        if pos is None and gold:
            near_sup = 0 <= ds <= near
            ok = near_sup
            if ok and m72up:
                ok = d is not None and d > 0
            if ok and vol_filter:
                ok = bool(v and v >= 1.5)
            if ok:
                pos = {"e": dates[i], "i": i, "px": c, "ds": round(ds, 2),
                       "qpx": qfq_close.get(dates[i], c) if qfq_close else c}
            else:
                why = "距支撑过远" if not near_sup else ("M72向下" if (m72up and not (d and d > 0)) else "未放量")
                skip_in.append({"date": dates[i], "ds": round(ds, 1), "why": why})
        elif pos is not None:
            near_res = -near <= dr <= 0
            reason = None
            if dead and near_res:
                reason = "近压制+死叉"
            if stop and ds <= -stop:
                reason = f"跌破支撑{stop}%"
            if maxhold and i - pos["i"] >= maxhold:
                reason = f"持有到期{maxhold}日"
            if reason:
                qpx = qfq_close.get(dates[i], c) if qfq_close else c
                ret = (qpx / pos["qpx"]) * (1 - cost) - 1  # 收益用前复权（含分红）
                trades.append({"e": pos["e"], "ep": round(pos["px"], 2), "x": dates[i],
                               "xp": round(c, 2), "d": i - pos["i"], "r": round(ret * 100, 2),
                               "reason": reason, "entry_ds": pos["ds"]})
                pos = None
    if pos:
        i = n - 1
        c = closes[i]
        qpx = qfq_close.get(dates[i], c) if qfq_close else c
        ret = (qpx / pos["qpx"]) * (1 - cost) - 1
        trades.append({"e": pos["e"], "ep": round(pos["px"], 2), "x": dates[i],
                       "xp": round(c, 2), "d": i - pos["i"], "r": round(ret * 100, 2),
                       "reason": "期末强平", "entry_ds": pos["ds"]})

    n_tr = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    nav = 1.0
    for t in trades:
        nav *= (1 + t["r"] / 100)
    bench = (qfq_close[dates[-1]] / qfq_close[dates[i0]] - 1) * 100 if qfq_close else 0.0
    return {"n": n_tr, "wins": wins, "win": round(100 * wins / n_tr, 1) if n_tr else 0.0,
            "ret": round((nav - 1) * 100, 2), "bench": round(bench, 2),
            "excess": round((nav - 1) * 100 - bench, 2), "trades": trades,
            "skip_in": skip_in, "near": near}


def main():
    meta, bars = cat.load()
    by_date = {b["date"]: i for i, b in enumerate(bars)}
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    n = len(bars)

    merged = cat.ch.merge_inclusive(bars)
    fs = cat.fractals_with_field(bars, merged, "close")
    strokes = cat.strokes_from(fs, 4)
    eps = [e for e in cat.endpoints(strokes) if e["date"] >= START]

    # MA5 × MA72（日K收盘简单均线，交叉当日确认）
    ma5 = [None] * n
    ma72 = [None] * n
    for i in range(n):
        if i >= 4:
            ma5[i] = sum(closes[i - 4:i + 1]) / 5
        if i >= 71:
            ma72[i] = sum(closes[i - 71:i + 1]) / 72
    crosses = []
    for i in range(1, n):
        if None in (ma5[i], ma72[i], ma5[i - 1], ma72[i - 1]):
            continue
        if ma5[i - 1] <= ma72[i - 1] and ma5[i] > ma72[i]:
            crosses.append({"i": i, "date": dates[i], "type": "金叉"})
        if ma5[i - 1] >= ma72[i - 1] and ma5[i] < ma72[i]:
            crosses.append({"i": i, "date": dates[i], "type": "死叉"})
    crosses = [c for c in crosses if c["date"] >= START]

    candles = []
    for k, c in enumerate(crosses):
        want_pre = "bottom" if c["type"] == "金叉" else "top"
        want_post = "top" if c["type"] == "金叉" else "bottom"
        prior = [e for e in eps if e["date"] < c["date"] and e["kind"] == want_pre]
        post = [e for e in eps if c["date"] < e["date"] and e["kind"] == want_post]
        if not prior or not post:
            continue
        a, b = prior[-1], post[0]
        o, cl = a["price"], b["price"]
        hi, lo = max(o, cl), min(o, cl)
        # 合成K线区间内真实日K极值（供对照，不用作合成K线OHLC）
        seg = [bars[i] for i in range(by_date[a["date"]], by_date[b["date"]] + 1)]
        candles.append({
            "idx": k + 1, "year": c["date"][:4],
            "cross_date": c["date"], "cross_type": c["type"],
            "start_date": a["date"], "start_kind": a["kind"], "start_price": o,
            "end_date": b["date"], "end_kind": b["kind"], "end_price": cl,
            "open": o, "close": cl, "high": hi, "low": lo,
            "span_bars": by_date[b["date"]] - by_date[a["date"]],
            "pre_gap": c["i"] - by_date[a["date"]],
            "post_gap": by_date[b["date"]] - c["i"],
            "seg_true_high": max(x["high"] for x in seg),
            "seg_true_low": min(x["low"] for x in seg),
        })

    # 连线序列（按合成K线序号，high=高点线、low=低点线）
    lines = {
        "high_points": [{"idx": c["idx"], "date": c["end_date"] if c["cross_type"] == "金叉" else c["start_date"],
                         "price": c["high"], "cross": c["cross_date"], "type": c["cross_type"]} for c in candles],
        "low_points": [{"idx": c["idx"], "date": c["start_date"] if c["cross_type"] == "金叉" else c["end_date"],
                        "price": c["low"], "cross": c["cross_date"], "type": c["cross_type"]} for c in candles],
    }

    abc = synth_chan_abc(candles, lines)

    # 延长线信号：穿越判复用不复权 bars；前瞻收益用前复权（对齐日期集合）
    qfq_path = META_DIR / "600309-daily-qfq.json"
    qfq_close = None
    if qfq_path.exists():
        qa = json.loads(qfq_path.read_text(encoding="utf-8"))["rows"]
        qfq_close = {b["date"]: round(b["close"], 2) for b in qa if b["date"] in by_date}
    ext = extended_line_signals(bars, abc, qfq_close)

    # 三角内组合策略：近支撑金叉入 / 近压制死叉出
    cmb = {}
    for near in (5, 8, 10, 12, 15, 20, 30):
        r = triangle_combo(bars, qfq_close, near=near)
        cmb[f"n{near}"] = {k: r[k] for k in ("n", "win", "ret", "bench", "excess", "trades", "skip_in", "near")}
    filters = {}
    for name, kw in [("基准near10", {}), ("M72向上", {"m72up": True}),
                     ("放量1.5", {"vol_filter": True}), ("M72+放量", {"m72up": True, "vol_filter": True}),
                     ("止损10%", {"stop": 10}), ("持有120日", {"maxhold": 120})]:
        r = triangle_combo(bars, qfq_close, near=10, **kw)
        filters[name] = {k: r[k] for k in ("n", "win", "ret", "excess", "trades", "skip_in")}
    combo = {
        "rule": "近支撑线(0~near%)+金叉MA5×MA12收盘入场；近压制线(-near~0%)+死叉MA5×MA12收盘离场。"
                "交叉当日确认无前视，成本单边0.1%(每回合扣一次)。穿越/距离用不复权(与端点线同空间)，"
                "收益用腾讯前复权对齐(含分红)。🚨结构性矛盾：近支撑=下跌末端，M72几乎必然向下，"
                "'M72向上'入场过滤会全部砍掉；放量/缠论端点/九法强顺向是独立信号源，与本策略叠加即归零。",
        "variants": cmb, "filters": filters,
    }

    data = {
        "meta": {
            "id": "SYNTH-001", "generated": "2026-12-03", "source": meta["source"],
            "symbol": meta["symbol"], "start": START,
            "rule": "金叉=前低开后高收(红)/死叉=前高开后低收(绿); 后点放宽到交叉后最近同类型端点(用户确认); "
                    "high=max(open,close), low=min; MA5×MA72日K收盘简单均线交叉当日确认无前视; SELF-DEFINED",
            "boundary": "合成K线非真实交易K线, 区间可跨多个交叉(最长64根), 不用于收益计算; "
                        "高点线/低点线为机械连点, 非缠论笔/线段, 不判背驰(R1/R5/R6)",
            "n_crosses": len(crosses), "n_candles": len(candles),
        },
        "candles": candles, "lines": lines, "chan_abc": abc, "extended": ext, "combo": combo,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    html = HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"已生成 {OUT_DATA}（交叉{len(crosses)} → 合成K线{len(candles)}）")
    print(f"已生成 {OUT_HTML}（{len(html)} 字符）")
    for c in candles:
        print(f"  {c['idx']:2d} {c['cross_date']} {c['cross_type']} "
              f"O{c['open']:.2f} H{c['high']:.2f} L{c['low']:.2f} C{c['close']:.2f} "
              f"({c['start_date']}~{c['end_date']}, {c['span_bars']}根)")


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>600309 M5×M72 合成K线（高点连高点 / 低点连低点）</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>
<style>
:root{--bg:#f7f9fc;--card:#fff;--ink:#1f2733;--muted:#6b7688;--line:#e5e9f0;--blue:#2b5cff;--green:#2fa96b;--red:#d64545}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;font-size:14px;line-height:1.5}
.wrap{max-width:1500px;margin:0 auto;padding:24px 28px 60px}h1{font-size:24px;margin:0 0 6px}
.sub{color:var(--muted);font-size:13px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin-bottom:18px;box-shadow:0 2px 10px rgba(30,50,90,.04)}
.boundary{background:#fff8ec;border:1px solid #f3dfb8;border-radius:8px;padding:10px 14px;font-size:13px;color:#7a5a20}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:14px 0}
.kpi{background:#f9fbff;border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi .v{font-size:22px;font-weight:700;color:var(--blue)}.kpi .l{font-size:12px;color:var(--muted);margin-top:3px}
.chart{height:520px;margin-top:8px}
.tblwrap{overflow:auto;max-height:560px;border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%;font-size:13px}
th{position:sticky;top:0;background:#eef3fb;z-index:1;padding:8px 10px;text-align:left;white-space:nowrap;border-bottom:1px solid var(--line)}
td{padding:7px 10px;border-bottom:1px solid #eef1f6;white-space:nowrap}
tbody tr:nth-child(even){background:#fafbfd}
.hl{background:#fff6e8 !important;font-weight:600}
.badge{display:inline-block;padding:2px 7px;border-radius:5px;font-size:11px;font-weight:600}
.up{background:#fdecec;color:var(--red)}.dn{background:#e8f6ee;color:var(--green)}
.note{font-size:12px;color:var(--muted);margin-top:8px}
.disc{font-size:12px;color:var(--muted);border-top:1px solid var(--line);padding-top:14px;margin-top:24px}
label{font-size:12px;color:var(--muted);margin-right:14px}
</style></head>
<body>
<div class="wrap">
<h1>600309 M5×M72 交叉前后端点 → 合成K线</h1>
<div class="sub" id="sub"></div>
<div class="boundary"><b>规则</b>：金叉＝前最近低点(开) + 后最近高点(收)；死叉＝前最近高点(开) + 后最近低点(收)。<b>后点放宽到交叉后最近同类型端点</b>（你选的口径，保证16根全闭合；最长跨64根、会跨越其他交叉，个别合成K线实体方向与交叉类型不一致，如实保留）。<b>实体颜色按实际 O/C 涨跌</b>（红涨绿跌，中国习惯）。合成 high=max(O,C)、low=min(O,C)。<b>高点线</b>＝各合成K线的 high 按序号1~16连；<b>低点线</b>＝各合成K线的 low 按序连。注意合成K线区间彼此重叠、非严格时间序列，连点非缠论笔、不判背驰；合成K线非真实交易K线，不用于收益计算。非买卖建议。</div>
<div class="kpis" id="kpis"></div>
<div class="card">
<label><input type="checkbox" id="showHL"> 高点连高点 / 低点连低点（机械连点）</label>
<label><input type="checkbox" id="showABC" checked> 缠论 ABC 连线（A顶-C顶 / A底-C底）</label>
<label><input type="checkbox" id="showTrue"> 对照：区间真实最高/最低</label>
<div class="chart" id="chart"></div>
<div class="note">横轴=合成K线序号（1~16，悬停看交叉日与前后端点日期）；红=实体上涨、绿=实体下跌（按 O/C 实际，中国习惯），与金叉/死叉标签可能不同（放宽口径所致）。</div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">合成K线明细（high=高点线取点、low=低点线取点）</h2>
<div class="tblwrap"><table><thead><tr>
<th>#</th><th>交叉日</th><th>类型</th><th>前点(开)</th><th>后点(收)</th><th>high</th><th>low</th><th>跨根数</th><th>前gap</th><th>后gap</th><th>区间真实高/低</th>
</tr></thead><tbody id="tb"></tbody></table></div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">缠论 ABC 连线（合成K线二次缠论）</h2>
<div class="boundary" id="abc_note"></div>
<div class="tblwrap" style="margin-top:10px"><table><thead><tr>
<th class="l">线</th><th class="l">A</th><th class="l">B</th><th class="l">C</th><th class="l">连线方向</th><th>A价格</th><th>C价格</th><th>Δ</th>
</tr></thead><tbody id="abc_lines"></tbody></table></div>
<div class="note" id="abc_ep"></div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">min_gap 敏感性（合成K线太短）</h2>
<div class="tblwrap"><table><thead><tr><th class="l">min_gap</th><th>笔数</th><th>端点数</th><th>ABC组数</th><th class="l">说明</th></tr></thead><tbody id="abc_sens"></tbody></table></div>
<div class="note">合成K线 16 根、包含处理后仅 10 根，严格老笔 min_gap=4/3 一笔都成不了，主口径放宽到 min_gap=2 才有 3 笔 4 端点 2 组 ABC。<b>这不是标准缠论笔，只是把同一套分型/老笔算法作用在合成K线上</b>。</div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">延长线突破信号（压制线空翻多 / 支撑线多翻空）</h2>
<div class="boundary" id="ext_rule"></div>
<div class="kpis" id="ext_kpis"></div>
<div id="ext_chart" style="height:480px;margin:10px 0 6px"></div>
<div class="note">横轴=交易日；<b style="color:#b23a8e">压制线</b>(A顶-C顶,紫)按斜率下移、<b style="color:#00838f">支撑线</b>(A底-C底,青)按斜率上移，向两边延长；收价穿越+放量触发信号。当前价距两线见上方状态卡。</div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">构造端点日穿越（假信号，已排除）</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr>
<th class="l">端点日</th><th>当日收盘</th><th>压制线价</th><th>支撑线价</th><th>量比</th><th class="l">说明</th>
</tr></thead><tbody id="ext_ep"></tbody></table></div>
<div class="note">这 4 天是连线的端点，收盘价恰好等于对应线价——线是"事后穿过这些点"画出来的，当天的"穿越"是构造产物，不是可交易信号，必须从信号中剔除。</div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">放量突破信号清单（主档 量比≥1.5）</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr>
<th class="l">信号</th><th class="l">日期</th><th>收价</th><th>线价</th><th>量比</th><th>后20日</th><th>后60日</th>
</tr></thead><tbody id="ext_sig"></tbody></table></div>
<div class="note" id="ext_sig_note"></div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">参数敏感性（量比 × 穿透幅度）</h2>
<div class="tblwrap"><table><thead><tr>
<th class="l">量比阈值</th><th class="l">穿透幅度</th><th>空翻多(上穿压制)</th><th>多翻空(下穿支撑)</th><th class="l">信号明细</th>
</tr></thead><tbody id="ext_sens"></tbody></table></div>
<div class="note">量比放到 1.0 才出现的上穿信号，后续 20/60 日前复权收益全为负——说明这些是假突破；主档 1.5 无信号是过滤生效而非规则失效。</div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">三角内组合策略（缠论线 + M5×M12 择时）</h2>
<div class="boundary" id="cmb_rule"></div>
<div class="kpis" id="cmb_kpis"></div>
<div class="tblwrap" style="margin-top:10px"><table><thead><tr>
<th class="l">接近阈值 near</th><th>回合</th><th>胜率</th><th>收益</th><th>超额</th><th class="l">逐笔</th>
</tr></thead><tbody id="cmb_var"></tbody></table></div>
<div class="note" id="cmb_note"></div>
</div>
<div class="card">
<h2 style="font-size:16px;margin:0 0 12px">主口径逐笔（near=10）与过滤叠加</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr>
<th class="l">变体</th><th>回合</th><th>胜率</th><th>收益</th><th>超额</th><th class="l">逐笔明细</th>
</tr></thead><tbody id="cmb_filter"></tbody></table></div>
<div class="note" id="cmb_filter_note"></div>
</div>
<div class="disc">穿越判断用新浪日K不复权（与端点线同空间）；前瞻20/60日收益与组合策略收益用腾讯前复权（含分红）。放量=当日量/前5日均量≥1.5（九法口径）。本页为结构化分析工具，不构成投资建议；市场有风险，投资需谨慎。</div>
</div>
<script>
const D=__DATA__;
document.getElementById('sub').textContent=D.meta.symbol+' · '+D.meta.start+'起 · '+D.meta.n_crosses+'次MA5×MA72交叉 → '+D.meta.n_candles+'根合成K线';
const ups=D.candles.filter(c=>c.cross_type==='金叉').length, dns=D.candles.length-ups;
document.getElementById('kpis').innerHTML=[
 ['合成K线',D.candles.length+' 根','每交叉1根，前后端点定OHLC'],
 ['金叉 / 死叉',ups+' / '+dns,'前低后高 / 前高后低'],
 ['平均跨度',Math.round(D.candles.reduce((s,c)=>s+c.span_bars,0)/D.candles.length)+' 根','最长'+Math.max(...D.candles.map(c=>c.span_bars))+'根'],
 ['最高 / 最低',Math.max(...D.candles.map(c=>c.high)).toFixed(2)+' / '+Math.min(...D.candles.map(c=>c.low)).toFixed(2),'合成K线区间']
].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');
const ch=echarts.init(document.getElementById('chart'));
function draw(){
 const showHL=document.getElementById('showHL').checked, showTrue=document.getElementById('showTrue').checked;
 const showABC=document.getElementById('showABC').checked;
 const ks=D.candles.map(c=>'#'+c.idx+'\n'+c.cross_date);
 // ECharts candlestick: [open, close, low, high]
 const ohlc=D.candles.map(c=>[c.open,c.close,c.low,c.high]);
 const series=[{type:'candlestick',name:'合成K线',data:ohlc,
  itemStyle:{color:'#d64545',color0:'#2fa96b',borderColor:'#d64545',borderColor0:'#2fa96b'}}];
 if(showHL){
  series.push({type:'line',name:'高点连高点',data:D.candles.map(c=>c.high),symbol:'circle',symbolSize:7,
   lineStyle:{color:'#e8901a',width:2},itemStyle:{color:'#e8901a'}});
  series.push({type:'line',name:'低点连低点',data:D.candles.map(c=>c.low),symbol:'circle',symbolSize:7,
   lineStyle:{color:'#2b5cff',width:2},itemStyle:{color:'#2b5cff'}});
 }
 if(showTrue){
  series.push({type:'line',name:'区间真实高',data:D.candles.map(c=>c.seg_true_high),symbol:'none',
   lineStyle:{color:'#e8901a',type:'dashed',width:1,opacity:.5}});
  series.push({type:'line',name:'区间真实低',data:D.candles.map(c=>c.seg_true_low),symbol:'none',
   lineStyle:{color:'#2b5cff',type:'dashed',width:1,opacity:.5}});
 }
 if(showABC){
  // 只在 A、C 端点下标放值，其余 null → 只画 A-C 两点之间的线段
  const n=D.candles.length;
  D.chan_abc.abcs.forEach(abc=>{
   const arr=Array(n).fill(null);
   arr[abc.A.syn_idx-1]=abc.A.price; arr[abc.C.syn_idx-1]=abc.C.price;
   series.push({type:'line',name:(abc.kind==='top'?'A顶-C顶':'A底-C底')+'('+abc.line+')',
    data:arr,symbol:'diamond',symbolSize:11,connectNulls:true,
    lineStyle:{color:abc.kind==='top'?'#b23a8e':'#00838f',width:2.6,type:'solid'},
    itemStyle:{color:abc.kind==='top'?'#b23a8e':'#00838f'},z:5});
  });
 }
 ch.setOption({animation:false,
  tooltip:{trigger:'axis',axisPointer:{type:'cross'},formatter:ps=>{
   const i=ps[0].dataIndex,c=D.candles[i];
   return '#'+c.idx+' '+c.cross_date+' '+c.cross_type+'<br>'+
    '前'+c.start_date+'@'+c.start_price.toFixed(2)+'(低/高)<br>'+
    '后'+c.end_date+'@'+c.end_price.toFixed(2)+'(高/低)<br>'+
    'O'+c.open.toFixed(2)+' H'+c.high.toFixed(2)+' L'+c.low.toFixed(2)+' C'+c.close.toFixed(2)+'<br>'+
    '跨'+c.span_bars+'根 · 真实高低'+c.seg_true_high.toFixed(2)+'/'+c.seg_true_low.toFixed(2);}},
  legend:{data:series.map(s=>s.name),top:4,textStyle:{fontSize:11}},
  grid:{left:52,right:24,top:44,bottom:70},
  xAxis:{type:'category',data:ks,axisLabel:{fontSize:10,interval:0,rotate:38,lineHeight:13}},
  yAxis:{scale:true,splitLine:{lineStyle:{type:'dashed'}}},
  series},true);
}
document.getElementById('showHL').onchange=draw;
document.getElementById('showABC').onchange=draw;
document.getElementById('showTrue').onchange=draw;
draw();
// ===== 延长线突破信号 =====
const EX=D.extended;
document.getElementById('ext_rule').innerHTML='<b>规则</b>：'+EX.rule;
const CU=EX.current;
document.getElementById('ext_kpis').innerHTML=[
 ['当前收盘',CU.close.toFixed(2),CU.date],
 ['压制线(空翻多)',CU.res.toFixed(2),'需涨 +'+CU.to_res.toFixed(1)+'% 才突破'],
 ['支撑线(多翻空)',CU.sup.toFixed(2),'跌破需 −'+CU.to_sup.toFixed(1)+'%'],
 ['两线间距',(CU.res-CU.sup).toFixed(2)+' 元','自 '+EX.gap_track[0].gap.toFixed(2)+' 收敛']
].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');
// 延长线图
const exs=EX.series;
const sigPts=EX.main_up.map(x=>({name:'空翻多',value:[x.date,x.close],itemStyle:{color:'#d64545'}}))
 .concat(EX.main_dn.map(x=>({name:'多翻空',value:[x.date,x.close],itemStyle:{color:'#2fa96b'}})));
const epPts=EX.ep_rows.map(x=>({name:'构造端点',value:[x.date,x.close],itemStyle:{color:'#999'}}));
echarts.init(document.getElementById('ext_chart')).setOption({animation:false,
 tooltip:{trigger:'axis',axisPointer:{type:'cross'},formatter:ps=>{
  const i=ps[0].dataIndex,s=exs[i];
  return s.date+'<br>收 '+s.close.toFixed(2)+'<br>压制线 '+s.res.toFixed(2)+'<br>支撑线 '+s.sup.toFixed(2)+'<br>量比 '+(s.vr||'-');}},
 legend:{data:['收盘价','压制线A顶-C顶','支撑线A底-C底','空翻多/多翻空信号','构造端点'],top:4,textStyle:{fontSize:11}},
 grid:{left:52,right:24,top:44,bottom:56},
 xAxis:{type:'category',data:exs.map(s=>s.date),axisLabel:{interval:70,fontSize:10}},
 yAxis:{scale:true,splitLine:{lineStyle:{type:'dashed'}}},
 series:[
  {name:'收盘价',type:'line',data:exs.map(s=>s.close),showSymbol:false,lineStyle:{width:1.6,color:'#1f2733'},itemStyle:{color:'#1f2733'},z:2},
  {name:'压制线A顶-C顶',type:'line',data:exs.map(s=>s.res),showSymbol:false,lineStyle:{width:2.6,color:'#b23a8e'},itemStyle:{color:'#b23a8e'},z:4},
  {name:'支撑线A底-C底',type:'line',data:exs.map(s=>s.sup),showSymbol:false,lineStyle:{width:2.6,color:'#00838f'},itemStyle:{color:'#00838f'},z:4},
  {name:'空翻多/多翻空信号',type:'scatter',data:sigPts,symbolSize:14,z:6},
  {name:'构造端点',type:'scatter',data:epPts,symbolSize:9,symbol:'diamond',z:6}
 ]});
document.getElementById('ext_ep').innerHTML=EX.ep_rows.map(x=>{
 const which=x.date===EX.res.A.date||x.date===EX.res.C.date?'压制线端点':'支撑线端点';
 return '<tr><td class="l">'+x.date+'</td><td>'+x.close.toFixed(2)+'</td><td>'+x.res.toFixed(2)+'</td><td>'+x.sup.toFixed(2)+'</td><td>'+(x.vr||'-')+'</td><td class="l">'+which+'：收价=线价，构造假象</td></tr>';}).join('');
const allSig=EX.main_up.map(x=>({t:'空翻多',...x})).concat(EX.main_dn.map(x=>({t:'多翻空',...x})));
document.getElementById('ext_sig').innerHTML=allSig.length?allSig.map(x=>
 '<tr><td class="l"><span class="badge '+(x.t==='空翻多'?'up':'dn')+'">'+x.t+'</span></td><td class="l">'+x.date+'</td><td>'+x.close.toFixed(2)+'</td><td>'+x.line.toFixed(2)+'</td><td>'+x.vr.toFixed(2)+'</td><td>'+(x.r20===null?'-':x.r20+'%')+'</td><td>'+(x.r60===null?'-':x.r60+'%')+'</td></tr>').join('')
 :'<tr><td colspan="7" class="l" style="color:#b23a8e;font-weight:600">主档量比≥1.5：2024 起无一次有效突破/跌破信号（构造端点已排除）</td></tr>';
document.getElementById('ext_sig_note').innerHTML='当前 '+CU.date+' 收 '+CU.close.toFixed(2)+'：距压制线 '+CU.res.toFixed(2)+' 尚需涨 +'+CU.to_res.toFixed(1)+'%，距支撑线 '+CU.sup.toFixed(2)+' 仅 '+(CU.to_sup>=0?'+':'')+CU.to_sup.toFixed(1)+'%（'+'跌破即触发多翻空）。两线间距从 '+EX.gap_track[0].gap.toFixed(2)+' 元收敛至 '+(CU.res-CU.sup).toFixed(2)+' 元，形成收敛三角，方向由先突破的一边决定。';
document.getElementById('ext_sens').innerHTML=Object.keys(EX.sens).flatMap(th=>Object.keys(EX.sens[th]).map(pen=>{
 const v=EX.sens[th][pen],main=(th==='1.5'&&pen==='0');
 const det=(v.up_rows.concat(v.down_rows)).map(x=>x.date+(x.r20!==null?'('+x.r20+'%)':'')).join(', ')||'无';
 return '<tr'+(main?' class="hl"':'')+'><td class="l">'+th+(main?'（主档）':'')+'</td><td class="l">'+pen+'%</td><td>'+v.up+'</td><td>'+v.down+'</td><td class="l">'+det+'</td></tr>';})).join('');
// ===== 三角内组合策略 =====
const CB=D.combo;
document.getElementById('cmb_rule').innerHTML='<b>规则</b>：'+CB.rule;
const BASE10=CB.variants.n10;
document.getElementById('cmb_kpis').innerHTML=[
 ['主口径回合',BASE10.n+' 笔','近支撑金叉入/近压制死叉出'],
 ['胜率',BASE10.win+'%',BASE10.wins+'胜'+(BASE10.n-BASE10.wins)+'负'],
 ['收益 / 超额',BASE10.ret.toFixed(2)+'%',BASE10.excess.toFixed(2)+'pp'],
 ['最大单笔',(BASE10.trades.length?Math.max(...BASE10.trades.map(t=>t.r)).toFixed(2):'0')+'%','持有'+Math.max(...BASE10.trades.map(t=>t.d))+'日']
].map(x=>'<div class="kpi"><div class="v">'+x[1]+'</div><div class="l">'+x[0]+'<br>'+x[2]+'</div></div>').join('');
document.getElementById('cmb_var').innerHTML=Object.keys(CB.variants).map(k=>{
 const v=CB.variants[k],main=(k==='n10');
 const det=v.trades.map(t=>t.e+'→'+t.x+' '+t.r+'%').join(', ')||'无';
 return '<tr'+(main?' class="hl"':'')+'><td class="l">'+k.slice(1)+'%'+(main?'（主口径）':'')+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td>'+v.ret.toFixed(2)+'%</td><td>'+v.excess.toFixed(2)+'</td><td class="l">'+det.slice(0,140)+'</td></tr>';}).join('');
const t0=BASE10.trades[0], t1=BASE10.trades[1];
const n5=CB.variants.n5, n20=CB.variants.n20, n30=CB.variants.n30;
document.getElementById('cmb_note').innerHTML='<b>收益全靠一笔</b>：主口径 near=10 仅 '+BASE10.n+' 笔，'
 +t0.e+'@'+t0.ep.toFixed(2)+'（距支撑线+'+t0.entry_ds.toFixed(1)+'%）金叉入场 → '
 +t0.x+'@'+t0.xp.toFixed(2)+'（距压制线）死叉离场，持'+t0.d+'日 '+t0.r.toFixed(2)+'%；'
 +'第二笔 '+t1.e+' 入场后期末强平 '+t1.r.toFixed(2)+'%（收益按前复权含分红）。'
 +'near=5 时最大单笔 '+(n5.trades.length?Math.max(...n5.trades.map(t=>t.r)).toFixed(2):'0')+'% 更漂亮但仍是单笔。'
 +'near 放宽到 20/30% 笔数增至 '+n20.n+'/'+n30.n+' 但胜率降到 '+n20.win+'%/'+n30.win+'%——入场点越远离支撑线，越失去"低位买"意义。';
document.getElementById('cmb_filter').innerHTML=Object.keys(CB.filters).map(k=>{
 const v=CB.filters[k],main=(k==='基准near10');
 const det=v.trades.map(t=>t.e+'→'+t.x+' '+t.r+'%('+t.reason+')').join(', ')||'无信号';
 return '<tr'+(main?' class="hl"':'')+'><td class="l">'+k+(main?'（主口径）':'')+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td>'+v.ret.toFixed(2)+'%</td><td>'+v.excess.toFixed(2)+'</td><td class="l">'+det.slice(0,180)+'</td></tr>';}).join('');
const vol1=CB.filters['放量1.5'], hold120=CB.filters['持有120日'], m72f=CB.filters['M72向上'];
document.getElementById('cmb_filter_note').innerHTML='<b>关键矛盾</b>：近支撑入场=下跌末端，M72 几乎必然向下——'
 +'叠加"M72向上"过滤后 '+m72f.n+' 笔（全砍掉），说明这套近支撑抄底策略与原规则的 M72 入场过滤天然互斥，不能套用。'
 +'放量1.5过滤砍掉那笔主升（金叉日量比仅1.02），只剩 '+(vol1.trades.length?vol1.trades.map(t=>t.r.toFixed(2)+'%').join('/'):'0')+' 的强平笔。'
 +'缠论端点突破/九法强顺向是独立信号源，与本策略叠加即归零。止损10%未触发（浮亏最大未达）、持有120日收益降到 '+hold120.ret.toFixed(2)+'%。';
// 缠论 ABC 章节
const AB=D.chan_abc;
document.getElementById('abc_note').innerHTML='<b>规则</b>：在 '+D.candles.length+' 根合成K线上再跑缠论（包含处理→三根分型→严格老笔→端点）。'
 +'合成K线 high=高点线取点(顶端点价)、low=低点线取点(底端点价)，分型用 high/low 识别、端点价取 high/low。'
 +'<b>ABC</b>=连续三笔 A→B→C，A/C 同为顶或同为底；<b>连线</b>=A顶 high 连 C顶 high、A底 low 连 C底 low。'
 +'分型 '+AB.n_fractals+' 个（包含处理后 '+AB.merged_n+' 根），主口径 min_gap='+AB.main_gap+'（放宽，非标准笔）。';
document.getElementById('abc_lines').innerHTML=AB.abcs.map(x=>{
 const delta=(x.C.price-x.A.price), pct=(delta/x.A.price*100);
 return '<tr><td class="l"><span class="badge '+(x.kind==='top'?'up':'dn')+'">'+(x.kind==='top'?'A顶-C顶':'A底-C底')+'</span></td>'
  +'<td class="l">#'+x.A.syn_idx+' '+x.A.date+' @'+x.A.price.toFixed(2)+'</td>'
  +'<td class="l">#'+x.B.syn_idx+' '+x.B.date+' @'+x.B.price.toFixed(2)+'</td>'
  +'<td class="l">#'+x.C.syn_idx+' '+x.C.date+' @'+x.C.price.toFixed(2)+'</td>'
  +'<td class="l">'+x.line+'</td><td>'+x.A.price.toFixed(2)+'</td><td>'+x.C.price.toFixed(2)+'</td>'
  +'<td>'+(delta>0?'+':'')+delta.toFixed(2)+' ('+(pct>0?'+':'')+pct.toFixed(1)+'%)</td></tr>';}).join('');
document.getElementById('abc_ep').innerHTML='端点序列：'+AB.endpoints.map((e,i)=>'<b>'+String.fromCharCode(65+i)+'</b> '+e.kind+' '+e.date+' @'+e.price.toFixed(2)+'(合成#'+e.syn_idx+', '+e.field+')').join(' → ');
document.getElementById('abc_sens').innerHTML=Object.keys(AB.sens).map(g=>{
 const v=AB.sens[g], main=(g===String(AB.main_gap));
 return '<tr'+(main?' class="hl"':'')+'><td class="l">'+g+(main?'（主档）':'')+'</td><td>'+v.strokes+'</td><td>'+v.endpoints+'</td><td>'+v.abcs.length+'</td>'
  +'<td class="l">'+(v.abcs.length?'可画 ' +v.abcs.length+' 组 A-C 连线':'端点不足，无 ABC')+'</td></tr>';}).join('');
document.getElementById('tb').innerHTML=D.candles.map(c=>
 '<tr><td>'+c.idx+'</td><td>'+c.cross_date+'</td><td><span class="badge '+(c.cross_type==='金叉'?'up':'dn')+'">'+c.cross_type+'</span></td>'+
 '<td>'+c.start_date+' @'+c.start_price.toFixed(2)+'</td><td>'+c.end_date+' @'+c.end_price.toFixed(2)+'</td>'+
 '<td>'+c.high.toFixed(2)+'</td><td>'+c.low.toFixed(2)+'</td><td>'+c.span_bars+'</td>'+
 '<td>'+c.pre_gap+'</td><td>'+c.post_gap+'</td><td>'+c.seg_true_high.toFixed(2)+' / '+c.seg_true_low.toFixed(2)+'</td></tr>').join('');
</script>
</body></html>
"""

if __name__ == "__main__":
    main()
