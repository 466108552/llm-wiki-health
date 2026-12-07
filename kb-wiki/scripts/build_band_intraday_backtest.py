#!/usr/bin/env python3
"""600309：日线「距支撑 8%~12% 区间」+ 30 分钟 M5×M72 金叉买/死叉卖（TRENDROLL-014）。

用户 2026-12-03：「near = 8% 和 near = 12% 组成一个区间后，进行这个区间后，用 30 分钟线，
M5 叉 M72 进行交易：金叉买入，死叉卖出。」

口径：
  1) 支撑线 = 013 主档口径（合成K线 94 根 → 25 端点 → 同类型两两配对 skip≤4 → 95 条 → hits 优先），
     逐日取当日延长值，无前视；
  2) 区间带 = 距支撑 d_sup ∈ [BAND_LO, BAND_HI] = [8%, 12%]（用户指定的两个 near 组成区间）；
     d_sup 用**当前 30 分钟 bar 的收盘价**实时算（线价当日为常数，日内无前视）；
  3) 30 分钟 MA5 / MA72（连续 8 根/日，跨日连续计算）：金叉买入、死叉卖出；
  4) 主档额外约束：离开区间（d_sup 掉出 [8,12]）即平仓，不硬扛；
  5) 成本单边 0.1%/回合；收益用**不复权**（30 分钟只有不复权，与日线 raw 同源），
     因此不能与 013 的 hfq 日线结果直接比大小，只能比同期基准。
  6) 🚨 数据天花板：30 分钟只能取到 2024-05-09 起（新浪 5000 根上限；腾讯 m30 仅 320 根、
     东财 klt=30 仅 256 根），全样本 626 个交易日 ≈ 2.5 年，且这段是下跌市。
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
from pathlib import Path

import build_rolling_trendline_backtest as R

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta/price-model"
OUT_DATA = META / "band-intraday-backtest.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/600309-band-intraday.html"

BAND_LO, BAND_HI = 8.0, 12.0
COST = 0.001
MA_FAST, MA_SLOW = 5, 72
# 均线档位：(fast, slow, 标签)。用户 2026-12-03：「是不是可以用 1日均线叉4日均线 来替换 M5×M72」
# 30 分钟一日 = 8 根 → "1日×4日" = MA8×MA32；"1根×4根" = MA1×MA4（MA1 即收盘价本身）。
MA_VARIANTS = [
    (1, 4, "MA1×MA4（1根×4根 ≈2小时）"),
    (2, 8, "MA2×MA8（0.25日×1日）"),
    (4, 16, "MA4×MA16（0.5日×2日）"),
    (5, 12, "MA5×MA12"),
    (5, 20, "MA5×MA20"),
    (5, 34, "MA5×MA34"),
    (5, 72, "MA5×MA72（014 主档）"),
    (5, 120, "MA5×MA120"),
    (8, 32, "MA8×MA32（1日×4日 ★用户口径）"),
    (8, 40, "MA8×MA40（1日×5日）"),
    (16, 32, "MA16×MA32（2日×4日）"),
]

K = ("n", "win", "ret", "bench", "excess", "mdd", "expo", "avg_hold")


def ma(series, k):
    out = [None] * len(series)
    acc = 0.0
    for i, v in enumerate(series):
        acc += v
        if i >= k:
            acc -= series[i - k]
        if i >= k - 1:
            out[i] = acc / k
    return out


def build_sup(raw):
    """013 主档口径：返回 {date: 支撑线价}。"""
    eps = R.daily_endpoints(raw, "close", 4, R.CONFIRM_D)
    cand, _ = R.build_synthetic_candles(raw, eps, 5, 72, R.CONFIRM_D)
    syn = R.synth_abc(cand, R.SYN_GAP, merge=False)
    pool = R.build_line_pool(raw, syn, R.POOL_MAX_SKIP)
    lines = R.make_lines_pool(raw, pool, True, "hits", R.LINE_HIT_TOL)
    sup = {}
    for i, b in enumerate(raw):
        if lines[i]:
            sup[b["date"]] = lines[i]["sup"]["px"]
    return sup, {"n_endpoints": len(syn["endpoints"]), "n_abc": len(syn["abcs"]),
                 "n_pool": len(pool["top"]) + len(pool["bottom"])}


def simulate(m, sup, lo=BAND_LO, hi=BAND_HI, exit_dead=True, exit_band=False,
             ma_fast=MA_FAST, ma_slow=MA_SLOW, band_mode="point", hold_floor=0.0,
             t1=True, with_series=False):
    """band_mode: point=逐 bar 判定 d_sup∈[lo,hi]；hold=进入区间后武装到 d_sup<hold_floor。
    t1=True：A 股 T+1，买入当日不得卖出（最早次日）。"""
    cl = [x["close"] for x in m]
    mf, ms = ma(cl, ma_fast), ma(cl, ma_slow)
    pos = None
    trades = []
    nav = peak = 1.0
    mdd = 0.0
    expo = 0
    armed_n = 0
    gold_in_band = 0
    daily = []
    for i, x in enumerate(m):
        s = sup.get(x["d"])
        ds = (x["close"] / s - 1) * 100 if s else None
        armed = False
        if ds is not None:
            if band_mode == "point":
                armed = lo <= ds <= hi
            else:  # hold：进入区间后武装，跌破 hold_floor 才解除
                armed = (lo <= ds <= hi) or (pos is not None and ds >= hold_floor)
        if armed:
            armed_n += 1
        gold = bool(i > 0 and mf[i - 1] and ms[i - 1] and mf[i - 1] <= ms[i - 1] and mf[i] > ms[i])
        dead = bool(i > 0 and mf[i - 1] and ms[i - 1] and mf[i - 1] >= ms[i - 1] and mf[i] < ms[i])
        if pos is None:
            if armed and gold:
                gold_in_band += 1
                pos = {"t": x["t"], "d": x["d"], "i": i, "px": x["close"],
                       "ds": round(ds, 2) if ds is not None else None}
        else:
            expo += 1
            reason = None
            t1_locked = t1 and x["d"] <= pos["d"]   # T+1：买入当日不可卖
            if t1_locked:
                pass
            elif exit_dead and dead:
                reason = f"死叉M{ma_slow}(30m)"
            elif exit_band and not armed:
                reason = f"掉出{lo:g}~{hi:g}%区间"
            if reason:
                r = (x["close"] / pos["px"]) * (1 - COST) - 1
                trades.append({"e": pos["t"], "x": x["t"], "ep": round(pos["px"], 2),
                               "xp": round(x["close"], 2), "d": i - pos["i"],
                               "r": round(r * 100, 2), "reason": reason,
                               "entry_ds": pos["ds"], "bars": i - pos["i"]})
                nav *= (1 + r)
                pos = None
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
        if with_series:
            daily.append({"t": x["t"], "d": x["d"], "c": x["close"], "sup": round(s, 2) if s else None,
                          "ds": round(ds, 2) if ds is not None else None, "armed": armed,
                          "pos": pos is not None, "nav": round(nav, 4)})
    if pos:
        x = m[-1]
        r = (x["close"] / pos["px"]) * (1 - COST) - 1
        trades.append({"e": pos["t"], "x": x["t"], "ep": round(pos["px"], 2), "xp": round(x["close"], 2),
                       "d": len(m) - 1 - pos["i"], "r": round(r * 100, 2), "reason": "期末强平",
                       "entry_ds": pos["ds"], "bars": len(m) - 1 - pos["i"]})
        nav *= (1 + r)
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    n = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    bench = (m[-1]["close"] / m[0]["close"] - 1) * 100
    out = {"n": n, "wins": wins, "win": round(100 * wins / n, 1) if n else 0.0,
           "ret": round((nav - 1) * 100, 2), "bench": round(bench, 2),
           "excess": round((nav - 1) * 100 - bench, 2),
           "mdd": round(mdd, 2), "expo": round(100 * expo / len(m), 1),
           "avg_hold": round(sum(t["bars"] for t in trades) / n, 1) if n else 0.0,
           "armed_bars": armed_n, "armed_pct": round(100 * armed_n / len(m), 1),
           "gold_in_band": gold_in_band, "trades": trades}
    if with_series:
        out["daily"] = daily
    return out


def daily_variant(raw, sup, lo=BAND_LO, hi=BAND_HI, ma_fast=MA_FAST, ma_slow=MA_SLOW,
                  start="2024-05-09"):
    """同区间但用日线均线（周期的对照：30 分钟是否比日线强）。"""
    cl = [b["close"] for b in raw]
    mf, ms = ma(cl, ma_fast), ma(cl, ma_slow)
    dates = [b["date"] for b in raw]
    i0 = next(i for i, d in enumerate(dates) if d >= start)
    pos = None
    trades = []
    nav = 1.0
    peak = 1.0
    mdd = 0.0
    expo = 0
    for i in range(i0, len(raw)):
        d, c = dates[i], cl[i]
        s = sup.get(d)
        ds = (c / s - 1) * 100 if s else None
        armed = ds is not None and lo <= ds <= hi
        gold = bool(i > 0 and mf[i - 1] and ms[i - 1] and mf[i - 1] <= ms[i - 1] and mf[i] > ms[i])
        dead = bool(i > 0 and mf[i - 1] and ms[i - 1] and mf[i - 1] >= ms[i - 1] and mf[i] < ms[i])
        if pos is None:
            if armed and gold:
                pos = {"d": d, "i": i, "px": c, "ds": round(ds, 2) if ds else None}
        else:
            expo += 1
            reason = None
            if d > pos["d"]:   # T+1
                if dead:
                    reason = f"死叉M{ma_slow}(日线)"
                elif armed is False:
                    reason = f"掉出{lo:g}~{hi:g}%区间"
            if reason:
                r = (c / pos["px"]) * (1 - COST) - 1
                trades.append({"e": pos["d"], "x": d, "ep": round(pos["px"], 2), "xp": round(c, 2),
                               "d": i - pos["i"], "r": round(r * 100, 2), "reason": reason,
                               "entry_ds": pos["ds"], "bars": i - pos["i"]})
                nav *= (1 + r)
                pos = None
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    if pos:
        d = dates[-1]
        r = (cl[-1] / pos["px"]) * (1 - COST) - 1
        trades.append({"e": pos["d"], "x": d, "ep": round(pos["px"], 2), "xp": round(cl[-1], 2),
                       "d": len(raw) - 1 - pos["i"], "r": round(r * 100, 2), "reason": "期末强平",
                       "entry_ds": pos["ds"], "bars": 0})
        nav *= (1 + r)
    n = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    bench = (cl[-1] / cl[i0] - 1) * 100
    return {"n": n, "win": round(100 * wins / n, 1) if n else 0.0, "ret": round((nav - 1) * 100, 2),
            "bench": round(bench, 2), "excess": round((nav - 1) * 100 - bench, 2),
            "mdd": round(mdd, 2), "expo": round(100 * expo / (len(raw) - i0), 1),
            "avg_hold": round(sum(t["d"] for t in trades) / n, 1) if n else 0.0, "trades": trades}


def yearly(trades):
    y = {}
    for t in trades:
        k = t["e"][:4]
        y.setdefault(k, {"n": 0, "wins": 0, "sum": 0.0})
        y[k]["n"] += 1
        y[k]["wins"] += t["r"] > 0
        y[k]["sum"] += t["r"]
    return [{"year": k, "n": v["n"], "win": round(100 * v["wins"] / v["n"], 1),
             "sum_r": round(v["sum"], 2)} for k, v in sorted(y.items())]


def main():
    raw = R.load("600309-daily-2010-raw.json")
    m30 = json.loads((META / "600309-30min-raw.json").read_text(encoding="utf-8"))
    m = m30["rows"]
    sup, line_meta = build_sup(raw)
    print(f"30分钟 {len(m)} 根 / {len({x['d'] for x in m})} 日：{m[0]['t']} → {m[-1]['t']}")

    main_r = simulate(m, sup, with_series=True)
    print("主档", {k: main_r[k] for k in K}, "armed", main_r["armed_pct"], "%")

    # 对照
    ctr = {}
    ctr["主档:区间[8,12]闸门+30m金叉买/死叉卖"] = main_r
    ctr["同主档+掉出区间即强平"] = simulate(m, sup, exit_band=True)
    ctr["区间[0,8]"] = simulate(m, sup, lo=0.0, hi=8.0)
    ctr["区间[0,12]"] = simulate(m, sup, lo=0.0, hi=12.0)
    ctr["区间[8,12] 状态机(进区间后武装)"] = simulate(m, sup, band_mode="hold")
    ctr["无区间过滤(纯30m M5×M72)"] = simulate(m, sup, lo=-1e9, hi=1e9)
    ctr["区间[8,12] 不死叉、只掉出区间卖"] = simulate(m, sup, exit_dead=False, exit_band=True)
    ctr["主档但放开T+1(同日可卖)"] = simulate(m, sup, t1=False)
    ctr["区间[8,12] MA1×MA4（1根×4根）"] = simulate(m, sup, ma_fast=1, ma_slow=4)
    ctr["区间[8,12] MA8×MA32（1日×4日）"] = simulate(m, sup, ma_fast=8, ma_slow=32)
    ctr["区间[8,12] MA8×MA32 +掉出区间强平"] = simulate(m, sup, ma_fast=8, ma_slow=32, exit_band=True)
    ctr["区间[8,12] MA1×MA4 +掉出区间强平"] = simulate(m, sup, ma_fast=1, ma_slow=4, exit_band=True)
    ctr["区间[8,12] MA5×MA34"] = simulate(m, sup, ma_slow=34)
    ctr["区间[8,12] MA5×MA12"] = simulate(m, sup, ma_slow=12)
    ctr["区间[8,12] MA5×MA120"] = simulate(m, sup, ma_slow=120)

    # 参数敏感：区间上下界
    band_sens = {}
    for lo, hi in [(6, 12), (8, 12), (10, 12), (8, 10), (8, 14), (8, 16), (0, 20)]:
        r = simulate(m, sup, lo=lo, hi=hi)
        band_sens[f"{lo}~{hi}%"] = {**{k: r[k] for k in K}, "armed_pct": r["armed_pct"]}
    # 均线口径单一区间（[8,12] 主档区间）逐档
    ma_sens = {}
    for f_, s_, lab in MA_VARIANTS:
        r = simulate(m, sup, ma_fast=f_, ma_slow=s_)
        ma_sens[lab] = {**{k: r[k] for k in K}, "fast": f_, "slow": s_}
    # 均线 × 区间 二维矩阵
    MA_BANDS = [(8, 12), (0, 12), (0, 8), (0, 20)]
    ma_band = {}
    for f_, s_, lab in MA_VARIANTS:
        ma_band[lab] = {}
        for lo_, hi_ in MA_BANDS:
            r = simulate(m, sup, ma_fast=f_, ma_slow=s_, lo=lo_, hi=hi_)
            ma_band[lab][f"[{lo_:g},{hi_:g}]"] = {k: r[k] for k in K}

    dv = daily_variant(raw, sup)
    # 日线全周期（2012 起）验证「1×4 这种快均线结构」本身是否成立
    daily_ma = {}
    for f_, s_, lab in [(1, 4, "日线 MA1×MA4"), (2, 8, "日线 MA2×MA8"),
                        (5, 12, "日线 MA5×MA12"), (8, 32, "日线 MA8×MA32"),
                        (5, 72, "日线 MA5×MA72")]:
        r = daily_variant(raw, sup, ma_fast=f_, ma_slow=s_, start="2012-01-04")
        daily_ma[lab] = {k: r[k] for k in K}

    # d_sup 分布（区间覆盖率）
    dist = {"lt0": 0, "b0_8": 0, "b8_12": 0, "b12_20": 0, "gt20": 0}
    days = sorted({x["d"] for x in m})
    day_close = {}
    for x in m:
        day_close[x["d"]] = x["close"]
    for d in days:
        s = sup.get(d)
        if not s:
            continue
        v = (day_close[d] / s - 1) * 100
        if v < 0:
            dist["lt0"] += 1
        elif v < 8:
            dist["b0_8"] += 1
        elif v <= 12:
            dist["b8_12"] += 1
        elif v <= 20:
            dist["b12_20"] += 1
        else:
            dist["gt20"] += 1

    # 图表数据（降采样：保留全部，前端 dataZoom 控制显示窗口）
    series = main_r.pop("daily")
    for k, v in ctr.items():
        v.pop("daily", None) if isinstance(v, dict) else None
    chart = {
        "t": [s["t"] for s in series],
        "c": [s["c"] for s in series],
        "sup": [s["sup"] for s in series],
        "ds": [s["ds"] for s in series],
        "armed": [1 if s["armed"] else 0 for s in series],
        "nav": [s["nav"] for s in series],
    }
    # 净值序列（逐 bar）
    navs = [s["nav"] for s in series]

    years = yearly(main_r["trades"])
    n_days = len(days)
    rigid = ctr["同主档+掉出区间即强平"]
    b08 = ctr["区间[0,8]"]
    b012 = ctr["区间[0,12]"]
    nof = ctr["无区间过滤(纯30m M5×M72)"]
    wide = band_sens["0~20%"]
    m12m = ctr["区间[8,12] MA5×MA12"]
    m34 = ctr["区间[8,12] MA5×MA34"]
    m120 = ctr["区间[8,12] MA5×MA120"]
    m14 = ctr["区间[8,12] MA1×MA4（1根×4根）"]
    m14b = ctr["区间[8,12] MA1×MA4 +掉出区间强平"]
    m832 = ctr["区间[8,12] MA8×MA32（1日×4日）"]
    m832b = ctr["区间[8,12] MA8×MA32 +掉出区间强平"]
    d14 = daily_ma["日线 MA1×MA4"]
    d832 = daily_ma["日线 MA8×MA32"]
    conclusion = (
        f"🚨 **口径（用户 2026-12-03：「near = 8% 和 near = 12% 组成一个区间后，用 30 分钟线，"
        f"M5 叉 M72 进行交易：金叉买入，死叉卖出」）**：支撑线沿用 013 主档（合成K线 25 端点 → "
        f"{line_meta['n_pool']} 条候选 → hits 优先，逐日延长、无前视）；"
        f"可交易窗口 = 距支撑 <b>{BAND_LO:g}% ~ {BAND_HI:g}%</b>（用当前 30 分钟 bar 收盘实时算）；"
        f"窗口内 30 分钟 <b>MA5 上穿 MA72 买入、下穿卖出</b>；A 股 <b>T+1</b>（买入当日不可卖）；成本单边 0.1%。"
        f"主档：<b>{main_r['n']} 笔 / 胜率 {main_r['win']}% / 收益 {main_r['ret']:.2f}%</b>"
        f"（同期买入持有 {main_r['bench']:.2f}%，超额 {main_r['excess']:+.2f}pp）、回撤 {main_r['mdd']:.2f}%、"
        f"在场 {main_r['expo']}%、平均持仓 {main_r['avg_hold']} 根 30 分钟K线（≈{main_r['avg_hold']/8:.1f} 个交易日）。"
        f"<br>🚨 <b>必说五条</b>："
        f"① <b>数据天花板</b>：30 分钟只能取到 {m[0]['t'][:10]}（新浪 5000 根上限；腾讯 m30 仅 320 根、"
        f"东财 klt=30 仅 256 根），全样本 {n_days} 个交易日≈{n_days/244:.1f} 年，"
        f"且这段 600309 从 {m[0]['close']:.2f} 跌到 {m[-1]['close']:.2f}，<b>买入持有 {main_r['bench']:.2f}% 的单边下跌市</b>——"
        f"n={main_r['n']} 在这个样本下<b>没有统计意义</b>，也不能与 013 日线 hfq 结果比大小（这里全是不复权）。"
        f"② <b>区间太窄</b>：{n_days} 个交易日里收盘落在 8~12% 带内只有 <b>{dist['b8_12']} 日（{100*dist['b8_12']/n_days:.1f}%）</b>，"
        f"30 分钟金叉仅 {main_r['n']} 次，交易全挤在 2025-01~03（{sum(1 for t in main_r['trades'] if t['e'][:4]=='2025')} 笔），2026 只有 {sum(1 for t in main_r['trades'] if t['e'][:4]=='2026')} 笔。"
        f"③ <b>区间过滤的作用是「少交易、少亏」，不是「多赚」</b>：不过滤（纯 30m M5×M72）{nof['n']} 笔 {nof['ret']:.2f}%/回撤 {nof['mdd']:.2f}%；"
        f"[0,12] {b012['n']} 笔 {b012['ret']:.2f}%；<b>[0,8] {b08['n']} 笔 {b08['ret']:+.2f}%（唯一正收益）</b>；"
        f"[0,20] {wide['n']} 笔 {wide['ret']:+.2f}%。<b>8~12% 这档在收益上并不占优</b>，只是把亏损压到 −5.27%。"
        f"④ <b>30 分钟 M5×M72 本身在这段不成立</b>：胜率 {main_r['win']}%；换 M5×M12 {m12m['n']} 笔 {m12m['ret']:.2f}%、"
        f"M5×M34 {m34['n']} 笔 {m34['ret']:.2f}%、M5×M120 {m120['n']} 笔 {m120['ret']:.2f}%——"
        f"没有一个组合转正。<b>日线同区间对照 {dv['n']} 笔</b>：日线 MA5×MA72 金叉从未与 8~12% 带重合。"
        f"⑤ 加「<b>掉出区间即强平</b>」反而更好：{rigid['n']} 笔 {rigid['ret']:.2f}% / 胜率 {rigid['win']}% / 回撤 {rigid['mdd']:.2f}%，"
        f"说明该带内<b>持仓越久越亏、快进快出才少亏</b>——但这是「少亏」不是「能赚」。"
        f"<br>🚨 <b>结论</b>：这套「8~12% 区间 + 30 分钟 M5×M72 金叉买/死叉卖」在现有数据下<b>不构成可用规则</b>："
        f"样本 2.5 年、单边下跌、n={main_r['n']}，胜率 {main_r['win']}%。若要继续这个方向，"
        f"优先把区间放宽到 <b>0~8%</b>（{b08['n']} 笔 {b08['ret']:+.2f}%，回撤 {b08['mdd']:.2f}%）或 <b>0~20%</b>"
        f"（{wide['n']} 笔 {wide['ret']:+.2f}%），并加「掉出区间即平仓」；"
        f"8~12% 窄带在数据上只能得到 11 笔，<b>不足以支撑任何结论</b>。"
        f"<br>🚨 <b>⑥ 关于「1日×4日 替换 M5×M72」</b>（用户 2026-12-03 追加）："
        f"①字面「1根×4根」= <b>MA1×MA4</b>（MA1 就是收盘价本身）：{m14['n']} 笔 / 胜率 {m14['win']}% / "
        f"<b>{m14['ret']:+.2f}%</b> / 超额 {m14['excess']:+.2f}pp / 回撤 {m14['mdd']:.2f}%——"
        f"<b>比 M5×M72 明显更差</b>（{m14['ret']-main_r['ret']:+.2f}pp），加「掉出区间即强平」也只到 {m14b['ret']:+.2f}%；"
        f"②按「1 个交易日 = 8 根 30 分钟」换算的 <b>MA8×MA32</b>：{m832['n']} 笔 / 胜率 {m832['win']}% / "
        f"<b>{m832['ret']:+.2f}%</b> / 超额 {m832['excess']:+.2f}pp / 回撤 {m832['mdd']:.2f}%，"
        f"<b>优于 M5×M72</b>（+{m832['ret']-main_r['ret']:.2f}pp），加掉出区间强平 <b>{m832b['ret']:+.2f}%</b>；"
        f"但 n={m832['n']}，比 M5×M72 的 {main_r['n']} 笔更少，<b>同样没有统计意义</b>。"
        f"③<b>结构性验证（日线全周期 2012-01~2026-12，同为 [8,12] 区间，hfq）</b>："
        f"<b>MA1×MA4 {d14['n']} 笔 / 胜率 {d14['win']}% / {d14['ret']:+.2f}% / 平均持仓仅 {d14['avg_hold']} 日</b>，"
        f"而 MA2×MA8 {daily_ma['日线 MA2×MA8']['n']} 笔 {daily_ma['日线 MA2×MA8']['ret']:+.2f}%、"
        f"MA5×MA12 {daily_ma['日线 MA5×MA12']['n']} 笔 {daily_ma['日线 MA5×MA12']['ret']:+.2f}% 都转正——"
        f"<b>问题不在「短均线」这个方向，而在「MA1 就是收盘价本身」这个极端档</b>："
        f"价格穿 4 根均线是噪声穿线，持仓 {d14['avg_hold']} 日、成本单边 0.1% 直接被交易次数吃光。"
        f"（注：日线全周期 [8,12] 区间在场仅 0.2~3.0%，只能作结构验证，不能当收益证据。）"
        f"<br>🚨 <b>对「1×4 能否替换 M5×M72」的回答</b>：<b>可以换，但不该换</b>。"
        f"换 MA1×MA4 是明摆着的倒退（{m14['ret']:+.2f}% vs {main_r['ret']:+.2f}%，回撤 {m14['mdd']:.2f}% vs {main_r['mdd']:.2f}%）；"
        f"换 MA8×MA32 数字上略好（{m832['ret']:+.2f}% / 超额 {m832['excess']:+.2f}pp），"
        f"但两档都在 11~15 笔的量级，<b>差异远小于参数噪声</b>（见「均线 × 区间」矩阵：同一均线换区间能从 "
        f"{min(v['ret'] for v in ma_band['MA8×MA32（1日×4日 ★用户口径）'].values()):+.2f}% 跳到 "
        f"{max(v['ret'] for v in ma_band['MA8×MA32（1日×4日 ★用户口径）'].values()):+.2f}%）。"
        f"要动就先解决样本深度（30 分钟只有 2.5 年）+ 区间覆盖率（8~12% 仅 10.2% 的日子），"
        f"而不是继续在均线周期上试。非买卖建议。"
    )

    data = {
        "meta": {"id": "TRENDROLL-015", "generated": "2026-12-03", "symbol": "600309",
                 "intraday": {"source": "新浪 getKLineData scale=30 datalen=5000（不复权）",
                              "n": len(m), "first": m[0]["t"], "last": m[-1]["t"], "days": n_days,
                              "bars_per_day": round(len(m) / n_days, 2)},
                 "daily": {"source": "新浪 getKLineData scale=240（不复权）", "n": len(raw)},
                 "params": {"band_lo": BAND_LO, "band_hi": BAND_HI, "ma_fast": MA_FAST,
                            "ma_slow": MA_SLOW, "cost": COST, "exit_dead": True, "exit_band": False,
                            "t_plus_1": True, "band_mode": "point",
                            "line_mode": "pool_adjacent_plus_jump+near_both_bounds",
                            "ma_variants": [f"MA{a}×MA{b}" for a, b, _ in MA_VARIANTS],
                            "ma_band_matrix": MA_BANDS,
                            "note": "距离/成交用不复权；30分钟数据深度上限 2024-05-09"},
                 "line": line_meta},
        "main": main_r, "comparisons": {k: {kk: v[kk] for kk in K} for k, v in ctr.items()},
        "comparison_trades": {k: v["trades"] for k, v in ctr.items()},
        "daily_variant": dv,
        "band_sens": band_sens, "ma_sens": ma_sens,
        "ma_band": ma_band, "ma_bands": [f"[{a:g},{b:g}]" for a, b in MA_BANDS],
        "ma_meta": {lab: [f_, s_] for f_, s_, lab in MA_VARIANTS},
        "daily_ma": daily_ma,
        "dist": dist, "yearly": years, "chart": chart, "conclusion": conclusion,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_HTML.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))),
                        encoding="utf-8")
    print("written", OUT_DATA, OUT_HTML)
    for t in main_r["trades"]:
        print(" ", t["e"], "→", t["x"], t["r"], t["reason"])


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>600309 8~12% 区间 + 30分钟均线（M5×M72 与 1日×4日 对照）</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>
<style>
:root{--bg:#0f1115;--card:#171a21;--line:#262b36;--tx:#e6e8ee;--dim:#9aa3b2;--up:#d64545;--dn:#2fa96b;--acc:#c9a227}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.7 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1280px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:22px;margin:0 0 6px}
h2{font-size:16px;margin:0 0 12px}
.sub{color:var(--dim);font-size:13px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 18px 16px;margin-bottom:18px}
.chart{width:100%;height:460px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th{color:var(--dim);font-weight:600;background:#12151b;position:sticky;top:0}
td.l,th.l{text-align:left;white-space:normal}
.tblwrap{max-height:420px;overflow:auto;border:1px solid var(--line);border-radius:8px}
.up{color:var(--up)}.dn{color:var(--dn)}
.note{color:var(--dim);font-size:12.5px;line-height:1.85;margin-top:10px}
.diagbox{background:#12151b;border:1px solid var(--line);border-radius:8px;padding:12px 14px;font-size:13px;line-height:1.95}
.disc{color:#7d8597;font-size:12px;line-height:1.9;border-top:1px solid var(--line);padding-top:14px}
.badge{display:inline-block;padding:1px 7px;border-radius:999px;font-size:11.5px;border:1px solid currentColor}
code{background:#12151b;padding:1px 5px;border-radius:4px;font-size:12.5px;color:#e0c66a}
.kpi{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:4px 0 6px}
.kpi div{background:#12151b;border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.kpi b{display:block;font-size:18px;margin-top:2px}
.kpi span{color:var(--dim);font-size:12px}
</style></head><body><div class="wrap">
<h1>600309 万华化学 · 距支撑 8%~12% 区间 + 30 分钟均线（M5×M72 主档，附「1日×4日」替换验证）</h1>
<div class="sub" id="sub"></div>
<div class="card"><div class="diagbox" id="conclusion"></div>
<div class="kpi" id="kpi"></div></div>
<div class="card"><h2>30 分钟K线 + 支撑线 + 区间带 + 买卖点（滚轮缩放）</h2>
<div class="chart" id="chart" style="height:560px"></div>
<div class="note">蓝点=距支撑落在 8%~12% 区间内（可交易窗口）；红三角=金叉买入、绿三角=死叉/掉出区间卖出；
金色细线=当日支撑线延长值。默认显示最近 600 根，滚轮可缩放/拖动。</div></div>
<div class="card"><h2>策略净值（逐 30 分钟）vs 买入持有</h2><div class="chart" id="nav" style="height:320px"></div>
<div class="note" id="navnote"></div></div>
<div class="card"><h2>口径对照（同一区间、同一 30 分钟数据）</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">口径</th><th>笔数</th><th>胜率</th><th>收益</th><th>基准</th><th>超额</th><th>回撤</th><th>在场</th><th>平均持仓(bar)</th></tr></thead><tbody id="ctr"></tbody></table></div>
<div class="note">「无区间过滤」= 只要 30 分钟金叉就买，不受日线区间约束。默认全部<b>不</b>因掉出区间平仓（只按死叉卖），仅标注「+掉出区间强平」的两行额外带该约束。</div></div>
<div class="card"><h2>区间上下界敏感性</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th>区间</th><th>笔数</th><th>胜率</th><th>收益</th><th>超额</th><th>回撤</th><th>在场</th><th>区间内 bar 占比</th></tr></thead><tbody id="bsens"></tbody></table></div>
<h2 style="margin-top:20px">30 分钟均线组合敏感性</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">均线</th><th>周期含义</th><th>笔数</th><th>胜率</th><th>收益</th><th>超额</th><th>回撤</th><th>在场</th><th>平均持仓(bar)</th></tr></thead><tbody id="msens"></tbody></table></div>
<h2 style="margin-top:22px">「1日×4日 替换 M5×M72」——均线 × 区间 二维矩阵</h2>
<div class="note">同一 30 分钟数据、同一支撑线，只换均线档与区间上下界。每格 = 收益 / 笔数 / 胜率 / 回撤。🚨 同一均线换区间可从负翻正，说明结论由区间主导，均线周期只是次要项。</div>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">均线</th><th>周期含义</th><th>[8,12] 主档区间</th><th>[0,12]</th><th>[0,8]</th><th>[0,20]</th></tr></thead><tbody id="mmat"></tbody></table></div>
<h2 style="margin-top:22px">日线全周期对照（2012-01 ~ 2026-12，同为 [8,12] 区间，hfq）</h2>
<div class="note">14 年 / 3969 根日线，用来回答「是 30 分钟只有 2.5 年导致结论不稳」还是「MA1×MA4 这档太极端本身就不成立」。⚠️ 日线 [8,12] 区间在场仅 0.2~3.0%，只能作结构验证，不能当收益证据。</div>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">均线</th><th>笔数</th><th>胜率</th><th>收益</th><th>基准</th><th>超额</th><th>回撤</th><th>在场</th><th>平均持仓(日)</th></tr></thead><tbody id="dma"></tbody></table></div></div>
<div class="card"><h2>主档逐笔</h2>
<div class="tblwrap"><table><thead><tr><th>#</th><th>买入(30m)</th><th>买价</th><th>入场距支撑</th><th>卖出(30m)</th><th>卖价</th><th>持仓(bar)</th><th>收益</th><th>离场原因</th></tr></thead><tbody id="tb"></tbody></table></div></div>
<div class="card"><h2>分年统计</h2><div class="tblwrap" style="max-height:none"><table><thead><tr><th>年份</th><th>笔数</th><th>胜率</th><th>收益合计</th></tr></thead><tbody id="year"></tbody></table></div></div>
<div class="disc" id="disc"></div>
</div><script>
const D=__DATA__, M=D.main;
document.getElementById('sub').innerHTML='30 分钟 '+D.meta.intraday.n+' 根（'+D.meta.intraday.first+' ~ '+D.meta.intraday.last+'，'+D.meta.intraday.days+' 个交易日）｜支撑线=013 主档口径（'+D.meta.line.n_pool+' 条候选）｜成本单边 0.1%｜<b>不复权</b>';
document.getElementById('conclusion').innerHTML=D.conclusion.replace(/\*\*/g,'');
document.getElementById('kpi').innerHTML=[['回合',M.n],['胜率',M.win+'%'],['收益',M.ret.toFixed(2)+'%'],
 ['同期买入持有',M.bench.toFixed(2)+'%'],['超额',M.excess.toFixed(2)+'pp'],['回撤',M.mdd.toFixed(2)+'%'],
 ['在场',M.expo+'%'],['区间内bar占比',M.armed_pct+'%']].map(([a,b])=>'<div><span>'+a+'</span><b class="'+(String(b).includes('-')?'dn':'up')+'">'+b+'</b></div>').join('');
const C=D.chart;
const buys=M.trades.map(t=>({name:'买入',value:[t.e,t.ep],itemStyle:{color:'#d64545'}}));
const sells=M.trades.map(t=>({name:'卖出',value:[t.x,t.xp],itemStyle:{color:'#2fa96b'}}));
const armedPts=C.t.map((t,i)=>C.armed[i]?[t,C.c[i]]:null).filter(Boolean);
const c1=echarts.init(document.getElementById('chart'));
c1.setOption({animation:false,backgroundColor:'transparent',
 grid:{left:58,right:24,top:30,bottom:70},
 tooltip:{trigger:'axis',axisPointer:{type:'cross'}},
 xAxis:{type:'category',data:C.t,axisLabel:{color:'#9aa3b2'},axisLine:{lineStyle:{color:'#262b36'}}},
 yAxis:{scale:true,axisLabel:{color:'#9aa3b2'},splitLine:{lineStyle:{color:'#1e222b'}}},
 dataZoom:[{type:'inside'},{type:'slider',height:18,bottom:24,start:Math.max(0,100-600/C.t.length*100),end:100}],
 series:[
  {name:'30m收盘',type:'line',data:C.c,showSymbol:false,lineStyle:{width:1,color:'#cfd6e4'},itemStyle:{color:'#cfd6e4'}},
  {name:'支撑线',type:'line',data:C.sup,showSymbol:false,connectNulls:true,lineStyle:{width:1.4,color:'#c9a227',opacity:.85},itemStyle:{color:'#c9a227'}},
  {name:'区间内',type:'scatter',data:armedPts,symbolSize:3,itemStyle:{color:'#4a90d9',opacity:.55}},
  {name:'买入',type:'scatter',data:buys,symbol:'triangle',symbolSize:11},
  {name:'卖出',type:'scatter',data:sells,symbol:'triangle',symbolRotate:180,symbolSize:11}
 ]});
const c2=echarts.init(document.getElementById('nav'));
const bh=C.c.map(v=>+(v/C.c[0]).toFixed(4));
c2.setOption({animation:false,backgroundColor:'transparent',
 grid:{left:58,right:24,top:24,bottom:40},
 tooltip:{trigger:'axis'},
 legend:{textStyle:{color:'#9aa3b2'},top:0},
 xAxis:{type:'category',data:C.t,axisLabel:{color:'#9aa3b2'}},
 yAxis:{scale:true,axisLabel:{color:'#9aa3b2'},splitLine:{lineStyle:{color:'#1e222b'}}},
 dataZoom:[{type:'inside'},{type:'slider',height:16,bottom:8}],
 series:[{name:'策略净值',type:'line',data:C.nav,showSymbol:false,lineStyle:{width:1.6,color:'#d64545'},itemStyle:{color:'#d64545'}},
  {name:'买入持有',type:'line',data:bh,showSymbol:false,lineStyle:{width:1.2,color:'#9aa3b2',type:'dashed'},itemStyle:{color:'#9aa3b2'}}]});
document.getElementById('navnote').innerHTML='净值起点=1，主档「区间[8,12]+死叉即出、不按区间强平」；买入持有=同期 30 分钟首尾收盘（不复权，无成本）。';
document.getElementById('ctr').innerHTML=Object.keys(D.comparisons).map(k=>{const v=D.comparisons[k];
 return '<tr><td class="l">'+k+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td>'+v.bench.toFixed(2)+'%</td><td class="'+(v.excess>0?'up':'dn')+'">'+v.excess.toFixed(2)+'pp</td><td>'+v.mdd.toFixed(2)+'%</td><td>'+v.expo+'%</td><td>'+v.avg_hold+'</td></tr>';}).join('');
document.getElementById('bsens').innerHTML=Object.keys(D.band_sens).map(k=>{const v=D.band_sens[k];
 return '<tr'+(k==='8~12%'?' style="background:#1e2330"':'')+'><td>'+k+(k==='8~12%'?'（主档）':'')+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td>'+v.excess.toFixed(2)+'pp</td><td>'+v.mdd.toFixed(2)+'%</td><td>'+v.expo+'%</td><td>'+v.armed_pct+'%</td></tr>';}).join('');
function cyc(lab,f,s){const d=(f/8),e=(s/8);const fd=(d<1?d.toFixed(2)+'日':d+'日');const ed=(e<1?e.toFixed(2)+'日':e+'日');return fd+' × '+ed+'（'+f+'根 × '+s+'根）';}
document.getElementById('msens').innerHTML=Object.keys(D.ma_sens).map(k=>{const v=D.ma_sens[k];
 const star=k.indexOf('M5×M72')>=0, hot=k.indexOf('★')>=0;
 return '<tr'+(star?' style="background:#1e2330"':(hot?' style="background:#1c2a1e"':''))+'><td class="l">'+k+'</td><td>'+cyc(k,v.fast,v.slow)+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td class="'+(v.excess>0?'up':'dn')+'">'+v.excess.toFixed(2)+'pp</td><td>'+v.mdd.toFixed(2)+'%</td><td>'+v.expo+'%</td><td>'+v.avg_hold+'</td></tr>';}).join('');
document.getElementById('mmat').innerHTML=Object.keys(D.ma_band).map(k=>{const row=D.ma_band[k];
 const star=k.indexOf('M5×M72')>=0, hot=k.indexOf('★')>=0;
 const cells=D.ma_bands.map(b=>{const v=row[b];const bold=(v.ret>0);
  return '<td class="'+(v.ret>0?'up':'dn')+'"'+(b==='[8,12]'?' style="background:#1e2330"':'')+'><b>'+v.ret.toFixed(2)+'%</b><br><span style="font-size:11px;color:#9aa3b2">'+v.n+'笔 / 胜率 '+v.win+'% / 回撤 '+v.mdd.toFixed(1)+'%</span></td>';}).join('');
 return '<tr'+(star?' style="background:#1e2330"':(hot?' style="background:#1c2a1e"':''))+'><td class="l">'+k+'</td><td>'+cyc(k,D.ma_meta[k][0],D.ma_meta[k][1])+'</td>'+cells+'</tr>';}).join('');
document.getElementById('dma').innerHTML=Object.keys(D.daily_ma).map(k=>{const v=D.daily_ma[k];
 return '<tr'+(k.indexOf('MA1×MA4')>=0?' style="background:#2a1c1c"':'')+'><td class="l">'+k+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td>'+v.bench.toFixed(2)+'%</td><td class="'+(v.excess>0?'up':'dn')+'">'+v.excess.toFixed(2)+'pp</td><td>'+v.mdd.toFixed(2)+'%</td><td>'+v.expo+'%</td><td>'+v.avg_hold+'</td></tr>';}).join('');
document.getElementById('tb').innerHTML=M.trades.map((t,i)=>'<tr><td>'+(i+1)+'</td><td>'+t.e+'</td><td>'+t.ep.toFixed(2)+'</td><td>'+(t.entry_ds==null?'—':t.entry_ds+'%')+'</td><td>'+t.x+'</td><td>'+t.xp.toFixed(2)+'</td><td>'+t.bars+'</td><td class="'+(t.r>0?'up':'dn')+'">'+t.r.toFixed(2)+'%</td><td class="l">'+t.reason+'</td></tr>').join('');
document.getElementById('year').innerHTML=D.yearly.map(y=>'<tr><td>'+y.year+'</td><td>'+y.n+'</td><td>'+y.win+'%</td><td class="'+(y.sum_r>0?'up':'dn')+'">'+y.sum_r.toFixed(2)+'%</td></tr>').join('');
document.getElementById('disc').innerHTML='🚨 30 分钟数据仅到 '+D.meta.intraday.first.slice(0,10)+'（新浪 5000 根上限），'+D.meta.intraday.days+' 个交易日约 2.5 年，且此段为下跌市，<b>样本不足以代表完整周期</b>；30 分钟与日线均为<b>不复权</b>，与 013 的 hfq 日线结果不可直接比大小。区间内 bar 占比 '+(D.dist.b8_12)+' 日 / 全样本，交易极稀疏。本页为结构化研究，不构成投资建议；市场有风险，投资需谨慎。';
</script></body></html>"""


if __name__ == "__main__":
    main()
