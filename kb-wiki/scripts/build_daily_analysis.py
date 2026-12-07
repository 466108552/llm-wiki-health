#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""个股单日分析统一格式（PL-DAILY-001）生成器。

输出严格遵循 11-qiankun/01-concepts/daily-analysis-standard.md §三「统一输出模板」：
frontmatter(standard/data_completeness/status:generated) → 时点/警告 → 锚点行 →
一眼区四列表 + 今日核对清单 → ①九法开盘 → ②关键价位排序 → ③缠论结构 →
④趋势线通道 → ④b策略背景参考值(历史回测,非当日信号) → ⑤双闸门 → ⑥纪律边界 → 数据缺口与生成链。

口径纪律：
  - 九法开盘时点 = signals.json 的 date（09:35 首根）；价位地图 = 日线末根收盘；各自标时点不混用
  - 选线/均线用不复权 raw；收益用 hfq（仅回测内部）
  - ZG/ZD 近500根日线，线段中枢主口径，不足降级笔中枢并标注
  - ④b 只登记 auto 页加工的口径/验收/KPI/漏斗四组背景值，显式标"历史回测非当日信号"；near全档/离场对照/分年/逐笔明细不进本页
  - 2026-12-04 增补五项：近端前高/前低（真实 high/low）、MA5/12/72 斜率、全日量比+收盘分位、指数环境、位置迁移；规范 §1b 排除清单指标不进本页
  - 2026-12-04 增补开盘行为标注：①板块末尾登记 gap/c5/共振背离/分级/同类样本 n，派生、不查表、不改 gate、非买卖指令
  - 数据不足标"未检/未生成/—"，不臆造；六板块不删、不合成总分

用法：
  python3 scripts/build_daily_analysis.py 600309 [--date 2026-12-03] [--name 万华化学]
输出：
  wiki/06-invest/13-market-views/{code}-daily-analysis.md
"""
import csv
import json
import sys
import argparse
from datetime import datetime
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
INV = KB / "wiki" / "06-invest"
META = INV / "04-meta"
VIEWS = INV / "13-market-views"
import sys
sys.path.insert(0, str(KB / "scripts"))
import build_chan_structure as B  # noqa: E402

WINDOW = 500


def f2(x, default="—"):
    return f"{x:.2f}" if isinstance(x, (int, float)) else default


def load_json(path):
    return json.loads(path.read_text()) if path.exists() else None


def esc(s):
    """Markdown 表格单元格内转义竖线（如线来源 2020-01-20|2025-11-13）。"""
    return str(s).replace("|", "\\|")


def _open_fill_line(code: str, facts: dict):
    """开盘位置 → 缺口回补 → 全天的**本标**实证行（OPENFILL-001；`probe_open_fill.py` 产物）。

    回答「开高/开低这个信息值多少」：超额 +13~21pp 全部集中在**缺口未补**的那段时间，
    补口后回落到基准附近。无统计文件返回 None（页面不留空行）。
    """
    p = META / "open-fill" / "open-fill-stats.json"
    if not p.exists():
        return None
    try:
        d = (json.loads(p.read_text(encoding="utf-8")) or {}).get(code)
    except (json.JSONDecodeError, OSError):
        return None
    if not d:
        return None
    pc = (facts.get("prev_close") or {}).get("value")
    op = (facts.get("open") or {}).get("value")
    if not isinstance(pc, (int, float)) or not isinstance(op, (int, float)) or not pc:
        return None
    g = (op / pc - 1) * 100
    tag = "开高" if g > 0.3 else ("开低" if g < -0.3 else "开平")
    b = (d.get("by_gap") or {}).get(tag) or {}
    if not b:
        return None
    pp = b.get("red_vs_base_pp")
    seg = [f"本标的 {d.get('span', '—')} n={d.get('n_days', '—')}，基准收红 {d.get('base_red_pct', '—')}%",
           f"{tag} n={b.get('n', '—')} → 全天收红 {b.get('all_day_red_pct', '—')}%"
           + (f"（vs 基准 {pp:+.1f}pp）" if isinstance(pp, (int, float)) else "")]
    fp, af = b.get("fill_pct"), b.get("after_fill") or {}
    if isinstance(fp, (int, float)):
        seg.append(f"缺口当日回补 {fp:.1f}%")
        if af:
            seg.append(f"**补口后** 收红 {af.get('收红')}% / 收黑 {af.get('收黑')}% ≈ 基准"
                       " ⇒ 缺口一补，开盘位置的信息即耗尽")
    lo, hi = facts.get("low"), facts.get("high")
    if tag == "开高" and isinstance(lo, (int, float)):
        seg.append(f"今日 low {f2(lo)} {'≤' if lo <= pc else '>'} 前收 {f2(pc)}"
                   f" ⇒ **{'已补口' if lo <= pc else '尚未补口'}**")
    elif tag == "开低" and isinstance(hi, (int, float)):
        seg.append(f"今日 high {f2(hi)} {'≥' if hi >= pc else '<'} 前收 {f2(pc)}"
                   f" ⇒ **{'已补口' if hi >= pc else '尚未补口'}**")
    return f"| {tag}补口实证 | " + "；".join(seg) + " |"


def calc_center(rows):
    """近 WINDOW 根日线：线段中枢（主）+ 笔中枢（辅），返回采用的中枢与口径说明。"""
    bars = [{"date": r["date"], "open": r["open"], "close": r["close"],
             "high": r["high"], "low": r["low"],
             "volume_lots": int(r.get("volume", r.get("volume_lots", 0)))} for r in rows[-WINDOW:]]
    merged = B.merge_inclusive(bars)
    frac = B.find_fractals(merged)
    strokes = B.build_strokes(frac, min_gap=4)
    segs = B.build_segments(strokes)
    sc = B.build_segment_centers(segs)
    cc = B.build_centers(strokes)
    if sc:
        return sc[-1], "线段中枢（主口径）", len(segs)
    if cc:
        return cc[-1], "笔中枢（降级·线段不足3段）", len(segs)
    return None, "无中枢（样本内笔不足）", len(segs)


def load_raw(code, date=None):
    """优先 daily-2010-raw（长序列），缺失退回 quotes/{code}-daily.csv。"""
    p = META / "price-model" / f"{code}-daily-2010-raw.json"
    if p.exists():
        rows = json.loads(p.read_text())["rows"]
        src = "daily-2010-raw"
    else:
        p = META / "quotes" / f"{code}-daily.csv"
        if not p.exists():
            return [], "无日线数据"
        rows = []
        with p.open(encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                rows.append({"date": r["date"], "open": float(r["open"]), "close": float(r["close"]),
                             "high": float(r["high"]), "low": float(r["low"]),
                             "volume": float(r.get("volume_lots", 0))})
        src = "quotes-daily.csv（~500根，选线可能降级）"
    if date:
        rows = [r for r in rows if r["date"] <= date]
    return rows, src


def rule_res_sup(code, rows):
    """规则可读层（valid-only）的当前压/撑线；无长序列或无有效线对返回 None / gap 标记。

    🚨 2026-12-05 十一轮修正（依 `600406-rolling-trendline` 定稿的规则口径）：
      旧实现直接拿**回测决策层**的 `tight` 选线（`build_structure(pick="tight")` +
      `run_backtest().daily[-1]`）当「当前压制线/支撑线」——那是全池、不校验包络、
      只求最贴价格的**决策层**，会出现「撑线被底部打穿仍当支撑」这类错线
      （600406 旧版撑线 B13-B16 穿透 1.58 元）。现已改用共用函数
      `run_trendline_pipeline.rule_channel()`：
        ① 压线只取顶点 h、撑线只取底点 l（配对只允许顶-顶 / 底-底）
        ② 每条线必须过两端真实端点（端点价 = 所属合成K线 h/l）
        ③ 只用**包络有效**线（压线不被中间顶穿透、撑线不破中间底）
        ④ 逐日只从「出生日 ≤ 当日」的线里选（不做事前裁切）
        ⑤ 出生最近优先，其次最贴
        ⑥ 当日凑不出有效线对 ⇒ 返回 gap=True，④ 标「缺口」，不拿决策层线兜底

    ⚠️ 因此 ④ 的线价与 ④b 的 KPI **天然不同源**（规则层 vs 决策层），不可互相挂靠。
    """
    pm = META / "price-model" / f"{code}-daily-2010-raw.json"
    if not pm.exists():
        return None
    try:
        import run_trendline_pipeline as T
        full = json.loads(pm.read_text(encoding="utf-8"))["rows"]
        st = T.build_structure(full, pick="tight", ep_basis="realhl", date_basis="realdate")
        chan, info = T.rule_channel(full, st)
        if not info.get("covered"):
            return None
        lastd = rows[-1]["date"] if rows else full[-1]["date"]
        i0 = {r["date"]: i for i, r in enumerate(full)}.get(lastd)
        rec = chan[i0] if i0 is not None else None
        if not rec:
            return {"gap": True, "date": lastd, "info": info, "space": "raw"}
        rec = dict(rec)
        rec.update({
            "gap": False, "info": info, "space": "raw",
            "res": rec["u1"], "sup": rec["l1"],
            "res_A": rec["dStartU"], "res_C": rec["dEndU"],
            "sup_A": rec["dStartL"], "sup_C": rec["dEndL"],
        })
        return rec
    except Exception as e:  # noqa: BLE001
        print(f"[warn] rule_res_sup({code}) 失败：{e}", file=sys.stderr)
        return None


def first_bar_high_low(code, dt):
    """从 5min CSV 补首根 high/low（signals.json 只存 open/close）。"""
    if not dt:
        return None, None
    p = META / "quotes" / f"{code}-m5.csv"
    if not p.exists():
        return None, None
    with p.open(encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            if r.get("dt") == dt:
                return float(r["high"]), float(r["low"])
    return None, None


def anchor(pct):
    """贴身度四档（模板口径）：贴身<1% / 近端1~3% / 中距3~8% / 远端>8%。"""
    a = abs(pct)
    return "贴身" if a < 1 else ("近端" if a < 3 else ("中距" if a < 8 else "远端"))


def recent_anchors(rows):
    """近端成笔端点：严格老笔最后一笔的两端（真实 high/low）。

    口径声明：分型 price 用真实 high/low，与 highlow-anchors.md 的端点价 open/close **不同源**，
    此处是「近端前高/前低价位参照」，不是端点价体系。未成笔则标未检。
    """
    if len(rows) < 30:
        return None, None
    bars = [{"date": r["date"], "high": r["high"], "low": r["low"]} for r in rows[-WINDOW:]]
    try:
        merged = B.merge_inclusive(bars)
        strokes = B.build_strokes(B.find_fractals(merged), min_gap=4)
    except Exception:
        return None, None
    if not strokes:
        return None, None
    last = strokes[-1]
    top = (last["from_date"], last["from_price"]) if last["direction"] == "down" else (last["to_date"], last["to_price"])
    bot = (last["to_date"], last["to_price"]) if last["direction"] == "down" else (last["from_date"], last["from_price"])
    return {"date": top[0], "price": top[1]}, {"date": bot[0], "price": bot[1]}


def ma_slopes(cl):
    """MA5/12/72 的 5 日斜率（当日 MA 减 5 日前 MA），返回 {n: (Δ, 升/降/平)}。"""
    out = {}
    for n in (5, 12, 72):
        if len(cl) >= n + 5:
            cur = sum(cl[-n:]) / n
            prev = sum(cl[-n - 5:-5]) / n
            d = cur - prev
            out[n] = (round(d, 2), "升" if d > 0.005 else ("降" if d < -0.005 else "平"))
        else:
            out[n] = None
    return out


def day_volume_pos(rows):
    """全日量比（当日量 ÷ 近5日均量，不含当日）+ 收盘在当日振幅中的分位。"""
    if len(rows) < 2:
        return None, None
    last = rows[-1]
    vol5 = [float(r.get("volume", r.get("volume_lots", 0))) for r in rows[-6:-1]]
    vol = float(last.get("volume", last.get("volume_lots", 0)))
    ratio = vol / (sum(vol5) / 5) if vol5 and sum(vol5) else None
    hi, lo = last["high"], last["low"]
    cpos = (last["close"] - lo) / (hi - lo) * 100 if hi > lo else 50.0
    return (round(ratio, 2) if ratio else None), round(cpos, 1)


def index_env(date, code):
    """上证指数当日涨跌（截止 date，无前视）+ 标的相对强弱；指数自身标不适用。"""
    p = META / "price-model" / "000001-daily-2010-raw.json"
    if not p.exists():
        return None
    try:
        rows = json.loads(p.read_text())["rows"]
        ix = [r for r in rows if r["date"] <= date]
        if len(ix) < 2:
            return None
        prev, cur = ix[-2], ix[-1]
        chg = (cur["close"] / prev["close"] - 1) * 100
        return {"date": cur["date"], "chg": round(chg, 2),
                "self": code in ("000001", "399001")}
    except Exception:
        return None


def trade_status(code, date, rows):
    """可交易性状态（P0 增补）：停牌/涨跌停/次新/振幅失真从日线可算；
    ST/*ST 与盘中临停无池/tick 数据 → 标未检，不臆造。返回 (徽章, 对九法价位的影响说明)。"""
    if not rows:
        return "未检（无日线）", "无数据不臆造"
    last = rows[-1]
    tags, impacts = [], []
    n = len(rows)
    if n < 500:
        tags.append("次新")
        impacts.append(f"仅{n}根<500，中枢降级/价位样本不足")
    # 涨跌停：用当日 pct 字段（若缺失则用 close vs 前收推算），阈值按板块粗分
    pct = last.get("pct")
    if pct is None and n >= 2:
        pct = (last["close"] / rows[-2]["close"] - 1) * 100
    try:
        p = float(pct)
    except (TypeError, ValueError):
        p = None
    if p is not None:
        limit = 20.0 if code.startswith(("30", "688")) else 5.0 if code.startswith("ST") else 10.0
        if p >= limit - 0.3:
            tags.append("涨停")
            impacts.append("封板：首根量比/振幅分位失真，价位阶梯失去博弈意义")
        elif p <= -limit + 0.3:
            tags.append("跌停")
            impacts.append("跌停：首根量比/振幅分位失真，价位阶梯失去博弈意义")
    # 振幅失真：当日 high==low（一字）或振幅<0.3%
    hi, lo = last.get("high"), last.get("low")
    if hi is not None and lo is not None:
        if hi == lo:
            tags.append("一字")
            impacts.append("全天无振幅，收盘分位无意义")
        else:
            amp = (hi - lo) / lo * 100
            if amp < 0.3:
                tags.append("振幅<0.3%")
                impacts.append("振幅极窄，首根方向/分位精度不足")
    # 停牌：末根日期远早于请求 date（>7 自然日）视为可能停牌
    try:
        gap_days = (datetime.strptime(date, "%Y-%m-%d") - datetime.strptime(last["date"], "%Y-%m-%d")).days
        if gap_days > 7:
            tags.append(f"疑似停牌（末根{last['date']}，距{gap_days}天）")
            impacts.append("末根非请求日，全部当日字段不可用")
    except (ValueError, KeyError):
        pass
    core = " / ".join(tags) if tags else "正常"
    badge = f"{core}（ST/*ST：未检-池内无ST标的；盘中临停：未检-无tick数据）"
    impact = "；".join(dict.fromkeys(impacts)) if impacts else "无异常，九法与价位口径可用"
    return badge, impact


def event_calendar(code, date):
    """事件日历（P1 增补，最小集）：读 events/{code}-events.csv 按日期匹配。
    库内仅有 解禁/分红/业绩/回购/公司治理/融资担保/股权激励/投资关联/H股/增减持/其他；
    财报预约日/除权日/股东大会/期指交割/宏观(CPI/PMI/LPR)/节前最后一日无数据 → 标未检。"""
    p = META / "events" / f"{code}-events.csv"
    hit = []
    if p.exists():
        try:
            for r in csv.DictReader(p.open(encoding="utf-8-sig")):
                if r.get("date") == date:
                    hit.append((r.get("category", "其他"), r.get("title", "")))
        except Exception:
            hit = []
    own = ("公告事件（date=公告日，非生效日）：" + "；".join(f"{c}：{t}" for c, t in hit[:4])) if hit else "无公告事件"
    missing = ("财报预约日/除权日/股东大会/期指交割/宏观(CPI·PMI·LPR)/节前：未检（库内无日历数据）；"
               "解禁/分红日期为公告日口径，非生效日")
    return own, missing


def invalidation_rules(center, ctype, dl, ma_lines, alignment):
    """结构失效阈值（P0 增补）：纯规则派生，零取数。返回 4 条边界字符串。"""
    zg = f2((center or {}).get("zg"))
    zd = f2((center or {}).get("zd"))
    out = [
        f"收盘跌破 ZD {zd} → 中枢下沿失效，转恶化区（ZD 变压力）" if center else "ZD 未检 → 下沿失效条件未检",
        f"收盘升破 ZG {zg} → 中枢上沿失效，转强区确认" if center else "ZG 未检 → 上沿失效条件未检",
    ]
    if dl and dl.get("res") and dl.get("sup"):
        res = dl.get("res"); sup = dl.get("sup")
        out.append(f"收盘穿越压/撑线（压 {f2(res)} / 撑 {f2(sup)}，规则口径）→ 该线失效，重画通道")
    elif dl is not None:
        out.append("当日无有效压/撑线对（规则口径缺口）→ 线失效条件未检")
    else:
        out.append("压/撑线未生成 → 线失效条件未检")
    ma5 = f2((ma_lines.get("ma5") or {}).get("value"))
    ma12 = f2((ma_lines.get("ma12") or {}).get("value"))
    out.append(f"MA5/12 排列改变（现 {alignment}，MA5 {ma5} / MA12 {ma12}）→ 势门控翻转，重判 gate")
    return out


def behavior_signal(code, date, sig, rows):
    """开盘行为信号（隔夜共识定价 + 共振/背离分级，见 opening-behavior-signal.md L1-L4）。

    无前视：gap 用当日 open/前收；c5 用前 5 交易日 gap（不含当日）；关系用 09:35 首根方向；
    同类样本率只取近 30 交易日且不含当日，仅用于标注可信度，不参与九宫格查表、不改 gate。
    """
    if not sig or not rows:
        return None
    facts = sig.get("facts") or {}
    fb = facts.get("first_bar_5min") or {}
    op = facts.get("open") or {}
    # 🚨 prev 必须取 signals.json 冻结的 prev_close（09:42 生成时=前一交易日收盘）；
    # 不能用 rows[-1]["close"]——那是当日收盘（前视），补了当日数据后会算错 gap。
    pc = facts.get("prev_close") or {}
    o, prev = op.get("value"), pc.get("value", rows[-2]["close"] if len(rows) >= 2 else None)
    fbo, fbc = fb.get("open"), fb.get("close")
    if not all(isinstance(x, (int, float)) for x in (o, prev, fbo, fbc)):
        return None
    gap = (o / prev - 1) * 100
    gap_tag = "开高" if gap > 0.3 else ("开低" if gap < -0.3 else "开平")
    fb_chg = (fbc / fbo - 1) * 100
    fb_dir = "高" if fb_chg > 0.1 else ("低" if fb_chg < -0.1 else "平")
    fb_tag = {"高": "收红", "低": "收黑", "平": "十字"}[fb_dir]

    # c5 = 前 5 交易日 gap，不含当日；rows[-1] 是当日，必须排除（否则把当日 gap 算进共识锚）
    end = len(rows) - 1 if rows[-1]["date"] == date else len(rows)
    cgaps = [(rows[i]["open"] / rows[i - 1]["close"] - 1) * 100
             for i in range(max(1, end - 5), end)]
    c5 = sum(1 for g in cgaps if g > 0.03) - sum(1 for g in cgaps if g < -0.03)
    c5_tag = ("强多" if c5 >= 3 else "偏多" if c5 > 0 else
              "强空" if c5 <= -3 else "偏空" if c5 < 0 else "中性")
    if fb_dir == "平" or c5 == 0:
        relation, grade = "未定", "C"
    elif (c5 > 0 and fb_dir == "高") or (c5 < 0 and fb_dir == "低"):
        relation = "共振"
        grade = "A" if abs(c5) >= 3 else "C"
    else:
        relation = "背离"
        grade = "A+" if abs(c5) >= 3 else "C"

    # 同类历史样本：近 30 交易日、不含当日；首根方向 vs 当日日内方向
    hit, n = 0, 0
    p = META / "quotes" / f"{code}-m5.csv"
    if p.exists() and len(rows) > 7:
        firsts = {}
        with p.open(encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                if r["dt"].endswith("09:35"):
                    firsts[r["dt"][:10]] = (float(r["open"]), float(r["close"]))
        dmap = {r["date"]: i for i, r in enumerate(rows)}
        for d, (fo, fc) in sorted(firsts.items()):
            if d == date:  # 同类样本不含当日
                continue
            i = dmap.get(d)
            if i is None or i < 6:
                continue
            chg = (fc / fo - 1) * 100
            fdir = "高" if chg > 0.1 else ("低" if chg < -0.1 else "平")
            if fdir == "平":
                continue
            gc = [(rows[j]["open"] / rows[j - 1]["close"] - 1) * 100 for j in range(i - 5, i)]
            cc = sum(1 for g in gc if g > 0.03) - sum(1 for g in gc if g < -0.03)
            if cc == 0:
                continue
            rel = "共振" if (cc > 0 and fdir == "高") or (cc < 0 and fdir == "低") else "背离"
            if rel != relation or (abs(cc) >= 3) != (abs(c5) >= 3):
                continue
            n += 1
            intra = rows[i]["close"] / rows[i]["open"] - 1
            hit += 1 if ((fdir == "高" and intra > 0) or (fdir == "低" and intra < 0)) else 0
    rate = f"{hit}/{n}={hit / n * 100:.0f}%" if n else "未检（无同类样本）"
    if n and n < 5:
        rate += "（n<5 小样本，不外推）"
    strong = "强共识" if abs(c5) >= 3 else "弱共识"
    note = ("隔夜无强共识，首根仅作状态登记，按九法原 gate 处理"
            if abs(c5) < 3 else
            ("强共识被首根打破 = 隔夜新信息，首根可信度上调（描述性，非买卖指令）"
             if relation == "背离" else "强共识被首根确认 = 惯性延续，首根可信度上调（描述性）"))
    return {"gap": gap, "gap_tag": gap_tag, "fb_chg": fb_chg, "fb_tag": fb_tag,
            "c5": c5, "c5_tag": c5_tag, "cgaps": cgaps, "relation": relation,
            "grade": grade, "strong": strong, "rate": rate, "n": n, "note": note}


def pct_of_pos(text):
    """从「中枢内 82% 分位」抽数字；其余位置返回 None。"""
    import re
    m = re.search(r"(\d+)%\s*分位", text or "")
    return int(m.group(1)) if m else None


def migration(rows, center, pos, items):
    """位置迁移：今日 vs 昨日（同一中枢、同一价位集合，仅换现价基准）。"""
    if len(rows) < 2:
        return "未检（无前一日）"
    prev_close = rows[-2]["close"]
    prev_pos, _ = center_position(prev_close, center)
    a, b = pct_of_pos(prev_pos), pct_of_pos(pos)
    if a is not None and b is not None:
        d = b - a
        pos_txt = f"中枢分位 {a}%→{b}%（{d:+d}pp）"
    else:
        pos_txt = f"结构位置 {prev_pos}→{pos}"
    above = [x for x in items if x["val"] > rows[-1]["close"]]
    below = [x for x in items if x["val"] < rows[-1]["close"]]
    p_above = [x for x in items if x["val"] > prev_close]
    p_below = [x for x in items if x["val"] < prev_close]
    na = min(above, key=lambda x: x["val"])["key"] if above else "—"
    nb = max(below, key=lambda x: x["val"])["key"] if below else "—"
    pa = min(p_above, key=lambda x: x["val"])["key"] if p_above else "—"
    pb = max(p_below, key=lambda x: x["val"])["key"] if p_below else "—"
    def tier_change(cur, prev):
        return "不变" if cur == prev else f"{prev}→{cur}"

    return f"{pos_txt}；上压 {tier_change(na, pa)}；下撑 {tier_change(nb, pb)}"


def gate_summary(rules):
    if not rules:
        return "unknown"
    gs = [r.get("gate") for r in rules]
    if all(g == "against" for g in gs):
        return "against"
    if any(g == "support" for g in gs):
        return "support"
    return "unknown"


def center_position(close, center):
    if not center:
        return "未检", "—"
    zg, zd = center["zg"], center["zd"]
    if close > zg:
        return "中枢上方", "转强区（中枢对现价构成支撑）"
    if close < zd:
        return "中枢下方", "恶化区（ZD 变压力）"
    return f"中枢内 {(close - zd) / (zg - zd) * 100:.0f}% 分位", "区间内震荡"


def build_items(close, ma, center, ctype, dl, top_anchor=None, bot_anchor=None):
    dl = dl or {}
    items = [
        {"key": "压力线", "val": dl.get("res"), "type": "压力线", "tag": "动态压制",
         "src": (f'规则口径 {dl.get("resTag", "—")} 顶 {dl.get("res_A", "—")}|{dl.get("res_C", "—")}'
                 '（valid-only·过真实端点）') if dl.get("res") else "未生成（当日无有效线对）"},
        {"key": "近端前高", "val": top_anchor["price"] if top_anchor else None, "type": "分型端点", "tag": "近端压制",
         "src": f'严格老笔端点真实high {top_anchor["date"]}' if top_anchor else "未成笔（未检）"},
        {"key": "ZG 中枢上沿", "val": center["zg"] if center else None, "type": "中枢上沿", "tag": "结构转强确认", "src": ctype},
        {"key": "MA72", "val": ma[72], "type": "均线", "tag": "九法阶段分水岭", "src": "日线MA72（不复权）"},
        {"key": "MA12", "val": ma[12], "type": "均线", "tag": "中短期均线", "src": "日线MA12（不复权）"},
        {"key": "MA5", "val": ma[5], "type": "均线", "tag": "短期均线", "src": "日线MA5（不复权）"},
        {"key": "支撑线", "val": dl.get("sup"), "type": "支撑线", "tag": "动态支撑",
         "src": (f'规则口径 {dl.get("supTag", "—")} 底 {dl.get("sup_A", "—")}|{dl.get("sup_C", "—")}'
                 '（valid-only·过真实端点）') if dl.get("sup") else "未生成（当日无有效线对）"},
        {"key": "近端前低", "val": bot_anchor["price"] if bot_anchor else None, "type": "分型端点", "tag": "近端支撑",
         "src": f'严格老笔端点真实low {bot_anchor["date"]}' if bot_anchor else "未成笔（未检）"},
        {"key": "ZD 中枢下沿", "val": center["zd"] if center else None, "type": "中枢下沿", "tag": "结构恶化确认", "src": ctype},
    ]
    items = [x for x in items if x["val"] is not None]
    for x in items:
        x["pct"] = (x["val"] / close - 1) * 100
    items.sort(key=lambda x: -x["val"])
    above = [x for x in items if x["val"] > close]
    below = [x for x in items if x["val"] < close]
    near_above = min(above, key=lambda x: x["val"]) if above else None
    near_below = max(below, key=lambda x: x["val"]) if below else None
    return items, near_above, near_below


def vs_baseline_block(code):
    """相对基准 600309 的多维对比块（SRC-20261206-BETTERTHAN-001）。

    🚨 只对「比基准更好」筛选候选渲染；非候选标的返回空串 ⇒ 对 600309 及历史页零影响。
    数据全部从 ranking.json 动态读，禁止硬编码标的数字。口径边界：
      - 兼容对象 = 库内 128 主表，字段来自 ranking.json；卫星化学/盐湖股份不在库内主表，
        其对比数据来自全A选出（腾讯自选股 2026-12-04），另走 note 说明，禁混为一谈。
      - 只登记「单维/双维超越」这一事实，非全面超越；估值/成长/技术/风险各自独立，
        不合成总分、不产买点（R1/R5/R6.3）。
    """
    CAND = {
        "000333": "B纯技术面∩C风险调整(唯一交集)", "000400": "B纯技术面",
        "002594": "C风险调整后", "300007": "B纯技术面", "300433": "C风险调整后",
        "300760": "B纯技术面", "688019": "B纯技术面", "688981": "C风险调整后",
        "002648": "全A双门槛(更便宜+增速更高+评分超越)", "000792": "全A双门槛(更便宜+增速更高+评分超越)",
    }
    if code not in CAND:
        return []
    rp = META / "stock-composite-rank" / "ranking.json"
    if not rp.exists():
        return []
    try:
        rows = json.loads(rp.read_text())["main"]
    except Exception:
        return []
    base = next((r for r in rows if r["code"] == "600309"), None)
    cur = next((r for r in rows if r["code"] == code), None)
    O = ["<a id=\"vs-baseline\"></a>", "", "## 相对 600309 万华化学基准（B档收录背景）",
         "", f"> [!NOTE] 本标的入选原因：**{CAND[code]}**，是**单维/双维**筛选候选，"
         "**非全面超越基准**。以下事实各自独立、不合成总分、不产买点（R1/R5/R6.3）。", ""]
    if base and cur:
        def cell(v, fmt="{:g}"):
            return fmt.format(v) if isinstance(v, (int, float)) else "未检"
        O += ["数据口径：库内 128 主表 `04-meta/stock-composite-rank/ranking.json`（与基准同源可比）。", "",
              "| 维度 | 本标的 | 600309 基准 | 相对基准 |", "|---|---:|---:|---|",
              f"| 归母增速% | {cell(cur.get('growth'))} | {cell(base.get('growth'))} | "
              f"{'超越' if (cur.get('growth') or -999) > base['growth'] else '不及'} |",
              f"| PEG | {cell(cur.get('peg'))} | {cell(base.get('peg'))} | "
              f"{'更低' if isinstance(cur.get('peg'), (int, float)) and cur['peg'] < base['peg'] else '更高/未检'} |",
              f"| PE3y分位% | {cell(cur.get('pe3_pct'))} | {cell(base.get('pe3_pct'))} | "
              f"{'更低' if (cur.get('pe3_pct') or 999) < base['pe3_pct'] else '更高'} |",
              f"| 九法分 | {cell(cur.get('jf_score'))} | {cell(base.get('jf_score'))} | "
              f"{'超越' if (cur.get('jf_score') or -9) > base['jf_score'] else '不及'} |",
              f"| 缠论分 | {cell(cur.get('ch_score'))} | {cell(base.get('ch_score'))} | "
              f"{'超越' if (cur.get('ch_score') or -9) > base['ch_score'] else '不及'} |",
              f"| 名次和(越小越好) | {cell(cur.get('sum_rank'))} | {cell(base.get('sum_rank'))} | "
              f"{'更优' if (cur.get('sum_rank') or 999) < base['sum_rank'] else '更差'} |",
              f"| 风险等级 | {cur.get('risk_level', '未检')} | {base.get('risk_level', '未检')} | 等级只读，不加权 |",
              f"| 风格标签 | {cur.get('style', '未检')} | {base.get('style', '未检')} | 风格不同≠优劣 |",
              ""]
    else:
        # 全A口径：只从落盘 JSON 动态读本标的值，禁止硬编码；缺文件/缺记录标「未检」不臆造
        ap = META / "screen" / "all-a-baseline-600309.json"
        a = json.loads(ap.read_text()) if ap.exists() else None
        b = (a or {}).get("benchmark", {})
        cand = next((c for c in (a or {}).get("candidates", []) if c.get("code") == code), None)
        O += ["🔄 本标的不在库内 128 主表，与基准的对比来自**全A筛选口径**（腾讯自选股 `data_quote`/`data_score`，"
              "截至 2026-12-04），**字段与库内九法分/缠论分/回测不同源，禁直接横比**。",
              f"数据源：`04-meta/screen/all-a-baseline-600309.json`（{(a or {}).get('source', '未落盘→全部未检')}）。", ""]
        if cand and b:
            def cmp_row(label, key, higher_better=True, good="超越", bad="不及"):
                cv, bv = cand.get(key), b.get(key)
                if not isinstance(cv, (int, float)) or not isinstance(bv, (int, float)):
                    return f"| {label} | 未检 | {bv} | 未检 |"
                better = cv > bv if higher_better else cv < bv
                return f"| {label} | {cv} | {bv} | {good if better else bad} |"
            O += ["| 维度 | 本标的 | 600309 基准 | 相对基准 |", "|---|---:|---:|---|",
                  cmp_row("归母增速%", "growth", True),
                  cmp_row("PE_TTM", "pe_ttm", False, "更便宜", "更贵"),
                  cmp_row("CompScore", "CompScore", True),
                  cmp_row("FunmScore", "FunmScore", True),
                  cmp_row("RiskScore(风险)", "RiskScore", True),
                  cmp_row("TecScore", "TecScore", True),
                  cmp_row("CapScore", "CapScore", True), ""]
        else:
            O += ["| 维度 | 本标的 | 600309 基准 | 相对基准 |", "|---|---:|---:|---|",
                  "| 全维度 | 未检（落盘文件缺本标的记录） | 见基准 | 未检，不臆造 |", ""]
    O += ["> 注：两标均为强周期股，与万华非同类可比。排序仅回答「谁值得研究」，不产买点；"
          "定档级数字禁跨标的搬（切标必重跑全链）。不构成投资建议。", ""]
    return O


def render(code, name, date, sig, rows, src, center, ctype, nseg, dl, chan, bt, built_at,
           combo=None, cfg=None):
    L = []
    A = L.append
    close = rows[-1]["close"] if rows else None
    close_date = rows[-1]["date"] if rows else "—"
    cl = [r["close"] for r in rows]
    ma = {n: (round(sum(cl[-n:]) / n, 2) if len(cl) >= n else None) for n in (5, 12, 72)}
    top_anchor, bot_anchor = recent_anchors(rows) if rows else (None, None)
    items, near_above, near_below = (build_items(close, ma, center, ctype, dl, top_anchor, bot_anchor)
                                     if close else ([], None, None))
    pos, pos_meaning = center_position(close, center) if close else ("未检", "—")
    slopes = ma_slopes(cl) if cl else {}
    full_ratio, close_pos = day_volume_pos(rows) if rows else (None, None)
    idx = index_env(date, code)
    mig = migration(rows, center, pos, items) if close else "未检（无日线）"
    beh = behavior_signal(code, date, sig, rows)
    # 三样增补（2026-12-04 审阅）：可交易性 / 结构失效阈值 / 事件日历
    tstat, timpact = trade_status(code, date, rows)
    ev_own, ev_missing = event_calendar(code, date)
    ma_s_early = (sig or {}).get("ma_structure") or {}
    invalids = invalidation_rules(center, ctype, dl, ma_s_early.get("lines") or {},
                                  (ma_s_early.get("alignment") or {}).get("tag", "未检"))

    # ---- 九法字段 ----
    facts = (sig or {}).get("facts") or {}
    pat = (sig or {}).get("pattern") or {}
    ma_s = (sig or {}).get("ma_structure") or {}
    ma_lines = ma_s.get("lines") or {}
    fb = facts.get("first_bar_5min") or {}
    rules = (sig or {}).get("matched_rules") or []
    alignment = (ma_s.get("alignment") or {}).get("tag", "未检")
    gate = gate_summary(rules)
    sig_date = (sig or {}).get("date", "—")
    intraday = (sig or {}).get("intraday") or None
    is_intra = bool(intraday and intraday.get("on"))
    if not sig:
        verdict = "数据不足未检"
    elif is_intra:
        _inf = (sig or {}).get("inferred") or {}
        verdict = ((f"盘中 {intraday.get('as_of', '—')} · 九法推算：{_inf['verdict']}"
                    f"（收盘口径待盘后回填）") if _inf.get("verdict") else
                   (f"盘中 {intraday.get('as_of', '—')} 未收盘 → 速查表不适用"
                    f"（首根{fb.get('direction', '—')}、{fb.get('volume_tag', '—')}；收盘口径待盘后回填）"))
    elif not rules:
        verdict = "九宫格未命中规则，不套用"
    elif gate == "against":
        verdict = "势门控否决，不产入场/卖出窗口"
    elif gate == "support":
        verdict = "规则命中且势不否决，待双闸门确认"
    else:
        verdict = "势向未定（unknown），待人工确认"
    ratio = fb.get("volume_vs_5d_avg_ratio")
    ratio_txt = f2(ratio) + "x" if isinstance(ratio, (int, float)) else "—"
    fb_h, fb_l = first_bar_high_low(code, fb.get("dt"))
    fb_o, fb_c = fb.get("open"), fb.get("close")
    if isinstance(fb_o, (int, float)) and isinstance(fb_c, (int, float)):
        chg = (fb_c / fb_o - 1) * 100
        fb_dir = "十字" if abs(chg) < 0.1 else ("收红" if chg > 0 else "收黑")
    else:
        fb_dir = fb.get("direction") or "—"

    # ---- 数据完整性 ----
    has_daily = bool(rows)
    has_m5 = bool(fb)
    has_center = bool(center)
    has_line = bool(dl and dl.get("res") and dl.get("sup"))
    gaps = sum(not x for x in (has_daily, has_m5, has_center, has_line))
    completeness = "全" if gaps == 0 else f"缺口{gaps}项"
    dc = (f'日线{"有" if has_daily else "无"} · 5min{"有" if has_m5 else "无"} · '
          f'中枢{"有" if has_center else "无"} · 趋势线{"有" if has_line else "无"}')
    cmd = f'python3 scripts/build_daily_analysis.py {code} --date {date} --name {name}'

    # ---- frontmatter ----
    A("---")
    A(f'title: "{name}({code}) 单日分析 {date}"')
    A(f'aliases: ["{code}-daily-analysis-{date}"]')
    A(f'tags: [invest:daily-analysis, qk:daily, code:{code}]')
    A(f'created: {date}')
    A(f'updated: {date}')
    A('status: generated')
    A('type: daily-analysis')
    A(f'standard: PL-DAILY-001 + 增补2类近端锚点')
    A(f'data_completeness: "{dc}"')
    A("cssclasses: [sticky-table]")
    A("---")
    A("")
    A(f'# {name}({code}) 单日分析 | {date}')
    A("")
    A("> [!NOTE] 时点：九法开盘=09:35首根；价位地图=当日收盘；势=T-1日线MA；现价基准=日线末根收盘；复权：收益hfq，价位地图用不复权收盘（指数无复权）。")
    if is_intra:
        A(f"> [!WARNING] 盘中快照 {intraday.get('as_of', '—')}：当日**未收盘**，收盘口径字段一律取最近已收盘日 "
          f"{close_date}；速查表（需全天收盘）本日不套用。")
    A(f'> 数据完整性：{completeness} ｜ 交易状态：`{tstat}` ｜ 生成：`{cmd}` ｜ 更新：{built_at}')
    A(f'> 今日日历：{ev_own}（{ev_missing}）')
    A("> [!WARNING] 本页只登记结构事实，不判买卖点、不给操作位，不构成买卖建议（R1/R5/R6）。本页不回答：买不买、卖不卖、仓位、目标价、止损位。")
    A("")
    A("**锚点**：[①九法](#s1) · [②价位](#s2) · [③缠论](#s3) · [④趋势线](#s4) · [④b背景](#s4b) · [⑤闸门](#s5) · [⑥纪律](#s6) · [数据缺口](#data-gap)")
    A("")

    # ---- 一眼区 ----
    A("## 一眼区（摘要不替代六板块，不合成总分；每列仅 3–4 个决策入口字段，明细下沉）")
    A("")
    A("| ① 九法开盘 | ② 结构位置 | ③ 贴身价位 | ⑤ 闸门三灯（并列） |")
    A("|---|---|---|---|")
    # P1-1：一眼区只保留决策入口；首根量比下沉①A，全日量比/分位下沉①B，迁移下沉②，指数下沉⑤
    c1 = (f'九宫格：{pat.get("grid", "—")}；gate：`{gate}`；结论：{verdict}')
    _c2_px = ((f'现价 {f2(intraday.get("price"))}（盘中 {intraday.get("as_of")} 未收盘）'
               f'；收盘基准 {f2(close)}（{close_date}）')
              if is_intra and isinstance(intraday.get("price"), (int, float))
              else f'现价 {f2(close)}')
    _c2_pos = pos
    if is_intra and center and isinstance(intraday.get("price"), (int, float)) and center.get("zg") != center.get("zd"):
        _ipb = (intraday["price"] - center["zd"]) / (center["zg"] - center["zd"]) * 100
        _c2_pos = f'盘中 {_ipb:.0f}% 分位 / 收盘基准 {pos}'
    c2 = (f'{_c2_px}；ZG {f2(center["zg"]) if center else "—"} / ZD {f2(center["zd"]) if center else "—"}；'
          f'位置：{_c2_pos} + 口径：{ctype if center else "未检"}')
    _base_px = (intraday.get("price")
                if is_intra and isinstance(intraday.get("price"), (int, float)) else close)
    _b_tag = "（盘中基准）" if _base_px != close else ""
    c3 = (f'上压{_b_tag}：{f2(near_above["val"]) if near_above else "—"}'
          f'（{(_base_px / near_above["val"] - 1) * 100:+.2f}%）'
          if near_above and _base_px else '上压：—（无上方档）')
    c3 += ('；' if near_above else '') + (
        f'下撑{_b_tag}：{f2(near_below["val"]) if near_below else "—"}'
        f'（{(_base_px / near_below["val"] - 1) * 100:+.2f}%）'
        if near_below and _base_px else '下撑：—（无下方档）')
    if idx:
        idx_txt = (f'上证 {idx["chg"]:+.2f}%（{idx["date"]}）' if not idx["self"]
                   else f'上证 {idx["chg"]:+.2f}%（自身即基准）')
        own_chg = ((rows[-1]["close"] / rows[-2]["close"] - 1) * 100) if len(rows) >= 2 else None
        rel_txt = (f'；相对 {own_chg - idx["chg"]:+.2f}pp' if own_chg is not None and not idx["self"]
                   else '；相对强弱不适用')
    else:
        idx_txt, rel_txt = '上证：未检', ''
    _inf_c4 = (sig or {}).get("inferred") or {}
    if is_intra:
        _qk_light = (f"推算·{_inf_c4.get('bias', '—')}（势否决）"
                     if "不产方向结论" in str(_inf_c4.get("verdict")) else
                     (f"推算·{_inf_c4.get('bias', '—')}" if _inf_c4.get("bias") else "未检"))
    else:
        _qk_light = "否决" if gate == "against" else ("支持" if gate == "support" else "未知")
    c4 = (f'三灯：价值 人工未确认 · 阶段 未知（待人确认） · '
          f'九法 {_qk_light}；窗口：不生成')
    A(f'| {c1} | {c2} | {c3} | {c4} |')
    A("")
    A("> 下沉去向：首根量比→①A；全日量比/收盘分位/MA 斜率→①B；位置迁移→②表下；指数环境与相对强弱→⑤阶段闸门「依据」列。一眼区不放收盘口径字段。")
    A("")
    A("### 今日核对清单（非操作建议）")
    A("")
    for chk in ("九法四要素齐全，势用 **T-1** 均线；①A 与 ①B 字段未混用同一时点",
                "全日量比/收盘分位/MA 斜率（**收盘口径**）已登记在 ①B，标注「不参与查表、不改 gate」",
                "开盘行为标注（gap/c5/共振背离/分级/同类样本 n）已登记，未当方向预测",
                "命中规则已打 `gate`，未出现“空头票命中需上涨格局规则”",
                "标准 8 类 + 近端前高/前低 = **10 类**价位高→低排序，现价单列，每档有相对现价 % 和贴身度",
                "ZG/ZD 口径与降级标注可追溯；近端锚点标真实 high/low 口径（增补档）",
                "现价 vs 中枢位置、位置迁移（今日 vs 昨日）已判定",
                "④ 压/撑线为**规则口径**（valid-only + 出生最近 + 过真实端点），两条线各标自己的端点日期段，未用回测决策层线顶替",
                "④ 当日无有效线对已标「缺口」，未拿决策层线兜底；端点价按**合成K线** h/l 说明，未当成日K影线尖",
                "一眼区每列 ≤4 字段；双闸门三块并列，无加权总分，AI 未自行判价值通过；指数环境与相对强弱在⑤登记",
                '④b 与当日字段物理隔离、标“非当日信号”，口径不同源已注明',
                '④b 双层口径已登记（执行=趋势线单系统 / 日操作参考=W3），W3 为参考层不与④执行层互挂绩效',
                '④b 选线机制（tight/widthgap）已登记；四格交叉对照与主档不同源、绩效未挂④线价，明细未搬进本页',
                "交易状态已标注（正常/涨跌停/停牌/次新/一字/振幅失真），异常状态已说明对九法与价位的影响",
                "结构失效阈值已登记（跌破ZD / 升破ZG / 压撑线收盘穿越 / MA排列翻转），非盘中信号",
                "今日日历已登记（解禁/分红/业绩等库内有值；宏观/交割/预约日等标未检），无事件标“无”",
                "数据缺口/未检项已列明"):
        A(f'- [ ] {chk}')
    A("")
    A("---")
    A("")

    # ---- ① 九法开盘 ----
    A('<a id="s1"></a>')
    A("")
    A("## ① 九法开盘（价 × 向 × 量 × 势）")
    A("")
    A("### ①A 开盘判读（09:35 首根；势：T-1 日线 MA5/12/72）")
    A("")
    A("> 本子表只放 09:35 可观测字段 + T-1 均线门控。`gate` 只看这里的 T-1 均线；收盘口径字段一律放 ①B。")
    A("")
    A("| 字段 | 值 |")
    A("|---|---|")
    A(f'| **可交易性** | `{tstat}`；影响：{timpact} |')
    if is_intra:
        _pv = (facts.get("prev_close") or {}).get("value")
        _cur = intraday.get("price")
        _chg = (f"{(_cur / _pv - 1) * 100:+.2f}%"
                if isinstance(_pv, (int, float)) and isinstance(_cur, (int, float)) and _pv else "—")
        A(f'| **盘中快照时点** | {intraday.get("as_of", "—")} · 现价 {f2(_cur)}（vs 前收 {_chg}）'
          f' · **当日未收盘** ⇒ 收盘口径字段一律看 ①B 的最近已收盘日 |')
    if sig:
        gap = facts.get("open", {}).get("gap_vs_prev_close_pct")
        gap_txt = f"{gap:+.2f}%" if isinstance(gap, (int, float)) else "—"
        # 🚨 ①A 只放 09:35 可观测项：开盘价 + 首根 OHLC；全天 high/low/close 是收盘口径，
        # 归 ①B，不得混入开盘判读（时点铁律 PL-DAILY-001）。
        A(f'| 开盘价 | {f2(facts.get("open", {}).get("value"))} |')
        A(f'| gap% | {gap_txt} → {facts.get("open", {}).get("position", "—")} |')
        A(f'| 首根 5min OHLCV | {f2(fb_o)}/{f2(fb_h)}/{f2(fb_l)}/{f2(fb_c)}/{fb.get("volume_lots", "—")} |')
        A(f'| 首根量比 | {ratio_txt}（首根量 ÷ 近5日首根均量，不含当日）→ {fb.get("volume_tag", "—")} |')
        A(f'| 首根方向 | {fb_dir}（\\|chg\\|<0.1% 十字） |')
        A(f'| 九宫格名 | {pat.get("grid", "—")} |')
        _inf = (sig or {}).get("inferred") or {}
        if is_intra and _inf.get("branches"):
            # 盘中：九法本义 = 用首根 5min 推算全天 ⇒ 先定分支，再落表过势门控
            _seg = []
            for _b in _inf["branches"]:
                if not _b["rules"]:
                    _seg.append(f"{_b['role']} 若{_b['assumed_close']} → 表内无条目")
                    continue
                _seg.append(
                    f"{_b['role']} 若{_b['assumed_close']} → " + "、".join(
                        f"「{_r['result']}」需 {_r['need'] or '无前提'} ⇒ `{_r['gate']}`"
                        for _r in _b["rules"]))
            A(f'| **九法推算（首根→全天分支）** | {"；".join(_seg)} |')
            A(f'| 推算判读 | **{_inf["verdict"]}**；表结构以「全天收盘」为条件 ⇒ 本行为推演，非收盘确认 |')
            _of = _open_fill_line(code, facts)
            if _of:
                A(_of)
        rules_txt = ("盘后落表（当日收盘后重跑 signals 即出表内条目；盘中不预填，避免拿实时价当收盘结论）"
                     if is_intra else
                     ("；".join(f'{r.get("result", "—")}；`need:` {r.get("need") or "无"}' for r in rules)
                      if rules else "未命中（该组合不在速查表内）"))
        A(f'| 命中规则 | {rules_txt} |')
        ma_txt = "/".join(f2((ma_lines.get(k) or {}).get("value")) for k in ("ma5", "ma12", "ma72"))
        A(f'| T-1 MA5/12/72 | {ma_txt} → {alignment} |')
        A(f'| gate | `{gate}` |')
        A(f'| 一句话结论 | {verdict} |')
        A("")
        if beh:
            o_val = facts.get("open", {}).get("value")
            prev_val = (facts.get("prev_close") or {}).get("value")  # 🚨 冻结前收，非当日收盘
            A('**开盘行为信号标注（派生；不参与九宫格查表、不改 gate、不给买卖指令）**')
            A("")
            A("| 字段 | 值 |")
            A("|---|---|")
            A(f'| 隔夜段 gap | {beh["gap"]:+.2f}% → {beh["gap_tag"]}（开 {f2(o_val)} / 前收 {f2(prev_val)}） |')
            A(f'| 日内首根 | {beh["fb_tag"]} {beh["fb_chg"]:+.2f}%（{f2(fb_o)}→{f2(fb_c)}） |')
            cg = " / ".join(f"{x:+.2f}" for x in beh["cgaps"])
            A(f'| 共识锚 c5（前5交易日） | {beh["c5"]:+d}（{beh["c5_tag"]}；{cg}） |')
            A(f'| 关系分级 | {beh["strong"]}·{beh["relation"]} → **{beh["grade"]} 级**'
              f'（共振/背离 = 首根方向 vs c5 符号；十字/中性记未定） |')
            A(f'| 同类样本率（近30交易日，不含当日） | {beh["rate"]}（首根方向 vs 当日日内方向） |')
            A(f'| 隔夜定性 | {beh["note"]} |')
            A("")
            A('> [!warning] 分级为**描述性可信度**，不是方向预测、不是买卖信号；n 与样本窗口随页登记，禁止把小样本 100% 外推（见 '
              '[[wiki/06-invest/11-qiankun/01-concepts/opening-behavior-signal|开盘行为信号 §三]]）。')
        else:
            A('**开盘行为信号标注**：未检（无 signals.json 或缺前收/首根 OHLC），不臆造。')
        A("")
        A(f'> 信号源：`qiankun-signals/{code}-signals.json`（{sig_date}）；首根 {fb.get("dt", "—")}。')
    else:
        A(f'| 全部字段 | 数据不足：`qiankun-signals/{code}-signals.json` 不存在 → 先跑 '
          f'`python3 scripts/build_qiankun_signals.py {code}`。**未检，不臆造**。 |')
    A("")
    # ①B 盘后回填：收盘口径，与 ①A 的 09:35/T-1 时点物理隔离
    A(f"### ①B 盘后回填（最近已收盘日 {close_date} 收盘；仅描述，不参与查表、不改 gate）")
    A("")
    A("> 本子表为**收盘后回填**，不参与九宫格查表、不改 `gate`；势门控只看 ①A 的 T-1 均线。")
    if is_intra:
        A(f"> ⚠️ 当日未收盘（{intraday.get('as_of', '—')} 运行时点）⇒ 本节取**最近已收盘交易日 "
          f"{close_date}** 的完整收盘口径，**不用当日盘中实时价**，避免把盘中当真收盘。")
    A("")
    A("| 字段 | 值 |")
    A("|---|---|")
    # 盘中：①B 必须落到「最近已收盘日」（rows 末根），否则会把实时价当收盘；
    # 非盘中：仍用 signals 冻结的当日 facts（与旧行为逐字一致，零回归）。
    if is_intra:
        _last = rows[-1] if rows else None
        day_ohlc = (f'{f2(_last["open"])} / {f2(_last["high"])} / {f2(_last["low"])} / {f2(_last["close"])}'
                    if _last else '未检')
    else:
        day_ohlc = (f'{f2(facts.get("open", {}).get("value"))} / {f2(facts.get("high"))} / '
                    f'{f2(facts.get("low"))} / {f2(facts.get("close", {}).get("value"))}') if sig else '未检'
    A(f'| 全天 开/高/低/收（收盘口径） | {day_ohlc} |')
    A(f'| 全日量比（vs 近5日均量，不含当日） | '
      f'{f"{full_ratio:.2f}x" if full_ratio else "未检"} '
      f'（{"放量" if full_ratio and full_ratio >= 1.5 else ("缩量" if full_ratio and full_ratio < 0.8 else ("微增" if full_ratio else "未检"))}） |')
    A(f'| 收盘在当日振幅分位 | {f"{close_pos:.0f}%" if close_pos is not None else "未检"}'
      f'（(收-低)/(高-低)；上沿>70% / 中枢30~70% / 下沿<30%） |')
    slope_txt = " / ".join(
        f'MA{n} {d:+.2f}{tag}' if slopes.get(n) else f'MA{n} 未检' for n, (d, tag) in
        [(n, slopes.get(n) or (0, "")) for n in (5, 12, 72)])
    A(f'| MA 5/12/72 斜率（**收盘口径，仅描述，不参与 gate**，当日MA减5日前MA） | {slope_txt} |')
    A("")
    A("---")
    A("")

    # ---- ② 关键价位排序 ----
    A('<a id="s2"></a>')
    A("")
    A("## ② 关键价位排序（标准 8 类 + 近端前高/前低 = 10 类，高 → 低）")
    A("")
    A(f'**现价基准：{f2(close)}（{close_date} 收盘）**' if close else '**现价基准：—（无日线）**')
    A("")
    if close:
        A("| 顺序 | 档位 | 价位 | 类型 | 相对现价% | 贴身度 | 口径/来源 | 备注 |")
        A("|---:|---|---:|---|---:|---|---|---|")
        ins = next((i for i, x in enumerate(items) if x["val"] < close), len(items))
        for i, x in enumerate(items):
            if i == ins:
                A(f'| — | **现价** | **{close:.2f}** | 基准 | 0.00% | — | 日线末根收盘 | 分隔行 |')
            star = " ★" if "中枢" in x["key"] else ""
            A(f'| {i + 1} | {x["key"]}{star} | {x["val"]:.2f} | {x["type"]} | {x["pct"]:+.2f}% | '
              f'{anchor(x["pct"])} | {esc(x["src"])} | — |')
        if ins == len(items):
            A(f'| — | **现价** | **{close:.2f}** | 基准 | 0.00% | — | 日线末根收盘 | 分隔行 |')
        A("")
        A(f'**现价 vs 中枢**：{pos}（ZD {f2(center["zd"]) if center else "—"} / '
          f'ZG {f2(center["zg"]) if center else "—"}）—— {pos_meaning}。')
        A("")
        cw = (f'{center["start_date"]}～{center["end_date"]}，{nseg} 段/笔，宽 {center["width_pct"]}%'
              if center else "—")
        A(f'**ZG/ZD 口径**：{ctype if center else "未检"}；窗口 {cw}；'
          f'{"级别不足已降级标注" if center and "降级" in ctype else "口径已标"}。')
        A("")
        top_txt = f'{top_anchor["price"]:.2f}（{top_anchor["date"]}）' if top_anchor else '未成笔/未检'
        bot_txt = f'{bot_anchor["price"]:.2f}（{bot_anchor["date"]}）' if bot_anchor else '未成笔/未检'
        A(f'**近端前高/前低口径（增补档，非标准 8 类）**：严格老笔末笔两端、分型价用真实 high/low '
          f'（与 highlow-anchors 端点价 open/close 不同源）；前高 {top_txt} ／ 前低 {bot_txt}。')
        A("")
        A(f'**位置迁移（今日 vs 昨日）**：{mig}。')
        A("")
        A('**结构失效阈值（P0 增补；收盘确认后才生效，非盘中信号）**：')
        for i, rule in enumerate(invalids, 1):
            A(f'{i}. {rule}')
        A("")
        A('> 贴身度分档：贴身 <1% / 近端 1~3% / 中距 3~8% / 远端 >8%。')
        # ②b 盘中时点对照（仅未收盘时出现）：换基准后档位关系整体平移，必须单列，
        # 不能拿盘中价往「收盘基准」的相对%里塞（那是两个时点混用）。
        _ip = intraday.get("price") if is_intra else None
        if isinstance(_ip, (int, float)) and items:
            _above = sorted((x for x in items if x["val"] > _ip), key=lambda y: y["val"])
            _below = sorted((x for x in items if x["val"] < _ip), key=lambda y: -y["val"])
            A("")
            A(f'**②b 盘中时点对照（{intraday.get("as_of", "—")} 现价 {_ip:.2f}，未收盘；仅位置算术，非确认信号）**')
            A("")
            A(f'- 盘中现价 {_ip:.2f}，相对 {close_date} 收盘 {close:.2f}：{(_ip / close - 1) * 100:+.2f}%。')
            if _above:
                x = _above[0]
                A(f'- 最近上档 **{x["key"]} {x["val"]:.2f}**（盘中相对 {(_ip / x["val"] - 1) * 100:+.2f}%，'
                  f'{anchor((_ip / x["val"] - 1) * 100)}）。')
            if _below:
                x = _below[0]
                A(f'- 最近下档 **{x["key"]} {x["val"]:.2f}**（盘中相对 {(_ip / x["val"] - 1) * 100:+.2f}%，'
                  f'{anchor((_ip / x["val"] - 1) * 100)}）。')
            _crossed = [x for x in items if min(close, _ip) < x["val"] <= max(close, _ip)]
            A('- 盘中穿越档位：' + (
                "；".join(f'{x["key"]} {x["val"]:.2f}' for x in _crossed) if _crossed
                else "无（最近已收盘日至今未跨过任何登记档位）") + '。')
            if _above and _below and _above[0]["val"] / _below[0]["val"] - 1 > 0.05:
                _u, _d = _above[0], _below[0]
                A(f'- ⚠️ **空档区**：{_d["val"]:.2f}～{_u["val"]:.2f} 之间无任何登记档位'
                  f'（宽 {(_u["val"] / _d["val"] - 1) * 100:.2f}%），盘中现价正落在其中 ⇒ '
                  f'下方到 {_d["key"]} {_d["val"]:.2f} 之前**无中间结构参照**。')
    else:
        A("数据不足：无日线。未检，不臆造。")
    A("")
    A("---")
    A("")

    # ---- ③ 缠论结构 ----
    A('<a id="s3"></a>')
    A("")
    A("## ③ 缠论结构位置（只登记事实）")
    A("")
    A("| 字段 | 值 |")
    A("|---|---|")
    if chan:
        mv = chan.get("movement")
        segs = chan.get("segments") or []
        sc = chan.get("segment_centers") or []
        mtype = mv.get("type") if isinstance(mv, dict) else None
        A(f'| 走势类型 | {mtype if mtype else "未分类（`chan-structure` 无 movement 字段；按线段中枢数 " + str(len(sc)) + " 登记，不臆造盘整/趋势）"}'
          f'（中枢数量与相对位置：{len(sc)} 个线段中枢） |')
        A(f'| 线段完成情况 | {len(segs)} 段；末段 {segs[-1]["start_date"]}～{segs[-1]["end_date"]}'
          f'（{segs[-1]["direction"]}，{segs[-1].get("stroke_count", "—")}笔） |' if segs else '| 线段完成情况 | 无 |')
        A('| ABC 构件链 | 未检（脚本未产出 ABC 字段，不臆造） |')
        A(f'| 中枢分位 | {pos} |')
        A(f'| 数据来源 | `chan-structure/{code}-chan.json` |')
        A(f'| 级别/降级 | {ctype if center else "未检"} |')
        A('| 未检项 | 背驰候选需人工看图（R5） |')
        if sc and center:
            A("")
            A('> [!note] ②板块 ZG/ZD 为近 ' + str(WINDOW) + ' 根现算；此处 '
              + "；".join(f'{c["zd"]}–{c["zg"]}（{c["start_date"]}～{c["end_date"]}）' for c in sc[-2:])
              + ' 为 chan.json 归档窗口，窗口不同数值有差异属正常，不混用。')
    else:
        A(f'| 全部字段 | 未检：`04-meta/chan-structure/{code}-chan.json` 不存在；'
          f'②板块已用近 {WINDOW} 根现算中枢作结构定位，不重复臆造背驰 |')
    A("")
    A("> R5：不做级别递归、不判买卖点、不预测背驰。")
    A("")
    A("---")
    A("")

    # ---- ④ 趋势线通道 ----
    A('<a id="s4"></a>')
    A("")
    A("## ④ 趋势线通道（可选）")
    A("")
    A('> [!warning] 本板块的线是**规则可读层**（PL-CHWIDTH-001）：压线只取顶点、撑线只取底点、'
      '两条线各自过自己的真实端点、只用包络有效线、出生最近优先。'
      '🚨 它**不是**回测用的「决策层」线（全池、不校验包络、只求最贴价格）——'
      '两者选线规则不同，绩效数字不可挂到本板块线价（R5/R6）。')
    A("")
    A("| 字段 | 值 |")
    A("|---|---|")
    if dl and dl.get("res") and dl.get("sup"):
        width = (dl["res"] - dl["sup"]) / close * 100
        cpos = (close - dl["sup"]) / (dl["res"] - dl["sup"]) * 100 if dl["res"] > dl["sup"] else 0
        auto = VIEWS / f"{code}-rolling-trendline-auto.html"
        info = dl.get("info") or {}
        A(f'| 当前压力线价 | {dl["res"]:.2f}（`{esc(dl.get("resTag", "—"))}`） |')
        A(f'| 当前支撑线价 | {dl["sup"]:.2f}（`{esc(dl.get("supTag", "—"))}`） |')
        A(f'| 压线端点段 | 顶 `{esc(dl.get("res_A", "—"))}\\|{esc(dl.get("res_C", "—"))}`'
          f'（skip={dl.get("resSkip", "—")}，过两端点） |')
        A(f'| 撑线端点段 | 底 `{esc(dl.get("sup_A", "—"))}\\|{esc(dl.get("sup_C", "—"))}`'
          f'（skip={dl.get("supSkip", "—")}，过两端点） |')
        A(f'| 通道位置% | {cpos:.1f}%（现价在压/撑之间） |')
        A(f'| 通道宽度 | {dl["res"] - dl["sup"]:.2f} 元 ／ 相对 {width:.2f}%（(U−L)/mid） |')
        A(f'| 宽度变化 dW/dt | {dl.get("dw", "—")} 元/日 → **{dl.get("shape", "—")}**'
          + (f'；t*（宽度归零的条件外推）= {dl.get("tstar")} 交易日，**非时间预测**'
             if dl.get("tstar") else '；扩张/平行 ⇒ 无归零点') + ' |')
        if dl.get("resNear") or dl.get("supNear"):
            A(f'| 贴身档（同池最贴，非通道） | 压 {dl.get("resNear", "—")}'
              f'（`{esc(str(dl.get("resNearTag") or "—"))}`） ／ 撑 {dl.get("supNear", "—")}'
              f'（`{esc(str(dl.get("supNearTag") or "—"))}`）——「出生最近」优先会让当前通道可能离价较远，'
              '头顶/脚下的最近一根线看这一行 |')
        A(f'| 有效线对缺口 | 2012 年起覆盖 {info.get("covered12", "—")}/{info.get("days12", "—")} 交易日；当日**有效**'
          f'（规则层候选 {info.get("poolCalc", "—")} 条 / 包络有效 {info.get("validCalc", "—")} 条） |')
        A('| 线口径 | 规则可读层（valid-only + 出生最近 + 过真实端点），不复权空间；'
          '**固定用 P1（tight+realhl+realdate），不随标的回测主档口径变**；'
          '与 ④b 的决策层（全池）**不同源** |')
        A(f'| auto 页 | {"`13-market-views/" + code + "-rolling-trendline-auto.html`" if auto.exists() else "未生成趋势线页，跳过不臆造"} |')
        A("")
        A('> [!note] 端点价取的是**合成K线**的 h/l（端点定义），与同一区间**日K**影线极值可差 0.02~0.2 元'
          '（例：600406 T15 合成 26.72 / 区间日K最高 27.86）。所以「线过端点圆点」≠「线压在日K影线尖上」，'
          '属口径差异非错画。')
        if dl.get("dw") is not None and abs(dl["dw"]) < 0.002:
            A("")
            A(f'> [!caution] 本日 `dW/dt = {dl.get("dw")}` 元/日，落在**平行临界**（|dw| < 0.002）：'
              '「收敛三角 / 扩张三角」标签会随价格空间（不复权 vs 前复权）翻转 —— '
              '600406 同一日在不复权下判「扩张」、在前复权下判「收敛」。'
              '**形态判读以 dw 数值为准，不要只读标签**；跨复权口径不可互比。')
    elif dl is not None:
        info = dl.get("info") or {}
        A(f'| 当前压力线价 | —（**当日无有效线对**） |')
        A(f'| 当前支撑线价 | —（**当日无有效线对**） |')
        A('| 线来源日期段 | — |')
        A(f'| 有效线对缺口 | 2012 年起覆盖 {info.get("covered12", "—")}/{info.get("days12", "—")} 交易日；'
          f'当日落在缺口内（早期端点不足/有效线未出生）⇒ **留空，不拿决策层线兜底** |')
        A('| 线口径 | 规则可读层（valid-only + 出生最近 + 过真实端点），不复权空间；**固定用 P1**，不随回测主档口径变 |')
        A(f'| auto 页 | {"`13-market-views/" + code + "-rolling-trendline-auto.html`" if (VIEWS / f"{code}-rolling-trendline-auto.html").exists() else "未生成趋势线页，跳过不臆造"} |')
    else:
        for k in ("当前压力线价", "当前支撑线价", "压线端点段", "撑线端点段", "通道位置%", "通道宽度", "宽度变化 dW/dt"):
            A(f'| {k} | — |')
        A(f'| auto 页 | 未生成趋势线页，跳过不臆造（无 `{code}-daily-2010-raw.json` 长序列或规则选线未成型） |')
    A("")
    A("---")
    A("")

    # ---- ④b 策略背景参考值（历史回测，非当日信号） ----
    A('<a id="s4b"></a>')
    A("")
    A("### ④b 策略背景参考值（历史回测，非当日信号）")
    A("")
    A("> [!warning] 本区是 auto 页加工出的历史回测统计与口径元数据，**不是当日盘面事实**：不进一眼区、不与①–④字段比大小、收益数字不是当日买卖依据（R5/R6）。W3 为参考层，与④执行层不同源，绩效不可互挂。")
    A("")
    A("| 字段 | 值 |")
    A("|---|---|")
    if bt:
        m = bt.get("meta") or {}
        prm = m.get("params") or {}
        au = bt.get("audit") or []
        mn = bt.get("main") or {}
        st = bt.get("structure") or {}
        fen = bt.get("funnel") or {}
        pdg = bt.get("pool_diag") or {}
        dg = bt.get("diag") or {}
        em = (bt.get("exit_modes") or {}).get("meta") or {}
        npass = sum(1 for a in au if a.get("pass"))
        # 🚨 2026-12-05 十一轮：兼容两种回测 schema ——
        #   S8 标准产物（run_trendline_pipeline，600309 用）：meta.caliber/pick/pair/near/or3/range + audit + structure
        #   TRENDROLL 自定义产物（build_600406_rolling_trendline，600406 用）：meta.params + funnel + pool_diag + diag
        # 缺哪个回退哪个，缺到没有就显式标「未检」，不得渲染成 0/0 PASS（那会读成"零失败"）。
        pick = m.get("pick") or prm.get("line_pick") or "—"
        pair = m.get("pair")
        if isinstance(pair, list) and len(pair) == 2:
            pair_txt = f'M{pair[0]}×M{pair[1]}'
        elif "M1叉M4" in str(prm.get("entry", "")):
            pair_txt = "M1×M4（入口对，见 entry）"
        else:
            pair_txt = "—"
        near_v = m.get("near", prm.get("near", "—"))
        or3_v = m.get("or3", ("true" if "OR" in str(prm.get("entry", "")) else "—"))
        ex_main = em.get("main_mode") or next((k for k in (bt.get("exit_sens") or {})
                                               if "主档" in str(k)), "—")
        rng = m.get("range") or [prm.get("start"), (m.get("raw") or {}).get("last")]
        rng_txt = f'{rng[0]}~{rng[1]}' if len(rng) == 2 and all(rng) else "—"
        A(f'| 回测口径 | caliber `{m.get("caliber", "—")}` · pick `{pick}` · '
          f'pair `{pair_txt}` · near `{near_v}%` · or3 `{or3_v}` · '
          f'离场 `{ex_main}` · range `{rng_txt}` |')
        # 2026-12-04 同步：选线机制（tight/PL-CHWIDTH-001 widthgap）——回测主档仍按 meta.pick，
        # 但 auto 页可能另有「宽度改善换线」对照主推档；仅登记维度、不引用其绩效为当日信号。
        mrule = m.get("pick_rule") or pick
        pk = str(pick)
        if "widthgap" in str(mrule).lower() or "宽度改善" in str(mrule):
            sel_txt = "PL-CHWIDTH-001 widthgap（宽度改善换线 tau15%+扩张强制）"
        elif pk.startswith("tight"):
            sel_txt = "tight（逐日最贴价格）"
        elif "M1叉M4" in str(prm.get("entry", "")):
            sel_txt = f'{pk}'; sel_txt += "（600406 自定义 schema，见 meta.pick_rule 全句）"
        elif pk == "hits":
            sel_txt = "hits（过同类型端点数优先，600309 P0 历史口径，非 tight 规则）"
        else:
            sel_txt = f'{pk}（meta.pick 原值）'
        A(f'| 选线机制（口径维度） | {sel_txt}；🚨 与④板块当日现算线可能不同源，绩效不可挂④线价 |')
        # 双层口径定档（用户 2026-12-04）：执行走趋势线单系统，日操作参考 W3
        dec = (cfg or {}).get("decision") or {}
        if dec:
            ws = ((combo or {}).get("window_sensitivity") or {}).get("3") or {}
            tb = ((combo or {}).get("results") or {}).get("T_base") or {}
            A('| **口径分层（用户定档）** | 🟢 **执行=趋势线单系统** '
              f'{tb.get("n", "—")}笔/{tb.get("ret", "—")}%/回撤{tb.get("mdd", "—")}%/Calmar{tb.get("calmar", "—")}（真买卖）'
              ' ｜ 🔵 **日操作参考=T入场+C确认W3** '
              f'{ws.get("n", "—")}笔/{ws.get("ret", "—")}%/回撤{ws.get("mdd", "—")}%/Calmar{ws.get("calmar", "—")}'
              '（仅风险参考，不改执行、不生成买卖点 R5/R6） |')
            A(f'| 定档规则 | {dec.get("rule", "—")}（{dec.get("ref", "PL-COMBO-001")}，定档 {dec.get("date", "—")}） |')
        A('| 八项机械验收 | ' + (f'{npass}/{len(au)} PASS' if au else
          '未检（该回测 JSON 无 `audit` 段：600406 用 TRENDROLL 自定义 schema，非 S8 标准产物）')
          + ('；任一 FAIL → ④b 整区标「未检」，KPI 不展示，不挂到④线价'
             if au and npass < len(au) else '') + ' |')
        def _cnt(v):
            return len(v) if isinstance(v, (list, tuple)) else v

        _cal = mn.get("calmar")
        if _cal is None and mn.get("ret") is not None and mn.get("mdd"):
            _cal = round(mn["ret"] / mn["mdd"], 2)
        A(f'| 主档 KPI | {mn.get("n", "—")} 笔 · 胜率 {mn.get("win", "—")}% · 收益 {mn.get("ret", "—")}% · '
          f'买入持有 {mn.get("bench", "—")}% · 最大回撤 {mn.get("mdd", "—")}% · '
          f'收益回撤 {_cal if _cal is not None else "—"} · 在场 {mn.get("expo", "—")}% |')
        A(f'| 结构漏斗 3 数 | 端点 {st.get("n_ep_syn", fen.get("endpoints", "—"))} · '
          f'候选池 {st.get("pool_top", pdg.get("n_top", "—"))}+{st.get("pool_bottom", pdg.get("n_bottom", "—"))} 条 · '
          f'**决策层**有效线日 {st.get("n_line_days", dg.get("valid_bars", "—"))}'
          f'（首线 {st.get("first_line_date", "—")}） |')
        if dg.get("outside") is not None:
            A(f'| 决策层线的失真（**为何 ④ 不用它**） | 压线 >1.8×收盘被丢弃 '
              f'{dg.get("outside", "—")} 日（{dg.get("outside_pct", "—")}%）；'
              f'压线跳变 {_cnt(dg.get("res_jumps", "—"))} 次 / 撑线跳变 {_cnt(dg.get("sup_jumps", "—"))} 次；'
              f'res<sup 逆序 {_cnt((dg.get("inversion") or {}).get("bars", "—"))} 日 '
              '⇒ 决策层求「最贴价格」，画线会悬空/跳飞，判读必须换规则层 |')
        # 🚨 2026-12-05 十一轮：④ 与 ④b 恒不同源（规则层 vs 决策层），不再是「pick=tight 就同源」
        A('| 口径一致性 | 🚨 **④ 板块 = 规则可读层**（valid-only + 出生最近 + 过真实端点）；'
          f'**本区 = 回测决策层**（pick `{pk}`，全池不校验包络、只求最贴价格）'
          '⇒ 两者**选线规则不同，压/撑线价天然不同源**：本区绩效**不可挂到 ④ 线价**。'
          '反向也不成立——④ 的线「更准」≠ 更赚钱（包络过滤搬进回测实测伤收益，见 QK-TR-06 ⑤e） |')
        act_p = META / "price-model" / f"{code}-main-active.json"
        if act_p.exists():
            act = json.loads(act_p.read_text(encoding="utf-8"))
            am = act.get("meta") or {}
            A(f'| 页面/执行**当前档** | `{am.get("label", "—")}`：{act.get("n", "—")} 笔 · '
              f'胜率 {act.get("win", "—")}% · 收益 {act.get("ret", "—")}% · 回撤 {act.get("mdd", "—")}%'
              f'（near={am.get("near", "—")}% / 离场 {am.get("exit", "—")}）'
              '；🚨 已切档 ⇒ **与上面「主档 KPI」不同源**，两者不可混读、不可平均 |')
        A('| 明细 | near 全档（M1×M3 1~40% / M1×M5 5~40%）· 离场口径对照（含净值图）· '
          '四格交叉对照（选线 tight/widthgap × 离场 009/008/006）· 分年 / 逐笔 **不在本页**，见 auto 页链接；'
          '🚨 四格入场恒为 near=4 只做① M1×M3，与主档入场不同源，绩效不可互挂 |')
        auto = VIEWS / f"{code}-rolling-trendline-auto.html"
        A(f'| auto 页 | {"`13-market-views/" + code + "-rolling-trendline-auto.html`" if auto.exists() else "auto 页未生成"} |')
    else:
        for k in ("回测口径", "选线机制（口径维度）", "八项机械验收", "主档 KPI", "结构漏斗 3 数", "口径一致性"):
            A(f'| {k} | 未检（无 `{code}-rolling-trendline-backtest.json`，未跑 `--stage all`） |')
        A('| 明细 | 未检（无 auto 页与回测明细） |')
        A('| auto 页 | 未生成回测，整区标未检 |')
    A("")
    A("---")
    A("")

    # ---- ⑤ 双闸门 ----
    A('<a id="s5"></a>')
    A("")
    A("## ⑤ 双闸门状态（三块并列，不合成总分）")
    A("")
    A("| 闸门 | 状态 | 依据 | 缺口/人工项 |")
    A("|---|---|---|---|")
    A(f'| 价值闸门（人确认） | 人工未确认 | 02-assets 标的页（{name}）；AI 不代判 | AI 不得自行判“价值通过”（R6.2） |')
    vol_gate = (f'全日量比 {full_ratio:.2f}x（{"放量" if full_ratio >= 1.5 else ("缩量" if full_ratio < 0.8 else "平量")}）'
                if full_ratio else '量：未检')
    A(f'| 阶段闸门（均线+结构+量+指数） | 未知（待人确认） | 均线：{alignment}（T-1），斜率详见①；'
      f'结构：{pos}（失效阈值详见②表下）；{vol_gate}；交易状态：{tstat}；指数：{idx_txt}{rel_txt} | '
      f'缺项标未检，阶段由人确认（R6.2） |')
    _gap_v = (facts.get("open") or {}).get("gap_vs_prev_close_pct")
    if is_intra:
        _inf5 = (sig or {}).get("inferred") or {}
        A(f'| 九法时机 | 推算·{_inf5.get("bias", "—")} | 09:35 首根：{pat.get("grid", "—")}'
          f'（gap {f"{_gap_v:+.2f}%" if isinstance(_gap_v, (int, float)) else "—"}；'
          f'首根{fb.get("direction", "—")}；{fb.get("volume_tag", "—")}）；'
          f'⇒ {_inf5.get("verdict", "—")} | '
          f'**九法用首根推全天＝推演；表以「收盘」为条件，收盘口径盘后再确认** |')
    else:
        A(f'| 九法时机 | {"否决" if gate == "against" else ("支持" if gate == "support" else "未知")} | '
          f'规则：{"、".join(r.get("result", "—") for r in rules) if rules else "未命中"}；gate：`{gate}` | '
          f'{"缺数据标未检" if not sig else "无"} |')
    A("")
    A("**入场窗口生成**：不生成；原因：任一闸门不满足或未知、价值未经人工确认。")
    A("")
    A("> 三者并列登记，不合成一个总分；任一不满足则“不生成入场窗口”。")
    A("")
    A("---")
    A("")

    # ---- ⑥ 纪律边界 ----
    A('<a id="s6"></a>')
    A("")
    A("## ⑥ 纪律边界（固定尾块）")
    A("")
    A("- 非买卖建议：R1/R5/R6；本页只登记结构事实，不判买卖点、不给操作位。")
    A("- 九法方向性无统计优势：全池实测攻−卖 edge 均值 **−0.35** / 中位 **+0.09**（见 nine-patterns §七）。")
    A("- 开盘行为信号仅为描述性状态标注（见 opening-behavior-signal），不是方向预测、不产生买卖指令；n<5 不外推。")
    A("- 数据不足一律标“未检”，不臆造。")
    A("- 跨标的中枢级别不同，不可横比。")
    A("- 本页不回答：买不买、卖不卖、仓位、目标价、止损位。")
    A("")
    A("---")
    A("")

    # ---- 数据缺口与生成链 ----
    A('<a id="data-gap"></a>')
    A("")
    A("## 数据缺口与生成链 {#data-gap}")
    A("")
    A("| 输入 | 路径 | 覆盖 | 缺口处理 | 本页状态 |")
    A("|---|---|---|---|---|")
    A(f'| 日线 OHLC | `04-meta/quotes/{code}-daily.csv` | 全池 ~500 根 | 无则先 `fetch_quotes.py {code}` | {"有" if has_daily else "无"} |')
    A(f'| 5min | `04-meta/quotes/{code}-m5.csv` | 有采集的票 | 缺首根 → 九法开盘标“数据不足” | {"有" if has_m5 else "无"} |')
    A(f'| 首根5min历史（同类样本） | `04-meta/quotes/{code}-m5.csv` | 近30交易日 | 缺 → 同类样本率标“未检” | {"有" if beh and beh["n"] else "未检"} |')
    cstate = "线段中枢" if center and "线段" in ctype else ("笔中枢降级" if center else "未检")
    A(f'| 中枢 | 脚本内现算 | 全池 | 线段不足 → 降级笔中枢并标注 | {cstate} |')
    A(f'| 规则口径压/撑 | `run_trendline_pipeline.rule_channel()` 现算 | 全池 | 线未生成 → 该档标“—”；当日缺口 → 标“缺口” | {"有" if has_line else "—"} |')
    A(f'| 缠论中心 | `04-meta/chan-structure/{code}-chan.json` | 部分 | 缺 → ③板块标“未检” | {"有" if chan else "未检"} |')
    A(f'| 趋势线回测 | `04-meta/price-model/{code}-rolling-trendline-backtest.json` | 已配置标的 | 缺 → ④b 整区标“未检” | {"有" if bt else "未检"} |')
    A(f'| 指数环境（上证） | `04-meta/price-model/000001-daily-2010-raw.json`（**上证指数专用**；与平安银行 000001 同码，不要按个股 code 拼路径） | 已抓取指数 | 缺 → ⑤指数标“未检” | {"有" if idx else "未检"} |')
    A("")
    A("```bash")
    A("cd kb-wiki")
    A(f"python3 scripts/build_qiankun_signals.py {code} --date {date}")
    A(f"python3 scripts/build_daily_analysis.py {code} --date {date}")
    A("# 可选")
    A(f"python3 scripts/run_trendline_pipeline.py --symbol {code} --stage all")
    A("```")
    A("")
    # 相对 600309 基准对比块（仅候选标的渲染，其余标的零影响）
    for line in vs_baseline_block(code):
        A(line)
    A("## 关联")
    A("")
    A("- [[wiki/06-invest/11-qiankun/01-concepts/daily-analysis-standard|PL-DAILY-001 个股单日分析输出标准]]")
    A("- [[wiki/06-invest/11-qiankun/01-concepts/opening-behavior-signal|开盘行为信号：隔夜共识定价与四层分析法]]")
    A("- [[wiki/06-invest/11-qiankun/01-concepts/nine-patterns|九种格局]] · "
      "[[wiki/06-invest/11-qiankun/01-concepts/three-factors|三要素]] · "
      "[[wiki/06-invest/13-market-views/index-daily-levels|两指数价位排序样例]]")
    A("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--date", help="截止日 YYYY-MM-DD（价位地图/选线截止到该日）")
    ap.add_argument("--name", default="", help="标的名称（用于标题）")
    args = ap.parse_args()
    code = args.code

    rows, src = load_raw(code, args.date)
    sig = load_json(META / "qiankun-signals" / f"{code}-signals.json")
    chan = load_json(META / "chan-structure" / f"{code}-chan.json")
    bt = load_json(META / "price-model" / f"{code}-rolling-trendline-backtest.json")
    combo = load_json(META / "price-model" / f"{code}-chan-trendline-combo.json")
    cfg = load_json(META / "price-model" / f"{code}-trendline-config.json")
    center, ctype, nseg = (None, "无中枢（样本不足）", 0)
    if rows:
        center, ctype, nseg = calc_center(rows)
    dl = rule_res_sup(code, rows) if rows else None
    date = args.date or (sig or {}).get("date") or (rows[-1]["date"] if rows else datetime.now().strftime("%Y-%m-%d"))
    # 🚨 2026-12-07 加闸：load_raw 只做 `<= date` 截断，若数据末行早于请求日它会**静默**
    # 用旧收盘冒充当日（标题写 12-07、正文全是 12-04 的价）。当日 K 未发布时必须硬失败，
    # 让人先去推进数据，而不是产出一张日期与内容不符的页面。
    if rows and rows[-1]["date"] < date:
        print(f"[错误] 日线数据末行 {rows[-1]['date']} < 请求日 {date}："
              f"当日 K 线尚未入库（或上游未发布）。\n"
              f"  先推进数据：python3 scripts/fetch_{code}_daily_long.py --end {date}（须已收盘）\n"
              f"  再重跑本页。拒绝用 {rows[-1]['date']} 的收盘冒充 {date}。", file=sys.stderr)
        return 2
    name = args.name or code
    built_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    out = VIEWS / f"{code}-daily-analysis.md"
    out.write_text(render(code, name, date, sig, rows, src, center, ctype, nseg, dl, chan, bt, built_at, combo, cfg), encoding="utf-8")
    print(f"{code} {name}: 日线 {len(rows)} 根[{src}] | 九法={'有' if sig else '无'} | "
          f"中枢={ctype} | 选线={'有' if dl else '无'} | 缠论={'有' if chan else '无'} | 回测={'有' if bt else '无'}")
    print(f"完成 → {out}")


if __name__ == "__main__":
    main()
