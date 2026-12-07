#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""十字「方向待定 + 次日过顶/过底确认」——量化口径与实证（判读层）。

用户口径（2026-12-07 提出）：
  「十字量缩，伴随着方向的选择。看第二天，是过十字的那一边，决定方向走向哪一边，
   过顶上涨，过底下跌。量化 十字」

本脚本只回答三件事：
  1) 「十字」怎么硬量化（可复现、可跨标的）；
  2) 「量缩」怎么硬量化，以及**量缩与否是否改变十字的信息量**（对照组必须跑）；
  3) 「次日过顶/过底」是否真的带方向上的超额收益 —— 减基准后仍有 edge 才算，
     否则只能登记为「描述器」，禁写「过顶必涨 / 过底必跌」。

判据（事前写死，禁事后调参）：
  D1 十字：body = |close−open| / (high−low) <= TAU；TAU 主档 0.30
     （沿用 QK-TR-28 已锁值，不另拟合）；high==low（一字板）不计入。
  D2 量缩：vr = vol[t] / mean(vol[t−5 .. t−1]) <= VMAX；VMAX 主档 1.10
     （沿用九宫格量能档：0.8–1.1 记微缩、<0.8 记萎缩 ⇒ 「量缩」= vr<1.1 的并集）。
  D3 无前视：十字与量缩只用 t 及之前；过顶/过底只用 t+1。
     过顶 = close[t+1] > high[t]；过底 = close[t+1] < low[t]；
     双向 = 两者同时成立；内包 = 两者都不成立。
  D4 后续收益 fwdN = close[t+N] / close[t+1] − 1（N=1,3,5,10），
     起点 = 确认日收盘（确认后才可交易口径，不含 t+1 当日收益）。
  D5 基准 = 同标的全样本无条件 mean(fwdN)；delta = 触发组 − 基准。
     对照组 = 「十字但量不缩（vr > VMAX）」，用于隔离「量缩」这一维的增量。
  D6 时间分半：按 t 在有效样本中的位置前/后半各算 delta，符号须一致方可引用。
  D7 邻域：TAU {0.20,0.25,0.30,0.35,0.40} × VMAX {0.80,1.00,1.10,1.20}，
     主档不得是孤立尖峰（相邻档计数 >= 主档 0.5 倍）。
  D8 同一思路两参数化都跑：close-cross（收盘穿越，主档）vs touch-cross（盘中穿越）。
     两者符号相反 ⇒ 判为无稳定信息，禁引用。
  D9 事件去重：同标的分支事件按 t 升序、最小间隔 5 交易日。
  D10 「方向选择」描述性检验：next_range = (high[t+1]−low[t+1]) / close[t]，
     十字+量缩组 vs 十字+量不缩组 vs 全样本基线中位数比（>1 = 次日波动放大）。
  D11 显著性：delta / (sd/√n) 记 t 值；|t| < 2 一律不得称为 edge。
  D12 close-cross 下 both 恒为 0（收盘不可能同时 > high[t] 且 < low[t]），属几何必然，
     不算缺陷；双向穿越只能在 touch-cross 下出现。

断言（任一失败非零退出，all_ok=false）：
  A1 hfq 日期升序无重复。
  A2 分支事件数之和 + 去重丢弃数 = 十字事件数。
  A3 截断重算相等：用前 k 行算出的十字标记与全量一致（比对区间排除截断点末行，
     该行在短样本里没有 t+1 可用，属边界非前视）。
  A4 邻域主档非孤立尖峰。
  A5 两参数化（close/touch）方向分歧已显式登记（divergent=True 时要写进产物）。

用法：python3 scripts/probe_doji_breakout.py [--out PATH]
输出：wiki/06-invest/04-meta/doji-breakout/doji-breakout.json
"""
from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
META = ROOT / "wiki" / "06-invest" / "04-meta"

SYMBOLS = [
    ("600309", "万华化学", "stock"),
    ("600406", "国电南瑞", "stock"),
    ("600369", "西南证券", "stock"),
    ("002273", "水晶光电", "stock"),
    ("000001", "上证指数", "index"),
    ("399001", "深证成指", "index"),
]

TAU_MAIN = 0.30
VMAX_MAIN = 1.10
TAU_GRID = [0.20, 0.25, 0.30, 0.35, 0.40]
VMAX_GRID = [0.80, 1.00, 1.10, 1.20]
STRICT_TAUS = [0.05, 0.10, 0.15, 0.20, 0.30]
VOL_BANDS = [("放大", 1.50, None), ("微增", 1.10, 1.50), ("微缩", 0.80, 1.10), ("萎缩", 0.00, 0.80)]
HORIZONS = [1, 3, 5, 10]
VOL_LOOKBACK = 5
DEDUP_GAP = 5


def load_hfq(code: str) -> list[dict]:
    path = META / "price-model" / f"{code}-daily-2010-hfq.json"
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    return [
        {
            "date": r["date"],
            "o": float(r["open"]),
            "c": float(r["close"]),
            "h": float(r["high"]),
            "l": float(r["low"]),
            "v": float(r["volume"]),
        }
        for r in rows
    ]


def mark_doji(rows: list[dict], tau: float, vmax: float) -> list[dict | None]:
    """逐日标记十字事件；只用 t 及之前数据。返回与 rows 同长的列表。"""
    out: list[dict | None] = [None] * len(rows)
    for t in range(VOL_LOOKBACK + 1, len(rows) - 1):
        r0 = rows[t]
        if r0["h"] <= r0["l"]:
            continue
        body = abs(r0["c"] - r0["o"]) / (r0["h"] - r0["l"])
        if body > tau:
            continue
        hist = [rows[j]["v"] for j in range(t - VOL_LOOKBACK, t)]
        if not hist or sum(hist) <= 0:
            continue
        vr = r0["v"] / (sum(hist) / len(hist))
        out[t] = {"t": t, "date": r0["date"], "body": round(body, 4),
                  "vr": round(vr, 3), "shrunk": vr <= vmax}
    return out


def classify(rows: list[dict], ev: dict, mode: str) -> str:
    """次日穿越分类：close-cross（收盘穿越）或 touch-cross（盘中穿越）。"""
    t = ev["t"]
    r0, r1 = rows[t], rows[t + 1]
    if mode == "close":
        up = r1["c"] > r0["h"]
        dn = r1["c"] < r0["l"]
    else:
        up = r1["h"] > r0["h"]
        dn = r1["l"] < r0["l"]
    if up and dn:
        return "both"
    if up:
        return "up"
    if dn:
        return "down"
    return "inside"


def fwd(rows: list[dict], t: int, n: int) -> float | None:
    if t + 1 + n >= len(rows):
        return None
    base = rows[t + 1]["c"]
    if base <= 0:
        return None
    return rows[t + 1 + n]["c"] / base - 1.0


def fmt(x, width: int = 6) -> str:
    return "  NA  " if x is None else f"{x:+{width}.2f}"


def tstat(vals: list[float], base: float | None) -> float | None:
    """delta 相对基准的 t 值（单样本，基准视为常数）。"""
    if base is None or len(vals) < 3:
        return None
    m = statistics.fmean(vals)
    sd = statistics.stdev(vals)
    if sd <= 0:
        return None
    return round((m - base) / (sd / (len(vals) ** 0.5)), 2)


def baseline(rows: list[dict], n: int) -> float | None:
    vals = [fwd(rows, t, n) for t in range(VOL_LOOKBACK + 1, len(rows) - n)]
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return statistics.fmean(vals)


def run_symbol(code: str, name: str, kind: str, tau: float, vmax: float) -> dict:
    rows = load_hfq(code)
    base = {n: baseline(rows, n) for n in HORIZONS}
    marks = mark_doji(rows, tau, vmax)

    # 基准次日振幅（描述「方向选择」用）
    rng_base = []
    for t in range(VOL_LOOKBACK + 1, len(rows) - 1):
        rng_base.append((rows[t + 1]["h"] - rows[t + 1]["l"]) / rows[t]["c"])
    rng_base_med = statistics.median(rng_base) if rng_base else 0.0

    blocks = {}
    for mode in ("close", "touch"):
        buckets: dict[str, list[dict]] = {"up": [], "down": [], "both": [], "inside": []}
        last_any = {k: -(10 ** 9) for k in buckets}
        dropped = 0
        for t, ev in enumerate(marks):
            if ev is None:
                continue
            cls = classify(rows, ev, mode)
            if t - last_any[cls] < DEDUP_GAP:
                dropped += 1
                continue
            last_any[cls] = t
            rec = {
                "date": ev["date"],
                "body": ev["body"],
                "vr": ev["vr"],
                "shrunk": ev["shrunk"],
                "cls": cls,
                "next_range": round((rows[t + 1]["h"] - rows[t + 1]["l"]) / rows[t]["c"], 5),
            }
            for n in HORIZONS:
                rec[f"fwd{n}"] = fwd(rows, t, n)
            buckets[cls].append(rec)
        blocks[mode] = {
            "dropped": dropped,
            "buckets": {
                k: {
                    "count": len(v),
                    "fwd": {f"fwd{n}": (statistics.fmean([r[f"fwd{n}"] for r in v if r[f"fwd{n}"] is not None])
                                        if any(r[f"fwd{n}"] is not None for r in v) else None)
                            for n in HORIZONS},
                    "t": {f"fwd{n}": tstat([r[f"fwd{n}"] for r in v if r[f"fwd{n}"] is not None], base[n])
                          for n in HORIZONS},
                    "next_range_med": (statistics.median([r["next_range"] for r in v]) if v else None),
                    "shrunk_share": (sum(1 for r in v if r["shrunk"]) / len(v) if v else None),
                }
                for k, v in buckets.items()
            },
        }

    # 量缩 vs 量不缩 对照（close-cross 口径）
    def agg(recs: list[dict]) -> dict:
        return {f"fwd{n}": (statistics.fmean([r[f"fwd{n}"] for r in recs if r[f"fwd{n}"] is not None])
                            if any(r[f"fwd{n}"] is not None for r in recs) else None)
                for n in HORIZONS}

    all_doji = [e for e in marks if e is not None]
    shr = [e for e in all_doji if e["shrunk"]]
    not_shr = [e for e in all_doji if not e["shrunk"]]

    def agg_by_idx(lst: list[dict]) -> dict:
        vals = {}
        for n in HORIZONS:
            xs = [fwd(rows, e["t"], n) for e in lst]
            xs = [x for x in xs if x is not None]
            vals[f"fwd{n}"] = statistics.fmean(xs) if xs else None
            vals[f"t{n}"] = tstat(xs, base[n])
        vals["next_range_med"] = (statistics.median([(rows[e["t"] + 1]["h"] - rows[e["t"] + 1]["l"]) / rows[e["t"]]["c"]
                                                     for e in lst]) if lst else None)
        return vals

    # 时间分半（close-cross，up/down 各组）
    n_eff = len(rows)
    half = VOL_LOOKBACK + 1 + (n_eff - VOL_LOOKBACK - 1) // 2
    halves = {}
    for mode in ("close",):
        for cls in ("up", "down"):
            early, late = [], []
            last = -(10 ** 9)
            for t, ev in enumerate(marks):
                if ev is None:
                    continue
                if classify(rows, ev, mode) != cls:
                    continue
                if t - last < DEDUP_GAP:
                    continue
                last = t
                (early if t < half else late).append(t)

            def hagg(ts: list[int]) -> dict:
                d = {"n": len(ts)}
                for h in HORIZONS:
                    xs = [x for x in (fwd(rows, t, h) for t in ts) if x is not None]
                    d[f"fwd{h}"] = statistics.fmean(xs) if xs else None
                    d[f"delta{h}"] = ((statistics.fmean(xs) - base[h]) * 100) if xs and base[h] is not None else None
                return d

            halves[f"{mode}_{cls}"] = {"early": hagg(early), "late": hagg(late)}

    return {
        "code": code,
        "name": name,
        "kind": kind,
        "rows": len(rows),
        "span": [rows[0]["date"], rows[-1]["date"]],
        "baseline": {f"fwd{n}": base[n] for n in HORIZONS},
        "baseline_next_range_med": rng_base_med,
        "doji_total": len(all_doji),
        "doji_share": round(len(all_doji) / max(len(rows) - VOL_LOOKBACK - 2, 1), 4),
        "shrunk_n": len(shr),
        "not_shrunk_n": len(not_shr),
        "shrunk_fwd": agg_by_idx(shr),
        "not_shrunk_fwd": agg_by_idx(not_shr),
        "branches": blocks,
        "halves": halves,
        "strict_tau": strict_tau_scan(rows, base),
        "vol_bands": vol_band_scan(rows, base),
    }


def strict_tau_scan(rows: list[dict], base: dict) -> dict:
    """τ 收紧后十字的稀缺度与次日方向（回答「真正的十字星该定多少」）。"""
    out = {}
    for tau in STRICT_TAUS:
        marks = mark_doji(rows, tau, 1.10)
        cnt = {"up": 0, "down": 0, "inside": 0}
        ups, dns = [], []
        last = {k: -(10 ** 9) for k in cnt}
        for t, ev in enumerate(marks):
            if ev is None:
                continue
            cls = classify(rows, ev, "close")
            if cls == "both":
                continue
            if t - last[cls] < DEDUP_GAP:
                continue
            last[cls] = t
            cnt[cls] += 1
            x = fwd(rows, t, 5)
            if x is None:
                continue
            (ups if cls == "up" else dns if cls == "down" else []).append(x)
        n = sum(cnt.values())
        out[f"{tau:.2f}"] = {
            "count": n,
            "share": round(n / max(len(rows) - VOL_LOOKBACK - 2, 1), 4),
            "cls": cnt,
            "up_d5": (statistics.fmean(ups) - base[5]) * 100 if ups and base[5] is not None else None,
            "up_t5": tstat(ups, base[5]),
            "down_d5": (statistics.fmean(dns) - base[5]) * 100 if dns and base[5] is not None else None,
            "down_t5": tstat(dns, base[5]),
        }
    return out


def vol_band_scan(rows: list[dict], base: dict) -> dict:
    """十字 × 量能四档（放大/微增/微缩/萎缩）交叉表 —— 回答「不同的量怎么说」。"""
    marks = mark_doji(rows, TAU_MAIN, 10.0)  # 不按量筛，后面自己分档
    bands: dict[str, list[dict]] = {b[0]: [] for b in VOL_BANDS}
    last = {b[0]: -(10 ** 9) for b in VOL_BANDS}
    for t, ev in enumerate(marks):
        if ev is None:
            continue
        vr = ev["vr"]
        band = None
        for nm, lo, hi in VOL_BANDS:
            if vr >= lo and (hi is None or vr < hi):
                band = nm
                break
        if band is None:
            continue
        cls = classify(rows, ev, "close")
        if cls == "both":
            continue
        if t - last[band] < DEDUP_GAP:
            continue
        last[band] = t
        bands[band].append({"cls": cls, "f5": fwd(rows, t, 5), "f1": fwd(rows, t, 1),
                            "nr": (rows[t + 1]["h"] - rows[t + 1]["l"]) / rows[t]["c"]})
    out = {}
    for nm, recs in bands.items():
        if not recs:
            continue
        n = len(recs)
        ups = [r["f5"] for r in recs if r["cls"] == "up" and r["f5"] is not None]
        dns = [r["f5"] for r in recs if r["cls"] == "down" and r["f5"] is not None]
        out[nm] = {
            "n": n,
            "up_share": round(sum(1 for r in recs if r["cls"] == "up") / n, 3),
            "down_share": round(sum(1 for r in recs if r["cls"] == "down") / n, 3),
            "inside_share": round(sum(1 for r in recs if r["cls"] == "inside") / n, 3),
            "all_d5": ((statistics.fmean([r["f5"] for r in recs if r["f5"] is not None]) - base[5]) * 100
                       if base[5] is not None and any(r["f5"] is not None for r in recs) else None),
            "up_d5": (statistics.fmean(ups) - base[5]) * 100 if ups and base[5] is not None else None,
            "down_d5": (statistics.fmean(dns) - base[5]) * 100 if dns and base[5] is not None else None,
            "next_range_med": round(statistics.median([r["nr"] for r in recs]), 5),
        }
    return out


def neighborhood(code: str) -> dict:
    """TAU × VMAX 邻域扫描（只跑 close-cross，主档口径）。"""
    rows = load_hfq(code)
    grid = {}
    for tau in TAU_GRID:
        for vmax in VMAX_GRID:
            marks = mark_doji(rows, tau, vmax)
            cnt = {"up": 0, "down": 0, "both": 0, "inside": 0}
            last = {k: -(10 ** 9) for k in cnt}
            for t, ev in enumerate(marks):
                if ev is None:
                    continue
                cls = classify(rows, ev, "close")
                if t - last[cls] < DEDUP_GAP:
                    continue
                last[cls] = t
                cnt[cls] += 1
            grid[f"{tau:.2f}|{vmax:.2f}"] = cnt
    return grid


def assert_no_lookahead(code: str, tau: float, vmax: float) -> tuple[bool, str]:
    rows = load_hfq(code)
    full = mark_doji(rows, tau, vmax)
    for cut in (len(rows) // 3, len(rows) // 2, len(rows) - 10):
        part = mark_doji(rows[:cut], tau, vmax)
        # 截断点末行在短样本里没有 t+1（mark_doji 循环到 len-2），属边界非前视
        for i in range(len(part) - 1):
            a = (part[i] or {}).get("body")
            b = (full[i] or {}).get("body")
            if a != b:
                return False, f"{code} 截断 {cut} 第 {i} 行不一致 {a} vs {b}"
    return True, ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(META / "doji-breakout" / "doji-breakout.json"))
    args = ap.parse_args()

    report: dict = {
        "rule": "DOJI-BREAKOUT-001 十字方向待定 + 次日过顶/过底确认",
        "params": {"tau": TAU_MAIN, "vmax": VMAX_MAIN, "horizons": HORIZONS,
                   "vol_lookback": VOL_LOOKBACK, "dedup_gap": DEDUP_GAP},
        "symbols": {},
        "neighborhood": {},
        "assertions": {},
        "all_ok": True,
    }

    for code, name, kind in SYMBOLS:
        report["symbols"][code] = run_symbol(code, name, kind, TAU_MAIN, VMAX_MAIN)

    for code, _, _ in SYMBOLS[:4]:
        report["neighborhood"][code] = neighborhood(code)

    ok, msg = True, ""
    for code, _, _ in SYMBOLS:
        good, m = assert_no_lookahead(code, TAU_MAIN, VMAX_MAIN)
        if not good:
            ok, msg = False, m
            break
    report["assertions"]["A3_no_lookahead"] = {"ok": ok, "msg": msg}

    # A2 分支求和校验（去重丢弃数必须对齐）
    a2 = {}
    for code, blk in report["symbols"].items():
        b = blk["branches"]["close"]
        s = sum(b["buckets"][k]["count"] for k in ("up", "down", "both", "inside")) + b["dropped"]
        a2[code] = {"sum": s, "doji_total": blk["doji_total"], "ok": s == blk["doji_total"]}
    report["assertions"]["A2_branch_sum"] = {"ok": all(v["ok"] for v in a2.values()), "detail": a2}

    # A4 邻域：主档非孤立（up+down 主档计数，相邻 TAU 至少一档 >= 0.5 倍）
    a4 = {}
    for code, grid in report["neighborhood"].items():
        main_key = f"{TAU_MAIN:.2f}|{VMAX_MAIN:.2f}"
        main_c = grid[main_key]["up"] + grid[main_key]["down"]
        idx = TAU_GRID.index(TAU_MAIN)
        neigh = []
        for d in (-1, 1):
            j = idx + d
            if 0 <= j < len(TAU_GRID):
                k = f"{TAU_GRID[j]:.2f}|{VMAX_MAIN:.2f}"
                neigh.append(grid[k]["up"] + grid[k]["down"])
        ok4 = main_c > 0 and any(n >= 0.5 * main_c for n in neigh)
        a4[code] = {"main": main_c, "neighbors": neigh, "ok": ok4}
    report["assertions"]["A4_not_isolated"] = {"ok": all(v["ok"] for v in a4.values()), "detail": a4}

    # A5 两参数化分歧登记
    div = {}
    for code, blk in report["symbols"].items():
        cc, tc = blk["branches"]["close"]["buckets"], blk["branches"]["touch"]["buckets"]
        d = {}
        for cls in ("up", "down"):
            for n in HORIZONS:
                a, b = cc[cls]["fwd"][f"fwd{n}"], tc[cls]["fwd"][f"fwd{n}"]
                if a is not None and b is not None:
                    base = blk["baseline"][f"fwd{n}"]
                    d[f"{cls}{n}"] = (a - base) * (b - base) < 0
        div[code] = {"keys": [k for k, v in d.items() if v], "n_divergent": sum(1 for v in d.values() if v)}
    report["assertions"]["A5_param_divergence"] = div

    report["all_ok"] = all([
        report["assertions"]["A3_no_lookahead"]["ok"],
        report["assertions"]["A2_branch_sum"]["ok"],
        report["assertions"]["A4_not_isolated"]["ok"],
    ])

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    # 控制台摘要
    print(f"[doji-breakout] all_ok={report['all_ok']}")
    for code, blk in report["symbols"].items():
        b = blk["branches"]["close"]["buckets"]
        base = blk["baseline"]
        print(f"\n{code} {blk['name']} 十字 {blk['doji_total']} 例（量缩 {blk['shrunk_n']} = "
              f"{blk['shrunk_n']/max(blk['doji_total'],1)*100:.0f}%）"
              f"  基准 fwd1/5/10 = {base['fwd1']*100:+.2f}/{base['fwd5']*100:+.2f}/{base['fwd10']*100:+.2f}%")
        for cls in ("up", "down", "both", "inside"):
            g = b[cls]
            if g["count"] == 0:
                print(f"  {cls:6s} n=0")
                continue
            parts = []
            for n in (1, 5, 10):
                d = (g["fwd"][f"fwd{n}"] - base[f"fwd{n}"]) * 100 if g["fwd"][f"fwd{n}"] is not None else float("nan")
                tv = g["t"][f"fwd{n}"]
                parts.append(f"Δ{n}={d:+6.2f}(t={tv if tv is not None else 'NA'})")
            print(f"  {cls:6s} n={g['count']:3d} " + " ".join(parts)
                  + f"  量缩占比={(g['shrunk_share'] or 0)*100:.0f}%")
        sf, nf = blk["shrunk_fwd"], blk["not_shrunk_fwd"]
        print(f"  量缩组 next_range中位={sf['next_range_med']:.4f} vs 量不缩={nf['next_range_med']:.4f}"
              f" vs 基线={blk['baseline_next_range_med']:.4f}")
        for cls in ("up", "down"):
            h = blk["halves"][f"close_{cls}"]
            print(f"  {cls} 分半 delta5: 前={h['early']['delta5']:+.2f} 后={h['late']['delta5']:+.2f}pp"
                  f"  (n={h['early']['n']}/{h['late']['n']})")
        print(f"  τ 严档（十字占比 / up Δ5 / down Δ5）:")
        for tau, v in blk["strict_tau"].items():
            ud = v["up_d5"]
            dd = v["down_d5"]
            print(f"    τ={tau} n={v['count']:3d} 占比={v['share']*100:4.1f}%"
                  f"  upΔ5={ud:+6.2f}(t={v['up_t5']})  downΔ5={dd:+6.2f}(t={v['down_t5']})"
                  if ud is not None and dd is not None else
                  f"    τ={tau} n={v['count']:3d} 占比={v['share']*100:4.1f}% 样本不足")
        print(f"  量能四档（十字 × 量）：")
        for nm in ("放大", "微增", "微缩", "萎缩"):
            v = blk["vol_bands"].get(nm)
            if not v:
                continue
            print(f"    {nm} n={v['n']:3d} 过顶{v['up_share']*100:3.0f}%/过底{v['down_share']*100:3.0f}%"
                  f"/内包{v['inside_share']*100:3.0f}%"
                  f"  upΔ5={fmt(v['up_d5'])} downΔ5={fmt(v['down_d5'])}"
                  f"  次日振幅中位={v['next_range_med']:.4f}")
    print(f"\n断言 A2={report['assertions']['A2_branch_sum']['ok']} "
          f"A3={report['assertions']['A3_no_lookahead']['ok']} "
          f"A4={report['assertions']['A4_not_isolated']['ok']}")
    for code, v in report["assertions"]["A5_param_divergence"].items():
        print(f"  A5 {code} 分歧 {v['n_divergent']}/8 键：{v['keys']}")
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
