#!/usr/bin/env python3
"""双向趋势线突破/跌破 + 放量 = 转择点？无前视检验（2024起）。

用户完整口径：
- 转多：最近两个高点（open/close 局部高点，不用K线high）依次降低 → 连线=下降趋势线；
       收盘放量突破该线 → 下跌转上涨的转择点
- 转空：最近两个低点（open/close 局部低点，不用K线low）依次抬高 → 连线=上升趋势线；
       收盘放量跌破该线 → 上涨转下跌的转择点
- MA 判断方向（用户："MA可以判断方向，九法根据日线判断转择"）

无前视：
- pivot 需右侧 k 天确认，只用 confirm<=t 的点
- 量比用 t 之前 volwin 日均量（不含当日）
- 突破/跌破用当日 close 首次穿越外推线
- 未来收益只用于检验（sret 按方向取符号：转多取ret、转空取-ret，win=sret>0）
"""
import json
import pathlib
import statistics as st
from collections import defaultdict

SRC = pathlib.Path("wiki/06-invest/04-meta/price-model/600309-daily-full.json")
OUT = pathlib.Path("wiki/06-invest/04-meta/price-model/trendline-breakout.json")
START = "2024-01-01"
HORIZONS = (5, 10, 20, 40, 60)


def load():
    d = json.loads(SRC.read_text(encoding="utf-8"))
    return d["meta"], d["rows"]


def ma(rows, win, field="close"):
    out = [None] * len(rows)
    for i in range(win - 1, len(rows)):
        out[i] = st.mean(rows[j][field] for j in range(i - win + 1, i + 1))
    return out


def pivots(rows, k, field, kind):
    """kind='high'/'low'。用 open/close 定义局部极值（不用 K 线 high/low）。confirm=idx+k。"""
    out = []
    p = [r[field] for r in rows]
    for i in range(k, len(rows) - k):
        win = p[i - k:i + k + 1]
        if kind == "high" and p[i] == max(win) and p[i] > max(p[i - k:i] + p[i + 1:i + k + 1]):
            out.append({"i": i, "date": rows[i]["date"], "price": p[i], "confirm": i + k})
        elif kind == "low" and p[i] == min(win) and p[i] < min(p[i - k:i] + p[i + 1:i + k + 1]):
            out.append({"i": i, "date": rows[i]["date"], "price": p[i], "confirm": i + k})
    return out


def line_value(p1, p2, i1, i2, i):
    slope = (p2 - p1) / (i2 - i1)
    return p2 + slope * (i - i2), slope


def detect(rows, ma5, ma20, k=5, field="close", mult=1.5, volwin=20, maxgap=60, direction="up"):
    """direction='up'(突破下降线转多) / 'down'(跌破上升线转空)。"""
    kind = "high" if direction == "up" else "low"
    pv = pivots(rows, k, field, kind)
    n = len(rows)
    sigs = []
    for t in range(1, n):
        dt = rows[t]["date"]
        if dt < START:
            continue
        conf = [h for h in pv if h["confirm"] <= t and h["i"] < t]
        if len(conf) < 2:
            continue
        h1, h2 = conf[-2], conf[-1]
        if direction == "up" and not (h2["price"] < h1["price"]):   # 高点依次降低
            continue
        if direction == "down" and not (h2["price"] > h1["price"]):  # 低点依次抬高
            continue
        if h2["i"] - h1["i"] > maxgap:
            continue
        line_t, slope = line_value(h1["price"], h2["price"], h1["i"], h2["i"], t)
        line_prev, _ = line_value(h1["price"], h2["price"], h1["i"], h2["i"], t - 1)
        c, cp = rows[t]["close"], rows[t - 1]["close"]
        if direction == "up":
            crossed = c > line_t and cp <= line_prev
        else:
            crossed = c < line_t and cp >= line_prev
        if not crossed:
            continue
        if t < volwin:
            continue
        vma = st.mean(rows[j]["volume"] for j in range(t - volwin, t))
        vr = rows[t]["volume"] / vma if vma > 0 else 0
        mdir = "多" if (ma5[t] and ma20[t] and ma5[t] > ma20[t]) else "空"
        sign = 1 if direction == "up" else -1
        sig = {
            "date": dt, "t": t, "dir": direction, "close": round(c, 3),
            "p1": f'{h1["date"]}@{h1["price"]:.2f}', "p2": f'{h2["date"]}@{h2["price"]:.2f}',
            "p2_price": round(h2["price"], 3),
            "slope": round(slope, 4), "gap": h2["i"] - h1["i"],
            "line_val": round(line_t, 3),
            "cross_pct": round(sign * 100 * (c / line_t - 1), 2),
            "vol_ratio": round(vr, 2), "volume_ok": bool(vr > mult),
            "ma_dir": mdir, "year": dt[:4],
        }
        for H in HORIZONS:
            r = 100 * (rows[t + H]["close"] / c - 1) if t + H < n else None
            sig[f"ret{H}"] = round(r, 2) if r is not None else None
            sig[f"sret{H}"] = round(sign * r, 2) if r is not None else None  # 方向调整后
        fut = rows[t + 1:t + 21]
        if fut:
            if direction == "up":
                sig["exceed_p2"] = bool(max(x["close"] for x in fut) > h2["price"])
                sig["best20"] = round(100 * (max(x["close"] for x in fut) / c - 1), 2)
            else:
                sig["exceed_p2"] = bool(min(x["close"] for x in fut) < h2["price"])
                sig["best20"] = round(-100 * (min(x["close"] for x in fut) / c - 1), 2)
        sigs.append(sig)
    return sigs


def baseline(rows):
    """无脑基准：永远看涨 win_up / 永远看跌 win_dn（按 H、分年）。"""
    n = len(rows)
    acc = defaultdict(lambda: defaultdict(list))
    for t in range(1, n):
        if rows[t]["date"] < START:
            continue
        y = rows[t]["date"][:4]
        for H in HORIZONS:
            if t + H < n:
                r = 100 * (rows[t + H]["close"] / rows[t]["close"] - 1)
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
        ex = [s["exceed_p2"] for s in ss if "exceed_p2" in s]
        rec["exceed_p2_pct"] = round(100 * sum(ex) / len(ex), 1) if ex else None
        out[y] = rec
    return out


def main():
    meta, rows = load()
    ma5, ma20 = ma(rows, 5), ma(rows, 20)
    base = baseline(rows)

    up = detect(rows, ma5, ma20, k=5, field="close", mult=1.5, direction="up")
    dn = detect(rows, ma5, ma20, k=5, field="close", mult=1.5, direction="down")

    result = {
        "meta": {**meta, "start": START,
                 "primary": {"field": "close", "k": 5, "mult": 1.5, "volwin": 20, "maxgap": 60},
                 "definition": "转多=最近两高点(open/close,非high)依次降低连线,收盘放量突破;转空=最近两低点(open/close,非low)依次抬高连线,收盘放量跌破。sret按方向取符号,win=方向判对比例"},
        "baseline": base,
        "signals": {"up": up, "down": dn},
        "primary": {
            "转多_放量": agg(up, lambda s: s["volume_ok"]),
            "转多_未放量": agg(up, lambda s: not s["volume_ok"]),
            "转多_全部": agg(up, lambda s: True),
            "转空_放量": agg(dn, lambda s: s["volume_ok"]),
            "转空_未放量": agg(dn, lambda s: not s["volume_ok"]),
            "转空_全部": agg(dn, lambda s: True),
        },
    }

    # 参数敏感性 + 合并样本（field×k×direction，按 date+dir+是否放量 去重）
    sens = {}
    merged = {}
    for field in ("close", "open"):
        for k in (3, 5, 8):
            for direction in ("up", "down"):
                sg = detect(rows, ma5, ma20, k=k, field=field, mult=1.5, direction=direction)
                av = agg(sg, lambda s: s["volume_ok"])["ALL"]
                sens[f"{field}_k{k}_{direction}"] = {
                    "total": len(sg), "vol_n": av["n"], "win20": av["win20"],
                    "win60": av["win60"], "avg20": av["avg20"],
                }
                for s in sg:
                    key = (s["date"], s["dir"], s["volume_ok"])
                    if key not in merged:
                        merged[key] = s
    mlist = list(merged.values())
    result["sensitivity"] = sens
    result["merged"] = {
        "n_events": len({(s["date"], s["dir"]) for s in mlist}),
        "放量": agg(mlist, lambda s: s["volume_ok"]),
        "未放量": agg(mlist, lambda s: not s["volume_ok"]),
        "全部": agg(mlist, lambda s: True),
        "放量_转多": agg(mlist, lambda s: s["volume_ok"] and s["dir"] == "up"),
        "放量_转空": agg(mlist, lambda s: s["volume_ok"] and s["dir"] == "down"),
        "note": "field(open/close)×k(3/5/8)×双向 突破信号按(date,dir,是否放量)去重合并，扩大样本判断放量增量",
    }

    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"样本 {meta['first']}~{meta['last']}, 检验期{START}起")
    print(f"基准(日线): win_up20={base['20']['ALL']['win_up']}% win_dn20={base['20']['ALL']['win_dn']}% "
          f"| 24 {base['20']['2024']['win_up']}/{base['20']['2024']['win_dn']}% "
          f"25 {base['20']['2025']['win_up']}/{base['20']['2025']['win_dn']}% "
          f"26 {base['20']['2026']['win_up']}/{base['20']['2026']['win_dn']}%")
    for gname in ("转多_放量", "转多_未放量", "转多_全部", "转空_放量", "转空_未放量", "转空_全部"):
        g = result["primary"][gname]
        print(f"\n[{gname}]")
        for y, r in g.items():
            if r["n"] == 0 and y != "ALL":
                continue
            print(f"  {y}: n={r['n']:2d} win20={r['win20']}% win60={r['win60']}% "
                  f"avg20={r['avg20']}% 越p2={r['exceed_p2_pct']}%")
    print("\n--- 合并样本(扩大n) ---")
    for gname in ("放量", "未放量", "全部", "放量_转多", "放量_转空"):
        r = result["merged"][gname]["ALL"]
        print(f"  {gname}: n={r['n']} win20={r['win20']}% win60={r['win60']}% "
              f"avg20={r['avg20']}% 越p2={r['exceed_p2_pct']}%")
    print("\n--- 参数敏感性(放量信号 win20 / win60) ---")
    for k, v in sens.items():
        print(f"  {k:14s} 突破{v['total']:2d} 放量{v['vol_n']:2d} win20={v['win20']}% win60={v['win60']}%")
    print(f"\n写出 {OUT}")
    print("\n=== 转多放量明细(k5 close) ===")
    for s in [x for x in up if x["volume_ok"]]:
        print(f"  {s['date']} 收{s['close']:6.2f} 破{s['cross_pct']:+5.2f}% 量比{s['vol_ratio']:4.2f} "
              f"MA{s['ma_dir']} ret20={str(s['ret20']):>6}% ret60={str(s['ret60']):>6}% 越p2={s['exceed_p2']}")
    print("\n=== 转空放量明细(k5 close) ===")
    for s in [x for x in dn if x["volume_ok"]]:
        print(f"  {s['date']} 收{s['close']:6.2f} 破{s['cross_pct']:+5.2f}% 量比{s['vol_ratio']:4.2f} "
              f"MA{s['ma_dir']} ret20={str(s['ret20']):>6}% ret60={str(s['ret60']):>6}% 越p2={s['exceed_p2']}")


if __name__ == "__main__":
    main()
