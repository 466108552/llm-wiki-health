#!/usr/bin/env python3
"""九法参数化「缠论A/C趋势线突破/跌破」判断模型（日线迁移口径·2024起）。

事件：缠论严格老笔 A/C 端点连线被 close 首次穿越（上穿下降线=转多候选，
      下穿上升线=转空候选）。与 CAT-001 不同：这里**不预放量过滤**，所有穿越都入样，
      再用九法四参数给「转择有效性」打分，看能否区分真假转择。

九法参数（一手原文 SRC-20261129-QK-002/004/006；日线迁移口径 SELF-DEFINED）：
  - 价 gap : open[t] vs close[t-1]，|gap|<0.3% 记开平 → 开低/开平/开高
  - 向 body: close[t] vs open[t]，|chg|<0.1% 记十字 → 黑/十字/红
  - 量 vol : volume[t] / 前5日均量，≥1.5放大 / 1.1~1.5微增 / 0.8~1.1微缩 / <0.8萎缩
  - 势 align: T-1 的 MA5/MA12/MA72 排列 → 多头/空头/交织（闸门，无前视）

评分（本模型自建，须经样本检验，非原书规则）：
  - 方向一致性 = gap_bias + body_bias + align_bias（各 +1偏多 / 0 / -1偏空）
      转多事件取自身；转空事件取反 → 区间 [-3,+3]
    gap_bias: 开高+1 / 开平0 / 开低-1
    body_bias: 红+1 / 十字0 / 黑-1
    align_bias: 多头+1 / 交织0 / 空头-1
  - 量能确认 = 放大+1 / 微增+0.5 / 微缩0 / 萎缩-1（放量对突破与跌破同为确认）→ [-1,+1]
  - 总分 = 方向一致性 + 量能确认 → [-4,+4]

无前视：
  - A/C 端点需「分型中心原始索引+confirm 交易日」确认
  - 势取 T-1 均线；量用 t 之前 5 日均量（不含当日）
  - 穿越用当日 close 首次越线；未来收益仅用于检验

边界：日线迁移非九法原文（原文是 5min 首根K线 + 首根量÷近5日首根均量）；
      只登记结构与参数事实，不判买卖点、不荐股（R1/R5/R6）。
"""
from __future__ import annotations

import json
import statistics as st
from collections import defaultdict
from pathlib import Path

import build_chan_abc_trendline as cat

BASE = Path(__file__).resolve().parents[1]
OUT = BASE / "wiki/06-invest/04-meta/price-model/jiufa-trendline-model.json"
START = "2024-01-01"
HORIZONS = (5, 10, 20, 40, 60)
GAP_BIAS = {"开高": 1, "开平": 0, "开低": -1}
BODY_BIAS = {"红": 1, "十字": 0, "黑": -1}
ALIGN_BIAS = {"多头": 1, "交织": 0, "空头": -1}
VOL_CONF = {"放大": 1.0, "微增": 0.5, "微缩": 0.0, "萎缩": -1.0}


def sma(vals, n, i):
    if i + 1 < n:
        return None
    return st.mean(vals[i - n + 1:i + 1])


def alignment(m5, m12, m72):
    if None in (m5, m12, m72):
        return "不足样本"
    if m5 > m12 > m72:
        return "多头"
    if m5 < m12 < m72:
        return "空头"
    return "交织"


def jiufa_at(bars, closes, t):
    """t 日的九法四参数。价/向/量取当日，势取 T-1（无前视）。"""
    gap = 100 * (bars[t]["open"] / bars[t - 1]["close"] - 1)
    body = 100 * (bars[t]["close"] / bars[t]["open"] - 1)
    gcls = "开高" if gap > 0.3 else ("开低" if gap < -0.3 else "开平")
    bcls = "红" if body > 0.1 else ("黑" if body < -0.1 else "十字")
    if t < 5:
        return None
    vma = st.mean(bars[j]["volume"] for j in range(t - 5, t))
    vr = bars[t]["volume"] / vma if vma > 0 else None
    if vr is None:
        return None
    vcls = "放大" if vr >= 1.5 else ("微增" if vr >= 1.1 else ("微缩" if vr >= 0.8 else "萎缩"))
    p = t - 1
    align = alignment(sma(closes, 5, p), sma(closes, 12, p), sma(closes, 72, p))
    return {
        "gap_pct": round(gap, 2), "gap": gcls,
        "body_pct": round(body, 2), "body": bcls,
        "vol_ratio5": round(vr, 2), "vol": vcls,
        "align": align,
        "ma5": round(sma(closes, 5, p), 2) if sma(closes, 5, p) else None,
        "ma12": round(sma(closes, 12, p), 2) if sma(closes, 12, p) else None,
        "ma72": round(sma(closes, 72, p), 2) if sma(closes, 72, p) else None,
    }


def score_event(jf, direction):
    sign = 1 if direction == "up" else -1
    raw = GAP_BIAS[jf["gap"]] + BODY_BIAS[jf["body"]] + ALIGN_BIAS.get(jf["align"], 0)
    consistency = sign * raw
    volume_conf = VOL_CONF[jf["vol"]]
    return {
        "gap_bias": GAP_BIAS[jf["gap"]], "body_bias": BODY_BIAS[jf["body"]],
        "align_bias": ALIGN_BIAS.get(jf["align"], 0),
        "consistency": consistency, "volume_conf": volume_conf,
        "total": round(consistency + volume_conf, 2),
    }


def detect(bars, eps, closes, direction, confirm=5, maxgap=60):
    kind = "top" if direction == "up" else "bottom"
    n = len(bars)
    out = []
    for t in range(72, n):
        dt = bars[t]["date"]
        if dt < START:
            continue
        conf = [e for e in eps if e["kind"] == kind and e["t"] + confirm <= t and e["t"] < t]
        if len(conf) < 2:
            continue
        a, c = conf[-2], conf[-1]
        if direction == "up" and c["price"] >= a["price"]:
            continue
        if direction == "down" and c["price"] <= a["price"]:
            continue
        if c["t"] - a["t"] > maxgap:
            continue
        line_t, slope = cat.line_value(a["price"], c["price"], a["t"], c["t"], t)
        line_prev, _ = cat.line_value(a["price"], c["price"], a["t"], c["t"], t - 1)
        cl, cp = bars[t]["close"], bars[t - 1]["close"]
        crossed = (cl > line_t and cp <= line_prev) if direction == "up" else (cl < line_t and cp >= line_prev)
        if not crossed:
            continue
        jf = jiufa_at(bars, closes, t)
        if jf is None:
            continue
        sign = 1 if direction == "up" else -1
        rec = {
            "date": dt, "t": t, "dir": direction, "close": round(cl, 2),
            "A": f'{a["date"]}@{a["price"]:.2f}', "C": f'{c["date"]}@{c["price"]:.2f}',
            "C_price": round(c["price"], 2), "slope": round(slope, 5),
            "line_val": round(line_t, 2),
            "cross_pct": round(sign * 100 * (cl / line_t - 1), 2),
            "jiufa": jf, "score": score_event(jf, direction), "year": dt[:4],
        }
        for H in HORIZONS:
            r = 100 * (bars[t + H]["close"] / cl - 1) if t + H < n else None
            rec[f"ret{H}"] = round(r, 2) if r is not None else None
            rec[f"sret{H}"] = round(sign * r, 2) if r is not None else None
        fut = bars[t + 1:t + 21]
        if fut:
            rec["exceed_C"] = (max(x["close"] for x in fut) > c["price"]) if direction == "up" \
                else (min(x["close"] for x in fut) < c["price"])
        out.append(rec)
    return out


def summary(events, years=("ALL", "2024", "2025", "2026")):
    out = {}
    for y in years:
        ss = [e for e in events if y == "ALL" or e["year"] == y]
        rec = {"n": len(ss)}
        for H in HORIZONS:
            vals = [e[f"sret{H}"] for e in ss if e.get(f"sret{H}") is not None]
            rec[f"win{H}"] = round(100 * sum(1 for v in vals if v > 0) / len(vals), 1) if vals else None
            rec[f"avg{H}"] = round(st.mean(vals), 2) if vals else None
        ex = [e["exceed_C"] for e in ss if "exceed_C" in e]
        rec["exceed_C_pct"] = round(100 * sum(ex) / len(ex), 1) if ex else None
        out[y] = rec
    return out


def group_by(events, keyfn, min_n=1):
    g = defaultdict(list)
    for e in events:
        g[keyfn(e)].append(e)
    out = {}
    for k, v in g.items():
        if len(v) < min_n:
            continue
        out[str(k)] = summary(v)
    return out


def baseline(bars):
    return cat.baseline(bars)


def dedup_events(events, mode):
    """去聚集：同一条线/A-C对或同方向冷却期内，只保留首次穿越（避免连续行情重复计数）。"""
    ordered = sorted(events, key=lambda e: e["t"])
    if mode == "line":
        seen, out = set(), []
        for e in ordered:
            key = (e["dir"], e["A"], e["C"])
            if key not in seen:
                seen.add(key)
                out.append(e)
        return out
    if mode == "cool10":
        last, out = {}, []
        for e in ordered:
            d = e["dir"]
            if d in last and e["t"] - last[d] < 10:
                continue
            out.append(e)
            last[d] = e["t"]
        return out
    raise ValueError(mode)


def main():
    meta, bars = cat.load()
    closes = [b["close"] for b in bars]
    merged = cat.ch.merge_inclusive(bars)
    fs = cat.fractals_with_field(bars, merged, "close")
    strokes = cat.strokes_from(fs, 4)
    eps = cat.endpoints(strokes)

    # 主口径（与 CAT-001 一致）+ 合并口径（跨 field/gap/confirm 去重扩大样本）
    events = {}
    events["主口径_close_g4_c5"] = {
        "up": detect(bars, eps, closes, "up"),
        "down": detect(bars, eps, closes, "down"),
    }
    merged_events = {}
    for field in ("close", "open"):
        fs2 = cat.fractals_with_field(bars, merged, field)
        for gap in (3, 4, 5):
            st2 = cat.strokes_from(fs2, gap)
            ep2 = cat.endpoints(st2)
            for conf in (3, 5, 8):
                for direction in ("up", "down"):
                    for e in detect(bars, ep2, closes, direction, confirm=conf):
                        jf = e["jiufa"]
                        key = (e["date"], e["dir"], jf["gap"], jf["body"], jf["vol"], jf["align"])
                        merged_events.setdefault(key, e)
    events["合并口径_36参数去重"] = {
        "up": [e for e in merged_events.values() if e["dir"] == "up"],
        "down": [e for e in merged_events.values() if e["dir"] == "down"],
    }

    result = {
        "meta": {
            "id": "JTL-001", "generated": "2026-12-03", "start": START,
            "source": meta["source"], "symbol": meta["symbol"],
            "last": meta["last"], "n_bars": meta["n"],
            "definition": ("事件=缠论A/C端点连线被close首次穿越(上穿转多/下穿转空);"
                           "所有穿越入样,不预放量过滤;九法四参数(价±0.3%/向±0.1%/量1.5,1.1,0.8/势T-1 MA5,12,72)打分"),
            "boundary": ("九法原文是5min首根K线工具,日线迁移为SELF-DEFINED;"
                         "评分为本模型自建须经样本检验;只登记结构与参数事实,不判买卖点(R1/R5/R6)"),
            "scoring": {
                "gap_bias": GAP_BIAS, "body_bias": BODY_BIAS,
                "align_bias": ALIGN_BIAS, "volume_conf": VOL_CONF,
                "consistency": "sign*(gap_bias+body_bias+align_bias), sign=+1转多/-1转空",
                "total": "consistency+volume_conf, 区间[-4,+4]",
            },
        },
        "baseline": baseline(bars),
    }

    for cname, evs in events.items():
        all_ev = evs["up"] + evs["down"]
        result[cname] = {
            "n": len(all_ev), "n_up": len(evs["up"]), "n_down": len(evs["down"]),
            "all": summary(all_ev),
            "by_dir": {"up": summary(evs["up"]), "down": summary(evs["down"])},
            "by_gap": group_by(all_ev, lambda e: e["jiufa"]["gap"]),
            "by_body": group_by(all_ev, lambda e: e["jiufa"]["body"]),
            "by_vol": group_by(all_ev, lambda e: e["jiufa"]["vol"]),
            "by_align": group_by(all_ev, lambda e: e["jiufa"]["align"]),
            "by_ninegrid": group_by(all_ev, lambda e: e["jiufa"]["gap"] + "·" + e["jiufa"]["body"], min_n=2),
            "by_score": group_by(all_ev, lambda e: (
                "≥3" if e["score"]["total"] >= 3 else
                "2~2.5" if e["score"]["total"] >= 2 else
                "1~1.5" if e["score"]["total"] >= 1 else
                "0" if e["score"]["total"] == 0 else
                "-1~-1.5" if e["score"]["total"] >= -1.5 else "≤-2")),
            "by_consistency": group_by(all_ev, lambda e: (
                "强顺向(≥2)" if e["score"]["consistency"] >= 2 else
                "弱顺向(1)" if e["score"]["consistency"] == 1 else
                "中性(0)" if e["score"]["consistency"] == 0 else
                "逆向(≤-1)")),
            "dedup": {
                mode: {
                    "n": len(dd),
                    "all": summary(dd),
                    "by_consistency": group_by(dd, lambda e: (
                        "强顺向(≥2)" if e["score"]["consistency"] >= 2 else
                        "弱顺向(1)" if e["score"]["consistency"] == 1 else
                        "中性(0)" if e["score"]["consistency"] == 0 else "逆向(≤-1)")),
                    "by_vol": group_by(dd, lambda e: e["jiufa"]["vol"]),
                    "events": sorted(dd, key=lambda e: e["date"]),
                } for mode in ("line", "cool10")
                for dd in [dedup_events(all_ev, mode)]
            },
            "events": sorted(all_ev, key=lambda e: e["date"]),
        }

    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    bb = result["baseline"]["20"]["ALL"]
    print(f"样本 {meta['first']}~{meta['last']} 检验{START}起 | 基准 win20 up {bb['win_up']}% dn {bb['win_dn']}%")
    for cname in events:
        d = result[cname]
        print(f"\n=== {cname}: {d['n']}事件 (转多{d['n_up']}/转空{d['n_down']}) ===")
        for gname in ("by_gap", "by_body", "by_vol", "by_align", "by_score", "by_consistency"):
            print(f"  [{gname}]")
            for k, v in d[gname].items():
                a = v["ALL"]
                print(f"    {k:12s} n={a['n']:3d} win20={str(a['win20']):>5}% win60={str(a['win60']):>5}% "
                      f"avg20={a['avg20']}% 越C={a['exceed_C_pct']}%")
    print(f"\n写出 {OUT}")


if __name__ == "__main__":
    main()
