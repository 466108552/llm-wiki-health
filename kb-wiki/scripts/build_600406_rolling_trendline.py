#!/usr/bin/env python3
"""把 600309-rolling-trendline 方法论复用到指定标的（600406 起步，现已支持 --symbol 复刻）。

用法：
  python3 scripts/build_600406_rolling_trendline.py                  # 600406（默认，行为不变）
  python3 scripts/build_600406_rolling_trendline.py --symbol 600309  # 600309（P1 口径）

🚨 算法 100% 复用 build_rolling_trendline_backtest（import B），只换数据源与标的：
  合成K线(M5×M72交叉前后端点) → 二次缠论(不做包含处理) → 端点 → 同类型两两配对(skip≤4)
  → 候选线池 → 🚨逐日取「线价≥收盘的最低一条顶-顶线 / 线价≤收盘的最高一条底-底线」
  → 三条OR入场(①近支撑+M1×M4 ②金叉M12放量 ③金叉M72放量)
  → 009 离场(死叉M12放量/向下 + 死叉M72无条件) → hfq 收益。

🚨 2026-12-03 用户纠错：主档选线必须是「最贴近价格」(pick=tight)，
   不是 hits(过端点数) 优先——用户规则里根本没有 hits 选线这一步。
   hits 仅保留为对照，明确标注非规则口径。否则 600406 图上压制/支撑线与规则不符。

🚨🚨 2026-12-03 二次纠错：合成K线的「交叉前后高低点」端点价必须取原始K线真实
   high(顶)/low(底)，不是 close（用户选「端点价改用 high/low」）。
   新增 daily_endpoints_realhl()，旧 close 口径降级为对照。

主档：near=12, entry=017, 选线=tight, 端点价=real high/low, 离场=009+008, 收益=hfq。
另附全套对照：只做①、M1~M5 两两组合、near 全档、离场口径、收益口径、空窗诊断、hits 选线、端点价 close。
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import build_rolling_trendline_backtest as B

META = BASE / "wiki/06-invest/04-meta/price-model"
NAMES = {"600406": "国电南瑞", "600309": "万华化学", "600369": "西南证券",
         "002273": "水晶光电", "000001": "上证指数", "399001": "深证成指"}


def out_json(sym: str) -> Path:
    """report-src 落盘路径。🚨 与 pipeline 的 `{sym}-rolling-trendline-backtest.json` 隔离：
    后者是 PL-TRENDROLL-001 新结构（P1 精简 12 key），前者是报告页需要的旧结构（31 key）。"""
    return META / f"{sym}-rolling-trendline-report-src.json"


def load(sym, kind):
    rows = json.loads((META / f"{sym}-daily-2010-{kind}.json").read_text(encoding="utf-8"))["rows"]
    return rows


def daily_endpoints_realhl(bars, min_gap=4, confirm=5):
    """🚨 用户 2026-12-03 二次纠错：合成K线的「交叉前后高低点」端点价取原始K线真实 high/low。

    与 B.daily_endpoints(field="close") 的唯一差别在端点价：
      - 分型**位置**仍照缠论标准（ch.find_fractals 用 high/low 识别）；
      - 端点**价**：顶取分型中心原始K线的 real high、底取 real low（用户明确「端点价改用 high/low」）。
    其余（包含处理 → 严格老笔 min_gap=4 → kind 严格交替 → confirm 确认）与 highlow-anchors 完全一致。
    """
    import build_chan_structure as ch
    merged = ch.merge_inclusive(bars)
    fs = ch.find_fractals(merged)              # 分型位置：high/low 标准
    for f in fs:
        orig = merged[f["idx"]]["src_indices"][-1]
        f["orig_idx"] = orig
        f["orig_date"] = bars[orig]["date"]
        f["price"] = round(bars[orig]["high"] if f["kind"] == "top" else bars[orig]["low"], 3)
    strokes = B.cat.strokes_from(fs, min_gap)  # 严格老笔，复用同一算法
    out = []
    for si, s in enumerate(strokes):
        if si == 0:
            out.append({"kind": "bottom" if s["direction"] == "up" else "top",
                        "t": s["from_orig_idx"], "date": s["from_date"], "price": s["from_price"]})
        out.append({"kind": "top" if s["direction"] == "up" else "bottom",
                    "t": s["to_orig_idx"], "date": s["to_date"], "price": s["to_price"]})
    return out


def synth_abc_realdate(candles, gap=2):
    """🚨 用户 2026-12-03 三次纠错（本次核心）：合成K线的「日期」必须是交叉前后高低点的
    真实发生日，不是 cross_date（交叉日）。规则原文：「A/C 端点取自 M5×M72 交叉前后
    高低点的合成K线」。

    每根合成K线 = 交叉前的端点 A + 交叉后的端点 C：
      - 金叉：前低(start_date, open) → 后高(end_date, close)  ⇒ high 日在 end_date，low 日在 start_date
      - 死叉：前高(start_date, open) → 后低(end_date, close)  ⇒ high 日在 start_date，low 日在 end_date
    旧实现 B.synth_abc 用 cross_date 给每根合成K线打日期，导致端点价=真实高低点价、
    日期却是交叉日（诊断：31/31 端点价 ≠ 端点当日 high/low），候选线 birth/斜率全错。

    本函数只改日期映射，分型(不做包含处理)→严格老笔 gap→ABC 逻辑逐行复用 B.synth_abc。
    """
    cbars = []
    for c in candles:
        if c["cross_type"] == "金叉":
            dh, dl = c["end_date"], c["start_date"]
        else:
            dh, dl = c["start_date"], c["end_date"]
        cbars.append({"date": c["cross_date"], "date_high": dh, "date_low": dl,
                      "high": c["high"], "low": c["low"]})
    fs = B.fractals_no_merge(cbars)
    for f in fs:
        ci = f["idx"]
        f["orig_date"] = cbars[ci]["date_high"] if f["kind"] == "top" else cbars[ci]["date_low"]
    strokes = B.cat.strokes_from(fs, gap)
    kmap = {f["idx"]: f["kind"] for f in fs}
    eps = []
    for si, s in enumerate(strokes):
        if si == 0:
            eps.append({"kind": kmap[s["from_idx"]], "idx": s["from_idx"],
                        "date": s["from_date"], "price": s["from_price"]})
        eps.append({"kind": kmap[s["to_idx"]], "idx": s["to_idx"],
                    "date": s["to_date"], "price": s["to_price"]})
    abcs = []
    for i in range(len(eps) - 2):
        a, b, c = eps[i], eps[i + 1], eps[i + 2]
        if a["kind"] == c["kind"]:
            abcs.append({
                "kind": a["kind"], "idx": len(abcs) + 1,
                "A": {"date": a["date"], "price": a["price"], "syn_idx": a["idx"] + 1},
                "B": {"date": b["date"], "price": b["price"], "syn_idx": b["idx"] + 1},
                "C": {"date": c["date"], "price": c["price"], "syn_idx": c["idx"] + 1},
                "confirm_date": c["date"], "confirm_syn": c["idx"] + 1,
                "line": "下降" if c["price"] < a["price"] else "上升",
            })
    return {"abcs": abcs, "endpoints": eps, "fractals": fs, "merged_n": len(cbars),
            "n_fractals": len(fs), "strokes": strokes, "gap": gap, "merge": False}


def main():
    ap = argparse.ArgumentParser(description="PL-TRENDROLL-001 报告数据源（旧结构 31 key）")
    ap.add_argument("--symbol", default="600406", help="6 位代码")
    ap.add_argument("--name", default=None, help="简称，缺省按 NAMES 表")
    ap.add_argument("--out", default="", help="输出 JSON 路径，缺省 {sym}-rolling-trendline-report-src.json")
    args = ap.parse_args()
    sym = args.symbol
    name = args.name or NAMES.get(sym, sym)
    raw = load(sym, "raw")
    hfq = load(sym, "hfq")
    qfq = load(sym, "qfq")
    dates = [b["date"] for b in raw]
    hq = {b["date"]: b["close"] for b in hfq}
    qq = {b["date"]: b["close"] for b in qfq}
    rq = {b["date"]: b["close"] for b in raw}
    assert len(dates) == len(hq) == len(qq), (len(dates), len(hq), len(qq))

    # 1) 日K端点 → M5×M72 交叉 → 合成K线 → 二次缠论（不做包含处理）
    # 🚨 用户 2026-12-03 二次纠错：合成K线的「交叉前后高低点」端点价=原始K线真实 high/low
    eps_d = daily_endpoints_realhl(raw, 4, B.CONFIRM_D)          # 主档：顶取 real high / 底取 real low
    eps_close = B.daily_endpoints(raw, "close", 4, B.CONFIRM_D)  # 对照：端点价 close（旧口径）
    candles, crosses = B.build_synthetic_candles(raw, eps_d, 5, 72, B.CONFIRM_D)
    candles_close, _ = B.build_synthetic_candles(raw, eps_close, 5, 72, B.CONFIRM_D)  # 对照
    # 🚨🚨 三次纠错：合成K线日期=交叉前后高低点真实日（非 cross_date），端点价=真实 high/low
    syn = synth_abc_realdate(candles, B.SYN_GAP)                   # 主档：真实日期 + 真实 high/low
    syn_cross = B.synth_abc(candles, B.SYN_GAP, merge=False)       # 对照：端点日期=cross_date（旧口径）
    syn_merge = B.synth_abc(candles, B.SYN_GAP, merge=True)
    syn_close = B.synth_abc(candles_close, B.SYN_GAP, merge=False)  # 对照：close 口径 ABC
    print(f"交叉 {len(crosses)} → 合成K线 {len(candles)} → 分型 {syn['n_fractals']} → 笔 {len(syn['strokes'])}"
          f" → 端点 {len(syn['endpoints'])} → ABC {len(syn['abcs'])}"
          f" ｜对照含包含处理 {syn_merge['merged_n']} 根 → {len(syn_merge['abcs'])} 组"
          f" ｜对照端点价close {len(syn_close['abcs'])} 组")

    # 2) 候选线池（相邻+跳连 skip≤4）+ 🚨用户规则选线
    # 🚨 用户规则（2026-12-03 纠错）：逐日取「线价≥收盘的最低一条顶-顶线」为压制、
    #    「线价≤收盘的最高一条底-底线」为支撑；沿真实交易日延长、不因新端点被顶掉；
    #    只保留 res≥sup 顺序约束，不做线价/收盘比例过滤。对应 B.make_lines_pool(pick="tight")。
    pool = B.build_line_pool(raw, syn, B.POOL_MAX_SKIP)
    lines_main = B.make_lines_pool(raw, pool, True, "tight", B.LINE_HIT_TOL)
    lines_hits = B.make_lines_pool(raw, pool, True, "hits", B.LINE_HIT_TOL)   # 对照：hits 选线（非用户规则）
    lines_adj = B.make_lines_syn(raw, syn, enforce_order=True, lo=0.0, hi=0.0, maxlook=None)

    # 3) 主档（017：三条 OR，①=M1×M4，near=12，选线=tight）+ 全套对照
    main = B.simulate(raw, lines_main, hq, near=B.NEAR_MAIN, with_series=True, **B.ENTRY_017)
    main_013 = B.simulate(raw, lines_main, hq, near=B.NEAR_MAIN,
                          entry_gold12_vol=True, entry_gold72_vol=True,
                          entry_vol_th=B.ENTRY_VOL_TH, entry_near_gold14=False)
    near_only = B.simulate(raw, lines_main, hq, near=B.NEAR_MAIN, with_series=True,
                           entry_near_pair=(1, 4), **B.NEAR_PAIR_ONLY)
    hits_pick = B.simulate(raw, lines_hits, hq, near=B.NEAR_MAIN, **B.ENTRY_017)  # 对照：hits 选线
    adj011 = B.simulate(raw, lines_adj, hq, near=B.NEAR_MAIN, **B.ENTRY_017)

    # 4) near 敏感性
    near_sens = {}
    for nv in (5, 8, 10, 12, 15, 20, 30):
        r = B.simulate(raw, lines_main, hq, near=nv, **B.ENTRY_017)
        near_sens[str(nv)] = {k: r[k] for k in ("n", "win", "ret", "bench", "excess", "mdd", "expo", "avg_hold", "trades")}

    # 5) 只做①：M1~M5 两两组合 + near×pair 矩阵
    near_pair_sens, near_pair_x_near = {}, {}
    PAIR_NEARS = (8, 10, 12, 15, 20)
    for a_, b_ in B.NEAR_PAIRS:
        r = B.simulate(raw, lines_main, hq, near=B.NEAR_MAIN, entry_near_pair=(a_, b_), **B.NEAR_PAIR_ONLY)
        near_pair_sens[f"M{a_}×M{b_}"] = {
            **{k: r[k] for k in ("n", "win", "ret", "bench", "excess", "mdd", "expo", "avg_hold")},
            "fast": a_, "slow": b_, "trades": r["trades"],
            "win_ci": B.wilson_ci(r["n"], round(r["win"] * r["n"] / 100)),
        }
        row = {}
        for nv in PAIR_NEARS:
            rr = B.simulate(raw, lines_main, hq, near=nv, entry_near_pair=(a_, b_), **B.NEAR_PAIR_ONLY)
            row[str(nv)] = {"n": rr["n"], "win": rr["win"], "ret": rr["ret"], "mdd": rr["mdd"]}
        near_pair_x_near[f"M{a_}×M{b_}"] = row
    pair_rank_win = sorted(near_pair_sens.items(), key=lambda kv: (-kv[1]["win"], -kv[1]["ret"]))
    pair_rank_ret = sorted(near_pair_sens.items(), key=lambda kv: -kv[1]["ret"])
    pair_beats = {"ret": sum(1 for v in near_pair_sens.values() if v["ret"] > main["ret"]),
                  "mdd": sum(1 for v in near_pair_sens.values() if v["mdd"] < main["mdd"])}

    # 6) near 逐 1% 全档（只做① M1×M5）——三档定档平原诊断
    # 🚨 2026-12-06：原固定 2019/2020 分半对晚上市标的（如 688981 2020-07 起）iA 为空崩溃。
    #    历史 6 只保留 2019-12-31 逐字节不变；新标的改用数据中点作分半（S1/S2 各占一半）。
    _LEGACY_SPLIT = {"600406", "600309", "600369", "002273", "000001", "399001"}
    if sym in _LEGACY_SPLIT:
        split_date, iA = "2019-12-31", max(i for i, b in enumerate(raw) if b["date"] <= "2019-12-31")
    else:
        iA = len(raw) // 2 - 1
        split_date = raw[iA]["date"]
    split_next = "2020-01-01" if sym in _LEGACY_SPLIT else raw[iA + 1]["date"]
    rawA, linesA = raw[:iA + 1], lines_main[:iA + 1]
    PAIR = (1, 5)
    grid = {}
    for nv in range(5, 41):
        r = B.simulate(raw, lines_main, hq, near=nv, entry_near_pair=PAIR, with_series=True, **B.NEAR_PAIR_ONLY)
        tr = r["trades"]
        a = B.simulate(rawA, linesA, hq, near=nv, entry_near_pair=PAIR, **B.NEAR_PAIR_ONLY)
        bb = B.simulate(raw, lines_main, hq, near=nv, start=split_next, entry_near_pair=PAIR, **B.NEAR_PAIR_ONLY)
        dd = [s for s in r["daily"] if s.get("d_sup") is not None]
        grid[nv] = {
            "n": r["n"], "win": r["win"], "ret": r["ret"], "mdd": r["mdd"],
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
            "expo": r["expo"], "avg_hold": r["avg_hold"],
            "avg_trade": round(sum(t["r"] for t in tr) / len(tr), 2) if tr else 0,
            "win_ci": B.wilson_ci(r["n"], round(r["win"] * r["n"] / 100)),
            "cov": round(100 * sum(1 for s in dd if 0 <= s["d_sup"] <= nv) / len(dd), 1) if dd else 0,
            "A": {"n": a["n"], "win": a["win"], "ret": a["ret"]},
            "B": {"n": bb["n"], "win": bb["win"], "ret": bb["ret"]},
        }
    grid_smooth = {}
    for nv in grid:
        ks = [k for k in range(nv - 2, nv + 3) if k in grid]
        grid_smooth[nv] = {
            "win": round(sum(grid[k]["win"] for k in ks) / len(ks), 2),
            "ret": round(sum(grid[k]["ret"] for k in ks) / len(ks), 2),
        }

    # 6b) near 逐 1% 全档（只做① M1×M3）——用户 2026-12-04 指定；near 1~40，与 M1×M5 对照并列
    PAIR_M13 = (1, 3)
    grid_m13 = {}
    pick_m13_n4 = None  # 用户 2026-12-04 圈定 near=4 为定档，存完整 trades+nav 供报告详情
    for nv in range(1, 41):
        r = B.simulate(raw, lines_main, hq, near=nv, entry_near_pair=PAIR_M13,
                       with_series=True, **B.NEAR_PAIR_ONLY)
        if nv == 4:
            pick_m13_n4 = {
                "n": r["n"], "win": r["win"], "ret": r["ret"], "mdd": r["mdd"],
                "excess": r["excess"], "bench": r["bench"], "expo": r["expo"],
                "avg_hold": r["avg_hold"],
                "trades": r["trades"],
                "dates": [s["date"] for s in r["daily"]],
                "nav": [round((s["nav"] - 1) * 100 + 100, 2) for s in r["daily"]],
            }
        tr = r["trades"]
        a = B.simulate(rawA, linesA, hq, near=nv, entry_near_pair=PAIR_M13, **B.NEAR_PAIR_ONLY)
        bb = B.simulate(raw, lines_main, hq, near=nv, start=split_next,
                        entry_near_pair=PAIR_M13, **B.NEAR_PAIR_ONLY)
        dd = [s for s in r["daily"] if s.get("d_sup") is not None]
        grid_m13[nv] = {
            "n": r["n"], "win": r["win"], "ret": r["ret"], "mdd": r["mdd"],
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else None,
            "expo": r["expo"], "avg_hold": r["avg_hold"],
            "avg_trade": round(sum(t["r"] for t in tr) / len(tr), 2) if tr else 0,
            "win_ci": B.wilson_ci(r["n"], round(r["win"] * r["n"] / 100)),
            "cov": round(100 * sum(1 for s in dd if 0 <= s["d_sup"] <= nv) / len(dd), 1) if dd else 0,
            "A": {"n": a["n"], "win": a["win"], "ret": a["ret"]},
            "B": {"n": bb["n"], "win": bb["win"], "ret": bb["ret"]},
        }

    # 6c) 用户 2026-12-04 指定：定档 near=4 入场不变(只做① M1×M3)，仅把离场换成 006
    # 006 = exit_dead12_filter=False →「近压制 d_res∈[−near,0] + 死叉M12」；
    #       同时关掉 008 的死叉 M72 硬离场(exit_dead72=False)与 007 的跌破支撑(exit_break_sup=False)。
    # 与 009+008 主档定档 pick_m13_n4 唯一差别就是这三个离场开关，纯对照。
    EXIT006 = dict(exit_break_sup=False, exit_dead72=False, exit_dead12_filter=False)
    r006 = B.simulate(raw, lines_main, hq, near=4, entry_near_pair=PAIR_M13,
                      with_series=True, **B.NEAR_PAIR_ONLY, **EXIT006)
    pick_m13_n4_exit006 = {
        "n": r006["n"], "win": r006["win"], "ret": r006["ret"], "mdd": r006["mdd"],
        "excess": r006["excess"], "bench": r006["bench"], "expo": r006["expo"],
        "avg_hold": r006["avg_hold"],
        "trades": r006["trades"],
        "dates": [s["date"] for s in r006["daily"]],
        "nav": [round((s["nav"] - 1) * 100 + 100, 2) for s in r006["daily"]],
        "exit_rule": "006 仅近压制+死叉M12（无死叉M72硬离场、无跌破支撑离场）",
    }

    # 6d) PL-CHWIDTH-001 选线替换对照：宽度改善触发换线(tau=0.15 + 扩张强制)
    # 入场/离场与 009+008 定档完全相同，唯一差别=选线机制（tight→widthgap）
    lines_wg = B.make_lines_widthgap(raw, pool, tau=0.15, shape_force=True)
    rw = B.simulate(raw, lines_wg, hq, near=4, entry_near_pair=PAIR_M13,
                    with_series=True, **B.NEAR_PAIR_ONLY)
    dates_all = [b["date"] for b in raw]
    pick_m13_n4_widthgap = {
        "n": rw["n"], "win": rw["win"], "ret": rw["ret"], "mdd": rw["mdd"],
        "excess": rw["excess"], "bench": rw["bench"], "expo": rw["expo"],
        "avg_hold": rw["avg_hold"], "calmar": round(rw["ret"] / rw["mdd"], 2) if rw["mdd"] else None,
        "trades": rw["trades"],
        "dates": [s["date"] for s in rw["daily"]],
        "nav": [round((s["nav"] - 1) * 100 + 100, 2) for s in rw["daily"]],
        # 🚨 2026-12-04 用户要求主推档图=主图同款(K线+动态压制/支撑+买卖点)：补存逐日线全字段
        # （含 res_A/res_C/sup_A/sup_C 供换段断开），否则 widthgap 只有 nav/trades 画不出线。
        "daily": rw["daily"],
        "switch": {
            "tight_all": B.count_line_switches(lines_main, dates_all, start="2012-01-01"),
            "widthgap_all": B.count_line_switches(lines_wg, dates_all, start="2012-01-01"),
            "tight_last30": B.count_line_switches(lines_main, dates_all, start=dates_all[-30]),
            "widthgap_last30": B.count_line_switches(lines_wg, dates_all, start=dates_all[-30]),
        },
        "rule": "PL-CHWIDTH-001 宽度改善换线：tau=15% + 扩张(dW/dt>0)强制换线；入场离场同定档",
    }

    # 6d-2) 🚨 主推档口径的 skip 敏感性（widthgap 选线 + M1×M3 near=4 + 009/008 离场）
    # 用户 2026-12-04「跳连的 skip 分析呢」：原 skip_sens 是主档(tight+三条OR)口径，
    # 主推档是 widthgap 选线，必须单独扫一遍；ms=4 应精确复现定档 52笔/55.8%/+369.64%/14.56%。
    wg_skip = {}
    # 2026-12-04 用户「不能 skip=6 吗」→ 实测饱和点：skip5/6/8/ALL 全等（52笔/+374.37%/13.70%），
    # 故补齐 3/5/8 档，把「饱和点=5」写进证据，而不是含糊地停在 6。
    for _ms in (0, 1, 2, 3, 4, 5, 6, 8, None):
        _pl = B.build_line_pool(raw, syn, _ms)
        _lw = B.make_lines_widthgap(raw, _pl, tau=0.15, shape_force=True)
        _rr = B.simulate(raw, _lw, hq, near=4, entry_near_pair=PAIR_M13, **B.NEAR_PAIR_ONLY)
        wg_skip["ALL" if _ms is None else str(_ms)] = {
            "n_cand": len(_pl["top"]) + len(_pl["bottom"]),
            "n": _rr["n"], "win": _rr["win"], "ret": round(_rr["ret"], 2),
            "excess": round(_rr["excess"], 2), "mdd": round(_rr["mdd"], 2),
            "expo": round(_rr["expo"], 1),
        }
    pick_m13_n4_widthgap["skip_sens"] = wg_skip

    # 6e) 交叉组合第四格：widthgap 选线 + 006 离场
    # 与 pick_m13_n4_widthgap(009+008) 唯一差别=三个离场开关；与 pick_m13_n4_exit006 唯一差别=选线机制。
    rw6 = B.simulate(raw, lines_wg, hq, near=4, entry_near_pair=PAIR_M13,
                     with_series=True, **B.NEAR_PAIR_ONLY, **EXIT006)
    pick_m13_n4_widthgap_exit006 = {
        "n": rw6["n"], "win": rw6["win"], "ret": rw6["ret"], "mdd": rw6["mdd"],
        "excess": rw6["excess"], "bench": rw6["bench"], "expo": rw6["expo"],
        "avg_hold": rw6["avg_hold"],
        "calmar": round(rw6["ret"] / rw6["mdd"], 2) if rw6["mdd"] else None,
        "trades": rw6["trades"],
        "dates": [s["date"] for s in rw6["daily"]],
        "nav": [round((s["nav"] - 1) * 100 + 100, 2) for s in rw6["daily"]],
        "switch": pick_m13_n4_widthgap["switch"],
        "rule": "PL-CHWIDTH-001 宽度改善换线(tau=15%+扩张强制) + 006仅近压制死叉M12离场",
    }

    # 7) 离场口径对照
    exits = {
        "006_仅近压制+死叉M12": dict(exit_break_sup=False, exit_dead72=False, exit_dead12_filter=False),
        "007_加跌破支撑": dict(exit_break_sup=True, exit_dead72=False, exit_dead12_filter=False),
        "008_近压制+死叉M72": dict(exit_break_sup=False, exit_dead72=True, exit_dead12_filter=False),
        "009_死叉过滤(去M72)": dict(exit_break_sup=False, exit_dead72=False, exit_dead12_filter=True),
        "009_主档(主)": dict(exit_break_sup=False, exit_dead72=True, exit_dead12_filter=True),
    }
    exit_sens = {}
    for name, kw in exits.items():
        r = B.simulate(raw, lines_main, hq, near=B.NEAR_MAIN, with_series=False, **kw, **B.ENTRY_017)
        exit_sens[name] = {k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "avg_hold", "trades")}

    # 8) 收益口径对照
    basis = {}
    for name, series in (("hfq", hq), ("qfq", qq), ("raw", rq)):
        r = B.simulate(raw, lines_main, series, near=B.NEAR_MAIN, **B.ENTRY_017)
        basis[name] = {k: r[k] for k in ("n", "win", "ret", "bench", "excess", "mdd", "trades")}
    nq = sum(1 for b in qfq if b["close"] < 0)
    basis["qfq"]["negative_close"] = nq
    basis["qfq"]["valid"] = nq == 0
    basis["hfq"]["valid"] = True
    basis["raw"]["valid"] = True

    # 9) 画线口径 / skip / 容差 敏感性
    lines_closehl = B.make_lines_pool(raw, B.build_line_pool(raw, syn_close, B.POOL_MAX_SKIP),
                                      True, "tight", B.LINE_HIT_TOL)
    lines_cross = B.make_lines_pool(raw, B.build_line_pool(raw, syn_cross, B.POOL_MAX_SKIP),
                                    True, "tight", B.LINE_HIT_TOL)
    line_sens = {}
    for name, ln in [
        ("主档:最近线(真实日期+真实HL,tight,用户规则)", lines_main),
        ("对照:端点日期cross_date(非规则,旧口径)", lines_cross),
        ("对照:端点价close(非规则,旧口径)", lines_closehl),
        ("对照:hits 选线(非规则,旧口径)", lines_hits),
        ("对照:011 相邻线", lines_adj),
        ("对照:加0.70~1.50比例过滤(旧004)", B.make_lines_syn(raw, syn, enforce_order=True, lo=0.70, hi=1.50, maxlook=6)),
        ("对照:gap=3", B.make_lines_syn(raw, B.synth_abc(candles, 3))),
        ("对照:gap=4", B.make_lines_syn(raw, B.synth_abc(candles, 4))),
        ("对照:含包含处理", B.make_lines_syn(raw, syn_merge)),
    ]:
        r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
        line_sens[name] = {k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "trades")}
    skip_sens = {}
    for ms in (0, 1, 2, 4, 6, None):
        pl = B.build_line_pool(raw, syn, ms)
        ln = B.make_lines_pool(raw, pl, True, "tight", B.LINE_HIT_TOL)
        r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
        skip_sens["ALL" if ms is None else str(ms)] = {
            "n_cand": len(pl["top"]) + len(pl["bottom"]),
            **{k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "expo", "avg_hold")},
        }
    tol_sens = {}
    for tol in (0.01, 0.02, 0.03, 0.05):
        ln = B.make_lines_pool(raw, pool, True, "tight", tol)
        r = B.simulate(raw, ln, hq, near=B.NEAR_MAIN, **B.ENTRY_017)
        tol_sens[f"{int(tol*100)}%"] = {k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "expo")}

    # 10) 空窗诊断
    gap_rows = B.entry_gap_diag(raw, lines_main, B.NEAR_MAIN, B.ENTRY_VOL_TH, near_gold14=True)
    gap_cnt = {}
    for r in gap_rows:
        gap_cnt[r["status"]] = gap_cnt.get(r["status"], 0) + 1
    gaps = B.position_gaps(dates, main["trades"])

    # 11) 漏斗 + 静态线段 + diag
    segments = []
    for a in syn["abcs"]:
        import bisect
        ai = bisect.bisect_left(dates, a["A"]["date"])
        ci = bisect.bisect_left(dates, a["C"]["date"])
        segments.append({"idx": a["idx"], "kind": a["kind"], "barA": ai, "barC": ci,
                         "dateA": a["A"]["date"], "dateC": a["C"]["date"],
                         "priceA": a["A"]["price"], "priceC": a["C"]["price"],
                         "confirm_date": a["confirm_date"]})
    funnel = {
        "crosses": len(crosses), "candles": len(candles),
        "fractals": syn["n_fractals"], "strokes": len(syn["strokes"]),
        "endpoints": len(syn["endpoints"]), "abcs": len(syn["abcs"]),
        "alt_merged": syn_merge["merged_n"], "alt_abcs": len(syn_merge["abcs"]),
    }
    dg = B.line_diagnostics(main["daily"])
    mv = [s for s in main["daily"] if s.get("res")]
    dg["valid_bars"] = len(mv)
    dg["outside"] = sum(1 for s in mv if s["close"] > s["res"] or s["close"] < s["sup"])
    dg["outside_pct"] = round(100 * dg["outside"] / len(mv), 1) if mv else 0
    # 🚨 选线规则断言：逐日 res = ≥收盘最低顶线 / sup = ≤收盘最高底线；
    #    res<close 表示全部顶线已跌破收盘，触发兜底 + res≥sup 顺序约束（非规则违背）。
    fb = sum(1 for s in mv if s["res"] < s["close"])
    dg["selection_assert"] = {
        "bars": len(mv), "fallback_res": fb,
        "fallback_pct": round(100 * fb / len(mv), 1) if mv else 0,
        "order_viol": sum(1 for s in mv if s["res"] < s["sup"]),
        "rule": "逐日取 ≥收盘最低顶顶线 / ≤收盘最高底底线；仅 res≥sup 顺序约束，不做比例过滤",
    }

    yearly = B.yearly_stats(main["trades"])
    init_i = next((i for i, x in enumerate(lines_main) if x), None)
    init = {"date": dates[init_i], "res": lines_main[init_i]["res"], "sup": lines_main[init_i]["sup"]} if init_i is not None else None

    data = {
        "meta": {
            "id": f"TRENDROLL-{sym}-001", "generated": _dt.date.today().isoformat(),
            "symbol": sym, "name": name,
            "method": "600309-rolling-trendline 算法复用；2026-12-03 纠错：主档选线=tight + 端点价=原始K线真实 high/low",
            "endpoint_price": "🚨 合成K线端点价取原始K线 real high(顶)/real low(底)，非 close；分型位置仍用 high/low 标准识别",
            "endpoint_date": "🚨🚨 三次纠错：合成K线日期=交叉前后高低点真实日（金叉high=end_date/low=start_date，死叉相反），非 cross_date；旧口径 31/31 端点价≠端点当日 high/low",
            "pick_rule": "逐日取线价≥收盘的最低顶-顶线为压制、线价≤收盘的最高底-底线为支撑；沿真实交易日延长、不因新端点被顶掉；只保留 res≥sup，不做线价/收盘比例过滤",
            "raw": {"source": "新浪 getKLineData scale=240", "n": len(raw), "first": dates[0], "last": dates[-1]},
            "hfq": {"source": "腾讯 fqkline hfq（含分红，主收益口径）", "n": len(hfq)},
            "qfq": {"source": "腾讯 fqkline qfq", "n": len(qfq), "negative_close": nq},
            "params": {"start": B.TRADE_START, "field": "close", "min_gap": 4, "syn_gap": B.SYN_GAP,
                       "confirm_d": B.CONFIRM_D, "near": B.NEAR_MAIN, "pool_max_skip": B.POOL_MAX_SKIP,
                       "line_hit_tol": B.LINE_HIT_TOL, "line_pick": "tight(最近线,用户规则)", "ma": "1/4/5/12/72", "cost": B.COST,
                       "exit_vol_th": B.EXIT_VOL_TH, "exit_m12_window": B.EXIT_M12_W,
                       "entry": "OR(近支撑0~12%+MA1叉MA4 / 金叉M12放量 / 金叉M72放量)",
                       "entry_pair_scan": [f"M{a}×M{b}" for a, b in B.NEAR_PAIRS]},
        },
        "pool_diag": {
            "n_top": len(pool["top"]), "n_bottom": len(pool["bottom"]),
            "n_cand": len(pool["top"]) + len(pool["bottom"]),
            "n_adjacent": sum(1 for k in ("top", "bottom") for l in pool[k] if l["skip"] == 0),
            "n_jump": sum(1 for k in ("top", "bottom") for l in pool[k] if l["skip"] >= 1),
            # 🚨 与 600309 原版主图一致：跳连线全池逐段裁剪（纯视觉，0.35~1.8×收盘），细虚线画在主图
            "jump_lines": [dict({"kind": l["kind"], "tag": l["tag"], "skip": l["skip"],
                                 "dyA": l["ady"], "dyC": l["cdy"],
                                 "epA": l["A"]["date"], "epC": l["C"]["date"],
                                 "slope": round(l["slope"], 5)}, **cw)
                           for k in ("top", "bottom") for l in pool[k] if l["skip"] >= 1
                           for cw in B.clip_line_window(l, raw)],
        },
        "funnel": funnel, "segments": segments,
        "syn_endpoints": [{"kind": e["kind"], "date": e["date"], "price": e["price"],
                           "syn_idx": e["idx"] + 1} for e in syn["endpoints"]],
        # 🚨 用户四次纠错：可视化「合成K线(OHLC蜡烛) + 端点 + 顶顶/底底相连相邻折线」三要素
        # 合成K线必须是真正的蜡烛：open=前点价、close=后点价、high=max、low=min；横轴=合成K线序号
        "syn_candles": [{"idx": c["idx"], "date": c["cross_date"], "type": c["cross_type"],
                         "s": c["start_date"], "e": c["end_date"],
                         "o": c["open"], "c": c["close"],
                         "h": c["high"], "l": c["low"]} for c in candles],
        "pool_lines": [{"kind": k, "tag": l["tag"], "skip": l["skip"],
                        "a": l["A"]["date"], "ap": l["A"]["price"],
                        "c": l["C"]["date"], "cp": l["C"]["price"],
                        "birth": l["birth"]}
                       for k in ("top", "bottom") for l in pool[k]],
        "init": init, "main": main, "yearly": yearly,
        "main_013": {"summary": {k: v for k, v in main_013.items() if k != "trades"}, "trades": main_013["trades"]},
        "hits_pick": {"summary": {k: v for k, v in hits_pick.items() if k != "trades"}, "trades": hits_pick["trades"]},
        "near_only": {"summary": {k: v for k, v in near_only.items() if k in ("n", "win", "ret", "excess", "mdd", "expo", "avg_hold")},
                      "trades": near_only["trades"]},
        "near_sens": near_sens,
        "near_pair_sens": near_pair_sens, "near_pair_x_near": near_pair_x_near,
        "near_pair_meta": {"nears": list(PAIR_NEARS),
                           "rank_win": [k for k, _ in pair_rank_win], "rank_ret": [k for k, _ in pair_rank_ret],
                           "beats": pair_beats},
        "grid": {str(k): v for k, v in grid.items()},
        "grid_smooth": {str(k): v for k, v in grid_smooth.items()},
        "grid_m13": {str(k): v for k, v in grid_m13.items()},   # 只做① M1×M3 near 1~40 逐1% 全档
        "pick_m13_n4": pick_m13_n4,   # 用户定档：只做① M1×M3 near=4 完整 trades+nav（离场 009+008 主档）
        "pick_m13_n4_exit006": pick_m13_n4_exit006,  # 用户 2026-12-04 指定：定档 near=4 入场不变，离场改 006（仅近压制+死叉M12）
        "pick_m13_n4_widthgap": pick_m13_n4_widthgap,  # PL-CHWIDTH-001 选线替换对照：宽度改善换线(tau=15%+扩张强制)
        "pick_m13_n4_widthgap_exit006": pick_m13_n4_widthgap_exit006,  # 交叉组合第四格：widthgap选线 + 006离场
        "exit_sens": exit_sens, "basis_sens": basis, "line_sens": line_sens,
        "skip_sens": skip_sens, "tol_sens": tol_sens,
        "gap_diag": {"n_cross": len(gap_rows), "counts": gap_cnt,
                     "gaps": gaps[:8], "longest": gaps[0] if gaps else None},
        "diag": dg,
    }
    out_json(sym).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("written", out_json(sym))
    print("\n=== 主档(017 三条OR near12 hfq, 选线=tight 用户规则) ===")
    print({k: v for k, v in main.items() if k not in ("trades", "daily")})
    print("=== 对照:hits 选线(非规则) ===", {k: v for k, v in hits_pick.items() if k in ("n", "win", "ret", "mdd")})
    print("=== 只做①(M1×M4) ===", {k: v for k, v in near_only.items() if k in ("n", "win", "ret", "excess", "mdd", "expo", "avg_hold")})
    print("=== 均线对胜率榜 ===", [(k, v["n"], v["win"], v["ret"], v["mdd"]) for k, v in pair_rank_win[:5]])
    print("=== near 三档参考(10/20/30) ===", [(k, grid[k]["n"], grid[k]["win"], grid[k]["ret"], grid[k]["mdd"], grid[k]["B"]["ret"]) for k in (10, 20, 30)])
    print("=== 离场口径 ===", {k: (v["n"], v["win"], v["ret"], v["mdd"]) for k, v in exit_sens.items()})
    print("=== 收益口径 ===", {k: (v["n"], v["win"], v["ret"], v["mdd"], v.get("negative_close")) for k, v in basis.items()})
    print("trades:", len(main["trades"]))


if __name__ == "__main__":
    main()
