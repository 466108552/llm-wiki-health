#!/usr/bin/env python3
"""QK-TR-32 海龟嫁接探针（TURTLE-GRAFT）：把海龟系统的可嫁接部件接到趋势线页面档上。

三十三轮问法：**结合 QK-TR-32 海龟，能不能让 600309-rolling-trendline 收益更高？**

TR-32 是参考层独立策略（`build_turtle_reference.py`），实证两标的远跑输买入持有
（600309 S2 55/20 = +102.74% vs 买入持有 438.26%）。整系统搬没有意义，故只借四个部件：

  G1 初始止损：入场价 − k×N（N = ATR20 Wilder，K2）
  G2 吊灯止损：max(入场−k×N_entry, 期间最高−k×N_t)，单调不回退（K4）
  G3 唐奇安入场：收盘突破 k 日高（shift 1，K1）作为额外入场源 → 归入②③（放量类）
  G4 0.5N 加仓：**不测**——本引擎 all-in 单仓复利，无仓位单位模型，加仓无定义
  G5 上次盈利过滤（S1）：**不测**——TR-32 自身在 600309 就是 −3.95%，已证有害

两个方向必测：
  · 叠加（保留 009a 死叉M12 离场 + 海龟止损）→ 止损失效则负
  · 替代（关掉 009a，只由海龟止损决定离场）→ 这才是「结合」的本来含义

🚨 守门：基线必须复现页面档，否则立即退出。
🚨 判据（与 LOCALSTAGE-001 同标准）：零自由度邻域平台 / 逐年同号 / 跨标不反向。
   单点最高值一律不采——exit_vol_th 1.8 的 +386pp 就是这样骗人的。

输出：04-meta/price-model/{code}-turtle-graft.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "scripts"))

import _probe_guard as G  # noqa: E402
import probe_local_stage as L  # noqa: E402

META = BASE / "wiki/06-invest/04-meta/price-model"

# 页面档 + 应然值
# 🚨 三十八轮后重钉基线：gate=72 已按 SRC-20261205-LOOKAHEAD-001 撤销，
#    基线改为「无 gate + ①仓止损(exit1=(30,8.0))」＝当前出货页面的那一档。
#    三十三轮（TURTLEGRAFT-001）的 Δ 数字是在旧 gate 档上测的，方向结论不随基线改变，
#    但绝对 pp 不可与本节输出混用；旧结论以 rulebook 留痕为准。
PAGE = {
    "600309": dict(near=2.0, pair=(1, 4), or3=True, entry_gate="",
                   exit1_sig="holdloss", exit1_hold_min=30, exit1_min_loss=8.0,
                   exit1_need="m72down"),
    "600406": dict(near=5.0, pair=(1, 4), or3=False, entry_gate="", ma_gate_n=72),
    # 002273 水晶光电（2026-12-05 四十轮接入）：页面档 = 只做①·near6·**007**（无 gate / 无 exit1）。
    # 🚨 007 = exit_dead12_filter=False + exit_break_sup=True ⇒ 必须显式写进 cfg，
    #    否则 kw 缺项会退回默认 009a，基线自检直接失败（44 笔 vs 30 笔级差）。
    "002273": dict(near=6.0, pair=(1, 4), or3=False, entry_gate="",
                   exit_dead12_filter=False, exit_dead72=False, exit_break_sup=True),
}
EXPECT = {
    "600309": dict(n=32, ret=792.49, mdd=27.95),
    "600406": dict(n=30, ret=404.65, mdd=12.83),
    "002273": dict(n=44, ret=574.14, mdd=38.79),
}
# 「替代」= 关掉该标的**全部**基本离场，只由海龟止损决定。
# 🚨 不能统一写 exit_dead12_filter=False：002273 的 007 还有 exit_break_sup=True 这一层，
#    只关 filter 等于「007 去掉死叉、只留跌破支撑」，不是「关离场」。
ALT = {
    "600309": dict(exit_dead12_filter=False),
    "600406": dict(exit_dead12_filter=False),
    "002273": dict(exit_dead12_filter=False, exit_break_sup=False),
}


def yearly(base, cand):
    bt, rt = {}, {}
    for t in base["trades"]:
        bt.setdefault(t["e"][:4], []).append(t["r"])
    for t in cand["trades"]:
        rt.setdefault(t["e"][:4], []).append(t["r"])
    comp = lambda xs: (lambda a: (a - 1) * 100)(__import__("functools").reduce(
        lambda acc, v: acc * (1 + v / 100), xs, 1.0)) if xs else 0.0
    rows = []
    for y in sorted(set(bt) | set(rt)):
        rb, rc = comp(bt.get(y, [])), comp(rt.get(y, []))
        rows.append({"year": y, "n_base": len(bt.get(y, [])), "n_cand": len(rt.get(y, [])),
                     "ret_base": round(rb, 1), "ret_cand": round(rc, 1),
                     "delta": round(rc - rb, 1)})
    return rows


def run(sym, quiet=False):
    cfg = PAGE[sym]
    exp = EXPECT[sym]
    raw, rc, lines = L.build(sym)
    kw = dict(cfg)
    base = L.sim_loc(raw, lines, rc, **kw)
    tag = "页面档"
    if not quiet:
        print(f"═══ {sym} QK-TR-32 海龟嫁接 · {tag} near={cfg['near']:g} or3={cfg['or3']} "
              f"gate={cfg['entry_gate'] or '无'} ═══")
        print(f"基线：{base['n']} 笔 / {base['win']}% / {base['ret']:+.2f}% / 已实现回撤 {base['mdd']:.2f}% "
              f"/ Calmar {base['calmar']} / 在场 {base['expo']}% / 均持 {base['avg_hold']:.0f} 日")
    if (base["n"] != exp["n"] or abs(base["ret"] - exp["ret"]) > 0.02
            or abs(base["mdd"] - exp["mdd"]) > 0.02):
        print(f"🚨 {sym} 基线不一致（期望 {exp}）⇒ 口径已漂，停止")
        return None
    if not quiet:
        print("✅ 基线自检通过\n")

    alt = ALT[sym]
    tests = []
    for k in (1.5, 2.0, 2.5, 3.0, 4.0):
        tests.append(("G1 叠加", f"009a + 固定{k:g}N止损", dict(turtle_stop_n=k), True))
    for k in (1.5, 2.0, 2.5, 3.0, 4.0):
        tests.append(("G2 叠加", f"009a + 吊灯{k:g}N止损", dict(turtle_trail_n=k), True))
    for k in (1.5, 2.0, 2.5, 3.0, 4.0):
        tests.append(("G1 替代", f"仅固定{k:g}N止损(关009a)",
                      dict(turtle_stop_n=k, **alt), True))
    for k in (1.5, 2.0, 2.5, 3.0, 4.0):
        tests.append(("G2 替代", f"仅吊灯{k:g}N止损(关009a)",
                      dict(turtle_trail_n=k, **alt), True))
    for k in (20, 55, 60):
        tests.append(("G3 入场", f"加唐奇安{k}日高突破入场", dict(turtle_entry_hi=k), True))
    # 该变体是「唐奇安入场 + 同时去掉 309 的 ①仓止损」——对无 exit1 的标的（406/273）无定义，跳过
    if cfg.get("exit1_sig"):
        tests.append(("G3 入场", "加唐奇安55日高(真去①仓止损)", dict(turtle_entry_hi=55, exit1_sig=""), True))

    rows, items = [], []
    for grp, lab, kw2, _ in tests:
        r = L.sim_loc(raw, lines, rc, **{**kw, **kw2})
        kb = {(t["e"], t["x"]) for t in base["trades"]}
        kr = {(t["e"], t["x"]) for t in r["trades"]}
        rows.append((grp, lab, r, kw2, len(kb & kr), len(kb - kr), len(kr - kb)))
        items.append({"group": grp, "name": lab, "kw": {k: v for k, v in kw2.items()},
                      "kpi": {k: r[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo", "avg_hold")},
                      "delta_ret": round(r["ret"] - base["ret"], 2),
                      "delta_mdd": round(r["mdd"] - base["mdd"], 2),
                      "same_trades": len(kb & kr)})

    if not quiet:
        print(f"{'部件':<9}{'做法':<28}{'笔数':>5}{'胜率':>7}{'收益%':>11}{'Δpp':>10}{'回撤%':>8}{'ΔDD':>8}{'Calmar':>8}")
        for grp, lab, r, _kw2, same, _lo, _ga in sorted(rows, key=lambda x: -x[2]["ret"]):
            d = r["ret"] - base["ret"]
            flag = " ✅" if d > 5 else ("  " if d > -5 else " ❌")
            print(f"{grp:<9}{lab:<28}{r['n']:>5}{r['win']:>6.1f}%{r['ret']:>11.2f}{d:>+10.2f}"
                  f"{r['mdd']:>8.2f}{r['mdd']-base['mdd']:>+8.2f}{r['calmar']:>8.2f}{flag}")

    # ── 🚨 死代码守门：整组零变化 ⇒ 该部件在本档没接线/没作用域；同组多点全等 ⇒ 无梯度
    guard = G.group_verdicts(base, rows)
    guard_ok = G.assert_clean(guard, strict=False)
    print(G.summary_line(guard))

    best = max(rows, key=lambda x: x[2]["ret"])
    # ── 两条硬指标：邻域平台性（无平台 = 参数悬崖）+ 复利放大系数（>3× ⇒ 算术贡献撑不起复利差）
    def cliff(group):
        ds = [r[2]["ret"] - base["ret"] for r in rows if r[0] == group]
        return round(max(ds) - min(ds), 2) if len(ds) > 1 else 0.0
    yr0 = yearly(base, best[2])
    arith = round(sum(y["delta"] for y in yr0), 1)
    comp = round(best[2]["ret"] - base["ret"], 2)
    amp = round(comp / arith, 1) if arith else None
    plateau = {g: cliff(g) for g in ("G1 叠加", "G1 替代", "G2 叠加", "G2 替代", "G3 入场")}
    summary = {"symbol": sym, "page": {k: v for k, v in cfg.items()},
               "baseline": {k: base[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo", "avg_hold")},
               "tests": items,
               "best": {"group": best[0], "name": best[1],
                        "kpi": {k: best[2][k] for k in ("n", "win", "ret", "mdd", "calmar")},
                        "delta_ret": comp,
                        "arith_sum": arith, "compound_amp": amp,
                        "verdict": ("邻域无平台（%s 组极差 %.2fpp）⇒ 参数悬崖，不可采" % (best[0], plateau[best[0]])
                                    if plateau.get(best[0], 0) > 50 else
                                    ("复利顺序放大 %s×，算术仅 %+.1fpp ⇒ 非 alpha" % (amp, arith)
                                     if amp and abs(amp) > 3 else "算术与复利同量级")),
                        "same_trades": best[4], "lost_n": best[5], "gain_n": best[6]},
               "plateau_gap": plateau,
               "guard": guard, "guard_ok": guard_ok,
               "yearly_best": yr0}

    if not quiet:
        b = best[2]
        print(f"\n最高档：{best[0]} · {best[1]} → {b['n']} 笔 / {b['win']}% / {b['ret']:+.2f}% "
              f"/ 回撤 {b['mdd']:.2f}% (Δ{b['mdd']-base['mdd']:+.2f}) / Δ收益 {b['ret']-base['ret']:+.2f}pp")
        yr = summary["yearly_best"]
        pos = sum(1 for y in yr if y["delta"] > 0.05)
        neg = sum(1 for y in yr if y["delta"] < -0.05)
        zero = len(yr) - pos - neg
        print(f"逐年：正 {pos} / 负 {neg} / 零变化 {zero}，算术合计 {arith:+.1f}pp "
              f"（复利 {comp:+.2f}pp ⇒ {('放大 %s×' % amp) if amp else '—'}）")
        print(f"  " + " ".join(f"{y['year']}:{y['delta']:+.1f}" for y in yr if abs(y['delta']) > 0.05))
        print(f"判定：{summary['best']['verdict']}")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    out = {"meta": {"rule": "QK-TR-32 海龟嫁接（参考层部件 → 趋势线页面档）",
                    "src": "SRC-20261205-TURTLEGRAFT-001",
                    "n_def": "ATR20 Wilder，种子=前20日TR均值(K2)",
                    "skipped": ["G4 0.5N加仓（无仓位单位模型）", "G5 上次盈利过滤（TR-32 自身 −3.95%）"]},
           "symbols": {}}
    bad = 0
    for sym in ("600309", "600406", "002273"):
        s = run(sym)
        if s is None:
            return 1
        out["symbols"][sym] = s
        bad += 0 if s["guard_ok"] else 1
        print()
    p = Path(a.out) if a.out else META / "turtle-graft.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"→ {p.relative_to(BASE) if p.is_relative_to(BASE) else p}")
    if bad:
        print(f"🚨 {bad} 个标的存在死代码守门告警 —— 先查接线/作用域，再读上表收益")
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
