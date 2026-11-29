#!/usr/bin/env python3
"""缠论结构机械划分：K线包含处理 → 分型 → 笔 → 特征序列 → 线段 → 中枢。

守 R5：只输出**已发生**的客观结构（分型/笔/线段/中枢区间），不预测方向、不判买卖点、不写操作建议。
守 R3：价格带单位（元 CNY）、区间带日期、每项标数据来源与快照时点。

口径（严格老笔 + 特征序列线段，与"新笔/简化线段"的差异在此显式声明）：
  1. 包含处理：相邻K线存在包含关系时合并。方向由前两根**处理后**K线的高点比较决定：
       向上 → 新高 = max(高)，新低 = max(低)
       向下 → 新高 = min(高)，新低 = min(低)
  2. 分型：处理后序列连续三根，中间根 high 最高且 low 最高 = 顶分型；
     中间根 high 最低且 low 最低 = 底分型。
  3. 笔（严格老笔）：顶分型与底分型**交替**且两分型中心索引差 >= 4，
     即两个分型的 3 根K线之间至少存在 1 根不属于任何分型的独立K线。
     ⚠️ 新笔（宽松）允许索引差 = 3、顶底可共用K线 —— 本脚本不采用，页内须标口径。
  4. 线段（特征序列法）：向上线段取其间**向下笔**构成特征序列，向下线段取**向上笔**。
     特征序列元素先做包含处理，再找分型：向上线段出现特征序列**顶分型** → 线段结束于该顶；
     向下线段出现**底分型** → 线段结束于该底。线段最少 3 笔，找不到分型则标"未完成"延伸至末。
     ⚠️ 缠论原文的第二种情况（特征序列元素间有缺口）需次级别回抽确认，机械判定无法自证
        → 本脚本照常切分但标 `gap=true / confirm=需人工确认`，**不冒充已确认**。
     ⚠️ 不做线段破坏的递归（即线段被线段破坏后的级别递归），只做单层机械划分。
  5. 中枢：同时给两种口径 —— 线段中枢（主，连续三线段重叠）与笔中枢（辅，连续三笔重叠）。
     区间 = [max(各段低点), min(各段高点)]，要求 低 < 高；后续仍重叠则并入延伸，完全脱离即收口。
  6. 背驰：需结合 MACD 面积/前后段力度对比 + 人看图确认，**脚本不做**（R5 边界）。

产出（落 04-meta/chan-structure/，AI R/W 数据层，不碰 05-resources 只读区）：
  - {code}-chan.json      日线级别：merged K线 / 分型 / 笔 / 线段 / 线段中枢 / 笔中枢
  - {code}-chan-m30.json  30F 级别：同上（需先跑 fetch_quotes.py 生成 -m30.csv）

用法：
  python3 scripts/build_chan_structure.py 002241
  python3 scripts/build_chan_structure.py 002241 --freq m30
  python3 scripts/build_chan_structure.py 002241 --min-gap 4 --show 20
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
INV = KB_ROOT / "wiki" / "06-invest"
QUOTES = INV / "04-meta" / "quotes"
OUT_DIR = INV / "04-meta" / "chan-structure"
CST = timezone(timedelta(hours=8))


def load_quotes(code: str, freq: str = "daily") -> list[dict]:
    """读 fetch_quotes.py 产出的 K 线 CSV。freq=daily|m30。

    m30 的时间列名是 dt（含时分），日线是 date；统一映射到 date 字段供后续算法使用。
    """
    import csv
    if freq == "m30":
        p = QUOTES / f"{code}-m30.csv"
        tkey = "dt"
    elif freq == "daily":
        p = QUOTES / f"{code}-daily.csv"
        tkey = "date"
    else:
        sys.exit(f"不支持的 freq：{freq}（可选 daily / m30）")
    if not p.exists():
        sys.exit(f"缺少 {freq} 数据：{p}\n请先跑 python3 scripts/fetch_quotes.py {code}")
    rows = []
    with p.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append({
                "date": r[tkey], "open": float(r["open"]), "close": float(r["close"]),
                "high": float(r["high"]), "low": float(r["low"]),
                "volume_lots": int(r["volume_lots"]),
            })
    return rows


def merge_inclusive(bars: list[dict]) -> list[dict]:
    """K线包含处理。

    返回合并后的序列，每根带 src_indices（该合并K线包含的原始K线下标），
    便于回溯到真实日期。方向用前两根处理后K线的高点比较。
    """
    if not bars:
        return []
    merged = [{
        "date": bars[0]["date"], "high": bars[0]["high"], "low": bars[0]["low"],
        "src_indices": [0], "dir": None,
    }]
    for i in range(1, len(bars)):
        cur = bars[i]
        last = merged[-1]
        # 判断包含：cur 与 last 谁包含谁
        cur_in_last = cur["high"] <= last["high"] and cur["low"] >= last["low"]
        last_in_cur = cur["high"] >= last["high"] and cur["low"] <= last["low"]
        if not (cur_in_last or last_in_cur):
            # 无包含关系：直接入列，方向按高点比较
            d = "up" if cur["high"] > last["high"] else "down"
            merged.append({"date": cur["date"], "high": cur["high"], "low": cur["low"],
                           "src_indices": [i], "dir": d})
            continue
        # 有包含：用上一根的 dir 决定合并方向（首根无方向时按高低点推定）
        direction = last["dir"]
        if direction is None:
            prev_high = merged[-2]["high"] if len(merged) >= 2 else None
            direction = "up" if (prev_high is not None and last["high"] > prev_high) else "down"
        if direction == "up":
            new_high = max(last["high"], cur["high"])
            new_low = max(last["low"], cur["low"])
        else:
            new_high = min(last["high"], cur["high"])
            new_low = min(last["low"], cur["low"])
        merged[-1] = {
            "date": cur["date"], "high": new_high, "low": new_low,
            "src_indices": last["src_indices"] + [i], "dir": direction,
        }
    return merged


def find_fractals(merged: list[dict]) -> list[dict]:
    """三根K线定分型：中间根高点最高且低点也最高=顶；中间根低点最低且高点也最低=底。"""
    out = []
    for i in range(1, len(merged) - 1):
        a, b, c = merged[i - 1], merged[i], merged[i + 1]
        if b["high"] > a["high"] and b["high"] > c["high"] and b["low"] > a["low"] and b["low"] > c["low"]:
            out.append({"kind": "top", "idx": i, "date": b["date"], "price": b["high"]})
        elif b["low"] < a["low"] and b["low"] < c["low"] and b["high"] < a["high"] and b["high"] < c["high"]:
            out.append({"kind": "bottom", "idx": i, "date": b["date"], "price": b["low"]})
    return out


def build_strokes(fractals: list[dict], min_gap: int = 4) -> list[dict]:
    """严格老笔：分型依次扫描，保证【首尾相连 + 方向严格交替】。

    规则：
      - 同向分型：保留更极端者（顶取更高、底取更低），替换当前端点；
      - 反向分型：仅当与当前端点索引差 >= min_gap 才成笔（保证两分型 3 根K线间至少 1 根独立K线），
        成笔后端点前移，实现下一笔以此笔终点为起点（不悬空、不重复方向）；
      - 反向但间隔不足：跳过该分型，继续向后寻找（端点不动）。
    """
    if len(fractals) < 2:
        return []

    def make(a, b):
        return {
            "from_date": a["date"], "from_price": a["price"], "from_idx": a["idx"],
            "to_date": b["date"], "to_price": b["price"], "to_idx": b["idx"],
            "direction": "up" if b["price"] > a["price"] else "down",
            "amplitude_pct": round((b["price"] - a["price"]) / a["price"] * 100, 2),
            "bars": b["idx"] - a["idx"],
        }

    strokes: list[dict] = []
    cur = fractals[0]
    i = 1
    while i < len(fractals):
        f = fractals[i]
        if f["kind"] == cur["kind"]:
            more_extreme = (f["kind"] == "top" and f["price"] > cur["price"]) or \
                           (f["kind"] == "bottom" and f["price"] < cur["price"])
            if more_extreme:
                if strokes:
                    # 端点前移会改变上一笔终点 → 同步修正上一笔，保持首尾相连
                    strokes[-1]["to_date"] = f["date"]
                    strokes[-1]["to_price"] = f["price"]
                    strokes[-1]["to_idx"] = f["idx"]
                    strokes[-1]["direction"] = "up" if f["price"] > strokes[-1]["from_price"] else "down"
                    strokes[-1]["amplitude_pct"] = round(
                        (f["price"] - strokes[-1]["from_price"]) / strokes[-1]["from_price"] * 100, 2)
                    strokes[-1]["bars"] = f["idx"] - strokes[-1]["from_idx"]
                cur = f
            i += 1
            continue
        # 反向分型
        if f["idx"] - cur["idx"] >= min_gap:
            strokes.append(make(cur, f))
            cur = f
        # 间隔不足 → cur 不动，继续向后找
        i += 1
    return strokes


def _merge_feature_seq(eles: list[dict]) -> list[dict]:
    """特征序列的包含处理（与 K 线包含同构）。

    每个元素 = 一根与线段方向相反的笔，带 high/low 与来源笔下标。
    合并时方向由前两根非包含元素的高点比较决定，合并后保留全部来源笔下标。
    """
    if not eles:
        return []
    out = [{**eles[0], "stroke_idx": list(eles[0]["stroke_idx"])}]
    for e in eles[1:]:
        last = out[-1]
        e_in_last = e["high"] <= last["high"] and e["low"] >= last["low"]
        last_in_e = e["high"] >= last["high"] and e["low"] <= last["low"]
        if not (e_in_last or last_in_e):
            out.append({**e, "stroke_idx": list(e["stroke_idx"])})
            continue
        up = (out[-1]["high"] > out[-2]["high"]) if len(out) >= 2 else (e["high"] > last["high"])
        if up:
            nh, nl = max(last["high"], e["high"]), max(last["low"], e["low"])
        else:
            nh, nl = min(last["high"], e["high"]), min(last["low"], e["low"])
        out[-1] = {"high": nh, "low": nl,
                   "stroke_idx": last["stroke_idx"] + e["stroke_idx"]}
    return out


def build_segments(strokes: list[dict]) -> list[dict]:
    """线段（特征序列法机械划分）。

    向上线段：特征序列 = 线段内部的**向下笔**；序列出现顶分型 → 线段结束于该顶。
    向下线段：特征序列 = **向上笔**；出现底分型 → 线段结束于该底。
    线段至少 3 笔；无分型则标「未完成」，延伸至序列末尾。

    ⚠️ 缺口（第二种情况）需次级别回抽确认才能定论 —— 脚本照切但标 gap/confirm，不冒充已确认。
    """
    n = len(strokes)
    if n < 3:
        return []

    def open_seg(s: int) -> dict:
        st, ed = strokes[s], strokes[-1]
        return {
            "start_date": st["from_date"], "start_price": st["from_price"],
            "end_date": ed["to_date"], "end_price": ed["to_price"],
            "direction": st["direction"], "stroke_count": n - s,
            "status": "未完成（未见特征序列分型，延伸至末）",
            "fractal": None, "gap": None, "confirm": "—",
        }

    segments: list[dict] = []
    s = 0
    while s <= n - 3:
        d = strokes[s]["direction"]
        eles = []
        for k in range(s + 1, n):
            st = strokes[k]
            if st["direction"] == d:
                continue
            if d == "up":                       # 向下笔：from 是高点，to 是低点
                eles.append({"high": st["from_price"], "low": st["to_price"], "stroke_idx": [k]})
            else:                                # 向上笔：to 是高点，from 是低点
                eles.append({"high": st["to_price"], "low": st["from_price"], "stroke_idx": [k]})
        if len(eles) < 3:
            segments.append(open_seg(s))
            break

        merged = _merge_feature_seq(eles)
        hit = None
        for i in range(1, len(merged) - 1):
            a, b, c = merged[i - 1], merged[i], merged[i + 1]
            if d == "up" and b["high"] > a["high"] and b["high"] > c["high"]:
                hit = (i, "顶分型", b); break
            if d == "down" and b["low"] < a["low"] and b["low"] < c["low"]:
                hit = (i, "底分型", b); break
        if hit is None:
            segments.append(open_seg(s))
            break

        i, kind, b = hit
        a = merged[i - 1]
        # 缺口判定：向上线段看第1、2元素间是否跳空；向下对称
        gap = (d == "up" and a["high"] < b["low"]) or (d == "down" and a["low"] > b["high"])
        # 线段端点 = 该线段区间内的**极值**，不是分型元素自身的高/低。
        # 否则会出现「向上线段终点低于区间内更高点」的矛盾（实测 002241 首段：
        # 区间内 2025-12-02 到过 31.88，却把终点记在 28.83）。
        # 特征序列分型只负责回答"线段何时结束"，端点回锚到极值点。
        # 端点选择：优先回锚到区间极值（线段端点本应是区间最高/最低），
        # 但必须仍满足「线段至少 3 笔」；若极值落在前 2 笔内（多见于窗口左边界截断），
        # 则保留分型端点并显式标 endpoint_note，不伪造精确度。
        span = []
        for j in range(0, i + 2):
            span.extend(merged[j]["stroke_idx"])
        span = [k for k in span if k > s]
        if not span:
            break
        if d == "up":
            ext_k = max(span, key=lambda k: strokes[k]["from_price"])
        else:
            ext_k = min(span, key=lambda k: strokes[k]["from_price"])

        if ext_k - s + 1 >= 3:
            end_k = ext_k
            endpoint_note = "端点=区间极值"
        else:
            fk = [k for k in b["stroke_idx"] if k > s]
            end_k = fk[0] if fk else max(span)
            endpoint_note = ("⚠️ 区间极值（%.2f）落在前 2 笔内，不足 3 笔不能成段 → "
                             "端点退用特征序列分型端点（疑窗口左边界截断）"
                             % strokes[ext_k]["from_price"])
        end_price = strokes[end_k]["from_price"]
        end_date = strokes[end_k]["from_date"]
        extreme = {"price": strokes[ext_k]["from_price"], "date": strokes[ext_k]["from_date"]}

        if end_k <= s:                          # 防御：不得原地踏步
            break
        segments.append({
            "start_date": strokes[s]["from_date"], "start_price": strokes[s]["from_price"],
            "end_date": end_date, "end_price": end_price,
            "direction": d, "stroke_count": end_k - s + 1,
            "status": "已完成（特征序列%s）" % kind,
            "fractal": kind, "gap": gap,
            "extreme_price": round(extreme["price"], 2), "extreme_date": extreme["date"],
            "endpoint_note": endpoint_note,
            "confirm": "第二种情况：缺口未回补，需次级别回抽确认（脚本不代判）" if gap
                       else "第一种情况：无缺口，机械确认",
        })
        s = end_k
    return segments


def build_segment_centers(segments: list[dict]) -> list[dict]:
    """线段中枢（延伸式）：连续三线段重叠定 ZD/ZG，后续仍重叠则并入延伸，完全脱离即收口。"""
    centers: list[dict] = []
    n = len(segments)
    i = 0
    while i + 2 < n:
        trio = segments[i:i + 3]
        lows = [min(x["start_price"], x["end_price"]) for x in trio]
        highs = [max(x["start_price"], x["end_price"]) for x in trio]
        zd, zg = max(lows), min(highs)
        if zd >= zg:
            i += 1
            continue
        j = i + 3
        while j < n:
            lo = min(segments[j]["start_price"], segments[j]["end_price"])
            hi = max(segments[j]["start_price"], segments[j]["end_price"])
            if hi < zd or lo > zg:
                break
            j += 1
        centers.append({
            "start_date": segments[i]["start_date"],
            "end_date": segments[j - 1]["end_date"],
            "zd": round(zd, 2), "zg": round(zg, 2),
            "width_pct": round((zg - zd) / zd * 100, 2),
            "segment_count": j - i,
            "note": "线段中枢（未做级别递归）",
        })
        i = j
    return centers


def build_centers(strokes: list[dict]) -> list[dict]:
    """笔中枢（延伸式）：连续三笔重叠定 ZD/ZG，后续仍与区间重叠的笔并入延伸，脱离即结束。

    为什么不滑窗每 3 笔切一刀：笔首尾相连时三笔重叠几乎恒成立，滑窗会把单边趋势也切成
    一串「伪中枢」（实测滑窗法 24 笔切出 8 个）。延伸式要求中枢后出现**完全脱离**的笔才收口，
    更接近中枢「震荡区间」的本义。

    ⚠️ 口径限制（页内须如实标注）：
      - 这是**笔中枢**，粒度比线段中枢细，单边趋势中的回调笔也可能被识别为中枢 → 仅作对照口径
      - 主口径是线段中枢（见 build_segment_centers），两者都不做级别递归
      - 背驰需 MACD 面积对比 + 人工看图，脚本不做
    """
    centers: list[dict] = []
    n = len(strokes)
    i = 0
    while i + 2 < n:
        trio = strokes[i:i + 3]
        lows = [min(x["from_price"], x["to_price"]) for x in trio]
        highs = [max(x["from_price"], x["to_price"]) for x in trio]
        zd, zg = max(lows), min(highs)
        if zd >= zg:
            i += 1
            continue
        # 延伸：后续笔与本区间仍有重叠则并入
        j = i + 3
        while j < n:
            lo = min(strokes[j]["from_price"], strokes[j]["to_price"])
            hi = max(strokes[j]["from_price"], strokes[j]["to_price"])
            if hi < zd or lo > zg:      # 完全脱离 → 中枢结束
                break
            j += 1
        centers.append({
            "start_date": strokes[i]["from_date"],
            "end_date": strokes[j - 1]["to_date"],
            "zd": round(zd, 2), "zg": round(zg, 2),
            "width_pct": round((zg - zd) / zd * 100, 2),
            "stroke_count": j - i,
            "stroke_indices": list(range(i, j)),
            "note": "笔中枢（辅口径），主口径见 segment_centers",
        })
        i = j
    return centers


def compute_macd(bars: list[dict], fast: int = 12, slow: int = 26, signal: int = 9) -> list[dict]:
    """在**原始收盘价**序列上算 MACD(12,26,9)，与 K 线包含处理无关。

    为什么用原始序列：包含合并会改变 K 线根数与日期对齐，MACD 必须和真实交易日一一对应，
    否则段区间回映射到 MACD 下标会错位。
    hist 用国内软件惯例 (DIF-DEA)*2。
    """
    closes = [b["close"] for b in bars]
    if not closes:
        return []

    def ema(vals: list[float], n: int) -> list[float]:
        k = 2.0 / (n + 1)
        out = [vals[0]]
        for v in vals[1:]:
            out.append(v * k + out[-1] * (1 - k))
        return out

    e_fast, e_slow = ema(closes, fast), ema(closes, slow)
    dif = [a - b for a, b in zip(e_fast, e_slow)]
    dea = ema(dif, signal)
    return [
        {"date": b["date"], "dif": round(d, 4), "dea": round(s, 4), "hist": round((d - s) * 2, 4)}
        for b, d, s in zip(bars, dif, dea)
    ]


def _seg_strength(macd: list[dict], i0: int, i1: int, direction: str) -> dict:
    """区间 [i0,i1] 的 MACD 力度：同向柱面积（红柱/绿柱绝对值累加）+ DIF 极值。

    面积只累加**同向**柱：上涨段取 hist>0 的红柱，下跌段取 hist<0 的绿柱。
    这样「价格新高但红柱面积缩小」才是有意义的衰减信号。
    """
    i0 = max(0, i0)
    i1 = min(len(macd) - 1, i1)
    if i1 < i0:
        return {"area": 0.0, "dif_ext": None}
    window = macd[i0:i1 + 1]
    if direction == "up":
        area = sum(m["hist"] for m in window if m["hist"] > 0)
        dif_ext = max(m["dif"] for m in window)
    else:
        area = sum(-m["hist"] for m in window if m["hist"] < 0)
        dif_ext = min(m["dif"] for m in window)
    return {"area": round(area, 4), "dif_ext": round(dif_ext, 4)}


def detect_divergence(items: list[dict], bars: list[dict], macd: list[dict],
                      level: str, min_shrink_pct: float = 10.0) -> list[dict]:
    """同向力度对比（背驰的科学可复现部分）。

    口径（须在页内如实标注，勿冒充缠论完整判据）：
      - 比较对象：**相邻同向**两段（前 up 段 vs 后 up 段，中间隔一个反向段），即趋势背驰的机械近似。
        不做中枢离开段/进入段的严格趋势背驰，也不做级别递归与区间套。
      - 三个独立指标，全部输出、不隐藏：
          1) price_ext：后段是否创前段之外的新极值（up 段比终点更高 / down 段比终点更低）
          2) area：后段同向 MACD 柱面积相对前段的缩水百分比
          3) dif_ext：后段 DIF 极值相对前段是否同向衰减（up 段峰值下移 / down 段谷值上抬）
      - 判定（面积为主判据，DIF 只加强不单独定罪）：
                price_ext 成立 且 面积缩水 >= 阈值            → 「背驰候选」
                price_ext 成立 且 仅 DIF 衰减（面积反放大）   → 「背驰倾向」（降级，不算候选）
                price_ext 不成立 且 面积缩水 >= 阈值          → 「力度递减（未创新极值，非背驰）」
                其余                                          → 「无背驰」
      - ⚠️ 结论一律为**候选**：缠论背驰还要求次级别走势类型完成、「不背驰」需排除中枢扩展等，
        机械判定不可自证 → 页面标注须保留「需人工看图确认」，R5 不据此给操作建议。
    """
    if len(macd) != len(bars) or not items:
        return []
    date2idx = {b["date"]: i for i, b in enumerate(bars)}

    # 字段适配：线段用 start_*/end_*，笔用 from_*/to_* —— 统一取值，避免笔级别被静默跳过
    def _sd(it):
        return it.get("start_date") or it.get("from_date")

    def _ed(it):
        return it.get("end_date") or it.get("to_date")

    def _ep(it):
        v = it.get("end_price")
        return it.get("to_price") if v is None else v

    out: list[dict] = []
    for k in range(len(items) - 2):
        prev, curr = items[k], items[k + 2]
        if prev.get("direction") != curr.get("direction"):
            continue
        d = curr["direction"]
        p0, p1 = date2idx.get(_sd(prev)), date2idx.get(_ed(prev))
        c0, c1 = date2idx.get(_sd(curr)), date2idx.get(_ed(curr))
        if None in (p0, p1, c0, c1):
            continue
        p_prev, p_curr = _ep(prev), _ep(curr)
        if p_prev is None or p_curr is None:
            continue
        ps = _seg_strength(macd, p0, p1, d)
        cs = _seg_strength(macd, c0, c1, d)
        if not ps["area"] or ps["dif_ext"] is None or cs["dif_ext"] is None:
            continue
        shrink = (ps["area"] - cs["area"]) / ps["area"] * 100 if ps["area"] > 0 else 0.0
        price_ext = (p_curr > p_prev) if d == "up" else (p_curr < p_prev)
        dif_weaker = (cs["dif_ext"] < ps["dif_ext"]) if d == "up" else (cs["dif_ext"] > ps["dif_ext"])
        # 退化情形：段内没有同向柱（面积=0）→ 缩水率恒 100%，面积对比失效，不能当力度证据
        area_valid = cs["area"] > 0 and ps["area"] > 0
        # 面积是主判据，DIF 只能加强不能单独定罪：
        # 否则「面积放大 87%、DIF 只掉 0.011」也会被判背驰（实测踩过），与缠论本义相反。
        if not area_valid:
            verdict = "无法判定（后段无同向MACD柱，面积对比失效）"
        elif price_ext and shrink >= min_shrink_pct and dif_weaker:
            verdict = "背驰候选（面积+DIF双衰减）"
        elif price_ext and shrink >= min_shrink_pct:
            verdict = "背驰候选（仅面积缩水，DIF未同步）"
        elif price_ext and dif_weaker:
            verdict = "背驰倾向（仅DIF衰减，面积未缩水）"
        elif (not price_ext) and shrink >= min_shrink_pct:
            verdict = "力度递减（未创新极值，非背驰）"
        else:
            verdict = "无背驰"
        out.append({
            "level": level,
            "direction": d,
            "prev": {"start_date": _sd(prev), "end_date": _ed(prev),
                     "end_price": round(p_prev, 2), "macd_area": ps["area"], "dif_ext": ps["dif_ext"]},
            "curr": {"start_date": _sd(curr), "end_date": _ed(curr),
                     "end_price": round(p_curr, 2), "macd_area": cs["area"], "dif_ext": cs["dif_ext"]},
            "price_new_extreme": price_ext,
            "area_shrink_pct": round(shrink, 2),
            "dif_weaker": dif_weaker,
            "verdict": verdict,
            "note": "候选，需人工看图确认（不做级别递归/区间套）",
        })
    return out


def emit_markdown(payload: dict, show: int = 30) -> str:
    """生成结构表格 markdown 片段（供 --page 程序化写入，避免手工抄写致日期错）。

    日线与 30F 用不同标记区（CHAN_STRUCTURE / CHAN_M30），互不覆盖。
    """
    tag = "CHAN_STRUCTURE" if payload.get("freq", "daily") == "daily" else "CHAN_M30"
    strokes = payload["strokes"]
    segments = payload.get("segments", [])
    seg_centers = payload.get("segment_centers", [])
    centers = payload["centers"]
    freq = payload.get("freq", "daily")
    src = f"{payload['code']}-{freq}.csv"
    lines = [
        f"<!-- {tag}:BEGIN 由 scripts/build_chan_structure.py 生成，勿手改 -->",
        "",
        f"> 数据：`04-meta/quotes/{src}`（原始 {payload['raw_bars']} 根 → 包含合并后 "
        f"{payload['merged_bars']} 根），区间 {payload['range']['start']} ～ {payload['range']['end']}，"
        f"快照 {payload['data_point']}（{freq} 级别）。方法：{payload['method']['笔']}。",
        "",
        f"### 笔（严格老笔，共 {len(strokes)} 笔；仅登记已发生）",
        "",
        "| # | 起点日期 | 起点价 | 方向 | 终点日期 | 终点价 | 幅度 | 跨K线 |",
        "|--:|---------|-------:|:---:|---------|-------:|-----:|-----:|",
    ]
    for i, s in enumerate(strokes[-show:], start=max(1, len(strokes) - show + 1)):
        arrow = "↑" if s["direction"] == "up" else "↓"
        lines.append(
            f"| {i} | {s['from_date']} | {s['from_price']:.2f} | {arrow} | {s['to_date']} | "
            f"{s['to_price']:.2f} | {s['amplitude_pct']:+.2f}% | {s['bars']} |")

    lines += [
        "",
        f"### 线段（特征序列法，共 {len(segments)} 段；仅登记已发生）",
        "",
    ]
    if segments:
        lines += [
            "| # | 起点 | 起点价 | 方向 | 终点 | 终点价 | 笔数 | 切分依据 | 缺口 |",
            "|--:|------|-------:|:---:|------|-------:|-----:|---------|------|",
        ]
        for i, g in enumerate(segments[-show:], start=max(1, len(segments) - show + 1)):
            arrow = "↑" if g["direction"] == "up" else "↓"
            gap = "⚠️ 有缺口·待人工确认" if g.get("gap") else ("无缺口" if g.get("gap") is False else "—")
            basis = g.get("fractal") or g.get("status", "")
            lines.append(
                f"| {i} | {g['start_date']} | {g['start_price']:.2f} | {arrow} | {g['end_date']} | "
                f"{g['end_price']:.2f} | {g['stroke_count']} | {basis} | {gap} |")
    else:
        lines.append("笔数不足 3 → 无法划线段。")

    anomalies = [g for g in segments if "⚠️" in (g.get("endpoint_note") or "")]
    if anomalies:
        lines.append("")
        lines.append("> **端点异常（如实标注，未掩盖）**：")
        for g in anomalies:
            lines.append(f"> - {g['start_date']} 起的{g['direction']}段：端点 {g['end_price']:.2f}，"
                         f"但区间极值为 **{g['extreme_price']:.2f}（{g['extreme_date']}）** —— {g['endpoint_note']}")

    lines += [
        "",
        f"### 线段中枢（主口径；共 {len(seg_centers)} 个）",
        "",
    ]
    if seg_centers:
        lines += [
            "| # | 起 | 止 | ZD（下沿） | ZG（上沿） | 宽度 | 线段数 |",
            "|--:|----|----|----------:|----------:|-----:|-------:|",
        ]
        for i, c in enumerate(seg_centers, 1):
            lines.append(
                f"| {i} | {c['start_date']} | {c['end_date']} | {c['zd']:.2f} | {c['zg']:.2f} | "
                f"{c['width_pct']:.2f}% | {c['segment_count']} |")
    else:
        lines.append("未形成三线段重叠 → 无线段中枢。")

    lines += [
        "",
        f"### 笔中枢（辅口径；共 {len(centers)} 个）",
        "",
    ]
    if centers:
        lines += [
            "| # | 起 | 止 | ZD（下沿） | ZG（上沿） | 宽度 | 笔数 |",
            "|--:|----|----|----------:|----------:|-----:|-----:|",
        ]
        for i, c in enumerate(centers, 1):
            lines.append(
                f"| {i} | {c['start_date']} | {c['end_date']} | {c['zd']:.2f} | {c['zg']:.2f} | "
                f"{c['width_pct']:.2f}% | {c['stroke_count']} |")
    else:
        lines.append("本区间未形成三笔重叠 → 无笔中枢。")
    lines += [
        "",
        "---",
        "",
        f"### 背驰力度对比（MACD 12,26,9；判定为**候选**，需人工看图确认）",
        "",
    ]
    divs = payload.get("divergences", [])
    cands = [d for d in divs if d["verdict"].startswith("背驰候选")]
    leans = [d for d in divs if d["verdict"].startswith("背驰倾向")]
    # 只铺「有结论的」：候选 + 倾向 全列，力度递减取最近 3 条做对照。
    # 全量 30+ 行在 Obsidian 里横向滚到看不清，且「无背驰」行没有信息增量。
    show_rows = cands + leans + [d for d in divs if d["verdict"].startswith("力度递减")][-3:]
    if show_rows:
        lines += [
            "| 级别 | 方向 | 前段（区间 → 终点） | 前段面积/DIF | 后段（区间 → 终点） | 后段面积/DIF | 创新极值 | 面积变化 | 判定 |",
            "|:---:|:---:|-------------------|:-----------:|-------------------|:-----------:|:------:|-------:|------|",
        ]
        for d in show_rows:
            arrow = "↑" if d["direction"] == "up" else "↓"
            p, c = d["prev"], d["curr"]
            tick = lambda b: "✅" if b else "❌"
            lines.append(
                f"| {d['level']} | {arrow} | {p['start_date']}→{p['end_date']} @{p['end_price']:.2f} | "
                f"{p['macd_area']:.2f} / {p['dif_ext']:+.3f} | "
                f"{c['start_date']}→{c['end_date']} @{c['end_price']:.2f} | "
                f"{c['macd_area']:.2f} / {c['dif_ext']:+.3f} | "
                f"{tick(d['price_new_extreme'])} | {d['area_shrink_pct']:+.2f}% | {d['verdict']} |")
        if cands:
            lines += ["", "> **背驰候选 %d 处**：%s" % (len(cands), "；".join(
                f"{d['level']}{'顶' if d['direction'] == 'up' else '底'}背驰"
                f"（{d['curr']['end_date']} 止 @{d['curr']['end_price']:.2f}，面积缩水 "
                f"{d['area_shrink_pct']:.1f}%，DIF {d['prev']['dif_ext']:+.3f}→{d['curr']['dif_ext']:+.3f}）"
                for d in cands))]
    else:
        lines.append("同向相邻段不足两对 → 无可比区间。")
    lines += [
        "",
        f"> 口径：仅比较**相邻同向两段**（中间隔一反向段），是趋势背驰的机械近似；"
        f"不做级别递归、不做区间套、不判买卖点。面积 = 段内同向 MACD 柱绝对值累加，"
        f"缩水阈值 {payload.get('macd_params', {}).get('min_shrink_pct', 10):.0f}%。"
        f"**结论为候选，须人工看图确认**（R5：只登记已发生力度衰减，不据此给操作建议）。",
        "",
        f"> 分型 {len(payload['fractals'])} 个（三根K线定顶/底）。",
        "> 口径限制：线段用特征序列分型机械切分，**有缺口的第二种情况需次级别回抽确认**（已标 ⚠️，不代判）；"
        "未做线段破坏的级别递归。线段中枢为主口径，笔中枢仅作对照。",
        "",
        f"<!-- {tag}:END -->",
    ]
    return "\n".join(lines)


def patch_page(page_path: Path, md: str, tag: str = "CHAN_STRUCTURE") -> bool:
    """把生成的片段替换进页面标记区段。无标记则返回 False（不强行插入）。"""
    if not page_path.exists():
        return False
    text = page_path.read_text(encoding="utf-8")
    begin, end = f"<!-- {tag}:BEGIN", f"<!-- {tag}:END -->"
    b = text.find(begin)
    e = text.find(end)
    if b == -1 or e == -1:
        return False
    text = text[:b] + md + text[e + len(end):]
    page_path.write_text(text, encoding="utf-8")
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code", nargs="?", default="002241")
    ap.add_argument("--freq", default="daily", choices=["daily", "m30"], help="级别：daily（默认）或 m30（30F）")
    ap.add_argument("--min-gap", type=int, default=4, help="严格老笔分型索引最小间隔，默认4")
    ap.add_argument("--show", type=int, default=12, help="打印最近 N 条结构")
    ap.add_argument("--div-min-shrink", type=float, default=10.0,
                    help="背驰判定：后段 MACD 同向柱面积相对前段的最小缩水百分比，默认 10")
    ap.add_argument("--page", help="可选：把结构表格写入该页面的 CHAN_STRUCTURE 标记区段")
    args = ap.parse_args()

    code = args.code
    bars = load_quotes(code, args.freq)
    merged = merge_inclusive(bars)
    fractals = find_fractals(merged)
    strokes = build_strokes(fractals, args.min_gap)
    segments = build_segments(strokes)
    segment_centers = build_segment_centers(segments)
    centers = build_centers(strokes)
    macd = compute_macd(bars)
    div_seg = detect_divergence(segments, bars, macd, "线段", args.div_min_shrink)
    div_stroke = detect_divergence(strokes, bars, macd, "笔", args.div_min_shrink)
    divergences = div_seg + div_stroke

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(CST).isoformat(timespec="seconds")
    out_path = OUT_DIR / (f"{code}-chan.json" if args.freq == "daily" else f"{code}-chan-{args.freq}.json")
    payload = {
        "code": code, "freq": args.freq, "built_at": now,
        "data_point": bars[-1]["date"] if bars else "",
        "raw_bars": len(bars), "merged_bars": len(merged),
        "range": {"start": bars[0]["date"], "end": bars[-1]["date"]} if bars else {},
        "method": {
            "笔": f"严格老笔：顶底交替 + 分型中心索引差 >= {args.min_gap}（≥3 根分型K线之间至少 1 根独立K线）",
            "线段": "特征序列法：向上线段取向下笔为特征序列找顶分型，向下线段取向上笔找底分型；"
                    "最少 3 笔；有缺口的第二种情况标 gap 待人工确认；不做线段破坏的级别递归",
            "中枢": "线段中枢（主，延伸式：三线段重叠定 ZD/ZG，后续重叠并入至完全脱离）+ "
                    "笔中枢（辅，三笔重叠），两者均未做级别递归",
            "背驰": f"MACD(12,26,9) 同向段力度对比：相邻同向两段比较「价格是否创新极值 + "
                    f"同向柱面积缩水（阈值 {args.div_min_shrink:.0f}%）+ DIF 极值是否衰减」，"
                    f"结论一律为**候选**，不做级别递归/区间套，需人工看图确认",
        },
        "fractals": fractals,
        "strokes": strokes,
        "segments": segments,
        "segment_centers": segment_centers,
        "centers": centers,
        "macd_params": {"fast": 12, "slow": 26, "signal": 9, "min_shrink_pct": args.div_min_shrink},
        "divergences": divergences,
        "compliance": "R5 只登记已发生结构，不预测方向、不判买卖点、不回写价值锚点",
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    gap_n = sum(1 for g in segments if g.get("gap"))
    print(f"[{code} {args.freq}] 原始 {len(bars)} 根 → 合并 {len(merged)} 根 | 分型 {len(fractals)} | "
          f"笔 {len(strokes)} | 线段 {len(segments)}（有缺口 {gap_n}） | "
          f"线段中枢 {len(segment_centers)} | 笔中枢 {len(centers)}")
    print(f"区间 {payload['range']['start']} ～ {payload['range']['end']}")
    print(f"\n最近 {args.show} 线段（特征序列法，仅已发生）:")
    for g in segments[-args.show:]:
        arrow = "↑" if g["direction"] == "up" else "↓"
        note = " ⚠️缺口待确认" if g.get("gap") else ""
        print(f"  {g['start_date']} {g['start_price']:>8.2f} {arrow} {g['end_date']} {g['end_price']:>8.2f}  "
              f"{g['stroke_count']} 笔 · {g.get('fractal') or g['status']}{note}")
    if segment_centers:
        print(f"\n线段中枢（主口径）:")
        for c in segment_centers:
            print(f"  {c['start_date']} ～ {c['end_date']}  ZD {c['zd']:.2f} / ZG {c['zg']:.2f}  "
                  f"宽度 {c['width_pct']:.2f}%  {c['segment_count']} 线段")
    else:
        print("\n线段中枢：未形成三线段重叠 → 无")

    cands = [d for d in divergences if d["verdict"].startswith("背驰候选")]
    print(f"\n背驰力度对比（MACD 12,26,9；候选需人工确认）: 共比对 {len(divergences)} 对，候选 {len(cands)} 处")
    for d in divergences[-args.show:]:
        arrow = "↑" if d["direction"] == "up" else "↓"
        p, c = d["prev"], d["curr"]
        print(f"  [{d['level']}] {arrow} 前 {p['start_date']}～{p['end_date']} 止 {p['end_price']:.2f} "
              f"面积 {p['macd_area']:.2f} DIF {p['dif_ext']:+.3f}")
        print(f"       后 {c['start_date']}～{c['end_date']} 止 {c['end_price']:.2f} "
              f"面积 {c['macd_area']:.2f} DIF {c['dif_ext']:+.3f} "
              f"| 新极值 {'是' if d['price_new_extreme'] else '否'} 缩水 {d['area_shrink_pct']:+.2f}% "
              f"→ {d['verdict']}")
    print(f"\n完成 → {out_path}")

    if args.page:
        md = emit_markdown(payload)
        tag = "CHAN_STRUCTURE" if args.freq == "daily" else "CHAN_M30"
        if patch_page(Path(args.page), md, tag):
            print(f"已写入页面标记区段 [{tag}] → {args.page}")
        else:
            print(f"⚠️ 页面未找到 {tag} 标记，未写入 → {args.page}")


if __name__ == "__main__":
    main()
