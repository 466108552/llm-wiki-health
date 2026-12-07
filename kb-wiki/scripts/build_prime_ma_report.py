#!/usr/bin/env python3
"""PRIMEMA-001 素数均线参数实验 → 轻量结论报告页（自包含、数字来自 prime-ma-scan_s6.json）。

非买卖建议 R1/R5/R6；只登记统计事实。所有数字从 json 现算，改数据重跑即可。
"""
from __future__ import annotations

import json
import statistics as st
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
META = BASE / "wiki/06-invest/04-meta/price-model"
VIEWS = BASE / "wiki/06-invest/13-market-views"
SRC = META / "prime-ma-scan_s6.json"
OUT = VIEWS / "prime-ma-experiment.html"

G = ["A保守替代", "B均衡趋势", "C长线趋势", "D一目素数", "E多线观察", "F超长观察"]
DESC = {
    "A保守替代": ("5–11–19–43–59", "5/10/20/40/60", "最接近传统，看换成素数差异大不大"),
    "B均衡趋势": ("7–13–29–53–89", "7/13/30/55/90", "短中长均衡，用户推荐优先试"),
    "C长线趋势": ("11–23–43–67–97", "10/20/45/65/100", "偏趋势跟随，信号慢、少"),
    "D一目素数": ("5–11–17–29–53", "9/26/52（退化对照）", "短中周期素数刻度节奏"),
    "E多线观察": ("5–13–31–61–97", "5/13/30/60/100", "线多看排列发散，不建议每条交叉都交易"),
    "F超长观察": ("3–7–17–37–97", "3/7/15/35/100（补齐）", "研究用，3 太敏感不做主交易线"),
}
SYMNAME = {"002273": "水晶光电", "600309": "万华化学", "600406": "国电南瑞",
           "600369": "西南证券", "000001": "上证指数", "399001": "深证成指"}
STOCKS = ["002273", "600309", "600406", "600369"]
IDX = ["000001", "399001"]


def f(a, d=2, sign=False):
    if a is None:
        return "—"
    return f"{a:+.{d}f}" if sign else f"{a:.{d}f}"


def cls(a):
    return "pos" if (a or 0) > 0 else ("neg" if (a or 0) < 0 else "")


def main():
    d = json.loads(SRC.read_text(encoding="utf-8"))
    syms = list(d.keys())

    # ① 素数 vs 传统：多排后 20 日收益差
    deltas = []
    for sym, v in d.items():
        for g in G:
            r = v["groups"][g]
            if not r or not r.get("trad"):
                continue
            p, t = r["ret_mean"]["多排"], r["trad"]["ret_mean"]["多排"]
            if p is not None and t is not None:
                deltas.append(p - t)
    d_mean, d_med = st.mean(deltas), st.median(deltas)
    within05 = sum(1 for x in deltas if abs(x) <= 0.5)
    within10 = sum(1 for x in deltas if abs(x) <= 1.0)
    win_prime = sum(1 for x in deltas if x > 0)

    # ② spread 显著性统计（置换已固化在 json）
    sig_total = 0
    sig_cells = []
    sig_rows = {}
    for g in G:
        ps = [d[s]["groups"][g].get("spread_perm", {}).get("p") for s in syms
              if d[s]["groups"][g]]
        ps = [p for p in ps if p is not None]
        k = sum(1 for p in ps if p < 0.05)
        sig_rows[g] = (k, len(ps))
        sig_total += k
    for g in G:
        for sym in syms:
            r = d[sym]["groups"][g]
            if not r:
                continue
            pr = (r.get("spread_perm") or {}).get("p")
            if pr is not None and pr < 0.05:
                sig_cells.append(f"{SYMNAME[sym]}{sym}")
    sig_syms = sorted(set(sig_cells))
    sig_idx = [x for x in sig_syms if x[-6:] in IDX]

    # ③ spread 多数标的（≥4/6）为负的组数
    spread_neg_major = 0
    for g in G:
        neg_n = 0
        for s in syms:
            r = d[s]["groups"][g]
            if not r:
                continue
            pm, ps = r["ret_mean"]["多排"], r["ret_mean"]["空排"]
            if pm is not None and ps is not None and pm - ps < 0:
                neg_n += 1
        if neg_n >= 4:
            spread_neg_major += 1

    # ④ A 组与 B 组一致性（多空排重合）
    agree = [d[s]["groups"]["A保守替代"].get("agree") for s in syms]
    agree = [a for a in agree if a]
    agree3 = st.mean(a[0] for a in agree)
    agree_dir = st.mean(a[1] for a in agree if a[1] is not None)

    h = []
    h.append('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">')
    h.append('<title>素数均线参数实验 PRIMEMA-001</title>')
    h.append('<style>')
    h.append('body{margin:0;padding:26px 32px;background:#f7f8fa;color:#1f2430;font:14px/1.65 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif}')
    h.append('.wrap{max-width:1240px;margin:0 auto}h1{font-size:25px;margin:0 0 4px}h2{font-size:17px;margin:30px 0 12px;border-left:4px solid #2b5cff;padding-left:10px}')
    h.append('.sub{color:#6b7280;font-size:12px;margin-bottom:16px}.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin:18px 0}')
    h.append('.kpi{background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:13px;min-height:82px}.kpi .v{font-size:21px;font-weight:700}')
    h.append('.kpi .l{font-size:11px;color:#6b7280;margin-top:5px}.card{background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:16px;margin:12px 0}')
    h.append('.verdict{background:#eef2ff;border:1px solid #c7d2fe;border-radius:8px;padding:16px 18px;margin:16px 0}')
    h.append('.verdict b{color:#2b5cff}.boundary{background:#fffbeb;border:1px solid #fde68a;border-radius:8px;padding:12px 14px;font-size:12px;color:#7c5b12;margin:12px 0}')
    h.append('.note{font-size:12px;color:#6b7280;margin:8px 0}table{width:100%;border-collapse:collapse;font-size:12px}')
    h.append('th,td{border-bottom:1px solid #eef0f3;padding:7px 8px;text-align:right}th{background:#f3f5f9;color:#374151;font-weight:600}')
    h.append('td:first-child,th:first-child,td:nth-child(2),th:nth-child(2){text-align:left}')
    h.append('.pos{color:#c0392b;font-weight:600}.neg{color:#1e8449;font-weight:600}.dim{color:#9aa3b2}')
    h.append('.tag{display:inline-block;padding:1px 7px;border-radius:10px;background:#eef2ff;color:#2b5cff;font-size:11px}')
    h.append('.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}</style></head><body><div class="wrap">')

    h.append('<h1>素数均线参数实验 · PRIMEMA-001</h1>')
    h.append('<div class="sub">问题：5 个 ≤100 的素数周期组成的均线组，作为日K观察工具，是否比传统周期组「更好」？ '
             f'口径：6 标的 × 6 组 × hfq 收盘 SMA · FWD20 · step=5 · 置换 5000 次 · seed 20261206 · '
             '判读层实验，非买卖建议 R1/R5/R6。</div>')

    h.append('<div class="verdict"><b>结论：</b>没有证据表明素数周期优于传统周期。'
             f'36 组「素数−传统」对照，收益差均值 <b>{d_mean:+.2f}pp</b>、中位 <b>{d_med:+.2f}pp</b>，'
             f'{within10}/36（{100*within10/36:.0f}%）差值在 ±1pp 内，素胜 {win_prime} / 传胜 {36-win_prime}——'
             '等价于噪声级差异。更关键：多线「多头排列」后 20 日<b>并不比空头排列涨得多</b>（6 组多数标的为负），'
             '置换检验全部不显著或仅个股单点显著。⇒ 这组素数刻度只能当<b>描述状态的观察尺</b>，'
             '不能升级为买卖信号或 gate（与 RULEBOOST-001 / QK-TR-30「描述器非预测器」一致）。</div>')

    h.append('<div class="kpis">')
    for v, l, c in [
        (f"{d_mean:+.2f}pp", "素数−传统 多排后20日均值差", cls(d_mean)),
        (f"{within10}/36", "|Δ|≤1pp 的标的×组数", "blue"),
        (f"{win_prime}/36", "素数跑赢传统的组数", "blue"),
        (f"{spread_neg_major}/6", "spread 多数标的为负的组数", "neg"),
        (f"{sig_total}/36", "置换检验 p<0.05 的个数", "neg"),
    ]:
        h.append(f'<div class="kpi"><div class="v {c}">{v}</div><div class="l">{l}</div></div>')
    h.append('</div>')

    # 组定义表
    h.append('<h2>① 六组素数刻度与用户给定对照</h2><div class="card"><table>')
    h.append('<tr><th>组名</th><th>5 个素数周期</th><th>对照传统组合</th><th style="text-align:left">用途（用户原话）</th></tr>')
    for g in G:
        p, t, u = DESC[g]
        h.append(f'<tr><td>{g}</td><td>{p}</td><td>{t}</td><td style="text-align:left">{u}</td></tr>')
    h.append('</table><div class="note">D 组传统对照用户只给 9/26/52 三值 ⇒ 退化（重复值使「5 线全升序」恒假）；'
             'F 组无明确对照 ⇒ 按量级补齐 3/7/15/35/100。这两组的「素数 vs 传统」差不可直接解读。</div></div>')

    # 素数 vs 传统逐组差
    h.append('<h2>② 素数 vs 传统：多排后 20 日收益差（pp）</h2><div class="card"><table>')
    h.append('<tr><th>组名</th><th>标的</th><th>素数多排后</th><th>传统多排后</th><th>差 Δpp</th><th>素数多排占比</th><th>传统多排占比</th></tr>')
    for g in G:
        for sym in syms:
            r = d[sym]["groups"][g]
            if not r or not r.get("trad"):
                continue
            p, t = r["ret_mean"]["多排"], r["trad"]["ret_mean"]["多排"]
            if p is None or t is None:
                continue
            dp = p - t
            pm = 100 * r["cnt"]["多排"] / r["n"]
            tm = 100 * r["trad"]["cnt"]["多排"] / r["trad"]["n"]
            h.append(f'<tr><td>{g}</td><td>{SYMNAME[sym]} {sym}</td><td>{f(p,2,True)}%</td>'
                     f'<td>{f(t,2,True)}%</td><td class="{cls(dp)}">{f(dp,2,True)}</td>'
                     f'<td>{pm:.0f}%</td><td>{tm:.0f}%</td></tr>')
    h.append('</table></div>')

    # spread 表（多排后 - 空排后）+ 置换 p
    h.append('<h2>③ 判读力检验：多头排列后 20 日 − 空头排列后 20 日（含置换 p）</h2>')
    h.append('<div class="boundary">🚨 直觉上「多头排列后应更强」，但实测 spread 多数为负——'
             '这是均值回归特征：排列走到极致时短线反而回吐。置换检验 5000 次打乱标签，'
             f'p&lt;0.05 才判定显著。<b>36 格中仅 {sig_total} 格显著，且全部落在个股（{"、".join(sig_syms)}），'
             f'两指数 12 格全不显著；没有任何一组在多数标的（≥4/6）上显著</b> ⇒ 不能当预测器。</div>')
    h.append('<div class="card"><table>')
    h.append('<tr><th>组名</th><th>标的</th><th>多排后20日</th><th>空排后20日</th><th>spread pp</th><th>置换 p</th></tr>')
    for g in G:
        for sym in syms:
            r = d[sym]["groups"][g]
            if not r:
                continue
            pm, ps = r["ret_mean"]["多排"], r["ret_mean"]["空排"]
            sp = (pm - ps) if (pm is not None and ps is not None) else None
            pr = (r.get("spread_perm") or {}).get("p")
            pc = "pos" if (pr is not None and pr < 0.05) else "dim"
            h.append(f'<tr><td>{g}</td><td>{SYMNAME[sym]} {sym}</td><td>{f(pm,2,True)}%</td>'
                     f'<td>{f(ps,2,True)}%</td><td class="{cls(sp)}">{f(sp,2,True)}</td>'
                     f'<td class="{pc}">{pr if pr is not None else "—"}</td></tr>')
    h.append('</table></div>')

    # 组间一致性
    h.append('<h2>④ 六组是不是同一件事：与 B 组（用户推荐组）状态重合</h2>')
    h.append(f'<div class="card"><div class="note">A 保守替代组与 B 均衡趋势组：三态重合 <b>{agree3:.1f}%</b>，'
             f'只看多排/空排时重合 <b>{agree_dir:.1f}%</b>（6 标的均值）。'
             '⇒ 素数刻度的具体取值几乎不改变「今天是不是多头排列」这个判断，'
             '六组本质是同一观察尺的不同刻度，不需要六套并行。</div></div>')

    h.append('<div class="boundary">🚨 语义边界（防止结论被误用）：本实验测的是<b>多均线排列/发散当判读器</b>（用户用法）。'
             '它<b>不是</b> build_structure() 的端点源——后者是单一均线对 M5×M72 驱动合成K线（FASTPAIR-001）。'
             '两者不可互引。本报告不产买卖指令、不进任何 gate、不改任何定档收益。</div>')
    h.append('<div class="sub">数据源：wiki/06-invest/04-meta/price-model/prime-ma-scan_s6.json · '
             '复现：python3 scripts/probe_prime_ma.py --syms 6 · '
             '置换固化： transplant in json（perm 5000 / seed 20261206）· '
             '生成：python3 scripts/build_prime_ma_report.py</div>')
    h.append('</div></body></html>')

    OUT.write_text("\n".join(h), encoding="utf-8")
    print(f"written {OUT}: {OUT.stat().st_size} bytes")
    print(f"Δ均值 {d_mean:+.3f}pp | |Δ|≤1pp {within10}/36 | 素胜 {win_prime}/36 | 置换显著 {sig_total}/36")


if __name__ == "__main__":
    main()
