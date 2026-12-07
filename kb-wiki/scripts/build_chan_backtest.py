#!/usr/bin/env python3
"""同一份 600309 长周期日线，用缠论严格老笔端点反转法跑收益，与滚动趋势线主档对比。

🚨 口径对齐 PL-TRENDROLL-001（否则 +503.99% 不可比）：
  - 数据：600309-daily-2010-raw.json（不复权，识别端点/距离）+ 600309-daily-2010-hfq.json（后复权算收益）
  - 起点 2012-01-01；单边成本 0.1%（卖出时扣 (1-COST)；与 simulate 完全一致）；期末强平
  - 逐 bar 重算端点，只用截至当日的数据 → 无前视（分型需右邻K线，端点天然滞后确认）

缠论买卖规则（必须固化，否则"用缠论跑"无法复现）：
  端点 = 缠论严格老笔（包含处理 → 三根分型 → 顶底交替且分型中心间距 ≥ min_gap）
  买 = 最新确认端点为底（bottom）；卖 = 最新确认端点为顶（top）；只做多，空仓等底

  price_mode:
    close   = 端点价取分型中心那根原始K线 close（highlow-anchors 规范端点价）
    open    = 端点价取原始K线 open
    highlow = 端点价取处理后K线真实 high/low（缠论标准）

  gap: 4=严格老笔（规范口径）；3/2=放宽，端点更多、换手更高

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
import build_chan_abc_trendline as cat  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"
OUT = META / "600309-chan-backtest.json"
TRADE_START = "2012-01-01"
COST = 0.001


def load(name):
    return json.loads((META / name).read_text(encoding="utf-8"))["rows"]


def build_endpoints(bars, price_mode, gap):
    """截至 bars（含最后一根）可确认的最新缠论端点。

    🚨 必须逐 bar 重算：严格老笔终点的同向更极端分型会回溯替换，
       用"全量端点再按日期过滤"=前视。find_fractals 需右邻K线，
       最后一根 merged bar 不会成为分型中心 → 天然滞后一根，无前视。
    """
    merged = ch.merge_inclusive(bars)
    if len(merged) < 3:
        return None
    if price_mode in ("open", "close"):
        fs = cat.fractals_with_field(bars, merged, price_mode)
    else:
        fs = ch.find_fractals(merged)
        for f in fs:
            f["orig_idx"] = merged[f["idx"]]["src_indices"][-1]
            f["orig_date"] = bars[f["orig_idx"]]["date"]
    strokes = cat.strokes_from(fs, gap)
    eps = cat.endpoints(strokes)
    return eps[-1] if eps else None


def simulate(bars, hq, price_mode, gap, start=TRADE_START):
    dates = [b["date"] for b in bars]
    i0 = next(i for i, d in enumerate(dates) if d >= start)
    # 预热：统计 2012 前已确认的端点数（仅供诊断，不参与信号）
    n_eps_pre = sum(1 for i in range(1, i0) if build_endpoints(bars[:i + 1], price_mode, gap))
    pos = None
    nav = 1.0
    peak = 1.0
    mdd = 0.0
    expo = 0
    trades = []
    n_eps = 0
    last_kind = None
    for i in range(i0, len(bars)):
        d = dates[i]
        # 🚨 逐 bar 重算：只用 bars[:i+1]，当日收盘确认，无前视
        ep = build_endpoints(bars[:i + 1], price_mode, gap)
        kind = ep["kind"] if ep else None
        if kind and kind != last_kind:
            n_eps += 1
            last_kind = kind
        c = hq[d]
        if pos is None and kind == "bottom":
            pos = {"e": d, "i": i, "rq": c}
        elif pos is not None:
            expo += 1
            if kind == "top":
                r = (c / pos["rq"]) * (1 - COST) - 1
                trades.append({"e": pos["e"], "x": d, "d": i - pos["i"], "r": round(r * 100, 2)})
                nav *= 1 + r
                pos = None
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    if pos:
        d = dates[-1]
        r = (hq[d] / pos["rq"]) * (1 - COST) - 1
        trades.append({"e": pos["e"], "x": d, "d": len(bars) - 1 - pos["i"],
                       "r": round(r * 100, 2), "reason": "期末强平"})
        nav *= 1 + r
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    wins = sum(1 for t in trades if t["r"] > 0)
    bench = (hq[dates[-1]] / hq[dates[i0]] - 1) * 100
    return {
        "n": len(trades), "wins": wins,
        "win": round(100 * wins / len(trades), 1) if trades else 0.0,
        "ret": round((nav - 1) * 100, 2), "bench": round(bench, 2),
        "excess": round((nav - 1) * 100 - bench, 2), "mdd": round(mdd, 2),
        "expo": round(100 * expo / (len(bars) - i0), 1),
        "avg_hold": round(sum(t["d"] for t in trades) / len(trades), 1) if trades else 0,
        "n_endpoints": n_eps,
        "n_eps_before_start": n_eps_pre,
        "trades": trades,
    }


def main():
    ap = argparse.ArgumentParser(description="缠论端点反转法 vs 滚动趋势线（同数据同成本）")
    ap.add_argument("--json", action="store_true", help="输出 JSON 到 stdout")
    a = ap.parse_args()

    raw = load("600309-daily-2010-raw.json")
    hfq = load("600309-daily-2010-hfq.json")
    hq = {b["date"]: b["close"] for b in hfq}
    assert len(raw) == len(hq) == 3969

    combos = [("close", 4), ("open", 4), ("highlow", 4),
              ("close", 3), ("close", 2)]
    res = {}
    for pm, gap in combos:
        r = simulate(raw, hq, pm, gap)
        res[f"{pm}-gap{gap}"] = r
        print("price={:<8s} gap={}  {}笔 胜率{:>5.1f}%  收益{:>+9.2f}%  基准{:>+8.2f}%  "
              "超额{:>+9.2f}%  回撤{:>5.2f}%  持仓{:>5.1f}%  端点{}".format(
                  pm, gap, r["n"], r["win"], r["ret"], r["bench"], r["excess"],
                  r["mdd"], r["expo"], r["n_endpoints"]))

    payload = {
        "meta": {
            "symbol": "600309", "start": TRADE_START, "cost_oneway": COST,
            "data": "600309-daily-2010-raw.json(识别) + 600309-daily-2010-hfq.json(收益)",
            "rule": "缠论严格老笔端点反转：底端点买 / 顶端点卖，只做多，无前视",
            "vs": "滚动趋势线主档 009a：34笔/41.2%/+503.99%/回撤40.14%",
            "note": "端点日期<当日才计为已确认（保守滞后一根）；三类买卖点在本库是结构判读不输出指令(R5/C3)，故用端点反转法作可执行口径",
        },
        "combos": res,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if a.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
