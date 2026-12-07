#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GAPSEG-001：真空窗内「端点折线 + 中线」能不能判断方向？

用户口径（2026-12-06 五十一轮）：
> 空窗期内，把里面所有高低点用缠论线段相连，然后从正中间画一条线，
> 对比围住空间，判断方向。

落成可算的定义（写死在本文件，改动即换口径，须改编号）：

  窗口 W = [c0, T]
      c0 = 末次 M5×72 交叉所在索引（金叉/死叉都算），T = 观察日；
      只看 age72 = T − c0 > --age-min 的「真空窗」T 点（新端点尚未出生）。

  折线 S
      取 raw[:T+1] 的日K缠论端点（P.build_endpoints，顶取 high / 底取 low），
      保留 c0 <= t <= T 的端点，按 t 升序连成折线；端点之间线性插值，
      首端点之前 / 末端点之后按该端点价水平延伸 ⇒ 得逐日序列 S[c0..T]。
      （端点不足 --min-eps 个则该 T 点弃用：画不出「围住的空间」）

  中线 M（三种定义，一次全测，谁赢用谁）
      geo : (max(S) + min(S)) / 2      —— 折线围住空间的**几何正中**（用户字面）
      hl  : (max(high) + min(low)) / 2 —— 真实K线围住空间的中心
      med : median(端点价)              —— 端点中位价

  围住空间的上下对比（偏斜）
      A_up = Σ (S − M)  for S > M      A_dn = Σ (M − S)  for S < M
      skew = (A_up − A_dn) / (A_up + A_dn) ∈ [−1, 1]     > 0 偏多
      bias = (mean(S) − M) / M × 100 %                   有符号重心偏移

判据（事先声明，五条全过才算「能判断方向」）
  J1 方向命中 ≥ 55%（5 折逐 T 汇总，硬币 50%）
  J2 单调性：skew 五分箱的 fwd20 均值最高箱 − 最低箱 ≥ +2.0pp
  J3 逐标稳健：方向命中 ≥ 52% 的标的 ≥ 14/20
  J4 时间一致：early / late 两段方向命中都 ≥ 53%
  J5 非特例：打乱 200 次随机基准，实测 − 基准 ≥ +2.0pp

对照（防止「其实是别的东西在起作用」）
  pos  = close/M − 1（中线位置，%）
  slope= 折线回归斜率，%/日（趋势方向）
  brk20= 20 日内是否跌破 M5×72 支撑延长线（真空窗真正关心的风险）

🚨 前视红线：每个 T 只用 raw[:T+1]，端点/交叉/中线全部在 T 时刻可算，
   后续只用 fwd 做标签，不回灌。
🚨 口径：描述器评测，不进回测、不产买卖指令。
🚨 三件套：≥20 标 + 时间分半 + 逐 T 配对，缺一视为选择偏差。

用法：
  python3 scripts/probe_gap_segment.py                       # 20 标全量
  python3 scripts/probe_gap_segment.py --symbols 002273,600309 --step 20
  python3 scripts/probe_gap_segment.py --age-min 60 --tag _age60
"""
from __future__ import annotations

import argparse
import json
import random
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as P            # noqa: E402
import build_rolling_trendline_backtest as B  # noqa: E402

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
SYMS = ("000001", "000651", "000858", "002230", "002273", "002415", "002594", "600019",
        "600030", "600036", "600276", "600309", "600369", "600406", "600519", "600585",
        "600887", "601166", "601318", "601899")
MIDS = ("geo", "hl", "med")


# ══════════════════════════════════════════════════════════════════════════
# 基础件
# ══════════════════════════════════════════════════════════════════════════
def build_pair(raw, mf, ms, eps=None):
    if eps is None:
        eps = P.build_endpoints(raw)
    candles, crosses = B.build_synthetic_candles(raw, eps, mf, ms, confirm=P.FROZEN["ep_confirm"])
    syn = P.build_abc(candles, "realdate")
    pool = B.build_line_pool(raw, syn, max_skip=P.FROZEN["pool_max_skip"])
    lines = B.make_lines_pool(raw, pool, enforce_order=True, pick="tight")
    return {"crosses": crosses, "lines": lines}


def sup_of(stx):
    ln = stx["lines"][-1] if stx["lines"] else None
    if not ln or not ln.get("sup"):
        return None
    return ln["sup"]["px"], (ln["sup"].get("slope") or 0.0)


def seg_series(win_eps, c0, T):
    """端点折线逐日序列（长度 T-c0+1）；端点之间线性插值，两端水平延伸。"""
    ts = [e["t"] for e in win_eps]
    px = [e["price"] for e in win_eps]
    if not ts:
        return None
    out = []
    k = 0
    for j in range(c0, T + 1):
        if j <= ts[0]:
            out.append(px[0])
            continue
        if j >= ts[-1]:
            out.append(px[-1])
            continue
        while k + 1 < len(ts) and ts[k + 1] < j:
            k += 1
        if ts[k + 1] == ts[k]:
            out.append(px[k])
        else:
            f = (j - ts[k]) / (ts[k + 1] - ts[k])
            out.append(px[k] + f * (px[k + 1] - px[k]))
    return out


def skew_of(seg, mid):
    up = sum(x - mid for x in seg if x > mid)
    dn = sum(mid - x for x in seg if x < mid)
    tot = up + dn
    return (up - dn) / tot if tot > 0 else 0.0


def ols_slope(seg):
    """折线对时间做一元回归，返回每日斜率（价格单位/日）。"""
    n = len(seg)
    if n < 3:
        return 0.0
    xs = list(range(n))
    mx = (n - 1) / 2
    my = st.mean(seg)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, seg))
    den = sum((x - mx) ** 2 for x in xs)
    return num / den if den else 0.0


def fwd(closes, T, h):
    return 100 * (closes[T + h] / closes[T] - 1) if T + h < len(closes) else None


def first_break(closes, T, px, sl, horizon):
    n = len(closes)
    for j in range(1, horizon + 1):
        if T + j >= n:
            return None
        if closes[T + j] < px + sl * j:
            return j
    return None


# ══════════════════════════════════════════════════════════════════════════
# 逐 T 采样
# ══════════════════════════════════════════════════════════════════════════
def run(syms, step=20, horizon=20, age_min=20, min_eps=3):
    out = {}
    for sym in syms:
        raw = P.load_series(sym, "raw")
        n = len(raw)
        closes = [b["close"] for b in raw]
        rows = []
        for T in range(400, n - max(horizon, 60), step):
            epsT = P.build_endpoints(raw[: T + 1])
            stx = build_pair(raw[: T + 1], 5, 72, eps=epsT)
            cs = stx["crosses"]
            if not cs:
                continue
            c0 = cs[-1][2]
            age = T - c0
            if age <= age_min or c0 < 60:            # 窗口须完整、且慢线已预热
                continue
            win = [e for e in epsT if c0 <= e["t"] <= T]
            if len(win) < min_eps:
                continue
            seg = seg_series(win, c0, T)
            if not seg:
                continue
            hi_s, lo_s = max(seg), min(seg)
            bars = raw[c0: T + 1]
            hi_b = max(b["high"] for b in bars)
            lo_b = min(b["low"] for b in bars)
            meds = {
                "geo": (hi_s + lo_s) / 2,
                "hl": (hi_b + lo_b) / 2,
                "med": st.median([e["price"] for e in win]),
            }
            row = dict(T=T, date=raw[T]["date"], age=age, n_eps=len(win),
                       wlen=T - c0 + 1, close=closes[T],
                       f5=fwd(closes, T, 5), f20=fwd(closes, T, 20),
                       f60=fwd(closes, T, 60))
            for m in MIDS:
                md = meds[m]
                row[f"skew_{m}"] = round(skew_of(seg, md), 4)
                row[f"bias_{m}"] = round(100 * (st.mean(seg) - md) / md, 3) if md else None
                row[f"pos_{m}"] = round(100 * (closes[T] / md - 1), 3) if md else None
                row[f"mid_{m}"] = round(md, 3)
            row["slope"] = round(100 * ols_slope(seg) / meds["geo"], 4) if meds["geo"] else None
            row["width"] = round(100 * (hi_s - lo_s) / meds["geo"], 2) if meds["geo"] else None
            v = sup_of(stx)
            row["d72"] = round(100 * (closes[T] / v[0] - 1), 2) if v else None
            row["brk20"] = first_break(closes, T, v[0], v[1], 20) if v else None
            rows.append(row)
        out[sym] = rows
        print(f"  跑 {sym} … {len(rows)} 个真空窗 T 点", flush=True)
    return out


# ══════════════════════════════════════════════════════════════════════════
# 统计
# ══════════════════════════════════════════════════════════════════════════
BINS = [(-1.01, -0.30, "<-0.30"), (-0.30, -0.10, "-0.30~-0.10"),
        (-0.10, 0.10, "-0.10~+0.10"), (0.10, 0.30, "+0.10~+0.30"),
        (0.30, 1.01, ">+0.30")]


def dir_hit(rows, key, fkey="f20"):
    """skew 符号 vs 前瞻涨跌符号的一致率。返回 (hit%, n, 同向数)。"""
    ok = n = 0
    for r in rows:
        s, f = r.get(key), r.get(fkey)
        if s is None or f is None or s == 0 or f == 0:
            continue
        n += 1
        if (s > 0) == (f > 0):
            ok += 1
    return (100 * ok / n if n else None), n, ok


def binned(rows, key, fkey="f20"):
    res = []
    for lo, hi, lab in BINS:
        v = [r[fkey] for r in rows if r.get(key) is not None and r.get(fkey) is not None
             and lo <= r[key] < hi]
        res.append((lab, len(v), st.mean(v) if v else None))
    return res


def brk_rate(rows, filt):
    """跌破率：分母 = 所有有 f20 的有效样本（brk20 为 None 表示 horizon 内未跌破）。"""
    v = [r for r in rows if r.get("f20") is not None and "brk20" in r]
    sub = [r for r in v if filt(r)]
    return (100 * sum(1 for r in sub if r["brk20"] is not None) / len(sub) if sub else None), len(sub)


def rand_base(rows, key, fkey="f20", times=200, seed=42):
    pairs = [(r[key], r[fkey]) for r in rows
             if r.get(key) is not None and r.get(fkey) is not None and r[key] != 0 and r[fkey] != 0]
    if not pairs:
        return None
    random.seed(seed)
    hits = []
    for _ in range(times):
        sv = [p[0] for p in pairs]
        random.shuffle(sv)
        ok = sum(1 for s, f in zip(sv, [p[1] for p in pairs]) if (s > 0) == (f > 0))
        hits.append(100 * ok / len(pairs))
    return st.mean(hits)


def spearman(rows, ka, kb="f20"):
    pairs = [(r[ka], r[kb]) for r in rows
             if r.get(ka) is not None and r.get(kb) is not None]
    if len(pairs) < 30:
        return None

    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        rk = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            avg = (i + j) / 2 + 1
            for k in range(i, j + 1):
                rk[order[k]] = avg
            i = j + 1
        return rk

    ra = ranks([p[0] for p in pairs])
    rb = ranks([p[1] for p in pairs])
    ma, mb = st.mean(ra), st.mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    da = sum((x - ma) ** 2 for x in ra) ** 0.5
    db = sum((y - mb) ** 2 for y in rb) ** 0.5
    return num / (da * db) if da and db else None


D_BINS = [(0, 6, "d72 <6%"), (6, 12, "6~12%"), (12, 20, "12~20%"), (20, 1e9, ">20%")]


def split_seg(allrows, symrows):
    """按日期中位切 early / late。"""
    ds = sorted(r["date"] for r in allrows)
    if not ds:
        return [], []
    cut = ds[len(ds) // 2]
    early = [r for r in allrows if r["date"] <= cut]
    late = [r for r in allrows if r["date"] > cut]
    return early, late


# ══════════════════════════════════════════════════════════════════════════
# 报告
# ══════════════════════════════════════════════════════════════════════════
def report(out, horizon, age_min):
    allrows = [r for v in out.values() for r in v]
    print(f"\n{'═'*108}")
    print(f"L0 样本：age72>{age_min} 的真空窗 T 点 {len(allrows)} 个，覆盖 {len(out)} 标的")
    if not allrows:
        print("  样本为空")
        return
    print(f"  age 中位 {st.median([r['age'] for r in allrows]):.0f} 日｜窗口端点中位 "
          f"{st.median([r['n_eps'] for r in allrows]):.0f} 个｜窗口长度中位 "
          f"{st.median([r['wlen'] for r in allrows]):.0f} 日")
    print(f"  d72 中位 {st.median([r['d72'] for r in allrows if r['d72'] is not None]):.1f}%"
          f"｜20 日内跌破延长线 {100*sum(1 for r in allrows if r['brk20'])/len(allrows):.1f}%")

    # L1 三种中线的偏斜分布 + 前瞻
    print(f"\n{'═'*108}\nL1 三种中线定义：偏斜五分箱 → 前瞻收益（f20 / f60）")
    for m in MIDS:
        print(f"\n  ── 中线 = {m} ──")
        print(f"  {'skew 箱':<14}{'n':>6}{'占比':>7}{'f20 均值':>10}{'f60 均值':>10}{'brk20':>8}")
        for lab, n, mu in binned(allrows, f"skew_{m}"):
            lo, hi = next((a, b) for a, b, l in BINS if l == lab)
            v60 = [r["f60"] for r in allrows if r.get("f60") is not None
                   and lo <= r[f"skew_{m}"] < hi]
            br, _ = brk_rate(allrows, lambda r, lo=lo, hi=hi, m=m: lo <= r[f"skew_{m}"] < hi)
            print(f"  {lab:<14}{n:>6}{100*n/len(allrows):>6.1f}%"
                  f"{(f'{mu:+.2f}' if mu is not None else '—'):>10}"
                  f"{(f'{st.mean(v60):+.2f}' if v60 else '—'):>10}"
                  f"{(f'{br:.1f}%' if br is not None else '—'):>8}")

    # L2 方向命中 + 对照 + 随机基准
    print(f"\n{'═'*108}\nL2 方向命中率（skew 符号 → f20 符号）｜对照 pos / slope｜随机基准")
    print(f"  {'度量':<14}{'命中':>8}{'n':>7}{'随机基准':>10}{'超额':>9}")
    for m in MIDS:
        h, n, _ = dir_hit(allrows, f"skew_{m}")
        rb = rand_base(allrows, f"skew_{m}")
        print(f"  {'skew_'+m:<14}{(f'{h:.1f}%' if h else '—'):>8}{n:>7}"
              f"{(f'{rb:.1f}%' if rb else '—'):>10}"
              f"{(f'{h-rb:+.1f}pp' if h and rb else '—'):>9}")
    for m in MIDS:
        # pos 有符号但非偏斜：用 0 切
        h, n, _ = dir_hit(allrows, f"pos_{m}")
        rb = rand_base(allrows, f"pos_{m}")
        print(f"  {'pos_'+m:<14}{(f'{h:.1f}%' if h else '—'):>8}{n:>7}"
              f"{(f'{rb:.1f}%' if rb else '—'):>10}"
              f"{(f'{h-rb:+.1f}pp' if h and rb else '—'):>9}")
    h, n, _ = dir_hit(allrows, "slope")
    rb = rand_base(allrows, "slope")
    print(f"  {'slope(折线)':<14}{(f'{h:.1f}%' if h else '—'):>8}{n:>7}"
          f"{(f'{rb:.1f}%' if rb else '—'):>10}"
          f"{(f'{h-rb:+.1f}pp' if h and rb else '—'):>9}")

    # L3 逐标
    for m in MIDS:
        print(f"\n{'═'*108}\nL3 逐标稳健（中线 = {m}，需 ≥52% 命中）")
        print(f"  {'标的':<9}{'样本':>5}{'命中':>8}{'skew中位':>10}{'age中位':>9}{'判定':>7}")
        good = tot = 0
        for sym, rows in out.items():
            if len(rows) < 10:
                continue
            h, n, _ = dir_hit(rows, f"skew_{m}")
            if h is None:
                continue
            tot += 1
            ok = h >= 52.0
            good += ok
            print(f"  {sym:<9}{len(rows):>5}{h:>7.1f}%"
                  f"{st.median([r[f'skew_{m}'] for r in rows]):>10.2f}"
                  f"{st.median([r['age'] for r in rows]):>9.0f}{('✅' if ok else '❌'):>7}")
        print(f"  → 达标 {good}/{tot}")

    # L4 时间分半
    early, late = split_seg(allrows, out)
    cut = max((r["date"] for r in early), default="—")
    print(f"\n{'═'*108}\nL4 时间分半（early ≤ {cut} < late）")
    print(f"  {'度量':<14}{'early 命中':>12}{'early n':>9}{'late 命中':>11}{'late n':>8}{'判定':>7}")
    for m in MIDS:
        he, ne, _ = dir_hit(early, f"skew_{m}")
        hl, nl, _ = dir_hit(late, f"skew_{m}")
        ok = he and hl and he >= 53 and hl >= 53
        print(f"  {'skew_'+m:<14}{(f'{he:.1f}%' if he else '—'):>12}{ne:>9}"
              f"{(f'{hl:.1f}%' if hl else '—'):>11}{nl:>8}{('✅' if ok else '❌'):>7}")
    he, ne, _ = dir_hit(early, "pos_geo")
    hl, nl, _ = dir_hit(late, "pos_geo")
    print(f"  {'pos_geo':<14}{(f'{he:.1f}%' if he else '—'):>12}{ne:>9}"
          f"{(f'{hl:.1f}%' if hl else '—'):>11}{nl:>8}")

    # L5 真空窗真正关心的风险：偏斜能否预判「跌破延长线」
    print(f"\n{'═'*108}\nL5 偏斜 vs 跌破 M5×72 支撑延长线（真空窗的核心风险）")
    print(f"  {'skew 箱':<14}{'n':>6}{'brk20 率':>10}{'跌破后 f20':>11}{'未跌破 f20':>11}")
    for lab, n, _ in binned(allrows, "skew_geo"):
        lo, hi = next((a, b) for a, b, l in BINS if l == lab)
        grp = [r for r in allrows if lo <= r["skew_geo"] < hi]
        br, _ = brk_rate(allrows, lambda r, lo=lo, hi=hi: lo <= r["skew_geo"] < hi)
        x = [r["f20"] for r in grp if r["brk20"] is not None and r["f20"] is not None]
        y = [r["f20"] for r in grp if r["brk20"] is None and r["f20"] is not None]
        print(f"  {lab:<14}{n:>6}{(f'{br:.1f}%' if br is not None else '—'):>10}"
              f"{(f'{st.mean(x):+.2f}' if x else '—'):>11}"
              f"{(f'{st.mean(y):+.2f}' if y else '—'):>11}")

    # L6 中线当弱势分界（close < mid 是否意味着后面更差）
    print(f"\n{'═'*108}\nL6 中线当弱势分界：close 在中线下方 → 后续是否更差")
    print(f"  {'中线':<6}{'下方 n':>8}{'下方 f20':>10}{'下方 brk':>9}"
          f"{'上方 n':>8}{'上方 f20':>10}{'上方 brk':>9}{'差(f20)':>9}")
    for m in MIDS:
        under = [r for r in allrows if r.get(f"pos_{m}") is not None and r[f"pos_{m}"] < 0]
        over = [r for r in allrows if r.get(f"pos_{m}") is not None and r[f"pos_{m}"] >= 0]
        fu = [r["f20"] for r in under if r["f20"] is not None]
        fo = [r["f20"] for r in over if r["f20"] is not None]
        bu, _ = brk_rate(allrows, lambda r, m=m: r.get(f"pos_{m}") is not None and r[f"pos_{m}"] < 0)
        bo, _ = brk_rate(allrows, lambda r, m=m: r.get(f"pos_{m}") is not None and r[f"pos_{m}"] >= 0)
        diff = (st.mean(fu) - st.mean(fo)) if fu and fo else None
        print(f"  {m:<6}{len(under):>8}{(f'{st.mean(fu):+.2f}' if fu else '—'):>10}"
              f"{(f'{bu:.1f}%' if bu is not None else '—'):>9}{len(over):>8}"
              f"{(f'{st.mean(fo):+.2f}' if fo else '—'):>10}"
              f"{(f'{bo:.1f}%' if bo is not None else '—'):>9}"
              f"{(f'{diff:+.2f}' if diff is not None else '—'):>9}")

    # L7 增量检验：skew 是不是只是「位置 d72」的代理？
    print(f"\n{'═'*108}\nL7 增量检验：按 d72 分层后 skew 还剩多少方向力"
          f"（Spearman skew~d72 = {spearman(allrows, 'skew_geo', 'd72') or 0:+.3f}）")
    print(f"  {'d72 层':<11}{'n':>6}{'geo 命中':>10}{'geo 超额':>10}"
          f"{'hl 命中':>9}{'hl 超额':>9}{'f20 均值':>10}")
    for lo, hi, lab in D_BINS:
        sub = [r for r in allrows if r.get("d72") is not None and lo <= r["d72"] < hi]
        if len(sub) < 30:
            print(f"  {lab:<11}{len(sub):>6}   样本不足")
            continue
        hg, _, _ = dir_hit(sub, "skew_geo")
        hh, _, _ = dir_hit(sub, "skew_hl")
        rg = rand_base(sub, "skew_geo")
        rh = rand_base(sub, "skew_hl")
        fu = [r["f20"] for r in sub if r["f20"] is not None]
        print(f"  {lab:<11}{len(sub):>6}{hg:>9.1f}%{hg-rg:>+9.1f}pp"
              f"{hh:>8.1f}%{hh-rh:>+8.1f}pp{st.mean(fu):>10.2f}")

    # L8 增量检验：close<mid 的 brk 优势是不是只是「价格低、离线近」？
    print(f"\n{'═'*108}\nL8 增量检验：同一 d72 层内，close 在中线下方还能不能加出 brk 风险")
    print(f"  {'d72 层':<11}{'n':>6}{'下 brk':>9}{'上 brk':>9}{'Δbrk':>9}"
          f"{'下 f20':>9}{'上 f20':>9}{'下 n':>7}{'上 n':>7}")
    for lo, hi, lab in D_BINS:
        sub = [r for r in allrows if r.get("d72") is not None and lo <= r["d72"] < hi
               and r.get("pos_hl") is not None]
        if len(sub) < 30:
            print(f"  {lab:<11}{len(sub):>6}   样本不足")
            continue
        bu, nu = brk_rate(sub, lambda r: r["pos_hl"] < 0)
        bo, no = brk_rate(sub, lambda r: r["pos_hl"] >= 0)
        fu = [r["f20"] for r in sub if r["pos_hl"] < 0 and r["f20"] is not None]
        fo = [r["f20"] for r in sub if r["pos_hl"] >= 0 and r["f20"] is not None]
        print(f"  {lab:<11}{len(sub):>6}"
              f"{(f'{bu:.1f}%' if bu is not None else '—'):>9}"
              f"{(f'{bo:.1f}%' if bo is not None else '—'):>9}"
              f"{(f'{bu-bo:+.1f}pp' if bu is not None and bo is not None else '—'):>9}"
              f"{(f'{st.mean(fu):+.2f}' if fu else '—'):>9}"
              f"{(f'{st.mean(fo):+.2f}' if fo else '—'):>9}{nu:>7}{no:>7}")
    ws = sorted(r["width"] for r in allrows if r.get("width") is not None)
    if len(ws) >= 40:
        qs = [ws[int(len(ws) * k)] for k in (0.25, 0.5, 0.75)]
        print(f"\n{'═'*108}\nL9 围住空间的宽度（max−min 相对中线，%）：中位 {st.median(ws):.1f}%，"
              f"四分位 {qs[0]:.1f} / {qs[1]:.1f} / {qs[2]:.1f}%")
        print(f"  {'宽度层':<18}{'n':>6}{'f20 均值':>10}{'f60 均值':>10}{'brk20':>8}{'skew 中位':>11}")
        edges = [(0, qs[0], f"≤{qs[0]:.1f}%"), (qs[0], qs[1], f"{qs[0]:.0f}~{qs[1]:.0f}%"),
                 (qs[1], qs[2], f"{qs[1]:.0f}~{qs[2]:.0f}%"), (qs[2], 1e9, f">{qs[2]:.0f}%")]
        for lo, hi, lab in edges:
            grp = [r for r in allrows if r.get("width") is not None and lo <= r["width"] < hi]
            if not grp:
                continue
            f2 = [r["f20"] for r in grp if r["f20"] is not None]
            f6 = [r["f60"] for r in grp if r["f60"] is not None]
            br, _ = brk_rate(allrows, lambda r, lo=lo, hi=hi: r.get("width") is not None
                             and lo <= r["width"] < hi)
            sk = [r["skew_geo"] for r in grp if r.get("skew_geo") is not None]
            print(f"  {lab:<18}{len(grp):>6}"
                  f"{(f'{st.mean(f2):+.2f}' if f2 else '—'):>10}"
                  f"{(f'{st.mean(f6):+.2f}' if f6 else '—'):>10}"
                  f"{(f'{br:.1f}%' if br is not None else '—'):>8}"
                  f"{(f'{st.median(sk):+.2f}' if sk else '—'):>11}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=None)
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--horizon", type=int, default=20)
    ap.add_argument("--age-min", type=int, default=20)
    ap.add_argument("--min-eps", type=int, default=3)
    ap.add_argument("--tag", default="_s20")
    args = ap.parse_args()
    syms = tuple(x.strip() for x in args.symbols.split(",")) if args.symbols else SYMS
    print(f"端点折线+中线探针：{len(syms)} 标的｜step={args.step}｜age72>{args.age_min}"
          f"｜端点≥{args.min_eps}")
    out = run(syms, args.step, args.horizon, args.age_min, args.min_eps)
    report(out, args.horizon, args.age_min)
    p = META / f"gap-segment-scan{args.tag}.json"
    p.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"\n→ 已写 {p}")


if __name__ == "__main__":
    main()
