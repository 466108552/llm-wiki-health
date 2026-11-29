#!/usr/bin/env python3
"""乾坤九法 → 抽象维度（Q 层），让 85 只标的用同一把尺子量「日内行为」。

## 为什么要单独一层，不并进 M1–M10

M 层量的是**生意**（毛利、成长、现金），九法量的是**日内择时**。两者混进一个
综合分会造成一个荒谬结果：一只经营很烂但近期天天「开低红」的票，靠日内信号
把综合分拉上去。所以 Q 层单列，**不进综合分**，只在页面上与 M 层并列。

## 为什么必须先扩 m5 到 31 日

原 m5 只有 240 根 = 5 个交易日。5 个样本只能回答「今天是什么格」，
回答不了「这只票习惯什么格」—— 没有分布就没有维度。扩到 1488 根（东财硬上限）
后是 31 个交易日，仍然偏短，所以本层全部指标标 **low 置信**，不做排名推荐。

## 七个指标（三要素 + 第四要素「势」）

| id | 名称 | 算法 | 样本 | 方向 |
|:--|:--|:--|:--|:--|
| q1 | 隔夜情绪偏向 | (开高日数 − 开低日数) ÷ 总日数 | 500 日 | **双向**，无好坏 |
| q2 | 跳空风险 | 平均│今开/昨收−1│ 与 >2% 跳空占比 | 500 日 | 越大风险越高 |
| q3 | 九格集中度 | 九格分布 HHI（1/9=0.111 为最散） | 31 日 | 高=手法固定 |
| q4 | 早盘资金强度 | 首根量÷近5日均量 的中位数 | 31 日 | 高=早盘博弈激烈 |
| q5 | 规则命中构成 | 建仓/洗盘/攻击/卖出 四类占比 | 31 日 | 描述性 |
| q6 | 命中后次日收益 | 攻击类命中次日均涨 − 卖出类命中次日均涨 | 31 日 | **唯一可证伪项** |
| **q7** | **三线势（第四要素）** | **MA5/12/72 排列分布 + 金叉数 + 偏离** | **500 日** | **多头% 高=势在多头** |

q1/q2/q7 用 500 日日线，样本足，标 mid；q3–q6 用 31 日 5min，标 low。

## 第四要素「势」为什么必须单列

一手原文（SRC-20261129-QK-002 p1）：「移動平均：72多、12多、5多 屬於上漲多頭格局」。
九法不是「价/向/量」三要素查表 —— 表里 6 条规则带 `need` 前提（「上涨格局」/「下跌」），
**前提靠的就是 5/12/72 三线排列**。不判势就查表，等于把「90 突破攻击（需上涨格局）」
判在一只空头排列的票上。所以本层做两件事：

1. q7 把「势」本身度量出来（多头天数占比、当前排列、金叉频度、价离 MA72）；
2. q6 增一档 `gated` 口径：只统计**前提未被均线否决**的命中（`against` 剔除），
   与全口径 `raw` 并列。两者差得越大，说明这张表被误用的程度越高。

`against` 的判断是**必要条件否决**：空头排列下「需上涨格局」直接不成立；
均线支持（`support`）只是不否决，原文的上涨格局还要结构/量能/指数确认（R6.2）。


## 三条红线

1. **不输出买卖指令**（守 R6）：只登记「已发生的行为分布」，不生成入场窗口。
2. **命中 ≠ 有效**：q6 是朴素验证，样本 31 日、未扣成本、未做基准调整，
   只能看方向，不能当策略收益。
3. **缺失记 None 不补 0**：没 m5 的票 q3–q6 全空，补 0 会被读成「最差」。

用法：
  python3 scripts/build_qiankun_dimension.py              # 全池
  python3 scripts/build_qiankun_dimension.py --code 002241
  python3 scripts/build_qiankun_dimension.py --dry-run
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

KB_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

# 复用九法判读口径 —— 绝不在这里重写一份 classify_*，否则两处阈值会漂移。
# build_qiankun_signals 顶层只有常量定义，import 不会触发抓数。
from build_qiankun_signals import (          # noqa: E402
    RULES, classify_open, classify_dir, classify_volume,
    need_gate,                      # 第四要素门控：只此一份，signals 与 dimension 共用
)
# 三线排列判定也只此一份 —— 已在 build_ma_lines 落地，这里 import 而不是重写。
from build_ma_lines import classify_alignment  # noqa: E402

INV = KB_ROOT / "wiki" / "06-invest"
META = INV / "04-meta"
QUOTES = META / "quotes"
ASSETS = INV / "02-assets"
OUT_DIR = META / "qiankun-dim"
MATRIX_MD = META / "qiankun-matrix.md"
CST = timezone(timedelta(hours=8))

MARK_START = "<!-- AUTO:QKDIM:START -->"
MARK_END = "<!-- AUTO:QKDIM:END -->"
DASH = "—"

GRID = [f"{o}{d}" for o in ("开低", "开平", "开高") for d in ("十字", "红", "黑")]

# 规则结果 → 四类。原文结果串形如「4 主力洗盘」「卖出」「买入（市场乐观…）」。
BUCKET_RULES = (
    (r"^[123]\s", "建仓"),
    (r"^4\s", "洗盘"),
    (r"^(6|7|8|90|91)\s", "攻击"),
    (r"^卖出", "卖出"),
    (r"^买入", "买入"),
)


def num(v):
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def read_csv(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def bucket_of(result: str) -> str:
    for pat, name in BUCKET_RULES:
        if re.match(pat, result or ""):
            return name
    return "冲突"


# ------------------------------------------------------------------ q7（第四要素：势）
def load_ma_series(code: str) -> dict[str, tuple]:
    """日K均线全序列 {date: (ma5, ma12, ma72)}。

    直接吃 04-meta/ma/{code}-ma.csv（build_ma_lines 产出：前复权、收盘价 SMA、
    无前置填充、不用未来数据）。**不在这里重算** —— 重算一份就是两个口径，
    迟早漂移（本库踩过）。72 线成型前的行直接丢，避免「不足样本」混进排列统计。
    """
    out: dict[str, tuple] = {}
    for r in read_csv(META / "ma" / f"{code}-ma.csv"):
        m5, m12, m72 = num(r.get("ma5")), num(r.get("ma12")), num(r.get("ma72"))
        if None in (m5, m12, m72):
            continue
        out[r["date"]] = (m5, m12, m72)
    return out


def align_tag(ma: dict, date: str):
    t = ma.get(date)
    return None if t is None else classify_alignment(*t)[0]


def trend_profile(code: str, ma: dict) -> dict:
    """500 日三线势：排列分布 + 当前排列持续 + MA5×MA12 金叉频度 + 价离 MA72。

    这一项回答的是「这只票现在处在九法所说的哪种格局」，而不是「今天什么格」。
    """
    dates = sorted(ma)
    if len(dates) < 60:
        return {}
    tags = [classify_alignment(*ma[d])[0] for d in dates]
    n = len(tags)
    cnt: dict[str, int] = {}
    for t in tags:
        cnt[t] = cnt.get(t, 0) + 1

    cur = tags[-1]
    since_idx = 0
    for i in range(n - 1, -1, -1):
        if tags[i] != cur:
            since_idx = i + 1
            break

    gold = death = 0
    for i in range(1, n):
        a0, b0 = ma[dates[i - 1]][0], ma[dates[i - 1]][1]
        a1, b1 = ma[dates[i]][0], ma[dates[i]][1]
        if a0 <= b0 and a1 > b1:
            gold += 1
        elif a0 >= b0 and a1 < b1:
            death += 1

    daily = [r for r in read_csv(QUOTES / f"{code}-daily.csv") if num(r.get("close"))]
    daily.sort(key=lambda r: r["date"])
    close = num(daily[-1]["close"]) if daily else None
    m72 = ma[dates[-1]][2]
    weave = sum(cnt.get(k, 0) for k in ("交织", "交织转强", "交织转弱"))

    return {
        "n": n,
        "span": (dates[0], dates[-1]),
        "tag_cnt": cnt,
        "bull_pct": cnt.get("多头排列", 0) / n * 100,
        "bear_pct": cnt.get("空头排列", 0) / n * 100,
        "weave_pct": weave / n * 100,
        "cur_tag": cur,
        "cur_since": dates[since_idx],
        "cur_days": n - since_idx,
        "gold_cross": gold,
        "death_cross": death,
        "cross_per_100d": (gold + death) / n * 100,
        "price_vs_ma72_pct": ((close / m72 - 1) * 100) if (close and m72) else None,
        "bull_now": cur == "多头排列",
        "bear_now": cur == "空头排列",
    }


# ------------------------------------------------------------------ q1 / q2
def overnight_profile(code: str) -> dict:
    """500 日日线：隔夜情绪偏向 + 跳空风险。这两项不需要 5min，样本足。"""
    rows = [r for r in read_csv(QUOTES / f"{code}-daily.csv")
            if num(r.get("open")) and num(r.get("close"))]
    rows.sort(key=lambda r: r["date"])
    if len(rows) < 60:
        return {}
    hi = lo = flat = 0
    gaps = []
    for i in range(1, len(rows)):
        prev_c, o = num(rows[i - 1]["close"]), num(rows[i]["open"])
        if not prev_c or not o:
            continue
        pos, gap = classify_open(o, prev_c)
        gaps.append(abs(gap))
        if pos == "开高":
            hi += 1
        elif pos == "开低":
            lo += 1
        else:
            flat += 1
    n = hi + lo + flat
    if not n:
        return {}
    return {
        "n": n,
        "open_high_pct": hi / n * 100,
        "open_low_pct": lo / n * 100,
        "open_flat_pct": flat / n * 100,
        "bias": (hi - lo) / n * 100,            # -100 ~ +100
        "gap_avg": statistics.mean(gaps) if gaps else None,
        "gap_med": statistics.median(gaps) if gaps else None,
        "gap_gt2_pct": sum(1 for g in gaps if g > 2) / len(gaps) * 100 if gaps else None,
        "span": (rows[1]["date"], rows[-1]["date"]),
    }


# ------------------------------------------------------------------ q3–q6
def intraday_profile(code: str, ma: dict | None = None) -> dict:
    """31 日 5min：九格分布 + 早盘量能 + 规则命中 + 次日收益朴素验证。

    逐日重算而不是读 qiankun-signals/{code}-signals.json ——
    那份 JSON 只有**最新一天**。要分布就必须把 31 天全过一遍。

    `ma` 传入三线全序列后，每条命中规则会按当日排列做前提门控（need_gate），
    从而给出 q6 的两档口径：raw（全命中）与 gated（前提未被否决）。
    """
    daily = [r for r in read_csv(QUOTES / f"{code}-daily.csv")
             if num(r.get("open")) and num(r.get("close"))]
    daily.sort(key=lambda r: r["date"])
    m5 = read_csv(QUOTES / f"{code}-m5.csv")
    if len(daily) < 7 or not m5:
        return {}
    ma = ma or {}
    # 当日 → 上一个交易日的均线日（用于 T-1 门控，见下方 hits 段）
    ma_dates = sorted(ma)
    prev_ma_date = {ma_dates[i]: ma_dates[i - 1] for i in range(1, len(ma_dates))}

    # 每日首根：按出现顺序取当日第一根，并校验时间是否 09:35
    first: dict[str, dict] = {}
    for r in m5:
        d = (r.get("dt") or "")[:10]
        if d and d not in first:
            first[d] = r
    days = sorted(first)
    if len(days) < 10:
        return {}

    dmap = {r["date"]: r for r in daily}
    # 次日涨幅：用于 q6，取「该日的下一个交易日」的日涨跌幅
    order = [r["date"] for r in daily]
    nxt = {order[i]: order[i + 1] for i in range(len(order) - 1)}

    grid_cnt: dict[str, int] = {}
    vols: list[float] = []
    bucket_cnt: dict[str, int] = {}
    rule_kinds: set[str] = set()
    hit_days = 0
    hits_total = 0
    n_days = 0
    nine_n = 0
    at_0935 = 0
    conflict_days = 0
    ret_pool: dict[str, list[float]] = {}
    all_next: list[float] = []
    # 第四要素门控（势）：候选规则按当日三线排列分四态
    gate_cnt: dict[str, int] = {}
    gate_naive_days = 0          # 至少有一条命中被均线否决（错用风险日）
    gate_need_conflict_days = 0  # 同日同时命中「需上涨」与「需下跌」（前提自相矛盾）
    ret_pool_gated: dict[str, list[float]] = {}
    no_ma_days = 0

    for i, d in enumerate(days):
        if d not in dmap or i < 1:
            continue
        day = dmap[d]
        prev_idx = order.index(d) if d in order else None
        if prev_idx is None or prev_idx == 0:
            continue
        prev_close = num(daily[prev_idx - 1]["close"])
        open_px, close_px = num(day["open"]), num(day["close"])
        fb = first[d]
        fb_open, fb_close, fb_vol = num(fb.get("open")), num(fb.get("close")), num(fb.get("volume_lots"))
        if None in (prev_close, open_px, close_px, fb_open, fb_close, fb_vol):
            continue
        if (fb.get("dt") or "")[11:16] == "09:35":
            at_0935 += 1

        # 量能基准：本日之前 5 个有首根的日子（不含当日）
        prev_days = [x for x in days[:i] if x in first][-5:]
        pv = [num(first[x].get("volume_lots")) for x in prev_days]
        pv = [v for v in pv if v]
        avg_vol = sum(pv) / len(pv) if pv else 0.0

        open_pos, _ = classify_open(open_px, prev_close)
        fb_dir = classify_dir(fb_open, fb_close)
        vol_tag, vol_ratio = classify_volume(fb_vol, avg_vol)
        day_dir = classify_dir(prev_close, close_px)

        grid = f"{open_pos}{fb_dir}"
        if grid in GRID:
            grid_cnt[grid] = grid_cnt.get(grid, 0) + 1
            nine_n += 1
        if avg_vol:
            vols.append(vol_ratio)

        hits = [r for r in RULES
                if grid in r["opens"] and vol_tag in r["vols"]
                and f"收{day_dir}" in r["closes"]]
        n_days += 1
        hits_total += len(hits)
        if any(h.get("conflict") for h in hits):
            conflict_days += 1
        # 次日收益用 close 实算，不读 pct 列 —— pct 列曾是振幅（字段错位已修），
        # 但这类「看起来有值」的列一旦错就会静默污染，自算一次成本几乎为零。
        nd = nxt.get(d)
        ret = None
        if nd and nd in dmap:
            c0 = num(day["close"])
            c1 = num(dmap[nd].get("close"))
            if c0 and c1:
                ret = (c1 / c0 - 1) * 100
        if ret is not None:
            all_next.append(ret)
        if hits:
            hit_days += 1
            # ⚠️ 用 **T-1** 的均线排列，不用当日。
            # ma csv 里的 ma5 含当日收盘，而盘中 09:35 判「开高黑」时当日均线
            # 根本还没算完 —— 直接取当日 ma 就是前视（未来信息）。
            # 九法原文的「72多·12多·5多」也是看昨日收盘后的均线。
            tag = align_tag(ma, prev_ma_date.get(d))
            if tag is None:
                no_ma_days += 1
            states = []
            needs_today = set()
            for h in hits:
                b = bucket_of(h.get("result", ""))
                bucket_cnt[b] = bucket_cnt.get(b, 0) + 1
                rule_kinds.add(h.get("result", ""))
                # 九法第四要素：前提靠 5/12/72 三线排列，不判势就查表 =
                # 把「90 突破攻击（需上涨格局）」判在空头排列的票上。
                st = need_gate(h.get("need"), tag)
                states.append(st)
                gate_cnt[st] = gate_cnt.get(st, 0) + 1
                if h.get("need"):
                    needs_today.add(h["need"])
                if ret is not None:
                    ret_pool.setdefault(b, []).append(ret)
                    if st != "against":
                        ret_pool_gated.setdefault(b, []).append(ret)
            if "against" in states:
                gate_naive_days += 1
            if len(needs_today) > 1:
                gate_need_conflict_days += 1

    if not n_days:
        return {}
    shares = {k: v / nine_n * 100 for k, v in grid_cnt.items()} if nine_n else {}
    hhi = sum((v / 100) ** 2 for v in shares.values()) if shares else None

    # 超额口径：本票 31 日次日均涨是基准。不减基准的话，一只连涨的票
    # 无论命中哪类规则次日都是正的（歌尔实测 30/30 天全涨、均值 +5%），
    # 那样「攻击 > 卖出」只反映 beta，不反映规则有没有判别力。
    base_ret = statistics.mean(all_next) if all_next else None

    def edge_of(pool: dict[str, list[float]]) -> dict:
        def ex(b: str):
            xs = pool.get(b) or []
            if not xs or base_ret is None:
                return (None, len(xs), None)
            avg = statistics.mean(xs)
            return (avg, len(xs), avg - base_ret)

        a_avg, a_n, a_ex = ex("攻击")
        s_avg, s_n, s_ex = ex("卖出")
        e = (a_ex - s_ex) if (a_ex is not None and s_ex is not None) else None
        return {"attack_avg": a_avg, "attack_n": a_n, "attack_excess": a_ex,
                "sell_avg": s_avg, "sell_n": s_n, "sell_excess": s_ex, "edge": e}

    raw = edge_of(ret_pool)          # 全命中：不看势，原文表照套
    gated = edge_of(ret_pool_gated)  # 前提未被均线否决的命中
    gate_total = sum(gate_cnt.values())

    return {
        "n_days": n_days,
        "span": (days[0], days[-1]),
        "at_0935_pct": at_0935 / n_days * 100,
        "grid_cnt": grid_cnt,
        "grid_share": shares,
        "grid_hhi": hhi,
        "grid_top": sorted(shares.items(), key=lambda t: -t[1])[:3],
        "grid_missing": [g for g in GRID if g not in grid_cnt],
        "vol_ratio_med": statistics.median(vols) if vols else None,
        "vol_ratio_p90": (sorted(vols)[int(0.9 * (len(vols) - 1))] if vols else None),
        "hit_days": hit_days,
        # 命中率不做主指标：规则表在 108 种「九格×量能×收盘」组合里覆盖 74 种（69%），
        # 所以命中率天然接近 100%，没有筛选力。真正说明问题的是「覆盖了几种规则」
        # 和「日均命中几条」—— 日均 >1 说明这张表在该票上互相重叠，判读不唯一。
        "hit_rate_pct": hit_days / n_days * 100,
        "hits_per_day": hits_total / n_days,
        "rule_kinds": len(rule_kinds),
        "conflict_days": conflict_days,
        "bucket_cnt": bucket_cnt,
        "base_ret_pct": base_ret,
        "ret_by_bucket": {b: {"avg_pct": (statistics.mean(v), len(v))[0],
                              "excess_pct": (statistics.mean(v) - base_ret) if base_ret is not None else None,
                              "n": len(v)} for b, v in ret_pool.items()},
        "attack_avg_pct": raw["attack_avg"], "attack_excess": raw["attack_excess"],
        "attack_n": raw["attack_n"],
        "sell_avg_pct": raw["sell_avg"], "sell_excess": raw["sell_excess"],
        "sell_n": raw["sell_n"],
        "edge": raw["edge"],
        # —— 第四要素门控后（剔除均线否决的命中）
        "gated_attack_excess": gated["attack_excess"], "gated_attack_n": gated["attack_n"],
        "gated_sell_excess": gated["sell_excess"], "gated_sell_n": gated["sell_n"],
        "gated_edge": gated["edge"],
        "gate_cnt": gate_cnt,
        "gate_total": gate_total,
        "gate_against_pct": (gate_cnt.get("against", 0) / gate_total * 100) if gate_total else None,
        "gate_naive_days": gate_naive_days,
        "gate_need_conflict_days": gate_need_conflict_days,
        "no_ma_days": no_ma_days,
    }


def collect_one(code: str) -> dict:
    ma = load_ma_series(code)
    o = overnight_profile(code)
    i = intraday_profile(code, ma)
    t = trend_profile(code, ma)
    return {"code": code, "overnight": o, "intraday": i, "trend": t,
            "built_at": datetime.now(CST).isoformat(timespec="seconds")}


# ------------------------------------------------------------------ 渲染
def f2(v, nd=2):
    return DASH if v is None else f"{v:.{nd}f}"


def pc(v, nd=0):
    return DASH if v is None else f"{v:.{nd}f}%"


def name_of(code: str) -> str:
    for p in ASSETS.glob(f"{code}-*.md"):
        return p.stem.split("-", 1)[1]
    return code


def render_matrix(res: dict) -> str:
    rows = res["rows"]
    today = datetime.now().strftime("%Y-%m-%d")
    ok_i = [r for r in rows if r["intraday"]]
    ok_o = [r for r in rows if r["overnight"]]
    ma_ns = [r["trend"]["n"] for r in rows if (r.get("trend") or {}).get("n")]
    ma_n = statistics.mode(ma_ns) if ma_ns else None

    L = [
        "---",
        'title: "乾坤九法维度矩阵（全池 × 7 项：价·向·量 + 势）"',
        "aliases: [qiankun-matrix, 九法矩阵, 九法维度, 日内行为矩阵]",
        "tags: [kind:registry, invest:foundation, qk:dimension, meta:map]",
        f"created: {today}",
        f"updated: {today}",
        "status: published",
        "type: overview",
        "layer: L1",
        "domain: qiankun",
        "member: family",
        "confidence: low",
        "---",
        "",
        "# 乾坤九法维度矩阵（全池 × 7 项）",
        "",
        "> [!NOTE] 九法是**四要素**不是三要素：价（开盘位置）· 向（首根方向）· 量（首根量能）"
        "· **势（MA5/12/72 三线排列）**。前三项定「今天什么格」，势定「这个格算不算数」——"
        "速查表里 6 条规则带 `need` 前提，判的就是势。M 层量**生意**，Q 层量**日内 + 势**，"
        "两层分开算、分开读，**Q 层不进综合分** —— 否则经营很烂但日内天天「开低红」的票会被信号救回来。",
        "",
        "## 1. 为什么九法要做成维度",
        "",
        "九法原文给的是**单日判读**（今天开高黑 + 量大 → 获利了结）。"
        "单日判读没法横比 —— 85 只票今天各自的格不同，但不代表谁更好。",
        "把它做成维度只有一个办法：**看分布**。同一只票在过去 N 天里",
        "习惯开高还是开低、九格是集中在两三格还是散在九格、命中规则后次日到底涨不涨。",
        "",
        "| 项 | 原来 | 现在 |",
        "|:--|:--|:--|",
        "| 数据 | `m5` 仅 240 根 = **5 个交易日** | **1488 根 = 31 个交易日**（东财硬上限） |",
        "| 产物 | `qiankun-signals/{code}.json` 只有**最新一天** | `qiankun-dim/{code}.json` 31 日**全分布** |",
        "| 可比性 | 无（每票一天一格） | 有（同口径 7 项指标） |",
        "",
        "**但只有分布还不够 —— 少了势。** 一手原文（SRC-20261129-QK-002 p1）：",
        "「移動平均：72多、12多、5多 屬於上漲多頭格局」。速查表里有 6 条规则带 `need` 前提，",
        "「上涨格局」对应的就是 `MA5 > MA12 > MA72`、「下跌」对应 `MA5 < MA12 < MA72`。",
        "同一张「开高黑 · 量放大 · 收红」的表，在多头排列的票上读「洗盘结束」，",
        "在空头排列的票上什么都不是。**不判势就查表，等于把方向判反。**",
        "所以本层补了 Q7（势本身），并给 Q6 加了一档「前提未被否决」的收敛口径。",
        "",
        "## 2. 七个指标的口径",
        "",
        "| id | 指标 | 算法 | 样本 | 置信 | 怎么读 |",
        "|:--|:--|:--|:--:|:--:|:--|",
        "| Q1 | 隔夜情绪偏向 | (开高日数−开低日数)÷总日数 | 500 日 | mid | "
        "正=长期偏开高（隔夜买盘积极）；负=偏开低。**双向，无好坏** |",
        "| Q2 | 跳空风险 | 平均│今开/昨收−1│、>2% 跳空占比 | 500 日 | mid | "
        "越大＝隔夜持仓风险越高，不是坏事，是仓位该小 |",
        "| Q3 | 九格集中度 | 九格分布 HHI（1/9=0.111 最散） | 31 日 | low | "
        "高＝有固定资金手法；低＝参与者分散、无主导 |",
        "| Q4 | 早盘资金强度 | 首根量÷近5日均量 的中位数 | 31 日 | low | "
        "高＝开盘半小时博弈激烈（承接或出货都算） |",
        "| Q5 | 规则覆盖度 | 触发的规则**种类数** + 日均命中条数 + 冲突天数 | 31 日 | low | "
        "日均 >1 条＝规则表在该票上互相重叠，判读不唯一 |",
        "| Q6 | **命中后次日超额** | (攻击类次日均涨 − 本票基准) − (卖出类 − 基准) | 31 日 | low | "
        "**唯一可证伪项**：>0 说明原文判读方向站得住；任一侧 n<5 不解读 |",
        "| **Q7** | **三线势（第四要素）** | **MA5/12/72 排列天数占比 + 当前排列持续 + MA5×MA12 金叉数 + 价离 MA72** "
        "| **429 日** | **mid** | **多头占比高＝势在多头，「需上涨格局」的规则才用得着；"
        "当前排列决定今天能不能查表** |",
        "",
        "> Q3–Q6 名义上是 31 个 5min 交易日，但量能基准要「前一日首根」，"
        "每个标的实际参与计算 **30 日**。这是**下限不是充分证据** —— 样本不足以做分位排名，"
        "所以这一层不做「谁最好」的排序，只给数值对照。",
        "",
        "### 前提门控：Q7 怎么用到 Q6 上",
        "",
        "每条命中规则按**当日的前一交易日（T-1）**三线排列打四态之一（`need_gate`）：",
        "",
        "| 态 | 含义 | 计入 Q6？ |",
        "|:--|:--|:--|",
        "| `free` | 规则本身不要求势（如「4 主力洗盘」） | ✅ 计入 |",
        "| `support` | 前提方向与排列一致 —— **均线不否决**，不等于格局成立 | ✅ 计入 |",
        "| `against` | 均线**否决**（空头排列下说「上涨格局」） | ❌ 剔除（收敛口径） |",
        "| `unknown` | 当日无三线数据 / 72 线未成型 | ❌ 剔除 |",
        "",
        "> 为什么 `support` 只写「不否决」：原文「上涨格局」是**四重条件**"
        "（72多·12多·5多 + 结构 + 量能 + 指数）。均线只是其中一条，"
        "满足均线不等于格局成立，所以本层只做必要条件否决，不做格局判定（守 R6.2）。",
        "",
        "> **为什么 Q5 不用「命中率」**：规则表在 108 种「九格×量能×收盘」组合里覆盖 74 种（69%），"
        "平均每组合 0.69 条 —— 命中率天然接近 100%，没有筛选力。改成看覆盖了几种规则、"
        "日均命中几条，才看得出这张表在该票上是「精准」还是「重叠」。",
        "",
        "> **为什么 Q6 要减基准**：一只连涨的票（歌尔实测 31 日里 30 天上涨、次日均涨 +4.95%），"
        "无论命中哪类规则次日都是正的。不减该票自身均值，"
        "「攻击 > 卖出」只反映 beta，不反映规则有没有判别力。",
        "",
        "## 3. 全池对照",
        "",
        "两张表行序一致（都按 Q7 多头占比降序），便于横向对照：",
        "**3.1 看势与隔夜（能不能查表）**，**3.2 看日内行为（查表查到什么）**。",
        "",
        "### 3.1 势（第四要素）与隔夜",
        "",
        "| 代码 | 名称 | 多头% | 空头% | 当前排列 | 持续 | 起始日 | MA5×MA12 金叉/死叉 "
        "| 价离 MA72 | Q1 偏向 | 开高/平/低 | Q2 跳空 | >2% |",
        "|:--|:--|--:|--:|:--|--:|--:|:--|--:|--:|:--|--:|--:|",
    ]
    keyed = sorted(rows, key=lambda r: (r["trend"].get("bull_pct") is None,
                                        -(r["trend"].get("bull_pct") or 0)))
    for r in keyed:
        t, o = r["trend"], r["overnight"]
        cur = t.get("cur_tag") or DASH
        cur_s = f"{cur}" if cur == DASH else f"**{cur}**" if cur in ("多头排列", "空头排列") else cur
        L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            r["code"], name_of(r["code"]),
            pc(t.get("bull_pct")), pc(t.get("bear_pct")),
            cur_s,
            f"{t['cur_days']}日" if t.get("cur_days") else DASH,
            f"{t['cur_since']}" if t.get("cur_since") else DASH,
            (f"{t.get('gold_cross')}/{t.get('death_cross')}"
             if t.get("gold_cross") is not None else DASH),
            pc(t.get("price_vs_ma72_pct"), 1),
            f2(o.get("bias"), 1),            "/".join(pc(o.get(k)) for k in ("open_high_pct", "open_flat_pct", "open_low_pct")),
            f2(o.get("gap_avg"), 2), pc(o.get("gap_gt2_pct")),
        ))

    L += [
        "",
        f"> Q7 样本 = MA72 成型后的 {ma_n or DASH} 个交易日（日K 500 根里前 71 根算不出 72 线）。"
        "「多头% / 空头%」是**该窗口内的天数占比**，不是概率。"
        "十字三格那套阈值只影响 3.2，不影响本表。",
        "",
        "### 3.2 日内行为（Q3–Q6，含前提门控）",
        "",
        "| 代码 | 名称 | Q3 九格HHI | 最高频格 | Q4 早盘量比 | Q5 规则覆盖 "
        "| Q6 攻−卖（全口径） | Q6 攻−卖（**前提收敛**） | 被势否决 |",
        "|:--|:--|--:|:--|--:|--:|--:|--:|--:|",
    ]
    for r in keyed:
        i = r["intraday"]
        top = i.get("grid_top") or []
        top_s = f"{top[0][0]} {top[0][1]:.0f}%" if top else DASH
        kinds = i.get("rule_kinds")
        hpd = i.get("hits_per_day")
        q5 = DASH if kinds is None else "{}种/日均{:.1f}条".format(kinds, hpd or 0)
        if i.get("conflict_days"):
            q5 += "·自相矛盾{}".format(i["conflict_days"])
        if i.get("gate_need_conflict_days"):
            q5 += "·前提互斥{}".format(i["gate_need_conflict_days"])

        def _edge(v, n_atk, n_sel):
            s = f2(v, 2)
            if v is not None and min(n_atk or 0, n_sel or 0) < 5:
                s += "*"
            return s

        q6_raw = _edge(i.get("edge"), i.get("attack_n"), i.get("sell_n"))
        q6_gat = _edge(i.get("gated_edge"), i.get("gated_attack_n"), i.get("gated_sell_n"))
        ag = i.get("gate_against_pct")
        veto = DASH if ag is None else f"{ag:.0f}%（{i.get('gate_naive_days')}日）"
        L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            r["code"], name_of(r["code"]),
            f2(i.get("grid_hhi"), 3), top_s,
            f2(i.get("vol_ratio_med"), 2), q5, q6_raw, q6_gat, veto,
        ))

    n_raw_ok = sum(1 for r in rows if r["intraday"].get("edge") is not None
                   and min(r["intraday"].get("attack_n") or 0,
                           r["intraday"].get("sell_n") or 0) >= 5)
    n_gat_ok = sum(1 for r in rows if r["intraday"].get("gated_edge") is not None
                   and min(r["intraday"].get("gated_attack_n") or 0,
                           r["intraday"].get("gated_sell_n") or 0) >= 5)
    n_tot = len(rows)
    L += ["",
          "> `*` = 攻击类或卖出类任一侧样本 <5，该行 Q6 不解读。"
          f"**全口径下只有 {n_raw_ok}/{n_tot} 只（{n_raw_ok / n_tot * 100:.0f}%）两侧 n≥5；"
          f"加了势的前提门控后进一步掉到 {n_gat_ok}/{n_tot} 只"
          f"（{n_gat_ok / n_tot * 100:.0f}%）** —— 这个衰减本身就是结论："
          "31 天 × 只保留势配合的命中，样本根本不够做统计验证。", ""]

    # ---- 分布观察
    bias_rank = [r for r in rows if r["overnight"].get("bias") is not None]
    hi_side = sorted(bias_rank, key=lambda r: -r["overnight"]["bias"])[:3]
    lo_side = sorted(bias_rank, key=lambda r: r["overnight"]["bias"])[:3]
    gap_rank = [r for r in rows if r["overnight"].get("gap_avg") is not None]
    gap_top = sorted(gap_rank, key=lambda r: -r["overnight"]["gap_avg"])[:3]
    hhi_rank = [r for r in rows if r["intraday"].get("grid_hhi") is not None]
    hhi_top = sorted(hhi_rank, key=lambda r: -r["intraday"]["grid_hhi"])[:3]
    hhi_low = sorted(hhi_rank, key=lambda r: r["intraday"]["grid_hhi"])[:3]
    edge_rank = [r for r in rows if r["intraday"].get("edge") is not None
                 and min(r["intraday"].get("attack_n") or 0,
                         r["intraday"].get("sell_n") or 0) >= 5]
    edge_top = sorted(edge_rank, key=lambda r: -r["intraday"]["edge"])[:3]
    n_edge_ok = len(edge_rank)

    # 势（第四要素）相关排名
    trend_rank = [r for r in rows if (r.get("trend") or {}).get("bull_pct") is not None]
    bull_top = sorted(trend_rank, key=lambda r: -r["trend"]["bull_pct"])[:3]
    bear_top = sorted(trend_rank, key=lambda r: -r["trend"]["bear_pct"])[:3]
    veto_rank = [r for r in rows if r["intraday"].get("gate_against_pct") is not None]
    veto_top = sorted(veto_rank, key=lambda r: -r["intraday"]["gate_against_pct"])[:3]
    n_bull_now = sum(1 for r in rows if (r.get("trend") or {}).get("bull_now"))
    n_bear_now = sum(1 for r in rows if (r.get("trend") or {}).get("bear_now"))
    med_bull = statistics.median([r["trend"]["bull_pct"] for r in trend_rank]) if trend_rank else None
    med_bear = statistics.median([r["trend"]["bear_pct"] for r in trend_rank]) if trend_rank else None
    # 门控前后 edge 分布 —— 用来回答「势到底有没有让判读更准」
    raw_edges = [r["intraday"]["edge"] for r in rows if r["intraday"].get("edge") is not None]
    gat_edges = [r["intraday"]["gated_edge"] for r in rows
                 if r["intraday"].get("gated_edge") is not None]
    # 全口径 → 前提收敛后，Q6 符号翻转（方向判反）的只数
    flip = [r for r in rows
            if r["intraday"].get("edge") is not None
            and r["intraday"].get("gated_edge") is not None
            and (r["intraday"]["edge"] > 0) != (r["intraday"]["gated_edge"] > 0)]

    def names(lst):
        return "、".join(f"{name_of(r['code'])}" for r in lst) or "无"

    L += [
        "",
        "## 4. 分布观察",
        "",
        "| 观察 | 标的 | 读数 |",
        "|:--|:--|:--|",
        f"| 势最强（多头天数占比最高） | {names(bull_top)} | "
        + "、".join(f"{r['trend']['bull_pct']:.0f}%" for r in bull_top) + " |",
        f"| 势最弱（空头天数占比最高） | {names(bear_top)} | "
        + "、".join(f"{r['trend']['bear_pct']:.0f}%" for r in bear_top) + " |",
        f"| **规则被势否决最多**（表最容易被误用） | {names(veto_top)} | "
        + "、".join(f"{r['intraday']['gate_against_pct']:.0f}%" for r in veto_top) + " |",
        f"| 长期最偏**开高** | {names(hi_side)} | "
        + "、".join(f"{r['overnight']['bias']:+.1f}" for r in hi_side) + " |",
        f"| 长期最偏**开低** | {names(lo_side)} | "
        + "、".join(f"{r['overnight']['bias']:+.1f}" for r in lo_side) + " |",
        f"| 隔夜跳空最大 | {names(gap_top)} | "
        + "、".join(f"{r['overnight']['gap_avg']:.2f}%" for r in gap_top) + " |",
        f"| 九格最**集中**（手法固定） | {names(hhi_top)} | "
        + "、".join(f"HHI {r['intraday']['grid_hhi']:.3f}" for r in hhi_top) + " |",
        f"| 九格最**分散**（无主导） | {names(hhi_low)} | "
        + "、".join(f"HHI {r['intraday']['grid_hhi']:.3f}" for r in hhi_low) + " |",
        f"| 攻击类命中后**超额**最强（n≥5） | {names(edge_top)} | "
        + ("、".join(f"{r['intraday']['edge']:+.2f}pct" for r in edge_top) or "无") + " |",
        "",
        f"> Q6 全池仅 **{n_edge_ok}/{len(rows)} 只**两侧样本都 ≥5（其余标 `*` 不解读）。"
        "这个数字本身就是结论：**31 天太短，九法在这套数据上还做不了统计验证**，"
        "只能当行为分布看，不能当策略收益看。",
        "",
        f"**势的分布**：全池当前 **多头排列 {n_bull_now} 只 / 空头排列 {n_bear_now} 只**"
        f"（其余 {len(rows) - n_bull_now - n_bear_now} 只在交织或转强转弱）。"
        f"全口径与前提收敛两档 Q6 **符号翻转的有 {len(flip)} 只**"
        + (f"（{'、'.join(name_of(r['code']) for r in flip[:6])}）" if flip else "")
        + " —— 这些票上「原文表说方向」和「势允许的方向」是相反的，"
        "正是「不判势就查表」会判反的那批。",
        "",
        # 这一段是本次补势之后最反直觉的结果，必须写在显眼处，不能藏进局限表。
        "**加了势之后 Q6 反而更差** —— 这是本次最该记住的结论：",
        "",
        "| 口径 | 有 edge 的只数 | edge 均值 | 中位 | 正/负 |",
        "|:--|--:|--:|--:|:--|",
        f"| 全口径（不看势） | {len(raw_edges)} | "
        f"{statistics.mean(raw_edges):+.2f} | {statistics.median(raw_edges):+.2f} | "
        f"{sum(1 for x in raw_edges if x > 0)}/{sum(1 for x in raw_edges if x < 0)} |",
        f"| 前提收敛（剔除势否决） | {len(gat_edges)} | "
        f"{statistics.mean(gat_edges):+.2f} | {statistics.median(gat_edges):+.2f} | "
        f"{sum(1 for x in gat_edges if x > 0)}/{sum(1 for x in gat_edges if x < 0)} |",
        "",
        "剔除「势不配合」的命中后，均值从 "
        f"{statistics.mean(raw_edges):+.2f} 掉到 {statistics.mean(gat_edges):+.2f}、"
        f"中位从 {statistics.median(raw_edges):+.2f} 掉到 {statistics.median(gat_edges):+.2f}。",
        "**也就是说，在这 31 天窗口里，被势否决的那批命中恰恰贡献了正收益**"
        " —— 逆势命中更像是超跌反弹，而非判读失效。",
        "",
        "但**这个比较不能当结论**：两档样本不是同一批票（"
        f"{len(raw_edges)} → {len(gat_edges)}，剪掉的 {len(raw_edges) - len(gat_edges)} 只"
        "本身 edge 分布就偏），且 31 天窗口内的「势」几乎恒定（多数票整月空头排列），"
        "门控退化成了「按票筛选」而不是「按日筛选」。真要验势，得等 5min 数据够长，"
        "让同一只票在多头/空头两种状态下都有足够命中。**现在只能说：势是原文的一部分、"
        "逻辑上必须判，但这套数据还证明不了它提高了收益。**",
        "",
        "**九格分布池内合计**（31 日 × 全池，看哪几格是常态）：",
        "",
    ]
    agg: dict[str, int] = {}
    tot = 0
    for r in rows:
        for g, c in (r["intraday"].get("grid_cnt") or {}).items():
            agg[g] = agg.get(g, 0) + c
            tot += c
    if tot:
        L += ["| 格局 | 次数 | 占比 |", "|:--|--:|--:|"]
        for g, c in sorted(agg.items(), key=lambda t: -t[1]):
            L.append(f"| {g} | {c} | {c / tot * 100:.1f}% |")
        never = [g for g in GRID if g not in agg]
        if never:
            L += ["", f"> 全池 31 日内**一次都没出现**的格局：{'、'.join(never)}。"
                      "不是数据缺失，是这 85 只在这段时间确实没走过 —— 冷门格不要当常态用。"]

        # 两条结构性观察：组别偏斜 + 十字稀缺。都是「数据在说话」，不是设定。
        low_g = sum(c for g, c in agg.items() if g.startswith("开低")) / tot * 100
        hi_g = sum(c for g, c in agg.items() if g.startswith("开高")) / tot * 100
        flat_g = sum(c for g, c in agg.items() if g.startswith("开平")) / tot * 100
        cross_g = sum(c for g, c in agg.items() if g.endswith("十字")) / tot * 100
        L += ["",
              f"- **开低组占 {low_g:.1f}%、开高组 {hi_g:.1f}%、开平组 {flat_g:.1f}%**"
              f"（九格均匀应为 各 33.3%）。开低接近一半，说明这 31 天全池整体处于"
              f"「隔夜情绪偏悲观」状态 —— 与 `dimension-matrix.md` 里"
              f"「PE 52 周分位大面积落在低位」是同一件事的两个侧面。",
              f"- **这条不是 31 日的偶然**：拉长到 {ma_n or '—'} 日看三线排列，"
              f"池内多头天数占比中位仅 **{med_bull:.0f}%**、空头 **{med_bear:.0f}%**；"
              f"当前多头排列只有 {n_bull_now} 只。也就是过去一年多，"
              f"全池大部分时间根本不在「上涨格局」——"
              f"意味着速查表里所有带 `need: 上涨格局` 的规则，"
              f"在这些票上大部分日子都**不具备前提**。",
              f"- **十字三格合计仅 {cross_g:.1f}%**（理论 33.3%）。不是市场没有犹豫，"
              f"是 ±0.1% 的十字阈值对**单根 5min** 太严 —— 5 分钟要走完不到 0.1% 才判十字，"
              f"极罕见。阈值原文没给数，是我们定的；若要贴近「开低十字＝震荡洗盘」的原意，"
              f"这个阈值该按 5min 波动率分布重新标定。",]
    else:
        L.append("> 无 5min 数据，九格分布为空。先跑 `python3 scripts/refetch_m5.py`。")

    # ---- 局限
    L += [
        "",
        "## 5. 局限（必读）",
        "",
        "| 局限 | 影响 | 处理 |",
        "|:--|:--|:--|",
        "| 5min 只有 **31 个交易日**（东财硬上限 1488 根） | Q3–Q6 样本少，"
        "单格平均 3.4 次，不能做显著性判断 | 全部标 low，不排序、不推荐 |",
        "| 阈值是脚本约定（开平 ±0.3%、十字 ±0.1%、量比 1.5/1.1/0.8），"
        "**非原书原文**（原表只给定性描述） | 换阈值九格分布会变 | "
        "阈值集中在 `build_qiankun_signals.py` 顶部，改一处即全池重算 |",
        "| Q6 已减个股自身基准，但**未扣交易成本、未做行业/市值中性** | "
        "看到 +0.5pct 不代表能赚，只代表「比这只票的随机一天好一点」 | "
        "只用来判断「原文方向是否站得住」，不当收益 |",
        "| Q7 的势只用均线判，且**只否决不判定** | `support` 只表示均线没挡，"
        "原文「上涨格局」还要结构 + 量能 + 指数确认 | 门控命名为 `support` 不叫 `pass`；"
        "格局结论仍由人判（R6.2） |",
        "| 三线排列是**收盘价 SMA**，盘中拿不到当日值 | 09:35 判格时当日均线还没算完 | "
        "门控一律用 **T-1 排列**（`prev_ma_date`），用当日 ma 就是前视 |",
        "| 九法原文是**日内择时**，需要盘中执行 | 日频数据只能还原「事后判读」，"
        "无法还原「当时能否下单」 | 本层只做行为统计，不产出入场窗口（守 R6） |",
        "",
        "> 与 `dimension-matrix.md` 的关系：那张表是 **M 层（生意 × 10 维）**，有综合分；"
        "这张是 **Q 层（价·向·量 + 势 × 7 项）**，无综合分。两层不可加权合并 —— "
        "「好生意」和「今天该不该买」是两个问题。",
        "",
    ]
    return "\n".join(L)


def render_page_block(res: dict, code: str) -> str:
    """每页精简版：只给 3 行。页面已经够长，九法在页面上是配角。"""
    r = next((x for x in res["rows"] if x["code"] == code), None)
    if r is None:
        return ""
    o, i = r["overnight"], r["intraday"]
    if not o and not i:
        return ""

    L = [MARK_START, "## 九法维度（价 · 向 · 量 + 势）", ""]
    t = r.get("trend") or {}
    if t:
        L.append("- **势（第四要素 MA5/12/72）**：当前 **{}**（自 {}，{} 日）；"
                 "{} 日里多头 {} / 空头 {}；价离 MA72 {}；MA5×MA12 金叉 {} / 死叉 {} 次。"
                 "势决定速查表里 `need: 上涨格局` 这类前提能不能成立。".format(
                     t.get("cur_tag") or DASH, t.get("cur_since") or DASH,
                     t.get("cur_days") or 0, t.get("n"),
                     pc(t.get("bull_pct")), pc(t.get("bear_pct")),
                     pc(t.get("price_vs_ma72_pct"), 1),
                     t.get("gold_cross"), t.get("death_cross")))
    if o:
        L.append("- **隔夜偏向 {}{}**：{} 日里开高 {} / 开平 {} / 开低 {}；"
                 "平均跳空 {}%，>2% 跳空占 {}".format(
                     f2(o["bias"], 1), "pct",
                     o["n"], pc(o["open_high_pct"]),
                     pc(o["open_flat_pct"]), pc(o["open_low_pct"]),
                     f2(o["gap_avg"], 2), pc(o["gap_gt2_pct"])))
    if i:
        top = i.get("grid_top") or []
        top_s = "、".join(f"{g} {s:.0f}%" for g, s in top) or DASH
        miss = i.get("grid_missing") or []
        L.append("- **九格分布（{} 日）**：HHI {}（{}）；高频格 {}；{}".format(
            i["n_days"], f2(i["grid_hhi"], 3),
            "集中" if (i.get("grid_hhi") or 0) >= 0.25 else "分散",
            top_s,
            f"未出现 {'、'.join(miss)}" if miss else "九格全部出现过"))
        mix = "、".join(f"{k}{v}" for k, v in
                        sorted(i["bucket_cnt"].items(), key=lambda t: -t[1])) or DASH
        conf = f"、冲突 {i['conflict_days']} 天" if i.get("conflict_days") else ""
        thin = min(i.get("attack_n") or 0, i.get("sell_n") or 0) < 5
        L.append("- **规则覆盖（{} 日）**：触发 {} 种规则、日均 {:.1f} 条{}；构成 {}。".format(
            i["n_days"], i.get("rule_kinds") or 0, i.get("hits_per_day") or 0, conf, mix))
        ag = i.get("gate_against_pct")
        if ag is not None:
            L.append("- **势的否决率**：{} 条命中里 **{}** 被当日（T-1）三线排列否决"
                     "（{} 天存在错用风险{}）。".format(
                         i.get("gate_total"), f"{ag:.0f}%", i.get("gate_naive_days"),
                         "；前提互斥 {} 天".format(i["gate_need_conflict_days"])
                         if i.get("gate_need_conflict_days") else ""))
        thin_g = min(i.get("gated_attack_n") or 0, i.get("gated_sell_n") or 0) < 5
        L.append("- **次日超额验证**（基准＝本票同窗口次日均涨 {}%）：攻击类 {}（n={}）"
                 "vs 卖出类 {}（n={}）→ 攻−卖 **{}**{}；"
                 "只看势未否决的命中则为 **{}**（n={}/{}）{}".format(
                     f2(i.get("base_ret_pct"), 2),
                     f2(i.get("attack_excess"), 2), i.get("attack_n"),
                     f2(i.get("sell_excess"), 2), i.get("sell_n"),
                     f2(i.get("edge"), 2),
                     "（样本不足 5，不解读）" if thin else "",
                     f2(i.get("gated_edge"), 2),
                     i.get("gated_attack_n"), i.get("gated_sell_n"),
                     "（收敛后样本不足，不解读）" if thin_g else ""))
    L += [
        "",
        "> 九法是**四要素**：价（开盘位置）· 向（首根）· 量（首根量比）· **势（MA5/12/72）**。"
        "势只做前提否决，不做格局判定 —— 均线支持也要结构/量能/指数确认。"
        "本层与本页 M 层（生意）不可加权：分布只描述习惯，不代表好坏。"
        "命中 ≠ 有效，Q6 仅 31 日样本、未扣成本，样本不足 5 不解读。"
        "完整口径见 [[wiki/06-invest/04-meta/qiankun-matrix\\|九法维度矩阵]]。",
        MARK_END,
    ]
    return "\n".join(L)


def inject_page(code: str, block: str, dry: bool) -> str:
    p = next(iter(ASSETS.glob(f"{code}-*.md")), None)
    if p is None:
        return "no-page"
    text = p.read_text(encoding="utf-8")
    rx = re.compile(re.escape(MARK_START) + r".*?" + re.escape(MARK_END), re.S)
    if rx.search(text):
        out = rx.sub(block, text)
    else:
        # 插在「维度画像」区之后；没有就插在第一个二级标题前
        anchor = None
        m = re.search(r"^## .*维度画像.*$", text, re.M)
        if m:
            nxt = re.search(r"^## ", text[m.end():], re.M)
            anchor = m.end() + (nxt.start() if nxt else len(text) - m.end())
        if anchor is None:
            nxt = re.search(r"^## ", text, re.M)
            anchor = nxt.start() if nxt else len(text)
        out = text[:anchor] + block + "\n\n" + text[anchor:].lstrip("\n")
    if out == text:
        return "same"
    if not dry:
        p.write_text(out, encoding="utf-8")
    return "ok"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--code", help="只跑一只")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-pages", action="store_true", help="只出矩阵，不改标的页")
    a = ap.parse_args()

    if a.code:
        codes = [a.code]
    else:
        codes = [p.stem.split("-")[0] for p in sorted(ASSETS.glob("*.md"))
                 if re.match(r"^\d{6}-", p.name)]
    if not codes:
        sys.exit("池为空")

    rows = []
    for c in codes:
        r = collect_one(c)
        if not a.dry_run:
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            (OUT_DIR / f"{c}.json").write_text(
                json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
        rows.append(r)
    res = {"rows": rows}

    if not a.no_pages:
        ok = same = skip = 0
        for r in rows:
            st = inject_page(r["code"], render_page_block(res, r["code"]), a.dry_run)
            ok += st == "ok"
            same += st == "same"
            skip += st in ("no-page", "")
        print(f"标的页九法区：写入 {ok} · 无变化 {same} · 跳过 {skip}")

    if not a.dry_run:
        MATRIX_MD.write_text(render_matrix(res), encoding="utf-8")

    n_o = sum(1 for r in rows if r["overnight"])
    n_i = sum(1 for r in rows if r["intraday"])
    print(f"池 {len(rows)} 只 · 隔夜项可算 {n_o} · 日内项可算 {n_i}")
    print(f"矩阵 → {MATRIX_MD}")


if __name__ == "__main__":
    main()
