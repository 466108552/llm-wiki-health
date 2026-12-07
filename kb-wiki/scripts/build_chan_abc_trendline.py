#!/usr/bin/env python3
"""缠论 ABC 的 A/C 端点连线 + 放量穿越 = 转择点？无前视检验（2024起）。

与 TB-001(build_trendline_breakout.py) 的唯一差别 —— 端点定义：
  TB-001: 最近两个高点/低点 = open/close 的局部 pivot(k=5 右侧确认)
  本脚本(CAT-001): 最近两个高点/低点 = 缠论 ABC 结构的 A 与 C
    - 结构：日线标准包含处理 → 三根分型 → 严格老笔(顶底交替, 分型中心 merged 索引差>=4)
      （算法复用 build_chan_structure.py 的 merge_inclusive / find_fractals / build_strokes）
    - 端点价格：取分型中心那根**原始K线的 open 或 close**，明确不用 high/low
    - ABC：连续三笔 A→B→C，A 与 C 为同类型端点（两个高点 或 两个低点），B 为反向端点
    - A/C 连线：高点 A_price > C_price 得下降线；低点 A_price < C_price 得上升线
    - 转多：close 首次向上穿越下降线 且 量比>1.5；转空：close 首次向下穿越上升线 且 量比>1.5
    - 无前视：A/C 端点需「分型中心原始索引 + confirm 个交易日 <= t」；量比用 t 之前 20 日均量

口径边界：
  - 这是「缠论笔结构 + 用户自定义价位(开/收)」的机械组合，不是缠论买卖点，不判背驰、不做级别递归
  - 非买卖建议(R1/R5/R6)
"""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))
import build_chan_structure as ch  # noqa: E402  复用包含处理/分型算法

SRC = BASE / "wiki/06-invest/04-meta/price-model/600309-daily-full.json"
OUT = BASE / "wiki/06-invest/04-meta/price-model/chan-abc-trendline.json"
HTML = BASE / "wiki/06-invest/13-market-views/600309-backtest-2024base.html"
START = "2024-01-01"
HORIZONS = (5, 10, 20, 40, 60)


def load():
    d = json.loads(SRC.read_text(encoding="utf-8"))
    return d["meta"], d["rows"]


# ---------- 缠论结构：复用既有算法，仅把端点价替换为 open/close ----------

def fractals_with_field(bars, merged, field):
    """分型位置照缠论标准(high/low)识别；分型中心那根的价格换成 open/close。"""
    fs = ch.find_fractals(merged)
    for f in fs:
        orig = merged[f["idx"]]["src_indices"][-1]
        f["orig_idx"] = orig
        f["orig_date"] = bars[orig]["date"]
        f["price"] = round(bars[orig][field], 3)
        f["raw_high"] = bars[orig]["high"]
        f["raw_low"] = bars[orig]["low"]
    return fs


def strokes_from(fractals, min_gap=4):
    """严格老笔（复制 build_chan_structure.build_strokes），端点附加原始索引/日期。"""
    if len(fractals) < 2:
        return []

    def make(a, b):
        return {
            "from_date": a["orig_date"], "from_price": a["price"], "from_idx": a["idx"],
            "from_orig_idx": a["orig_idx"],
            "to_date": b["orig_date"], "to_price": b["price"], "to_idx": b["idx"],
            "to_orig_idx": b["orig_idx"],
            "direction": "up" if b["price"] > a["price"] else "down",
            "amplitude_pct": round((b["price"] - a["price"]) / a["price"] * 100, 2),
            "bars": b["idx"] - a["idx"],
        }

    strokes, cur, i = [], fractals[0], 1
    while i < len(fractals):
        f = fractals[i]
        if f["kind"] == cur["kind"]:
            more = ((f["kind"] == "top" and f["price"] > cur["price"]) or
                    (f["kind"] == "bottom" and f["price"] < cur["price"]))
            if more:
                if strokes:
                    strokes[-1]["to_date"] = f["orig_date"]
                    strokes[-1]["to_price"] = f["price"]
                    strokes[-1]["to_idx"] = f["idx"]
                    strokes[-1]["to_orig_idx"] = f["orig_idx"]
                    strokes[-1]["direction"] = "up" if f["price"] > strokes[-1]["from_price"] else "down"
                    strokes[-1]["amplitude_pct"] = round(
                        (f["price"] - strokes[-1]["from_price"]) / strokes[-1]["from_price"] * 100, 2)
                    strokes[-1]["bars"] = f["idx"] - strokes[-1]["from_idx"]
                cur = f
            i += 1
            continue
        if f["idx"] - cur["idx"] >= min_gap:
            strokes.append(make(cur, f))
            cur = f
        i += 1
    return strokes


def endpoints(strokes):
    """端点序列 = 首笔起点 + 每笔终点；kind 严格交替（top/bottom）。"""
    if not strokes:
        return []
    s0 = strokes[0]
    out = [{
        "kind": "bottom" if s0["direction"] == "up" else "top",
        "t": s0["from_orig_idx"], "date": s0["from_date"], "price": s0["from_price"],
    }]
    for s in strokes:
        out.append({
            "kind": "top" if s["direction"] == "up" else "bottom",
            "t": s["to_orig_idx"], "date": s["to_date"], "price": s["to_price"],
        })
    return out


# ---------- 信号 ----------

def line_value(p1, p2, t1, t2, t):
    slope = (p2 - p1) / (t2 - t1)
    return p2 + slope * (t - t2), slope


def detect(bars, eps, confirm=5, mult=1.5, volwin=20, maxgap=60, direction="up"):
    kind = "top" if direction == "up" else "bottom"
    n = len(bars)
    sigs = []
    for t in range(1, n):
        dt = bars[t]["date"]
        if dt < START:
            continue
        conf = [e for e in eps if e["kind"] == kind and e["t"] + confirm <= t and e["t"] < t]
        if len(conf) < 2:
            continue
        a, c = conf[-2], conf[-1]           # 最近两个同类型已确认端点 = 缠论 ABC 的 A、C
        if direction == "up" and not (c["price"] < a["price"]):
            continue                        # 高点依次降低 → 下降线
        if direction == "down" and not (c["price"] > a["price"]):
            continue                        # 低点依次抬高 → 上升线
        if c["t"] - a["t"] > maxgap:
            continue
        line_t, slope = line_value(a["price"], c["price"], a["t"], c["t"], t)
        line_prev, _ = line_value(a["price"], c["price"], a["t"], c["t"], t - 1)
        cl, cp = bars[t]["close"], bars[t - 1]["close"]
        crossed = (cl > line_t and cp <= line_prev) if direction == "up" else (cl < line_t and cp >= line_prev)
        if not crossed or t < volwin:
            continue
        vma = st.mean(bars[j]["volume"] for j in range(t - volwin, t))
        vr = bars[t]["volume"] / vma if vma > 0 else 0
        sign = 1 if direction == "up" else -1
        sig = {
            "date": dt, "t": t, "dir": direction, "close": round(cl, 3),
            "A": f'{a["date"]}@{a["price"]:.2f}', "C": f'{c["date"]}@{c["price"]:.2f}',
            "A_price": round(a["price"], 3), "C_price": round(c["price"], 3),
            "slope": round(slope, 5), "gap": c["t"] - a["t"],
            "line_val": round(line_t, 3),
            "cross_pct": round(sign * 100 * (cl / line_t - 1), 2),
            "vol_ratio": round(vr, 2), "volume_ok": bool(vr > mult),
            "year": dt[:4],
        }
        for H in HORIZONS:
            r = 100 * (bars[t + H]["close"] / cl - 1) if t + H < n else None
            sig[f"ret{H}"] = round(r, 2) if r is not None else None
            sig[f"sret{H}"] = round(sign * r, 2) if r is not None else None
        fut = bars[t + 1:t + 21]
        if fut:
            sig["exceed_C"] = (max(x["close"] for x in fut) > c["price"]) if direction == "up" \
                else (min(x["close"] for x in fut) < c["price"])
            sig["best20"] = round((100 * (max(x["close"] for x in fut) / cl - 1)) if direction == "up"
                                  else (-100 * (min(x["close"] for x in fut) / cl - 1)), 2)
        sigs.append(sig)
    return sigs


def baseline(bars):
    n = len(bars)
    acc = defaultdict(lambda: defaultdict(list))
    for t in range(1, n):
        if bars[t]["date"] < START:
            continue
        y = bars[t]["date"][:4]
        for H in HORIZONS:
            if t + H < n:
                r = 100 * (bars[t + H]["close"] / bars[t]["close"] - 1)
                for b in ("ALL", y):
                    acc[H][b].append(r)
    out = {}
    for H in HORIZONS:
        out[str(H)] = {}
        for b, v in acc[H].items():
            out[str(H)][b] = {
                "win_up": round(100 * sum(1 for r in v if r > 0) / len(v), 1),
                "win_dn": round(100 * sum(1 for r in v if r < 0) / len(v), 1),
                "avg": round(st.mean(v), 2), "n": len(v),
            }
    return out


def agg(sigs, key_filter, years=("ALL", "2024", "2025", "2026")):
    out = {}
    for y in years:
        ss = [s for s in sigs if key_filter(s) and (y == "ALL" or s["year"] == y)]
        rec = {"n": len(ss)}
        for H in HORIZONS:
            vals = [s[f"sret{H}"] for s in ss if s.get(f"sret{H}") is not None]
            rec[f"win{H}"] = round(100 * sum(1 for v in vals if v > 0) / len(vals), 1) if vals else None
            rec[f"avg{H}"] = round(st.mean(vals), 2) if vals else None
        ex = [s["exceed_C"] for s in ss if "exceed_C" in s]
        rec["exceed_C_pct"] = round(100 * sum(ex) / len(ex), 1) if ex else None
        out[y] = rec
    return out


def latest_state(bars, eps):
    """截至末根K线，最近一组已确认 A/B/C 与当前价相对连线的位置（描述，不预测）。"""
    out = {}
    for direction in ("up", "down"):
        kind = "top" if direction == "up" else "bottom"
        conf = [e for e in eps if e["kind"] == kind and e["t"] + 5 < len(bars)]
        if len(conf) < 2:
            continue
        a, c = conf[-2], conf[-1]
        if direction == "up" and c["price"] >= a["price"]:
            continue
        if direction == "down" and c["price"] <= a["price"]:
            continue
        t = len(bars) - 1
        lv, slope = line_value(a["price"], c["price"], a["t"], c["t"], t)
        out[direction] = {
            "A": f'{a["date"]}@{a["price"]:.2f}', "C": f'{c["date"]}@{c["price"]:.2f}',
            "line_now": round(lv, 3), "slope": round(slope, 5),
            "close": bars[t]["close"],
            "close_vs_line_pct": round(100 * (bars[t]["close"] / lv - 1), 2),
            "distance_to_C_pct": round(100 * (bars[t]["close"] / c["price"] - 1), 2),
        }
    return out


def main():
    meta, bars = load()
    base = baseline(bars)
    primary, sens, merged = {}, {}, {}
    primary_signals = {}
    for field in ("close", "open"):
        merged_bars = ch.merge_inclusive(bars)
        fs = fractals_with_field(bars, merged_bars, field)
        strokes = strokes_from(fs, min_gap=4)
        eps = endpoints(strokes)
        if field == "close":
            state = latest_state(bars, eps)
            n_frac, n_stroke = len(fs), len(strokes)
            strokes_tail = strokes[-6:]
        up = detect(bars, eps, direction="up")
        dn = detect(bars, eps, direction="down")
        if field == "close":
            primary_signals = {"up": up, "down": dn}
            primary = {
                "转多_放量": agg(up, lambda s: s["volume_ok"]),
                "转多_未放量": agg(up, lambda s: not s["volume_ok"]),
                "转多_全部": agg(up, lambda s: True),
                "转空_放量": agg(dn, lambda s: s["volume_ok"]),
                "转空_未放量": agg(dn, lambda s: not s["volume_ok"]),
                "转空_全部": agg(dn, lambda s: True),
            }
        for gap in (3, 4, 5):
            for conf in (3, 5, 8):
                st2 = strokes_from(fs, min_gap=gap)
                ep2 = endpoints(st2)
                for direction in ("up", "down"):
                    sg = detect(bars, ep2, confirm=conf, direction=direction)
                    av = agg(sg, lambda s: s["volume_ok"])["ALL"]
                    sens[f"{field}_g{gap}_c{conf}_{direction}"] = {
                        "total": len(sg), "vol_n": av["n"], "win20": av["win20"],
                        "win60": av["win60"], "avg20": av["avg20"],
                        "exceed_C_pct": av["exceed_C_pct"],
                    }
                    for s in sg:
                        key = (s["date"], s["dir"], s["volume_ok"])
                        merged.setdefault(key, s)

    mlist = list(merged.values())
    result = {
        "meta": {
            "id": "CAT-001", "generated": "2026-12-03", "start": START,
            "source": meta["source"], "symbol": meta["symbol"], "n_bars": meta["n"],
            "first": meta["first"], "last": meta["last"],
            "primary": {"field": "close", "min_gap": 4, "confirm": 5, "mult": 1.5,
                        "volwin": 20, "maxgap": 60},
            "definition": ("端点=缠论严格老笔的A/C(包含处理+三根分型+顶底交替,分型中心merged索引差>=4);"
                           "端点价=该原始K线的open或close,不用high/low; "
                           "转多=A/C两个高点依次降低连线,收盘首次放量上穿; "
                           "转空=A/C两个低点依次抬高连线,收盘首次放量下穿; confirm缓冲+前20日均量,无前视"),
            "boundary": ("机械组合,非缠论买卖点;不判背驰/不做级别递归; "
                         "sret按方向取符号,win=方向判对比例; 非买卖建议(R1/R5/R6)"),
            "structure_close": {"fractals": n_frac, "strokes": n_stroke},
            "latest_state": state,
            "recent_strokes": [{
                "from": f'{s["from_date"]}@{s["from_price"]:.2f}',
                "to": f'{s["to_date"]}@{s["to_price"]:.2f}',
                "dir": s["direction"],
            } for s in strokes_tail],
        },
        "baseline": base,
        "signals": primary_signals,
        "primary": primary,
        "sensitivity": sens,
        "merged": {
            "n_events": len({(s["date"], s["dir"]) for s in mlist}),
            "放量": agg(mlist, lambda s: s["volume_ok"]),
            "未放量": agg(mlist, lambda s: not s["volume_ok"]),
            "全部": agg(mlist, lambda s: True),
            "放量_转多": agg(mlist, lambda s: s["volume_ok"] and s["dir"] == "up"),
            "放量_转空": agg(mlist, lambda s: s["volume_ok"] and s["dir"] == "down"),
            "note": "field(open/close)×min_gap(3/4/5)×confirm(3/5/8)×双向 按(date,dir,是否放量)去重合并",
        },
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    bb = base["20"]["ALL"]
    print(f"样本 {meta['first']}~{meta['last']} 检验{START}起 | 缠论笔 {n_stroke} 根 / 分型 {n_frac} 个")
    print(f"基准 win20: up {bb['win_up']}% dn {bb['win_dn']}%")
    for g in ("转多_放量", "转多_未放量", "转空_放量", "转空_未放量"):
        r = primary[g]["ALL"]
        print(f"  {g}: n={r['n']} win20={r['win20']}% win60={r['win60']}% "
              f"avg20={r['avg20']}% 越C={r['exceed_C_pct']}%")
    for g in ("放量", "未放量", "放量_转多", "放量_转空"):
        r = result["merged"][g]["ALL"]
        print(f"  合并-{g}: n={r['n']} win20={r['win20']}% win60={r['win60']}% 越C={r['exceed_C_pct']}%")
    print("\n--- 主口径(close)放量明细 ---")
    for direction, sg in (("up", primary_signals["up"]), ("down", primary_signals["down"])):
        for s in [x for x in sg if x["volume_ok"]]:
            print(f"  {s['date']} {direction} 收{s['close']:.2f} A={s['A']} C={s['C']} "
                  f"穿越{s['cross_pct']:+.2f}% 量比{s['vol_ratio']:.2f} "
                  f"ret20={s['ret20']}% 越C={s['exceed_C']}")
    print("\n--- 当前结构（截至末根K线） ---")
    print(json.dumps(state, ensure_ascii=False, indent=1))
    print(f"\n写出 {OUT}")


if __name__ == "__main__":
    main()
