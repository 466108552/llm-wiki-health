#!/usr/bin/env python3
"""扩标的稳定性检验：M5×30 能否稳定替代/辅助 M5×72 当空窗端点源（FASTPAIR-001 扩样）。

判据**事先声明**（写死在本文件顶部，禁止事后调整）：

  J1 距离有效性：d_now 中位落在 GAPFILL `6~12%` 有效区，或 d_ok%（逐 T 命中 6~12%）比 M5×72 提升
  J2 稳定性    ：drift 中位不劣于 M5×72（差值 ≤ +1.0）
  J3 判读力    ：brk20 不劣化超过 +10pp，且 after20 不为负
  J4 时间一致  ：early / late 两段的 J1~J3 判定同号
  J5 非特例    ：达标标的占比 ≥ 70%，且 M5×48 不呈现同样的「普适改善」（否则是周期长度效应非 30 特有）

用法：python3 scripts/probe_pair_stability.py [--tag _s20] [--step 20]
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from pathlib import Path

META = Path(__file__).resolve().parent.parent / "wiki/06-invest/04-meta/price-model"
LBL = {"H_M5xM72": "M5×72", "H_M5xM30": "M5×30", "H_M5xM48": "M5×48"}


def med(x):
    return st.median(x) if isinstance(x, list) and x else (x if isinstance(x, (int, float)) else None)


def pct(num, den):
    return 100.0 * num / den if den else float("nan")


def one(sym_data, seg, lab):
    d = sym_data.get(seg, {}).get(lab)
    if not d or not d.get("n"):
        return None
    n = d["n"]
    return dict(
        n=n,
        age=med(d.get("age", [])),
        d_now=med(d.get("d", [])),
        d_ok=pct(d.get("d_ok", 0), n),
        d_close=pct(d.get("d_close", 0), n),
        brk=pct(d.get("brk", 0), n),
        after=(sum(d["after"]) / len(d["after"])) if isinstance(d.get("after"), list) and d["after"]
        else (d.get("after") if isinstance(d.get("after"), (int, float)) else None),
        dd=(sum(d["dd"]) / len(d["dd"])) if isinstance(d.get("dd"), list) and d["dd"]
        else (d.get("dd") if isinstance(d.get("dd"), (int, float)) else None),
        drift=med(d.get("drift", [])),
        swap=pct(sym_data["_swap"][seg][lab]["ge5"], sym_data["_swap"][seg][lab]["n"])
        if sym_data.get("_swap", {}).get(seg, {}).get(lab, {}).get("n") else None,
    )


def judge(base, cand):
    """按 J1~J3 逐标判定，返回 (ok, 理由列表)。"""
    if not base or not cand:
        return None, ["缺样本"]
    why = []
    j1 = (6.0 <= cand["d_now"] < 12.0) or (cand["d_ok"] > base["d_ok"] + 5)
    why.append(("J1✓" if j1 else "J1✗") + f" d={cand['d_now']:.1f} d_ok={cand['d_ok']:.0f}%/{base['d_ok']:.0f}%")
    j2 = (cand["drift"] is not None and base["drift"] is not None
          and cand["drift"] <= base["drift"] + 1.0)
    why.append(("J2✓" if j2 else "J2✗") + f" drift={cand['drift']:.2f}/{base['drift']:.2f}")
    j3 = (cand["brk"] <= base["brk"] + 10.0) and (cand["after"] is None or cand["after"] >= 0)
    why.append(("J3✓" if j3 else "J3✗") + f" brk={cand['brk']:.0f}%/{base['brk']:.0f}% after={cand['after']:+.1f}%"
               if cand["after"] is not None else "J3 缺")
    return (j1 and j2 and j3), why


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="_s20")
    ap.add_argument("--step", type=int, default=20)
    ap.add_argument("--cand", default="H_M5xM30")
    ap.add_argument("--ctrl", default="H_M5xM48")
    ap.add_argument("--base", default="H_M5xM72")
    args = ap.parse_args()

    p = META / f"fast-pair-scan{args.tag}.json"
    D = json.loads(p.read_text(encoding="utf-8"))
    segs = [s for s in next(iter(D.values())) if s != "_swap"] or ["all"]
    syms = sorted(D)

    print(f"读 {p.name}｜标的 {len(syms)}｜段 {segs}｜判据 J1~J5 见文件头（step={args.step}）")

    # ── L1 逐标逐段对照
    for seg in segs:
        print(f"\n{'='*118}\n段 {seg}  （M5×72 基准 vs M5×30 候选 vs M5×48 对照）")
        print(f"{'标的':<8}{'n':>5} | {'d72':>6}{'d30':>6}{'d48':>6} | "
              f"{'ok72':>6}{'ok30':>6} | {'dr72':>6}{'dr30':>6} | {'br72':>6}{'br30':>6}{'br48':>6} | "
              f"{'af72':>7}{'af30':>7} | {'sw72':>6}{'sw30':>6} | 判定")
        stat = dict(win_d=0, win_ok=0, win_dr=0, win_br=0, ok30=0, ok48=0, tot=0)
        for s in syms:
            b = one(D[s], seg, args.base)
            c = one(D[s], seg, args.cand)
            k = one(D[s], seg, args.ctrl)
            if not b or not c:
                continue
            ok, why = judge(b, c)
            stat["tot"] += 1
            stat["ok30"] += bool(ok)
            stat["win_d"] += c["d_ok"] > b["d_ok"]
            stat["win_dr"] += (c["drift"] is not None and b["drift"] is not None
                               and c["drift"] <= b["drift"])
            stat["win_br"] += c["brk"] <= b["brk"]
            okc = judge(b, k)[0] if k else None
            stat["ok48"] += bool(okc)
            print(f"{s:<8}{b['n']:>5} | {b['d_now']:>6.1f}{c['d_now']:>6.1f}{(k['d_now'] if k else 0):>6.1f} | "
                  f"{b['d_ok']:>6.0f}{c['d_ok']:>6.0f} | {b['drift']:>6.2f}{c['drift']:>6.2f} | "
                  f"{b['brk']:>6.0f}{c['brk']:>6.0f}{(k['brk'] if k else 0):>6.0f} | "
                  f"{(b['after'] or 0):>+7.1f}{(c['after'] or 0):>+7.1f} | "
                  f"{(b['swap'] or 0):>6.0f}{(c['swap'] or 0):>6.0f} | {'✅' if ok else '❌'} "
                  f"{' '.join(why)}")
        t = stat["tot"]
        print(f"{'达标':<8}{t:>5} | M5×30 ✅{stat['ok30']}/{t} ({pct(stat['ok30'], t):.0f}%)  "
              f"M5×48 ✅{stat['ok48']}/{t} ({pct(stat['ok48'], t):.0f}%) | "
              f"d_ok 更优 {stat['win_d']}/{t} | drift 更优 {stat['win_dr']}/{t} | brk 更优 {stat['win_br']}/{t}")

    # ── L2 时间分半一致性
    if len(segs) == 2:
        print(f"\n{'='*118}\nL2 时间分半一致性（J1~J3 全达标 => 两段是否同号）")
        agree = tot = 0
        for s in syms:
            r = {}
            for seg in segs:
                b, c = one(D[s], seg, args.base), one(D[s], seg, args.cand)
                r[seg] = judge(b, c)[0] if b and c else None
            if None in r.values():
                continue
            tot += 1
            same = r[segs[0]] == r[segs[1]]
            agree += same
            print(f"  {s:<8} early={'✅' if r[segs[0]] else '❌'}  late={'✅' if r[segs[1]] else '❌'}  "
                  f"{'一致' if same else '🚨不一致'}")
        print(f"  两段一致 {agree}/{tot} ({pct(agree, tot):.0f}%)")

    # ── L3 跨标分布（极差 = 悬崖判据）
    print(f"\n{'='*118}\nL3 跨标分布（极差 >50pp 视为悬崖）")
    for seg in segs:
        print(f"  段 {seg}")
        for lab in (args.base, args.cand, args.ctrl):
            rows = [one(D[s], seg, lab) for s in syms]
            rows = [r for r in rows if r]
            if not rows:
                continue
            for key in ("d_now", "d_ok", "drift", "brk"):
                v = sorted(r[key] for r in rows if r[key] is not None)
                if not v:
                    continue
                print(f"    {LBL.get(lab, lab):<7}{key:<7} 中位 {st.median(v):>6.2f}  "
                      f"极差 {v[-1]-v[0]:>6.2f}（min {v[0]:.1f} / max {v[-1]:.1f}）")


if __name__ == "__main__":
    main()
