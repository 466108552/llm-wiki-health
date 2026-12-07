#!/usr/bin/env python3
"""全球主要大盘指数：九法 + 缠论 周线方向判读（明细版）。

守界（写死在输出里）：
  - R1 不荐股：只判方向，不荐股、不给买卖指令、不进九法/价值双闸门。
  - R5 缠论只做结构复盘：笔/线段/中枢/背驰候选只登记"已发生的结构"，不判买卖点。
  - 缠论背驰是机械候选（相邻同向段 MACD 面积对比），须人工看图，不做级别递归/区间套。
  - 无量能的指数：量能项记 0（不臆造），九法方向分只由红绿K数量项贡献。
  - 九法阶段候选沿用 build_market_stage 五阶段判据的周线迁移，全部标 SELF-DEFINED；
    阶段结论由人确认，不升格为入场窗口（R6.2）。

四组输出（各自独立输出，再机械投票成"综合方向档位"）：
  1) 九法周线方向 = build_weekly_direction.compute（低点周→当前周，红绿K数量 + 量能比）
     —— 视图同时列出低点周/已收盘周/红K/绿K/占比差/红均量/绿均量/量能比/两项得分
  2) 九法势 = 周线 MA5/12/72（数值 + 实际从高到低排序 + 5周斜率 + MA20/60 辅助组）
  3) 九法阶段 = 五阶段判据（上涨格局/下跌格局/震荡反弹/震荡洗盘/震荡整理/阶段未定）
  4) 缠论结构 = 层次一走势类型完全分类（盘整/上涨趋势/下跌趋势，中枢数量与相对位置）
               + 层次二构件链（K线→分型→笔→线段→中枢）+ 层次三背驰候选
               + 线段 A/B/C 三段定位 + 末段方向 + 背驰候选

输入：04-meta/sectors/global-index-universe.csv + 04-meta/quotes/global-index-week/all-week.json
输出：04-meta/global-chan-jiufa/{code}.json + ranking.csv/json
      + 13-market-views/global-index-chan-jiufa.md
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_weekly_direction as bwd  # noqa: E402
import build_chan_structure as chan  # noqa: E402

INV = bwd.INV
UNIVERSE = INV / "04-meta" / "sectors" / "global-index-universe.csv"
WEEKSTORE = INV / "04-meta" / "quotes" / "global-index-week" / "all-week.json"
OUTDIR = INV / "04-meta" / "global-chan-jiufa"
RANK_CSV = OUTDIR / "ranking.csv"
RANK_JSON = OUTDIR / "ranking.json"
VIEW = INV / "13-market-views" / "global-index-chan-jiufa.md"

TIERS = ["偏多", "中性", "偏空"]
TIER_ORDER = {t: i for i, t in enumerate(TIERS)}
STAGE_ORDER = ["上涨格局", "下跌格局", "震荡反弹", "震荡洗盘", "震荡整理", "阶段未定"]
# 层次一：走势类型完全分类。线段中枢宽度退化门槛——超过即不冒充"干净盘整"（见概念页 §4.2）
CENTER_WIDTH_MAX = 50.0
MOVEMENT_TYPES = ["未定（无中枢）", "盘整", "盘整（中枢退化·存疑）",
                  "上涨趋势", "下跌趋势", "盘整（中枢重叠/扩展）"]
# 与 build_market_stage.TH 同值；周期单位由日改为周（SELF-DEFINED 级别上移）
TH = {"ma_spread_pct": 3.0, "vol_ok_up": 0.9, "vol_shrink": 0.8,
      "vol_flat": (0.8, 1.2), "lookback": 20, "cross_recent_bars": 60}
COMPLIANCE = ("R1 不荐股：只判方向，不进九法/价值双闸门，不输出买卖指令；"
              "R5 缠论只登记结构事实，背驰候选须人工看图，不做级别递归/区间套；"
              "走势类型三分类（盘整/上涨/下跌）只作结构定位、不改票，三类买卖点只做结构登记（周线笔近似·须人工确认）、不判操作；"
              "九法阶段候选由人确认（R6.2），不升格为入场窗口")


def esc(x) -> str:
    return str(x).replace("|", "\\|")


def now_iso() -> str:
    from datetime import datetime, timedelta, timezone
    return datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0).isoformat()


def clean_bars(nodes: list[dict]) -> tuple[list[dict], list[str]]:
    bars = bwd.nodes_to_weekly(nodes)
    imputed = []
    for b in bars:
        if b["low"] <= 0:
            b["low"] = min(x for x in (b["open"], b["close"], b["high"]) if x > 0)
            imputed.append(b["week"])
    return bars, imputed


def _ma_series(closes: list[float], n: int) -> list[float]:
    if len(closes) < n:
        return []
    return [sum(closes[i - n + 1:i + 1]) / n for i in range(n - 1, len(closes))]


def _slope(series: list[float], back: int = 5) -> float | None:
    if len(series) < back + 1 or series[-back - 1] == 0:
        return None
    return round((series[-1] / series[-back - 1] - 1) * 100, 2)


def _cross(closes: list[float], fast: int, slow: int) -> dict | None:
    """最近一次 fast/slow 交叉（金叉/死叉）与距今天数（单位：周）。"""
    f, s = _ma_series(closes, fast), _ma_series(closes, slow)
    n = min(len(f), len(s))
    if n < 2:
        return None
    f, s = f[-n:], s[-n:]
    for i in range(n - 1, 0, -1):
        if f[i] > s[i] and f[i - 1] <= s[i - 1]:
            return {"type": "金叉", "bars_ago": n - 1 - i}
        if f[i] < s[i] and f[i - 1] >= s[i - 1]:
            return {"type": "死叉", "bars_ago": n - 1 - i}
    return None


def ma_snapshot(bars: list[dict]) -> dict:
    """周线 MA5/12/72 + 实际排序 + 5周斜率 + MA20/60 辅助组（均用已收盘周）。"""
    closed = bars[:-1] if len(bars) > 1 else bars
    closes = [b["close"] for b in closed]
    out = {"ma5": None, "ma12": None, "ma72": None, "ma20": None, "ma60": None,
           "arrangement": "数据不足", "order": "数据不足", "slopes": {}, "spreads": {},
           "crosses": {}, "close_vs": {},
           "as_of": closed[-1]["date"] if closed else None,
           "note": ("周线 MA5/12/72、MA20/60 均为日线口径的级别上移适配（SELF-DEFINED，非原文直用）；"
                    "斜率单位为 5 周变化率")}
    if len(closes) < 72:
        return out
    s5, s12, s72 = _ma_series(closes, 5), _ma_series(closes, 12), _ma_series(closes, 72)
    s20, s60 = _ma_series(closes, 20), _ma_series(closes, 60)
    ma = {"ma5": s5[-1], "ma12": s12[-1], "ma72": s72[-1],
          "ma20": s20[-1] if s20 else None, "ma60": s60[-1] if s60 else None}
    out.update({k: round(v, 2) for k, v in ma.items() if v is not None})
    out["slopes"] = {k: _slope(s) for k, s in
                     [("ma5", s5), ("ma12", s12), ("ma72", s72), ("ma20", s20), ("ma60", s60)] if s}
    out["spreads"] = {
        "5-12": round(abs(ma["ma5"] - ma["ma12"]) / ma["ma12"] * 100, 2),
        "12-72": round(abs(ma["ma12"] - ma["ma72"]) / ma["ma72"] * 100, 2),
        "20-60": (round(abs(ma["ma20"] - ma["ma60"]) / ma["ma60"] * 100, 2)
                  if ma["ma20"] and ma["ma60"] else None),
    }
    out["crosses"] = {"ma5_ma12": _cross(closes, 5, 12), "ma12_ma72": _cross(closes, 12, 72)}
    close = closes[-1]
    out["close_vs"] = {k: round((close / v - 1) * 100, 2) for k, v in ma.items() if v}
    named = sorted([("MA5", ma["ma5"]), ("MA12", ma["ma12"]), ("MA72", ma["ma72"])],
                   key=lambda x: -x[1])
    out["order"] = ">".join(n for n, _ in named)
    if ma["ma5"] > ma["ma12"] > ma["ma72"]:
        out["arrangement"] = "多头排列"
    elif ma["ma5"] < ma["ma12"] < ma["ma72"]:
        out["arrangement"] = "空头排列"
    else:
        out["arrangement"] = "交织"
    # 交织细分：谁在谁上面（两两关系）+ 最近一次交叉事件，回答「5交12 / 12交72 / 别的」
    out["pairwise"] = {
        "5v12": "MA5>MA12" if ma["ma5"] > ma["ma12"] else "MA5<MA12",
        "12v72": "MA12>MA72" if ma["ma12"] > ma["ma72"] else "MA12<MA72",
        "5v72": "MA5>MA72" if ma["ma5"] > ma["ma72"] else "MA5<MA72",
    }
    out["interlace"] = (
        f"5{'>' if ma['ma5'] > ma['ma12'] else '<'}12·"
        f"12{'>' if ma['ma12'] > ma['ma72'] else '<'}72·"
        f"5{'>' if ma['ma5'] > ma['ma72'] else '<'}72"
        if out["arrangement"] == "交织" else "—")
    return out


def stage_snapshot(bars: list[dict], ma: dict) -> dict:
    """五阶段候选：沿用 build_market_stage 判据，日→周级别上移（SELF-DEFINED）。

    指数本身即标的，无外部基准 → 「指数同步」判据项标 None（未确认不否决），
    与原脚本"缺数据不否决"的处理一致，不把"不适用"当成"不满足"。
    """
    closed = bars[:-1] if len(bars) > 1 else bars
    if len(closed) < 60 or ma["ma72"] is None:
        return {"candidate": "阶段未定", "priority": None, "failed": ["样本不足60周"],
                "unconfirmed": [], "stages": [], "conflict": None,
                "note": "样本不足，阶段未定；不强行归类"}
    hi = max(b["high"] for b in closed[-20:])
    lo = min(b["low"] for b in closed[-20:])
    phi = max(b["high"] for b in closed[-40:-20])
    plo = min(b["low"] for b in closed[-40:-20])
    new_high, new_low = hi > phi, lo < plo
    hold_low, hold_high = lo >= plo, hi <= phi
    vols = [b["volume"] for b in closed]
    v5 = sum(vols[-5:]) / 5
    v20 = sum(vols[-20:]) / 20
    vr = v5 / v20 if v20 > 0 and v5 > 0 else None
    v_txt = f"{vr:.2f}x" if vr is not None else "无量数据（volume=0）"
    sl = ma["slopes"]
    sp = ma["spreads"]
    up_dirs = all(sl[k] is not None and sl[k] > 0 for k in ("ma5", "ma12", "ma72"))
    dn_dirs = all(sl[k] is not None and sl[k] < 0 for k in ("ma5", "ma12", "ma72"))
    ma5, ma12, ma72 = ma["ma5"], ma["ma12"], ma["ma72"]
    ma20, ma60 = ma["ma20"], ma["ma60"]
    m12x = ma["crosses"].get("ma12_ma72") or {}
    just_golden = m12x.get("type") == "金叉" and m12x.get("bars_ago", 999) <= TH["cross_recent_bars"]
    close = closed[-1]["close"]
    n = lambda x: f"{x:+.2f}%" if x is not None else "缺"
    spread = lambda x: f"{x:.2f}%" if x is not None else "缺"
    idx_note = "标的是指数本身，无外部基准 → 该项未确认，不否决（非「不满足」）"

    def chk(label, passed, detail, kind="判据"):
        return {"label": label, "passed": passed, "detail": detail, "kind": kind}

    stages = [
        {"priority": 1, "stage": "上涨格局", "checks": [
            chk("三线方向皆多", up_dirs,
                f"MA5 {n(sl['ma5'])} / MA12 {n(sl['ma12'])} / MA72 {n(sl['ma72'])}（5周斜率）"),
            chk("三线多头排列", ma5 > ma12 > ma72,
                f"MA5 {ma5} / MA12 {ma12} / MA72 {ma72}", "加强"),
            chk("结构：创20周新高或回撤未破前低", new_high or hold_low,
                f"20周高 {hi:.2f} / 前高 {phi:.2f}；20周低 {lo:.2f} / 前低 {plo:.2f}"),
            chk("量能 ≥ 0.9x", None if vr is None else vr >= TH["vol_ok_up"], f"MA5量/MA20量 = {v_txt}"),
            chk("指数同步", None, idx_note),
            chk("价格相对三线位置", all(close > x for x in (ma5, ma12, ma72)),
                f"收盘 {close:.2f} vs MA5 {ma5} / MA12 {ma12} / MA72 {ma72}", "记录"),
        ]},
        {"priority": 2, "stage": "下跌格局", "checks": [
            chk("三线方向皆空", dn_dirs,
                f"MA5 {n(sl['ma5'])} / MA12 {n(sl['ma12'])} / MA72 {n(sl['ma72'])}（5周斜率）"),
            chk("三线空头排列", ma5 < ma12 < ma72,
                f"MA5 {ma5} / MA12 {ma12} / MA72 {ma72}", "加强"),
            chk("结构：创20周新低或反弹未过前高", new_low or hold_high,
                f"20周低 {lo:.2f} / 前低 {plo:.2f}；20周高 {hi:.2f} / 前高 {phi:.2f}"),
            chk("量能（不参与否决）", None, f"MA5量/MA20量 = {v_txt}", "记录"),
            chk("指数同步", None, idx_note),
        ]},
        {"priority": 3, "stage": "震荡反弹", "checks": [
            chk("MA5<MA12 且中期转多或短期转强",
                (ma5 < ma12 and just_golden) or (sl["ma5"] or 0) > 0,
                f"MA5 {ma5} vs MA12 {ma12}；MA12×MA72 最近 "
                f"{m12x.get('type', '无交叉')}" + (f" @ {m12x.get('bars_ago')}周前" if m12x else "")
                + f"；MA5 斜率 {n(sl['ma5'])}"),
            chk("MA20 斜率转正", (sl.get("ma20") or 0) > 0, f"MA20 斜率 {n(sl.get('ma20'))}"),
            chk("自20周低点回升但未创20周新高", close > lo and not new_high,
                f"收盘 {close:.2f} vs 20周低 {lo:.2f}；20周高 {hi:.2f} vs 前高 {phi:.2f}"),
            chk("量能 0.8–1.5x", None if vr is None else 0.8 <= vr <= 1.5, f"MA5量/MA20量 = {v_txt}"),
            chk("指数止跌", None, idx_note),
        ]},
        {"priority": 4, "stage": "震荡洗盘", "checks": [
            chk("三线交织（两两差距<3%）", sp["5-12"] < 3 and sp["12-72"] < 3,
                f"|MA5−MA12|/MA12 = {spread(sp['5-12'])}；|MA12−MA72|/MA72 = {spread(sp['12-72'])}"),
            chk("MA20/60 缠绕（<3%）", None if sp["20-60"] is None else sp["20-60"] < 3,
                f"|MA20−MA60|/MA60 = {spread(sp['20-60'])}", "加强"),
            chk("结构：不创新高也不创新低", (not new_high) and (not new_low),
                f"20周高 {hi:.2f} vs 前高 {phi:.2f}；20周低 {lo:.2f} vs 前低 {plo:.2f}"),
            chk("量能 < 0.8x（缩量）", None if vr is None else vr < TH["vol_shrink"], f"MA5量/MA20量 = {v_txt}"),
            chk("指数横盘", None, idx_note),
        ]},
        {"priority": 5, "stage": "震荡整理", "checks": [
            chk("三线交织或轻微空头",
                (sp["5-12"] < 3 and sp["12-72"] < 3) or (ma5 < ma12 and not dn_dirs),
                f"排列 {ma['arrangement']}；间距 {spread(sp['5-12'])} / {spread(sp['12-72'])}"),
            chk("区间震荡（定性项不否决）", None, "定性项，本库不量化", "记录"),
            chk("量能 0.8–1.2x（平稳）",
                None if vr is None else TH["vol_flat"][0] <= vr <= TH["vol_flat"][1],
                f"MA5量/MA20量 = {v_txt}"),
            chk("指数横盘", None, idx_note),
        ]},
    ]
    hit = None
    for st in stages:
        judged = [c for c in st["checks"] if c["kind"] == "判据"]
        known = [c for c in judged if c["passed"] is not None]
        st["passed_all"] = bool(known) and all(c["passed"] for c in known)
        st["failed"] = [c["label"] for c in known if not c["passed"]]
        st["unconfirmed"] = [c["label"] for c in judged if c["passed"] is None]
        if st["passed_all"] and hit is None:
            hit = st
    conflict = None
    if ma["arrangement"] == "多头排列" and ma20 and ma60 and ma20 < ma60:
        conflict = "九法组多头排列，但辅助组 MA20 < MA60"
    elif ma["arrangement"] == "空头排列" and ma20 and ma60 and ma20 > ma60:
        conflict = "九法组空头排列，但辅助组 MA20 > MA60"
    candidate = hit["stage"] if (hit and not conflict) else "阶段未定"
    return {
        "candidate": candidate, "priority": hit["priority"] if (hit and not conflict) else None,
        "failed": hit["failed"] if hit else [s["stage"] for s in stages],
        "unconfirmed": (hit["unconfirmed"] if (hit and not conflict) else
                        ["指数同步（标的是指数本身，不适用）"]),
        "conflict": conflict, "stages": stages,
        "note": ("五阶段判据来自 build_market_stage（日线→周线级别上移，SELF-DEFINED）；"
                 "9/12 指数 volume=0 时量能项标未确认不否决；阶段候选由人确认，不生成入场窗口"),
    }


def vote_of(arrangement: str) -> int:
    return {"多头排列": 1, "空头排列": -1}.get(arrangement, 0)


def classify_movement_type(seg_centers: list[dict]) -> dict:
    """缠论层次一：走势类型完全分类（盘整 / 上涨趋势 / 下跌趋势）。

    缠论原文判据（唯一标准 = 走势中枢的数量与相对位置）：
      - 盘整：只包含一个走势中枢；
      - 上涨趋势：≥2 个依次同向、区间不重叠的中枢，方向向上；
      - 下跌趋势：≥2 个依次同向、区间不重叠的中枢，方向向下。

    本库机械落地（周线单级别、不递归、不做区间套）：
      - 0 中枢 → 未定（样本内未形成线段中枢，不臆造盘整）；
      - 1 中枢 → 盘整；宽度 > CENTER_WIDTH_MAX 标「中枢退化·存疑」（长周期数据源
        会把整个牛熊并入一个超宽区间，不是缠论意义的密集重叠区）；
      - ≥2 中枢 → 逐对看相对位置：后中枢 ZD > 前中枢 ZG = 依次上移不重叠；
        后中枢 ZG < 前中枢 ZD = 依次下移不重叠；有重叠/方向混杂 = 盘整（中枢重叠/扩展）。
        全上移 → 上涨趋势；全下移 → 下跌趋势；否则盘整（重叠/扩展）。
        若其中任一中枢退化，附加 degraded 标记，不改分类本身但降置信。

    只登记已发生结构，不判买卖点（R5）；本分类不进三维投票。
    """
    out = {
        "type": "未定（无中枢）", "center_count": len(seg_centers), "pairs": [],
        "centers": [], "degraded": [], "basis": "", "confidence": "low",
        "note": ("缠论层次一完全分类：唯一判据=中枢数量与相对位置；周线单级别机械划分，"
                 "宽度>" + str(int(CENTER_WIDTH_MAX)) + "%的中枢标退化；不递归/不做区间套/不判买卖点"),
    }
    centers = [{
        "start_date": c["start_date"], "end_date": c["end_date"],
        "zd": c["zd"], "zg": c["zg"], "width_pct": c["width_pct"],
        "segment_count": c["segment_count"],
    } for c in seg_centers]
    out["centers"] = centers
    out["degraded"] = [i + 1 for i, c in enumerate(seg_centers)
                       if c["width_pct"] > CENTER_WIDTH_MAX]
    if not seg_centers:
        out["basis"] = "样本内未形成线段中枢（线段不足3段或无重叠）→ 走势类型未定，不臆造盘整"
        return out

    if len(seg_centers) == 1:
        c = seg_centers[0]
        if out["degraded"]:
            out["type"] = "盘整（中枢退化·存疑）"
            out["basis"] = (f"1 个中枢（宽度 {c['width_pct']:.0f}% > {int(CENTER_WIDTH_MAX)}% 门槛，"
                            f"疑数据源长周期并入整个牛熊）→ 形式上盘整，但不冒充干净分类")
            out["confidence"] = "low"
        else:
            out["type"] = "盘整"
            out["basis"] = (f"1 个中枢（{c['start_date']}→{c['end_date']}，"
                            f"宽度 {c['width_pct']:.0f}%）→ 缠论盘整定义")
            out["confidence"] = "medium"
        return out

    # ≥2 中枢：逐对判相对位置
    for i in range(len(seg_centers) - 1):
        a, b = seg_centers[i], seg_centers[i + 1]
        if b["zd"] > a["zg"]:
            rel = "上移不重叠"
        elif b["zg"] < a["zd"]:
            rel = "下移不重叠"
        else:
            rel = "区间重叠"
        out["pairs"].append({
            "from": i + 1, "to": i + 2, "relation": rel,
            "prev": [a["zd"], a["zg"]], "curr": [b["zd"], b["zg"]],
        })
    rels = [p["relation"] for p in out["pairs"]]
    if all(r == "上移不重叠" for r in rels):
        out["type"] = "上涨趋势"
        out["confidence"] = "medium" if not out["degraded"] else "low"
    elif all(r == "下移不重叠" for r in rels):
        out["type"] = "下跌趋势"
        out["confidence"] = "medium" if not out["degraded"] else "low"
    else:
        out["type"] = "盘整（中枢重叠/扩展）"
        out["confidence"] = "low"
    detail = "；".join(f"C{p['from']}→C{p['to']} {p['relation']}" for p in out["pairs"])
    out["basis"] = f"{len(seg_centers)} 个中枢逐对判定：{detail}"
    if out["degraded"]:
        out["basis"] += f"；⚠️第 {out['degraded']} 个中枢超宽度门槛，置信下调"
    return out


def classify_structural_points(strokes: list[dict], seg_centers: list[dict],
                               divs: list[dict]) -> dict:
    """缠论三类买卖点：只做**结构是否出现**的机械登记（R5/C3，非操作位）。

    缠论原文三类买卖点严格依赖「次级别走势类型」：
      类一 = 下跌趋势最后一个中枢下方的底背驰 / 上涨对称；
      类二 = 类一之后次级别反弹结束、回踩不破前极值；
      类三 = 离开中枢后回抽不重回中枢区间。
    本库只有周线单级别、不递归 → 以下是**周线笔/背驰机械近似候选**，
    不是标准定义，全部标「待人工确认」，不判买卖、不进投票、不给操作位。

    判据（周线近似）：
      类一：背驰候选（底/顶）终点价落在最后中枢 ZD 下方 / ZG 上方；
      类二：类一候选之后出现反向笔 + 回踩笔，且回踩极值未破类一极值；
      类三：笔离开中枢（to>ZG / to<ZD）后回抽笔极值仍在中枢外。
    """
    out = {
        "first": {"status": "前提不成立", "detail": "", "candidates": []},
        "second": {"status": "前提不成立", "detail": "", "candidates": []},
        "third": {"status": "前提不成立", "detail": "", "candidates": []},
        "scope": "周线单级别机械近似（缠论标准定义需次级别走势，本库不递归）",
        "note": ("只登记已发生结构候选，须人工看图确认；不是买卖点判定、不进投票、不给操作位（R5/C3）"),
    }
    last_c = seg_centers[-1] if seg_centers else None
    cands = [d for d in divs if d["verdict"].startswith("背驰候选")]
    leans = [d for d in divs if d["verdict"].startswith("背驰倾向")]
    pool = cands + leans

    # —— 类一：背驰候选 + 中枢外位置 ——
    first_cands = []
    if last_c and pool:
        for d in pool:
            px = d["curr"]["end_price"]
            dt = d["curr"]["end_date"]
            if d["direction"] == "down" and px < last_c["zd"]:
                first_cands.append({"type": "类一买结构候选", "date": dt, "price": round(px, 2),
                                    "basis": f"底背驰({d['level']})终点 {px:.2f} < 中枢ZD {last_c['zd']}",
                                    "verdict": d["verdict"]})
            elif d["direction"] == "up" and px > last_c["zg"]:
                first_cands.append({"type": "类一卖结构候选", "date": dt, "price": round(px, 2),
                                    "basis": f"顶背驰({d['level']})终点 {px:.2f} > 中枢ZG {last_c['zg']}",
                                    "verdict": d["verdict"]})
        first_cands.sort(key=lambda x: x["date"])
    if first_cands:
        out["first"] = {
            "status": "出现候选（周线近似·待人工确认）",
            "detail": f"{len(first_cands)} 处背驰候选落在中枢外",
            "candidates": first_cands[-3:],
        }
    elif not last_c:
        out["first"]["detail"] = "无线段中枢 → 类一判据前提（最后一个中枢）不成立"
    elif not pool:
        out["first"]["detail"] = "无背驰候选 → 类一判据前提不成立"
    else:
        out["first"]["detail"] = (f"有 {len(pool)} 处背驰候选，但终点均落在中枢区间 "
                                   f"ZD{last_c['zd']}–ZG{last_c['zg']} 内 → 不构成类一结构")

    # —— 类二：类一之后的回踩不破前极值（周线笔近似）——
    if first_cands:
        f0 = first_cands[0]
        is_buy = f0["type"] == "类一买结构候选"
        # 找类一日期之后的笔，要求先有一笔同向反弹/反弹(up for buy)、再有一笔回踩(down for buy)
        after = [s for s in strokes if s["from_date"] >= f0["date"]]
        reb_dir = "up" if is_buy else "down"
        pull_dir = "down" if is_buy else "up"
        second = []
        for i, s in enumerate(after):
            if s["direction"] != reb_dir:
                continue
            for t in after[i + 1:]:
                if t["direction"] == pull_dir:
                    extreme = t["to_price"]
                    hold = extreme >= f0["price"] if is_buy else extreme <= f0["price"]
                    if hold:
                        second.append({
                            "type": "类二买结构候选" if is_buy else "类二卖结构候选",
                            "date": t["to_date"], "price": round(extreme, 2),
                            "basis": (f"类一({f0['date']} @{f0['price']})后{reb_dir}笔+{pull_dir}笔，"
                                      f"回踩极值 {extreme:.2f} 未破类一极值（周线笔近似）"),
                        })
                    break
        if second:
            out["second"] = {"status": "出现候选（周线笔近似·待人工确认）",
                             "detail": f"{len(second)} 处回踩未破类一极值", "candidates": second[-3:]}
        else:
            out["second"] = {"status": "未出现候选", "detail": "类一之后未见回踩不破前极值的笔组合",
                             "candidates": []}
    else:
        out["second"]["detail"] = "类一结构未出现 → 类二判据前提不成立"

    # —— 类三：离开中枢后回抽不重回（周线笔近似）——
    if last_c and strokes:
        zg, zd = last_c["zg"], last_c["zd"]
        third = []
        for i, s in enumerate(strokes):
            up_break = s["direction"] == "up" and s["to_price"] > zg
            dn_break = s["direction"] == "down" and s["to_price"] < zd
            if not (up_break or dn_break):
                continue
            for t in strokes[i + 1:]:
                if t["direction"] == ("down" if up_break else "up"):
                    hold = t["to_price"] > zg if up_break else t["to_price"] < zd
                    if hold:
                        third.append({
                            "type": "类三买结构候选" if up_break else "类三卖结构候选",
                            "date": t["to_date"], "price": round(t["to_price"], 2),
                            "basis": (f"笔{'上' if up_break else '下'}穿中枢{'ZG' if up_break else 'ZD'} "
                                      f"{zg if up_break else zd} 后回抽极值 {t['to_price']:.2f} 未回中枢"),
                        })
                    break
        if third:
            out["third"] = {"status": "出现候选（周线笔近似·待人工确认）",
                            "detail": f"{len(third)} 处回抽未回中枢", "candidates": third[-3:]}
        else:
            out["third"] = {"status": "未出现候选", "detail": "未见离开中枢后回抽不回的笔组合（周线笔近似）",
                            "candidates": []}
    else:
        out["third"]["detail"] = "无线段中枢或笔 → 类三判据前提不成立"

    # 统一补 count（处数）供视图图形化使用；从 detail 的「N 处」提取，不臆造
    import re as _re
    for _k in ("first", "second", "third"):
        _v = out[_k]
        if "count" not in _v:
            _m = _re.search(r"(\d+)\s*处", _v.get("detail", ""))
            _v["count"] = int(_m.group(1)) if _m else 0

    parts = []
    for k, lab in (("first", "类一"), ("second", "类二"), ("third", "类三")):
        v = out[k]
        parts.append(f"{lab}:{v['status']}" + (f"（{v['detail']}）" if v["detail"] else ""))
    out["summary"] = "；".join(parts)
    return out


def _struct_badge(node: dict) -> tuple[str, str]:
    """结构登记的可视化徽章 → (矩阵格文本, 状态类别)。

    状态类别取 买 / 卖 / 未现 / 前提，供 §8.2 分布条统计。
    矩阵格：🟢买 / 🔴卖 色块 + 最近候选日期(YY-MM-DD) + 全历史处数。
    """
    cands = node.get("candidates") or []
    st = node["status"]
    if not cands:
        return ("⛔ 前提不成立", "前提") if st == "前提不成立" else ("⬜ 未出现", "未现")
    last = cands[-1]
    side = "买" if "买" in last["type"] else "卖"
    badge = "🟢买" if side == "买" else "🔴卖"
    dt = last["date"][2:]  # 2026-11-27 → 26-11-27
    cnt = node.get("count", 0)
    return f"{badge} {dt}·{cnt}处", side


def _struct_short(node: dict) -> str:
    """结构登记的紧凑展示：状态 + 最近一处候选（日期/类型）。"""
    st = node["status"]
    if not node["candidates"]:
        if st == "前提不成立":
            return f"前提不成立（{node['detail']}）"
        return f"{st}（{node['detail']}）"
    last = node["candidates"][-1]
    return (f"{st}｜最近 {last['type']} @{last['date']} "
            f"{last['price']:.2f}（共 {node['detail']}）")


def abc_snapshot(segments: list[dict]) -> dict:
    """缠论线段 A/B/C 定位：最近若干条交替线段编组（本库自建口径）。

    缠论原文无 ABC 术语 —— 这里只是把已发生的交替线段按 A-B-C 编号，
    便于看清"当前这段是什么性质"，与波浪理论 ABC 不等价，不判买卖点。
    """
    if not segments:
        return {"current_role": "无线段", "segments": [], "swing_note": "无可识别线段",
                "note": "线段不足，不做 ABC 编组"}
    trio = segments[-3:]
    roles = ["A", "B", "C"][:len(trio)]
    detail = []
    for role, seg in zip(roles, trio):
        sp, ep = seg.get("start_price"), seg.get("end_price")
        chg = round((ep / sp - 1) * 100, 1) if sp else None
        # 端点回锚在窗口左边界可能退化（见 build_chan_structure.build_segments 的 endpoint_note）：
        # 若"方向"与"端点涨跌幅"符号相反，显式标记，不静默当成正常段。
        conflict = ((seg["direction"] == "up" and chg is not None and chg < 0) or
                    (seg["direction"] == "down" and chg is not None and chg > 0))
        detail.append({
            "role": role, "direction": seg["direction"],
            "start_date": seg["start_date"], "end_date": seg["end_date"],
            "start_price": round(sp, 2), "end_price": round(ep, 2), "change_pct": chg,
            "endpoint_conflict": conflict,
            "endpoint_note": seg.get("endpoint_note", ""),
            "status": seg.get("status", ""),
        })
    cur = detail[-1]
    word = "向上" if cur["direction"] == "up" else "向下"
    # C 段性质：与 A 段同向，比较极值是否越过 A 段终点 —— 区分"延伸"与"未过前段高/低点"
    character = "结构不足"
    if cur.get("endpoint_conflict"):
        character = "端点异常·不判性质"
    elif len(detail) >= 3:
        a_seg, c_seg = detail[0], detail[-1]
        if c_seg["direction"] == "up":
            character = ("创新高延伸" if c_seg["end_price"] > a_seg["end_price"]
                         else "未过A段高点·反弹")
        else:
            character = ("创新低延伸" if c_seg["end_price"] < a_seg["end_price"]
                         else "未破A段低点·回调")
    swing = (f"{cur['role']}段（{word}·{character}）：{cur['start_date']} {cur['start_price']:.2f} → "
             f"{cur['end_date']} {cur['end_price']:.2f}（{cur['change_pct']:+.1f}%）；{cur['status']}"
             + ("　⚠️端点与方向不一致（窗口边界退化，不据此判性质）" if cur.get("endpoint_conflict") else ""))
    return {
        "current_role": cur["role"], "c_character": character,
        "segments": detail, "swing_note": swing,
        "note": ("缠论原文无 ABC 术语；本口径＝最近 3 条交替线段的 A-B-C 编组，"
                 "当前段与 A 段同向时按是否越过 A 段终点分为延伸/未过前段，只作结构定位，"
                 "与波浪 ABC 不等价，不判买卖点（R5）"),
    }


def chan_snapshot(bars: list[dict]) -> dict:
    """缠论结构：复用 build_chan_structure 纯函数，全部为已发生结构的事实登记。"""
    merged = chan.merge_inclusive(bars)
    fractals = chan.find_fractals(merged)
    strokes = chan.build_strokes(fractals)
    segments = chan.build_segments(strokes)
    seg_centers = chan.build_segment_centers(segments)
    centers = chan.build_centers(strokes)
    macd = chan.compute_macd(bars)
    divs = (chan.detect_divergence(strokes, bars, macd, "笔")
            + chan.detect_divergence(segments, bars, macd, "线段"))
    cands = [d for d in divs if d["verdict"].startswith("背驰候选")]
    leans = [d for d in divs if d["verdict"].startswith("背驰倾向")]

    last_seg = segments[-1] if segments else None
    seg_vote = 1 if last_seg and last_seg["direction"] == "up" else -1 if last_seg else 0

    last_center = seg_centers[-1] if seg_centers else None
    pos = "无中枢"
    if last_center:
        c = bars[-1]["close"]
        if c > last_center["zg"]:
            pos = "中枢上方"
        elif c < last_center["zd"]:
            pos = "中枢下方"
        else:
            pos = "中枢内"

    recent_div = [{
        "level": d["level"], "direction": "顶" if d["direction"] == "up" else "底",
        "end_date": d["curr"]["end_date"], "end_price": d["curr"]["end_price"],
        "area_shrink_pct": d["area_shrink_pct"], "verdict": d["verdict"],
    } for d in (cands + leans)[-3:]]

    endpoint_conflicts = sum(
        1 for s in segments
        if (s["direction"] == "up" and s["end_price"] < s["start_price"])
        or (s["direction"] == "down" and s["end_price"] > s["start_price"]))
    return {
        "raw_bars": len(bars), "merged_bars": len(merged),
        "fractals": len(fractals), "strokes": len(strokes), "segments": len(segments),
        "segment_centers": len(seg_centers), "stroke_centers": len(centers),
        "endpoint_conflicts": endpoint_conflicts,
        # 层次一：走势类型完全分类（不进投票，只作结构定位）
        "movement": classify_movement_type(seg_centers),
        # 层次二：构件递归链 K线→分型→笔→线段→中枢（计数登记）
        "component_chain": {
            "k_bars": len(bars), "merged_bars": len(merged), "fractals": len(fractals),
            "strokes": len(strokes), "segments": len(segments), "segment_centers": len(seg_centers),
        },
        # 层次三：三类买卖点结构登记（周线笔近似，非操作位）
        "structural_points": classify_structural_points(strokes, seg_centers, divs),
        "abc": abc_snapshot(segments),
        "last_segment": ({
            "direction": "up" if last_seg["direction"] == "up" else "down",
            "start_date": last_seg["start_date"], "end_date": last_seg["end_date"],
            "end_price": round(last_seg["end_price"], 2),
            "status": last_seg.get("status", ""),
        } if last_seg else None),
        "last_segment_center": ({
            "start_date": last_center["start_date"], "end_date": last_center["end_date"],
            "zd": last_center["zd"], "zg": last_center["zg"],
        } if last_center else None),
        "price_vs_center": pos,
        "divergence": {
            "candidates": len(cands), "leans": len(leans), "recent": recent_div,
            "note": "机械候选（相邻同向段 MACD 面积对比），须人工看图，不判买卖点",
        },
        "vote": seg_vote,
        "note": "R5 只登记已发生结构；不做级别递归/区间套，不判买卖点",
    }


def jiu_fa_snapshot(bars: list[dict], r: dict) -> tuple[dict, int]:
    """九法周线方向 = 复用 bwd.compute；量能项无量则归 0（不臆造）。"""
    res = bwd.compute(bars, r["name"], ignore_zero_volume=True)
    vol = res["volume"]
    ratio = vol["ratio"]
    q = res["score"]["quantity"]
    v = res["score"]["volume"]
    vol_unavailable = (ratio is None and vol["red_avg"] == 0 and vol["green_avg"] == 0)
    if vol_unavailable:
        v = 0
    total = q + v
    label = {2: "多方强势", 1: "偏多", 0: "中性", -1: "偏空", -2: "空方强势"}[total]
    w = res["window"]
    snap = {
        "anchor": res["anchor"], "window": w,
        "volume": {"ratio": ratio, "red_avg": vol["red_avg"], "green_avg": vol["green_avg"],
                   "zero_red": vol["zero_volume_red"], "zero_green": vol["zero_volume_green"],
                   "unavailable": vol_unavailable},
        "score": {"quantity": q, "volume_raw": res["score"]["volume"], "volume_used": v,
                  "total": total, "label": label},
        "doji": res["doji"],
        "current_week": res["current_week"],
        "detail": {
            "range": f"{w['start']} → {w['end']}",
            "closed_weeks": w["closed_weeks"],
            "red": w["red"], "green": w["green"], "doji": w["doji"],
            "share_diff_pct": w["share_diff_pct"],
            "red_avg": vol["red_avg"], "green_avg": vol["green_avg"],
            "ratio": ratio, "quantity_vote": q, "volume_vote": v, "total": total,
            "window_short": w["closed_weeks"] < 5,
            "window_short_note": "窗口不足5个已收盘周，红绿K占比与量能比样本偏小，方向仅供参考"
                                 if w["closed_weeks"] < 5 else None,
        },
        "note": ("量能项无有效数据（全窗口 volume=0），记 0 不臆造" if vol_unavailable
                 else "低点周→当前周，红K多绿K少 + 红放量绿缩量（周线九法方向口径）"),
    }
    return snap, (1 if total > 0 else -1 if total < 0 else 0)


def abc_cell(seg: dict | None) -> str:
    if not seg:
        return "—"
    arrow = "↑" if seg["direction"] == "up" else "↓"
    return (f"{arrow}{seg['start_date'][:7]}→{seg['end_date'][:7]} "
            f"{seg['change_pct']:+.1f}%" + ("⚠️" if seg.get("endpoint_conflict") else ""))


def combined_verdict(jv: int, mv: int, cv: int) -> dict:
    """三维机械投票：pos>=2 且 >neg → 偏多；neg>=2 且 >pos → 偏空；否则中性。"""
    pos = sum(1 for x in (jv, mv, cv) if x > 0)
    neg = sum(1 for x in (jv, mv, cv) if x < 0)
    if pos >= 2 and pos > neg:
        tier = "偏多"
    elif neg >= 2 and neg > pos:
        tier = "偏空"
    else:
        tier = "中性"
    return {
        "tier": tier, "votes": {"九法方向": jv, "九法势(MA)": mv, "缠论末段": cv},
        "agreement": max(pos, neg), "dissent": min(pos, neg),
        "rule": "三维投票：≥2 票同向且多于反向 → 该向；否则中性。"
                "九法阶段与缠论ABC只作结构定位展示，不改票；背驰候选只作警示。",
    }


def read_ready() -> tuple[list[dict], list[dict]]:
    with UNIVERSE.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    ready = [r for r in rows if r["status"] == "ready"]
    watch = [r for r in rows if r["status"] != "ready"]
    return ready, watch


def main() -> int:
    ready, watch = read_ready()
    store = json.loads(WEEKSTORE.read_text(encoding="utf-8")) if WEEKSTORE.exists() else {}
    OUTDIR.mkdir(parents=True, exist_ok=True)
    built = now_iso()
    rows: list[dict] = []

    for r in ready:
        code = r["code"]
        nodes = store.get(code) or []
        if len(nodes) < 72:
            print(f"⚠️ {code} 周K不足72根({len(nodes)})，跳过")
            continue
        bars, imputed = clean_bars(nodes)
        jf, jv = jiu_fa_snapshot(bars, r)
        ma = ma_snapshot(bars)
        mv = vote_of(ma["arrangement"])
        st = stage_snapshot(bars, ma)
        cn = chan_snapshot(bars)
        verdict = combined_verdict(jv, mv, cn["vote"])

        payload = {
            "code": code, "name": r["name"], "country": r["country"],
            "region": r["region"], "currency": r["currency"],
            "as_of": bars[-1]["date"], "built_at": built,
            "data_quality": {
                "bars": len(bars), "volume_zero_bars": sum(1 for b in bars if b["volume"] <= 0),
                "low_imputed": imputed, "fetch_mode": r["fetch_mode"],
                "volume_status": r["volume_status"],
            },
            "jiufa": {"ma": ma, "direction": jf, "stage": st},
            "chan": cn,
            "verdict": verdict,
            "compliance": COMPLIANCE,
        }
        (OUTDIR / f"{code}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        d = jf["detail"]
        abcmap = {s["role"]: s for s in cn["abc"]["segments"]}
        rows.append({
            "code": code, "name": r["name"], "country": r["country"], "region": r["region"],
            "bars": len(bars), "as_of": bars[-1]["date"],
            "doji_count": jf["doji"]["count"],
            "doji_latest": jf["doji"]["latest"],
            "doji_hint": jf["doji"]["direction_hint"],
            "jiufa_label": jf["score"]["label"], "jiufa_total": jf["score"]["total"],
            "anchor": jf["anchor"]["week"], "current_week": jf["current_week"]["week"],
            "closed_weeks": d["closed_weeks"],
            "red": d["red"], "green": d["green"], "share_diff_pct": d["share_diff_pct"],
            "red_avg": d["red_avg"], "green_avg": d["green_avg"], "ratio": d["ratio"],
            "q": d["quantity_vote"], "v": d["volume_vote"],
            "volume_unavailable": jf["volume"]["unavailable"], "window_short": d["window_short"],
            "ma5": ma["ma5"], "ma12": ma["ma12"], "ma72": ma["ma72"],
            "ma20": ma["ma20"], "ma60": ma["ma60"], "ma_arr": ma["arrangement"],
            "ma_order": ma["order"], "ma_pairwise": ma["pairwise"],
            "ma_interlace": ma["interlace"], "ma_crosses": ma["crosses"],
            "slopes": ma["slopes"],
            "stage": st["candidate"],
            "stage_failed": (st["conflict"] if st["conflict"] else
                             ("无阶段全过（逐条见 JSON）" if st["candidate"] == "阶段未定" else "")),
            "struct_points": cn["structural_points"],
            "struct_first": _struct_short(cn["structural_points"]["first"]),
            "struct_second": _struct_short(cn["structural_points"]["second"]),
            "struct_third": _struct_short(cn["structural_points"]["third"]),
            "sg1": _struct_badge(cn["structural_points"]["first"]),
            "sg2": _struct_badge(cn["structural_points"]["second"]),
            "sg3": _struct_badge(cn["structural_points"]["third"]),
            "movement": cn["movement"]["type"],
            "movement_basis": cn["movement"]["basis"],
            "movement_conf": cn["movement"]["confidence"],
            "movement_degraded": cn["movement"]["degraded"],
            "movement_centers": "; ".join(
                f"C{i} {c['zd']:.0f}–{c['zg']:.0f}({c['width_pct']:.0f}%)"
                for i, c in enumerate(cn["movement"]["centers"], 1)) or "—",
            "movement_pairs": " / ".join(p["relation"] for p in cn["movement"]["pairs"]) or "—",
            "center_count": cn["movement"]["center_count"],
            "stroke_centers": cn["stroke_centers"],
            "chain": cn["component_chain"],
            "chan_dir": ("↑" if cn["vote"] > 0 else "↓" if cn["vote"] < 0 else "—"),
            "abc": cn["abc"]["current_role"], "abc_char": cn["abc"]["c_character"],
            "endpoint_conflicts": cn["endpoint_conflicts"],
            "abc_a": abc_cell(abcmap.get("A")), "abc_b": abc_cell(abcmap.get("B")),
            "abc_c": abc_cell(abcmap.get("C")),
            "abc_swing": cn["abc"]["swing_note"],
            "last_seg_dir": (cn["last_segment"]["direction"] if cn["last_segment"] else "—"),
            "center_pos": cn["price_vs_center"], "div_cand": cn["divergence"]["candidates"],
            "tier": verdict["tier"], "agreement": verdict["agreement"],
        })

    rows.sort(key=lambda x: (TIER_ORDER[x["tier"]], -x["agreement"], -x["jiufa_total"],
                             -(x["ratio"] if x["ratio"] is not None and x["ratio"] != float("inf") else -1)))
    for i, x in enumerate(rows, 1):
        x["rank"] = i

    with RANK_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["排名", "国家/地区", "代码", "指数", "周K根数", "数据时点",
                    "九法方向", "九法分", "低点周", "已收盘周", "红K", "绿K", "占比差pct",
                    "红K均量", "绿K均量", "量能比", "数量项", "量能项",
                    "十字星个数", "十字星最近周", "十字星量状态", "十字星位置", "十字星方向参考",
                    "MA5", "MA12", "MA72", "MA排列", "MA实际排序", "MA两两关系", "MA交织型", "九法阶段", "阶段说明",
                    "缠论走势类型", "走势判据", "置信", "退化中枢", "中枢数", "构件链K合型笔段枢",
                    "缠论类一结构", "缠论类二结构", "缠论类三结构",
                    "缠论ABC角色", "缠论A段", "缠论B段", "缠论C段", "当前段性质", "缠论末段",
                    "中枢位置", "背驰候选", "综合方向", "同向票数"])
        for x in rows:
            ch = x["chain"]
            chain_txt = "/".join(str(ch[k]) for k in
                                 ("k_bars", "merged_bars", "fractals", "strokes",
                                  "segments", "segment_centers"))
            w.writerow([x["rank"], x["country"], x["code"], x["name"], x["bars"], x["as_of"],
                        x["jiufa_label"], x["jiufa_total"], x["anchor"], x["closed_weeks"],
                        x["red"], x["green"], x["share_diff_pct"],
                        round(x["red_avg"], 2), round(x["green_avg"], 2),
                        (round(x["ratio"], 3) if x["ratio"] is not None else "无量"),
                        x["q"], x["v"],
                        x["doji_count"],
                        (x["doji_latest"]["week"] if x["doji_latest"] else "—"),
                        (x["doji_latest"]["vol_state"] if x["doji_latest"] else "—"),
                        (x["doji_latest"]["zone"] if x["doji_latest"] else "—"),
                        (x["doji_latest"]["direction_hint"] if x["doji_latest"] else "—"),
                        x["ma5"], x["ma12"], x["ma72"],
                        x["ma_arr"], x["ma_order"],
                        "/".join(x["ma_pairwise"][k].replace("MA", "")
                                 for k in ("5v12", "12v72", "5v72")),
                        x["ma_interlace"],
                        x["stage"], x["stage_failed"],
                        x["struct_first"], x["struct_second"], x["struct_third"],
                        x["movement"], x["movement_basis"], x["movement_conf"],
                        (",".join(f"C{i}" for i in x["movement_degraded"]) or "—"),
                        x["center_count"], chain_txt,
                        x["abc"], x["abc_a"], x["abc_b"], x["abc_c"], x["abc_char"], x["last_seg_dir"],
                        x["center_pos"], x["div_cand"], x["tier"], x["agreement"]])
    RANK_JSON.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    VIEW.write_text(write_view(rows, watch, built), encoding="utf-8")

    by_tier = Counter(x["tier"] for x in rows)
    by_stage = Counter(x["stage"] for x in rows)
    print(f"落盘 {len(rows)} 指数｜综合方向：" + " · ".join(f"{t} {by_tier[t]}" for t in TIERS))
    print("九法阶段：" + " · ".join(f"{s} {by_stage[s]}" for s in STAGE_ORDER if by_stage[s]))
    print(f"视图 → {VIEW.relative_to(bwd.KB)}")
    return 0


def _fmt_ratio(x) -> str:
    if x is None:
        return "无量"
    if x == float("inf"):
        return "∞"
    return f"{x:.2f}×"


def write_view(rows: list[dict], watch: list[dict], built: str) -> str:
    by_tier = Counter(x["tier"] for x in rows)
    by_region = Counter(x["region"] for x in rows)
    by_stage = Counter(x["stage"] for x in rows)
    tier_counts = " · ".join(f"{t} {by_tier[t]}" for t in TIERS)
    region_counts = " / ".join(f"{k} {v}" for k, v in sorted(by_region.items()))
    stage_counts = " · ".join(f"{s} {by_stage[s]}" for s in STAGE_ORDER if by_stage[s])
    by_movement = Counter(x["movement"] for x in rows)
    movement_counts = " · ".join(f"{k} {v}" for k, v in by_movement.most_common())
    lines = [
        "---",
        'title: "全球大盘指数 九法+缠论 周线方向判读"',
        "aliases: [全球指数九法缠论, 全球指数方向判读]",
        "tags: [kind:view, invest:foundation, qk:applied, freq:week]",
        f"created: {built[:10]}", f"updated: {built[:10]}",
        "status: published", "type: view", "layer: L5",
        "domain: general", "member: family", "confidence: medium",
        "---",
        "",
        "# 全球大盘指数 九法+缠论 周线方向判读",
        "",
        "> [!NOTE] 对 21 个有真实周K的 ready 指数，逐项展开**九法周线方向（红绿K+量能比明细）**、"
        "**九法势（MA5/12/72 数值与排序）**、**九法阶段（五阶段候选）**、"
        "**缠论三层结构（层次一走势类型完全分类 + 层次二构件链 + 层次三背驰，A/B/C 段定位）**，"
        "三维机械投票判方向。数据截至各行标注时点（跨市场不同收盘日）。",
        "",
        f"> 生成时间：{built}。覆盖 {len(rows)} 指数 / {len(by_region)} 区域（{region_counts}）；"
        f"综合方向：{tier_counts}；九法阶段：{stage_counts}；"
        f"缠论走势类型：{movement_counts}。",
        "",
        "## 1. 口径与读法",
        "",
        "| 维度 | 数据 | 机械判据 | 作用 |",
        "|---|---|---|---|",
        "| 九法周线方向 | 上一次低点周→当前周，已收盘周实体红/绿K + 红K均量÷绿K均量 | 数量占比差 >+10pct 记 +1、<-10pct 记 -1；量能比 >1.2 记 +1、<0.83 记 -1；合计 -2~+2 | 总分符号入投票 |",
        "| 九法势（MA） | 周线 MA5/12/72 数值 + 实际从高到低排序 + 5周斜率；MA20/60 辅助 | 5>12>72 多头 / 5<12<72 空头 / 其余交织 | 多头 +1 / 空头 -1 / 交织 0 |",
        "| 十字星方向参考 | 周实体≤0.5% + 相对前5周量比 + 窗口内位置 | 低位缩量→偏多参考 / 高位缩量→偏空参考 等（见 §3） | **只作参考展示，不改九法分/不进投票** |",
        "| 九法阶段 | 五阶段判据逐条走（三线方向+结构+量能，优先级 1→5） | 第一个判据全过即命中；矛盾→阶段未定 | **只作定位展示，不改票** |",
        "| 缠论·层次一走势类型 | 线段中枢数量 + 相对位置（缠论完全分类的唯一判据） | 1 中枢=盘整；≥2 依次上移不重叠=上涨趋势、下移=下跌趋势；中枢重叠=盘整扩展 | **只作结构定位，不改票** |",
        "| 缠论·层次二构件链 | K线→合并→分型→笔→线段→中枢 逐级计数 | 递归路径每级数量登记，不设阈值 | 展示用，不改票 |",
        "| 缠论·层次三背驰 | 相邻同向段 MACD 面积对比 | 候选须人工看图，不判买卖点 | 只作警示，不改票 |",
        "| 缠论结构 | 包含处理→分型→老笔→特征序列线段；最近 3 条交替线段编 A/B/C | A 起始段、B 反向段、C 当前段；C 是否越过 A 终点定「延伸/未过前段」；末段方向 | 末段方向入投票；ABC 只作定位 |",
        "",
        "> [!WARNING] **SELF-DEFINED**：九法原文是日内 5min 首根K线工具；周线方向、周线 MA、五阶段判据的"
        "日→周迁移均为本库迁移口径，非原文直用。缠论原文**没有 ABC 术语**，本页 ABC 只是"
        "「最近 3 条交替线段的编号」，与波浪 ABC 不等价，不判买卖点（R5）。"
        "层次一走势类型按缠论原文定义，但**级别上移到周线**且只做单级别机械划分，不做级别递归/区间套。",
        "",
        "## 2. 综合方向排名",
        "",
        "> 排序：综合方向档位 → 同向票数 → 九法方向分 → 量能比。方向一致性排序，不是强弱或买入排序。",
        "> 「九法势」交织态列三对关系 `5?12·12?72·5?72`，直接可读 MA5 与 MA72 谁大（如 "
        "`5<12·12>72·5<72` = 12 最大、5 最小；`5<12·12>72·5>72` = 12 最大、5 居中、72 最小）。",
        "",
        "| 排名 | 国家/地区 | 代码 | 指数 | 九法方向 | 九法势 | 九法阶段 | 缠论走势类型 | 缠论ABC角色 | 综合方向 | 同向票 |",
        "|---:|---|---|---|---|---|---|---|---|---|---:|",
    ]
    for x in rows:
        mv = x["movement"] + (" ⚠️" if x["movement_degraded"] else "")
        ma_txt = (f"{x['ma_arr']}（{x['ma_interlace']}）" if x["ma_arr"] == "交织"
                  else x["ma_arr"])
        lines.append(
            f"| {x['rank']} | {esc(x['country'])} | {x['code']} | {esc(x['name'])} | "
            f"{x['jiufa_label']}({x['jiufa_total']:+d}) | {ma_txt} | {x['stage']} | "
            f"{esc(mv)} | {x['abc']}段·{x['abc_char']} | **{x['tier']}** | {x['agreement']}/3 |")
    lines += [
        "",
        "## 3. 九法周线方向明细（低点周→当前周，红绿K + 量能比）",
        "",
        "> 当前周未收盘，只统计已收盘周。红/绿按**周实体**（收>开为红）。窗口不足 5 周标 ⚠️，样本偏小。",
        "",
        "| 排名 | 指数 | 低点周→当前周 | 已收盘周 | 红:绿 | 占比差 | 红K均量 | 绿K均量 | 量能比 | 数量项 | 量能项 | 九法分 | 十字星(个数·最近周·量状态·参考) |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for x in rows:
        flag = " ⚠️" if x["window_short"] else ""
        lt = x["doji_latest"]
        if lt:
            doji_txt = (f"{x['doji_count']}个·{lt['week']}·{lt['vol_state']}·"
                        f"{lt['zone']}·{lt['direction_hint']}")
        else:
            doji_txt = "窗口内无"
        lines.append(
            f"| {x['rank']} | {esc(x['name'])} | {x['anchor']}→{x['current_week']} | "
            f"{x['closed_weeks']}{flag} | "
            f"{x['red']}:{x['green']} | {x['share_diff_pct']:+.1f}pct | "
            f"{x['red_avg']:,.0f} | {x['green_avg']:,.0f} | {_fmt_ratio(x['ratio'])} | "
            f"{x['q']:+d} | {x['v']:+d} | {x['jiufa_total']:+d} | {esc(doji_txt)} |")
    lines += [
        "",
        "> 量能比无数据的指数（德/法/日/印等窗口内 `volume=0`）显示「无量」，量能项记 0 不臆造；"
        "逐指数 JSON `jiufa.direction.volume.unavailable=true` 可复核。",
        "",
        "> **十字星方向参考**（用户口径：十字星 + 是否缩量）：周实体 |收/开−1| ≤ 0.5% 记十字星；"
        "量比 = 该周量 ÷ 前5周均量（<0.8 缩量、>1.2 放量）；位置 = 收盘在窗口高低区间分位"
        "（<33% 低位、>67% 高位）。低位缩量→抛压衰竭参考(偏多)、高位缩量→上攻乏力参考(偏空)、"
        "低位放量→下探承接参考、高位放量→高位分歧参考(偏空)；`无量数据` 不判。"
        "**SELF-DEFINED 机械近似，须人工看图确认，不进数量/量能两项投票、不改九法分**（R1）。",
        "",
        "## 4. 均线明细（MA5/12/72 数值 + 谁在谁上面）",
        "",
        "> 均取已收盘周；斜率为 5 周变化率。排序列为真实大小顺序，可直接看出谁在谁上面。",
        "",
        "| 排名 | 指数 | MA5 | MA12 | MA72 | 实际排序（高→低） | 排列 | 两两关系（谁在谁上） | 最近交叉 | MA5斜率 | MA12斜率 | MA72斜率 | MA20/MA60 | 九法阶段 | 未过判据 |",
        "|---:|---|---:|---:|---:|---|---|---|---|---:|---:|---:|---|---|---|",
    ]
    for x in rows:
        sl = x["slopes"]
        aux = (f"{x['ma20']}/{x['ma60']}" if x["ma20"] is not None and x["ma60"] is not None else "—")
        pct = lambda v: f"{v:+.2f}%" if v is not None else "—"
        pw = x["ma_pairwise"]
        pw_txt = "/".join(pw[k].replace("MA", "") for k in ("5v12", "12v72", "5v72"))
        cr = x["ma_crosses"]

        def cross_txt(key, label):
            c = cr.get(key)
            return f"{label}{c['type']}@{c['bars_ago']}周前" if c else f"{label}—"

        cr_txt = " ".join([cross_txt("ma5_ma12", "5×12"), cross_txt("ma12_ma72", "12×72")])
        lines.append(
            f"| {x['rank']} | {esc(x['name'])} | {x['ma5']} | {x['ma12']} | {x['ma72']} | "
            f"{x['ma_order']} | {x['ma_arr']} | {pw_txt} | {cr_txt} | "
            f"{pct(sl.get('ma5'))} | {pct(sl.get('ma12'))} | "
            f"{pct(sl.get('ma72'))} | {aux} | {x['stage']} | {esc(x['stage_failed'] or '—')} |")
    lines += [
        "",
        "> **交织怎么读**：`两两关系` 列写清 5/12、12/72、5/72 谁在谁上（如 `5<12/12>72/5>72` "
        "= 12 在上、5 居中、72 在下）；`最近交叉` 列给出 5×12、12×72 最近一次金叉/死叉及距今天数（周）。"
        "「交织」不再是笼统一个词，能直接看出是谁穿过谁、何时穿过。",
        "",
        "> 阶段按优先级 1→5 逐条走，第一个判据全过即命中；九法组（5/12/72）与辅助组（20/60）"
        "方向矛盾时一律「阶段未定」，不挑对自己有利的那组。标的是指数本身，无外部基准，"
        "「指数同步」项标未确认、不否决。完整逐条判据见逐指数 JSON `jiufa.stage.stages`。",
        "",
        "## 5. 缠论层次一：走势类型完全分类（盘整 / 上涨趋势 / 下跌趋势）",
        "",
        "> 缠论对走势的**终极分类**只有三种，唯一判据 = 走势中枢的数量与相对位置（用户原文框架 §层次一）："
        "1 个中枢=盘整；≥2 个依次同向且不重叠的中枢=趋势（上移=上涨趋势、下移=下跌趋势）；"
        "中枢重叠=盘整扩展。**本分类不改票**，只回答「当前走势属于哪一类」。",
        "",
        "> [!WARNING] **数据源诚实边界**：长周期周线上机械切出的线段中枢常发生宽度退化——"
        f"宽度 > {int(CENTER_WIDTH_MAX)}% 标 ⚠️（疑把整个牛熊并入一个超宽区间，非缠论意义的密集重叠区），"
        "该指数只记「盘整（中枢退化·存疑）」，置信下调；0 中枢记「未定（无中枢）」，不臆造盘整。",
        "",
        "| 排名 | 指数 | 走势类型 | 中枢数 | 中枢区间 ZD–ZG（宽度） | 逐对判定 | 置信 | 判据摘要 |",
        "|---:|---|---|---:|---|---|---|---|",
    ]
    for x in rows:
        mv = x["movement"]
        if x["movement_degraded"]:
            mv += " ⚠️"
        lines.append(
            f"| {x['rank']} | {esc(x['name'])} | {esc(mv)} | {x['center_count']} | "
            f"{esc(x['movement_centers'])} | {esc(x['movement_pairs'])} | {x['movement_conf']} | "
            f"{esc(x['movement_basis'])} |")
    lines += [
        "",
        f"> 分布：{movement_counts}。逐对判定中「上移不重叠」= 后中枢 ZD > 前中枢 ZG；"
        "「下移不重叠」= 后中枢 ZG < 前中枢 ZD；其余为「区间重叠」（不构成趋势）。"
        "完整中枢列表见逐指数 JSON `chan.movement.centers`。",
        "",
        "## 6. 缠论层次二：构件递归链（K线→分型→笔→线段→中枢）",
        "",
        "> 缠论从 K 线图几何分解逐级搭建走势类型。下表登记每级已识别数量（只登记，不设阈值、不改票）。",
        "",
        "| 排名 | 指数 | K线 | 合并后 | 分型 | 笔 | 线段 | 线段中枢 | 笔中枢(辅) |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for x in rows:
        ch = x["chain"]
        lines.append(
            f"| {x['rank']} | {esc(x['name'])} | {ch['k_bars']} | {ch['merged_bars']} | "
            f"{ch['fractals']} | {ch['strokes']} | {ch['segments']} | {ch['segment_centers']} | "
            f"{x['stroke_centers']} |")
    lines += [
        "",
        "> 中枢区间算法与「笔中枢仅作对照」的口径见 [[wiki/06-invest/10-chan/01-concepts/pivot|中枢]]；"
        "含缺口的线段需次级别回抽确认，脚本不代判。",
        "",
        "## 7. 缠论层次三 + 结构明细（背驰 / A-B-C 段定位）",
        "",
        "> 层次三：背驰候选 = 相邻同向段 MACD 面积对比，须人工看图（不判买卖点）。"
        "三类买卖点在本库**只作结构名称记录**，不自动判、不给操作位。",
        "",
        "> A=最近交替线段组的起始段，B=其反向段，C=当前段；C 段性质按终点是否越过 A 段终点"
        "分为「创新高/新低延伸」与「未过前段高/低点」。只看已发生结构，不预测、不判买卖点。",
        "",
        "| 排名 | 指数 | A段 | B段 | 当前段（角色） | 当前段摆动 | 中枢位置 | 背驰候选 |",
        "|---:|---|---|---|---|---|---|---:|",
    ]
    for x in rows:
        lines.append(
            f"| {x['rank']} | {esc(x['name'])} | {esc(x['abc_a'])} | {esc(x['abc_b'])} | "
            f"{esc(x['abc_c'])}（{x['abc_char']}） | {esc(x['abc_swing'])} | "
            f"{x['center_pos']} | {x['div_cand']} |")
    lines += [
        "",
        f"> ⚠️ **端点一致性**：全库有 {sum(x['endpoint_conflicts'] for x in rows)} 条线段出现"
        "「方向与端点涨跌幅符号相反」——这是缠论端点在窗口左边界的退化"
        "（见 `build_chan_structure.build_segments` 的 `endpoint_note`），表中标 ⚠️，"
        "其当前段性质记「端点异常·不判性质」，不静默当成正常段。"
        "逐指数 JSON `chan.endpoint_conflicts` 可复核。",
        "",
        "## 8. 缠论三类买卖点：结构登记（非操作位）",
        "",
        "> [!WARNING] 缠论标准买卖点依赖**次级别走势类型**（类一=趋势末端中枢外背驰、类二=类一后回踩不破前极值、"
        "类三=离开中枢后回抽不回中枢）。本库**只有周线单级别、不递归**，下表是**周线笔/背驰机械近似候选**，"
        "不是标准买卖点判定。**只登记已发生结构，须人工看图确认；不判买卖、不给操作位、不进投票（R5/C3）**。",
        "",
        "### 8.1 判据流程（周线近似）",
        "",
        "```mermaid",
        "flowchart TD",
        '    A["周线笔 + 背驰候选<br/>机械近似"] --> B{"有线段中枢?"}',
        '    B -- 否 --> X["类一 / 类三<br/>前提不成立"]',
        '    B -- 是 --> C{"背驰候选终点<br/>落在中枢外?"}',
        '    C -- 是 --> D1["类一结构候选<br/>底背驰在 ZD 下=买 / 顶背驰在 ZG 上=卖"]',
        '    C -- 否 --> N1["类一 未出现"]',
        '    D1 --> E{"类一后 反弹笔+回踩笔<br/>回踩不破前极值?"}',
        '    E -- 是 --> D2["类二结构候选<br/>买 / 卖"]',
        '    E -- 否 --> N2["类二 未出现"]',
        '    B -- 是 --> F{"笔离开中枢后<br/>回抽不回中枢?"}',
        '    F -- 是 --> D3["类三结构候选<br/>买 / 卖"]',
        '    F -- 否 --> N3["类三 未出现"]',
        "```",
        "",
        "> 类二依赖类一；类三独立于类一（只需中枢+笔）。买/卖方向由背驰方向或笔方向定，"
        "**是历史候选方向，不是当前操作方向**。判据口径与代码 `classify_structural_points()` 一致。",
        "",
        "### 8.2 三类结构分布（21 指数）",
        "",
        "```",
    ]
    _bar = lambda n: ("█" * n) if n else "·"
    for _k, _lab in (("sg1", "类一"), ("sg2", "类二"), ("sg3", "类三")):
        _c = Counter(x[_k][1] for x in rows)
        lines.append(
            f"{_lab}  🟢买 {_c['买']:2} {_bar(_c['买'])}  "
            f"🔴卖 {_c['卖']:2} {_bar(_c['卖'])}  "
            f"⬜未现 {_c['未现']:2} {_bar(_c['未现'])}  "
            f"⛔前提 {_c['前提']:2} {_bar(_c['前提'])}")
    lines += [
        "```",
        "",
        "> 买/卖 = 最近候选的结构方向；未现 = 结构未出现；前提 = 判据前提不成立（无中枢/无类一）。"
        "方向统计只反映候选记法，**不代表当前方向判断**。",
        "",
        "### 8.3 状态矩阵",
        "",
        "> 每格 = 色块方向 · 最近候选日期(YY-MM-DD) · 全历史处数。🟢=类买结构候选 · 🔴=类卖结构候选 · "
        "⬜=未出现 · ⛔=前提不成立。**历史出现 ≠ 当前有效**；全历史笔扫描假信号多、置信低于背驰候选。"
        "判据与完整候选见逐指数 JSON `chan.structural_points`。",
        "",
        "| 排名 | 指数 | 类一 · 背驰+中枢外 | 类二 · 回踩不破 | 类三 · 回抽不回 |",
        "|---:|---|---|---|---|",
    ]
    for x in rows:
        lines.append(
            f"| {x['rank']} | {esc(x['name'])} | {x['sg1'][0]} | "
            f"{x['sg2'][0]} | {x['sg3'][0]} |")
    lines += [
        "",
        "> 类一判据前提：需有线段中枢 + 背驰候选；无中枢（科创50/纳指100/印度）标「前提不成立」，不臆造。"
        "类二/类三的「周线笔近似」用笔替代次级别走势，粒度更粗、假信号更多，**置信低于背驰候选**，不可单独作为依据。",
        "",
        "## 9. 判读规则与边界",
        "",
        f"- **守界**：{COMPLIANCE}。",
        "- **阶段 / 走势类型 / ABC 不改票**：九法阶段候选、缠论层次一走势类型、A/B/C 段均只作"
        "结构定位展示；综合方向仍只由三维投票（九法方向 / 九法势 / 缠论末段）决定。",
        "- **走势类型三分类**：缠论原文走势类型只有盘整/上涨趋势/下跌趋势，唯一判据=中枢数量与相对位置；"
        "本库级别上移到周线、单级别机械划分，宽度退化标疑、0 中枢标未定，不臆造（详见 "
        "[[wiki/06-invest/10-chan/01-concepts/movement-type|走势类型完全分类]]）。",
        "- **背驰候选只作警示**：缠论背驰是相邻同向段 MACD 面积对比的机械近似，"
        "须人工看图确认；不做级别递归、区间套、买卖点（R5）。"
        "三类买卖点仅作结构名称登记，不自动判、不给操作位。",
        "- **无量能指数**：量能项记 0 不臆造，九法方向分只由红绿K数量项贡献。",
        "- **十字星只作参考**：十字星 + 缩量的方向标签是 SELF-DEFINED 机械近似，须人工看图；"
        "不进数量/量能两项投票、不改九法分。窗口内无十字星或量数据缺失，如实标「无」/「不判」。",
        "- **数据源上限**：westock 组满 1000 根 6 个、上限豁免 6 个；东财 9 国各 560 根（2016-03→2026-12）；"
        "各自按目标验收，不臆造更早历史。",
        "- **时点**：中国内地/中国香港/欧洲/亚太多为 2026-12-02 收盘，美股/加拿大 2026-12-01 收盘；"
        "跨市场不同日收盘，只比方向不比绝对点位。",
        f"- **缺口登记**：另有 {len(watch)} 个 watch 指数只有权威来源与存在性登记，无可核完整周K，"
        "不臆造、不进判读。",
        "",
        "## 10. 关联",
        "",
        "- 方法 → [[wiki/06-invest/03-foundation/weekly-direction-indicator|周线方向指标]] · "
        "[[wiki/06-invest/11-qiankun/01-concepts/market-stage|市场阶段定义]] · "
        "[[wiki/06-invest/11-qiankun/01-concepts/nine-patterns|九种格局]] · "
        "[[wiki/06-invest/10-chan/01-concepts/pivot|缠论中枢]] · "
        "[[wiki/06-invest/10-chan/01-concepts/movement-type|走势类型三层框架]]",
        "- 同算法视图 → [[wiki/06-invest/13-market-views/global-index-weekly-direction|全球指数周线方向排名]]",
        "- 逐指数明细 → `04-meta/global-chan-jiufa/{code}.json`；总表 → `ranking.csv/json`",
        "",
        "> [!WARNING] R1 不荐股、R5 缠论只复盘、R6.2 阶段由人确认：本页是**方向参考**，"
        "不是买卖建议，不进九法/价值双闸门。是否执行由人结合价值锚点决定。",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
