#!/usr/bin/env python3
"""2010 起滚动压制线/支撑线 → 近支撑金叉入 / 近压制死叉出（长周期回测）。

🚨 核心口径（用户 2026-12-03 三次校正后锁定，TRENDROLL-001/002/003）：
  A/C 端点**不是**原始日K的缠论端点（305 个，太多太乱），而是
  **M5×M72 交叉前后高低点合成的K线**上再跑缠论得到的 ABC 端点
  ——与 synthetic-candles（600309-synthetic-candles.html）完全同一口径。
  2010 起 94 次交叉 → 94 根合成K线 → 二次缠论(min_gap=2) 12 端点/10 组 ABC。

规则：
  1) 2010~2011 构建初始双线：A顶-C顶=压制线，A底-C底=支撑线；
  2) 之后随股价波动不断变更：新 ABC 端点确认即滚动替换 A/C，线按斜率延长；
  3) 入场 = 收盘距支撑线 0~near% 且 日线 MA5 金叉 MA12；
  4) 离场 = 收盘距压制线 -near~0% 且 日线 MA5 死叉 MA12。

口径：
  - 合成K线：金叉=前最近低点开→后最近高点收；死叉=前最近高点开→后最近低点收；
    后点放宽到交叉后最近同类型端点（用户口径），high=max(O,C)、low=min(O,C)
  - 二次缠论：合成K线 high/low 分型 → 老笔 min_gap=2（放宽非标准笔，gap=3/4 端点太少）
    → 端点 kind 取分型原始 kind（严格交替）→ ABC 连线 A顶-C顶 / A底-C底
  - 硬约束：压制线恒≥支撑线；若倒挂则回溯换更早的 ABC 组（无前视）
  - 线/距离/MA 交叉：新浪不复权；收益：腾讯 hfq 后复权（qfq 2010~2013 负价禁用）
  - 成本：单边 0.1%/回合；起点 2012-01-01
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import bisect
import json
from pathlib import Path

import build_chan_abc_trendline as cat
import build_chan_structure as ch

BASE = Path(__file__).resolve().parents[1]
sys_path = BASE / "scripts"
import sys  # noqa: E402
sys.path.insert(0, str(sys_path))

META = BASE / "wiki/06-invest/04-meta/price-model"
OUT_DATA = META / "rolling-trendline-backtest.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/600309-rolling-trendline.html"
TRADE_START = "2012-01-01"
INIT_END = "2011-12-30"
COST = 0.001
SYN_GAP = 2              # 合成K线二次缠论 min_gap（主档放宽）
CONFIRM_D = 5            # 日K端点确认根数（生成合成K线用）
EXIT_VOL_TH = 1.5        # 🚨 离场放量阈值：当日量 / 前5日均量（九法量放大档，RF-001 主档）
EXIT_M12_W = 10          # 🚨 离场 M12 方向窗口：MA12[t] vs MA12[t-W]（RF-001 主档 W=10）
CONFIRM_S = 1            # 合成K线 ABC 端点确认（合成K线序号，无前视）
ENTRY_VOL_TH = 1.5      # 🚨 入场放量阈值（用户 011 规则②③）：当日量 / 前5日均量
LINE_HIT_TOL = 0.02       # 🚨 线「过端点」容差：端点价与线价相差 ≤2% 记为该线过这个端点（用户 012 规则）
POOL_MAX_SKIP = 4        # 🚨 跳连范围（用户 012）：skip<=4 覆盖 T8-T10(skip1)/T1-T4(skip2)/T1-T6(skip4)/B5-B8(skip2)
BIRTH_CONFIRM = 4        # 🚨 端点确认延迟（2026-12-05 廿九轮，用户「改」）：C 端点日是**分型日**，
                         #    但分型需右侧K线才成立 ⇒ 线可用日 = C 端点日 + 4 根交易日（与 ep_min_gap=4 同源）。
                         #    k=3/4/5 三档结果完全相同（27 笔/568.22%），k≥6 才再降到 501.23 ⇒ 非拟合。
                         #    置 0 可复现旧口径（+770.75%，含「当天就用刚形成的底」的前视）。
ENTRY_OR3 = dict(entry_gold12_vol=True, entry_gold72_vol=True, entry_vol_th=ENTRY_VOL_TH)
# 🚨 TRENDROLL-017（用户 2026-12-03）：「用 near = 12% 且日线 M1叉M4 进行交易：金叉买入，死叉卖出
#   替换 ①距支撑 0~near% + 金叉M12」→ 条件① 的触发信号由 MA5×M12 换成 MA1×MA4，②③ 与离场不变。
ENTRY_017 = dict(ENTRY_OR3, entry_near_pair=(1, 4))
# 🚨 TRENDROLL-018（用户 2026-12-03）：「M1、M2、M3、M4、M5 两两组合，哪种胜率更高」
#   只在「只做①」口径下扫描 10 组均线对，不含 ②③ 放量分支。
NEAR_PAIRS = [(a, b) for a in (1, 2, 3, 4, 5) for b in (1, 2, 3, 4, 5) if b > a]

# 🚨 离场口径预设（用户 2026-12-04：「离场 调整为 009a」）
#   006  = 近压制 + 死叉M12（旧，依赖线距）
#   007  = 006 + 跌破支撑（实测死代码，见 TRENDROLL-021）
#   008  = 006 + 死叉M72
#   009a = 死叉M12 过滤：当日放量(≥1.5) 或 M12 向下(W=10) 才走，缩量+M12向上视为洗盘持有
#   009  = 009a + 死叉M72 无条件（2026-12-04 之前的旧主档）
EXIT_PRESETS = {
    "006":  dict(exit_dead12_filter=False, exit_dead72=False, exit_break_sup=False),
    "007":  dict(exit_dead12_filter=False, exit_dead72=False, exit_break_sup=True),
    "008":  dict(exit_dead12_filter=False, exit_dead72=True,  exit_break_sup=False),
    "009a": dict(exit_dead12_filter=True,  exit_dead72=False, exit_break_sup=False),
    "009":  dict(exit_dead12_filter=True,  exit_dead72=True,  exit_break_sup=False),
}
EXIT_MODE = "009a"                 # 主档离场（可由 --exit 覆盖）
MAIN_EXIT_KW = dict(EXIT_PRESETS[EXIT_MODE])
NEAR_PAIR_ONLY = dict(entry_gold12_vol=False, entry_gold72_vol=False, entry_vol_th=ENTRY_VOL_TH)
NEAR_MAIN = 12           # 🚨 主档 near（用户 2026-12-03：「near = 12%」）：距支撑 0~12% 算「回踩支撑」


def load(name):
    return json.loads((META / name).read_text(encoding="utf-8"))["rows"]


def ma(series, k):
    out = [None] * len(series)
    acc = 0.0
    for i, c in enumerate(series):
        acc += c
        if i >= k:
            acc -= series[i - k]
        if i >= k - 1:
            out[i] = acc / k
    return out


def daily_endpoints(bars, field="close", min_gap=4, confirm=5):
    """原始日K缠论端点（分型 kind 严格交替），用于生成合成K线。"""
    merged = ch.merge_inclusive(bars)
    fs = cat.fractals_with_field(bars, merged, field)
    strokes = cat.strokes_from(fs, min_gap)
    kb = {f["idx"]: f["kind"] for f in fs}
    out = []
    for si, s in enumerate(strokes):
        if si == 0:
            out.append({"kind": kb[s["from_idx"]], "t": s["from_orig_idx"],
                        "date": s["from_date"], "price": s["from_price"]})
        out.append({"kind": kb[s["to_idx"]], "t": s["to_orig_idx"],
                    "date": s["to_date"], "price": s["to_price"]})
    return out


def build_synthetic_candles(bars, eps, ma_fast=5, ma_slow=72, confirm=5):
    """M5×M72 交叉前后端点合成K线（与 build_synthetic_candles.py 同口径，扩展到 2010）。"""
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    n = len(bars)
    m5, m72 = ma(closes, ma_fast), ma(closes, ma_slow)
    crosses = []
    for i in range(1, n):
        if None in (m5[i], m72[i], m5[i - 1], m72[i - 1]):
            continue
        if m5[i - 1] <= m72[i - 1] and m5[i] > m72[i]:
            crosses.append((dates[i], "金叉", i))
        if m5[i - 1] >= m72[i - 1] and m5[i] < m72[i]:
            crosses.append((dates[i], "死叉", i))
    candles = []
    for dt, typ, i in crosses:
        want_pre = "bottom" if typ == "金叉" else "top"
        want_post = "top" if typ == "金叉" else "bottom"
        prior = [e for e in eps if e["date"] < dt and e["kind"] == want_pre and e["t"] + confirm <= i]
        after = [e for e in eps if dt < e["date"] and e["kind"] == want_post and e["t"] + confirm <= n - 1]
        if not prior or not after:
            continue
        a, b = prior[-1], after[0]
        o, cl = a["price"], b["price"]
        candles.append({
            "idx": len(candles) + 1, "cross_date": dt, "cross_type": typ,
            "start_date": a["date"], "end_date": b["date"],
            "open": round(o, 3), "close": round(cl, 3),
            "high": round(max(o, cl), 3), "low": round(min(o, cl), 3),
            "start_price": o, "end_price": cl,
        })
    return candles, crosses


def fractals_no_merge(cbars):
    """🚨 用户规则（2026-12-03）：94 根合成K线**不再做包含处理**，直接在每根合成K线上找顶/底分型。
    一根合成K线的 high/low 就是相邻两端点价的有序对（max/min），不需要合并掉相邻重叠K线。
    输出结构与 ch.find_fractals 对齐：{kind, idx, orig_idx, orig_date, price}。
    """
    out = []
    for i in range(1, len(cbars) - 1):
        a, b, c = cbars[i - 1], cbars[i], cbars[i + 1]
        if b["high"] >= a["high"] and b["high"] >= c["high"]:
            out.append({"kind": "top", "idx": i, "orig_idx": i,
                        "orig_date": b["date"], "price": round(b["high"], 3)})
        elif b["low"] <= a["low"] and b["low"] <= c["low"]:
            out.append({"kind": "bottom", "idx": i, "orig_idx": i,
                        "orig_date": b["date"], "price": round(b["low"], 3)})
    return out


def synth_abc(candles, gap=SYN_GAP, merge=False):
    """合成K线上二次缠论 → ABC 端点连线。

    🚨 merge=False（主档，用户 2026-12-03 规则）：94 根合成K线不做包含处理，直接分型→笔→ABC。
    merge=True（对照口径，synthetic-candles 原版）：包含处理合并后再分型。

    返回 abcs = [{kind, idx, A:{date,price,syn_idx}, B, C, confirm_date}]，
    confirm_date = C 端点合成K线日期（C 所在合成K线的交叉日已发生，无前视）。
    """
    cbars = [{"date": c["cross_date"], "high": c["high"], "low": c["low"]} for c in candles]
    if merge:
        merged = ch.merge_inclusive(cbars)
        fs = ch.find_fractals(merged)
        for f in fs:
            src = merged[f["idx"]]["src_indices"]
            best = max(src, key=lambda i: cbars[i]["high"]) if f["kind"] == "top" else min(src, key=lambda i: cbars[i]["low"])
            f["orig_idx"] = best
            f["orig_date"] = cbars[best]["date"]
            f["price"] = round(f["price"], 3)
        merged_n = len(merged)
    else:
        fs = fractals_no_merge(cbars)
        merged_n = len(cbars)  # 不做包含处理：94 根原样保留
    strokes = cat.strokes_from(fs, gap)
    # 端点 kind 取分型原始 kind（严格交替）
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
            abcs.append({
                "kind": a["kind"], "idx": len(abcs) + 1,
                "A": {"date": a["date"], "price": a["price"], "syn_idx": a["idx"] + 1},
                "B": {"date": b["date"], "price": b["price"], "syn_idx": b["idx"] + 1},
                "C": {"date": c["date"], "price": c["price"], "syn_idx": c["idx"] + 1},
                "confirm_date": c["date"], "confirm_syn": c["idx"] + 1,
                "line": "下降" if c["price"] < a["price"] else "上升",
            })
    return {"abcs": abcs, "endpoints": eps, "fractals": fs, "merged_n": merged_n,
            "n_fractals": len(fs), "strokes": strokes, "gap": gap, "merge": merge}


def make_lines_syn(bars, syn, enforce_order=True, lo=0.0, hi=0.0, maxlook=None):
    """逐日K生成 A/C 双线：用**已确认的最近一组** A顶-C顶 / A底-C底（合成K线ABC口径）。

    2026-12-03 用户定档（TRENDROLL-006）：顶顶相连、底底相连 = 顶链取最近两个已确认顶点的
    连线并沿日K延长、底链同理；**不再加 lo/hi 比例过滤**（旧 0.70~1.50 是为了压尖峰人为加的限制，
    会把大量真实结构挡掉），只保留 `压制 >= 支撑` 的顺序约束，回溯范围默认全回溯。
    """
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    n = len(bars)
    tops = [a for a in syn["abcs"] if a["kind"] == "top"]
    bots = [a for a in syn["abcs"] if a["kind"] == "bottom"]
    out = [None] * n
    for t in range(n):
        d = dates[t]
        tv = [a for a in tops if a["confirm_date"] <= d]
        bv = [a for a in bots if a["confirm_date"] <= d]
        if not tv or not bv:
            continue
        px = closes[t]
        found = None
        # 回溯搜索：C 组从最近往前，取满足硬约束的配对（maxlook=None = 全回溯）
        t_lo = 0 if maxlook is None else max(0, len(tv) - maxlook)
        b_lo = 0 if maxlook is None else max(0, len(bv) - maxlook)
        for ti in range(len(tv) - 1, t_lo - 1, -1):
            for bi in range(len(bv) - 1, b_lo - 1, -1):
                ta, tc = tv[ti]["A"], tv[ti]["C"]
                ba, bc = bv[bi]["A"], bv[bi]["C"]
                if not (ta["date"] < tc["date"] and ba["date"] < bc["date"]):
                    continue
                # 合成K线序号横轴（Δ价/Δ合成K线序号）
                sr = (tc["price"] - ta["price"]) / (tc["syn_idx"] - ta["syn_idx"])
                ss = (bc["price"] - ba["price"]) / (bc["syn_idx"] - ba["syn_idx"])
                # 横轴换算成日K序号：用 A端点日期 对应的日K bar 对齐
                tbar = bisect.bisect_left(dates, ta["date"])
                cbar = bisect.bisect_left(dates, tc["date"])
                bbar = bisect.bisect_left(dates, ba["date"])
                dbar = bisect.bisect_left(dates, bc["date"])
                span_t = cbar - tbar
                span_b = dbar - bbar
                if span_t <= 0 or span_b <= 0:
                    continue
                # 斜率按日K bar 归一：合成K线连线端点价在日K上沿真实日期跨度延长
                srd = (tc["price"] - ta["price"]) / span_t
                ssd = (bc["price"] - ba["price"]) / span_b
                rp = ta["price"] + srd * (t - tbar)
                sp = ba["price"] + ssd * (t - bbar)
                if sp <= 0:
                    continue
                if enforce_order and rp < sp:
                    continue
                if lo and hi and not (lo <= rp / px <= hi and lo <= sp / px <= hi):
                    continue
                def node(a, c, slope, p):
                    return {"A": {"date": a["date"], "price": a["price"]},
                            "C": {"date": c["date"], "price": c["price"]},
                            "slope": round(slope, 5), "px": round(p, 4)}
                found = {"res": node(ta, tc, srd, rp), "sup": node(ba, bc, ssd, sp),
                         "rp": rp, "sp": sp}
                break
            if found:
                break
        out[t] = found
    return out


def build_line_pool(bars, syn, max_skip=POOL_MAX_SKIP):
    """🚨 候选线池（TRENDROLL-012，用户 2026-12-03：「T8连T10 这样的跳空相连，增加压制线；
    T1 连 T4、T1 连 T6 这种增加压制线；底部也一样 B5 B6 可以一直延长，形成长有效的支撑，B5 连 B8」）。

    同类型缠论端点两两配对，**允许跳过中间端点**：skip = j - i - 1（skip=0 即相邻 T1-T2、B5-B6）。
    skip<=max_skip 全部入池 → 相邻 23 段 + 跳连段。每段：
      A/C 端点（合成K线口径）、birth=C 端点日期（C 未确认前不可用，无前视）、
      ady/cdy 真实交易日索引、slope=Δ价/Δ交易日。
    """
    dates = [b["date"] for b in bars]
    out = {"top": [], "bottom": [], "eps": {}}
    for kind in ("top", "bottom"):
        grp = [e for e in syn["endpoints"] if e["kind"] == kind]
        out["eps"][kind] = [{"date": e["date"], "price": e["price"],
                             "bar": bisect.bisect_left(dates, e["date"])} for e in grp]
        for i in range(len(grp)):
            for j in range(i + 1, len(grp)):
                skip = j - i - 1
                if max_skip is not None and skip > max_skip:
                    continue
                a, c = grp[i], grp[j]
                ady = bisect.bisect_left(dates, a["date"])
                cdy = bisect.bisect_left(dates, c["date"])
                if cdy <= ady:
                    continue
                out[kind].append({
                    "kind": kind, "skip": skip,
                    "tag": ("T" if kind == "top" else "B") + str(i + 1) + "-" + ("T" if kind == "top" else "B") + str(j + 1),
                    "A": {"date": a["date"], "price": a["price"]},
                    "C": {"date": c["date"], "price": c["price"]},
                    "ady": ady, "cdy": cdy,
                    # 🚨 birth = C 端点**确认日** = C 端点日 + BIRTH_CONFIRM 根交易日。
                    #    旧写法 birth=C 端点日 ⇒ 分型还没右侧K线就拿来选线（前视）：
                    #    600309 实测 +770.75% → +568.22%（−202.53pp）。
                    "birth": dates[min(cdy + BIRTH_CONFIRM, len(dates) - 1)],
                    "birth_raw": c["date"],
                    "slope": (c["price"] - a["price"]) / (cdy - ady),
                })
    return out


def pool_px(ln, t):
    """候选线在日K序号 t 的延长价。"""
    return ln["A"]["price"] + ln["slope"] * (t - ln["ady"])


def line_hits_table(pool, tol=LINE_HIT_TOL):
    """每条候选线「过几个同类型端点」的**前缀计数**（端点确认一根，计数只增不减，无前视）。

    端点一旦确认即永久固定（用户 012：「端点一旦确定，就不会再变化」），
    所以一条线过多少端点只随新端点确认而增加——重要度单调不减，可逐日回放。
    """
    tbl = {"top": [], "bottom": []}
    for kind in ("top", "bottom"):
        eps = pool["eps"][kind]
        for l in pool[kind]:
            flags = []
            for e in eps:
                pv = pool_px(l, e["bar"])
                flags.append(1 if (e["price"] > 0 and abs(pv - e["price"]) / e["price"] <= tol) else 0)
            pref = [0]
            for f in flags:
                pref.append(pref[-1] + f)
            tbl[kind].append(pref)
    return tbl


def make_lines_pool(bars, pool, enforce_order=True, pick="hits", tol=LINE_HIT_TOL):
    """逐日从候选线池选**当前生效**的压制线与支撑线（多线并存、任一可当选）。

    选法（tight）：压制 = 所有已出生顶-顶线里、线价 ≥ 收盘的**最低**一条（最贴上方）；
    若全部已在价格下方（已上破全部压制），取最高的一条作参考。支撑镜像。
    顺序硬约束 `压制 ≥ 支撑` 不满足时：优先上移压制到更高一条、其次下移支撑到更低一条。

    与 make_lines_syn（取最近一组 ABC）相比：跳连线可因"更贴近价格"而当选，
    一条线也不会因为新端点出现就被整段替换——它一直在池子里，直到不再是最近的。
    """
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    hits_tbl = line_hits_table(pool, tol)
    hidx = {"top": {id(l): i for i, l in enumerate(pool["top"])},
            "bottom": {id(l): i for i, l in enumerate(pool["bottom"])}}
    ep_t = pool["eps"]["top"]
    ep_b = pool["eps"]["bottom"]
    out = [None] * len(bars)
    # 每日已确认端点个数（前缀计数索引）
    kt = [bisect.bisect_right([e["date"] for e in ep_t], d) for d in dates]
    kb = [bisect.bisect_right([e["date"] for e in ep_b], d) for d in dates]
    for t in range(len(bars)):
        d = dates[t]
        c = closes[t]
        act_t = [(i, l) for i, l in enumerate(pool["top"]) if l["birth"] <= d and pool_px(l, t) > 0]
        act_b = [(i, l) for i, l in enumerate(pool["bottom"]) if l["birth"] <= d and pool_px(l, t) > 0]
        if not act_t or not act_b:
            continue
        tp = [(pool_px(l, t), i, l, hits_tbl["top"][i][kt[t]]) for i, l in act_t]
        bp = [(pool_px(l, t), i, l, hits_tbl["bottom"][i][kb[t]]) for i, l in act_b]
        above = [x for x in tp if x[0] >= c]
        below = [x for x in bp if x[0] <= c]
        if pick == "hits":
            # 🚨 用户 012：过端点越多越重要 → 先按 hits 降序，平手取最贴近价格的一条
            rp, _i, rl, _h = max(above, key=lambda x: (x[3], -x[0])) if above else max(tp, key=lambda x: (x[3], -x[0]))
            sp, _i2, sl, _h2 = max(below, key=lambda x: (x[3], x[0])) if below else max(bp, key=lambda x: (x[3], x[0]))
        else:
            rp, _i, rl, _h = min(above, key=lambda x: x[0]) if above else max(tp, key=lambda x: x[0])
            sp, _i2, sl, _h2 = max(below, key=lambda x: x[0]) if below else min(bp, key=lambda x: x[0])
        if enforce_order and rp < sp:
            ups = sorted([x for x in tp if x[0] > rp], key=lambda x: (x[3], -x[0]), reverse=True)
            dns = sorted([x for x in bp if x[0] < sp], key=lambda x: (x[3], x[0]), reverse=True)
            if ups and (not dns or abs(ups[0][0] - sp) <= abs(rp - dns[0][0])):
                rp, rl = ups[0][0], ups[0][2]
            elif dns:
                sp, sl = dns[0][0], dns[0][2]
            if rp < sp:
                continue

        def node(l, p):
            return {"A": l["A"], "C": l["C"], "slope": round(l["slope"], 5),
                    "px": round(p, 4), "skip": l["skip"], "tag": l["tag"],
                    "hits": hits_tbl[l["kind"]][hidx[l["kind"]][id(l)]][kt[t] if l["kind"] == "top" else kb[t]]}
        out[t] = {"res": node(rl, rp), "sup": node(sl, sp), "rp": rp, "sp": sp}
    return out


def make_lines_widthgap(bars, pool, tau=0.15, shape_force=True,
                        enforce_order=True, tol=LINE_HIT_TOL):
    """PL-CHWIDTH-001：宽度改善触发换线的 tight 变体（600406 对照档，不改主档）。

    核心：前一日的线对今日仍包住收盘(inband)时，**不无条件重选**；只有满足下列任一才换：
      ① 价格出区间(rp<c 或 sp>c) —— 观察区间失效；
      ② 新线对宽度 w_best 比当前 w_cur 小 tau 以上((w_cur−w_best)/w_cur > tau) —— 显著更贴；
      ③ shape_force 且当前线对 dW/dt = slope_res − slope_sup > 0（扩张三角）—— 判据驱动。
    🚨 tau=0 等价原 tight(逐日重选)；纯沿用(不看 tau/形态)会粘死在宽通道→策略 0 笔，禁用。
    探测定档 tau=0.15 + shape_force：600406 全周期换线 1010→929、近30日 18→18、
    收益 +382.64%→+369.64%、回撤 18.45%→14.56%（收益/回撤 20.74→23.04）。
    """
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    hits_tbl = line_hits_table(pool, tol)
    hidx = {"top": {id(l): i for i, l in enumerate(pool["top"])},
            "bottom": {id(l): i for i, l in enumerate(pool["bottom"])}}
    ep_t, ep_b = pool["eps"]["top"], pool["eps"]["bottom"]
    out = [None] * len(bars)
    kt = [bisect.bisect_right([e["date"] for e in ep_t], d) for d in dates]
    kb = [bisect.bisect_right([e["date"] for e in ep_b], d) for d in dates]
    prev = None  # (res_line, sup_line) 上一交易日生效线对
    for t in range(len(bars)):
        d, c = dates[t], closes[t]
        act_t = [(i, l) for i, l in enumerate(pool["top"]) if l["birth"] <= d and pool_px(l, t) > 0]
        act_b = [(i, l) for i, l in enumerate(pool["bottom"]) if l["birth"] <= d and pool_px(l, t) > 0]
        if not act_t or not act_b:
            continue
        tp = [(pool_px(l, t), i, l) for i, l in act_t]
        bp = [(pool_px(l, t), i, l) for i, l in act_b]
        above = [x for x in tp if x[0] >= c] or [max(tp, key=lambda x: x[0])]
        below = [x for x in bp if x[0] <= c] or [min(bp, key=lambda x: x[0])]
        rp_best, _ib, rl = min(above, key=lambda x: x[0])
        sp_best, _is, sl = max(below, key=lambda x: x[0])
        if enforce_order and rp_best < sp_best:
            ups = sorted([x for x in tp if x[0] > rp_best], key=lambda x: -x[0])
            dns = sorted([x for x in bp if x[0] < sp_best], key=lambda x: x[0])
            if ups and (not dns or abs(ups[0][0] - sp_best) <= abs(rp_best - dns[0][0])):
                rp_best, rl = ups[0][0], ups[0][2]
            elif dns:
                sp_best, sl = dns[0][0], dns[0][2]
        w_best = rp_best - sp_best
        if prev:
            pr, ps = prev
            rp0, sp0 = pool_px(pr, t), pool_px(ps, t)
            inband = rp0 > 0 and sp0 > 0 and rp0 >= c >= sp0
            if inband:
                w_cur = rp0 - sp0
                improving = (w_cur - w_best) / w_cur if w_cur > 0 else 1.0
                expanding = (pr["slope"] - ps["slope"]) > 0 if shape_force else False
                if improving <= tau and not expanding:
                    def keep_node(l, p):
                        return {"A": l["A"], "C": l["C"], "slope": round(l["slope"], 5),
                                "px": round(p, 4), "skip": l["skip"], "tag": l["tag"],
                                "hits": hits_tbl[l["kind"]][hidx[l["kind"]][id(l)]][
                                    kt[t] if l["kind"] == "top" else kb[t]]}
                    out[t] = {"res": keep_node(pr, rp0), "sup": keep_node(ps, sp0),
                              "rp": rp0, "sp": sp0}
                    continue
        def node(l, p):
            return {"A": l["A"], "C": l["C"], "slope": round(l["slope"], 5),
                    "px": round(p, 4), "skip": l["skip"], "tag": l["tag"],
                    "hits": hits_tbl[l["kind"]][hidx[l["kind"]][id(l)]][
                        kt[t] if l["kind"] == "top" else kb[t]]}
        out[t] = {"res": node(rl, rp_best), "sup": node(sl, sp_best),
                  "rp": rp_best, "sp": sp_best}
        prev = (rl, sl)
    return out


def count_line_switches(lines, dates, start="2012-01-01", end=None):
    """统计线对 ID 换线次数（相邻两有效日 res.tag|sup.tag 不同即记 1 次）。"""
    n = 0
    prev = None
    for i, L in enumerate(lines):
        if not L:
            continue
        d = dates[i]
        if d < start or (end and d > end):
            continue
        lid = (L["res"]["tag"], L["sup"]["tag"])
        if prev is not None and lid != prev:
            n += 1
        prev = lid
    return n


def clip_line_window(ln, bars, lo=0.35, hi=1.8):
    """纯视觉裁剪：把线价落在收盘 lo~hi 倍之间的连续区间切成若干段返回（不参与任何计算）。"""
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    runs = []
    cur = []
    for t in range(ln["ady"], len(bars)):
        ok = closes[t] > 0 and lo <= pool_px(ln, t) / closes[t] <= hi
        if ok:
            cur.append(t)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    out = []
    for r in runs:
        if len(r) < 2:
            continue
        t0, t1 = r[0], r[-1]
        out.append({"sdate": dates[t0], "spx": round(pool_px(ln, t0), 2),
                    "edate": dates[t1], "epx": round(pool_px(ln, t1), 2), "bars": t1 - t0 + 1})
    return out


def pool_stats(lines, bars):
    """候选线池口径的线切换次数、夹住率。"""
    closes = [b["close"] for b in bars]
    valid = 0
    sw_r = sw_s = 0
    inside = 0
    prev_r = prev_s = None
    first = last = None
    for i, x in enumerate(lines):
        if not x:
            continue
        valid += 1
        if first is None:
            first = bars[i]["date"]
        last = bars[i]["date"]
        kr = (x["res"]["A"]["date"], x["res"]["C"]["date"])
        ks = (x["sup"]["A"]["date"], x["sup"]["C"]["date"])
        if prev_r is not None and kr != prev_r:
            sw_r += 1
        if prev_s is not None and ks != prev_s:
            sw_s += 1
        prev_r, prev_s = kr, ks
        if x["sup"]["px"] <= closes[i] <= x["res"]["px"]:
            inside += 1
    return {"valid_bars": valid, "first": first, "last": last,
            "switch_res": sw_r, "switch_sup": sw_s, "switch": sw_r + sw_s,
            "inside": inside, "inside_pct": round(100 * inside / valid, 1) if valid else 0}


def make_clean_channels(bars, syn):
    """🚨 清除重画版（TRENDROLL-005）：相邻两组 ABC 构成一条通道，单调推进，绝不倒退。

    旧口径把「最近一组顶 ABC」与「最近一组底 ABC」独立拼接，两个窗口错配：
    2012~2026 有 48.3% 有效 bar 收盘价落在所谓通道之外，顶/底端点各切换 41/47 次，
    出现用户截图中的倒来倒去的竖线与乱线。本版修正：
      1) 通道必须由**相邻两组 ABC**组成：上沿=第 k+1 组 A顶-C顶，下沿=第 k+2 组 A底-C底，
         两组共享 B/C 结构窗口，不再跨窗口乱配；
      2) 下沿 C 端点确认日 = 通道生效日，之前不画（无前视）；
      3) 逐日硬校验 `sup <= close <= res` 且 `res >= sup`，任一条不满足即判定通道失效；
      4) 失效后只推进到**下一组相邻 ABC 通道**，永不回退、不复用旧线；
      5) 失效空窗不画线、不交易（图上两段实线之间断开），因此有线的日子价格必在两线之间。
    这是「清除重画」的可审计实现：线更少、无倒挂、无越界，但覆盖率显著下降。
    """
    dates = [b["date"] for b in bars]
    closes = [b["close"] for b in bars]
    eps = syn["endpoints"]
    channels = []
    for k in range(len(eps) - 3):
        if not (eps[k]["kind"] == "top" and eps[k + 1]["kind"] == "bottom"
                and eps[k + 2]["kind"] == "top" and eps[k + 3]["kind"] == "bottom"):
            continue
        ta, tc, ba, bc = eps[k], eps[k + 2], eps[k + 1], eps[k + 3]
        tbar = bisect.bisect_left(dates, ta["date"])
        cbar = bisect.bisect_left(dates, tc["date"])
        bbar = bisect.bisect_left(dates, ba["date"])
        dbar = bisect.bisect_left(dates, bc["date"])
        if cbar <= tbar or dbar <= bbar or bc["date"] <= tc["date"]:
            continue
        channels.append({
            "top_group": k + 1, "bottom_group": k + 2, "confirm_date": bc["date"],
            "top_A": {"date": ta["date"], "price": ta["price"]},
            "top_C": {"date": tc["date"], "price": tc["price"]},
            "bot_A": {"date": ba["date"], "price": ba["price"]},
            "bot_C": {"date": bc["date"], "price": bc["price"]},
            "top_bar": tbar, "top_C_bar": cbar, "bot_bar": bbar, "bot_C_bar": dbar,
            "res_slope": (tc["price"] - ta["price"]) / (cbar - tbar),
            "sup_slope": (bc["price"] - ba["price"]) / (dbar - bbar),
        })
    lines = [None] * len(bars)
    cur = 0
    invalid_log = []
    used = {}
    for i, d in enumerate(dates):
        if cur >= len(channels):
            break
        c = channels[cur]
        if d < c["confirm_date"]:
            continue
        rp = c["top_A"]["price"] + c["res_slope"] * (i - c["top_bar"])
        sp = c["bot_A"]["price"] + c["sup_slope"] * (i - c["bot_bar"])
        cl = closes[i]
        if sp <= 0 or rp < sp or cl > rp or cl < sp:
            reason = ("支撑线非正" if sp <= 0 else
                      "压制<支撑" if rp < sp else
                      "收盘上破压制" if cl > rp else "收盘下破支撑")
            invalid_log.append({
                "date": d, "top_group": c["top_group"], "bottom_group": c["bottom_group"],
                "reason": reason, "close": round(cl, 2),
                "res": round(rp, 2), "sup": round(sp, 2),
                "top_A": c["top_A"]["date"], "top_C": c["top_C"]["date"],
                "bot_A": c["bot_A"]["date"], "bot_C": c["bot_C"]["date"],
            })
            cur += 1
            continue
        def node(a, cpt, slope, p):
            return {"A": {"date": a["date"], "price": a["price"]},
                    "C": {"date": cpt["date"], "price": cpt["price"]},
                    "slope": round(slope, 5), "px": round(p, 4)}
        lines[i] = {
            "res": node(c["top_A"], c["top_C"], c["res_slope"], rp),
            "sup": node(c["bot_A"], c["bot_C"], c["sup_slope"], sp),
            "channel": {"top_group": c["top_group"], "bottom_group": c["bottom_group"]},
        }
        used[c["top_group"]] = used.get(c["top_group"], 0) + 1
    vidx = [i for i, x in enumerate(lines) if x]
    diag = {
        "n_channels": len(channels), "n_used": len(used),
        "valid_bars": len(vidx), "first": dates[vidx[0]] if vidx else None,
        "last": dates[vidx[-1]] if vidx else None,
        "coverage_pct": round(100 * len(vidx) / (len(dates) - vidx[0]), 1) if vidx else 0.0,
        "invalid_bars": len(dates) - len(vidx),
        "outside": sum(1 for i in vidx if not (lines[i]["sup"]["px"] <= closes[i] <= lines[i]["res"]["px"])),
        "inversion": {"bars": sum(1 for i in vidx if lines[i]["res"]["px"] < lines[i]["sup"]["px"]),
                      "pct": 0.0, "first": None, "last": None},
        "res_high": [], "sup_low": [], "res_jumps": [], "sup_jumps": [],
        "invalid_log": invalid_log, "used": used,
    }
    return lines, diag, channels


def simulate(bars, lines, ret_close, near=10, start=TRADE_START, with_series=False,
             exit_break_sup=False, exit_dead72=True, exit_dead12_filter=True,
             exit_vol_th=1.5, exit_m12_window=10,
             entry_gold12_vol=False, entry_gold72_vol=False, entry_vol_th=1.5,
             entry_near_gold14=False, entry_near_pair=None,
             entry_gate_pxma=None, exit1_hold_loss=None):
    """收益用 ret_close（日期→复权价）；距离/交叉用 bars 不复权。

    🚨 入场（TRENDROLL-011，用户 2026-12-03：「1、距支撑0~near%且MA5金叉MA12；2、MA5金叉MA12 放量；
    3、MA5金叉MA72 放量」）——三条取 **OR**：
      ① near  : MA5 金叉 MA12 且 0 ≤ 距支撑 ≤ near%（需当日有可用双线）
      ② vol12 : MA5 金叉 MA12 且 量/前5日均量 ≥ entry_vol_th（不看线距，无线的日子也可触发）
      ③ vol72 : MA5 金叉 MA72 且 量/前5日均量 ≥ entry_vol_th（不看线距）
    entry_gold12_vol / entry_gold72_vol 默认 False → 退回 009 的「只做①」口径。
    entry_near_gold14=True → 条件① 的触发信号由「MA5 金叉 MA12」换成「MA1 金叉 MA4」
    （TRENDROLL-017，用户 2026-12-03：「用 near=12% 且日线 M1叉M4 替换 ①距支撑 0~near% + 金叉M12」）。
    entry_near_pair=(f, s) → 通用版：条件① 的触发信号 = 「MAf 金叉 MAs」，f=1 即收盘价本身。
    （TRENDROLL-018，用户 2026-12-03：「多几组 M1、M2、M3、M4、M5 两两组合，哪种胜率更高」）

    🚨 entry_gate_pxma=n（LOCAL-STAGE，用户 2026-12-05 三十二轮：「某些局部阶段可以引用一些分析」）：
       **局部**趋势过滤 —— 只在「收盘价 > MA_n」时才允许 **②③ 放量入场**；**① 回踩支撑不受限**。
       ⇒ 追突破在长期均线下方＝接飞刀；回踩支撑本就允许左侧建仓，不该一起砍。
       这是「局部净化」而非「全局闸门」：同一 M72 条件全局用 = −450pp，只用在②③上 = +17.66pp。
       默认 None（关闭）⇒ 所有历史探针/网格零影响。n 用标准 72，**不按收益搜**（邻域 30~78 全正、72 非峰）。

    🚨 离场（TRENDROLL-009）：MA5 死叉 MA12 当日 放量(≥exit_vol_th) 或 M12 向下(W) → 离场；
    缩量且 M12 向上视为洗盘持有。
    🚨 主档口径见 EXIT_PRESETS：默认 "009a"（死叉M12 过滤，**不含** 死叉M72）；
       "009" = 009a + 死叉M72 无条件（2026-12-04 之前的主档，可用 --exit 009 复现）。
    exit_dead12_filter=False 时退回旧口径「近压制 −near~0% + 死叉 MA12」。

    🚨 exit1_hold_loss=(hold_min, loss_th)（TR-32 LOCAL，用户 2026-12-05 三十四轮 B：「换攻①仓专用离场」）：
       **仅对 ① 回踩支撑仓**（`src1`，即开仓当日满足「近支撑 + M{n}叉M{n}」）生效，②③ 放量仓不受影响：
       持仓 ≥ hold_min 日 **且** 浮亏 ≥ loss_th% **且** MA72 转下(20日窗口) ⇒ 离场。
       语义 = 「① 的入场理由（回踩支撑不破）已失效，且长期趋势已转向」⇒ 结构性判据，**不含 ATR/波动率单位**。
       🚨 刻意不用 ATR：`c < 入场价−2N` 的落点随标的波动率漂移（600309 落 −10~−14%、600406 落 −16.01%），
       那才是海龟 ATR 版跨标反向的真因。去掉 ATR 后 600309 阈值窗从 0.7pp 拓到 **5~11% 全正**。
       默认 None（关闭）⇒ 所有历史探针/网格零影响。
    """
    dates = [b["date"] for b in bars]
    closes_all = [b["close"] for b in bars]
    vols = [b.get("volume") or 0 for b in bars]
    m4 = ma(closes_all, 4)
    m5, m12, m72 = ma(closes_all, 5), ma(closes_all, 12), ma(closes_all, 72)
    # 条件① 的近支撑金叉均线对（通用版）：entry_near_pair 优先，其次 entry_near_gold14=(1,4)
    near_pair = tuple(entry_near_pair) if entry_near_pair else ((1, 4) if entry_near_gold14 else None)
    gma = ma(closes_all, entry_gate_pxma) if entry_gate_pxma else None
    m72_down = ([bool(i >= 20 and m72[i] and m72[i - 20] and m72[i] < m72[i - 20])
                 for i in range(len(bars))] if exit1_hold_loss else None)
    _mac = {}
    if near_pair:
        for k in near_pair:
            if k not in _mac:
                _mac[k] = closes_all if k == 1 else ma(closes_all, k)
    i0 = next(i for i, d in enumerate(dates) if d >= start)
    n = len(bars)
    pos = None
    trades = []
    skipped_nonpos = 0          # 收益序列非正价（qfq 负价/零价）导致未入场的触发次数
    nav = 1.0
    peak = 1.0
    mdd = 0.0
    exposure = 0
    daily = []
    for i in range(i0, n):
        d = dates[i]
        c = bars[i]["close"]
        ln = lines[i]
        sup = ln["sup"]["px"] if ln else None
        res = ln["res"]["px"] if ln else None
        ds = (c / sup - 1) * 100 if sup else None
        dr = (c / res - 1) * 100 if res else None
        # 🚨 i > 0 守卫不可省（2026-12-06 修）：`i - 1` 在 i==0 时回绕成**末元素**，
        #   守卫会「假通过」并把最后一日的 MA 与首日比 —— 既是 None 比较崩溃点，也是隐性前视。
        gold = bool(i > 0 and m5[i - 1] and m12[i - 1]
                    and m5[i - 1] <= m12[i - 1] and m5[i] > m12[i])
        gold72 = bool(i > 0 and m5[i - 1] and m72[i - 1]
                      and m5[i - 1] <= m72[i - 1] and m5[i] > m72[i])
        # M1×M4 金叉：MA1 就是当日收盘价 → 等价「收盘价上穿 4 日均线」
        gold14 = bool(i > 0 and m4[i - 1] is not None
                      and closes_all[i - 1] <= m4[i - 1] and closes_all[i] > m4[i])
        gold_pair = False
        if near_pair:
            mf_, ms_ = _mac[near_pair[0]], _mac[near_pair[1]]
            gold_pair = bool(i > 0 and mf_[i - 1] is not None and ms_[i - 1] is not None
                             and mf_[i - 1] <= ms_[i - 1] and mf_[i] > ms_[i])
        near_tag = (f"近支撑+M{near_pair[0]}叉M{near_pair[1]}" if near_pair else "近支撑")
        dead = bool(i > 0 and m5[i - 1] and m12[i - 1]
                    and m5[i - 1] >= m12[i - 1] and m5[i] < m12[i])
        dead72 = bool(i > 0 and m5[i - 1] and m72[i - 1]
                      and m5[i - 1] >= m72[i - 1] and m5[i] < m72[i])
        base = vols[i - 5:i]
        vol_ratio = (vols[i] / (sum(base) / len(base))) if len(base) == 5 and sum(base) > 0 else 0.0
        m12_down = bool(i >= exit_m12_window and m12[i - exit_m12_window] and m12[i] < m12[i - exit_m12_window])
        reason = None
        if pos is None:
            esrc = None
            near_sig = gold_pair if near_pair else gold
            if near_sig and ds is not None and 0 <= ds <= near:
                esrc = near_tag
            # 🚨 局部趋势过滤只作用于 ②③：价在 MA_n 下方时不追放量突破（① 的 esrc 保留，不受影响）
            _g_ok = (gma is None) or bool(gma[i] and c > gma[i])
            if entry_gold12_vol and gold and vol_ratio >= entry_vol_th and _g_ok:
                esrc = (esrc + "+" if esrc else "") + "金叉M12放量"
            if entry_gold72_vol and gold72 and vol_ratio >= entry_vol_th and _g_ok:
                esrc = (esrc + "+" if esrc else "") + "金叉M72放量"
            # 🚨 收益口径守护（2026-12-05，600309 暴露）：ret_close 可能是 qfq（复权后早期负价/零价），
            #    用它做分母会 ZeroDivisionError。qfq 负价区间本就不该计收益（页面有「收益口径对照」专项），
            #    故非正价直接不入场，并计入 skip 数供页面标注。
            if esrc and ret_close.get(d) is not None and ret_close[d] > 0:
                pos = {"e": d, "i": i, "px": c, "ds": round(ds, 2) if ds is not None else None,
                       "rq": ret_close[d], "esrc": esrc,
                       # ① 仓标记：开仓当日「近支撑 + M{n}叉M{n}」成立（与别名无关，取条件本身）
                       "src1": bool(near_sig and ds is not None and 0 <= ds <= near)}
            elif esrc:
                skipped_nonpos += 1
        else:
            exposure += 1
            if exit_dead12_filter:
                if dead and (vol_ratio >= exit_vol_th or m12_down):
                    reason = "死叉M12" + ("+放量" if vol_ratio >= exit_vol_th else "") + ("+M12向下" if m12_down else "")
            else:
                if dead and dr is not None and -near <= dr <= 0:
                    reason = "近压制+死叉M12"
            if exit_dead72 and dead72:
                reason = "MA5死叉MA72"
            # 🚨 ①仓专用离场（结构型，无 ATR）：持够久 + 亏够深 + M72 转下 ⇒ 入场理由已失效
            if exit1_hold_loss and pos.get("src1"):
                _hold_n = i - pos["i"]
                _pf = (ret_close[d] / pos["rq"] - 1) * 100 if ret_close.get(d) else None
                if (_hold_n >= exit1_hold_loss[0] and _pf is not None
                        and _pf <= -abs(exit1_hold_loss[1]) and m72_down[i]):
                    reason = (f"①仓持≥{exit1_hold_loss[0]}日且亏≥{exit1_hold_loss[1]:g}%"
                              f"(M72转下)")
            if reason is None and exit_break_sup and ds is not None and ds < 0:
                reason = "跌破支撑"
            if reason:
                rp = ret_close[d]
                if rp is None or rp <= 0:      # 同一守护：离场日非正价 ⇒ 顺延，不强平
                    reason = None
                    pos_i_hold = True
                if reason:
                    r = (rp / pos["rq"]) * (1 - COST) - 1
                    trades.append({"e": pos["e"], "ep": round(pos["px"], 2), "x": d,
                                   "xp": round(c, 2), "d": i - pos["i"], "r": round(r * 100, 2),
                                   "reason": reason, "entry_ds": pos["ds"], "esrc": pos["esrc"],
                                   "exit_dr": round(dr, 2) if dr is not None else None})
                    nav *= (1 + r)
                    pos = None
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
        if with_series:
            daily.append({"date": d, "close": c,
                          "res": round(res, 2) if res else None,
                          "sup": round(sup, 2) if sup else None,
                          "d_sup": round(ds, 2) if ds is not None else None,
                          "d_res": round(dr, 2) if dr is not None else None,
                          "pos": bool(pos), "nav": round(nav, 4),
                          "res_A": ln["res"]["A"]["date"] if ln else None,
                          "res_C": ln["res"]["C"]["date"] if ln else None,
                          "sup_A": ln["sup"]["A"]["date"] if ln else None,
                          "sup_C": ln["sup"]["C"]["date"] if ln else None,
                          "res_hits": ln["res"].get("hits") if ln else None,
                          "sup_hits": ln["sup"].get("hits") if ln else None})
    # 🚨 2026-12-05 十轮核对修正：末日（最后一根 bar）才入场的持仓，若按收盘强平 = 同一根 bar 进出，
    #   T+1 不可成交 ⇒ 假交易（d=0、r 只剩 −0.1% 成本）。这类记录此前会计入笔数并压低胜率
    #   （006/007 各 1 笔、008 1 笔），现改为「末日不开新仓」，早先入场者在末日仍正常强平。
    if pos and pos["i"] < n - 1:
        d = dates[n - 1]
        r = (ret_close[d] / pos["rq"]) * (1 - COST) - 1
        trades.append({"e": pos["e"], "ep": round(pos["px"], 2), "x": d,
                       "xp": round(bars[-1]["close"], 2), "d": n - 1 - pos["i"],
                       "r": round(r * 100, 2), "reason": "期末强平",
                       "entry_ds": pos["ds"], "esrc": pos["esrc"], "exit_dr": None})
        nav *= (1 + r)
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
        # 🚨 期末强平那笔不在主循环里，净值序列末根必须对齐复利终值（否则曲线末端少一段）
        if with_series and daily:
            daily[-1]["nav"] = round(nav, 4)
    n_tr = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    total_days = n - i0
    bench = (ret_close[dates[-1]] / ret_close[dates[i0]] - 1) * 100
    out = {"n": n_tr, "wins": wins, "win": round(100 * wins / n_tr, 1) if n_tr else 0.0,
           "ret": round((nav - 1) * 100, 2), "bench": round(bench, 2),
           "excess": round((nav - 1) * 100 - bench, 2), "mdd": round(mdd, 2),
           "expo": round(100 * exposure / total_days, 1),
           "avg_hold": round(sum(t["d"] for t in trades) / n_tr, 1) if n_tr else 0,
           "skipped_nonpos": skipped_nonpos,   # >0 说明该收益口径在该标的不可用（qfq 负价区）
           "trades": trades}
    if with_series:
        out["daily"] = daily
    return out


def yearly_stats(trades):
    y = {}
    for t in trades:
        k = t["e"][:4]
        y.setdefault(k, {"n": 0, "wins": 0, "ret_sum": 0})
        y[k]["n"] += 1
        y[k]["wins"] += t["r"] > 0
        y[k]["ret_sum"] += t["r"]
    return [{"year": k, "n": v["n"], "win": round(100 * v["wins"] / v["n"], 1),
             "sum_r": round(v["ret_sum"], 2)} for k, v in sorted(y.items())]


def entry_gap_diag(bars, lines, near=10, vol_th=1.5, start=TRADE_START, near_gold14=False):
    """逐次「金叉信号」的入场可用性诊断——回答「为什么某段时间没有交易」。

    🚨 入场三条取 OR（TRENDROLL-011）：①金叉M12 且 0≤ds≤near；②金叉M12 放量；③金叉M72 放量。
    对每个金叉日（M12 或 M72）判定：ok / block_far / block_below / block_novol / no_line。
    """
    dates = [b["date"] for b in bars]
    cl = [b["close"] for b in bars]
    vols = [b.get("volume") or 0 for b in bars]
    m4 = ma(cl, 4)
    m5, m12, m72 = ma(cl, 5), ma(cl, 12), ma(cl, 72)
    rows = []
    for i in range(1, len(dates)):
        if dates[i] < start:
            continue
        gold12 = bool(m5[i - 1] and m12[i - 1] and m5[i - 1] <= m12[i - 1] and m5[i] > m12[i])
        gold72 = bool(m5[i - 1] and m72[i - 1] and m5[i - 1] <= m72[i - 1] and m5[i] > m72[i])
        gold14 = bool(m4[i - 1] is not None and cl[i - 1] <= m4[i - 1] and cl[i] > m4[i])
        if not (gold12 or gold72 or (near_gold14 and gold14)):
            continue
        base = vols[i - 5:i]
        vr = (vols[i] / (sum(base) / len(base))) if len(base) == 5 and sum(base) > 0 else 0.0
        ln = lines[i]
        sup = ln["sup"]["px"] if ln else None
        res = ln["res"]["px"] if ln else None
        ds = (cl[i] / sup - 1) * 100 if sup else None
        dr = (cl[i] / res - 1) * 100 if res else None
        hits = []
        near_sig = gold14 if near_gold14 else gold12
        if near_sig and ds is not None and 0 <= ds <= near:
            hits.append("near")
        if gold12 and vr >= vol_th:
            hits.append("vol12")
        if gold72 and vr >= vol_th:
            hits.append("vol72")
        if hits:
            st = "ok"
        elif not ln:
            st = "no_line"
        elif ds < 0:
            st = "block_below"
        elif ds > near:
            st = "block_far"
        else:
            st = "block_novol"
        kinds = []
        if near_gold14 and gold14:
            kinds.append("M14")
        if gold12:
            kinds.append("M12")
        if gold72:
            kinds.append("M72")
        rows.append({"date": dates[i], "kind": "+".join(kinds),
                     "close": cl[i], "sup": round(sup, 2) if sup else None,
                     "res": round(res, 2) if res else None,
                     "ds": round(ds, 2) if ds is not None else None,
                     "dr": round(dr, 2) if dr is not None else None,
                     "vr": round(vr, 2), "hits": hits, "status": st})
    return rows


def wilson_ci(n, k, z=1.96):
    """胜率的 Wilson 95% 置信区间（%）。n 小的时候用来判断「组长胜率高」是不是噪声。"""
    if not n:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return [round(100 * (c - m) / d, 1), round(100 * (c + m) / d, 1)]


def position_gaps(dates, trades):
    """相邻两笔之间的空仓区间（交易日数），用于说明策略本身有多稀疏。"""
    idx = {d: i for i, d in enumerate(dates)}
    out = []
    for a, b in zip(trades, trades[1:]):
        i, j = idx.get(a["x"]), idx.get(b["e"])
        if i is None or j is None:
            continue
        out.append({"from": a["x"], "to": b["e"], "bars": j - i})
    return sorted(out, key=lambda x: -x["bars"])


def line_diagnostics(daily):
    n = len(daily)
    res_high = sorted(
        [{"date": s["date"], "close": s["close"], "line": s["res"],
          "ratio": round(s["res"] / s["close"], 2), "A": s["res_A"], "C": s["res_C"]}
         for s in daily if s["res"] and s["res"] / s["close"] > 1.35], key=lambda x: -x["ratio"])
    sup_low = sorted(
        [{"date": s["date"], "close": s["close"], "line": s["sup"],
          "ratio": round(s["sup"] / s["close"], 2), "A": s["sup_A"], "C": s["sup_C"]}
         for s in daily if s["sup"] and s["sup"] / s["close"] < 0.65], key=lambda x: x["ratio"])
    def jumps(key):
        out = []
        for i in range(1, n):
            p, c = daily[i - 1], daily[i]
            if not p[key] or not c[key]:
                continue
            chg = (c[key] / p[key] - 1) * 100
            if abs(chg) > 30:
                out.append({"date": c["date"], "from": p[key], "to": c[key],
                            "chg": round(chg, 1), "A": c[key + "_A"], "C": c[key + "_C"]})
        return sorted(out, key=lambda x: -abs(x["chg"]))
    inv = [s for s in daily if s["res"] and s["sup"] and s["res"] < s["sup"]]
    return {"n": n, "res_high": res_high[:10], "sup_low": sup_low[:10],
            "res_jumps": jumps("res")[:10], "sup_jumps": jumps("sup")[:10],
            "inversion": {"bars": len(inv), "pct": round(len(inv) / n * 100, 1) if n else 0,
                          "first": inv[0]["date"] if inv else None,
                          "last": inv[-1]["date"] if inv else None}}


def main():
    global EXIT_MODE, MAIN_EXIT_KW
    import argparse
    ap = argparse.ArgumentParser(description="600309 滚动趋势线主档（PL-TRENDROLL-001）")
    ap.add_argument("--exit", default=EXIT_MODE, choices=list(EXIT_PRESETS),
                    help="主档离场口径：009a=死叉M12过滤（默认）/ 009=再叠加死叉M72 / 008 / 007 / 006")
    a = ap.parse_args()
    EXIT_MODE = a.exit
    MAIN_EXIT_KW = dict(EXIT_PRESETS[EXIT_MODE])
    print(f"离场口径：{EXIT_MODE} → {MAIN_EXIT_KW}")

    raw = load("600309-daily-2010-raw.json")
    hfq = load("600309-daily-2010-hfq.json")
    qfq = load("600309-daily-2010-qfq.json")
    dates = [b["date"] for b in raw]
    hq = {b["date"]: b["close"] for b in hfq}
    qq = {b["date"]: b["close"] for b in qfq}
    rq = {b["date"]: b["close"] for b in raw}
    assert len(dates) == len(hq) == len(qq) == 3969

    # 1) 日K端点 → M5×M72 交叉 → 合成K线
    eps_d = daily_endpoints(raw, "close", 4, CONFIRM_D)
    candles, crosses = build_synthetic_candles(raw, eps_d, 5, 72, CONFIRM_D)
    # 2) 合成K线二次缠论 → ABC（🚨 用户规则：94根不做包含处理，直接分型→笔→ABC）
    syn = synth_abc(candles, SYN_GAP, merge=False)
    syn_merge = synth_abc(candles, SYN_GAP, merge=True)  # 原版口径对照：包含处理→8组
    print(f"交叉 {len(crosses)} → 合成K线 {len(candles)}（不合并）→ 分型 {syn['n_fractals']} → 笔 {len(syn['strokes'])} → 端点 {len(syn['endpoints'])} → ABC {len(syn['abcs'])}"
          f"｜对照：含包含处理 {syn_merge['merged_n']} 根 → {len(syn_merge['abcs'])} 组 ABC")
    # 3) 🚨 主档（TRENDROLL-008）：顶链/底链各自取最近两个已确认端点连线并延长，离场加 MA5死叉MA72 硬性分支
    #    只保留 压制>=支撑 顺序约束，不再做 0.70~1.50 线价/收盘 比例过滤
    pool = build_line_pool(raw, syn, POOL_MAX_SKIP)
    lines_main = make_lines_pool(raw, pool, True, "hits", LINE_HIT_TOL)   # 🚨 012 主档：相邻 + 跳连 + 过端点优先
    lines_adj = make_lines_syn(raw, syn, enforce_order=True, lo=0.0, hi=0.0, maxlook=None)  # 011 相邻口径
    main = simulate(raw, lines_main, hq, near=NEAR_MAIN, with_series=True, **ENTRY_017, **MAIN_EXIT_KW)
    # 对照：013 原口径（①=MA5金叉MA12），必须显式写全参数，不能用 ENTRY_017
    main_013 = simulate(raw, lines_main, hq, near=NEAR_MAIN,
                        entry_gold12_vol=True, entry_gold72_vol=True,
                        entry_vol_th=ENTRY_VOL_TH, entry_near_gold14=False, **MAIN_EXIT_KW)
    lines_tight = make_lines_pool(raw, pool, True, "tight", LINE_HIT_TOL)   # 对照：「最贴近」选线
    tight_pick = simulate(raw, lines_tight, hq, near=NEAR_MAIN, **ENTRY_017, **MAIN_EXIT_KW)
    near_only = simulate(raw, lines_main, hq, near=NEAR_MAIN, with_series=True, entry_near_gold14=True, **MAIN_EXIT_KW)  # 对照：只做①（近支撑+M1叉M4）
    adj011 = simulate(raw, lines_adj, hq, near=NEAR_MAIN, with_series=True, **ENTRY_017, **MAIN_EXIT_KW)
    pstat = pool_stats(lines_main, raw)
    pstat_adj = pool_stats(lines_adj, raw)
    main_years = yearly_stats(main["trades"])
    dg = line_diagnostics(main["daily"])
    main_valid = [s for s in main["daily"] if s.get("res")]
    main_outside = sum(1 for s in main_valid if s["close"] > s["res"] or s["close"] < s["sup"])
    dg["valid_bars"] = len(main_valid)
    dg["outside"] = main_outside
    dg["outside_pct"] = round(100 * main_outside / len(main_valid), 1) if main_valid else 0
    dg["first"] = main_valid[0]["date"] if main_valid else None
    dg["last"] = main_valid[-1]["date"] if main_valid else None

    # 对照口径一：清除重画通道（005：相邻两组 ABC 成对 + 夹住价格校验）
    lines_clean, dg_clean, clean_channels = make_clean_channels(raw, syn)
    clean = simulate(raw, lines_clean, hq, near=NEAR_MAIN, with_series=True, **ENTRY_017, **MAIN_EXIT_KW)
    clean_valid = [s for s in clean["daily"] if s.get("res")]
    clean_outside = sum(1 for s in clean_valid if s["close"] > s["res"] or s["close"] < s["sup"])

    # 对照口径二：旧 004（同顶链/底链但加了 0.70~1.50 比例过滤）
    lines_ratio = make_lines_syn(raw, syn, enforce_order=True, lo=0.70, hi=1.50, maxlook=6)
    legacy = simulate(raw, lines_ratio, hq, near=NEAR_MAIN, with_series=True, **ENTRY_017, **MAIN_EXIT_KW)
    legacy_valid = [s for s in legacy["daily"] if s.get("res")]
    legacy_outside = sum(1 for s in legacy_valid if s["close"] > s["res"] or s["close"] < s["sup"])
    legacy_switches = {
        "res": sum(1 for a, b in zip([s["res_A"] for s in legacy_valid], [s["res_A"] for s in legacy_valid][1:]) if a != b),
        "sup": sum(1 for a, b in zip([s["sup_A"] for s in legacy_valid], [s["sup_A"] for s in legacy_valid][1:]) if a != b),
    }

    # 初始双线 = 第一条可用（顶链/底链都成形）的日期
    i_init = next((i for i, x in enumerate(lines_main) if x), None)
    init_out = None
    if i_init is not None:
        init_out = {"date": dates[i_init], "res": lines_main[i_init]["res"], "sup": lines_main[i_init]["sup"]}

    # near 敏感性
    near_sens = {}
    for near in (5, 8, 10, 12, 15, 20, 30):
        r = simulate(raw, lines_main, hq, near=near, **ENTRY_017, **MAIN_EXIT_KW)
        near_sens[str(near)] = {k: r[k] for k in ("n", "win", "ret", "bench", "excess", "mdd", "expo", "avg_hold", "trades")}

    # 🚨 TRENDROLL-018：「只做①」口径下，M1~M5 两两组合谁胜率更高（用户 2026-12-03）
    near_pair_sens = {}
    for a_, b_ in NEAR_PAIRS:
        r = simulate(raw, lines_main, hq, near=NEAR_MAIN, entry_near_pair=(a_, b_), **NEAR_PAIR_ONLY, **MAIN_EXIT_KW)
        near_pair_sens[f"M{a_}×M{b_}"] = {
            **{k: r[k] for k in ("n", "win", "ret", "bench", "excess", "mdd", "expo", "avg_hold")},
            "fast": a_, "slow": b_, "trades": r["trades"],
            # 胜率 95% 置信区间（Wilson 区间，用于判断组间差异是否显著）
            "win_ci": wilson_ci(r["n"], round(r["win"] * r["n"] / 100)),
        }
    # near × 均线对 矩阵（稳健性：换 near 后胜率冠军是否还一样）
    PAIR_NEARS = (8, 10, 12, 15, 20)
    near_pair_x_near = {}
    for a_, b_ in NEAR_PAIRS:
        row = {}
        for nv in PAIR_NEARS:
            r = simulate(raw, lines_main, hq, near=nv, entry_near_pair=(a_, b_), **NEAR_PAIR_ONLY, **MAIN_EXIT_KW)
            row[str(nv)] = {"n": r["n"], "win": r["win"], "ret": r["ret"], "mdd": r["mdd"]}
        near_pair_x_near[f"M{a_}×M{b_}"] = row
    pair_rank_win = sorted(near_pair_sens.items(), key=lambda kv: (-kv[1]["win"], -kv[1]["ret"]))
    pair_rank_ret = sorted(near_pair_sens.items(), key=lambda kv: -kv[1]["ret"])
    pair_win_champ_by_near = {
        str(nv): max(near_pair_sens, key=lambda k: (near_pair_x_near[k][str(nv)]["win"],
                                                    near_pair_x_near[k][str(nv)]["ret"]))
        for nv in PAIR_NEARS
    }
    pair_beats = {"ret": sum(1 for v in near_pair_sens.values() if v["ret"] > main["ret"]),
                  "mdd": sum(1 for v in near_pair_sens.values() if v["mdd"] < main["mdd"])}

    # 空窗诊断（用户 2026-12-03：「为什么没有 2023 年的交易了」）
    gap_rows = entry_gap_diag(raw, lines_main, NEAR_MAIN, ENTRY_VOL_TH, near_gold14=True)
    gap_cnt = {"ok": 0, "block_far": 0, "block_below": 0, "block_novol": 0, "no_line": 0}
    for r in gap_rows:
        gap_cnt[r["status"]] = gap_cnt.get(r["status"], 0) + 1
    gap_window = [r for r in gap_rows if "2023-10-01" <= r["date"] <= "2025-05-06"]
    gap_diag = {
        "n_cross": len(gap_rows), "counts": gap_cnt,
        "window": {"from": "2023-09-22", "to": "2025-05-06", "rows": gap_window,
                   "block_below": sum(1 for r in gap_window if r["status"] == "block_below"),
                   "block_far": sum(1 for r in gap_window if r["status"] == "block_far"),
                   "block_novol": sum(1 for r in gap_window if r["status"] == "block_novol"),
                   "no_line": sum(1 for r in gap_window if r["status"] == "no_line"),
                   "ok": sum(1 for r in gap_window if r["status"] == "ok")},
        "gaps": position_gaps(dates, main["trades"]),
        "near_fill": {k: {"n": near_sens[k]["n"], "win": near_sens[k]["win"], "ret": near_sens[k]["ret"],
                          "mdd": near_sens[k]["mdd"],
                          "n2024": sum(1 for t in near_sens[k]["trades"] if t["e"][:4] == "2024")}
                      for k in ("10", "15", "20", "30")},
    }

    # 画线口径敏感性（主档=顶链/底链无比例过滤；其余为审计对照）
    line_sens = {}
    for name, ln in [
        ("主档:相邻+跳连(skip≤4)", lines_main),
        ("对照:011 相邻线(只连相邻端点)", lines_adj),
        ("对照:顶链/底链 不校验顺序", make_lines_syn(raw, syn, enforce_order=False)),
        ("对照:加 0.70~1.50 比例过滤(旧004)", lines_ratio),
        (f"对照:005 相邻ABC通道(统一{EXIT_MODE}离场)", lines_clean),
        ("对照:gap=3", make_lines_syn(raw, synth_abc(candles, 3))),
        ("对照:gap=4", make_lines_syn(raw, synth_abc(candles, 4))),
        ("对照:含包含处理(8组)", make_lines_syn(raw, syn_merge)),
    ]:
        r = simulate(raw, ln, hq, near=NEAR_MAIN, **ENTRY_017, **MAIN_EXIT_KW)
        line_sens[name] = {k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "trades")}

    # 🚨 跳连范围敏感性（012）：skip 0/1/2/4/不限
    skip_sens = {}
    for ms in (0, 1, 2, 4, 6, None):
        pl = build_line_pool(raw, syn, ms)
        ln = make_lines_pool(raw, pl, True, "hits", LINE_HIT_TOL)
        r = simulate(raw, ln, hq, near=NEAR_MAIN, **ENTRY_017, **MAIN_EXIT_KW)
        st = pool_stats(ln, raw)
        skip_sens["ALL" if ms is None else str(ms)] = {
            "n_cand": len(pl["top"]) + len(pl["bottom"]),
            "switch": st["switch"], "inside_pct": st["inside_pct"],
            **{k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "expo", "avg_hold")}}

    # 🚨「过端点」容差敏感性（012 用户规则：过端点越多越重要）
    tol_sens = {}
    for tol in (0.01, 0.02, 0.03, 0.05):
        ln = make_lines_pool(raw, pool, True, "hits", tol)
        r = simulate(raw, ln, hq, near=NEAR_MAIN, **ENTRY_017, **MAIN_EXIT_KW)
        st = pool_stats(ln, raw)
        tol_sens[f"{int(tol*100)}%"] = {"switch": st["switch"], "inside_pct": st["inside_pct"],
                                        **{k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "expo")}}
    # 重要线清单：按最终（截至最后一日）过端点数排序
    hits_tbl = line_hits_table(pool, LINE_HIT_TOL)
    top_lines = []
    for kind in ("top", "bottom"):
        eps = pool["eps"][kind]
        for i, l in enumerate(pool[kind]):
            h = hits_tbl[kind][i][len(eps)]
            top_lines.append({"kind": kind, "tag": l["tag"], "skip": l["skip"], "hits": h,
                              "epA": l["A"]["date"], "epC": l["C"]["date"],
                              "pxA": l["A"]["price"], "pxC": l["C"]["price"],
                              "slope": round(l["slope"], 5)})
    top_lines.sort(key=lambda x: (-x["hits"], x["skip"]))

    # confirm/field 敏感性（日K端点确认根数影响合成K线）
    param_sens = {}
    for cd in (3, 5, 10):
        e = daily_endpoints(raw, "close", 4, cd)
        c, _ = build_synthetic_candles(raw, e, 5, 72, cd)
        ln = make_lines_syn(raw, synth_abc(c, SYN_GAP))
        r = simulate(raw, ln, hq, near=NEAR_MAIN, **ENTRY_017, **MAIN_EXIT_KW)
        param_sens[f"日端confirm{cd}"] = {k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "trades")}
    # 🚨 离场参数敏感性（009 用户规则）：放量阈值 × M12 方向窗口
    for th in (1.0, 1.1, 1.5, 2.0):
        r = simulate(raw, lines_main, hq, near=NEAR_MAIN, exit_vol_th=th, **ENTRY_017, **MAIN_EXIT_KW)
        param_sens[f"离场放量阈值{th}"] = {k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "avg_hold", "trades")}
    for w in (5, 10, 20):
        r = simulate(raw, lines_main, hq, near=NEAR_MAIN, exit_m12_window=w, **ENTRY_017, **MAIN_EXIT_KW)
        param_sens[f"离场M12窗口{w}"] = {k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "avg_hold", "trades")}
    eo = daily_endpoints(raw, "open", 4, CONFIRM_D)
    co, _ = build_synthetic_candles(raw, eo, 5, 72, CONFIRM_D)
    ln = make_lines_syn(raw, synth_abc(co, SYN_GAP))
    r = simulate(raw, ln, hq, near=NEAR_MAIN, **ENTRY_017, **MAIN_EXIT_KW)
    param_sens["日端field_open"] = {k: r[k] for k in ("n", "win", "ret", "excess", "mdd", "trades")}

    # 收益口径
    basis_sens = {}
    for name, series in [("hfq", hq), ("qfq", qq), ("raw", rq)]:
        r = simulate(raw, lines_main, series, near=NEAR_MAIN, **ENTRY_017, **MAIN_EXIT_KW)
        basis_sens[name] = {k: r[k] for k in ("n", "win", "ret", "bench", "excess", "mdd", "trades")}
    basis_sens["qfq"]["valid"] = False
    basis_sens["qfq"]["note"] = "无效对照：1377根负价（2010~2013）做分母，收益/回撤失真，不得引用"
    basis_sens["hfq"]["valid"] = True
    basis_sens["raw"]["valid"] = True
    basis_sens["raw"]["note"] = "不含分红，仅作边界对照"

    # 8 组 ABC 各自的 A-C 结构连线（静态线段，仅在 A~C 区间显示，不延长）
    segments = []
    for a in syn["abcs"]:
        ai = bisect.bisect_left(dates, a["A"]["date"])
        ci = bisect.bisect_left(dates, a["C"]["date"])
        segments.append({
            "idx": a["idx"], "kind": a["kind"],
            "barA": ai, "barC": ci,
            "dateA": a["A"]["date"], "dateC": a["C"]["date"],
            "priceA": a["A"]["price"], "priceC": a["C"]["price"],
            "line": a["line"], "confirm_date": a["confirm_date"],
        })

    # 合成K线→ABC 漏斗：🚨 用户规则 94 根不再包含处理，直接分型→笔→ABC
    funnel = {
        "crosses": len(crosses), "candles": len(candles),
        "merged": syn["merged_n"], "merged_dropped": len(candles) - syn["merged_n"],
        "no_merge": not syn["merge"],
        "fractals": syn["n_fractals"], "strokes": len(syn["strokes"]),
        "endpoints": len(syn["endpoints"]), "abcs": len(syn["abcs"]), "gap": SYN_GAP,
        "alt": {"merged": syn_merge["merged_n"], "merged_dropped": len(candles) - syn_merge["merged_n"],
                "fractals": syn_merge["n_fractals"], "strokes": len(syn_merge["strokes"]),
                "endpoints": len(syn_merge["endpoints"]), "abcs": len(syn_merge["abcs"])},
        "note": f"🚨 用户规则（2026-12-03）：94 根合成K线**不再做包含处理**，直接在每根合成K线 high/low 上找分型→笔→ABC，"
                f"得 {syn['n_fractals']} 分型 / {len(syn['strokes'])} 笔 / {len(syn['abcs'])} 组 ABC。"
                f"对照：synthetic-candles 原版含包含处理会把 94 合并成 {syn_merge['merged_n']} 根，只剩 {len(syn_merge['abcs'])} 组 ABC。",
    }

    # 对照 A：旧 006 口径（只有近压制+死叉M12，无任何硬性离场）→ 死扛 758 日
    no_break = simulate(raw, lines_main, hq, near=NEAR_MAIN, exit_break_sup=False, exit_dead72=False,
                        exit_dead12_filter=False, with_series=True, **ENTRY_017)
    # 对照 B：007 口径（近压制+死叉M12 / 跌破支撑），不含 M72 死叉
    brk = simulate(raw, lines_main, hq, near=NEAR_MAIN, exit_break_sup=True, exit_dead72=False,
                   exit_dead12_filter=False, with_series=True, **ENTRY_017)
    # 对照 C：008 口径（近压制+死叉M12 / 死叉M72），不含死叉过滤
    d72 = simulate(raw, lines_main, hq, near=NEAR_MAIN, exit_break_sup=False, exit_dead72=True,
                   exit_dead12_filter=False, with_series=True, **ENTRY_017)
    # 对照 D：死叉M12 过滤但去掉 M72 硬性
    only12 = simulate(raw, lines_main, hq, near=NEAR_MAIN, exit_break_sup=False, exit_dead72=False,
                      exit_dead12_filter=True, with_series=True, **ENTRY_017)
    no_break_2022 = [t for t in no_break["trades"] if t["e"] >= "2022-01-01"]
    main_2022 = [t for t in main["trades"] if t["e"] >= "2022-01-01"]
    # 量化「压制线离收盘有多远」：仅统计持仓 bar
    hold_ratio = sorted(s["res"] / s["close"] for s in no_break["daily"] if s.get("res") and s["pos"])
    no_break_ratio = hold_ratio[len(hold_ratio) // 2] if hold_ratio else 0.0
    no_break_max = hold_ratio[-1] if hold_ratio else 0.0
    recent = simulate(raw, lines_main, hq, near=NEAR_MAIN, start="2024-01-01", **ENTRY_017, **MAIN_EXIT_KW)
    current = next((s for s in reversed(main["daily"]) if s.get("res") is not None), main["daily"][-1])
    best = max(main["trades"], key=lambda t: t["r"]) if main["trades"] else None
    worst = min(main["trades"], key=lambda t: t["r"]) if main["trades"] else None
    SK_KEYS = ("0", "1", "2", "4", "6", "ALL")
    skip_n = "/".join(str(skip_sens[k]["n"]) for k in SK_KEYS)
    skip_ret = "/".join(f"{skip_sens[k]['ret']:.2f}" for k in SK_KEYS)
    n_jump = sum(1 for k in ("top", "bottom") for l in pool[k] if l["skip"] >= 1)
    n_cand = len(pool["top"]) + len(pool["bottom"])
    NEAR_KEYS = ("5", "8", "10", "12", "15", "20", "30")
    near_n = "/".join(str(near_sens[k]["n"]) for k in NEAR_KEYS)
    near_ret = "/".join(f"{near_sens[k]['ret']:.2f}" for k in NEAR_KEYS)
    conclusion = (
        f"🚨 **画法（TRENDROLL-012，用户 2026-12-03：「T8连T10 这样的跳空相连，增加压制线；T1 连 T4、T1 连 T6；"
        f"底部 B5 B6 可以一直延长，形成长有效的支撑，B5 连 B8」）**：端点仍取合成K线 25 个（12 顶 + 13 底），"
        f"但不再只连相邻端点——同类型端点<b>两两配对、允许跳过中间端点</b>（skip=j−i−1 ≤ {POOL_MAX_SKIP}），"
        f"候选线 <b>{n_cand}</b> 条（相邻 {n_cand - n_jump} + 跳连 {n_jump}）；每条线在 C 端点确认后入池、"
        f"<b>一直延长不被新端点顶掉</b>。"
        f"🚨 **选线（用户 2026-12-03：「端点的连线，过端点的数量越多，则越重要。端点一旦确定，就不会再变化」）**："
        f"对每条线数它<b>过几个同类型端点</b>（端点价与线价相差 ≤{LINE_HIT_TOL:.0%} 记过，含自身 A/C），"
        f"逐日优先选 <b>hits 最多</b>的一条（平手再取最贴近价格的）；端点一旦确认永久固定，"
        f"hits 只增不减、全程无前视。"
        f"🚨 **入场条件① 换信号（TRENDROLL-017，用户 2026-12-03：「用 near = 12% 且日线 M1叉M4 进行交易："
        f"金叉买入，死叉卖出，替换 ①距支撑 0~near% + 金叉M12」）**：条件① 的触发由「MA5 金叉 MA12」换成 "
        f"<b>「MA1 金叉 MA4」</b>（M1 = 当日收盘价，等价「价格上穿 4 日均线」），②③ 与离场规则<b>完全不变</b>。"
        f"结果 <b>{main['n']} 笔 / 胜率 {main['win']}% / 收益 {main['ret']:.2f}% / 回撤 {main['mdd']:.2f}% / 在场 {main['expo']}%</b>，"
        f"对比 013 原口径（①=金叉M12）{main_013['n']} 笔 / {main_013['win']}% / {main_013['ret']:.2f}% / "
        f"回撤 {main_013['mdd']:.2f}% / 在场 {main_013['expo']}% —— "
        f"<b>收益 {main['ret']-main_013['ret']:+.2f}pp、回撤 {main['mdd']-main_013['mdd']:+.2f}pp、"
        f"在场 {main['expo']-main_013['expo']:+.2f}pp，三项全面变差</b>；"
        f"笔数只多 {main['n']-main_013['n']} 笔，但多出来的是低质量信号（M1×M4 金叉比 M5×M12 密约 3 倍，"
        f"其中命中「近支撑」的有 {sum(1 for t in main['trades'] if 'M1叉M4' in t['esrc'])} 笔）。"
        f"⚠️ 更要注意：<b>只做①（近支撑+M1叉M4）反而 {near_only['n']} 笔 / {near_only['win']}% / "
        f"{near_only['ret']:.2f}% / 回撤 {near_only['mdd']:.2f}%</b>，比三条 OR 的 {main['ret']:.2f}% 更好——"
        f"换用更灵敏的①之后，②③ 两条放量分支的边际进一步转负。<br>"
        f"🚨 **只做① 下的均线对扫描（TRENDROLL-018，用户 2026-12-03：「M1、M2、M3、M4、M5 两两组合，哪种胜率更高」）**："
        f"C(5,2)=10 组全跑，②③ 关闭、离场规则不变。"
        f"<b>胜率冠军 = {pair_rank_win[0][0]} {pair_rank_win[0][1]['win']}%（{pair_rank_win[0][1]['n']} 笔 / "
        f"{pair_rank_win[0][1]['ret']:.2f}% / 回撤 {pair_rank_win[0][1]['mdd']:.2f}%）</b>，"
        f"且 near=8/10/12/15/20 "
        f"{sum(1 for nv in PAIR_NEARS if pair_win_champ_by_near[str(nv)] == pair_rank_win[0][0])}/5 档都是第一，不是单点巧合；"
        f"<b>收益冠军 = {pair_rank_ret[0][0]} {pair_rank_ret[0][1]['ret']:.2f}%（{pair_rank_ret[0][1]['n']} 笔，"
        f"胜率 {pair_rank_ret[0][1]['win']}%）</b>。"
        f"⚠️ 但 10 组胜率极差仅 "
        f"{max(v['win'] for v in near_pair_sens.values()) - min(v['win'] for v in near_pair_sens.values()):.1f}pp，"
        f"n≈38 时胜率 95% 置信区间宽达 ±15pp、<b>全部重叠</b> → 组间差异<b>统计上不显著</b>，「M2×M4 胜率更高」只能是方向性证据。"
        f"另：<b>{pair_beats['ret']}/10 组收益高于</b>三条 OR 的 {main['ret']:.2f}%、"
        f"<b>{pair_beats['mdd']}/10 组回撤低于</b> {main['mdd']:.2f}% —— "
        f"说明 017 的退步主要来自 ②③ 而非 ① 的均线周期。<br>"
        + (f"离场 = <b>{EXIT_MODE}</b>（不看线距）：死叉M12 且（放量 或 M12 向下）才走，"
           f"<b>不含</b>死叉M72。<br>" if not MAIN_EXIT_KW["exit_dead72"] else
           f"离场 = <b>{EXIT_MODE}</b>（不看线距）：死叉M12 过滤 + 死叉M72 无条件。<br>")
        + f"🚨 **near 定档 {NEAR_MAIN}%**（用户 2026-12-03：「near = 12%」）：回踩容差从 10% 放宽到 12%，多放进来 "
        f"{main['n'] - near_sens['10']['n']} 笔"
        f"（{near_sens['10']['n']} → {main['n']} 笔），收益 {near_sens['10']['ret']:.2f}% → {main['ret']:.2f}%、"
        f"回撤 {near_sens['10']['mdd']:.2f}% → {main['mdd']:.2f}%、在场 {near_sens['10']['expo']}% → {main['expo']}%。"
        f"⚠️ 12% <b>不是收益最优档</b>（near 全档 5/8/10/12/15/20/30 → 收益 {near_ret}%，笔数 {near_n}；{max(near_sens, key=lambda k: near_sens[k]['ret'])}% 才是峰值）——"
        f"12% 的意义是<b>放宽回踩容差、少漏机会</b>，代价是多吃的这笔是亏的、回撤和在场同步上升，"
        f"<b>不要把它当成参数优选结果</b>。"
        f"主档：{main['n']} 笔、胜率 {main['win']}%、收益 {main['ret']:.2f}%（hfq 买入持有 {main['bench']:.2f}%，超额 {main['excess']:.2f}pp）、"
        f"回撤 {main['mdd']:.2f}%、在场 {main['expo']}%、平均持仓 {main['avg_hold']} 日；"
        f"压制线换段 {pstat['switch_res']} 次 / 支撑线换段 {pstat['switch_sup']} 次，收盘越出两线 {dg['outside']} bar（{dg['outside_pct']}%）。"
        f"对照：①011 只连相邻端点 {adj011['n']} 笔 / {adj011['win']}% / {adj011['ret']:.2f}% / 回撤 {adj011['mdd']:.2f}%；"
        f"②同 95 条候选但改「最贴近」选线 {tight_pick['n']} 笔 / {tight_pick['win']}% / {tight_pick['ret']:.2f}% / 回撤 {tight_pick['mdd']:.2f}%。"
        + (f"最大单笔 {best['e']}→{best['x']} {best['r']:.2f}%({best['d']}日)，最差 {worst['e']}→{worst['x']} {worst['r']:.2f}%({worst['d']}日)。" if best else "无交易。")
        + f"🚨 **取舍必说**：相比「最贴近」选线（{tight_pick['n']} 笔 / {tight_pick['ret']:.2f}% / 回撤 {tight_pick['mdd']:.2f}%），"
        f"「过端点优先」把换段次数从 {pool_stats(lines_tight, raw)['switch']} 压到 {pstat['switch']} 次、"
        f"收益 {tight_pick['ret']:.2f}%→{main['ret']:.2f}%、回撤 {tight_pick['mdd']:.2f}%→{main['mdd']:.2f}%，是全面改善；"
        f"但相比 011 相邻线（{adj011['n']} 笔 / {adj011['ret']:.2f}% / 回撤 {adj011['mdd']:.2f}%），回撤仍然更大、收益更低——"
        f"跳连池给的入场机会更多，代价是下跌段也更容易被触发。"
        f"⚠️ 另注意：<b>跳连压制线在当前 009 离场规则下不影响交易</b>（离场只看死叉，不看线距），只有支撑线跳连会改变入场条件①。"
        f"⚠️ 共线容差敏感：{int(LINE_HIT_TOL*100)}% 是主档；1%/3%/5% → "
        f"{tol_sens['1%']['ret']:.2f}%/{tol_sens['3%']['ret']:.2f}%/{tol_sens['5%']['ret']:.2f}%（笔数 "
        f"{tol_sens['1%']['n']}/{tol_sens['3%']['n']}/{tol_sens['5%']['n']}）——容差一改结论就变，不可当成稳定模型。"
        f"skip 范围 0/1/2/4/6/不限 → {skip_n} 笔、收益 {skip_ret}%。样本 {main['n']} 笔，不构成稳定模型或投资建议。"
    )

    data = {
        "meta": {
            "id": "TRENDROLL-018", "generated": "2026-12-03", "symbol": "600309",
            "raw": {"source": "新浪 getKLineData scale=240", "n": len(raw), "first": dates[0], "last": dates[-1]},
            "hfq": {"source": "腾讯 fqkline hfq（含分红，主收益口径）", "n": len(hfq)},
            "qfq": {"source": "腾讯 fqkline qfq（2010~2013负价，仅对照）", "n": len(qfq),
                    "negative_close": sum(1 for b in qfq if b["close"] < 0)},
            "params": {"start": TRADE_START, "field": "close", "min_gap": 4, "syn_gap": SYN_GAP,
                       "confirm_d": CONFIRM_D, "line_mode": "pool_adjacent_plus_jump", "near": NEAR_MAIN,
                       "pool_max_skip": POOL_MAX_SKIP,
                       "ma": "5/12/72", "cost": COST, "exit_mode": EXIT_MODE,
                       "exit_mode_label": ("009a（死叉M12 过滤）" if not MAIN_EXIT_KW["exit_dead72"]
                                           else EXIT_MODE + "（死叉M12 过滤 + 死叉M72）"),
                       "exit_extra": "" if not MAIN_EXIT_KW["exit_dead72"]
                                     else "；另叠加 <b>MA5 死叉 MA72 无条件离场</b>",
                       "exit_dead72": MAIN_EXIT_KW["exit_dead72"],
                       "exit_break_sup": MAIN_EXIT_KW["exit_break_sup"],
                       "exit_vol_th": EXIT_VOL_TH, "exit_m12_window": EXIT_M12_W,
                       "entry": f"OR(近支撑0~{NEAR_MAIN}%+MA1叉MA4 / 金叉M12放量 / 金叉M72放量)",
                       "entry_near_signal": "MA1×MA4（M1=收盘价，即价格上穿4日均线）",
                       "near_pair_scan": [f"M{a}×M{b}" for a, b in NEAR_PAIRS],
                       "entry_vol_th": ENTRY_VOL_TH},
            "rule": "A/C 端点取自 M5×M72 交叉前后高低点的合成K线（94根不做包含处理）→ 25 端点（12顶+13底）；"
                    "🚨顶顶相连、底底相连，但允许跳连（skip≤4：T1-T4/T1-T6/T8-T10/B5-B8 等），候选线 95 条；逐日取「线价≥收盘的最低一条顶-顶线」为压制线、「线价≤收盘的最高一条底-底线」为支撑线，"
                    "沿真实交易日延长、不因新端点被顶掉；只保留 res≥sup 顺序约束，不做线价/收盘比例过滤；"
                    "入场（三条 OR，near=12%）=①距支撑0~12%且MA1金叉MA4（M1=收盘价，即价格上穿4日均线；017 替换 013 的「MA5金叉MA12」）；②MA5金叉MA12放量（量/前5日均量≥1.5）；③MA5金叉MA72放量；离场=" + ("①MA5死叉MA12 且（放量≥1.5 或 MA12向下W=10）→离场，缩量且M12向上则持有（009a 口径，用户 2026-12-04）" if not MAIN_EXIT_KW["exit_dead72"] else "①MA5死叉MA12 且（放量≥1.5 或 MA12向下W=10）→离场，缩量且M12向上则持有（009 用户规则）；②MA5死叉MA72 无条件离场（008 用户规则）") + "；不看线距；无前视，成本每回合一次。",
        },
        "synthetic": {"n_crosses": len(crosses), "n_candles": len(candles), "candles": candles,
                      "n_abc": len(syn["abcs"]), "n_syn_endpoints": len(syn["endpoints"]),
                      "funnel": funnel,
                      "abcs": syn["abcs"], "segments": segments, "syn_endpoints": [
                          {"kind": e["kind"], "date": e["date"], "price": e["price"], "syn_idx": e["idx"] + 1}
                          for e in syn["endpoints"]]},
        "endpoints": {"n": len(syn["endpoints"]),
                      "init_window": [e for e in syn["endpoints"] if e["date"] <= INIT_END],
                      "last": syn["endpoints"][-6:]},
        "initial": init_out, "main": main, "yearly": main_years,
        "main_013": {"summary": {k: v for k, v in main_013.items() if k not in ("trades", "daily")},
                     "trades": main_013["trades"]},
        "near_only": {"summary": {k: v for k, v in near_only.items() if k not in ("trades", "daily")},
                      "trades": near_only["trades"]},
        "near_pair_sens": near_pair_sens,
        "near_pair_x_near": near_pair_x_near,
        "near_pair_meta": {"nears": list(PAIR_NEARS),
                           "rank_win": [k for k, _ in pair_rank_win],
                           "rank_ret": [k for k, _ in pair_rank_ret],
                           "win_champ_by_near": pair_win_champ_by_near,
                           "pairs": [f"M{a}×M{b}" for a, b in NEAR_PAIRS]},
        "diag": dg, "gap_diag": gap_diag,
        "clean_005": {"summary": {k: v for k, v in clean.items() if k not in ("trades", "daily")},
                      "valid_bars": len(clean_valid), "outside_bars": clean_outside,
                      "outside_pct": round(100 * clean_outside / len(clean_valid), 1) if clean_valid else 0,
                      "n_channels": len(clean_channels), "trades": clean["trades"]},
        "legacy": {"summary": {k: v for k, v in legacy.items() if k not in ("trades", "daily")},
                   "valid_bars": len(legacy_valid), "outside_bars": legacy_outside,
                   "outside_pct": round(100 * legacy_outside / len(legacy_valid), 1) if legacy_valid else 0,
                   "switches": legacy_switches, "trades": legacy["trades"]},
        "current": current, "conclusion": conclusion,
        "brk_007": {"summary": {k: v for k, v in brk.items() if k not in ("trades", "daily")}, "trades": brk["trades"]},
        "d72_008": {"summary": {k: v for k, v in d72.items() if k not in ("trades", "daily")}, "trades": d72["trades"]},
        "only12": {"summary": {k: v for k, v in only12.items() if k not in ("trades", "daily")}, "trades": only12["trades"]},
        "no_break": {"summary": {k: v for k, v in no_break.items() if k not in ("trades", "daily")},
                     "trades_2022": no_break_2022,
                     "res_close_ratio_median": round(no_break_ratio, 2),
                     "res_close_ratio_max": round(no_break_max, 2)},
        "main_2022": main_2022,
        "adj_011": {"summary": {k: v for k, v in adj011.items() if k not in ("trades", "daily")},
                    "trades": adj011["trades"]},
        "pool_diag": {"max_skip": POOL_MAX_SKIP, "n_top": len(pool["top"]), "n_bottom": len(pool["bottom"]),
                      "n_cand": n_cand, "n_adjacent": n_cand - n_jump, "n_jump": n_jump,
                      "adj": pstat_adj, "pool": pstat,
                      "jump_lines": [dict({"kind": l["kind"], "tag": l["tag"], "skip": l["skip"],
                                           "dyA": l["ady"], "dyC": l["cdy"],
                                           "epA": l["A"]["date"], "epC": l["C"]["date"],
                                           "slope": round(l["slope"], 5)}, **cw)
                                     for k in ("top", "bottom") for l in pool[k] if l["skip"] >= 1
                                     for cw in clip_line_window(l, raw)]},
        "skip_sens": skip_sens,
        "tol_sens": tol_sens,
        "hit_tol": LINE_HIT_TOL,
        "top_lines": top_lines[:12],
        "hits_dist": {str(h): sum(1 for x in top_lines if x["hits"] == h) for h in range(2, 8)},
        "tight_pick": {"summary": {k: v for k, v in tight_pick.items() if k not in ("trades", "daily")},
                       "trades": tight_pick["trades"]},
        "near_sens": near_sens, "line_sens": line_sens,
        "param_sens": param_sens, "basis_sens": basis_sens, "recent_2024": recent,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    html = HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    EXIT_NOTE, EXIT_P0_ROW, EXIT_LIST_NOTE = exit_texts(EXIT_MODE)
    html = html.replace("__EXIT_CARD__", exit_card("600309", EXIT_MODE))
    html = html.replace("__EXIT_NOTE__", EXIT_NOTE).replace("__EXIT_P0_ROW__", EXIT_P0_ROW) \
               .replace("__EXIT_LIST_NOTE__", EXIT_LIST_NOTE)
    assert "__EXIT" not in html, "离场占位符未全部替换"
    OUT_HTML.write_text(html, encoding="utf-8")
    print("written", OUT_DATA, OUT_HTML)
    print("main", {k: v for k, v in main.items() if k not in ("trades", "daily")})
    print("diag", dg["inversion"], "spikes", len(dg["res_high"]), len(dg["sup_low"]))
    for t in main["trades"]:
        print(" ", t["e"], "→", t["x"], t["r"], t["reason"])


def exit_texts(mode: str):
    """按离场口径返回 (主图 note, 规则表 P0 行, 只做① 口径注记)。"""
    no72 = not EXIT_PRESETS[mode]["exit_dead72"]
    note = ("；<b>不设 MA5 死叉 MA72 出口</b>（009a 口径）——只有在死叉 M12 且（放量 或 M12 向下）时才离场。"
            if no72 else "，另叠加 <b>MA5 死叉 MA72 无条件离场</b>。")
    lst = ("死叉M12 当日放量或 M12 向下才走，<b>不含</b>死叉M72（009a）"
           if no72 else "死叉M12 放量/M12向下 <b>+</b> 死叉M72 无条件")
    p0 = (
        '<tr><td>已停用</td><td><b>MA5 死叉 MA72</b></td><td class="l"><code>死叉M72</code></td>'
        '<td>—</td><td>—</td><td class="l">🚨 <b>009a 口径下不作为离场条件</b>（<code>exit_dead72=False</code>）。'
        '实测 M72 会提前赶人、几天后又按 ①② 重入：复利 +503.99% → +160.80%，回撤反而 40.14% → 44.15%'
        '（TRENDROLL-021）。规则仍在代码里，<code>--exit 009</code> 可一键切回</td></tr>'
    ) if no72 else (
        '<tr><td>P0（硬性）</td><td><b>MA5 死叉 MA72</b></td><td class="l"><code>死叉M72</code></td>'
        '<td>否</td><td>否</td><td class="l"><b>无条件离场</b>：不看量比、不看 M12 方向、不看线距；'
        '中期趋势破坏即走（008 规则）</td></tr>'
    )
    return note, p0, lst


def exit_card(sym: str, mode: str) -> str:
    """离场口径对照卡（读 {sym}-exit-modes.json，主档行跟随当前 --exit）。"""
    f = META / f"{sym}-exit-modes.json"
    if not f.exists():
        return "<!-- 无 exit-modes.json，跳过离场对照卡 -->"
    ex = json.loads(f.read_text())
    for r in ex["rows"]:
        r["is_main"] = (r["key"] == mode)
    main_row = next((r for r in ex["rows"] if r["is_main"]), None)
    if main_row is None:
        return "<!-- exit-modes.json 不含该口径，跳过离场对照卡 -->"

    payload = {
        "meta": ex["meta"], "rows": ex["rows"], "sens": ex["sens"],
        "m72": ex["m72_diag"], "dsup": ex["dsup"],
    }
    data_js = "const EX=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";"

    card = """
<div class="card" id="excard"><h2 style="font-size:16px;margin:0 0 12px">🔁 离场口径对照：固定入场，只换出口（TRENDROLL-021）</h2>
<div class="note" style="margin:0 0 12px">固定项：<b>画法</b>（skip≤4 跳连池 95 条 + hits 选线）、<b>入场</b>（三条 OR，near=12%，①=M1×M4）、<b>收益口径</b>（hfq 后复权，成本单边 0.1%）。<b>唯一变量是离场</b>。高亮行 = <b>本页当前主档</b>（<code>__EXKEY__</code>），下方所有 KPI / 逐笔 / 净值 / 分年 / near 表都按它计算。</div>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th>#</th><th>离场口径</th><th>笔数</th><th>胜率</th><th>收益</th><th>回撤</th><th>收益÷回撤</th><th>超额</th><th>均持仓</th><th>最长</th><th>2022+ 笔</th><th>2022+ 胜率</th></tr></thead><tbody id="exrows"></tbody></table></div>
<div class="note" id="exnote"></div>
<div class="boundary" style="margin:10px 0" id="expick"></div>
<h3 style="font-size:14px;margin:18px 0 8px">① 主档 <span id="exn">__EXN__</span> 笔按离场原因拆解</h3>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">离场原因</th><th>笔数</th><th>胜率</th><th>平均单笔</th><th>合计贡献</th><th>均持仓</th><th class="l">说明</th></tr></thead><tbody id="exreason"></tbody></table></div>
<div class="note" id="exrnote">「合计贡献」是单笔收益直接相加（<b>非复利</b>），只用来比各出口的相对贡献，不等于期末收益。</div>
<h3 style="font-size:14px;margin:18px 0 8px">② 阈值敏感性：离场参数是被拟合出来的吗</h3>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">放量阈值 <code>exit_vol_th</code></th><th class="l">M12 方向窗口 <code>exit_m12_window</code></th></tr></thead><tbody>
<tr><td class="l" id="exvol"></td><td class="l" id="exwin"></td></tr>
</tbody></table></div>
<div class="note" id="exsensnote"></div>
<div class="diagbox" style="margin-top:14px" id="exbox"></div>
</div>
"""

    js = r"""
(function(){
  const R=EX.rows, M=EX.m72, D=EX.dsup, S=EX.sens;
  const f=x=>(x>0?'+':'')+x.toFixed(2)+'%';
  const eq=k=>({ '007':'≡ 006', '009a+s':'≡ 009a', '全开':'≡ 009' })[k]||'';
  document.getElementById('exrows').innerHTML=R.map(r=>{
    const dim=eq(r.key)?' style="opacity:.55"':'';
    const cls=r.is_main?' class="hl"':'';
    return '<tr'+cls+dim+'><td>'+r.key+'</td><td class="l"><b>'+(r.is_main?'★ ':'')+r.name+'</b>'+
      (eq(r.key)?' <span style="color:#d64545;font-weight:600">'+eq(r.key)+'</span>':'')+'</td>'+
      '<td>'+r.n+'</td><td class="'+(r.win>=50?'up':'')+'">'+r.win.toFixed(1)+'%</td>'+
      '<td class="'+(r.ret>0?'up':'dn')+'">'+f(r.ret)+'</td>'+
      '<td>'+r.mdd.toFixed(2)+'%</td><td>'+r.calmar.toFixed(2)+'</td>'+
      '<td class="'+(r.excess>0?'up':'dn')+'">'+f(r.excess)+'</td>'+
      '<td>'+r.avg_hold.toFixed(1)+' 日</td><td>'+r.hold_max+' 日</td>'+
      '<td>'+r.n_post+'</td><td>'+(r.n_post?r.win_post.toFixed(1)+'%':'-')+'</td></tr>';
  }).join('');

  const main=R.find(r=>r.is_main), nMax=Math.max(...R.filter(r=>!eq(r.key)).map(r=>r.n));
  document.getElementById('exnote').innerHTML=
    '<b>读法</b>：只有 4 个<b>互不相同</b>的口径（006 / 008 / 009a / 009），另 3 行是重复值——标 <span style="color:#d64545">≡</span> 的三档与上一档<b>逐笔完全相同</b>，原因见下方红框。'+
    '本页主档 <b>'+main.key+'</b>：'+main.n+' 笔（'+(main.n===nMax?'全表最多':'4 个口径里最少')+'）、胜率 '+main.win.toFixed(1)+'%、收益 '+f(main.ret)+'、回撤 '+main.mdd.toFixed(2)+'%、均持仓 '+main.avg_hold.toFixed(1)+' 日、最长 '+main.hold_max+' 日。'+
    (main.key==='009'?'M72 死叉会提前结束持仓、几天后重新入场，把一笔长持仓切成多笔。':'');

  const LBL={'MA5死叉MA72':'MA5 死叉 MA72（无条件）'};
  const KEYS=Object.keys(main.per_reason).sort((a,b)=>main.per_reason[b].n-main.per_reason[a].n);
  document.getElementById('exreason').innerHTML=KEYS.map(k=>{
    const v=main.per_reason[k];
    const cls=k.indexOf('放量')>=0?'（放量破位）':(k.indexOf('M12向下')>=0?'（均线下行）':(k==='期末强平'?'（结算，非信号）':''));
    return '<tr><td class="l"><b>'+(LBL[k]||k)+'</b>'+(cls?' <span style="font-size:11.5px;color:#9aa3b2">'+cls+'</span>':'')+'</td>'+
      '<td>'+v.n+'</td><td class="'+(v.win>=50?'up':'')+'">'+v.win.toFixed(1)+'%</td>'+
      '<td class="'+(v.avg_r>0?'up':'dn')+'">'+f(v.avg_r)+'</td>'+
      '<td class="'+(v.sum_r>0?'up':'dn')+'">'+f(v.sum_r)+'</td>'+
      '<td>'+v.avg_hold.toFixed(1)+' 日</td><td class="l">'+
      (k==='期末强平'?'回测最后一日仍持仓，只用于结算净值':(k==='MA5死叉MA72'?'中期趋势破坏即走，不看量比/M12方向/线距':'死叉 MA12 当日触发，量能或方向任一成立'))+
      '</td></tr>';
  }).join('');

  // 拆解结论：放量 vs 均线下行
  (function(){
    const v=main.per_reason['死叉M12+放量'], w=main.per_reason['死叉M12+M12向下'];
    if(!v||!w) return;
    document.getElementById('exrnote').innerHTML+=
      ' <b>🚨 放量破位才是真正的卖点</b>：「死叉M12+放量」'+v.n+' 笔贡献 <b>'+f(v.sum_r)+'</b>（平均单笔 '+f(v.avg_r)+'）；'+
      '而「死叉M12+M12向下」'+w.n+' 笔（占全部 '+Math.round(100*w.n/main.n)+'%）合计只有 <b>'+f(w.sum_r)+'</b>（平均单笔 '+f(w.avg_r)+'）——'+
      '<b>均线下行只是次要确认，利润靠放量离场带走</b>；也正因这 '+w.n+' 笔"几乎没赚"，009a 才把持仓拉长到 '+main.avg_hold.toFixed(1)+' 日、靠复利放大。';
  })();

  const rk=R.filter(r=>!eq(r.key)).slice().sort((a,b)=>b.ret-a.ret);
  const bestR=rk[0], bestC=rk.slice().sort((a,b)=>b.calmar-a.calmar)[0];
  const isBest=(main.key===bestR.key && main.key===bestC.key);
  document.getElementById('expick').innerHTML = isBest
    ? ('<b>❓ 当前主档为什么是它</b><br>'+
       '样本内<b>收益第一与收益÷回撤第一都是 '+main.key+'</b>（'+f(main.ret)+' / '+main.calmar.toFixed(2)+'），因此本页直接采用它，不是"排最后还硬用"。<br>'+
       '代价在<b>持仓周期</b>：均持仓 '+main.avg_hold.toFixed(1)+' 日、最长 '+main.hold_max+' 日，比叠加 M72 的 009（43.2 / 136 日）长近一倍；回撤 '+main.mdd.toFixed(2)+'% 与 009 的 44.15% 基本持平（略低）。'+
       '换成"少交易、拿得久"，换来接近 3 倍的复利。<br>'+
       '⚠️ 它是 15 年样本内的第一名，本身就是"选出来的"——样本外不保证复制同样的优势；本表是对照，不是未来收益承诺。')
    : ('<b>❓ 既然主档排最后，为什么本页还用主档</b><br>'+
       (bestR.key===bestC.key
         ? '样本内双料第一（收益 '+f(bestR.ret)+'、收益÷回撤 '+bestR.calmar.toFixed(2)+'）是 <b>'+bestR.key+'</b>（均持仓 '+bestR.avg_hold.toFixed(1)+' 日、最长 '+bestR.hold_max+' 日）；主档（'+f(main.ret)+' / '+main.calmar.toFixed(2)+'）两项都排最后。<br>'
         : '样本内收益第一是 <b>'+bestR.key+'</b>（'+f(bestR.ret)+'），收益÷回撤第一是 <b>'+bestC.key+'</b>（'+bestC.calmar.toFixed(2)+'）；主档（'+f(main.ret)+' / '+main.calmar.toFixed(2)+'）两项都不是第一。<br>')+
       '<b>保留主档的理由不是收益，是可执行性</b>：① 「死叉M12 过滤」与「死叉M72 无条件」都是 008/009 明确写死的规则，<b>不依赖「未来能不能摸到压制线」</b>这种事后条件（006 的出口要等价格反向摸到压制，最长持仓 462 日、接近 2 年）；'+
       '② 均持仓 43.2 日、最长 136 日，持仓周期可控；③ 出口完全不看线距，换标的时不必重新标定线的行为。<br>'+
       '⚠️ 在 4 个口径里挑样本内收益最高的那个（'+bestR.key+'），本质就是拿 15 年数据调参——样本外没有保证；本表是对照，不是选优。');

  const cellv=(x,lbl,hi)=>'<b'+(hi?' style="color:#7a5a20"':'')+'>'+lbl+(hi?'（先验定值，非最优）':'')+'</b> → '+x.n+' 笔 / '+x.win.toFixed(1)+'% / '+f(x.ret)+' / 回撤 '+x.mdd.toFixed(2)+'%';
  document.getElementById('exvol').innerHTML=S.vol.map(x=>cellv(x,x.th,x.th===1.5)).join('<br>');
  document.getElementById('exwin').innerHTML=S.win.map(x=>cellv(x,x.w+' 日',x.w===10)).join('<br>');
  const thBest=S.vol.reduce((a,b)=>b.ret>a.ret?b:a), wBest=S.win.reduce((a,b)=>b.ret>a.ret?b:a);
  const v15=S.vol.find(x=>x.th===1.5), w10=S.win.find(x=>x.w===10);
  const thMin=S.vol.reduce((a,b)=>b.ret<a.ret?b:a);
  const wBestIs10=(wBest.w===10), thBestIs15=(thBest.th===1.5);
  const wOthers=S.win.filter(x=>x.w>0);           // w=0 等于关掉方向条件，单独看
  const wLo=Math.min(...wOthers.map(x=>x.ret)), wHi=Math.max(...wOthers.map(x=>x.ret));
  document.getElementById('exsensnote').innerHTML=
    '🚨 <b>这两个参数不是按收益搜出来的</b>：放量阈值 1.5 的收益 '+f(v15.ret)+'（'+v15.n+' 笔），全表最高是 <b>'+thBest.th+' 档 '+f(thBest.ret)+'</b>（'+thBest.n+' 笔），最低 '+thMin.th+' 档 '+f(thMin.ret)+'；'+
    'M12 窗口 10 日 '+f(w10.ret)+'（'+w10.n+' 笔），'+
    (wBestIs10
      ? '<b>恰好也是全表最高</b>，但 3/5/20/40 日分别为 '+wOthers.filter(x=>x.w!==10).map(x=>x.w+'日 '+f(x.ret)).join(' / ')+'，与 10 日同量级且<b>无单调规律</b> → 参数不敏感，不能据此认定「10 日最优」；'
      : '全表最高是 <b>'+wBest.w+' 日 '+f(wBest.ret)+'</b>（'+wBest.n+' 笔）；')+
    '<b>两个值都是从 RF-001 先验移植的定值，不是按收益调出来的</b>——若真按样本内收益搜参，会选 '+thBest.th+' + '+wBest.w+' 日，那才是过拟合。'+
    '收益随阈值<b>非单调</b>也说明「离场越松→收益越高」不成立：最松的 0.5 档笔数跳到 '+S.vol[0].n+' 笔，摩擦成本吃掉涨幅。';

  document.getElementById('exbox').innerHTML=
    '<b>🚨 「跌破支撑」离场是死代码，不是一档有效口径</b><br>'+
    '选线规则规定「支撑 = 所有底线中 <b>≤ 当日收盘的最高一条</b>」，因此支撑价恒不高于收盘 → <code>d_sup = (收盘 ÷ 支撑 − 1)×100 ≥ 0</code> 恒成立。'+
    '实测全样本 '+D.n+' 个交易日：<b>min '+D.min.toFixed(2)+'%、max '+D.max.toFixed(2)+'%、负值 '+D.n_neg+' 个</b>。'+
    '所以 <code>d_sup &lt; 0</code> 这个分支永远不会执行 —— 006 与 007 逐笔相同、009a 与其叠加档相同。<br>'+
    '<b>要点</b>：「收盘跌破支撑即离场」只有在支撑线<b>不随收盘滚动</b>（固定线、或允许收盘临时在线下）时才有意义；在这套选线下，跌破当日就会被换成更低的一条线，永远看不到负数。要启用它必须先改选线规则。<br>'+
    '<b>M72 的真实代价</b>：与 009a 配对 '+M.n_common+' 笔共同入场，M72 提前结束 '+M.n_shortened+' 笔（避损 '+M.n_saved+' 笔 / 少赚 '+M.n_lost+' 笔），合计 <b>'+f(M.sum_delta)+'</b>（单笔求和）；复利后 +503.99% → +160.80%。'+
    '换回来的是均持仓从 82.1 日压到 43.2 日、笔数从 34 升到 57（M72 走人后中位 <b>'+M.reentry.median_days+' 个交易日</b>就重新入场，≤5 日的有 '+M.reentry.le5+' 次），'+
    '而<b>回撤并未改善（44.15% vs 40.14%）</b>——跌势里被 M72 赶下车、几天后又按 ①② 接回来，反而在下跌途中反复挨刀。这与 008 当年「M72 把回撤从 10.16% 压到 4.28%」结论相反，因为口径不同：008 是 near=10 + 只做①，本表是三条 OR + M1×M4（金叉次数多约 3 倍，重入频率高得多）。';
})();
"""

    frag = card.replace("__EXKEY__", mode).replace("__EXN__", str(main_row["n"]))
    return frag + "\n<script>\n" + data_js + "\n" + js + "\n</script>\n"


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>600309 相邻+跳连趋势线（过端点越多越重要）· 死叉M12放量/M12向下离场（2010起）</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>
<style>
:root{--bg:#f7f9fc;--card:#fff;--ink:#1f2733;--muted:#6b7688;--line:#e5e9f0;--blue:#2b5cff;--red:#d64545;--green:#2fa96b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;font-size:14px;line-height:1.5}
.wrap{max-width:1500px;margin:0 auto;padding:24px 28px 60px}h1{font-size:24px;margin:0 0 6px}.sub{color:var(--muted);font-size:13px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px;margin-bottom:18px;box-shadow:0 2px 10px rgba(30,50,90,.04)}
.boundary{background:#fff8ec;border:1px solid #f3dfb8;border-radius:8px;padding:10px 14px;font-size:13px;color:#7a5a20}
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin:14px 0}
.kpi{background:#f9fbff;border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.kpi .v{font-size:21px;font-weight:700;color:var(--blue)}.kpi .l{font-size:12px;color:var(--muted);margin-top:3px}
.chart{height:480px;margin-top:8px}.tblwrap{overflow:auto;max-height:520px;border:1px solid var(--line);border-radius:8px}
.zoomhint{background:#eef3fb;border:1px solid #d5e0f2;border-radius:8px;padding:8px 12px;font-size:12px;color:#35507a;margin-bottom:10px}
.diagbox{background:#fff5f5;border:1px solid #f0c9c9;border-radius:8px;padding:10px 14px;font-size:13px;color:#7a2f2f}
table{border-collapse:collapse;width:100%;font-size:13px}th{position:sticky;top:0;background:#eef3fb;z-index:1;padding:8px 10px;text-align:left;white-space:nowrap;border-bottom:1px solid var(--line)}
td{padding:7px 10px;border-bottom:1px solid #eef1f6;white-space:nowrap}tbody tr:nth-child(even){background:#fafbfd}
.hl{background:#fff6e8 !important;font-weight:600}.badge{display:inline-block;padding:2px 7px;border-radius:5px;font-size:11px;font-weight:600}
.up{background:#fdecec;color:var(--red)}.dn{background:#e8f6ee;color:var(--green)}
.note{font-size:12px;color:var(--muted);margin-top:8px}.disc{font-size:12px;color:var(--muted);border-top:1px solid var(--line);padding-top:14px;margin-top:24px}
</style></head><body><div class="wrap">
<h1>600309 相邻+跳连趋势线（T1-T4 / T1-T6 / T8-T10 / B5-B8，过端点越多越重要）→ 长周期回测（2010~2026）</h1>
<div class="sub" id="sub"></div>
<div class="boundary" id="rule"></div>
<div class="kpis" id="kpis"></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">结论（推导至 2026-12-04，主档离场 009a）</h2><div class="boundary" id="conclusion"></div>
<div class="note" id="current"></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">合成K线 → ABC 漏斗（94 根不合并，直接画 ABC）</h2><div id="funnel"></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">94 根合成K线 + 25 个端点 + 顶顶相连 / 底底相连</h2>
<div class="note" id="synnote"></div>
<div class="chart" id="synchart" style="height:660px"></div>
<div class="note">横轴=合成K线序号（每根对应一次 M5×M72 交叉）；红=金叉（前低→后高，open=前低 close=后高）、绿=死叉（前高→后低）。<b>虚线折线=顶点链/底点链</b>：顶 T1→T12、底 B1→B13，端点之间逐段连线；实心点=25 个端点。图例可单独开关顶链/底链。</div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">线构建与可用性（合成K线 ABC 口径）</h2><div id="init"></div>
<div class="note">端点=合成K线 high(顶)/low(底)；压制线=A顶-C顶、支撑线=A底-C底；C 端点确认后才可用，无前视。</div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">🪜 跳连候选线池（相邻 + 跳过中间端点，skip ≤ <span id="mskip"></span>）</h2>
<div class="diagbox" id="poolbox"></div>
<div class="tblwrap" style="max-height:none;margin-top:12px"><table><thead><tr><th>skip 范围</th><th>候选线</th><th>压制换段</th><th>夹住率</th><th>回合</th><th>胜率</th><th>收益</th><th>超额</th><th>回撤</th><th>在场</th></tr></thead><tbody id="poolrows"></tbody></table></div>
<div class="note" id="poolfoot"></div>
<h3 style="font-size:14px;margin:20px 0 8px">「过端点」容差敏感性（hits 的判定阈值）</h3>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th>容差</th><th>换段</th><th>夹住率</th><th>回合</th><th>胜率</th><th>收益</th><th>超额</th><th>回撤</th></tr></thead><tbody id="tolrows"></tbody></table></div>
<h3 style="font-size:14px;margin:20px 0 8px">过端点最多的线（截至 2026-12-03，hits 越高越重要）</h3>
<div class="tblwrap" style="max-height:420px"><table><thead><tr><th>类型</th><th>端点</th><th>skip</th><th>过端点数</th><th>A</th><th>C</th><th>斜率(元/日)</th></tr></thead><tbody id="toplines"></tbody></table></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">价格 + 动态压制线/支撑线 + 买卖点（可缩放拖动）</h2>
<div class="zoomhint">🖱️ <b>滚轮缩放</b> / <b>底部滑块拖动</b>查看局部；下方 <span id="zoomrange"></span>。双击图表重置。</div>
<div class="chart" id="chart" style="height:760px"></div>
<div class="note"><b>淡紫虚线 = 顶链 T1→T12</b>、<b>淡青虚线 = 底链 B1→B13</b>（相邻端点折线，端点已还原到真实交易日）。<b>细虚线（半透明）= 跳连线全池</b>：T1-T4、T1-T6、T8-T10、B5-B8 等共 <span id="njump"></span> 条，<b>线在 C 端点确认后才进入候选池（回测无前视）</b>；图上为便于观察从 A 端点画起，并做<b>纯视觉裁剪</b>——只画线价落在当日收盘 0.35×~1.8× 之间的那一段，长年延长到 200~300 元的部分不画（计算仍按全长延长）。<b>粗实线</b>=当前生效的压制线/支撑线：在所有已入池的线里，<b>先比「过几个同类型端点」（hits，越多越重要），hits 相同再取最贴近价格的一条</b>；压制须在收盘上方、支撑须在下方（只保留 压制≥支撑 顺序约束，不做比例过滤）。<b>收盘价越出两线不算画错</b>——向上突破压制/向下跌破支撑本身就是信号。红三角=入场（①近支撑 0~near%+<b>金叉M1×M4</b> ②金叉M12放量 ③金叉M72放量，三条 OR）；绿三角=离场，<b>不看线距</b>：MA5 死叉 MA12 当日<b>放量（量/前5日均量≥1.5）或 M12 向下</b>即离场（缩量+M12向上视为洗盘持有）__EXIT_NOTE__</div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">📋 主档完整交易规则（near = <span id="r_near"></span>%，逐条全量）</h2>
<div style="font-size:13px;line-height:1.95">
<b>记号</b>：<code>M1 / M4 / M5 / M12 / M72</code> = 不复权收盘价的 1 / 4 / 5 / 12 / 72 日简单均线（<b>M1 就是当日收盘价本身</b>）；<code>量比</code> = 当日成交量 ÷ 前 5 个交易日均量；
<code>d_sup</code> = (收盘 ÷ 当前支撑线 − 1)×100；<code>d_res</code> = (收盘 ÷ 当前压制线 − 1)×100；
「金叉 M12」= 前一日 M5≤M12 且当日 M5&gt;M12；<b>「金叉 M1×M4」= 前一日收盘 ≤ 前一日 M4 且当日收盘 &gt; 当日 M4</b>（等价「收盘价上穿 4 日均线」）；「死叉」反之。<b>所有判定用当日收盘价、成交按当日收盘价，无前视。</b>
</div>
<h3 style="font-size:14px;margin:18px 0 8px">① 入场：空仓状态下三条 OR，任一成立即当日收盘买入</h3>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th>#</th><th>条件名</th><th class="l">触发公式</th><th>看线距</th><th>看量</th><th class="l">说明</th></tr></thead><tbody>
<tr><td>1</td><td><b>回踩支撑 + 金叉 M1×M4</b><br><span style="font-size:11.5px;color:#9aa3b2">（017 替换 013 的「金叉 M12」）</span></td><td class="l"><code>金叉M1×M4</code> <b>且</b> <code>0 ≤ d_sup ≤ <span class="r_near"></span>%</code></td><td><b class="up">是</b></td><td>否</td><td class="l">当日必须有已确认的支撑线（C 端点确认后次日生效）；<b>d_sup 必须 ≥ 0</b>，收盘已在支撑下方的金叉不算回踩。<b>M1 = 收盘价</b>，即「价格上穿 4 日均线」，比 M5×M12 灵敏得多（金叉次数约多 3 倍）</td></tr>
<tr><td>2</td><td><b>金叉 M12 放量</b></td><td class="l"><code>金叉M12</code> <b>且</b> <code>量比 ≥ <span class="r_evt"></span></code></td><td>否</td><td><b class="up">是</b></td><td class="l">不看线距，<b>双线未成形也可入场</b>；最强单条信号来源</td></tr>
<tr><td>3</td><td><b>金叉 M72 放量</b></td><td class="l"><code>金叉M72</code> <b>且</b> <code>量比 ≥ <span class="r_evt"></span></code></td><td>否</td><td><b class="up">是</b></td><td class="l">中期趋势刚翻多的放量确认，比条件 2 更早/更慢视位置而定</td></tr>
</tbody></table></div>
<div class="note">三条<b>互不排斥</b>：同日多条成立只买一次；命中来源在逐笔表的「入场条件」列合并显示（如「近支撑+M1叉M4+金叉M12放量」）。空仓期间无<b>冷却期</b>，离场次日即可按同一套条件重新入场。买入价 = 当日<b>不复权收盘</b>，收益换算用同日 hfq 后复权价。</div>
<h3 style="font-size:14px;margin:18px 0 8px">② 离场：持仓状态下按优先级，任一成立即当日收盘卖出</h3>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th>优先级</th><th>条件名</th><th class="l">触发公式</th><th>看线距</th><th>看量</th><th class="l">说明</th></tr></thead><tbody>
__EXIT_P0_ROW__
<tr><td>P1</td><td><b>死叉 M12 + 放量</b></td><td class="l"><code>死叉M12</code> <b>且</b> <code>量比 ≥ <span class="r_xvt"></span></code></td><td>否</td><td>是</td><td class="l">放量破位，视为真跌（009 规则）</td></tr>
<tr><td>P1</td><td><b>死叉 M12 + M12 向下</b></td><td class="l"><code>死叉M12</code> <b>且</b> <code>M12[t] &lt; M12[t−<span class="r_w"></span>]</code></td><td>否</td><td>否</td><td class="l">均线本身在下行，死叉是趋势延续不是洗盘（009 规则）</td></tr>
<tr><td>—</td><td><b>洗盘持有（不构成离场）</b></td><td class="l"><code>死叉M12</code> 且 <code>缩量</code> 且 <code>M12 向上</code></td><td>—</td><td>—</td><td class="l">唯一被<b>主动过滤</b>的死叉：缩量 + 中期均线仍上行 → 视为洗盘，继续持有</td></tr>
<tr><td>兜底</td><td><b>期末强平</b></td><td class="l">回测最后一日（2026-12-03）仍持仓</td><td>—</td><td>—</td><td class="l">仅用于结算净值，不是交易信号</td></tr>
</tbody></table></div>
<div class="note"><b>已弃用、不再参与计算的分支</b>（列出以免混淆）：❌「近压制 d_res∈[−near,0] + 死叉 M12」离场（006 口径，需摸到压制才卖，导致 758 日死扛）；❌「收盘跌破支撑离场」（007 口径）—— 实测<b>从未触发过</b>：选线规则让支撑恒 ≤ 收盘 → <code>d_sup ≥ 0</code>（3136 个交易日负值 0 个），与 006 逐笔完全相同，详见下方「🔁 离场口径对照」卡。<b>当前离场完全不看压制线/支撑线距离。</b>成交价 = 当日不复权收盘；成本单边 0.1%，每回合结算扣一次。</div>
<h3 style="font-size:14px;margin:18px 0 8px">③ 当前运行参数（本页全部数字均按此口径）</h3>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th>参数</th><th>取值</th><th class="l">含义</th></tr></thead><tbody>
<tr><td>near</td><td><b><span class="r_near"></span>%</b></td><td class="l">「回踩支撑」的容差，仅作用于入场条件 1</td></tr>
<tr><td>入场放量阈值</td><td><b><span class="r_evt"></span></b></td><td class="l">入场条件 2 / 3 的 量比 门槛</td></tr>
<tr><td>离场放量阈值</td><td><b><span class="r_xvt"></span></b></td><td class="l">离场 P1「死叉 M12 + 放量」的门槛</td></tr>
<tr><td>M12 方向窗口</td><td><b><span class="r_w"></span> 日</b></td><td class="l">离场 P1「M12 向下」的比较跨度</td></tr>
<tr><td>候选线池</td><td><b>skip ≤ <span class="r_skip"></span></b></td><td class="l">相邻端点 + 跳连（T1-T4 / T1-T6 / T8-T10 / B5-B8 …），共 <b><span class="r_ncand"></span></b> 条</td></tr>
<tr><td>选线</td><td><b>过端点最多优先</b></td><td class="l">hits 降序、平手取最贴近价；压制须 ≥ 收盘、支撑须 ≤ 收盘；保留 压制≥支撑 顺序约束</td></tr>
<tr><td>收益口径</td><td><b>hfq 后复权</b></td><td class="l">含分红；线/均线/交叉用不复权；成本单边 0.1%/回合</td></tr>
<tr><td>回测区间</td><td><b>2012-01-01 ~ 2026-12-03</b></td><td class="l">基准 = 同期 hfq 买入持有 <b><span class="r_bench"></span>%</b></td></tr>
</tbody></table></div></div>
__EXIT_CARD__
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">🔍 双线异常诊断（尖峰/跳变/倒挂从哪来）</h2><div class="diagbox" id="diag"></div>
<div class="tblwrap" style="max-height:360px;margin-top:12px"><table><thead><tr><th>类型</th><th>日期</th><th>收盘</th><th>线价</th><th>倍数/跳变</th><th>A→C 端点</th></tr></thead><tbody id="diagrows"></tbody></table></div>
<div class="note" id="diagfoot"></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">🕳️ 空窗诊断：2023 年后为什么长时间没有交易（012 跳连池口径）</h2><div class="diagbox" id="gapbox"></div>
<div class="tblwrap" style="max-height:360px;margin-top:12px"><table><thead><tr><th>金叉日</th><th>类型</th><th>收盘</th><th>距支撑</th><th>量比</th><th>入场判定</th></tr></thead><tbody id="gaprows"></tbody></table></div>
<div class="note" id="gapfoot"></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">策略净值 vs 买入持有（hfq 后复权含分红）</h2><div class="chart" id="navchart" style="height:360px"></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">主档逐笔（near=12%，离场 <span id="exmode"></span>）</h2>
<div class="tblwrap"><table><thead><tr><th>#</th><th>入场</th><th>入价</th><th>入场条件</th><th>距支撑</th><th>离场</th><th>出价</th><th>距压制</th><th>持有(日)</th><th>收益</th><th>原因</th></tr></thead><tbody id="tb"></tbody></table></div>
<div class="note" id="tbnote"></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">分年统计</h2><div class="tblwrap" style="max-height:none"><table><thead><tr><th>年份</th><th>回合</th><th>胜率</th><th>收益合计</th></tr></thead><tbody id="year"></tbody></table></div><div class="note" id="yearnote"></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">near 敏感性（near 只影响入场条件①，②③ 放量金叉与 near 无关）</h2><div class="tblwrap" style="max-height:none"><table><thead><tr><th>near</th><th>回合</th><th>胜率</th><th>收益</th><th>基准</th><th>超额</th><th>回撤</th><th>在场</th><th>逐笔</th></tr></thead><tbody id="near"></tbody></table></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">🎯 「只做①」口径：M1~M5 两两组合，谁胜率更高（near = <span class="r_near"></span>%）</h2>
<div class="note">口径与 017「只做①」完全一致：<b>只在 <code>0 ≤ d_sup ≤ near%</code> 时按该均线对的金叉买入</b>，②③ 放量分支<b>全部关闭</b>，离场规则与主档一致：__EXIT_LIST_NOTE__。10 组 = C(5,2)。<b>M1 = 当日收盘价本身</b>。按胜率降序，🥇 为胜率冠军。</div>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">均线对</th><th>周期含义</th><th>笔数</th><th>胜率</th><th>胜率 95% 置信区间</th><th>收益</th><th>超额</th><th>回撤</th><th>在场</th><th>平均持仓(日)</th></tr></thead><tbody id="pairtab"></tbody></table></div>
<h3 style="font-size:14px;margin:22px 0 8px">稳健性：换 near 后胜率冠军是否还一样</h3>
<div class="note">每格 = <b>胜率 / 笔数</b>。若冠军只在 near=12% 一档成立，就是参数巧合；若 5 档都是同一组，才有说服力。</div>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">均线对</th><th>near=8%</th><th>near=10%</th><th>near=12%（主档）</th><th>near=15%</th><th>near=20%</th></tr></thead><tbody id="pairmat"></tbody></table></div>
<h3 style="font-size:14px;margin:22px 0 8px">同一矩阵看收益（%）</h3>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">均线对</th><th>near=8%</th><th>near=10%</th><th>near=12%（主档）</th><th>near=15%</th><th>near=20%</th></tr></thead><tbody id="pairmatr"></tbody></table></div>
<div class="note" id="pairnote"></div></div>
<div class="card"><h2 style="font-size:16px;margin:0 0 12px">画线口径 / 参数 / 收益口径敏感性</h2>
<div class="tblwrap"><table><thead><tr><th>口径</th><th>回合</th><th>胜率</th><th>收益</th><th>超额</th><th>回撤</th><th class="l">逐笔摘要</th></tr></thead><tbody id="sens"></tbody></table></div>
<div class="note" id="sensnote"></div></div>
<div class="disc">🚨 收益用腾讯 hfq 后复权（含分红，早期正价）；腾讯 qfq 在 2010~2013 为负价（<span id="neg"></span> 根）不能做收益率分母。距离/交叉/端点用新浪不复权，不混用。成本单边0.1%/回合。端点确认5根无前视。2018 年长期停牌。本页为结构化研究，不构成投资建议；市场有风险，投资需谨慎。</div>
</div><script>
const D=__DATA__, M=D.main, S=D.meta;
// 规则卡参数（near / 放量阈值 / M12 窗口 / 线池 / 基准）
[['r_near',S.params.near],['r_evt',S.params.entry_vol_th],['r_xvt',S.params.exit_vol_th],
 ['r_w',S.params.exit_m12_window],['r_skip',S.params.pool_max_skip],
 ['r_ncand',D.pool_diag.n_cand],['r_bench',M.bench.toFixed(2)]].forEach(([id,v])=>{
  document.querySelectorAll('.'+id).forEach(e=>{e.textContent=v;});
  const el=document.getElementById(id); if(el) el.textContent=v;
});
document.getElementById('sub').textContent=S.symbol+' · 交易区间 '+S.params.start+'~'+S.raw.last+' · '+S.raw.n+' 根日K · '+M.n+' 笔回合';
document.getElementById('exmode').textContent=S.params.exit_mode;
document.getElementById('rule').innerHTML='<b>规则</b>：'+S.rule+' <b>收益口径</b>：hfq 后复权（含分红）；qfq 早期负价禁用。';
document.getElementById('conclusion').innerHTML=D.conclusion.replace(/\*\*/g,'');
// 跳连候选线池
const PD=D.pool_diag, SS=D.skip_sens;
document.getElementById('mskip').textContent=PD.max_skip;
document.getElementById('njump').textContent=PD.n_jump;
document.getElementById('poolbox').innerHTML='<b>候选线怎么来</b>：25 个端点（12 顶 T1~T12 + 13 底 B1~B13）先按类型分组，同组内<b>任意两点相连</b>，允许跳过中间端点（skip = 中间端点个数），skip ≤ '+PD.max_skip+' 全部入池 → 顶-顶 <b>'+PD.n_top+'</b> 条 + 底-底 <b>'+PD.n_bottom+'</b> 条 = <b>'+PD.n_cand+'</b> 条（相邻 '+PD.n_adjacent+' + 跳连 '+PD.n_jump+'）。'
 +'<br><b>🚨 重要度（用户 2026-12-03：「端点的连线，过端点的数量越多，则越重要。端点一旦确定，就不会再变化」）</b>：每条线数自己<b>穿过几个同类型端点</b>（端点价与线价相差 ≤'+(D.hit_tol*100)+'% 记过，自身 A/C 也算），hits 越多越重要。'
 +'<br><b>端点为什么不会变</b>：端点来自合成K线分型的笔端点，C 端点确认后即写死（birth），后续结构怎么演变都不回改；所以一条线的 hits <b>只增不减</b>，可逐日回放、无前视。'
 +'<br><b>怎么选</b>：逐日在已入池的线里，压制候选＝线价 ≥ 收盘者、支撑候选＝线价 ≤ 收盘者；<b>先按 hits 降序</b>，hits 相同再取最贴近价格的一条。顺序硬约束 压制≥支撑 不满足时，优先把压制换到更高一条、其次把支撑换到更低一条。'
 +'<br><b>hits 分布</b>：95 条候选里 hits=2（只有自身 A/C）、3、4、5、6、≥7 各 '+[2,3,4,5,6,7].map(h=>(D.hits_dist[h]||0)).join(' / ')+' 条。'
 +'<br><b>作用范围</b>：<b>压制线在当前 009 离场规则下不影响交易</b>（离场只看死叉 M12/M72），只有<b>支撑线</b>会改变入场条件①（距支撑 0~near%）。';
function G0(){return D.diag;}
document.getElementById('poolrows').innerHTML=Object.keys(SS).map(k=>{const v=SS[k];
 return '<tr><td>skip ≤ '+(k==='ALL'?'不限':k)+'</td><td>'+v.n_cand+'</td><td>'+v.switch+'</td><td>'+v.inside_pct+'%</td><td>'+v.n+'</td><td>'+v.win+'%</td><td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td>'+v.excess.toFixed(2)+'pp</td><td>'+v.mdd.toFixed(2)+'%</td><td>'+v.expo+'%</td></tr>';}).join('');
document.getElementById('poolfoot').innerHTML='skip=0 是 011 的「只连相邻」口径（候选 23 条），skip=4 是本次主档（候选 95 条，覆盖 T1-T4/T1-T6/T8-T10/B5-B8），skip 不限 = 全部 144 条。'
 +'⚠️ 注意本表 skip=0 的 '+SS['0'].n+' 笔与页面上「011 相邻线」的 '+D.adj_011.summary.n+' 笔不同——011 用「取最近一组 ABC」选线，这里用「多线并存 + 过端点优先」，<b>选线规则不同，不可混引</b>。'
 +'⚠️「夹住率」由选线规则本身保证（压制必在收盘上方、支撑必在下方），<b>不是画线质量的证据</b>；真正有意义的是换段次数与越界 bar 数。';
// 共线容差 + 最重要线
const TS=D.tol_sens;
document.getElementById('tolrows').innerHTML=Object.keys(TS).map(k=>{const v=TS[k];
 return '<tr'+(k===(D.hit_tol*100)+'%'?' style="background:#fff8ec"':'')+'><td>'+k+(k===(D.hit_tol*100)+'%'?'（主档）':'')+'</td><td>'+v.switch+'</td><td>'+v.inside_pct+'%</td><td>'+v.n+'</td><td>'+v.win+'%</td><td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td>'+v.excess.toFixed(2)+'pp</td><td>'+v.mdd.toFixed(2)+'%</td></tr>';}).join('');
document.getElementById('toplines').innerHTML=D.top_lines.map(l=>'<tr><td class="l"><span class="badge '+(l.kind==='top'?'up':'dn')+'">'+(l.kind==='top'?'顶-顶 压制':'底-底 支撑')+'</span></td><td>'+l.tag+'</td><td>'+l.skip+'</td><td><b>'+l.hits+'</b></td><td>'+l.epA+' @'+l.pxA.toFixed(2)+'</td><td>'+l.epC+' @'+l.pxC.toFixed(2)+'</td><td>'+l.slope.toFixed(4)+'</td></tr>').join('');
const A=M.daily;
const ent=M.trades.map(t=>({name:'入场',value:[t.e,t.ep],itemStyle:{color:'#d64545'}}));
const ext=M.trades.map(t=>({name:'离场',value:[t.x,t.xp],itemStyle:{color:'#2fa96b'}}));
// ===== 94 根合成K线 + 25 端点 + 顶链/底链 =====
const CB=D.synthetic.candles, EP=D.synthetic.syn_endpoints, NB=CB.length;
const scats=CB.map(c=>'#'+c.idx+' '+c.cross_date);
const kdata=CB.map(c=>[c.open,c.close,c.low,c.high]);
const TK=EP.filter(e=>e.kind==='top'), BK=EP.filter(e=>e.kind==='bottom');
const tline=new Array(NB).fill(null), bline=new Array(NB).fill(null);
TK.forEach(e=>{tline[e.syn_idx-1]=e.price;});
BK.forEach(e=>{bline[e.syn_idx-1]=e.price;});
const tp=TK.map((e,i)=>({value:[e.syn_idx-1,e.price],label:{show:true,formatter:'T'+(i+1),position:'top',fontSize:9,color:'#b23a8e',fontWeight:'bold'}}));
const bp=BK.map((e,i)=>({value:[e.syn_idx-1,e.price],label:{show:true,formatter:'B'+(i+1),position:'bottom',fontSize:9,color:'#00838f',fontWeight:'bold'}}));
document.getElementById('synnote').innerHTML='94 根合成K线<b>不做包含处理</b> → 60 分型 → 24 笔 → <b>25 个端点</b>（12 顶 T1~T12 + 13 底 B1~B13）。<b>顶顶相连 = '+TK.length+' 个顶连成 '+ (TK.length-1) +' 段折线，底底相连 = '+BK.length+' 个底连成 '+(BK.length-1)+' 段折线，合计 '+(TK.length-1+BK.length-1)+' 段</b>。按端点计参与次数：中间 21 个端点各连前后 2 次 = 42，首尾 4 个端点各只有 1 个邻居 = 4，合计 <b>46 次</b>；25×2=50 是把这 4 个首尾端点也当成有两个邻居，多算 4 次。';
echarts.init(document.getElementById('synchart')).setOption({animation:false,
 tooltip:{trigger:'axis',axisPointer:{type:'cross'},formatter:ps=>{
   const i=ps[0].dataIndex,c=CB[i];if(!c)return '';
   const t=TK.find(e=>e.syn_idx-1===i),b=BK.find(e=>e.syn_idx-1===i);
   return '#'+c.idx+' '+c.cross_date+' '+c.cross_type+'<br>O '+c.open.toFixed(2)+' / C '+c.close.toFixed(2)+'<br>H '+c.high.toFixed(2)+' / L '+c.low.toFixed(2)
    +(t?'<br><b style="color:#b23a8e">顶端点 T'+(TK.indexOf(t)+1)+' @'+t.price.toFixed(2)+'</b>':'')
    +(b?'<br><b style="color:#00838f">底端点 B'+(BK.indexOf(b)+1)+' @'+b.price.toFixed(2)+'</b>':'');}},
 legend:{data:['合成K线','顶链 T1→T12','底链 B1→B13','顶端点','底端点'],top:4,textStyle:{fontSize:11}},
 grid:{left:56,right:28,top:40,bottom:56},
 xAxis:{type:'category',data:scats,axisLabel:{fontSize:9,hideOverlap:true,rotate:45},axisTick:{show:false}},
 yAxis:{scale:true,splitLine:{lineStyle:{type:'dashed'}},name:'价格(元)',nameTextStyle:{fontSize:10}},
 dataZoom:[{type:'inside',start:0,end:100,zoomOnMouseWheel:true},{type:'slider',start:0,end:100,height:20,bottom:8}],
 series:[
  {name:'合成K线',type:'candlestick',data:kdata,itemStyle:{color:'#d64545',color0:'#2fa96b',borderColor:'#d64545',borderColor0:'#2fa96b'},z:2},
  {name:'顶链 T1→T12',type:'line',data:tline,connectNulls:true,showSymbol:false,smooth:false,
   lineStyle:{width:1.8,type:'dashed',color:'#b23a8e',opacity:.8},z:4},
  {name:'底链 B1→B13',type:'line',data:bline,connectNulls:true,showSymbol:false,smooth:false,
   lineStyle:{width:1.8,type:'dashed',color:'#00838f',opacity:.8},z:4},
  {name:'顶端点',type:'scatter',data:tp,symbolSize:7,itemStyle:{color:'#b23a8e'},z:6,
   tooltip:{formatter:p=>'T'+(p.dataIndex+1)+' '+TK[p.dataIndex].date+' @'+TK[p.dataIndex].price.toFixed(2)}},
  {name:'底端点',type:'scatter',data:bp,symbolSize:7,itemStyle:{color:'#00838f'},z:6,
   tooltip:{formatter:p=>'B'+(p.dataIndex+1)+' '+BK[p.dataIndex].date+' @'+BK[p.dataIndex].price.toFixed(2)}}]});
// 25 端点还原到日K横轴：顶链 T1→T12、底链 B1→B13（连续折线，只在端点日期有值）
const didx={};A.forEach((s,i)=>didx[s.date]=i);
const tlineD=new Array(A.length).fill(null), blineD=new Array(A.length).fill(null);
const tptsD=[], bptsD=[];
TK.forEach((e,i)=>{const k=didx[e.date]; if(k!==undefined){tlineD[k]=e.price; tptsD.push({value:[k,e.price],label:{show:true,formatter:'T'+(i+1),position:'top',fontSize:9,color:'#b23a8e',fontWeight:'bold'}});}});
BK.forEach((e,i)=>{const k=didx[e.date]; if(k!==undefined){blineD[k]=e.price; bptsD.push({value:[k,e.price],label:{show:true,formatter:'B'+(i+1),position:'bottom',fontSize:9,color:'#00838f',fontWeight:'bold'}});}});
// 当前压制/支撑线：换段当天断开，避免新顶点确认时出现垂直跳变竖线
const resArr=A.map((s,i)=>{
 if(s.res==null) return null;
 const p=i>0?A[i-1]:null;
 if(p&&p.res!=null&&(p.res_A!==s.res_A||p.res_C!==s.res_C)) return null;
 return s.res;
});
const supArr=A.map((s,i)=>{
 if(s.sup==null) return null;
 const p=i>0?A[i-1]:null;
 if(p&&p.sup!=null&&(p.sup_A!==s.sup_A||p.sup_C!==s.sup_C)) return null;
 return s.sup;
});
const chart=echarts.init(document.getElementById('chart'));
chart.setOption({animation:false,
 tooltip:{trigger:'axis',axisPointer:{type:'cross'},formatter:ps=>{const i=ps[0].dataIndex,s=A[i];
  if(s.res===null||s.res===undefined) return s.date+'<br>收 '+s.close.toFixed(2)+'<br><b style="color:#b23a8e">线未成形（顶链/底链至少各需两个已确认端点）</b>';
  return s.date+'<br>收 '+s.close.toFixed(2)+'<br>压制线 '+s.res.toFixed(2)+' ('+s.res_A+'→'+s.res_C+')<br>支撑线 '+s.sup.toFixed(2)+' ('+s.sup_A+'→'+s.sup_C+')<br>d_sup '+s.d_sup+'% / d_res '+s.d_res+'%<br>状态 '+(s.pos?'持仓':'空仓')+' · 净值 '+s.nav.toFixed(4);}},
 legend:{data:['收盘价','顶链 T1→T12','底链 B1→B13','顶端点','底端点','压制线(当前段)','支撑线(当前段)','入场','离场'],top:4,type:'scroll',textStyle:{fontSize:11}},
 grid:{left:56,right:28,top:44,bottom:130},
 xAxis:{type:'category',data:A.map(s=>s.date),axisLabel:{fontSize:10,hideOverlap:true}},
 yAxis:{scale:true,max:Math.ceil(Math.max(...A.map(x=>x.close))*1.22),splitLine:{lineStyle:{type:'dashed'}}},
 dataZoom:[
  {type:'inside',xAxisIndex:0,start:0,end:100,zoomOnMouseWheel:true,moveOnMouseMove:true,moveOnMouseWheel:false},
  {type:'slider',xAxisIndex:0,start:0,end:100,height:26,bottom:52,brushSelect:true,
   dataBackground:{lineStyle:{color:'#9fb3d9'},areaStyle:{color:'#e3ebf9'}},
   selectedDataBackground:{lineStyle:{color:'#2b5cff'},areaStyle:{color:'#d5e2ff'}},
   handleStyle:{color:'#2b5cff'},fillerColor:'rgba(43,92,255,.12)'},
  {type:'slider',xAxisIndex:0,start:0,end:100,height:16,bottom:14,showDetail:false,brushSelect:false,
   dataBackground:{lineStyle:{color:'#c7d2e5'},areaStyle:{color:'#eef2f8'}},handleSize:'80%',handleStyle:{color:'#7f8ea8'},fillerColor:'rgba(120,140,175,.10)'}
 ],
 toolbox:{right:16,top:2,feature:{restore:{title:'重置'},dataZoom:{title:'框选缩放',yAxisIndex:'none'},magicType:{type:['line','bar'],show:false}}},
 series:[{name:'收盘价',type:'line',data:A.map(s=>s.close),showSymbol:false,lineStyle:{width:1.3,color:'#1f2733'},z:1},
  {name:'顶链 T1→T12',type:'line',data:tlineD,connectNulls:true,showSymbol:false,lineStyle:{width:1.6,type:'dashed',opacity:.85,color:'#b23a8e'},z:3},
  {name:'底链 B1→B13',type:'line',data:blineD,connectNulls:true,showSymbol:false,lineStyle:{width:1.6,type:'dashed',opacity:.85,color:'#00838f'},z:3},
  {name:'顶端点',type:'scatter',data:tptsD,symbolSize:9,itemStyle:{color:'#b23a8e',borderColor:'#fff',borderWidth:1},z:7},
  {name:'底端点',type:'scatter',data:bptsD,symbolSize:9,itemStyle:{color:'#00838f',borderColor:'#fff',borderWidth:1},z:7},
  {name:'压制线(当前段)',type:'line',data:resArr,showSymbol:false,connectNulls:false,lineStyle:{width:2.2,color:'#b23a8e'},z:5},
  {name:'支撑线(当前段)',type:'line',data:supArr,showSymbol:false,connectNulls:false,lineStyle:{width:2.2,color:'#00838f'},z:5},
  {name:'入场',type:'scatter',data:ent,symbol:'triangle',symbolSize:13,z:8},
  {name:'离场',type:'scatter',data:ext,symbol:'triangle',symbolRotate:180,symbolSize:13,z:8},
  ...D.pool_diag.jump_lines.map(l=>({name:'跳连线',type:'line',showSymbol:false,silent:true,
    data:[[l.sdate,l.spx],[l.edate,l.epx]],connectNulls:false,z:2,
    lineStyle:{color:l.kind==='top'?'#b23a8e':'#00838f',width:.9,type:'dashed',opacity:.35}}))]});
chart.on('datazoom',()=>{const o=chart.getOption().dataZoom[0],a=A[Math.round(o.start/100*(A.length-1))],b=A[Math.round(o.end/100*(A.length-1))];
 document.getElementById('zoomrange').textContent=a.date+' ~ '+b.date;});
document.getElementById('zoomrange').textContent=A[0].date+' ~ '+A[A.length-1].date;
// 诊断：顶链/底链口径下的倒挂、越界、尖峰、跳变
const G=D.diag, SY=D.synthetic, L=D.legacy, C5=D.clean_005;
document.getElementById('diag').innerHTML='<b>✅ 画法（TRENDROLL-012）</b>：相邻端点 + 跳连（skip≤'+D.meta.params.pool_max_skip+'）共 '+D.pool_diag.n_cand+' 条候选线，逐日<b>优先取过端点最多</b>的压制/支撑（hits 相同再取最贴价）。<br><b>✅ 入场（TRENDROLL-011，三条 OR）</b>：①距支撑 0~near% 且 MA5 金叉 MA12；②MA5 金叉 MA12 且放量（量/前5日均量≥'+D.meta.params.entry_vol_th+'）；③MA5 金叉 MA72 且放量。②③不看线距，双线未成形也可入场。<br><b>离场（'+D.meta.params.exit_mode_label+'，不看线距）</b>——MA5 死叉 MA12 当日：放量（量/前5日均量 ≥ '+D.meta.params.exit_vol_th+'）或 M12 向下（W='+D.meta.params.exit_m12_window+'）即离场，缩量+M12向上视为洗盘持有'+D.meta.params.exit_extra+'。'
 +'<br><b>离场口径（统一 011 入场对照）</b>：①006 只近压制+死叉M12 = '+D.no_break.summary.n+' 笔 / 胜率 '+D.no_break.summary.win+'% / '+D.no_break.summary.ret.toFixed(2)+'% / 回撤 '+D.no_break.summary.mdd.toFixed(2)+'% / 持仓 '+D.no_break.summary.avg_hold+'日 —— 这个出口<b>依赖线距</b>（要等价格反向摸到压制才卖），摸不到就死扛（旧口径下最长 758 日），所以线飘到远离价格<b>不是画错</b>。'
 +'<br>②<b>当前主档 '+D.meta.params.exit_mode+'</b> = <b>'+D.main.n+' 笔 / 胜率 '+D.main.win+'% / '+D.main.ret.toFixed(2)+'% / 超额 '+D.main.excess.toFixed(2)+'pp / 回撤 '+D.main.mdd.toFixed(2)+'% / 持仓 '+D.main.avg_hold+'日</b>' + D.meta.params.exit_mode_label + '。'
 +'<br>③其余离场档位与阈值敏感性<b>见上方「🔁 离场口径对照」卡</b>，此处不重复，避免两处口径漂移。'
 +'<br><b>有效区间</b>：'+G.valid_bars+' bar（'+G.first+' ~ '+G.last+'），倒挂 <b>'+G.inversion.bars+'</b> bar，收盘价越出两线 '+G.outside+' bar（'+G.outside_pct+'%，都发生在「已突破全部压制／跌破全部支撑」的日子）；越界不是画错。'
 +'<br><b>画法对照（统一 011 入场 + '+D.meta.params.exit_mode+' 离场）</b>：004 加 0.70~1.50 比例过滤 → '+L.summary.n+' 笔 / '+L.summary.ret.toFixed(2)+'%；005 相邻ABC通道 → '+C5.summary.n+' 笔 / '+C5.summary.ret.toFixed(2)+'%（005 当年旧离场口径为 1 笔 +418.37%，口径不同不可比）。'
 +'<br><b>25 端点</b>（12 顶 + 13 底）：'+SY.syn_endpoints.map(e=>'<span class="badge '+(e.kind==='top'?'up':'dn')+'">'+(e.kind==='top'?'顶':'底')+'#'+e.syn_idx+'</span> '+e.date+'@'+e.price.toFixed(2)).join(' → ');
const drows=[];
G.res_high.slice(0,4).forEach(x=>drows.push(['<b style="color:#b23a8e">压制线偏高</b>',x.date,x.close.toFixed(2),x.line.toFixed(2),x.ratio+'× 收盘',x.A+' → '+x.C]));
G.sup_low.slice(0,3).forEach(x=>drows.push(['<b style="color:#00838f">支撑线偏低</b>',x.date,x.close.toFixed(2),x.line.toFixed(2),x.ratio+'× 收盘',x.A+' → '+x.C]));
G.res_jumps.slice(0,3).forEach(x=>drows.push(['<b style="color:#b23a8e">压制跳变</b>',x.date,x.from.toFixed(2),x.to.toFixed(2),(x.chg>0?'+':'')+x.chg+'%',x.A+' → '+x.C]));
G.sup_jumps.slice(0,3).forEach(x=>drows.push(['<b style="color:#00838f">支撑跳变</b>',x.date,x.from.toFixed(2),x.to.toFixed(2),(x.chg>0?'+':'')+x.chg+'%',x.A+' → '+x.C]));
document.getElementById('diagrows').innerHTML=drows.map(r=>'<tr>'+r.map((c,i)=>'<td'+(i===0?' class="l"':'')+'>'+c+'</td>').join('')+'</tr>').join('');
document.getElementById('diagfoot').innerHTML='尖峰阈值 线价>1.35×收盘 或 <0.65×收盘，跳变阈值 单日线价变动>30%。跳变来自「最近线」切换——跳连池里线很多，价格上破一条压制线就会换到更高的一条，单日跳几十个百分点属正常；这些换段全部基于当日已知端点，无前视。';
// 空窗诊断（011 三条 OR 入场口径）
const GP=D.gap_diag, GW=GP.window, NK=GP.near_fill, NO=D.near_only.summary;
const okPct=(100*GP.counts.ok/GP.n_cross).toFixed(0);
document.getElementById('gapbox').innerHTML='<b>✅ 2023 年不是没有交易</b>——当前口径下 2023 年有 '+(M.trades.filter(t=>t.e.slice(0,4)==='2023').length)+' 笔入场（'+M.trades.filter(t=>t.e.slice(0,4)==='2023').map(t=>t.e+'→'+t.x+' '+t.r.toFixed(2)+'%').join('、')+'）。'
 +'<br><b>最长的空仓段</b>：'+GP.gaps.slice(0,3).map(g=>g.from+' → '+g.to+' <b>'+g.bars+'</b> bar').join('；')+'。2023-09 之后的那段已从 009 相邻线口径的 386 bar 缩到 '+((GP.gaps.find(g=>g.from>='2023-01-01')||{bars:0}).bars)+' bar。'
 +'<br><b>全样本信号归类</b>：'+GP.n_cross+' 个金叉信号（M12 或 M72）里 <b>'+GP.counts.ok+' 个（'+okPct+'%）</b>满足三条之一；被挡的 '+GP.counts.block_far+' 个都是「距支撑 &gt;'+D.meta.params.near+'% 且未放量」（'+GP.counts.block_novol+' 个只金叉M72未放量、'+GP.counts.no_line+' 个无线可用）。'
 +'<br><b>为什么现在没有「跌破支撑」这一档</b>：选线规则保证支撑线恒在收盘下方（取「线价 ≤ 收盘的最高一条」），所以 距支撑 永远 ≥0——旧口径里「价格跌破支撑」被挡的情况，现在会自动换成更低的一条跳连支撑线，<b>这是跳连带来的实质变化</b>。'
 +'<br><b>代价</b>：交易从 011 相邻线的 '+D.adj_011.summary.n+' 笔增到 '+M.n+' 笔、在场 '+M.expo+'%；收益 '+D.adj_011.summary.ret.toFixed(2)+'%→'+M.ret.toFixed(2)+'%（改善），但回撤 '+D.adj_011.summary.mdd.toFixed(2)+'%→'+M.mdd.toFixed(2)+'%（变大），超额仍是 <b>'+M.excess.toFixed(2)+'pp 大幅跑输买入持有</b>；2024~2025 多出来的几笔（−0.61/−3.24/−2.94/−16.52）基本是小亏。'
 +'<br><b>结论</b>：空仓主要来自「距支撑 &gt;'+D.meta.params.near+'% 且未放量」这一条，跳连把支撑线铺得更密、空窗缩短，但换来的入场质量一般；near 现在只影响条件①。';
document.getElementById('gaprows').innerHTML=GW.rows.map(r=>{
 const tag = r.status==='ok'
   ? '<b class="up">✅ '+r.hits.map(h=>h==='near'?'近支撑':(h==='vol12'?'金叉M12放量':'金叉M72放量')).join('+')+'</b>'
   : (r.status==='block_below' ? '<b class="dn">跌破支撑且未放量</b>'
     : (r.status==='block_far' ? '<b style="color:#b23a8e">离支撑&gt;'+D.meta.params.near+'%且未放量</b>'
     : (r.status==='block_novol' ? '<b style="color:#8a6d3b">只金叉M72、未放量</b>' : '<b>无线且未放量</b>')));
 return '<tr><td>'+r.date+'</td><td>'+r.kind+'</td><td>'+r.close.toFixed(2)+'</td><td>'+(r.ds===null?'-':(r.ds>0?'+':'')+r.ds.toFixed(2)+'%')+'</td><td>'+r.vr.toFixed(2)+'×</td><td class="l">'+tag+'</td></tr>';}).join('');
document.getElementById('gapfoot').innerHTML='全样本空仓区间排行（交易日）：'+GP.gaps.slice(0,5).map(g=>g.from+' → '+g.to+' <b>'+g.bars+'</b> bar').join('；')+'。加入放量条件②③后最长空仓已从 418 bar（2020-11-24→2022-08-12）降到 '+GP.gaps[0].bars+' bar。';
// 净值：按事件点画阶梯
const nv=[{date:A[0].date,v:1}];let lastN=1;
M.trades.forEach(t=>{nv.push({date:t.e,v:lastN});lastN*= (1+t.r/100);nv.push({date:t.x,v:lastN});});
const bench0=D.basis_sens.hfq.bench;
const nb=[{date:A[0].date,v:1},{date:A[A.length-1].date,v:1+bench0/100}];
echarts.init(document.getElementById('navchart')).setOption({animation:false,
 tooltip:{trigger:'axis',formatter:ps=>ps.map(p=>p.seriesName+' '+p.value[1].toFixed(4)).join('<br>')},
 legend:{data:['策略净值','买入持有'],top:4},grid:{left:52,right:24,top:40,bottom:40},
 xAxis:{type:'category',data:nv.map(x=>x.date),axisLabel:{interval:120,fontSize:10}},
 yAxis:{scale:true},series:[{name:'策略净值',type:'line',step:'end',data:nv.map(x=>[x.date,+x.v.toFixed(4)]),lineStyle:{color:'#d64545',width:2}},
  {name:'买入持有',type:'line',data:nb.map(x=>[x.date,+x.v.toFixed(4)]),lineStyle:{color:'#2b5cff',width:1.5,type:'dashed'}}]});
document.getElementById('tb').innerHTML=M.trades.map((t,i)=>'<tr><td>'+(i+1)+'</td><td>'+t.e+'</td><td>'+t.ep.toFixed(2)+'</td><td class="l">'+(t.esrc||'-')+'</td><td>'+(t.entry_ds===null?'-':'+'+t.entry_ds.toFixed(1)+'%')+'</td><td>'+t.x+'</td><td>'+t.xp.toFixed(2)+'</td><td>'+(t.exit_dr===null?'-':t.exit_dr.toFixed(1)+'%')+'</td><td>'+t.d+'</td><td class="'+(t.r>0?'up':'dn')+'">'+t.r.toFixed(2)+'%</td><td>'+t.reason+'</td></tr>').join('');
const big=M.trades.slice().sort((a,b)=>b.r-a.r)[0];
document.getElementById('tbnote').innerHTML=big?('最大单笔 '+big.e+'→'+big.x+' '+big.r.toFixed(2)+'%（'+big.d+'日）；期末强平 '+(M.trades.at(-1).reason==='期末强平'?M.trades.at(-1).r.toFixed(2)+'%':'无')+'。'):'无交易';
document.getElementById('year').innerHTML=D.yearly.map(x=>'<tr><td>'+x.year+'</td><td>'+x.n+'</td><td>'+x.win+'%</td><td>'+x.sum_r.toFixed(2)+'%</td></tr>').join('');
const y2023=M.trades.filter(t=>t.e.slice(0,4)==='2023'||t.x.slice(0,4)==='2023');
const n2024=M.trades.filter(t=>t.e.slice(0,4)==='2024').length;
document.getElementById('yearnote').innerHTML='按<b>入场年份</b>归档。2023 年相关交易共 '+y2023.length+' 笔：'+y2023.map(t=>t.e+'→'+t.x+' '+t.r.toFixed(2)+'%').join('；')+'（2022-11-30 那笔跨年，计入 2022）。2024 年入场 '+n2024+' 笔（旧 009 口径为 0 笔），原因与代价见上方「空窗诊断」。';
const row=(k,v,main)=>'<tr'+(main?' class="hl"':'')+'><td class="l">'+k+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td>'+v.ret.toFixed(2)+'%</td><td>'+(v.bench!==undefined?v.bench.toFixed(2)+'%':'-')+'</td><td>'+(v.excess!==undefined?v.excess.toFixed(2):'-')+'</td><td>'+v.mdd.toFixed(2)+'%</td><td>'+(v.expo!==undefined?v.expo+'%':'-')+'</td><td class="l">'+(v.trades||[]).map(t=>t.e.slice(0,7)+':'+t.r.toFixed(1)).join(', ').slice(0,180)+'</td></tr>';
document.getElementById('near').innerHTML=Object.keys(D.near_sens).map(k=>row(k+'%',D.near_sens[k],k==='12')).join('');
// 🎯 均线对扫描（TRENDROLL-018）：只做① 口径下 M1~M5 两两组合
(function(){
 const PS=D.near_pair_sens, PM=D.near_pair_meta, PN=D.near_pair_x_near;
 const winChamp=PM.rank_win[0], retChamp=PM.rank_ret[0];
 document.getElementById('pairtab').innerHTML=PM.rank_win.map((k,idx)=>{
   const v=PS[k], isW=(idx===0), isR=(k===retChamp), is017=(k==='M1×M4');
   const bg=(isW||is017)?' class="hl"':'';
   const ci=v.win_ci?('['+v.win_ci[0]+'%, '+v.win_ci[1]+'%]'):'-';
   return '<tr'+bg+'><td class="l">'+(isW?'🥇 ':'')+k+(is017?'（017 现档）':'')+(isR&&!isW?' <span style="color:#e0a030">💰收益第一</span>':'')+'</td>'
     +'<td>'+(v.fast===1?'收盘价':(v.fast/1)+'日')+' × '+v.slow+'日</td>'
     +'<td>'+v.n+'</td><td class="'+(v.win>=50?'up':'dn')+'"><b>'+v.win+'%</b></td><td style="font-size:11.5px;color:#9aa3b2">'+ci+'</td>'
     +'<td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td class="'+(v.excess>0?'up':'dn')+'">'+v.excess.toFixed(2)+'pp</td>'
     +'<td>'+v.mdd.toFixed(2)+'%</td><td>'+v.expo+'%</td><td>'+v.avg_hold+'</td></tr>';
 }).join('');
 const cellw=(k,n)=>{const x=PN[k][n];const isCh=(PM.win_champ_by_near[n]===k);
   return '<td class="'+(x.win>=50?'up':'dn')+(isCh?' hl':'')+'"><b>'+x.win.toFixed(1)+'%</b><br><span style="font-size:11px;color:#9aa3b2">'+x.n+' 笔</span></td>';};
 const rowmax=k=>Math.max(...PM.nears.map(n=>PN[k][String(n)].ret));
 const cellr=(k,n)=>{const x=PN[k][n], top=(x.ret===rowmax(k));
   return '<td class="'+(x.ret>0?'up':'dn')+'">'+(top?'<b style="text-decoration:underline">':'')+x.ret.toFixed(2)+'%'+(top?'</b>':'')+'<br><span style="font-size:11px;color:#9aa3b2">'+x.n+' 笔</span></td>';};
 const ord=PM.rank_win;
 document.getElementById('pairmat').innerHTML=ord.map(k=>'<tr'+(k==='M1×M4'?' class="hl"':'')+'><td class="l">'+k+'</td>'+PM.nears.map(n=>cellw(k,String(n))).join('')+'</tr>').join('');
 document.getElementById('pairmatr').innerHTML=ord.map(k=>'<tr'+(k==='M1×M4'?' class="hl"':'')+'><td class="l">'+k+'</td>'+PM.nears.map(n=>cellr(k,String(n))).join('')+'</tr>').join('');
 const same=PM.nears.every(n=>PM.win_champ_by_near[String(n)]===winChamp);
 const champNears=PM.nears.map(n=>PM.win_champ_by_near[String(n)]);
 const best={k:winChamp,v:PS[winChamp]}, bret={k:retChamp,v:PS[retChamp]};
 const base=PS['M1×M4'];
 document.getElementById('pairnote').innerHTML='<b>🥇 胜率冠军：'+best.k+' '+best.v.win+'%（'+best.v.n+' 笔，置信区间 '+best.v.win_ci[0]+'~'+best.v.win_ci[1]+'%）</b>；'
  +'<b>💰 收益冠军：'+bret.k+' '+bret.v.ret.toFixed(2)+'%（'+bret.v.n+' 笔，胜率 '+bret.v.win+'%，回撤 '+bret.v.mdd.toFixed(2)+'%）</b>；'
  +'017 现档 M1×M4 为 '+base.win+'% / '+base.ret.toFixed(2)+'% / 回撤 '+base.mdd.toFixed(2)+'%。'
  +'<br>① <b>'+best.k+' 在 near=8/10/12/15/20 五档中 <b>'+champNears.filter(x=>x===winChamp).length+'/5 档</b>胜率第一</b>'
  +(same?'（五档全一致，不是 12% 单点巧合）':'（不一致，各档冠军：'+champNears.join(' / ')+'）')
  +'，说明不是 12% 单点巧合；② 但 <b>10 组胜率极差只有 '+(Math.max(...PM.rank_win.map(k=>PS[k].win))-Math.min(...PM.rank_win.map(k=>PS[k].win))).toFixed(1)+'pp，而 n≈38 时胜率的 95% 置信区间宽达 ±15pp，全部重叠</b> → 组间差异<b>统计上不显著</b>，'
  +'「M2×M4 胜率更高」只能算方向性证据，不能当定论；③ 胜率高 ≠ 赚钱多：'+best.k+' 收益 '+best.v.ret.toFixed(2)+'%，反而低于 '+bret.k+' 的 '+bret.v.ret.toFixed(2)+'%，两者差 '+(bret.v.ret-best.v.ret).toFixed(2)+'pp。';
})();
const srows=[];
Object.keys(D.line_sens).forEach(k=>srows.push([k,D.line_sens[k]]));
Object.keys(D.param_sens).forEach(k=>srows.push([k,D.param_sens[k]]));
Object.keys(D.basis_sens).forEach(k=>srows.push(['收益口径:'+k,D.basis_sens[k]]));
document.getElementById('sens').innerHTML=srows.map(([k,v])=>'<tr'+(k==='recent2|n10'?' class="hl"':'')+'><td class="l">'+k+(v.valid===false?' <b style="color:#b23a8e">(无效)</b>':'')+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td>'+(v.valid===false?'<span style="color:#b23a8e">失真</span>':v.ret.toFixed(2)+'%')+'</td><td>'+(v.excess!==undefined&&v.valid!==false?v.excess.toFixed(2):'-')+'</td><td>'+(v.valid===false?'-':v.mdd.toFixed(2)+'%')+'</td><td class="l">'+(v.valid===false?(v.note||'负价分母'):(v.trades||[]).map(t=>t.e.slice(0,7)+':'+t.r.toFixed(1)).join(', ').slice(0,180))+'</td></tr>').join('');
const b=D.basis_sens;
document.getElementById('sensnote').innerHTML='⚠️ 本表所有画线/参数/收益口径对照<b>统一套用 011 入场（三条 OR）+ 009 离场</b>，只比较画法与收益口径本身，故 005 通道在此为 '+D.clean_005.summary.n+' 笔 '+D.clean_005.summary.ret.toFixed(2)+'%，与 005 当年用旧离场规则记录的 1 笔 +418.37% 不可直接对比。<br>收益口径对照：hfq '+b.hfq.ret.toFixed(2)+'%（主口径）/ raw '+b.raw.ret.toFixed(2)+'%（不含分红）/ qfq <b style="color:#b23a8e">无效</b>（'+b.qfq.note+'）。2024 起短段（与主口径同规则）'+D.recent_2024.n+' 笔 '+D.recent_2024.ret.toFixed(2)+'%（超额 '+D.recent_2024.excess.toFixed(2)+'pp），与 SYN-001 静态 A-C 三角（near10 +54.36%）不是同一套线，不可直接比优劣。';
</script></body></html>"""

if __name__ == "__main__":
    main()
