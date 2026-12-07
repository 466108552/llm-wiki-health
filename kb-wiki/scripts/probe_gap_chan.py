#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GAPCHAN-001 —— 空窗期内「顶-顶 + 底-底」双线通道能否判方向

用户原话（五十五轮）：「继续」（承接五十一轮「端点折线 + 中线」判方向失败后
留下的唯一未试方向 = 通道化）

═══════════════════════════════════════════════════════════════════════════
口径（先声明，后跑数；事后不得改判据）
────────────────────────────────────────────────────────────────────────────
窗口 = [c0, T]，c0 = 本标的 raw 收盘算 M5×72 的**末次交叉**日，T = 采样日。
窗口内日K缠论端点（`P.build_endpoints`，含 kind=top/bottom，顶底严格交替）：

  支撑线 sup = 窗口内**底-底**连线   （mode=last2 用末两个底；mode=ols 全底回归）
  压制线 res = 窗口内**顶-顶**连线   （同上）

  px_at_T = anchor_price + slope * (T - anchor_t)     ← 只用 T 及之前的信息
  ds   = 支撑每日相对斜率 − 压制每日相对斜率（单位 %/日）
         >0 ⇒ 底抬得快于顶 = 通道收敛；<0 ⇒ 扩张
  tilt = 两者平均相对斜率（通道整体倾角）
  cpos = (close − sup) / (res − sup)   0=贴支撑，1=贴压制；倒挂样本单独归类
  width= (res − sup) / sup × 100       （%）

判据（J1~J5 主口径一律用 ds；cpos / tilt 只作次级参考，不参与定判）：
  J1 方向命中  ≥55%        ds 符号 vs 未来 20 日涨跌符号一致率
  J2 五分箱    ≥+2.0pp     ds 五分箱的 f20 极差（Q5 − Q1）
  J3 逐标稳健  ≥14/20      每只标各自 J1 命中 ≥52%
  J4 时间一致  两段 ≥53%   early / late 分半各自 J1
  J5 随机超额  ≥+2.0pp     置换 ds（保留 f20）200 次基准

两条必查（不达标则即使 J1~J5 过也不采纳）：
  P1 防换皮：ds / cpos 与 d72 的 Spearman；按 d72 分层后 cpos 高低两组的 Δ(f20, brk)
  P2 宽度      ：width 与 d72 / brk20 的 Spearman

🚨 前视红线：每个 T 只用 raw[:T+1]；端点/交叉/通道全部 T 时刻可算，只用 fwd 做标签。
🚨 描述器评测：不进回测、不产买卖指令、不改 gate。
🚨 三件套：≥20 标 + 时间分半 + 逐 T 配对，缺一视为选择偏差。

用法：
  python3 scripts/probe_gap_chan.py                                  # 20 标全量
  python3 scripts/probe_gap_chan.py --symbols 002273,600309 --step 20 --tag _smoke
  python3 scripts/probe_gap_chan.py --age-min 60 --tag _age60
  python3 scripts/probe_gap_chan.py --pair-mode ols --tag _ols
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
H = 20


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


def line_from(eps_kind, T, mode="last2"):
    """同类端点 → (px_at_T, slope_per_bar)。last2 用末两点，ols 用全部回归。"""
    if len(eps_kind) < 2:
        return None
    if mode == "last2":
        a, b = eps_kind[-2], eps_kind[-1]
    else:
        a, b = eps_kind[0], eps_kind[-1]
        n = len(eps_kind)
        mx = st.mean([e["t"] for e in eps_kind])
        my = st.mean([e["price"] for e in eps_kind])
        den = sum((e["t"] - mx) ** 2 for e in eps_kind)
        if den <= 0:
            return None
        sl = sum((e["t"] - mx) * (e["price"] - my) for e in eps_kind) / den
        return my + sl * (T - mx), sl
    dt = b["t"] - a["t"]
    if dt <= 0:
        return None
    sl = (b["price"] - a["price"]) / dt
    return b["price"] + sl * (T - b["t"]), sl


def fwd(closes, T, h=H):
    return 100 * (closes[T + h] / closes[T] - 1) if T + h < len(closes) else None


def first_break(closes, T, px, sl, horizon=H):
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
def run(syms, step=20, age_min=60, min_eps=4, mode="last2"):
    out, drop = {}, dict(no_cross=0, short_age=0, few_eps=0, no_line=0, no_f20=0)
    for sym in syms:
        raw = P.load_series(sym, "raw")
        n = len(raw)
        closes = [b["close"] for b in raw]
        rows = []
        for T in range(400, n - max(H, 60), step):
            epsT = P.build_endpoints(raw[: T + 1])
            stx = build_pair(raw[: T + 1], 5, 72, eps=epsT)
            cs = stx["crosses"]
            if not cs:
                drop["no_cross"] += 1
                continue
            c0 = cs[-1][2]
            age = T - c0
            if age <= age_min or c0 < 60:
                drop["short_age"] += 1
                continue
            win = [e for e in epsT if c0 <= e["t"] <= T]
            bots = [e for e in win if e["kind"] == "bottom"]
            tops = [e for e in win if e["kind"] == "top"]
            if len(bots) < 2 or len(tops) < 2:
                drop["few_eps"] += 1
                continue
            s = line_from(bots, T, mode)
            r = line_from(tops, T, mode)
            if not s or not r:
                drop["no_line"] += 1
                continue
            f20 = fwd(closes, T)
            if f20 is None:
                drop["no_f20"] += 1
                continue
            sup, ssl = s
            res, rsl = r
            c = closes[T]
            ref = (sup + res) / 2 or c
            if ref <= 0:
                continue
            ks = 100 * ssl / ref          # 支撑每日相对斜率 %/日
            kr = 100 * rsl / ref          # 压制每日相对斜率 %/日
            inv = res <= sup              # 通道倒挂
            w = 100 * (res - sup) / sup if sup > 0 else None
            cpos = (c - sup) / (res - sup) if not inv else None
            v = sup_of(stx)
            d72 = 100 * (c / v[0] - 1) if v else None
            brk = first_break(closes, T, v[0], v[1]) if v else None
            rows.append(dict(
                T=T, date=raw[T]["date"], age=age, close=c, n_eps=len(win),
                n_bot=len(bots), n_top=len(tops),
                sup=round(sup, 3), res=round(res, 3), ssl=round(ssl, 5), rsl=round(rsl, 5),
                ds=round(ks - kr, 4), tilt=round((ks + kr) / 2, 4),
                cpos=(round(cpos, 4) if cpos is not None else None),
                width=(round(w, 2) if w is not None else None), inv=inv,
                d72=(round(d72, 2) if d72 is not None else None),
                brk20=brk, f5=fwd(closes, T, 5), f20=round(f20, 3),
                f60=fwd(closes, T, 60)))
        out[sym] = rows
        print(f"  跑 {sym} … {len(rows)} 个真空窗 T 点", flush=True)
    return out, drop


# ══════════════════════════════════════════════════════════════════════════
# 统计
# ══════════════════════════════════════════════════════════════════════════
def dir_hit(rows, key, fkey="f20"):
    ok = n = 0
    for r in rows:
        s, f = r.get(key), r.get(fkey)
        if s is None or f is None or s == 0 or f == 0:
            continue
        n += 1
        if (s > 0) == (f > 0):
            ok += 1
    return (100 * ok / n if n else None), n


def quint(rows, key, fkey="f20", nq=5):
    """五分箱 → [(q, n, mean_f, brk%, sub)]；样本不足返回 []。"""
    v = [r for r in rows if r.get(key) is not None and r.get(fkey) is not None]
    if len(v) < nq * 15:
        return []
    vals = sorted(r[key] for r in v)
    cuts = [vals[int(len(vals) * k / nq)] for k in range(1, nq)]
    out = []
    for i in range(nq):
        lo = -1e18 if i == 0 else cuts[i - 1]
        hi = 1e18 if i == nq - 1 else cuts[i]
        sub = [r for r in v if lo <= r[key] < hi]
        if not sub:
            continue
        br = 100 * sum(1 for r in sub if r["brk20"] is not None) / len(sub)
        out.append((i + 1, len(sub), st.mean([r[fkey] for r in sub]), br, sub))
    return out


def brk_rate(rows, filt):
    v = [r for r in rows if r.get("f20") is not None and "brk20" in r]
    sub = [r for r in v if filt(r)]
    return (100 * sum(1 for r in sub if r["brk20"] is not None) / len(sub) if sub else None), len(sub)


def spearman(pairs):
    pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
    if len(pairs) < 20:
        return None

    def rank(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        rk = [0.0] * len(v)
        i = 0
        while i < len(o):
            j = i
            while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
                j += 1
            a = (i + j) / 2 + 1
            for k in range(i, j + 1):
                rk[o[k]] = a
            i = j + 1
        return rk

    ra, rb = rank([p[0] for p in pairs]), rank([p[1] for p in pairs])
    ma, mb = st.mean(ra), st.mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    da = sum((x - ma) ** 2 for x in ra) ** .5
    db = sum((y - mb) ** 2 for y in rb) ** .5
    return num / (da * db) if da and db else None


def rand_base(rows, key, fkey="f20", times=200, seed=42):
    pairs = [(r[key], r[fkey]) for r in rows
             if r.get(key) is not None and r.get(fkey) is not None
             and r[key] != 0 and r[fkey] != 0]
    if not pairs:
        return None, 0
    hit0, _ = dir_hit(rows, key, fkey)
    random.seed(seed)
    hs = []
    fv = [p[1] for p in pairs]
    for _ in range(times):
        random.shuffle(fv)
        ok = sum(1 for (s, _), f in zip(pairs, fv) if (s > 0) == (f > 0))
        hs.append(100 * ok / len(pairs))
    return (hit0 - st.mean(hs) if hit0 is not None else None), len(pairs)


def split_seg(allrows, symrows):
    ds = sorted(r["date"] for r in allrows)
    if not ds:
        return [], []
    cut = ds[len(ds) // 2]
    early = [r for v in symrows.values() for r in v if r["date"] < cut]
    late = [r for v in symrows.values() for r in v if r["date"] >= cut]
    return early, late


# ══════════════════════════════════════════════════════════════════════════
# 报告
# ══════════════════════════════════════════════════════════════════════════
def f(x, p=2, suf=""):
    return "—" if x is None else f"{x:+.{p}f}{suf}"


def report(out, drop, age_min, mode):
    allrows = [r for v in out.values() for r in v]
    ok_rows = [r for r in allrows if not r["inv"]]
    n_inv = len(allrows) - len(ok_rows)
    print(f"\n{'═'*116}")
    print(f"L0 样本  mode={mode} | age72>{age_min} | horizon={H} 日 | 剔除 {drop}")
    print(f"  有效（通道未倒挂）{len(ok_rows)} 点 / {len(out)} 标 | 倒挂 {n_inv} 点"
          f"（占 {100*n_inv/max(len(allrows),1):.1f}%）")

    # ── L1 描述
    print(f"\n{'═'*116}\nL1 通道形态分布（ds = 支撑相对斜率 − 压制相对斜率，%/日）")
    dsv = sorted(r["ds"] for r in ok_rows)
    if dsv:
        print(f"  ds 中位 {st.median(dsv):+.4f}，P10 {dsv[int(len(dsv)*.1)]:+.4f}，"
              f"P90 {dsv[int(len(dsv)*.9)]:+.4f}；收敛(ds>0) {100*sum(1 for x in dsv if x>0)/len(dsv):.1f}%")
    print(f"  {'ds 五分箱':<10}{'n':>6}{'f20':>9}{'brk20':>8}{'age 中位':>9}{'width 中位':>11}")
    for q, nq, mf, br, sub in quint(ok_rows, "ds"):
        wm = [r["width"] for r in sub if r["width"] is not None]
        print(f"  Q{q}".ljust(10) + f"{nq:>6}{mf:>+9.2f}{br:>7.1f}%"
              f"{st.median([r['age'] for r in sub]):>9.0f}"
              f"{(st.median(wm) if wm else float('nan')):>11.1f}")

    # ── L2 判据
    print(f"\n{'═'*116}\nL2 五判据（主口径 = ds）")
    h1, n1 = dir_hit(ok_rows, "ds")
    qs = quint(ok_rows, "ds")
    j2 = (qs[-1][2] - qs[0][2]) if len(qs) >= 2 else None
    per = {}
    for sym, v in out.items():
        hh, nn = dir_hit([r for r in v if not r["inv"]], "ds")
        if hh is not None and nn >= 20:
            per[sym] = hh
    j3 = sum(1 for x in per.values() if x >= 52.0)
    early, late = split_seg(ok_rows, out)
    he, _ = dir_hit([r for r in early if not r["inv"]], "ds")
    hl, _ = dir_hit([r for r in late if not r["inv"]], "ds")
    j5, nb = rand_base(ok_rows, "ds")
    verdict = {
        "J1 方向命中≥55%": (h1, h1 is not None and h1 >= 55),
        "J2 五分箱≥+2.0pp": (j2, j2 is not None and j2 >= 2.0),
        "J3 逐标≥14/20": (j3, j3 >= 14),
        "J4 两段≥53%": (min(he or 0, hl or 0), (he or 0) >= 53 and (hl or 0) >= 53),
        "J5 随机超额≥+2.0pp": (j5, j5 is not None and j5 >= 2.0),
    }
    print(f"  {'判据':<22}{'实测':>10}{'门槛':>10}{'判定':>6}")
    gate = {"J1 方向命中≥55%": "55.0%", "J2 五分箱≥+2.0pp": "+2.0pp",
            "J3 逐标≥14/20": "14/20", "J4 两段≥53%": "53.0%",
            "J5 随机超额≥+2.0pp": "+2.0pp"}
    for k, (v, ok) in verdict.items():
        if k.startswith("J3"):
            vs = f"{v}/{len(per)}"
        elif k.startswith("J2") or k.startswith("J5"):
            vs = f(v, 2, "pp")
        else:
            vs = f(v, 1, "%")
        print(f"  {k:<22}{vs:>10}{gate[k]:>10}{'✅' if ok else '❌':>6}")
    print(f"  → 过 {sum(1 for _, ok in verdict.values() if ok)}/5"
          f"（ds 命中 {f(h1,1,'%')}，n={n1}；early {f(he,1,'%')} / late {f(hl,1,'%')}）")

    # 次级参考：cpos / tilt（不参与定判）
    print(f"\n  次级参考（不参与定判）：")
    for key, lab, signed in (("cpos", "位置 cpos", False), ("tilt", "倾角 tilt", True),
                             ("width", "通道宽度", False)):
        hh, nn = dir_hit(ok_rows, key)
        qq = quint(ok_rows, key)
        spread = (qq[-1][2] - qq[0][2]) if len(qq) >= 2 else None
        sp = spearman([(r[key], r["f20"]) for r in ok_rows])
        s1 = f"| 方向命中 {f(hh,1,'%'):>8}（n={nn}）" if signed else ""
        print(f"    {lab:<14}{s1} | 五分箱极差 {f(spread,2,'pp'):>9} | Spearman~f20 {f(sp,3):>7}")

    # ── L3 逐标
    print(f"\n{'═'*116}\nL3 逐标（ds 方向命中，n≥20 才计）")
    cells = []
    for sym in sorted(per):
        cells.append(f"{sym}{'✓' if per[sym] >= 52 else '✗'}{per[sym]:.0f}")
    print("  " + "  ".join(cells))
    print(f"  → 达标 {j3}/{len(per)}")

    # ── L4 分段
    print(f"\n{'═'*116}\nL4 时间分半")
    print(f"  early n={len(early)} 命中 {f(he,1,'%')} | late n={len(late)} 命中 {f(hl,1,'%')}"
          f" | 差 {f((hl-he) if (hl is not None and he is not None) else None,1,'pp')}")

    # ── L5 防换皮（关键）
    print(f"\n{'═'*116}\nL5 防换皮：通道量是不是 d72 换皮")
    print(f"  Spearman(ds, d72)      = {f(spearman([(r['ds'], r['d72']) for r in ok_rows]),3)}")
    print(f"  Spearman(cpos, d72)    = {f(spearman([(r['cpos'], r['d72']) for r in ok_rows]),3)}")
    print(f"  Spearman(width, d72)   = {f(spearman([(r['width'], r['d72']) for r in ok_rows]),3)}")
    print(f"  Spearman(d72, f20)     = {f(spearman([(r['d72'], r['f20']) for r in ok_rows]),3)}")
    print(f"\n  同一 d72 层内按 cpos 中位二分（看 brk 与 f20 是否还有增量）")
    print(f"  {'d72 层':<10}{'n':>6}{'低 brk':>9}{'高 brk':>9}{'Δbrk':>9}{'低 f20':>9}{'高 f20':>9}{'Δf20':>9}")
    for lo, hi, lab in ((0, 6, "<6%"), (6, 12, "6~12%"), (12, 20, "12~20%"), (20, 1e9, ">20%")):
        sub = [r for r in ok_rows if r["d72"] is not None and lo <= r["d72"] < hi
               and r["cpos"] is not None]
        if len(sub) < 40:
            print(f"  {lab:<10}{len(sub):>6}   样本不足")
            continue
        cut = st.median([r["cpos"] for r in sub])
        a = [r for r in sub if r["cpos"] <= cut]
        b = [r for r in sub if r["cpos"] > cut]
        ba = 100 * sum(1 for r in a if r["brk20"] is not None) / len(a)
        bb = 100 * sum(1 for r in b if r["brk20"] is not None) / len(b)
        fa = st.mean([r["f20"] for r in a])
        fb = st.mean([r["f20"] for r in b])
        print(f"  {lab:<10}{len(sub):>6}{ba:>8.1f}%{bb:>8.1f}%{ba-bb:>+8.1f}pp"
              f"{fa:>+9.2f}{fb:>+9.2f}{fa-fb:>+9.2f}")

    # ── L6 倒挂子样本（补充观察，不参与定判）
    inv = [r for r in allrows if r["inv"]]
    if inv:
        fi = [r["f20"] for r in inv if r["f20"] is not None]
        bi = 100 * sum(1 for r in inv if r["brk20"] is not None) / len(inv)
        print(f"\n{'═'*116}\nL6 倒挂子样本（压制线低于支撑线）n={len(inv)}："
              f"f20 中位 {f(st.median(fi) if fi else None,2,'%')} 均值 {f(st.mean(fi) if fi else None,2,'%')}"
              f" | brk20 {bi:.1f}%  ← 补充观察，不参与定判")

    return dict(
        n=len(ok_rows), n_inv=n_inv, per_sym=True, mode=mode,
        verdict={k: [v if not isinstance(v, bool) else bool(v), bool(o)]
                 for k, (v, o) in verdict.items()},
        j1=h1, j2=j2, j3=j3, j4=[he, hl], j5=j5,
        rand_n=nb, drop=drop)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="", help="逗号分隔；默认 20 标")
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--age-min", type=int, default=60)
    ap.add_argument("--min-eps", type=int, default=4)
    ap.add_argument("--pair-mode", default="last2", choices=["last2", "ols"])
    ap.add_argument("--tag", default="")
    args = ap.parse_args()
    syms = tuple(args.symbols.split(",")) if args.symbols else SYMS

    print(f"GAPCHAN-001  标的 {len(syms)} 只 | step={args.step} | age72>{args.age_min}"
          f" | pair={args.pair_mode}")
    out, drop = run(syms, args.step, args.age_min, args.min_eps, args.pair_mode)
    meta = report(out, drop, args.age_min, args.pair_mode)

    dst = META / f"gap-chan-scan{args.tag}.json"
    dst.write_text(json.dumps({"_meta": meta, "rows": out}, ensure_ascii=False))
    print(f"\n已写 {dst}")


if __name__ == "__main__":
    main()
