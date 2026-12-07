#!/usr/bin/env python3
"""局部阶段候选的证伪与落盘（LOCAL-STAGE-VERIFY）。

三十二轮结论的唯一幸存候选：
  C★「只在 价 > MA_n 时允许 ②③ 放量入场」（①回踩支撑不受限）
     - 零自由度：n 是标准均线，不按收益搜
     - 600309 页面档：31→27 笔 / +697.21%(+17.66pp) / 回撤 31.83→20.41(−11.42pp) / Calmar 21.35→34.16
     - n=30~78 全正（宽平台），n=72 落在平台内而非峰（309 峰在 50=+143、406 峰在 120=+144）
     - 换「M72 向上」（动量型）即 −446.91pp ⇒ **状态型有效 / 动量型无效**

判死的局部（可能被误当"分析增强"）：
  D1 浮盈阈值型「浮盈≥X% 且 M72 转下即走」：正格率 309=26% / 406=51%，两标峰位不重合
  D2 浮亏死扛型「浮亏≥X% 死叉需连续 n 根」：dead_streak>=2 永不成立 ⇒ 实为「亏损不止损」，
     且止损单调性检验显示样本期内任何止损都净亏 ⇒ 标的上涨特征，非分析能力
  D3 纯确认延迟 / 按持仓时长延迟：不跨标（309 全负，406 仅 n=1 微正）

输出：04-meta/price-model/{code}-local-stage.json（含 candidate / neighbourhood / yearly / trade_attr / rejected）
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


def comp(rs):
    nav = 1.0
    for x in rs:
        nav *= (1 + x / 100)
    return round((nav - 1) * 100, 2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="600309")
    a = ap.parse_args()
    sym = a.symbol
    cfg = L.PAGE[sym]
    raw, rc, lines = L.build(sym)
    kw = dict(near=cfg["near"], pair=cfg["pair"], or3=cfg["or3"])
    base = L.sim_loc(raw, lines, rc, **kw)
    exp = L.EXPECT[sym]
    assert base["n"] == exp["n"] and abs(base["ret"] - exp["ret"]) < 0.02, f"{sym} 基线漂移"

    out = {"symbol": sym,
           "params": {"near": cfg["near"], "pair": list(cfg["pair"]), "or3": cfg["or3"],
                      "exit": cfg["exit"], "start": L.START},
           "baseline": {k: base[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo", "avg_hold")}}

    # ── C★ 候选（页面档内）
    cand = L.sim_loc(raw, lines, rc, **kw, entry_gate="px_m72")
    kb = {(t["e"], t["x"]): t for t in base["trades"]}
    kr = {(t["e"], t["x"]): t for t in cand["trades"]}
    lost = [t for k, t in kb.items() if k not in kr]
    gain = [t for k, t in kr.items() if k not in kb]
    out["candidate"] = {
        "rule": "只在 价 > M72 时允许 ②③ 放量入场（① 回踩支撑不受限）",
        "kpi": {k: cand[k] for k in ("n", "win", "ret", "mdd", "calmar", "expo", "avg_hold")},
        "delta_ret": round(cand["ret"] - base["ret"], 2),
        "delta_mdd": round(cand["mdd"] - base["mdd"], 2),
        "same_trades": len(set(kb) & set(kr)),
        "lost": [{"e": t["e"], "x": t["x"], "r": t["r"], "d": t["d"], "esrc": t["esrc"]} for t in lost],
        "gain": [{"e": t["e"], "x": t["x"], "r": t["r"], "d": t["d"], "esrc": t["esrc"]} for t in gain],
        "lost_sum": round(sum(t["r"] for t in lost), 2),
        "gain_sum": round(sum(t["r"] for t in gain), 2),
        "lost_neg": sum(1 for t in lost if t["r"] < 0),
    }

    # ── 邻域：均线周期
    nb = {}
    for n_ in (30, 40, 50, 60, 66, 72, 78, 90, 120, 150):
        r = L.sim_loc(raw, lines, rc, **kw, entry_gate="px_ma", ma_gate_n=n_)
        nb[str(n_)] = {"n": r["n"], "ret": r["ret"], "mdd": r["mdd"], "calmar": r["calmar"],
                       "delta": round(r["ret"] - base["ret"], 2),
                       "delta_mdd": round(r["mdd"] - base["mdd"], 2)}
    pos = [v for v in nb.values() if v["delta"] > 0]
    # 🚨 no_scope：only1 档没有 ②③ 仓位 ⇒ 该规则在此档是空气（全 0 变化）。
    #   此时「全正=False」是误读，必须与「全负」区分。
    no_scope = all(abs(v["delta"]) < 0.005 for v in nb.values())
    out["neighbourhood_ma"] = {
        "grid": nb, "pos_cells": len(pos), "total": len(nb),
        "pos_rate": round(100 * len(pos) / len(nb), 0),
        "no_scope": no_scope,
        "note": "only1 档无 ②③ 仓位 ⇒ 规则无作用域（全部 0 变化，非 0 收益差）" if no_scope else "",
        "platform_30_78_all_pos": (not no_scope) and all(
            nb[str(k)]["delta"] > 0 for k in (30, 40, 50, 60, 66, 72, 78)),
        "peak_n": max(nb, key=lambda k: nb[k]["ret"]),
        "m72_is_peak": max(nb, key=lambda k: nb[k]["ret"]) in ("66", "72", "78"),
    }

    # ── 分年
    bt, rt = {}, {}
    for t in base["trades"]:
        bt.setdefault(t["e"][:4], []).append(t["r"])
    for t in cand["trades"]:
        rt.setdefault(t["e"][:4], []).append(t["r"])
    out["yearly"] = [{"year": y, "n_base": len(bt.get(y, [])), "n_cand": len(rt.get(y, [])),
                      "ret_base": comp(bt.get(y, [])), "ret_cand": comp(rt.get(y, [])),
                      "delta": round(comp(rt.get(y, [])) - comp(bt.get(y, [])), 1)}
                     for y in sorted(set(bt) | set(rt))]

    # ── 动量型对照（同一条件换成 M72 向上）
    mom = L.sim_loc(raw, lines, rc, **kw, entry_gate="m72up")
    out["momentum_control"] = {"rule": "只在 M72 向上(20日)时允许②③",
                               "kpi": {k: mom[k] for k in ("n", "win", "ret", "mdd")},
                               "delta_ret": round(mom["ret"] - base["ret"], 2)}

    # ── 判死项
    rej = []
    for th in (8, 10, 12, 15, 20, 25, 30):
        cells = []
        for w in (10, 15, 20, 30, 40):
            r = L.sim_loc(raw, lines, rc, **kw, win_m72exit=float(th), m72_win=w)
            cells.append(round(r["ret"] - base["ret"], 2))
        rej.append({"rule": f"浮盈≥{th}%且M72转下(w=10..40)", "deltas": cells,
                    "pos_cells": sum(1 for c in cells if c > 0), "total": len(cells)})
    stop = []
    for th in (2, 3, 5, 8, 10, 15, 20):
        r = L.sim_loc(raw, lines, rc, **kw, loss_strict=float(th))
        stop.append({"loss_th": th, "n": r["n"], "ret": r["ret"], "delta": round(r["ret"] - base["ret"], 2)})
    d3 = []
    for n_ in (1, 2, 3):
        r = L.sim_loc(raw, lines, rc, **kw, hold_min=(0, n_))
        d3.append({"delay": n_, "n": r["n"], "ret": r["ret"], "delta": round(r["ret"] - base["ret"], 2)})
    d4 = []
    for hd in (60, 90, 120):
        r = L.sim_loc(raw, lines, rc, **kw, hold_min=(hd, 3))
        d4.append({"hold_min": hd, "n": r["n"], "ret": r["ret"], "delta": round(r["ret"] - base["ret"], 2)})
    out["rejected"] = {
        "D1_win_threshold": rej,
        "D2_loss_never_stop": {"note": "dead_streak>=2 永不成立 ⇒ 等价亏损不止损", "cases": stop},
        "D3_plain_delay": d3,
        "D4_hold_delay": d4,
    }

    # ── 🚨 死代码守门（降级版：本脚本只留 Δ，不存逐笔签名）
    blocks = {
        "D1 浮盈阈值(7×5格)": [c for r in rej for c in r["deltas"]],
        "D2 止损阈值窗": [s["delta"] for s in stop],
        "D3 纯延迟": [x["delta"] for x in d3],
        "D4 持仓时长延迟": [x["delta"] for x in d4],
        "邻域 MA_n": [v["delta"] for v in nb.values()],
    }
    guard = {k: G.delta_verdict(v) for k, v in blocks.items()}
    out["guard"] = guard

    p = META / f"{sym}-local-stage.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"═══ {sym} 局部阶段落盘 ═══")
    print(f"基线   {base['n']:>2}笔 / {base['win']}% / {base['ret']:+.2f}% / DD {base['mdd']:.2f}% / C{base['calmar']}")
    print(f"C★候选 {cand['n']:>2}笔 / {cand['win']}% / {cand['ret']:+.2f}% (Δ{cand['ret']-base['ret']:+.2f}) "
          f"/ DD {cand['mdd']:.2f}% (Δ{cand['mdd']-base['mdd']:+.2f}) / C{cand['calmar']}")
    print(f"   未变 {len(set(kb)&set(kr))}/{base['n']} | 消失 {len(lost)} 笔(其中亏损 {out['candidate']['lost_neg']}，合计 {out['candidate']['lost_sum']:+.2f}%) "
          f"| 新增 {len(gain)} 笔(合计 {out['candidate']['gain_sum']:+.2f}%)")
    print(f"   邻域 {'⚠️无作用域(only1档无②③)' if out['neighbourhood_ma']['no_scope'] else '30~78 全正=' + str(out['neighbourhood_ma']['platform_30_78_all_pos'])} | "
          f"正格 {len(pos)}/{len(nb)} | 峰在 n={out['neighbourhood_ma']['peak_n']} | 72是峰={out['neighbourhood_ma']['m72_is_peak']}")
    print(f"   动量型对照（M72向上）Δ {out['momentum_control']['delta_ret']:+.2f}pp")
    print("   🚨 C★候选 = gate=「价>M72 才允许②③」，该维度已按 SRC-20261205-LOOKAHEAD-001 撤销"
          "（样本外两段反向）；本行仅作历史复现与样本外证据，**不是当前出货档**")
    print(f"   D1 正格率：", " ".join(f"{r['rule'][:6]}={r['pos_cells']}/{r['total']}" for r in rej))
    print(f"   D2 止损单调：", "→".join(f"{s['loss_th']}%:{s['delta']:+.0f}" for s in stop))
    for k, g in guard.items():
        if g["all_zero"]:
            print(f"  ◦ {k}：整块零变化 ⇒ 本档无作用域（不是「规则无效」）")
        elif g["all_equal"]:
            print(f"  ⚠ {k}：{g['n']} 项极差仅 {g['spread']}pp ⇒ 无梯度，只能写「不敏感」")
    print(f"→ {p.relative_to(BASE) if p.is_relative_to(BASE) else p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
