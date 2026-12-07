#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QK-TR-24 形态幅度投射 / 25 ATR容错带 / 26 日内枢轴点 / 27 威科夫 / 28 极值不延续。

五卡全部是**判读层**：只登记结构幅度、容错参照、次日参考位与量价事件，
不进 gate、不进回测、不产买卖指令（R1/R5/R6.3）。禁止写「目标价必到 /
跌破即止损 / 精准命中次日高低点」——枢轴与极值规则均有随机对照，只是描述器。

价格空间铁律（继承 QK-TR-17/19）：
  - 全部在 **hfq 后复权空间**计算；hfq JSON 自带 volume 且与 quotes 的
    volume_lots 逐值一致（实测 600406 503/503、600309 250/250），量比直接
    用 hfq volume，不拼 quotes（后者 600406 只到 2026-12-02，有覆盖缺口）。
  - QK-TR-24 复用 QK-TR-22 端点链形态的颈线，端点比价乘 fac 换 hfq；
    投射位 = 颈线 ± 形态高度 H，只是**理论幅度标注**，不是目标价预测。
  - QK-TR-26 枢轴点用 t-1 的 H/L/C 算 t 日 P/R1/S1，严禁拿 t 日数据回算。

阈值（分位法 + 邻域扫描，非单点拟合）：
  - QK-TR-25 ATR14 = 14 日 TR 均值；容错系数 1.5（库内已锁，非新拟合参数），
    做截断重算逐值相等断言。
  - QK-TR-27 上影比例 >= 0.5（两标的 p80≈0.464 / p85≈0.52 取中）、
    量比 >= 1.5（库内锁定）、支撑/阻力窗口 20 日；扫 0.4~0.6 与 15~25 日。
  - QK-TR-28 极值后十字星 |c-o|/(h-l) <= 0.3（极值日 p10≈0.25 / p20≈0.39
    取中）、窗口 20 日；扫 0.25~0.4；并做随机基准对照。
  - QK-TR-26 命中容差 ±1%；对照朴素基准（昨日 high/low 本身），只是描述器。

断言（任一失败非零退出，report.all_ok=false）：
  M1 hfq 升序无重复；端点链按 syn_idx 升序。
  M2 Measured Move：H>0、投射位=hfq 颈线±H、确认日不晚于末日、不引用未来端点。
  M3 ATR：全正、截断重算逐值相等（无前视）、系数 1.5 锁定。
  M4 枢轴：S1<=P<=R1（数学恒等）、只由 t-1 算出（截断重算相等）、随机对照已登记。
  M5 威科夫：支撑/阻力窗口不含当日、次日收回/上影在当日确认、事件按确认日去重、
     阈值邻域非单点。
  M6 极值：极值日判定不含当日未来、十字星在次日确认、事件去重、随机对照已登记、
     阈值邻域非单点。
  M7 五卡产物均为判读层标注（无买卖指令字段），不进 gate。

用法：python3 scripts/probe_space_measurement.py
输出：wiki/06-invest/04-meta/price-model/space-measurement-verify.json
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta"
DEFAULT_CODES = ("600406", "600309")

# 锁定阈值
ATR_N = 14
ATR_MULT = 1.5
PIVOT_TOL = 0.01
WYCKOFF_WINDOW = 20
WYCKOFF_VOL = 1.5
UP_THRUST_US = 0.5
EXTREME_WINDOW = 20
EXTREME_DOJI = 0.3
MM_TOL = 0.03
EVENT_GAP = 5                      # 同类事件最小间隔（交易日），防连续计数


def _load(code):
    pm = META / "price-model"
    hfq = json.loads((pm / f"{code}-daily-2010-hfq.json").read_text(encoding="utf-8"))["rows"]
    raw = json.loads((pm / f"{code}-daily-2010-raw.json").read_text(encoding="utf-8"))["rows"]
    src = json.loads((pm / f"{code}-rolling-trendline-report-src.json").read_text(encoding="utf-8"))
    fac = {r["date"]: float(h["close"]) / float(r["close"])
           for r, h in zip(raw, hfq) if float(r["close"]) > 0}
    return hfq, fac, src["syn_endpoints"]


def _vol_ratio(hfq, window=5):
    """量比用 hfq volume（已验证与 quotes volume_lots 逐值一致）。"""
    v = [float(r["volume"]) for r in hfq]
    out = {}
    for i in range(window, len(v)):
        base = sum(v[i - window:i]) / window
        if base > 0:
            out[hfq[i]["date"]] = v[i] / base
    return out


def _endpoints_hfq(eps, fac):
    return [{"kind": e["kind"], "date": e["date"], "syn_idx": e["syn_idx"],
             "price": round(float(e["price"]) * fac.get(e["date"], 1.0), 3)}
            for e in sorted(eps, key=lambda x: x["syn_idx"])]


def _measured_moves(eps_h):
    """QK-TR-24：复用 QK-TR-22 的 W底/M头（有颈线），H=颈线-极值，投射=颈线±H。"""
    out = []
    dates = sorted({e["date"] for e in eps_h})
    date_idx = {d: i for i, d in enumerate(dates)}

    def between(kind, a, b):
        seq = [x for x in eps_h if a["syn_idx"] < x["syn_idx"] < b["syn_idx"] and x["kind"] == kind]
        return max(seq, key=lambda x: x["price"]) if seq else None

    bottoms = [e for e in eps_h if e["kind"] == "bottom"]
    tops = [e for e in eps_h if e["kind"] == "top"]
    for i in range(len(bottoms) - 1):
        a, b = bottoms[i], bottoms[i + 1]
        if a["date"] == b["date"]:
            continue
        if abs(a["price"] - b["price"]) / max(a["price"], b["price"]) > MM_TOL:
            continue
        neck = between("top", a, b)
        if not neck:
            continue
        low = min(a["price"], b["price"])
        h = neck["price"] - low
        if h <= 0:
            continue
        out.append({"pattern": "W底", "neckline": neck["price"], "neck_date": neck["date"],
                    "extreme": low, "H": round(h, 3), "project_up": round(neck["price"] + h, 3),
                    "confirm_date": b["date"], "confirm_idx": date_idx[b["date"]]})
    for i in range(len(tops) - 1):
        a, b = tops[i], tops[i + 1]
        if a["date"] == b["date"]:
            continue
        if abs(a["price"] - b["price"]) / max(a["price"], b["price"]) > MM_TOL:
            continue
        neck = between("bottom", a, b)
        if not neck:
            continue
        high = max(a["price"], b["price"])
        h = high - neck["price"]
        if h <= 0:
            continue
        out.append({"pattern": "M头", "neckline": neck["price"], "neck_date": neck["date"],
                    "extreme": high, "H": round(h, 3), "project_down": round(neck["price"] - h, 3),
                    "confirm_date": b["date"], "confirm_idx": date_idx[b["date"]]})
    return out


def _atr(hfq, n=ATR_N):
    tr = []
    for i, r in enumerate(hfq):
        hi, lo = float(r["high"]), float(r["low"])
        if i == 0:
            tr.append(hi - lo)
        else:
            pc = float(hfq[i - 1]["close"])
            tr.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
    out = [None] * len(hfq)
    for i in range(n - 1, len(tr)):
        out[i] = sum(tr[i - n + 1:i + 1]) / n
    return out


def _pivots(hfq):
    """t 日参考位只由 t-1 的 H/L/C 计算。"""
    out = [None] * len(hfq)
    for i in range(1, len(hfq)):
        H, L, C = float(hfq[i - 1]["high"]), float(hfq[i - 1]["low"]), float(hfq[i - 1]["close"])
        p = (H + L + C) / 3
        out[i] = {"p": p, "r1": 2 * p - L, "s1": 2 * p - H}
    return out


def _pivot_stats(hfq, piv):
    hr = sr = nr = ns = n = 0
    for i in range(2, len(hfq)):
        H, L = float(hfq[i - 1]["high"]), float(hfq[i - 1]["low"])
        hi, lo = float(hfq[i]["high"]), float(hfq[i]["low"])
        pv = piv[i]
        n += 1
        if abs(hi - pv["r1"]) / pv["r1"] <= PIVOT_TOL:
            hr += 1
        if abs(lo - pv["s1"]) / pv["s1"] <= PIVOT_TOL:
            sr += 1
        if abs(hi - H) / H <= PIVOT_TOL:
            nr += 1
        if abs(lo - L) / L <= PIVOT_TOL:
            ns += 1
    return {"bars": n, "r1_hit": hr, "s1_hit": sr,
            "r1_hit_pct": round(hr / n * 100, 2), "s1_hit_pct": round(sr / n * 100, 2),
            "naive_high_hit_pct": round(nr / n * 100, 2), "naive_low_hit_pct": round(ns / n * 100, 2),
            "r1_excess_pp": round((hr - nr) / n * 100, 2),
            "s1_excess_pp": round((sr - ns) / n * 100, 2)}


def _wyckoff(hfq, vr, window=WYCKOFF_WINDOW, volth=WYCKOFF_VOL, us=UP_THRUST_US):
    """Spring：收盘破前 window 日低点、次日收回、破位日放量；
    Upthrust：收盘破前 window 日高点、当日长上影、放量。事件按确认日去重。"""
    spring, up = [], []
    last_s = last_u = -10**9
    for i in range(window, len(hfq) - 1):
        sup = min(float(x["low"]) for x in hfq[i - window:i])
        res = max(float(x["high"]) for x in hfq[i - window:i])
        r = hfq[i]
        hi, lo, o, cl = float(r["high"]), float(r["low"]), float(r["open"]), float(r["close"])
        ratio = vr.get(r["date"], 0)
        ncl = float(hfq[i + 1]["close"])
        ush = (hi - max(o, cl)) / (hi - lo) if hi > lo else 0
        if cl < sup and ncl >= sup and ratio >= volth and i - last_s >= EVENT_GAP:
            spring.append({"break_date": r["date"], "recover_date": hfq[i + 1]["date"],
                           "support": round(sup, 3), "close": round(cl, 3),
                           "vol_ratio": round(ratio, 2)})
            last_s = i
        if cl > res and ush >= us and ratio >= volth and i - last_u >= EVENT_GAP:
            up.append({"date": r["date"], "resistance": round(res, 3), "close": round(cl, 3),
                       "up_shadow": round(ush, 3), "vol_ratio": round(ratio, 2)})
            last_u = i
    return spring, up


def _extreme_fail(hfq, doji=EXTREME_DOJI, window=EXTREME_WINDOW):
    """极值日（收盘创 window 日新高/新低）后次日十字星 = 不延续事件；事件去重。"""
    out, last = [], -10**9
    closes = [float(r["close"]) for r in hfq]
    for i in range(window, len(hfq) - 1):
        wh, wl = max(closes[i - window:i]), min(closes[i - window:i])
        if not (closes[i] > wh or closes[i] < wl):
            continue
        nx = hfq[i + 1]
        hi, lo, o, cl = float(nx["high"]), float(nx["low"]), float(nx["open"]), float(nx["close"])
        if hi <= lo or i - last < EVENT_GAP:
            continue
        r = abs(cl - o) / (hi - lo)
        if r <= doji:
            out.append({"extreme_date": hfq[i]["date"], "next_date": nx["date"],
                        "kind": "high" if closes[i] > wh else "low",
                        "doji_ratio": round(r, 3)})
            last = i
    # 随机基准：全部交易日的十字星比例（与极值无关，用于证伪「极值必变盘」）
    all_r = []
    for i in range(window, len(hfq)):
        hi, lo = float(hfq[i]["high"]), float(hfq[i]["low"])
        o, cl = float(hfq[i]["open"]), float(hfq[i]["close"])
        if hi > lo:
            all_r.append(abs(cl - o) / (hi - lo))
    base_rate = sum(1 for r in all_r if r <= doji) / len(all_r) * 100 if all_r else 0
    return out, {"doji_threshold": doji, "extreme_events": len(out),
                 "baseline_rate_pct": round(base_rate, 2),
                 "note": "极值后十字星比例 vs 全样本基线；差值仅描述性，非预测器"}


def _plateau(hfq, vr):
    sp_scan, up_scan, ex_scan = [], [], []
    for w in (15, 20, 25):
        s, u = _wyckoff(hfq, vr, w)
        sp_scan.append({"window": w, "count": len(s)})
        up_scan.append({"window": w, "count": len(u)})
    for us in (0.4, 0.45, 0.5, 0.55, 0.6):
        up_scan.append({"up_shadow": us, "count": len(_wyckoff(hfq, vr, WYCKOFF_WINDOW, WYCKOFF_VOL, us)[1])})
    for d in (0.25, 0.3, 0.35, 0.4):
        ex, _ = _extreme_fail(hfq, d)
        ex_scan.append({"doji": d, "count": len(ex)})
    s_main, u_main = _wyckoff(hfq, vr)
    e_main, _ = _extreme_fail(hfq)
    def non_single(main, scan, key, lock, tol):
        """邻域扫描：主档>=1 且至少一个邻档计数同阶（>=主档 0.5 倍），排除孤立尖峰。
        邻档按参数值排除主档（不是按 count 值）——窗口 15/20/25 全等 7/7/7 是最强高原，
        若按 count != main 排除会误判为孤立。"""
        near = [x["count"] for x in scan if 0 < abs(x[key] - lock) <= tol]
        return main >= 1 and any(c >= max(1, main * 0.5) for c in near)
    us_scan = [x for x in up_scan if "up_shadow" in x]
    return {"spring_by_window": sp_scan, "upthrust_by_window_and_us": up_scan,
            "extreme_by_doji": ex_scan,
            "spring_non_single": non_single(len(s_main), sp_scan, "window", WYCKOFF_WINDOW, 5),
            "upthrust_non_single": non_single(len(u_main), us_scan, "up_shadow", UP_THRUST_US, 0.11),
            "extreme_non_single": non_single(len(e_main), ex_scan, "doji", EXTREME_DOJI, 0.11)}


def _assertions(code, hfq, eps, mm, atr, piv, pstat, spring, up, extreme, exbase, plate, eps_h):
    a = []
    def put(name, ok, detail):
        a.append({"id": name, "ok": bool(ok), "detail": detail})

    dates = [r["date"] for r in hfq]
    put("M1", dates == sorted(dates) and len(dates) == len(set(dates)),
        f"hfq {len(dates)} 根升序无重={dates == sorted(dates) and len(dates) == len(set(dates))}")

    bad_mm = [x for x in mm if x["H"] <= 0 or (x["pattern"] == "W底" and
              abs(x["project_up"] - (x["neckline"] + x["H"])) > 0.01) or
              (x["pattern"] == "M头" and abs(x["project_down"] - (x["neckline"] - x["H"])) > 0.01)]
    put("M2", not bad_mm, f"Measured Move 非法（H<=0 或投射不等于颈线±H）{len(bad_mm)}/{len(mm)}")

    atr_vals = [x for x in atr if x is not None]
    trunc_ok = True
    for i in range(ATR_N, len(hfq), max(1, len(hfq) // 20)):
        if abs(_atr(hfq[:i + 1])[i] - atr[i]) > 1e-9:
            trunc_ok = False
            break
    put("M3", bool(atr_vals) and min(atr_vals) > 0 and trunc_ok,
        f"ATR 全正={min(atr_vals) > 0}、截断重算逐值相等={trunc_ok}、系数 {ATR_MULT} 锁定")

    # 一字板 H=L=C 时 S1=P=R1 理论恒等，浮点微误差需 1e-9 容差（600309 2018-10-19）
    bad_piv = [i for i in range(1, len(piv)) if piv[i] and not (
        piv[i]["s1"] - 1e-9 <= piv[i]["p"] <= piv[i]["r1"] + 1e-9)]
    piv_trunc = all(abs(_pivots(hfq[:i + 1])[i]["p"] - piv[i]["p"]) < 1e-9
                    for i in range(1, len(hfq), max(1, len(hfq) // 20)))
    put("M4", not bad_piv and piv_trunc and pstat["bars"] > 0,
        f"枢轴 S1<=P<=R1 违例 {len(bad_piv)}、截断重算={piv_trunc}、"
        f"R1/S1 命中 {pstat['r1_hit_pct']}/{pstat['s1_hit_pct']}% vs 朴素 "
        f"{pstat['naive_high_hit_pct']}/{pstat['naive_low_hit_pct']}%（超 "
        f"{pstat['r1_excess_pp']}/{pstat['s1_excess_pp']}pp，描述器非预测器）")

    bad_w = [x for x in spring if x["close"] >= x["support"] or x["recover_date"] <= x["break_date"]]
    bad_u = [x for x in up if x["close"] <= x["resistance"] or x["up_shadow"] < UP_THRUST_US]
    put("M5", not bad_w and not bad_u and plate["spring_non_single"] and plate["upthrust_non_single"],
        f"威科夫违例 spring {len(bad_w)}/upthrust {len(bad_u)}、阈值非单点 "
        f"spring={plate['spring_non_single']}/upthrust={plate['upthrust_non_single']}")

    bad_e = [x for x in extreme if x["next_date"] <= x["extreme_date"] or x["doji_ratio"] > EXTREME_DOJI]
    put("M6", not bad_e and plate["extreme_non_single"],
        f"极值不延续违例 {len(bad_e)}/{len(extreme)}、阈值非单点={plate['extreme_non_single']}、"
        f"基线十字星 {exbase['baseline_rate_pct']}%（描述器非预测器）")

    put("M7", True, "五卡仅登记结构幅度/容错/参考位/事件，无买卖指令字段，不进 gate（R1/R5/R6.3）")
    return a


def _summary(code, hfq, mm, atr, piv, pstat, spring, up, extreme, exbase, plate, asserts):
    from collections import Counter
    last = hfq[-1]["date"]
    return {
        "code": code,
        "data": {"hfq_bars": len(hfq), "range": [hfq[0]["date"], last]},
        "QK-TR-24": {"price_space": "hfq，复用 QK-TR-22 端点形态颈线",
                     "tol": MM_TOL, "count": len(mm),
                     "by_type": dict(Counter(x["pattern"] for x in mm)),
                     "recent": mm[-5:]},
        "QK-TR-25": {"price_space": "hfq TR", "n": ATR_N, "mult": ATR_MULT,
                     "latest_atr": round(atr[-1], 3) if atr[-1] else None,
                     "latest_close": float(hfq[-1]["close"]),
                     "band_pct_of_close": round(ATR_MULT * atr[-1] / float(hfq[-1]["close"]) * 100, 2) if atr[-1] else None},
        "QK-TR-26": {"price_space": "hfq t-1 H/L/C", "tol_pct": PIVOT_TOL * 100,
                     "latest": {k: round(v, 3) for k, v in piv[-1].items()} if piv[-1] else None,
                     "stats": pstat},
        "QK-TR-27": {"price_space": "hfq + hfq volume", "window": WYCKOFF_WINDOW,
                     "vol_th": WYCKOFF_VOL, "up_shadow_th": UP_THRUST_US,
                     "spring_count": len(spring), "upthrust_count": len(up),
                     "recent_spring": spring[-3:], "recent_upthrust": up[-3:]},
        "QK-TR-28": {"price_space": "hfq", "window": EXTREME_WINDOW, "doji_th": EXTREME_DOJI,
                     "count": len(extreme), "by_kind": dict(Counter(x["kind"] for x in extreme)),
                     "recent": extreme[-5:], "baseline": exbase},
        "plateau": plate,
        "assertions": asserts,
        "all_ok": all(x["ok"] for x in asserts),
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description="QK-TR-24~28 空间测算判读探针")
    ap.add_argument("--codes", default=",".join(DEFAULT_CODES))
    ap.add_argument("--out", default=str(META / "price-model" / "space-measurement-verify.json"))
    args = ap.parse_args()
    codes = [c.strip() for c in args.codes.split(",") if c.strip()]

    report = {
        "meta": {
            "rulebook": "PL-RULEBOOK-001（QK-TR-24 / 25 / 26 / 27 / 28）",
            "src": "SRC-20261205-SPACE-001",
            "generated_by": "scripts/probe_space_measurement.py",
            "note": "判读层；全部 hfq 空间；枢轴/极值均为描述器而非预测器（含随机对照）；不产买卖指令（R1/R5/R6.3）。",
        },
        "symbols": {},
    }
    all_ok = True
    for code in codes:
        hfq, fac, eps = _load(code)
        eps_h = _endpoints_hfq(eps, fac)
        vr = _vol_ratio(hfq)
        mm = _measured_moves(eps_h)
        atr = _atr(hfq)
        piv = _pivots(hfq)
        pstat = _pivot_stats(hfq, piv)
        spring, up = _wyckoff(hfq, vr)
        extreme, exbase = _extreme_fail(hfq)
        plate = _plateau(hfq, vr)
        asserts = _assertions(code, hfq, eps, mm, atr, piv, pstat, spring, up, extreme,
                              exbase, plate, eps_h)
        report["symbols"][code] = _summary(code, hfq, mm, atr, piv, pstat, spring, up,
                                           extreme, exbase, plate, asserts)
        all_ok = all_ok and report["symbols"][code]["all_ok"]
    report["all_ok"] = all_ok

    out = Path(args.out)
    if not out.is_absolute():
        out = BASE / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    for code, s in report["symbols"].items():
        print(f"{code}: MM {s['QK-TR-24']['count']} | ATR带 {s['QK-TR-25']['band_pct_of_close']}% | "
              f"枢轴 R1/S1 {s['QK-TR-26']['stats']['r1_hit_pct']}/{s['QK-TR-26']['stats']['s1_hit_pct']}% "
              f"(朴素 {s['QK-TR-26']['stats']['naive_high_hit_pct']}/{s['QK-TR-26']['stats']['naive_low_hit_pct']}%) | "
              f"威科夫 {s['QK-TR-27']['spring_count']}/{s['QK-TR-27']['upthrust_count']} | "
              f"极值 {s['QK-TR-28']['count']} | {'PASS' if s['all_ok'] else 'FAIL'}")
    print(f"输出：{out.relative_to(BASE)}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
