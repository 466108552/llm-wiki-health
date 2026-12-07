#!/usr/bin/env python3
"""用「当下已出生线的波动」造一条末端线（WAVELINE-001）。

背景（用户 2026-12-06 五十四轮原话）：
    「未端没有出来之前，能不能用当下出来的线的波动，造一根线，和未端点相连，用于分析」

与 GAPFILL-001（V0~V11）的区别：
    GAPFILL 的变体全是「换哪一条现成的线」——日K双底、交叉前锚、ATR、MA20、重锚。
    本轮换的是**自由度**：锚点固定 = 最后一个日K底端点（「和未端点相连」的字面实现），
    只把**斜率/线位**交给「当下已出生线」的统计量 ⇒ 造出一条原本不存在的线。

🚨 前视红线：只用 raw[:T+1]，只用 cdy <= T 的线（C 端点已出生）。
🚨 线池里的老线外推会掉到 0 以下，必须过滤成 close×[0.2, 3.0]。

候选（全部锚在最后日K底端点，除 V0/V4 基线）：

    V0 引擎末端 sup 斜率延长      —— 现状基线（GAPFILL 的 V0）
    V4 交叉后至今最低价（水平）    —— 灾难底线基线（GAPFILL 的 V4）
    W1 近期线斜率中位             —— slope = median(slopes of lines born in last 250 bars)
    W2 近期线斜率 P25             —— 同集合偏保守一侧（更平/更缓）
    W3 近期线位中位（水平）        —— level = median(px at T of same set)，不取斜率
    W4 近期线位 P20（水平）        —— 同集合下沿
    W5 波动锥下沿                 —— 末端点 − 1.0×σ20×√(T−t_b)，σ20 = 20 日日收益标准差

判据**事先声明**（写死在本文件，禁止事后调整）：

    J0 非换名    ：至少 70% 的 T 点与 V0 位置差 ≥ 2%（否则视为 V0 换名，不进入判据）
    J1 距离有效  ：d_now 中位落在 GAPFILL 唯一有效区 [6%, 12%)，或 d_ok% 比 V0 提升 > 5pp
    J2 稳定性    ：drift 中位 ≤ V0 drift + 1.0
    J3 不劣化    ：brk20 ≤ V0 brk20 + 10pp，且 after20 ≥ V0 after20 − 2pp
    J4 逐标稳健  ：≥ 14/20 标的同过 J1~J3
    J5 时间一致  ：early / late 两段对 J1~J3 判定同号

用法：python3 scripts/probe_wave_line.py [--step 20] [--tag _s20] [--symbols 002273,600309]
"""
from __future__ import annotations

import argparse
import bisect
import json
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_trendline_pipeline as P            # noqa: E402

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
SYMS = ("000001", "000651", "000858", "002230", "002273", "002415", "002594", "600019",
        "600030", "600036", "600276", "600309", "600369", "600406", "600519", "600585",
        "600887", "601166", "601318", "601899")

VARS = ["V0引擎延长", "V4交叉后新低",
        "W1近期斜率中位", "W2近期斜率P25", "W3近期线位中位", "W4近期线位P20",
        "K0末端点裸线", "K05波动锥", "K10波动锥", "K15波动锥", "K20波动锥"]
CAND = VARS[2:]
KVARS = [("K0末端点裸线", 0.0), ("K05波动锥", 0.5), ("K10波动锥", 1.0),
         ("K15波动锥", 1.5), ("K20波动锥", 2.0)]
SANE = (0.30, 3.00)       # 线外推价须落在 close×[0.30, 3.00] 内，否则是历史废线
DIST_BINS = [(None, 3), (3, 6), (6, 12), (12, None)]
DIST_LAB = ["<3%", "3~6%", "6~12%", ">12%"]


def dbin_of(d):
    for (lo, hi), lab in zip(DIST_BINS, DIST_LAB):
        if (lo is None or d >= lo) and (hi is None or d < hi):
            return lab
    return DIST_LAB[-1]


def pctl(v, q):
    if not v:
        return None
    s = sorted(v)
    k = max(0, min(len(s) - 1, int(round((len(s) - 1) * q))))
    return s[k]


def alive_pool(st_, T, close):
    """当下仍有效的支撑线集合：C 端点已出生、外推价不离谱。
    返回 (px, slope, cdy, rel_slope)，rel_slope = 斜率/线位 = 每日 % —— 跨价位、跨年代可比。"""
    out = []
    lo, hi = SANE[0] * close, SANE[1] * close
    for ln in st_["pool"]["bottom"]:
        cdy = ln.get("cdy")
        if cdy is None or cdy > T:
            continue
        sl = ln.get("slope") or 0.0
        px = ln["C"]["price"] + sl * (T - cdy)
        if not (lo <= px <= hi):
            continue
        out.append((px, sl, cdy, sl / px if px else 0.0))
    return out


def last_bottom(eps, T):
    bots = [e for e in eps if e["kind"] == "bottom" and e["t"] <= T]
    return bots[-1] if bots else None


def v4_line(raw, cross_t, T):
    if cross_t is None or T <= cross_t:
        return None
    seg = raw[cross_t + 1: T + 1]
    if not seg:
        return None
    lo_i = min(range(len(seg)), key=lambda i: seg[i]["low"])
    return seg[lo_i]["low"], 0.0, cross_t + 1 + lo_i


def sigma20(raw, T, base):
    """最近 20 根日收益标准差 × base ⇒ 一个波动单位（价格单位）。前视安全。"""
    if T < 21:
        return None
    rs = []
    for k in range(T - 19, T + 1):
        c1 = raw[k - 1]["close"]
        if c1:
            rs.append(raw[k]["close"] / c1 - 1)
    if len(rs) < 5:
        return None
    return st.pstdev(rs) * base


def variants_at(st_, raw, T, cross_t):
    """返回 name -> (px, slope, anchor_t)。全部只用 raw[:T+1] 的信息。"""
    v = {}
    ln = st_["lines"][-1] if st_["lines"] else None
    v["V0引擎延长"] = (ln["sup"]["px"], ln["sup"].get("slope") or 0.0, None) if ln and ln.get("sup") else None
    v["V4交叉后新低"] = v4_line(raw, cross_t, T)

    pool = alive_pool(st_, T, raw[T]["close"])
    b = last_bottom(st_["eps"], T)
    if b and pool:
        tb, pb = b["t"], b["price"]
        rels = [x[3] for x in pool]
        for name, q, mode in (("W1近期斜率中位", 0.50, "slope"), ("W2近期斜率P25", 0.25, "slope"),
                              ("W3近期线位中位", 0.50, "px"), ("W4近期线位P20", 0.20, "px")):
            if mode == "slope":
                r = pctl(rels, q)
                v[name] = (pb * (1 + r * (T - tb)), pb * r, tb)
            else:
                v[name] = (pctl([x[0] for x in pool], q), 0.0, None)
        sg = sigma20(raw, T, pb)
        for name, k in KVARS:
            v[name] = (pb - k * sg * ((T - tb) ** 0.5), 0.0, tb) if sg or k == 0.0 else None
    else:
        for k in CAND:
            v[k] = None
    return v, len(pool)


def eval_line(closes, T, px, sl, horizon):
    n = len(closes)
    if px is None or px <= 0:
        return None
    c0 = closes[T]
    brk = None
    for j in range(1, horizon + 1):
        if T + j >= n:
            break
        if closes[T + j] < px + sl * j:
            brk = j
            break
    after = dd = None
    if brk:
        j2 = min(T + brk + horizon, n - 1)
        after = 100 * (closes[j2] / closes[T + brk] - 1)
        seg = closes[T + brk: j2 + 1]
        if seg:
            dd = 100 * (min(seg) / closes[T + brk] - 1)
    return dict(d=100 * (c0 / px - 1), brk=brk is not None, after=after, dd=dd,
                px=px, sl=sl)


def run(syms, step=20, horizon=20):
    rows = {}     # sym -> list of dict(per T)
    npool = {}
    for sym in syms:
        raw = P.load_series(sym, "raw")
        n = len(raw)
        closes = [b["close"] for b in raw]
        dates = [b["date"] for b in raw]
        # 交叉索引（只为截断，逐 T 用 bisect 保证前视安全）
        st_all = P.build_structure(raw, pick="tight")
        ci = sorted({dates.index(c["cross_date"]) for c in st_all["candles"]
                     if c["cross_date"] in set(dates)})
        out = []
        cnt_pool = []
        for T in range(400, n - 2 * horizon, step):
            k = bisect.bisect_right(ci, T)
            if k == 0:
                continue
            cross_t = ci[k - 1]
            st_ = P.build_structure(raw[: T + 1], pick="tight")
            v, np_ = variants_at(st_, raw, T, cross_t)
            cnt_pool.append(np_)
            if not v.get("V0引擎延长"):
                continue
            r0 = eval_line(closes, T, v["V0引擎延长"][0], v["V0引擎延长"][1], horizon)
            if not r0:
                continue
            # T+20 同口径重建（判 drift）
            T2 = T + horizon
            k2 = bisect.bisect_right(ci, T2)
            st2 = P.build_structure(raw[: T2 + 1], pick="tight")
            v2, _ = variants_at(st2, raw, T2, ci[k2 - 1] if k2 else None)
            rec = dict(date=dates[T], T=T, cross_t=cross_t, age=T - cross_t, v0=r0,
                       rel0=100 * v["V0引擎延长"][1] / closes[T], vs={})
            for name in VARS:
                x = v.get(name)
                if not x or not x[0] or x[0] <= 0:
                    continue
                r = eval_line(closes, T, x[0], x[1], horizon)
                if not r:
                    continue
                x2 = v2.get(name)
                dft = None
                if x2 and x2[0] and x2[0] > 0:
                    proj = x[0] + x[1] * horizon
                    dft = 100 * abs(proj - x2[0]) / closes[T2]
                r["drift"] = dft
                r["age"] = (T - x[2]) if x[2] is not None else None
                r["diff0"] = 100 * abs(x[0] - v["V0引擎延长"][0]) / closes[T]
                rec["vs"][name] = r
            out.append(rec)
        rows[sym] = out
        npool[sym] = st.median(cnt_pool) if cnt_pool else 0
        print(f"  {sym}: {len(out)} T 点，近期线池中位 {npool[sym]:.0f} 条", flush=True)
    return rows, npool


# ── 统计辅助 ───────────────────────────────────────────────────────────
def agg(recs, name):
    v = [r["vs"][name] for r in recs if name in r["vs"]]
    if not v:
        return None
    brk = [x for x in v if x["brk"]]
    return dict(
        n=len(v),
        d=st.median([x["d"] for x in v]),
        d_ok=100 * sum(1 for x in v if 6 <= x["d"] < 12) / len(v),
        d_close=100 * sum(1 for x in v if x["d"] < 6) / len(v),
        brk=100 * len(brk) / len(v),
        after=(sum(x["after"] for x in brk if x["after"] is not None)
               / max(1, sum(1 for x in brk if x["after"] is not None))) if brk else None,
        dd=(sum(x["dd"] for x in brk if x["dd"] is not None)
            / max(1, sum(1 for x in brk if x["dd"] is not None))) if brk else None,
        drift=st.median([x["drift"] for x in v if x["drift"] is not None]) if any(
            x["drift"] is not None for x in v) else None,
        swap5=100 * sum(1 for x in v if x["drift"] is not None and x["drift"] >= 5) / len(v),
        swap1=100 * sum(1 for x in v if x["drift"] is not None and x["drift"] >= 1) / len(v),
        age=st.median([x["age"] for x in v if x["age"] is not None]) if any(
            x["age"] is not None for x in v) else None,
        diff0=st.median([x["diff0"] for x in v]),
        noname=100 * sum(1 for x in v if x["diff0"] >= 2.0) / len(v),
    )


def judge(base, cand):
    j1 = (6.0 <= cand["d"] < 12.0) or (cand["d_ok"] > base["d_ok"] + 5)
    j2 = cand["drift"] is not None and base["drift"] is not None and cand["drift"] <= base["drift"] + 1.0
    j3 = (cand["brk"] <= base["brk"] + 10.0) and (
        cand["after"] is None or base["after"] is None or cand["after"] >= base["after"] - 2.0)
    return j1, j2, j3


def sym_agg(rows, name):
    out = {}
    for sym, recs in rows.items():
        a = agg(recs, name)
        if a:
            out[sym] = a
    return out


def report(rows, npool, horizon):
    allrec = [r for v in rows.values() for r in v]
    print(f"\n{'═'*112}\nL0 样本：{len(rows)} 标 / {len(allrec)} 个 T 点（step={horizon} 日）")
    print(f"   近期线池中位条数：" + " / ".join(f"{s}={npool[s]:.0f}" for s in rows))

    base = agg(allrec, "V0引擎延长")
    print(f"\n{'═'*112}\nL1 各候选全样本（锚 = 最后日K底端点；V0/V4 为基线）")
    print(f"  {'变体':<16}{'n':>6}{'d_now':>8}{'d_ok':>7}{'d<6':>7}{'brk20':>8}"
          f"{'after':>8}{'dd_aft':>8}{'drift':>8}{'swap≥5':>8}{'age':>6}{'距V0':>7}{'≠V0':>7}")
    for name in VARS:
        a = agg(allrec, name)
        if not a:
            print(f"  {name:<16}   无样本")
            continue
        f = lambda x, p="": ("—" if x is None else f"{x:{p}}")
        print(f"  {name:<16}{a['n']:>6}{a['d']:>7.1f}%{a['d_ok']:>6.0f}%{a['d_close']:>6.0f}%"
              f"{a['brk']:>7.1f}%{f(a['after'], '+.1f')+'%' if a['after'] is not None else '—':>8}"
              f"{f(a['dd'], '+.1f')+'%' if a['dd'] is not None else '—':>8}"
              f"{f(a['drift'], '.2f'):>8}{a['swap5']:>7.0f}%{f(a['age'], '.0f'):>6}"
              f"{a['diff0']:>6.1f}%{a['noname']:>6.0f}%")

    print(f"\n{'═'*112}\nL2 判据（J0 非换名 / J1 距离 / J2 稳定 / J3 不劣化）全样本")
    print(f"  {'变体':<16}{'J0≠V0≥2%':>11}{'J1':>5}{'J2':>5}{'J3':>5}   说明")
    verdict = {}
    for name in CAND:
        a = agg(allrec, name)
        if not a:
            continue
        j0 = a["noname"] >= 70.0
        j1, j2, j3 = judge(base, a)
        verdict[name] = (j0, j1, j2, j3)
        note = []
        if not j0:
            note.append(f"与 V0 差 <2% 占 {100-a['noname']:.0f}% = 换名")
        print(f"  {name:<16}{a['noname']:>10.0f}%{'✓' if j1 else '✗':>5}"
              f"{'✓' if j2 else '✗':>5}{'✓' if j3 else '✗':>5}   {'·'.join(note) or '—'}")

    # L3 逐标（J1+J3 与四判据分开报，因为 J2 普遍不过 ⇒ 要看「去掉稳定性后会怎样」）
    passed = [n for n, (j0, j1, j2, j3) in verdict.items() if j0 and j1 and j2 and j3]
    near = [n for n, (j0, j1, j2, j3) in verdict.items() if j0 and j1 and j3 and not j2]
    print(f"\n{'═'*112}\nL3 逐标稳健（四判据全过：{passed or '无'}；仅漂移不过：{near or '无'}）")
    for name in (passed + near):
        sa = sym_agg(rows, name)
        ok4 = ok13 = 0
        cells = []
        for sym, a in sa.items():
            j1, j2, j3 = judge(base, a)
            ok4 += j1 and j2 and j3
            ok13 += j1 and j3
            cells.append(f"{sym}{'✓' if (j1 and j3) else '✗'}")
        print(f"  {name:<16} J1+J3 {ok13}/{len(sa)}   J1~J3 {ok4}/{len(sa)}")
        print("     " + " ".join(cells))

    # L4 时间分半
    print(f"\n{'═'*112}\nL4 时间分半（每标自身前半/后半）")
    print(f"  {'变体':<16}{'early d/brk/after':>24}{'late d/brk/after':>24}{'同号':>6}")
    for name in CAND:
        e_ok = l_ok = True
        cells = []
        for part in ("early", "late"):
            recs = []
            for sym, rs in rows.items():
                if len(rs) < 6:
                    continue
                h = len(rs) // 2
                recs += rs[:h] if part == "early" else rs[h:]
            a = agg(recs, name)
            if not a:
                cells.append("—")
                continue
            j1, j2, j3 = judge(base, a)
            if part == "early":
                e_ok = j1 and j2 and j3
            else:
                l_ok = j1 and j2 and j3
            af = "—" if a["after"] is None else f"{a['after']:+.1f}"
            cells.append(f"{a['d']:5.1f}/{a['brk']:4.0f}/{af:>6}")
        print(f"  {name:<16}{cells[0]:>24}{cells[1]:>24}{'✓' if e_ok == l_ok else '✗':>6}")

    # L5 距离分箱（对最好候选：brk 与 after 随 d 的形态，验闸门是否同构）
    for name in (passed or CAND[:1]):
        print(f"\n{'═'*112}\nL5 {name} 按距线距离分箱（验 GAPFILL 距离闸门是否同构）")
        print(f"  {'距离':<10}{'n':>6}{'brk20':>8}{'after':>9}{'dd_aft':>8}")
        for lab in DIST_LAB:
            sub = [r["vs"][name] for r in allrec if name in r["vs"] and dbin_of(r["vs"][name]["d"]) == lab]
            if len(sub) < 30:
                print(f"  {lab:<10}{len(sub):>6}   样本不足")
                continue
            brk = [x for x in sub if x["brk"]]
            af = (sum(x["after"] for x in brk if x["after"] is not None)
                  / max(1, sum(1 for x in brk if x["after"] is not None))) if brk else None
            dd = (sum(x["dd"] for x in brk if x["dd"] is not None)
                  / max(1, sum(1 for x in brk if x["dd"] is not None))) if brk else None
            print(f"  {lab:<10}{len(sub):>6}{100*len(brk)/len(sub):>7.1f}%"
                  f"{('—' if af is None else f'{af:+.1f}%'):>9}{('—' if dd is None else f'{dd:+.1f}%'):>8}")
    # L6 缓冲系数 k 邻域扫描：是平台还是悬崖？（k=0 即末端点裸线）
    print(f"\n{'═'*112}\nL6 波动缓冲系数 k 邻域扫描（线 = 末端点 − k×σ20×√(T−t_b)；k=0 即裸末端点）")
    print(f"  {'k':<8}{'d_now':>8}{'d_ok':>7}{'brk20':>8}{'after':>8}{'dd_aft':>8}"
          f"{'drift':>8}{'swap≥5':>8}{'n':>7}")
    ks = []
    for name, k in KVARS:
        a = agg(allrec, name)
        if not a:
            continue
        ks.append((k, a))
        af = "—" if a["after"] is None else f"{a['after']:+.1f}%"
        dd = "—" if a["dd"] is None else f"{a['dd']:+.1f}%"
        print(f"  {k:<8.1f}{a['d']:>7.1f}%{a['d_ok']:>6.0f}%{a['brk']:>7.1f}%"
              f"{af:>8}{dd:>8}{a['drift']:>8.2f}{a['swap5']:>7.0f}%{a['n']:>7}")
    if len(ks) >= 3:
        b0 = ks[0][1]["brk"]
        span = (f"brk 极差 {max(a['brk'] for _, a in ks):.1f}−{min(a['brk'] for _, a in ks):.1f}"
                f" = {max(a['brk'] for _, a in ks)-min(a['brk'] for _, a in ks):.1f}pp")
        mon = all(ks[i][1]["brk"] >= ks[i+1][1]["brk"] for i in range(len(ks)-1))
        print(f"  → {span}；brk 随 k 单调降 = {'是' if mon else '否'}；"
              f"k=0 的 brk {b0:.1f}% ⇒ 缓冲{'有效' if b0 - min(a['brk'] for _,a in ks) >= 5 else '无效'}")

    # L7 距离匹配：同一 d 箱内，候选 vs V0 的 brk 差（判定「新意」是否只是把线挪远）
    print(f"\n{'═'*112}\nL7 距离匹配检验：同一 d 箱内 候选 brk − V0 brk（≈0 说明差别只来自「线离多远」）")
    sel = ["W1近期斜率中位"] + [n for n, _ in KVARS]
    head = "  " + f"{'d 箱':<9}{'V0 n/brk':>11}" + "".join(f"{n.replace('近期斜率中位','').replace('波动锥','')[:6]:>10}" for n in sel)
    print(head + f"{'|Δ|中位':>9}")
    vb = {}
    for lab in DIST_LAB:
        sub = [r["vs"]["V0引擎延长"] for r in allrec if "V0引擎延长" in r["vs"]
               and dbin_of(r["vs"]["V0引擎延长"]["d"]) == lab]
        vb[lab] = (len(sub), 100 * sum(1 for x in sub if x["brk"]) / len(sub) if sub else None)
    deltas = {n: [] for n in sel}
    for lab in DIST_LAB:
        nv, bv = vb[lab]
        cells = []
        for name in sel:
            sub = [r["vs"][name] for r in allrec if name in r["vs"] and dbin_of(r["vs"][name]["d"]) == lab]
            if len(sub) < 30 or bv is None:
                cells.append("—")
                continue
            bc = 100 * sum(1 for x in sub if x["brk"]) / len(sub)
            deltas[name].append(bc - bv)
            cells.append(f"{bc-bv:+.1f}pp")
        print(f"  {lab:<9}{f'{nv}/{bv:.0f}%':>11}" + "".join(f"{c:>10}" for c in cells))
    print("  " + " " * 20 + "".join(
        f"{st.median(deltas[n]):>+9.1f}pp".rjust(10) if deltas[n] else f"{'—':>10}" for n in sel))
    for name in sel:
        if deltas[name]:
            print(f"  {name:<16} 同箱 Δbrk 中位 {st.median(deltas[name]):+.1f}pp，"
                  f"极差 {min(deltas[name]):+.1f}~{max(deltas[name]):+.1f}pp")

    # L8 斜率效应：水平线在 20 日窗口内的「等效距离」比 V0 更大，属机械而非信息
    rel = [r["rel0"] for r in allrec if r.get("rel0") is not None]
    if rel:
        neg = 100 * sum(1 for x in rel if x < 0) / len(rel)
        m = st.median(rel)
        print(f"\n{'═'*112}\nL8 斜率效应（解释 L7 里 k≥1 的同箱优势）")
        print(f"  V0 支撑线相对斜率中位 {m:+.4f}%/日（负斜率占 {neg:.0f}%）"
              f" ⇒ 20 日后线位相对价格移动 {20*m:+.2f}%")
        print(f"  候选线（K 族）斜率恒 0 ⇒ 20 日内不移动；同 d 起点下 V0 的线会一路压向价格，"
              f"所以「同箱 brk 更低」= 等效距离更大，不是新的判读信息")
    return verdict, passed, near


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=None)
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--tag", default="_s20")
    args = ap.parse_args()
    syms = tuple(args.symbols.split(",")) if args.symbols else SYMS
    rows, npool = run(syms, step=args.step)
    verdict, passed, near = report(rows, npool, args.step)

    out = {"_meta": {"n_sym": len(rows), "step": args.step, "vars": VARS,
                     "criteria": "J0 非换名≥70% / J1 d∈[6,12) 或 d_ok+5 / J2 drift≤V0+1 / "
                                 "J3 brk≤V0+10pp 且 after≥V0−2pp / J4 ≥14/20 / J5 分段同号"},
           "_npool": npool, "_verdict": {k: list(v) for k, v in verdict.items()},
           "_passed": passed, "_near": near,
           "agg": {n: agg([r for v in rows.values() for r in v], n) for n in VARS},
           "per_sym": {n: sym_agg(rows, n) for n in VARS}}
    p = META / f"wave-line-scan{args.tag}.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"\n→ 已写 {p}")


if __name__ == "__main__":
    main()
