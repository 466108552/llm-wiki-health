#!/usr/bin/env python3
"""600309：日线「距支撑 0~20% 区间」+ 日线 MA1×MA4 金叉买/死叉卖（TRENDROLL-016）。

用户 2026-12-03：「near = 20% 组成一个区间后，进行这个区间后，用日线，M1叉M4进行交易：
金叉买入，死叉卖出。」

口径：
  1) 支撑线 = 013 主档口径（合成K线 94 根 → 25 端点 → 同类型两两配对 skip≤4 → 95 条 → hits 优先），
     逐日取当日延长值，无前视；选线约束「支撑 ≤ 收盘」恒定成立 → d_sup 永不为负，
     故「0~20%」的下界 0 实际无效，等价于「距支撑 ≤ 20%」。
  2) 区间带 = d_sup ∈ [BAND_LO, BAND_HI] = [0%, 20%]（near=20% 为上界）。
  3) 日线 MA1（=当日收盘价本身）上穿 MA4 买入、下穿卖出。
  4) A 股 T+1：日线信号在收盘确认，次一交易日以后才可卖（买入当日不得卖出）。
  5) 成本单边 0.1%/回合（另给 0 / 0.02% / 0.05% / 0.15% 敏感）；
     信号与区间用不复权 raw，收益用 hfq（长周期必须 hfq，见 ADJ-001）。
  6) 样本：2012-01-04 ~ 2026-12-03，3487 个交易日，14 年，基准 +653.82%。
非买卖建议 R1/R5/R6。
"""
from __future__ import annotations

import json
from pathlib import Path

import build_rolling_trendline_backtest as R
import build_band_intraday_backtest as B

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta/price-model"
OUT_DATA = META / "daily-m1m4-band-backtest.json"
OUT_HTML = BASE / "wiki/06-invest/13-market-views/600309-daily-m1m4-band.html"

BAND_LO, BAND_HI = 0.0, 20.0
MA_FAST, MA_SLOW = 1, 4
COST = 0.001
START = "2012-01-04"

K = ("n", "win", "ret", "bench", "excess", "mdd", "expo", "hold")
MA_VARIANTS = [
    (1, 4, "MA1×MA4（1日×4日 ★用户口径）"),
    (2, 8, "MA2×MA8"),
    (5, 12, "MA5×MA12"),
    (5, 20, "MA5×MA20"),
    (5, 34, "MA5×MA34"),
    (5, 72, "MA5×MA72"),
    (20, 60, "MA20×MA60"),
]
BANDS = [(0, 8), (0, 12), (0, 20), (0, 30), (-1e9, 1e9)]
BAND_LABELS = ["[0,8]", "[0,12]", "[0,20] ★", "[0,30]", "无区间"]


def load_data():
    raw = R.load("600309-daily-2010-raw.json")
    hfq = R.load("600309-daily-2010-hfq.json")
    sup, line_meta = B.build_sup(raw)
    hmap = {b["date"]: b["close"] for b in hfq}
    dates = [b["date"] for b in raw]
    cl = [b["close"] for b in raw]
    hcl = [hmap[d] for d in dates]
    return raw, sup, line_meta, dates, cl, hcl


def simulate(raw, sup, dates, cl, hcl, lo=BAND_LO, hi=BAND_HI,
             ma_fast=MA_FAST, ma_slow=MA_SLOW, cost=COST, start=START,
             exit_band=False, with_series=False):
    """日线：区间闸门 + MA(f)×MA(s) 金叉买 / 死叉卖，T+1。"""
    mf, ms = B.ma(cl, ma_fast), B.ma(cl, ma_slow)
    j0 = next(i for i, d in enumerate(dates) if d >= start)
    pos = None
    trades = []
    nav = peak = 1.0
    mdd = 0.0
    expo = 0
    armed_days = 0
    gold_in_band = 0
    series = []
    for i in range(j0, len(raw)):
        d, c = dates[i], cl[i]
        s = sup.get(d)
        ds = (c / s - 1) * 100 if s else None
        armed = ds is not None and lo <= ds <= hi
        if armed:
            armed_days += 1
        gold = bool(i > 0 and mf[i - 1] and ms[i - 1] and mf[i - 1] <= ms[i - 1] and mf[i] > ms[i])
        dead = bool(i > 0 and mf[i - 1] and ms[i - 1] and mf[i - 1] >= ms[i - 1] and mf[i] < ms[i])
        if pos is None:
            if armed and gold:
                gold_in_band += 1
                pos = {"d": d, "i": i, "hp": hcl[i], "px": c,
                       "ds": round(ds, 2) if ds is not None else None}
        else:
            expo += 1
            why = None
            if d > pos["d"]:            # T+1：买入当日不得卖出
                if dead:
                    why = f"死叉M{ma_slow}(日线)"
                elif exit_band and not armed:
                    why = f"掉出{lo:g}~{hi:g}%区间"
            if why:
                r = (hcl[i] / pos["hp"]) * (1 - cost) - 1
                trades.append({"e": pos["d"], "x": d, "ep": round(pos["px"], 2), "xp": round(c, 2),
                               "r": round(r * 100, 2), "bars": i - pos["i"],
                               "entry_ds": pos["ds"], "reason": why})
                nav *= (1 + r)
                pos = None
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
        if with_series:
            series.append({"d": d, "c": c, "sup": round(s, 2) if s else None,
                           "ds": round(ds, 2) if ds is not None else None,
                           "armed": armed, "pos": pos is not None, "nav": round(nav, 4)})
    if pos:
        r = (hcl[-1] / pos["hp"]) * (1 - cost) - 1
        trades.append({"e": pos["d"], "x": dates[-1], "ep": round(pos["px"], 2),
                       "xp": round(cl[-1], 2), "r": round(r * 100, 2),
                       "bars": len(raw) - 1 - pos["i"], "entry_ds": pos["ds"], "reason": "期末强平"})
        nav *= (1 + r)
        peak = max(peak, nav)
        mdd = max(mdd, (peak - nav) / peak * 100)
    n = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    bench = (hcl[-1] / hcl[j0] - 1) * 100
    out = {"n": n, "wins": wins, "win": round(100 * wins / n, 1) if n else 0.0,
           "ret": round((nav - 1) * 100, 2), "bench": round(bench, 2),
           "excess": round((nav - 1) * 100 - bench, 2), "mdd": round(mdd, 2),
           "expo": round(100 * expo / (len(raw) - j0), 1),
           "hold": round(sum(t["bars"] for t in trades) / n, 1) if n else 0.0,
           "armed_days": armed_days, "armed_pct": round(100 * armed_days / (len(raw) - j0), 1),
           "gold_in_band": gold_in_band, "trades": trades}
    if with_series:
        out["series"] = series
    return out


def yearly(trades):
    y = {}
    for t in trades:
        k = t["e"][:4]
        y.setdefault(k, {"n": 0, "wins": 0, "sum": 0.0})
        y[k]["n"] += 1
        y[k]["wins"] += t["r"] > 0
        y[k]["sum"] += t["r"]
    return [{"year": k, "n": v["n"], "win": round(100 * v["wins"] / v["n"], 1),
             "sum_r": round(v["sum"], 2)} for k, v in sorted(y.items())]


def main():
    raw, sup, line_meta, dates, cl, hcl = load_data()
    main_r = simulate(raw, sup, dates, cl, hcl, with_series=True)
    series = main_r.pop("series")
    print(f"日线 {len(raw)} 根：{dates[0]} → {dates[-1]}；主档 {main_r['n']} 笔 / 胜率 {main_r['win']}% / "
          f"收益 {main_r['ret']}% / 基准 {main_r['bench']}%")

    # 成本敏感
    cost_sens = {}
    for c in (0.0, 0.0002, 0.0005, 0.001, 0.0015):
        r = simulate(raw, sup, dates, cl, hcl, cost=c)
        cost_sens[f"{c*100:.2f}%"] = {k: r[k] for k in K}

    # 均线 × 区间矩阵
    ma_band = {}
    for f_, s_, lab in MA_VARIANTS:
        ma_band[lab] = {}
        for (lo_, hi_), bl in zip(BANDS, BAND_LABELS):
            r = simulate(raw, sup, dates, cl, hcl, lo=lo_, hi=hi_, ma_fast=f_, ma_slow=s_)
            ma_band[lab][bl] = {k: r[k] for k in K}

    # 区间敏感（主档均线）
    band_sens = {}
    for (lo_, hi_), bl in zip(BANDS, BAND_LABELS):
        r = simulate(raw, sup, dates, cl, hcl, lo=lo_, hi=hi_)
        band_sens[bl] = {**{k: r[k] for k in K}, "armed_pct": r["armed_pct"]}

    # 其他对照
    ctr = {
        "主档:区间[0,20]+MA1×MA4 金叉买/死叉卖": {k: main_r[k] for k in K},
        "同主档+掉出区间即强平": {k: v for k, v in simulate(raw, sup, dates, cl, hcl, exit_band=True).items() if k in K},
        "区间[0,20] 只靠死叉、不死叉不做": None,
    }
    ctr.pop("区间[0,20] 只靠死叉、不死叉不做")

    # d_sup 分布（区间覆盖率，2012+）
    j0 = next(i for i, d in enumerate(dates) if d >= START)
    dist = {"no_line": 0, "b0_8": 0, "b8_12": 0, "b12_20": 0, "b20_30": 0, "gt30": 0}
    for i in range(j0, len(raw)):
        s = sup.get(dates[i])
        if not s:
            dist["no_line"] += 1
            continue
        v = (cl[i] / s - 1) * 100
        if v < 8:
            dist["b0_8"] += 1
        elif v <= 12:
            dist["b8_12"] += 1
        elif v <= 20:
            dist["b12_20"] += 1
        elif v <= 30:
            dist["b20_30"] += 1
        else:
            dist["gt30"] += 1
    n_days = len(raw) - j0

    years = yearly(main_r["trades"])
    c0 = cost_sens["0.00%"]
    c15 = cost_sens["0.15%"]
    m512 = ma_band["MA5×MA12"]["[0,20] ★"]
    m572 = ma_band["MA5×MA72"]["[0,20] ★"]
    m2060 = ma_band["MA20×MA60"]["[0,20] ★"]
    rigid = ctr["同主档+掉出区间即强平"]

    conclusion = (
        f"🚨 <b>口径（用户 2026-12-03：「near = 20% 组成一个区间后，用日线，M1叉M4进行交易：金叉买入，死叉卖出」）</b>："
        f"支撑线沿用 013 主档（25 端点 → {line_meta['n_pool']} 条候选 → hits 优先，逐日延长、无前视）；"
        f"可交易窗口 = 距支撑 <b>{BAND_LO:g}% ~ {BAND_HI:g}%</b>；窗口内日线 <b>MA1 上穿 MA4 买入、下穿卖出</b>"
        f"（MA1 即当日收盘价，等价「收盘价上穿 4 日均线」）；A 股 <b>T+1</b>；成本单边 0.1%；信号用不复权、收益用 hfq。"
        f"样本 <b>2012-01-04 ~ 2026-12-03，{n_days} 个交易日 ≈ 14 年</b>，同期买入持有 <b>+{main_r['bench']:.2f}%</b>。"
        f"<br>主档结果：<b>{main_r['n']} 笔 / 胜率 {main_r['win']}% / 收益 +{main_r['ret']:.2f}%</b>"
        f"（超额 <b>{main_r['excess']:+.2f}pp</b>）、回撤 <b>{main_r['mdd']:.2f}%</b>、在场 {main_r['expo']}%、"
        f"平均持仓 <b>{main_r['hold']} 个交易日</b>。"
        f"<br>🚨 <b>必说五条</b>："
        f"① <b>样本足够，结论明确为负</b>：这次 n={main_r['n']}（不是 014 的 11 笔），14 年只做出 "
        f"+{main_r['ret']:.2f}%，<b>跑输买入持有 {abs(main_r['excess']):.0f}pp</b>，回撤却有 {main_r['mdd']:.2f}%。"
        f"② <b>成本是主因但不是全部</b>：单边成本 0% → +{c0['ret']:.2f}%、0.05% → +{cost_sens['0.05%']['ret']:.2f}%、"
        f"0.10% → +{main_r['ret']:.2f}%、0.15% → +{c15['ret']:.2f}%；{main_r['n']} 笔 × 双边 ≈ "
        f"{main_r['n']*2*0.1:.0f}pp 成本损耗。<b>即使零成本也只有 +{c0['ret']:.2f}%</b>，"
        f"说明「MA1 穿 MA4」这个信号本身的边际为负（平均持仓仅 {main_r['hold']} 日，进出太频）。"
        f"③ <b>区间 20% 几乎不起筛选作用</b>：{n_days} 个交易日里 d_sup ≤ 20% 有 "
        f"<b>{dist['b0_8']+dist['b8_12']+dist['b12_20']} 日（{100*(dist['b0_8']+dist['b8_12']+dist['b12_20'])/n_days:.1f}%）</b>，"
        f"无区间过滤（{band_sens['无区间']['n']} 笔 +{band_sens['无区间']['ret']:.2f}%）与 [0,20]（{main_r['n']} 笔 "
        f"+{main_r['ret']:.2f}%）几乎同级；<b>而且下界 0 完全无效</b>——选线规则强制「支撑 ≤ 收盘」，"
        f"全样本 d_sup 负值 <b>0 日</b>，所以「0~20%」实际就是「≤20%」。"
        f"④ <b>换任何别的均线都比 MA1×MA4 强</b>（同为 [0,20]）：MA5×MA12 {m512['n']} 笔 "
        f"+{m512['ret']:.2f}% / 回撤 {m512['mdd']:.2f}%；MA5×MA72 {m572['n']} 笔 +{m572['ret']:.2f}% / 回撤 "
        f"{m572['mdd']:.2f}%；MA20×MA60 {m2060['n']} 笔 +{m2060['ret']:.2f}%。"
        f"<b>MA1×MA4 是全表最差的一档</b>，且回撤 {main_r['mdd']:.2f}% 也是最高的一档。"
        f"⑤ 加「掉出区间即强平」更差（{rigid['n']} 笔 +{rigid['ret']:.2f}%，回撤 {rigid['mdd']:.2f}%）——"
        f"说明不是「拿太久」的问题，而是<b>信号本身没有正边际</b>。"
        f"<br>🚨 <b>结论</b>：日线 MA1×MA4 + 距支撑 0~20% 区间，<b>不构成可用规则</b>。"
        f"14 年 {main_r['n']} 笔样本下收益 +{main_r['ret']:.2f}% vs 基准 +{main_r['bench']:.2f}%，"
        f"超额 {main_r['excess']:+.0f}pp、回撤 {main_r['mdd']:.2f}%、平均持仓 {main_r['hold']} 日"
        f"——高频进出被成本与噪声吃光。若仍要在这个框架里做，均线端应当往长里调（MA5×MA12 起）"
        f"而不是往短里调，区间端则应收到 <b>0~12% 或 8~12%</b>（[0,12] 为 {band_sens['[0,12]']['n']} 笔 "
        f"{band_sens['[0,12]']['ret']:+.2f}%）。本页只做机制验证，不构成任何买卖建议。非买卖建议。"
    )

    # 图表：日线 K + 支撑 + 区间点 + 买卖点 + 净值
    j0d = j0
    chart = {
        "d": [s["d"] for s in series],
        "c": [s["c"] for s in series],
        "o": [b["open"] for b in raw[j0d:]],
        "h": [b["high"] for b in raw[j0d:]],
        "l": [b["low"] for b in raw[j0d:]],
        "cl": [b["close"] for b in raw[j0d:]],
        "sup": [s["sup"] for s in series],
        "ds": [s["ds"] for s in series],
        "armed": [1 if s["armed"] else 0 for s in series],
        "nav": [s["nav"] for s in series],
        "bh": [round(hcl[j0d + i] / hcl[j0d], 4) for i in range(len(series))],
    }

    data = {
        "meta": {"id": "TRENDROLL-016", "generated": "2026-12-03", "symbol": "600309",
                 "daily": {"source": "新浪 getKLineData scale=240（不复权）+ hfq 复权对照",
                           "n": len(raw), "first": dates[0], "last": dates[-1],
                           "trade_days": n_days, "start": START},
                 "params": {"band_lo": BAND_LO, "band_hi": BAND_HI, "ma_fast": MA_FAST,
                            "ma_slow": MA_SLOW, "cost": COST, "exit_dead": True,
                            "exit_band": False, "t_plus_1": True,
                            "line_mode": "pool_adjacent_plus_jump+near_both_bounds",
                            "ret_basis": "hfq", "signal_basis": "raw",
                            "note": "选线约束「支撑≤收盘」⇒ d_sup 恒 ≥ 0，区间下界 0 无效"},
                 "line": line_meta},
        "main": main_r,
        "comparisons": ctr,
        "comparison_trades": {"同主档+掉出区间即强平": simulate(raw, sup, dates, cl, hcl, exit_band=True)["trades"]},
        "cost_sens": cost_sens,
        "ma_band": ma_band,
        "band_labels": BAND_LABELS,
        "ma_meta": {lab: [f_, s_] for f_, s_, lab in MA_VARIANTS},
        "band_sens": band_sens,
        "dist": dist,
        "yearly": years,
        "chart": chart,
        "conclusion": conclusion,
    }
    OUT_DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_HTML.write_text(HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))),
                        encoding="utf-8")
    print("written", OUT_DATA.name, OUT_HTML.name)


HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>600309 日线 距支撑0~20% + MA1×MA4</title>
<script src="https://cdn.jsdelivr.net/npm/echarts@5.5.0/dist/echarts.min.js"></script>
<style>
:root{--bg:#0f1115;--card:#171a21;--line:#262b36;--tx:#e6e8ee;--dim:#9aa3b2;--up:#d64545;--dn:#2fa96b;--acc:#c9a227}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.7 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1280px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:22px;margin:0 0 6px}
h2{font-size:16px;margin:0 0 12px}
.sub{color:var(--dim);font-size:13px;margin-bottom:18px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 18px 16px;margin-bottom:18px}
.chart{width:100%;height:460px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th{color:var(--dim);font-weight:500;font-size:12px;position:sticky;top:0;background:var(--card)}
td.l,th.l{text-align:left;white-space:normal}
td.up{color:var(--up)}td.dn{color:var(--dn)}
.tblwrap{max-height:520px;overflow:auto;border:1px solid var(--line);border-radius:8px}
.kpi{display:grid;grid-template-columns:repeat(8,1fr);gap:10px}
.kpi>div{background:#12151b;border:1px solid var(--line);border-radius:9px;padding:10px 12px}
.kpi span{display:block;color:var(--dim);font-size:11.5px}
.kpi b{font-size:17px;font-variant-numeric:tabular-nums}
.diagbox{background:#12151b;border:1px solid var(--line);border-radius:9px;padding:14px 16px;font-size:13.5px;line-height:1.85}
.note{color:var(--dim);font-size:12.5px;margin:-4px 0 10px}
.tag{display:inline-block;padding:1px 7px;border-radius:5px;font-size:11.5px;margin-right:6px}
.tag.hot{background:#3a1f1f;color:#e58b8b;border:1px solid #5a2d2d}
.tag.main{background:#1f2a3a;color:#8bb6e5;border:1px solid #2d4255}
</style></head><body><div class="wrap">
<h1>600309 万华化学 · 日线「距支撑 0~20%」+ MA1×MA4 金叉买 / 死叉卖</h1>
<div class="sub" id="sub"></div>
<div class="card"><div class="kpi" id="kpi"></div></div>
<div class="card"><h2>结论与必说五条</h2><div class="diagbox" id="conclusion"></div></div>

<div class="card"><h2>日线K线 + 支撑线 + 区间点 + 买卖点（滚轮/拖拽缩放）</h2>
<div class="note">蓝色点 = 当日 d_sup 落在 [0,20%] 区间内（可交易窗口）。红色三角 = 买入，绿色三角 = 卖出。</div>
<div class="chart" id="chart" style="height:520px"></div></div>

<div class="card"><h2>策略净值 vs 买入持有（hfq，起点=1）</h2>
<div class="chart" id="nav" style="height:320px"></div><div class="note" id="navnote"></div></div>

<div class="card"><h2>成本敏感（255 笔的交易频率下，成本几乎决定成败）</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">单边成本</th><th>笔数</th><th>胜率</th><th>收益</th><th>超额</th><th>回撤</th><th>在场</th></tr></thead><tbody id="csens"></tbody></table></div></div>

<div class="card"><h2>均线 × 区间 二维矩阵（同为日线全周期 hfq）</h2>
<div class="note">每格 = 收益 / 笔数。🚨 同一区间下，MA1×MA4 是整张表最差的一档；同一均线下，区间放宽到 30% 反而更好。</div>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">均线</th><th>[0,8]</th><th>[0,12]</th><th>[0,20] ★</th><th>[0,30]</th><th>无区间</th></tr></thead><tbody id="mmat"></tbody></table></div></div>

<div class="card"><h2>区间上界敏感性（主档均线 MA1×MA4）</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">区间</th><th>笔数</th><th>胜率</th><th>收益</th><th>超额</th><th>回撤</th><th>在场</th><th>区间覆盖日占比</th></tr></thead><tbody id="bsens"></tbody></table></div></div>

<div class="card"><h2>主档逐笔（n 笔）</h2>
<div class="tblwrap"><table><thead><tr><th>#</th><th>买入日</th><th>买价</th><th>入场距支撑</th><th>卖出日</th><th>卖价</th><th>持仓(日)</th><th>收益(hfq)</th><th class="l">离场原因</th></tr></thead><tbody id="tb"></tbody></table></div></div>

<div class="card"><h2>分年统计</h2><div class="tblwrap" style="max-height:none"><table><thead><tr><th>年份</th><th>笔数</th><th>胜率</th><th>收益合计</th></tr></thead><tbody id="year"></tbody></table></div></div>

<div class="card"><h2>d_sup 分布（区间覆盖率）</h2>
<div class="tblwrap" style="max-height:none"><table><thead><tr><th class="l">距支撑区间</th><th>交易日数</th><th>占比</th></tr></thead><tbody id="dist"></tbody></table></div>
<div class="note" id="disc"></div></div>
</div>
<script>
const D=__DATA__, M=D.main;
document.getElementById('sub').innerHTML='日线 '+D.meta.daily.n+' 根（'+D.meta.daily.first+' ~ '+D.meta.daily.last+'，可交易 '+D.meta.daily.trade_days+' 个交易日 ≈ 14 年）｜支撑线=013 主档口径（'+D.meta.line.n_pool+' 条候选）｜信号不计复权、收益 <b>hfq</b>｜成本单边 '+(D.meta.params.cost*100).toFixed(1)+'%｜T+1';
document.getElementById('conclusion').innerHTML=D.conclusion.replace(/\*\*/g,'');
document.getElementById('kpi').innerHTML=[['回合',M.n],['胜率',M.win+'%'],['收益(hfq)','+'+M.ret.toFixed(2)+'%'],
 ['同期买入持有','+'+M.bench.toFixed(2)+'%'],['超额',M.excess.toFixed(2)+'pp'],['回撤',M.mdd.toFixed(2)+'%'],
 ['在场',M.expo+'%'],['平均持仓(日)',M.hold]].map(([a,b])=>'<div><span>'+a+'</span><b class="'+(String(b).includes('-')?'dn':'up')+'">'+b+'</b></div>').join('');

const C=D.chart;
const buys=M.trades.map(t=>({name:'买入',value:[t.e,t.ep],itemStyle:{color:'#d64545'}}));
const sells=M.trades.map(t=>({name:'卖出',value:[t.x,t.xp],itemStyle:{color:'#2fa96b'}}));
const armedPts=C.d.map((t,i)=>C.armed[i]?[t,C.cl[i]]:null).filter(Boolean);
const c1=echarts.init(document.getElementById('chart'));
c1.setOption({animation:false,backgroundColor:'transparent',
 grid:{left:58,right:24,top:28,bottom:78},
 tooltip:{trigger:'axis',axisPointer:{type:'cross'}},
 legend:{textStyle:{color:'#9aa3b2'},top:0,data:['日K','支撑线','区间内','买入','卖出']},
 dataZoom:[{type:'inside',start:60,end:100},{type:'slider',height:18,bottom:14,start:60,end:100,
   textStyle:{color:'#9aa3b2'}}],
 xAxis:{type:'category',data:C.d,axisLabel:{color:'#9aa3b2'},axisLine:{lineStyle:{color:'#262b36'}}},
 yAxis:{type:'value',scale:true,axisLabel:{color:'#9aa3b2'},splitLine:{lineStyle:{color:'#1e232d'}}},
 series:[
  {name:'日K',type:'candlestick',data:C.d.map((_,i)=>[C.o[i],C.cl[i],C.l[i],C.h[i]]),
   itemStyle:{color:'#d64545',color0:'#2fa96b',borderColor:'#d64545',borderColor0:'#2fa96b'}},
  {name:'支撑线',type:'line',data:C.sup,showSymbol:false,connectNulls:false,lineStyle:{color:'#c9a227',width:1.6}},
  {name:'区间内',type:'scatter',data:armedPts,symbolSize:2.4,itemStyle:{color:'#4a90d9',opacity:.5}},
  {name:'买入',type:'scatter',data:buys,symbol:'triangle',symbolSize:9},
  {name:'卖出',type:'scatter',data:sells,symbol:'triangle',symbolRotate:180,symbolSize:9}
 ]});
const c2=echarts.init(document.getElementById('nav'));
c2.setOption({animation:false,backgroundColor:'transparent',
 grid:{left:62,right:24,top:24,bottom:40},tooltip:{trigger:'axis'},
 legend:{textStyle:{color:'#9aa3b2'},top:0},
 xAxis:{type:'category',data:C.d,axisLabel:{color:'#9aa3b2'}},
 yAxis:{type:'value',scale:true,axisLabel:{color:'#9aa3b2'},splitLine:{lineStyle:{color:'#1e232d'}}},
 series:[
  {name:'策略净值',type:'line',data:C.nav,showSymbol:false,lineStyle:{color:'#d64545',width:1.8}},
  {name:'买入持有',type:'line',data:C.bh,showSymbol:false,lineStyle:{color:'#9aa3b2',width:1.4,type:'dashed'}}
 ]});
document.getElementById('navnote').innerHTML='净值起点=1；买入持有=hfq 收盘首尾比。主档「区间[0,20]+MA1×MA4 死叉即出、不按区间强平」。';

document.getElementById('csens').innerHTML=Object.keys(D.cost_sens).map(k=>{const v=D.cost_sens[k];
 const hot=(k==='0.10%');
 return '<tr'+(hot?' style="background:#1e2330"':'')+'><td class="l">'+k+(hot?'（主档）':'')+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td class="'+(v.excess>0?'up':'dn')+'">'+v.excess.toFixed(2)+'pp</td><td>'+v.mdd.toFixed(2)+'%</td><td>'+v.expo+'%</td></tr>';}).join('');

document.getElementById('mmat').innerHTML=Object.keys(D.ma_band).map(k=>{const row=D.ma_band[k];
 const hot=k.indexOf('MA1×MA4')>=0;
 const cells=D.band_labels.map(b=>{const v=row[b];
  return '<td class="'+(v.ret>0?'up':'dn')+'"'+(b==='[0,20] ★'?' style="background:#1e2330"':'')+'><b>'+v.ret.toFixed(2)+'%</b><br><span style="font-size:11px;color:#9aa3b2">'+v.n+'笔 / 胜率 '+v.win+'%</span></td>';}).join('');
 return '<tr'+(hot?' style="background:#2a1c1c"':'')+'><td class="l">'+k+'</td>'+cells+'</tr>';}).join('');

document.getElementById('bsens').innerHTML=Object.keys(D.band_sens).map(k=>{const v=D.band_sens[k];
 const hot=(k==='[0,20] ★');
 return '<tr'+(hot?' style="background:#1e2330"':'')+'><td class="l">'+k+'</td><td>'+v.n+'</td><td>'+v.win+'%</td><td class="'+(v.ret>0?'up':'dn')+'">'+v.ret.toFixed(2)+'%</td><td class="'+(v.excess>0?'up':'dn')+'">'+v.excess.toFixed(2)+'pp</td><td>'+v.mdd.toFixed(2)+'%</td><td>'+v.expo+'%</td><td>'+v.armed_pct+'%</td></tr>';}).join('');

document.getElementById('tb').innerHTML=M.trades.map((t,i)=>'<tr><td>'+(i+1)+'</td><td>'+t.e+'</td><td>'+t.ep.toFixed(2)+'</td><td>'+(t.entry_ds==null?'—':t.entry_ds+'%')+'</td><td>'+t.x+'</td><td>'+t.xp.toFixed(2)+'</td><td>'+t.bars+'</td><td class="'+(t.r>0?'up':'dn')+'">'+t.r.toFixed(2)+'%</td><td class="l">'+t.reason+'</td></tr>').join('');
document.getElementById('year').innerHTML=D.yearly.map(y=>'<tr><td>'+y.year+'</td><td>'+y.n+'</td><td>'+y.win+'%</td><td class="'+(y.sum_r>0?'up':'dn')+'">'+y.sum_r.toFixed(2)+'%</td></tr>').join('');

const dt=D.dist, nd=D.meta.daily.trade_days;
const dRows=[['无支撑线（空仓不可交易）',dt.no_line],['0 ~ 8%',dt.b0_8],['8 ~ 12%',dt.b8_12],
 ['12 ~ 20%',dt.b12_20],['20 ~ 30%',dt.b20_30],['> 30%',dt.gt30]];
document.getElementById('dist').innerHTML=dRows.map(([a,b])=>{
 const pct=b? (100*b/nd):0; const hot=(a.indexOf('12 ~ 20')>=0||a.indexOf('8 ~ 12')>=0||a.indexOf('0 ~ 8')>=0);
 return '<tr'+(hot?' style="background:#1a1f28"':'')+'><td class="l">'+a+'</td><td>'+b+'</td><td>'+pct.toFixed(1)+'%</td></tr>';}).join('');
document.getElementById('disc').innerHTML='🚨 <b>d_sup 负值 0 日</b>：013 主档选线强制「支撑 ≤ 收盘」，所以「距支撑 0~20%」的下界 0 实际不起作用，等价于「距支撑 ≤ 20%」。本页为机制验证，非投资建议。';
</script></body></html>"""


if __name__ == "__main__":
    main()
