#!/usr/bin/env python3
"""PL-TRENDROLL-001 标准流水线：滚动压制/支撑线 + 近支撑择时，可复制到任意个股。

把 600309-rolling-trendline（TRENDROLL-001~020）与 600406（TRENDROLL-600406-001）
两套特例合并为**一条参数化流水线**，口径差异全部收敛为 3 个开关：

    --pick   tight | hits        选线：最贴近价格 / 过端点最多（历史）
    --ep     realhl | close      端点价：原始K线真实 high-low / 收盘价
    --date   realdate | crossdate 合成K线日期：交叉前后高低点真实日 / 交叉日

🚨 主口径 = P1 = tight + realhl + realdate
   依据：用户 2026-12-03 在 600406 上四次纠错，明确「用户规则里根本没有 hits 选线这一步」、
   「端点价改用 high/low」、「合成K线日期=交叉前后高低点真实日」。
   600309 现行的 hits/close/crossdate = P0 历史口径，可用开关复现，但**不可与其它标的横向比较**。

阶段（每阶段可单独跑，--stage 控制）：
    S0 数据装载与校验     S1 日K端点（缠论）      S2 合成K线（M5×M72）
    S3 二次缠论 ABC       S4 候选线池 skip≤4      S5 逐日选线
    S6 回测               S7 near 扫描/分档       S8 验收断言 + 落盘

用法：
    python3 run_trendline_pipeline.py --symbol 600406 --stage check
    python3 run_trendline_pipeline.py --symbol 600406 --stage full --pair 1,4
    python3 run_trendline_pipeline.py --symbol 600309 --pick hits --ep close --date crossdate

非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "scripts"))

import build_rolling_trendline_backtest as B  # noqa: E402
import build_chan_structure as ch  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"

# ══════════════════════════════════════════════════════════════════════════
# FROZEN：以下常量换标的**绝不可改**，改了就不是同一套方法
# ══════════════════════════════════════════════════════════════════════════
FROZEN = {
    "ma_fast": 5,            # 合成K线触发均线（M5）
    "ma_slow": 72,           # 合成K线触发均线（M72）
    "ep_min_gap": 4,         # 日K端点：严格老笔 min_gap=4
    "ep_confirm": 5,         # 日K端点确认根数
    "syn_gap": 2,            # 合成K线二次缠论 min_gap=2（不做包含处理）
    "pool_max_skip": 4,      # 候选池跳连上限
    "cost": 0.001,           # 单边成本 0.1%
    "exit_vol_th": 1.5,      # 离场放量阈值
    "exit_m12_window": 10,   # 离场 M12 方向窗口
    "entry_vol_th": 1.5,     # 入场放量阈值（②③）
    "trade_start": "2012-01-01",
}

PIPELINE_ID = "PL-1"


# ══════════════════════════════════════════════════════════════════════════
# S0  数据装载与校验
# ══════════════════════════════════════════════════════════════════════════
def load_series(symbol, kind, data_dir=META):
    """读 {sym}-daily-2010-{kind}.json，返回 rows（含 date/open/high/low/close/volume）。"""
    p = Path(data_dir) / f"{symbol}-daily-2010-{kind}.json"
    if not p.exists():
        raise FileNotFoundError(f"缺数据文件：{p}（先用 fetch_*_daily_long.py 取数）")
    d = json.loads(p.read_text(encoding="utf-8"))
    rows = d["rows"] if isinstance(d, dict) else d
    if not rows:
        raise ValueError(f"{p} 无 rows")
    return rows


def check_series(raw, hq, symbol):
    """S0 校验：日期单调、OHLC 合法、复权序列无负价、两序列交易日对齐。"""
    issues = []
    for name, rows in (("raw", raw), ("hfq", hq)):
        dates = [r["date"] for r in rows]
        if dates != sorted(dates):
            issues.append(f"{name} 日期非单调")
        if len(set(dates)) != len(dates):
            issues.append(f"{name} 存在重复日期")
        bad = [r["date"] for r in rows if not (r["high"] >= max(r["open"], r["close"]) - 1e-6
                                               and r["low"] <= min(r["open"], r["close"]) + 1e-6)]
        if bad:
            issues.append(f"{name} OHLC 非法 {len(bad)} 根（如 {bad[0]}）")
        neg = [r["date"] for r in rows if r["low"] <= 0]
        if neg:
            issues.append(f"{name} 非正价 {len(neg)} 根（首 {neg[0]}）→ 若为 qfq 则禁用收益")
    dr, dh = {r["date"] for r in raw}, {r["date"] for r in hq}
    if dr != dh:
        issues.append(f"raw/hfq 交易日不对齐：仅raw {len(dr - dh)} 天、仅hfq {len(dh - dr)} 天")
    return issues


# ══════════════════════════════════════════════════════════════════════════
# S1  日K端点（缠论端笔）
# ══════════════════════════════════════════════════════════════════════════
def daily_endpoints_realhl(bars, min_gap=4, confirm=5):
    """P1：分型位置照缠论 high/low 识别，端点**价**取分型中心原始K线真实 high(顶)/low(底)。"""
    merged = ch.merge_inclusive(bars)
    fs = ch.find_fractals(merged)
    for f in fs:
        orig = merged[f["idx"]]["src_indices"][-1]
        f["orig_idx"] = orig
        f["orig_date"] = bars[orig]["date"]
        f["price"] = round(bars[orig]["high"] if f["kind"] == "top" else bars[orig]["low"], 3)
    strokes = B.cat.strokes_from(fs, min_gap)
    out = []
    for si, s in enumerate(strokes):
        if si == 0:
            out.append({"kind": "bottom" if s["direction"] == "up" else "top",
                        "t": s["from_orig_idx"], "date": s["from_date"], "price": s["from_price"]})
        out.append({"kind": "top" if s["direction"] == "up" else "bottom",
                    "t": s["to_orig_idx"], "date": s["to_date"], "price": s["to_price"]})
    return out


def build_endpoints(bars, ep_basis="realhl", **kw):
    gap = kw.get("min_gap", FROZEN["ep_min_gap"])
    conf = kw.get("confirm", FROZEN["ep_confirm"])
    if ep_basis == "realhl":
        return daily_endpoints_realhl(bars, gap, conf)
    return B.daily_endpoints(bars, field="close", min_gap=gap, confirm=conf)


# ══════════════════════════════════════════════════════════════════════════
# S3  合成K线二次缠论 ABC
# ══════════════════════════════════════════════════════════════════════════
def synth_abc_realdate(candles, gap=2):
    """P1：合成K线日期 = 交叉前后高低点的**真实发生日**（金叉 high 在后、死叉 high 在前）。"""
    cbars = []
    for c in candles:
        dh, dl = ((c["end_date"], c["start_date"]) if c["cross_type"] == "金叉"
                  else (c["start_date"], c["end_date"]))
        cbars.append({"date": c["cross_date"], "date_high": dh, "date_low": dl,
                      "high": c["high"], "low": c["low"]})
    fs = B.fractals_no_merge(cbars)
    for f in fs:
        f["orig_date"] = cbars[f["idx"]]["date_high"] if f["kind"] == "top" else cbars[f["idx"]]["date_low"]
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
            abcs.append({"kind": a["kind"], "idx": len(abcs) + 1,
                         "A": {"date": a["date"], "price": a["price"], "syn_idx": a["idx"] + 1},
                         "B": {"date": b["date"], "price": b["price"], "syn_idx": b["idx"] + 1},
                         "C": {"date": c["date"], "price": c["price"], "syn_idx": c["idx"] + 1},
                         "confirm_date": c["date"], "confirm_syn": c["idx"] + 1,
                         "line": "下降" if c["price"] < a["price"] else "上升"})
    return {"abcs": abcs, "endpoints": eps, "fractals": fs, "merged_n": len(cbars),
            "n_fractals": len(fs), "strokes": strokes, "gap": gap, "merge": False}


def build_abc(candles, date_basis="realdate"):
    if date_basis == "realdate":
        return synth_abc_realdate(candles, FROZEN["syn_gap"])
    return B.synth_abc(candles, gap=FROZEN["syn_gap"], merge=False)


# ══════════════════════════════════════════════════════════════════════════
# S4-S5  候选池 → 逐日选线
# ══════════════════════════════════════════════════════════════════════════
def build_structure(raw, pick="tight", ep_basis="realhl", date_basis="realdate"):
    """S1→S5 全结构，返回 lines（逐日）与中间统计。"""
    eps = build_endpoints(raw, ep_basis)
    candles, crosses = B.build_synthetic_candles(
        raw, eps, ma_fast=FROZEN["ma_fast"], ma_slow=FROZEN["ma_slow"], confirm=FROZEN["ep_confirm"])
    syn = build_abc(candles, date_basis)
    pool = B.build_line_pool(raw, syn, max_skip=FROZEN["pool_max_skip"])
    lines = B.make_lines_pool(raw, pool, enforce_order=True, pick=pick)
    n_valid = sum(1 for x in lines if x)
    return {
        "eps": eps, "candles": candles, "crosses": crosses, "syn": syn, "pool": pool,
        "lines": lines,
        "stats": {
            "n_eps_daily": len(eps), "n_cross": len(crosses), "n_syn": len(candles),
            "n_fractal": syn["n_fractals"], "n_stroke": len(syn["strokes"]),
            "n_ep_syn": len(syn["endpoints"]), "n_abc": len(syn["abcs"]),
            "pool_top": len(pool["top"]), "pool_bottom": len(pool["bottom"]),
            "n_line_days": n_valid,
            "first_line_date": next((raw[i]["date"] for i, x in enumerate(lines) if x), None),
        },
    }


# ══════════════════════════════════════════════════════════════════════════
# S5b 规则可读层通道（图面 / 单日判读唯一合法口径，PL-CHWIDTH-001）
# ══════════════════════════════════════════════════════════════════════════
def _same_kind_pairs(pts, vkey, is_top, max_skip):
    """同类端点两两配对（顶-顶 / 底-底），返回带 pen/valid 的线池。

    🚨 只允许同类配对：顶-底连线的价差里混了趋势，斜率无经济含义，
       既不是压力也不是支撑（600406 实测放开会多出 108 条无效线）。
    """
    out = []
    for i, a0 in enumerate(pts):
        for j in range(i + 1, min(i + max_skip + 2, len(pts))):
            a1 = pts[j]
            if a1["ti"] <= a0["ti"]:
                continue
            span = a1["ti"] - a0["ti"]
            v0, v1 = a0[vkey], a1[vkey]
            sl = (v1 - v0) / span
            pen, pen_at = 0.0, None
            for k in range(i + 1, j):
                ak = pts[k]
                lv = v0 + sl * (ak["ti"] - a0["ti"])
                dg = (lv - ak[vkey]) if is_top else (ak[vkey] - lv)
                if dg > pen:
                    pen, pen_at = dg, ak["date"]
            out.append({
                "kind": "top" if is_top else "bottom",
                "tag": ("T%d-T%d" if is_top else "B%d-B%d") % (i + 1, j + 1),
                "skip": j - i - 1,
                "ai": a0["ti"], "aj": a1["ti"],
                "d0": a0["date"], "d1": a1["date"],
                "v0": v0, "v1": v1, "sl": sl,
                # 🚨 2026-12-05 廿九轮：birth = C 端点**确认日** = C 端点日 + BIRTH_CONFIRM 根（去前视）。
                #    规则层与决策层必须同口径，否则图面通道比回测更"先知"。
                "birth": a1["ti"] + B.BIRTH_CONFIRM, "syn0": a0["syn"], "syn1": a1["syn"],
                "pen": round(pen, 2), "pen_at": pen_at,
                "valid": pen <= 1e-6,
            })
    return out


def rule_channel(raw, st, price_key="close", fq=None, calc_skip=4, pool_skip=6):
    """规则可读层通道 = 当前压制/支撑线（供人读图、单日判读），**不是**回测选线。

    与 `build_structure(pick="tight")` 的**决策层**严格区分：
      · 决策层 = 全池、不校验包络、只求「最贴价格」⇒ 回测入场/用线判定
      · 规则层 = 只用包络有效线、必须过真实端点、出生最近优先 ⇒ 人可以信的当前通道

    六条硬规则（2026-12-05 十轮定稿，规则卡 QK-TR-06 ③④⑤）：
      ① 压线只取顶点 h、撑线只取底点 l；配对只允许顶-顶 / 底-底
      ② 每条线必须过两端真实端点（端点价 = 所属**合成K线** h/l，非日K影线尖）
      ③ 包络有效：压线不得被中间顶穿透、撑线不得破中间底（pen>0 判无效）
      ④ 逐日只从「出生日（C 端点确认）≤ 当日」的线里选
         🚨 必须逐条判 `birth <= t`，**禁止**对 birth 列表做前缀裁切 ——
            该列表按 (i, j) 生成、并非升序，用 bisect 会切出任意子集
            （600406 实测：4000 天里 2570 天选出的线对不同，纯属索引错误）
      ⑤ 出生最近优先，其次最贴（压取最小、撑取最大）
      ⑥ 当日凑不出有效线对 ⇒ 该日留空；缺口不臆造、不拿决策层线兜底

    fq：`date -> 复权因子`，用于前复权图面（600406 主图）；None = raw 空间（单日分析默认）。
    返回 (chan, info)：chan 与 raw 等长，元素为 None 或 dict。
    """
    di = {r["date"]: i for i, r in enumerate(raw)}
    syn_by_idx = {c["idx"]: c for c in st["candles"]}
    eps = st["syn"]["endpoints"]
    fx = fq or (lambda _d, v: v)
    anchors = []
    for e in eps:
        # 🚨 映射键陷阱：`st["syn"]["endpoints"][i]["idx"]` 是**分型在 cbars 里的 0 起序号**，
        #    而 `st["candles"][i]["idx"]` 是 **1 起**（`synth_abc_realdate` 里 abcs 用 `idx + 1`）。
        #    直接拿 idx 当键会整体错位一根K线 ⇒ 端点取到别根K线的 h/l（600406 实测 403 个
        #    「端点日线值 ≠ 端点价」记录，如 2016-03-11 底线取到 13.08 而非真实 low 12.51）。
        c = syn_by_idx.get(e.get("syn_idx") or (e["idx"] + 1))
        if not c:
            continue
        anchors.append({"kind": e["kind"], "date": e["date"], "ti": di[e["date"]],
                        "H": fx(e["date"], c["high"]), "L": fx(e["date"], c["low"]),
                        "syn": c["idx"]})
    tops = [a for a in anchors if a["kind"] == "top"]
    bots = [a for a in anchors if a["kind"] == "bottom"]
    tp_all = _same_kind_pairs(tops, "H", True, pool_skip)
    bp_all = _same_kind_pairs(bots, "L", False, pool_skip)
    tp = [c for c in tp_all if c["skip"] <= calc_skip]
    bp = [c for c in bp_all if c["skip"] <= calc_skip]

    chan = []
    for t, r in enumerate(raw):
        px = fx(r["date"], r[price_key])
        cu = cl = None
        cuN = clN = None        # 同池「最贴」档：只作贴身压/撑读数，不参与通道判定
        for c in tp:
            if c["birth"] > t:            # ④ 出生后才可用（逐条判，不裁切）
                continue
            if not c["valid"]:            # ③ 包络无效线不得当压线
                continue
            u = c["v0"] + c["sl"] * (t - c["ai"])
            if u < px or u <= 0:
                continue
            sc = (t - c["birth"], u)      # ⑤ 出生最近优先，其次最贴（u 最小）
            if cu is None or sc < cu[0]:
                cu = (sc, c, u)
            if cuN is None or u < cuN[2]:
                cuN = (sc, c, u)
        for c in bp:
            if c["birth"] > t:
                continue
            if not c["valid"]:
                continue
            lo = c["v0"] + c["sl"] * (t - c["ai"])
            if lo > px or lo <= 0:
                continue
            sc = (t - c["birth"], -lo)
            if cl is None or sc < cl[0]:
                cl = (sc, c, lo)
            if clN is None or lo > clN[2]:
                clN = (sc, c, lo)
        if not (cu and cl):
            chan.append(None)
            continue
        _, cr, u = cu
        _, clo, lo = cl
        dw = cr["sl"] - clo["sl"]
        shape = "收敛三角" if dw < -1e-4 else ("扩张三角" if dw > 1e-4 else "平行通道")
        chan.append({
            "date": r["date"],
            "resTag": cr["tag"], "supTag": clo["tag"],
            "tag": cr["tag"] + " / " + clo["tag"],
            "resSkip": cr["skip"], "supSkip": clo["skip"],
            "skip": max(cr["skip"], clo["skip"]),
            "syn0": cr["syn0"], "syn1": cr["syn1"],
            "t0i": cr["ai"], "ai": cr["ai"], "aj": cr["aj"],
            "aq": round(cr["v0"], 4), "ah": round(cr["v1"], 4), "bu": round(cr["sl"], 6),
            "lt0i": clo["ai"], "lai": clo["ai"], "laj": clo["aj"],
            "bq": round(clo["v0"], 4), "bl": round(clo["v1"], 4), "bsl": round(clo["sl"], 6),
            "u1": round(u, 2), "l1": round(lo, 2),
            "w": round(u - lo, 4), "dw": round(dw, 5),
            "shape": shape,
            "tstar": round((u - lo) / -dw, 1) if dw < -1e-4 else None,
            "birth": raw[max(cr["birth"], clo["birth"])]["date"],
            "ends": (f"压 {cr['tag']}：顶 {cr['d0']} → {cr['d1']}；"
                     f"撑 {clo['tag']}：底 {clo['d0']} → {clo['d1']}"),
            "dStart": cr["d0"], "dEnd": cr["d1"],
            "dStartU": cr["d0"], "dEndU": cr["d1"],
            "dStartL": clo["d0"], "dEndL": clo["d1"],
            "resPen": cr["pen"], "supPen": clo["pen"],
            # 同池最贴档（仅供「头顶最近那根线在哪」的读数；通道判定仍用上面 res/sup）
            "resNear": round(cuN[2], 2) if cuN else None,
            "supNear": round(clN[2], 2) if clN else None,
            "resNearTag": cuN[1]["tag"] if cuN else None,
            "supNearTag": clN[1]["tag"] if clN else None,
        })
    filled = [c for c in chan if c]
    last = filled[-1] if filled else None
    i12 = next((i for i, r in enumerate(raw) if r["date"] >= FROZEN["trade_start"]), 0)
    info = {
        "poolAll": len(tp_all) + len(bp_all),
        "poolTop": len(tp_all), "poolBottom": len(bp_all),
        "poolCalc": len(tp) + len(bp),
        "validCalc": sum(1 for c in tp + bp if c["valid"]),
        "days": len(chan), "covered": len(filled),
        "days12": len(chan) - i12,
        "covered12": sum(1 for c in chan[i12:] if c),
        "gapDays": len(chan) - len(filled),
        "firstDate": filled[0]["date"] if filled else None,
        "lastDate": last["date"] if filled else None,
    }
    return chan, info


# ══════════════════════════════════════════════════════════════════════════
# S8  验收断言（每只新标的必须全绿）
# ══════════════════════════════════════════════════════════════════════════
def audit(st, raw, hq, pick, ep_basis, date_basis, n_cross_expected=None):
    """6+1 项机械验收，返回 [{name, pass, detail}]。"""
    out = []
    lines, syn, pool = st["lines"], st["syn"], st["pool"]
    hmap = {b["date"]: b for b in raw}

    # A1 合成K线数 == 可用交叉数
    ok = len(st["candles"]) <= len(st["crosses"]) and len(st["candles"]) > 0
    out.append({"name": "A1 合成K线非空且≤交叉数", "pass": ok,
                "detail": f"{len(st['candles'])} 根 / {len(st['crosses'])} 次交叉"})

    # A2 端点价 == 端点当日真实 high/low（P1 应 100%）
    hit = tot = 0
    for e in syn["endpoints"]:
        b = hmap.get(e["date"])
        if not b:
            continue
        tot += 1
        want = b["high"] if e["kind"] == "top" else b["low"]
        if abs(e["price"] - want) <= 0.011:
            hit += 1
    ratio = 100.0 * hit / tot if tot else 0.0
    need = 99.0 if ep_basis == "realhl" and date_basis == "realdate" else 0.0
    out.append({"name": f"A2 端点价=真实high/low（{ep_basis}+{date_basis}）", "pass": ratio >= need,
                "detail": f"{hit}/{tot} = {ratio:.1f}%（阈值 {need:.0f}%）"})

    # A3 A→C 无时间倒退
    bad = [l for k in ("top", "bottom") for l in pool[k] if l["cdy"] <= l["ady"]]
    out.append({"name": "A3 A→C 无时间倒退", "pass": not bad, "detail": f"倒退 {len(bad)} 条"})

    # A4 无前视：线可用日 == C 端点日 + 确认延迟（BIRTH_CONFIRM 根），且首线日 ≥ 首组 ABC 确认日
    #    2026-12-05 廿九轮改口径：旧判据 birth==C 日 本身就是前视（分型需右侧K线），
    #    现在要求 birth 严格**晚于** C 端点日，且 C 端点日必须真实存在于日历上。
    _dts = [b["date"] for b in raw]
    birth_ok = all(l["birth"] > l["C"]["date"]
                   for k in ("top", "bottom") for l in pool[k])
    lag_ok = all(l["birth"] == _dts[min(_dts.index(l["C"]["date"]) + B.BIRTH_CONFIRM, len(_dts) - 1)]
                 for k in ("top", "bottom") for l in pool[k])
    first_abc = syn["abcs"][0]["confirm_date"] if syn["abcs"] else None
    fl = st["stats"]["first_line_date"]
    ok = birth_ok and lag_ok and bool(fl) and bool(first_abc) and fl >= first_abc
    out.append({"name": f"A4 无前视（birth=C日+{B.BIRTH_CONFIRM}根确认，首线≥首ABC确认）", "pass": ok,
                "detail": f"birth>C日={birth_ok}；延迟匹配={lag_ok}；首线 {fl} vs 首ABC {first_abc}"})

    # A5 顺序约束：有线的日子压制 ≥ 支撑
    viol = sum(1 for i, x in enumerate(lines) if x and x["rp"] < x["sp"] - 1e-9)
    nv = st["stats"]["n_line_days"]
    out.append({"name": "A5 压制 ≥ 支撑", "pass": viol == 0,
                "detail": f"违反 {viol}/{nv} 个有效线日"})

    # A6 收益口径：hfq 无负价
    neg = sum(1 for r in hq if r["low"] <= 0)
    out.append({"name": "A6 收益序列(hfq)无负价", "pass": neg == 0, "detail": f"负价 {neg} 根"})

    # A7 结构规模：ABC 组数与有效线日（样本够不够滚动）
    n_abc = st["stats"]["n_abc"]
    nv = st["stats"]["n_line_days"]
    ok = n_abc >= 5 and nv >= 300
    out.append({"name": "A7 结构规模（ABC≥5 且有效线日≥300）", "pass": ok,
                "detail": f"ABC={n_abc}、有效线日={nv}"})

    # A8 候选池深度：每类线至少 8 条，否则「最贴近价格」没有择优空间
    nt, nb = st["stats"]["pool_top"], st["stats"]["pool_bottom"]
    ok = nt >= 8 and nb >= 8
    out.append({"name": "A8 候选池深度（顶/底各≥8 条）", "pass": ok,
                "detail": f"顶 {nt} + 底 {nb} = {nt + nb} 条"})
    return out


# ══════════════════════════════════════════════════════════════════════════
# S6-S7  回测与 near 扫描
# ══════════════════════════════════════════════════════════════════════════
def ret_map(hq):
    return {b["date"]: b["close"] for b in hq}


def metrics(r):
    return {"n": r["n"], "win": r["win"], "ret": r["ret"], "mdd": r["mdd"],
            "calmar": round(r["ret"] / r["mdd"], 2) if r["mdd"] else 0.0,
            "avg_trade": round(sum(t["r"] for t in r["trades"]) / r["n"], 2) if r["n"] else 0.0,
            "avg_hold": r["avg_hold"], "expo": r["expo"],
            "bench": r["bench"], "excess": r["excess"]}


EXIT_MODE = "009a"          # 主档离场口径（配置 "exit" 或 --exit 覆盖）


def run_backtest(raw, lines, hq, near=12, pair=None, or3=True, with_series=False, gate=None,
                 exit1=None):
    """pair=(f,s) → 条件①用该均线对；or3=True → 保留 ②③ 放量分支（三条 OR）。

    with_series=True → 额外返回逐日序列 daily（date/close/res/sup/d_sup/nav），供页面画图。
    gate=n → **局部**趋势过滤：只在「价 > MA_n」时允许 ②③ 放量入场（① 回踩支撑不受限）。
             默认 None ⇒ 与历史口径完全一致（所有既有探针/网格零影响）。
    exit1=(hold_min, loss_th) → **①仓专用**离场：持≥hold_min 日 且 浮亏≥loss_th% 且 M72 转下 ⇒ 离场。
             默认 None ⇒ 零影响。见 B.simulate 的 exit1_hold_loss。
    """
    ex = B.EXIT_PRESETS[EXIT_MODE]
    kw = dict(near=near, exit_dead72=ex["exit_dead72"], exit_dead12_filter=ex["exit_dead12_filter"],
              exit_break_sup=ex["exit_break_sup"],
              exit_vol_th=FROZEN["exit_vol_th"], exit_m12_window=FROZEN["exit_m12_window"],
              entry_vol_th=FROZEN["entry_vol_th"],
              entry_gold12_vol=or3, entry_gold72_vol=or3, with_series=with_series,
              entry_gate_pxma=gate, exit1_hold_loss=exit1)
    if pair:
        kw["entry_near_pair"] = tuple(pair)
    return B.simulate(raw, lines, ret_map(hq), **kw)


def scan_near(raw, lines, hq, pair, lo=5, hi=40):
    rows = {}
    for k in range(lo, hi + 1):
        r = run_backtest(raw, lines, hq, near=k, pair=pair, or3=False)
        rows[str(k)] = metrics(r)
    return rows


# ══════════════════════════════════════════════════════════════════════════
# S6.5  离场口径对照（标准第⑨板块）：固定画法+选线+入场，只改出口
# ══════════════════════════════════════════════════════════════════════════
# 3 个出口开关 → 7 档口径。换标的不改这 7 档（口径集合本身是标准的一部分）。
EXIT_MODES = [
    ("006", "近压制 + 死叉M12",
     "旧式唯一出口：MA5 死叉 MA12 <b>且</b>距压制 −near~0%（依赖线距，常被线距挡住 → 死扛）",
     dict(exit_dead12_filter=False, exit_dead72=False, exit_break_sup=False)),
    ("007", "006 + 跌破支撑",
     "补确定性出口：收盘跌破支撑线（d_sup&lt;0）即走，不必等价格反向摸压制",
     dict(exit_dead12_filter=False, exit_dead72=False, exit_break_sup=True)),
    ("008", "006 + 死叉M72",
     "加 MA5 死叉 MA72 无条件离场（不依赖任何线、不依赖距离）",
     dict(exit_dead12_filter=False, exit_dead72=True, exit_break_sup=False)),
    ("009a", "死叉M12 过滤",
     "死叉 MA12 当日：放量（量/前5日均量 ≥{vol}）<b>或</b> MA12 向下（W={win}）→ 走；"
     "缩量 + M12 向上视为洗盘持有",
     dict(exit_dead12_filter=True, exit_dead72=False, exit_break_sup=False)),
    ("009", "009a + 死叉M72",
     "死叉 M12 过滤 <b>＋</b> 死叉 M72 无条件（两个出口并存）",
     dict(exit_dead12_filter=True, exit_dead72=True, exit_break_sup=False)),
    ("009a+s", "009a + 跌破支撑",
     "死叉 M12 过滤 <b>＋</b> 跌破支撑（去掉 M72，看支撑线能否替代长周期出口）",
     dict(exit_dead12_filter=True, exit_dead72=False, exit_break_sup=True)),
    ("全开", "009a + M72 + 跌破支撑",
     "三出口并存（宁可多走，牺牲复利换回撤）",
     dict(exit_dead12_filter=True, exit_dead72=True, exit_break_sup=True)),
]
EXIT_VOL_GRID = (0.5, 1.0, 1.5, 2.0, 3.0)
EXIT_WIN_GRID = (0, 3, 5, 10, 20, 40)


def _exit_key(reason):
    """离场原因归并：'死叉M12+放量+M12向下' → '死叉M12'，便于按出口拆解。"""
    return "死叉M12" if reason.startswith("死叉M12") else reason


def _reason_breakdown(trades):
    """按离场原因拆：笔数 / 胜率 / 平均单笔 / 合计贡献 / 平均持仓。"""
    out = {}
    for t in trades:
        d = out.setdefault(t["reason"], {"n": 0, "wins": 0, "sum_r": 0.0, "hold": 0})
        d["n"] += 1
        d["wins"] += 1 if t["r"] > 0 else 0
        d["sum_r"] += t["r"]
        d["hold"] += t["d"]
    for d in out.values():
        d["win"] = round(100 * d["wins"] / d["n"], 1)
        d["avg_r"] = round(d["sum_r"] / d["n"], 2)
        d["sum_r"] = round(d["sum_r"], 2)
        d["avg_hold"] = round(d["hold"] / d["n"], 1)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["n"]))


def _m72_diag(t0, t1, dates, key0="009a", key1="009"):
    """M72 出口的作用诊断：同一入场日配对，看 M72 提前截断是避损还是少赚，以及多久重入。"""
    d0, d1 = {t["e"]: t for t in t0}, {t["e"]: t for t in t1}
    common = sorted(set(d0) & set(d1))
    pair = [{"e": e, "x_off": d0[e]["x"], "x_on": d1[e]["x"],
             "r_off": d0[e]["r"], "r_on": d1[e]["r"],
             "hold_off": d0[e]["d"], "hold_on": d1[e]["d"],
             "delta": round(d1[e]["r"] - d0[e]["r"], 2)} for e in common]
    cut = [c for c in pair if c["x_on"] < c["x_off"]]
    saved = [c for c in cut if c["delta"] > 0]
    lost = [c for c in cut if c["delta"] < 0]
    idx = {d: i for i, d in enumerate(dates)}
    gaps = []
    for i, t in enumerate(t1):
        if not t["reason"].startswith("MA5死叉MA72"):
            continue
        nxt = next((u for u in t1[i + 1:] if u["e"] > t["x"]), None)
        if nxt and nxt["e"] in idx and t["x"] in idx:
            gaps.append({"x": t["x"], "next_e": nxt["e"], "days": idx[nxt["e"]] - idx[t["x"]],
                         "r_on": t["r"], "r_next": nxt["r"]})
    return {
        "key_off": key0, "key_on": key1,
        "n_common": len(common), "n_cut": len(cut),
        "n_saved": len(saved), "n_lost": len(lost),
        "sum_delta": round(sum(c["delta"] for c in cut), 2),
        "avg_delta": round(sum(c["delta"] for c in cut) / len(cut), 2) if cut else None,
        "hold_cut": round(sum(c["hold_off"] - c["hold_on"] for c in cut) / len(cut), 1) if cut else None,
        "only_on": len(set(d1) - set(d0)),
        "reentry_n": len(gaps),
        "reentry_median": sorted(g["days"] for g in gaps)[len(gaps) // 2] if gaps else None,
        "reentry_le5": sum(1 for g in gaps if g["days"] <= 5),
        "reentry_r_on": round(sum(g["r_on"] for g in gaps), 2),
        "reentry_r_next": round(sum(g["r_next"] for g in gaps), 2),
    }


def scan_exit_modes(raw, lines, hq, pair, near, or3, main_mode=None, with_sens=True):
    """S6.5：同一入场只换出口 → 7 档对照 + 阈值敏感性 + M72 配对诊断 + d_sup 死代码校验。

    🚨 与主档**完全同源**：画法/选线/pair/near/or3 全部沿用调用方参数，
       唯一变化是 exit_* 三个开关。所以主档那一行必须与页面 KPI 逐位相等。
    """
    global EXIT_MODE
    main_mode = main_mode or EXIT_MODE
    EXIT_MODE = main_mode          # 一致性断言里 run_backtest 读的就是它，必须同口径
    ret = ret_map(hq)
    base = dict(near=near, exit_vol_th=FROZEN["exit_vol_th"],
                exit_m12_window=FROZEN["exit_m12_window"],
                entry_vol_th=FROZEN["entry_vol_th"],
                entry_gold12_vol=or3, entry_gold72_vol=or3)
    if pair:
        base["entry_near_pair"] = tuple(pair)

    rows, trades_of = [], {}
    for key, name, desc, kw in EXIT_MODES:
        r = B.simulate(raw, lines, ret, with_series=(key == main_mode), **base, **kw)
        trades_of[key] = r["trades"]
        pre = [t for t in r["trades"] if t["e"] < "2020-01-01"]
        post = [t for t in r["trades"] if t["e"] >= "2020-01-01"]
        rows.append({
            "key": key, "name": name,
            "desc": desc.format(vol=FROZEN["exit_vol_th"], win=FROZEN["exit_m12_window"]),
            **metrics(r), "is_main": key == main_mode,
            "reasons": {k: v for k, v in
                        sorted(_reason_breakdown(r["trades"]).items(), key=lambda kv: -kv[1]["n"])},
            "hold_max": max((t["d"] for t in r["trades"]), default=0),
            "pre_n": len(pre), "pre_win": round(100 * sum(1 for t in pre if t["r"] > 0) / len(pre), 1) if pre else 0.0,
            "post_n": len(post), "post_win": round(100 * sum(1 for t in post if t["r"] > 0) / len(post), 1) if post else 0.0,
            "post_sum": round(sum(t["r"] for t in post), 2),
        })
    byk = {x["key"]: x for x in rows}
    main_row = byk[main_mode]

    # 敏感性（基线 = 主档那 3 个开关）
    sens = {"vol": [], "win": []}
    base_kw = dict(next(kw for k, _n, _d, kw in EXIT_MODES if k == main_mode))
    if with_sens:
        # 🚨 base 已含 exit_vol_th / exit_m12_window：必须在展开时覆盖，
        #    不能同时写 exit_vol_th=v 与 **base（duplicate keyword TypeError）
        for v in EXIT_VOL_GRID:
            r = B.simulate(raw, lines, ret, **{**base, "exit_vol_th": v}, **base_kw)
            sens["vol"].append({"v": v, **{k: r[k] for k in ("n", "win", "ret", "mdd")}})
        for w in EXIT_WIN_GRID:
            r = B.simulate(raw, lines, ret, **{**base, "exit_m12_window": w}, **base_kw)
            sens["win"].append({"v": w, **{k: r[k] for k in ("n", "win", "ret", "mdd")}})

    # d_sup 全样本：d_sup<0 恒不成立 ⇒「跌破支撑」是死代码（007 ≡ 006、009a+s ≡ 009a）
    ds = [s["d_sup"] for s in (B.simulate(raw, lines, ret, with_series=True, **base, **base_kw)["daily"])
          if s["d_sup"] is not None]

    m72 = _m72_diag(trades_of["009a"], trades_of["009"], [b["date"] for b in raw]) \
        if {"009a", "009"} <= set(trades_of) else None

    # 主档一致性断言：主档行必须与 run_backtest 同口径结果逐位相等
    chk = run_backtest(raw, lines, hq, near=near, pair=pair, or3=or3)
    assert (main_row["n"], main_row["ret"], main_row["mdd"]) == \
           (chk["n"], chk["ret"], chk["mdd"]), \
        f"离场扫描主档 {main_mode} 与主回测不一致：{main_row['n']}/{main_row['ret']}/{main_row['mdd']} " \
        f"vs {chk['n']}/{chk['ret']}/{chk['mdd']}"

    return {
        "meta": {"main_mode": main_mode, "main_name": main_row["name"],
                 "near": near, "pair": list(pair) if pair else None, "or3": or3,
                 "vol_th": FROZEN["exit_vol_th"], "m12_window": FROZEN["exit_m12_window"],
                 "n_modes": len(rows),
                 "note": "固定画法+选线+入场，只改离场；收益 hfq、信号 raw、单边成本 0.1%、T+1"},
        "rows": rows,
        "sens": sens,
        "m72_diag": m72,
        "dsup": {"min": round(min(ds), 2) if ds else None, "max": round(max(ds), 2) if ds else None,
                 "n": len(ds), "n_neg": sum(1 for x in ds if x < 0)},
    }


def print_exit_table(em):
    """终端版离场对照表（与页面第⑨板块同源同数字）。"""
    m, rows = em["meta"], em["rows"]
    print(f"\n── S6.5 离场口径对照 ── 固定画法/选线/入场（pair={m['pair']} near={m['near']}% "
          f"or3={m['or3']}），只改出口")
    print(f"  {'':1s}{'口径':9s}{'说明':24s}{'笔数':>4s}{'胜率':>7s}{'收益':>11s}"
          f"{'回撤':>8s}{'收益/回撤':>9s}{'在场':>7s}{'均持仓':>7s}")
    for r in rows:
        print(f"  {'★' if r['is_main'] else ' '}{r['key']:9s}{r['name'][:22]:24s}"
              f"{r['n']:4d}{r['win']:6.1f}%{r['ret']:+10.2f}%{r['mdd']:7.2f}%"
              f"{r['calmar']:9.2f}{r['expo']:6.1f}%{r['avg_hold']:7.1f}")

    best_ret = max(rows, key=lambda x: x["ret"])
    best_mdd = min(rows, key=lambda x: x["mdd"])
    low_mdd5 = [x for x in rows if x["mdd"] <= best_mdd["mdd"] * 1.05]
    main = next(x for x in rows if x["is_main"])
    print(f"\n  收益最高 {best_ret['key']}（{best_ret['ret']:+.2f}%）｜回撤最低 {best_mdd['key']}"
          f"（{best_mdd['mdd']:.2f}%）｜主档 {main['key']}：{main['ret']:+.2f}% / 回撤 {main['mdd']:.2f}%"
          f" / 收益回撤 {main['calmar']:.2f}")

    d = em["dsup"]
    print(f"  d_sup 全样本 {d['n']} 个：min {d['min']}% / max {d['max']}% / <0 的个数 {d['n_neg']}"
          f" → {'「跌破支撑」永不触发（死代码）：007≡006、009a+s≡009a、全开≡009' if d['n_neg'] == 0 else '「跌破支撑」可触发'}")

    if em["sens"]["vol"]:
        print("  放量阈值：" + " | ".join(
            f"{x['v']}→{x['n']}笔/{x['win']}%/{x['ret']:+.2f}%" for x in em["sens"]["vol"]))
        print("  M12 窗口：" + " | ".join(
            f"{x['v']}→{x['n']}笔/{x['win']}%/{x['ret']:+.2f}%" for x in em["sens"]["win"]))

    g = em.get("m72_diag")
    if g:
        print(f"  M72 截断诊断：共同入场 {g['n_common']} 笔 → 提前结束 {g['n_cut']} 笔"
              f"（避损 {g['n_saved']} / 少赚 {g['n_lost']}），单笔 Δ{g['avg_delta']:+.2f}pp、"
              f"持仓 {g['hold_cut']:+.1f} 日；离场后重入 {g['reentry_n']} 次（中位 {g['reentry_median']} 日，"
              f"≤5 日 {g['reentry_le5']} 次）")


# ══════════════════════════════════════════════════════════════════════════
# 主流程
# ══════════════════════════════════════════════════════════════════════════
def load_config(symbol, data_dir=META):
    """{sym}-trendline-config.json：把**该标的的重标定结果**固化下来，下次复刻直接读。

    字段（全部可选，缺省用 FROZEN/默认值）：
        {"name":"国电南瑞","pair":[1,4],"near":20,"or3":false,"scan":[5,40],
         "pick":"tight","ep":"realhl","date":"realdate","note":"定档理由"}
    """
    p = Path(data_dir) / f"{symbol}-trendline-config.json"
    if not p.exists():
        return {}, p
    return json.loads(p.read_text(encoding="utf-8")), p


def main():
    ap = argparse.ArgumentParser(description="PL-TRENDROLL-001 滚动趋势线标准流水线")
    ap.add_argument("--symbol", required=True, help="股票代码，如 600406")
    ap.add_argument("--stage", default="full", choices=["check", "exit", "full", "all"],
                    help="check=只校验结构；exit=只跑离场口径对照；full=校验+回测+扫描；all=full+落盘+出页面")
    ap.add_argument("--pick", default=None, choices=["tight", "hits"])
    ap.add_argument("--ep", default=None, choices=["realhl", "close"])
    ap.add_argument("--date", default=None, choices=["realdate", "crossdate"])
    ap.add_argument("--near", type=float, default=None, help="未传则读配置，再缺省 12")
    ap.add_argument("--pair", default=None, help="条件①均线对 '1,4'；'none' 用 MA5×M12")
    ap.add_argument("--or3", dest="or3", action="store_true", default=None,
                    help="保留 ②③ 放量分支（三条 OR）")
    ap.add_argument("--no-or3", dest="or3", action="store_false", help="只做①（关 ②③）")
    ap.add_argument("--scan", default=None, help="near 扫描区间，如 5-40")
    ap.add_argument("--exit", default=None, choices=list(B.EXIT_PRESETS),
                    help="主档离场口径（未传则读配置，缺省 009a）")
    ap.add_argument("--page", action="store_true", help="full 阶段也生成标准页面")
    ap.add_argument("--no-exit", action="store_true", help="跳过 S6.5 离场口径对照（省 19 次回测）")
    ap.add_argument("--no-pairs", action="store_true", help="跳过 M1~M5 两两组合扫描")
    ap.add_argument("--name", default=None, help="股票名称（页面标题用），未传读配置")
    ap.add_argument("--out", default="", help="输出 JSON 路径")
    ap.add_argument("--html", default="", help="输出 HTML 路径")
    ap.add_argument("--data-dir", default=str(META), help="行情数据目录（默认 price-model）")
    args = ap.parse_args()

    cfg, cfgp = load_config(args.symbol, args.data_dir)

    def pick_of(cli, key, default):
        """CLI 显式传参 > 配置文件 > 内置默认（保证复刻时配置优先、临时试算可覆盖）。"""
        return cli if cli is not None else cfg.get(key, default)

    pick = pick_of(args.pick, "pick", "tight")
    ep_basis = pick_of(args.ep, "ep", "realhl")
    date_basis = pick_of(args.date, "date", "realdate")
    near = float(pick_of(args.near, "near", 12.0))
    or3 = bool(pick_of(args.or3, "or3", True))
    global EXIT_MODE
    EXIT_MODE = pick_of(args.exit, "exit", "009a")
    name = pick_of(args.name, "name", "")
    pair_raw = pick_of(args.pair, "pair", [1, 4])
    if pair_raw in (None, "", "none", []):
        pair = None                       # MA5×M12（009 旧口径）
    elif isinstance(pair_raw, str):
        pair = tuple(int(x) for x in pair_raw.split(","))   # CLI: --pair 1,4
    else:
        pair = tuple(int(x) for x in pair_raw)              # 配置: [1,4]
    scan_raw = pick_of(args.scan, "scan", None)
    cal = "P1" if (pick, ep_basis, date_basis) == ("tight", "realhl", "realdate") else "P0"

    print(f"═══ PL-TRENDROLL-001 · {args.symbol} {name} · 口径 {cal} "
          f"(pick={pick}, ep={ep_basis}, date={date_basis}) ═══")
    if cfg:
        print(f"   配置：{cfgp.name} → pair={pair} near={near} or3={or3} exit={EXIT_MODE}"
              f"{'（' + cfg['note'] + '）' if cfg.get('note') else ''}")

    # S0
    raw = load_series(args.symbol, "raw", args.data_dir)
    hq = load_series(args.symbol, "hfq", args.data_dir)
    issues = check_series(raw, hq, args.symbol)
    print(f"S0 数据：raw {len(raw)} 根 / hfq {len(hq)} 根  "
          f"{'✅' if not issues else '⚠️ ' + '; '.join(issues)}")

    # S1→S5
    st = build_structure(raw, pick, ep_basis, date_basis)
    s = st["stats"]
    print(f"S1 日K端点 {s['n_eps_daily']}　S2 合成K线 {s['n_syn']}（交叉 {s['n_cross']}）"
          f"　S3 分型 {s['n_fractal']} → 笔 {s['n_stroke']} → 端点 {s['n_ep_syn']} → ABC {s['n_abc']}")
    print(f"S4 候选池 顶 {s['pool_top']} + 底 {s['pool_bottom']}　"
          f"S5 有效线日 {s['n_line_days']}（首线 {s['first_line_date']}）")

    # S8 验收
    ad = audit(st, raw, hq, pick, ep_basis, date_basis)
    print("\n── 验收 ──")
    for a in ad:
        print(f"  [{'PASS' if a['pass'] else 'FAIL'}] {a['name']} — {a['detail']}")
    if issues:
        print(f"  [WARN] S0 数据告警 — {'; '.join(issues)}")
    n_fail = sum(1 for a in ad if not a["pass"])
    if n_fail:
        print(f"\n🚨 {n_fail} 项验收未通过 → 结论不可用，先修数据/口径再跑回测")
        if args.stage == "check":
            sys.exit(2)

    if args.stage == "check":
        print("\n仅 --stage check：结构校验完成，未跑回测。")
        return

    # S6.5 只跑离场对照（轻量路径：不跑 near 全表/组合扫描）
    if args.stage == "exit":
        em = scan_exit_modes(raw, st["lines"], hq, pair, near, or3, EXIT_MODE)
        print_exit_table(em)
        ep = META / f"{args.symbol}-exit-modes.json"
        ep.write_text(json.dumps(em, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"\n✅ 离场对照 {ep}（{ep.stat().st_size / 1024:.1f} KB）")
        print("非买卖建议 R1/R5/R6。")
        return

    # S6/S7 通过页面生成器的同一套函数算（保证页面数字与终端一致）
    from build_trendline_page import build_payload, render_page
    scan_rng = (int(scan_raw[0]), int(scan_raw[1])) if isinstance(scan_raw, (list, tuple)) else (
        tuple(int(x) for x in scan_raw.split("-")) if scan_raw else None)
    p = build_payload(args.symbol, name, pair=pair, near=near, or3=or3,
                      pick=pick, ep_basis=ep_basis, date_basis=date_basis,
                      data_dir=args.data_dir, near_range=scan_rng,
                      do_pairs=not args.no_pairs, exit_scan=not args.no_exit,
                      exit_mode=EXIT_MODE)
    m = p["main"]
    label = (f"只做①(近支撑+M{pair[0]}×M{pair[1]})" if not or3 and pair
             else f"三条OR(①M{pair[0]}×M{pair[1]})" if pair else "三条OR(①MA5×M12)")
    print(f"\n── 主档 {label} · near={near}% ──")
    print(f"  {m['n']} 笔 / 胜率 {m['win']}% / 收益 {m['ret']}% / 回撤 {m['mdd']}% / "
          f"收益回撤 {m['calmar']} / 平均单笔 {m['avg_trade']}% / 在场 {m['expo']}%")
    print(f"  基准(买入持有 hfq) {m['bench']}% → 超额 {m['excess']}pp")

    if p["near"]:
        best = max(p["near"], key=lambda r: (r["smooth_win"], -int(r["near"])))
        three = p["three"]
        print(f"\n── near 扫描 {scan_rng[0]}~{scan_rng[1]}%（{len(p['near'])} 档）──")
        print(f"  平滑胜率最高 {best['near']}%：{best['smooth_win']}%（{best['n']} 笔，收益 {best['ret']}%）")
        print(f"  机械三档候选：胜率 {three['win']}% / 均衡 {three['bal']}% / 收益 {three['ret']}%")
        print("  ⚠️ 三档只是候选，定档须叠加 ±2 邻域平滑 + 边际笔质量 + 前后段一致（见 PL §6.1）")

    if p["pairs"]:
        top = p["pairs"][0]
        print(f"── 组合 {len(p['pairs'])} 组：胜率冠军 {top['pair']} {top['win']}%"
              f"（{top['n']} 笔 / {top['ret']}%）｜组间差异通常不显著")

    if p.get("exit_modes"):
        print_exit_table(p["exit_modes"])

    # 落盘 JSON（保留 near_scan 兼容旧格式）
    out = {
        "meta": {"id": f"PL-{args.symbol}-001", "pipeline": PIPELINE_ID, "symbol": args.symbol,
                 "name": name, "caliber": cal, "pick": pick, "ep_basis": ep_basis,
                 "date_basis": date_basis, "near": near, "pair": list(pair) if pair else None,
                 "or3": or3, "frozen": FROZEN, "n_raw": len(raw), "n_hfq": len(hq),
                 "range": [raw[0]["date"], raw[-1]["date"]]},
        "structure": s,
        "audit": ad,
        "main": m, "trades": p["trades"],
        "near_scan": {str(r["near"]): {k: v for k, v in r.items()
                                       if k in ("n", "win", "ret", "mdd", "calmar",
                                                "avg_trade", "avg_hold", "expo", "bench",
                                                "excess", "pre", "post", "marg",
                                                "smooth_win", "smooth_ret")}
                      for r in p["near"]},
        "three_bands": p["three"], "pair_scan": p["pairs"], "yearly": p["years"],
        "pool_comp": p["pool_comp"],
        "exit_modes": p.get("exit_modes") or None,
        "data_issues": issues,
    }
    outp = Path(args.out) if args.out else (META / f"{args.symbol}-rolling-trendline-backtest.json")
    outp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n✅ JSON {outp}（{outp.stat().st_size / 1024:.1f} KB）")

    # S9 页面
    if args.stage == "all" or args.page:
        hp = render_page(p, args.html or (BASE / f"wiki/06-invest/13-market-views/{args.symbol}-rolling-trendline-auto.html"))
        print(f"✅ 页面 {hp}（{hp.stat().st_size / 1024:.1f} KB）")
    print("非买卖建议 R1/R5/R6。")


if __name__ == "__main__":
    main()
