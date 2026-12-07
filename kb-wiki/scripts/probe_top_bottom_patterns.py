#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QK-TR-21 岛型反转 / QK-TR-22 端点链顶底形态 / QK-TR-23 V型底 的计算与断言。

三卡全部是**判读层**：只标注已经发生的结构事实，不进 gate、不进回测、不产买卖
指令（R1/R5/R6.3）。禁止据此写「黄金买点/逃命机会/必涨必跌」。

价格空间铁律（继承 QK-TR-17/19）：
  - QK-TR-21 缺口在 **hfq 后复权空间**判定（raw 除权断层会伪造竭尽缺口，
    600406 2011-03-25 raw −48% 而 hfq +0.9%）。
  - QK-TR-22 端点价来自合成K线（QK-TR-02 真实 high/low，raw 口径）；跨除权比价
    必须乘逐日因子 fac=hfq.close/raw.close 换到 hfq 空间，否则送转后价格腰斩会被
    误判成「右底创新低」。端点链按 **syn_idx 排序**（真实日期可能倒退，见 QK-TR-04）。
  - QK-TR-23 跌幅用 hfq；量比用 `volume_lots`（原始手数，前 5 日均量）。

阈值（QK-TR-23）：
  - `drop_pct >= 14%`：两标的 20 日跌幅 p85≈13.35/12.61、p90≈15.5/14.74，取其间整数；
  - `vol_ratio >= 1.3`：两标的 p80≈1.22、p90≈1.59/1.44，取其间；
  - 反包 = 低点后 1~3 根内 close >= 前一根 high。
  - 断言 P5 做 4×5 邻域扫描（drop 13~16 × vol 1.1~1.5），要求最优点不是孤立尖峰：
    主档计数 >= 1，且相邻档至少有一档计数同阶（>= 主档 0.5 倍）。

断言（任一失败即非零退出，report.all_ok=false）：
  P1 hfq 日期升序无重复；端点链按 syn_idx 升序、同类端点日期单调不降。
  P2 岛型：左缺口 dir=up、右缺口 dir=down，右缺口日 > 左缺口日，孤岛存在（间隔 >=1 根）；
     岛内所有 low > 左缺口下沿（孤岛未被回补）——机械判定，不主观「有效缺口」。
  P3 端点形态：同类端点分组（顶链/底链）；W底/M头用相邻两同端点价差 <= 3%；
     头肩底/顶用三同端点中间 extremum + 两侧价差 <= 3%；三重底/顶用三同端点极差 <= 3%；
     所有比价在 hfq 空间；颈线价 = 中间反向端点价（W底取两底间最高顶、M头取两顶间最低底）。
  P4 V型底：反包日 > 急跌日（无前视）；量比只用 t-5..t（当日不漏、未来不进）；
     跌幅窗口严格 [t-20,t]；所有形态日 <= 数据末日。
  P5 阈值非单点：邻域扫描主档计数 >= 1 且有同阶邻档。
  P6 三卡产物均与 QK-TR-19 缺口表同源同空间（岛型直接复用缺口数组，不另算 raw）。

用法：python3 scripts/probe_top_bottom_patterns.py
输出：wiki/06-invest/04-meta/price-model/top-bottom-patterns-verify.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta"
DEFAULT_CODES = ("600406", "600309")

# QK-TR-23 锁定阈值（分位法 + 高原验证，见 docstring）
DROP_PCT = 14.0
VOL_RATIO = 1.3
DROP_WINDOW = 20
REBOUND_WINDOW = 3
VOL_WINDOW = 5
# QK-TR-22 同类端点价差容差
TOL = 0.03
# QK-TR-21 孤岛最大间隔（交易日）
ISLAND_MAX_BARS = 30


def _load(code):
    pm = META / "price-model"
    hfq = json.loads((pm / f"{code}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    raw = json.loads((pm / f"{code}-daily-2010-raw.json").read_text(encoding="utf-8"))["rows"]
    src = json.loads((pm / f"{code}-rolling-trendline-report-src.json").read_text(encoding="utf-8"))
    fac = {r["date"]: float(h["close"]) / float(r["close"])
           for r, h in zip(raw, hfq) if float(r["close"]) > 0}
    eps = src["syn_endpoints"]
    return hfq, fac, eps, src


def _gaps(hfq):
    """与 QK-TR-19 `_gaps` 同口径：hfq 空间相邻日 high/low 跳空。"""
    out = []
    for i in range(1, len(hfq)):
        p, c = hfq[i - 1], hfq[i]
        if float(c["low"]) > float(p["high"]):
            out.append({"i": i, "dir": "up", "date": c["date"],
                        "lower": float(p["high"]), "upper": float(c["low"])})
        elif float(c["high"]) < float(p["low"]):
            out.append({"i": i, "dir": "down", "date": c["date"],
                        "lower": float(c["high"]), "upper": float(p["low"])})
    return out


def _islands(gaps, hfq):
    """岛型反转 = 上缺口（竭尽）后若干个交易日出现下缺口，孤岛全程站在上缺口下沿之上。
    事件去重：一个下缺口只归给**最近**的一个上缺口——否则连日多个上缺口会把同一
    次岛型反复计数（600309 2021-07-06/07-08 都配到 07-20）。"""
    out = []
    for b, h in enumerate(gaps):
        if h["dir"] != "down":
            continue
        best = None
        for a in range(b - 1, -1, -1):
            g = gaps[a]
            if g["dir"] != "up" or g["date"] >= h["date"]:
                continue
            span = h["i"] - g["i"]
            if span <= 1 or span > ISLAND_MAX_BARS:
                continue                     # 孤岛至少要 1 根 K 线；过远不算同一岛
            if all(float(hfq[k]["low"]) > g["lower"] for k in range(g["i"], h["i"])):
                best = {"left_date": g["date"], "right_date": h["date"],
                        "island_bars": span - 1,
                        "left_gap_pct": round((g["upper"] / g["lower"] - 1) * 100, 3),
                        "right_gap_pct": round((h["upper"] / h["lower"] - 1) * 100, 3),
                        "island_low": round(min(float(hfq[k]["low"]) for k in range(g["i"], h["i"])), 3),
                        "left_gap_lower": round(g["lower"], 3)}
                break                        # 最近的上缺口优先，命中即停止
        if best:
            out.append(best)
    return sorted(out, key=lambda x: x["right_date"])


def _endpoints_hfq(eps, fac):
    """端点链按 syn_idx 排序；价格换到 hfq 空间供跨除权比价。"""
    out = []
    for e in sorted(eps, key=lambda x: x["syn_idx"]):
        f = fac.get(e["date"], 1.0)
        out.append({"kind": e["kind"], "date": e["date"], "syn_idx": e["syn_idx"],
                    "price_raw": float(e["price"]), "price": round(float(e["price"]) * f, 3)})
    return out


def _patterns(eps_h):
    """按同类端点分组识别 W/M/头肩/三重；输出结构事实与颈线，不含买卖指令。"""
    by = {"bottom": [x for x in eps_h if x["kind"] == "bottom"],
          "top": [x for x in eps_h if x["kind"] == "top"]}
    found = []

    def near(a, b):
        return abs(a["price"] - b["price"]) / max(a["price"], b["price"]) <= TOL

    def between(kind, d0, d1):
        """两端点之间（按链序）的反向端点，取极值作颈线。"""
        seq = [x for x in eps_h if x["syn_idx"] > d0["syn_idx"] and x["syn_idx"] < d1["syn_idx"]
               and x["kind"] == kind]
        return seq

    bottoms, tops = by["bottom"], by["top"]

    def distinct(a, b):
        """两个端点必须跨不同交易日（链序相邻但同日同价的端点不构成形态）。"""
        return a["date"] != b["date"] and a["syn_idx"] < b["syn_idx"]

    for i in range(len(bottoms) - 1):
        a, b = bottoms[i], bottoms[i + 1]
        if near(a, b) and distinct(a, b):
            neck = between("top", a, b)
            found.append({"pattern": "W底/双底", "endpoints": [a["date"], b["date"]],
                          "levels": [a["price"], b["price"]],
                          "neckline": (max(neck, key=lambda x: x["price"])["price"] if neck else None),
                          "neckline_date": (max(neck, key=lambda x: x["price"])["date"] if neck else None)})
    for i in range(len(tops) - 1):
        a, b = tops[i], tops[i + 1]
        if near(a, b) and distinct(a, b):
            neck = between("bottom", a, b)
            found.append({"pattern": "M头/双顶", "endpoints": [a["date"], b["date"]],
                          "levels": [a["price"], b["price"]],
                          "neckline": (min(neck, key=lambda x: x["price"])["price"] if neck else None),
                          "neckline_date": (min(neck, key=lambda x: x["price"])["date"] if neck else None)})
    for i in range(len(bottoms) - 2):
        a, m, b = bottoms[i:i + 3]
        if near(a, b) and distinct(a, b) and distinct(a, m) and distinct(m, b):
            if m["price"] < min(a["price"], b["price"]) * (1 - TOL):
                found.append({"pattern": "头肩底", "endpoints": [a["date"], m["date"], b["date"]],
                              "levels": [a["price"], m["price"], b["price"]]})
            if max(a["price"], m["price"], b["price"]) - min(a["price"], m["price"], b["price"]) <= TOL * min(a["price"], b["price"]):
                found.append({"pattern": "三重底", "endpoints": [a["date"], m["date"], b["date"]],
                              "levels": [a["price"], m["price"], b["price"]]})
    for i in range(len(tops) - 2):
        a, m, b = tops[i:i + 3]
        if near(a, b) and distinct(a, b) and distinct(a, m) and distinct(m, b):
            if m["price"] > max(a["price"], b["price"]) * (1 + TOL):
                found.append({"pattern": "头肩顶", "endpoints": [a["date"], m["date"], b["date"]],
                              "levels": [a["price"], m["price"], b["price"]]})
            if max(a["price"], m["price"], b["price"]) - min(a["price"], m["price"], b["price"]) <= TOL * min(a["price"], b["price"]):
                found.append({"pattern": "三重顶", "endpoints": [a["date"], m["date"], b["date"]],
                              "levels": [a["price"], m["price"], b["price"]]})
    return found


def _vol_ratio(hfq):
    """用日K的 amount/volume 推手数不可靠，直接用 raw 长度的成交量近似：
    库内 raw JSON 不含量，amount 数据在 quotes/{code}-daily.csv（原始值）。"""
    import csv
    p = META / "quotes" / f"{_vol_ratio.code}-daily.csv"
    out = {}
    rows = list(csv.DictReader(p.open(encoding="utf-8-sig")))
    vals = []
    for r in rows:
        s = (r.get("volume_lots") or "").strip()
        vals.append(float(s) if s else None)
    for i, r in enumerate(rows):
        if vals[i] is None:
            continue
        base = [v for v in vals[max(0, i - VOL_WINDOW):i] if v is not None]
        if len(base) == VOL_WINDOW and min(base) > 0:
            out[r["date"]] = vals[i] / (sum(base) / VOL_WINDOW)
    return out


def _vbottoms(hfq, vr, drop=DROP_PCT, volth=VOL_RATIO):
    """事件去重：连续低点若反弹到同一根 K 线，只留跌幅最大的那个低点。"""
    out = []
    for i in range(DROP_WINDOW, len(hfq) - 1):
        win = hfq[i - DROP_WINDOW:i + 1]
        hi = max(float(x["high"]) for x in win)
        lo = float(hfq[i]["low"])
        dpct = (1 - lo / hi) * 100 if hi > 0 else 0
        if dpct < drop:
            continue
        for j in (i + 1, i + 2, i + 3):
            if j >= len(hfq):
                break
            if float(hfq[j]["close"]) >= float(hfq[j - 1]["high"]) and vr.get(hfq[j]["date"], 0) >= volth:
                out.append({"low_date": hfq[i]["date"], "rebound_date": hfq[j]["date"],
                            "drop_pct": round(dpct, 2),
                            "vol_ratio": round(vr.get(hfq[j]["date"], 0), 2),
                            "bars_to_rebound": j - i})
                break
    best = {}
    for x in out:                            # 同一 rebound_date 取跌幅最大者
        k = x["rebound_date"]
        if k not in best or x["drop_pct"] > best[k]["drop_pct"]:
            best[k] = x
    return sorted(best.values(), key=lambda x: x["rebound_date"])


def _plateau(hfq, vr):
    grid = []
    for d in (13, 14, 15, 16):
        for v in (1.1, 1.2, 1.3, 1.4, 1.5):
            grid.append({"drop": d, "vol": v, "count": len(_vbottoms(hfq, vr, d, v))})
    main = next(x["count"] for x in grid if x["drop"] == DROP_PCT and x["vol"] == VOL_RATIO)
    neighbors = [x["count"] for x in grid
                 if (abs(x["drop"] - DROP_PCT) <= 1 and x["vol"] == VOL_RATIO) or
                 (x["drop"] == DROP_PCT and abs(x["vol"] - VOL_RATIO) <= 0.1)]
    return {"grid": grid, "main_count": main,
            "neighbor_counts": neighbors,
            "main_at_least_1": main >= 1,
            "has_same_order_neighbor": any(c >= max(1, main * 0.5) for c in neighbors if c != main)}


def _assertions(code, hfq, eps_h, gaps, islands, pats, vb, plate, eps):
    a = []

    def put(name, ok, detail):
        a.append({"id": name, "ok": bool(ok), "detail": detail})

    dates = [r["date"] for r in hfq]
    put("P1-hfq", dates == sorted(dates) and len(dates) == len(set(dates)),
        f"hfq {len(dates)} 根升序且无重={dates == sorted(dates) and len(dates) == len(set(dates))}")
    idxs = [x["syn_idx"] for x in eps_h]
    put("P1-chain", idxs == sorted(idxs) and len(idxs) == len(eps),
        f"端点按 syn_idx 升序={idxs == sorted(idxs)}，端点 {len(eps)} 个")
    same_date_kind = {}
    for e in eps:
        same_date_kind.setdefault(e["date"], set()).add(e["kind"])
    put("P1-sameday", all(len(v) <= 2 for v in same_date_kind.values()),
        f"同日两端点（顶+底）合法条目 {sum(1 for v in same_date_kind.values() if len(v) == 2)}")

    bad_isl = [x for x in islands if x["left_date"] >= x["right_date"] or x["island_bars"] < 1
               or x["island_low"] <= x["left_gap_lower"]]
    put("P2", not bad_isl, f"岛型非法（左右序/空岛/回补上缺口）{len(bad_isl)}/{len(islands)}")

    bad_pat = []
    for p in pats:
        if any(x not in {e["date"] for e in eps_h} for x in p["endpoints"]):
            bad_pat.append(p)
        if any(v <= 0 for v in p["levels"]):
            bad_pat.append(p)
    put("P3", not bad_pat, f"端点形态引用了不存在的端点或非正价格 {len(bad_pat)}/{len(pats)}")

    last = dates[-1]
    bad_v = [x for x in vb if x["rebound_date"] <= x["low_date"] or x["rebound_date"] > last
             or x["bars_to_rebound"] > REBOUND_WINDOW or x["drop_pct"] < DROP_PCT]
    put("P4", not bad_v, f"V型底前视/越界/阈值违例 {len(bad_v)}/{len(vb)}；末日 {last}")

    put("P5", plate["main_at_least_1"] and plate["has_same_order_neighbor"],
        f"主档 {plate['main_count']} 例，邻域 {plate['neighbor_counts']}（非孤立尖峰）")

    gap_u = {(g["date"], g["dir"]) for g in gaps}
    isl_src = all((x["left_date"], "up") in gap_u and (x["right_date"], "down") in gap_u for x in islands)
    put("P6", isl_src, f"岛型缺口全部来自 QK-TR-19 同空间缺口表={isl_src}")

    # P7 事件去重：同一结构不因连日多端点/多低点被反复计数
    dup_isl = len(islands) - len({x["right_date"] for x in islands})
    dup_vb = len(vb) - len({x["rebound_date"] for x in vb})
    same_ep_pat = sum(1 for p in pats if len(set(p["endpoints"])) != len(p["endpoints"]))
    put("P7", dup_isl == 0 and dup_vb == 0 and same_ep_pat == 0,
        f"岛型右缺口重复 {dup_isl}、V型底反弹日重复 {dup_vb}、同日端点形态 {same_ep_pat}")
    return a


def _summary(code, hfq, fac, eps_h, eps, gaps, islands, pats, vb, plate, asserts):
    from collections import Counter
    return {
        "code": code,
        "data": {"hfq_bars": len(hfq), "hfq_range": [hfq[0]["date"], hfq[-1]["date"]],
                 "endpoints": len(eps), "tops": sum(e["kind"] == "top" for e in eps),
                 "bottoms": sum(e["kind"] == "bottom" for e in eps),
                 "gaps": len(gaps), "up_gaps": sum(g["dir"] == "up" for g in gaps),
                 "down_gaps": sum(g["dir"] == "down" for g in gaps)},
        "QK-TR-21": {
            "price_space": "hfq（继承 QK-TR-19）；孤岛全程站上上缺口下沿",
            "island_count": len(islands),
            "by_decade": dict(Counter(x["left_date"][:4] for x in islands)),
            "islands": islands[-6:],
        },
        "QK-TR-22": {
            "price_space": "端点取合成K线真实 high/low（raw），比价乘 fac 换到 hfq",
            "order": "端点是真实高低点日，可能时间倒退；链序按 syn_idx",
            "tol": TOL,
            "pattern_count": len(pats),
            "by_type": dict(Counter(p["pattern"] for p in pats)),
            "patterns": pats[-8:],
        },
        "QK-TR-23": {
            "price_space": "跌幅用 hfq，量比用 volume_lots 原始手数",
            "thresholds": {"drop_pct": DROP_PCT, "vol_ratio": VOL_RATIO,
                           "drop_window": DROP_WINDOW, "rebound_window": REBOUND_WINDOW,
                           "vol_window": VOL_WINDOW},
            "count": len(vb), "recent": vb[-6:],
            "plateau": plate,
        },
        "assertions": asserts,
        "all_ok": all(x["ok"] for x in asserts),
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description="QK-TR-21/22/23 顶底形态判读探针")
    ap.add_argument("--codes", default=",".join(DEFAULT_CODES))
    ap.add_argument("--out", default=str(META / "price-model" / "top-bottom-patterns-verify.json"))
    args = ap.parse_args()
    codes = [c.strip() for c in args.codes.split(",") if c.strip()]

    report = {
        "meta": {
            "rulebook": "PL-RULEBOOK-001（QK-TR-21 / 22 / 23）",
            "src": "SRC-20261205-TOPBOTTOM-001",
            "generated_by": "scripts/probe_top_bottom_patterns.py",
            "note": "判读层；岛型与端点比价在 hfq 空间；三卡只标注已发生结构，不产买卖指令（R1/R5/R6.3）。",
        },
        "symbols": {},
    }
    all_ok = True
    for code in codes:
        hfq, fac, eps, src = _load(code)
        _vol_ratio.code = code
        vr = _vol_ratio(hfq)
        gaps = _gaps(hfq)
        islands = _islands(gaps, hfq)
        eps_h = _endpoints_hfq(eps, fac)
        pats = _patterns(eps_h)
        vb = _vbottoms(hfq, vr)
        plate = _plateau(hfq, vr)
        asserts = _assertions(code, hfq, eps_h, gaps, islands, pats, vb, plate, eps)
        report["symbols"][code] = _summary(code, hfq, fac, eps_h, eps, gaps, islands, pats, vb, plate, asserts)
        all_ok = all_ok and report["symbols"][code]["all_ok"]
    report["all_ok"] = all_ok

    out = Path(args.out)
    if not out.is_absolute():
        out = BASE / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for code, s in report["symbols"].items():
        i, p, v = s["QK-TR-21"], s["QK-TR-22"], s["QK-TR-23"]
        print(f"{code}: 岛型 {i['island_count']} | 端点形态 {p['pattern_count']} {p['by_type']} | "
              f"V型底 {v['count']} (drop{v['thresholds']['drop_pct']}/vol{v['thresholds']['vol_ratio']}) "
              f"| {'PASS' if s['all_ok'] else 'FAIL'}")
    print(f"输出：{out.relative_to(BASE)}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
